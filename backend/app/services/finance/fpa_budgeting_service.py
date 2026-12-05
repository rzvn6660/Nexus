"""Financial Planning & Analysis (FP&A) Budgeting and Variance Engine (Phase 4C).

Supports annual and monthly budgets, multi-version revisions, formal approval workflows,
and multi-category actual-vs-budget variance analysis with evidence-backed root-cause
investigation and favorable/unfavorable classification.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance.account import Account, AccountType
from app.models.finance.intelligence import FinancialBudget, FinancialBudgetLine
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService


class FPABudgetError(Exception):
    """Domain error raised during FP&A budget operations."""
    pass


@dataclass
class VarianceLineItem:
    """Individual category or account variance comparison."""
    category: str
    account_id: Optional[str]
    account_name: str
    budgeted_amount: Decimal
    actual_amount: Decimal
    absolute_variance: Decimal
    percentage_variance: Optional[Decimal]
    variance_classification: str  # FAVOURABLE, UNFAVOURABLE, NEUTRAL
    is_significant: bool
    investigation_notes: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "account_id": self.account_id,
            "account_name": self.account_name,
            "budgeted_amount": str(self.budgeted_amount),
            "actual_amount": str(self.actual_amount),
            "absolute_variance": str(self.absolute_variance),
            "percentage_variance": str(self.percentage_variance) if self.percentage_variance is not None else None,
            "variance_classification": self.variance_classification,
            "is_significant": self.is_significant,
            "investigation_notes": self.investigation_notes,
        }


@dataclass
class VarianceInvestigation:
    """Structured root-cause diagnosis for material budget deviations."""
    category: str
    observed_variance: Decimal
    variance_pct: Optional[Decimal]
    underlying_balances: Dict[str, Decimal]
    confirmed_facts: List[str]
    hypotheses: List[str]
    recommended_investigation: str
    potential_corrective_action: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "observed_variance": str(self.observed_variance),
            "variance_pct": str(self.variance_pct) if self.variance_pct is not None else None,
            "underlying_balances": {k: str(v) for k, v in self.underlying_balances.items()},
            "confirmed_facts": self.confirmed_facts,
            "hypotheses": self.hypotheses,
            "recommended_investigation": self.recommended_investigation,
            "potential_corrective_action": self.potential_corrective_action,
        }


@dataclass
class BudgetVarianceReport:
    """Consolidated actual-versus-budget performance package."""
    business_id: str
    budget_id: str
    budget_name: str
    fiscal_year: int
    period_start: date
    period_end: date
    total_budgeted_revenue: Decimal
    total_actual_revenue: Decimal
    revenue_variance: Decimal
    revenue_variance_pct: Optional[Decimal]
    revenue_classification: str
    total_budgeted_expenses: Decimal
    total_actual_expenses: Decimal
    expense_variance: Decimal
    expense_variance_pct: Optional[Decimal]
    expense_classification: str
    budgeted_net_operating_profit: Decimal
    actual_net_operating_profit: Decimal
    operating_profit_variance: Decimal
    line_variances: List[VarianceLineItem]
    investigations: List[VarianceInvestigation]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "budget_id": self.budget_id,
            "budget_name": self.budget_name,
            "fiscal_year": self.fiscal_year,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "total_budgeted_revenue": str(self.total_budgeted_revenue),
            "total_actual_revenue": str(self.total_actual_revenue),
            "revenue_variance": str(self.revenue_variance),
            "revenue_variance_pct": str(self.revenue_variance_pct) if self.revenue_variance_pct is not None else None,
            "revenue_classification": self.revenue_classification,
            "total_budgeted_expenses": str(self.total_budgeted_expenses),
            "total_actual_expenses": str(self.total_actual_expenses),
            "expense_variance": str(self.expense_variance),
            "expense_variance_pct": str(self.expense_variance_pct) if self.expense_variance_pct is not None else None,
            "expense_classification": self.expense_classification,
            "budgeted_net_operating_profit": str(self.budgeted_net_operating_profit),
            "actual_net_operating_profit": str(self.actual_net_operating_profit),
            "operating_profit_variance": str(self.operating_profit_variance),
            "line_variances": [lv.to_dict() for lv in self.line_variances],
            "investigations": [inv.to_dict() for inv in self.investigations],
        }


class FPABudgetingService:
    """Service implementing budget authoring, versioning, approvals, and variance analytics."""

    SIGNIFICANT_VARIANCE_PCT_THRESHOLD = Decimal("0.1000")  # 10%
    SIGNIFICANT_VARIANCE_ABS_THRESHOLD = Decimal("5000.0000")  # AED 5,000

    @classmethod
    def create_budget(
        cls,
        db: Session,
        business_id: str,
        name: str,
        fiscal_year: int,
        budget_type: str = "ANNUAL",
        currency: str = "AED",
        notes: Optional[str] = None,
        lines_data: Optional[List[Dict[str, Any]]] = None,
    ) -> FinancialBudget:
        """Create a new budget in DRAFT status."""
        existing = db.execute(
            select(FinancialBudget).where(
                FinancialBudget.business_id == business_id,
                FinancialBudget.name == name,
                FinancialBudget.version == 1,
            )
        ).scalar_one_or_none()
        if existing:
            raise FPABudgetError(f"Budget '{name}' version 1 already exists for business '{business_id}'.")

        budget = FinancialBudget(
            id=str(uuid4()),
            business_id=business_id,
            name=name,
            fiscal_year=fiscal_year,
            budget_type=budget_type,
            version=1,
            status="DRAFT",
            currency=currency,
            notes=notes,
        )
        db.add(budget)
        db.flush()

        if lines_data:
            for item in lines_data:
                line = FinancialBudgetLine(
                    id=str(uuid4()),
                    budget_id=budget.id,
                    period_month=int(item.get("period_month", 1)),
                    account_id=item.get("account_id"),
                    account_category=item.get("account_category", "OPEX"),
                    department=item.get("department"),
                    budgeted_amount=Decimal(str(item.get("budgeted_amount", "0.0000"))),
                    notes=item.get("notes"),
                )
                db.add(line)
            db.flush()

        return budget

    @classmethod
    def approve_budget(
        cls,
        db: Session,
        business_id: str,
        budget_id: str,
        approver_name: str,
    ) -> FinancialBudget:
        """Approve an active draft budget package."""
        if not approver_name or not approver_name.strip():
            raise FPABudgetError("Authenticated approver identity is mandatory to approve a budget.")
        budget = db.execute(
            select(FinancialBudget).where(
                FinancialBudget.id == budget_id,
                FinancialBudget.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not budget:
            raise FPABudgetError(f"Budget '{budget_id}' not found.")
        if budget.status == "APPROVED":
            raise FPABudgetError(f"Budget '{budget_id}' is already approved.")

        budget.status = "APPROVED"
        budget.approved_by = approver_name.strip()
        budget.approved_at = datetime.now(timezone.utc)
        db.flush()
        return budget

    @classmethod
    def create_revision(
        cls,
        db: Session,
        business_id: str,
        budget_id: str,
        revision_notes: str,
    ) -> FinancialBudget:
        """Create a new incremented revision from an existing budget."""
        parent = db.execute(
            select(FinancialBudget).where(
                FinancialBudget.id == budget_id,
                FinancialBudget.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not parent:
            raise FPABudgetError(f"Budget '{budget_id}' not found.")

        # Determine next revision version number
        latest_version = db.execute(
            select(FinancialBudget.version).where(
                FinancialBudget.business_id == business_id,
                FinancialBudget.name == parent.name,
            ).order_by(FinancialBudget.version.desc())
        ).scalars().first() or parent.version

        new_budget = FinancialBudget(
            id=str(uuid4()),
            business_id=business_id,
            name=parent.name,
            fiscal_year=parent.fiscal_year,
            budget_type=parent.budget_type,
            version=latest_version + 1,
            status="DRAFT",
            currency=parent.currency,
            notes=f"Revision of v{parent.version}. {revision_notes}",
        )
        db.add(new_budget)
        db.flush()

        # Copy line items
        for old_line in parent.lines:
            new_line = FinancialBudgetLine(
                id=str(uuid4()),
                budget_id=new_budget.id,
                period_month=old_line.period_month,
                account_id=old_line.account_id,
                account_category=old_line.account_category,
                department=old_line.department,
                budgeted_amount=old_line.budgeted_amount,
                notes=old_line.notes,
            )
            db.add(new_line)
        db.flush()

        return new_budget

    @classmethod
    def compute_budget_variance(
        cls,
        db: Session,
        business_id: str,
        budget_id: str,
        start_date: date,
        end_date: date,
    ) -> BudgetVarianceReport:
        """Compute comprehensive budget versus actual performance with root-cause investigation."""
        budget = db.execute(
            select(FinancialBudget).where(
                FinancialBudget.id == budget_id,
                FinancialBudget.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not budget:
            raise FPABudgetError(f"Budget '{budget_id}' not found.")

        # Fetch actual Income Statement for period
        pnl = FinancialStatementService.generate_income_statement(
            db=db, business_id=business_id, start_date=start_date, end_date=end_date
        )

        # Sum budgeted amounts for months intersecting the requested date range
        months_in_scope = set()
        cur = start_date
        while cur <= end_date:
            if cur.year == budget.fiscal_year:
                months_in_scope.add(cur.month)
            # Advance to first day of next month
            next_month = cur.month + 1 if cur.month < 12 else 1
            next_year = cur.year if cur.month < 12 else cur.year + 1
            cur = date(next_year, next_month, 1)

        # Group budget lines by category and account
        budget_by_category: Dict[str, Decimal] = {
            "REVENUE": Decimal("0.0000"),
            "COGS": Decimal("0.0000"),
            "OPEX": Decimal("0.0000"),
            "CAPEX": Decimal("0.0000"),
            "PAYROLL": Decimal("0.0000"),
            "TAX": Decimal("0.0000"),
        }
        budget_by_account: Dict[str, Decimal] = {}

        for line in budget.lines:
            if line.period_month in months_in_scope:
                cat = line.account_category.upper()
                budget_by_category[cat] = budget_by_category.get(cat, Decimal("0.0000")) + line.budgeted_amount
                if line.account_id:
                    budget_by_account[line.account_id] = budget_by_account.get(line.account_id, Decimal("0.0000")) + line.budgeted_amount

        # Actual amounts from P&L
        p_data = FinancialIntelligenceService.parse_pnl_summary(pnl)
        actual_rev = p_data["net_revenue"]
        actual_cogs = p_data["cogs"]
        actual_opex = p_data["total_operating_expenses"]
        actual_expenses = actual_cogs + actual_opex
        actual_ebit = p_data["operating_income_ebit"]

        budget_rev = budget_by_category.get("REVENUE", Decimal("0.0000"))
        budget_cogs = budget_by_category.get("COGS", Decimal("0.0000"))
        budget_opex = budget_by_category.get("OPEX", Decimal("0.0000")) + budget_by_category.get("PAYROLL", Decimal("0.0000"))
        budget_expenses = budget_cogs + budget_opex
        budget_ebit = budget_rev - budget_expenses

        # Revenue Variance
        rev_var = actual_rev - budget_rev
        rev_pct = FinancialIntelligenceService.safe_divide(rev_var, budget_rev) if budget_rev > 0 else None
        rev_class = "FAVOURABLE" if rev_var >= Decimal("0.0000") else "UNFAVOURABLE"

        # Expense Variance (Lower actual expense is favourable)
        exp_var = actual_expenses - budget_expenses
        exp_pct = FinancialIntelligenceService.safe_divide(exp_var, budget_expenses) if budget_expenses > 0 else None
        exp_class = "FAVOURABLE" if exp_var <= Decimal("0.0000") else "UNFAVOURABLE"

        ebit_var = actual_ebit - budget_ebit

        # Generate category-level line variances
        line_variances: List[VarianceLineItem] = []
        investigations: List[VarianceInvestigation] = []

        # Revenue comparison line
        rev_is_sig = abs(rev_var) >= cls.SIGNIFICANT_VARIANCE_ABS_THRESHOLD or (rev_pct is not None and abs(rev_pct) >= cls.SIGNIFICANT_VARIANCE_PCT_THRESHOLD)
        line_variances.append(VarianceLineItem(
            category="REVENUE",
            account_id=None,
            account_name="Total Operating Revenue",
            budgeted_amount=budget_rev,
            actual_amount=actual_rev,
            absolute_variance=rev_var,
            percentage_variance=rev_pct,
            variance_classification=rev_class,
            is_significant=rev_is_sig,
            investigation_notes="Commercial sales performance against target." if rev_is_sig else None,
        ))

        # COGS comparison line
        cogs_var = actual_cogs - budget_cogs
        cogs_pct = FinancialIntelligenceService.safe_divide(cogs_var, budget_cogs) if budget_cogs > 0 else None
        cogs_class = "FAVOURABLE" if cogs_var <= Decimal("0.0000") else "UNFAVOURABLE"
        cogs_is_sig = abs(cogs_var) >= cls.SIGNIFICANT_VARIANCE_ABS_THRESHOLD or (cogs_pct is not None and abs(cogs_pct) >= cls.SIGNIFICANT_VARIANCE_PCT_THRESHOLD)
        line_variances.append(VarianceLineItem(
            category="COGS",
            account_id=None,
            account_name="Cost of Goods Sold",
            budgeted_amount=budget_cogs,
            actual_amount=actual_cogs,
            absolute_variance=cogs_var,
            percentage_variance=cogs_pct,
            variance_classification=cogs_class,
            is_significant=cogs_is_sig,
            investigation_notes="Direct production and procurement cost deviation." if cogs_is_sig else None,
        ))

        # OPEX comparison line
        opex_var = actual_opex - budget_opex
        opex_pct = FinancialIntelligenceService.safe_divide(opex_var, budget_opex) if budget_opex > 0 else None
        opex_class = "FAVOURABLE" if opex_var <= Decimal("0.0000") else "UNFAVOURABLE"
        opex_is_sig = abs(opex_var) >= cls.SIGNIFICANT_VARIANCE_ABS_THRESHOLD or (opex_pct is not None and abs(opex_pct) >= cls.SIGNIFICANT_VARIANCE_PCT_THRESHOLD)
        line_variances.append(VarianceLineItem(
            category="OPEX",
            account_id=None,
            account_name="Operating Expenses (including Payroll)",
            budgeted_amount=budget_opex,
            actual_amount=actual_opex,
            absolute_variance=opex_var,
            percentage_variance=opex_pct,
            variance_classification=opex_class,
            is_significant=opex_is_sig,
            investigation_notes="Overhead and operational spend variance." if opex_is_sig else None,
        ))

        # Detailed root-cause investigation for significant deviations
        if rev_is_sig and rev_class == "UNFAVOURABLE":
            investigations.append(VarianceInvestigation(
                category="REVENUE",
                observed_variance=rev_var,
                variance_pct=rev_pct,
                underlying_balances={"Actual_Revenue": actual_rev, "Budgeted_Revenue": budget_rev},
                confirmed_facts=[f"Revenue fell short of plan by AED {abs(rev_var):,.2f} ({round(float(abs(rev_pct or 0)) * 100, 1)}%)."],
                hypotheses=[
                    "Customer transaction frequency may have slowed in core product segments.",
                    "Pricing pressure or promotional discount concessions may have eroded realized unit revenues.",
                ],
                recommended_investigation="Review point-of-sale sales volume by SKU and evaluate customer purchasing cadence trends.",
                potential_corrective_action="Implement targeted customer re-engagement campaign and review pricing integrity.",
            ))

        if opex_is_sig and opex_class == "UNFAVOURABLE":
            investigations.append(VarianceInvestigation(
                category="OPEX",
                observed_variance=opex_var,
                variance_pct=opex_pct,
                underlying_balances={"Actual_OPEX": actual_opex, "Budgeted_OPEX": budget_opex},
                confirmed_facts=[f"Operating expenses exceeded budgeted allocation by AED {opex_var:,.2f}."],
                hypotheses=[
                    "Unplanned supplier price increases or emergency operational disbursements.",
                    "Administrative or seasonal utility rate escalations.",
                ],
                recommended_investigation="Conduct vendor bill ledger audit for unexpected overhead charges and recurring subscriptions.",
                potential_corrective_action="Institute pre-approval procurement gate for discretionary expense items above AED 1,000.",
            ))

        return BudgetVarianceReport(
            business_id=business_id,
            budget_id=budget.id,
            budget_name=f"{budget.name} (v{budget.version})",
            fiscal_year=budget.fiscal_year,
            period_start=start_date,
            period_end=end_date,
            total_budgeted_revenue=budget_rev,
            total_actual_revenue=actual_rev,
            revenue_variance=rev_var,
            revenue_variance_pct=rev_pct,
            revenue_classification=rev_class,
            total_budgeted_expenses=budget_expenses,
            total_actual_expenses=actual_expenses,
            expense_variance=exp_var,
            expense_variance_pct=exp_pct,
            expense_classification=exp_class,
            budgeted_net_operating_profit=budget_ebit,
            actual_net_operating_profit=actual_ebit,
            operating_profit_variance=ebit_var,
            line_variances=line_variances,
            investigations=investigations,
        )
