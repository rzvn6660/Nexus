"""Valuation & Investment Analysis Workspace (Phase 4C).

Implements institutional corporate finance valuation models:
1. Discounted Cash Flow (DCF) with 5-year Free Cash Flow to Firm (FCFF).
2. Weighted Average Cost of Capital (WACC) parameterization.
3. Terminal Value via Gordon Growth Model and Exit Multiples.
4. Enterprise Value to Equity Value bridge (Net Debt deduction).
5. 5x5 Valuation Sensitivity Matrix (WACC vs. Terminal Growth Rate).

Regulatory & Governance Boundary:
Valuation outputs are purely educational and indicative models for internal strategic decision-making.
They do not constitute certified appraisals, fairness opinions, securities solicitations, or investment advice.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy.orm import Session

from app.models.finance.intelligence import ValuationModel
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService


@dataclass
class ForecastCashFlowYear:
    year: int
    ebit: Decimal
    tax_rate: Decimal
    nopat: Decimal  # EBIT * (1 - tax_rate)
    depreciation: Decimal
    capex: Decimal
    change_in_nwc: Decimal
    free_cash_flow_to_firm: Decimal
    discount_period: Decimal
    discount_factor: Decimal
    present_value: Decimal

    def to_dict(self) -> Dict[str, Any]:
        return {
            "year": self.year,
            "ebit": str(self.ebit),
            "tax_rate": str(self.tax_rate),
            "nopat": str(self.nopat),
            "depreciation": str(self.depreciation),
            "capex": str(self.capex),
            "change_in_nwc": str(self.change_in_nwc),
            "free_cash_flow_to_firm": str(self.free_cash_flow_to_firm),
            "discount_period": str(self.discount_period),
            "discount_factor": str(self.discount_factor),
            "present_value": str(self.present_value),
        }


@dataclass
class DCFValuationReport:
    business_id: str
    valuation_date: date
    currency: str
    forecast_years: int
    discount_rate_wacc: Decimal
    terminal_growth_rate: Decimal
    present_value_of_forecast_cash_flows: Decimal
    terminal_year_fcf: Decimal
    terminal_value_undiscounted: Decimal
    present_value_of_terminal_value: Decimal
    enterprise_value: Decimal
    total_debt: Decimal
    cash_and_equivalents: Decimal
    net_debt: Decimal
    equity_value: Decimal
    projected_fcf_stream: List[ForecastCashFlowYear]
    sensitivity_wacc_vs_growth: List[List[Dict[str, Any]]]
    model_assumptions: Dict[str, Any]
    disclaimer: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "valuation_date": self.valuation_date.isoformat(),
            "currency": self.currency,
            "forecast_years": self.forecast_years,
            "discount_rate_wacc": str(self.discount_rate_wacc),
            "terminal_growth_rate": str(self.terminal_growth_rate),
            "present_value_of_forecast_cash_flows": str(self.present_value_of_forecast_cash_flows),
            "terminal_year_fcf": str(self.terminal_year_fcf),
            "terminal_value_undiscounted": str(self.terminal_value_undiscounted),
            "present_value_of_terminal_value": str(self.present_value_of_terminal_value),
            "enterprise_value": str(self.enterprise_value),
            "total_debt": str(self.total_debt),
            "cash_and_equivalents": str(self.cash_and_equivalents),
            "net_debt": str(self.net_debt),
            "equity_value": str(self.equity_value),
            "projected_fcf_stream": [f.to_dict() for f in self.projected_fcf_stream],
            "sensitivity_wacc_vs_growth": self.sensitivity_wacc_vs_growth,
            "model_assumptions": self.model_assumptions,
            "disclaimer": self.disclaimer,
        }


class ValuationService:
    """Service performing discounted cash flow and sensitivity valuation models."""

    DISCLAIMER_TEXT = (
        "Indicative educational valuation model only. NEXUS Finance Brain does not provide certified business appraisals, "
        "fairness opinions, investment advice, or trading execution. Values are mathematical extrapolations of user assumptions."
    )

    @classmethod
    def compute_dcf_valuation(
        cls,
        db: Session,
        business_id: str,
        as_of_date: date,
        base_ebit: Decimal,
        revenue_growth_rate: Decimal = Decimal("0.1000"),
        ebit_margin: Decimal = Decimal("0.1500"),
        annual_depreciation: Decimal = Decimal("5000.0000"),
        annual_capex: Decimal = Decimal("5000.0000"),
        annual_delta_nwc: Decimal = Decimal("2000.0000"),
        tax_rate: Decimal = Decimal("0.0000"),
        discount_rate_wacc: Decimal = Decimal("0.1200"),  # 12% WACC
        terminal_growth_rate: Decimal = Decimal("0.0250"),  # 2.5% Long-term GDP rate
        forecast_horizon_years: int = 5,
        persist_in_db: bool = False,
    ) -> DCFValuationReport:
        """Perform 5-year DCF valuation with Gordon Growth Terminal Value and sensitivity grid."""
        # 1. Fetch current cash and debt from Balance Sheet
        bs = FinancialStatementService.generate_balance_sheet(db=db, business_id=business_id, as_of_date=as_of_date)
        b_data = FinancialIntelligenceService.parse_bs_summary(bs)
        cash_balance = b_data["cash_and_equivalents"]
        total_debt = b_data["total_debt"]

        net_debt = total_debt - cash_balance

        # 2. Project 5-year Free Cash Flow to Firm (FCFF)
        fcf_stream: List[ForecastCashFlowYear] = []
        pv_fcf_sum = Decimal("0.0000")
        current_ebit = base_ebit

        for year in range(1, forecast_horizon_years + 1):
            current_ebit = current_ebit * (Decimal("1.0000") + revenue_growth_rate)
            nopat = current_ebit * (Decimal("1.0000") - tax_rate)
            fcff = nopat + annual_depreciation - annual_capex - annual_delta_nwc

            # Discount factor = 1 / (1 + WACC)^year
            disc_factor = Decimal(str(1.0 / ((1.0 + float(discount_rate_wacc)) ** year)))
            pv_fcff = fcff * disc_factor
            pv_fcf_sum += pv_fcff

            fcf_stream.append(ForecastCashFlowYear(
                year=year,
                ebit=Decimal(str(round(float(current_ebit), 2))),
                tax_rate=tax_rate,
                nopat=Decimal(str(round(float(nopat), 2))),
                depreciation=annual_depreciation,
                capex=annual_capex,
                change_in_nwc=annual_delta_nwc,
                free_cash_flow_to_firm=Decimal(str(round(float(fcff), 2))),
                discount_period=Decimal(str(year)),
                discount_factor=Decimal(str(round(float(disc_factor), 4))),
                present_value=Decimal(str(round(float(pv_fcff), 2))),
            ))

        # 3. Terminal Value Calculation (Gordon Growth Model)
        # TV = [FCFF_5 * (1 + g)] / (WACC - g)
        if terminal_growth_rate >= discount_rate_wacc:
            raise ValueError(
                f"Gordon Growth constraint violated: WACC ({discount_rate_wacc}) must be strictly greater than "
                f"terminal growth rate ({terminal_growth_rate}). Geometric series diverges when g >= WACC."
            )

        last_year_fcf = fcf_stream[-1].free_cash_flow_to_firm
        denom = discount_rate_wacc - terminal_growth_rate

        undiscounted_tv = (last_year_fcf * (Decimal("1.0000") + terminal_growth_rate)) / denom
        terminal_disc_factor = Decimal(str(1.0 / ((1.0 + float(discount_rate_wacc)) ** forecast_horizon_years)))
        pv_terminal_val = undiscounted_tv * terminal_disc_factor

        # 4. Enterprise Value & Equity Value Bridge
        enterprise_val = pv_fcf_sum + pv_terminal_val
        equity_val = enterprise_val - net_debt

        # 5. 5x5 Sensitivity Grid: WACC (+-2%) vs Terminal Growth (+-1%)
        wacc_steps = [
            discount_rate_wacc - Decimal("0.0200"),
            discount_rate_wacc - Decimal("0.0100"),
            discount_rate_wacc,
            discount_rate_wacc + Decimal("0.0100"),
            discount_rate_wacc + Decimal("0.0200"),
        ]
        growth_steps = [
            terminal_growth_rate - Decimal("0.0100"),
            terminal_growth_rate - Decimal("0.0050"),
            terminal_growth_rate,
            terminal_growth_rate + Decimal("0.0050"),
            terminal_growth_rate + Decimal("0.0100"),
        ]

        grid: List[List[Dict[str, Any]]] = []
        for w in wacc_steps:
            row_cells: List[Dict[str, Any]] = []
            for g in growth_steps:
                d = w - g
                if d > Decimal("0.0010"):
                    sim_tv = (last_year_fcf * (Decimal("1.0000") + g)) / d
                    sim_pv_tv = sim_tv * Decimal(str(1.0 / ((1.0 + float(w)) ** forecast_horizon_years)))
                    # Recalculate PV of FCF with new WACC
                    sim_pv_fcf = sum(
                        (f.free_cash_flow_to_firm * Decimal(str(1.0 / ((1.0 + float(w)) ** f.year))) for f in fcf_stream),
                        Decimal("0.0000")
                    )
                    sim_ev = sim_pv_fcf + sim_pv_tv
                    sim_eq = sim_ev - net_debt
                else:
                    sim_ev = Decimal("0.0000")
                    sim_eq = Decimal("0.0000")

                row_cells.append({
                    "wacc": str(w),
                    "growth_rate": str(g),
                    "enterprise_value": str(round(float(sim_ev), 2)),
                    "equity_value": str(round(float(sim_eq), 2)),
                })
            grid.append(row_cells)

        assumptions = {
            "base_ebit": str(base_ebit),
            "revenue_growth_rate": str(revenue_growth_rate),
            "discount_rate_wacc": str(discount_rate_wacc),
            "terminal_growth_rate": str(terminal_growth_rate),
            "tax_rate": str(tax_rate),
            "annual_capex": str(annual_capex),
            "annual_depreciation": str(annual_depreciation),
            "net_debt": str(net_debt),
        }

        if persist_in_db:
            vm = ValuationModel(
                id=str(uuid4()),
                business_id=business_id,
                model_name="5-Year DCF Strategic Valuation",
                valuation_date=as_of_date,
                methodology="DCF",
                discount_rate_wacc=discount_rate_wacc,
                terminal_growth_rate=terminal_growth_rate,
                forecast_years=forecast_horizon_years,
                enterprise_value=Decimal(str(round(float(enterprise_val), 2))),
                equity_value=Decimal(str(round(float(equity_val), 2))),
                sensitivity_matrix={"grid": grid},
                assumptions_payload=assumptions,
                disclaimer=cls.DISCLAIMER_TEXT,
            )
            db.add(vm)
            db.flush()

        return DCFValuationReport(
            business_id=business_id,
            valuation_date=as_of_date,
            currency="AED",
            forecast_years=forecast_horizon_years,
            discount_rate_wacc=discount_rate_wacc,
            terminal_growth_rate=terminal_growth_rate,
            present_value_of_forecast_cash_flows=Decimal(str(round(float(pv_fcf_sum), 2))),
            terminal_year_fcf=Decimal(str(round(float(last_year_fcf), 2))),
            terminal_value_undiscounted=Decimal(str(round(float(undiscounted_tv), 2))),
            present_value_of_terminal_value=Decimal(str(round(float(pv_terminal_val), 2))),
            enterprise_value=Decimal(str(round(float(enterprise_val), 2))),
            total_debt=total_debt,
            cash_and_equivalents=cash_balance,
            net_debt=net_debt,
            equity_value=Decimal(str(round(float(equity_val), 2))),
            projected_fcf_stream=fcf_stream,
            sensitivity_wacc_vs_growth=grid,
            model_assumptions=assumptions,
            disclaimer=cls.DISCLAIMER_TEXT,
        )
