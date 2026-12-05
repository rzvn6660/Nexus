"""Forecast-Versus-Actual (FvA) Management Service (Phase 4D).

Implements comprehensive tracking and variance analysis:
- Budget vs. Actual
- 13-week Cash Forecast vs. Realized Cash Movements
- Revenue & Expense Forecast vs. Posted GL Actuals
- Period-by-period absolute and percentage variances
- Favorable / Unfavorable categorization
- Material variance explanation generation
- Immutable forecast preservation and revision history
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.models.finance.account import Account, AccountType
from app.models.finance.journal import JournalEntry, JournalLine, JournalEntryStatus
from app.models.finance.intelligence import (
    FinancialBudget,
    FinancialBudgetLine,
    FinancialForecast,
    FinancialForecastItem,
)
from app.models.finance.governance import (
    FinanceForecastActualVariance,
    FinanceForecastRevision,
)


class ForecastTrackingError(Exception):
    """Domain error during forecast reconciliation or revision."""
    pass


class ForecastTrackingService:
    """Service reconciling financial projections against posted ledger actuals."""

    MATERIALITY_PCT_THRESHOLD = Decimal("10.00")    # 10% variance threshold
    MATERIALITY_ABS_THRESHOLD = Decimal("5000.00")   # AED 5,000 threshold

    @classmethod
    def reconcile_forecast_against_actuals(
        cls,
        db: Session,
        business_id: str,
        forecast_id: str,
        persist: bool = True,
    ) -> List[FinanceForecastActualVariance]:
        """Compare periodic forecast items against realized posted ledger actuals for the forecast periods."""
        forecast = db.execute(
            select(FinancialForecast).where(
                FinancialForecast.id == forecast_id,
                FinancialForecast.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not forecast:
            raise ForecastTrackingError(f"Forecast '{forecast_id}' not found for business '{business_id}'.")

        variances: List[FinanceForecastActualVariance] = []

        # Iterate over forecast items
        for item in forecast.items:
            # Query realized posted GL movements for this period and category
            actual_amt = cls._compute_actual_for_category(
                db=db,
                business_id=business_id,
                category=item.category,
                period_start=item.period_start,
                period_end=item.period_end,
            )

            forecast_amt = item.expected_amount
            diff = actual_amt - forecast_amt

            # Favorable classification depends on category type
            is_inflow_or_rev = item.category in ("INFLOW_COLLECTIONS", "REVENUE", "CASH_INFLOW")
            if is_inflow_or_rev:
                # For revenue / cash inflow: higher actual is favorable
                is_fav = diff >= Decimal("0.0000")
            else:
                # For expenses / cash outflows / COGS: lower actual is favorable
                is_fav = diff <= Decimal("0.0000")

            # Variance percentage (safely handles zero forecast)
            var_pct: Optional[Decimal] = None
            if forecast_amt != Decimal("0.0000"):
                var_pct = ((diff / abs(forecast_amt)) * Decimal("100.00")).quantize(Decimal("0.01"))

            # Check materiality threshold
            mat_exceeded = False
            if abs(diff) >= cls.MATERIALITY_ABS_THRESHOLD:
                mat_exceeded = True
            elif var_pct is not None and abs(var_pct) >= cls.MATERIALITY_PCT_THRESHOLD:
                mat_exceeded = True

            explanation = None
            if mat_exceeded:
                explanation = cls._generate_variance_explanation(
                    category=item.category,
                    forecast_amt=forecast_amt,
                    actual_amt=actual_amt,
                    diff=diff,
                    is_fav=is_fav,
                )

            variance_rec = FinanceForecastActualVariance(
                id=str(uuid4()),
                business_id=business_id,
                forecast_id=forecast.id,
                forecast_item_id=item.id,
                period_start=item.period_start,
                period_end=item.period_end,
                category=item.category,
                forecast_amount=forecast_amt,
                actual_amount=actual_amt,
                variance_amount=diff,
                variance_percent=var_pct,
                is_favorable=is_fav,
                materiality_threshold_exceeded=mat_exceeded,
                explanation=explanation,
                currency="AED",
            )
            if persist:
                db.add(variance_rec)
            variances.append(variance_rec)

        if persist:
            db.flush()
        return variances

    @classmethod
    def _compute_actual_for_category(
        cls,
        db: Session,
        business_id: str,
        category: str,
        period_start: date,
        period_end: date,
    ) -> Decimal:
        """Compute realized actual financial activity from posted journal entries within date range."""
        stmt = (
            select(
                Account.account_type,
                func.coalesce(func.sum(JournalLine.debit_amount), Decimal("0.0000")),
                func.coalesce(func.sum(JournalLine.credit_amount), Decimal("0.0000")),
            )
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .join(Account, JournalLine.account_id == Account.id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED,
                JournalEntry.entry_date >= period_start,
                JournalEntry.entry_date <= period_end,
            )
            .group_by(Account.account_type)
        )
        rows = db.execute(stmt).all()

        totals: Dict[str, Dict[str, Decimal]] = {}
        for acct_type, deb, cred in rows:
            totals[acct_type] = {"debit": Decimal(deb), "credit": Decimal(cred)}

        # 1. Cash Inflows: Net debits to ASSET cash/bank accounts (1000-1099)
        if category in ("INFLOW_COLLECTIONS", "CASH_INFLOW"):
            cash_stmt = (
                select(
                    func.coalesce(func.sum(JournalLine.debit_amount), Decimal("0.0000"))
                )
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .join(Account, JournalLine.account_id == Account.id)
                .where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status == JournalEntryStatus.POSTED,
                    JournalEntry.entry_date >= period_start,
                    JournalEntry.entry_date <= period_end,
                    Account.account_type == AccountType.ASSET,
                    Account.account_code.in_(["1000", "1010", "1020", "1050"]),
                )
            )
            val = db.execute(cash_stmt).scalar() or Decimal("0.0000")
            return Decimal(val)

        # 2. Outflows (Suppliers, Payroll, OpEx, Debt, Tax, Capex)
        if category in ("OUTFLOW_SUPPLIERS", "OUTFLOW_OPEX", "OUTFLOW_PAYROLL", "OUTFLOW_TAX", "OUTFLOW_CAPEX", "OUTFLOW_DEBT", "CASH_OUTFLOW"):
            cash_cr_stmt = (
                select(
                    func.coalesce(func.sum(JournalLine.credit_amount), Decimal("0.0000"))
                )
                .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
                .join(Account, JournalLine.account_id == Account.id)
                .where(
                    JournalEntry.business_id == business_id,
                    JournalEntry.status == JournalEntryStatus.POSTED,
                    JournalEntry.entry_date >= period_start,
                    JournalEntry.entry_date <= period_end,
                    Account.account_type == AccountType.ASSET,
                    Account.account_code.in_(["1000", "1010", "1020", "1050"]),
                )
            )
            val = db.execute(cash_cr_stmt).scalar() or Decimal("0.0000")
            return Decimal(val)

        # 3. Revenue
        if category == "REVENUE":
            rev_data = totals.get(AccountType.REVENUE, {"debit": Decimal("0.0000"), "credit": Decimal("0.0000")})
            return rev_data["credit"] - rev_data["debit"]

        # 4. Expenses / COGS
        if category in ("OPEX", "EXPENSE", "COGS"):
            exp_data = totals.get(AccountType.EXPENSE, {"debit": Decimal("0.0000"), "credit": Decimal("0.0000")})
            return exp_data["debit"] - exp_data["credit"]

        return Decimal("0.0000")

    @classmethod
    def _generate_variance_explanation(
        cls,
        category: str,
        forecast_amt: Decimal,
        actual_amt: Decimal,
        diff: Decimal,
        is_fav: bool,
    ) -> str:
        """Formulate executive-ready qualitative explanation for a material variance."""
        direction = "exceeded" if diff > 0 else "fell below"
        status = "Favorable" if is_fav else "Unfavorable"
        return (
            f"Material {status} Variance: Actual {category} ({actual_amt:,.2f} AED) "
            f"{direction} projected baseline ({forecast_amt:,.2f} AED) by {abs(diff):,.2f} AED. "
            f"Requires working capital and operational driver review."
        )

    @classmethod
    def record_forecast_revision(
        cls,
        db: Session,
        business_id: str,
        original_forecast_id: str,
        revision_reason: str,
        revised_by: str,
        new_assumptions: Dict[str, Any],
    ) -> FinanceForecastRevision:
        """Preserve historical forecast snapshot and register a new revision without overwriting history."""
        if not revised_by or not revised_by.strip():
            raise ForecastTrackingError("Authenticated reviser identity is mandatory for forecast revisions.")
        forecast = db.execute(
            select(FinancialForecast).where(
                FinancialForecast.id == original_forecast_id,
                FinancialForecast.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not forecast:
            raise ForecastTrackingError(f"Original forecast '{original_forecast_id}' not found.")

        # Count prior revisions
        prior_rev_count = db.execute(
            select(func.count(FinanceForecastRevision.id)).where(
                FinanceForecastRevision.original_forecast_id == original_forecast_id
            )
        ).scalar() or 0

        # Snapshot current items
        snapshot_items = [
            {
                "period_index": it.period_index,
                "period_start": it.period_start.isoformat(),
                "period_end": it.period_end.isoformat(),
                "category": it.category,
                "expected_amount": str(it.expected_amount),
                "confidence_level": it.confidence_level,
            }
            for it in forecast.items
        ]

        revision = FinanceForecastRevision(
            id=str(uuid4()),
            business_id=business_id,
            original_forecast_id=original_forecast_id,
            revision_number=prior_rev_count + 1,
            revision_reason=revision_reason,
            revised_by=revised_by.strip(),
            prior_assumptions=forecast.assumptions_payload,
            new_assumptions=new_assumptions,
            prior_snapshot={"items": snapshot_items, "name": forecast.name, "scenario": forecast.scenario_name},
        )
        db.add(revision)

        # Update forecast assumptions without wiping historical items
        forecast.assumptions_payload = new_assumptions
        db.flush()
        return revision

    @classmethod
    def get_forecast_variances(
        cls,
        db: Session,
        business_id: str,
        forecast_id: str,
    ) -> List[FinanceForecastActualVariance]:
        """Fetch recorded variances for a specific forecast run."""
        stmt = (
            select(FinanceForecastActualVariance)
            .where(
                FinanceForecastActualVariance.business_id == business_id,
                FinanceForecastActualVariance.forecast_id == forecast_id,
            )
            .order_by(FinanceForecastActualVariance.period_start.asc(), FinanceForecastActualVariance.category)
        )
        return list(db.execute(stmt).scalars().all())

    @classmethod
    def get_forecast_revisions(
        cls,
        db: Session,
        business_id: str,
        original_forecast_id: str,
    ) -> List[FinanceForecastRevision]:
        """Retrieve revision audit trail for a preserved forecast."""
        stmt = (
            select(FinanceForecastRevision)
            .where(
                FinanceForecastRevision.business_id == business_id,
                FinanceForecastRevision.original_forecast_id == original_forecast_id,
            )
            .order_by(FinanceForecastRevision.revision_number.asc())
        )
        return list(db.execute(stmt).scalars().all())
