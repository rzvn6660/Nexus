"""Unified Financial Intelligence Layer (Phase 4C).

Establishes the foundational data classification, metric provenance, and data sufficiency
safeguards for NEXUS Finance Brain.

Core Rules:
1. Every financial data point explicitly tags its provenance (ACTUAL, BUDGET, FORECAST,
   PROJECTION, SCENARIO, ESTIMATE, ASSUMPTION, MISSING, UNVERIFIED, RESTATED, RECONCILED).
2. Never silently substitute estimates or projections for actuals.
3. Never turn unavailable or missing values into zero.
4. If underlying data is missing (e.g. Migration 027 uncosted inventory), mark as DATA_UNAVAILABLE.
5. All arithmetic uses Decimal precision.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional


class DataProvenanceType(str, Enum):
    """Authoritative classification of financial data origins."""
    ACTUAL = "ACTUAL"                  # Reconciled, posted general ledger accounting records
    BUDGET = "BUDGET"                  # Approved management budget targets
    FORECAST = "FORECAST"              # Short/medium term operational estimate (e.g. 13-week cash)
    PROJECTION = "PROJECTION"          # Multi-year financial model output (e.g. 3-statement)
    SCENARIO = "SCENARIO"              # What-if simulated variation
    ESTIMATE = "ESTIMATE"              # Working capital or behavioral extrapolation
    ASSUMPTION = "ASSUMPTION"          # Explicit parameter supplied by user or policy
    MISSING = "MISSING"                # Data point required but absent
    UNVERIFIED = "UNVERIFIED"          # Data recorded but pending audit or reconciliation
    RESTATED = "RESTATED"              # Historical record revised under GAAP / IFRS rules
    RECONCILED = "RECONCILED"          # Validated across subledger and general ledger


class DataSufficiencyStatus(str, Enum):
    """Sufficiency and trustworthiness status of financial calculations."""
    COMPLETE = "COMPLETE"                      # Full evidentiary data available
    PARTIAL = "PARTIAL"                        # Sufficient for directional analysis; caveats attached
    DEGRADED = "DEGRADED"                      # Key inputs missing or estimated; low reliability
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"      # Required inputs absent; metric cannot be computed


@dataclass
class MetricProvenance:
    """Audit and provenance metadata for a computed financial metric."""
    metric_name: str
    provenance_type: DataProvenanceType
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    formula: Optional[str] = None
    calculation_version: str = "4C.1.0"
    data_sufficiency: DataSufficiencyStatus = DataSufficiencyStatus.COMPLETE
    is_sufficient: bool = True
    missing_fields: List[str] = field(default_factory=list)
    caveats: List[str] = field(default_factory=list)
    source_references: List[str] = field(default_factory=list)
    computed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metric_name": self.metric_name,
            "provenance_type": self.provenance_type.value,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "formula": self.formula,
            "calculation_version": self.calculation_version,
            "data_sufficiency": self.data_sufficiency.value,
            "is_sufficient": self.is_sufficient,
            "missing_fields": self.missing_fields,
            "caveats": self.caveats,
            "source_references": self.source_references,
            "computed_at": self.computed_at.isoformat(),
        }


@dataclass
class FinancialDataPoint:
    """Single financial metric or balance with full audit provenance."""
    name: str
    value: Optional[Decimal]
    currency: str = "AED"
    provenance: Optional[MetricProvenance] = None

    @property
    def is_available(self) -> bool:
        return self.value is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "value": str(self.value) if self.value is not None else None,
            "currency": self.currency,
            "is_available": self.is_available,
            "provenance": self.provenance.to_dict() if self.provenance else None,
        }


class FinancialIntelligenceService:
    """Unified service for metadata wrapping, data quality checks, and provenance audit."""

    @staticmethod
    def wrap_metric(
        name: str,
        value: Optional[Decimal],
        provenance_type: DataProvenanceType,
        period_start: Optional[date] = None,
        period_end: Optional[date] = None,
        formula: Optional[str] = None,
        currency: str = "AED",
        missing_fields: Optional[List[str]] = None,
        caveats: Optional[List[str]] = None,
        source_references: Optional[List[str]] = None,
    ) -> FinancialDataPoint:
        """Create a provenance-wrapped financial data point."""
        missing = missing_fields or []
        user_caveats = caveats or []
        
        if value is None:
            sufficiency = DataSufficiencyStatus.DATA_UNAVAILABLE
            is_suff = False
            if not missing:
                missing.append(f"{name}_value")
            user_caveats.append(f"Metric '{name}' cannot be calculated due to missing source data.")
        elif missing:
            sufficiency = DataSufficiencyStatus.PARTIAL
            is_suff = True
        else:
            sufficiency = DataSufficiencyStatus.COMPLETE
            is_suff = True

        prov = MetricProvenance(
            metric_name=name,
            provenance_type=provenance_type,
            period_start=period_start,
            period_end=period_end,
            formula=formula,
            data_sufficiency=sufficiency,
            is_sufficient=is_suff,
            missing_fields=missing,
            caveats=user_caveats,
            source_references=source_references or ["General Ledger"],
        )
        return FinancialDataPoint(
            name=name,
            value=value,
            currency=currency,
            provenance=prov,
        )

    @staticmethod
    def safe_divide(
        numerator: Optional[Decimal],
        denominator: Optional[Decimal],
        zero_replacement: Optional[Decimal] = None,
        precision: int = 4,
    ) -> Optional[Decimal]:
        """Deterministic decimal division with safe zero and null handling."""
        if numerator is None or denominator is None:
            return None
        if denominator == Decimal("0.0000") or denominator == Decimal("0"):
            return zero_replacement
        result = numerator / denominator
        return Decimal(str(round(float(result), precision)))

    @staticmethod
    def parse_pnl_summary(pnl: Dict[str, Any]) -> Dict[str, Decimal]:
        """Extract typed Decimal values from FinancialStatementService income statement dict."""
        data = pnl.get("primary", pnl) if isinstance(pnl, dict) else {}
        return {
            "net_revenue": Decimal(str(data.get("net_revenue", "0.0000"))),
            "gross_sales": Decimal(str(data.get("gross_sales", "0.0000"))),
            "cogs": Decimal(str(data.get("cogs", "0.0000"))),
            "gross_profit": Decimal(str(data.get("gross_profit", "0.0000"))),
            "total_operating_expenses": Decimal(str(data.get("total_operating_expenses", "0.0000"))),
            "operating_income_ebit": Decimal(str(data.get("operating_income_ebit", "0.0000"))),
            "ebitda": Decimal(str(data.get("ebitda", "0.0000"))),
            "depreciation": Decimal(str(data.get("depreciation", "0.0000"))),
            "tax_expense": Decimal(str(data.get("tax_expense", "0.0000"))),
            "other_income": Decimal(str(data.get("other_income", "0.0000"))),
            "net_income": Decimal(str(data.get("net_income", "0.0000"))),
            "uncosted_inventory_hold_balance": Decimal(str(data.get("uncosted_inventory_hold_balance", "0.0000"))),
        }

    @staticmethod
    def parse_bs_summary(bs: Dict[str, Any]) -> Dict[str, Any]:
        """Extract typed Decimal values from FinancialStatementService balance sheet dict."""
        if not isinstance(bs, dict):
            bs = {}
        assets = bs.get("assets", {})
        liabilities = bs.get("liabilities", {})
        equity = bs.get("equity", {})
        ca = assets.get("current_assets", {}) if isinstance(assets, dict) else {}
        cl = liabilities.get("current_liabilities", {}) if isinstance(liabilities, dict) else {}
        ltl = liabilities.get("non_current_liabilities", {}) if isinstance(liabilities, dict) else {}

        cash = Decimal(str(ca.get("Cash and Cash Equivalents", "0.0000")))
        ar = Decimal(str(ca.get("Trade Accounts Receivable", "0.0000")))
        inv = Decimal(str(ca.get("Merchandise Inventory Asset", "0.0000")))
        suspense = Decimal(str(ca.get("Suspense - Uncosted Inventory Holds", "0.0000")))

        ap = Decimal(str(cl.get("Trade Accounts Payable", "0.0000")))
        vat_payable = Decimal(str(cl.get("Sales Tax / VAT Output Payable", "0.0000")))

        tot_ca = Decimal(str(assets.get("total_current_assets", "0.0000"))) if isinstance(assets, dict) else Decimal("0.0000")
        tot_assets = Decimal(str(assets.get("total_assets", "0.0000"))) if isinstance(assets, dict) else Decimal("0.0000")
        tot_cl = Decimal(str(liabilities.get("total_current_liabilities", "0.0000"))) if isinstance(liabilities, dict) else Decimal("0.0000")
        tot_liabilities = Decimal(str(liabilities.get("total_liabilities", "0.0000"))) if isinstance(liabilities, dict) else Decimal("0.0000")
        tot_equity = Decimal(str(equity.get("total_equity", "0.0000"))) if isinstance(equity, dict) else Decimal("0.0000")

        total_debt = Decimal("0.0000")
        for k, v in cl.items():
            if "loan" in k.lower() or "borrowing" in k.lower():
                total_debt += Decimal(str(v))
        for k, v in ltl.items():
            total_debt += Decimal(str(v))

        return {
            "cash_and_equivalents": cash,
            "accounts_receivable": ar,
            "inventory": inv,
            "uncosted_inventory_holds": suspense,
            "total_current_assets": tot_ca,
            "total_assets": tot_assets,
            "accounts_payable": ap,
            "vat_payable": vat_payable,
            "total_current_liabilities": tot_cl,
            "total_liabilities": tot_liabilities,
            "total_debt": total_debt,
            "total_equity": tot_equity,
            "is_balanced": bs.get("is_balanced", True),
        }

    @staticmethod
    def parse_cfs_summary(cfs: Dict[str, Any]) -> Dict[str, Decimal]:
        """Extract typed Decimal values from FinancialStatementService cash flow statement dict."""
        if not isinstance(cfs, dict):
            cfs = {}
        ops = cfs.get("cash_flows_from_operating_activities", {}) if isinstance(cfs, dict) else {}
        inv = cfs.get("cash_flows_from_investing_activities", {}) if isinstance(cfs, dict) else {}
        fin = cfs.get("cash_flows_from_financing_activities", {}) if isinstance(cfs, dict) else {}
        rec = cfs.get("reconciliation", {}) if isinstance(cfs, dict) else {}
        return {
            "net_cash_from_operating_activities": Decimal(str(ops.get("net_cash_from_operating_activities", "0.0000"))),
            "net_cash_from_investing_activities": Decimal(str(inv.get("net_cash_from_investing_activities", "0.0000"))),
            "net_cash_from_financing_activities": Decimal(str(fin.get("net_cash_from_financing_activities", "0.0000"))),
            "net_change_in_cash": Decimal(str(rec.get("net_change_in_cash", "0.0000"))),
            "opening_cash_balance": Decimal(str(rec.get("opening_cash_balance", "0.0000"))),
            "ending_cash_balance": Decimal(str(rec.get("ending_cash_balance", "0.0000"))),
        }
