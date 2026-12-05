"""Accounting Period Service for NEXUS Finance Brain (Phase 4A).

Enforces fiscal period calendar boundaries, open/closed controls, and posting date validation.
"""

from datetime import date, datetime, timezone
from typing import List, Optional
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.models.finance.period import AccountingPeriod


class PeriodError(Exception):
    """Base error for accounting period violations."""
    pass


class PeriodClosedError(PeriodError):
    """Raised when attempting to post into a closed accounting period."""
    pass


class AccountingPeriodService:
    """
    Manages fiscal calendar periods and posting authorization.
    """

    @classmethod
    def create_period(
        cls,
        db: Session,
        business_id: str,
        period_code: str,
        period_name: str,
        start_date: date,
        end_date: date,
    ) -> AccountingPeriod:
        """Create a new open accounting period with validation."""
        if start_date > end_date:
            raise PeriodError(f"Start date {start_date} cannot be after end date {end_date}.")

        existing = db.execute(
            select(AccountingPeriod).where(
                and_(
                    AccountingPeriod.business_id == business_id,
                    AccountingPeriod.period_code == period_code.strip(),
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise PeriodError(f"Period '{period_code}' already exists for business '{business_id}'.")

        period = AccountingPeriod(
            business_id=business_id,
            period_code=period_code.strip(),
            period_name=period_name.strip(),
            start_date=start_date,
            end_date=end_date,
            is_closed=False,
        )
        db.add(period)
        db.flush()
        return period

    @classmethod
    def get_period_by_code(cls, db: Session, business_id: str, period_code: str) -> Optional[AccountingPeriod]:
        """Fetch a period by code."""
        return db.execute(
            select(AccountingPeriod).where(
                and_(
                    AccountingPeriod.business_id == business_id,
                    AccountingPeriod.period_code == period_code.strip(),
                )
            )
        ).scalar_one_or_none()

    @classmethod
    def get_period_by_id(cls, db: Session, business_id: str, period_id: str) -> Optional[AccountingPeriod]:
        """Fetch a period by ID with business isolation."""
        return db.execute(
            select(AccountingPeriod).where(
                and_(
                    AccountingPeriod.id == period_id,
                    AccountingPeriod.business_id == business_id,
                )
            )
        ).scalar_one_or_none()

    @classmethod
    def find_period_for_date(cls, db: Session, business_id: str, target_date: date) -> Optional[AccountingPeriod]:
        """Find the accounting period containing target_date."""
        return db.execute(
            select(AccountingPeriod).where(
                and_(
                    AccountingPeriod.business_id == business_id,
                    AccountingPeriod.start_date <= target_date,
                    AccountingPeriod.end_date >= target_date,
                )
            )
        ).scalars().first()

    @classmethod
    def get_or_create_monthly_period(cls, db: Session, business_id: str, target_date: date) -> AccountingPeriod:
        """Find period for target_date or automatically provision the standard monthly period."""
        period = cls.find_period_for_date(db, business_id, target_date)
        if period:
            return period

        # Provision standard month e.g. "2026-05"
        year = target_date.year
        month = target_date.month
        import calendar
        _, last_day = calendar.monthrange(year, month)
        
        start = date(year, month, 1)
        end = date(year, month, last_day)
        period_code = f"{year:04d}-{month:02d}"
        period_name = f"{calendar.month_name[month]} {year:04d}"

        return cls.create_period(
            db=db,
            business_id=business_id,
            period_code=period_code,
            period_name=period_name,
            start_date=start,
            end_date=end,
        )

    @classmethod
    def validate_posting_date(cls, db: Session, business_id: str, accounting_date: date) -> AccountingPeriod:
        """
        Validate that accounting_date falls within an OPEN accounting period.
        Raises PeriodClosedError if period is closed.
        """
        period = cls.get_or_create_monthly_period(db, business_id, accounting_date)
        if period.is_closed:
            raise PeriodClosedError(
                f"Accounting period '{period.period_code}' ({period.start_date} to {period.end_date}) is CLOSED. "
                f"Posting on {accounting_date} is prohibited."
            )
        return period

    @classmethod
    def close_period(cls, db: Session, business_id: str, period_id: str, closed_by: Optional[str] = None) -> AccountingPeriod:
        """Close an accounting period, locking it against further journal posting."""
        period = cls.get_period_by_id(db, business_id, period_id)
        if not period:
            raise PeriodError(f"Period '{period_id}' not found in business '{business_id}'.")
        if period.is_closed:
            return period

        period.is_closed = True
        period.closed_at = datetime.now(timezone.utc)
        period.closed_by = closed_by
        db.flush()
        return period

    @classmethod
    def reopen_period(cls, db: Session, business_id: str, period_id: str) -> AccountingPeriod:
        """Reopen a closed accounting period (restricted administrative override)."""
        period = cls.get_period_by_id(db, business_id, period_id)
        if not period:
            raise PeriodError(f"Period '{period_id}' not found in business '{business_id}'.")

        period.is_closed = False
        period.closed_at = None
        period.closed_by = None
        db.flush()
        return period

    @classmethod
    def list_periods(cls, db: Session, business_id: str) -> List[AccountingPeriod]:
        """List all periods for a business sorted chronologically."""
        return list(
            db.execute(
                select(AccountingPeriod)
                .where(AccountingPeriod.business_id == business_id)
                .order_by(AccountingPeriod.start_date)
            ).scalars().all()
        )
