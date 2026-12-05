"""Expense ORM model tracking operational overhead and business expenditures."""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, TimestampMixin


class Expense(Base, TimestampMixin):
    """
    Represents an operational expense incurred by the business.
    
    Includes category classification (Rent, Payroll, Logistics, Utilities, Marketing),
    recurrence status, and exact monetary amount.
    """

    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    business_id: Mapped[str | None] = mapped_column(
        String(36), index=True, nullable=True, doc="Tenant business ownership"
    )
    expense_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    category: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False, doc="Category: Rent, Utilities, Payroll, Marketing, Logistics, Supplies"
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, doc="Monetary cost incurred in currency units"
    )
    recurring: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, doc="True if predictable recurring operational overhead"
    )
    status: Mapped[str] = mapped_column(
        String(32), default="DRAFT", server_default="POSTED", nullable=False, index=True
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), server_default="0.0000", nullable=False
    )
    tax_jurisdiction: Mapped[str] = mapped_column(
        String(32), default="AE", server_default="AE", nullable=False
    )
    tax_policy_reference: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_tax_recoverable: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    payment_method: Mapped[str] = mapped_column(
        String(32), default="BANK_TRANSFER", server_default="BANK_TRANSFER", nullable=False
    )
    document_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    journal_entry_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    __table_args__ = (
        CheckConstraint("amount >= 0", name="chk_expense_amount_non_negative"),
        Index("ix_expenses_category_date", "category", "expense_date"),
    )

    def __repr__(self) -> str:
        return f"<Expense(id={self.id}, date={self.expense_date}, category='{self.category}', amount={self.amount})>"
