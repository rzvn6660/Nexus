"""WP-16 Advances & Prepayments Service: Customer Advances, Vendor Prepayments, Supplier Statements."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.advances_prepayments import (
    AdvancePrepaymentStatus,
    CustomerAdvance,
    CustomerAdvanceAllocation,
    VendorPrepayment,
    VendorPrepaymentAllocation,
)
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.bank_reconciliation import FinanceBankAccount
from app.models.finance.journal import JournalSourceType
from app.models.finance.payables import (
    BillPayment,
    BillStatus,
    Supplier,
    SupplierCreditNote,
    VendorBill,
)
from app.models.finance.receivables import Invoice, InvoiceStatus
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)


class AdvancesPrepaymentsError(Exception):
    """Base domain error for customer advances and vendor prepayments."""


class AdvancesPrepaymentsNotFoundError(AdvancesPrepaymentsError):
    """Raised when an advance, prepayment, customer, or supplier is not found."""


class AdvancesPrepaymentsService:
    """Manages Customer Advances (Liability 2150), Vendor Prepayments (Asset 1310), and Supplier Statements."""

    ACCOUNT_BANK = "1020"
    ACCOUNT_AR = "1100"
    ACCOUNT_AP = "2010"
    ACCOUNT_CUSTOMER_ADVANCE = "2150"
    ACCOUNT_VENDOR_PREPAYMENT = "1310"

    @classmethod
    def _ensure_control_account(
        cls,
        db: Session,
        business_id: str,
        code: str,
        name: str,
        account_type: str,
        subtype: str,
        normal_balance: str,
        parent_code: str,
        currency: str,
    ) -> Account:
        acc = ChartOfAccountsService.get_account_by_code(db, business_id, code)
        if acc:
            return acc
        parent = ChartOfAccountsService.get_account_by_code(db, business_id, parent_code)
        if not parent:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
            acc = ChartOfAccountsService.get_account_by_code(db, business_id, code)
            if acc:
                return acc
            parent = ChartOfAccountsService.get_account_by_code(db, business_id, parent_code)
        return ChartOfAccountsService.create_account(
            db,
            business_id=business_id,
            code=code,
            name=name,
            account_type=account_type,
            account_subtype=subtype,
            normal_balance=normal_balance,
            parent_id=parent.id if parent else None,
            currency=currency,
            is_reconcilable=True,
            is_system=True,
        )

    @classmethod
    def _resolve_bank_gl_account(
        cls, db: Session, business_id: str, bank_account_id: str | None, currency: str
    ) -> Account:
        if bank_account_id:
            bank_acct = db.get(FinanceBankAccount, bank_account_id)
            if bank_acct is not None:
                if bank_acct.business_id != business_id:
                    raise AdvancesPrepaymentsError("Specified bank account not found for business.")
                if not bank_acct.is_active:
                    raise AdvancesPrepaymentsError("Specified bank account is inactive.")
                acc = db.get(Account, bank_acct.gl_account_id)
                if not acc or acc.business_id != business_id:
                    raise AdvancesPrepaymentsError("Linked bank/cash GL account not found for business.")
                if acc.account_type != AccountType.ASSET.value:
                    raise AdvancesPrepaymentsError("Linked bank/cash account must be an ASSET GL account.")
                return acc
            acc = db.get(Account, bank_account_id)
            if not acc or acc.business_id != business_id:
                raise AdvancesPrepaymentsError("Specified bank account not found for business.")
            if acc.account_type != AccountType.ASSET.value:
                raise AdvancesPrepaymentsError("Bank/cash account must be an ASSET GL account.")
            return acc
        acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_BANK)
        if not acc:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
            acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_BANK)
        if not acc:
            raise AdvancesPrepaymentsError("Default Operating Bank account (1020) missing.")
        return acc

    @classmethod
    def _next_number(cls, db: Session, model: type[Any], field: Any, business_id: str, prefix: str, year: int) -> str:
        full_prefix = f"{prefix}-{year}-"
        count = db.execute(
            select(func.count(model.id)).where(
                model.business_id == business_id,
                field.like(f"{full_prefix}%"),
            )
        ).scalar_one()
        return f"{full_prefix}{(count or 0) + 1:04d}"

    # ------------------------------------------------------------------
    # CUSTOMER ADVANCES (Liability 2150)
    # ------------------------------------------------------------------

    @classmethod
    def create_customer_advance(
        cls,
        db: Session,
        business_id: str,
        *,
        customer_id: int,
        receipt_date: date,
        amount: Decimal,
        payment_method: str = "BANK_TRANSFER",
        bank_account_id: str | None = None,
        currency: str = "AED",
        reference: str | None = None,
        notes: str | None = None,
        advance_number: str | None = None,
        created_by: str,
        actor_role: str,
    ) -> CustomerAdvance:
        customer = db.get(Customer, customer_id)
        if not customer or customer.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Customer {customer_id} not found in this business.")
        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise AdvancesPrepaymentsError("Customer advance amount must be greater than zero.")
        resolved_bank_gl_id: str | None = None
        if bank_account_id:
            resolved_bank_gl_id = cls._resolve_bank_gl_account(
                db, business_id, bank_account_id, currency
            ).id

        num = advance_number or cls._next_number(
            db, CustomerAdvance, CustomerAdvance.advance_number, business_id, "ADV", receipt_date.year
        )
        adv = CustomerAdvance(
            business_id=business_id,
            customer_id=customer_id,
            advance_number=num,
            receipt_date=receipt_date,
            payment_method=payment_method,
            bank_account_id=resolved_bank_gl_id,
            currency=currency.upper(),
            amount=amt,
            status=AdvancePrepaymentStatus.DRAFT.value,
            reference=reference,
            notes=notes,
            created_by=created_by,
        )
        db.add(adv)
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            event_category="CUSTOMER_ADVANCE_CREATE",
            target_entity="CustomerAdvance",
            target_id=adv.id,
            change_summary={
                "advance_number": adv.advance_number,
                "customer_id": customer_id,
                "amount": str(amt),
                "currency": adv.currency,
            },
            rationale=notes or "Created DRAFT customer advance",
        )
        db.flush()
        return adv

    @classmethod
    def list_customer_advances(
        cls,
        db: Session,
        business_id: str,
        *,
        search: str | None = None,
        status: str | None = None,
        customer_id: int | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[CustomerAdvance], int]:
        query = select(CustomerAdvance).where(CustomerAdvance.business_id == business_id)
        if status:
            query = query.where(CustomerAdvance.status == status)
        if customer_id is not None:
            query = query.where(CustomerAdvance.customer_id == customer_id)
        if search:
            term = f"%{search.strip()}%"
            query = query.where(
                CustomerAdvance.advance_number.ilike(term)
                | CustomerAdvance.reference.ilike(term)
            )
        total = db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
        rows = db.execute(
            query.order_by(CustomerAdvance.receipt_date.desc(), CustomerAdvance.created_at.desc())
            .offset(skip)
            .limit(limit)
        ).scalars().all()
        return list(rows), int(total)

    @classmethod
    def get_customer_advance_detail(
        cls, db: Session, business_id: str, advance_id: str
    ) -> dict[str, Any]:
        adv = db.get(CustomerAdvance, advance_id)
        if not adv or adv.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Customer advance '{advance_id}' not found.")
        audits = db.execute(
            select(FinancialAuditEvent)
            .where(
                FinancialAuditEvent.business_id == business_id,
                FinancialAuditEvent.target_entity == "CustomerAdvance",
                FinancialAuditEvent.target_id == adv.id,
            )
            .order_by(FinancialAuditEvent.created_at.asc())
        ).scalars().all()
        return {"advance": adv, "allocations": list(adv.allocations), "audit_events": list(audits)}

    @classmethod
    def approve_customer_advance(
        cls,
        db: Session,
        business_id: str,
        advance_id: str,
        *,
        approved_by: str,
        actor_role: str,
    ) -> CustomerAdvance:
        """Approve & post customer advance: Dr Bank / Cr 2150 Customer Advances (Liability)."""
        adv = db.get(CustomerAdvance, advance_id)
        if not adv or adv.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Customer advance '{advance_id}' not found.")
        if adv.status != AdvancePrepaymentStatus.DRAFT.value:
            raise AdvancesPrepaymentsError(
                f"Customer advance in '{adv.status}' status cannot be approved."
            )

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            record_created_by=adv.created_by,
            record_description=f"Approve Customer Advance {adv.advance_number}",
            target_entity="CustomerAdvance",
            target_id=adv.id,
        )

        bank_acc = cls._resolve_bank_gl_account(db, business_id, adv.bank_account_id, adv.currency)
        adv_liab_acc = cls._ensure_control_account(
            db,
            business_id,
            cls.ACCOUNT_CUSTOMER_ADVANCE,
            "Customer Advances / Deposits",
            AccountType.LIABILITY.value,
            AccountSubtype.OTHER_LIABILITIES.value,
            NormalBalance.CREDIT.value,
            "2000",
            adv.currency,
        )

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=adv.receipt_date,
            accounting_date=adv.receipt_date,
            description=f"Customer Advance Receipt {adv.advance_number}",
            lines=[
                {
                    "account_id": bank_acc.id,
                    "debit_amount": adv.amount,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Advance received {adv.advance_number}",
                },
                {
                    "account_id": adv_liab_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": adv.amount,
                    "description": f"Customer deposit liability {adv.advance_number}",
                },
            ],
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"cust_advance_{adv.id}",
            currency=adv.currency,
            created_by=approved_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=approved_by,
            rationale=f"Approved customer advance {adv.advance_number}",
            actor_role=actor_role,
            is_system_origin=True,
        )

        adv.status = AdvancePrepaymentStatus.POSTED.value
        adv.journal_entry_id = posted.id
        adv.approved_by = approved_by
        adv.approved_at = datetime.now(UTC)

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            event_category="CUSTOMER_ADVANCE_APPROVE",
            target_entity="CustomerAdvance",
            target_id=adv.id,
            change_summary={"advance_number": adv.advance_number, "journal_entry_id": posted.id},
            rationale=f"Approved & posted customer advance {adv.advance_number}",
        )
        db.flush()
        return adv

    @classmethod
    def apply_customer_advance(
        cls,
        db: Session,
        business_id: str,
        advance_id: str,
        *,
        allocations: list[dict[str, Any]],
        allocation_date: date,
        applied_by: str,
        actor_role: str,
        notes: str | None = None,
    ) -> CustomerAdvance:
        """Apply customer advance to 1+ invoices: Dr 2150 Customer Advances / Cr 1100 AR."""
        adv = db.get(CustomerAdvance, advance_id)
        if not adv or adv.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Customer advance '{advance_id}' not found.")
        if adv.status not in (
            AdvancePrepaymentStatus.POSTED.value,
            AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
        ):
            raise AdvancesPrepaymentsError(
                f"Customer advance in '{adv.status}' status cannot be applied."
            )
        if not allocations:
            raise AdvancesPrepaymentsError("At least one invoice allocation must be provided.")

        remaining = (adv.amount - adv.applied_amount - adv.refunded_amount).quantize(Decimal("0.0001"))
        if remaining <= Decimal("0.0000"):
            raise AdvancesPrepaymentsError("Customer advance has no unapplied balance.")

        total_apply = Decimal("0.0000")
        seen: set[str] = set()
        for item in allocations:
            inv_id = item["invoice_id"]
            if inv_id in seen:
                raise AdvancesPrepaymentsError(f"Duplicate invoice '{inv_id}' in allocations.")
            seen.add(inv_id)
            amt = Decimal(str(item["amount"])).quantize(Decimal("0.0001"))
            if amt <= Decimal("0.0000"):
                raise AdvancesPrepaymentsError("Allocation amount must be positive.")
            inv = db.get(Invoice, inv_id)
            if not inv or inv.business_id != business_id:
                raise AdvancesPrepaymentsNotFoundError(f"Invoice '{inv_id}' not found.")
            if inv.customer_id != adv.customer_id:
                raise AdvancesPrepaymentsError(f"Invoice '{inv.invoice_number}' belongs to a different customer.")
            if inv.currency.upper() != adv.currency.upper():
                raise AdvancesPrepaymentsError("Currency mismatch between customer advance and invoice.")
            if inv.status not in (
                InvoiceStatus.ISSUED.value,
                InvoiceStatus.OVERDUE.value,
                InvoiceStatus.PARTIALLY_PAID.value,
            ):
                raise AdvancesPrepaymentsError(f"Invoice '{inv.invoice_number}' in '{inv.status}' status cannot be settled.")
            if amt > inv.balance_due:
                raise AdvancesPrepaymentsError(
                    f"Allocation ({amt}) exceeds invoice '{inv.invoice_number}' balance due ({inv.balance_due})."
                )
            total_apply += amt

        if total_apply > remaining:
            raise AdvancesPrepaymentsError(
                f"Total allocation ({total_apply}) exceeds remaining advance balance ({remaining})."
            )

        adv_liab_acc = cls._ensure_control_account(
            db,
            business_id,
            cls.ACCOUNT_CUSTOMER_ADVANCE,
            "Customer Advances / Deposits",
            AccountType.LIABILITY.value,
            AccountSubtype.OTHER_LIABILITIES.value,
            NormalBalance.CREDIT.value,
            "2000",
            adv.currency,
        )
        ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)
        if not ar_acc:
            raise AdvancesPrepaymentsError("Accounts Receivable account (1100) missing.")

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=allocation_date,
            accounting_date=allocation_date,
            description=f"Apply Customer Advance {adv.advance_number}",
            lines=[
                {
                    "account_id": adv_liab_acc.id,
                    "debit_amount": total_apply,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Settle advance {adv.advance_number}",
                },
                {
                    "account_id": ar_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": total_apply,
                    "description": f"AR settlement from advance {adv.advance_number}",
                },
            ],
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"cust_advance_apply_{adv.id}_{uuid4().hex[:8]}",
            currency=adv.currency,
            created_by=applied_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=applied_by,
            rationale=notes or f"Applied customer advance {adv.advance_number}",
            actor_role=actor_role,
            is_system_origin=True,
        )

        applied_details = []
        for item in allocations:
            inv = db.get(Invoice, item["invoice_id"])
            amt = Decimal(str(item["amount"])).quantize(Decimal("0.0001"))
            inv.amount_paid = (inv.amount_paid + amt).quantize(Decimal("0.0001"))
            inv.balance_due = max(Decimal("0.0000"), inv.balance_due - amt)
            inv.status = (
                InvoiceStatus.PAID.value
                if inv.balance_due == Decimal("0.0000")
                else InvoiceStatus.PARTIALLY_PAID.value
            )
            db.add(
                CustomerAdvanceAllocation(
                    business_id=business_id,
                    customer_advance_id=adv.id,
                    invoice_id=inv.id,
                    allocated_amount=amt,
                    allocation_date=allocation_date,
                    journal_entry_id=posted.id,
                    allocated_by=applied_by,
                    notes=notes,
                )
            )
            applied_details.append({"invoice_id": inv.id, "invoice_number": inv.invoice_number, "amount": str(amt)})

        adv.applied_amount = (adv.applied_amount + total_apply).quantize(Decimal("0.0001"))
        rem_after = (adv.amount - adv.applied_amount - adv.refunded_amount).quantize(Decimal("0.0001"))
        adv.status = (
            AdvancePrepaymentStatus.APPLIED.value
            if rem_after == Decimal("0.0000")
            else AdvancePrepaymentStatus.PARTIALLY_APPLIED.value
        )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=applied_by,
            actor_role=actor_role,
            event_category="CUSTOMER_ADVANCE_APPLY",
            target_entity="CustomerAdvance",
            target_id=adv.id,
            change_summary={"allocations": applied_details, "journal_entry_id": posted.id},
            rationale=notes or f"Applied customer advance {adv.advance_number}",
        )
        db.flush()
        return adv

    @classmethod
    def refund_customer_advance(
        cls,
        db: Session,
        business_id: str,
        advance_id: str,
        *,
        refund_amount: Decimal,
        refund_date: date,
        reason: str,
        refunded_by: str,
        actor_role: str,
    ) -> CustomerAdvance:
        """Refund unapplied customer advance: Dr 2150 Customer Advances / Cr Bank."""
        adv = db.get(CustomerAdvance, advance_id)
        if not adv or adv.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Customer advance '{advance_id}' not found.")
        if adv.status not in (
            AdvancePrepaymentStatus.POSTED.value,
            AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
        ):
            raise AdvancesPrepaymentsError(f"Customer advance in '{adv.status}' status cannot be refunded.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=refunded_by,
            actor_role=actor_role,
            record_created_by=adv.approved_by or adv.created_by,
            record_description=f"Refund Customer Advance {adv.advance_number}",
            target_entity="CustomerAdvance",
            target_id=adv.id,
        )

        amt = Decimal(str(refund_amount)).quantize(Decimal("0.0001"))
        remaining = (adv.amount - adv.applied_amount - adv.refunded_amount).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000") or amt > remaining:
            raise AdvancesPrepaymentsError(
                f"Refund amount ({amt}) must be > 0 and <= unapplied balance ({remaining})."
            )

        bank_acc = cls._resolve_bank_gl_account(db, business_id, adv.bank_account_id, adv.currency)
        adv_liab_acc = cls._ensure_control_account(
            db,
            business_id,
            cls.ACCOUNT_CUSTOMER_ADVANCE,
            "Customer Advances / Deposits",
            AccountType.LIABILITY.value,
            AccountSubtype.OTHER_LIABILITIES.value,
            NormalBalance.CREDIT.value,
            "2000",
            adv.currency,
        )
        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=refund_date,
            accounting_date=refund_date,
            description=f"Refund Customer Advance {adv.advance_number}",
            lines=[
                {
                    "account_id": adv_liab_acc.id,
                    "debit_amount": amt,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Refund advance liability {adv.advance_number}",
                },
                {
                    "account_id": bank_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": amt,
                    "description": f"Cash/bank refund {adv.advance_number}",
                },
            ],
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"cust_advance_refund_{adv.id}_{uuid4().hex[:8]}",
            currency=adv.currency,
            created_by=refunded_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=refunded_by,
            rationale=reason,
            actor_role=actor_role,
            is_system_origin=True,
        )

        adv.refunded_amount = (adv.refunded_amount + amt).quantize(Decimal("0.0001"))
        adv.refund_journal_entry_id = posted.id
        rem_after = (adv.amount - adv.applied_amount - adv.refunded_amount).quantize(Decimal("0.0001"))
        if rem_after == Decimal("0.0000"):
            adv.status = (
                AdvancePrepaymentStatus.REFUNDED.value
                if adv.applied_amount == Decimal("0.0000")
                else AdvancePrepaymentStatus.APPLIED.value
            )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=refunded_by,
            actor_role=actor_role,
            event_category="CUSTOMER_ADVANCE_REFUND",
            target_entity="CustomerAdvance",
            target_id=adv.id,
            change_summary={"refund_amount": str(amt), "journal_entry_id": posted.id, "reason": reason},
            rationale=reason,
        )
        db.flush()
        return adv

    @classmethod
    def cancel_draft_customer_advance(
        cls,
        db: Session,
        business_id: str,
        advance_id: str,
        *,
        reason: str,
        cancelled_by: str,
        actor_role: str,
    ) -> CustomerAdvance:
        adv = db.get(CustomerAdvance, advance_id)
        if not adv or adv.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Customer advance '{advance_id}' not found.")
        if adv.status != AdvancePrepaymentStatus.DRAFT.value:
            raise AdvancesPrepaymentsError(f"Only DRAFT advances can be cancelled; status is '{adv.status}'.")
        adv.status = AdvancePrepaymentStatus.VOIDED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=cancelled_by,
            actor_role=actor_role,
            event_category="CUSTOMER_ADVANCE_CANCEL",
            target_entity="CustomerAdvance",
            target_id=adv.id,
            change_summary={"advance_number": adv.advance_number, "reason": reason},
            rationale=reason,
        )
        db.flush()
        return adv

    # ------------------------------------------------------------------
    # VENDOR PREPAYMENTS (Asset 1310)
    # ------------------------------------------------------------------

    @classmethod
    def create_vendor_prepayment(
        cls,
        db: Session,
        business_id: str,
        *,
        supplier_id: str,
        payment_date: date,
        amount: Decimal,
        payment_method: str = "BANK_TRANSFER",
        bank_account_id: str | None = None,
        currency: str = "AED",
        reference: str | None = None,
        notes: str | None = None,
        prepayment_number: str | None = None,
        created_by: str,
        actor_role: str,
    ) -> VendorPrepayment:
        supplier = db.get(Supplier, supplier_id)
        if not supplier or supplier.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Supplier '{supplier_id}' not found in this business.")
        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise AdvancesPrepaymentsError("Vendor prepayment amount must be greater than zero.")
        resolved_bank_gl_id: str | None = None
        if bank_account_id:
            resolved_bank_gl_id = cls._resolve_bank_gl_account(
                db, business_id, bank_account_id, currency
            ).id

        num = prepayment_number or cls._next_number(
            db, VendorPrepayment, VendorPrepayment.prepayment_number, business_id, "VPP", payment_date.year
        )
        pp = VendorPrepayment(
            business_id=business_id,
            supplier_id=supplier_id,
            prepayment_number=num,
            payment_date=payment_date,
            payment_method=payment_method,
            bank_account_id=resolved_bank_gl_id,
            currency=currency.upper(),
            amount=amt,
            status=AdvancePrepaymentStatus.DRAFT.value,
            reference=reference,
            notes=notes,
            created_by=created_by,
        )
        db.add(pp)
        db.flush()

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            event_category="VENDOR_PREPAYMENT_CREATE",
            target_entity="VendorPrepayment",
            target_id=pp.id,
            change_summary={
                "prepayment_number": pp.prepayment_number,
                "supplier_id": supplier_id,
                "amount": str(amt),
                "currency": pp.currency,
            },
            rationale=notes or "Created DRAFT vendor prepayment",
        )
        db.flush()
        return pp

    @classmethod
    def list_vendor_prepayments(
        cls,
        db: Session,
        business_id: str,
        *,
        search: str | None = None,
        status: str | None = None,
        supplier_id: str | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[VendorPrepayment], int]:
        query = select(VendorPrepayment).where(VendorPrepayment.business_id == business_id)
        if status:
            query = query.where(VendorPrepayment.status == status)
        if supplier_id is not None:
            query = query.where(VendorPrepayment.supplier_id == supplier_id)
        if search:
            term = f"%{search.strip()}%"
            query = query.where(
                VendorPrepayment.prepayment_number.ilike(term)
                | VendorPrepayment.reference.ilike(term)
            )
        total = db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
        rows = db.execute(
            query.order_by(VendorPrepayment.payment_date.desc(), VendorPrepayment.created_at.desc())
            .offset(skip)
            .limit(limit)
        ).scalars().all()
        return list(rows), int(total)

    @classmethod
    def get_vendor_prepayment_detail(
        cls, db: Session, business_id: str, prepayment_id: str
    ) -> dict[str, Any]:
        pp = db.get(VendorPrepayment, prepayment_id)
        if not pp or pp.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Vendor prepayment '{prepayment_id}' not found.")
        audits = db.execute(
            select(FinancialAuditEvent)
            .where(
                FinancialAuditEvent.business_id == business_id,
                FinancialAuditEvent.target_entity == "VendorPrepayment",
                FinancialAuditEvent.target_id == pp.id,
            )
            .order_by(FinancialAuditEvent.created_at.asc())
        ).scalars().all()
        return {"prepayment": pp, "allocations": list(pp.allocations), "audit_events": list(audits)}

    @classmethod
    def approve_vendor_prepayment(
        cls,
        db: Session,
        business_id: str,
        prepayment_id: str,
        *,
        approved_by: str,
        actor_role: str,
    ) -> VendorPrepayment:
        """Approve & post vendor prepayment: Dr 1310 Vendor Prepayments (Asset) / Cr Bank."""
        pp = db.get(VendorPrepayment, prepayment_id)
        if not pp or pp.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Vendor prepayment '{prepayment_id}' not found.")
        if pp.status != AdvancePrepaymentStatus.DRAFT.value:
            raise AdvancesPrepaymentsError(f"Vendor prepayment in '{pp.status}' status cannot be approved.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            record_created_by=pp.created_by,
            record_description=f"Approve Vendor Prepayment {pp.prepayment_number}",
            target_entity="VendorPrepayment",
            target_id=pp.id,
        )

        bank_acc = cls._resolve_bank_gl_account(db, business_id, pp.bank_account_id, pp.currency)
        prepay_asset_acc = cls._ensure_control_account(
            db,
            business_id,
            cls.ACCOUNT_VENDOR_PREPAYMENT,
            "Vendor Prepayments / Advances",
            AccountType.ASSET.value,
            AccountSubtype.PREPAID_EXPENSES.value,
            NormalBalance.DEBIT.value,
            "1000",
            pp.currency,
        )

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=pp.payment_date,
            accounting_date=pp.payment_date,
            description=f"Vendor Prepayment {pp.prepayment_number}",
            lines=[
                {
                    "account_id": prepay_asset_acc.id,
                    "debit_amount": pp.amount,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Vendor prepayment asset {pp.prepayment_number}",
                },
                {
                    "account_id": bank_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": pp.amount,
                    "description": f"Bank disbursement {pp.prepayment_number}",
                },
            ],
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"vendor_prepay_{pp.id}",
            currency=pp.currency,
            created_by=approved_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=approved_by,
            rationale=f"Approved vendor prepayment {pp.prepayment_number}",
            actor_role=actor_role,
            is_system_origin=True,
        )

        pp.status = AdvancePrepaymentStatus.POSTED.value
        pp.journal_entry_id = posted.id
        pp.approved_by = approved_by
        pp.approved_at = datetime.now(UTC)

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            event_category="VENDOR_PREPAYMENT_APPROVE",
            target_entity="VendorPrepayment",
            target_id=pp.id,
            change_summary={"prepayment_number": pp.prepayment_number, "journal_entry_id": posted.id},
            rationale=f"Approved & posted vendor prepayment {pp.prepayment_number}",
        )
        db.flush()
        return pp

    @classmethod
    def apply_vendor_prepayment(
        cls,
        db: Session,
        business_id: str,
        prepayment_id: str,
        *,
        allocations: list[dict[str, Any]],
        allocation_date: date,
        applied_by: str,
        actor_role: str,
        notes: str | None = None,
    ) -> VendorPrepayment:
        """Apply vendor prepayment to 1+ vendor bills: Dr 2010 AP / Cr 1310 Vendor Prepayments."""
        pp = db.get(VendorPrepayment, prepayment_id)
        if not pp or pp.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Vendor prepayment '{prepayment_id}' not found.")
        if pp.status not in (
            AdvancePrepaymentStatus.POSTED.value,
            AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
        ):
            raise AdvancesPrepaymentsError(f"Vendor prepayment in '{pp.status}' status cannot be applied.")
        if not allocations:
            raise AdvancesPrepaymentsError("At least one vendor bill allocation must be provided.")

        remaining = (pp.amount - pp.applied_amount - pp.refunded_amount).quantize(Decimal("0.0001"))
        if remaining <= Decimal("0.0000"):
            raise AdvancesPrepaymentsError("Vendor prepayment has no unapplied balance.")

        total_apply = Decimal("0.0000")
        seen: set[str] = set()
        for item in allocations:
            bill_id = item["bill_id"]
            if bill_id in seen:
                raise AdvancesPrepaymentsError(f"Duplicate vendor bill '{bill_id}' in allocations.")
            seen.add(bill_id)
            amt = Decimal(str(item["amount"])).quantize(Decimal("0.0001"))
            if amt <= Decimal("0.0000"):
                raise AdvancesPrepaymentsError("Allocation amount must be positive.")
            bill = db.get(VendorBill, bill_id)
            if not bill or bill.business_id != business_id:
                raise AdvancesPrepaymentsNotFoundError(f"Vendor bill '{bill_id}' not found.")
            if bill.supplier_id != pp.supplier_id:
                raise AdvancesPrepaymentsError(f"Vendor bill '{bill.bill_number}' belongs to a different supplier.")
            if bill.currency.upper() != pp.currency.upper():
                raise AdvancesPrepaymentsError("Currency mismatch between vendor prepayment and bill.")
            if bill.status not in (
                BillStatus.APPROVED.value,
                BillStatus.PARTIALLY_PAID.value,
            ):
                raise AdvancesPrepaymentsError(f"Vendor bill '{bill.bill_number}' in '{bill.status}' status cannot be settled.")
            if amt > bill.balance_due:
                raise AdvancesPrepaymentsError(
                    f"Allocation ({amt}) exceeds bill '{bill.bill_number}' balance due ({bill.balance_due})."
                )
            total_apply += amt

        if total_apply > remaining:
            raise AdvancesPrepaymentsError(
                f"Total allocation ({total_apply}) exceeds remaining prepayment balance ({remaining})."
            )

        prepay_asset_acc = cls._ensure_control_account(
            db,
            business_id,
            cls.ACCOUNT_VENDOR_PREPAYMENT,
            "Vendor Prepayments / Advances",
            AccountType.ASSET.value,
            AccountSubtype.PREPAID_EXPENSES.value,
            NormalBalance.DEBIT.value,
            "1000",
            pp.currency,
        )
        ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)
        if not ap_acc:
            raise AdvancesPrepaymentsError("Accounts Payable account (2010) missing.")

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=allocation_date,
            accounting_date=allocation_date,
            description=f"Apply Vendor Prepayment {pp.prepayment_number}",
            lines=[
                {
                    "account_id": ap_acc.id,
                    "debit_amount": total_apply,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"AP settlement from prepayment {pp.prepayment_number}",
                },
                {
                    "account_id": prepay_asset_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": total_apply,
                    "description": f"Release prepayment {pp.prepayment_number}",
                },
            ],
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"vendor_prepay_apply_{pp.id}_{uuid4().hex[:8]}",
            currency=pp.currency,
            created_by=applied_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=applied_by,
            rationale=notes or f"Applied vendor prepayment {pp.prepayment_number}",
            actor_role=actor_role,
            is_system_origin=True,
        )

        applied_details = []
        for item in allocations:
            bill = db.get(VendorBill, item["bill_id"])
            amt = Decimal(str(item["amount"])).quantize(Decimal("0.0001"))
            bill.amount_paid = (bill.amount_paid + amt).quantize(Decimal("0.0001"))
            bill.balance_due = max(Decimal("0.0000"), bill.balance_due - amt)
            bill.status = (
                BillStatus.PAID.value
                if bill.balance_due == Decimal("0.0000")
                else BillStatus.PARTIALLY_PAID.value
            )
            db.add(
                VendorPrepaymentAllocation(
                    business_id=business_id,
                    vendor_prepayment_id=pp.id,
                    bill_id=bill.id,
                    allocated_amount=amt,
                    allocation_date=allocation_date,
                    journal_entry_id=posted.id,
                    allocated_by=applied_by,
                    notes=notes,
                )
            )
            applied_details.append({"bill_id": bill.id, "bill_number": bill.bill_number, "amount": str(amt)})

        pp.applied_amount = (pp.applied_amount + total_apply).quantize(Decimal("0.0001"))
        rem_after = (pp.amount - pp.applied_amount - pp.refunded_amount).quantize(Decimal("0.0001"))
        pp.status = (
            AdvancePrepaymentStatus.APPLIED.value
            if rem_after == Decimal("0.0000")
            else AdvancePrepaymentStatus.PARTIALLY_APPLIED.value
        )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=applied_by,
            actor_role=actor_role,
            event_category="VENDOR_PREPAYMENT_APPLY",
            target_entity="VendorPrepayment",
            target_id=pp.id,
            change_summary={"allocations": applied_details, "journal_entry_id": posted.id},
            rationale=notes or f"Applied vendor prepayment {pp.prepayment_number}",
        )
        db.flush()
        return pp

    @classmethod
    def refund_vendor_prepayment(
        cls,
        db: Session,
        business_id: str,
        prepayment_id: str,
        *,
        refund_amount: Decimal,
        refund_date: date,
        reason: str,
        refunded_by: str,
        actor_role: str,
    ) -> VendorPrepayment:
        """Refund unapplied vendor prepayment: Dr Bank / Cr 1310 Vendor Prepayments."""
        pp = db.get(VendorPrepayment, prepayment_id)
        if not pp or pp.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Vendor prepayment '{prepayment_id}' not found.")
        if pp.status not in (
            AdvancePrepaymentStatus.POSTED.value,
            AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
        ):
            raise AdvancesPrepaymentsError(f"Vendor prepayment in '{pp.status}' status cannot be refunded.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=refunded_by,
            actor_role=actor_role,
            record_created_by=pp.approved_by or pp.created_by,
            record_description=f"Refund Vendor Prepayment {pp.prepayment_number}",
            target_entity="VendorPrepayment",
            target_id=pp.id,
        )

        amt = Decimal(str(refund_amount)).quantize(Decimal("0.0001"))
        remaining = (pp.amount - pp.applied_amount - pp.refunded_amount).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000") or amt > remaining:
            raise AdvancesPrepaymentsError(
                f"Refund amount ({amt}) must be > 0 and <= unapplied balance ({remaining})."
            )

        bank_acc = cls._resolve_bank_gl_account(db, business_id, pp.bank_account_id, pp.currency)
        prepay_asset_acc = cls._ensure_control_account(
            db,
            business_id,
            cls.ACCOUNT_VENDOR_PREPAYMENT,
            "Vendor Prepayments / Advances",
            AccountType.ASSET.value,
            AccountSubtype.PREPAID_EXPENSES.value,
            NormalBalance.DEBIT.value,
            "1000",
            pp.currency,
        )
        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=refund_date,
            accounting_date=refund_date,
            description=f"Refund Vendor Prepayment {pp.prepayment_number}",
            lines=[
                {
                    "account_id": bank_acc.id,
                    "debit_amount": amt,
                    "credit_amount": Decimal("0.0000"),
                    "description": f"Supplier refund received {pp.prepayment_number}",
                },
                {
                    "account_id": prepay_asset_acc.id,
                    "debit_amount": Decimal("0.0000"),
                    "credit_amount": amt,
                    "description": f"Reverse prepayment asset {pp.prepayment_number}",
                },
            ],
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"vendor_prepay_refund_{pp.id}_{uuid4().hex[:8]}",
            currency=pp.currency,
            created_by=refunded_by,
        )
        posted = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=refunded_by,
            rationale=reason,
            actor_role=actor_role,
            is_system_origin=True,
        )

        pp.refunded_amount = (pp.refunded_amount + amt).quantize(Decimal("0.0001"))
        pp.refund_journal_entry_id = posted.id
        rem_after = (pp.amount - pp.applied_amount - pp.refunded_amount).quantize(Decimal("0.0001"))
        if rem_after == Decimal("0.0000"):
            pp.status = (
                AdvancePrepaymentStatus.REFUNDED.value
                if pp.applied_amount == Decimal("0.0000")
                else AdvancePrepaymentStatus.APPLIED.value
            )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=refunded_by,
            actor_role=actor_role,
            event_category="VENDOR_PREPAYMENT_REFUND",
            target_entity="VendorPrepayment",
            target_id=pp.id,
            change_summary={"refund_amount": str(amt), "journal_entry_id": posted.id, "reason": reason},
            rationale=reason,
        )
        db.flush()
        return pp

    @classmethod
    def cancel_draft_vendor_prepayment(
        cls,
        db: Session,
        business_id: str,
        prepayment_id: str,
        *,
        reason: str,
        cancelled_by: str,
        actor_role: str,
    ) -> VendorPrepayment:
        pp = db.get(VendorPrepayment, prepayment_id)
        if not pp or pp.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Vendor prepayment '{prepayment_id}' not found.")
        if pp.status != AdvancePrepaymentStatus.DRAFT.value:
            raise AdvancesPrepaymentsError(f"Only DRAFT prepayments can be cancelled; status is '{pp.status}'.")
        pp.status = AdvancePrepaymentStatus.VOIDED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=cancelled_by,
            actor_role=actor_role,
            event_category="VENDOR_PREPAYMENT_CANCEL",
            target_entity="VendorPrepayment",
            target_id=pp.id,
            change_summary={"prepayment_number": pp.prepayment_number, "reason": reason},
            rationale=reason,
        )
        db.flush()
        return pp

    # ------------------------------------------------------------------
    # SUPPLIER STATEMENT INTEGRATION
    # ------------------------------------------------------------------

    @classmethod
    def get_supplier_statement(
        cls,
        db: Session,
        business_id: str,
        supplier_id: str,
        as_of_date: date | None = None,
    ) -> dict[str, Any]:
        ref_date = as_of_date or datetime.now(UTC).date()
        supplier = db.get(Supplier, supplier_id)
        if not supplier or supplier.business_id != business_id:
            raise AdvancesPrepaymentsNotFoundError(f"Supplier '{supplier_id}' not found in this business.")

        bills = db.execute(
            select(VendorBill).where(
                and_(
                    VendorBill.business_id == business_id,
                    VendorBill.supplier_id == supplier_id,
                    VendorBill.bill_date <= ref_date,
                    VendorBill.status.notin_([BillStatus.DRAFT.value, BillStatus.VOIDED.value]),
                )
            ).order_by(VendorBill.bill_date)
        ).scalars().all()

        payments = db.execute(
            select(BillPayment)
            .join(VendorBill, VendorBill.id == BillPayment.bill_id)
            .where(
                and_(
                    BillPayment.business_id == business_id,
                    VendorBill.supplier_id == supplier_id,
                    BillPayment.payment_date <= ref_date,
                )
            )
            .order_by(BillPayment.payment_date)
        ).scalars().all()

        credit_notes = db.execute(
            select(SupplierCreditNote).where(
                and_(
                    SupplierCreditNote.business_id == business_id,
                    SupplierCreditNote.supplier_id == supplier_id,
                    SupplierCreditNote.credit_note_date <= ref_date,
                )
            ).order_by(SupplierCreditNote.credit_note_date)
        ).scalars().all()

        prepayments = db.execute(
            select(VendorPrepayment).where(
                and_(
                    VendorPrepayment.business_id == business_id,
                    VendorPrepayment.supplier_id == supplier_id,
                    VendorPrepayment.payment_date <= ref_date,
                    VendorPrepayment.status.in_([
                        AdvancePrepaymentStatus.POSTED.value,
                        AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
                        AdvancePrepaymentStatus.APPLIED.value,
                    ]),
                )
            ).order_by(VendorPrepayment.payment_date)
        ).scalars().all()

        total_billed = sum((b.total_amount for b in bills), Decimal("0.0000"))
        total_paid = sum((b.amount_paid for b in bills), Decimal("0.0000"))
        total_outstanding = sum((b.balance_due for b in bills), Decimal("0.0000"))
        unapplied_prepayments = sum(
            (max(Decimal("0.0000"), p.amount - p.applied_amount - p.refunded_amount) for p in prepayments),
            Decimal("0.0000"),
        )
        net_payable = (total_outstanding - unapplied_prepayments).quantize(Decimal("0.0001"))

        return {
            "supplier_id": supplier_id,
            "supplier_name": supplier.supplier_name,
            "supplier_code": supplier.supplier_code,
            "as_of_date": ref_date.isoformat(),
            "currency": bills[0].currency if bills else getattr(supplier, "currency", "AED"),
            "total_billed": str(total_billed),
            "total_paid": str(total_paid),
            "total_outstanding": str(total_outstanding),
            "unapplied_prepayments": str(unapplied_prepayments),
            "net_payable_balance": str(net_payable),
            "bills": [
                {
                    "bill_id": b.id,
                    "bill_number": b.bill_number,
                    "bill_date": b.bill_date.isoformat(),
                    "due_date": b.due_date.isoformat(),
                    "total_amount": str(b.total_amount),
                    "amount_paid": str(b.amount_paid),
                    "balance_due": str(b.balance_due),
                    "status": b.status,
                }
                for b in bills
            ],
            "payments": [
                {
                    "payment_id": p.id,
                    "payment_number": p.payment_number,
                    "payment_date": p.payment_date.isoformat(),
                    "amount": str(p.amount),
                    "status": getattr(p, "status", "POSTED"),
                }
                for p in payments
            ],
            "supplier_credit_notes": [
                {
                    "credit_note_id": cn.id,
                    "credit_note_number": cn.credit_note_number,
                    "credit_note_date": cn.credit_note_date.isoformat(),
                    "total_amount": str(cn.total_amount),
                    "status": cn.status,
                }
                for cn in credit_notes
            ],
            "vendor_prepayments": [
                {
                    "prepayment_id": pp.id,
                    "prepayment_number": pp.prepayment_number,
                    "payment_date": pp.payment_date.isoformat(),
                    "amount": str(pp.amount),
                    "applied_amount": str(pp.applied_amount),
                    "refunded_amount": str(pp.refunded_amount),
                    "unapplied_balance": str(
                        max(Decimal("0.0000"), pp.amount - pp.applied_amount - pp.refunded_amount)
                    ),
                    "status": pp.status,
                }
                for pp in prepayments
            ],
        }
