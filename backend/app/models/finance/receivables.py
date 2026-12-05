"""Accounts Receivable (AR) ORM models for NEXUS Finance Brain (Phase 4B).

Implements Sales Invoices, Invoice Lines, Invoice Payments / Receipts,
Credit Notes, and Credit Note Lines with full audit provenance,
double-entry general ledger linkage, and exact decimal arithmetic.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional, TYPE_CHECKING
from uuid import uuid4
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.product import Product
    from app.models.finance.account import Account
    from app.models.finance.journal import JournalEntry


class InvoiceStatus(str, Enum):
    """Enforced lifecycle states for sales invoices."""
    DRAFT = "DRAFT"
    ISSUED = "ISSUED"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
    VOIDED = "VOIDED"


class PaymentTerms(str, Enum):
    """Standard commercial credit settlement terms."""
    DUE_ON_RECEIPT = "DUE_ON_RECEIPT"
    NET_15 = "NET_15"
    NET_30 = "NET_30"
    NET_60 = "NET_60"


class PaymentMethod(str, Enum):
    """Settlement channels for accounting receipts and disbursements."""
    BANK_TRANSFER = "BANK_TRANSFER"
    CASH = "CASH"
    CREDIT_CARD = "CREDIT_CARD"
    CHEQUE = "CHEQUE"


class CreditNoteStatus(str, Enum):
    """Enforced lifecycle states for customer credit notes."""
    DRAFT = "DRAFT"
    ISSUED = "ISSUED"
    APPLIED = "APPLIED"
    REFUNDED = "REFUNDED"
    VOIDED = "VOIDED"


class Invoice(Base, TimestampMixin):
    """
    Accounts Receivable Sales Invoice.
    
    Represents commercial billing to a customer. Posting the invoice
    creates a double-entry general ledger journal (Dr Accounts Receivable,
    Cr Sales Revenue, Cr VAT Output Payable).
    """
    __tablename__ = "finance_invoices"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    invoice_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Unique invoice number e.g. INV-2026-00001"
    )
    invoice_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    payment_terms: Mapped[str] = mapped_column(
        String(32), default=PaymentTerms.NET_30.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=InvoiceStatus.DRAFT.value, index=True, nullable=False
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="AED", nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    amount_paid: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    balance_due: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="Linked general ledger recognition voucher",
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    issued_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    issued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])
    lines: Mapped[List["InvoiceLine"]] = relationship(
        "InvoiceLine",
        back_populates="invoice",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="InvoiceLine.line_number",
    )
    payments: Mapped[List["InvoicePayment"]] = relationship(
        "InvoicePayment",
        back_populates="invoice",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="InvoicePayment.payment_date",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "invoice_number", name="uq_finance_invoices_biz_number"),
        CheckConstraint("subtotal >= 0", name="chk_invoice_subtotal_non_negative"),
        CheckConstraint("total_amount >= 0", name="chk_invoice_total_non_negative"),
        CheckConstraint("amount_paid >= 0", name="chk_invoice_paid_non_negative"),
        CheckConstraint("balance_due >= 0", name="chk_invoice_balance_non_negative"),
        Index("ix_invoices_biz_due_status", "business_id", "due_date", "status"),
    )

    def recompute_totals(self) -> None:
        """Deterministically sum line amounts and update balance_due."""
        sub = Decimal("0.0000")
        tax = Decimal("0.0000")
        for line in self.lines:
            sub += line.subtotal
            tax += line.tax_amount
        self.subtotal = sub.quantize(Decimal("0.0001"))
        self.tax_amount = tax.quantize(Decimal("0.0001"))
        self.total_amount = (self.subtotal - self.discount_amount + self.tax_amount).quantize(Decimal("0.0001"))
        self.balance_due = max(Decimal("0.0000"), (self.total_amount - self.amount_paid).quantize(Decimal("0.0001")))
        if self.balance_due == Decimal("0.0000") and self.total_amount > Decimal("0.0000"):
            self.status = InvoiceStatus.PAID.value
        elif self.amount_paid > Decimal("0.0000"):
            self.status = InvoiceStatus.PARTIALLY_PAID.value


class InvoiceLine(Base, TimestampMixin):
    """
    Individual billable line item within an Invoice.
    """
    __tablename__ = "finance_invoice_lines"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    invoice_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_invoices.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("1.0000"), nullable=False
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0.0500"), nullable=False, doc="VAT rate (e.g. 0.05 for 5%)"
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        doc="Revenue account linked to this line (e.g. 4010)",
    )

    # Relationships
    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="lines")
    account: Mapped["Account"] = relationship("Account")

    __table_args__ = (
        UniqueConstraint("invoice_id", "line_number", name="uq_finance_invoice_lines_seq"),
        CheckConstraint("quantity > 0", name="chk_invoice_line_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="chk_invoice_line_price_non_negative"),
    )

    def calculate_amounts(self) -> None:
        """Compute exact subtotal, tax, and line total."""
        self.subtotal = (self.quantity * self.unit_price).quantize(Decimal("0.0001"))
        self.tax_amount = (self.subtotal * self.tax_rate).quantize(Decimal("0.0001"))
        self.total_amount = (self.subtotal + self.tax_amount).quantize(Decimal("0.0001"))


class InvoicePayment(Base, TimestampMixin):
    """
    Payment / Receipt transaction allocated against an Invoice.
    """
    __tablename__ = "finance_invoice_payments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    invoice_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_invoices.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    payment_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Unique receipt voucher reference e.g. RCP-2026-00001"
    )
    payment_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    payment_method: Mapped[str] = mapped_column(
        String(32), default=PaymentMethod.BANK_TRANSFER.value, nullable=False
    )
    reference: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default="POSTED", nullable=False
    )
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="Linked general ledger payment voucher (Dr Cash/Bank, Cr Accounts Receivable)",
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    verified_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    # Relationships
    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="payments")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])

    __table_args__ = (
        UniqueConstraint("business_id", "payment_number", name="uq_finance_invoice_payments_biz_num"),
        CheckConstraint("amount > 0", name="chk_invoice_payment_amount_positive"),
    )


class CreditNote(Base, TimestampMixin):
    """
    Accounts Receivable Credit Note.
    
    Issued to reverse revenue and receivables for returns or discounts.
    Posting creates: Dr Sales Returns & Allowances (4120), Dr VAT Output Payable (2210),
    Cr Accounts Receivable (1100).
    """
    __tablename__ = "finance_credit_notes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    invoice_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_invoices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    credit_note_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Voucher e.g. CN-2026-00001"
    )
    credit_note_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=CreditNoteStatus.DRAFT.value, index=True, nullable=False
    )
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    allocated_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer")
    invoice: Mapped[Optional["Invoice"]] = relationship("Invoice")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])
    lines: Mapped[List["CreditNoteLine"]] = relationship(
        "CreditNoteLine",
        back_populates="credit_note",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CreditNoteLine.line_number",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "credit_note_number", name="uq_finance_credit_notes_biz_num"),
        CheckConstraint("total_amount >= 0", name="chk_credit_note_total_non_negative"),
        CheckConstraint("allocated_amount >= 0", name="chk_credit_note_allocated_non_negative"),
    )

    def recompute_totals(self) -> None:
        """Deterministically sum line items."""
        sub = Decimal("0.0000")
        tax = Decimal("0.0000")
        for line in self.lines:
            sub += line.subtotal
            tax += line.tax_amount
        self.subtotal = sub.quantize(Decimal("0.0001"))
        self.tax_amount = tax.quantize(Decimal("0.0001"))
        self.total_amount = (self.subtotal + self.tax_amount).quantize(Decimal("0.0001"))


class CreditNoteLine(Base, TimestampMixin):
    """
    Line item within an Accounts Receivable Credit Note.
    """
    __tablename__ = "finance_credit_note_lines"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    credit_note_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_credit_notes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("1.0000"), nullable=False
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0.0500"), nullable=False
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        doc="Contra-revenue account (e.g. 4120 Sales Returns)",
    )

    credit_note: Mapped["CreditNote"] = relationship("CreditNote", back_populates="lines")
    account: Mapped["Account"] = relationship("Account")

    __table_args__ = (
        UniqueConstraint("credit_note_id", "line_number", name="uq_finance_credit_note_lines_seq"),
        CheckConstraint("quantity > 0", name="chk_cn_line_qty_positive"),
        CheckConstraint("unit_price >= 0", name="chk_cn_line_price_non_negative"),
    )

    def calculate_amounts(self) -> None:
        self.subtotal = (self.quantity * self.unit_price).quantize(Decimal("0.0001"))
        self.tax_amount = (self.subtotal * self.tax_rate).quantize(Decimal("0.0001"))
        self.total_amount = (self.subtotal + self.tax_amount).quantize(Decimal("0.0001"))
