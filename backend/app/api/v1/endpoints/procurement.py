"""FastAPI REST endpoints for WP-42 Procurement & Purchase Requests."""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.core.auth import (
    FinanceAuthContext,
    require_permission,
    require_finance_read,
)
from app.core.config import settings
from app.core.database import get_db
from app.models.finance.commercial import GoodsReceiptNote, PurchaseOrder
from app.models.finance.payables import VendorBill
from app.models.procurement import ProcurementDocument, PurchaseRequest, SupplierQuotation
from app.schemas.procurement import (
    ApprovalIn,
    LinkBillIn,
    PoCreateIn,
    PoReviseIn,
    PrConvertToPoIn,
    ProcurementBiSummaryOut,
    ProcurementGrnIn,
    PurchaseRequestCreateIn,
    PurchaseRequestUpdateIn,
    QuotationCreateIn,
    ReasonIn,
    SelectQuotationIn,
    SupplierContactIn,
    SupplierCreateIn,
    SupplierUpdateIn,
)
from app.services.finance.commercial_service import CommercialError, CommercialService
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)
from app.services.procurement_service import (
    ProcurementConflictError,
    ProcurementError,
    ProcurementNotFoundError,
    ProcurementService,
)

router = APIRouter()


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, ProcurementNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ProcurementConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, MakerCheckerViolationError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, (ProcurementError, CommercialError)):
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


def _ser_pr(pr: PurchaseRequest) -> dict[str, Any]:
    return {
        "id": pr.id,
        "request_number": pr.request_number,
        "department": pr.department,
        "requester_id": pr.requester_id,
        "request_date": pr.request_date.isoformat(),
        "required_by_date": pr.required_by_date.isoformat(),
        "business_justification": pr.business_justification,
        "cost_center": pr.cost_center,
        "project_ref": pr.project_ref,
        "currency": pr.currency,
        "estimated_total": str(pr.estimated_total),
        "suggested_supplier_id": pr.suggested_supplier_id,
        "status": pr.status,
        "converted_po_id": pr.converted_po_id,
        "approved_by": pr.approved_by,
        "rejection_reason": pr.rejection_reason,
        "return_reason": pr.return_reason,
        "cancellation_reason": pr.cancellation_reason,
        "lines": [
            {
                "id": ln.id,
                "line_number": ln.line_number,
                "product_id": ln.product_id,
                "description": ln.description,
                "quantity": str(ln.quantity),
                "unit_of_measure": ln.unit_of_measure,
                "estimated_unit_cost": str(ln.estimated_unit_cost),
                "estimated_total": str(ln.estimated_total),
            }
            for ln in pr.lines
        ],
    }


def _ser_qt(q: SupplierQuotation) -> dict[str, Any]:
    return {
        "id": q.id,
        "rfq_reference": q.rfq_reference,
        "quotation_number": q.quotation_number,
        "purchase_request_id": q.purchase_request_id,
        "supplier_id": q.supplier_id,
        "quote_date": q.quote_date.isoformat(),
        "valid_until": q.valid_until.isoformat(),
        "delivery_lead_days": q.delivery_lead_days,
        "payment_terms": q.payment_terms,
        "currency": q.currency,
        "total_amount": str(q.total_amount),
        "status": q.status,
        "is_selected": q.is_selected,
        "selection_rationale": q.selection_rationale,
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


# ----------------------------------------------------------------------
# BI & Lookup Helpers
# ----------------------------------------------------------------------
@router.get("/{business_id}/bi/summary", response_model=ProcurementBiSummaryOut)
def get_procurement_bi_summary(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> ProcurementBiSummaryOut:
    return ProcurementService.get_bi_summary(db, business_id=ctx.business.id, as_of_date=as_of_date)


@router.get("/{business_id}/vendor-bills")
def list_linkable_vendor_bills(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(VendorBill).where(VendorBill.business_id == ctx.business.id).order_by(desc(VendorBill.bill_date))
    ).scalars().all()
    return [
        {
            "id": b.id,
            "bill_number": b.bill_number,
            "supplier_id": b.supplier_id,
            "currency": b.currency,
            "status": b.status,
            "total_amount": str(b.total_amount),
            "amount_paid": str(b.amount_paid),
            "bill_date": b.bill_date.isoformat(),
        }
        for b in rows
    ]


@router.get("/{business_id}/goods-receipts")
def list_receipts(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(GoodsReceiptNote)
        .where(GoodsReceiptNote.business_id == ctx.business.id)
        .order_by(desc(GoodsReceiptNote.receipt_date))
    ).scalars().all()
    return [
        {
            "id": g.id,
            "grn_number": g.grn_number,
            "purchase_order_id": g.purchase_order_id,
            "receipt_date": g.receipt_date.isoformat(),
            "status": g.status,
            "linked_bill_id": g.linked_bill_id,
        }
        for g in rows
    ]


# ----------------------------------------------------------------------
# Suppliers
# ----------------------------------------------------------------------
@router.get("/{business_id}/suppliers/export")
def export_suppliers_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    items, _ = ProcurementService.list_suppliers(db, business_id=ctx.business.id, include_archived=True, page=1, page_size=1000)
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="PROCUREMENT_EXPORT", target_entity="Supplier", target_id=ctx.business.id,
        change_summary={"export": "suppliers_csv", "row_count": len(items)},
    )
    db.commit()
    return _csv_stream(
        "nexus_suppliers.csv",
        ["supplier_code", "supplier_name", "category", "tax_id", "currency", "payment_terms", "lifecycle_status", "bank_account_last4"],
        [[s["supplier_code"], s["supplier_name"], s["category"], s["tax_id"], s["currency"], s["payment_terms"], s["lifecycle_status"], s["bank_account_last4"]] for s in items],
    )


@router.get("/{business_id}/suppliers")
def list_suppliers(
    business_id: str,
    search: str | None = Query(default=None),
    category: str | None = Query(default=None),
    include_archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items, total = ProcurementService.list_suppliers(
        db, business_id=ctx.business.id, search=search, category=category,
        include_archived=include_archived, page=page, page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/{business_id}/suppliers", status_code=status.HTTP_201_CREATED)
def create_supplier(
    business_id: str,
    payload: SupplierCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.create_supplier(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/suppliers/{supplier_id}")
def update_supplier(
    business_id: str,
    supplier_id: str,
    payload: SupplierUpdateIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.update_supplier(
            db, business_id=ctx.business.id, supplier_id=supplier_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/suppliers/{supplier_id}/archive")
def archive_supplier(
    business_id: str,
    supplier_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.archive_supplier(
            db, business_id=ctx.business.id, supplier_id=supplier_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/suppliers/{supplier_id}/contacts", status_code=status.HTTP_201_CREATED)
def add_supplier_contact(
    business_id: str,
    supplier_id: str,
    payload: SupplierContactIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ct = ProcurementService.add_supplier_contact(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            supplier_id=supplier_id, payload=payload,
        )
        db.commit()
        return {"id": ct.id, "full_name": ct.full_name, "role": ct.role, "is_primary": ct.is_primary}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Purchase Requests
# ----------------------------------------------------------------------
@router.get("/{business_id}/purchase-requests/export")
def export_prs_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = db.execute(select(PurchaseRequest).where(PurchaseRequest.business_id == ctx.business.id).order_by(desc(PurchaseRequest.request_date))).scalars().all()
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="PROCUREMENT_EXPORT", target_entity="PurchaseRequest", target_id=ctx.business.id,
        change_summary={"export": "purchase_requests_csv", "row_count": len(rows)},
    )
    db.commit()
    return _csv_stream(
        "nexus_purchase_requests.csv",
        ["request_number", "department", "request_date", "required_by_date", "currency", "estimated_total", "status", "converted_po_id"],
        [[r.request_number, r.department, r.request_date, r.required_by_date, r.currency, r.estimated_total, r.status, r.converted_po_id] for r in rows],
    )


@router.get("/{business_id}/purchase-requests")
def list_prs(
    business_id: str,
    pr_status: str | None = Query(default=None, alias="status"),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    filters = [PurchaseRequest.business_id == ctx.business.id]
    if pr_status:
        filters.append(PurchaseRequest.status == pr_status)
    rows = db.execute(select(PurchaseRequest).where(and_(*filters)).order_by(desc(PurchaseRequest.created_at))).scalars().all()
    return [_ser_pr(r) for r in rows]


@router.post("/{business_id}/purchase-requests", status_code=status.HTTP_201_CREATED)
def create_pr(
    business_id: str,
    payload: PurchaseRequestCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.requests.create")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        pr = ProcurementService.create_purchase_request(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(pr)
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/purchase-requests/{pr_id}")
def update_pr(
    business_id: str,
    pr_id: str,
    payload: PurchaseRequestUpdateIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.requests.create")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        pr = ProcurementService.update_pr(db, business_id=ctx.business.id, pr_id=pr_id, payload=payload)
        db.commit()
        db.refresh(pr)
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/submit")
def submit_pr(business_id: str, pr_id: str, ctx: FinanceAuthContext = Depends(require_permission("procurement.requests.submit")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        pr = ProcurementService.transition_pr(db, business_id=ctx.business.id, pr_id=pr_id, action="submit", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/review")
def review_pr(business_id: str, pr_id: str, ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        pr = ProcurementService.transition_pr(db, business_id=ctx.business.id, pr_id=pr_id, action="review", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/approve")
def approve_pr(
    business_id: str,
    pr_id: str,
    payload: ApprovalIn = Body(default_factory=ApprovalIn),
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        pr = ProcurementService.transition_pr(
            db, business_id=ctx.business.id, pr_id=pr_id, action="approve",
            actor_id=ctx.user.id, actor_role=ctx.role,
            emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason,
        )
        db.commit()
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/reject")
def reject_pr(business_id: str, pr_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        pr = ProcurementService.transition_pr(db, business_id=ctx.business.id, pr_id=pr_id, action="reject", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/return")
def return_pr(business_id: str, pr_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        pr = ProcurementService.transition_pr(db, business_id=ctx.business.id, pr_id=pr_id, action="return", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/cancel")
def cancel_pr(business_id: str, pr_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        pr = ProcurementService.transition_pr(db, business_id=ctx.business.id, pr_id=pr_id, action="cancel", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_pr(pr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-requests/{pr_id}/convert-to-po", status_code=status.HTTP_201_CREATED)
def convert_pr_to_po(
    business_id: str,
    pr_id: str,
    payload: PrConvertToPoIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        po = ProcurementService.convert_pr_to_po(
            db,
            organization_id=ctx.organization_id,
            business_id=ctx.business.id,
            pr_id=pr_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            po_number=payload.po_number,
            supplier_id=payload.supplier_id,
            quotation_id=payload.quotation_id,
            order_date=payload.order_date,
            expected_date=payload.expected_date,
            payment_terms=payload.payment_terms,
            delivery_address=payload.delivery_address,
            notes=payload.notes,
        )
        db.commit()
        return po
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Quotations & Comparison
# ----------------------------------------------------------------------
@router.get("/{business_id}/quotations/compare")
def compare_quotations(
    business_id: str,
    purchase_request_id: str = Query(...),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ProcurementService.compare_quotations(db, business_id=ctx.business.id, purchase_request_id=purchase_request_id)


@router.get("/{business_id}/quotations")
def list_quotations(
    business_id: str,
    purchase_request_id: str | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    filters = [SupplierQuotation.business_id == ctx.business.id]
    if purchase_request_id:
        filters.append(SupplierQuotation.purchase_request_id == purchase_request_id)
    rows = db.execute(select(SupplierQuotation).where(and_(*filters)).order_by(desc(SupplierQuotation.created_at))).scalars().all()
    return [_ser_qt(q) for q in rows]


@router.post("/{business_id}/quotations", status_code=status.HTTP_201_CREATED)
def create_quotation(
    business_id: str,
    payload: QuotationCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        q = ProcurementService.create_quotation(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(q)
        return _ser_qt(q)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/quotations/{quotation_id}/select")
def select_quotation(
    business_id: str,
    quotation_id: str,
    payload: SelectQuotationIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        q = ProcurementService.select_quotation(
            db, business_id=ctx.business.id, quotation_id=quotation_id,
            actor_id=ctx.user.id, actor_role=ctx.role, rationale=payload.rationale,
        )
        db.commit()
        return _ser_qt(q)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Purchase Orders, GRNs & 3-Way Match
# ----------------------------------------------------------------------
@router.get("/{business_id}/purchase-orders/export")
def export_pos_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = db.execute(select(PurchaseOrder).where(PurchaseOrder.business_id == ctx.business.id).order_by(desc(PurchaseOrder.order_date))).scalars().all()
    sers = [ProcurementService.serialize_po(db, r) for r in rows]
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="PROCUREMENT_EXPORT", target_entity="PurchaseOrder", target_id=ctx.business.id,
        change_summary={"export": "purchase_orders_csv", "row_count": len(sers)},
    )
    db.commit()
    return _csv_stream(
        "nexus_purchase_orders.csv",
        ["po_number", "supplier_id", "order_date", "expected_date", "currency", "total_amount", "workflow_status", "current_version_number", "converted_bill_id"],
        [[p["po_number"], p["supplier_id"], p["order_date"], p["expected_date"], p["currency"], p["total_amount"], p["workflow_status"], p["current_version_number"], p["converted_bill_id"]] for p in sers],
    )


@router.get("/{business_id}/purchase-orders")
def list_pos(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(select(PurchaseOrder).where(PurchaseOrder.business_id == ctx.business.id).order_by(desc(PurchaseOrder.created_at))).scalars().all()
    return [ProcurementService.serialize_po(db, r) for r in rows]


@router.post("/{business_id}/purchase-orders", status_code=status.HTTP_201_CREATED)
def create_po(
    business_id: str,
    payload: PoCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.create_po(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/submit")
def submit_po(business_id: str, po_id: str, ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProcurementService.po_action(db, business_id=ctx.business.id, po_id=po_id, action="submit", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/approve")
def approve_po(
    business_id: str,
    po_id: str,
    payload: ApprovalIn = Body(default_factory=ApprovalIn),
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.po_action(
            db, business_id=ctx.business.id, po_id=po_id, action="approve",
            actor_id=ctx.user.id, actor_role=ctx.role,
            emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/reject")
def reject_po(business_id: str, po_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProcurementService.po_action(db, business_id=ctx.business.id, po_id=po_id, action="reject", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/return")
def return_po(business_id: str, po_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProcurementService.po_action(db, business_id=ctx.business.id, po_id=po_id, action="return", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/issue")
def issue_po(business_id: str, po_id: str, ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProcurementService.po_action(db, business_id=ctx.business.id, po_id=po_id, action="issue", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/cancel")
def cancel_po(business_id: str, po_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProcurementService.po_action(db, business_id=ctx.business.id, po_id=po_id, action="cancel", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/revise")
def revise_po(business_id: str, po_id: str, payload: PoReviseIn, ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProcurementService.revise_po(db, business_id=ctx.business.id, po_id=po_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/goods-receipts", status_code=status.HTTP_201_CREATED)
def receive_po_goods(
    business_id: str,
    po_id: str,
    payload: ProcurementGrnIn,
    ctx: FinanceAuthContext = Depends(require_permission("inventory.stock.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.receive_goods(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            po_id=po_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/purchase-orders/{po_id}/link-bill")
def link_po_vendor_bill(
    business_id: str,
    po_id: str,
    payload: LinkBillIn,
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = ProcurementService.link_vendor_bill(
            db, business_id=ctx.business.id, po_id=po_id, vendor_bill_id=payload.vendor_bill_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/purchase-orders/{po_id}/three-way-match")
def match_po_bill(
    business_id: str,
    po_id: str,
    vendor_bill_id: str = Query(...),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return CommercialService.evaluate_three_way_match(db, ctx.business.id, po_id, vendor_bill_id)
    except Exception as exc:
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Secure Documents
# ----------------------------------------------------------------------
@router.post("/{business_id}/documents/{entity_type}/{entity_id}", status_code=status.HTTP_201_CREATED)
async def upload_doc(
    business_id: str,
    entity_type: str,
    entity_id: str,
    file: UploadFile = File(...),
    ctx: FinanceAuthContext = Depends(require_permission("procurement.orders.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        data = await file.read()
        doc = ProcurementService.save_document(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            entity_type=entity_type, entity_id=entity_id,
            filename=file.filename or "doc.pdf", content_type=file.content_type or "application/octet-stream",
            data=data, actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return {"id": doc.id, "original_filename": doc.original_filename, "sha256_hash": doc.sha256_hash, "size_bytes": doc.size_bytes}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/documents/{doc_id}")
def download_doc(
    business_id: str,
    doc_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc = db.execute(select(ProcurementDocument).where(and_(ProcurementDocument.id == doc_id, ProcurementDocument.business_id == ctx.business.id))).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
    fp = (base / doc.storage_key).resolve()
    if not fp.is_relative_to(base) or not fp.exists():
        raise HTTPException(status_code=404, detail="Document file unavailable.")
    return FileResponse(
        path=str(fp), filename=doc.original_filename, media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": f'attachment; filename="{doc.original_filename}"'},
    )
