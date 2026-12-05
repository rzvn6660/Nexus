"""CFO Financial Health Radar Service (Phase 4C).

Calculates comprehensive financial health indicators across Profitability, Liquidity,
Solvency, and Efficiency with explicit mathematical formulas, trend analysis, configurable
thresholds, and strict data sufficiency checks (preserving Migration 027 safeguards).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models.finance.account import Account, AccountType, AccountSubtype
from app.models.finance.intelligence import FinancialHealthSnapshot
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.ledger_service import LedgerService


@dataclass
class HealthMetricResult:
    """Individual financial health ratio or metric."""
    code: str
    name: str
    category: str  # PROFITABILITY, LIQUIDITY, SOLVENCY, EFFICIENCY
    value: Optional[Decimal]
    display_unit: str  # PERCENTAGE, RATIO, DAYS, CURRENCY
    formula: str
    interpretation: str
    status: str  # HEALTHY, WARNING, CRITICAL, DATA_UNAVAILABLE, NOT_APPLICABLE
    trend: str  # IMPROVING, STABLE, DETERIORATING, INSUFFICIENT_DATA
    benchmark_policy: str
    data_sufficiency: str
    supporting_sources: List[str] = field(default_factory=list)
    caveats: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "category": self.category,
            "value": str(self.value) if self.value is not None else None,
            "display_unit": self.display_unit,
            "formula": self.formula,
            "interpretation": self.interpretation,
            "status": self.status,
            "trend": self.trend,
            "benchmark_policy": self.benchmark_policy,
            "data_sufficiency": self.data_sufficiency,
            "supporting_sources": self.supporting_sources,
            "caveats": self.caveats,
        }


@dataclass
class CFORadarReport:
    """Comprehensive multi-dimensional CFO radar assessment."""
    business_id: str
    as_of_date: date
    period_start: date
    period_end: date
    profitability_score: Decimal
    liquidity_score: Decimal
    solvency_score: Decimal
    efficiency_score: Decimal
    overall_health_score: Decimal
    overall_status: str  # EXCELLENT, HEALTHY, WATCHLIST, DISTRESSED
    metrics: List[HealthMetricResult]
    summary_findings: List[str]
    missing_data_warnings: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "as_of_date": self.as_of_date.isoformat(),
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "profitability_score": str(self.profitability_score),
            "liquidity_score": str(self.liquidity_score),
            "solvency_score": str(self.solvency_score),
            "efficiency_score": str(self.efficiency_score),
            "overall_health_score": str(self.overall_health_score),
            "overall_status": self.overall_status,
            "metrics": [m.to_dict() for m in self.metrics],
            "summary_findings": self.summary_findings,
            "missing_data_warnings": self.missing_data_warnings,
        }


class CFORadarService:
    """Institutional financial ratio analysis and health scoring engine."""

    # Default configurable SME policy thresholds (explicitly labelled as policy assumptions)
    DEFAULT_THRESHOLDS = {
        "current_ratio_warning": Decimal("1.2000"),
        "current_ratio_critical": Decimal("1.0000"),
        "quick_ratio_warning": Decimal("1.0000"),
        "quick_ratio_critical": Decimal("0.8000"),
        "cash_ratio_warning": Decimal("0.2000"),
        "cash_ratio_critical": Decimal("0.1000"),
        "debt_to_equity_warning": Decimal("1.5000"),
        "debt_to_equity_critical": Decimal("2.5000"),
        "interest_coverage_warning": Decimal("2.5000"),
        "interest_coverage_critical": Decimal("1.5000"),
        "gross_margin_warning": Decimal("0.2000"),  # 20%
        "operating_margin_warning": Decimal("0.0800"),  # 8%
        "net_margin_warning": Decimal("0.0500"),  # 5%
        "dso_warning_days": Decimal("45.0000"),
        "dso_critical_days": Decimal("60.0000"),
        "ccc_warning_days": Decimal("60.0000"),
    }

    @classmethod
    def compute_health_radar(
        cls,
        db: Session,
        business_id: str,
        period_start: date,
        period_end: date,
        comparison_period_start: Optional[date] = None,
        comparison_period_end: Optional[date] = None,
        thresholds: Optional[Dict[str, Decimal]] = None,
        save_snapshot: bool = True,
    ) -> CFORadarReport:
        """Compute full 4-pillar financial health radar from posted accounting records."""
        policy = dict(cls.DEFAULT_THRESHOLDS)
        if thresholds:
            policy.update(thresholds)

        # 1. Fetch current primary statements
        pnl = FinancialStatementService.generate_income_statement(
            db=db, business_id=business_id, start_date=period_start, end_date=period_end
        )
        bs = FinancialStatementService.generate_balance_sheet(
            db=db, business_id=business_id, as_of_date=period_end
        )
        cfs = FinancialStatementService.generate_cash_flow_statement(
            db=db, business_id=business_id, start_date=period_start, end_date=period_end
        )

        # 2. Fetch prior period statements if requested for trend analysis
        prior_pnl = None
        prior_bs = None
        if comparison_period_start and comparison_period_end:
            try:
                prior_pnl = FinancialStatementService.generate_income_statement(
                    db=db, business_id=business_id, start_date=comparison_period_start, end_date=comparison_period_end
                )
                prior_bs = FinancialStatementService.generate_balance_sheet(
                    db=db, business_id=business_id, as_of_date=comparison_period_end
                )
            except Exception:
                prior_pnl = None
                prior_bs = None

        p_data = FinancialIntelligenceService.parse_pnl_summary(pnl)
        b_data = FinancialIntelligenceService.parse_bs_summary(bs)
        c_data = FinancialIntelligenceService.parse_cfs_summary(cfs)
        prior_p_data = FinancialIntelligenceService.parse_pnl_summary(prior_pnl) if prior_pnl else None

        days_in_period = Decimal(str(max((period_end - period_start).days, 1)))

        metrics: List[HealthMetricResult] = []
        warnings: List[str] = []
        findings: List[str] = []

        # ----------------------------------------------------------------------
        # A. PROFITABILITY PILLAR
        # ----------------------------------------------------------------------
        revenue = p_data["net_revenue"]
        cogs = p_data["cogs"]
        gross_profit = p_data["gross_profit"]
        operating_profit = p_data["operating_income_ebit"]
        net_profit = p_data["net_income"]
        total_opex = p_data["total_operating_expenses"]
        depreciation = p_data["depreciation"]

        # Check Migration 027 rule: If uncosted inventory hold or missing cost data, gross profit is unavailable
        is_cost_missing = False
        if p_data["uncosted_inventory_hold_balance"] > Decimal("0.0000"):
            is_cost_missing = True
            warnings.append(f"Suspense uncosted inventory hold balance of AED {p_data['uncosted_inventory_hold_balance']} detected (Migration 027).")
        elif cogs == Decimal("0.0000") and revenue > Decimal("0.0000"):
            is_cost_missing = True
            warnings.append("Cost of Goods Sold is zero while revenue exists; gross margin may be degraded due to missing product costs.")

        # 1. Gross Profit Margin
        if is_cost_missing:
            metrics.append(HealthMetricResult(
                code="GROSS_MARGIN",
                name="Gross Profit Margin",
                category="PROFITABILITY",
                value=None,
                display_unit="PERCENTAGE",
                formula="(Revenue - COGS) / Revenue",
                interpretation="Cost data is unverified or missing (Migration 027). Calculation held.",
                status="DATA_UNAVAILABLE",
                trend="INSUFFICIENT_DATA",
                benchmark_policy=f"Policy warning threshold < {policy['gross_margin_warning'] * 100}%",
                data_sufficiency=DataSufficiencyStatus.DATA_UNAVAILABLE.value,
                supporting_sources=["Income Statement", "COGS Subledger"],
                caveats=["Inventory unit cost unassigned on one or more items."],
            ))
        else:
            gm = FinancialIntelligenceService.safe_divide(gross_profit, revenue, Decimal("0.0000"))
            gm_status = "HEALTHY" if (gm and gm >= policy["gross_margin_warning"]) else "WARNING"
            trend = "STABLE"
            if prior_p_data and prior_p_data["net_revenue"] > Decimal("0.0000"):
                prior_gm = FinancialIntelligenceService.safe_divide(prior_p_data["gross_profit"], prior_p_data["net_revenue"])
                if prior_gm is not None and gm is not None:
                    trend = "IMPROVING" if gm > prior_gm else ("DETERIORATING" if gm < prior_gm else "STABLE")
            
            metrics.append(HealthMetricResult(
                code="GROSS_MARGIN",
                name="Gross Profit Margin",
                category="PROFITABILITY",
                value=gm,
                display_unit="PERCENTAGE",
                formula="Gross Profit / Revenue",
                interpretation=f"Business generates {round(float(gm or 0) * 100, 2)}% gross profit on sales revenue.",
                status=gm_status,
                trend=trend,
                benchmark_policy=f"Policy target: >= {policy['gross_margin_warning'] * 100}%",
                data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
                supporting_sources=["Income Statement"],
            ))

        # 2. Operating Margin (EBIT Margin)
        op_margin = FinancialIntelligenceService.safe_divide(operating_profit, revenue, Decimal("0.0000"))
        op_status = "HEALTHY" if (op_margin and op_margin >= policy["operating_margin_warning"]) else ("WARNING" if op_margin and op_margin > 0 else "CRITICAL")
        metrics.append(HealthMetricResult(
            code="OPERATING_MARGIN",
            name="Operating Profit Margin (EBIT Margin)",
            category="PROFITABILITY",
            value=op_margin,
            display_unit="PERCENTAGE",
            formula="Operating Profit / Revenue",
            interpretation=f"Core operations yield {round(float(op_margin or 0) * 100, 2)}% operating profit before interest & tax.",
            status=op_status,
            trend="STABLE",
            benchmark_policy=f"Policy target: >= {policy['operating_margin_warning'] * 100}%",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Income Statement"],
        ))

        # 3. EBITDA and EBITDA Margin
        ebitda = operating_profit + depreciation
        ebitda_margin = FinancialIntelligenceService.safe_divide(ebitda, revenue, Decimal("0.0000"))
        metrics.append(HealthMetricResult(
            code="EBITDA_MARGIN",
            name="EBITDA Margin",
            category="PROFITABILITY",
            value=ebitda_margin,
            display_unit="PERCENTAGE",
            formula="(Operating Profit + Depreciation & Amortization) / Revenue",
            interpretation=f"Cash operating profitability margin is {round(float(ebitda_margin or 0) * 100, 2)}%.",
            status="HEALTHY" if ebitda_margin and ebitda_margin > Decimal("0.1000") else "WARNING",
            trend="STABLE",
            benchmark_policy="Target >= 10.0%",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Income Statement", "Cash Flow Statement (Depreciation Addback)"],
        ))

        # 4. Net Profit Margin
        net_margin = FinancialIntelligenceService.safe_divide(net_profit, revenue, Decimal("0.0000"))
        net_status = "HEALTHY" if (net_margin and net_margin >= policy["net_margin_warning"]) else ("WARNING" if net_margin and net_margin > 0 else "CRITICAL")
        metrics.append(HealthMetricResult(
            code="NET_MARGIN",
            name="Net Profit Margin",
            category="PROFITABILITY",
            value=net_margin,
            display_unit="PERCENTAGE",
            formula="Net Profit / Revenue",
            interpretation=f"Final bottom-line net margin is {round(float(net_margin or 0) * 100, 2)}%.",
            status=net_status,
            trend="STABLE",
            benchmark_policy=f"Policy target: >= {policy['net_margin_warning'] * 100}%",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Income Statement"],
        ))

        # 5. Revenue Growth (if comparative period available)
        if prior_p_data and prior_p_data["net_revenue"] > Decimal("0.0000"):
            rev_growth = (revenue - prior_p_data["net_revenue"]) / prior_p_data["net_revenue"]
            metrics.append(HealthMetricResult(
                code="REVENUE_GROWTH",
                name="Revenue Growth Rate",
                category="PROFITABILITY",
                value=Decimal(str(round(float(rev_growth), 4))),
                display_unit="PERCENTAGE",
                formula="(Revenue_current - Revenue_prior) / Revenue_prior",
                interpretation=f"Revenue grew by {round(float(rev_growth) * 100, 2)}% compared to reference period.",
                status="HEALTHY" if rev_growth >= 0 else "WARNING",
                trend="IMPROVING" if rev_growth > 0 else "DETERIORATING",
                benchmark_policy="Baseline >= 0.0%",
                data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
                supporting_sources=["Income Statement (Comparative)"],
            ))

        # ----------------------------------------------------------------------
        # B. LIQUIDITY PILLAR
        # ----------------------------------------------------------------------
        current_assets = b_data["total_current_assets"]
        current_liabilities = b_data["total_current_liabilities"]
        cash_balance = b_data["cash_and_equivalents"]
        accounts_receivable = b_data["accounts_receivable"]
        inventory_balance = b_data["inventory"]

        # 1. Current Ratio
        cr = FinancialIntelligenceService.safe_divide(current_assets, current_liabilities, None)
        cr_status = "HEALTHY" if (cr and cr >= policy["current_ratio_warning"]) else ("WARNING" if (cr and cr >= policy["current_ratio_critical"]) else "CRITICAL")
        metrics.append(HealthMetricResult(
            code="CURRENT_RATIO",
            name="Current Ratio",
            category="LIQUIDITY",
            value=cr,
            display_unit="RATIO",
            formula="Current Assets / Current Liabilities",
            interpretation=f"Liquid buffer of {cr or 'N/A'}x short-term obligations due within 1 year.",
            status=cr_status if cr is not None else "NOT_APPLICABLE",
            trend="STABLE",
            benchmark_policy=f"Target: >= {policy['current_ratio_warning']}, Critical < {policy['current_ratio_critical']}",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # 2. Quick Ratio (Acid-Test)
        quick_assets = cash_balance + accounts_receivable
        qr = FinancialIntelligenceService.safe_divide(quick_assets, current_liabilities, None)
        qr_status = "HEALTHY" if (qr and qr >= policy["quick_ratio_warning"]) else ("WARNING" if (qr and qr >= policy["quick_ratio_critical"]) else "CRITICAL")
        metrics.append(HealthMetricResult(
            code="QUICK_RATIO",
            name="Quick Ratio (Acid-Test)",
            category="LIQUIDITY",
            value=qr,
            display_unit="RATIO",
            formula="(Cash + Accounts Receivable) / Current Liabilities",
            interpretation=f"Instant liquidity covers {qr or 'N/A'}x obligations without relying on inventory liquidation.",
            status=qr_status if qr is not None else "NOT_APPLICABLE",
            trend="STABLE",
            benchmark_policy=f"Target: >= {policy['quick_ratio_warning']}, Critical < {policy['quick_ratio_critical']}",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # 3. Cash Ratio
        cash_r = FinancialIntelligenceService.safe_divide(cash_balance, current_liabilities, None)
        metrics.append(HealthMetricResult(
            code="CASH_RATIO",
            name="Cash Ratio",
            category="LIQUIDITY",
            value=cash_r,
            display_unit="RATIO",
            formula="Cash & Equivalents / Current Liabilities",
            interpretation=f"Direct cash reserves cover {cash_r or 'N/A'}x immediate payables.",
            status="HEALTHY" if (cash_r and cash_r >= policy["cash_ratio_warning"]) else "WARNING",
            trend="STABLE",
            benchmark_policy=f"Target >= {policy['cash_ratio_warning']}",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # 4. Net Working Capital
        nwc = current_assets - current_liabilities
        metrics.append(HealthMetricResult(
            code="NET_WORKING_CAPITAL",
            name="Net Working Capital",
            category="LIQUIDITY",
            value=nwc,
            display_unit="CURRENCY",
            formula="Current Assets - Current Liabilities",
            interpretation=f"Net available operating capital buffer is AED {nwc:,.2f}.",
            status="HEALTHY" if nwc > 0 else "CRITICAL",
            trend="STABLE",
            benchmark_policy="Policy requirement: > AED 0.00",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # 5. Cash Runway (Months & Days)
        # Average monthly burn = operating expenses / months in period, minus revenue if net cash negative
        monthly_opex = total_opex / (days_in_period / Decimal("30.0"))
        net_cash_flow = c_data["net_change_in_cash"]
        runway_months: Optional[Decimal] = None
        if net_cash_flow < Decimal("0.0000"):
            monthly_burn = abs(net_cash_flow) / (days_in_period / Decimal("30.0"))
            runway_months = FinancialIntelligenceService.safe_divide(cash_balance, monthly_burn, None)
            runway_status = "CRITICAL" if (runway_months and runway_months < Decimal("3.0")) else ("WARNING" if (runway_months and runway_months < Decimal("6.0")) else "HEALTHY")
            interp = f"At current burn of AED {monthly_burn:,.2f}/mo, cash runway is {round(float(runway_months or 0), 1)} months."
        else:
            runway_status = "HEALTHY"
            interp = "Business is cash flow positive in current period; self-sustaining runway."

        metrics.append(HealthMetricResult(
            code="CASH_RUNWAY",
            name="Cash Runway",
            category="LIQUIDITY",
            value=runway_months,
            display_unit="RATIO",
            formula="Cash Reserves / Net Monthly Cash Burn",
            interpretation=interp,
            status=runway_status,
            trend="STABLE",
            benchmark_policy="Warning < 6 months, Critical < 3 months",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet", "Cash Flow Statement"],
        ))

        # 6. Operating Cash Flow (OCF)
        ocf = c_data["net_cash_from_operating_activities"]
        metrics.append(HealthMetricResult(
            code="OPERATING_CASH_FLOW",
            name="Operating Cash Flow",
            category="LIQUIDITY",
            value=ocf,
            display_unit="CURRENCY",
            formula="Net Cash Generated by Operational Activities",
            interpretation=f"Core business operations generated AED {ocf:,.2f} of net cash.",
            status="HEALTHY" if ocf > 0 else "WARNING",
            trend="STABLE",
            benchmark_policy="Target > AED 0.00",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Cash Flow Statement"],
        ))

        # ----------------------------------------------------------------------
        # C. SOLVENCY PILLAR
        # ----------------------------------------------------------------------
        total_assets = b_data["total_assets"]
        total_equity = b_data["total_equity"]
        total_liabilities = b_data["total_liabilities"]
        total_debt = b_data["total_debt"]

        # 1. Debt-to-Equity Ratio
        de = FinancialIntelligenceService.safe_divide(total_debt, total_equity, Decimal("0.0000"))
        de_status = "HEALTHY" if (de and de <= policy["debt_to_equity_warning"]) else ("WARNING" if (de and de <= policy["debt_to_equity_critical"]) else "CRITICAL")
        metrics.append(HealthMetricResult(
            code="DEBT_TO_EQUITY",
            name="Debt-to-Equity Ratio",
            category="SOLVENCY",
            value=de,
            display_unit="RATIO",
            formula="Total Interest-Bearing Debt / Total Equity",
            interpretation=f"Debt leverage is {de or '0.00'}x shareholder equity.",
            status=de_status,
            trend="STABLE",
            benchmark_policy=f"Warning > {policy['debt_to_equity_warning']}, Critical > {policy['debt_to_equity_critical']}",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # 2. Debt-to-Assets Ratio
        da = FinancialIntelligenceService.safe_divide(total_debt, total_assets, Decimal("0.0000"))
        metrics.append(HealthMetricResult(
            code="DEBT_TO_ASSETS",
            name="Debt-to-Assets Ratio",
            category="SOLVENCY",
            value=da,
            display_unit="RATIO",
            formula="Total Debt / Total Assets",
            interpretation=f"{round(float(da or 0) * 100, 2)}% of total business assets are funded by debt.",
            status="HEALTHY" if (da and da < Decimal("0.5000")) else "WARNING",
            trend="STABLE",
            benchmark_policy="Target < 0.50",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # 3. Interest Coverage Ratio
        interest_expense = Decimal("0.0000")
        pnl_opex = pnl.get("primary", {}).get("operating_expenses", {}) if isinstance(pnl, dict) else {}
        for acc_name, amount_str in pnl_opex.items():
            if "interest" in acc_name.lower():
                interest_expense += Decimal(str(amount_str))
        
        if interest_expense > Decimal("0.0000"):
            ic = FinancialIntelligenceService.safe_divide(operating_profit, interest_expense, None)
            ic_status = "HEALTHY" if (ic and ic >= policy["interest_coverage_warning"]) else ("WARNING" if (ic and ic >= policy["interest_coverage_critical"]) else "CRITICAL")
            interp = f"Operating profit covers interest obligations {ic or 'N/A'}x."
        else:
            ic = None
            ic_status = "HEALTHY"
            interp = "No debt interest obligations identified in period (Zero interest burden)."

        metrics.append(HealthMetricResult(
            code="INTEREST_COVERAGE",
            name="Interest Coverage Ratio",
            category="SOLVENCY",
            value=ic,
            display_unit="RATIO",
            formula="Operating Profit (EBIT) / Interest Expense",
            interpretation=interp,
            status=ic_status,
            trend="STABLE",
            benchmark_policy=f"Target >= {policy['interest_coverage_warning']}, Critical < {policy['interest_coverage_critical']}",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Income Statement"],
        ))

        # 4. Financial Leverage (Assets / Equity)
        leverage = FinancialIntelligenceService.safe_divide(total_assets, total_equity, Decimal("1.0000"))
        metrics.append(HealthMetricResult(
            code="FINANCIAL_LEVERAGE",
            name="Financial Leverage Multiplier",
            category="SOLVENCY",
            value=leverage,
            display_unit="RATIO",
            formula="Total Assets / Total Equity",
            interpretation=f"Total asset multiplier relative to owner equity is {leverage or '1.00'}x.",
            status="HEALTHY" if (leverage and leverage < Decimal("3.0000")) else "WARNING",
            trend="STABLE",
            benchmark_policy="Target < 3.00x",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet"],
        ))

        # ----------------------------------------------------------------------
        # D. EFFICIENCY PILLAR
        # ----------------------------------------------------------------------
        accounts_payable = b_data["accounts_payable"]

        # 1. Days Sales Outstanding (DSO) / Receivable Days
        if revenue > Decimal("0.0000"):
            dso = (accounts_receivable / revenue) * days_in_period
            dso = Decimal(str(round(float(dso), 2)))
            dso_status = "HEALTHY" if dso <= policy["dso_warning_days"] else ("WARNING" if dso <= policy["dso_critical_days"] else "CRITICAL")
            dso_interp = f"Average customer payment cycle is {dso} days."
        else:
            dso = Decimal("0.0000")
            dso_status = "HEALTHY"
            dso_interp = "Zero credit sales in period."

        metrics.append(HealthMetricResult(
            code="DSO",
            name="Days Sales Outstanding (DSO / Receivable Days)",
            category="EFFICIENCY",
            value=dso,
            display_unit="DAYS",
            formula="(Accounts Receivable / Revenue) * Days in Period",
            interpretation=dso_interp,
            status=dso_status,
            trend="STABLE",
            benchmark_policy=f"Target <= {policy['dso_warning_days']} days, Critical > {policy['dso_critical_days']} days",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet", "Income Statement"],
        ))

        # 2. Days Payable Outstanding (DPO) / Payable Days
        # Use COGS or purchases if available
        dpo_basis = cogs if cogs > Decimal("0.0000") else total_opex
        if dpo_basis > Decimal("0.0000"):
            dpo = (accounts_payable / dpo_basis) * days_in_period
            dpo = Decimal(str(round(float(dpo), 2)))
            dpo_interp = f"Average supplier payment settlement window is {dpo} days."
        else:
            dpo = Decimal("0.0000")
            dpo_interp = "No supplier purchases or cost basis in period."

        metrics.append(HealthMetricResult(
            code="DPO",
            name="Days Payable Outstanding (DPO / Payable Days)",
            category="EFFICIENCY",
            value=dpo,
            display_unit="DAYS",
            formula="(Accounts Payable / Cost of Goods or Purchases) * Days in Period",
            interpretation=dpo_interp,
            status="HEALTHY",
            trend="STABLE",
            benchmark_policy="Industry guideline: 30 to 60 days",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
            supporting_sources=["Balance Sheet", "Income Statement"],
        ))

        # 3. Days Inventory Outstanding (DIO) / Inventory Days
        if is_cost_missing or cogs == Decimal("0.0000"):
            dio = None
            dio_status = "DATA_UNAVAILABLE"
            dio_interp = "DIO calculation unavailable because COGS or unit cost data is unassigned (Migration 027)."
            warnings.append("DIO held as DATA_UNAVAILABLE due to missing inventory cost basis.")
        else:
            dio = (inventory_balance / cogs) * days_in_period
            dio = Decimal(str(round(float(dio), 2)))
            dio_status = "HEALTHY" if dio <= Decimal("90.0000") else "WARNING"
            dio_interp = f"Inventory turnover period is {dio} days."

        metrics.append(HealthMetricResult(
            code="DIO",
            name="Days Inventory Outstanding (DIO / Inventory Days)",
            category="EFFICIENCY",
            value=dio,
            display_unit="DAYS",
            formula="(Ending Inventory / COGS) * Days in Period",
            interpretation=dio_interp,
            status=dio_status,
            trend="STABLE",
            benchmark_policy="Target <= 90 days",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value if dio is not None else DataSufficiencyStatus.DATA_UNAVAILABLE.value,
            supporting_sources=["Balance Sheet", "Income Statement"],
            caveats=["Cost basis required for calculation."] if dio is None else [],
        ))

        # 4. Cash Conversion Cycle (CCC = DSO + DIO - DPO)
        if dio is not None and dso is not None and dpo is not None:
            ccc = dso + dio - dpo
            ccc = Decimal(str(round(float(ccc), 2)))
            ccc_status = "HEALTHY" if ccc <= policy["ccc_warning_days"] else "WARNING"
            ccc_interp = f"Net cash tied up in working capital cycle for {ccc} days from purchase to collection."
        else:
            ccc = None
            ccc_status = "DATA_UNAVAILABLE"
            ccc_interp = "CCC calculation held because DIO is unavailable."

        metrics.append(HealthMetricResult(
            code="CASH_CONVERSION_CYCLE",
            name="Cash Conversion Cycle (CCC)",
            category="EFFICIENCY",
            value=ccc,
            display_unit="DAYS",
            formula="DSO + DIO - DPO",
            interpretation=ccc_interp,
            status=ccc_status,
            trend="STABLE",
            benchmark_policy=f"Target <= {policy['ccc_warning_days']} days",
            data_sufficiency=DataSufficiencyStatus.COMPLETE.value if ccc is not None else DataSufficiencyStatus.DATA_UNAVAILABLE.value,
            supporting_sources=["Working Capital Decomposition"],
        ))

        # 5. Total Asset Turnover
        if total_assets > Decimal("0.0000"):
            asset_turnover = FinancialIntelligenceService.safe_divide(revenue, total_assets, Decimal("0.0000"))
            metrics.append(HealthMetricResult(
                code="ASSET_TURNOVER",
                name="Asset Turnover Ratio",
                category="EFFICIENCY",
                value=asset_turnover,
                display_unit="RATIO",
                formula="Revenue / Total Assets",
                interpretation=f"Generated {asset_turnover or '0.00'}x sales volume per dirham of deployed capital assets.",
                status="HEALTHY" if (asset_turnover and asset_turnover > Decimal("0.5000")) else "WARNING",
                trend="STABLE",
                benchmark_policy="Target >= 0.50x",
                data_sufficiency=DataSufficiencyStatus.COMPLETE.value,
                supporting_sources=["Balance Sheet", "Income Statement"],
            ))

        # ----------------------------------------------------------------------
        # COMPUTE PILLAR AND COMPOSITE SCORES (0 - 100)
        # ----------------------------------------------------------------------
        def score_pillar(cat: str) -> Decimal:
            cat_metrics = [m for m in metrics if m.category == cat and m.status != "DATA_UNAVAILABLE" and m.status != "NOT_APPLICABLE"]
            if not cat_metrics:
                return Decimal("50.00")
            points = Decimal("0.00")
            for m in cat_metrics:
                if m.status == "HEALTHY":
                    points += Decimal("100.00")
                elif m.status == "WARNING":
                    points += Decimal("60.00")
                elif m.status == "CRITICAL":
                    points += Decimal("20.00")
            return Decimal(str(round(float(points / len(cat_metrics)), 2)))

        prof_score = score_pillar("PROFITABILITY")
        liq_score = score_pillar("LIQUIDITY")
        solv_score = score_pillar("SOLVENCY")
        eff_score = score_pillar("EFFICIENCY")

        overall_score = Decimal(str(round(float(
            prof_score * Decimal("0.30") +
            liq_score * Decimal("0.30") +
            solv_score * Decimal("0.20") +
            eff_score * Decimal("0.20")
        ), 2)))

        if overall_score >= Decimal("80.00"):
            overall_status = "EXCELLENT"
        elif overall_score >= Decimal("65.00"):
            overall_status = "HEALTHY"
        elif overall_score >= Decimal("50.00"):
            overall_status = "WATCHLIST"
        else:
            overall_status = "DISTRESSED"

        # Formulate executive findings
        findings.append(f"Overall CFO health rating is {overall_status} ({overall_score}/100).")
        if liq_score < Decimal("60.00"):
            findings.append("Liquidity pressure detected: monitor near-term working capital and payable commitments.")
        if prof_score >= Decimal("75.00"):
            findings.append("Robust operating margins supporting sustained capital reinvestment.")
        if ccc is not None and ccc > policy["ccc_warning_days"]:
            findings.append(f"Extended cash conversion cycle of {ccc} days warrants receivables and inventory optimization.")

        # Persist snapshot if requested
        if save_snapshot:
            snapshot = FinancialHealthSnapshot(
                business_id=business_id,
                as_of_date=period_end,
                profitability_score=prof_score,
                liquidity_score=liq_score,
                solvency_score=solv_score,
                efficiency_score=eff_score,
                overall_score=overall_score,
                metrics_payload={"metrics": [m.to_dict() for m in metrics]},
                data_sufficiency_status="COMPLETE" if not warnings else "PARTIAL",
            )
            db.add(snapshot)
            db.flush()

        return CFORadarReport(
            business_id=business_id,
            as_of_date=period_end,
            period_start=period_start,
            period_end=period_end,
            profitability_score=prof_score,
            liquidity_score=liq_score,
            solvency_score=solv_score,
            efficiency_score=eff_score,
            overall_health_score=overall_score,
            overall_status=overall_status,
            metrics=metrics,
            summary_findings=findings,
            missing_data_warnings=warnings,
        )
