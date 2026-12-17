"""WP-16 Finance Operations ORM models: Credit Note Allocations, Customer Advances, Vendor Prepayments."""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.finance.payables import Supplier


class AdvancePrepaymentStatus(str, Enum):
    """Lifecycle states for customer advances and vendor prepayments."""

    DRAFT = "DRAFT"
    POSTED = "POSTED"
    PARTIALLY_APPLIED = "PARTIALLY_APPLIED"
    APPLIED = "APPLIED"
    REFUNDED = "REFUNDED"
    VOIDED = "VOIDED"


class CreditNoteAllocation(Base, TimestampMixin):
    """Tracks application of an issued customer credit note against one or more invoices."""

    __tablename__ = "finance_credit_note_allocations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    credit_note_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_credit_notes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    invoice_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_invoices.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    allocation_date: Mapped[date] = mapped_column(Date, nullable=False)
    allocated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_fin_cn_alloc_biz_cn", "business_id", "credit_note_id"),
        Index("ix_fin_cn_alloc_biz_inv", "business_id", "invoice_id"),
    )


class CustomerAdvance(Base, TimestampMixin):
    """Customer advance receipt (liability, not revenue) applied later to customer invoices."""

    __tablename__ = "finance_customer_advances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    advance_number: Mapped[str] = mapped_column(String(64), nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(32), default="BANK_TRANSFER", nullable=False)
    bank_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    applied_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    refunded_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=AdvancePrepaymentStatus.DRAFT.value, index=True, nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    refund_journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    customer: Mapped["Customer"] = relationship("Customer")
    allocations: Mapped[list["CustomerAdvanceAllocation"]] = relationship(
        "CustomerAdvanceAllocation",
        back_populates="advance",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "advance_number", name="uq_fin_cust_advance_biz_num"),
        Index("ix_fin_cust_adv_biz_cust_status", "business_id", "customer_id", "status"),
    )


class CustomerAdvanceAllocation(Base, TimestampMixin):
    """Tracks application of a posted customer advance to an eligible customer invoice."""

    __tablename__ = "finance_customer_advance_allocations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    customer_advance_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_customer_advances.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    invoice_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_invoices.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    allocation_date: Mapped[date] = mapped_column(Date, nullable=False)
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    allocated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    advance: Mapped["CustomerAdvance"] = relationship(
        "CustomerAdvance", back_populates="allocations"
    )


class VendorPrepayment(Base, TimestampMixin):
    """Vendor prepayment (asset, not expense) applied later to supplier vendor bills."""

    __tablename__ = "finance_vendor_prepayments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    supplier_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_suppliers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    prepayment_number: Mapped[str] = mapped_column(String(64), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(32), default="BANK_TRANSFER", nullable=False)
    bank_account_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    applied_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    refunded_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=AdvancePrepaymentStatus.DRAFT.value, index=True, nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    refund_journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    supplier: Mapped["Supplier"] = relationship("Supplier")
    allocations: Mapped[list["VendorPrepaymentAllocation"]] = relationship(
        "VendorPrepaymentAllocation",
        back_populates="prepayment",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "prepayment_number", name="uq_fin_vendor_prepay_biz_num"),
        Index("ix_fin_vendor_prepay_biz_sup_status", "business_id", "supplier_id", "status"),
    )


class VendorPrepaymentAllocation(Base, TimestampMixin):
    """Tracks application of a posted vendor prepayment to an eligible vendor bill."""

    __tablename__ = "finance_vendor_prepayment_allocations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    vendor_prepayment_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_vendor_prepayments.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    bill_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_vendor_bills.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    allocation_date: Mapped[date] = mapped_column(Date, nullable=False)
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    allocated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    prepayment: Mapped["VendorPrepayment"] = relationship(
        "VendorPrepayment", back_populates="allocations"
    )
