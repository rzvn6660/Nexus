"""Accounts Payable (AP) and Supplier Service for NEXUS Finance Brain (Phase 4B).

Manages trade creditors, vendor bills, duplicate invoice detection, bill disbursements,
supplier credit notes, AP aging analysis, and general ledger journal posting.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.finance.journal import JournalSourceType
from app.models.finance.payables import (
    BillPayment,
    BillStatus,
    Supplier,
    SupplierCreditNote,
    VendorBill,
    VendorBillLine,
)
from app.models.finance.tax_and_fx import TaxPolicy
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)


class PayablesError(Exception):
    """Base exception for accounts payable operations."""


class DuplicateBillError(PayablesError):
    """Raised when a duplicate vendor invoice reference is detected."""


class PayablesService:
    """
    Core service for managing supplier obligations, vendor bills, disbursements, and AP ledger integrity.
    """

    ACCOUNT_AP = "2010"           # Trade Accounts Payable (Creditors)
    ACCOUNT_TAX_INPUT = "2220"    # Sales Tax / VAT Input Recoverable
    ACCOUNT_BANK = "1020"         # Operating Bank Account
    ACCOUNT_CASH = "1010"         # Cash and Gateway Clearing
    DEFAULT_EXPENSE_ACC = "6060"  # General Supplies and Administration

    @classmethod
    def generate_next_supplier_code(cls, db: Session, business_id: str) -> str:
        """Generate monotonic supplier code e.g. SUP-00001."""
        prefix = "SUP-"
        count = db.execute(
            select(func.count(Supplier.id)).where(
                Supplier.business_id == business_id
            )
        ).scalar() or 0
        return f"{prefix}{count + 1:05d}"

    @classmethod
    def generate_next_payment_number(cls, db: Session, business_id: str, year: int) -> str:
        """Generate monotonic payment voucher number e.g. PAY-2026-00001."""
        prefix = f"PAY-{year:04d}-"
        count = db.execute(
            select(func.count(BillPayment.id)).where(
                and_(
                    BillPayment.business_id == business_id,
                    BillPayment.payment_number.like(f"{prefix}%"),
                )
            )
        ).scalar() or 0
        return f"{prefix}{count + 1:05d}"

    @classmethod
    def create_supplier(
        cls,
        db: Session,
        business_id: str,
        supplier_name: str,
        supplier_code: str | None = None,
        tax_id: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        payment_terms: str = "NET_30",
    ) -> Supplier:
        """Register a new trade creditor / vendor."""
        if not supplier_name or not supplier_name.strip():
            raise PayablesError("Supplier name is required.")

        if not supplier_code:
            supplier_code = cls.generate_next_supplier_code(db, business_id)

        existing = db.execute(
            select(Supplier).where(
                and_(
                    Supplier.business_id == business_id,
                    Supplier.supplier_code == supplier_code.strip(),
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise PayablesError(f"Supplier with code '{supplier_code}' already exists.")

        supplier = Supplier(
            business_id=business_id,
            supplier_code=supplier_code.strip(),
            supplier_name=supplier_name.strip(),
            tax_id=tax_id.strip() if tax_id else None,
            email=email.strip() if email else None,
            phone=phone.strip() if phone else None,
            payment_terms=payment_terms,
            is_active=True,
        )
        db.add(supplier)
        db.flush()
        return supplier

    @classmethod
    def validate_tax_policy_reference(
        cls,
        db: Session,
        business_id: str,
        tax_policy_reference: str | None,
    ) -> str | None:
        """Validate tax policy evidence against tenant TaxPolicy records when configured."""
        if tax_policy_reference is None:
            return None
        ref = tax_policy_reference.strip()
        if not ref:
            return None
        tenant_policy = db.execute(
            select(TaxPolicy).where(
                and_(
                    TaxPolicy.business_id == business_id,
                    TaxPolicy.policy_code == ref,
                )
            ).order_by(TaxPolicy.version.desc())
        ).scalars().first()
        if tenant_policy is not None:
            if not tenant_policy.is_active:
                raise PayablesError(f"Tax policy '{ref}' is inactive for this business.")
            return ref
        # Reject policy codes owned by a different tenant
        foreign_policy = db.execute(
            select(TaxPolicy.id).where(
                and_(
                    TaxPolicy.business_id != business_id,
                    TaxPolicy.policy_code == ref,
                )
            ).limit(1)
        ).scalar_one_or_none()
        if foreign_policy is not None:
            raise PayablesError(f"Tax policy '{ref}' does not belong to this business.")
        # If the tenant has configured TaxPolicy records, require an active match
        has_tenant_policies = db.execute(
            select(TaxPolicy.id).where(TaxPolicy.business_id == business_id).limit(1)
        ).scalar_one_or_none()
        if has_tenant_policies is not None:
            raise PayablesError(f"Invalid or unknown tax policy reference '{ref}' for this business.")
        return ref

    @classmethod
    def update_draft_vendor_bill(
        cls,
        db: Session,
        business_id: str,
        bill_id: str,
        *,
        due_date: date | None = None,
        tax_jurisdiction: str | None = None,
        tax_policy_reference: str | None = None,
        is_tax_recoverable: bool | None = None,
        document_reference: str | None = None,
        updated_by: str,
        actor_role: str = "operator",
    ) -> VendorBill:
        """Explicitly update allowed metadata/tax evidence on a DRAFT vendor bill before approval."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=updated_by,
            actor_role=actor_role,
            default_system_actor="system_payables_service",
            error_cls=PayablesError,
        )
        bill = db.get(VendorBill, bill_id)
        if not bill or bill.business_id != business_id:
            raise PayablesError(f"Vendor bill '{bill_id}' not found.")
        if bill.status != BillStatus.DRAFT.value:
            raise PayablesError(
                f"Only DRAFT vendor bills can be updated; bill is in '{bill.status}' status."
            )

        changes: dict[str, Any] = {}
        if due_date is not None:
            if due_date < bill.bill_date:
                raise PayablesError("Due date cannot be earlier than bill date.")
            bill.due_date = due_date
            changes["due_date"] = due_date.isoformat()
        if tax_jurisdiction is not None:
            bill.tax_jurisdiction = tax_jurisdiction
            changes["tax_jurisdiction"] = tax_jurisdiction
        if tax_policy_reference is not None:
            validated_ref = cls.validate_tax_policy_reference(db, business_id, tax_policy_reference)
            bill.tax_policy_reference = validated_ref
            changes["tax_policy_reference"] = validated_ref
        if is_tax_recoverable is not None:
            bill.is_tax_recoverable = is_tax_recoverable
            changes["is_tax_recoverable"] = is_tax_recoverable
        if document_reference is not None:
            bill.document_reference = document_reference
            changes["document_reference"] = document_reference

        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="VENDOR_BILL_UPDATED",
            target_entity="VendorBill",
            target_id=bill.id,
            change_summary={"bill_number": bill.bill_number, "changes": changes},
            rationale="Updated draft vendor bill prior to approval",
        )
        return bill

    @classmethod
    def create_vendor_bill(
        cls,
        db: Session,
        business_id: str,
        supplier_id: str,
        bill_number: str,
        bill_date: date,
        due_date: date,
        lines_data: list[dict[str, Any]],
        payment_terms: str = "NET_30",
        currency: str = "AED",
        expense_category: str = "General Supplies and Administration",
        tax_jurisdiction: str = "AE",
        tax_policy_reference: str | None = None,
        is_tax_recoverable: bool = True,
        document_reference: str | None = None,
        created_by: str | None = None,
    ) -> VendorBill:
        """Create a new vendor bill in DRAFT status with duplicate detection."""
        supplier = db.get(Supplier, supplier_id)
        if not supplier or supplier.business_id != business_id:
            raise PayablesError(f"Supplier '{supplier_id}' not found.")
        if not bill_number or not bill_number.strip():
            raise PayablesError("bill_number is required.")
        if due_date < bill_date:
            raise PayablesError("Due date cannot precede bill date.")
        if not lines_data:
            raise PayablesError("Vendor bill must have at least one line item.")

        # Explicit duplicate invoice check
        existing = db.execute(
            select(VendorBill).where(
                and_(
                    VendorBill.business_id == business_id,
                    VendorBill.supplier_id == supplier_id,
                    VendorBill.bill_number == bill_number.strip(),
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise DuplicateBillError(
                f"Duplicate vendor bill detected: Supplier '{supplier.supplier_name}' "
                f"already has a bill with reference '{bill_number}' (Bill ID: {existing.id})."
            )

        bill = VendorBill(
            business_id=business_id,
            supplier_id=supplier_id,
            bill_number=bill_number.strip(),
            bill_date=bill_date,
            due_date=due_date,
            payment_terms=payment_terms,
            status=BillStatus.DRAFT.value,
            currency=currency,
            expense_category=expense_category,
            tax_jurisdiction=tax_jurisdiction,
            tax_policy_reference=tax_policy_reference,
            is_tax_recoverable=is_tax_recoverable,
            document_reference=document_reference,
            created_by=created_by,
        )
        db.add(bill)
        db.flush()

        # Default expense account
        exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.DEFAULT_EXPENSE_ACC)
        if not exp_acc:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
            exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.DEFAULT_EXPENSE_ACC)

        line_objs = []
        for idx, l in enumerate(lines_data, start=1):
            qty = Decimal(str(l.get("quantity", 1))).quantize(Decimal("0.0001"))
            price = Decimal(str(l.get("unit_price", 0))).quantize(Decimal("0.0001"))
            if "tax_rate" not in l or l["tax_rate"] is None:
                raise PayablesError(
                    f"Line {idx}: tax_rate is mandatory and cannot be omitted or assumed. "
                    f"Provide an explicit tax_rate (e.g. Decimal('0.05') or Decimal('0.00')). Silently assuming tax rates is prohibited."
                )
            tax_rate = Decimal(str(l["tax_rate"])).quantize(Decimal("0.0001"))
            acc_id = l.get("account_id") or exp_acc.id

            line = VendorBillLine(
                bill_id=bill.id,
                line_number=idx,
                description=l.get("description", "Vendor Item/Service"),
                quantity=qty,
                unit_price=price,
                tax_rate=tax_rate,
                account_id=acc_id,
            )
            line.calculate_amounts()
            db.add(line)
            line_objs.append(line)

        bill.lines = line_objs
        bill.recompute_totals()
        db.flush()
        return bill

    @classmethod
    def approve_bill(
        cls,
        db: Session,
        business_id: str,
        bill_id: str,
        posted_by: str | None = None,
        actor_role: str | None = None,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> VendorBill:
        """
        Approve vendor bill and post recognition voucher to General Ledger:
        Dr Expense / Asset Accounts for line subtotals
        Dr Sales Tax / VAT Input Recoverable (2220) for tax_amount
        Cr Trade Accounts Payable (2010) for total_amount
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_payables_service",
            error_cls=PayablesError,
        )
        bill = db.get(VendorBill, bill_id)
        if not bill or bill.business_id != business_id:
            raise PayablesError(f"Vendor bill '{bill_id}' not found.")
        if bill.status != BillStatus.DRAFT.value:
            raise PayablesError(f"Vendor bill in status '{bill.status}' cannot be approved.")

        is_self_approved = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=bill.created_by,
            record_description=f"VendorBill {bill.bill_number}",
            target_entity="VendorBill",
            target_id=bill.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        # Tax Evidence & Policy Validation for Recoverable Input Tax
        if bill.tax_amount > Decimal("0.0000") and bill.is_tax_recoverable:
            if not bill.tax_policy_reference or not bill.tax_policy_reference.strip():
                raise PayablesError(
                    f"Missing tax evidence: Bill '{bill.bill_number}' claims recoverable input tax ({bill.tax_amount}) "
                    f"but lacks supporting tax policy reference evidence (e.g. 'UAE-VAT-STD-5PCT')."
                )

        ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)
        tax_input_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)

        if not (ap_acc and tax_input_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=bill.currency)
            ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)
            tax_input_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)

        gl_lines = []
        # Dr Expense / Asset lines (group by account_id)
        acc_subtotals: dict[str, Decimal] = {}
        for l in bill.lines:
            acc_subtotals[l.account_id] = acc_subtotals.get(l.account_id, Decimal("0.0000")) + l.subtotal
        for acc_id, amt in acc_subtotals.items():
            gl_lines.append({
                "account_id": acc_id,
                "debit_amount": amt,
                "credit_amount": Decimal("0.0000"),
                "description": f"Expense/Purchase for {bill.bill_number}",
            })

        # Dr VAT Input Recoverable (if recoverable and > 0)
        if bill.tax_amount > Decimal("0.0000") and bill.is_tax_recoverable:
            gl_lines.append({
                "account_id": tax_input_acc.id,
                "debit_amount": bill.tax_amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"VAT Input Recoverable for {bill.bill_number}",
            })
        elif bill.tax_amount > Decimal("0.0000") and not bill.is_tax_recoverable:
            # If not recoverable, add tax to default expense
            default_acc = bill.lines[0].account_id
            gl_lines.append({
                "account_id": default_acc,
                "debit_amount": bill.tax_amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"Non-Recoverable Tax for {bill.bill_number}",
            })

        # Cr Accounts Payable
        gl_lines.append({
            "account_id": ap_acc.id,
            "debit_amount": Decimal("0.0000"),
            "credit_amount": bill.total_amount,
            "description": f"Trade Payable for {bill.bill_number} ({bill.supplier.supplier_name})",
        })

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=bill.bill_date,
            accounting_date=bill.bill_date,
            description=f"Vendor Bill Recognition: {bill.bill_number} ({bill.supplier.supplier_name})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ap_bill_{bill.id}",
            currency=bill.currency,
            created_by=bill.created_by,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Approved vendor bill {bill.bill_number} for {bill.total_amount}",
            actor_role=resolved_role,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        bill.status = BillStatus.APPROVED.value
        bill.approved_by = resolved_actor
        bill.approved_at = datetime.now(UTC)
        bill.is_self_approved = is_self_approved
        bill.journal_entry_id = posted_journal.id
        db.flush()
        return bill

    @classmethod
    def record_bill_payment(
        cls,
        db: Session,
        business_id: str,
        bill_id: str,
        amount: Decimal,
        payment_date: date,
        payment_method: str = "BANK_TRANSFER",
        reference: str | None = None,
        payment_number: str | None = None,
        posted_by: str | None = None,
        actor_role: str | None = None,
    ) -> BillPayment:
        """
        Record a supplier disbursement / settlement:
        Dr Trade Accounts Payable (2010)
        Cr Operating Bank Account (1020)
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_payables_service",
            error_cls=PayablesError,
        )
        bill = db.get(VendorBill, bill_id)
        if not bill or bill.business_id != business_id:
            raise PayablesError(f"Vendor bill '{bill_id}' not found.")
        if bill.status not in (BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value):
            raise PayablesError(f"Vendor bill in status '{bill.status}' cannot receive payments.")

        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise PayablesError("Disbursement amount must be strictly positive.")
        if amt > bill.balance_due:
            raise PayablesError(f"Payment {amt} exceeds outstanding bill balance {bill.balance_due}.")

        if not payment_number:
            payment_number = cls.generate_next_payment_number(db, business_id, payment_date.year)

        bank_code = cls.ACCOUNT_BANK if payment_method == "BANK_TRANSFER" else cls.ACCOUNT_CASH
        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
        ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)

        if not (bank_acc and ap_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=bill.currency)
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
            ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)

        payment = BillPayment(
            business_id=business_id,
            bill_id=bill.id,
            payment_number=payment_number,
            payment_date=payment_date,
            amount=amt,
            payment_method=payment_method,
            reference=reference,
            status="POSTED",
        )
        db.add(payment)
        db.flush()

        # Update bill balance
        bill.amount_paid += amt
        bill.balance_due = max(Decimal("0.0000"), bill.total_amount - bill.amount_paid)
        if bill.balance_due == Decimal("0.0000"):
            bill.status = BillStatus.PAID.value
        else:
            bill.status = BillStatus.PARTIALLY_PAID.value

        # Post settlement journal to GL (with realized FX if foreign currency)
        from app.services.finance.tax_and_fx_service import TaxAndFxError, TaxAndFxService

        try:
            je_curr, gl_lines, _ = TaxAndFxService.build_settlement_fx_lines(
                db=db,
                business_id=business_id,
                doc_currency=bill.currency,
                doc_date=bill.bill_date,
                settlement_date=payment_date,
                foreign_amount=amt,
                bank_account_id=bank_acc.id,
                subledger_account_id=ap_acc.id,
                is_receivable=False,
                description_prefix=f"Payment {payment_number} ({bill.bill_number})",
            )
        except TaxAndFxError as exc:
            raise PayablesError(str(exc)) from exc

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=payment_date,
            accounting_date=payment_date,
            description=f"AP Supplier Payment: {payment_number} ({bill.bill_number})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ap_payment_{payment.id}",
            currency=je_curr,
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Settled supplier payment {payment_number} of {amt} for bill {bill.bill_number}",
            actor_role=resolved_role,
            is_system_origin=True,
        )
        payment.journal_entry_id = posted_journal.id
        db.flush()
        return payment

    @classmethod
    def create_bill_payment_draft(
        cls,
        db: Session,
        business_id: str,
        bill_id: str,
        amount: Decimal,
        payment_date: date,
        payment_method: str = "BANK_TRANSFER",
        reference: str | None = None,
        payment_number: str | None = None,
        created_by: str | None = None,
        actor_role: str | None = None,
    ) -> BillPayment:
        """Stage a supplier payment in DRAFT status without posting to GL or reducing bill balance."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=created_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=PayablesError,
        )
        bill = db.get(VendorBill, bill_id)
        if not bill or bill.business_id != business_id:
            raise PayablesError(f"Vendor bill '{bill_id}' not found.")
        if bill.status not in (BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value):
            raise PayablesError(f"Vendor bill in status '{bill.status}' cannot receive payments.")

        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise PayablesError("Disbursement amount must be strictly positive.")
        if amt > bill.balance_due:
            raise PayablesError(f"Payment {amt} exceeds outstanding bill balance {bill.balance_due}.")

        if not payment_number:
            payment_number = cls.generate_next_payment_number(db, business_id, payment_date.year)
        existing = db.execute(
            select(BillPayment).where(
                and_(BillPayment.business_id == business_id, BillPayment.payment_number == payment_number)
            )
        ).scalar_one_or_none()
        if existing:
            raise PayablesError(f"Duplicate bill payment number '{payment_number}'.")

        payment = BillPayment(
            business_id=business_id,
            bill_id=bill.id,
            payment_number=payment_number,
            payment_date=payment_date,
            amount=amt,
            payment_method=payment_method,
            reference=reference,
            status="DRAFT",
            created_by=resolved_actor,
        )
        db.add(payment)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="BILL_PAYMENT_DRAFT_CREATED",
            target_entity="BillPayment",
            target_id=payment.id,
            change_summary={"payment_number": payment_number, "amount": str(amt), "status": "DRAFT"},
            rationale=f"Staged payment {payment_number} for bill {bill.bill_number}",
        )
        db.flush()
        return payment

    @classmethod
    def update_bill_payment_draft(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        amount: Decimal | None = None,
        reference: str | None = None,
        actor_id: str | None = None,
        actor_role: str | None = None,
    ) -> BillPayment:
        """Modify a BillPayment only while in DRAFT; blocks post-submission/post-approval edits."""
        payment = db.get(BillPayment, payment_id)
        if not payment or payment.business_id != business_id:
            raise PayablesError(f"Bill payment '{payment_id}' not found.")
        MakerCheckerService.assert_editable_draft(payment.status, f"BillPayment {payment.payment_number}")

        if amount is not None:
            amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
            if amt <= Decimal("0.0000") or amt > payment.bill.balance_due:
                raise PayablesError("Invalid updated payment amount.")
            payment.amount = amt
        if reference is not None:
            payment.reference = reference

        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=actor_id,
            actor_role=actor_role,
            default_system_actor="system_payables_service",
            error_cls=PayablesError,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="BILL_PAYMENT_DRAFT_UPDATED",
            target_entity="BillPayment",
            target_id=payment.id,
            change_summary={"amount": str(payment.amount), "reference": payment.reference},
            rationale=f"Updated draft payment {payment.payment_number}",
        )
        db.flush()
        return payment

    @classmethod
    def submit_bill_payment(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        submitted_by: str | None = None,
        actor_role: str | None = None,
    ) -> BillPayment:
        """Submit a DRAFT bill payment for dual-control authorization."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=submitted_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=PayablesError,
        )
        payment = db.get(BillPayment, payment_id)
        if not payment or payment.business_id != business_id:
            raise PayablesError(f"Bill payment '{payment_id}' not found.")
        if payment.status != "DRAFT":
            raise PayablesError(f"Bill payment in status '{payment.status}' cannot be submitted.")
        payment.status = "PENDING_APPROVAL"
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="BILL_PAYMENT_SUBMITTED",
            target_entity="BillPayment",
            target_id=payment.id,
            change_summary={"status": "PENDING_APPROVAL", "amount": str(payment.amount)},
            rationale=f"Submitted payment {payment.payment_number} for authorization",
        )
        db.flush()
        return payment

    @classmethod
    def authorize_bill_payment(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        authorized_by: str | None = None,
        actor_role: str | None = None,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> BillPayment:
        """Authorize a staged bill payment under Maker/Checker SoD and post settlement to GL."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=authorized_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=PayablesError,
        )
        pmt_stmt = select(BillPayment).where(
            BillPayment.id == payment_id,
            BillPayment.business_id == business_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            pmt_stmt = pmt_stmt.with_for_update()
        payment = db.execute(pmt_stmt).scalar_one_or_none()
        if not payment or payment.business_id != business_id:
            raise PayablesError(f"Bill payment '{payment_id}' not found.")
        if payment.status not in ("DRAFT", "PENDING_APPROVAL"):
            raise PayablesError(f"Bill payment in status '{payment.status}' cannot be authorized.")

        bill_stmt = (
            select(VendorBill)
            .where(VendorBill.id == payment.bill_id, VendorBill.business_id == business_id)
            .execution_options(populate_existing=True)
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            bill_stmt = bill_stmt.with_for_update()
        bill = db.execute(bill_stmt).scalar_one_or_none()
        if not bill:
            raise PayablesError(f"Vendor bill '{payment.bill_id}' not found.")
        if bill.status not in (BillStatus.APPROVED.value, BillStatus.PARTIALLY_PAID.value):
            raise PayablesError(f"Vendor bill in status '{bill.status}' cannot receive payments.")
        if payment.amount > bill.balance_due:
            raise PayablesError(f"Payment {payment.amount} exceeds outstanding bill balance {bill.balance_due}.")

        is_self_approved = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=payment.created_by,
            record_description=f"BillPayment {payment.payment_number}",
            target_entity="BillPayment",
            target_id=payment.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        bank_code = cls.ACCOUNT_BANK if payment.payment_method == "BANK_TRANSFER" else cls.ACCOUNT_CASH
        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
        ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)
        if not (bank_acc and ap_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=bill.currency)
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
            ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)

        from app.services.finance.tax_and_fx_service import TaxAndFxError, TaxAndFxService

        try:
            je_curr, gl_lines, _ = TaxAndFxService.build_settlement_fx_lines(
                db=db,
                business_id=business_id,
                doc_currency=bill.currency,
                doc_date=bill.bill_date,
                settlement_date=payment.payment_date,
                foreign_amount=payment.amount,
                bank_account_id=bank_acc.id,
                subledger_account_id=ap_acc.id,
                is_receivable=False,
                description_prefix=f"Payment {payment.payment_number} ({bill.bill_number})",
            )
        except TaxAndFxError as exc:
            raise PayablesError(str(exc)) from exc

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=payment.payment_date,
            accounting_date=payment.payment_date,
            description=f"AP Supplier Payment: {payment.payment_number} ({bill.bill_number})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ap_payment_{payment.id}",
            currency=je_curr,
            created_by=payment.created_by,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Authorized supplier payment {payment.payment_number} of {payment.amount}",
            actor_role=resolved_role,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        bill.amount_paid += payment.amount
        bill.balance_due = max(Decimal("0.0000"), bill.total_amount - bill.amount_paid)
        bill.status = BillStatus.PAID.value if bill.balance_due == Decimal("0.0000") else BillStatus.PARTIALLY_PAID.value

        payment.status = "POSTED"
        payment.authorized_by = resolved_actor
        payment.authorized_at = datetime.now(UTC)
        payment.is_self_approved = is_self_approved
        payment.journal_entry_id = posted_journal.id

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="BILL_PAYMENT_AUTHORIZED",
            target_entity="BillPayment",
            target_id=payment.id,
            change_summary={
                "payment_number": payment.payment_number,
                "amount": str(payment.amount),
                "journal_entry_id": posted_journal.id,
                "is_self_approved": is_self_approved,
            },
            rationale=f"Authorized disbursement {payment.payment_number}",
        )
        db.flush()
        return payment

    @classmethod
    def reject_bill_payment(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        rejected_by: str | None = None,
        actor_role: str | None = None,
        rejection_reason: str,
    ) -> BillPayment:
        """Reject a staged bill payment with mandatory rationale."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=rejected_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=PayablesError,
        )
        if not rejection_reason or len(rejection_reason.strip()) < 5:
            raise PayablesError("Rejection reason (minimum 5 characters) is required.")
        payment = db.get(BillPayment, payment_id)
        if not payment or payment.business_id != business_id:
            raise PayablesError(f"Bill payment '{payment_id}' not found.")
        if payment.status not in ("DRAFT", "PENDING_APPROVAL"):
            raise PayablesError(f"Bill payment in status '{payment.status}' cannot be rejected.")
        payment.status = "REJECTED"
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="BILL_PAYMENT_REJECTED",
            target_entity="BillPayment",
            target_id=payment.id,
            change_summary={"status": "REJECTED", "reason": rejection_reason.strip()[:500]},
            rationale=rejection_reason.strip()[:500],
        )
        db.flush()
        return payment

    @classmethod
    def create_supplier_credit_note(
        cls,
        db: Session,
        business_id: str,
        supplier_id: str,
        credit_note_number: str,
        credit_note_date: date,
        reason: str,
        total_amount: Decimal,
        bill_id: str | None = None,
        subtotal: Decimal | None = None,
        tax_amount: Decimal | None = None,
        currency: str = "AED",
        posted_by: str | None = None,
        actor_role: str | None = None,
    ) -> SupplierCreditNote:
        """
        Record and post a supplier credit note:
        Dr Accounts Payable (2010)
        Cr Expense / Purchase Returns
        Cr VAT Input Recoverable (2220)
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_payables_service",
            error_cls=PayablesError,
        )
        supplier = db.get(Supplier, supplier_id)
        if not supplier or supplier.business_id != business_id:
            raise PayablesError(f"Supplier '{supplier_id}' not found.")

        tot = Decimal(str(total_amount)).quantize(Decimal("0.0001"))
        tax = Decimal(str(tax_amount or "0.0000")).quantize(Decimal("0.0001"))
        sub = (tot - tax).quantize(Decimal("0.0001")) if subtotal is None else Decimal(str(subtotal)).quantize(Decimal("0.0001"))

        ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)
        tax_input_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)
        exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.DEFAULT_EXPENSE_ACC)

        if not (ap_acc and tax_input_acc and exp_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
            ap_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AP)
            tax_input_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_INPUT)
            exp_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.DEFAULT_EXPENSE_ACC)

        cn = SupplierCreditNote(
            business_id=business_id,
            supplier_id=supplier_id,
            bill_id=bill_id,
            credit_note_number=credit_note_number,
            credit_note_date=credit_note_date,
            reason=reason,
            status="POSTED",
            currency=currency,
            subtotal=sub,
            tax_amount=tax,
            total_amount=tot,
        )
        db.add(cn)
        db.flush()

        gl_lines = [
            {
                "account_id": ap_acc.id,
                "debit_amount": tot,
                "credit_amount": Decimal("0.0000"),
                "description": f"Supplier Credit Note {credit_note_number} Reduction",
            },
            {
                "account_id": exp_acc.id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": sub,
                "description": f"Purchase Allowance for {credit_note_number}",
            },
        ]
        if tax > Decimal("0.0000"):
            gl_lines.append({
                "account_id": tax_input_acc.id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": tax,
                "description": f"VAT Input Reversal for {credit_note_number}",
            })

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=credit_note_date,
            accounting_date=credit_note_date,
            description=f"Supplier Credit Note: {credit_note_number} ({supplier.supplier_name})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ap_supplier_cn_{cn.id}",
            currency=currency,
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Recognized supplier credit note {credit_note_number}: {reason}",
            actor_role=resolved_role,
            is_system_origin=True,
        )
        cn.journal_entry_id = posted_journal.id

        if bill_id:
            bill = db.get(VendorBill, bill_id)
            if bill:
                reduction = min(tot, bill.balance_due)
                bill.balance_due = max(Decimal("0.0000"), bill.balance_due - reduction)
                cn.allocated_amount = reduction
                if bill.balance_due == Decimal("0.0000"):
                    bill.status = BillStatus.PAID.value

        db.flush()
        return cn

    @classmethod
    def get_ap_aging_report(
        cls,
        db: Session,
        business_id: str,
        as_of_date: date | None = None,
    ) -> dict[str, Any]:
        """
        Compile auditable Accounts Payable aging schedule:
        Current (0-30 days), 31-60 days, 61-90 days, 91+ days.
        """
        ref_date = as_of_date or date.today()

        bills = db.execute(
            select(VendorBill).where(
                and_(
                    VendorBill.business_id == business_id,
                    VendorBill.status.in_([
                        BillStatus.APPROVED.value,
                        BillStatus.PARTIALLY_PAID.value,
                    ]),
                    VendorBill.balance_due > 0,
                    VendorBill.bill_date <= ref_date,
                )
            ).order_by(VendorBill.due_date)
        ).scalars().all()

        supplier_buckets: dict[str, dict[str, Any]] = {}
        total_current = Decimal("0.0000")
        total_31_60 = Decimal("0.0000")
        total_61_90 = Decimal("0.0000")
        total_91_plus = Decimal("0.0000")

        for b in bills:
            sup_id = b.supplier_id
            if sup_id not in supplier_buckets:
                supplier_buckets[sup_id] = {
                    "supplier_id": sup_id,
                    "supplier_name": b.supplier.supplier_name,
                    "supplier_code": b.supplier.supplier_code,
                    "current": Decimal("0.0000"),
                    "days_31_60": Decimal("0.0000"),
                    "days_61_90": Decimal("0.0000"),
                    "days_91_plus": Decimal("0.0000"),
                    "total": Decimal("0.0000"),
                }

            days_overdue = (ref_date - b.due_date).days
            bal = b.balance_due

            if days_overdue <= 30:
                supplier_buckets[sup_id]["current"] += bal
                total_current += bal
            elif days_overdue <= 60:
                supplier_buckets[sup_id]["days_31_60"] += bal
                total_31_60 += bal
            elif days_overdue <= 90:
                supplier_buckets[sup_id]["days_61_90"] += bal
                total_61_90 += bal
            else:
                supplier_buckets[sup_id]["days_91_plus"] += bal
                total_91_plus += bal

            supplier_buckets[sup_id]["total"] += bal

        # Deduct unallocated supplier credit notes (vendor credit balances)
        unallocated_scns = db.execute(
            select(SupplierCreditNote).where(
                and_(
                    SupplierCreditNote.business_id == business_id,
                    SupplierCreditNote.status.in_(["POSTED", "APPROVED"]),
                    SupplierCreditNote.credit_note_date <= ref_date,
                    SupplierCreditNote.total_amount > SupplierCreditNote.allocated_amount,
                )
            )
        ).scalars().all()

        total_unallocated_scn = Decimal("0.0000")
        for scn in unallocated_scns:
            unalloc = scn.total_amount - scn.allocated_amount
            total_unallocated_scn += unalloc
            sup_id = scn.supplier_id
            if sup_id not in supplier_buckets:
                sup = db.get(Supplier, sup_id)
                supplier_buckets[sup_id] = {
                    "supplier_id": sup_id,
                    "supplier_name": sup.supplier_name if sup else "Unknown Supplier",
                    "supplier_code": sup.supplier_code if sup else str(sup_id),
                    "current": Decimal("0.0000"),
                    "days_31_60": Decimal("0.0000"),
                    "days_61_90": Decimal("0.0000"),
                    "days_91_plus": Decimal("0.0000"),
                    "total": Decimal("0.0000"),
                }
            supplier_buckets[sup_id]["current"] -= unalloc
            supplier_buckets[sup_id]["total"] -= unalloc

        total_net_outstanding = (total_current + total_31_60 + total_61_90 + total_91_plus) - total_unallocated_scn

        rows = []
        for s in supplier_buckets.values():
            rows.append({
                "supplier_id": s["supplier_id"],
                "supplier_name": s["supplier_name"],
                "supplier_code": s["supplier_code"],
                "current": str(s["current"]),
                "days_31_60": str(s["days_31_60"]),
                "days_61_90": str(s["days_61_90"]),
                "days_91_plus": str(s["days_91_plus"]),
                "total": str(s["total"]),
            })

        return {
            "business_id": business_id,
            "as_of_date": ref_date.isoformat(),
            "currency": "AED",
            "summary": {
                "current": str(total_current - total_unallocated_scn),
                "days_31_60": str(total_31_60),
                "days_61_90": str(total_61_90),
                "days_91_plus": str(total_91_plus),
                "total_outstanding": str(total_net_outstanding),
                "unallocated_credit_notes": str(total_unallocated_scn),
            },
            "suppliers": sorted(rows, key=lambda x: Decimal(x["total"]), reverse=True),
        }
