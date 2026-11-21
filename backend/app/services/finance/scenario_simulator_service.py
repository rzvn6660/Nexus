"""Strategic Scenario & Sensitivity Simulator Service (Phase 4C).

Provides multi-scenario modeling (Base, Optimistic, Pessimistic, Custom) and 2D sensitivity
matrices across pricing, cost inflation, payroll, and collection shifts.

Strict Isolation Guarantee:
All calculations are performed strictly in-memory or persisted in dedicated simulation tables.
Scenario evaluations NEVER post journal entries, modify ledger balances, or alter historical actuals.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy.orm import Session

from app.models.finance.intelligence import (
    FinancialScenario,
    FinancialScenarioAssumption,
)
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService


@dataclass
class ScenarioSimulationOutput:
    scenario_id: Optional[str]
    scenario_name: str
    scenario_type: str  # BASE, OPTIMISTIC, PESSIMISTIC, CUSTOM
    revenue: Decimal
    gross_profit: Decimal
    gross_margin: Decimal
    operating_expenses: Decimal
    ebit: Decimal
    net_income: Decimal
    projected_ending_cash: Decimal
    net_working_capital: Decimal
    break_even_revenue: Decimal
    revenue_impact_vs_base: Decimal
    net_income_impact_vs_base: Decimal
    cash_impact_vs_base: Decimal
    liquidity_risk_level: str  # LOW, MODERATE, HIGH, CRITICAL
    driver_assumptions: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "scenario_name": self.scenario_name,
            "scenario_type": self.scenario_type,
            "revenue": str(self.revenue),
            "gross_profit": str(self.gross_profit),
            "gross_margin": str(self.gross_margin),
            "operating_expenses": str(self.operating_expenses),
            "ebit": str(self.ebit),
            "net_income": str(self.net_income),
            "projected_ending_cash": str(self.projected_ending_cash),
            "net_working_capital": str(self.net_working_capital),
            "break_even_revenue": str(self.break_even_revenue),
            "revenue_impact_vs_base": str(self.revenue_impact_vs_base),
            "net_income_impact_vs_base": str(self.net_income_impact_vs_base),
            "cash_impact_vs_base": str(self.cash_impact_vs_base),
            "liquidity_risk_level": self.liquidity_risk_level,
            "driver_assumptions": self.driver_assumptions,
        }


@dataclass
class SensitivityCell:
    row_driver_value: Decimal
    col_driver_value: Decimal
    projected_net_income: Decimal
    projected_ending_cash: Decimal
    is_profitable: bool


@dataclass
class SensitivityMatrixResult:
    row_driver_name: str
    row_driver_unit: str
    row_steps: List[Decimal]
    col_driver_name: str
    col_driver_unit: str
    col_steps: List[Decimal]
    grid: List[List[Dict[str, Any]]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_driver_name": self.row_driver_name,
            "row_driver_unit": self.row_driver_unit,
            "row_steps": [str(s) for s in self.row_steps],
            "col_driver_name": self.col_driver_name,
            "col_driver_unit": self.col_driver_unit,
            "col_steps": [str(s) for s in self.col_steps],
            "grid": self.grid,
        }


@dataclass
class ScenarioComparisonReport:
    business_id: str
    as_of_date: date
    base_case: ScenarioSimulationOutput
    scenarios: List[ScenarioSimulationOutput]
    sensitivity_analysis: Optional[SensitivityMatrixResult]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "as_of_date": self.as_of_date.isoformat(),
            "base_case": self.base_case.to_dict(),
            "scenarios": [s.to_dict() for s in self.scenarios],
            "sensitivity_analysis": self.sensitivity_analysis.to_dict() if self.sensitivity_analysis else None,
        }


class ScenarioSimulatorService:
    """Service simulating multi-factor financial outcomes without mutating general ledger actuals."""

    @classmethod
    def simulate_scenario(
        cls,
        base_revenue: Decimal,
        base_cogs: Decimal,
        base_opex: Decimal,
        base_cash: Decimal,
        base_ar: Decimal,
        base_inv: Decimal,
        base_ap: Decimal,
        revenue_growth_pct: Decimal = Decimal("0.0000"),
        price_change_pct: Decimal = Decimal("0.0000"),
        price_elasticity: Decimal = Decimal("0.0000"),  # % volume change per % price change (typically negative)
        cogs_inflation_pct: Decimal = Decimal("0.0000"),
        payroll_increase_pct: Decimal = Decimal("0.0000"),
        discretionary_opex_pct: Decimal = Decimal("0.0000"),
        capex_addition: Decimal = Decimal("0.0000"),
        dso_days_delta: Decimal = Decimal("0.0000"),
        dpo_days_delta: Decimal = Decimal("0.0000"),
        tax_rate: Decimal = Decimal("0.0000"),
        scenario_name: str = "SIMULATION",
        scenario_type: str = "CUSTOM",
        scenario_id: Optional[str] = None,
    ) -> ScenarioSimulationOutput:
        """Simulate single scenario outcome in-memory."""
        # 1. Revenue modeling: combined growth + price change adjusted for elasticity
        volume_factor = Decimal("1.0000") + revenue_growth_pct + (price_change_pct * price_elasticity)
        realized_price_factor = Decimal("1.0000") + price_change_pct
        sim_revenue = base_revenue * volume_factor * realized_price_factor

        # 2. Cost modeling: COGS scales with volume and inflation
        sim_cogs = base_cogs * volume_factor * (Decimal("1.0000") + cogs_inflation_pct)
        sim_gp = sim_revenue - sim_cogs
        sim_gm = FinancialIntelligenceService.safe_divide(sim_gp, sim_revenue, Decimal("0.0000")) or Decimal("0.0000")

        # 3. OPEX modeling: baseline split into fixed and payroll
        payroll_portion = base_opex * Decimal("0.6000")
        other_opex = base_opex * Decimal("0.4000")
        sim_payroll = payroll_portion * (Decimal("1.0000") + payroll_increase_pct)
        sim_other_opex = other_opex * (Decimal("1.0000") + discretionary_opex_pct)
        sim_opex = sim_payroll + sim_other_opex

        sim_ebit = sim_gp - sim_opex
        tax = max(Decimal("0.0000"), sim_ebit * tax_rate)
        sim_net_income = sim_ebit - tax

        # 4. Working Capital shifts
        # AR shift
        delta_ar = (sim_revenue / Decimal("365.0000")) * dso_days_delta
        sim_ar = base_ar + delta_ar

        # AP shift
        delta_ap = (sim_cogs / Decimal("365.0000")) * dpo_days_delta
        sim_ap = base_ap + delta_ap

        sim_inv = base_inv * volume_factor
        sim_nwc = (base_cash + sim_ar + sim_inv) - sim_ap

        # 5. Cash generation & ending cash
        # Cash flow from operations = Net Income - delta_ar - delta_inv + delta_ap
        ocf = sim_net_income - delta_ar - (sim_inv - base_inv) + delta_ap
        sim_ending_cash = base_cash + ocf - capex_addition

        # 6. Break-even revenue
        # Fixed costs = sim_opex; Contribution Margin Ratio = (Revenue - COGS) / Revenue
        cm_ratio = sim_gm
        if cm_ratio > Decimal("0.0000"):
            be_rev = sim_opex / cm_ratio
        else:
            be_rev = Decimal("0.0000")

        # Liquidity Risk Classification
        if sim_ending_cash < Decimal("0.0000"):
            liq_risk = "CRITICAL"
        elif sim_ending_cash < Decimal("10000.0000"):
            liq_risk = "HIGH"
        elif sim_ending_cash < Decimal("25000.0000"):
            liq_risk = "MODERATE"
        else:
            liq_risk = "LOW"

        driver_payload = {
            "revenue_growth_pct": str(revenue_growth_pct),
            "price_change_pct": str(price_change_pct),
            "price_elasticity": str(price_elasticity),
            "cogs_inflation_pct": str(cogs_inflation_pct),
            "payroll_increase_pct": str(payroll_increase_pct),
            "discretionary_opex_pct": str(discretionary_opex_pct),
            "capex_addition": str(capex_addition),
            "dso_days_delta": str(dso_days_delta),
            "dpo_days_delta": str(dpo_days_delta),
        }

        return ScenarioSimulationOutput(
            scenario_id=scenario_id,
            scenario_name=scenario_name,
            scenario_type=scenario_type,
            revenue=Decimal(str(round(float(sim_revenue), 2))),
            gross_profit=Decimal(str(round(float(sim_gp), 2))),
            gross_margin=Decimal(str(round(float(sim_gm), 4))),
            operating_expenses=Decimal(str(round(float(sim_opex), 2))),
            ebit=Decimal(str(round(float(sim_ebit), 2))),
            net_income=Decimal(str(round(float(sim_net_income), 2))),
            projected_ending_cash=Decimal(str(round(float(sim_ending_cash), 2))),
            net_working_capital=Decimal(str(round(float(sim_nwc), 2))),
            break_even_revenue=Decimal(str(round(float(be_rev), 2))),
            revenue_impact_vs_base=Decimal("0.0000"),  # calculated by caller
            net_income_impact_vs_base=Decimal("0.0000"),
            cash_impact_vs_base=Decimal("0.0000"),
            liquidity_risk_level=liq_risk,
            driver_assumptions=driver_payload,
        )

    @classmethod
    def run_suite_and_sensitivity(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
    ) -> ScenarioComparisonReport:
        """Run full standard scenario suite (Base, Optimistic, Pessimistic) + 5x5 sensitivity matrix."""
        # 1. Baseline actuals from GL & statements
        bs = FinancialStatementService.generate_balance_sheet(db=db, business_id=business_id, as_of_date=end_date)
        pnl = FinancialStatementService.generate_income_statement(db=db, business_id=business_id, start_date=start_date, end_date=end_date)

        p_data = FinancialIntelligenceService.parse_pnl_summary(pnl)
        b_data = FinancialIntelligenceService.parse_bs_summary(bs)

        b_rev = p_data["net_revenue"]
        b_cogs = p_data["cogs"]
        b_opex = p_data["total_operating_expenses"]
        b_cash = b_data["cash_and_equivalents"]
        b_ar = b_data["accounts_receivable"]
        b_inv = b_data["inventory"]
        b_ap = b_data["accounts_payable"]

        # Base case (0% change)
        base = cls.simulate_scenario(
            base_revenue=b_rev,
            base_cogs=b_cogs,
            base_opex=b_opex,
            base_cash=b_cash,
            base_ar=b_ar,
            base_inv=b_inv,
            base_ap=b_ap,
            scenario_name="Base Case (Current Actual Run-Rate)",
            scenario_type="BASE",
        )

        # Optimistic case: +15% revenue, 0% cost inflation, faster collections (-5 days DSO)
        opt = cls.simulate_scenario(
            base_revenue=b_rev,
            base_cogs=b_cogs,
            base_opex=b_opex,
            base_cash=b_cash,
            base_ar=b_ar,
            base_inv=b_inv,
            base_ap=b_ap,
            revenue_growth_pct=Decimal("0.1500"),
            cogs_inflation_pct=Decimal("0.0000"),
            payroll_increase_pct=Decimal("0.0500"),
            dso_days_delta=Decimal("-5.0000"),
            scenario_name="Optimistic Growth & Lean Execution",
            scenario_type="OPTIMISTIC",
        )
        opt.revenue_impact_vs_base = opt.revenue - base.revenue
        opt.net_income_impact_vs_base = opt.net_income - base.net_income
        opt.cash_impact_vs_base = opt.projected_ending_cash - base.projected_ending_cash

        # Pessimistic case: -15% revenue, +8% cost inflation, collection delay (+14 days DSO)
        pess = cls.simulate_scenario(
            base_revenue=b_rev,
            base_cogs=b_cogs,
            base_opex=b_opex,
            base_cash=b_cash,
            base_ar=b_ar,
            base_inv=b_inv,
            base_ap=b_ap,
            revenue_growth_pct=Decimal("-0.1500"),
            cogs_inflation_pct=Decimal("0.0800"),
            payroll_increase_pct=Decimal("0.0300"),
            dso_days_delta=Decimal("14.0000"),
            scenario_name="Stressed Downside (Contraction & Inflation)",
            scenario_type="PESSIMISTIC",
        )
        pess.revenue_impact_vs_base = pess.revenue - base.revenue
        pess.net_income_impact_vs_base = pess.net_income - base.net_income
        pess.cash_impact_vs_base = pess.projected_ending_cash - base.projected_ending_cash

        # 2. 5x5 Sensitivity Matrix: Revenue Growth vs COGS Inflation
        rev_steps = [Decimal("-0.2000"), Decimal("-0.1000"), Decimal("0.0000"), Decimal("0.1000"), Decimal("0.2000")]
        cogs_steps = [Decimal("-0.0500"), Decimal("0.0000"), Decimal("0.0500"), Decimal("0.1000"), Decimal("0.1500")]

        grid: List[List[Dict[str, Any]]] = []
        for r_growth in rev_steps:
            row_cells: List[Dict[str, Any]] = []
            for c_inf in cogs_steps:
                cell_sim = cls.simulate_scenario(
                    base_revenue=b_rev,
                    base_cogs=b_cogs,
                    base_opex=b_opex,
                    base_cash=b_cash,
                    base_ar=b_ar,
                    base_inv=b_inv,
                    base_ap=b_ap,
                    revenue_growth_pct=r_growth,
                    cogs_inflation_pct=c_inf,
                )
                row_cells.append({
                    "revenue_growth": str(r_growth),
                    "cogs_inflation": str(c_inf),
                    "net_income": str(cell_sim.net_income),
                    "ending_cash": str(cell_sim.projected_ending_cash),
                    "is_profitable": cell_sim.net_income > Decimal("0.0000"),
                })
            grid.append(row_cells)

        sensitivity = SensitivityMatrixResult(
            row_driver_name="Revenue Growth Rate",
            row_driver_unit="PERCENTAGE",
            row_steps=rev_steps,
            col_driver_name="COGS Inflation Rate",
            col_driver_unit="PERCENTAGE",
            col_steps=cogs_steps,
            grid=grid,
        )

        return ScenarioComparisonReport(
            business_id=business_id,
            as_of_date=end_date,
            base_case=base,
            scenarios=[opt, pess],
            sensitivity_analysis=sensitivity,
        )
