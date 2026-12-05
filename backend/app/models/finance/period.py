"""Accounting Period ORM model for NEXUS Finance Brain (Phase 4A).

Establishes fiscal calendar boundaries, open/closed states, and controls
over retrospective general ledger posting.
"""

from datetime import date, datetime
from typing import Optional
from uuid import uuid4
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class AccountingPeriod(Base, TimestampMixin):
    """
    Fiscal accounting period (monthly, quarterly, or annual).
    
    Posting into a closed accounting period is blocked by ledger controls
    to prevent retroactive alterations of certified financial statements.
    """
    __tablename__ = "finance_accounting_periods"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    period_code: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False, doc="Unique identifier e.g. 2026-01, 2026-Q1"
    )
    period_name: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="Descriptive name e.g. January 2026"
    )
    start_date: Mapped[date] = mapped_column(
        Date, nullable=False, doc="First calendar day of accounting period"
    )
    end_date: Mapped[date] = mapped_column(
        Date, nullable=False, doc="Final calendar day of accounting period"
    )
    is_closed: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, doc="True if closed; locks posting"
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="Timestamp when period was closed"
    )
    closed_by: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, doc="User ID who authorized period close"
    )
    created_by: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="User ID who configured the period"
    )
    reopened_by: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="Owner ID who authorized period reopen"
    )
    reopened_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, doc="Timestamp when period was reopened"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "period_code", name="uq_finance_periods_code_per_business"),
        CheckConstraint("start_date <= end_date", name="chk_finance_period_date_range"),
        Index("ix_finance_periods_biz_dates", "business_id", "start_date", "end_date"),
    )

    @property
    def tenant_id(self) -> str:
        return self.business_id

    def contains_date(self, target_date: date) -> bool:
        """Return True if target_date falls within this period's date boundary."""
        return self.start_date <= target_date <= self.end_date

    def __repr__(self) -> str:
        status = "CLOSED" if self.is_closed else "OPEN"
        return f"<AccountingPeriod(code='{self.period_code}', {self.start_date} to {self.end_date}, status={status})>"
