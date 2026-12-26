"""FastAPI REST endpoints for WP-40 Loans, Debt Amortization, and Equity Ledger."""

from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.core.auth import (
    FinanceAuthContext,
    require_finance_approver,
    require_finance_operator,
    require_finance_read,
)
from app.core.database import get_db
from app.schemas.loans_and_equity import (
    ApprovalActionIn,
    CapitalStructureSummaryOut,
    EquityStakeholderCreate,
    EquityStakeholderOut,
    EquityTransactionCreate,
    EquityTransactionOut,
    JournalPreviewOut,
    LoanFacilityCreate,
    LoanFacilityDetailOut,
    LoanFacilityOut,
    LoanTransactionCreate,
    LoanTransactionOut,
    RejectActionIn,
)
from app.services.finance.ledger_service import LedgerError
from app.services.finance.loans_and_equity_service import (
    LoansAndEquityService,
    LoansEquityError,
    LoansEquityNotFoundError,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)

router = APIRouter()


def _csv_response(filename: str, headers: list[str], rows: list[list[object]]) -> StreamingResponse:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_sanitize_csv_cell(v) for v in row])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _handle_error(exc: Exception) -> HTTPException:
    if isinstance(exc, LoansEquityNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, MakerCheckerViolationError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, (LoansEquityError, LedgerError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Internal server error.")


# ----------------------------------------------------------------------
# BI Capital Structure Summary
# ----------------------------------------------------------------------
@router.get(
    "/{business_id}/capital-structure/summary",
    response_model=CapitalStructureSummaryOut,
)
def get_capital_structure_summary(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> CapitalStructureSummaryOut:
    return LoansAndEquityService.get_capital_structure_summary(
        db, business_id=ctx.business.id, as_of_date=as_of_date
    )


# ----------------------------------------------------------------------
# Loan Facilities
# ----------------------------------------------------------------------
@router.get("/{business_id}/loans", response_model=list[LoanFacilityOut])
def list_loans(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[LoanFacilityOut]:
    loans = LoansAndEquityService.list_loans(db, ctx.business.id)
    return [LoanFacilityOut.model_validate(loan) for loan in loans]


@router.post(
    "/{business_id}/loans",
    response_model=LoanFacilityDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_loan(
    business_id: str,
    payload: LoanFacilityCreate,
    ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> LoanFacilityDetailOut:
    try:
        loan = LoansAndEquityService.create_loan_facility(
            db,
            organization_id=ctx.organization_id,
            business_id=ctx.business.id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            payload=payload,
        )
        db.commit()
        db.refresh(loan)
        return LoanFacilityDetailOut.model_validate(loan)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.get("/{business_id}/loans/export")
def export_loans_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    loans = LoansAndEquityService.list_loans(db, ctx.business.id)
    record_financial_audit_event(
        db,
        business_id=ctx.business.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        event_category="FINANCIAL_EXPORT",
        target_entity="LoanFacility",
        target_id=ctx.business.id,
        change_summary={"export": "loans_csv", "row_count": len(loans)},
    )
    db.commit()
    rows: list[list[object]] = [
        [
            ln.facility_code,
            ln.lender_name,
            ln.loan_type,
            ln.currency,
            ln.principal_amount,
            ln.outstanding_principal,
            ln.annual_interest_rate,
            ln.term_months,
            ln.start_date,
            ln.maturity_date,
            ln.repayment_frequency,
            ln.amortization_method,
            ln.status,
        ]
        for ln in loans
    ]
    return _csv_response(
        "nexus_loans_register.csv",
        [
            "facility_code",
            "lender_name",
            "loan_type",
            "currency",
            "principal_amount",
            "outstanding_principal",
            "annual_interest_rate",
            "term_months",
            "start_date",
            "maturity_date",
            "repayment_frequency",
            "amortization_method",
            "status",
        ],
        rows,
    )


@router.get("/{business_id}/loans/{loan_id}/schedule/export")
def export_loan_schedule_csv(
    business_id: str,
    loan_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    try:
        loan = LoansAndEquityService.get_loan(db, ctx.business.id, loan_id)
    except Exception as exc:
        raise _handle_error(exc) from exc
    record_financial_audit_event(
        db,
        business_id=ctx.business.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        event_category="FINANCIAL_EXPORT",
        target_entity="LoanScheduleLine",
        target_id=loan.id,
        change_summary={"export": "loan_schedule_csv", "row_count": len(loan.schedule_lines)},
    )
    db.commit()
    rows: list[list[object]] = [
        [
            s.installment_number,
            s.due_date,
            s.opening_balance,
            s.principal_due,
            s.interest_due,
            s.total_due,
            s.closing_balance,
            s.paid_principal,
            s.paid_interest,
            s.status,
        ]
        for s in loan.schedule_lines
    ]
    safe_code = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in loan.facility_code)[:48]
    return _csv_response(
        f"nexus_loan_schedule_{safe_code}.csv",
        [
            "installment_number",
            "due_date",
            "opening_balance",
            "principal_due",
            "interest_due",
            "total_due",
            "closing_balance",
            "paid_principal",
            "paid_interest",
            "status",
        ],
        rows,
    )


@router.get("/{business_id}/loans/{loan_id}", response_model=LoanFacilityDetailOut)
def get_loan_detail(
    business_id: str,
    loan_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> LoanFacilityDetailOut:
    try:
        loan = LoansAndEquityService.get_loan(db, ctx.business.id, loan_id)
        return LoanFacilityDetailOut.model_validate(loan)
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post("/{business_id}/loans/{loan_id}/submit", response_model=LoanFacilityOut)
def submit_loan(
    business_id: str,
    loan_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> LoanFacilityOut:
    try:
        loan = LoansAndEquityService.submit_loan_facility(
            db,
            business_id=ctx.business.id,
            loan_id=loan_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
        )
        db.commit()
        db.refresh(loan)
        return LoanFacilityOut.model_validate(loan)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.post("/{business_id}/loans/{loan_id}/approve", response_model=LoanFacilityOut)
def approve_loan(
    business_id: str,
    loan_id: str,
    payload: ApprovalActionIn = Body(default_factory=ApprovalActionIn),
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> LoanFacilityOut:
    try:
        loan = LoansAndEquityService.approve_loan_facility(
            db,
            business_id=ctx.business.id,
            loan_id=loan_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            emergency_override=payload.emergency_override,
            emergency_reason=payload.emergency_reason,
        )
        db.commit()
        db.refresh(loan)
        return LoanFacilityOut.model_validate(loan)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.post("/{business_id}/loans/{loan_id}/reject", response_model=LoanFacilityOut)
def reject_loan(
    business_id: str,
    loan_id: str,
    payload: RejectActionIn,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> LoanFacilityOut:
    try:
        loan = LoansAndEquityService.reject_loan_facility(
            db,
            business_id=ctx.business.id,
            loan_id=loan_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(loan)
        return LoanFacilityOut.model_validate(loan)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.post("/{business_id}/loans/{loan_id}/cancel", response_model=LoanFacilityOut)
def cancel_loan(
    business_id: str,
    loan_id: str,
    payload: RejectActionIn,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> LoanFacilityOut:
    try:
        loan = LoansAndEquityService.cancel_loan_facility(
            db,
            business_id=ctx.business.id,
            loan_id=loan_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(loan)
        return LoanFacilityOut.model_validate(loan)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.post(
    "/{business_id}/loans/{loan_id}/transactions",
    response_model=LoanTransactionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_loan_transaction(
    business_id: str,
    loan_id: str,
    payload: LoanTransactionCreate,
    ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> LoanTransactionOut:
    try:
        tx = LoansAndEquityService.create_loan_transaction(
            db,
            organization_id=ctx.organization_id,
            business_id=ctx.business.id,
            loan_id=loan_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            payload=payload,
        )
        db.commit()
        db.refresh(tx)
        return LoanTransactionOut.model_validate(tx)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.get(
    "/{business_id}/loans/transactions/{tx_id}/journal-preview",
    response_model=JournalPreviewOut,
)
def preview_loan_transaction_journal(
    business_id: str,
    tx_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> JournalPreviewOut:
    try:
        return LoansAndEquityService.preview_loan_transaction_journal(
            db, business_id=ctx.business.id, tx_id=tx_id
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post(
    "/{business_id}/loans/transactions/{tx_id}/approve",
    response_model=LoanTransactionOut,
)
def approve_loan_transaction(
    business_id: str,
    tx_id: str,
    payload: ApprovalActionIn = Body(default_factory=ApprovalActionIn),
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> LoanTransactionOut:
    try:
        tx = LoansAndEquityService.approve_loan_transaction(
            db,
            business_id=ctx.business.id,
            tx_id=tx_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            post_to_gl=payload.post_to_gl,
            emergency_override=payload.emergency_override,
            emergency_reason=payload.emergency_reason,
        )
        db.commit()
        db.refresh(tx)
        return LoanTransactionOut.model_validate(tx)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.post(
    "/{business_id}/loans/transactions/{tx_id}/reject",
    response_model=LoanTransactionOut,
)
def reject_loan_transaction(
    business_id: str,
    tx_id: str,
    payload: RejectActionIn,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> LoanTransactionOut:
    try:
        tx = LoansAndEquityService.reject_loan_transaction(
            db,
            business_id=ctx.business.id,
            tx_id=tx_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(tx)
        return LoanTransactionOut.model_validate(tx)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


# ----------------------------------------------------------------------
# Equity Stakeholders & Transactions
# ----------------------------------------------------------------------
@router.get("/{business_id}/equity/cap-table/export")
def export_cap_table_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows_data = LoansAndEquityService.list_stakeholders(db, ctx.business.id)
    record_financial_audit_event(
        db,
        business_id=ctx.business.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        event_category="FINANCIAL_EXPORT",
        target_entity="EquityStakeholder",
        target_id=ctx.business.id,
        change_summary={"export": "cap_table_csv", "row_count": len(rows_data)},
    )
    db.commit()
    rows: list[list[object]] = [
        [
            s.stakeholder_code,
            s.name,
            s.stakeholder_type,
            s.share_class,
            s.currency,
            s.shares_held,
            s.ownership_percent,
            s.capital_contributed,
            s.is_active,
        ]
        for s in rows_data
    ]
    return _csv_response(
        "nexus_equity_cap_table.csv",
        [
            "stakeholder_code",
            "name",
            "stakeholder_type",
            "share_class",
            "currency",
            "shares_held",
            "ownership_percent",
            "capital_contributed",
            "is_active",
        ],
        rows,
    )


@router.get("/{business_id}/equity/stakeholders", response_model=list[EquityStakeholderOut])
def list_stakeholders(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[EquityStakeholderOut]:
    return LoansAndEquityService.list_stakeholders(db, ctx.business.id)


@router.post(
    "/{business_id}/equity/stakeholders",
    response_model=EquityStakeholderOut,
    status_code=status.HTTP_201_CREATED,
)
def create_stakeholder(
    business_id: str,
    payload: EquityStakeholderCreate,
    ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> EquityStakeholderOut:
    try:
        sh = LoansAndEquityService.create_stakeholder(
            db,
            organization_id=ctx.organization_id,
            business_id=ctx.business.id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            payload=payload,
        )
        db.commit()
        db.refresh(sh)
        return EquityStakeholderOut.model_validate(sh)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.get("/{business_id}/equity/transactions", response_model=list[EquityTransactionOut])
def list_equity_transactions(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[EquityTransactionOut]:
    rows = LoansAndEquityService.list_equity_transactions(db, ctx.business.id)
    return [EquityTransactionOut.model_validate(r) for r in rows]


@router.post(
    "/{business_id}/equity/transactions",
    response_model=EquityTransactionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_equity_transaction(
    business_id: str,
    payload: EquityTransactionCreate,
    ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> EquityTransactionOut:
    try:
        tx = LoansAndEquityService.create_equity_transaction(
            db,
            organization_id=ctx.organization_id,
            business_id=ctx.business.id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            payload=payload,
        )
        db.commit()
        db.refresh(tx)
        return EquityTransactionOut.model_validate(tx)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.get(
    "/{business_id}/equity/transactions/{tx_id}/journal-preview",
    response_model=JournalPreviewOut,
)
def preview_equity_transaction_journal(
    business_id: str,
    tx_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> JournalPreviewOut:
    try:
        return LoansAndEquityService.preview_equity_transaction_journal(
            db, business_id=ctx.business.id, tx_id=tx_id
        )
    except Exception as exc:
        raise _handle_error(exc) from exc


@router.post(
    "/{business_id}/equity/transactions/{tx_id}/approve",
    response_model=EquityTransactionOut,
)
def approve_equity_transaction(
    business_id: str,
    tx_id: str,
    payload: ApprovalActionIn = Body(default_factory=ApprovalActionIn),
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> EquityTransactionOut:
    try:
        tx = LoansAndEquityService.approve_equity_transaction(
            db,
            business_id=ctx.business.id,
            tx_id=tx_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            post_to_gl=payload.post_to_gl,
            emergency_override=payload.emergency_override,
            emergency_reason=payload.emergency_reason,
        )
        db.commit()
        db.refresh(tx)
        return EquityTransactionOut.model_validate(tx)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc


@router.post(
    "/{business_id}/equity/transactions/{tx_id}/reject",
    response_model=EquityTransactionOut,
)
def reject_equity_transaction(
    business_id: str,
    tx_id: str,
    payload: RejectActionIn,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> EquityTransactionOut:
    try:
        tx = LoansAndEquityService.reject_equity_transaction(
            db,
            business_id=ctx.business.id,
            tx_id=tx_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(tx)
        return EquityTransactionOut.model_validate(tx)
    except Exception as exc:
        db.rollback()
        raise _handle_error(exc) from exc
