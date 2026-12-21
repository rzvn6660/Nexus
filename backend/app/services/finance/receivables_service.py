"""Accounts Receivable (AR) Service for NEXUS Finance Brain (Phase 4B).

Manages customer invoicing, payment receipts, credit notes, customer statements,
AR aging analysis, and general ledger journal posting.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.finance.advances_prepayments import (
    AdvancePrepaymentStatus,
    CreditNoteAllocation,
    CustomerAdvance,
)
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalSourceType
from app.models.finance.receivables import (
    CreditNote,
    CreditNoteLine,
    CreditNoteStatus,
    Invoice,
    InvoiceLine,
    InvoicePayment,
    InvoiceStatus,
    PaymentMethod,
    PaymentTerms,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    record_financial_audit_event,
)


class ReceivablesError(Exception):
    """Base exception for accounts receivable operations."""


class ReceivablesNotFoundError(ReceivablesError):
    """Raised when a receivables record does not exist in the target business."""


class ReceivablesService:
    """
    Core service for managing customer billing, payments, and AR ledger integrity.
    """

    ACCOUNT_AR = "1100"           # Trade Accounts Receivable (Debtors)
    ACCOUNT_SALES = "4010"        # Gross Merchandise Sales
    ACCOUNT_DISCOUNT = "4110"     # Sales Discounts Allowed
    ACCOUNT_RETURNS = "4120"      # Sales Returns and Allowances
    ACCOUNT_TAX_PAYABLE = "2210"  # Sales Tax / VAT Output Payable
    ACCOUNT_CASH = "1010"         # Cash and Gateway Clearing
    ACCOUNT_BANK = "1020"         # Operating Bank Account

    @classmethod
    def generate_next_invoice_number(cls, db: Session, business_id: str, year: int) -> str:
        """Generate monotonic invoice number e.g. INV-2026-00001."""
        prefix = f"INV-{year:04d}-"
        count = db.execute(
            select(func.count(Invoice.id)).where(
                and_(
                    Invoice.business_id == business_id,
                    Invoice.invoice_number.like(f"{prefix}%"),
                )
            )
        ).scalar() or 0
        return f"{prefix}{count + 1:05d}"

    @classmethod
    def generate_next_payment_number(cls, db: Session, business_id: str, year: int) -> str:
        """Generate monotonic receipt voucher number e.g. RCP-2026-00001."""
        prefix = f"RCP-{year:04d}-"
        count = db.execute(
            select(func.count(InvoicePayment.id)).where(
                and_(
                    InvoicePayment.business_id == business_id,
                    InvoicePayment.payment_number.like(f"{prefix}%"),
                )
            )
        ).scalar() or 0
        return f"{prefix}{count + 1:05d}"

    @classmethod
    def generate_next_credit_note_number(cls, db: Session, business_id: str, year: int) -> str:
        """Generate monotonic credit note voucher number e.g. CN-2026-00001."""
        prefix = f"CN-{year:04d}-"
        count = db.execute(
            select(func.count(CreditNote.id)).where(
                and_(
                    CreditNote.business_id == business_id,
                    CreditNote.credit_note_number.like(f"{prefix}%"),
                )
            )
        ).scalar() or 0
        return f"{prefix}{count + 1:05d}"

    @classmethod
    def create_invoice(
        cls,
        db: Session,
        business_id: str,
        customer_id: int,
        invoice_date: date,
        due_date: date,
        lines_data: list[dict[str, Any]],
        payment_terms: str = PaymentTerms.NET_30.value,
        currency: str = "AED",
        discount_amount: Decimal = Decimal("0.0000"),
        notes: str | None = None,
        invoice_number: str | None = None,
        created_by: str | None = None,
    ) -> Invoice:
        """Create a new sales invoice in DRAFT status."""
        customer = db.get(Customer, customer_id)
        if not customer:
            raise ReceivablesError(f"Customer {customer_id} does not exist.")
        if customer.business_id and customer.business_id != business_id:
            raise ReceivablesError(f"Customer {customer_id} belongs to another business.")
        if due_date < invoice_date:
            raise ReceivablesError("Due date cannot precede invoice date.")
        if not lines_data:
            raise ReceivablesError("Invoice must have at least one line item.")

        if not invoice_number:
            invoice_number = cls.generate_next_invoice_number(db, business_id, invoice_date.year)

        # Retrieve default sales account
        sales_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
        if not sales_acc:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
            sales_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)

        invoice = Invoice(
            business_id=business_id,
            customer_id=customer_id,
            invoice_number=invoice_number,
            invoice_date=invoice_date,
            due_date=due_date,
            payment_terms=payment_terms,
            status=InvoiceStatus.DRAFT.value,
            currency=currency,
            discount_amount=Decimal(str(discount_amount)).quantize(Decimal("0.0001")),
            notes=notes,
            created_by=created_by,
        )
        db.add(invoice)
        db.flush()

        line_objs = []
        for idx, l in enumerate(lines_data, start=1):
            qty = Decimal(str(l.get("quantity", 1))).quantize(Decimal("0.0001"))
            price = Decimal(str(l.get("unit_price", 0))).quantize(Decimal("0.0001"))
            if "tax_rate" not in l or l["tax_rate"] is None:
                raise ReceivablesError(
                    f"Line {idx}: tax_rate is mandatory and cannot be omitted or assumed. "
                    f"Provide an explicit tax_rate (e.g. Decimal('0.05') or Decimal('0.00')). Silently assuming tax rates is prohibited."
                )
            tax_rate = Decimal(str(l["tax_rate"])).quantize(Decimal("0.0001"))
            acc_id = l.get("account_id") or sales_acc.id

            line = InvoiceLine(
                invoice_id=invoice.id,
                line_number=idx,
                product_id=l.get("product_id"),
                description=l.get("description", "Sales Item"),
                quantity=qty,
                unit_price=price,
                tax_rate=tax_rate,
                account_id=acc_id,
            )
            line.calculate_amounts()
            db.add(line)
            line_objs.append(line)

        invoice.lines = line_objs
        invoice.recompute_totals()
        db.flush()
        return invoice

    @classmethod
    def update_draft_invoice(
        cls,
        db: Session,
        business_id: str,
        invoice_id: str,
        *,
        customer_id: int | None = None,
        invoice_date: date | None = None,
        due_date: date | None = None,
        payment_terms: str | None = None,
        currency: str | None = None,
        discount_amount: Decimal | None = None,
        notes: str | None = None,
        update_notes: bool = False,
        lines_data: list[dict[str, Any]] | None = None,
        updated_by: str,
        actor_role: str = "operator",
    ) -> Invoice:
        """Update a DRAFT sales invoice and recalculate totals."""
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.business_id != business_id:
            raise ReceivablesNotFoundError(f"Invoice '{invoice_id}' not found.")
        if invoice.status != InvoiceStatus.DRAFT.value:
            raise ReceivablesError(f"Invoice in '{invoice.status}' status cannot be edited.")

        updated_fields: list[str] = []
        if customer_id is not None:
            customer = db.get(Customer, customer_id)
            if not customer or (customer.business_id and customer.business_id != business_id):
                raise ReceivablesError(f"Customer {customer_id} not found in this business.")
            invoice.customer_id = customer_id
            updated_fields.append("customer_id")

        new_inv_date = invoice_date if invoice_date is not None else invoice.invoice_date
        new_due_date = due_date if due_date is not None else invoice.due_date
        if new_due_date < new_inv_date:
            raise ReceivablesError("Due date cannot precede invoice date.")
        if invoice_date is not None:
            invoice.invoice_date = invoice_date
            updated_fields.append("invoice_date")
        if due_date is not None:
            invoice.due_date = due_date
            updated_fields.append("due_date")
        if payment_terms is not None:
            invoice.payment_terms = payment_terms
            updated_fields.append("payment_terms")
        if currency is not None:
            curr = currency.strip().upper()
            if len(curr) != 3:
                raise ReceivablesError("Currency must be a 3-letter ISO code.")
            invoice.currency = curr
            updated_fields.append("currency")
        if discount_amount is not None:
            disc = Decimal(str(discount_amount)).quantize(Decimal("0.0001"))
            if disc < Decimal("0.0000"):
                raise ReceivablesError("Discount amount cannot be negative.")
            invoice.discount_amount = disc
            updated_fields.append("discount_amount")
        if update_notes:
            invoice.notes = notes
            updated_fields.append("notes")

        if lines_data is not None:
            if not lines_data:
                raise ReceivablesError("Invoice must have at least one line item.")
            sales_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
            if not sales_acc:
                ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=invoice.currency)
                sales_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
            for old_line in list(invoice.lines):
                db.delete(old_line)
            db.flush()
            new_lines = []
            for idx, l in enumerate(lines_data, start=1):
                if "tax_rate" not in l or l["tax_rate"] is None:
                    raise ReceivablesError(f"Line {idx}: tax_rate is mandatory.")
                line = InvoiceLine(
                    invoice_id=invoice.id,
                    line_number=idx,
                    product_id=l.get("product_id"),
                    description=str(l.get("description") or "").strip() or "Sales Item",
                    quantity=Decimal(str(l.get("quantity", 1))).quantize(Decimal("0.0001")),
                    unit_price=Decimal(str(l.get("unit_price", 0))).quantize(Decimal("0.0001")),
                    tax_rate=Decimal(str(l["tax_rate"])).quantize(Decimal("0.0001")),
                    account_id=l.get("account_id") or sales_acc.id,
                )
                line.calculate_amounts()
                db.add(line)
                new_lines.append(line)
            invoice.lines = new_lines
            updated_fields.append("lines")

        invoice.recompute_totals()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=updated_by,
            actor_role=actor_role,
            event_category="INVOICE_UPDATE",
            target_entity="Invoice",
            target_id=invoice.id,
            change_summary={
                "invoice_number": invoice.invoice_number,
                "updated_fields": sorted(updated_fields),
                "total_amount": str(invoice.total_amount),
            },
        )
        db.flush()
        return invoice

    @classmethod
    def cancel_draft_invoice(
        cls,
        db: Session,
        business_id: str,
        invoice_id: str,
        *,
        reason: str,
        cancelled_by: str,
        actor_role: str = "operator",
    ) -> Invoice:
        """Cancel a DRAFT invoice (transitions to VOIDED without GL impact)."""
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.business_id != business_id:
            raise ReceivablesNotFoundError(f"Invoice '{invoice_id}' not found.")
        if invoice.status != InvoiceStatus.DRAFT.value:
            raise ReceivablesError(f"Only DRAFT invoices can be cancelled directly (current: '{invoice.status}').")
        invoice.status = InvoiceStatus.VOIDED.value
        invoice.balance_due = Decimal("0.0000")
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=cancelled_by,
            actor_role=actor_role,
            event_category="INVOICE_CANCEL",
            target_entity="Invoice",
            target_id=invoice.id,
            change_summary={"invoice_number": invoice.invoice_number, "reason": reason},
            rationale=reason,
        )
        db.flush()
        return invoice

    @classmethod
    def reverse_issued_invoice(
        cls,
        db: Session,
        business_id: str,
        invoice_id: str,
        *,
        reason: str,
        reversed_by: str,
        actor_role: str,
    ) -> Invoice:
        """Reverse an unpaid ISSUED/OVERDUE invoice by posting a GL reversal journal."""
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.business_id != business_id:
            raise ReceivablesNotFoundError(f"Invoice '{invoice_id}' not found.")
        if invoice.status not in (InvoiceStatus.ISSUED.value, InvoiceStatus.OVERDUE.value):
            raise ReceivablesError(f"Invoice in '{invoice.status}' status cannot be reversed.")
        if invoice.amount_paid > Decimal("0.0000"):
            raise ReceivablesError("Cannot reverse an invoice with recorded payments.")
        if not invoice.journal_entry_id:
            raise ReceivablesError("Issued invoice has no linked journal entry to reverse.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=reversed_by,
            actor_role=actor_role,
            record_created_by=invoice.issued_by or invoice.created_by,
            record_description=f"Reverse Invoice {invoice.invoice_number}",
            target_entity="Invoice",
            target_id=invoice.id,
        )

        _, reversal_entry = LedgerService.reverse_entry(
            db,
            business_id=business_id,
            entry_id=invoice.journal_entry_id,
            reversal_date=invoice.invoice_date,
            reason=f"Invoice {invoice.invoice_number} reversed: {reason}",
            reversed_by=reversed_by,
            actor_role=actor_role,
        )
        invoice.status = InvoiceStatus.VOIDED.value
        invoice.balance_due = Decimal("0.0000")
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=reversed_by,
            actor_role=actor_role,
            event_category="INVOICE_REVERSE",
            target_entity="Invoice",
            target_id=invoice.id,
            change_summary={
                "invoice_number": invoice.invoice_number,
                "original_journal_entry_id": invoice.journal_entry_id,
                "reversal_journal_entry_id": reversal_entry.id,
                "reason": reason,
            },
            rationale=reason,
        )
        db.flush()
        return invoice

    @classmethod
    def issue_invoice(
        cls,
        db: Session,
        business_id: str,
        invoice_id: str,
        posted_by: str | None = None,
        actor_role: str | None = None,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> Invoice:
        """
        Transition invoice from DRAFT to ISSUED and post recognition journal to General Ledger:
        Dr Trade Accounts Receivable (1100) for total_amount
        Dr Sales Discounts Allowed (4110) for discount_amount (if > 0)
        Cr Gross Merchandise Sales (4010) for subtotal
        Cr Sales Tax / VAT Output Payable (2210) for tax_amount
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_receivables_service",
            error_cls=ReceivablesError,
        )
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.business_id != business_id:
            raise ReceivablesError(f"Invoice '{invoice_id}' not found.")
        if invoice.status != InvoiceStatus.DRAFT.value:
            raise ReceivablesError(f"Invoice is in '{invoice.status}' status, cannot be issued.")

        is_self_approved = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=invoice.created_by,
            record_description=f"Invoice {invoice.invoice_number}",
            target_entity="Invoice",
            target_id=invoice.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        # Ensure accounts exist
        ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)
        sales_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
        tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_PAYABLE)
        disc_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISCOUNT)

        if not (ar_acc and sales_acc and tax_acc and disc_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=invoice.currency)
            ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)
            sales_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_SALES)
            tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_PAYABLE)
            disc_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_DISCOUNT)

        gl_lines = []
        # Dr AR
        gl_lines.append({
            "account_id": ar_acc.id,
            "debit_amount": invoice.total_amount,
            "credit_amount": Decimal("0.0000"),
            "description": f"Trade Receivable for {invoice.invoice_number}",
        })
        # Dr Discounts Allowed (if any)
        if invoice.discount_amount > Decimal("0.0000"):
            gl_lines.append({
                "account_id": disc_acc.id,
                "debit_amount": invoice.discount_amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"Customer Discount for {invoice.invoice_number}",
            })
        # Cr Sales (group by account_id)
        acc_subtotals: dict[str, Decimal] = {}
        for l in invoice.lines:
            acc_subtotals[l.account_id] = acc_subtotals.get(l.account_id, Decimal("0.0000")) + l.subtotal
        for acc_id, amt in acc_subtotals.items():
            gl_lines.append({
                "account_id": acc_id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": amt,
                "description": f"Sales Revenue for {invoice.invoice_number}",
            })
        # Cr VAT Output Payable (if any)
        if invoice.tax_amount > Decimal("0.0000"):
            gl_lines.append({
                "account_id": tax_acc.id,
                "debit_amount": Decimal("0.0000"),
                "credit_amount": invoice.tax_amount,
                "description": f"VAT Output Payable (5%) for {invoice.invoice_number}",
            })

        # Post journal entry via canonical LedgerService
        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=invoice.invoice_date,
            accounting_date=invoice.invoice_date,
            description=f"Sales Invoice Recognition: {invoice.invoice_number}",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ar_invoice_{invoice.id}",
            currency=invoice.currency,
            created_by=invoice.created_by,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Recognized commercial sales invoice {invoice.invoice_number}",
            actor_role=resolved_role,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        invoice.status = InvoiceStatus.ISSUED.value
        invoice.issued_by = resolved_actor
        invoice.issued_at = datetime.now(UTC)
        invoice.is_self_approved = is_self_approved
        invoice.journal_entry_id = posted_journal.id
        db.flush()
        return invoice

    @classmethod
    def record_payment(
        cls,
        db: Session,
        business_id: str,
        invoice_id: str,
        amount: Decimal,
        payment_date: date,
        payment_method: str = PaymentMethod.BANK_TRANSFER.value,
        reference: str | None = None,
        payment_number: str | None = None,
        posted_by: str | None = None,
        actor_role: str | None = None,
    ) -> InvoicePayment:
        """
        Record a customer receipt against an invoice:
        Dr Cash and Gateway Clearing (1010) or Operating Bank (1020)
        Cr Trade Accounts Receivable (1100)
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_receivables_service",
            error_cls=ReceivablesError,
        )
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.business_id != business_id:
            raise ReceivablesError(f"Invoice '{invoice_id}' not found.")
        if invoice.status not in (InvoiceStatus.ISSUED.value, InvoiceStatus.PARTIALLY_PAID.value, InvoiceStatus.OVERDUE.value):
            raise ReceivablesError(f"Invoice in status '{invoice.status}' cannot receive payments.")

        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000"):
            raise ReceivablesError("Payment amount must be strictly positive.")
        if amt > invoice.balance_due:
            raise ReceivablesError(f"Payment {amt} exceeds outstanding balance due {invoice.balance_due}.")

        if not payment_number:
            payment_number = cls.generate_next_payment_number(db, business_id, payment_date.year)

        # Accounts
        bank_code = cls.ACCOUNT_BANK if payment_method == PaymentMethod.BANK_TRANSFER.value else cls.ACCOUNT_CASH
        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
        ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)

        if not (bank_acc and ar_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=invoice.currency)
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
            ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)

        payment = InvoicePayment(
            business_id=business_id,
            invoice_id=invoice.id,
            payment_number=payment_number,
            payment_date=payment_date,
            amount=amt,
            payment_method=payment_method,
            reference=reference,
            status="POSTED",
        )
        db.add(payment)
        db.flush()

        # Update invoice balance
        invoice.amount_paid += amt
        invoice.balance_due = max(Decimal("0.0000"), invoice.total_amount - invoice.amount_paid)
        if invoice.balance_due == Decimal("0.0000"):
            invoice.status = InvoiceStatus.PAID.value
        else:
            invoice.status = InvoiceStatus.PARTIALLY_PAID.value

        # Post payment journal to GL (with realized FX if foreign currency)
        from app.services.finance.tax_and_fx_service import TaxAndFxError, TaxAndFxService

        try:
            je_curr, gl_lines, _ = TaxAndFxService.build_settlement_fx_lines(
                db=db,
                business_id=business_id,
                doc_currency=invoice.currency,
                doc_date=invoice.invoice_date,
                settlement_date=payment_date,
                foreign_amount=amt,
                bank_account_id=bank_acc.id,
                subledger_account_id=ar_acc.id,
                is_receivable=True,
                description_prefix=f"Receipt {payment_number} ({invoice.invoice_number})",
            )
        except TaxAndFxError as exc:
            raise ReceivablesError(str(exc)) from exc

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=payment_date,
            accounting_date=payment_date,
            description=f"AR Customer Receipt: {payment_number} ({invoice.invoice_number})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ar_payment_{payment.id}",
            currency=je_curr,
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Received payment {payment_number} of {amt} against invoice {invoice.invoice_number}",
            actor_role=resolved_role,
            is_system_origin=True,
        )
        payment.journal_entry_id = posted_journal.id
        db.flush()
        return payment

    @classmethod
    def create_payment_draft(
        cls,
        db: Session,
        business_id: str,
        invoice_id: str,
        amount: Decimal,
        payment_date: date,
        payment_method: str = PaymentMethod.BANK_TRANSFER.value,
        reference: str | None = None,
        payment_number: str | None = None,
        created_by: str | None = None,
        actor_role: str | None = None,
    ) -> InvoicePayment:
        """Stage a customer receipt in DRAFT status without posting to GL or reducing balance_due."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=created_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ReceivablesError,
        )
        invoice = db.get(Invoice, invoice_id)
        if not invoice or invoice.business_id != business_id:
            raise ReceivablesError(f"Invoice '{invoice_id}' not found.")
        if invoice.status not in (InvoiceStatus.ISSUED.value, InvoiceStatus.PARTIALLY_PAID.value, InvoiceStatus.OVERDUE.value):
            raise ReceivablesError(f"Invoice in status '{invoice.status}' cannot receive payments.")

        amt = Decimal(str(amount)).quantize(Decimal("0.0001"))
        if amt <= Decimal("0.0000") or amt > invoice.balance_due:
            raise ReceivablesError("Receipt amount must be positive and not exceed balance due.")

        if not payment_number:
            payment_number = cls.generate_next_payment_number(db, business_id, payment_date.year)
        existing = db.execute(
            select(InvoicePayment).where(
                and_(InvoicePayment.business_id == business_id, InvoicePayment.payment_number == payment_number)
            )
        ).scalar_one_or_none()
        if existing:
            raise ReceivablesError(f"Duplicate receipt number '{payment_number}'.")

        payment = InvoicePayment(
            business_id=business_id,
            invoice_id=invoice.id,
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
            event_category="INVOICE_PAYMENT_DRAFT_CREATED",
            target_entity="InvoicePayment",
            target_id=payment.id,
            change_summary={"payment_number": payment_number, "amount": str(amt), "status": "DRAFT"},
            rationale=f"Staged receipt {payment_number} for invoice {invoice.invoice_number}",
        )
        db.flush()
        return payment

    @classmethod
    def submit_payment(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        submitted_by: str | None = None,
        actor_role: str | None = None,
    ) -> InvoicePayment:
        """Submit a DRAFT customer receipt for checker verification."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=submitted_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ReceivablesError,
        )
        payment = db.get(InvoicePayment, payment_id)
        if not payment or payment.business_id != business_id:
            raise ReceivablesError(f"Receipt '{payment_id}' not found.")
        if payment.status != "DRAFT":
            raise ReceivablesError(f"Receipt in status '{payment.status}' cannot be submitted.")
        payment.status = "PENDING_APPROVAL"
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="INVOICE_PAYMENT_SUBMITTED",
            target_entity="InvoicePayment",
            target_id=payment.id,
            change_summary={"status": "PENDING_APPROVAL", "amount": str(payment.amount)},
            rationale=f"Submitted receipt {payment.payment_number} for verification",
        )
        db.flush()
        return payment

    @classmethod
    def verify_payment(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        verified_by: str | None = None,
        actor_role: str | None = None,
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
    ) -> InvoicePayment:
        """Verify a staged customer receipt under Maker/Checker SoD and post to GL."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=verified_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ReceivablesError,
        )
        pmt_stmt = select(InvoicePayment).where(
            InvoicePayment.id == payment_id,
            InvoicePayment.business_id == business_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            pmt_stmt = pmt_stmt.with_for_update()
        payment = db.execute(pmt_stmt).scalar_one_or_none()
        if not payment or payment.business_id != business_id:
            raise ReceivablesError(f"Receipt '{payment_id}' not found.")
        if payment.status not in ("DRAFT", "PENDING_APPROVAL"):
            raise ReceivablesError(f"Receipt in status '{payment.status}' cannot be verified.")

        # Lock parent invoice row on PostgreSQL to prevent concurrent over-allocation
        inv_stmt = (
            select(Invoice)
            .where(Invoice.id == payment.invoice_id, Invoice.business_id == business_id)
            .execution_options(populate_existing=True)
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            inv_stmt = inv_stmt.with_for_update()
        invoice = db.execute(inv_stmt).scalar_one_or_none()
        if not invoice:
            raise ReceivablesError(f"Invoice '{payment.invoice_id}' not found.")
        if payment.amount > invoice.balance_due:
            raise ReceivablesError(f"Receipt {payment.amount} exceeds invoice balance {invoice.balance_due}.")

        is_self_approved = MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=payment.created_by,
            record_description=f"InvoicePayment {payment.payment_number}",
            target_entity="InvoicePayment",
            target_id=payment.id,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        bank_code = cls.ACCOUNT_BANK if payment.payment_method == PaymentMethod.BANK_TRANSFER.value else cls.ACCOUNT_CASH
        bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
        ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)
        if not (bank_acc and ar_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=invoice.currency)
            bank_acc = ChartOfAccountsService.get_account_by_code(db, business_id, bank_code)
            ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)

        from app.services.finance.tax_and_fx_service import TaxAndFxError, TaxAndFxService

        try:
            je_curr, gl_lines, _ = TaxAndFxService.build_settlement_fx_lines(
                db=db,
                business_id=business_id,
                doc_currency=invoice.currency,
                doc_date=invoice.invoice_date,
                settlement_date=payment.payment_date,
                foreign_amount=payment.amount,
                bank_account_id=bank_acc.id,
                subledger_account_id=ar_acc.id,
                is_receivable=True,
                description_prefix=f"Receipt {payment.payment_number} ({invoice.invoice_number})",
            )
        except TaxAndFxError as exc:
            raise ReceivablesError(str(exc)) from exc

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=payment.payment_date,
            accounting_date=payment.payment_date,
            description=f"AR Customer Receipt: {payment.payment_number} ({invoice.invoice_number})",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ar_payment_{payment.id}",
            currency=je_curr,
            created_by=payment.created_by,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Verified receipt {payment.payment_number} of {payment.amount}",
            actor_role=resolved_role,
            allow_emergency_override=allow_emergency_override,
            emergency_reason=emergency_reason,
        )

        invoice.amount_paid += payment.amount
        invoice.recompute_totals()

        payment.status = "POSTED"
        payment.verified_by = resolved_actor
        payment.verified_at = datetime.now(UTC)
        payment.is_self_approved = is_self_approved
        payment.journal_entry_id = posted_journal.id

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="INVOICE_PAYMENT_VERIFIED",
            target_entity="InvoicePayment",
            target_id=payment.id,
            change_summary={
                "payment_number": payment.payment_number,
                "amount": str(payment.amount),
                "journal_entry_id": posted_journal.id,
                "is_self_approved": is_self_approved,
            },
            rationale=f"Verified customer receipt {payment.payment_number}",
        )
        db.flush()
        return payment

    @classmethod
    def reject_payment(
        cls,
        db: Session,
        business_id: str,
        payment_id: str,
        *,
        rejected_by: str | None = None,
        actor_role: str | None = None,
        rejection_reason: str,
    ) -> InvoicePayment:
        """Reject a staged customer receipt with mandatory rationale."""
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=rejected_by,
            actor_role=actor_role,
            default_system_actor="",
            error_cls=ReceivablesError,
        )
        if not rejection_reason or len(rejection_reason.strip()) < 5:
            raise ReceivablesError("Rejection reason (minimum 5 characters) is required.")
        payment = db.get(InvoicePayment, payment_id)
        if not payment or payment.business_id != business_id:
            raise ReceivablesError(f"Receipt '{payment_id}' not found.")
        if payment.status not in ("DRAFT", "PENDING_APPROVAL"):
            raise ReceivablesError(f"Receipt in status '{payment.status}' cannot be rejected.")
        payment.status = "REJECTED"
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="INVOICE_PAYMENT_REJECTED",
            target_entity="InvoicePayment",
            target_id=payment.id,
            change_summary={"status": "REJECTED", "reason": rejection_reason.strip()[:500]},
            rationale=rejection_reason.strip()[:500],
        )
        db.flush()
        return payment

    @classmethod
    def _validate_credit_note_invoice_link(
        cls,
        db: Session,
        business_id: str,
        customer_id: int,
        invoice_id: str,
        currency: str,
        total_amount: Decimal,
    ) -> Invoice:
        inv = db.get(Invoice, invoice_id)
        if not inv or inv.business_id != business_id:
            raise ReceivablesNotFoundError(f"Linked invoice '{invoice_id}' not found.")
        if inv.customer_id != customer_id:
            raise ReceivablesError("Linked invoice belongs to a different customer.")
        if inv.status not in (
            InvoiceStatus.ISSUED.value,
            InvoiceStatus.OVERDUE.value,
            InvoiceStatus.PARTIALLY_PAID.value,
        ):
            raise ReceivablesError(
                f"Cannot link credit note to invoice in '{inv.status}' status."
            )
        if inv.currency.upper() != currency.upper():
            raise ReceivablesError(
                f"Credit note currency ({currency}) must match invoice currency ({inv.currency})."
            )
        if total_amount > inv.balance_due:
            raise ReceivablesError(
                f"Credit note total ({total_amount}) exceeds invoice balance due ({inv.balance_due})."
            )
        return inv

    @classmethod
    def _build_credit_note_lines(
        cls,
        db: Session,
        credit_note_id: str,
        returns_acc_id: str,
        lines_data: list[dict[str, Any]],
    ) -> list[CreditNoteLine]:
        line_objs: list[CreditNoteLine] = []
        for idx, l in enumerate(lines_data, start=1):
            qty = Decimal(str(l.get("quantity", 1))).quantize(Decimal("0.0001"))
            price = Decimal(str(l.get("unit_price", 0))).quantize(Decimal("0.0001"))
            if qty <= Decimal("0.0000"):
                raise ReceivablesError(f"Line {idx}: quantity must be greater than zero.")
            if price < Decimal("0.0000"):
                raise ReceivablesError(f"Line {idx}: unit_price cannot be negative.")
            if "tax_rate" not in l or l["tax_rate"] is None:
                raise ReceivablesError(
                    f"Line {idx}: tax_rate is mandatory and cannot be omitted or assumed. "
                    f"Provide an explicit tax_rate (e.g. Decimal('0.05') or Decimal('0.00')). Silently assuming tax rates is prohibited."
                )
            tax_rate = Decimal(str(l["tax_rate"])).quantize(Decimal("0.0001"))
            if tax_rate < Decimal("0.0000"):
                raise ReceivablesError(f"Line {idx}: tax_rate cannot be negative.")
            acc_id = l.get("account_id") or returns_acc_id

            line = CreditNoteLine(
                credit_note_id=credit_note_id,
                line_number=idx,
                description=l.get("description", "Credit Allowance"),
                quantity=qty,
                unit_price=price,
                tax_rate=tax_rate,
                account_id=acc_id,
            )
            line.calculate_amounts()
            db.add(line)
            line_objs.append(line)
        return line_objs

    @classmethod
    def create_credit_note(
        cls,
        db: Session,
        business_id: str,
        customer_id: int,
        credit_note_date: date,
        reason: str,
        lines_data: list[dict[str, Any]],
        invoice_id: str | None = None,
        currency: str = "AED",
        credit_note_number: str | None = None,
        created_by: str | None = None,
        actor_role: str = "SYSTEM",
    ) -> CreditNote:
        """Create a customer credit note in DRAFT status."""
        customer = db.get(Customer, customer_id)
        if not customer or customer.business_id != business_id:
            raise ReceivablesNotFoundError(f"Customer {customer_id} does not exist in this business.")
        if not lines_data:
            raise ReceivablesError("Credit note must contain at least one line item.")

        if not credit_note_number:
            credit_note_number = cls.generate_next_credit_note_number(db, business_id, credit_note_date.year)

        returns_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_RETURNS)
        if not returns_acc:
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=currency)
            returns_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_RETURNS)

        cn = CreditNote(
            business_id=business_id,
            customer_id=customer_id,
            invoice_id=invoice_id,
            credit_note_number=credit_note_number,
            credit_note_date=credit_note_date,
            reason=reason,
            status=CreditNoteStatus.DRAFT.value,
            currency=currency.upper(),
            created_by=created_by,
        )
        db.add(cn)
        db.flush()

        line_objs = cls._build_credit_note_lines(db, cn.id, returns_acc.id, lines_data)
        cn.lines = line_objs
        cn.recompute_totals()
        if cn.total_amount <= Decimal("0.0000"):
            raise ReceivablesError("Credit note total amount must be greater than zero.")

        if invoice_id is not None:
            cls._validate_credit_note_invoice_link(
                db, business_id, customer_id, invoice_id, cn.currency, cn.total_amount
            )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=created_by or "SYSTEM",
            actor_role=actor_role,
            event_category="CREDIT_NOTE_CREATE",
            target_entity="CreditNote",
            target_id=cn.id,
            change_summary={
                "credit_note_number": cn.credit_note_number,
                "customer_id": customer_id,
                "invoice_id": invoice_id,
                "total_amount": str(cn.total_amount),
                "currency": cn.currency,
            },
            rationale=reason,
        )
        db.flush()
        return cn

    @classmethod
    def list_credit_notes(
        cls,
        db: Session,
        business_id: str,
        *,
        search: str | None = None,
        status: str | None = None,
        customer_id: int | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[CreditNote], int]:
        """List customer credit notes with search, status filtering, and pagination."""
        query = select(CreditNote).where(CreditNote.business_id == business_id)
        if status:
            query = query.where(CreditNote.status == status)
        if customer_id is not None:
            query = query.where(CreditNote.customer_id == customer_id)
        if search:
            term = f"%{search.strip()}%"
            query = query.where(
                CreditNote.credit_note_number.ilike(term) | CreditNote.reason.ilike(term)
            )
        total = db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
        rows = db.execute(
            query.order_by(CreditNote.credit_note_date.desc(), CreditNote.created_at.desc())
            .offset(skip)
            .limit(limit)
        ).scalars().all()
        return list(rows), int(total)

    @classmethod
    def get_credit_note_detail(
        cls, db: Session, business_id: str, credit_note_id: str
    ) -> dict[str, Any]:
        """Return credit note, allocations, and audit history."""
        cn = db.get(CreditNote, credit_note_id)
        if not cn or cn.business_id != business_id:
            raise ReceivablesNotFoundError(f"Credit note '{credit_note_id}' not found.")
        allocs = db.execute(
            select(CreditNoteAllocation)
            .where(
                CreditNoteAllocation.business_id == business_id,
                CreditNoteAllocation.credit_note_id == cn.id,
            )
            .order_by(CreditNoteAllocation.allocation_date.asc(), CreditNoteAllocation.created_at.asc())
        ).scalars().all()
        audits = db.execute(
            select(FinancialAuditEvent)
            .where(
                FinancialAuditEvent.business_id == business_id,
                FinancialAuditEvent.target_entity == "CreditNote",
                FinancialAuditEvent.target_id == cn.id,
            )
            .order_by(FinancialAuditEvent.created_at.asc())
        ).scalars().all()
        return {
            "credit_note": cn,
            "allocations": list(allocs),
            "audit_events": list(audits),
        }

    @classmethod
    def update_draft_credit_note(
        cls,
        db: Session,
        business_id: str,
        credit_note_id: str,
        *,
        customer_id: int | None = None,
        credit_note_date: date | None = None,
        reason: str | None = None,
        currency: str | None = None,
        invoice_id: str | None = None,
        lines_data: list[dict[str, Any]] | None = None,
        updated_by: str,
        actor_role: str,
    ) -> CreditNote:
        """Edit a DRAFT credit note while preserving validated totals and linkage."""
        cn = db.get(CreditNote, credit_note_id)
        if not cn or cn.business_id != business_id:
            raise ReceivablesNotFoundError(f"Credit note '{credit_note_id}' not found.")
        if cn.status != CreditNoteStatus.DRAFT.value:
            raise ReceivablesError(
                f"Only DRAFT credit notes can be edited; current status is '{cn.status}'."
            )

        if customer_id is not None:
            customer = db.get(Customer, customer_id)
            if not customer or customer.business_id != business_id:
                raise ReceivablesNotFoundError(f"Customer {customer_id} does not exist in this business.")
            cn.customer_id = customer_id
        if credit_note_date is not None:
            cn.credit_note_date = credit_note_date
        if reason is not None:
            cn.reason = reason
        if currency is not None:
            cn.currency = currency.upper()
        if invoice_id is not None:
            cn.invoice_id = invoice_id or None

        if lines_data is not None:
            if not lines_data:
                raise ReceivablesError("Credit note must contain at least one line item.")
            returns_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_RETURNS)
            if not returns_acc:
                raise ReceivablesError("Sales Returns account (4120) missing.")
            cn.lines.clear()
            db.flush()
            new_lines = cls._build_credit_note_lines(db, cn.id, returns_acc.id, lines_data)
            cn.lines.extend(new_lines)
            cn.recompute_totals()
            if cn.total_amount <= Decimal("0.0000"):
                raise ReceivablesError("Credit note total amount must be greater than zero.")

        if cn.invoice_id:
            cls._validate_credit_note_invoice_link(
                db, business_id, cn.customer_id, cn.invoice_id, cn.currency, cn.total_amount
            )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=updated_by,
            actor_role=actor_role,
            event_category="CREDIT_NOTE_UPDATE",
            target_entity="CreditNote",
            target_id=cn.id,
            change_summary={
                "credit_note_number": cn.credit_note_number,
                "total_amount": str(cn.total_amount),
                "currency": cn.currency,
            },
            rationale="Updated DRAFT credit note",
        )
        db.flush()
        return cn

    @classmethod
    def cancel_draft_credit_note(
        cls,
        db: Session,
        business_id: str,
        credit_note_id: str,
        *,
        reason: str,
        cancelled_by: str,
        actor_role: str,
    ) -> CreditNote:
        """Cancel a DRAFT credit note without touching the GL."""
        cn = db.get(CreditNote, credit_note_id)
        if not cn or cn.business_id != business_id:
            raise ReceivablesNotFoundError(f"Credit note '{credit_note_id}' not found.")
        if cn.status != CreditNoteStatus.DRAFT.value:
            raise ReceivablesError(f"Only DRAFT credit notes can be cancelled; status is '{cn.status}'.")
        cn.status = CreditNoteStatus.VOIDED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=cancelled_by,
            actor_role=actor_role,
            event_category="CREDIT_NOTE_CANCEL",
            target_entity="CreditNote",
            target_id=cn.id,
            change_summary={"credit_note_number": cn.credit_note_number, "reason": reason},
            rationale=reason,
        )
        db.flush()
        return cn

    @classmethod
    def issue_credit_note(
        cls,
        db: Session,
        business_id: str,
        credit_note_id: str,
        posted_by: str | None = None,
        actor_role: str | None = None,
    ) -> CreditNote:
        """
        Issue a credit note and post to General Ledger:
        Dr Sales Returns and Allowances (4120) for subtotal
        Dr Sales Tax / VAT Output Payable (2210) for tax_amount
        Cr Trade Accounts Receivable (1100) for total_amount
        """
        resolved_actor, resolved_role = LedgerService.resolve_actor_identity(
            actor_id=posted_by,
            actor_role=actor_role,
            default_system_actor="system_receivables_service",
            error_cls=ReceivablesError,
        )
        cn = db.get(CreditNote, credit_note_id)
        if not cn or cn.business_id != business_id:
            raise ReceivablesNotFoundError(f"Credit note '{credit_note_id}' not found.")
        if cn.status != CreditNoteStatus.DRAFT.value:
            raise ReceivablesError(f"Credit note is in '{cn.status}' status, cannot be issued.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            record_created_by=cn.created_by,
            record_description=f"Issue Credit Note {cn.credit_note_number}",
            target_entity="CreditNote",
            target_id=cn.id,
        )

        returns_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_RETURNS)
        tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_PAYABLE)
        ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)

        if not (returns_acc and tax_acc and ar_acc):
            ChartOfAccountsService.seed_default_chart_of_accounts(db, business_id, currency=cn.currency)
            returns_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_RETURNS)
            tax_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_TAX_PAYABLE)
            ar_acc = ChartOfAccountsService.get_account_by_code(db, business_id, cls.ACCOUNT_AR)

        gl_lines = [
            {
                "account_id": returns_acc.id,
                "debit_amount": cn.subtotal,
                "credit_amount": Decimal("0.0000"),
                "description": f"Sales Allowance for {cn.credit_note_number}",
            },
        ]
        if cn.tax_amount > Decimal("0.0000"):
            gl_lines.append({
                "account_id": tax_acc.id,
                "debit_amount": cn.tax_amount,
                "credit_amount": Decimal("0.0000"),
                "description": f"VAT Reversal for {cn.credit_note_number}",
            })
        gl_lines.append({
            "account_id": ar_acc.id,
            "debit_amount": Decimal("0.0000"),
            "credit_amount": cn.total_amount,
            "description": f"AR Reduction for {cn.credit_note_number}",
        })

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=business_id,
            entry_date=cn.credit_note_date,
            accounting_date=cn.credit_note_date,
            description=f"AR Credit Note: {cn.credit_note_number}",
            lines=gl_lines,
            source_type=JournalSourceType.MANUAL.value,
            source_id=f"ar_credit_note_{cn.id}",
            currency=cn.currency,
            created_by=resolved_actor,
        )
        posted_journal = LedgerService.post_entry(
            db=db,
            business_id=business_id,
            entry_id=journal.id,
            posted_by=resolved_actor,
            rationale=f"Issued customer credit note {cn.credit_note_number}: {cn.reason}",
            actor_role=resolved_role,
            is_system_origin=True,
        )

        cn.status = CreditNoteStatus.ISSUED.value
        cn.journal_entry_id = posted_journal.id
        cn.approved_by = resolved_actor
        cn.approved_at = datetime.now(UTC)

        # If linked to an invoice, reduce balance_due and record allocation
        if cn.invoice_id:
            inv = cls._validate_credit_note_invoice_link(
                db, business_id, cn.customer_id, cn.invoice_id, cn.currency, cn.total_amount
            )
            reduction = cn.total_amount
            inv.amount_paid = (inv.amount_paid + reduction).quantize(Decimal("0.0001"))
            inv.balance_due = max(Decimal("0.0000"), inv.balance_due - reduction)
            inv.status = (
                InvoiceStatus.PAID.value
                if inv.balance_due == Decimal("0.0000")
                else InvoiceStatus.PARTIALLY_PAID.value
            )
            cn.allocated_amount = reduction
            cn.status = CreditNoteStatus.APPLIED.value
            db.add(
                CreditNoteAllocation(
                    business_id=business_id,
                    credit_note_id=cn.id,
                    invoice_id=inv.id,
                    allocated_amount=reduction,
                    allocation_date=cn.credit_note_date,
                    allocated_by=resolved_actor,
                    notes=f"Auto-applied to linked invoice {inv.invoice_number} on issuance",
                )
            )

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=resolved_actor,
            actor_role=resolved_role,
            event_category="CREDIT_NOTE_ISSUE",
            target_entity="CreditNote",
            target_id=cn.id,
            change_summary={
                "credit_note_number": cn.credit_note_number,
                "journal_entry_id": posted_journal.id,
                "total_amount": str(cn.total_amount),
                "status": cn.status,
            },
            rationale=f"Issued credit note {cn.credit_note_number}",
        )
        db.flush()
        return cn

    @classmethod
    def apply_credit_note(
        cls,
        db: Session,
        business_id: str,
        credit_note_id: str,
        *,
        allocations: list[dict[str, Any]],
        allocation_date: date,
        applied_by: str,
        actor_role: str,
        notes: str | None = None,
    ) -> CreditNote:
        """Apply an issued credit note against one or more customer invoices."""
        cn = db.get(CreditNote, credit_note_id)
        if not cn or cn.business_id != business_id:
            raise ReceivablesNotFoundError(f"Credit note '{credit_note_id}' not found.")
        if cn.status != CreditNoteStatus.ISSUED.value:
            raise ReceivablesError(
                f"Only ISSUED credit notes with remaining balance can be applied; status is '{cn.status}'."
            )
        if not allocations:
            raise ReceivablesError("At least one invoice allocation must be provided.")

        remaining_credit = (cn.total_amount - cn.allocated_amount).quantize(Decimal("0.0001"))
        if remaining_credit <= Decimal("0.0000"):
            raise ReceivablesError("Credit note has no remaining unapplied balance.")

        total_to_apply = Decimal("0.0000")
        seen_invoices: set[str] = set()
        for item in allocations:
            inv_id = item["invoice_id"]
            if inv_id in seen_invoices:
                raise ReceivablesError(f"Duplicate invoice '{inv_id}' in allocation payload.")
            seen_invoices.add(inv_id)
            amt = Decimal(str(item["amount"])).quantize(Decimal("0.0001"))
            if amt <= Decimal("0.0000"):
                raise ReceivablesError("Allocation amount must be greater than zero.")
            inv = db.get(Invoice, inv_id)
            if not inv or inv.business_id != business_id:
                raise ReceivablesNotFoundError(f"Invoice '{inv_id}' not found.")
            if inv.customer_id != cn.customer_id:
                raise ReceivablesError(f"Invoice '{inv.invoice_number}' belongs to a different customer.")
            if inv.currency.upper() != cn.currency.upper():
                raise ReceivablesError(
                    f"Invoice currency ({inv.currency}) does not match credit note currency ({cn.currency})."
                )
            if inv.status not in (
                InvoiceStatus.ISSUED.value,
                InvoiceStatus.OVERDUE.value,
                InvoiceStatus.PARTIALLY_PAID.value,
            ):
                raise ReceivablesError(f"Invoice '{inv.invoice_number}' in '{inv.status}' status cannot be allocated.")
            if amt > inv.balance_due:
                raise ReceivablesError(
                    f"Allocation ({amt}) exceeds invoice '{inv.invoice_number}' balance due ({inv.balance_due})."
                )
            total_to_apply += amt

        if total_to_apply > remaining_credit:
            raise ReceivablesError(
                f"Total allocation ({total_to_apply}) exceeds remaining credit note balance ({remaining_credit})."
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
                CreditNoteAllocation(
                    business_id=business_id,
                    credit_note_id=cn.id,
                    invoice_id=inv.id,
                    allocated_amount=amt,
                    allocation_date=allocation_date,
                    allocated_by=applied_by,
                    notes=notes,
                )
            )
            applied_details.append({"invoice_id": inv.id, "invoice_number": inv.invoice_number, "amount": str(amt)})

        cn.allocated_amount = (cn.allocated_amount + total_to_apply).quantize(Decimal("0.0001"))
        if cn.allocated_amount >= cn.total_amount:
            cn.status = CreditNoteStatus.APPLIED.value

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=applied_by,
            actor_role=actor_role,
            event_category="CREDIT_NOTE_APPLY",
            target_entity="CreditNote",
            target_id=cn.id,
            change_summary={"allocations": applied_details, "total_applied": str(total_to_apply)},
            rationale=notes or f"Applied credit note {cn.credit_note_number} to invoices",
        )
        db.flush()
        return cn

    @classmethod
    def reverse_issued_credit_note(
        cls,
        db: Session,
        business_id: str,
        credit_note_id: str,
        *,
        reason: str,
        reversed_by: str,
        actor_role: str,
    ) -> CreditNote:
        """Reverse an unapplied ISSUED credit note via balanced GL reversal journal."""
        cn = db.get(CreditNote, credit_note_id)
        if not cn or cn.business_id != business_id:
            raise ReceivablesNotFoundError(f"Credit note '{credit_note_id}' not found.")
        if cn.status != CreditNoteStatus.ISSUED.value:
            raise ReceivablesError(
                f"Only unapplied ISSUED credit notes can be reversed; status is '{cn.status}'."
            )
        if cn.allocated_amount > Decimal("0.0000"):
            raise ReceivablesError("Cannot reverse a credit note that has already been applied to invoices.")
        if not cn.journal_entry_id:
            raise ReceivablesError("Issued credit note has no linked journal entry to reverse.")

        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=reversed_by,
            actor_role=actor_role,
            record_created_by=cn.approved_by or cn.created_by,
            record_description=f"Reverse Credit Note {cn.credit_note_number}",
            target_entity="CreditNote",
            target_id=cn.id,
        )

        _, reversal_entry = LedgerService.reverse_entry(
            db,
            business_id=business_id,
            entry_id=cn.journal_entry_id,
            reversal_date=cn.credit_note_date,
            reason=f"Credit Note {cn.credit_note_number} reversed: {reason}",
            reversed_by=reversed_by,
            actor_role=actor_role,
        )
        cn.status = CreditNoteStatus.VOIDED.value
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=reversed_by,
            actor_role=actor_role,
            event_category="CREDIT_NOTE_REVERSE",
            target_entity="CreditNote",
            target_id=cn.id,
            change_summary={
                "credit_note_number": cn.credit_note_number,
                "original_journal_entry_id": cn.journal_entry_id,
                "reversal_journal_entry_id": reversal_entry.id,
                "reason": reason,
            },
            rationale=reason,
        )
        db.flush()
        return cn

    @classmethod
    def get_customer_statement(
        cls,
        db: Session,
        business_id: str,
        customer_id: int,
        as_of_date: date | None = None,
    ) -> dict[str, Any]:
        """Compile customer accounting statement including invoices, credit notes, and advances."""
        ref_date = as_of_date or date.today()
        customer = db.get(Customer, customer_id)
        if not customer or customer.business_id != business_id:
            raise ReceivablesNotFoundError(f"Customer {customer_id} not found in this business.")

        invoices = db.execute(
            select(Invoice).where(
                and_(
                    Invoice.business_id == business_id,
                    Invoice.customer_id == customer_id,
                    Invoice.invoice_date <= ref_date,
                    Invoice.status.notin_([InvoiceStatus.DRAFT.value, InvoiceStatus.VOIDED.value]),
                )
            ).order_by(Invoice.invoice_date)
        ).scalars().all()

        credit_notes = db.execute(
            select(CreditNote).where(
                and_(
                    CreditNote.business_id == business_id,
                    CreditNote.customer_id == customer_id,
                    CreditNote.credit_note_date <= ref_date,
                    CreditNote.status.in_([CreditNoteStatus.ISSUED.value, CreditNoteStatus.APPLIED.value]),
                )
            ).order_by(CreditNote.credit_note_date)
        ).scalars().all()

        advances = db.execute(
            select(CustomerAdvance).where(
                and_(
                    CustomerAdvance.business_id == business_id,
                    CustomerAdvance.customer_id == customer_id,
                    CustomerAdvance.receipt_date <= ref_date,
                    CustomerAdvance.status.in_([
                        AdvancePrepaymentStatus.POSTED.value,
                        AdvancePrepaymentStatus.PARTIALLY_APPLIED.value,
                        AdvancePrepaymentStatus.APPLIED.value,
                    ]),
                )
            ).order_by(CustomerAdvance.receipt_date)
        ).scalars().all()

        total_invoiced = Decimal("0.0000")
        total_paid = Decimal("0.0000")
        total_outstanding = Decimal("0.0000")

        items = []
        for inv in invoices:
            total_invoiced += inv.total_amount
            total_paid += inv.amount_paid
            total_outstanding += inv.balance_due
            items.append({
                "invoice_id": inv.id,
                "invoice_number": inv.invoice_number,
                "invoice_date": inv.invoice_date.isoformat(),
                "due_date": inv.due_date.isoformat(),
                "total_amount": str(inv.total_amount),
                "amount_paid": str(inv.amount_paid),
                "balance_due": str(inv.balance_due),
                "status": inv.status,
            })

        total_credit_notes = Decimal("0.0000")
        unapplied_credits = Decimal("0.0000")
        cn_items = []
        for cn in credit_notes:
            rem = max(Decimal("0.0000"), cn.total_amount - cn.allocated_amount)
            total_credit_notes += cn.total_amount
            unapplied_credits += rem
            cn_items.append({
                "credit_note_id": cn.id,
                "credit_note_number": cn.credit_note_number,
                "credit_note_date": cn.credit_note_date.isoformat(),
                "total_amount": str(cn.total_amount),
                "allocated_amount": str(cn.allocated_amount),
                "remaining_credit": str(rem),
                "status": cn.status,
            })

        total_advances = Decimal("0.0000")
        unapplied_advances = Decimal("0.0000")
        adv_items = []
        for adv in advances:
            rem = max(Decimal("0.0000"), adv.amount - adv.applied_amount - adv.refunded_amount)
            total_advances += adv.amount
            unapplied_advances += rem
            adv_items.append({
                "advance_id": adv.id,
                "advance_number": adv.advance_number,
                "receipt_date": adv.receipt_date.isoformat(),
                "amount": str(adv.amount),
                "applied_amount": str(adv.applied_amount),
                "refunded_amount": str(adv.refunded_amount),
                "unapplied_balance": str(rem),
                "status": adv.status,
            })

        net_receivable = (total_outstanding - unapplied_credits - unapplied_advances).quantize(Decimal("0.0001"))

        return {
            "customer_id": customer_id,
            "customer_name": customer.name,
            "customer_code": customer.customer_code,
            "as_of_date": ref_date.isoformat(),
            "currency": invoices[0].currency if invoices else "AED",
            "total_invoiced": str(total_invoiced),
            "total_paid": str(total_paid),
            "total_outstanding": str(total_outstanding),
            "total_credit_notes": str(total_credit_notes),
            "unapplied_credits": str(unapplied_credits),
            "total_advances": str(total_advances),
            "unapplied_advances": str(unapplied_advances),
            "net_receivable_balance": str(net_receivable),
            "invoices": items,
            "credit_notes": cn_items,
            "customer_advances": adv_items,
        }

    @classmethod
    def get_ar_aging_report(
        cls,
        db: Session,
        business_id: str,
        as_of_date: date | None = None,
    ) -> dict[str, Any]:
        """
        Compile auditable Accounts Receivable aging schedule partitioned by days past due:
        Current (0-30 days), 31-60 days, 61-90 days, 91+ days.
        """
        ref_date = as_of_date or date.today()

        invoices = db.execute(
            select(Invoice).where(
                and_(
                    Invoice.business_id == business_id,
                    Invoice.status.in_([
                        InvoiceStatus.ISSUED.value,
                        InvoiceStatus.PARTIALLY_PAID.value,
                        InvoiceStatus.OVERDUE.value,
                    ]),
                    Invoice.balance_due > 0,
                    Invoice.invoice_date <= ref_date,
                )
            ).order_by(Invoice.due_date)
        ).scalars().all()

        customer_buckets: dict[int, dict[str, Any]] = {}
        total_current = Decimal("0.0000")
        total_31_60 = Decimal("0.0000")
        total_61_90 = Decimal("0.0000")
        total_91_plus = Decimal("0.0000")

        for inv in invoices:
            cust_id = inv.customer_id
            if cust_id not in customer_buckets:
                cust = db.get(Customer, cust_id)
                customer_buckets[cust_id] = {
                    "customer_id": cust_id,
                    "customer_name": cust.name if cust else "Unknown Customer",
                    "customer_code": cust.customer_code if cust else str(cust_id),
                    "current": Decimal("0.0000"),
                    "days_31_60": Decimal("0.0000"),
                    "days_61_90": Decimal("0.0000"),
                    "days_91_plus": Decimal("0.0000"),
                    "total": Decimal("0.0000"),
                }

            days_overdue = (ref_date - inv.due_date).days
            bal = inv.balance_due

            if days_overdue <= 30:
                customer_buckets[cust_id]["current"] += bal
                total_current += bal
            elif days_overdue <= 60:
                customer_buckets[cust_id]["days_31_60"] += bal
                total_31_60 += bal
            elif days_overdue <= 90:
                customer_buckets[cust_id]["days_61_90"] += bal
                total_61_90 += bal
            else:
                customer_buckets[cust_id]["days_91_plus"] += bal
                total_91_plus += bal

            customer_buckets[cust_id]["total"] += bal

        # Deduct unallocated credit notes (on-account customer credits)
        unallocated_cns = db.execute(
            select(CreditNote).where(
                and_(
                    CreditNote.business_id == business_id,
                    CreditNote.status.in_([CreditNoteStatus.ISSUED.value, CreditNoteStatus.APPLIED.value]),
                    CreditNote.credit_note_date <= ref_date,
                    CreditNote.total_amount > CreditNote.allocated_amount,
                )
            )
        ).scalars().all()

        total_unallocated_cn = Decimal("0.0000")
        for cn in unallocated_cns:
            unalloc = cn.total_amount - cn.allocated_amount
            total_unallocated_cn += unalloc
            cust_id = cn.customer_id
            if cust_id not in customer_buckets:
                cust = db.get(Customer, cust_id)
                customer_buckets[cust_id] = {
                    "customer_id": cust_id,
                    "customer_name": cust.name if cust else "Unknown Customer",
                    "customer_code": cust.customer_code if cust else str(cust_id),
                    "current": Decimal("0.0000"),
                    "days_31_60": Decimal("0.0000"),
                    "days_61_90": Decimal("0.0000"),
                    "days_91_plus": Decimal("0.0000"),
                    "total": Decimal("0.0000"),
                }
            customer_buckets[cust_id]["current"] -= unalloc
            customer_buckets[cust_id]["total"] -= unalloc

        total_net_outstanding = (total_current + total_31_60 + total_61_90 + total_91_plus) - total_unallocated_cn

        rows = []
        for c in customer_buckets.values():
            rows.append({
                "customer_id": c["customer_id"],
                "customer_name": c["customer_name"],
                "customer_code": c["customer_code"],
                "current": str(c["current"]),
                "days_31_60": str(c["days_31_60"]),
                "days_61_90": str(c["days_61_90"]),
                "days_91_plus": str(c["days_91_plus"]),
                "total": str(c["total"]),
            })

        return {
            "business_id": business_id,
            "as_of_date": ref_date.isoformat(),
            "currency": "AED",
            "summary": {
                "current": str(total_current - total_unallocated_cn),
                "days_31_60": str(total_31_60),
                "days_61_90": str(total_61_90),
                "days_91_plus": str(total_91_plus),
                "total_outstanding": str(total_net_outstanding),
                "unallocated_credit_notes": str(total_unallocated_cn),
            },
            "customers": sorted(rows, key=lambda x: Decimal(x["total"]), reverse=True),
        }
