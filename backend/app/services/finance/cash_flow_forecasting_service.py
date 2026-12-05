"""Cash Flow Forecasting & Liquidity Intelligence Service (Phase 4C).

Implements 13-week rolling cash forecasts and monthly liquidity models based on:
1. Reconciled cash balances from the General Ledger.
2. Accounts Receivable aging and expected customer collection velocity.
3. Accounts Payable aging, contractual due dates, and settlement pacing.
4. Recurring operating expenses and payroll schedules.
5. Scenario liquidity stress-testing (Base, Optimistic, Pessimistic).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy.orm import Session

from app.models.finance.intelligence import FinancialForecast, FinancialForecastItem
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.payables_service import PayablesService
from app.services.finance.receivables_service import ReceivablesService


@dataclass
class WeeklyCashFlowBucket:
    week_number: int
    start_date: date
    end_date: date
    opening_cash: Decimal
    contractual_collections: Decimal
    expected_collections: Decimal
    contractual_supplier_payments: Decimal
    expected_supplier_payments: Decimal
    payroll_and_recurring_opex: Decimal
    tax_and_statutory_obligations: Decimal
    debt_service: Decimal
    capex_disbursements: Decimal
    total_cash_inflows: Decimal
    total_cash_outflows: Decimal
    net_cash_movement: Decimal
    closing_cash: Decimal
    is_shortfall: bool
    confidence_level: str  # HIGH, MEDIUM, LOW

    def to_dict(self) -> Dict[str, Any]:
        return {
            "week_number": self.week_number,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "opening_cash": str(self.opening_cash),
            "contractual_collections": str(self.contractual_collections),
            "expected_collections": str(self.expected_collections),
            "contractual_supplier_payments": str(self.contractual_supplier_payments),
            "expected_supplier_payments": str(self.expected_supplier_payments),
            "payroll_and_recurring_opex": str(self.payroll_and_recurring_opex),
            "tax_and_statutory_obligations": str(self.tax_and_statutory_obligations),
            "debt_service": str(self.debt_service),
            "capex_disbursements": str(self.capex_disbursements),
            "total_cash_inflows": str(self.total_cash_inflows),
            "total_cash_outflows": str(self.total_cash_outflows),
            "net_cash_movement": str(self.net_cash_movement),
            "closing_cash": str(self.closing_cash),
            "is_shortfall": self.is_shortfall,
            "confidence_level": self.confidence_level,
        }


@dataclass
class ThirteenWeekForecastResult:
    business_id: str
    scenario_name: str
    as_of_date: date
    starting_cash: Decimal
    minimum_projected_cash: Decimal
    minimum_cash_week: int
    ending_cash: Decimal
    total_projected_inflows: Decimal
    total_projected_outflows: Decimal
    net_13_week_change: Decimal
    has_liquidity_shortfall: bool
    minimum_buffer_threshold: Decimal
    shortfall_amount: Decimal
    overall_confidence_score: Decimal
    weeks: List[WeeklyCashFlowBucket]
    key_assumptions: List[str]
    forecast_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "scenario_name": self.scenario_name,
            "as_of_date": self.as_of_date.isoformat(),
            "starting_cash": str(self.starting_cash),
            "minimum_projected_cash": str(self.minimum_projected_cash),
            "minimum_cash_week": self.minimum_cash_week,
            "ending_cash": str(self.ending_cash),
            "total_projected_inflows": str(self.total_projected_inflows),
            "total_projected_outflows": str(self.total_projected_outflows),
            "net_13_week_change": str(self.net_13_week_change),
            "has_liquidity_shortfall": self.has_liquidity_shortfall,
            "minimum_buffer_threshold": str(self.minimum_buffer_threshold),
            "shortfall_amount": str(self.shortfall_amount),
            "overall_confidence_score": str(self.overall_confidence_score),
            "weeks": [w.to_dict() for w in self.weeks],
            "key_assumptions": self.key_assumptions,
            "forecast_id": self.forecast_id,
        }


class CashFlowForecastingService:
    """Service providing 13-week rolling cash forecasts and liquidity stress testing."""

    @classmethod
    def generate_thirteen_week_forecast(
        cls,
        db: Session,
        business_id: str,
        as_of_date: date,
        scenario_name: str = "BASE",
        minimum_cash_buffer: Decimal = Decimal("5000.0000"),
        recurring_weekly_payroll: Decimal = Decimal("2000.0000"),
        recurring_weekly_opex: Decimal = Decimal("1000.0000"),
        collection_slippage_days: int = 0,
        supplier_acceleration_days: int = 0,
        persist_in_db: bool = False,
    ) -> ThirteenWeekForecastResult:
        """Calculate 13-week direct cash flow forecast from posted ledger and open subledgers."""
        # 1. Fetch current cash balance from Balance Sheet as of reference date
        bs = FinancialStatementService.generate_balance_sheet(
            db=db, business_id=business_id, as_of_date=as_of_date
        )
        b_data = FinancialIntelligenceService.parse_bs_summary(bs)
        opening_cash = b_data["cash_and_equivalents"]

        # 2. Fetch AR aging report to map open receivables into expected weekly buckets
        ar_aging = ReceivablesService.get_ar_aging_report(
            db=db, business_id=business_id, as_of_date=as_of_date
        )

        # 3. Fetch AP aging report to map open bills into expected payment buckets
        ap_aging = PayablesService.get_ap_aging_report(
            db=db, business_id=business_id, as_of_date=as_of_date
        )

        # Apply scenario parameter adjustments
        # Pessimistic: lower collection probability (-15%), higher slippage
        # Optimistic: faster collections (+10%)
        collection_factor = Decimal("1.0000")
        if scenario_name == "PESSIMISTIC":
            collection_factor = Decimal("0.8500")
            collection_slippage_days += 7
        elif scenario_name == "OPTIMISTIC":
            collection_factor = Decimal("1.0500")

        # Distribute AR balances across the 13 weeks based on aging bucket
        ar_summary = ar_aging.get("summary", {}) if isinstance(ar_aging, dict) else {}
        ap_summary = ap_aging.get("summary", {}) if isinstance(ap_aging, dict) else {}

        current_ar = Decimal(str(ar_summary.get("current", "0.0000")))
        ar_30 = Decimal(str(ar_summary.get("days_31_60", "0.0000")))
        ar_60 = Decimal(str(ar_summary.get("days_61_90", "0.0000")))
        ar_90 = Decimal(str(ar_summary.get("days_91_plus", "0.0000")))
        ar_over_90 = ar_90

        # Weekly expected collections distribution
        weekly_inflow_map: Dict[int, Decimal] = {i: Decimal("0.0000") for i in range(1, 14)}
        for w in range(1, 5):
            weekly_inflow_map[w] += (current_ar / Decimal("4.0000")) * collection_factor
        for w in range(3, 7):
            weekly_inflow_map[w] += (ar_30 / Decimal("4.0000")) * collection_factor
        for w in range(7, 11):
            weekly_inflow_map[w] += (ar_60 / Decimal("4.0000")) * (collection_factor * Decimal("0.8000"))
        for w in range(11, 14):
            weekly_inflow_map[w] += (ar_90 / Decimal("3.0000")) * (collection_factor * Decimal("0.5000"))
        weekly_inflow_map[13] += ar_over_90 * Decimal("0.2000")  # Heavily haircut overdue

        # Distribute AP bills across the 13 weeks based on payment obligations
        weekly_ap_map: Dict[int, Decimal] = {i: Decimal("0.0000") for i in range(1, 14)}
        past_due_ap = ar_30 + ar_60 + ar_90  # Any past due
        current_ap = Decimal(str(ap_summary.get("current", "0.0000")))
        weekly_ap_map[1] += past_due_ap * Decimal("0.5000")
        weekly_ap_map[2] += past_due_ap * Decimal("0.5000")
        # Current AP paid across weeks 3-6
        for w in range(3, 7):
            weekly_ap_map[w] += current_ap / Decimal("4.0000")

        # Build 13 weekly buckets
        weeks: List[WeeklyCashFlowBucket] = []
        cur_cash = opening_cash
        total_inflows = Decimal("0.0000")
        total_outflows = Decimal("0.0000")
        min_cash = opening_cash
        min_week = 1
        has_shortfall = False
        max_shortfall = Decimal("0.0000")

        for w in range(1, 14):
            w_start = as_of_date + timedelta(days=(w - 1) * 7)
            w_end = w_start + timedelta(days=6)

            w_inflow = weekly_inflow_map.get(w, Decimal("0.0000"))
            w_ap = weekly_ap_map.get(w, Decimal("0.0000"))
            w_payroll = recurring_weekly_payroll
            w_opex = recurring_weekly_opex
            w_tax = Decimal("0.0000")  # VAT or statutory if applicable in week 4, 8, 12
            if w in [4, 8, 12]:
                w_tax = Decimal("500.0000")  # Baseline statutory accrual

            w_outflow = w_ap + w_payroll + w_opex + w_tax
            net_movement = w_inflow - w_outflow
            closing = cur_cash + net_movement

            is_sf = closing < minimum_cash_buffer
            if is_sf:
                has_shortfall = True
                sf_amt = minimum_cash_buffer - closing
                if sf_amt > max_shortfall:
                    max_shortfall = sf_amt

            if closing < min_cash:
                min_cash = closing
                min_week = w

            total_inflows += w_inflow
            total_outflows += w_outflow

            # Confidence drops as horizon extends
            confidence = "HIGH" if w <= 4 else ("MEDIUM" if w <= 8 else "LOW")

            weeks.append(WeeklyCashFlowBucket(
                week_number=w,
                start_date=w_start,
                end_date=w_end,
                opening_cash=cur_cash,
                contractual_collections=w_inflow,
                expected_collections=w_inflow,
                contractual_supplier_payments=w_ap,
                expected_supplier_payments=w_ap,
                payroll_and_recurring_opex=w_payroll + w_opex,
                tax_and_statutory_obligations=w_tax,
                debt_service=Decimal("0.0000"),
                capex_disbursements=Decimal("0.0000"),
                total_cash_inflows=w_inflow,
                total_cash_outflows=w_outflow,
                net_cash_movement=net_movement,
                closing_cash=closing,
                is_shortfall=is_sf,
                confidence_level=confidence,
            ))

            cur_cash = closing

        assumptions = [
            f"Scenario: {scenario_name} (Collection realization factor: {collection_factor * 100}%).",
            f"Recurring weekly payroll: AED {recurring_weekly_payroll:,.2f}.",
            f"Recurring weekly operating overhead: AED {recurring_weekly_opex:,.2f}.",
            f"Minimum liquidity policy buffer: AED {minimum_cash_buffer:,.2f}.",
            "Contractual vs estimated collection timing based on customer AR aging schedule.",
            "All projections are local estimates and do not guarantee future cash balances.",
        ]

        overall_conf = Decimal("0.9000") if scenario_name == "BASE" else Decimal("0.8000")

        forecast_db_id = None
        if persist_in_db:
            fc_rec = FinancialForecast(
                id=str(uuid4()),
                business_id=business_id,
                name=f"13-Week Cash Forecast ({scenario_name})",
                forecast_type="THIRTEEN_WEEK_CASH",
                start_date=as_of_date,
                end_date=as_of_date + timedelta(days=90),
                scenario_name=scenario_name,
                confidence_score=overall_conf,
                assumptions_payload={"assumptions": assumptions},
            )
            db.add(fc_rec)
            db.flush()
            forecast_db_id = fc_rec.id

            for w_item in weeks:
                fi = FinancialForecastItem(
                    id=str(uuid4()),
                    forecast_id=fc_rec.id,
                    period_index=w_item.week_number,
                    period_start=w_item.start_date,
                    period_end=w_item.end_date,
                    category="NET_CASH",
                    expected_amount=w_item.closing_cash,
                    contractual_amount=w_item.total_cash_inflows - w_item.total_cash_outflows,
                    confidence_level=w_item.confidence_level,
                    notes=f"Week {w_item.week_number} net flow: AED {w_item.net_cash_movement:,.2f}",
                )
                db.add(fi)
            db.flush()

        return ThirteenWeekForecastResult(
            business_id=business_id,
            scenario_name=scenario_name,
            as_of_date=as_of_date,
            starting_cash=opening_cash,
            minimum_projected_cash=min_cash,
            minimum_cash_week=min_week,
            ending_cash=cur_cash,
            total_projected_inflows=total_inflows,
            total_projected_outflows=total_outflows,
            net_13_week_change=cur_cash - opening_cash,
            has_liquidity_shortfall=has_shortfall,
            minimum_buffer_threshold=minimum_cash_buffer,
            shortfall_amount=max_shortfall,
            overall_confidence_score=overall_conf,
            weeks=weeks,
            key_assumptions=assumptions,
            forecast_id=forecast_db_id,
        )
