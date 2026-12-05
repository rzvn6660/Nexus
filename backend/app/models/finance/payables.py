"""Accounts Payable (AP) and Supplier ORM models for NEXUS Finance Brain (Phase 4B).

Implements Suppliers, Vendor Bills, Bill Lines, Bill Payments / Disbursements,
and Supplier Credit Notes with duplicate invoice detection, general ledger linkage,
and exact decimal arithmetic.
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
    from app.models.finance.account import Account
    from app.models.finance.journal import JournalEntry


class BillStatus(str, Enum):
    """Enforced lifecycle states for vendor bills."""
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    DISPUTED = "DISPUTED"
    VOIDED = "VOIDED"


class Supplier(Base, TimestampMixin):
    """
    Vendor / Supplier entity representing trade creditors.
    """
    __tablename__ = "finance_suppliers"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    supplier_code: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False, doc="Unique supplier code within tenant e.g. SUP-001"
    )
    supplier_name: Mapped[str] = mapped_column(
        String(255), nullable=False, doc="Company or trading legal name"
    )
    tax_id: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="Tax Registration Number (TRN) / VAT ID"
    )
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    payment_terms: Mapped[str] = mapped_column(
        String(32), default="NET_30", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )

    # Relationships
    bills: Mapped[List["VendorBill"]] = relationship(
        "VendorBill", back_populates="supplier", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "supplier_code", name="uq_finance_suppliers_biz_code"),
        Index("ix_finance_suppliers_biz_active", "business_id", "is_active"),
    )


class VendorBill(Base, TimestampMixin):
    """
    Accounts Payable Vendor Bill.
    
    Represents an obligation to pay a supplier. Posting generates:
    Dr Expense / Asset Account, Dr VAT Input Recoverable (2220),
    Cr Trade Accounts Payable (2010).
    """
    __tablename__ = "finance_vendor_bills"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_suppliers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    bill_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Vendor's invoice number"
    )
    bill_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    payment_terms: Mapped[str] = mapped_column(
        String(32), default="NET_30", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=BillStatus.DRAFT.value, index=True, nullable=False
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="AED", nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(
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
    expense_category: Mapped[str] = mapped_column(
        String(128), default="General Supplies and Administration", nullable=False
    )
    tax_jurisdiction: Mapped[str] = mapped_column(
        String(32), default="AE", nullable=False
    )
    tax_policy_reference: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_tax_recoverable: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    document_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        doc="Linked general ledger bill voucher",
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    # Relationships
    supplier: Mapped["Supplier"] = relationship("Supplier", back_populates="bills")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])
    lines: Mapped[List["VendorBillLine"]] = relationship(
        "VendorBillLine",
        back_populates="bill",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="VendorBillLine.line_number",
    )
    payments: Mapped[List["BillPayment"]] = relationship(
        "BillPayment",
        back_populates="bill",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="BillPayment.payment_date",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "supplier_id", "bill_number", name="uq_finance_vendor_bill_ref"),
        CheckConstraint("subtotal >= 0", name="chk_bill_subtotal_non_negative"),
        CheckConstraint("total_amount >= 0", name="chk_bill_total_non_negative"),
        CheckConstraint("amount_paid >= 0", name="chk_bill_paid_non_negative"),
        CheckConstraint("balance_due >= 0", name="chk_bill_balance_non_negative"),
        Index("ix_vendor_bills_biz_due_status", "business_id", "due_date", "status"),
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
        self.total_amount = (self.subtotal + self.tax_amount).quantize(Decimal("0.0001"))
        self.balance_due = max(Decimal("0.0000"), (self.total_amount - self.amount_paid).quantize(Decimal("0.0001")))
        if self.balance_due == Decimal("0.0000") and self.total_amount > Decimal("0.0000"):
            self.status = BillStatus.PAID.value
        elif self.amount_paid > Decimal("0.0000"):
            self.status = BillStatus.PARTIALLY_PAID.value


class VendorBillLine(Base, TimestampMixin):
    """
    Individual expense or asset line item within a Vendor Bill.
    """
    __tablename__ = "finance_bill_lines"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    bill_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_vendor_bills.id", ondelete="CASCADE"),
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
        doc="Expense or asset account being charged (e.g. 6010-6060, 1210, 1500)",
    )

    # Relationships
    bill: Mapped["VendorBill"] = relationship("VendorBill", back_populates="lines")
    account: Mapped["Account"] = relationship("Account")

    __table_args__ = (
        UniqueConstraint("bill_id", "line_number", name="uq_finance_bill_lines_seq"),
        CheckConstraint("quantity > 0", name="chk_bill_line_qty_positive"),
        CheckConstraint("unit_price >= 0", name="chk_bill_line_price_non_negative"),
    )

    def calculate_amounts(self) -> None:
        self.subtotal = (self.quantity * self.unit_price).quantize(Decimal("0.0001"))
        self.tax_amount = (self.subtotal * self.tax_rate).quantize(Decimal("0.0001"))
        self.total_amount = (self.subtotal + self.tax_amount).quantize(Decimal("0.0001"))


class BillPayment(Base, TimestampMixin):
    """
    Payment / Settlement transaction allocated against a Vendor Bill.
    """
    __tablename__ = "finance_bill_payments"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    bill_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_vendor_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    payment_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="Unique payment voucher reference e.g. PAY-2026-00001"
    )
    payment_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    payment_method: Mapped[str] = mapped_column(
        String(32), default="BANK_TRANSFER", nullable=False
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
        doc="Linked general ledger settlement voucher (Dr Trade Accounts Payable, Cr Operating Bank)",
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    authorized_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    authorized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    # Relationships
    bill: Mapped["VendorBill"] = relationship("VendorBill", back_populates="payments")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])

    __table_args__ = (
        UniqueConstraint("business_id", "payment_number", name="uq_finance_bill_payments_biz_num"),
        CheckConstraint("amount > 0", name="chk_bill_payment_amount_positive"),
    )


class SupplierCreditNote(Base, TimestampMixin):
    """
    Accounts Payable Supplier Credit Note.
    
    Issued by a supplier to reduce an outstanding obligation or record purchase returns.
    Posting creates: Dr Accounts Payable (2010), Cr Expense/Purchases, Cr VAT Input Recoverable (2220).
    """
    __tablename__ = "finance_supplier_credit_notes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_suppliers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    bill_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_vendor_bills.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    credit_note_number: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False
    )
    credit_note_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="DRAFT", index=True, nullable=False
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

    supplier: Mapped["Supplier"] = relationship("Supplier")
    bill: Mapped[Optional["VendorBill"]] = relationship("VendorBill")
    journal_entry: Mapped[Optional["JournalEntry"]] = relationship("JournalEntry", foreign_keys=[journal_entry_id])

    __table_args__ = (
        UniqueConstraint("business_id", "supplier_id", "credit_note_number", name="uq_finance_sup_cn_ref"),
        CheckConstraint("total_amount >= 0", name="chk_sup_cn_total_non_negative"),
        CheckConstraint("allocated_amount >= 0", name="chk_sup_cn_allocated_non_negative"),
    )
