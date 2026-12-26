"""WP-40 Service: Loans, Debt Amortization, Equity Cap Table, and Journal Previews.

Design guarantees:
- Exact Decimal (NUMERIC 18,4) arithmetic; final installment absorbs rounding residual.
- Strict tenant isolation: every account, loan, stakeholder, and tx is scoped to business_id.
- Maker/Checker separation of duties reused from MakerCheckerService.
- Append-only chained FinancialAuditEvent records on every consequential transition.
- Safe by default: approval updates subledger only (post_to_gl=False) unless explicitly
  requested with valid linked GL accounts in an open period.
- Multi-currency honesty: BI summaries group by currency and never blend currencies.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

from dateutil.relativedelta import relativedelta
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.journal import JournalSourceType
from app.models.finance.loans_and_equity import (
    EquityStakeholder,
    EquityTransaction,
    EquityTransactionType,
    FinancingTxStatus,
    LoanAmortizationMethod,
    LoanFacility,
    LoanFacilityStatus,
    LoanRepaymentFrequency,
    LoanScheduleLine,
    LoanScheduleStatus,
    LoanTransaction,
    LoanTransactionType,
)
from app.schemas.loans_and_equity import (
    CapitalStructureSummaryOut,
    CurrencyDebtSummaryOut,
    CurrencyEquitySummaryOut,
    EquityStakeholderCreate,
    EquityStakeholderOut,
    EquityTransactionCreate,
    JournalPreviewLineOut,
    JournalPreviewOut,
    LoanFacilityCreate,
    LoanTransactionCreate,
    MaturityBucketsOut,
)
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)

MONEY_Q = Decimal("0.0001")
PCT_Q = Decimal("0.000001")
ZERO = Decimal("0.0000")

_FREQ_MONTHS: dict[str, int] = {
    LoanRepaymentFrequency.MONTHLY.value: 1,
    LoanRepaymentFrequency.QUARTERLY.value: 3,
    LoanRepaymentFrequency.ANNUAL.value: 12,
}


class LoansEquityError(ValueError):
    """Domain validation or state-transition error for Loans & Equity."""


class LoansEquityNotFoundError(LookupError):
    """Requested loan, stakeholder, or transaction was not found for this business."""


def _q_money(val: Decimal) -> Decimal:
    return Decimal(str(val)).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def _q_rate(val: Decimal) -> Decimal:
    return Decimal(str(val)).quantize(PCT_Q, rounding=ROUND_HALF_UP)


def _lock_if_pg(stmt: Any, db: Session) -> Any:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


def _validate_account(
    db: Session,
    business_id: str,
    account_id: str | None,
    label: str,
) -> Account | None:
    if not account_id:
        return None
    acc = db.execute(
        select(Account).where(and_(Account.id == account_id, Account.business_id == business_id))
    ).scalar_one_or_none()
    if not acc:
        raise LoansEquityError(
            f"{label} account '{account_id}' does not exist in this business workspace."
        )
    if not acc.is_active:
        raise LoansEquityError(f"{label} account '{acc.account_code}' is inactive.")
    return acc


def generate_amortization_schedule(
    *,
    principal_amount: Decimal,
    annual_interest_rate: Decimal,
    term_months: int,
    start_date: date,
    repayment_frequency: str,
    amortization_method: str,
) -> list[dict[str, Any]]:
    """Compute a deterministic amortization schedule summing to principal_amount exactly."""
    principal = _q_money(principal_amount)
    annual_rate = _q_rate(annual_interest_rate)

    if principal <= ZERO:
        raise LoansEquityError("Principal amount must be positive.")
    if annual_rate < Decimal(0) or annual_rate > Decimal(1):
        raise LoansEquityError("Annual interest rate must be between 0 and 1 (e.g. 0.065).")
    if term_months <= 0:
        raise LoansEquityError("Term months must be positive.")

    if repayment_frequency == LoanRepaymentFrequency.BULLET.value:
        step_months = term_months
        num_periods = 1
    else:
        step_months = _FREQ_MONTHS.get(repayment_frequency)
        if not step_months:
            raise LoansEquityError(f"Unsupported repayment frequency '{repayment_frequency}'.")
        if term_months % step_months != 0:
            raise LoansEquityError(
                f"term_months ({term_months}) must be divisible by {step_months} "
                f"for {repayment_frequency} repayment frequency."
            )
        num_periods = term_months // step_months

    with localcontext() as ctx:
        ctx.prec = 28
        periodic_rate = annual_rate * Decimal(step_months) / Decimal(12)

        if amortization_method == LoanAmortizationMethod.EQUAL_PAYMENT.value:
            if periodic_rate == Decimal(0):
                fixed_payment = _q_money(principal / Decimal(num_periods))
            else:
                one_plus_r = Decimal(1) + periodic_rate
                factor = one_plus_r ** (-num_periods)
                fixed_payment = _q_money(principal * periodic_rate / (Decimal(1) - factor))
        else:
            fixed_payment = ZERO

        base_principal = _q_money(principal / Decimal(num_periods))
        balance = principal
        rows: list[dict[str, Any]] = []

        for idx in range(1, num_periods + 1):
            due_date = start_date + relativedelta(months=step_months * idx)
            interest_due = _q_money(balance * periodic_rate)
            is_last = idx == num_periods

            if is_last:
                principal_due = balance
            elif amortization_method == LoanAmortizationMethod.EQUAL_PAYMENT.value:
                principal_due = fixed_payment - interest_due
                principal_due = max(principal_due, ZERO)
                principal_due = min(principal_due, balance)
                principal_due = _q_money(principal_due)
            elif amortization_method == LoanAmortizationMethod.EQUAL_PRINCIPAL.value:
                principal_due = min(base_principal, balance)
            elif amortization_method == LoanAmortizationMethod.INTEREST_ONLY.value:
                principal_due = ZERO
            else:
                raise LoansEquityError(f"Unsupported amortization method '{amortization_method}'.")

            if repayment_frequency == LoanRepaymentFrequency.BULLET.value and is_last:
                principal_due = balance

            total_due = _q_money(principal_due + interest_due)
            closing = _q_money(balance - principal_due)

            rows.append(
                {
                    "installment_number": idx,
                    "due_date": due_date,
                    "opening_balance": balance,
                    "principal_due": principal_due,
                    "interest_due": interest_due,
                    "total_due": total_due,
                    "closing_balance": closing,
                }
            )
            balance = closing

    return rows


class LoansAndEquityService:
    """Service layer for WP-40 Loans & Equity workflows."""

    # ------------------------------------------------------------------
    # Loan Facilities
    # ------------------------------------------------------------------
    @classmethod
    def create_loan_facility(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: LoanFacilityCreate,
    ) -> LoanFacility:
        code = payload.facility_code.strip()
        existing = db.execute(
            select(LoanFacility.id).where(
                and_(
                    LoanFacility.business_id == business_id,
                    LoanFacility.facility_code == code,
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise LoansEquityError(f"Loan facility code '{code}' already exists in this business.")

        _validate_account(db, business_id, payload.liability_account_id, "Liability")
        _validate_account(
            db, business_id, payload.interest_expense_account_id, "Interest expense"
        )
        _validate_account(db, business_id, payload.cash_account_id, "Cash")

        schedule_rows = generate_amortization_schedule(
            principal_amount=payload.principal_amount,
            annual_interest_rate=payload.annual_interest_rate,
            term_months=payload.term_months,
            start_date=payload.start_date,
            repayment_frequency=payload.repayment_frequency.value,
            amortization_method=payload.amortization_method.value,
        )
        maturity_date = schedule_rows[-1]["due_date"]

        loan = LoanFacility(
            organization_id=organization_id,
            business_id=business_id,
            facility_code=code,
            lender_name=payload.lender_name.strip(),
            loan_type=payload.loan_type.value,
            currency=payload.currency,
            principal_amount=_q_money(payload.principal_amount),
            outstanding_principal=ZERO,
            annual_interest_rate=_q_rate(payload.annual_interest_rate),
            term_months=payload.term_months,
            start_date=payload.start_date,
            maturity_date=maturity_date,
            repayment_frequency=payload.repayment_frequency.value,
            amortization_method=payload.amortization_method.value,
            liability_account_id=payload.liability_account_id,
            interest_expense_account_id=payload.interest_expense_account_id,
            cash_account_id=payload.cash_account_id,
            status=LoanFacilityStatus.DRAFT.value,
            created_by=actor_id,
            notes=payload.notes.strip() if payload.notes else None,
        )
        db.add(loan)
        db.flush()

        for row in schedule_rows:
            db.add(
                LoanScheduleLine(
                    organization_id=organization_id,
                    business_id=business_id,
                    loan_id=loan.id,
                    **row,
                )
            )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_CREATED",
            target_entity="LoanFacility",
            target_id=loan.id,
            change_summary={
                "facility_code": loan.facility_code,
                "lender_name": loan.lender_name,
                "principal_amount": str(loan.principal_amount),
                "currency": loan.currency,
                "installments": len(schedule_rows),
            },
            rationale=f"Created draft loan facility {loan.facility_code}",
        )
        db.flush()
        db.refresh(loan)
        return loan

    @classmethod
    def list_loans(cls, db: Session, business_id: str) -> list[LoanFacility]:
        stmt = (
            select(LoanFacility)
            .where(LoanFacility.business_id == business_id)
            .order_by(LoanFacility.created_at.desc())
        )
        return list(db.execute(stmt).scalars().all())

    @classmethod
    def get_loan(
        cls, db: Session, business_id: str, loan_id: str, *, for_update: bool = False
    ) -> LoanFacility:
        stmt = select(LoanFacility).where(
            and_(LoanFacility.id == loan_id, LoanFacility.business_id == business_id)
        )
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        loan = db.execute(stmt).scalar_one_or_none()
        if not loan:
            raise LoansEquityNotFoundError(f"Loan facility '{loan_id}' not found.")
        return loan

    @classmethod
    def submit_loan_facility(
        cls, db: Session, *, business_id: str, loan_id: str, actor_id: str, actor_role: str
    ) -> LoanFacility:
        loan = cls.get_loan(db, business_id, loan_id, for_update=True)
        if loan.status != LoanFacilityStatus.DRAFT.value:
            raise LoansEquityError(f"Only DRAFT loan facilities can be submitted (got {loan.status}).")
        loan.status = LoanFacilityStatus.PENDING_APPROVAL.value
        loan.submitted_by = actor_id
        loan.submitted_at = datetime.now(UTC)
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_SUBMITTED",
            target_entity="LoanFacility",
            target_id=loan.id,
            change_summary={"facility_code": loan.facility_code, "status": loan.status},
        )
        db.flush()
        return loan

    @classmethod
    def approve_loan_facility(
        cls,
        db: Session,
        *,
        business_id: str,
        loan_id: str,
        actor_id: str,
        actor_role: str,
        emergency_override: bool = False,
        emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> LoanFacility:
        loan = cls.get_loan(db, business_id, loan_id, for_update=True)
        if loan.status != LoanFacilityStatus.PENDING_APPROVAL.value:
            raise LoansEquityError(
                f"Loan facility must be PENDING_APPROVAL to approve (got {loan.status})."
            )
        if _from_universal_engine:
            is_self = _universal_is_self_approved
            fully_approved = True
            apv_id = None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                db,
                business_id=business_id,
                organization_id=loan.organization_id,
                module="FINANCE",
                entity_type="LOAN_REQUEST",
                entity_id=loan.id,
                actor_id=actor_id,
                actor_role=actor_role,
                record_created_by=loan.created_by,
                record_description=f"Loan facility {loan.facility_code}",
                target_entity="LoanFacility",
                amount=loan.principal_amount,
                currency=loan.currency,
                allow_emergency_override=emergency_override,
                emergency_reason=emergency_reason,
                error_cls=LoansEquityError,
            )
        if not fully_approved:
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="LOAN_APPROVAL_STAGE_ADVANCED", target_entity="LoanFacility",
                target_id=loan.id, change_summary={"approval_instance_id": apv_id, "status": loan.status},
            )
            db.flush()
            return loan
        loan.status = LoanFacilityStatus.ACTIVE.value
        loan.approved_by = actor_id
        loan.approved_at = datetime.now(UTC)
        loan.is_self_approved = is_self
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_APPROVED",
            target_entity="LoanFacility",
            target_id=loan.id,
            change_summary={
                "facility_code": loan.facility_code,
                "status": loan.status,
                "is_self_approved": is_self,
            },
        )
        db.flush()
        return loan

    @classmethod
    def reject_loan_facility(
        cls,
        db: Session,
        *,
        business_id: str,
        loan_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
        _from_universal_engine: bool = False,
    ) -> LoanFacility:
        clean_reason = (reason or "").strip()
        if len(clean_reason) < 3:
            raise LoansEquityError("Rejection reason must be at least 3 characters.")
        loan = cls.get_loan(db, business_id, loan_id, for_update=True)
        if loan.status != LoanFacilityStatus.PENDING_APPROVAL.value:
            raise LoansEquityError(
                f"Only PENDING_APPROVAL loan facilities can be rejected (got '{loan.status}')."
            )
        if not _from_universal_engine:
            from app.services.approval_module_bridge import sync_module_negative_decision

            synced_id = sync_module_negative_decision(
                db,
                business_id=business_id,
                entity_type="LOAN_REQUEST",
                entity_id=loan.id,
                action="reject",
                actor_id=actor_id,
                actor_role=actor_role,
                reason=clean_reason,
                error_cls=LoansEquityError,
            )
            if synced_id is None and loan.created_by and loan.created_by == actor_id:
                raise MakerCheckerViolationError(
                    "Maker cannot reject their own loan facility; cancel or use another approver."
                )
        loan.status = LoanFacilityStatus.REJECTED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_REJECTED",
            target_entity="LoanFacility",
            target_id=loan.id,
            change_summary={"facility_code": loan.facility_code, "status": loan.status},
            rationale=clean_reason,
        )
        db.flush()
        return loan

    @classmethod
    def cancel_loan_facility(
        cls,
        db: Session,
        *,
        business_id: str,
        loan_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
        _from_universal_engine: bool = False,
    ) -> LoanFacility:
        loan = cls.get_loan(db, business_id, loan_id, for_update=True)
        if loan.status not in (
            LoanFacilityStatus.DRAFT.value,
            LoanFacilityStatus.PENDING_APPROVAL.value,
        ):
            raise LoansEquityError(f"Cannot cancel loan in '{loan.status}' status.")
        if not _from_universal_engine:
            from app.services.approval_module_bridge import sync_module_negative_decision

            sync_module_negative_decision(
                db, business_id=business_id, entity_type="LOAN_REQUEST", entity_id=loan.id,
                action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                error_cls=LoansEquityError,
            )
        loan.status = LoanFacilityStatus.CANCELLED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_CANCELLED",
            target_entity="LoanFacility",
            target_id=loan.id,
            change_summary={"facility_code": loan.facility_code, "status": loan.status},
            rationale=reason.strip(),
        )
        db.flush()
        return loan

    # ------------------------------------------------------------------
    # Loan Transactions & GL Preview
    # ------------------------------------------------------------------
    @classmethod
    def create_loan_transaction(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        loan_id: str,
        actor_id: str,
        actor_role: str,
        payload: LoanTransactionCreate,
    ) -> LoanTransaction:
        loan = cls.get_loan(db, business_id, loan_id, for_update=True)
        if loan.status != LoanFacilityStatus.ACTIVE.value:
            raise LoansEquityError(
                f"Transactions require an ACTIVE loan facility (got {loan.status})."
            )
        if payload.schedule_line_id:
            line = db.execute(
                select(LoanScheduleLine).where(
                    and_(
                        LoanScheduleLine.id == payload.schedule_line_id,
                        LoanScheduleLine.loan_id == loan.id,
                        LoanScheduleLine.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not line:
                raise LoansEquityError("Referenced schedule line does not belong to this loan.")

        prin = _q_money(payload.principal_amount)
        intr = _q_money(payload.interest_amount)
        total = _q_money(prin + intr)

        if payload.tx_type == LoanTransactionType.DISBURSEMENT:
            pending_disb = sum(
                db.execute(
                    select(LoanTransaction.principal_amount).where(
                        and_(
                            LoanTransaction.business_id == business_id,
                            LoanTransaction.loan_id == loan.id,
                            LoanTransaction.tx_type == LoanTransactionType.DISBURSEMENT.value,
                            LoanTransaction.status == FinancingTxStatus.SUBMITTED.value,
                        )
                    )
                )
                .scalars()
                .all(),
                ZERO,
            )
            if _q_money(loan.outstanding_principal + pending_disb + prin) > loan.principal_amount:
                raise LoansEquityError(
                    f"Disbursement ({prin}) plus outstanding ({loan.outstanding_principal}) "
                    f"and pending ({pending_disb}) exceeds facility limit ({loan.principal_amount})."
                )
        elif payload.tx_type in (
            LoanTransactionType.REPAYMENT,
            LoanTransactionType.PREPAYMENT,
        ) and prin > loan.outstanding_principal:
            raise LoansEquityError(
                f"Principal repayment ({prin}) exceeds outstanding principal ({loan.outstanding_principal})."
            )

        tx = LoanTransaction(
            organization_id=organization_id,
            business_id=business_id,
            loan_id=loan.id,
            schedule_line_id=payload.schedule_line_id,
            tx_type=payload.tx_type.value,
            tx_date=payload.tx_date,
            principal_amount=prin,
            interest_amount=intr,
            total_amount=total,
            currency=loan.currency,
            reference=payload.reference.strip() if payload.reference else None,
            status=FinancingTxStatus.SUBMITTED.value,
            created_by=actor_id,
            notes=payload.notes.strip() if payload.notes else None,
        )
        db.add(tx)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_TX_SUBMITTED",
            target_entity="LoanTransaction",
            target_id=tx.id,
            change_summary={
                "loan_id": loan.id,
                "facility_code": loan.facility_code,
                "tx_type": tx.tx_type,
                "principal_amount": str(prin),
                "interest_amount": str(intr),
                "total_amount": str(total),
                "currency": tx.currency,
            },
        )
        db.flush()
        return tx

    @classmethod
    def preview_loan_transaction_journal(
        cls, db: Session, *, business_id: str, tx_id: str
    ) -> JournalPreviewOut:
        tx = db.execute(
            select(LoanTransaction).where(
                and_(LoanTransaction.id == tx_id, LoanTransaction.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not tx:
            raise LoansEquityNotFoundError(f"Loan transaction '{tx_id}' not found.")
        loan = cls.get_loan(db, business_id, tx.loan_id)
        liab = db.get(Account, loan.liability_account_id) if loan.liability_account_id else None
        cash = db.get(Account, loan.cash_account_id) if loan.cash_account_id else None
        intr_acc = (
            db.get(Account, loan.interest_expense_account_id)
            if loan.interest_expense_account_id
            else None
        )

        missing: list[str] = []
        lines: list[JournalPreviewLineOut] = []

        if tx.tx_type == LoanTransactionType.DISBURSEMENT.value:
            source_type = JournalSourceType.LOAN_DISBURSEMENT.value
            if not cash:
                missing.append("cash_account_id")
            if not liab:
                missing.append("liability_account_id")
            lines = [
                JournalPreviewLineOut(
                    account_id=cash.id if cash else None,
                    account_code=cash.account_code if cash else None,
                    account_name=cash.account_name if cash else None,
                    role="CASH",
                    debit_amount=tx.total_amount,
                    credit_amount=ZERO,
                    description=f"Loan disbursement {loan.facility_code}",
                ),
                JournalPreviewLineOut(
                    account_id=liab.id if liab else None,
                    account_code=liab.account_code if liab else None,
                    account_name=liab.account_name if liab else None,
                    role="LOAN_LIABILITY",
                    debit_amount=ZERO,
                    credit_amount=tx.total_amount,
                    description=f"Loan liability recognized {loan.facility_code}",
                ),
            ]
        elif tx.tx_type == LoanTransactionType.INTEREST_ACCRUAL.value:
            source_type = JournalSourceType.LOAN_INTEREST.value
            if not intr_acc:
                missing.append("interest_expense_account_id")
            if not liab:
                missing.append("liability_account_id")
            lines = [
                JournalPreviewLineOut(
                    account_id=intr_acc.id if intr_acc else None,
                    account_code=intr_acc.account_code if intr_acc else None,
                    account_name=intr_acc.account_name if intr_acc else None,
                    role="INTEREST_EXPENSE",
                    debit_amount=tx.interest_amount,
                    credit_amount=ZERO,
                    description=f"Interest accrual {loan.facility_code}",
                ),
                JournalPreviewLineOut(
                    account_id=liab.id if liab else None,
                    account_code=liab.account_code if liab else None,
                    account_name=liab.account_name if liab else None,
                    role="LOAN_LIABILITY",
                    debit_amount=ZERO,
                    credit_amount=tx.interest_amount,
                    description=f"Accrued interest payable {loan.facility_code}",
                ),
            ]
        else:
            source_type = JournalSourceType.LOAN_REPAYMENT.value
            if not cash:
                missing.append("cash_account_id")
            if tx.principal_amount > ZERO:
                if not liab:
                    missing.append("liability_account_id")
                lines.append(
                    JournalPreviewLineOut(
                        account_id=liab.id if liab else None,
                        account_code=liab.account_code if liab else None,
                        account_name=liab.account_name if liab else None,
                        role="LOAN_LIABILITY",
                        debit_amount=tx.principal_amount,
                        credit_amount=ZERO,
                        description=f"Principal repayment {loan.facility_code}",
                    )
                )
            if tx.interest_amount > ZERO:
                if not intr_acc:
                    missing.append("interest_expense_account_id")
                lines.append(
                    JournalPreviewLineOut(
                        account_id=intr_acc.id if intr_acc else None,
                        account_code=intr_acc.account_code if intr_acc else None,
                        account_name=intr_acc.account_name if intr_acc else None,
                        role="INTEREST_EXPENSE",
                        debit_amount=tx.interest_amount,
                        credit_amount=ZERO,
                        description=f"Interest payment {loan.facility_code}",
                    )
                )
            lines.append(
                JournalPreviewLineOut(
                    account_id=cash.id if cash else None,
                    account_code=cash.account_code if cash else None,
                    account_name=cash.account_name if cash else None,
                    role="CASH",
                    debit_amount=ZERO,
                    credit_amount=tx.total_amount,
                    description=f"Cash outflow {loan.facility_code}",
                )
            )

        total_dr = _q_money(sum((line.debit_amount for line in lines), ZERO))
        total_cr = _q_money(sum((line.credit_amount for line in lines), ZERO))
        return JournalPreviewOut(
            source_type=source_type,
            source_id=tx.id,
            currency=tx.currency,
            posting_ready=(len(missing) == 0 and total_dr == total_cr and total_dr > ZERO),
            missing_accounts=missing,
            total_debit=total_dr,
            total_credit=total_cr,
            is_balanced=(total_dr == total_cr),
            lines=lines,
        )

    @classmethod
    def approve_loan_transaction(
        cls,
        db: Session,
        *,
        business_id: str,
        tx_id: str,
        actor_id: str,
        actor_role: str,
        post_to_gl: bool = False,
        emergency_override: bool = False,
        emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> LoanTransaction:
        stmt = _lock_if_pg(
            select(LoanTransaction).where(
                and_(LoanTransaction.id == tx_id, LoanTransaction.business_id == business_id)
            ),
            db,
        )
        tx = db.execute(stmt).scalar_one_or_none()
        if not tx:
            raise LoansEquityNotFoundError(f"Loan transaction '{tx_id}' not found.")
        if tx.status != FinancingTxStatus.SUBMITTED.value:
            raise LoansEquityError(f"Only SUBMITTED transactions can be approved (got {tx.status}).")

        loan = cls.get_loan(db, business_id, tx.loan_id, for_update=True)
        if _from_universal_engine:
            is_self = _universal_is_self_approved
            fully_approved = True
            apv_id = None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                db,
                business_id=business_id,
                organization_id=tx.organization_id,
                module="FINANCE",
                entity_type="LOAN_DISBURSEMENT",
                entity_id=tx.id,
                actor_id=actor_id,
                actor_role=actor_role,
                record_created_by=tx.created_by,
                record_description=f"Loan {tx.tx_type} {tx.total_amount} {tx.currency}",
                target_entity="LoanTransaction",
                amount=tx.total_amount,
                currency=tx.currency,
                allow_emergency_override=emergency_override,
                emergency_reason=emergency_reason,
                error_cls=LoansEquityError,
            )
        if not fully_approved:
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="LOAN_TX_APPROVAL_STAGE_ADVANCED", target_entity="LoanTransaction",
                target_id=tx.id, change_summary={"approval_instance_id": apv_id, "status": tx.status},
            )
            db.flush()
            return tx

        # Update subledger balances
        if tx.tx_type == LoanTransactionType.DISBURSEMENT.value:
            if _q_money(loan.outstanding_principal + tx.principal_amount) > loan.principal_amount:
                raise LoansEquityError(
                    "Disbursement would cause outstanding principal to exceed facility limit."
                )
            loan.outstanding_principal = _q_money(loan.outstanding_principal + tx.principal_amount)
        elif tx.tx_type in (
            LoanTransactionType.REPAYMENT.value,
            LoanTransactionType.PREPAYMENT.value,
        ):
            if tx.principal_amount > loan.outstanding_principal:
                raise LoansEquityError(
                    "Principal repayment exceeds current outstanding principal."
                )
            loan.outstanding_principal = _q_money(loan.outstanding_principal - tx.principal_amount)
            if tx.schedule_line_id:
                line = db.execute(
                    _lock_if_pg(
                        select(LoanScheduleLine).where(
                            and_(
                                LoanScheduleLine.id == tx.schedule_line_id,
                                LoanScheduleLine.loan_id == loan.id,
                                LoanScheduleLine.business_id == business_id,
                            )
                        ),
                        db,
                    )
                ).scalar_one_or_none()
                if line:
                    line.paid_principal = _q_money(line.paid_principal + tx.principal_amount)
                    line.paid_interest = _q_money(line.paid_interest + tx.interest_amount)
                    if (
                        line.paid_principal >= line.principal_due
                        and line.paid_interest >= line.interest_due
                    ):
                        line.status = LoanScheduleStatus.PAID.value
                    else:
                        line.status = LoanScheduleStatus.PARTIAL.value
            if loan.outstanding_principal == ZERO and loan.status == LoanFacilityStatus.ACTIVE.value:
                loan.status = LoanFacilityStatus.PAID_OFF.value

        tx.approved_by = actor_id
        tx.approved_at = datetime.now(UTC)
        tx.is_self_approved = is_self
        tx.status = FinancingTxStatus.APPROVED.value

        if post_to_gl:
            preview = cls.preview_loan_transaction_journal(db, business_id=business_id, tx_id=tx.id)
            if not preview.posting_ready:
                raise LoansEquityError(
                    f"Cannot post to GL; missing accounts: {', '.join(preview.missing_accounts)}"
                )
            entry = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=tx.tx_date,
                accounting_date=tx.tx_date,
                description=f"{loan.facility_code} {tx.tx_type}",
                lines=[
                    {
                        "account_id": line.account_id,
                        "debit_amount": line.debit_amount,
                        "credit_amount": line.credit_amount,
                        "description": line.description,
                    }
                    for line in preview.lines
                ],
                source_type=preview.source_type,
                source_id=tx.id,
                currency=tx.currency,
                created_by=tx.created_by,
                auto_validate=True,
            )
            LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=entry.id,
                posted_by=actor_id,
                actor_role=actor_role,
                allow_emergency_override=emergency_override,
                emergency_reason=emergency_reason,
            )
            tx.journal_entry_id = entry.id
            tx.status = FinancingTxStatus.POSTED.value

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_TX_APPROVED",
            target_entity="LoanTransaction",
            target_id=tx.id,
            change_summary={
                "loan_id": loan.id,
                "status": tx.status,
                "journal_entry_id": tx.journal_entry_id,
                "is_self_approved": is_self,
            },
        )
        db.flush()
        return tx

    @classmethod
    def reject_loan_transaction(
        cls,
        db: Session,
        *,
        business_id: str,
        tx_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
        _from_universal_engine: bool = False,
    ) -> LoanTransaction:
        stmt = _lock_if_pg(
            select(LoanTransaction).where(
                and_(LoanTransaction.id == tx_id, LoanTransaction.business_id == business_id)
            ),
            db,
        )
        tx = db.execute(stmt).scalar_one_or_none()
        if not tx:
            raise LoansEquityNotFoundError(f"Loan transaction '{tx_id}' not found.")
        if tx.status != FinancingTxStatus.SUBMITTED.value:
            raise LoansEquityError(f"Only SUBMITTED transactions can be rejected (got {tx.status}).")
        if not _from_universal_engine:
            from app.services.approval_module_bridge import sync_module_negative_decision

            sync_module_negative_decision(
                db, business_id=business_id, entity_type="LOAN_DISBURSEMENT", entity_id=tx.id,
                action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                error_cls=LoansEquityError,
            )
        tx.status = FinancingTxStatus.REJECTED.value
        tx.rejected_by = actor_id
        tx.rejected_at = datetime.now(UTC)
        tx.rejection_reason = reason.strip()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="LOAN_TX_REJECTED",
            target_entity="LoanTransaction",
            target_id=tx.id,
            change_summary={"status": tx.status},
            rationale=tx.rejection_reason,
        )
        db.flush()
        return tx

    # ------------------------------------------------------------------
    # Equity Stakeholders & Cap Table
    # ------------------------------------------------------------------
    @classmethod
    def create_stakeholder(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: EquityStakeholderCreate,
    ) -> EquityStakeholder:
        code = payload.stakeholder_code.strip()
        exists = db.execute(
            select(EquityStakeholder.id).where(
                and_(
                    EquityStakeholder.business_id == business_id,
                    EquityStakeholder.stakeholder_code == code,
                )
            )
        ).scalar_one_or_none()
        if exists:
            raise LoansEquityError(f"Stakeholder code '{code}' already exists in this business.")
        sh = EquityStakeholder(
            organization_id=organization_id,
            business_id=business_id,
            stakeholder_code=code,
            name=payload.name.strip(),
            stakeholder_type=payload.stakeholder_type.value,
            email=payload.email.strip().lower() if payload.email else None,
            share_class=payload.share_class.strip().upper(),
            shares_held=ZERO,
            capital_contributed=ZERO,
            currency=payload.currency,
            created_by=actor_id,
            notes=payload.notes.strip() if payload.notes else None,
        )
        db.add(sh)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="EQUITY_STAKEHOLDER_CREATED",
            target_entity="EquityStakeholder",
            target_id=sh.id,
            change_summary={
                "stakeholder_code": sh.stakeholder_code,
                "name": sh.name,
                "share_class": sh.share_class,
                "currency": sh.currency,
            },
        )
        db.flush()
        return sh

    @classmethod
    def list_stakeholders(cls, db: Session, business_id: str) -> list[EquityStakeholderOut]:
        rows = list(
            db.execute(
                select(EquityStakeholder)
                .where(EquityStakeholder.business_id == business_id)
                .order_by(EquityStakeholder.shares_held.desc(), EquityStakeholder.name.asc())
            )
            .scalars()
            .all()
        )
        total_shares = sum((r.shares_held for r in rows if r.is_active), ZERO)
        out: list[EquityStakeholderOut] = []
        for r in rows:
            pct = (
                ((r.shares_held / total_shares) * Decimal(100)).quantize(
                    MONEY_Q, rounding=ROUND_HALF_UP
                )
                if r.is_active and total_shares > ZERO
                else ZERO
            )
            item = EquityStakeholderOut.model_validate(r)
            item.ownership_percent = pct
            out.append(item)
        return out

    @classmethod
    def create_equity_transaction(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: EquityTransactionCreate,
    ) -> EquityTransaction:
        sh = db.execute(
            select(EquityStakeholder).where(
                and_(
                    EquityStakeholder.id == payload.stakeholder_id,
                    EquityStakeholder.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if not sh:
            raise LoansEquityNotFoundError("Stakeholder not found in this business workspace.")
        if payload.currency != sh.currency:
            raise LoansEquityError(
                f"Transaction currency ({payload.currency}) must match stakeholder currency ({sh.currency})."
            )

        if payload.counterparty_stakeholder_id:
            cp = db.execute(
                select(EquityStakeholder).where(
                    and_(
                        EquityStakeholder.id == payload.counterparty_stakeholder_id,
                        EquityStakeholder.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not cp:
                raise LoansEquityNotFoundError(
                    "Counterparty stakeholder not found in this business workspace."
                )
            if cp.currency != sh.currency:
                raise LoansEquityError("Share transfer stakeholders must share the same currency.")
            if payload.tx_type == EquityTransactionType.SHARE_TRANSFER and payload.share_count > sh.shares_held:
                raise LoansEquityError(
                    f"Transfer share count ({payload.share_count}) exceeds stakeholder shares held ({sh.shares_held})."
                )

        _validate_account(db, business_id, payload.equity_account_id, "Equity")
        _validate_account(db, business_id, payload.cash_account_id, "Cash")

        tx = EquityTransaction(
            organization_id=organization_id,
            business_id=business_id,
            stakeholder_id=sh.id,
            counterparty_stakeholder_id=payload.counterparty_stakeholder_id,
            tx_type=payload.tx_type.value,
            tx_date=payload.tx_date,
            share_count=_q_money(payload.share_count),
            amount=_q_money(payload.amount),
            price_per_share=_q_money(payload.price_per_share)
            if payload.price_per_share is not None
            else None,
            currency=payload.currency,
            reference=payload.reference.strip() if payload.reference else None,
            status=FinancingTxStatus.SUBMITTED.value,
            equity_account_id=payload.equity_account_id,
            cash_account_id=payload.cash_account_id,
            created_by=actor_id,
            notes=payload.notes.strip() if payload.notes else None,
        )
        db.add(tx)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="EQUITY_TX_SUBMITTED",
            target_entity="EquityTransaction",
            target_id=tx.id,
            change_summary={
                "stakeholder_id": tx.stakeholder_id,
                "tx_type": tx.tx_type,
                "share_count": str(tx.share_count),
                "amount": str(tx.amount),
                "currency": tx.currency,
            },
        )
        db.flush()
        return tx

    @classmethod
    def list_equity_transactions(cls, db: Session, business_id: str) -> list[EquityTransaction]:
        stmt = (
            select(EquityTransaction)
            .where(EquityTransaction.business_id == business_id)
            .order_by(EquityTransaction.tx_date.desc(), EquityTransaction.created_at.desc())
        )
        return list(db.execute(stmt).scalars().all())

    @classmethod
    def preview_equity_transaction_journal(
        cls, db: Session, *, business_id: str, tx_id: str
    ) -> JournalPreviewOut:
        tx = db.execute(
            select(EquityTransaction).where(
                and_(EquityTransaction.id == tx_id, EquityTransaction.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not tx:
            raise LoansEquityNotFoundError(f"Equity transaction '{tx_id}' not found.")

        eq_acc = db.get(Account, tx.equity_account_id) if tx.equity_account_id else None
        cash_acc = db.get(Account, tx.cash_account_id) if tx.cash_account_id else None
        missing: list[str] = []
        lines: list[JournalPreviewLineOut] = []

        if tx.tx_type in (
            EquityTransactionType.CAPITAL_CONTRIBUTION.value,
            EquityTransactionType.SHARE_ISSUANCE.value,
        ):
            if tx.amount > ZERO:
                if not cash_acc:
                    missing.append("cash_account_id")
                if not eq_acc:
                    missing.append("equity_account_id")
                lines = [
                    JournalPreviewLineOut(
                        account_id=cash_acc.id if cash_acc else None,
                        account_code=cash_acc.account_code if cash_acc else None,
                        account_name=cash_acc.account_name if cash_acc else None,
                        role="CASH",
                        debit_amount=tx.amount,
                        credit_amount=ZERO,
                        description=f"Equity cash inflow ({tx.tx_type})",
                    ),
                    JournalPreviewLineOut(
                        account_id=eq_acc.id if eq_acc else None,
                        account_code=eq_acc.account_code if eq_acc else None,
                        account_name=eq_acc.account_name if eq_acc else None,
                        role="EQUITY_CAPITAL",
                        debit_amount=ZERO,
                        credit_amount=tx.amount,
                        description=f"Capital / share issuance ({tx.tx_type})",
                    ),
                ]
        elif tx.tx_type in (
            EquityTransactionType.DIVIDEND_PAID.value,
            EquityTransactionType.CAPITAL_WITHDRAWAL.value,
        ):
            if not eq_acc:
                missing.append("equity_account_id")
            if not cash_acc:
                missing.append("cash_account_id")
            lines = [
                JournalPreviewLineOut(
                    account_id=eq_acc.id if eq_acc else None,
                    account_code=eq_acc.account_code if eq_acc else None,
                    account_name=eq_acc.account_name if eq_acc else None,
                    role="EQUITY_DISTRIBUTION",
                    debit_amount=tx.amount,
                    credit_amount=ZERO,
                    description=f"Equity distribution ({tx.tx_type})",
                ),
                JournalPreviewLineOut(
                    account_id=cash_acc.id if cash_acc else None,
                    account_code=cash_acc.account_code if cash_acc else None,
                    account_name=cash_acc.account_name if cash_acc else None,
                    role="CASH",
                    debit_amount=ZERO,
                    credit_amount=tx.amount,
                    description=f"Cash payout ({tx.tx_type})",
                ),
            ]
        # SHARE_TRANSFER and DIVIDEND_DECLARED without cash settlement are memo/cap-table entries if amount == 0

        total_dr = _q_money(sum((line.debit_amount for line in lines), ZERO))
        total_cr = _q_money(sum((line.credit_amount for line in lines), ZERO))
        return JournalPreviewOut(
            source_type=JournalSourceType.EQUITY_TRANSACTION.value,
            source_id=tx.id,
            currency=tx.currency,
            posting_ready=(len(missing) == 0 and total_dr == total_cr and total_dr > ZERO),
            missing_accounts=missing,
            total_debit=total_dr,
            total_credit=total_cr,
            is_balanced=(total_dr == total_cr),
            lines=lines,
        )

    @classmethod
    def approve_equity_transaction(
        cls,
        db: Session,
        *,
        business_id: str,
        tx_id: str,
        actor_id: str,
        actor_role: str,
        post_to_gl: bool = False,
        emergency_override: bool = False,
        emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> EquityTransaction:
        tx = db.execute(
            _lock_if_pg(
                select(EquityTransaction).where(
                    and_(
                        EquityTransaction.id == tx_id,
                        EquityTransaction.business_id == business_id,
                    )
                ),
                db,
            )
        ).scalar_one_or_none()
        if not tx:
            raise LoansEquityNotFoundError(f"Equity transaction '{tx_id}' not found.")
        if tx.status != FinancingTxStatus.SUBMITTED.value:
            raise LoansEquityError(f"Only SUBMITTED transactions can be approved (got {tx.status}).")

        if _from_universal_engine:
            is_self = _universal_is_self_approved
            fully_approved = True
            apv_id = None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                db,
                business_id=business_id,
                organization_id=tx.organization_id,
                module="FINANCE",
                entity_type="EQUITY_TRANSACTION",
                entity_id=tx.id,
                actor_id=actor_id,
                actor_role=actor_role,
                record_created_by=tx.created_by,
                record_description=f"Equity {tx.tx_type} {tx.amount} {tx.currency}",
                target_entity="EquityTransaction",
                amount=tx.amount,
                currency=tx.currency,
                allow_emergency_override=emergency_override,
                emergency_reason=emergency_reason,
                error_cls=LoansEquityError,
            )
        if not fully_approved:
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="EQUITY_TX_APPROVAL_STAGE_ADVANCED", target_entity="EquityTransaction",
                target_id=tx.id, change_summary={"approval_instance_id": apv_id, "status": tx.status},
            )
            db.flush()
            return tx

        if tx.tx_type == EquityTransactionType.SHARE_TRANSFER.value and tx.counterparty_stakeholder_id:
            lock_ids = sorted({tx.stakeholder_id, tx.counterparty_stakeholder_id})
            locked = {
                row.id: row
                for row in db.execute(
                    _lock_if_pg(
                        select(EquityStakeholder)
                        .where(
                            and_(
                                EquityStakeholder.id.in_(lock_ids),
                                EquityStakeholder.business_id == business_id,
                            )
                        )
                        .order_by(EquityStakeholder.id),
                        db,
                    )
                )
                .scalars()
                .all()
            }
            sh = locked[tx.stakeholder_id]
            cp = locked[tx.counterparty_stakeholder_id]
            if tx.share_count > sh.shares_held:
                raise LoansEquityError("Transfer share count exceeds source stakeholder shares held.")
            sh.shares_held = _q_money(sh.shares_held - tx.share_count)
            cp.shares_held = _q_money(cp.shares_held + tx.share_count)
        else:
            sh = db.execute(
                _lock_if_pg(
                    select(EquityStakeholder).where(
                        and_(
                            EquityStakeholder.id == tx.stakeholder_id,
                            EquityStakeholder.business_id == business_id,
                        )
                    ),
                    db,
                )
            ).scalar_one()

            if tx.tx_type == EquityTransactionType.CAPITAL_CONTRIBUTION.value:
                sh.capital_contributed = _q_money(sh.capital_contributed + tx.amount)
                sh.shares_held = _q_money(sh.shares_held + tx.share_count)
            elif tx.tx_type == EquityTransactionType.SHARE_ISSUANCE.value:
                sh.shares_held = _q_money(sh.shares_held + tx.share_count)
                sh.capital_contributed = _q_money(sh.capital_contributed + tx.amount)
            elif tx.tx_type == EquityTransactionType.CAPITAL_WITHDRAWAL.value:
                if tx.amount > sh.capital_contributed:
                    raise LoansEquityError("Withdrawal exceeds stakeholder contributed capital.")
                if tx.share_count > sh.shares_held:
                    raise LoansEquityError("Share redemption exceeds shares held.")
                sh.capital_contributed = _q_money(sh.capital_contributed - tx.amount)
                sh.shares_held = _q_money(sh.shares_held - tx.share_count)

        tx.approved_by = actor_id
        tx.approved_at = datetime.now(UTC)
        tx.is_self_approved = is_self
        tx.status = FinancingTxStatus.APPROVED.value

        if post_to_gl:
            preview = cls.preview_equity_transaction_journal(
                db, business_id=business_id, tx_id=tx.id
            )
            if not preview.posting_ready:
                raise LoansEquityError(
                    f"Cannot post equity transaction to GL; missing accounts: {', '.join(preview.missing_accounts)}"
                )
            entry = LedgerService.create_journal_entry(
                db=db,
                business_id=business_id,
                entry_date=tx.tx_date,
                accounting_date=tx.tx_date,
                description=f"Equity {tx.tx_type} - {sh.name}",
                lines=[
                    {
                        "account_id": line.account_id,
                        "debit_amount": line.debit_amount,
                        "credit_amount": line.credit_amount,
                        "description": line.description,
                    }
                    for line in preview.lines
                ],
                source_type=preview.source_type,
                source_id=tx.id,
                currency=tx.currency,
                created_by=tx.created_by,
                auto_validate=True,
            )
            LedgerService.post_entry(
                db=db,
                business_id=business_id,
                entry_id=entry.id,
                posted_by=actor_id,
                actor_role=actor_role,
                allow_emergency_override=emergency_override,
                emergency_reason=emergency_reason,
            )
            tx.journal_entry_id = entry.id
            tx.status = FinancingTxStatus.POSTED.value

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="EQUITY_TX_APPROVED",
            target_entity="EquityTransaction",
            target_id=tx.id,
            change_summary={
                "tx_type": tx.tx_type,
                "status": tx.status,
                "journal_entry_id": tx.journal_entry_id,
                "is_self_approved": is_self,
            },
        )
        db.flush()
        return tx

    @classmethod
    def reject_equity_transaction(
        cls,
        db: Session,
        *,
        business_id: str,
        tx_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
        _from_universal_engine: bool = False,
    ) -> EquityTransaction:
        tx = db.execute(
            _lock_if_pg(
                select(EquityTransaction).where(
                    and_(
                        EquityTransaction.id == tx_id,
                        EquityTransaction.business_id == business_id,
                    )
                ),
                db,
            )
        ).scalar_one_or_none()
        if not tx:
            raise LoansEquityNotFoundError(f"Equity transaction '{tx_id}' not found.")
        if tx.status != FinancingTxStatus.SUBMITTED.value:
            raise LoansEquityError(f"Only SUBMITTED transactions can be rejected (got {tx.status}).")
        if not _from_universal_engine:
            from app.services.approval_module_bridge import sync_module_negative_decision

            sync_module_negative_decision(
                db, business_id=business_id, entity_type="EQUITY_TRANSACTION", entity_id=tx.id,
                action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                error_cls=LoansEquityError,
            )
        tx.status = FinancingTxStatus.REJECTED.value
        tx.rejected_by = actor_id
        tx.rejected_at = datetime.now(UTC)
        tx.rejection_reason = reason.strip()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="EQUITY_TX_REJECTED",
            target_entity="EquityTransaction",
            target_id=tx.id,
            change_summary={"status": tx.status},
            rationale=tx.rejection_reason,
        )
        db.flush()
        return tx

    # ------------------------------------------------------------------
    # BI Summary (strictly grouped by currency — never blended)
    # ------------------------------------------------------------------
    @classmethod
    def get_capital_structure_summary(
        cls, db: Session, *, business_id: str, as_of_date: date | None = None
    ) -> CapitalStructureSummaryOut:
        ref_date = as_of_date or datetime.now(UTC).date()
        horizon = ref_date + relativedelta(months=12)

        loans = cls.list_loans(db, business_id)
        active_loans = [ln for ln in loans if ln.status == LoanFacilityStatus.ACTIVE.value]
        pending_loans = sum(
            1 for ln in loans if ln.status == LoanFacilityStatus.PENDING_APPROVAL.value
        )

        debt_groups: dict[str, list[LoanFacility]] = {}
        for ln in active_loans:
            debt_groups.setdefault(ln.currency, []).append(ln)

        debt_summary: list[CurrencyDebtSummaryOut] = []
        for cur in sorted(debt_groups.keys()):
            items = debt_groups[cur]
            tot_prin = _q_money(sum((i.principal_amount for i in items), ZERO))
            tot_out = _q_money(sum((i.outstanding_principal for i in items), ZERO))
            weighted_num = sum((i.principal_amount * i.annual_interest_rate for i in items), Decimal(0))
            wavg = _q_rate(weighted_num / tot_prin) if tot_prin > ZERO else Decimal("0.000000")

            m3 = ref_date + relativedelta(months=3)
            m6 = ref_date + relativedelta(months=6)
            loan_ids = [i.id for i in items]
            all_open_sched = list(
                db.execute(
                    select(LoanScheduleLine).where(
                        and_(
                            LoanScheduleLine.business_id == business_id,
                            LoanScheduleLine.loan_id.in_(loan_ids),
                            LoanScheduleLine.due_date >= ref_date,
                            LoanScheduleLine.status.in_(
                                (LoanScheduleStatus.SCHEDULED.value, LoanScheduleStatus.PARTIAL.value)
                            ),
                        )
                    )
                )
                .scalars()
                .all()
            )
            sched_lines = [s for s in all_open_sched if s.due_date <= horizon]
            due_p = _q_money(sum((s.principal_due - s.paid_principal for s in sched_lines), ZERO))
            due_i = _q_money(sum((s.interest_due - s.paid_interest for s in sched_lines), ZERO))
            b_0_3 = ZERO
            b_3_6 = ZERO
            b_6_12 = ZERO
            b_12_plus = ZERO
            for s in all_open_sched:
                rem = (s.principal_due - s.paid_principal) + (s.interest_due - s.paid_interest)
                if rem <= ZERO:
                    continue
                if s.due_date <= m3:
                    b_0_3 += rem
                elif s.due_date <= m6:
                    b_3_6 += rem
                elif s.due_date <= horizon:
                    b_6_12 += rem
                else:
                    b_12_plus += rem
            debt_summary.append(
                CurrencyDebtSummaryOut(
                    currency=cur,
                    facility_count=len(items),
                    total_principal=tot_prin,
                    total_outstanding_principal=tot_out,
                    weighted_avg_interest_rate=wavg,
                    due_next_12m_principal=due_p,
                    due_next_12m_interest=due_i,
                    due_next_12m_total=_q_money(due_p + due_i),
                    maturity_buckets=MaturityBucketsOut(
                        due_0_3m=_q_money(b_0_3),
                        due_3_6m=_q_money(b_3_6),
                        due_6_12m=_q_money(b_6_12),
                        due_beyond_12m=_q_money(b_12_plus),
                    ),
                )
            )

        stakeholders = list(
            db.execute(
                select(EquityStakeholder).where(
                    and_(
                        EquityStakeholder.business_id == business_id,
                        EquityStakeholder.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        eq_txs = cls.list_equity_transactions(db, business_id)
        approved_eq_txs = [
            t
            for t in eq_txs
            if t.status in (FinancingTxStatus.APPROVED.value, FinancingTxStatus.POSTED.value)
        ]

        eq_groups: dict[str, list[EquityStakeholder]] = {}
        for sh in stakeholders:
            eq_groups.setdefault(sh.currency, []).append(sh)

        equity_summary: list[CurrencyEquitySummaryOut] = []
        for cur in sorted(eq_groups.keys()):
            items = eq_groups[cur]
            cur_txs = [t for t in approved_eq_txs if t.currency == cur]
            divs = _q_money(
                sum(
                    (
                        t.amount
                        for t in cur_txs
                        if t.tx_type == EquityTransactionType.DIVIDEND_PAID.value
                    ),
                    ZERO,
                )
            )
            wds = _q_money(
                sum(
                    (
                        t.amount
                        for t in cur_txs
                        if t.tx_type == EquityTransactionType.CAPITAL_WITHDRAWAL.value
                    ),
                    ZERO,
                )
            )
            equity_summary.append(
                CurrencyEquitySummaryOut(
                    currency=cur,
                    stakeholder_count=len(items),
                    total_shares=_q_money(sum((i.shares_held for i in items), ZERO)),
                    total_capital_contributed=_q_money(
                        sum((i.capital_contributed for i in items), ZERO)
                    ),
                    total_dividends_paid=divs,
                    total_withdrawals=wds,
                )
            )

        pending_loan_tx = len(
            db.execute(
                select(LoanTransaction.id).where(
                    and_(
                        LoanTransaction.business_id == business_id,
                        LoanTransaction.status == FinancingTxStatus.SUBMITTED.value,
                    )
                )
            )
            .scalars()
            .all()
        )
        pending_eq_tx = sum(1 for t in eq_txs if t.status == FinancingTxStatus.SUBMITTED.value)

        return CapitalStructureSummaryOut(
            business_id=business_id,
            as_of_date=ref_date,
            debt_by_currency=debt_summary,
            equity_by_currency=equity_summary,
            pending_loan_facilities=pending_loans,
            pending_loan_transactions=pending_loan_tx,
            pending_equity_transactions=pending_eq_tx,
        )
