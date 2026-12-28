"""FastAPI REST API endpoints for NEXUS Finance Brain (Phase 4B Operational Accounting)."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.core.auth import (
    FinanceAuthContext,
    require_finance_approver,
    require_finance_operator,
    require_finance_owner,
    require_finance_read,
)
from app.core.database import get_db
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.fixed_asset import FixedAsset
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.payables import BillPayment, Supplier, VendorBill
from app.models.finance.receivables import Invoice, InvoicePayment
from app.models.product import Product
from app.models.tenant import Business
from app.schemas.finance import (
    AdvanceRefundRequest,
    AssetDisposalRequest,
    BankExcludeRequest,
    BankMultiMatchRequest,
    BankReconciliationSessionCreate,
    BillPaymentCreate,
    BillPaymentResponse,
    CapitalizeAssetRequest,
    CreditNoteActionReasonRequest,
    CreditNoteApplyRequest,
    CreditNoteCreate,
    CreditNoteResponse,
    CreditNoteUpdate,
    CustomerAdvanceApplyRequest,
    CustomerAdvanceCreate,
    CustomerCreate,
    CustomerResponse,
    CustomerUpdate,
    ExpenseRecordRequest,
    ExpenseRecordResponse,
    FixedAssetCreate,
    FixedAssetResponse,
    InventoryMovementResponse,
    InvoiceCancelReverseRequest,
    InvoiceCreate,
    InvoiceResponse,
    InvoiceUpdate,
    MultiBillPaymentAllocateRequest,
    MultiInvoicePaymentAllocateRequest,
    PaymentCreate,
    PaymentResponse,
    PeriodCloseRequest,
    PeriodReopenRequest,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
    StockAdjustmentRequest,
    StockReceiptRequest,
    SupplierCreate,
    SupplierCreditNoteCreate,
    SupplierCreditNoteResponse,
    SupplierResponse,
    SupplierUpdate,
    VendorBillCreate,
    VendorBillResponse,
    VendorBillUpdate,
    VendorPrepaymentApplyRequest,
    VendorPrepaymentCreate,
)
from app.services.finance.accruals_service import (
    AccrualScheduleError,
    AccrualsService,
)
from app.services.finance.advances_prepayments_service import (
    AdvancesPrepaymentsError,
    AdvancesPrepaymentsNotFoundError,
    AdvancesPrepaymentsService,
)
from app.services.finance.bank_reconciliation_service import (
    BankReconciliationError,
    BankReconciliationService,
    DuplicateStatementImportError,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.fixed_asset_service import FixedAssetError, FixedAssetService
from app.services.finance.inventory_accounting_service import (
    InventoryAccountingError,
    InventoryAccountingService,
)
from app.services.finance.ledger_integrity import verify_business_ledger_chain
from app.services.finance.ledger_service import (
    LedgerError,
    LedgerService,
)
from app.services.finance.legacy_cutover_service import (
    LegacyCutoverError,
    LegacyCutoverService,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    PostApprovalMutationError,
    record_isolated_security_audit,
)
from app.services.finance.opening_balance_service import (
    OpeningBalanceError,
    OpeningBalanceService,
)
from app.services.finance.payables_service import (
    DuplicateBillError,
    PayablesError,
    PayablesService,
)
from app.services.finance.period_closing_service import (
    PeriodCloseError,
    PeriodClosingService,
)
from app.services.finance.period_service import (
    AccountingPeriodService as PeriodService,
)
from app.services.finance.period_service import (
    PeriodError,
)
from app.services.finance.pos_bridge_service import BridgeError, POSBridgeService
from app.services.finance.purchases_and_expenses_service import (
    ExpenseWorkflowError,
    PurchasesAndExpensesService,
)
from app.services.finance.receivables_service import (
    ReceivablesError,
    ReceivablesNotFoundError,
    ReceivablesService,
)
from app.services.finance.tax_and_fx_service import (
    TaxAndFxConflictError,
    TaxAndFxError,
    TaxAndFxService,
)
from app.services.finance.trial_balance_service import TrialBalanceService

router = APIRouter(dependencies=[Depends(require_finance_read)])


class _DraftUpdateBody(BaseModel):
    amount: Decimal | None = None
    description: str | None = None
    reference: str | None = None


class _RejectBody(BaseModel):
    rejection_reason: str


class _ApproveBody(BaseModel):
    allow_emergency_override: bool = False
    emergency_reason: str | None = None


def _raise_sod_403(
    db: Session,
    business_id: str,
    auth_ctx: FinanceAuthContext,
    target_entity: str,
    target_id: str,
    err: Exception,
) -> None:
    db.rollback()
    record_isolated_security_audit(
        business_id=business_id,
        actor_id=auth_ctx.actor_id,
        actor_role=auth_ctx.role,
        event_category="SOD_VIOLATION_BLOCKED",
        target_entity=target_entity,
        target_id=target_id,
        change_summary={"error": str(err)},
        rationale="Maker/Checker separation of duties violation",
        bind=db.get_bind(),
    )
    raise HTTPException(status_code=403, detail=str(err))


# ==============================================================================
# ACCOUNTS RECEIVABLE ENDPOINTS
# ==============================================================================


@router.post(
    "/{business_id}/invoices", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED
)
def create_sales_invoice(
    business_id: str,
    payload: InvoiceCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a new sales invoice in DRAFT status."""
    try:
        lines_dict = [l.model_dump() for l in payload.lines]
        inv = ReceivablesService.create_invoice(
            db=db,
            business_id=business_id,
            customer_id=payload.customer_id,
            invoice_date=payload.invoice_date,
            due_date=payload.due_date,
            lines_data=lines_dict,
            payment_terms=payload.payment_terms,
            currency=payload.currency,
            discount_amount=payload.discount_amount,
            notes=payload.notes,
            invoice_number=payload.invoice_number,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        return inv
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/invoices/{invoice_id}")
def get_sales_invoice_detail(
    business_id: str,
    invoice_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Retrieve individual invoice details, lines, payment allocations, and audit history."""
    inv = db.get(Invoice, invoice_id)
    if not inv or inv.business_id != business_id:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    customer = db.get(Customer, inv.customer_id)
    direct_payments = db.execute(
        select(InvoicePayment)
        .where(InvoicePayment.business_id == business_id, InvoicePayment.invoice_id == inv.id)
        .order_by(InvoicePayment.payment_date.asc())
    ).scalars().all()
    payments_out = [
        {
            "payment_id": pmt.id,
            "payment_number": pmt.payment_number,
            "payment_date": pmt.payment_date.isoformat(),
            "payment_method": pmt.payment_method,
            "allocated_amount": str(pmt.amount),
            "status": pmt.status,
            "currency": inv.currency,
        }
        for pmt in direct_payments
    ]
    audits = db.execute(
        select(FinancialAuditEvent)
        .where(
            FinancialAuditEvent.business_id == business_id,
            FinancialAuditEvent.target_entity == "Invoice",
            FinancialAuditEvent.target_id == inv.id,
        )
        .order_by(FinancialAuditEvent.created_at.asc())
    ).scalars().all()
    return {
        "id": inv.id,
        "business_id": inv.business_id,
        "customer_id": inv.customer_id,
        "customer_name": customer.name if customer else None,
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date.isoformat(),
        "due_date": inv.due_date.isoformat(),
        "payment_terms": inv.payment_terms,
        "status": inv.status,
        "currency": inv.currency,
        "subtotal": str(inv.subtotal),
        "discount_amount": str(inv.discount_amount),
        "tax_amount": str(inv.tax_amount),
        "total_amount": str(inv.total_amount),
        "paid_amount": str(inv.amount_paid),
        "amount_paid": str(inv.amount_paid),
        "balance_due": str(inv.balance_due),
        "notes": inv.notes,
        "journal_entry_id": inv.journal_entry_id,
        "created_by": inv.created_by,
        "posted_by": inv.issued_by,
        "posted_at": inv.issued_at.isoformat() if inv.issued_at else None,
        "lines": [
            {
                "id": ln.id,
                "line_number": ln.line_number,
                "product_id": ln.product_id,
                "description": ln.description,
                "quantity": str(ln.quantity),
                "unit_price": str(ln.unit_price),
                "tax_rate": str(ln.tax_rate),
                "subtotal": str(ln.subtotal),
                "tax_amount": str(ln.tax_amount),
                "line_total": str(ln.total_amount),
                "account_id": ln.account_id,
            }
            for ln in inv.lines
        ],
        "payments": payments_out,
        "audit_events": [
            {
                "id": a.id,
                "event_category": a.event_category,
                "actor_id": a.actor_id,
                "actor_role": a.actor_role,
                "event_timestamp": a.event_timestamp.isoformat() if a.event_timestamp else None,
                "change_summary": a.change_summary,
                "rationale": a.rationale,
            }
            for a in audits
        ],
    }


@router.patch("/{business_id}/invoices/{invoice_id}", response_model=InvoiceResponse)
def update_draft_sales_invoice(
    business_id: str,
    invoice_id: str,
    payload: InvoiceUpdate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Update a DRAFT sales invoice and recalculate totals."""
    try:
        fields_set = payload.model_fields_set
        inv = ReceivablesService.update_draft_invoice(
            db,
            business_id,
            invoice_id,
            customer_id=payload.customer_id if "customer_id" in fields_set else None,
            invoice_date=payload.invoice_date if "invoice_date" in fields_set else None,
            due_date=payload.due_date if "due_date" in fields_set else None,
            payment_terms=payload.payment_terms if "payment_terms" in fields_set else None,
            currency=payload.currency if "currency" in fields_set else None,
            discount_amount=payload.discount_amount if "discount_amount" in fields_set else None,
            notes=payload.notes if "notes" in fields_set else None,
            update_notes="notes" in fields_set,
            lines_data=[l.model_dump() for l in payload.lines] if payload.lines is not None else None,
            updated_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return inv
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/invoices/{invoice_id}/cancel", response_model=InvoiceResponse)
def cancel_draft_sales_invoice(
    business_id: str,
    invoice_id: str,
    payload: InvoiceCancelReverseRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Cancel a DRAFT sales invoice (transitions to VOIDED without GL impact)."""
    try:
        inv = ReceivablesService.cancel_draft_invoice(
            db,
            business_id,
            invoice_id,
            reason=payload.reason,
            cancelled_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return inv
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except ReceivablesError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/invoices/{invoice_id}/reverse", response_model=InvoiceResponse)
def reverse_issued_sales_invoice(
    business_id: str,
    invoice_id: str,
    payload: InvoiceCancelReverseRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Reverse an unpaid ISSUED/OVERDUE invoice by posting a GL reversal journal."""
    try:
        inv = ReceivablesService.reverse_issued_invoice(
            db,
            business_id,
            invoice_id,
            reason=payload.reason,
            reversed_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return inv
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/invoices/{invoice_id}/issue", response_model=InvoiceResponse)
def issue_sales_invoice(
    business_id: str,
    invoice_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Issue invoice and post double-entry recognition voucher to General Ledger."""
    try:
        inv = ReceivablesService.issue_invoice(
            db,
            business_id,
            invoice_id,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return inv
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="Invoice",
            target_id=invoice_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/invoices/{invoice_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_invoice_payment(
    business_id: str,
    invoice_id: str,
    payload: PaymentCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Record receipt against invoice and post settlement journal to General Ledger."""
    try:
        pmt = ReceivablesService.record_payment(
            db=db,
            business_id=business_id,
            invoice_id=invoice_id,
            amount=payload.amount,
            payment_date=payload.payment_date,
            payment_method=payload.payment_method,
            reference=payload.reference,
            payment_number=payload.payment_number,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="Invoice",
            target_id=invoice_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/invoices/{invoice_id}/payments/draft",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_customer_payment_draft(
    business_id: str,
    invoice_id: str,
    payload: PaymentCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Stage a customer receipt in DRAFT status for Maker/Checker verification."""
    try:
        pmt = ReceivablesService.create_payment_draft(
            db=db,
            business_id=business_id,
            invoice_id=invoice_id,
            amount=payload.amount,
            payment_date=payload.payment_date,
            payment_method=payload.payment_method,
            reference=payload.reference,
            payment_number=payload.payment_number,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/invoice-payments/{payment_id}/submit", response_model=PaymentResponse)
def submit_customer_payment(
    business_id: str,
    payment_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Submit a DRAFT customer receipt for checker verification."""
    try:
        pmt = ReceivablesService.submit_payment(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            submitted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/invoice-payments/{payment_id}/verify", response_model=PaymentResponse)
def verify_customer_payment(
    business_id: str,
    payment_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Verify a staged customer receipt under Maker/Checker SoD and post to GL."""
    try:
        pmt = ReceivablesService.verify_payment(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            verified_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=payload.allow_emergency_override if payload else False,
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        return pmt
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "InvoicePayment", payment_id, e)
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/invoice-payments/{payment_id}/reject", response_model=PaymentResponse)
def reject_customer_payment(
    business_id: str,
    payment_id: str,
    payload: _RejectBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Reject a staged customer receipt with mandatory rationale."""
    try:
        pmt = ReceivablesService.reject_payment(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            rejected_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            rejection_reason=payload.rejection_reason,
        )
        db.commit()
        return pmt
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


def _load_payment_audit_map(
    db: Session, business_id: str, target_entity: str, payment_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Load immutable audit history grouped by payment ID for queue review."""
    if not payment_ids:
        return {}
    events = (
        db.execute(
            select(FinancialAuditEvent)
            .where(
                FinancialAuditEvent.business_id == business_id,
                FinancialAuditEvent.target_entity == target_entity,
                FinancialAuditEvent.target_id.in_(payment_ids),
            )
            .order_by(desc(FinancialAuditEvent.event_timestamp))
        )
        .scalars()
        .all()
    )
    grouped: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        grouped.setdefault(ev.target_id, []).append(
            {
                "id": ev.id,
                "actor_id": ev.actor_id,
                "actor_role": ev.actor_role,
                "event_category": ev.event_category,
                "event_timestamp": ev.event_timestamp.isoformat(),
                "rationale": ev.rationale,
                "change_summary": ev.change_summary,
            }
        )
    return grouped


@router.get("/{business_id}/invoice-payments")
def list_customer_payments_queue(
    business_id: str,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """List tenant-scoped AR customer receipts with invoice/customer metadata and audit trail."""
    stmt = (
        select(InvoicePayment, Invoice, Customer)
        .join(Invoice, InvoicePayment.invoice_id == Invoice.id)
        .outerjoin(Customer, Invoice.customer_id == Customer.id)
        .where(InvoicePayment.business_id == business_id)
    )
    if status_filter and status_filter.strip():
        st = status_filter.strip().upper()
        if st == "AWAITING_REVIEW":
            stmt = stmt.where(InvoicePayment.status.in_(["DRAFT", "PENDING_APPROVAL"]))
        else:
            stmt = stmt.where(InvoicePayment.status == st)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                InvoicePayment.payment_number.ilike(pat),
                InvoicePayment.reference.ilike(pat),
                Invoice.invoice_number.ilike(pat),
                Customer.name.ilike(pat),
            )
        )
    rows = db.execute(
        stmt.order_by(desc(InvoicePayment.payment_date), desc(InvoicePayment.created_at)).limit(limit)
    ).all()
    audit_map = _load_payment_audit_map(
        db, business_id, "InvoicePayment", [pmt.id for pmt, _, _ in rows]
    )
    return [
        {
            "id": pmt.id,
            "business_id": pmt.business_id,
            "invoice_id": pmt.invoice_id,
            "invoice_number": inv.invoice_number,
            "invoice_balance_due": str(inv.balance_due),
            "customer_id": inv.customer_id,
            "customer_name": cust.name if cust else f"Customer #{inv.customer_id}",
            "payment_number": pmt.payment_number,
            "payment_date": pmt.payment_date.isoformat(),
            "amount": str(pmt.amount),
            "currency": inv.currency,
            "payment_method": pmt.payment_method,
            "reference": pmt.reference,
            "status": pmt.status,
            "journal_entry_id": pmt.journal_entry_id,
            "created_by": pmt.created_by,
            "verified_by": pmt.verified_by,
            "verified_at": pmt.verified_at.isoformat() if pmt.verified_at else None,
            "is_self_approved": pmt.is_self_approved,
            "created_at": pmt.created_at.isoformat() if pmt.created_at else None,
            "audit_history": audit_map.get(pmt.id, []),
        }
        for pmt, inv, cust in rows
    ]


@router.post("/{business_id}/invoice-payments/allocate-draft", status_code=status.HTTP_201_CREATED)
def allocate_customer_payment_drafts(
    business_id: str,
    payload: MultiInvoicePaymentAllocateRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Stage a customer receipt across one or more invoices with currency and over-allocation validation."""
    seen_ids: set[str] = set()
    allocated_total = Decimal("0")
    currencies: set[str] = set()
    for item in payload.allocations:
        if item.invoice_id in seen_ids:
            raise HTTPException(status_code=400, detail=f"Duplicate invoice '{item.invoice_id}' in allocation.")
        seen_ids.add(item.invoice_id)
        inv = db.get(Invoice, item.invoice_id)
        if not inv or inv.business_id != business_id:
            raise HTTPException(status_code=404, detail=f"Invoice '{item.invoice_id}' not found in this business.")
        if item.amount > inv.balance_due:
            raise HTTPException(
                status_code=400,
                detail=f"Allocation {item.amount} exceeds balance due {inv.balance_due} on invoice {inv.invoice_number}.",
            )
        currencies.add(inv.currency)
        allocated_total += item.amount

    if len(currencies) > 1:
        raise HTTPException(
            status_code=400,
            detail=f"Multi-currency allocation is not supported in one receipt ({', '.join(sorted(currencies))}).",
        )
    if allocated_total > payload.total_amount:
        raise HTTPException(
            status_code=400,
            detail=f"Allocated total ({allocated_total}) exceeds receipt amount ({payload.total_amount}).",
        )

    try:
        staged: list[dict[str, Any]] = []
        for item in payload.allocations:
            pmt = ReceivablesService.create_payment_draft(
                db=db,
                business_id=business_id,
                invoice_id=item.invoice_id,
                amount=item.amount,
                payment_date=payload.payment_date,
                payment_method=payload.payment_method,
                reference=payload.reference,
                created_by=auth_ctx.actor_id,
                actor_role=auth_ctx.role,
            )
            staged.append(
                {
                    "id": pmt.id,
                    "invoice_id": pmt.invoice_id,
                    "payment_number": pmt.payment_number,
                    "amount": str(pmt.amount),
                    "status": pmt.status,
                }
            )
        db.commit()
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    unapplied = payload.total_amount - allocated_total
    return {
        "currency": next(iter(currencies)),
        "total_payment_amount": str(payload.total_amount),
        "allocated_total": str(allocated_total),
        "unapplied_amount": str(unapplied),
        "reconciliation_status": "FULLY_APPLIED" if unapplied == Decimal(0) else "PARTIALLY_APPLIED",
        "payments": staged,
    }


@router.post(
    "/{business_id}/credit-notes",
    response_model=CreditNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_customer_credit_note(
    business_id: str,
    payload: CreditNoteCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a customer credit note in DRAFT status."""
    try:
        lines_dict = [l.model_dump() for l in payload.lines]
        cn = ReceivablesService.create_credit_note(
            db=db,
            business_id=business_id,
            customer_id=payload.customer_id,
            credit_note_date=payload.credit_note_date,
            reason=payload.reason,
            lines_data=lines_dict,
            invoice_id=payload.invoice_id,
            currency=payload.currency,
            credit_note_number=payload.credit_note_number,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return cn
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/credit-notes/{credit_note_id}/issue", response_model=CreditNoteResponse
)
def issue_customer_credit_note(
    business_id: str,
    credit_note_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Issue customer credit note and post reversal voucher to General Ledger."""
    try:
        cn = ReceivablesService.issue_credit_note(
            db,
            business_id,
            credit_note_id,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return cn
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="CreditNote",
            target_id=credit_note_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/customers/{customer_id}/statement")
def get_customer_statement(
    business_id: str,
    customer_id: int,
    as_of_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Compile customer statement of account."""
    try:
        return ReceivablesService.get_customer_statement(db, business_id, customer_id, as_of_date)
    except ReceivablesError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/ar-aging")
def get_ar_aging_report(
    business_id: str,
    as_of_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate Accounts Receivable aging schedule (0-30, 31-60, 61-90, 91+ days)."""
    return ReceivablesService.get_ar_aging_report(db, business_id, as_of_date)


# ==============================================================================
# ACCOUNTS PAYABLE ENDPOINTS
# ==============================================================================


@router.post(
    "/{business_id}/suppliers", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED
)
def create_supplier(
    business_id: str,
    payload: SupplierCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Register a new trade creditor / vendor."""
    try:
        sup = PayablesService.create_supplier(
            db=db,
            business_id=business_id,
            supplier_name=payload.supplier_name,
            supplier_code=payload.supplier_code,
            tax_id=payload.tax_id,
            email=payload.email,
            phone=payload.phone,
            payment_terms=payload.payment_terms,
        )
        db.commit()
        return sup
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/vendor-bills",
    response_model=VendorBillResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_vendor_bill(
    business_id: str,
    payload: VendorBillCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a new vendor bill in DRAFT status with duplicate invoice detection."""
    try:
        lines_dict = [l.model_dump() for l in payload.lines]
        bill = PayablesService.create_vendor_bill(
            db=db,
            business_id=business_id,
            supplier_id=payload.supplier_id,
            bill_number=payload.bill_number,
            bill_date=payload.bill_date,
            due_date=payload.due_date,
            lines_data=lines_dict,
            payment_terms=payload.payment_terms,
            currency=payload.currency,
            expense_category=payload.expense_category,
            tax_jurisdiction=payload.tax_jurisdiction,
            tax_policy_reference=payload.tax_policy_reference,
            is_tax_recoverable=payload.is_tax_recoverable,
            document_reference=payload.document_reference,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        return bill
    except DuplicateBillError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e))
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{business_id}/vendor-bills/{bill_id}", response_model=VendorBillResponse)
def update_draft_vendor_bill(
    business_id: str,
    bill_id: str,
    payload: VendorBillUpdate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Update allowed fields (including VAT policy evidence) on a DRAFT vendor bill prior to approval."""
    try:
        bill = PayablesService.update_draft_vendor_bill(
            db,
            business_id,
            bill_id,
            due_date=payload.due_date,
            tax_jurisdiction=payload.tax_jurisdiction,
            tax_policy_reference=payload.tax_policy_reference,
            is_tax_recoverable=payload.is_tax_recoverable,
            document_reference=payload.document_reference,
            updated_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return bill
    except PayablesError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/vendor-bills/{bill_id}/approve", response_model=VendorBillResponse)
def approve_vendor_bill(
    business_id: str,
    bill_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Approve vendor bill and post recognition voucher to General Ledger."""
    try:
        bill = PayablesService.approve_bill(
            db,
            business_id,
            bill_id,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return bill
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="VendorBill",
            target_id=bill_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/vendor-bills/{bill_id}/payments",
    response_model=BillPaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_bill_payment(
    business_id: str,
    bill_id: str,
    payload: BillPaymentCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Record supplier settlement and post disbursement voucher to General Ledger."""
    try:
        pmt = PayablesService.record_bill_payment(
            db=db,
            business_id=business_id,
            bill_id=bill_id,
            amount=payload.amount,
            payment_date=payload.payment_date,
            payment_method=payload.payment_method,
            reference=payload.reference,
            payment_number=payload.payment_number,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="BillPayment",
            target_id=payload.payment_number or bill_id,
            change_summary={
                "error": str(e),
                "bill_id": bill_id,
                "payment_number": payload.payment_number,
            },
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/vendor-bills/{bill_id}/payments/draft",
    response_model=BillPaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_bill_payment_draft(
    business_id: str,
    bill_id: str,
    payload: BillPaymentCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Stage a supplier payment in DRAFT status for Maker/Checker authorization."""
    try:
        pmt = PayablesService.create_bill_payment_draft(
            db=db,
            business_id=business_id,
            bill_id=bill_id,
            amount=payload.amount,
            payment_date=payload.payment_date,
            payment_method=payload.payment_method,
            reference=payload.reference,
            payment_number=payload.payment_number,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{business_id}/bill-payments/{payment_id}", response_model=BillPaymentResponse)
def update_bill_payment_draft(
    business_id: str,
    payment_id: str,
    payload: _DraftUpdateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Modify a BillPayment while in DRAFT; blocked after submission or authorization."""
    try:
        pmt = PayablesService.update_bill_payment_draft(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            amount=payload.amount,
            reference=payload.reference,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "BillPayment", payment_id, e)
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bill-payments/{payment_id}/submit", response_model=BillPaymentResponse)
def submit_bill_payment(
    business_id: str,
    payment_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Submit a DRAFT bill payment for checker authorization."""
    try:
        pmt = PayablesService.submit_bill_payment(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            submitted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return pmt
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/bill-payments/{payment_id}/authorize", response_model=BillPaymentResponse
)
def authorize_bill_payment(
    business_id: str,
    payment_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Authorize a staged bill payment under Maker/Checker SoD and post settlement to GL."""
    try:
        pmt = PayablesService.authorize_bill_payment(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            authorized_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=payload.allow_emergency_override if payload else False,
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        return pmt
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "BillPayment", payment_id, e)
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bill-payments/{payment_id}/reject", response_model=BillPaymentResponse)
def reject_bill_payment(
    business_id: str,
    payment_id: str,
    payload: _RejectBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Reject a staged bill payment with mandatory rationale."""
    try:
        pmt = PayablesService.reject_bill_payment(
            db=db,
            business_id=business_id,
            payment_id=payment_id,
            rejected_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            rejection_reason=payload.rejection_reason,
        )
        db.commit()
        return pmt
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/bill-payments")
def list_supplier_payments_queue(
    business_id: str,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """List tenant-scoped AP supplier payments with bill/supplier metadata and audit trail."""
    stmt = (
        select(BillPayment, VendorBill, Supplier)
        .join(VendorBill, BillPayment.bill_id == VendorBill.id)
        .outerjoin(Supplier, VendorBill.supplier_id == Supplier.id)
        .where(BillPayment.business_id == business_id)
    )
    if status_filter and status_filter.strip():
        st = status_filter.strip().upper()
        if st == "AWAITING_REVIEW":
            stmt = stmt.where(BillPayment.status.in_(["DRAFT", "PENDING_APPROVAL"]))
        else:
            stmt = stmt.where(BillPayment.status == st)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                BillPayment.payment_number.ilike(pat),
                BillPayment.reference.ilike(pat),
                VendorBill.bill_number.ilike(pat),
                Supplier.supplier_name.ilike(pat),
            )
        )
    rows = db.execute(
        stmt.order_by(desc(BillPayment.payment_date), desc(BillPayment.created_at)).limit(limit)
    ).all()
    audit_map = _load_payment_audit_map(
        db, business_id, "BillPayment", [pmt.id for pmt, _, _ in rows]
    )
    return [
        {
            "id": pmt.id,
            "business_id": pmt.business_id,
            "bill_id": pmt.bill_id,
            "bill_number": bill.bill_number,
            "bill_balance_due": str(bill.balance_due),
            "supplier_id": bill.supplier_id,
            "supplier_name": sup.supplier_name if sup else f"Supplier {bill.supplier_id}",
            "payment_number": pmt.payment_number,
            "payment_date": pmt.payment_date.isoformat(),
            "amount": str(pmt.amount),
            "currency": bill.currency,
            "payment_method": pmt.payment_method,
            "reference": pmt.reference,
            "status": pmt.status,
            "journal_entry_id": pmt.journal_entry_id,
            "created_by": pmt.created_by,
            "authorized_by": pmt.authorized_by,
            "authorized_at": pmt.authorized_at.isoformat() if pmt.authorized_at else None,
            "is_self_approved": pmt.is_self_approved,
            "created_at": pmt.created_at.isoformat() if pmt.created_at else None,
            "audit_history": audit_map.get(pmt.id, []),
        }
        for pmt, bill, sup in rows
    ]


@router.post("/{business_id}/bill-payments/allocate-draft", status_code=status.HTTP_201_CREATED)
def allocate_supplier_payment_drafts(
    business_id: str,
    payload: MultiBillPaymentAllocateRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Stage a supplier payment across one or more vendor bills with currency and over-allocation validation."""
    seen_ids: set[str] = set()
    allocated_total = Decimal("0")
    currencies: set[str] = set()
    for item in payload.allocations:
        if item.bill_id in seen_ids:
            raise HTTPException(status_code=400, detail=f"Duplicate vendor bill '{item.bill_id}' in allocation.")
        seen_ids.add(item.bill_id)
        bill = db.get(VendorBill, item.bill_id)
        if not bill or bill.business_id != business_id:
            raise HTTPException(status_code=404, detail=f"Vendor bill '{item.bill_id}' not found in this business.")
        if item.amount > bill.balance_due:
            raise HTTPException(
                status_code=400,
                detail=f"Allocation {item.amount} exceeds balance due {bill.balance_due} on bill {bill.bill_number}.",
            )
        currencies.add(bill.currency)
        allocated_total += item.amount

    if len(currencies) > 1:
        raise HTTPException(
            status_code=400,
            detail=f"Multi-currency allocation is not supported in one payment ({', '.join(sorted(currencies))}).",
        )
    if allocated_total > payload.total_amount:
        raise HTTPException(
            status_code=400,
            detail=f"Allocated total ({allocated_total}) exceeds payment amount ({payload.total_amount}).",
        )

    try:
        staged: list[dict[str, Any]] = []
        for item in payload.allocations:
            pmt = PayablesService.create_bill_payment_draft(
                db=db,
                business_id=business_id,
                bill_id=item.bill_id,
                amount=item.amount,
                payment_date=payload.payment_date,
                payment_method=payload.payment_method,
                reference=payload.reference,
                created_by=auth_ctx.actor_id,
                actor_role=auth_ctx.role,
            )
            staged.append(
                {
                    "id": pmt.id,
                    "bill_id": pmt.bill_id,
                    "payment_number": pmt.payment_number,
                    "amount": str(pmt.amount),
                    "status": pmt.status,
                }
            )
        db.commit()
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

    unapplied = payload.total_amount - allocated_total
    return {
        "currency": next(iter(currencies)),
        "total_payment_amount": str(payload.total_amount),
        "allocated_total": str(allocated_total),
        "unapplied_amount": str(unapplied),
        "reconciliation_status": "FULLY_APPLIED" if unapplied == Decimal(0) else "PARTIALLY_APPLIED",
        "payments": staged,
    }


@router.post(
    "/{business_id}/supplier-credit-notes",
    response_model=SupplierCreditNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_supplier_credit_note(
    business_id: str,
    payload: SupplierCreditNoteCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Record and post a supplier credit note."""
    try:
        cn = PayablesService.create_supplier_credit_note(
            db=db,
            business_id=business_id,
            supplier_id=payload.supplier_id,
            credit_note_number=payload.credit_note_number,
            credit_note_date=payload.credit_note_date,
            reason=payload.reason,
            total_amount=payload.total_amount,
            bill_id=payload.bill_id,
            subtotal=payload.subtotal,
            tax_amount=payload.tax_amount,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return cn
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="SupplierCreditNote",
            target_id=payload.credit_note_number,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except (PayablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/ap-aging")
def get_ap_aging_report(
    business_id: str,
    as_of_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate Accounts Payable aging schedule (0-30, 31-60, 61-90, 91+ days)."""
    return PayablesService.get_ap_aging_report(db, business_id, as_of_date)


# ==============================================================================
# PURCHASES AND EXPENSES ENDPOINTS
# ==============================================================================


@router.post(
    "/{business_id}/expenses",
    response_model=ExpenseRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_operational_expense(
    business_id: str,
    payload: ExpenseRecordRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Record business expenditure, validate tax references, and post to General Ledger."""
    try:
        res = PurchasesAndExpensesService.record_and_post_expense(
            db=db,
            business_id=business_id,
            expense_date=payload.expense_date,
            category=payload.category,
            description=payload.description,
            amount=payload.amount,
            tax_amount=payload.tax_amount,
            tax_jurisdiction=payload.tax_jurisdiction,
            tax_policy_reference=payload.tax_policy_reference,
            is_tax_recoverable=payload.is_tax_recoverable,
            payment_method=payload.payment_method,
            document_reference=payload.document_reference,
            approved_by=auth_ctx.actor_id,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return res
    except (ExpenseWorkflowError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/expenses/draft", status_code=status.HTTP_201_CREATED)
def create_operational_expense_draft(
    business_id: str,
    payload: ExpenseRecordRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create an operational expense in DRAFT status for Maker/Checker approval."""
    try:
        exp = PurchasesAndExpensesService.create_expense_draft(
            db=db,
            business_id=business_id,
            expense_date=payload.expense_date,
            category=payload.category,
            description=payload.description,
            amount=payload.amount,
            tax_amount=payload.tax_amount,
            tax_jurisdiction=payload.tax_jurisdiction,
            tax_policy_reference=payload.tax_policy_reference,
            is_tax_recoverable=payload.is_tax_recoverable,
            payment_method=payload.payment_method,
            document_reference=payload.document_reference,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "id": exp.id,
            "status": exp.status,
            "amount": str(exp.amount),
            "created_by": exp.created_by,
        }
    except (ExpenseWorkflowError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{business_id}/expenses/{expense_id}")
def update_operational_expense_draft(
    business_id: str,
    expense_id: int,
    payload: _DraftUpdateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Modify an operational expense while in DRAFT; blocked after submission or approval."""
    try:
        exp = PurchasesAndExpensesService.update_expense_draft(
            db=db,
            business_id=business_id,
            expense_id=expense_id,
            amount=payload.amount,
            description=payload.description,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "id": exp.id,
            "status": exp.status,
            "amount": str(exp.amount),
            "description": exp.description,
        }
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "Expense", str(expense_id), e)
    except (ExpenseWorkflowError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/expenses/{expense_id}/submit")
def submit_operational_expense(
    business_id: str,
    expense_id: int,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Submit a DRAFT expense for checker approval."""
    try:
        exp = PurchasesAndExpensesService.submit_expense(
            db=db,
            business_id=business_id,
            expense_id=expense_id,
            submitted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {"id": exp.id, "status": exp.status, "amount": str(exp.amount)}
    except (ExpenseWorkflowError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/expenses/{expense_id}/approve", response_model=ExpenseRecordResponse)
def approve_operational_expense(
    business_id: str,
    expense_id: int,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Approve a staged operational expense under Maker/Checker SoD and post to GL."""
    try:
        res = PurchasesAndExpensesService.approve_expense(
            db=db,
            business_id=business_id,
            expense_id=expense_id,
            approved_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=payload.allow_emergency_override if payload else False,
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        return res
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "Expense", str(expense_id), e)
    except (ExpenseWorkflowError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/expenses/{expense_id}/reject")
def reject_operational_expense(
    business_id: str,
    expense_id: int,
    payload: _RejectBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Reject a staged operational expense with mandatory rationale."""
    try:
        exp = PurchasesAndExpensesService.reject_expense(
            db=db,
            business_id=business_id,
            expense_id=expense_id,
            rejected_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            rejection_reason=payload.rejection_reason,
        )
        db.commit()
        return {
            "id": exp.id,
            "status": exp.status,
            "rejected_by": exp.rejected_by,
            "rejection_reason": exp.rejection_reason,
        }
    except (ExpenseWorkflowError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# INVENTORY ACCOUNTING ENDPOINTS
# ==============================================================================


@router.post(
    "/{business_id}/inventory/receipts",
    response_model=InventoryMovementResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_inventory_receipt(
    business_id: str,
    payload: StockReceiptRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Record physical stock receipt and post inventory asset capitalization."""
    try:
        mov = InventoryAccountingService.record_receipt(
            db=db,
            business_id=business_id,
            product_id=payload.product_id,
            quantity=payload.quantity,
            unit_cost=payload.unit_cost,
            reference=payload.reference,
            movement_date=payload.movement_date,
            payment_method=payload.payment_method,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return mov
    except (InventoryAccountingError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/inventory/adjustments",
    response_model=InventoryMovementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_stocktake_adjustment(
    business_id: str,
    payload: StockAdjustmentRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a draft physical stock adjustment pending approval."""
    try:
        mov = InventoryAccountingService.create_stock_adjustment(
            db=db,
            business_id=business_id,
            product_id=payload.product_id,
            counted_quantity=payload.counted_quantity,
            reason_code=payload.reason_code,
            movement_date=payload.movement_date,
            reference=payload.reference,
        )
        db.commit()
        return mov
    except (InventoryAccountingError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/inventory/adjustments/{movement_id}/approve",
    response_model=InventoryMovementResponse,
)
def approve_stocktake_adjustment(
    business_id: str,
    movement_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Approve stock adjustment and post shrinkage/gain journal to General Ledger."""
    try:
        mov = InventoryAccountingService.approve_and_post_adjustment(
            db,
            business_id,
            movement_id,
            approved_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return mov
    except (InventoryAccountingError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/inventory/reconciliation")
def reconcile_inventory(
    business_id: str,
    as_of_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Reconcile operational stock records with General Ledger Account 1210."""
    return InventoryAccountingService.reconcile_inventory_with_gl(db, business_id, as_of_date)


# ==============================================================================
# FIXED ASSETS ENDPOINTS
# ==============================================================================


@router.post(
    "/{business_id}/fixed-assets",
    response_model=FixedAssetResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_fixed_asset(
    business_id: str,
    payload: FixedAssetCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Register a capital fixed asset in DRAFT status."""
    try:
        asset = FixedAssetService.create_asset(
            db=db,
            business_id=business_id,
            name=payload.name,
            acquisition_date=payload.acquisition_date,
            acquisition_cost=payload.acquisition_cost,
            useful_life_months=payload.useful_life_months,
            category=payload.category,
            salvage_value=payload.salvage_value,
            asset_tag=payload.asset_tag,
            notes=payload.notes,
        )
        db.commit()
        return asset
    except (FixedAssetError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/fixed-assets/{asset_id}/capitalize", response_model=FixedAssetResponse)
def capitalize_fixed_asset(
    business_id: str,
    asset_id: str,
    payload: CapitalizeAssetRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Capitalize asset, post initial GL voucher, and generate depreciation schedule."""
    try:
        asset = FixedAssetService.capitalize_asset(
            db=db,
            business_id=business_id,
            asset_id=asset_id,
            capitalized_by=auth_ctx.actor_id,
            payment_source_account=payload.payment_source_account,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return asset
    except (FixedAssetError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/fixed-assets/{asset_id}/depreciate/{period_number}")
def post_asset_depreciation_period(
    business_id: str,
    asset_id: str,
    period_number: int,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Post monthly depreciation schedule voucher to General Ledger."""
    try:
        sched = FixedAssetService.post_depreciation_entry(
            db,
            business_id,
            asset_id,
            period_number,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "schedule_id": sched.id,
            "period_number": sched.period_number,
            "depreciation_amount": str(sched.depreciation_amount),
            "journal_entry_id": sched.journal_entry_id,
            "status": "POSTED",
        }
    except (FixedAssetError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/fixed-assets/{asset_id}/dispose", response_model=FixedAssetResponse)
def dispose_fixed_asset(
    business_id: str,
    asset_id: str,
    payload: AssetDisposalRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Dispose of capital asset and recognize Gain/Loss on Disposal in General Ledger."""
    try:
        asset = FixedAssetService.dispose_asset(
            db=db,
            business_id=business_id,
            asset_id=asset_id,
            disposal_date=payload.disposal_date,
            proceeds=payload.proceeds,
            disposed_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return asset
    except (FixedAssetError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/fixed-assets/reconciliation")
def reconcile_fixed_assets(
    business_id: str,
    as_of_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Reconcile fixed asset register totals with General Ledger accounts 1500 and 1700."""
    return FixedAssetService.reconcile_assets_with_gl(db, business_id, as_of_date)


# ==============================================================================
# FINANCIAL STATEMENTS ENDPOINTS
# ==============================================================================


@router.get("/{business_id}/statements/income-statement")
def get_income_statement(
    business_id: str,
    start_date: date = Query(...),
    end_date: date = Query(...),
    comparative_start_date: date | None = Query(None),
    comparative_end_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate formal Profit and Loss (Income Statement) directly from posted ledger lines."""
    return FinancialStatementService.generate_income_statement(
        db, business_id, start_date, end_date, comparative_start_date, comparative_end_date
    )


@router.get("/{business_id}/statements/balance-sheet")
def get_balance_sheet(
    business_id: str,
    as_of_date: date | None = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate formal Balance Sheet directly from posted ledger balances."""
    return FinancialStatementService.generate_balance_sheet(db, business_id, as_of_date)


@router.get("/{business_id}/statements/cash-flow")
def get_cash_flow_statement(
    business_id: str,
    start_date: date = Query(...),
    end_date: date = Query(...),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate formal Statement of Cash Flows using direct cash movement analysis."""
    return FinancialStatementService.generate_cash_flow_statement(
        db, business_id, start_date, end_date
    )


@router.get("/{business_id}/statements/account-activity/{account_code}")
def get_account_activity(
    business_id: str,
    account_code: str,
    start_date: date = Query(...),
    end_date: date = Query(...),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate chronological account ledger card with running balances."""
    try:
        return FinancialStatementService.get_account_ledger_activity(
            db, business_id, account_code, start_date, end_date
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ==============================================================================
# PERIOD CLOSING ENDPOINTS
# ==============================================================================


@router.get("/{business_id}/periods/{period_id}/pre-close-checks")
def get_pre_close_checks(
    business_id: str,
    period_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Run comprehensive pre-close reconciliation and audit gates."""
    try:
        return PeriodClosingService.run_pre_close_checks(db, business_id, period_id)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="AccountingPeriod",
            target_id=period_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except PeriodCloseError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/periods/{period_id}/close")
def close_accounting_period(
    business_id: str,
    period_id: str,
    payload: PeriodCloseRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Lock and close fiscal accounting period."""
    try:
        period = PeriodClosingService.close_period(
            db,
            business_id,
            period_id,
            closed_by=auth_ctx.actor_id,
            force=payload.force,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "period_id": period.id,
            "period_code": period.period_code,
            "is_closed": period.is_closed,
            "closed_at": period.closed_at.isoformat() if period.closed_at else None,
            "closed_by": period.closed_by,
        }
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="AccountingPeriod",
            target_id=period_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except PeriodCloseError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/periods/{period_id}/reopen")
def reopen_accounting_period(
    business_id: str,
    period_id: str,
    payload: PeriodReopenRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_owner),
    db: Session = Depends(get_db),
) -> Any:
    """Reopen closed accounting period through an owner-authorized audit process."""
    try:
        period = PeriodClosingService.reopen_period(
            db,
            business_id,
            period_id,
            reopened_by=auth_ctx.actor_id,
            justification=payload.justification,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "period_id": period.id,
            "period_code": period.period_code,
            "is_closed": period.is_closed,
            "status": "REOPENED",
        }
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        db.rollback()
        record_isolated_security_audit(
            business_id=business_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            event_category="SOD_VIOLATION_BLOCKED",
            target_entity="AccountingPeriod",
            target_id=period_id,
            change_summary={"error": str(e)},
            rationale="Maker/Checker separation of duties violation",
            bind=db.get_bind(),
        )
        raise HTTPException(status_code=403, detail=str(e))
    except PeriodCloseError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# CORE GENERAL LEDGER, COA, AUDIT & POS BRIDGE ENDPOINTS (R4 INTEGRATION)
# ==============================================================================


class _JournalLineInput(BaseModel):
    account_id: str
    debit_amount: Decimal = Decimal("0.0000")
    credit_amount: Decimal = Decimal("0.0000")
    description: str | None = None


class _JournalDraftCreateBody(BaseModel):
    entry_date: date
    accounting_date: date | None = None
    description: str
    lines: list[_JournalLineInput]
    memo: str | None = None


class _JournalReverseBody(BaseModel):
    reversal_date: date | None = None
    reason: str | None = None


def _serialize_journal(entry: Any) -> dict[str, Any]:
    return {
        "id": entry.id,
        "business_id": entry.business_id,
        "entry_number": entry.entry_number,
        "entry_date": entry.entry_date.isoformat() if entry.entry_date else None,
        "accounting_date": entry.accounting_date.isoformat() if entry.accounting_date else None,
        "description": entry.description,
        "status": entry.status,
        "source_type": entry.source_type,
        "source_id": entry.source_id,
        "created_by": entry.created_by,
        "posted_by": entry.posted_by,
        "is_self_approved": bool(getattr(entry, "is_self_approved", False)),
        "chain_sequence": getattr(entry, "chain_sequence", None),
        "entry_hash": getattr(entry, "entry_hash", None),
        "lines": [
            {
                "id": ln.id,
                "account_id": ln.account_id,
                "debit_amount": str(ln.debit_amount),
                "credit_amount": str(ln.credit_amount),
                "description": ln.description,
            }
            for ln in getattr(entry, "lines", []) or []
        ],
    }


@router.get("/{business_id}/coa")
def get_chart_of_accounts(
    business_id: str,
    account_type: str | None = Query(None),
    is_active: bool | None = Query(None),
    db: Session = Depends(get_db),
) -> Any:
    """List tenant Chart of Accounts."""
    accounts = ChartOfAccountsService.list_accounts(
        db, business_id, account_type=account_type, is_active=is_active
    )
    return [
        {
            "id": a.id,
            "account_code": a.account_code,
            "account_name": a.account_name,
            "account_type": a.account_type,
            "account_subtype": a.account_subtype,
            "normal_balance": a.normal_balance,
            "currency": a.currency,
            "is_active": a.is_active,
        }
        for a in accounts
    ]


@router.post("/{business_id}/coa/ensure-control-accounts")
def ensure_coa_control_accounts(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Idempotently ensure control accounts (1310 Vendor Prepayments, 2150 Customer Advances) exist."""
    biz = db.get(Business, business_id)
    currency = biz.currency if biz and biz.currency else "AED"
    try:
        result = ChartOfAccountsService.ensure_control_accounts(
            db, business_id, currency=currency
        )
        if result["created_codes"]:
            db.add(
                FinancialAuditEvent(
                    business_id=business_id,
                    actor_id=auth_ctx.user.id,
                    actor_role=auth_ctx.role,
                    event_category="ACCOUNT_CHANGE",
                    target_entity="Account",
                    target_id=business_id,
                    change_summary={
                        "action": "ENSURE_CONTROL_ACCOUNTS",
                        "created_codes": result["created_codes"],
                        "currency": currency,
                    },
                    rationale="WP-19 idempotent control-account mapping",
                )
            )
        db.commit()
        return result
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{business_id}/trial-balance")
def get_trial_balance(
    business_id: str,
    as_of_date: date | None = Query(None),
    start_date: date | None = Query(None),
    db: Session = Depends(get_db),
) -> Any:
    """Generate double-entry Trial Balance from posted GL activity."""
    return TrialBalanceService.generate_trial_balance(
        db, business_id, as_of_date=as_of_date, start_date=start_date
    )


@router.get("/{business_id}/journals")
def list_journal_entries(
    business_id: str,
    entry_status: str | None = Query(None, alias="status"),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    source_type: str | None = Query(None),
    db: Session = Depends(get_db),
) -> Any:
    """List tenant journal entries filtered by status/date/source."""
    entries = LedgerService.list_entries(
        db,
        business_id,
        status=entry_status,
        start_date=start_date,
        end_date=end_date,
        source_type=source_type,
    )
    return [_serialize_journal(e) for e in entries]


@router.post("/{business_id}/journals", status_code=status.HTTP_201_CREATED)
def create_draft_journal_entry(
    business_id: str,
    payload: _JournalDraftCreateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a DRAFT manual journal entry attributed to authenticated maker."""
    try:
        entry = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=payload.entry_date,
            accounting_date=payload.accounting_date or payload.entry_date,
            description=payload.description,
            lines=[ln.model_dump() for ln in payload.lines],
            memo=payload.memo,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        db.refresh(entry)
        return _serialize_journal(entry)
    except (LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/journals/{entry_id}/post")
def post_draft_journal_entry(
    business_id: str,
    entry_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Post a DRAFT journal entry under R1 Maker/Checker dual control and V2 hash chaining."""
    try:
        entry = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=entry_id,
            posted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=bool(payload and payload.allow_emergency_override),
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        db.refresh(entry)
        return _serialize_journal(entry)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "JournalEntry", entry_id, e)
    except (LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/journals/{entry_id}/reverse")
def reverse_posted_journal_entry(
    business_id: str,
    entry_id: str,
    payload: _JournalReverseBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Create and post a linked compensating reversal entry for a POSTED journal."""
    try:
        original, reversal = LedgerService.reverse_entry(
            db=db,
            business_id=business_id,
            entry_id=entry_id,
            reversal_date=payload.reversal_date if payload else None,
            reason=payload.reason if payload else None,
            reversed_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "original_entry_id": original.id,
            "reversal_entry_id": reversal.id,
            "reversal_entry_number": reversal.entry_number,
            "status": reversal.status,
        }
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "JournalEntry", entry_id, e)
    except (LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/ledger/verify")
def verify_tenant_ledger_integrity(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    """Verify cryptographic V1/V2 hash chain and HMAC signatures for tenant ledger."""
    chain_result = verify_business_ledger_chain(db, business_id)
    return {k: v for k, v in chain_result.items() if k != "posted_entries"}


@router.get("/{business_id}/audit-events")
def list_financial_audit_events(
    business_id: str,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> Any:
    """List immutable append-only FinancialAuditEvent records for the tenant."""
    events = (
        db.execute(
            select(FinancialAuditEvent)
            .where(FinancialAuditEvent.business_id == business_id)
            .order_by(
                desc(FinancialAuditEvent.event_timestamp), desc(FinancialAuditEvent.audit_sequence)
            )
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": ev.id,
            "actor_id": ev.actor_id,
            "actor_role": ev.actor_role,
            "event_timestamp": ev.event_timestamp.isoformat() if ev.event_timestamp else None,
            "event_category": ev.event_category,
            "target_entity": ev.target_entity,
            "target_id": ev.target_id,
            "change_summary": ev.change_summary,
            "rationale": ev.rationale,
            "audit_sequence": ev.audit_sequence,
            "event_hash": ev.event_hash,
        }
        for ev in events
    ]


@router.post("/{business_id}/pos-bridge/sync-sale/{sale_id}")
def sync_single_sale_to_ledger(
    business_id: str,
    sale_id: int,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Synchronize an operational retail Sale into a canonical double-entry journal idempotently."""
    try:
        res = POSBridgeService.sync_sale_to_ledger(
            db, business_id, sale_id, posted_by=auth_ctx.actor_id
        )
        db.commit()
        return res
    except (BridgeError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/pos-bridge/sync-all")
def sync_all_operational_sales_and_expenses(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Batch-sync all unposted operational Sales and Expenses into the General Ledger."""
    try:
        res = POSBridgeService.sync_all_operational_data(
            db, business_id, posted_by=auth_ctx.actor_id
        )
        db.commit()
        return res
    except (BridgeError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/pos-bridge/reconcile")
def reconcile_pos_bridge_ledger(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    """Reconcile completed operational sales and expenses against posted General Ledger vouchers."""
    return POSBridgeService.reconcile_operational_vs_ledger(db, business_id)


# ==============================================================================
# R5 ESSENTIAL ACCOUNTING: OPENING BALANCES, BANK RECONCILIATION, TAX & FX
# ==============================================================================


class _OpeningBalanceLineInput(BaseModel):
    account_id: str
    debit_amount: Decimal = Decimal("0.0000")
    credit_amount: Decimal = Decimal("0.0000")
    source_reference: str | None = None
    description: str | None = None


class _OpeningBalanceCreateBody(BaseModel):
    opening_date: date
    period_id: str | None = None
    currency: str = "AED"
    source_reference: str | None = None
    evidence_reference: str | None = None
    notes: str | None = None
    preserve_unknown_creator: bool = False
    lines: list[_OpeningBalanceLineInput]


class _BankAccountCreateBody(BaseModel):
    gl_account_id: str
    account_name: str
    bank_name: str
    currency: str = "AED"
    account_number_last4: str | None = None


class _BankCsvImportBody(BaseModel):
    file_name: str
    csv_content: str


class _BankMatchBody(BaseModel):
    journal_entry_id: str
    journal_line_id: str


class _BankUnmatchBody(BaseModel):
    reason: str | None = None


class _BankAdjustmentDraftBody(BaseModel):
    adjustment_type: str  # BANK_CHARGE | BANK_INTEREST
    counterpart_account_code: str | None = None
    description: str | None = None


class _TaxPolicyCreateBody(BaseModel):
    policy_code: str
    jurisdiction: str
    tax_type: str
    name: str
    rate: Decimal
    effective_from: date
    effective_to: date | None = None
    is_inclusive: bool = False
    is_exempt: bool = False
    output_tax_account_code: str = "2210"
    input_tax_account_code: str = "2220"
    evidence_reference: str | None = None


class _TaxCalculateBody(BaseModel):
    amount: Decimal
    jurisdiction: str
    tax_type: str
    as_of_date: date
    direction: str = "OUTPUT"


class _FxRateCreateBody(BaseModel):
    from_currency: str
    to_currency: str
    rate: Decimal
    effective_date: date
    source: str
    source_reference: str | None = None


class _FxRevaluationDraftBody(BaseModel):
    period_id: str
    revaluation_date: date


def _serialize_ob_batch(batch: Any) -> dict[str, Any]:
    return {
        "id": batch.id,
        "business_id": batch.business_id,
        "period_id": batch.period_id,
        "opening_date": batch.opening_date.isoformat(),
        "currency": batch.currency,
        "status": batch.status,
        "source_reference": batch.source_reference,
        "evidence_reference": batch.evidence_reference,
        "notes": batch.notes,
        "total_debits": str(batch.total_debits),
        "total_credits": str(batch.total_credits),
        "created_by": batch.created_by,
        "submitted_by": batch.submitted_by,
        "approved_by": batch.approved_by,
        "posted_by": batch.posted_by,
        "is_self_approved": batch.is_self_approved,
        "journal_entry_id": batch.journal_entry_id,
        "lines": [
            {
                "id": ln.id,
                "account_id": ln.account_id,
                "debit_amount": str(ln.debit_amount),
                "credit_amount": str(ln.credit_amount),
                "source_reference": ln.source_reference,
                "description": ln.description,
            }
            for ln in (batch.lines or [])
        ],
    }


def _serialize_bank_txn(t: Any) -> dict[str, Any]:
    return {
        "id": t.id,
        "bank_account_id": t.bank_account_id,
        "statement_import_id": t.statement_import_id,
        "transaction_date": t.transaction_date.isoformat(),
        "value_date": t.value_date.isoformat() if t.value_date else None,
        "reference": t.reference,
        "description": t.description,
        "amount": str(t.amount),
        "currency": t.currency,
        "running_balance": str(t.running_balance) if t.running_balance is not None else None,
        "reconciliation_status": t.reconciliation_status,
        "matched_journal_entry_id": t.matched_journal_entry_id,
        "matched_journal_line_id": t.matched_journal_line_id,
        "matched_by": t.matched_by,
        "adjustment_type": t.adjustment_type,
        "adjustment_journal_entry_id": t.adjustment_journal_entry_id,
    }


@router.get("/{business_id}/opening-balances")
def list_opening_balance_batches(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    return [_serialize_ob_batch(b) for b in OpeningBalanceService.list_batches(db, business_id)]


@router.post("/{business_id}/opening-balances", status_code=status.HTTP_201_CREATED)
def create_opening_balance_batch(
    business_id: str,
    payload: _OpeningBalanceCreateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        batch = OpeningBalanceService.create_batch(
            db=db,
            business_id=business_id,
            opening_date=payload.opening_date,
            lines=[ln.model_dump() for ln in payload.lines],
            period_id=payload.period_id,
            currency=payload.currency,
            source_reference=payload.source_reference,
            evidence_reference=payload.evidence_reference,
            notes=payload.notes,
            created_by=auth_ctx.actor_id,
            preserve_unknown_creator=payload.preserve_unknown_creator,
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except OpeningBalanceError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/opening-balances/{batch_id}/submit")
def submit_opening_balance_batch(
    business_id: str,
    batch_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        batch = OpeningBalanceService.submit_batch(
            db, business_id, batch_id, submitted_by=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except OpeningBalanceError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/opening-balances/{batch_id}/approve-post")
def approve_and_post_opening_balance_batch(
    business_id: str,
    batch_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        batch = OpeningBalanceService.approve_and_post_batch(
            db=db,
            business_id=business_id,
            batch_id=batch_id,
            approver_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=bool(payload and payload.allow_emergency_override),
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "OpeningBalanceBatch", batch_id, e)
    except (OpeningBalanceError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/opening-balances/{batch_id}/reject")
def reject_opening_balance_batch(
    business_id: str,
    batch_id: str,
    payload: _RejectBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        batch = OpeningBalanceService.reject_batch(
            db,
            business_id,
            batch_id,
            rejected_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            reason=payload.rejection_reason,
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except OpeningBalanceError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/opening-balances/{batch_id}/reconcile")
def reconcile_opening_balance_batch(
    business_id: str,
    batch_id: str,
    db: Session = Depends(get_db),
) -> Any:
    try:
        return OpeningBalanceService.reconcile_to_trial_balance(db, business_id, batch_id)
    except OpeningBalanceError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/{business_id}/bank-accounts")
def list_finance_bank_accounts(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    accounts = BankReconciliationService.list_bank_accounts(db, business_id)
    return [
        {
            "id": a.id,
            "business_id": a.business_id,
            "gl_account_id": a.gl_account_id,
            "account_name": a.account_name,
            "bank_name": a.bank_name,
            "account_number_last4": a.account_number_last4,
            "currency": a.currency,
            "is_active": a.is_active,
        }
        for a in accounts
    ]


@router.post("/{business_id}/bank-accounts", status_code=status.HTTP_201_CREATED)
def create_finance_bank_account(
    business_id: str,
    payload: _BankAccountCreateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        acct = BankReconciliationService.create_bank_account(
            db=db,
            business_id=business_id,
            gl_account_id=payload.gl_account_id,
            account_name=payload.account_name,
            bank_name=payload.bank_name,
            currency=payload.currency,
            account_number_last4=payload.account_number_last4,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        db.refresh(acct)
        return {
            "id": acct.id,
            "business_id": acct.business_id,
            "gl_account_id": acct.gl_account_id,
            "account_name": acct.account_name,
            "bank_name": acct.bank_name,
            "account_number_last4": acct.account_number_last4,
            "currency": acct.currency,
            "is_active": acct.is_active,
        }
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/bank-accounts/{bank_account_id}/imports")
def list_bank_statement_imports(
    business_id: str,
    bank_account_id: str,
    db: Session = Depends(get_db),
) -> Any:
    imports = BankReconciliationService.list_imports(db, business_id, bank_account_id)
    return [
        {
            "id": imp.id,
            "file_name": imp.file_name,
            "file_format": imp.file_format,
            "file_sha256": imp.file_sha256,
            "statement_start_date": imp.statement_start_date.isoformat()
            if imp.statement_start_date
            else None,
            "statement_end_date": imp.statement_end_date.isoformat()
            if imp.statement_end_date
            else None,
            "currency": imp.currency,
            "row_count": imp.row_count,
            "imported_count": imp.imported_count,
            "duplicate_skipped_count": imp.duplicate_skipped_count,
            "status": imp.status,
            "imported_by": imp.imported_by,
        }
        for imp in imports
    ]


@router.post(
    "/{business_id}/bank-accounts/{bank_account_id}/import-csv", status_code=status.HTTP_201_CREATED
)
def import_bank_statement_csv(
    business_id: str,
    bank_account_id: str,
    payload: _BankCsvImportBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        imp = BankReconciliationService.import_statement_csv(
            db=db,
            business_id=business_id,
            bank_account_id=bank_account_id,
            file_name=payload.file_name,
            csv_content=payload.csv_content,
            imported_by=auth_ctx.actor_id,
        )
        db.commit()
        db.refresh(imp)
        return {
            "id": imp.id,
            "file_name": imp.file_name,
            "file_sha256": imp.file_sha256,
            "currency": imp.currency,
            "row_count": imp.row_count,
            "imported_count": imp.imported_count,
            "duplicate_skipped_count": imp.duplicate_skipped_count,
            "status": imp.status,
        }
    except DuplicateStatementImportError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e))
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/bank-accounts/{bank_account_id}/transactions")
def list_bank_statement_transactions(
    business_id: str,
    bank_account_id: str,
    txn_status: str | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
) -> Any:
    txns = BankReconciliationService.list_transactions(
        db, business_id, bank_account_id, status_filter=txn_status
    )
    return [_serialize_bank_txn(t) for t in txns]


@router.get("/{business_id}/bank-accounts/{bank_account_id}/summary")
def get_bank_reconciliation_summary(
    business_id: str,
    bank_account_id: str,
    db: Session = Depends(get_db),
) -> Any:
    try:
        return BankReconciliationService.get_reconciliation_summary(
            db, business_id, bank_account_id
        )
    except BankReconciliationError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/{business_id}/bank-accounts/{bank_account_id}/suggestions")
def get_bank_match_suggestions(
    business_id: str,
    bank_account_id: str,
    date_window_days: int = Query(5, ge=0, le=60),
    db: Session = Depends(get_db),
) -> Any:
    try:
        return BankReconciliationService.suggest_matches(
            db, business_id, bank_account_id, date_window_days=date_window_days
        )
    except BankReconciliationError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{business_id}/bank-transactions/{txn_id}/match")
def match_bank_statement_transaction(
    business_id: str,
    txn_id: str,
    payload: _BankMatchBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        txn = BankReconciliationService.match_transaction(
            db=db,
            business_id=business_id,
            txn_id=txn_id,
            journal_entry_id=payload.journal_entry_id,
            journal_line_id=payload.journal_line_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        db.refresh(txn)
        return _serialize_bank_txn(txn)
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-transactions/{txn_id}/unmatch")
def unmatch_bank_statement_transaction(
    business_id: str,
    txn_id: str,
    payload: _BankUnmatchBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        txn = BankReconciliationService.unmatch_transaction(
            db=db,
            business_id=business_id,
            txn_id=txn_id,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            reason=payload.reason if payload else None,
        )
        db.commit()
        db.refresh(txn)
        return _serialize_bank_txn(txn)
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-transactions/{txn_id}/adjustment-draft")
def draft_bank_adjustment(
    business_id: str,
    txn_id: str,
    payload: _BankAdjustmentDraftBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        txn = BankReconciliationService.create_adjustment_draft(
            db=db,
            business_id=business_id,
            txn_id=txn_id,
            adjustment_type=payload.adjustment_type,
            counterpart_account_code=payload.counterpart_account_code,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            description=payload.description,
        )
        db.commit()
        db.refresh(txn)
        return _serialize_bank_txn(txn)
    except (BankReconciliationError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-transactions/{txn_id}/adjustment-approve")
def approve_and_post_bank_adjustment(
    business_id: str,
    txn_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        txn = BankReconciliationService.approve_and_post_adjustment(
            db=db,
            business_id=business_id,
            txn_id=txn_id,
            approver_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=bool(payload and payload.allow_emergency_override),
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        db.refresh(txn)
        return _serialize_bank_txn(txn)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "BankStatementTransaction", txn_id, e)
    except (BankReconciliationError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/tax-policies")
def list_tax_policies(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    policies = TaxAndFxService.list_tax_policies(db, business_id)
    return [
        {
            "id": p.id,
            "policy_code": p.policy_code,
            "version": p.version,
            "jurisdiction": p.jurisdiction,
            "tax_type": p.tax_type,
            "name": p.name,
            "rate": str(p.rate),
            "is_inclusive": p.is_inclusive,
            "is_exempt": p.is_exempt,
            "effective_from": p.effective_from.isoformat(),
            "effective_to": p.effective_to.isoformat() if p.effective_to else None,
            "output_tax_account_code": p.output_tax_account_code,
            "input_tax_account_code": p.input_tax_account_code,
            "evidence_reference": p.evidence_reference,
            "is_active": p.is_active,
        }
        for p in policies
    ]


@router.post("/{business_id}/tax-policies", status_code=status.HTTP_201_CREATED)
def create_tax_policy(
    business_id: str,
    payload: _TaxPolicyCreateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        p = TaxAndFxService.create_tax_policy(
            db=db,
            business_id=business_id,
            policy_code=payload.policy_code,
            jurisdiction=payload.jurisdiction,
            tax_type=payload.tax_type,
            name=payload.name,
            rate=payload.rate,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            is_inclusive=payload.is_inclusive,
            is_exempt=payload.is_exempt,
            output_tax_account_code=payload.output_tax_account_code,
            input_tax_account_code=payload.input_tax_account_code,
            evidence_reference=payload.evidence_reference,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        db.refresh(p)
        return {
            "id": p.id,
            "policy_code": p.policy_code,
            "version": p.version,
            "jurisdiction": p.jurisdiction,
            "tax_type": p.tax_type,
            "rate": str(p.rate),
        }
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/tax-policies/calculate")
def calculate_tax_preview(
    business_id: str,
    payload: _TaxCalculateBody,
    db: Session = Depends(get_db),
) -> Any:
    try:
        return TaxAndFxService.calculate_tax(
            db=db,
            business_id=business_id,
            amount=payload.amount,
            jurisdiction=payload.jurisdiction,
            tax_type=payload.tax_type,
            as_of_date=payload.as_of_date,
            direction=payload.direction,
        )
    except TaxAndFxError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/fx-rates")
def list_fx_exchange_rates(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    rates = TaxAndFxService.list_exchange_rates(db, business_id)
    return [
        {
            "id": r.id,
            "from_currency": r.from_currency,
            "to_currency": r.to_currency,
            "rate": str(r.rate),
            "effective_date": r.effective_date.isoformat(),
            "source": r.source,
            "source_reference": r.source_reference,
            "created_by": r.created_by,
        }
        for r in rates
    ]


@router.post("/{business_id}/fx-rates", status_code=status.HTTP_201_CREATED)
def record_fx_exchange_rate(
    business_id: str,
    payload: _FxRateCreateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        r = TaxAndFxService.record_exchange_rate(
            db=db,
            business_id=business_id,
            from_currency=payload.from_currency,
            to_currency=payload.to_currency,
            rate=payload.rate,
            effective_date=payload.effective_date,
            source=payload.source,
            source_reference=payload.source_reference,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        db.refresh(r)
        return {
            "id": r.id,
            "from_currency": r.from_currency,
            "to_currency": r.to_currency,
            "rate": str(r.rate),
            "effective_date": r.effective_date.isoformat(),
            "source": r.source,
        }
    except TaxAndFxConflictError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/fx-revaluations")
def list_fx_revaluation_runs(
    business_id: str,
    db: Session = Depends(get_db),
) -> Any:
    runs = TaxAndFxService.list_revaluation_runs(db, business_id)
    return [
        {
            "id": r.id,
            "period_id": r.period_id,
            "revaluation_date": r.revaluation_date.isoformat(),
            "functional_currency": r.functional_currency,
            "status": r.status,
            "unrealized_gain_loss": str(r.unrealized_gain_loss),
            "details_json": r.details_json,
            "created_by": r.created_by,
            "approved_by": r.approved_by,
            "journal_entry_id": r.journal_entry_id,
            "reversal_date": r.reversal_date.isoformat() if r.reversal_date else None,
            "reversal_journal_entry_id": r.reversal_journal_entry_id,
        }
        for r in runs
    ]


@router.post("/{business_id}/fx-revaluations/draft", status_code=status.HTTP_201_CREATED)
def create_fx_revaluation_draft(
    business_id: str,
    payload: _FxRevaluationDraftBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        run = TaxAndFxService.create_revaluation_draft(
            db=db,
            business_id=business_id,
            period_id=payload.period_id,
            revaluation_date=payload.revaluation_date,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        db.refresh(run)
        return {
            "id": run.id,
            "status": run.status,
            "unrealized_gain_loss": str(run.unrealized_gain_loss),
            "details_json": run.details_json,
        }
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/fx-revaluations/{run_id}/approve-post")
def approve_and_post_fx_revaluation(
    business_id: str,
    run_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        run = TaxAndFxService.approve_and_post_revaluation(
            db=db,
            business_id=business_id,
            run_id=run_id,
            approver_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=bool(payload and payload.allow_emergency_override),
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        db.refresh(run)
        return {
            "id": run.id,
            "status": run.status,
            "unrealized_gain_loss": str(run.unrealized_gain_loss),
            "approved_by": run.approved_by,
            "journal_entry_id": run.journal_entry_id,
            "reversal_date": run.reversal_date.isoformat() if run.reversal_date else None,
            "reversal_journal_entry_id": run.reversal_journal_entry_id,
        }
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "FxRevaluationRun", run_id, e)
    except (TaxAndFxError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# LEGACY PRE-028 GL CUTOVER & INITIALIZATION BOUNDARY
# ==============================================================================


class _LegacyCoaInitBody(BaseModel):
    cutover_date: date
    account_mappings: dict[str, str] | None = None


class _LegacyOpeningBalancePrepareBody(BaseModel):
    opening_date: date
    lines: list[_OpeningBalanceLineInput]
    evidence_reference: str
    source_reference: str
    currency: str | None = None
    notes: str | None = None
    account_mappings: dict[str, str] | None = None


@router.get("/{business_id}/legacy-cutover/status")
def get_legacy_cutover_status(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Inspect legacy pre-028 GL initialization status without fabricating historical entries."""
    try:
        return LegacyCutoverService.get_cutover_status(db, business_id)
    except LegacyCutoverError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{business_id}/legacy-cutover/initialize-coa")
def initialize_legacy_coa(
    business_id: str,
    payload: _LegacyCoaInitBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Idempotently seed COA, validate account mappings, and ensure an open cutover period."""
    try:
        res = LegacyCutoverService.initialize_coa_and_period(
            db=db,
            business_id=business_id,
            cutover_date=payload.cutover_date,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            account_mappings=payload.account_mappings,
        )
        db.commit()
        return res
    except LegacyCutoverError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/{business_id}/legacy-cutover/prepare-opening-balances", status_code=status.HTTP_201_CREATED
)
def prepare_legacy_opening_balances(
    business_id: str,
    payload: _LegacyOpeningBalancePrepareBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Draft owner-authorized legacy opening balances with documentary evidence and COA validation."""
    try:
        batch = LegacyCutoverService.prepare_opening_balances(
            db=db,
            business_id=business_id,
            opening_date=payload.opening_date,
            lines=[ln.model_dump() for ln in payload.lines],
            evidence_reference=payload.evidence_reference,
            source_reference=payload.source_reference,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            notes=payload.notes,
            currency=payload.currency,
            account_mappings=payload.account_mappings,
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except LegacyCutoverError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/legacy-cutover/{batch_id}/submit")
def submit_legacy_cutover_batch(
    business_id: str,
    batch_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Submit a prepared legacy cutover opening-balance batch for independent Checker approval."""
    try:
        batch = OpeningBalanceService.submit_batch(
            db=db,
            business_id=business_id,
            batch_id=batch_id,
            submitted_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except OpeningBalanceError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/legacy-cutover/{batch_id}/approve-post")
def approve_and_post_legacy_cutover_batch(
    business_id: str,
    batch_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Independently approve and post legacy cutover opening balances via LedgerService."""
    try:
        batch = OpeningBalanceService.approve_and_post_batch(
            db=db,
            business_id=business_id,
            batch_id=batch_id,
            approver_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=bool(payload and payload.allow_emergency_override),
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        db.refresh(batch)
        return _serialize_ob_batch(batch)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "OpeningBalanceBatch", batch_id, e)
    except (OpeningBalanceError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/legacy-cutover/{batch_id}/verify")
def verify_legacy_cutover_batch(
    business_id: str,
    batch_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Verify trial balance, ledger chain, and operational-vs-GL reconciliation after cutover posting."""
    try:
        return LegacyCutoverService.verify_cutover_reconciliation(db, business_id, batch_id)
    except LegacyCutoverError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ==============================================================================
# WORKSTREAM 1 & 2: SUBLEDGER LISTS, OD-001 SIGNED TAX, ACCRUALS & PREPAYMENTS
# ==============================================================================


@router.get("/{business_id}/customers")
def list_customers(
    business_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    search: str | None = Query(default=None, max_length=120),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """List tenant-scoped customers with non-sensitive lookup fields only."""
    stmt = select(Customer).where(Customer.business_id == business_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(Customer.name.ilike(pattern), Customer.customer_code.ilike(pattern)))
    rows = db.execute(stmt.order_by(Customer.name).limit(limit)).scalars().all()
    return [
        {
            "id": r.id,
            "customer_code": r.customer_code,
            "name": r.name,
            "customer_segment": r.customer_segment,
        }
        for r in rows
    ]


@router.get("/{business_id}/customers/{customer_id}", response_model=CustomerResponse)
def get_customer_detail(
    business_id: str,
    customer_id: int,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Retrieve full details for a tenant-scoped customer."""
    customer = db.execute(
        select(Customer).where(Customer.business_id == business_id, Customer.id == customer_id)
    ).scalar_one_or_none()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found in this business.")
    return CustomerResponse(
        id=customer.id,
        business_id=customer.business_id or business_id,
        customer_code=customer.customer_code,
        name=customer.name,
        email=customer.email,
        phone=customer.phone,
        city=customer.city,
        customer_segment=customer.customer_segment,
        acquisition_date=customer.acquisition_date,
    )


@router.post(
    "/{business_id}/customers", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED
)
def create_customer(
    business_id: str,
    payload: CustomerCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a tenant-scoped customer with duplicate code and email checks."""
    code = payload.customer_code.strip()
    name = payload.name.strip()
    email = payload.email.strip().lower()
    if not code or not name:
        raise HTTPException(status_code=400, detail="customer_code and name are required.")
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Valid customer email is required.")

    dup = db.execute(
        select(Customer).where(
            Customer.business_id == business_id,
            or_(Customer.customer_code == code, Customer.email == email),
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(
            status_code=409,
            detail="A customer with this customer_code or email already exists in this business.",
        )

    customer = Customer(
        business_id=business_id,
        customer_code=code,
        name=name,
        email=email,
        phone=payload.phone.strip() if payload.phone else None,
        city=payload.city.strip(),
        customer_segment=payload.customer_segment.strip(),
        acquisition_date=payload.acquisition_date or datetime.now(UTC).date(),
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return CustomerResponse(
        id=customer.id,
        business_id=customer.business_id or business_id,
        customer_code=customer.customer_code,
        name=customer.name,
        email=customer.email,
        phone=customer.phone,
        city=customer.city,
        customer_segment=customer.customer_segment,
        acquisition_date=customer.acquisition_date,
    )


@router.patch("/{business_id}/customers/{customer_id}", response_model=CustomerResponse)
def update_customer(
    business_id: str,
    customer_id: int,
    payload: CustomerUpdate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Update customer master details while preserving historical invoice/sales references."""
    customer = db.execute(
        select(Customer).where(Customer.business_id == business_id, Customer.id == customer_id)
    ).scalar_one_or_none()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found in this business.")

    new_code = (
        payload.customer_code.strip()
        if payload.customer_code is not None
        else customer.customer_code
    )
    new_name = payload.name.strip() if payload.name is not None else customer.name
    new_email = payload.email.strip().lower() if payload.email is not None else customer.email
    if not new_code or not new_name:
        raise HTTPException(status_code=400, detail="customer_code and name cannot be empty.")
    if "@" not in new_email or "." not in new_email.split("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Valid customer email is required.")

    dup = db.execute(
        select(Customer).where(
            Customer.business_id == business_id,
            Customer.id != customer_id,
            or_(Customer.customer_code == new_code, Customer.email == new_email),
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(
            status_code=409,
            detail="Another customer with this customer_code or email already exists in this business.",
        )

    customer.customer_code = new_code
    customer.name = new_name
    customer.email = new_email
    if payload.phone is not None:
        customer.phone = payload.phone.strip() or None
    if payload.city is not None:
        customer.city = payload.city.strip()
    if payload.customer_segment is not None:
        customer.customer_segment = payload.customer_segment.strip()
    if payload.acquisition_date is not None:
        customer.acquisition_date = payload.acquisition_date

    db.commit()
    db.refresh(customer)
    return CustomerResponse(
        id=customer.id,
        business_id=customer.business_id or business_id,
        customer_code=customer.customer_code,
        name=customer.name,
        email=customer.email,
        phone=customer.phone,
        city=customer.city,
        customer_segment=customer.customer_segment,
        acquisition_date=customer.acquisition_date,
    )


@router.get("/{business_id}/products")
def list_products(
    business_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    search: str | None = Query(default=None, max_length=120),
    include_inactive: bool = Query(default=False),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """List tenant-scoped products/services with non-sensitive lookup fields."""
    stmt = select(Product).where(Product.business_id == business_id)
    if not include_inactive:
        stmt = stmt.where(Product.active.is_(True))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern)))
    rows = db.execute(stmt.order_by(Product.name).limit(limit)).scalars().all()
    return [
        {
            "id": r.id,
            "sku": r.sku,
            "name": r.name,
            "category": r.category,
            "subcategory": r.subcategory,
            "unit_cost": str(r.unit_cost) if r.unit_cost is not None else None,
            "selling_price": str(r.selling_price),
            "active": r.active,
        }
        for r in rows
    ]


@router.get("/{business_id}/products/{product_id}", response_model=ProductResponse)
def get_product_detail(
    business_id: str,
    product_id: int,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Retrieve details for a tenant-scoped product or service."""
    product = db.execute(
        select(Product).where(Product.business_id == business_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found in this business.")
    return ProductResponse(
        id=product.id,
        business_id=product.business_id or business_id,
        sku=product.sku,
        name=product.name,
        category=product.category,
        subcategory=product.subcategory,
        unit_cost=product.unit_cost,
        selling_price=product.selling_price,
        active=product.active,
    )


@router.post(
    "/{business_id}/products", response_model=ProductResponse, status_code=status.HTTP_201_CREATED
)
def create_product(
    business_id: str,
    payload: ProductCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a tenant-scoped product or service with duplicate SKU protection."""
    sku = payload.sku.strip()
    name = payload.name.strip()
    category = payload.category.strip()
    subcategory = payload.subcategory.strip()
    if not sku or not name or not category:
        raise HTTPException(status_code=400, detail="sku, name, and category are required.")

    dup = db.execute(
        select(Product).where(Product.business_id == business_id, Product.sku == sku)
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="A product with this SKU already exists.")

    product = Product(
        business_id=business_id,
        sku=sku,
        name=name,
        category=category,
        subcategory=subcategory,
        unit_cost=payload.unit_cost,
        selling_price=payload.selling_price,
        active=payload.active,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return ProductResponse(
        id=product.id,
        business_id=product.business_id or business_id,
        sku=product.sku,
        name=product.name,
        category=product.category,
        subcategory=product.subcategory,
        unit_cost=product.unit_cost,
        selling_price=product.selling_price,
        active=product.active,
    )


@router.patch("/{business_id}/products/{product_id}", response_model=ProductResponse)
def update_product(
    business_id: str,
    product_id: int,
    payload: ProductUpdate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Update product/service details or active status while preserving historical transactions."""
    product = db.execute(
        select(Product).where(Product.business_id == business_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found in this business.")

    if payload.sku is not None:
        new_sku = payload.sku.strip()
        if not new_sku:
            raise HTTPException(status_code=400, detail="SKU cannot be empty.")
        dup = db.execute(
            select(Product).where(
                Product.business_id == business_id,
                Product.sku == new_sku,
                Product.id != product_id,
            )
        ).scalar_one_or_none()
        if dup:
            raise HTTPException(
                status_code=409, detail="Another product with this SKU already exists."
            )
        product.sku = new_sku

    if payload.name is not None:
        new_name = payload.name.strip()
        if not new_name:
            raise HTTPException(status_code=400, detail="Product name cannot be empty.")
        product.name = new_name
    if payload.category is not None:
        product.category = payload.category.strip()
    if payload.subcategory is not None:
        product.subcategory = payload.subcategory.strip()
    if "unit_cost" in payload.model_fields_set:
        product.unit_cost = payload.unit_cost
    if payload.selling_price is not None:
        product.selling_price = payload.selling_price
    if payload.active is not None:
        product.active = payload.active

    db.commit()
    db.refresh(product)
    return ProductResponse(
        id=product.id,
        business_id=product.business_id or business_id,
        sku=product.sku,
        name=product.name,
        category=product.category,
        subcategory=product.subcategory,
        unit_cost=product.unit_cost,
        selling_price=product.selling_price,
        active=product.active,
    )


@router.get("/{business_id}/invoices")
def list_invoices(
    business_id: str,
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    customer_id: int | None = Query(default=None),
    sort_by: str = Query(default="invoice_date"),
    sort_dir: str = Query(default="desc"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    stmt = (
        select(Invoice, Customer.name)
        .outerjoin(Customer, Invoice.customer_id == Customer.id)
        .where(Invoice.business_id == business_id)
    )
    if status_filter:
        stmt = stmt.where(Invoice.status == status_filter.strip().upper())
    if customer_id is not None:
        stmt = stmt.where(Invoice.customer_id == customer_id)
    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(Invoice.invoice_number.ilike(term), Customer.name.ilike(term))
        )
    sort_col_map = {
        "invoice_date": Invoice.invoice_date,
        "due_date": Invoice.due_date,
        "total_amount": Invoice.total_amount,
        "invoice_number": Invoice.invoice_number,
        "created_at": Invoice.created_at,
    }
    sort_col = sort_col_map.get(sort_by, Invoice.invoice_date)
    order_expr = sort_col.asc() if sort_dir.lower() == "asc" else sort_col.desc()
    rows = db.execute(
        stmt.order_by(order_expr, desc(Invoice.created_at)).offset(offset).limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "invoice_number": r.invoice_number,
            "customer_id": r.customer_id,
            "customer_name": cust_name,
            "invoice_date": r.invoice_date.isoformat(),
            "due_date": r.due_date.isoformat(),
            "status": r.status,
            "currency": r.currency,
            "total_amount": str(r.total_amount),
            "paid_amount": str(r.amount_paid),
            "balance_due": str(r.balance_due),
        }
        for r, cust_name in rows
    ]


@router.get("/{business_id}/suppliers")
def list_suppliers(
    business_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    search: str | None = Query(default=None, max_length=120),
    include_inactive: bool = Query(default=True),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    stmt = select(Supplier).where(Supplier.business_id == business_id)
    if not include_inactive:
        stmt = stmt.where(Supplier.is_active.is_(True))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(Supplier.supplier_name.ilike(pattern), Supplier.supplier_code.ilike(pattern))
        )
    rows = db.execute(stmt.order_by(Supplier.supplier_name).limit(limit)).scalars().all()
    return [
        {
            "id": r.id,
            "supplier_code": r.supplier_code,
            "name": r.supplier_name,
            "tax_id": r.tax_id,
            "email": r.email,
            "phone": r.phone,
            "payment_terms": r.payment_terms,
            "is_active": r.is_active,
        }
        for r in rows
    ]


@router.patch("/{business_id}/suppliers/{supplier_id}", response_model=SupplierResponse)
def update_supplier(
    business_id: str,
    supplier_id: str,
    payload: SupplierUpdate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Update supplier details or active status while preserving historical vendor bills."""
    sup = db.execute(
        select(Supplier).where(Supplier.business_id == business_id, Supplier.id == supplier_id)
    ).scalar_one_or_none()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found in this business.")

    if payload.supplier_code is not None:
        new_code = payload.supplier_code.strip()
        if not new_code:
            raise HTTPException(status_code=400, detail="supplier_code cannot be empty.")
        dup = db.execute(
            select(Supplier).where(
                Supplier.business_id == business_id,
                Supplier.supplier_code == new_code,
                Supplier.id != supplier_id,
            )
        ).scalar_one_or_none()
        if dup:
            raise HTTPException(
                status_code=409,
                detail="Another supplier with this supplier_code already exists in this business.",
            )
        sup.supplier_code = new_code

    if payload.supplier_name is not None:
        new_name = payload.supplier_name.strip()
        if not new_name:
            raise HTTPException(status_code=400, detail="supplier_name cannot be empty.")
        sup.supplier_name = new_name
    if payload.tax_id is not None:
        sup.tax_id = payload.tax_id.strip() or None
    if payload.email is not None:
        sup.email = payload.email.strip() or None
    if payload.phone is not None:
        sup.phone = payload.phone.strip() or None
    if payload.payment_terms is not None:
        sup.payment_terms = payload.payment_terms.strip()
    if payload.is_active is not None:
        sup.is_active = payload.is_active

    db.commit()
    db.refresh(sup)
    return sup


@router.get("/{business_id}/vendor-bills")
def list_vendor_bills(
    business_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.execute(
            select(VendorBill)
            .where(VendorBill.business_id == business_id)
            .order_by(desc(VendorBill.bill_date), desc(VendorBill.created_at))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": r.id,
            "bill_number": r.bill_number,
            "supplier_id": r.supplier_id,
            "bill_date": r.bill_date.isoformat(),
            "due_date": r.due_date.isoformat(),
            "status": r.status,
            "currency": r.currency,
            "total_amount": str(r.total_amount),
            "paid_amount": str(r.amount_paid),
            "balance_due": str(r.balance_due),
        }
        for r in rows
    ]


@router.get("/{business_id}/fixed-assets")
def list_fixed_assets(
    business_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.execute(
            select(FixedAsset)
            .where(FixedAsset.business_id == business_id)
            .order_by(desc(FixedAsset.created_at))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": r.id,
            "asset_code": r.asset_code,
            "name": r.name,
            "category": r.category,
            "acquisition_date": r.acquisition_date.isoformat(),
            "acquisition_cost": str(r.acquisition_cost),
            "salvage_value": str(r.salvage_value),
            "useful_life_months": r.useful_life_months,
            "depreciation_method": r.depreciation_method,
            "accumulated_depreciation": str(r.accumulated_depreciation),
            "net_book_value": str(r.net_book_value),
            "status": r.status,
        }
        for r in rows
    ]


@router.get("/{business_id}/inventory/movements")
def list_inventory_movements(
    business_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = (
        db.execute(
            select(InventoryMovement)
            .where(InventoryMovement.business_id == business_id)
            .order_by(desc(InventoryMovement.movement_date), desc(InventoryMovement.created_at))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": r.id,
            "product_id": r.product_id,
            "movement_type": r.movement_type,
            "reason_code": r.reason_code,
            "quantity": str(r.quantity),
            "unit_cost": str(r.unit_cost) if r.unit_cost is not None else None,
            "total_cost": str(r.total_cost) if r.total_cost is not None else None,
            "movement_date": r.movement_date.isoformat(),
            "status": r.status,
            "journal_entry_id": r.journal_entry_id,
        }
        for r in rows
    ]


@router.get("/{business_id}/periods")
def list_accounting_periods(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    rows = PeriodService.list_periods(db, business_id)
    return [
        {
            "id": p.id,
            "period_code": p.period_code,
            "period_name": p.period_name,
            "start_date": p.start_date.isoformat(),
            "end_date": p.end_date.isoformat(),
            "is_closed": p.is_closed,
            "closed_at": p.closed_at.isoformat() if p.closed_at else None,
            "closed_by": p.closed_by,
        }
        for p in rows
    ]


class _TaxSigningKeyBody(BaseModel):
    key_id: str
    public_key_pem: str


class _TaxKeyRevokeBody(BaseModel):
    reason: str


class _SignedTaxImportBody(BaseModel):
    package_payload: dict[str, Any]
    signature_hex: str
    key_id: str


class _TaxRollbackBody(BaseModel):
    reason: str


@router.get("/{business_id}/tax-keys")
def list_tax_signing_keys(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    keys = TaxAndFxService.list_signing_keys(db, business_id)
    return [
        {
            "id": k.id,
            "key_id": k.key_id,
            "algorithm": k.algorithm,
            "status": k.status,
            "revoked_at": k.revoked_at.isoformat() if k.revoked_at else None,
            "revocation_reason": k.revocation_reason,
            "created_by": k.created_by,
        }
        for k in keys
    ]


@router.post("/{business_id}/tax-keys", status_code=status.HTTP_201_CREATED)
def register_tax_signing_key(
    business_id: str,
    payload: _TaxSigningKeyBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_owner),
    db: Session = Depends(get_db),
) -> Any:
    try:
        k = TaxAndFxService.register_signing_key(
            db, business_id, payload.key_id, payload.public_key_pem, auth_ctx.actor_id
        )
        db.commit()
        return {"id": k.id, "key_id": k.key_id, "algorithm": k.algorithm, "status": k.status}
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/tax-keys/{key_id}/revoke")
def revoke_tax_signing_key(
    business_id: str,
    key_id: str,
    payload: _TaxKeyRevokeBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_owner),
    db: Session = Depends(get_db),
) -> Any:
    try:
        k = TaxAndFxService.revoke_signing_key(
            db, business_id, key_id, auth_ctx.actor_id, payload.reason
        )
        db.commit()
        return {"key_id": k.key_id, "status": k.status, "revocation_reason": k.revocation_reason}
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/tax-policies/import-signed", status_code=status.HTTP_201_CREATED)
def import_signed_tax_policy(
    business_id: str,
    payload: _SignedTaxImportBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        p = TaxAndFxService.import_signed_tax_policy_package(
            db=db,
            business_id=business_id,
            package_payload=payload.package_payload,
            signature_hex=payload.signature_hex,
            key_id=payload.key_id,
            actor_id=auth_ctx.actor_id,
        )
        db.commit()
        return {
            "id": p.id,
            "policy_code": p.policy_code,
            "version": p.version,
            "jurisdiction": p.jurisdiction,
            "is_active": p.is_active,
            "key_id": p.key_id,
            "package_hash": p.package_hash,
        }
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/tax-policies/{policy_id}/activate")
def activate_tax_policy_endpoint(
    business_id: str,
    policy_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        p = TaxAndFxService.activate_tax_policy(
            db, business_id, policy_id, auth_ctx.actor_id, auth_ctx.role
        )
        db.commit()
        return {
            "id": p.id,
            "policy_code": p.policy_code,
            "version": p.version,
            "is_active": p.is_active,
        }
    except MakerCheckerViolationError as e:
        _raise_sod_403(db, business_id, auth_ctx, "TaxPolicy", policy_id, e)
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/tax-policies/{policy_id}/rollback")
def rollback_tax_policy_endpoint(
    business_id: str,
    policy_id: str,
    payload: _TaxRollbackBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        p = TaxAndFxService.rollback_tax_policy(
            db, business_id, policy_id, auth_ctx.actor_id, auth_ctx.role, payload.reason
        )
        db.commit()
        return {
            "id": p.id,
            "policy_code": p.policy_code,
            "version": p.version,
            "is_active": p.is_active,
        }
    except TaxAndFxError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


class _AccrualScheduleCreateBody(BaseModel):
    schedule_type: str
    description: str
    total_amount: Decimal
    currency: str = "AED"
    start_date: date
    periods_count: int = 1
    pl_account_id: str
    bs_account_id: str
    evidence_reference: str


@router.get("/{business_id}/accruals")
def list_accrual_schedules(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    return AccrualsService.list_schedules(db, business_id)


@router.post("/{business_id}/accruals", status_code=status.HTTP_201_CREATED)
def create_accrual_schedule(
    business_id: str,
    payload: _AccrualScheduleCreateBody,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        s = AccrualsService.create_schedule(
            db=db,
            business_id=business_id,
            schedule_type=payload.schedule_type,
            description=payload.description,
            total_amount=payload.total_amount,
            currency=payload.currency,
            start_date=payload.start_date,
            periods_count=payload.periods_count,
            pl_account_id=payload.pl_account_id,
            bs_account_id=payload.bs_account_id,
            evidence_reference=payload.evidence_reference,
            created_by=auth_ctx.actor_id,
        )
        db.commit()
        return {
            "id": s.id,
            "schedule_type": s.schedule_type,
            "status": s.status,
            "total_amount": str(s.total_amount),
        }
    except AccrualScheduleError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/accruals/{schedule_id}/approve")
def approve_accrual_schedule(
    business_id: str,
    schedule_id: str,
    payload: _ApproveBody | None = Body(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        s = AccrualsService.approve_schedule(
            db=db,
            business_id=business_id,
            schedule_id=schedule_id,
            approver_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            allow_emergency_override=bool(payload and payload.allow_emergency_override),
            emergency_reason=payload.emergency_reason if payload else None,
        )
        db.commit()
        return {"id": s.id, "status": s.status, "approved_by": s.approved_by}
    except MakerCheckerViolationError as e:
        _raise_sod_403(db, business_id, auth_ctx, "AccrualPrepaymentSchedule", schedule_id, e)
    except AccrualScheduleError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/accruals/lines/{line_id}/post")
def post_accrual_schedule_line(
    business_id: str,
    line_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        ln = AccrualsService.post_schedule_line(
            db, business_id, line_id, auth_ctx.actor_id, auth_ctx.role
        )
        db.commit()
        return {"id": ln.id, "status": ln.status, "journal_entry_id": ln.journal_entry_id}
    except MakerCheckerViolationError as e:
        _raise_sod_403(db, business_id, auth_ctx, "AccrualScheduleLine", line_id, e)
    except (AccrualScheduleError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/accruals/lines/{line_id}/reverse")
def reverse_accrual_schedule_line(
    business_id: str,
    line_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        ln = AccrualsService.reverse_accrual_line(
            db, business_id, line_id, auth_ctx.actor_id, auth_ctx.role
        )
        db.commit()
        return {
            "id": ln.id,
            "status": ln.status,
            "reversal_journal_entry_id": ln.reversal_journal_entry_id,
        }
    except (AccrualScheduleError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# WP-16: CREDIT NOTES LIFECYCLE, CUSTOMER ADVANCES, VENDOR PREPAYMENTS & BANK RECON
# ==============================================================================


def _serialize_credit_note(cn: Any) -> dict[str, Any]:
    return {
        "id": cn.id,
        "business_id": cn.business_id,
        "customer_id": cn.customer_id,
        "invoice_id": cn.invoice_id,
        "credit_note_number": cn.credit_note_number,
        "credit_note_date": cn.credit_note_date.isoformat(),
        "reason": cn.reason,
        "status": cn.status,
        "currency": cn.currency,
        "subtotal": str(cn.subtotal),
        "tax_amount": str(cn.tax_amount),
        "total_amount": str(cn.total_amount),
        "allocated_amount": str(cn.allocated_amount),
        "remaining_credit": str(max(Decimal("0.0000"), cn.total_amount - cn.allocated_amount)),
        "journal_entry_id": cn.journal_entry_id,
        "created_by": cn.created_by,
        "approved_by": cn.approved_by,
        "approved_at": cn.approved_at.isoformat() if cn.approved_at else None,
        "lines": [
            {
                "id": ln.id,
                "line_number": ln.line_number,
                "description": ln.description,
                "quantity": str(ln.quantity),
                "unit_price": str(ln.unit_price),
                "tax_rate": str(ln.tax_rate),
                "tax_amount": str(ln.tax_amount),
                "line_total": str(ln.total_amount),
                "account_id": ln.account_id,
            }
            for ln in (cn.lines or [])
        ],
    }


def _serialize_customer_advance(adv: Any) -> dict[str, Any]:
    remaining = max(Decimal("0.0000"), adv.amount - adv.applied_amount - adv.refunded_amount)
    return {
        "id": adv.id,
        "business_id": adv.business_id,
        "customer_id": adv.customer_id,
        "advance_number": adv.advance_number,
        "receipt_date": adv.receipt_date.isoformat(),
        "payment_method": adv.payment_method,
        "bank_account_id": adv.bank_account_id,
        "currency": adv.currency,
        "amount": str(adv.amount),
        "applied_amount": str(adv.applied_amount),
        "refunded_amount": str(adv.refunded_amount),
        "unapplied_balance": str(remaining),
        "status": adv.status,
        "reference": adv.reference,
        "notes": adv.notes,
        "journal_entry_id": adv.journal_entry_id,
        "refund_journal_entry_id": adv.refund_journal_entry_id,
        "created_by": adv.created_by,
        "approved_by": adv.approved_by,
        "approved_at": adv.approved_at.isoformat() if adv.approved_at else None,
    }


def _serialize_vendor_prepayment(pp: Any) -> dict[str, Any]:
    remaining = max(Decimal("0.0000"), pp.amount - pp.applied_amount - pp.refunded_amount)
    return {
        "id": pp.id,
        "business_id": pp.business_id,
        "supplier_id": pp.supplier_id,
        "prepayment_number": pp.prepayment_number,
        "payment_date": pp.payment_date.isoformat(),
        "payment_method": pp.payment_method,
        "bank_account_id": pp.bank_account_id,
        "currency": pp.currency,
        "amount": str(pp.amount),
        "applied_amount": str(pp.applied_amount),
        "refunded_amount": str(pp.refunded_amount),
        "unapplied_balance": str(remaining),
        "status": pp.status,
        "reference": pp.reference,
        "notes": pp.notes,
        "journal_entry_id": pp.journal_entry_id,
        "refund_journal_entry_id": pp.refund_journal_entry_id,
        "created_by": pp.created_by,
        "approved_by": pp.approved_by,
        "approved_at": pp.approved_at.isoformat() if pp.approved_at else None,
    }


def _serialize_audit_events(events: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "id": ev.id,
            "event_category": ev.event_category,
            "actor_id": ev.actor_id,
            "actor_role": ev.actor_role,
            "change_summary": ev.change_summary,
            "rationale": ev.rationale,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        }
        for ev in events
    ]


@router.get("/{business_id}/credit-notes")
def list_credit_notes_endpoint(
    business_id: str,
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    customer_id: int | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    items, total = ReceivablesService.list_credit_notes(
        db, business_id, search=search, status=status_filter, customer_id=customer_id, skip=skip, limit=limit
    )
    return {
        "business_id": business_id,
        "total": total,
        "skip": skip,
        "limit": limit,
        "credit_notes": [_serialize_credit_note(cn) for cn in items],
    }


@router.get("/{business_id}/credit-notes/{credit_note_id}")
def get_credit_note_detail_endpoint(
    business_id: str,
    credit_note_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    try:
        detail = ReceivablesService.get_credit_note_detail(db, business_id, credit_note_id)
        data = _serialize_credit_note(detail["credit_note"])
        data["allocations"] = [
            {
                "id": a.id,
                "invoice_id": a.invoice_id,
                "allocated_amount": str(a.allocated_amount),
                "allocation_date": a.allocation_date.isoformat(),
                "allocated_by": a.allocated_by,
                "notes": a.notes,
            }
            for a in detail["allocations"]
        ]
        data["audit_events"] = _serialize_audit_events(detail["audit_events"])
        return data
    except ReceivablesNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.patch("/{business_id}/credit-notes/{credit_note_id}")
def update_draft_credit_note_endpoint(
    business_id: str,
    credit_note_id: str,
    payload: CreditNoteUpdate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        lines_dict = [l.model_dump() for l in payload.lines] if payload.lines is not None else None
        cn = ReceivablesService.update_draft_credit_note(
            db,
            business_id,
            credit_note_id,
            customer_id=payload.customer_id,
            credit_note_date=payload.credit_note_date,
            reason=payload.reason,
            currency=payload.currency,
            invoice_id=payload.invoice_id,
            lines_data=lines_dict,
            updated_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_credit_note(cn)
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except ReceivablesError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/credit-notes/{credit_note_id}/cancel")
def cancel_draft_credit_note_endpoint(
    business_id: str,
    credit_note_id: str,
    payload: CreditNoteActionReasonRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        cn = ReceivablesService.cancel_draft_credit_note(
            db,
            business_id,
            credit_note_id,
            reason=payload.reason,
            cancelled_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_credit_note(cn)
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except ReceivablesError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/credit-notes/{credit_note_id}/apply")
def apply_credit_note_endpoint(
    business_id: str,
    credit_note_id: str,
    payload: CreditNoteApplyRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        cn = ReceivablesService.apply_credit_note(
            db,
            business_id,
            credit_note_id,
            allocations=[a.model_dump() for a in payload.allocations],
            allocation_date=payload.allocation_date,
            applied_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            notes=payload.notes,
        )
        db.commit()
        return _serialize_credit_note(cn)
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except ReceivablesError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/credit-notes/{credit_note_id}/reverse")
def reverse_issued_credit_note_endpoint(
    business_id: str,
    credit_note_id: str,
    payload: CreditNoteActionReasonRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        cn = ReceivablesService.reverse_issued_credit_note(
            db,
            business_id,
            credit_note_id,
            reason=payload.reason,
            reversed_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_credit_note(cn)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "CreditNote", credit_note_id, e)
    except ReceivablesNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (ReceivablesError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# --- Customer Advances ---


@router.get("/{business_id}/customer-advances")
def list_customer_advances_endpoint(
    business_id: str,
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    customer_id: int | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    items, total = AdvancesPrepaymentsService.list_customer_advances(
        db, business_id, search=search, status=status_filter, customer_id=customer_id, skip=skip, limit=limit
    )
    return {
        "business_id": business_id,
        "total": total,
        "skip": skip,
        "limit": limit,
        "customer_advances": [_serialize_customer_advance(a) for a in items],
    }


@router.post("/{business_id}/customer-advances", status_code=status.HTTP_201_CREATED)
def create_customer_advance_endpoint(
    business_id: str,
    payload: CustomerAdvanceCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        adv = AdvancesPrepaymentsService.create_customer_advance(
            db,
            business_id,
            customer_id=payload.customer_id,
            receipt_date=payload.receipt_date,
            amount=payload.amount,
            payment_method=payload.payment_method,
            bank_account_id=payload.bank_account_id,
            currency=payload.currency,
            reference=payload.reference,
            notes=payload.notes,
            advance_number=payload.advance_number,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_customer_advance(adv)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except AdvancesPrepaymentsError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/customer-advances/{advance_id}")
def get_customer_advance_detail_endpoint(
    business_id: str,
    advance_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    try:
        detail = AdvancesPrepaymentsService.get_customer_advance_detail(db, business_id, advance_id)
        data = _serialize_customer_advance(detail["advance"])
        data["allocations"] = [
            {
                "id": a.id,
                "invoice_id": a.invoice_id,
                "allocated_amount": str(a.allocated_amount),
                "allocation_date": a.allocation_date.isoformat(),
                "journal_entry_id": a.journal_entry_id,
                "allocated_by": a.allocated_by,
                "notes": a.notes,
            }
            for a in detail["allocations"]
        ]
        data["audit_events"] = _serialize_audit_events(detail["audit_events"])
        return data
    except AdvancesPrepaymentsNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{business_id}/customer-advances/{advance_id}/approve")
def approve_customer_advance_endpoint(
    business_id: str,
    advance_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        adv = AdvancesPrepaymentsService.approve_customer_advance(
            db, business_id, advance_id, approved_by=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        return _serialize_customer_advance(adv)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "CustomerAdvance", advance_id, e)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (AdvancesPrepaymentsError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/customer-advances/{advance_id}/apply")
def apply_customer_advance_endpoint(
    business_id: str,
    advance_id: str,
    payload: CustomerAdvanceApplyRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        adv = AdvancesPrepaymentsService.apply_customer_advance(
            db,
            business_id,
            advance_id,
            allocations=[a.model_dump() for a in payload.allocations],
            allocation_date=payload.allocation_date,
            applied_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            notes=payload.notes,
        )
        db.commit()
        return _serialize_customer_advance(adv)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (AdvancesPrepaymentsError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/customer-advances/{advance_id}/refund")
def refund_customer_advance_endpoint(
    business_id: str,
    advance_id: str,
    payload: AdvanceRefundRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        adv = AdvancesPrepaymentsService.refund_customer_advance(
            db,
            business_id,
            advance_id,
            refund_amount=payload.refund_amount,
            refund_date=payload.refund_date,
            reason=payload.reason,
            refunded_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_customer_advance(adv)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "CustomerAdvance", advance_id, e)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (AdvancesPrepaymentsError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/customer-advances/{advance_id}/cancel")
def cancel_customer_advance_endpoint(
    business_id: str,
    advance_id: str,
    payload: CreditNoteActionReasonRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        adv = AdvancesPrepaymentsService.cancel_draft_customer_advance(
            db,
            business_id,
            advance_id,
            reason=payload.reason,
            cancelled_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_customer_advance(adv)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except AdvancesPrepaymentsError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# --- Vendor Prepayments & Supplier Statement ---


@router.get("/{business_id}/vendor-prepayments")
def list_vendor_prepayments_endpoint(
    business_id: str,
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    supplier_id: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    items, total = AdvancesPrepaymentsService.list_vendor_prepayments(
        db, business_id, search=search, status=status_filter, supplier_id=supplier_id, skip=skip, limit=limit
    )
    return {
        "business_id": business_id,
        "total": total,
        "skip": skip,
        "limit": limit,
        "vendor_prepayments": [_serialize_vendor_prepayment(p) for p in items],
    }


@router.post("/{business_id}/vendor-prepayments", status_code=status.HTTP_201_CREATED)
def create_vendor_prepayment_endpoint(
    business_id: str,
    payload: VendorPrepaymentCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        pp = AdvancesPrepaymentsService.create_vendor_prepayment(
            db,
            business_id,
            supplier_id=payload.supplier_id,
            payment_date=payload.payment_date,
            amount=payload.amount,
            payment_method=payload.payment_method,
            bank_account_id=payload.bank_account_id,
            currency=payload.currency,
            reference=payload.reference,
            notes=payload.notes,
            prepayment_number=payload.prepayment_number,
            created_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_vendor_prepayment(pp)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except AdvancesPrepaymentsError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/vendor-prepayments/{prepayment_id}")
def get_vendor_prepayment_detail_endpoint(
    business_id: str,
    prepayment_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    try:
        detail = AdvancesPrepaymentsService.get_vendor_prepayment_detail(db, business_id, prepayment_id)
        data = _serialize_vendor_prepayment(detail["prepayment"])
        data["allocations"] = [
            {
                "id": a.id,
                "bill_id": a.bill_id,
                "allocated_amount": str(a.allocated_amount),
                "allocation_date": a.allocation_date.isoformat(),
                "journal_entry_id": a.journal_entry_id,
                "allocated_by": a.allocated_by,
                "notes": a.notes,
            }
            for a in detail["allocations"]
        ]
        data["audit_events"] = _serialize_audit_events(detail["audit_events"])
        return data
    except AdvancesPrepaymentsNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{business_id}/vendor-prepayments/{prepayment_id}/approve")
def approve_vendor_prepayment_endpoint(
    business_id: str,
    prepayment_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        pp = AdvancesPrepaymentsService.approve_vendor_prepayment(
            db, business_id, prepayment_id, approved_by=auth_ctx.actor_id, actor_role=auth_ctx.role
        )
        db.commit()
        return _serialize_vendor_prepayment(pp)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "VendorPrepayment", prepayment_id, e)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (AdvancesPrepaymentsError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/vendor-prepayments/{prepayment_id}/apply")
def apply_vendor_prepayment_endpoint(
    business_id: str,
    prepayment_id: str,
    payload: VendorPrepaymentApplyRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        pp = AdvancesPrepaymentsService.apply_vendor_prepayment(
            db,
            business_id,
            prepayment_id,
            allocations=[a.model_dump() for a in payload.allocations],
            allocation_date=payload.allocation_date,
            applied_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
            notes=payload.notes,
        )
        db.commit()
        return _serialize_vendor_prepayment(pp)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (AdvancesPrepaymentsError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/vendor-prepayments/{prepayment_id}/refund")
def refund_vendor_prepayment_endpoint(
    business_id: str,
    prepayment_id: str,
    payload: AdvanceRefundRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        pp = AdvancesPrepaymentsService.refund_vendor_prepayment(
            db,
            business_id,
            prepayment_id,
            refund_amount=payload.refund_amount,
            refund_date=payload.refund_date,
            reason=payload.reason,
            refunded_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_vendor_prepayment(pp)
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "VendorPrepayment", prepayment_id, e)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except (AdvancesPrepaymentsError, LedgerError, PeriodError) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/vendor-prepayments/{prepayment_id}/cancel")
def cancel_vendor_prepayment_endpoint(
    business_id: str,
    prepayment_id: str,
    payload: CreditNoteActionReasonRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        pp = AdvancesPrepaymentsService.cancel_draft_vendor_prepayment(
            db,
            business_id,
            prepayment_id,
            reason=payload.reason,
            cancelled_by=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return _serialize_vendor_prepayment(pp)
    except AdvancesPrepaymentsNotFoundError as e:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(e))
    except AdvancesPrepaymentsError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/suppliers/{supplier_id}/statement")
def get_supplier_statement_endpoint(
    business_id: str,
    supplier_id: str,
    as_of_date: date | None = Query(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    try:
        return AdvancesPrepaymentsService.get_supplier_statement(
            db, business_id, supplier_id, as_of_date=as_of_date
        )
    except AdvancesPrepaymentsNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


# --- Bank Reconciliation Enhancements ---


@router.post("/{business_id}/bank-transactions/{txn_id}/match-multi")
def match_bank_transaction_multi_endpoint(
    business_id: str,
    txn_id: str,
    payload: BankMultiMatchRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        txn = BankReconciliationService.match_transaction_multi(
            db, business_id, txn_id, payload.journal_line_ids, auth_ctx.actor_id, auth_ctx.role
        )
        db.commit()
        return {"id": txn.id, "reconciliation_status": txn.reconciliation_status}
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-transactions/{txn_id}/exclude")
def exclude_bank_transaction_endpoint(
    business_id: str,
    txn_id: str,
    payload: BankExcludeRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        txn = BankReconciliationService.exclude_transaction(
            db, business_id, txn_id, auth_ctx.actor_id, auth_ctx.role, payload.reason
        )
        db.commit()
        return {"id": txn.id, "reconciliation_status": txn.reconciliation_status}
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/bank-accounts/{bank_account_id}/reconciliation-sessions")
def list_bank_reconciliation_sessions_endpoint(
    business_id: str,
    bank_account_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    sessions = BankReconciliationService.list_reconciliation_sessions(
        db, business_id, bank_account_id
    )
    return [
        {
            "id": s.id,
            "bank_account_id": s.bank_account_id,
            "statement_start_date": s.statement_start_date.isoformat(),
            "statement_end_date": s.statement_end_date.isoformat(),
            "opening_balance": str(s.opening_balance),
            "closing_balance": str(s.closing_balance),
            "gl_book_balance": str(s.gl_book_balance),
            "unreconciled_difference": str(s.unreconciled_difference),
            "matched_count": s.matched_count,
            "unmatched_count": s.unmatched_count,
            "status": s.status,
            "notes": s.notes,
            "created_by": s.created_by,
            "submitted_by": s.submitted_by,
            "approved_by": s.approved_by,
            "approved_at": s.approved_at.isoformat() if s.approved_at else None,
        }
        for s in sessions
    ]


@router.post(
    "/{business_id}/bank-accounts/{bank_account_id}/reconciliation-sessions",
    status_code=status.HTTP_201_CREATED,
)
def create_bank_reconciliation_session_endpoint(
    business_id: str,
    bank_account_id: str,
    payload: BankReconciliationSessionCreate,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        sess = BankReconciliationService.create_reconciliation_session(
            db,
            business_id,
            bank_account_id,
            statement_start_date=payload.statement_start_date,
            statement_end_date=payload.statement_end_date,
            opening_balance=payload.opening_balance,
            closing_balance=payload.closing_balance,
            notes=payload.notes,
            actor_id=auth_ctx.actor_id,
            actor_role=auth_ctx.role,
        )
        db.commit()
        return {
            "id": sess.id,
            "status": sess.status,
            "gl_book_balance": str(sess.gl_book_balance),
            "unreconciled_difference": str(sess.unreconciled_difference),
            "matched_count": sess.matched_count,
            "unmatched_count": sess.unmatched_count,
        }
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-reconciliation-sessions/{session_id}/submit")
def submit_bank_reconciliation_session_endpoint(
    business_id: str,
    session_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    try:
        sess = BankReconciliationService.submit_reconciliation_session(
            db, business_id, session_id, auth_ctx.actor_id, auth_ctx.role
        )
        db.commit()
        return {"id": sess.id, "status": sess.status}
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-reconciliation-sessions/{session_id}/approve")
def approve_bank_reconciliation_session_endpoint(
    business_id: str,
    session_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        sess = BankReconciliationService.approve_reconciliation_session(
            db, business_id, session_id, auth_ctx.actor_id, auth_ctx.role
        )
        db.commit()
        return {"id": sess.id, "status": sess.status, "approved_by": sess.approved_by}
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "BankReconciliationSession", session_id, e)
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/bank-reconciliation-sessions/{session_id}/reject")
def reject_bank_reconciliation_session_endpoint(
    business_id: str,
    session_id: str,
    payload: CreditNoteActionReasonRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    try:
        sess = BankReconciliationService.reject_reconciliation_session(
            db, business_id, session_id, auth_ctx.actor_id, auth_ctx.role, payload.reason
        )
        db.commit()
        return {"id": sess.id, "status": sess.status}
    except (MakerCheckerViolationError, PostApprovalMutationError) as e:
        _raise_sod_403(db, business_id, auth_ctx, "BankReconciliationSession", session_id, e)
    except BankReconciliationError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/bank-accounts/{bank_account_id}/audit")
def list_bank_reconciliation_audit_endpoint(
    business_id: str,
    bank_account_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    audits = BankReconciliationService.list_bank_audit_events(db, business_id, bank_account_id)
    return [
        {
            "id": a.id,
            "bank_transaction_id": a.bank_transaction_id,
            "action": a.action,
            "journal_entry_id": a.journal_entry_id,
            "journal_line_id": a.journal_line_id,
            "actor_id": a.actor_id,
            "actor_role": a.actor_role,
            "reason": a.reason,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in audits
    ]
