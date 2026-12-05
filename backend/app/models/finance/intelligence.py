"""Financial Intelligence and CFO Decision Engine ORM Models (Phase 4C).

Implements data structures for FP&A budgeting, 13-week and monthly cash forecasts,
multi-scenario simulations, financial health snapshots, anomaly detection,
institutional valuation models, and human-in-the-loop CFO decision recommendations.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class FinancialBudget(Base, TimestampMixin):
    """Annual or monthly budget package with revision versioning and approval workflow."""

    __tablename__ = "finance_budgets"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_type: Mapped[str] = mapped_column(
        String(32),
        default="ANNUAL",
        nullable=False,
        doc="ANNUAL, MONTHLY, DEPARTMENT, CAPEX, CASH",
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default="DRAFT",
        nullable=False,
        doc="DRAFT, APPROVED, REVISED, ARCHIVED",
    )
    currency: Mapped[str] = mapped_column(String(3), default="AED", nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )

    lines: Mapped[List["FinancialBudgetLine"]] = relationship(
        "FinancialBudgetLine",
        back_populates="budget",
        cascade="all, delete-orphan",
        order_by="FinancialBudgetLine.period_month",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "name", "version", name="uq_finance_budgets_biz_name_ver"),
        Index("ix_finance_budgets_biz_year", "business_id", "fiscal_year"),
        Index("ix_finance_budgets_status", "business_id", "status"),
    )


class FinancialBudgetLine(Base, TimestampMixin):
    """Line items for a budget categorized by month, account, and financial classification."""

    __tablename__ = "finance_budget_lines"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    budget_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_budgets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_month: Mapped[int] = mapped_column(
        Integer, nullable=False, doc="Month number 1 to 12"
    )
    account_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_accounts.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    account_category: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="REVENUE, COGS, OPEX, CAPEX, PAYROLL, TAX, FINANCING",
    )
    department: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    budgeted_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    budget: Mapped["FinancialBudget"] = relationship(
        "FinancialBudget", back_populates="lines"
    )

    __table_args__ = (
        Index("ix_budget_lines_month_cat", "budget_id", "period_month", "account_category"),
    )


class FinancialForecast(Base, TimestampMixin):
    """Forecast run representing 13-week cash, monthly rolling, or 3-statement models."""

    __tablename__ = "finance_forecasts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    forecast_type: Mapped[str] = mapped_column(
        String(32),
        default="THIRTEEN_WEEK_CASH",
        nullable=False,
        doc="THIRTEEN_WEEK_CASH, MONTHLY_ROLLING, THREE_STATEMENT",
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    scenario_name: Mapped[str] = mapped_column(
        String(64), default="BASE", nullable=False, doc="BASE, OPTIMISTIC, PESSIMISTIC, CUSTOM"
    )
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), default=Decimal("0.8500"), nullable=False
    )
    assumptions_payload: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )

    items: Mapped[List["FinancialForecastItem"]] = relationship(
        "FinancialForecastItem",
        back_populates="forecast",
        cascade="all, delete-orphan",
        order_by="FinancialForecastItem.period_index",
    )

    __table_args__ = (
        Index("ix_finance_forecasts_biz_type", "business_id", "forecast_type"),
    )


class FinancialForecastItem(Base, TimestampMixin):
    """Individual projected period item (week or month) in a cash or operational forecast."""

    __tablename__ = "finance_forecast_items"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    forecast_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_forecasts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_index: Mapped[int] = mapped_column(
        Integer, nullable=False, doc="Period sequence e.g. 1..13 or 1..12"
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="INFLOW_COLLECTIONS, OUTFLOW_SUPPLIERS, OUTFLOW_PAYROLL, OUTFLOW_OPEX, OUTFLOW_TAX, OUTFLOW_CAPEX, OUTFLOW_DEBT",
    )
    expected_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    contractual_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True
    )
    confidence_level: Mapped[str] = mapped_column(
        String(32), default="HIGH", nullable=False, doc="HIGH, MEDIUM, LOW, ESTIMATE"
    )
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    forecast: Mapped["FinancialForecast"] = relationship(
        "FinancialForecast", back_populates="items"
    )

    __table_args__ = (
        Index("ix_forecast_items_period_cat", "forecast_id", "period_index", "category"),
    )


class FinancialScenario(Base, TimestampMixin):
    """User-defined strategic scenario for what-if simulation and sensitivity analysis."""

    __tablename__ = "finance_scenarios"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    scenario_type: Mapped[str] = mapped_column(
        String(32),
        default="CUSTOM",
        nullable=False,
        doc="BASE, OPTIMISTIC, PESSIMISTIC, CUSTOM",
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    assumptions: Mapped[List["FinancialScenarioAssumption"]] = relationship(
        "FinancialScenarioAssumption",
        back_populates="scenario",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "name", name="uq_finance_scenarios_biz_name"),
    )


class FinancialScenarioAssumption(Base, TimestampMixin):
    """Driver assumptions for scenario modeling (e.g. price change, inflation, payroll)."""

    __tablename__ = "finance_scenario_assumptions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    scenario_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_scenarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_name: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="REVENUE_GROWTH_PCT, PRICE_ELASTICITY_PCT, COGS_INFLATION_PCT, PAYROLL_INCREASE_PCT, CAPEX_ADDITION, DSO_DAYS_DELTA, DPO_DAYS_DELTA, INTEREST_RATE_PCT",
    )
    value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    unit: Mapped[str] = mapped_column(
        String(32), default="PERCENTAGE", nullable=False, doc="PERCENTAGE, CURRENCY, DAYS, RATIO"
    )
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    scenario: Mapped["FinancialScenario"] = relationship(
        "FinancialScenario", back_populates="assumptions"
    )


class FinancialHealthSnapshot(Base, TimestampMixin):
    """Persisted snapshot of computed CFO radar metrics across profitability, liquidity, solvency, efficiency."""

    __tablename__ = "finance_financial_health_snapshots"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    period_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, index=True
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    profitability_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    liquidity_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    solvency_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    efficiency_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    overall_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    metrics_payload: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    data_sufficiency_status: Mapped[str] = mapped_column(
        String(32), default="COMPLETE", nullable=False, doc="COMPLETE, PARTIAL, DEGRADED"
    )

    __table_args__ = (
        Index("ix_health_snapshots_biz_date", "business_id", "as_of_date"),
    )


class FinancialAnomalyAlert(Base, TimestampMixin):
    """Deterministic control violations and investigative anomaly signals with evidence tracking."""

    __tablename__ = "finance_financial_anomalies"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    severity: Mapped[str] = mapped_column(
        String(32),
        default="WARNING",
        nullable=False,
        doc="CRITICAL, WARNING, INFO",
    )
    rule_name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="DETERMINISTIC_CONTROL, INVESTIGATIVE_SIGNAL, BENFORD_ANALYSIS, VARIANCE_BREACH, WORKING_CAPITAL_SPIKE",
    )
    affected_account_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True
    )
    period_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    observed_value: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True
    )
    expected_value: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True
    )
    variance: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True
    )
    evidence_payload: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    investigation_recommendation: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    false_positive_risk: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    resolution_status: Mapped[str] = mapped_column(
        String(32),
        default="OPEN",
        nullable=False,
        doc="OPEN, INVESTIGATING, DISMISSED, RESOLVED",
    )

    __table_args__ = (
        Index("ix_anomalies_biz_severity_status", "business_id", "severity", "resolution_status"),
    )


class ValuationModel(Base, TimestampMixin):
    """Institutional DCF and multiple-based corporate valuation analysis workspace."""

    __tablename__ = "finance_valuation_models"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    valuation_date: Mapped[date] = mapped_column(Date, nullable=False)
    methodology: Mapped[str] = mapped_column(
        String(64),
        default="DCF",
        nullable=False,
        doc="DCF, COMPARABLE_MULTIPLES, HYBRID",
    )
    discount_rate_wacc: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), nullable=False, default=Decimal("0.1200")
    )
    terminal_growth_rate: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), nullable=False, default=Decimal("0.0250")
    )
    forecast_years: Mapped[int] = mapped_column(
        Integer, default=5, nullable=False
    )
    enterprise_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    equity_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    sensitivity_matrix: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    assumptions_payload: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    disclaimer: Mapped[str] = mapped_column(
        Text,
        default="Indicative educational valuation model only. Does not constitute certified appraisal, investment advice, or trading solicitation.",
        nullable=False,
    )

    __table_args__ = (
        Index("ix_valuation_biz_date", "business_id", "valuation_date"),
    )


class CFODecisionRecommendation(Base, TimestampMixin):
    """Institutional CFO decision recommendations with human-in-the-loop approval and outcome tracking."""

    __tablename__ = "finance_cfo_decisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    business_problem: Mapped[str] = mapped_column(Text, nullable=False)
    financial_evidence: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    supporting_calculations: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    expected_benefit: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True
    )
    benefit_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    estimated_cost: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True
    )
    cost_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    risks: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    assumptions: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), default=Decimal("0.9000"), nullable=False
    )
    data_sufficiency: Mapped[str] = mapped_column(
        String(32), default="COMPLETE", nullable=False, doc="COMPLETE, PARTIAL, DEGRADED"
    )
    alternatives: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    requires_human_approval: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    approval_status: Mapped[str] = mapped_column(
        String(32),
        default="PENDING_APPROVAL",
        nullable=False,
        doc="PENDING_APPROVAL, APPROVED, REJECTED, IMPLEMENTED",
    )
    approved_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    financial_objective: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_metrics: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    potential_downside: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    generation_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    underlying_data_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    implemented_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    implemented_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    implementation_record: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    outcome_tracked: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_cfo_decisions_biz_status", "business_id", "approval_status"),
    )
