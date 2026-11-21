"""Working Capital Intelligence & Diagnostics Service (Phase 4C).

Performs granular decomposition of the Cash Conversion Cycle (CCC = DSO + DIO - DPO),
identifies working capital drags across receivables, payables, and inventory, and
generates evidence-backed working capital optimization recommendations.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance.inventory_movement import InventoryMovement
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.payables_service import PayablesService
from app.services.finance.receivables_service import ReceivablesService


@dataclass
class WorkingCapitalRecommendation:
    code: str
    title: str
    focus_area: str  # RECEIVABLES, PAYABLES, INVENTORY, LIQUIDITY
    evidence_data: str
    expected_cash_unlocked: Decimal
    urgency: str  # HIGH, MEDIUM, LOW
    implementation_steps: List[str]
    risks_and_considerations: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "title": self.title,
            "focus_area": self.focus_area,
            "evidence_data": self.evidence_data,
            "expected_cash_unlocked": str(self.expected_cash_unlocked),
            "urgency": self.urgency,
            "implementation_steps": self.implementation_steps,
            "risks_and_considerations": self.risks_and_considerations,
        }


@dataclass
class WorkingCapitalReport:
    business_id: str
    as_of_date: date
    period_start: date
    period_end: date
    total_current_assets: Decimal
    total_current_liabilities: Decimal
    net_working_capital: Decimal
    dso_days: Decimal
    dio_days: Optional[Decimal]
    dpo_days: Decimal
    cash_conversion_cycle_days: Optional[Decimal]
    ar_total_balance: Decimal
    ar_past_due_balance: Decimal
    ar_past_due_percent: Decimal
    ap_total_balance: Decimal
    ap_past_due_balance: Decimal
    inventory_balance: Decimal
    slow_moving_inventory_count: int
    recommendations: List[WorkingCapitalRecommendation]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "as_of_date": self.as_of_date.isoformat(),
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "total_current_assets": str(self.total_current_assets),
            "total_current_liabilities": str(self.total_current_liabilities),
            "net_working_capital": str(self.net_working_capital),
            "dso_days": str(self.dso_days),
            "dio_days": str(self.dio_days) if self.dio_days is not None else None,
            "dpo_days": str(self.dpo_days),
            "cash_conversion_cycle_days": str(self.cash_conversion_cycle_days) if self.cash_conversion_cycle_days is not None else None,
            "ar_total_balance": str(self.ar_total_balance),
            "ar_past_due_balance": str(self.ar_past_due_balance),
            "ar_past_due_percent": str(self.ar_past_due_percent),
            "ap_total_balance": str(self.ap_total_balance),
            "ap_past_due_balance": str(self.ap_past_due_balance),
            "inventory_balance": str(self.inventory_balance),
            "slow_moving_inventory_count": self.slow_moving_inventory_count,
            "recommendations": [r.to_dict() for r in self.recommendations],
        }


class WorkingCapitalService:
    """Service analyzing operational liquidity cycles and working capital levers."""

    @classmethod
    def analyze_working_capital(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
    ) -> WorkingCapitalReport:
        """Execute detailed working capital diagnostics from operational subledgers and GL."""
        # 1. Fetch statements
        bs = FinancialStatementService.generate_balance_sheet(
            db=db, business_id=business_id, as_of_date=end_date
        )
        pnl = FinancialStatementService.generate_income_statement(
            db=db, business_id=business_id, start_date=start_date, end_date=end_date
        )

        days_in_period = Decimal(str(max((end_date - start_date).days, 1)))

        b_data = FinancialIntelligenceService.parse_bs_summary(bs)
        p_data = FinancialIntelligenceService.parse_pnl_summary(pnl)

        total_ca = b_data["total_current_assets"]
        total_cl = b_data["total_current_liabilities"]
        nwc = total_ca - total_cl

        ar_balance = b_data["accounts_receivable"]
        ap_balance = b_data["accounts_payable"]
        inv_balance = b_data["inventory"]

        rev = p_data["net_revenue"]
        cogs = p_data["cogs"]
        total_opex = p_data["total_operating_expenses"]

        # Subledger Aging Reports
        ar_aging = ReceivablesService.get_ar_aging_report(db=db, business_id=business_id, as_of_date=end_date)
        ap_aging = PayablesService.get_ap_aging_report(db=db, business_id=business_id, as_of_date=end_date)

        ar_summary = ar_aging.get("summary", {}) if isinstance(ar_aging, dict) else {}
        ap_summary = ap_aging.get("summary", {}) if isinstance(ap_aging, dict) else {}

        ar_30 = Decimal(str(ar_summary.get("days_31_60", "0.0000")))
        ar_60 = Decimal(str(ar_summary.get("days_61_90", "0.0000")))
        ar_90 = Decimal(str(ar_summary.get("days_91_plus", "0.0000")))
        ar_tot = Decimal(str(ar_summary.get("total_outstanding", "0.0000")))
        ar_past_due = ar_30 + ar_60 + ar_90
        ar_past_due_pct = (
            FinancialIntelligenceService.safe_divide(ar_past_due, ar_tot, Decimal("0.0000")) or Decimal("0.0000")
        )

        ap_30 = Decimal(str(ap_summary.get("days_31_60", "0.0000")))
        ap_60 = Decimal(str(ap_summary.get("days_61_90", "0.0000")))
        ap_90 = Decimal(str(ap_summary.get("days_91_plus", "0.0000")))
        ap_tot = Decimal(str(ap_summary.get("total_outstanding", "0.0000")))
        ap_past_due = ap_30 + ap_60 + ap_90

        # Efficiency Days
        dso = Decimal("0.0000")
        if rev > Decimal("0.0000"):
            dso = Decimal(str(round(float((ar_balance / rev) * days_in_period), 2)))

        dpo = Decimal("0.0000")
        dpo_basis = cogs if cogs > Decimal("0.0000") else total_opex
        if dpo_basis > Decimal("0.0000"):
            dpo = Decimal(str(round(float((ap_balance / dpo_basis) * days_in_period), 2)))

        dio = None
        if cogs > Decimal("0.0000"):
            dio = Decimal(str(round(float((inv_balance / cogs) * days_in_period), 2)))

        ccc = None
        if dio is not None:
            ccc = dso + dio - dpo

        # Query slow-moving inventory items (items without outgoing movements in the last 60 days)
        cutoff_date = end_date - timedelta(days=60)
        recent_movement_products = db.execute(
            select(InventoryMovement.product_id).where(
                InventoryMovement.business_id == business_id,
                InventoryMovement.movement_date >= cutoff_date,
            ).distinct()
        ).scalars().all()
        recent_prod_ids = set(p for p in recent_movement_products if p is not None)

        all_products_with_stock = db.execute(
            select(InventoryMovement.product_id).where(
                InventoryMovement.business_id == business_id,
            ).distinct()
        ).scalars().all()
        all_prod_ids = set(p for p in all_products_with_stock if p is not None)

        slow_moving_count = len(all_prod_ids - recent_prod_ids)

        # Formulate actionable, evidence-backed recommendations
        recommendations: List[WorkingCapitalRecommendation] = []

        if ar_past_due > Decimal("0.0000") or dso > Decimal("45.0000"):
            basis_amt = ar_past_due if ar_past_due > Decimal("0.0000") else ar_balance
            cash_unlock = basis_amt * Decimal("0.5000")
            recommendations.append(WorkingCapitalRecommendation(
                code="REC-AR-COLLECT",
                title="Accelerate Receivables Collection and Credit Terms Enforcement",
                focus_area="RECEIVABLES",
                evidence_data=f"DSO stands at {dso} days with AED {basis_amt:,.2f} tied up in receivables.",
                expected_cash_unlocked=cash_unlock,
                urgency="HIGH" if dso > Decimal("60.0000") else "MEDIUM",
                implementation_steps=[
                    "Send automated statement reminders to customers with outstanding balances.",
                    "Offer 2% early payment discount (2/10 net 30) for immediate bank settlement.",
                    "Review credit limits for accounts exceeding payment milestones.",
                ],
                risks_and_considerations="Early settlement discounts incur a nominal 2% finance concession but unlock immediate working capital without debt.",
            ))

        if dpo < Decimal("30.0000") and ap_balance > Decimal("0.0000"):
            # Vendor terms optimization
            recommendations.append(WorkingCapitalRecommendation(
                code="REC-AP-TERMS",
                title="Renegotiate Vendor Payment Terms to Net-30/45",
                focus_area="PAYABLES",
                evidence_data=f"Current DPO is only {dpo} days, indicating premature disbursements.",
                expected_cash_unlocked=ap_balance * Decimal("0.2500"),
                urgency="MEDIUM",
                implementation_steps=[
                    "Align vendor payment cadence with contractual credit terms (do not disburse before Net 30).",
                    "Request 45-day terms from top 3 suppliers based on repeat purchasing loyalty.",
                ],
                risks_and_considerations="Preserve supplier trust; strictly honor contractual deadlines to avoid supply disruptions.",
            ))

        if slow_moving_count > 0:
            recommendations.append(WorkingCapitalRecommendation(
                code="REC-INV-SLOW",
                title="Liquidate Slow-Moving Inventory SKUs",
                focus_area="INVENTORY",
                evidence_data=f"{slow_moving_count} product SKUs recorded zero stock movements in the past 60 days.",
                expected_cash_unlocked=inv_balance * Decimal("0.1500"),
                urgency="MEDIUM",
                implementation_steps=[
                    "Bundle stagnant items with high-velocity fast movers as promotional packages.",
                    "Run clearance discount to convert stagnant holding cost into liquid cash.",
                    "Pause automated reordering for dormant SKU categories.",
                ],
                risks_and_considerations="Deep discounting may depress gross margins temporarily but avoids long-term obsolescence write-downs.",
            ))

        return WorkingCapitalReport(
            business_id=business_id,
            as_of_date=end_date,
            period_start=start_date,
            period_end=end_date,
            total_current_assets=total_ca,
            total_current_liabilities=total_cl,
            net_working_capital=nwc,
            dso_days=dso,
            dio_days=dio,
            dpo_days=dpo,
            cash_conversion_cycle_days=ccc,
            ar_total_balance=ar_tot,
            ar_past_due_balance=ar_past_due,
            ar_past_due_percent=ar_past_due_pct,
            ap_total_balance=ap_tot,
            ap_past_due_balance=ap_past_due,
            inventory_balance=inv_balance,
            slow_moving_inventory_count=slow_moving_count,
            recommendations=recommendations,
        )
