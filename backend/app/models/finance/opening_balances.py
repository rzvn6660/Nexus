"""Opening Balances ORM models for NEXUS Finance Brain (R5)."""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.finance.account import Account
    from app.models.finance.period import AccountingPeriod


class OpeningBalanceStatus(str, Enum):
    """Enforced Maker/Checker lifecycle states for opening balance batches."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    POSTED = "POSTED"
    REJECTED = "REJECTED"


class OpeningBalanceBatch(Base, TimestampMixin):
    """Opening balance batch header governed by R1 Maker/Checker & single posting."""

    __tablename__ = "finance_opening_balance_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    period_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounting_periods.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    opening_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=OpeningBalanceStatus.DRAFT.value, index=True, nullable=False
    )
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    total_debits: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    total_credits: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )

    # Actor attribution (created_by stays NULL if historical attribution is unknown)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    posted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )

    lines: Mapped[list["OpeningBalanceLine"]] = relationship(
        "OpeningBalanceLine",
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    period: Mapped["AccountingPeriod"] = relationship("AccountingPeriod")

    __table_args__ = (
        Index("ix_ob_batches_biz_status", "business_id", "status"),
    )


class OpeningBalanceLine(Base, TimestampMixin):
    """Account-level opening debit/credit entry inside an opening balance batch."""

    __tablename__ = "finance_opening_balance_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    batch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_opening_balance_batches.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    account_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    debit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)

    batch: Mapped["OpeningBalanceBatch"] = relationship("OpeningBalanceBatch", back_populates="lines")
    account: Mapped["Account"] = relationship("Account")

    __table_args__ = (
        CheckConstraint(
            "(debit_amount >= 0 AND credit_amount >= 0) AND NOT (debit_amount > 0 AND credit_amount > 0)",
            name="chk_ob_line_single_sided_non_negative",
        ),
    )
