"""Trial Balance Service for NEXUS Finance Brain (Phase 4A).

Calculates deterministic trial balance reports, groups by general ledger account,
validates fundamental mathematical debit-credit equality, and filters by date or period.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.models.finance.account import Account, NormalBalance
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
)


class TrialBalanceLineItem(BaseModel):
    account_id: str
    account_code: str
    account_name: str
    account_type: str
    normal_balance: str
    debit_total: Decimal
    credit_total: Decimal
    net_debit: Decimal
    net_credit: Decimal


class TrialBalanceReport(BaseModel):
    business_id: str
    as_of_date: Optional[date] = None
    period_id: Optional[str] = None
    currency: str = "AED"
    is_balanced: bool
    total_debits: Decimal
    total_credits: Decimal
    imbalance_variance: Decimal
    line_items: List[TrialBalanceLineItem] = Field(default_factory=list)


class TrialBalanceService:
    """
    Deterministic trial balance calculation service.
    """

    @classmethod
    def generate_trial_balance(
        cls,
        db: Session,
        business_id: str,
        as_of_date: Optional[date] = None,
        start_date: Optional[date] = None,
        period_id: Optional[str] = None,
        currency: str = "AED",
    ) -> TrialBalanceReport:
        """
        Aggregate all posted journal lines to compute the trial balance.
        Excludes DRAFT and VALIDATED vouchers.
        """
        # Query posted and reversed journal entries
        valid_statuses = [
            JournalEntryStatus.POSTED.value,
            JournalEntryStatus.REVERSED.value,
        ]

        query = (
            select(
                Account.id.label("account_id"),
                Account.account_code,
                Account.account_name,
                Account.account_type,
                Account.normal_balance,
                func.coalesce(func.sum(JournalLine.debit_amount), Decimal("0.0000")).label("debit_total"),
                func.coalesce(func.sum(JournalLine.credit_amount), Decimal("0.0000")).label("credit_total"),
            )
            .join(Account, JournalLine.account_id == Account.id)
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                and_(
                    JournalLine.business_id == business_id,
                    JournalEntry.status.in_(valid_statuses),
                )
            )
        )

        if as_of_date:
            query = query.where(JournalEntry.accounting_date <= as_of_date)
        if start_date:
            query = query.where(JournalEntry.accounting_date >= start_date)
        if period_id:
            query = query.where(JournalEntry.period_id == period_id)

        query = query.group_by(
            Account.id,
            Account.account_code,
            Account.account_name,
            Account.account_type,
            Account.normal_balance,
        ).order_by(Account.account_code)

        results = db.execute(query).all()

        line_items: List[TrialBalanceLineItem] = []
        overall_debits = Decimal("0.0000")
        overall_credits = Decimal("0.0000")

        for row in results:
            dr = Decimal(str(row.debit_total)).quantize(Decimal("0.0001"))
            cr = Decimal(str(row.credit_total)).quantize(Decimal("0.0001"))
            overall_debits += dr
            overall_credits += cr

            # Calculate net balance based on normal balance polarity
            net_diff = dr - cr
            if net_diff > Decimal("0.0000"):
                net_dr = net_diff
                net_cr = Decimal("0.0000")
            elif net_diff < Decimal("0.0000"):
                net_dr = Decimal("0.0000")
                net_cr = abs(net_diff)
            else:
                net_dr = Decimal("0.0000")
                net_cr = Decimal("0.0000")

            line_items.append(
                TrialBalanceLineItem(
                    account_id=row.account_id,
                    account_code=row.account_code,
                    account_name=row.account_name,
                    account_type=row.account_type,
                    normal_balance=row.normal_balance,
                    debit_total=dr,
                    credit_total=cr,
                    net_debit=net_dr,
                    net_credit=net_cr,
                )
            )

        variance = abs(overall_debits - overall_credits)
        is_balanced = variance <= Decimal("0.0001")

        return TrialBalanceReport(
            business_id=business_id,
            as_of_date=as_of_date,
            period_id=period_id,
            currency=currency,
            is_balanced=is_balanced,
            total_debits=overall_debits,
            total_credits=overall_credits,
            imbalance_variance=variance,
            line_items=line_items,
        )
