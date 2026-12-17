"""FastAPI endpoints for Commercial & Purchasing Workflows (WP-4E)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.auth import (
    FinanceAuthContext,
    require_finance_approver,
    require_finance_operator,
    require_finance_read,
)
from app.core.database import get_db
from app.models.finance.commercial import (
    CustomerQuotation,
    GoodsReceiptNote,
    PurchaseOrder,
    SalesOrder,
)
from app.services.finance.commercial_service import (
    CommercialError,
    CommercialNotFoundError,
    CommercialService,
)
from app.services.finance.maker_checker_service import MakerCheckerViolationError

router = APIRouter(dependencies=[Depends(require_finance_read)])


class CommercialLineIn(BaseModel):
    product_id: int | None = None
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("0.0000"), ge=0)


class QuotationCreateIn(BaseModel):
    customer_id: int
    quotation_number: str = Field(..., min_length=1, max_length=64)
    quotation_date: date
    valid_until: date
    currency: str = "AED"
    notes: str | None = None
    lines: list[CommercialLineIn] = Field(..., min_length=1)


class QuotationUpdateIn(BaseModel):
    customer_id: int | None = None
    quotation_date: date | None = None
    valid_until: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = None
    lines: list[CommercialLineIn] | None = Field(default=None, min_length=1)


class ConvertQuotationToSOIn(BaseModel):
    order_number: str = Field(..., min_length=1, max_length=64)
    order_date: date
    expected_delivery_date: date | None = None


class SalesOrderCreateIn(BaseModel):
    customer_id: int
    order_number: str = Field(..., min_length=1, max_length=64)
    order_date: date
    expected_delivery_date: date | None = None
    currency: str = "AED"
    notes: str | None = None
    lines: list[CommercialLineIn] = Field(..., min_length=1)


class ConvertSOToInvoiceIn(BaseModel):
    invoice_number: str = Field(..., min_length=1, max_length=64)
    invoice_date: date
    due_date: date


class PurchaseOrderCreateIn(BaseModel):
    supplier_id: str = Field(..., min_length=1)
    po_number: str = Field(..., min_length=1, max_length=64)
    order_date: date
    expected_date: date | None = None
    currency: str = "AED"
    notes: str | None = None
    lines: list[CommercialLineIn] = Field(..., min_length=1)


class GRNLineIn(BaseModel):
    po_line_id: str = Field(..., min_length=1)
    quantity_received: Decimal = Field(..., gt=0)


class GRNCreateIn(BaseModel):
    grn_number: str = Field(..., min_length=1, max_length=64)
    receipt_date: date
    notes: str | None = None
    allow_over_receipt: bool = False
    lines: list[GRNLineIn] = Field(..., min_length=1)


class ConvertPOToBillIn(BaseModel):
    bill_number: str = Field(..., min_length=1, max_length=64)
    bill_date: date
    due_date: date
    tax_policy_reference: str | None = None


def _serialize_quotation(q: CustomerQuotation) -> dict[str, Any]:
    return {
        "id": q.id,
        "business_id": q.business_id,
        "customer_id": q.customer_id,
        "quotation_number": q.quotation_number,
        "quotation_date": q.quotation_date.isoformat(),
        "valid_until": q.valid_until.isoformat(),
        "currency": q.currency,
        "status": q.status,
        "subtotal": str(q.subtotal),
        "tax_amount": str(q.tax_amount),
        "total_amount": str(q.total_amount),
        "notes": q.notes,
        "converted_sales_order_id": q.converted_sales_order_id,
        "lines": [
            {
                "id": ln.id,
                "product_id": ln.product_id,
                "description": ln.description,
                "quantity": str(ln.quantity),
                "unit_price": str(ln.unit_price),
                "tax_rate": str(ln.tax_rate),
                "line_total": str(ln.line_total),
            }
            for ln in q.lines
        ],
    }


def _serialize_so(so: SalesOrder) -> dict[str, Any]:
    return {
        "id": so.id,
        "business_id": so.business_id,
        "customer_id": so.customer_id,
        "order_number": so.order_number,
        "order_date": so.order_date.isoformat(),
        "currency": so.currency,
        "status": so.status,
        "source_quotation_id": so.source_quotation_id,
        "converted_invoice_id": so.converted_invoice_id,
        "subtotal": str(so.subtotal),
        "tax_amount": str(so.tax_amount),
        "total_amount": str(so.total_amount),
        "lines": [
            {
                "id": ln.id,
                "product_id": ln.product_id,
                "description": ln.description,
                "quantity": str(ln.quantity),
                "unit_price": str(ln.unit_price),
                "tax_rate": str(ln.tax_rate),
                "line_total": str(ln.line_total),
            }
            for ln in so.lines
        ],
    }


def _serialize_po(po: PurchaseOrder) -> dict[str, Any]:
    return {
        "id": po.id,
        "business_id": po.business_id,
        "supplier_id": po.supplier_id,
        "po_number": po.po_number,
        "order_date": po.order_date.isoformat(),
        "currency": po.currency,
        "status": po.status,
        "converted_bill_id": po.converted_bill_id,
        "subtotal": str(po.subtotal),
        "tax_amount": str(po.tax_amount),
        "total_amount": str(po.total_amount),
        "lines": [
            {
                "id": ln.id,
                "product_id": ln.product_id,
                "description": ln.description,
                "quantity_ordered": str(ln.quantity_ordered),
                "quantity_received": str(ln.quantity_received),
                "unit_price": str(ln.unit_price),
                "tax_rate": str(ln.tax_rate),
                "line_total": str(ln.line_total),
            }
            for ln in po.lines
        ],
    }


def _serialize_grn(grn: GoodsReceiptNote) -> dict[str, Any]:
    return {
        "id": grn.id,
        "business_id": grn.business_id,
        "purchase_order_id": grn.purchase_order_id,
        "supplier_id": grn.supplier_id,
        "grn_number": grn.grn_number,
        "receipt_date": grn.receipt_date.isoformat(),
        "status": grn.status,
        "linked_bill_id": grn.linked_bill_id,
        "lines": [
            {
                "id": ln.id,
                "po_line_id": ln.po_line_id,
                "description": ln.description,
                "quantity_received": str(ln.quantity_received),
                "unit_price": str(ln.unit_price),
            }
            for ln in grn.lines
        ],
    }


@router.get("/{business_id}/quotations")
def list_quotations(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = db.execute(
        select(CustomerQuotation)
        .where(CustomerQuotation.business_id == business_id)
        .order_by(desc(CustomerQuotation.quotation_date), desc(CustomerQuotation.created_at))
    ).scalars().all()
    return [_serialize_quotation(r) for r in rows]


@router.post("/{business_id}/quotations", status_code=status.HTTP_201_CREATED)
def create_quotation(
    business_id: str,
    payload: QuotationCreateIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        q = CommercialService.create_quotation(
            db,
            business_id,
            customer_id=payload.customer_id,
            quotation_number=payload.quotation_number,
            quotation_date=payload.quotation_date,
            valid_until=payload.valid_until,
            currency=payload.currency,
            lines_data=[ln.model_dump() for ln in payload.lines],
            notes=payload.notes,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_quotation(q)
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{business_id}/quotations/{quotation_id}")
def update_quotation(
    business_id: str,
    quotation_id: str,
    payload: QuotationUpdateIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        fields_set = payload.model_fields_set
        q = CommercialService.update_quotation(
            db,
            business_id,
            quotation_id,
            customer_id=payload.customer_id if "customer_id" in fields_set else None,
            quotation_date=payload.quotation_date if "quotation_date" in fields_set else None,
            valid_until=payload.valid_until if "valid_until" in fields_set else None,
            currency=payload.currency if "currency" in fields_set else None,
            notes=payload.notes if "notes" in fields_set else None,
            update_notes="notes" in fields_set,
            lines_data=[ln.model_dump() for ln in payload.lines] if payload.lines is not None else None,
            updated_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_quotation(q)
    except CommercialNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/quotations/{quotation_id}/approve")
def approve_quotation(
    business_id: str,
    quotation_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        q = CommercialService.approve_quotation(
            db, business_id, quotation_id, approved_by=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        return _serialize_quotation(q)
    except MakerCheckerViolationError as e:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(e))
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/quotations/{quotation_id}/accept")
def accept_quotation(
    business_id: str,
    quotation_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        q = CommercialService.accept_quotation(
            db, business_id, quotation_id, actor_id=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        return _serialize_quotation(q)
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/quotations/{quotation_id}/convert-to-sales-order", status_code=status.HTTP_201_CREATED)
def convert_quotation_to_sales_order(
    business_id: str,
    quotation_id: str,
    payload: ConvertQuotationToSOIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        so = CommercialService.convert_quotation_to_sales_order(
            db,
            business_id,
            quotation_id,
            order_number=payload.order_number,
            order_date=payload.order_date,
            expected_delivery_date=payload.expected_delivery_date,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_so(so)
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/sales-orders")
def list_sales_orders(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = db.execute(
        select(SalesOrder)
        .where(SalesOrder.business_id == business_id)
        .order_by(desc(SalesOrder.order_date), desc(SalesOrder.created_at))
    ).scalars().all()
    return [_serialize_so(r) for r in rows]


@router.post("/{business_id}/sales-orders", status_code=status.HTTP_201_CREATED)
def create_sales_order(
    business_id: str,
    payload: SalesOrderCreateIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        so = CommercialService.create_sales_order(
            db,
            business_id,
            customer_id=payload.customer_id,
            order_number=payload.order_number,
            order_date=payload.order_date,
            expected_delivery_date=payload.expected_delivery_date,
            currency=payload.currency,
            lines_data=[ln.model_dump() for ln in payload.lines],
            notes=payload.notes,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_so(so)
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/sales-orders/{sales_order_id}/approve")
def approve_sales_order(
    business_id: str,
    sales_order_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        so = CommercialService.approve_sales_order(
            db, business_id, sales_order_id, approved_by=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        return _serialize_so(so)
    except MakerCheckerViolationError as e:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(e))
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/sales-orders/{sales_order_id}/convert-to-invoice", status_code=status.HTTP_201_CREATED)
def convert_sales_order_to_invoice(
    business_id: str,
    sales_order_id: str,
    payload: ConvertSOToInvoiceIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        res = CommercialService.convert_sales_order_to_invoice(
            db,
            business_id,
            sales_order_id,
            invoice_number=payload.invoice_number,
            invoice_date=payload.invoice_date,
            due_date=payload.due_date,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return res
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/purchase-orders")
def list_purchase_orders(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = db.execute(
        select(PurchaseOrder)
        .where(PurchaseOrder.business_id == business_id)
        .order_by(desc(PurchaseOrder.order_date), desc(PurchaseOrder.created_at))
    ).scalars().all()
    return [_serialize_po(r) for r in rows]


@router.post("/{business_id}/purchase-orders", status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    business_id: str,
    payload: PurchaseOrderCreateIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        po = CommercialService.create_purchase_order(
            db,
            business_id,
            supplier_id=payload.supplier_id,
            po_number=payload.po_number,
            order_date=payload.order_date,
            expected_date=payload.expected_date,
            currency=payload.currency,
            lines_data=[ln.model_dump() for ln in payload.lines],
            notes=payload.notes,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_po(po)
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/purchase-orders/{purchase_order_id}/approve")
def approve_purchase_order(
    business_id: str,
    purchase_order_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        po = CommercialService.approve_purchase_order(
            db, business_id, purchase_order_id, approved_by=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        return _serialize_po(po)
    except MakerCheckerViolationError as e:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(e))
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/goods-receipts")
def list_goods_receipts(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = db.execute(
        select(GoodsReceiptNote)
        .where(GoodsReceiptNote.business_id == business_id)
        .order_by(desc(GoodsReceiptNote.receipt_date), desc(GoodsReceiptNote.created_at))
    ).scalars().all()
    return [_serialize_grn(r) for r in rows]


@router.post("/{business_id}/purchase-orders/{purchase_order_id}/goods-receipts", status_code=status.HTTP_201_CREATED)
def create_goods_receipt(
    business_id: str,
    purchase_order_id: str,
    payload: GRNCreateIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        grn = CommercialService.create_goods_receipt(
            db,
            business_id,
            purchase_order_id,
            grn_number=payload.grn_number,
            receipt_date=payload.receipt_date,
            lines_data=[ln.model_dump() for ln in payload.lines],
            notes=payload.notes,
            allow_over_receipt=payload.allow_over_receipt,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_grn(grn)
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/purchase-orders/{purchase_order_id}/convert-to-bill", status_code=status.HTTP_201_CREATED)
def convert_po_to_vendor_bill(
    business_id: str,
    purchase_order_id: str,
    payload: ConvertPOToBillIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        res = CommercialService.convert_po_to_vendor_bill(
            db,
            business_id,
            purchase_order_id,
            bill_number=payload.bill_number,
            bill_date=payload.bill_date,
            due_date=payload.due_date,
            tax_policy_reference=payload.tax_policy_reference,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return res
    except CommercialError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/three-way-match")
def evaluate_three_way_match(
    business_id: str,
    purchase_order_id: str = Query(...),
    vendor_bill_id: str = Query(...),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    try:
        return CommercialService.evaluate_three_way_match(
            db, business_id, purchase_order_id, vendor_bill_id
        )
    except CommercialError as e:
        raise HTTPException(status_code=400, detail=str(e))
