"""FastAPI REST endpoints for WP-41 Universal CRM & Contract Management."""

from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.core.auth import (
    FinanceAuthContext,
    require_permission,
    require_finance_read,
)
from app.core.file_security import sanitize_download_filename
from app.core.database import get_db
from app.models.customer import Customer
from app.models.finance.receivables import Invoice
from app.schemas.crm import (
    ContractApproveIn,
    ContractCreate,
    ContractDetailOut,
    ContractOut,
    ContractReasonIn,
    ContractRenewIn,
    ContractTypeCreate,
    ContractTypeOut,
    ContractUpdate,
    CrmActivityCreate,
    CrmActivityOut,
    CrmBiSummaryOut,
    CrmContactCreate,
    CrmContactOut,
    CrmCustomerCreate,
    CrmCustomerOut,
    CrmCustomerUpdate,
    CrmLeadConvertIn,
    CrmLeadCreate,
    CrmLeadOut,
    CrmLeadStatusIn,
    CrmOpportunityCreate,
    CrmOpportunityOut,
    CrmOpportunityStageIn,
    LinkFinanceCustomerIn,
    LinkInvoiceIn,
    MilestoneCreate,
    MilestoneOut,
    PaginatedCustomersOut,
)
from app.services.crm_service import (
    CrmConflictError,
    CrmError,
    CrmNotFoundError,
    CrmService,
    _enrich_opp,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)

router = APIRouter()


def _handle_err(exc: Exception) -> HTTPException:
    if isinstance(exc, CrmNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, CrmConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, MakerCheckerViolationError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, CrmError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Internal server error.")


def _csv_stream(filename: str, headers: list[str], rows: list[list[object]]) -> StreamingResponse:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow([_sanitize_csv_cell(v) for v in r])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _enrich_contract_detail(db: Session, business_id: str, c: object) -> ContractDetailOut:
    out = ContractDetailOut.model_validate(c)
    inv_ids = {m.linked_invoice_id for m in out.milestones if m.linked_invoice_id}
    if inv_ids:
        inv_map = {
            inv.id: inv
            for inv in db.execute(
                select(Invoice).where(and_(Invoice.business_id == business_id, Invoice.id.in_(inv_ids)))
            ).scalars()
        }
        for m in out.milestones:
            if m.linked_invoice_id and m.linked_invoice_id in inv_map:
                m.linked_invoice_number = inv_map[m.linked_invoice_id].invoice_number
                m.linked_invoice_status = inv_map[m.linked_invoice_id].status
    return out


# ----------------------------------------------------------------------
# BI Summary & Existing Finance Lookup Helpers
# ----------------------------------------------------------------------
@router.get("/{business_id}/bi/summary", response_model=CrmBiSummaryOut)
def get_crm_bi_summary(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> CrmBiSummaryOut:
    return CrmService.get_bi_summary(db, business_id=ctx.business.id, as_of_date=as_of_date)


@router.get("/{business_id}/finance-customers")
def list_linkable_finance_customers(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    rows = db.execute(
        select(Customer).where(Customer.business_id == ctx.business.id).order_by(Customer.name.asc())
    ).scalars().all()
    return [
        {
            "id": r.id,
            "customer_code": r.customer_code,
            "name": r.name,
            "email": r.email,
            "customer_segment": r.customer_segment,
        }
        for r in rows
    ]


@router.get("/{business_id}/finance-invoices")
def list_linkable_finance_invoices(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    rows = db.execute(
        select(Invoice).where(Invoice.business_id == ctx.business.id).order_by(Invoice.invoice_date.desc())
    ).scalars().all()
    return [
        {
            "id": r.id,
            "invoice_number": r.invoice_number,
            "customer_id": r.customer_id,
            "status": r.status,
            "currency": r.currency,
            "total_amount": str(r.total_amount),
            "invoice_date": r.invoice_date.isoformat(),
        }
        for r in rows
    ]


# ----------------------------------------------------------------------
# Customers & Contacts
# ----------------------------------------------------------------------
@router.get("/{business_id}/customers/export")
def export_customers_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows, _ = CrmService.list_customers(db, business_id=ctx.business.id, include_archived=True, page=1, page_size=1000)
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="CRM_EXPORT", target_entity="CrmCustomer", target_id=ctx.business.id,
        change_summary={"export": "customers_csv", "row_count": len(rows)},
    )
    db.commit()
    return _csv_stream(
        "nexus_crm_customers.csv",
        ["customer_code", "legal_name", "trading_name", "classification", "lifecycle_status", "currency", "email", "tax_identifier", "finance_customer_id", "is_archived"],
        [[c.customer_code, c.legal_name, c.trading_name, c.classification, c.lifecycle_status, c.currency, c.email, c.tax_identifier, c.finance_customer_id, c.is_archived] for c in rows],
    )


@router.get("/{business_id}/customers", response_model=PaginatedCustomersOut)
def list_customers(
    business_id: str,
    search: str | None = Query(default=None),
    lifecycle_status: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    include_archived: bool = Query(default=False),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> PaginatedCustomersOut:
    items, total = CrmService.list_customers(
        db,
        business_id=ctx.business.id,
        search=search,
        lifecycle_status=lifecycle_status,
        classification=classification,
        include_archived=include_archived,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedCustomersOut(
        items=[CrmCustomerOut.model_validate(i) for i in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/{business_id}/customers", response_model=CrmCustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(
    business_id: str,
    payload: CrmCustomerCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.customers.create")),
    db: Session = Depends(get_db),
) -> CrmCustomerOut:
    try:
        cust = CrmService.create_customer(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(cust)
        return CrmCustomerOut.model_validate(cust)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.get("/{business_id}/customers/{customer_id}", response_model=CrmCustomerOut)
def get_customer(
    business_id: str,
    customer_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> CrmCustomerOut:
    try:
        return CrmCustomerOut.model_validate(CrmService.get_customer(db, ctx.business.id, customer_id))
    except Exception as exc:
        raise _handle_err(exc) from exc


@router.patch("/{business_id}/customers/{customer_id}", response_model=CrmCustomerOut)
def update_customer(
    business_id: str,
    customer_id: str,
    payload: CrmCustomerUpdate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.customers.update")),
    db: Session = Depends(get_db),
) -> CrmCustomerOut:
    try:
        cust = CrmService.update_customer(
            db, business_id=ctx.business.id, customer_id=customer_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(cust)
        return CrmCustomerOut.model_validate(cust)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/customers/{customer_id}/archive", response_model=CrmCustomerOut)
def archive_customer(
    business_id: str,
    customer_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("crm.customers.update")),
    db: Session = Depends(get_db),
) -> CrmCustomerOut:
    try:
        cust = CrmService.archive_customer(
            db, business_id=ctx.business.id, customer_id=customer_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        db.refresh(cust)
        return CrmCustomerOut.model_validate(cust)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/customers/{customer_id}/link-finance", response_model=CrmCustomerOut)
def link_finance_customer(
    business_id: str,
    customer_id: str,
    payload: LinkFinanceCustomerIn,
    ctx: FinanceAuthContext = Depends(require_permission("crm.customers.update")),
    db: Session = Depends(get_db),
) -> CrmCustomerOut:
    try:
        cust = CrmService.link_finance_customer(
            db, business_id=ctx.business.id, customer_id=customer_id,
            finance_customer_id=payload.finance_customer_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        db.refresh(cust)
        return CrmCustomerOut.model_validate(cust)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/customers/{customer_id}/contacts", response_model=CrmContactOut, status_code=status.HTTP_201_CREATED)
def add_contact(
    business_id: str,
    customer_id: str,
    payload: CrmContactCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.customers.update")),
    db: Session = Depends(get_db),
) -> CrmContactOut:
    try:
        contact = CrmService.add_contact(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            customer_id=customer_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(contact)
        return CrmContactOut.model_validate(contact)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


# ----------------------------------------------------------------------
# Leads & Opportunities
# ----------------------------------------------------------------------
@router.get("/{business_id}/leads", response_model=list[CrmLeadOut])
def list_leads(
    business_id: str,
    lead_status: str | None = Query(default=None, alias="status"),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[CrmLeadOut]:
    return [CrmLeadOut.model_validate(r) for r in CrmService.list_leads(db, ctx.business.id, status=lead_status)]


@router.post("/{business_id}/leads", response_model=CrmLeadOut, status_code=status.HTTP_201_CREATED)
def create_lead(
    business_id: str,
    payload: CrmLeadCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> CrmLeadOut:
    try:
        lead = CrmService.create_lead(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(lead)
        return CrmLeadOut.model_validate(lead)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/leads/{lead_id}/status", response_model=CrmLeadOut)
def update_lead_status(
    business_id: str,
    lead_id: str,
    payload: CrmLeadStatusIn,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> CrmLeadOut:
    try:
        lead = CrmService.update_lead_status(
            db, business_id=ctx.business.id, lead_id=lead_id,
            new_status=payload.status.value, reason=payload.reason,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        db.refresh(lead)
        return CrmLeadOut.model_validate(lead)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/leads/{lead_id}/convert")
def convert_lead(
    business_id: str,
    lead_id: str,
    payload: CrmLeadConvertIn,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        res = CrmService.convert_lead(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            lead_id=lead_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        return {
            "lead": CrmLeadOut.model_validate(res["lead"]).model_dump(),
            "customer": CrmCustomerOut.model_validate(res["customer"]).model_dump(),
            "opportunity": _enrich_opp(res["opportunity"]).model_dump() if res["opportunity"] else None,
        }
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.get("/{business_id}/opportunities/export")
def export_opportunities_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = CrmService.list_opportunities(db, ctx.business.id)
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="CRM_EXPORT", target_entity="CrmOpportunity", target_id=ctx.business.id,
        change_summary={"export": "opportunities_csv", "row_count": len(rows)},
    )
    db.commit()
    return _csv_stream(
        "nexus_crm_pipeline.csv",
        ["opportunity_code", "title", "stage", "currency", "expected_value", "probability_pct", "weighted_forecast_value", "expected_close_date"],
        [[o.opportunity_code, o.title, o.stage, o.currency, o.expected_value, o.probability_pct, o.weighted_value, o.expected_close_date] for o in rows],
    )


@router.get("/{business_id}/opportunities", response_model=list[CrmOpportunityOut])
def list_opportunities(
    business_id: str,
    stage: str | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[CrmOpportunityOut]:
    return CrmService.list_opportunities(db, ctx.business.id, stage=stage)


@router.post("/{business_id}/opportunities", response_model=CrmOpportunityOut, status_code=status.HTTP_201_CREATED)
def create_opportunity(
    business_id: str,
    payload: CrmOpportunityCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> CrmOpportunityOut:
    try:
        opp = CrmService.create_opportunity(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(opp)
        return _enrich_opp(opp)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/opportunities/{opp_id}/stage", response_model=CrmOpportunityOut)
def transition_opportunity_stage(
    business_id: str,
    opp_id: str,
    payload: CrmOpportunityStageIn,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> CrmOpportunityOut:
    try:
        opp = CrmService.transition_opportunity_stage(
            db, business_id=ctx.business.id, opp_id=opp_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(opp)
        return _enrich_opp(opp)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


# ----------------------------------------------------------------------
# Activities
# ----------------------------------------------------------------------
@router.get("/{business_id}/activities", response_model=list[CrmActivityOut])
def list_activities(
    business_id: str,
    entity_type: str = Query(...),
    entity_id: str = Query(...),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[CrmActivityOut]:
    rows = CrmService.list_activities(db, ctx.business.id, entity_type.upper(), entity_id)
    return [CrmActivityOut.model_validate(r) for r in rows]


@router.post("/{business_id}/activities", response_model=CrmActivityOut, status_code=status.HTTP_201_CREATED)
def create_activity(
    business_id: str,
    payload: CrmActivityCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> CrmActivityOut:
    try:
        act = CrmService.add_activity(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(act)
        return CrmActivityOut.model_validate(act)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


# ----------------------------------------------------------------------
# Contract Types & Contracts
# ----------------------------------------------------------------------
@router.get("/{business_id}/contract-types", response_model=list[ContractTypeOut])
def list_contract_types(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[ContractTypeOut]:
    return [ContractTypeOut.model_validate(r) for r in CrmService.list_contract_types(db, ctx.business.id)]


@router.post("/{business_id}/contract-types", response_model=ContractTypeOut, status_code=status.HTTP_201_CREATED)
def create_contract_type(
    business_id: str,
    payload: ContractTypeCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractTypeOut:
    try:
        ct = CrmService.create_contract_type(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, payload=payload,
        )
        db.commit()
        db.refresh(ct)
        return ContractTypeOut.model_validate(ct)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.get("/{business_id}/contracts/export")
def export_contracts_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = CrmService.list_contracts(db, ctx.business.id)
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="CRM_EXPORT", target_entity="CrmContract", target_id=ctx.business.id,
        change_summary={"export": "contracts_csv", "row_count": len(rows)},
    )
    db.commit()
    return _csv_stream(
        "nexus_crm_contracts.csv",
        ["contract_number", "title", "counterparty_name", "status", "currency", "contract_value", "start_date", "end_date", "notice_period_days", "current_version_number", "approved_version_number"],
        [[c.contract_number, c.title, c.counterparty_name, c.status, c.currency, c.contract_value, c.start_date, c.end_date, c.notice_period_days, c.current_version_number, c.approved_version_number] for c in rows],
    )


@router.post("/{business_id}/contracts/mark-expired")
def mark_expired_contracts(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    ids = CrmService.mark_expired_contracts(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role, as_of_date=as_of_date,
    )
    db.commit()
    return {"expired_count": len(ids), "expired_contract_ids": ids}


@router.get("/{business_id}/contracts", response_model=list[ContractOut])
def list_contracts(
    business_id: str,
    contract_status: str | None = Query(default=None, alias="status"),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[ContractOut]:
    return [ContractOut.model_validate(c) for c in CrmService.list_contracts(db, ctx.business.id, status=contract_status)]


@router.post("/{business_id}/contracts", response_model=ContractDetailOut, status_code=status.HTTP_201_CREATED)
def create_contract(
    business_id: str,
    payload: ContractCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.create_contract(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.get("/{business_id}/contracts/{contract_id}", response_model=ContractDetailOut)
def get_contract_detail(
    business_id: str,
    contract_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        return _enrich_contract_detail(db, ctx.business.id, CrmService.get_contract(db, ctx.business.id, contract_id))
    except Exception as exc:
        raise _handle_err(exc) from exc


@router.patch("/{business_id}/contracts/{contract_id}", response_model=ContractDetailOut)
def update_contract(
    business_id: str,
    contract_id: str,
    payload: ContractUpdate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.update_or_revise_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload, force_new_version=False,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/revise", response_model=ContractDetailOut)
def revise_contract(
    business_id: str,
    contract_id: str,
    payload: ContractUpdate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.update_or_revise_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload, force_new_version=True,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/review", response_model=ContractDetailOut)
def send_contract_to_review(
    business_id: str,
    contract_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.send_contract_to_review(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/submit", response_model=ContractDetailOut)
def submit_contract(
    business_id: str,
    contract_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.submit_contract_for_approval(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/approve", response_model=ContractDetailOut)
def approve_contract(
    business_id: str,
    contract_id: str,
    payload: ContractApproveIn = Body(default_factory=ContractApproveIn),
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.approve_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            emergency_override=payload.emergency_override,
            emergency_reason=payload.emergency_reason,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/reject", response_model=ContractDetailOut)
def reject_contract(
    business_id: str,
    contract_id: str,
    payload: ContractReasonIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.reject_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/activate", response_model=ContractDetailOut)
def activate_contract(
    business_id: str,
    contract_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.activate_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/cancel", response_model=ContractDetailOut)
def cancel_or_terminate_contract(
    business_id: str,
    contract_id: str,
    payload: ContractReasonIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.cancel_or_terminate_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/renew", response_model=ContractDetailOut, status_code=status.HTTP_201_CREATED)
def renew_contract(
    business_id: str,
    contract_id: str,
    payload: ContractRenewIn,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    try:
        c = CrmService.renew_contract(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, actor_role=ctx.role, payload=payload,
        )
        db.commit()
        db.refresh(c)
        return _enrich_contract_detail(db, ctx.business.id, c)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


# ----------------------------------------------------------------------
# Documents & Billing Milestones
# ----------------------------------------------------------------------
@router.post("/{business_id}/contracts/{contract_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_contract_document(
    business_id: str,
    contract_id: str,
    file: UploadFile = File(...),
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        data = await file.read()
        doc = CrmService.save_contract_document(
            db, business_id=ctx.business.id, contract_id=contract_id,
            filename=file.filename or "document.pdf",
            content_type=file.content_type or "application/octet-stream",
            data=data, actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return {
            "id": doc.id,
            "original_filename": doc.original_filename,
            "version_number": doc.version_number,
            "size_bytes": doc.size_bytes,
            "sha256_hash": doc.sha256_hash,
        }
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.get("/{business_id}/contracts/{contract_id}/documents/{doc_id}")
def download_contract_document(
    business_id: str,
    contract_id: str,
    doc_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> FileResponse:
    try:
        doc, path = CrmService.resolve_contract_document_file(
            db, business_id=ctx.business.id, contract_id=contract_id, doc_id=doc_id,
        )
        safe_name = sanitize_download_filename(doc.original_filename)
        return FileResponse(
            path=str(path),
            filename=safe_name,
            media_type="application/octet-stream",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="{safe_name}"',
            },
        )
    except Exception as exc:
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/milestones", response_model=MilestoneOut, status_code=status.HTTP_201_CREATED)
def add_milestone(
    business_id: str,
    contract_id: str,
    payload: MilestoneCreate,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> MilestoneOut:
    try:
        ms = CrmService.add_milestone(
            db, business_id=ctx.business.id, contract_id=contract_id,
            actor_id=ctx.user.id, payload=payload,
        )
        db.commit()
        db.refresh(ms)
        return MilestoneOut.model_validate(ms)
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/milestones/{milestone_id}/link-invoice", response_model=MilestoneOut)
def link_milestone_invoice(
    business_id: str,
    contract_id: str,
    milestone_id: str,
    payload: LinkInvoiceIn,
    ctx: FinanceAuthContext = Depends(require_permission("crm.opportunities.manage")),
    db: Session = Depends(get_db),
) -> MilestoneOut:
    try:
        res = CrmService.link_milestone_invoice(
            db, business_id=ctx.business.id, contract_id=contract_id,
            milestone_id=milestone_id, invoice_id=payload.invoice_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _handle_err(exc) from exc
