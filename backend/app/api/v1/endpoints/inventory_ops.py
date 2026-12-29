"""FastAPI REST endpoints for WP-43 Multi-Warehouse & Inventory Operations."""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, asc, desc, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.core.auth import (
    FinanceAuthContext,
    require_permission,
    require_finance_read,
)
from app.core.database import get_db
from app.models.finance.inventory_movement import InventoryMovement
from app.models.inventory_ops import (
    StockCount,
    StockReservation,
    StockTransfer,
    StorageLocation,
    ValuationMethod,
    Warehouse,
    WarehouseStockBalance,
    WarehouseUserAccess,
)
from app.models.product import Product
from app.schemas.inventory_ops import (
    ApprovalIn,
    BalanceThresholdIn,
    InventoryBiSummaryOut,
    ReasonIn,
    ReservationConsumeIn,
    ReservationCreateIn,
    ReservationUpdateIn,
    StockCountCreateIn,
    StockCountRecordIn,
    StockOperationIn,
    StorageLocationCreateIn,
    StorageLocationUpdateIn,
    TransferCreateIn,
    TransferDispatchIn,
    TransferReceiveIn,
    UomConversionIn,
    UomConvertRequestIn,
    UomCreateIn,
    ValuationSummaryOut,
    WarehouseAccessGrantIn,
    WarehouseCreateIn,
    WarehouseUpdateIn,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)
from app.services.inventory_ops_service import (
    InventoryAccessDeniedError,
    InventoryConflictError,
    InventoryNotFoundError,
    InventoryOpsError,
    InventoryOpsService,
)

router = APIRouter()


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, InventoryAccessDeniedError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, MakerCheckerViolationError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, InventoryNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, InventoryConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, InventoryOpsError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="Internal server error.")


def _csv_stream(filename: str, headers: list[str], rows: list[list[object]]) -> StreamingResponse:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([_sanitize_csv_cell(v) for v in r])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _ser_loc(loc: StorageLocation) -> dict[str, Any]:
    return {
        "id": loc.id,
        "warehouse_id": loc.warehouse_id,
        "code": loc.code,
        "name": loc.name,
        "zone": loc.zone,
        "aisle": loc.aisle,
        "rack": loc.rack,
        "shelf": loc.shelf,
        "bin": loc.bin,
        "capacity_qty": str(loc.capacity_qty) if loc.capacity_qty is not None else None,
        "is_quarantine": loc.is_quarantine,
        "is_active": loc.is_active,
    }


def _ser_wh(wh: Warehouse) -> dict[str, Any]:
    return {
        "id": wh.id,
        "code": wh.code,
        "name": wh.name,
        "warehouse_type": wh.warehouse_type,
        "address": wh.address,
        "timezone": wh.timezone,
        "manager_user_id": wh.manager_user_id,
        "contact_email": wh.contact_email,
        "contact_phone": wh.contact_phone,
        "status": wh.status,
        "allow_negative_stock": wh.allow_negative_stock,
        "notes": wh.notes,
        "locations": [_ser_loc(loc) for loc in wh.locations],
    }


def _ser_transfer(tr: StockTransfer) -> dict[str, Any]:
    return {
        "id": tr.id,
        "transfer_number": tr.transfer_number,
        "source_warehouse_id": tr.source_warehouse_id,
        "destination_warehouse_id": tr.destination_warehouse_id,
        "transfer_date": tr.transfer_date.isoformat(),
        "expected_arrival_date": tr.expected_arrival_date.isoformat() if tr.expected_arrival_date else None,
        "status": tr.status,
        "dispatch_reference": tr.dispatch_reference,
        "receipt_reference": tr.receipt_reference,
        "rejection_reason": tr.rejection_reason,
        "cancellation_reason": tr.cancellation_reason,
        "created_by": tr.created_by,
        "approved_by": tr.approved_by,
        "dispatched_by": tr.dispatched_by,
        "received_by": tr.received_by,
        "lines": [
            {
                "id": ln.id,
                "product_id": ln.product_id,
                "source_location_id": ln.source_location_id,
                "destination_location_id": ln.destination_location_id,
                "uom_id": ln.uom_id,
                "quantity_requested": str(ln.quantity_requested),
                "quantity_dispatched": str(ln.quantity_dispatched),
                "quantity_received": str(ln.quantity_received),
                "quantity_damaged": str(ln.quantity_damaged),
                "quantity_missing": str(ln.quantity_missing),
                "unit_cost": str(ln.unit_cost) if ln.unit_cost is not None else None,
                "currency": ln.currency,
            }
            for ln in tr.lines
        ],
    }


def _ser_res(r: StockReservation) -> dict[str, Any]:
    return {
        "id": r.id,
        "reservation_number": r.reservation_number,
        "warehouse_id": r.warehouse_id,
        "location_id": r.location_id,
        "product_id": r.product_id,
        "uom_id": r.uom_id,
        "quantity": str(r.quantity),
        "consumed_qty": str(r.consumed_qty),
        "remaining_qty": str(r.quantity - r.consumed_qty),
        "source_type": r.source_type,
        "source_ref": r.source_ref,
        "status": r.status,
        "expires_at": r.expires_at.isoformat() if r.expires_at else None,
        "notes": r.notes,
    }


def _ser_count(sc: StockCount) -> dict[str, Any]:
    return {
        "id": sc.id,
        "count_number": sc.count_number,
        "warehouse_id": sc.warehouse_id,
        "count_type": sc.count_type,
        "count_date": sc.count_date.isoformat(),
        "status": sc.status,
        "notes": sc.notes,
        "rejection_reason": sc.rejection_reason,
        "created_by": sc.created_by,
        "approved_by": sc.approved_by,
        "lines": [
            {
                "id": ln.id,
                "location_id": ln.location_id,
                "product_id": ln.product_id,
                "expected_qty": str(ln.expected_qty),
                "counted_qty": str(ln.counted_qty) if ln.counted_qty is not None else None,
                "variance_qty": str(ln.variance_qty) if ln.variance_qty is not None else None,
                "reason_code": ln.reason_code,
                "adjustment_movement_id": ln.adjustment_movement_id,
            }
            for ln in sc.lines
        ],
    }


# ----------------------------------------------------------------------
# BI, Valuation & Lookups
# ----------------------------------------------------------------------
@router.get("/{business_id}/bi/summary", response_model=InventoryBiSummaryOut)
def get_inventory_bi_summary(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> InventoryBiSummaryOut:
    return InventoryOpsService.get_bi_summary(db, business_id=ctx.business.id, as_of_date=as_of_date)


@router.get("/{business_id}/valuation", response_model=ValuationSummaryOut)
def get_inventory_valuation(
    business_id: str,
    method: ValuationMethod = Query(default=ValuationMethod.FIFO),
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> ValuationSummaryOut:
    return InventoryOpsService.get_valuation_summary(db, business_id=ctx.business.id, method=method, as_of_date=as_of_date)


@router.get("/{business_id}/products")
def list_inventory_products(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    from app.analytics.inventory.cost_semantics import classify_unit_cost

    rows = db.execute(
        select(Product).where(Product.business_id == ctx.business.id).order_by(asc(Product.sku))
    ).scalars().all()
    return [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "unit_cost": str(p.unit_cost) if p.unit_cost is not None else None,
            "cost_applicability": p.cost_applicability,
            "cost_status": classify_unit_cost(
                p.unit_cost, p.cost_applicability, product_name=p.name
            ).value,
            "selling_price": str(p.selling_price),
            "active": p.active,
        }
        for p in rows
    ]


@router.post("/{business_id}/products", status_code=status.HTTP_201_CREATED)
def create_inventory_product(
    business_id: str,
    payload: dict[str, Any] = Body(...),
    ctx: FinanceAuthContext = Depends(require_permission("inventory.products.create")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a tenant-scoped catalog product from the Inventory module (zero stock created)."""
    from decimal import Decimal, InvalidOperation

    from app.analytics.inventory.cost_semantics import classify_unit_cost

    sku = str(payload.get("sku") or "").strip()
    name = str(payload.get("name") or "").strip()
    category = str(payload.get("category") or "").strip()
    subcategory = str(payload.get("subcategory") or "General").strip() or "General"
    if not sku or not name or not category:
        raise HTTPException(status_code=400, detail="sku, name, and category are required.")
    if len(sku) > 64 or len(name) > 255 or len(category) > 128 or len(subcategory) > 128:
        raise HTTPException(status_code=400, detail="Product field exceeds maximum allowed length.")

    raw_app = str(payload.get("cost_applicability") or "APPLICABLE").strip().upper()
    if raw_app not in ("APPLICABLE", "NOT_APPLICABLE"):
        raise HTTPException(status_code=400, detail="cost_applicability must be APPLICABLE or NOT_APPLICABLE.")

    unit_cost: Decimal | None = None
    raw_cost = payload.get("unit_cost")
    if raw_cost is not None and str(raw_cost).strip() != "":
        try:
            unit_cost = Decimal(str(raw_cost))
        except (InvalidOperation, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid unit_cost.") from exc
        if unit_cost < 0:
            raise HTTPException(status_code=400, detail="unit_cost must be non-negative.")

    raw_price = payload.get("selling_price", 0)
    try:
        selling_price = Decimal(str(raw_price if raw_price not in (None, "") else 0))
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid selling_price.") from exc
    if selling_price < 0:
        raise HTTPException(status_code=400, detail="selling_price must be non-negative.")

    dup = db.execute(
        select(Product.id).where(and_(Product.business_id == ctx.business.id, Product.sku == sku))
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=409,
            detail=f"A product with SKU '{sku}' already exists in this business.",
        )

    product = Product(
        business_id=ctx.business.id,
        sku=sku,
        name=name,
        category=category,
        subcategory=subcategory,
        unit_cost=unit_cost,
        cost_applicability=raw_app,
        selling_price=selling_price,
        active=bool(payload.get("active", True)),
    )
    db.add(product)
    db.flush()
    record_financial_audit_event(
        db,
        business_id=ctx.business.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        event_category="PRODUCT_CREATED",
        target_entity="Product",
        target_id=str(product.id),
        change_summary={"sku": product.sku, "category": product.category, "cost_applicability": raw_app},
    )
    db.commit()
    db.refresh(product)
    return {
        "id": product.id,
        "sku": product.sku,
        "name": product.name,
        "category": product.category,
        "subcategory": product.subcategory,
        "unit_cost": str(product.unit_cost) if product.unit_cost is not None else None,
        "cost_applicability": product.cost_applicability,
        "cost_status": classify_unit_cost(
            product.unit_cost, product.cost_applicability, product_name=product.name
        ).value,
        "selling_price": str(product.selling_price),
        "active": product.active,
    }


# ----------------------------------------------------------------------
# Units of Measure
# ----------------------------------------------------------------------
@router.get("/{business_id}/uoms")
def list_uoms(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return [
        {
            "id": u.id,
            "code": u.code,
            "name": u.name,
            "precision_decimals": u.precision_decimals,
            "allow_fractional": u.allow_fractional,
            "is_active": u.is_active,
        }
        for u in InventoryOpsService.list_uoms(db, business_id=ctx.business.id)
    ]


@router.post("/{business_id}/uoms", status_code=status.HTTP_201_CREATED)
def create_uom(
    business_id: str,
    payload: UomCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        u = InventoryOpsService.create_uom(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return {"id": u.id, "code": u.code, "name": u.name, "precision_decimals": u.precision_decimals, "allow_fractional": u.allow_fractional}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/uoms/conversions", status_code=status.HTTP_201_CREATED)
def create_uom_conversion(
    business_id: str,
    payload: UomConversionIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        c = InventoryOpsService.create_uom_conversion(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload
        )
        db.commit()
        return {"id": c.id, "from_uom_id": c.from_uom_id, "to_uom_id": c.to_uom_id, "factor": str(c.factor)}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/uoms/convert")
def convert_uom_qty(
    business_id: str,
    payload: UomConvertRequestIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return InventoryOpsService.convert_quantity(
            db, business_id=ctx.business.id, from_uom_id=payload.from_uom_id,
            to_uom_id=payload.to_uom_id, quantity=payload.quantity,
        )
    except Exception as exc:
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Warehouses, Locations & ACL
# ----------------------------------------------------------------------
@router.get("/{business_id}/warehouses")
def list_warehouses(
    business_id: str,
    include_inactive: bool = Query(default=False),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    filters = [Warehouse.business_id == ctx.business.id]
    if not include_inactive:
        filters.append(Warehouse.status == "ACTIVE")
    rows = db.execute(select(Warehouse).where(and_(*filters)).order_by(asc(Warehouse.code))).scalars().all()
    return [_ser_wh(w) for w in rows]


@router.post("/{business_id}/warehouses", status_code=status.HTTP_201_CREATED)
def create_warehouse(
    business_id: str,
    payload: WarehouseCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        w = InventoryOpsService.create_warehouse(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_wh(w)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/warehouses/{warehouse_id}")
def update_warehouse(
    business_id: str,
    warehouse_id: str,
    payload: WarehouseUpdateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        w = InventoryOpsService.update_warehouse(
            db, business_id=ctx.business.id, warehouse_id=warehouse_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_wh(w)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/warehouses/{warehouse_id}/locations", status_code=status.HTTP_201_CREATED)
def create_location(
    business_id: str,
    warehouse_id: str,
    payload: StorageLocationCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        loc = InventoryOpsService.create_location(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            warehouse_id=warehouse_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_loc(loc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/warehouses/{warehouse_id}/locations/{location_id}")
def update_location(
    business_id: str,
    warehouse_id: str,
    location_id: str,
    payload: StorageLocationUpdateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        loc = InventoryOpsService.update_location(
            db, business_id=ctx.business.id, warehouse_id=warehouse_id, location_id=location_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_loc(loc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/warehouses/{warehouse_id}/access")
def list_warehouse_access(
    business_id: str,
    warehouse_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(WarehouseUserAccess).where(
            and_(
                WarehouseUserAccess.business_id == ctx.business.id,
                WarehouseUserAccess.warehouse_id == warehouse_id,
            )
        )
    ).scalars().all()
    return [{"id": r.id, "user_id": r.user_id, "access_level": r.access_level} for r in rows]


@router.post("/{business_id}/warehouses/{warehouse_id}/access")
def set_warehouse_access(
    business_id: str,
    warehouse_id: str,
    payload: WarehouseAccessGrantIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        r = InventoryOpsService.grant_warehouse_access(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            warehouse_id=warehouse_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return {"id": r.id, "warehouse_id": r.warehouse_id, "user_id": r.user_id, "access_level": r.access_level}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Stock Balances, Operations & Immutable Ledger
# ----------------------------------------------------------------------
@router.get("/{business_id}/balances/export")
def export_balances_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = db.execute(
        select(WarehouseStockBalance).where(WarehouseStockBalance.business_id == ctx.business.id)
    ).scalars().all()
    wh_map = {w.id: w.code for w in db.execute(select(Warehouse).where(Warehouse.business_id == ctx.business.id)).scalars()}
    loc_map = {lo.id: lo.code for lo in db.execute(select(StorageLocation).where(StorageLocation.business_id == ctx.business.id)).scalars()}
    prod_map = {p.id: p.sku for p in db.execute(select(Product).where(Product.business_id == ctx.business.id)).scalars()}
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="INVENTORY_EXPORT", target_entity="WarehouseStockBalance", target_id=ctx.business.id,
        change_summary={"export": "balances_csv", "row_count": len(rows)},
    )
    db.commit()
    return _csv_stream(
        "nexus_inventory_balances.csv",
        ["warehouse_code", "location_code", "sku", "on_hand_qty", "reserved_qty", "in_transit_in_qty", "quarantined_qty", "damaged_qty", "available_qty", "reorder_level"],
        [
            [wh_map.get(b.warehouse_id), loc_map.get(b.location_id), prod_map.get(b.product_id), b.on_hand_qty, b.reserved_qty, b.in_transit_in_qty, b.quarantined_qty, b.damaged_qty, b.available_qty, b.reorder_level]
            for b in rows
        ],
    )


@router.get("/{business_id}/balances")
def list_balances(
    business_id: str,
    warehouse_id: str | None = Query(default=None),
    product_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    filters = [WarehouseStockBalance.business_id == ctx.business.id]
    if warehouse_id:
        filters.append(WarehouseStockBalance.warehouse_id == warehouse_id)
    if product_id is not None:
        filters.append(WarehouseStockBalance.product_id == product_id)
    rows = db.execute(select(WarehouseStockBalance).where(and_(*filters))).scalars().all()
    wh_map = {w.id: w for w in db.execute(select(Warehouse).where(Warehouse.business_id == ctx.business.id)).scalars()}
    loc_map = {lo.id: lo for lo in db.execute(select(StorageLocation).where(StorageLocation.business_id == ctx.business.id)).scalars()}
    prod_map = {p.id: p for p in db.execute(select(Product).where(Product.business_id == ctx.business.id)).scalars()}
    items = [
        {
            "id": b.id,
            "warehouse_id": b.warehouse_id,
            "warehouse_code": wh_map[b.warehouse_id].code if b.warehouse_id in wh_map else b.warehouse_id,
            "location_id": b.location_id,
            "location_code": loc_map[b.location_id].code if b.location_id in loc_map else b.location_id,
            "product_id": b.product_id,
            "sku": prod_map[b.product_id].sku if b.product_id in prod_map else str(b.product_id),
            "product_name": prod_map[b.product_id].name if b.product_id in prod_map else "",
            "on_hand_qty": str(b.on_hand_qty),
            "reserved_qty": str(b.reserved_qty),
            "in_transit_in_qty": str(b.in_transit_in_qty),
            "quarantined_qty": str(b.quarantined_qty),
            "damaged_qty": str(b.damaged_qty),
            "available_qty": str(b.available_qty),
            "reorder_level": str(b.reorder_level),
            "reorder_qty": str(b.reorder_qty),
        }
        for b in rows
    ]
    total = len(items)
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": total, "page": page, "page_size": page_size}


@router.patch("/{business_id}/balances/{balance_id}/thresholds")
def update_thresholds(
    business_id: str,
    balance_id: str,
    payload: BalanceThresholdIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        b = InventoryOpsService.update_balance_thresholds(db, business_id=ctx.business.id, balance_id=balance_id, payload=payload)
        db.commit()
        return {"id": b.id, "reorder_level": str(b.reorder_level), "reorder_qty": str(b.reorder_qty)}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/operations", status_code=status.HTTP_201_CREATED)
def record_stock_operation(
    business_id: str,
    payload: StockOperationIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = InventoryOpsService.record_operation(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/movements/export")
def export_movements_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = db.execute(
        select(InventoryMovement)
        .where(InventoryMovement.business_id == ctx.business.id)
        .order_by(desc(InventoryMovement.movement_date), desc(InventoryMovement.created_at))
    ).scalars().all()
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="INVENTORY_EXPORT", target_entity="InventoryMovement", target_id=ctx.business.id,
        change_summary={"export": "movements_csv", "row_count": len(rows)},
    )
    db.commit()
    from app.analytics.inventory.cost_semantics import classify_unit_cost, format_csv_cost

    prod_meta = {
        pid: (app_val, p_name)
        for pid, app_val, p_name in db.execute(
            select(Product.id, Product.cost_applicability, Product.name).where(Product.business_id == ctx.business.id)
        ).all()
    }
    return _csv_stream(
        "nexus_inventory_movements.csv",
        ["movement_date", "movement_type", "product_id", "warehouse_id", "location_id", "quantity", "unit_cost", "total_cost", "cost_status", "valuation_status", "reason_code", "reference", "gl_posted"],
        [
            [
                m.movement_date,
                m.movement_type,
                m.product_id,
                m.warehouse_id,
                m.location_id,
                m.quantity,
                format_csv_cost(m.unit_cost),
                format_csv_cost(m.total_cost),
                classify_unit_cost(
                    m.unit_cost,
                    prod_meta.get(m.product_id, (None, None))[0],
                    product_name=prod_meta.get(m.product_id, (None, None))[1],
                ).value,
                m.valuation_status,
                m.reason_code,
                m.reference,
                m.journal_entry_id is not None,
            ]
            for m in rows
        ],
    )


@router.get("/{business_id}/movements")
def list_movements(
    business_id: str,
    warehouse_id: str | None = Query(default=None),
    product_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    filters = [InventoryMovement.business_id == ctx.business.id]
    if warehouse_id:
        filters.append(InventoryMovement.warehouse_id == warehouse_id)
    if product_id is not None:
        filters.append(InventoryMovement.product_id == product_id)
    rows = db.execute(
        select(InventoryMovement)
        .where(and_(*filters))
        .order_by(desc(InventoryMovement.movement_date), desc(InventoryMovement.created_at))
        .limit(limit)
    ).scalars().all()
    from app.analytics.inventory.cost_semantics import classify_unit_cost

    prod_meta = {
        pid: (app_val, p_name)
        for pid, app_val, p_name in db.execute(
            select(Product.id, Product.cost_applicability, Product.name).where(Product.business_id == ctx.business.id)
        ).all()
    }
    return [
        {
            "id": m.id,
            "product_id": m.product_id,
            "warehouse_id": m.warehouse_id,
            "location_id": m.location_id,
            "uom_code": m.uom_code,
            "movement_date": m.movement_date.isoformat(),
            "movement_type": m.movement_type,
            "quantity": str(m.quantity),
            "unit_cost": str(m.unit_cost) if m.unit_cost is not None else None,
            "total_cost": str(m.total_cost) if m.total_cost is not None else None,
            "cost_status": classify_unit_cost(
                m.unit_cost,
                prod_meta.get(m.product_id, (None, None))[0],
                product_name=prod_meta.get(m.product_id, (None, None))[1],
            ).value,
            "valuation_status": m.valuation_status,
            "reason_code": m.reason_code,
            "stock_before": str(m.stock_before),
            "stock_after": str(m.stock_after),
            "reference": m.reference,
            "status": m.status,
            "gl_posted": m.journal_entry_id is not None,
        }
        for m in rows
    ]


# ----------------------------------------------------------------------
# Multi-Warehouse Transfers
# ----------------------------------------------------------------------
@router.get("/{business_id}/transfers/export")
def export_transfers_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = db.execute(
        select(StockTransfer).where(StockTransfer.business_id == ctx.business.id).order_by(desc(StockTransfer.transfer_date))
    ).scalars().all()
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="INVENTORY_EXPORT", target_entity="StockTransfer", target_id=ctx.business.id,
        change_summary={"export": "transfers_csv", "row_count": len(rows)},
    )
    db.commit()
    return _csv_stream(
        "nexus_stock_transfers.csv",
        ["transfer_number", "source_warehouse_id", "destination_warehouse_id", "transfer_date", "status", "dispatch_reference", "receipt_reference"],
        [[t.transfer_number, t.source_warehouse_id, t.destination_warehouse_id, t.transfer_date, t.status, t.dispatch_reference, t.receipt_reference] for t in rows],
    )


@router.get("/{business_id}/transfers")
def list_transfers(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(StockTransfer).where(StockTransfer.business_id == ctx.business.id).order_by(desc(StockTransfer.created_at))
    ).scalars().all()
    return [_ser_transfer(t) for t in rows]


@router.post("/{business_id}/transfers", status_code=status.HTTP_201_CREATED)
def create_transfer(
    business_id: str,
    payload: TransferCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.create_transfer(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/transfers/{transfer_id}/submit")
def submit_transfer(business_id: str, transfer_id: str, ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.transition_transfer(db, business_id=ctx.business.id, transfer_id=transfer_id, action="submit", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/transfers/{transfer_id}/approve")
def approve_transfer(
    business_id: str,
    transfer_id: str,
    payload: ApprovalIn = Body(default_factory=ApprovalIn),
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.transition_transfer(
            db, business_id=ctx.business.id, transfer_id=transfer_id, action="approve",
            actor_id=ctx.user.id, actor_role=ctx.role,
            emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason,
        )
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/transfers/{transfer_id}/reject")
def reject_transfer(business_id: str, transfer_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.transition_transfer(db, business_id=ctx.business.id, transfer_id=transfer_id, action="reject", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/transfers/{transfer_id}/cancel")
def cancel_transfer(business_id: str, transfer_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.transition_transfer(db, business_id=ctx.business.id, transfer_id=transfer_id, action="cancel", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/transfers/{transfer_id}/dispatch")
def dispatch_transfer(
    business_id: str,
    transfer_id: str,
    payload: TransferDispatchIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.dispatch_transfer(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            transfer_id=transfer_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/transfers/{transfer_id}/receive")
def receive_transfer(
    business_id: str,
    transfer_id: str,
    payload: TransferReceiveIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        tr = InventoryOpsService.receive_transfer(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            transfer_id=transfer_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_transfer(tr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Reservations
# ----------------------------------------------------------------------
@router.get("/{business_id}/reservations")
def list_reservations(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(StockReservation).where(StockReservation.business_id == ctx.business.id).order_by(desc(StockReservation.created_at))
    ).scalars().all()
    return [_ser_res(r) for r in rows]


@router.post("/{business_id}/reservations", status_code=status.HTTP_201_CREATED)
def create_reservation(
    business_id: str,
    payload: ReservationCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        r = InventoryOpsService.create_reservation(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_res(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/reservations/{reservation_id}")
def update_reservation(
    business_id: str,
    reservation_id: str,
    payload: ReservationUpdateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        r = InventoryOpsService.update_reservation(
            db, business_id=ctx.business.id, reservation_id=reservation_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_res(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/reservations/{reservation_id}/release")
def release_reservation(
    business_id: str,
    reservation_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        r = InventoryOpsService.release_reservation(db, business_id=ctx.business.id, reservation_id=reservation_id, actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_res(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/reservations/{reservation_id}/consume")
def consume_reservation(
    business_id: str,
    reservation_id: str,
    payload: ReservationConsumeIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        r = InventoryOpsService.consume_reservation(
            db, business_id=ctx.business.id, reservation_id=reservation_id,
            actor_id=ctx.user.id, actor_role=ctx.role, qty=payload.quantity,
            movement_date=payload.movement_date, reference=payload.reference,
        )
        db.commit()
        return _ser_res(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Stock Counts & Maker/Checker Adjustments
# ----------------------------------------------------------------------
@router.get("/{business_id}/stock-counts")
def list_stock_counts(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(StockCount).where(StockCount.business_id == ctx.business.id).order_by(desc(StockCount.created_at))
    ).scalars().all()
    return [_ser_count(sc) for sc in rows]


@router.post("/{business_id}/stock-counts", status_code=status.HTTP_201_CREATED)
def create_stock_count(
    business_id: str,
    payload: StockCountCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        sc = InventoryOpsService.create_stock_count(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return _ser_count(sc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/stock-counts/{count_id}/record")
def record_stock_count(
    business_id: str,
    count_id: str,
    payload: StockCountRecordIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        sc = InventoryOpsService.record_count_entries(db, business_id=ctx.business.id, count_id=count_id, entries=payload.lines)
        db.commit()
        return _ser_count(sc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/stock-counts/{count_id}/submit")
def submit_stock_count(business_id: str, count_id: str, ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        sc = InventoryOpsService.submit_stock_count(db, business_id=ctx.business.id, count_id=count_id, actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_count(sc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/stock-counts/{count_id}/approve")
def approve_stock_count(
    business_id: str,
    count_id: str,
    payload: ApprovalIn = Body(default_factory=ApprovalIn),
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        sc = InventoryOpsService.approve_stock_count(
            db, business_id=ctx.business.id, count_id=count_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason,
        )
        db.commit()
        return _ser_count(sc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/stock-counts/{count_id}/reject")
def reject_stock_count(business_id: str, count_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        sc = InventoryOpsService.reject_stock_count(db, business_id=ctx.business.id, count_id=count_id, actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_count(sc)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc
