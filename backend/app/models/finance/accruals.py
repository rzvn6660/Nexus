"""Accruals and Prepayments Schedule ORM models (Workstream 1C)."""

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class AccrualPrepaymentSchedule(Base, TimestampMixin):
    """Master schedule for period-end accruals and prepaid expense amortizations."""

    __tablename__ = "finance_accrual_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    schedule_type: Mapped[str] = mapped_column(String(32), nullable=False)  # ACCRUAL | PREPAYMENT
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    recognized_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    periods_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    pl_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    bs_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    evidence_reference: Mapped[str] = mapped_column(String(512), nullable=False)

    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("total_amount > 0", name="chk_accrual_sched_positive_amt"),
        CheckConstraint("periods_count >= 1", name="chk_accrual_sched_periods_min"),
    )


class AccrualScheduleLine(Base, TimestampMixin):
    """Individual period recognition (and optional T+1 reversal) line."""

    __tablename__ = "finance_accrual_schedule_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    schedule_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accrual_schedules.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    recognition_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    reversal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", index=True, nullable=False)
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    reversal_journal_entry_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_journal_entries.id", ondelete="SET NULL"), nullable=True, unique=True
    )

    __table_args__ = (
        UniqueConstraint("schedule_id", "period_number", name="uq_accrual_line_sched_period"),
        CheckConstraint("amount > 0", name="chk_accrual_line_positive_amt"),
    )
