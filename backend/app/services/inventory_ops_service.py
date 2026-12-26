"""WP-43 Service: Multi-Warehouse & Inventory Operations.

Key guarantees:
1. Single immutable ledger: writes every movement into `finance_inventory_movements`
   with `journal_entry_id = None` (ZERO real GL postings!) and keeps aggregate
   `inventory.stock_quantity` synchronized across warehouses.
2. Decimal precision (`Numeric(18, 4)`) with UoM validation and conversion.
3. Deadlock-free deterministic sorted locking (`SELECT ... FOR UPDATE` on PostgreSQL)
   for concurrent transfer dispatch, receipt, reservations, and stock counts.
4. Migration 027 zero-fabrication invariant: missing unit costs stay `None` (`UNCOSTED_HOLD`).
5. Maker/Checker separation via `MakerCheckerService.assert_can_approve(...)` and
   immutable audit trail via `record_financial_audit_event(...)`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, asc, func, or_, select
from sqlalchemy.orm import Session

from app.models.finance.inventory_movement import (
    InventoryMovement,
    MovementReasonCode,
    MovementStatus,
    MovementType,
)
from app.models.inventory import Inventory
from app.models.inventory_ops import (
    InventoryValuationLayer,
    ReservationStatus,
    StockCount,
    StockCountLine,
    StockCountStatus,
    StockReservation,
    StockTransfer,
    StockTransferLine,
    StorageLocation,
    TransferStatus,
    UnitOfMeasure,
    UomConversion,
    ValuationMethod,
    Warehouse,
    WarehouseAccessLevel,
    WarehouseStatus,
    WarehouseStockBalance,
    WarehouseUserAccess,
)
from app.models.product import Product
from app.schemas.inventory_ops import (
    BalanceThresholdIn,
    InventoryBiSummaryOut,
    ReservationCreateIn,
    ReservationUpdateIn,
    StockCountCreateIn,
    StockCountEntryIn,
    StockOperationIn,
    StorageLocationCreateIn,
    StorageLocationUpdateIn,
    TransferCreateIn,
    TransferDispatchIn,
    TransferReceiveIn,
    UomConversionIn,
    UomCreateIn,
    ValuationSummaryOut,
    WarehouseAccessGrantIn,
    WarehouseCreateIn,
    WarehouseUpdateIn,
)
from app.services.finance.maker_checker_service import (
    record_financial_audit_event,
)

Q4 = Decimal("0.0001")
Q8 = Decimal("0.00000001")
ZERO = Decimal(0)
ACCESS_RANK = {
    WarehouseAccessLevel.READ.value: 1,
    WarehouseAccessLevel.OPERATE.value: 2,
    WarehouseAccessLevel.APPROVE.value: 3,
}
ACTIVE_TRANSFER_STATUSES = (
    TransferStatus.DRAFT.value,
    TransferStatus.SUBMITTED.value,
    TransferStatus.APPROVED.value,
    TransferStatus.DISPATCHED.value,
    TransferStatus.IN_TRANSIT.value,
    TransferStatus.PARTIALLY_RECEIVED.value,
)
ACTIVE_RES_STATUSES = (
    ReservationStatus.ACTIVE.value,
    ReservationStatus.PARTIAL.value,
)
ALLOWED_OP_MOVEMENTS = frozenset({
    MovementType.OPENING_STOCK.value,
    MovementType.RECEIPT.value,
    MovementType.ISSUE.value,
    MovementType.RETURN.value,
    MovementType.SUPPLIER_RETURN.value,
    MovementType.QUARANTINE.value,
    MovementType.QUARANTINE_RELEASE.value,
    MovementType.DAMAGE.value,
})


class InventoryOpsError(ValueError):
    """Domain validation or workflow state error."""


class InventoryNotFoundError(LookupError):
    """Entity not found within tenant business scope."""


class InventoryConflictError(ValueError):
    """Duplicate code/reference conflict within tenant business scope."""


class InventoryAccessDeniedError(PermissionError):
    """Warehouse-level ACL denied access."""


def _q4(val: Decimal | int | str) -> Decimal:
    return Decimal(str(val)).quantize(Q4, rounding=ROUND_HALF_UP)


def _q8(val: Decimal | int | str) -> Decimal:
    return Decimal(str(val)).quantize(Q8, rounding=ROUND_HALF_UP)


def _lock_if_pg(stmt: Any, db: Session) -> Any:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


def _quantize_for_uom(qty: Decimal, uom: UnitOfMeasure | None) -> Decimal:
    dec = _q4(qty)
    if uom is None:
        return dec
    if not uom.allow_fractional and dec != dec.to_integral_value():
        raise InventoryOpsError(f"UoM '{uom.code}' does not permit fractional quantities (got {dec}).")
    prec = uom.precision_decimals
    scale = Decimal(1) if prec == 0 else Decimal(1).scaleb(-prec)
    rounded = dec.quantize(scale, rounding=ROUND_HALF_UP)
    if rounded != dec:
        raise InventoryOpsError(
            f"Quantity {dec} exceeds allowed {prec} decimal place(s) for UoM '{uom.code}'."
        )
    return _q4(rounded)


class InventoryOpsService:
    """Service layer implementing WP-43 Multi-Warehouse & Inventory Operations."""

    # ------------------------------------------------------------------
    # Warehouse ACL & Lookups
    # ------------------------------------------------------------------
    @classmethod
    def assert_warehouse_access(
        cls,
        db: Session,
        *,
        business_id: str,
        warehouse_id: str,
        user_id: str,
        actor_role: str,
        required: WarehouseAccessLevel = WarehouseAccessLevel.READ,
    ) -> None:
        if actor_role.lower() in ("owner", "admin"):
            return
        rows = list(
            db.execute(
                select(WarehouseUserAccess).where(
                    and_(
                        WarehouseUserAccess.business_id == business_id,
                        WarehouseUserAccess.warehouse_id == warehouse_id,
                    )
                )
            ).scalars().all()
        )
        if not rows:
            # No warehouse-specific ACL configured -> business-level RBAC governs
            return
        grant = next((r for r in rows if r.user_id == user_id), None)
        if grant is None or ACCESS_RANK.get(grant.access_level, 0) < ACCESS_RANK[required.value]:
            raise InventoryAccessDeniedError(
                f"Warehouse access denied: requires {required.value} permission on warehouse '{warehouse_id}'."
            )

    @classmethod
    def _get_warehouse(
        cls, db: Session, business_id: str, warehouse_id: str, *, for_update: bool = False, active_only: bool = False
    ) -> Warehouse:
        stmt = select(Warehouse).where(and_(Warehouse.id == warehouse_id, Warehouse.business_id == business_id))
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        wh = db.execute(stmt).scalar_one_or_none()
        if not wh:
            raise InventoryNotFoundError("Warehouse not found in this business.")
        if active_only and wh.status != WarehouseStatus.ACTIVE.value:
            raise InventoryOpsError(f"Warehouse '{wh.code}' is inactive.")
        return wh

    @classmethod
    def _resolve_location(
        cls, db: Session, business_id: str, warehouse_id: str, location_id: str | None = None
    ) -> StorageLocation:
        if location_id:
            loc = db.execute(
                select(StorageLocation).where(
                    and_(
                        StorageLocation.id == location_id,
                        StorageLocation.warehouse_id == warehouse_id,
                        StorageLocation.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not loc:
                raise InventoryNotFoundError("Storage location not found in the specified warehouse.")
            if not loc.is_active:
                raise InventoryOpsError(f"Storage location '{loc.code}' is inactive.")
            return loc
        default_loc = db.execute(
            select(StorageLocation)
            .where(
                and_(
                    StorageLocation.warehouse_id == warehouse_id,
                    StorageLocation.business_id == business_id,
                    StorageLocation.is_active.is_(True),
                )
            )
            .order_by(asc(StorageLocation.created_at), asc(StorageLocation.code))
        ).scalars().first()
        if not default_loc:
            raise InventoryOpsError("No active storage location exists for this warehouse.")
        return default_loc

    @classmethod
    def _get_product(cls, db: Session, business_id: str, product_id: int) -> Product:
        prod = db.get(Product, product_id)
        if not prod or (prod.business_id and prod.business_id != business_id):
            raise InventoryNotFoundError(f"Product '{product_id}' not found in this business.")
        return prod

    @classmethod
    def _get_uom(cls, db: Session, business_id: str, uom_id: str | None) -> UnitOfMeasure | None:
        if not uom_id:
            return None
        uom = db.execute(
            select(UnitOfMeasure).where(
                and_(UnitOfMeasure.id == uom_id, UnitOfMeasure.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not uom:
            raise InventoryNotFoundError("Unit of Measure not found in this business.")
        if not uom.is_active:
            raise InventoryOpsError(f"Unit of Measure '{uom.code}' is inactive.")
        return uom

    @classmethod
    def _get_or_create_balance(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        warehouse_id: str,
        location_id: str,
        product_id: int,
        uom_id: str | None = None,
        for_update: bool = False,
    ) -> WarehouseStockBalance:
        stmt = select(WarehouseStockBalance).where(
            and_(
                WarehouseStockBalance.business_id == business_id,
                WarehouseStockBalance.warehouse_id == warehouse_id,
                WarehouseStockBalance.location_id == location_id,
                WarehouseStockBalance.product_id == product_id,
            )
        )
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        bal = db.execute(stmt).scalar_one_or_none()
        if bal:
            if uom_id and not bal.uom_id:
                bal.uom_id = uom_id
            return bal
        bal = WarehouseStockBalance(
            organization_id=organization_id,
            business_id=business_id,
            warehouse_id=warehouse_id,
            location_id=location_id,
            product_id=product_id,
            uom_id=uom_id,
            on_hand_qty=ZERO,
            reserved_qty=ZERO,
            in_transit_in_qty=ZERO,
            quarantined_qty=ZERO,
            damaged_qty=ZERO,
            reorder_level=ZERO,
            reorder_qty=ZERO,
        )
        db.add(bal)
        db.flush()
        if for_update and db.bind is not None and db.bind.dialect.name == "postgresql":
            bal = db.execute(stmt).scalar_one()
        return bal

    @classmethod
    def _lock_balances_sorted(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        keys: list[tuple[str, str, int]],
    ) -> dict[tuple[str, str, int], WarehouseStockBalance]:
        """Acquire balance row locks in deterministic sorted tuple order to prevent deadlocks."""
        unique_keys = sorted(set(keys))
        result: dict[tuple[str, str, int], WarehouseStockBalance] = {}
        for wh_id, loc_id, prod_id in unique_keys:
            result[(wh_id, loc_id, prod_id)] = cls._get_or_create_balance(
                db,
                organization_id=organization_id,
                business_id=business_id,
                warehouse_id=wh_id,
                location_id=loc_id,
                product_id=prod_id,
                for_update=True,
            )
        return result

    @classmethod
    def _sync_aggregate_inventory(
        cls, db: Session, *, business_id: str, product_id: int, warehouse_label: str | None = None
    ) -> tuple[Decimal, Decimal, Inventory]:
        # Ensure pending ORM balance mutations are visible to the SQL SUM when autoflush=False.
        db.flush()
        inv = db.execute(
            _lock_if_pg(
                select(Inventory).where(
                    and_(Inventory.business_id == business_id, Inventory.product_id == product_id)
                ),
                db,
            )
        ).scalar_one_or_none()
        if not inv:
            inv = Inventory(
                business_id=business_id,
                product_id=product_id,
                stock_quantity=ZERO,
                reorder_threshold=Decimal("10.0000"),
                warehouse_location=warehouse_label or "Main Warehouse",
            )
            db.add(inv)
            db.flush()
        before = _q4(inv.stock_quantity)
        agg = db.execute(
            select(func.coalesce(func.sum(WarehouseStockBalance.on_hand_qty), 0)).where(
                and_(
                    WarehouseStockBalance.business_id == business_id,
                    WarehouseStockBalance.product_id == product_id,
                )
            )
        ).scalar_one()
        after = _q4(agg)
        inv.stock_quantity = after
        if warehouse_label:
            inv.warehouse_location = warehouse_label[:128]
        return before, after, inv

    @classmethod
    def _ensure_unique_reference(cls, db: Session, business_id: str, reference: str | None) -> None:
        if not reference:
            return
        dup = db.execute(
            select(InventoryMovement.id).where(
                and_(InventoryMovement.business_id == business_id, InventoryMovement.reference == reference)
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"Duplicate movement reference '{reference}' already recorded.")

    # ------------------------------------------------------------------
    # Valuation Layer Helpers (strictly non-GL, Migration 027 compliant)
    # ------------------------------------------------------------------
    @classmethod
    def _add_valuation_layer(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        warehouse_id: str,
        location_id: str | None,
        product_id: int,
        source_type: str,
        source_id: str,
        movement_id: str | None,
        currency: str,
        qty: Decimal,
        unit_cost: Decimal | None,
        valuation_date: date,
    ) -> InventoryValuationLayer:
        q = _q4(qty)
        cost = _q4(unit_cost) if unit_cost is not None else None
        val = (q * cost).quantize(Q4, rounding=ROUND_HALF_UP) if cost is not None else None
        layer = InventoryValuationLayer(
            organization_id=organization_id,
            business_id=business_id,
            warehouse_id=warehouse_id,
            location_id=location_id,
            product_id=product_id,
            source_type=source_type,
            source_id=source_id,
            movement_id=movement_id,
            currency=currency.upper(),
            valuation_method=ValuationMethod.FIFO.value,
            qty_received=q,
            qty_remaining=q,
            unit_cost=cost,
            layer_value=val,
            valuation_date=valuation_date,
            is_gl_posted=False,
        )
        db.add(layer)
        db.flush()
        return layer

    @classmethod
    def _consume_fifo_layers(
        cls,
        db: Session,
        *,
        business_id: str,
        warehouse_id: str,
        product_id: int,
        qty: Decimal,
    ) -> tuple[Decimal | None, str]:
        """Consume oldest open valuation layers FIFO. Returns (weighted_unit_cost_or_None, currency)."""
        stmt = (
            select(InventoryValuationLayer)
            .where(
                and_(
                    InventoryValuationLayer.business_id == business_id,
                    InventoryValuationLayer.warehouse_id == warehouse_id,
                    InventoryValuationLayer.product_id == product_id,
                    InventoryValuationLayer.qty_remaining > 0,
                )
            )
            .order_by(
                asc(InventoryValuationLayer.valuation_date),
                asc(InventoryValuationLayer.created_at),
                asc(InventoryValuationLayer.id),
            )
        )
        layers = list(db.execute(_lock_if_pg(stmt, db)).scalars().all())
        remaining = _q4(qty)
        total_cost = ZERO
        costed_qty = ZERO
        saw_uncosted = False
        currency = layers[0].currency if layers else "AED"
        for ly in layers:
            if remaining <= 0:
                break
            avail = _q4(ly.qty_remaining)
            take = min(avail, remaining)
            ly.qty_remaining = _q4(avail - take)
            if ly.unit_cost is None:
                saw_uncosted = True
                ly.layer_value = None
            else:
                costed_qty += take
                total_cost += (take * _q4(ly.unit_cost))
                ly.layer_value = (_q4(ly.qty_remaining) * _q4(ly.unit_cost)).quantize(Q4, rounding=ROUND_HALF_UP)
            remaining = _q4(remaining - take)
        if remaining > 0 or saw_uncosted or costed_qty == 0:
            # Never fabricate zero cost when layers are missing or uncosted
            return None, currency
        return (total_cost / costed_qty).quantize(Q4, rounding=ROUND_HALF_UP), currency

    # ------------------------------------------------------------------
    # Units of Measure & Conversions
    # ------------------------------------------------------------------
    @classmethod
    def create_uom(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: UomCreateIn,
    ) -> UnitOfMeasure:
        dup = db.execute(
            select(UnitOfMeasure.id).where(
                and_(UnitOfMeasure.business_id == business_id, UnitOfMeasure.code == payload.code)
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"UoM code '{payload.code}' already exists.")
        uom = UnitOfMeasure(
            organization_id=organization_id,
            business_id=business_id,
            code=payload.code,
            name=payload.name.strip(),
            precision_decimals=payload.precision_decimals,
            allow_fractional=payload.allow_fractional,
            is_active=True,
        )
        db.add(uom)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_UOM_CREATED", target_entity="UnitOfMeasure", target_id=uom.id,
            change_summary={"code": uom.code, "allow_fractional": uom.allow_fractional, "precision": uom.precision_decimals},
        )
        return uom

    @classmethod
    def list_uoms(cls, db: Session, *, business_id: str) -> list[UnitOfMeasure]:
        return list(
            db.execute(
                select(UnitOfMeasure).where(UnitOfMeasure.business_id == business_id).order_by(asc(UnitOfMeasure.code))
            ).scalars().all()
        )

    @classmethod
    def create_uom_conversion(
        cls, db: Session, *, organization_id: str, business_id: str, payload: UomConversionIn
    ) -> UomConversion:
        cls._get_uom(db, business_id, payload.from_uom_id)
        cls._get_uom(db, business_id, payload.to_uom_id)
        dup = db.execute(
            select(UomConversion.id).where(
                and_(
                    UomConversion.business_id == business_id,
                    UomConversion.from_uom_id == payload.from_uom_id,
                    UomConversion.to_uom_id == payload.to_uom_id,
                )
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError("Conversion between these UoMs already exists.")
        conv = UomConversion(
            organization_id=organization_id,
            business_id=business_id,
            from_uom_id=payload.from_uom_id,
            to_uom_id=payload.to_uom_id,
            factor=_q8(payload.factor),
        )
        db.add(conv)
        db.flush()
        return conv

    @classmethod
    def convert_quantity(
        cls, db: Session, *, business_id: str, from_uom_id: str, to_uom_id: str, quantity: Decimal
    ) -> dict[str, Any]:
        src = cls._get_uom(db, business_id, from_uom_id)
        dst = cls._get_uom(db, business_id, to_uom_id)
        assert src and dst
        qty_in = _quantize_for_uom(quantity, src)
        if src.id == dst.id:
            return {"from_uom": src.code, "to_uom": dst.code, "input_qty": str(qty_in), "converted_qty": str(qty_in), "factor": "1.00000000"}
        direct = db.execute(
            select(UomConversion).where(
                and_(
                    UomConversion.business_id == business_id,
                    UomConversion.from_uom_id == src.id,
                    UomConversion.to_uom_id == dst.id,
                )
            )
        ).scalar_one_or_none()
        if direct:
            factor = _q8(direct.factor)
        else:
            inverse = db.execute(
                select(UomConversion).where(
                    and_(
                        UomConversion.business_id == business_id,
                        UomConversion.from_uom_id == dst.id,
                        UomConversion.to_uom_id == src.id,
                    )
                )
            ).scalar_one_or_none()
            if not inverse:
                raise InventoryOpsError(f"No conversion configured between '{src.code}' and '{dst.code}'.")
            factor = (Decimal(1) / _q8(inverse.factor)).quantize(Q8, rounding=ROUND_HALF_UP)
        prec = dst.precision_decimals
        scale = Decimal(1) if prec == 0 else Decimal(1).scaleb(-prec)
        converted = (qty_in * factor).quantize(scale, rounding=ROUND_HALF_UP)
        return {
            "from_uom": src.code,
            "to_uom": dst.code,
            "input_qty": str(qty_in),
            "converted_qty": str(_q4(converted)),
            "factor": str(factor),
        }

    # ------------------------------------------------------------------
    # Warehouses, Locations & ACL
    # ------------------------------------------------------------------
    @classmethod
    def create_warehouse(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: WarehouseCreateIn,
    ) -> Warehouse:
        dup = db.execute(
            select(Warehouse.id).where(
                and_(Warehouse.business_id == business_id, Warehouse.code == payload.code)
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"Warehouse code '{payload.code}' already exists.")
        wh = Warehouse(
            organization_id=organization_id,
            business_id=business_id,
            code=payload.code,
            name=payload.name.strip(),
            warehouse_type=payload.warehouse_type.value,
            address=payload.address,
            timezone=payload.timezone.strip() or "UTC",
            manager_user_id=payload.manager_user_id,
            contact_email=payload.contact_email,
            contact_phone=payload.contact_phone,
            status=WarehouseStatus.ACTIVE.value,
            allow_negative_stock=payload.allow_negative_stock,
            notes=payload.notes,
        )
        db.add(wh)
        db.flush()
        # Every warehouse starts with a default active storage location to guarantee non-NULL balance uniqueness
        db.add(
            StorageLocation(
                organization_id=organization_id,
                business_id=business_id,
                warehouse_id=wh.id,
                code="DEFAULT",
                name="Default Storage Area",
                zone="MAIN",
                is_quarantine=(payload.warehouse_type.value == "QUARANTINE"),
                is_active=True,
            )
        )
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_WAREHOUSE_CREATED", target_entity="Warehouse", target_id=wh.id,
            change_summary={"code": wh.code, "type": wh.warehouse_type, "allow_negative_stock": wh.allow_negative_stock},
        )
        db.refresh(wh)
        return wh

    @classmethod
    def update_warehouse(
        cls, db: Session, *, business_id: str, warehouse_id: str,
        actor_id: str, actor_role: str, payload: WarehouseUpdateIn,
    ) -> Warehouse:
        wh = cls._get_warehouse(db, business_id, warehouse_id, for_update=True)
        data = payload.model_dump(exclude_unset=True)
        if data.get("status") == WarehouseStatus.INACTIVE and wh.status != WarehouseStatus.INACTIVE.value:
            stock_sum = _q4(
                db.execute(
                    select(func.coalesce(func.sum(WarehouseStockBalance.on_hand_qty), 0)).where(
                        and_(
                            WarehouseStockBalance.business_id == business_id,
                            WarehouseStockBalance.warehouse_id == wh.id,
                        )
                    )
                ).scalar_one()
            )
            transit_sum = _q4(
                db.execute(
                    select(func.coalesce(func.sum(WarehouseStockBalance.in_transit_in_qty), 0)).where(
                        and_(
                            WarehouseStockBalance.business_id == business_id,
                            WarehouseStockBalance.warehouse_id == wh.id,
                        )
                    )
                ).scalar_one()
            )
            active_tr = db.execute(
                select(func.count(StockTransfer.id)).where(
                    and_(
                        StockTransfer.business_id == business_id,
                        StockTransfer.status.in_(ACTIVE_TRANSFER_STATUSES),
                        or_(
                            StockTransfer.source_warehouse_id == wh.id,
                            StockTransfer.destination_warehouse_id == wh.id,
                        ),
                    )
                )
            ).scalar_one()
            active_res = db.execute(
                select(func.count(StockReservation.id)).where(
                    and_(
                        StockReservation.business_id == business_id,
                        StockReservation.warehouse_id == wh.id,
                        StockReservation.status.in_(ACTIVE_RES_STATUSES),
                    )
                )
            ).scalar_one()
            if stock_sum > 0 or transit_sum > 0 or active_tr > 0 or active_res > 0:
                raise InventoryOpsError(
                    f"Cannot deactivate warehouse '{wh.code}': unresolved stock ({stock_sum}), "
                    f"in-transit ({transit_sum}), active transfers ({active_tr}), or reservations ({active_res})."
                )
        for k, v in data.items():
            setattr(wh, k, v.value if hasattr(v, "value") else v)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_WAREHOUSE_UPDATED", target_entity="Warehouse", target_id=wh.id,
            change_summary={"code": wh.code, "fields": sorted(data.keys()), "status": wh.status},
        )
        db.flush()
        return wh

    @classmethod
    def create_location(
        cls, db: Session, *, organization_id: str, business_id: str, warehouse_id: str,
        actor_id: str, actor_role: str, payload: StorageLocationCreateIn,
    ) -> StorageLocation:
        wh = cls._get_warehouse(db, business_id, warehouse_id, active_only=True)
        dup = db.execute(
            select(StorageLocation.id).where(
                and_(StorageLocation.warehouse_id == wh.id, StorageLocation.code == payload.code)
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"Location code '{payload.code}' already exists in warehouse '{wh.code}'.")
        loc = StorageLocation(
            organization_id=organization_id,
            business_id=business_id,
            warehouse_id=wh.id,
            code=payload.code,
            name=payload.name.strip(),
            zone=payload.zone,
            aisle=payload.aisle,
            rack=payload.rack,
            shelf=payload.shelf,
            bin=payload.bin,
            capacity_qty=_q4(payload.capacity_qty) if payload.capacity_qty is not None else None,
            is_quarantine=payload.is_quarantine,
            is_active=True,
        )
        db.add(loc)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_LOCATION_CREATED", target_entity="StorageLocation", target_id=loc.id,
            change_summary={"warehouse_code": wh.code, "location_code": loc.code, "zone": loc.zone},
        )
        return loc

    @classmethod
    def update_location(
        cls, db: Session, *, business_id: str, warehouse_id: str, location_id: str,
        actor_id: str, actor_role: str, payload: StorageLocationUpdateIn,
    ) -> StorageLocation:
        loc = db.execute(
            select(StorageLocation).where(
                and_(
                    StorageLocation.id == location_id,
                    StorageLocation.warehouse_id == warehouse_id,
                    StorageLocation.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if not loc:
            raise InventoryNotFoundError("Storage location not found.")
        data = payload.model_dump(exclude_unset=True)
        if data.get("is_active") is False and loc.is_active:
            qty = _q4(
                db.execute(
                    select(func.coalesce(func.sum(WarehouseStockBalance.on_hand_qty), 0)).where(
                        WarehouseStockBalance.location_id == loc.id
                    )
                ).scalar_one()
            )
            if qty > 0:
                raise InventoryOpsError(f"Cannot deactivate location '{loc.code}' while holding {qty} on-hand units.")
        for k, v in data.items():
            setattr(loc, k, _q4(v) if k == "capacity_qty" and v is not None else v)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_LOCATION_UPDATED", target_entity="StorageLocation", target_id=loc.id,
            change_summary={"location_code": loc.code, "fields": sorted(data.keys())},
        )
        db.flush()
        return loc

    @classmethod
    def grant_warehouse_access(
        cls, db: Session, *, organization_id: str, business_id: str, warehouse_id: str,
        actor_id: str, actor_role: str, payload: WarehouseAccessGrantIn,
    ) -> WarehouseUserAccess:
        cls._get_warehouse(db, business_id, warehouse_id)
        existing = db.execute(
            select(WarehouseUserAccess).where(
                and_(
                    WarehouseUserAccess.warehouse_id == warehouse_id,
                    WarehouseUserAccess.user_id == payload.user_id,
                )
            )
        ).scalar_one_or_none()
        if existing:
            existing.access_level = payload.access_level.value
            row = existing
        else:
            row = WarehouseUserAccess(
                organization_id=organization_id,
                business_id=business_id,
                warehouse_id=warehouse_id,
                user_id=payload.user_id,
                access_level=payload.access_level.value,
            )
            db.add(row)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_WAREHOUSE_ACL_SET", target_entity="WarehouseUserAccess", target_id=row.id,
            change_summary={"warehouse_id": warehouse_id, "user_id": payload.user_id, "access_level": row.access_level},
        )
        return row

    # ------------------------------------------------------------------
    # Controlled Operational Stock Movements (NO GL Posting!)
    # ------------------------------------------------------------------
    @classmethod
    def record_operation(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: StockOperationIn,
    ) -> dict[str, Any]:
        mtype = payload.movement_type.strip().upper()
        if mtype not in ALLOWED_OP_MOVEMENTS:
            raise InventoryOpsError(f"Unsupported operational movement type '{mtype}'.")
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=payload.warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        wh = cls._get_warehouse(db, business_id, payload.warehouse_id, active_only=True)
        loc = cls._resolve_location(db, business_id, wh.id, payload.location_id)
        prod = cls._get_product(db, business_id, payload.product_id)
        uom = cls._get_uom(db, business_id, payload.uom_id)
        qty = _quantize_for_uom(payload.quantity, uom)
        cls._ensure_unique_reference(db, business_id, payload.reference)

        bal = cls._get_or_create_balance(
            db, organization_id=organization_id, business_id=business_id,
            warehouse_id=wh.id, location_id=loc.id, product_id=prod.id,
            uom_id=uom.id if uom else None, for_update=True,
        )
        unit_cost: Decimal | None = _q4(payload.unit_cost) if payload.unit_cost is not None else (
            _q4(prod.unit_cost) if prod.unit_cost is not None else None
        )
        currency = payload.currency.upper()
        default_reason = mtype

        if mtype in (MovementType.OPENING_STOCK.value, MovementType.RECEIPT.value, MovementType.RETURN.value):
            bal.on_hand_qty = _q4(bal.on_hand_qty + qty)
            if loc.is_quarantine:
                bal.quarantined_qty = _q4(bal.quarantined_qty + qty)
            if mtype == MovementType.OPENING_STOCK.value:
                default_reason = MovementReasonCode.OPENING_STOCK.value
            elif mtype == MovementType.RECEIPT.value:
                default_reason = MovementReasonCode.PURCHASE_RECEIPT.value
            else:
                default_reason = MovementReasonCode.CUSTOMER_RETURN.value
        elif mtype in (MovementType.ISSUE.value, MovementType.SUPPLIER_RETURN.value):
            if not wh.allow_negative_stock and bal.available_qty < qty:
                raise InventoryOpsError(
                    f"Insufficient available stock at {wh.code}/{loc.code}: available {bal.available_qty}, requested {qty}."
                )
            bal.on_hand_qty = _q4(bal.on_hand_qty - qty)
            fifo_cost, currency = cls._consume_fifo_layers(
                db, business_id=business_id, warehouse_id=wh.id, product_id=prod.id, qty=qty
            )
            unit_cost = fifo_cost if payload.unit_cost is None else _q4(payload.unit_cost)
            default_reason = MovementReasonCode.SALES_DISPATCH.value if mtype == MovementType.ISSUE.value else MovementReasonCode.SUPPLIER_RETURN.value
        elif mtype == MovementType.QUARANTINE.value:
            if bal.available_qty < qty:
                raise InventoryOpsError(f"Cannot quarantine {qty}; only {bal.available_qty} available.")
            bal.quarantined_qty = _q4(bal.quarantined_qty + qty)
            default_reason = MovementReasonCode.QUARANTINE_HOLD.value
        elif mtype == MovementType.QUARANTINE_RELEASE.value:
            if bal.quarantined_qty < qty:
                raise InventoryOpsError(f"Cannot release {qty}; only {bal.quarantined_qty} quarantined.")
            bal.quarantined_qty = _q4(bal.quarantined_qty - qty)
            default_reason = MovementReasonCode.QUARANTINE_RELEASE.value
        elif mtype == MovementType.DAMAGE.value:
            usable = _q4(bal.on_hand_qty - bal.damaged_qty - bal.reserved_qty)
            if usable < qty:
                raise InventoryOpsError(f"Cannot mark {qty} damaged; only {usable} unreserved non-damaged units.")
            bal.damaged_qty = _q4(bal.damaged_qty + qty)
            default_reason = MovementReasonCode.DAMAGED_GOODS.value

        bal.last_movement_at = datetime.now(UTC)
        before, after, _ = cls._sync_aggregate_inventory(
            db, business_id=business_id, product_id=prod.id, warehouse_label=wh.name
        )
        mov = InventoryMovement(
            business_id=business_id,
            product_id=prod.id,
            movement_date=payload.movement_date,
            movement_type=mtype,
            quantity=qty,
            unit_cost=unit_cost,
            reason_code=payload.reason_code or default_reason,
            stock_before=before,
            stock_after=after,
            status=MovementStatus.POSTED.value,
            reference=payload.reference,
            warehouse_id=wh.id,
            location_id=loc.id,
            uom_code=uom.code if uom else None,
            source_entity_type="STOCK_OPERATION",
            source_entity_id=wh.id,
            created_by=actor_id,
            approved_by=actor_id,
            approved_at=datetime.now(UTC),
            journal_entry_id=None,  # Strictly NO GL posting in WP-43
        )
        mov.calculate_valuation()
        db.add(mov)
        db.flush()

        if mtype in (MovementType.OPENING_STOCK.value, MovementType.RECEIPT.value, MovementType.RETURN.value):
            cls._add_valuation_layer(
                db, organization_id=organization_id, business_id=business_id,
                warehouse_id=wh.id, location_id=loc.id, product_id=prod.id,
                source_type=mtype, source_id=mov.id, movement_id=mov.id,
                currency=currency, qty=qty, unit_cost=unit_cost, valuation_date=payload.movement_date,
            )

        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"INV_{mtype}", target_entity="InventoryMovement", target_id=mov.id,
            change_summary={
                "warehouse": wh.code, "location": loc.code, "product_id": prod.id,
                "quantity": str(qty), "valuation_status": mov.valuation_status, "gl_posted": False,
            },
            rationale=payload.notes,
        )
        return {
            "movement_id": mov.id,
            "movement_type": mtype,
            "warehouse_id": wh.id,
            "location_id": loc.id,
            "product_id": prod.id,
            "quantity": str(qty),
            "on_hand_qty": str(bal.on_hand_qty),
            "available_qty": str(bal.available_qty),
            "valuation_status": mov.valuation_status,
            "gl_posted": False,
        }

    @classmethod
    def record_grn_receipt(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        warehouse_id: str,
        location_id: str | None,
        uom_id: str | None,
        product_id: int,
        quantity: Decimal,
        unit_cost: Decimal | None,
        currency: str,
        receipt_date: date,
        reference: str,
        grn_id: str,
        actor_id: str,
        actor_role: str,
    ) -> InventoryMovement:
        """Called by WP-42 ProcurementService.receive_goods for warehouse-aware GRN receipt (NO GL posting)."""
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        wh = cls._get_warehouse(db, business_id, warehouse_id, active_only=True)
        loc = cls._resolve_location(db, business_id, wh.id, location_id)
        uom = cls._get_uom(db, business_id, uom_id)
        qty = _quantize_for_uom(quantity, uom)
        bal = cls._get_or_create_balance(
            db, organization_id=organization_id, business_id=business_id,
            warehouse_id=wh.id, location_id=loc.id, product_id=product_id,
            uom_id=uom.id if uom else None, for_update=True,
        )
        bal.on_hand_qty = _q4(bal.on_hand_qty + qty)
        if loc.is_quarantine:
            bal.quarantined_qty = _q4(bal.quarantined_qty + qty)
        bal.last_movement_at = datetime.now(UTC)
        before, after, _ = cls._sync_aggregate_inventory(
            db, business_id=business_id, product_id=product_id, warehouse_label=wh.name
        )
        from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost

        prod = db.get(Product, product_id)
        cost_status = classify_unit_cost(
            unit_cost,
            getattr(prod, "cost_applicability", None) if prod else None,
            product_name=getattr(prod, "name", None) if prod else None,
        )
        norm_cost = (
            _q4(unit_cost)
            if cost_status in (CostStatus.KNOWN_COST, CostStatus.EXPLICIT_ZERO_COST) and unit_cost is not None
            else None
        )
        mov = InventoryMovement(
            business_id=business_id,
            product_id=product_id,
            movement_date=receipt_date,
            movement_type=MovementType.RECEIPT.value,
            quantity=qty,
            unit_cost=norm_cost,
            reason_code=MovementReasonCode.PURCHASE_RECEIPT.value,
            stock_before=before,
            stock_after=after,
            status=MovementStatus.POSTED.value,
            reference=reference,
            warehouse_id=wh.id,
            location_id=loc.id,
            uom_code=uom.code if uom else None,
            source_entity_type="GOODS_RECEIPT_NOTE",
            source_entity_id=grn_id,
            created_by=actor_id,
            approved_by=actor_id,
            approved_at=datetime.now(UTC),
            journal_entry_id=None,
        )
        mov.calculate_valuation()
        if cost_status == CostStatus.EXPLICIT_ZERO_COST:
            mov.valuation_status = CostStatus.EXPLICIT_ZERO_COST.value
        elif cost_status == CostStatus.NOT_APPLICABLE:
            mov.valuation_status = CostStatus.NOT_APPLICABLE.value
        db.add(mov)
        db.flush()
        cls._add_valuation_layer(
            db, organization_id=organization_id, business_id=business_id,
            warehouse_id=wh.id, location_id=loc.id, product_id=product_id,
            source_type="GRN_RECEIPT", source_id=grn_id, movement_id=mov.id,
            currency=currency, qty=qty, unit_cost=norm_cost, valuation_date=receipt_date,
        )
        return mov

    @classmethod
    def update_balance_thresholds(
        cls, db: Session, *, business_id: str, balance_id: str, payload: BalanceThresholdIn
    ) -> WarehouseStockBalance:
        bal = db.execute(
            select(WarehouseStockBalance).where(
                and_(WarehouseStockBalance.id == balance_id, WarehouseStockBalance.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not bal:
            raise InventoryNotFoundError("Stock balance not found.")
        bal.reorder_level = _q4(payload.reorder_level)
        bal.reorder_qty = _q4(payload.reorder_qty)
        db.flush()
        return bal

    # ------------------------------------------------------------------
    # Multi-Warehouse Transfers (deadlock-free sorted locking!)
    # ------------------------------------------------------------------
    @classmethod
    def create_transfer(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: TransferCreateIn,
    ) -> StockTransfer:
        num = payload.transfer_number.strip()
        dup = db.execute(
            select(StockTransfer.id).where(
                and_(StockTransfer.business_id == business_id, StockTransfer.transfer_number == num)
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"Transfer '{num}' already exists.")
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=payload.source_warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        src_wh = cls._get_warehouse(db, business_id, payload.source_warehouse_id, active_only=True)
        dst_wh = cls._get_warehouse(db, business_id, payload.destination_warehouse_id, active_only=True)

        line_objs: list[StockTransferLine] = []
        for ln in payload.lines:
            cls._get_product(db, business_id, ln.product_id)
            src_loc = cls._resolve_location(db, business_id, src_wh.id, ln.source_location_id)
            dst_loc = cls._resolve_location(db, business_id, dst_wh.id, ln.destination_location_id)
            uom = cls._get_uom(db, business_id, ln.uom_id)
            qty = _quantize_for_uom(ln.quantity_requested, uom)
            line_objs.append(
                StockTransferLine(
                    product_id=ln.product_id,
                    source_location_id=src_loc.id,
                    destination_location_id=dst_loc.id,
                    uom_id=uom.id if uom else None,
                    quantity_requested=qty,
                    currency=ln.currency.upper(),
                )
            )
        tr = StockTransfer(
            organization_id=organization_id,
            business_id=business_id,
            transfer_number=num,
            source_warehouse_id=src_wh.id,
            destination_warehouse_id=dst_wh.id,
            transfer_date=payload.transfer_date,
            expected_arrival_date=payload.expected_arrival_date,
            status=TransferStatus.DRAFT.value,
            notes=payload.notes,
            created_by=actor_id,
        )
        tr.lines = line_objs
        db.add(tr)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_TRANSFER_CREATED", target_entity="StockTransfer", target_id=tr.id,
            change_summary={"transfer_number": tr.transfer_number, "src": src_wh.code, "dst": dst_wh.code, "lines": len(tr.lines)},
        )
        return tr

    @classmethod
    def _get_transfer(cls, db: Session, business_id: str, transfer_id: str, *, for_update: bool = False) -> StockTransfer:
        stmt = select(StockTransfer).where(
            and_(StockTransfer.id == transfer_id, StockTransfer.business_id == business_id)
        )
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        tr = db.execute(stmt).scalar_one_or_none()
        if not tr:
            raise InventoryNotFoundError("Stock transfer not found.")
        return tr

    @classmethod
    def transition_transfer(
        cls, db: Session, *, business_id: str, transfer_id: str, action: str,
        actor_id: str, actor_role: str, reason: str | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> StockTransfer:
        tr = cls._get_transfer(db, business_id, transfer_id, for_update=True)
        now = datetime.now(UTC)
        if action == "submit":
            if tr.status not in (TransferStatus.DRAFT.value, TransferStatus.REJECTED.value):
                raise InventoryOpsError(f"Transfer in '{tr.status}' cannot be submitted.")
            tr.status = TransferStatus.SUBMITTED.value
            tr.submitted_by = actor_id
            tr.submitted_at = now
        elif action == "approve":
            if tr.status != TransferStatus.SUBMITTED.value:
                raise InventoryOpsError(f"Only SUBMITTED transfers can be approved (got {tr.status}).")
            cls.assert_warehouse_access(
                db, business_id=business_id, warehouse_id=tr.source_warehouse_id,
                user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.APPROVE,
            )
            if _from_universal_engine:
                is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=tr.organization_id,
                    module="INVENTORY", entity_type="STOCK_TRANSFER", entity_id=tr.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=tr.submitted_by or tr.created_by,
                    record_description=f"StockTransfer {tr.transfer_number}",
                    target_entity="StockTransfer",
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=InventoryOpsError,
                )
            if not fully_approved:
                record_financial_audit_event(
                    db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                    event_category="INV_TRANSFER_STAGE_ADVANCED", target_entity="StockTransfer",
                    target_id=tr.id, change_summary={"approval_instance_id": apv_id, "status": tr.status},
                )
                db.flush()
                return tr
            tr.status = TransferStatus.APPROVED.value
            tr.approved_by = actor_id
            tr.approved_at = now
            tr.is_self_approved = is_self
        elif action == "reject":
            if tr.status != TransferStatus.SUBMITTED.value:
                raise InventoryOpsError(f"Only SUBMITTED transfers can be rejected (got {tr.status}).")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="STOCK_TRANSFER", entity_id=tr.id,
                    action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=InventoryOpsError,
                )
            tr.status = TransferStatus.REJECTED.value
            tr.rejection_reason = (reason or "").strip()
        elif action == "cancel":
            if tr.status in (
                TransferStatus.DISPATCHED.value,
                TransferStatus.IN_TRANSIT.value,
                TransferStatus.PARTIALLY_RECEIVED.value,
                TransferStatus.RECEIVED.value,
                TransferStatus.CANCELLED.value,
            ):
                raise InventoryOpsError(f"Transfer in '{tr.status}' cannot be cancelled after dispatch.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="STOCK_TRANSFER", entity_id=tr.id,
                    action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=InventoryOpsError,
                )
            tr.status = TransferStatus.CANCELLED.value
            tr.cancellation_reason = (reason or "").strip()
        else:
            raise InventoryOpsError(f"Unsupported transfer action '{action}'.")
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"INV_TRANSFER_{action.upper()}", target_entity="StockTransfer", target_id=tr.id,
            change_summary={"transfer_number": tr.transfer_number, "status": tr.status},
            rationale=reason,
        )
        db.flush()
        return tr

    @classmethod
    def dispatch_transfer(
        cls, db: Session, *, organization_id: str, business_id: str, transfer_id: str,
        actor_id: str, actor_role: str, payload: TransferDispatchIn,
    ) -> StockTransfer:
        tr = cls._get_transfer(db, business_id, transfer_id, for_update=True)
        if tr.status != TransferStatus.APPROVED.value:
            raise InventoryOpsError(f"Transfer must be APPROVED to dispatch (got {tr.status}).")
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=tr.source_warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        src_wh = cls._get_warehouse(db, business_id, tr.source_warehouse_id, active_only=True)
        dispatch_map = {d.transfer_line_id: _q4(d.quantity_dispatched) for d in (payload.lines or [])}

        keys: list[tuple[str, str, int]] = []
        for ln in tr.lines:
            keys.append((tr.source_warehouse_id, ln.source_location_id, ln.product_id))
            keys.append((tr.destination_warehouse_id, ln.destination_location_id, ln.product_id))
        locked = cls._lock_balances_sorted(
            db, organization_id=organization_id, business_id=business_id, keys=keys
        )
        now = datetime.now(UTC)
        ref_base = payload.dispatch_reference or f"TRF-OUT:{tr.id}"
        for ln in tr.lines:
            qty = dispatch_map.get(ln.id, _q4(ln.quantity_requested))
            if qty <= 0 or qty > _q4(ln.quantity_requested):
                raise InventoryOpsError(f"Invalid dispatch quantity {qty} (requested {ln.quantity_requested}).")
            src_bal = locked[(tr.source_warehouse_id, ln.source_location_id, ln.product_id)]
            dst_bal = locked[(tr.destination_warehouse_id, ln.destination_location_id, ln.product_id)]
            if not src_wh.allow_negative_stock and src_bal.available_qty < qty:
                raise InventoryOpsError(
                    f"Insufficient available stock to dispatch product {ln.product_id}: "
                    f"available {src_bal.available_qty}, requested {qty}."
                )
            ref = f"{ref_base}:{ln.id}"
            cls._ensure_unique_reference(db, business_id, ref)
            src_bal.on_hand_qty = _q4(src_bal.on_hand_qty - qty)
            src_bal.last_movement_at = now
            # Track in-transit at destination separately — NOT in available_qty or on_hand_qty!
            dst_bal.in_transit_in_qty = _q4(dst_bal.in_transit_in_qty + qty)
            cost, cur = cls._consume_fifo_layers(
                db, business_id=business_id, warehouse_id=tr.source_warehouse_id,
                product_id=ln.product_id, qty=qty,
            )
            ln.quantity_dispatched = qty
            ln.unit_cost = cost
            ln.currency = cur
            before, after, _ = cls._sync_aggregate_inventory(db, business_id=business_id, product_id=ln.product_id)
            mov = InventoryMovement(
                business_id=business_id,
                product_id=ln.product_id,
                movement_date=payload.movement_date,
                movement_type=MovementType.TRANSFER_OUT.value,
                quantity=qty,
                unit_cost=cost,
                reason_code=MovementReasonCode.INTER_WAREHOUSE_TRANSFER.value,
                stock_before=before,
                stock_after=after,
                status=MovementStatus.POSTED.value,
                reference=ref,
                warehouse_id=tr.source_warehouse_id,
                location_id=ln.source_location_id,
                source_entity_type="STOCK_TRANSFER",
                source_entity_id=tr.id,
                created_by=actor_id,
                approved_by=tr.approved_by,
                approved_at=tr.approved_at,
                journal_entry_id=None,
            )
            mov.calculate_valuation()
            db.add(mov)
        tr.status = TransferStatus.IN_TRANSIT.value
        tr.dispatch_reference = ref_base
        tr.dispatched_by = actor_id
        tr.dispatched_at = now
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_TRANSFER_DISPATCHED", target_entity="StockTransfer", target_id=tr.id,
            change_summary={"transfer_number": tr.transfer_number, "dispatch_ref": ref_base, "gl_posted": False},
        )
        db.flush()
        return tr

    @classmethod
    def receive_transfer(
        cls, db: Session, *, organization_id: str, business_id: str, transfer_id: str,
        actor_id: str, actor_role: str, payload: TransferReceiveIn,
    ) -> StockTransfer:
        tr = cls._get_transfer(db, business_id, transfer_id, for_update=True)
        if tr.status not in (
            TransferStatus.DISPATCHED.value,
            TransferStatus.IN_TRANSIT.value,
            TransferStatus.PARTIALLY_RECEIVED.value,
        ):
            raise InventoryOpsError(f"Transfer in '{tr.status}' cannot receive goods.")
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=tr.destination_warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        dst_wh = cls._get_warehouse(db, business_id, tr.destination_warehouse_id, active_only=True)
        line_map = {ln.id: ln for ln in tr.lines}
        keys: list[tuple[str, str, int]] = []
        for entry in payload.lines:
            ln = line_map.get(entry.transfer_line_id)
            if not ln:
                raise InventoryNotFoundError(f"Transfer line '{entry.transfer_line_id}' not found.")
            keys.append((tr.destination_warehouse_id, ln.destination_location_id, ln.product_id))
        locked = cls._lock_balances_sorted(
            db, organization_id=organization_id, business_id=business_id, keys=keys
        )
        now = datetime.now(UTC)
        for entry in payload.lines:
            ln = line_map[entry.transfer_line_id]
            recv = _q4(entry.quantity_received)
            dmg = _q4(entry.quantity_damaged)
            miss = _q4(entry.quantity_missing)
            settled = _q4(ln.quantity_received + ln.quantity_damaged + ln.quantity_missing)
            outstanding = _q4(ln.quantity_dispatched - settled)
            batch_total = _q4(recv + dmg + miss)
            if batch_total > outstanding:
                raise InventoryOpsError(
                    f"Over-receipt blocked on product {ln.product_id}: {batch_total} exceeds outstanding {outstanding}."
                )
            ref = f"TRF-IN:{payload.receipt_reference}:{ln.id}"
            cls._ensure_unique_reference(db, business_id, ref)
            dst_bal = locked[(tr.destination_warehouse_id, ln.destination_location_id, ln.product_id)]
            dst_bal.in_transit_in_qty = _q4(max(ZERO, dst_bal.in_transit_in_qty - batch_total))
            phys_in = _q4(recv + dmg)
            if phys_in > 0:
                dst_bal.on_hand_qty = _q4(dst_bal.on_hand_qty + phys_in)
                dst_bal.damaged_qty = _q4(dst_bal.damaged_qty + dmg)
                dst_bal.last_movement_at = now
                before, after, _ = cls._sync_aggregate_inventory(
                    db, business_id=business_id, product_id=ln.product_id, warehouse_label=dst_wh.name
                )
                mov = InventoryMovement(
                    business_id=business_id,
                    product_id=ln.product_id,
                    movement_date=payload.movement_date,
                    movement_type=MovementType.TRANSFER_IN.value,
                    quantity=phys_in,
                    unit_cost=ln.unit_cost,
                    reason_code=MovementReasonCode.INTER_WAREHOUSE_TRANSFER.value,
                    stock_before=before,
                    stock_after=after,
                    status=MovementStatus.POSTED.value,
                    reference=ref,
                    warehouse_id=tr.destination_warehouse_id,
                    location_id=ln.destination_location_id,
                    source_entity_type="STOCK_TRANSFER",
                    source_entity_id=tr.id,
                    created_by=actor_id,
                    approved_by=tr.approved_by,
                    approved_at=tr.approved_at,
                    journal_entry_id=None,
                )
                mov.calculate_valuation()
                db.add(mov)
                db.flush()
                # Valuation continuity across warehouses!
                cls._add_valuation_layer(
                    db, organization_id=organization_id, business_id=business_id,
                    warehouse_id=tr.destination_warehouse_id, location_id=ln.destination_location_id,
                    product_id=ln.product_id, source_type="TRANSFER_IN", source_id=tr.id,
                    movement_id=mov.id, currency=ln.currency, qty=phys_in,
                    unit_cost=ln.unit_cost, valuation_date=payload.movement_date,
                )
            if miss > 0:
                before, after, _ = cls._sync_aggregate_inventory(db, business_id=business_id, product_id=ln.product_id)
                short_mov = InventoryMovement(
                    business_id=business_id,
                    product_id=ln.product_id,
                    movement_date=payload.movement_date,
                    movement_type=MovementType.ADJUSTMENT.value,
                    quantity=miss,
                    unit_cost=ln.unit_cost,
                    reason_code=MovementReasonCode.TRANSFER_SHORTAGE.value,
                    stock_before=before,
                    stock_after=after,
                    status=MovementStatus.POSTED.value,
                    reference=f"TRF-MISS:{payload.receipt_reference}:{ln.id}",
                    warehouse_id=tr.destination_warehouse_id,
                    location_id=ln.destination_location_id,
                    source_entity_type="STOCK_TRANSFER",
                    source_entity_id=tr.id,
                    created_by=actor_id,
                    journal_entry_id=None,
                )
                short_mov.calculate_valuation()
                db.add(short_mov)
            ln.quantity_received = _q4(ln.quantity_received + recv)
            ln.quantity_damaged = _q4(ln.quantity_damaged + dmg)
            ln.quantity_missing = _q4(ln.quantity_missing + miss)

        all_done = all(
            _q4(ln.quantity_received + ln.quantity_damaged + ln.quantity_missing) >= _q4(ln.quantity_dispatched)
            for ln in tr.lines
        )
        tr.status = TransferStatus.RECEIVED.value if all_done else TransferStatus.PARTIALLY_RECEIVED.value
        tr.receipt_reference = payload.receipt_reference
        tr.received_by = actor_id
        tr.received_at = now
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_TRANSFER_RECEIVED", target_entity="StockTransfer", target_id=tr.id,
            change_summary={"transfer_number": tr.transfer_number, "status": tr.status, "receipt_ref": payload.receipt_reference, "gl_posted": False},
        )
        db.flush()
        return tr

    # ------------------------------------------------------------------
    # Reservations
    # ------------------------------------------------------------------
    @classmethod
    def create_reservation(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: ReservationCreateIn,
    ) -> StockReservation:
        num = payload.reservation_number.strip()
        dup = db.execute(
            select(StockReservation.id).where(
                and_(StockReservation.business_id == business_id, StockReservation.reservation_number == num)
            )
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"Reservation '{num}' already exists.")
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=payload.warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        wh = cls._get_warehouse(db, business_id, payload.warehouse_id, active_only=True)
        loc = cls._resolve_location(db, business_id, wh.id, payload.location_id)
        prod = cls._get_product(db, business_id, payload.product_id)
        uom = cls._get_uom(db, business_id, payload.uom_id)
        qty = _quantize_for_uom(payload.quantity, uom)
        bal = cls._get_or_create_balance(
            db, organization_id=organization_id, business_id=business_id,
            warehouse_id=wh.id, location_id=loc.id, product_id=prod.id, for_update=True,
        )
        if bal.available_qty < qty:
            raise InventoryOpsError(
                f"Cannot reserve {qty} units of product {prod.id}: only {bal.available_qty} available."
            )
        bal.reserved_qty = _q4(bal.reserved_qty + qty)
        res = StockReservation(
            organization_id=organization_id,
            business_id=business_id,
            reservation_number=num,
            warehouse_id=wh.id,
            location_id=loc.id,
            product_id=prod.id,
            uom_id=uom.id if uom else None,
            quantity=qty,
            consumed_qty=ZERO,
            source_type=payload.source_type.upper(),
            source_ref=payload.source_ref,
            status=ReservationStatus.ACTIVE.value,
            expires_at=payload.expires_at,
            notes=payload.notes,
            created_by=actor_id,
        )
        db.add(res)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_RESERVATION_CREATED", target_entity="StockReservation", target_id=res.id,
            change_summary={"reservation_number": num, "quantity": str(qty), "warehouse": wh.code},
        )
        return res

    @classmethod
    def update_reservation(
        cls, db: Session, *, business_id: str, reservation_id: str,
        actor_id: str, actor_role: str, payload: ReservationUpdateIn,
    ) -> StockReservation:
        res = db.execute(
            _lock_if_pg(
                select(StockReservation).where(
                    and_(StockReservation.id == reservation_id, StockReservation.business_id == business_id)
                ),
                db,
            )
        ).scalar_one_or_none()
        if not res:
            raise InventoryNotFoundError("Reservation not found.")
        if res.status not in ACTIVE_RES_STATUSES:
            raise InventoryOpsError(f"Reservation in '{res.status}' cannot be modified.")
        if payload.quantity is not None:
            new_qty = _q4(payload.quantity)
            if new_qty < _q4(res.consumed_qty):
                raise InventoryOpsError("New reservation quantity cannot be below already consumed quantity.")
            bal = cls._get_or_create_balance(
                db, organization_id=res.organization_id, business_id=business_id,
                warehouse_id=res.warehouse_id, location_id=res.location_id, product_id=res.product_id,
                for_update=True,
            )
            delta = _q4(new_qty - _q4(res.quantity))
            if delta > 0 and bal.available_qty < delta:
                raise InventoryOpsError(f"Insufficient available stock to increase reservation by {delta}.")
            bal.reserved_qty = _q4(max(ZERO, bal.reserved_qty + delta))
            res.quantity = new_qty
        if payload.expires_at is not None:
            res.expires_at = payload.expires_at
        if payload.notes is not None:
            res.notes = payload.notes
        db.flush()
        return res

    @classmethod
    def release_reservation(
        cls, db: Session, *, business_id: str, reservation_id: str, actor_id: str, actor_role: str, cancel: bool = False
    ) -> StockReservation:
        res = db.execute(
            _lock_if_pg(
                select(StockReservation).where(
                    and_(StockReservation.id == reservation_id, StockReservation.business_id == business_id)
                ),
                db,
            )
        ).scalar_one_or_none()
        if not res:
            raise InventoryNotFoundError("Reservation not found.")
        if res.status not in ACTIVE_RES_STATUSES:
            raise InventoryOpsError(f"Reservation in '{res.status}' cannot be released.")
        rem = _q4(res.quantity - res.consumed_qty)
        bal = cls._get_or_create_balance(
            db, organization_id=res.organization_id, business_id=business_id,
            warehouse_id=res.warehouse_id, location_id=res.location_id, product_id=res.product_id,
            for_update=True,
        )
        bal.reserved_qty = _q4(max(ZERO, bal.reserved_qty - rem))
        res.status = ReservationStatus.CANCELLED.value if cancel else ReservationStatus.RELEASED.value
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_RESERVATION_RELEASED", target_entity="StockReservation", target_id=res.id,
            change_summary={"reservation_number": res.reservation_number, "released_qty": str(rem), "status": res.status},
        )
        db.flush()
        return res

    @classmethod
    def consume_reservation(
        cls, db: Session, *, business_id: str, reservation_id: str,
        actor_id: str, actor_role: str, qty: Decimal, movement_date: date, reference: str | None = None,
    ) -> StockReservation:
        res = db.execute(
            _lock_if_pg(
                select(StockReservation).where(
                    and_(StockReservation.id == reservation_id, StockReservation.business_id == business_id)
                ),
                db,
            )
        ).scalar_one_or_none()
        if not res:
            raise InventoryNotFoundError("Reservation not found.")
        if res.status not in ACTIVE_RES_STATUSES:
            raise InventoryOpsError(f"Reservation in '{res.status}' cannot be consumed.")
        q = _q4(qty)
        rem = _q4(res.quantity - res.consumed_qty)
        if q > rem:
            raise InventoryOpsError(f"Cannot consume {q}; only {rem} remaining on reservation.")
        ref = reference or f"RES-ISSUE:{res.id}:{res.consumed_qty + q}"
        cls._ensure_unique_reference(db, business_id, ref)
        bal = cls._get_or_create_balance(
            db, organization_id=res.organization_id, business_id=business_id,
            warehouse_id=res.warehouse_id, location_id=res.location_id, product_id=res.product_id,
            for_update=True,
        )
        bal.reserved_qty = _q4(max(ZERO, bal.reserved_qty - q))
        bal.on_hand_qty = _q4(bal.on_hand_qty - q)
        bal.last_movement_at = datetime.now(UTC)
        cost, _cur = cls._consume_fifo_layers(
            db, business_id=business_id, warehouse_id=res.warehouse_id, product_id=res.product_id, qty=q
        )
        res.consumed_qty = _q4(res.consumed_qty + q)
        res.status = ReservationStatus.CONSUMED.value if res.consumed_qty >= res.quantity else ReservationStatus.PARTIAL.value
        before, after, _ = cls._sync_aggregate_inventory(db, business_id=business_id, product_id=res.product_id)
        mov = InventoryMovement(
            business_id=business_id,
            product_id=res.product_id,
            movement_date=movement_date,
            movement_type=MovementType.ISSUE.value,
            quantity=q,
            unit_cost=cost,
            reason_code=MovementReasonCode.SALES_DISPATCH.value,
            stock_before=before,
            stock_after=after,
            status=MovementStatus.POSTED.value,
            reference=ref,
            warehouse_id=res.warehouse_id,
            location_id=res.location_id,
            source_entity_type="STOCK_RESERVATION",
            source_entity_id=res.id,
            created_by=actor_id,
            journal_entry_id=None,
        )
        mov.calculate_valuation()
        db.add(mov)
        db.flush()
        return res

    # ------------------------------------------------------------------
    # Stock Counts & Maker/Checker Adjustments
    # ------------------------------------------------------------------
    @classmethod
    def create_stock_count(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: StockCountCreateIn,
    ) -> StockCount:
        num = payload.count_number.strip()
        dup = db.execute(
            select(StockCount.id).where(and_(StockCount.business_id == business_id, StockCount.count_number == num))
        ).scalar_one_or_none()
        if dup:
            raise InventoryConflictError(f"Stock count '{num}' already exists.")
        wh = cls._get_warehouse(db, business_id, payload.warehouse_id, active_only=True)
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=wh.id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.OPERATE,
        )
        sc = StockCount(
            organization_id=organization_id,
            business_id=business_id,
            count_number=num,
            warehouse_id=wh.id,
            count_type=payload.count_type.value,
            count_date=payload.count_date,
            status=StockCountStatus.DRAFT.value,
            notes=payload.notes,
            created_by=actor_id,
        )
        lines: list[StockCountLine] = []
        for ln in payload.lines:
            cls._get_product(db, business_id, ln.product_id)
            loc = cls._resolve_location(db, business_id, wh.id, ln.location_id)
            bal = cls._get_or_create_balance(
                db, organization_id=organization_id, business_id=business_id,
                warehouse_id=wh.id, location_id=loc.id, product_id=ln.product_id,
            )
            exp = _q4(bal.on_hand_qty)
            cnt = _q4(ln.counted_qty) if ln.counted_qty is not None else None
            var = _q4(cnt - exp) if cnt is not None else None
            lines.append(
                StockCountLine(
                    location_id=loc.id,
                    product_id=ln.product_id,
                    expected_qty=exp,
                    counted_qty=cnt,
                    variance_qty=var,
                    reason_code=ln.reason_code,
                    notes=ln.notes,
                )
            )
        sc.lines = lines
        db.add(sc)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_COUNT_CREATED", target_entity="StockCount", target_id=sc.id,
            change_summary={"count_number": num, "warehouse": wh.code, "type": sc.count_type, "lines": len(sc.lines)},
        )
        return sc

    @classmethod
    def record_count_entries(
        cls, db: Session, *, business_id: str, count_id: str, entries: list[StockCountEntryIn]
    ) -> StockCount:
        sc = db.execute(
            _lock_if_pg(select(StockCount).where(and_(StockCount.id == count_id, StockCount.business_id == business_id)), db)
        ).scalar_one_or_none()
        if not sc:
            raise InventoryNotFoundError("Stock count not found.")
        if sc.status not in (StockCountStatus.DRAFT.value, StockCountStatus.IN_PROGRESS.value):
            raise InventoryOpsError(f"Stock count in '{sc.status}' cannot be edited.")
        line_map = {ln.id: ln for ln in sc.lines}
        for e in entries:
            ln = line_map.get(e.line_id)
            if not ln:
                raise InventoryNotFoundError(f"Count line '{e.line_id}' not found.")
            ln.counted_qty = _q4(e.counted_qty)
            ln.variance_qty = _q4(ln.counted_qty - _q4(ln.expected_qty))
            if e.reason_code is not None:
                ln.reason_code = e.reason_code
            if e.notes is not None:
                ln.notes = e.notes
        sc.status = StockCountStatus.IN_PROGRESS.value
        db.flush()
        return sc

    @classmethod
    def submit_stock_count(cls, db: Session, *, business_id: str, count_id: str, actor_id: str, actor_role: str) -> StockCount:
        sc = db.execute(
            _lock_if_pg(select(StockCount).where(and_(StockCount.id == count_id, StockCount.business_id == business_id)), db)
        ).scalar_one_or_none()
        if not sc:
            raise InventoryNotFoundError("Stock count not found.")
        if sc.status not in (StockCountStatus.DRAFT.value, StockCountStatus.IN_PROGRESS.value):
            raise InventoryOpsError(f"Stock count in '{sc.status}' cannot be submitted.")
        if any(ln.counted_qty is None for ln in sc.lines):
            raise InventoryOpsError("All count lines must have a counted quantity before submitting.")
        sc.status = StockCountStatus.SUBMITTED.value
        sc.submitted_by = actor_id
        sc.submitted_at = datetime.now(UTC)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_COUNT_SUBMITTED", target_entity="StockCount", target_id=sc.id,
            change_summary={"count_number": sc.count_number},
        )
        db.flush()
        return sc

    @classmethod
    def approve_stock_count(
        cls, db: Session, *, business_id: str, count_id: str,
        actor_id: str, actor_role: str, emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> StockCount:
        sc = db.execute(
            _lock_if_pg(select(StockCount).where(and_(StockCount.id == count_id, StockCount.business_id == business_id)), db)
        ).scalar_one_or_none()
        if not sc:
            raise InventoryNotFoundError("Stock count not found.")
        if sc.status != StockCountStatus.SUBMITTED.value:
            raise InventoryOpsError(f"Only SUBMITTED stock counts can be approved (got {sc.status}).")
        cls.assert_warehouse_access(
            db, business_id=business_id, warehouse_id=sc.warehouse_id,
            user_id=actor_id, actor_role=actor_role, required=WarehouseAccessLevel.APPROVE,
        )
        if _from_universal_engine:
            is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                db, business_id=business_id, organization_id=sc.organization_id,
                module="INVENTORY", entity_type="STOCK_ADJUSTMENT", entity_id=sc.id,
                actor_id=actor_id, actor_role=actor_role,
                record_created_by=sc.submitted_by or sc.created_by,
                record_description=f"StockCount {sc.count_number}",
                target_entity="StockCount",
                allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                error_cls=InventoryOpsError,
            )
        if not fully_approved:
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="INV_COUNT_STAGE_ADVANCED", target_entity="StockCount",
                target_id=sc.id, change_summary={"approval_instance_id": apv_id, "status": sc.status},
            )
            db.flush()
            return sc
        keys = [(sc.warehouse_id, ln.location_id, ln.product_id) for ln in sc.lines]
        locked = cls._lock_balances_sorted(
            db, organization_id=sc.organization_id, business_id=business_id, keys=keys
        )
        now = datetime.now(UTC)
        adjustments = 0
        for ln in sc.lines:
            var = _q4(ln.variance_qty or ZERO)
            if var == 0:
                continue
            bal = locked[(sc.warehouse_id, ln.location_id, ln.product_id)]
            bal.on_hand_qty = _q4(bal.on_hand_qty + var)
            if bal.on_hand_qty < 0:
                raise InventoryOpsError(
                    f"Stock count adjustment would result in negative stock for product {ln.product_id}."
                )
            bal.last_movement_at = now
            qty = abs(var)
            prod = cls._get_product(db, business_id, ln.product_id)
            if var > 0:
                cost = _q4(prod.unit_cost) if prod.unit_cost is not None else None
                reason = ln.reason_code or MovementReasonCode.STOCKTAKE_GAIN.value
                cur = "AED"
            else:
                cost, cur = cls._consume_fifo_layers(
                    db, business_id=business_id, warehouse_id=sc.warehouse_id,
                    product_id=ln.product_id, qty=qty,
                )
                reason = ln.reason_code or MovementReasonCode.STOCKTAKE_LOSS.value
            before, after, _ = cls._sync_aggregate_inventory(db, business_id=business_id, product_id=ln.product_id)
            mov = InventoryMovement(
                business_id=business_id,
                product_id=ln.product_id,
                movement_date=sc.count_date,
                movement_type=MovementType.ADJUSTMENT.value,
                quantity=qty,
                unit_cost=cost,
                reason_code=reason,
                stock_before=before,
                stock_after=after,
                status=MovementStatus.POSTED.value,
                reference=f"CNT:{sc.count_number}:{ln.id}",
                warehouse_id=sc.warehouse_id,
                location_id=ln.location_id,
                source_entity_type="STOCK_COUNT",
                source_entity_id=sc.id,
                created_by=sc.created_by,
                approved_by=actor_id,
                approved_at=now,
                is_self_approved=is_self,
                journal_entry_id=None,  # Strictly NO GL posting
            )
            mov.calculate_valuation()
            db.add(mov)
            db.flush()
            ln.adjustment_movement_id = mov.id
            if var > 0:
                cls._add_valuation_layer(
                    db, organization_id=sc.organization_id, business_id=business_id,
                    warehouse_id=sc.warehouse_id, location_id=ln.location_id,
                    product_id=ln.product_id, source_type="ADJUSTMENT_GAIN", source_id=sc.id,
                    movement_id=mov.id, currency=cur, qty=qty, unit_cost=cost, valuation_date=sc.count_date,
                )
            adjustments += 1
        sc.status = StockCountStatus.APPROVED.value
        sc.approved_by = actor_id
        sc.approved_at = now
        sc.is_self_approved = is_self
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_COUNT_APPROVED", target_entity="StockCount", target_id=sc.id,
            change_summary={"count_number": sc.count_number, "adjustments_posted": adjustments, "gl_posted": False},
        )
        db.flush()
        return sc

    @classmethod
    def reject_stock_count(
        cls, db: Session, *, business_id: str, count_id: str, actor_id: str, actor_role: str, reason: str,
        _from_universal_engine: bool = False,
    ) -> StockCount:
        sc = db.execute(
            _lock_if_pg(select(StockCount).where(and_(StockCount.id == count_id, StockCount.business_id == business_id)), db)
        ).scalar_one_or_none()
        if not sc:
            raise InventoryNotFoundError("Stock count not found.")
        if sc.status != StockCountStatus.SUBMITTED.value:
            raise InventoryOpsError(f"Only SUBMITTED stock counts can be rejected (got {sc.status}).")
        if not _from_universal_engine:
            from app.services.approval_module_bridge import sync_module_negative_decision

            sync_module_negative_decision(
                db, business_id=business_id, entity_type="STOCK_ADJUSTMENT", entity_id=sc.id,
                action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                error_cls=InventoryOpsError,
            )
        sc.status = StockCountStatus.REJECTED.value
        sc.rejection_reason = reason.strip()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="INV_COUNT_REJECTED", target_entity="StockCount", target_id=sc.id,
            change_summary={"count_number": sc.count_number},
            rationale=sc.rejection_reason,
        )
        db.flush()
        return sc

    # ------------------------------------------------------------------
    # Valuation & BI Summary (strictly currency-separated, non-GL)
    # ------------------------------------------------------------------
    @classmethod
    def get_valuation_summary(
        cls, db: Session, *, business_id: str, method: ValuationMethod = ValuationMethod.FIFO, as_of_date: date | None = None
    ) -> ValuationSummaryOut:
        ref = as_of_date or datetime.now(UTC).date()
        wh_map = {w.id: w for w in db.execute(select(Warehouse).where(Warehouse.business_id == business_id)).scalars()}
        layers = list(
            db.execute(
                select(InventoryValuationLayer).where(
                    and_(
                        InventoryValuationLayer.business_id == business_id,
                        InventoryValuationLayer.qty_remaining > 0,
                        InventoryValuationLayer.valuation_date <= ref,
                    )
                )
            ).scalars().all()
        )
        by_cur: dict[str, dict[str, Any]] = {}
        by_wh: dict[tuple[str, str], dict[str, Any]] = {}
        known_skus: set[int] = set()
        zero_skus: set[int] = set()
        na_skus: set[int] = set()
        uncosted_skus: set[int] = set()
        uncosted_qty = ZERO
        prod_meta = {
            pid: (app_val, p_name)
            for pid, app_val, p_name in db.execute(
                select(Product.id, Product.cost_applicability, Product.name).where(Product.business_id == business_id)
            ).all()
        }
        from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost

        for ly in layers:
            rem = _q4(ly.qty_remaining)
            cur = ly.currency
            c_bucket = by_cur.setdefault(cur, {"currency": cur, "costed_qty": ZERO, "costed_value": ZERO, "uncosted_qty": ZERO, "explicit_zero_qty": ZERO, "not_applicable_qty": ZERO})
            w_bucket = by_wh.setdefault(
                (ly.warehouse_id, cur),
                {
                    "warehouse_id": ly.warehouse_id,
                    "warehouse_code": wh_map[ly.warehouse_id].code if ly.warehouse_id in wh_map else ly.warehouse_id,
                    "warehouse_name": wh_map[ly.warehouse_id].name if ly.warehouse_id in wh_map else ly.warehouse_id,
                    "currency": cur,
                    "costed_qty": ZERO,
                    "costed_value": ZERO,
                    "uncosted_qty": ZERO,
                    "explicit_zero_qty": ZERO,
                    "not_applicable_qty": ZERO,
                },
            )
            p_app, p_name = prod_meta.get(ly.product_id, (None, None))
            c_status = classify_unit_cost(ly.unit_cost, p_app, product_name=p_name)
            if c_status == CostStatus.NOT_APPLICABLE:
                c_bucket["not_applicable_qty"] += rem
                w_bucket["not_applicable_qty"] += rem
                na_skus.add(ly.product_id)
            elif c_status == CostStatus.UNKNOWN_COST:
                c_bucket["uncosted_qty"] += rem
                w_bucket["uncosted_qty"] += rem
                uncosted_qty += rem
                uncosted_skus.add(ly.product_id)
            elif c_status == CostStatus.EXPLICIT_ZERO_COST:
                c_bucket["costed_qty"] += rem
                c_bucket["explicit_zero_qty"] += rem
                w_bucket["costed_qty"] += rem
                w_bucket["explicit_zero_qty"] += rem
                zero_skus.add(ly.product_id)
            else:
                val = (rem * _q4(ly.unit_cost)).quantize(Q4, rounding=ROUND_HALF_UP)
                c_bucket["costed_qty"] += rem
                c_bucket["costed_value"] += val
                w_bucket["costed_qty"] += rem
                w_bucket["costed_value"] += val
                known_skus.add(ly.product_id)
        totals_out = []
        for cur, b in sorted(by_cur.items()):
            avg_cost = (b["costed_value"] / b["costed_qty"]).quantize(Q4, rounding=ROUND_HALF_UP) if b["costed_qty"] > 0 else None
            totals_out.append({
                "currency": cur,
                "costed_qty": str(_q4(b["costed_qty"])),
                "total_value": str(_q4(b["costed_value"])) if b["costed_qty"] > 0 else None,
                "weighted_avg_unit_cost": str(avg_cost) if avg_cost is not None else None,
                "uncosted_qty": str(_q4(b["uncosted_qty"])),
                "explicit_zero_qty": str(_q4(b["explicit_zero_qty"])),
                "not_applicable_qty": str(_q4(b["not_applicable_qty"])),
                "valuation_complete": b["uncosted_qty"] == 0,
                "valuation_method": method.value,
                "is_gl_posted": False,
            })
        wh_out = []
        for (_, _), b in sorted(by_wh.items()):
            avg_cost = (b["costed_value"] / b["costed_qty"]).quantize(Q4, rounding=ROUND_HALF_UP) if b["costed_qty"] > 0 else None
            wh_out.append({
                "warehouse_id": b["warehouse_id"],
                "warehouse_code": b["warehouse_code"],
                "warehouse_name": b["warehouse_name"],
                "currency": b["currency"],
                "costed_qty": str(_q4(b["costed_qty"])),
                "total_value": str(_q4(b["costed_value"])) if b["costed_qty"] > 0 else None,
                "weighted_avg_unit_cost": str(avg_cost) if avg_cost is not None else None,
                "uncosted_qty": str(_q4(b["uncosted_qty"])),
                "explicit_zero_qty": str(_q4(b["explicit_zero_qty"])),
                "not_applicable_qty": str(_q4(b["not_applicable_qty"])),
                "valuation_complete": b["uncosted_qty"] == 0,
            })
        val_warnings: list[str] = []
        if uncosted_skus:
            val_warnings.append(
                f"Incomplete valuation: {len(uncosted_skus)} SKU(s) ({_q4(uncosted_qty)} units) "
                "have UNKNOWN_COST (NULL unit_cost) and are excluded rather than coerced to zero."
            )
        if zero_skus:
            val_warnings.append(
                f"{len(zero_skus)} SKU(s) carry EXPLICIT_ZERO_COST (0.0000)."
            )
        return ValuationSummaryOut(
            business_id=business_id,
            valuation_method=method,
            as_of_date=ref,
            totals_by_currency=totals_out,
            by_warehouse=wh_out,
            uncosted_sku_count=len(uncosted_skus),
            uncosted_total_qty=str(_q4(uncosted_qty)),
            known_cost_sku_count=len(known_skus),
            explicit_zero_cost_sku_count=len(zero_skus),
            not_applicable_sku_count=len(na_skus),
            valuation_complete=len(uncosted_skus) == 0,
            warnings=val_warnings,
            is_gl_posted=False,
        )

    @classmethod
    def get_bi_summary(cls, db: Session, *, business_id: str, as_of_date: date | None = None) -> InventoryBiSummaryOut:
        ref = as_of_date or datetime.now(UTC).date()
        whs = list(db.execute(select(Warehouse).where(Warehouse.business_id == business_id)).scalars().all())
        wh_map = {w.id: w for w in whs}
        bals = list(
            db.execute(select(WarehouseStockBalance).where(WarehouseStockBalance.business_id == business_id)).scalars().all()
        )
        prod_map = {p.id: p for p in db.execute(select(Product).where(Product.business_id == business_id)).scalars()}
        tot_oh = tot_res = tot_tr = tot_q = tot_dmg = tot_av = ZERO
        low_items: list[dict[str, Any]] = []
        oos = 0
        skus: set[int] = set()
        wh_agg: dict[str, dict[str, Any]] = {
            w.id: {
                "warehouse_id": w.id, "code": w.code, "name": w.name, "status": w.status,
                "on_hand": ZERO, "reserved": ZERO, "in_transit": ZERO, "available": ZERO,
            }
            for w in whs
        }
        for b in bals:
            skus.add(b.product_id)
            oh, rs, tr, qr, dm = _q4(b.on_hand_qty), _q4(b.reserved_qty), _q4(b.in_transit_in_qty), _q4(b.quarantined_qty), _q4(b.damaged_qty)
            av = _q4(oh - rs - qr - dm)
            tot_oh += oh
            tot_res += rs
            tot_tr += tr
            tot_q += qr
            tot_dmg += dm
            tot_av += av
            if b.warehouse_id in wh_agg:
                wh_agg[b.warehouse_id]["on_hand"] += oh
                wh_agg[b.warehouse_id]["reserved"] += rs
                wh_agg[b.warehouse_id]["in_transit"] += tr
                wh_agg[b.warehouse_id]["available"] += av
            if oh <= 0:
                oos += 1
            if b.reorder_level > 0 and av <= _q4(b.reorder_level):
                p = prod_map.get(b.product_id)
                low_items.append({
                    "warehouse_code": wh_map[b.warehouse_id].code if b.warehouse_id in wh_map else b.warehouse_id,
                    "product_id": b.product_id,
                    "sku": p.sku if p else str(b.product_id),
                    "name": p.name if p else "",
                    "available_qty": str(av),
                    "reorder_level": str(_q4(b.reorder_level)),
                    "reorder_qty": str(_q4(b.reorder_qty)),
                })
        pend_tr = db.execute(
            select(func.count(StockTransfer.id)).where(
                and_(StockTransfer.business_id == business_id, StockTransfer.status.in_(ACTIVE_TRANSFER_STATUSES))
            )
        ).scalar_one()
        open_cnt = db.execute(
            select(func.count(StockCount.id)).where(
                and_(
                    StockCount.business_id == business_id,
                    StockCount.status.in_((StockCountStatus.DRAFT.value, StockCountStatus.IN_PROGRESS.value, StockCountStatus.SUBMITTED.value)),
                )
            )
        ).scalar_one()
        gl_posted_cnt = db.execute(
            select(func.count(InventoryMovement.id)).where(
                and_(
                    InventoryMovement.business_id == business_id,
                    InventoryMovement.journal_entry_id.is_not(None),
                )
            )
        ).scalar_one()
        val_sum = cls.get_valuation_summary(db, business_id=business_id, method=ValuationMethod.FIFO, as_of_date=ref)
        return InventoryBiSummaryOut(
            business_id=business_id,
            as_of_date=ref,
            active_warehouse_count=sum(1 for w in whs if w.status == WarehouseStatus.ACTIVE.value),
            tracked_sku_count=len(skus),
            total_on_hand_qty=str(_q4(tot_oh)),
            total_reserved_qty=str(_q4(tot_res)),
            total_in_transit_qty=str(_q4(tot_tr)),
            total_quarantined_qty=str(_q4(tot_q)),
            total_damaged_qty=str(_q4(tot_dmg)),
            total_available_qty=str(_q4(tot_av)),
            low_stock_alert_count=len(low_items),
            out_of_stock_count=oos,
            pending_transfer_count=pend_tr,
            open_stock_count_count=open_cnt,
            valuation_by_currency=val_sum.totals_by_currency,
            by_warehouse=[
                {
                    "warehouse_id": v["warehouse_id"],
                    "code": v["code"],
                    "name": v["name"],
                    "status": v["status"],
                    "on_hand_qty": str(_q4(v["on_hand"])),
                    "reserved_qty": str(_q4(v["reserved"])),
                    "in_transit_qty": str(_q4(v["in_transit"])),
                    "available_qty": str(_q4(v["available"])),
                }
                for v in wh_agg.values()
            ],
            low_stock_items=low_items,
            gl_posted_movement_count=gl_posted_cnt,
        )
