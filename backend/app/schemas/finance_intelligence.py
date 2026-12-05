"""Pydantic Request and Response Schemas for NEXUS Finance Brain (Phase 4C).

Covers Financial Health Radar, FP&A Budgets & Variances, Three-Statement Projections,
13-Week Cash Forecasts, Working Capital Diagnostics, Strategic Scenarios, Unit Economics,
Forensic Anomalies, Institutional Valuation, and CFO Decision Recommendations.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


# ==============================================================================
# CFO HEALTH RADAR SCHEMAS
# ==============================================================================

class HealthRadarRequest(BaseModel):
    period_start: date
    period_end: date
    comparison_period_start: Optional[date] = None
    comparison_period_end: Optional[date] = None
    thresholds: Optional[Dict[str, Decimal]] = None
    save_snapshot: bool = True


class HealthMetricSchema(BaseModel):
    code: str
    name: str
    category: str
    value: Optional[str]
    display_unit: str
    formula: str
    interpretation: str
    status: str
    trend: str
    benchmark_policy: str
    data_sufficiency: str
    supporting_sources: List[str]
    caveats: List[str]


class HealthRadarResponse(BaseModel):
    business_id: str
    as_of_date: date
    period_start: date
    period_end: date
    profitability_score: Decimal
    liquidity_score: Decimal
    solvency_score: Decimal
    efficiency_score: Decimal
    overall_health_score: Decimal
    overall_status: str
    metrics: List[HealthMetricSchema]
    summary_findings: List[str]
    missing_data_warnings: List[str]


# ==============================================================================
# FP&A BUDGETING SCHEMAS
# ==============================================================================

class BudgetLineCreateSchema(BaseModel):
    period_month: int = Field(..., ge=1, le=12)
    account_id: Optional[str] = None
    account_category: str = "OPEX"
    department: Optional[str] = None
    budgeted_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    notes: Optional[str] = None


class BudgetCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    fiscal_year: int
    budget_type: str = "ANNUAL"
    currency: str = "AED"
    notes: Optional[str] = None
    lines: List[BudgetLineCreateSchema] = Field(default_factory=list)


class BudgetApprovalRequest(BaseModel):
    approver_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Deprecated display hint; authoritative approver identity is bound server-side.",
    )


class BudgetRevisionRequest(BaseModel):
    revision_notes: str = Field(..., min_length=1)


class BudgetResponse(BaseModel):
    id: str
    business_id: str
    name: str
    fiscal_year: int
    budget_type: str
    version: int
    status: str
    currency: str
    notes: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None


class BudgetVarianceRequest(BaseModel):
    budget_id: str
    start_date: date
    end_date: date


class BudgetVarianceResponse(BaseModel):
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
    line_variances: List[Dict[str, Any]]
    investigations: List[Dict[str, Any]]


# ==============================================================================
# THREE-STATEMENT MODEL SCHEMAS
# ==============================================================================

class ThreeStatementModelRequest(BaseModel):
    base_revenue: Decimal = Field(..., gt=0)
    revenue_growth_rate: Decimal = Field(default=Decimal("0.1000"))
    cogs_percent_of_rev: Decimal = Field(default=Decimal("0.5000"))
    opex_percent_of_rev: Decimal = Field(default=Decimal("0.2500"))
    dso_days: Decimal = Field(default=Decimal("45.0000"))
    dio_days: Decimal = Field(default=Decimal("60.0000"))
    dpo_days: Decimal = Field(default=Decimal("30.0000"))
    tax_rate: Decimal = Field(default=Decimal("0.0000"))
    interest_rate: Decimal = Field(default=Decimal("0.0600"))
    annual_capex: Decimal = Field(default=Decimal("10000.0000"))
    depreciation_rate: Decimal = Field(default=Decimal("0.1000"))
    starting_cash: Decimal = Field(default=Decimal("50000.0000"))
    starting_ar: Decimal = Field(default=Decimal("20000.0000"))
    starting_inventory: Decimal = Field(default=Decimal("15000.0000"))
    starting_ppe: Decimal = Field(default=Decimal("80000.0000"))
    starting_accum_depr: Decimal = Field(default=Decimal("10000.0000"))
    starting_ap: Decimal = Field(default=Decimal("15000.0000"))
    starting_debt: Decimal = Field(default=Decimal("20000.0000"))
    starting_equity: Decimal = Field(default=Decimal("50000.0000"))
    starting_retained_earnings: Decimal = Field(default=Decimal("70000.0000"))
    dividend_payout_ratio: Decimal = Field(default=Decimal("0.0000"))
    projection_years: int = Field(default=5, ge=1, le=10)
    use_circular_solver: bool = True
    start_year: int = 2027


class ThreeStatementModelResponse(BaseModel):
    business_id: str
    scenario_name: str
    model_status: str
    periods: List[Dict[str, Any]]
    diagnostics: Optional[List[Dict[str, Any]]] = None
    error_message: Optional[str] = None


# ==============================================================================
# CASH FORECAST SCHEMAS
# ==============================================================================

class ThirteenWeekForecastRequest(BaseModel):
    as_of_date: date
    scenario_name: str = "BASE"
    minimum_cash_buffer: Decimal = Field(default=Decimal("5000.0000"))
    recurring_weekly_payroll: Decimal = Field(default=Decimal("2000.0000"))
    recurring_weekly_opex: Decimal = Field(default=Decimal("1000.0000"))
    persist_in_db: bool = False


class ThirteenWeekForecastResponse(BaseModel):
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
    weeks: List[Dict[str, Any]]
    key_assumptions: List[str]
    forecast_id: Optional[str] = None


# ==============================================================================
# WORKING CAPITAL SCHEMAS
# ==============================================================================

class WorkingCapitalRequest(BaseModel):
    start_date: date
    end_date: date


class WorkingCapitalResponse(BaseModel):
    business_id: str
    as_of_date: date
    period_start: date
    period_end: date
    total_current_assets: Decimal
    total_current_liabilities: Decimal
    net_working_capital: Decimal
    dso_days: Decimal
    dio_days: Optional[Decimal] = None
    dpo_days: Decimal
    cash_conversion_cycle_days: Optional[Decimal] = None
    ar_total_balance: Decimal
    ar_past_due_balance: Decimal
    ar_past_due_percent: Decimal
    ap_total_balance: Decimal
    ap_past_due_balance: Decimal
    inventory_balance: Decimal
    slow_moving_inventory_count: int
    recommendations: List[Dict[str, Any]]


# ==============================================================================
# SCENARIO SIMULATOR SCHEMAS
# ==============================================================================

class ScenarioSimulateRequest(BaseModel):
    start_date: date
    end_date: date


class ScenarioComparisonResponse(BaseModel):
    business_id: str
    as_of_date: date
    base_case: Dict[str, Any]
    scenarios: List[Dict[str, Any]]
    sensitivity_analysis: Optional[Dict[str, Any]] = None


# ==============================================================================
# UNIT ECONOMICS SCHEMAS
# ==============================================================================

class UnitEconomicsRequest(BaseModel):
    start_date: date
    end_date: date


class UnitEconomicsResponse(BaseModel):
    business_id: str
    period_start: date
    period_end: date
    total_revenue: Decimal
    variable_costs: Decimal
    fixed_costs: Decimal
    contribution_margin: Decimal
    contribution_margin_ratio: Decimal
    break_even_revenue: Decimal
    margin_of_safety_revenue: Decimal
    margin_of_safety_percent: Decimal
    product_economics: List[Dict[str, Any]]
    customer_concentration: Dict[str, Any]
    product_concentration: Dict[str, Any]
    data_sufficiency: str
    missing_cost_warning: Optional[str] = None


# ==============================================================================
# FINANCIAL ANOMALY SCHEMAS
# ==============================================================================

class AnomalyScanRequest(BaseModel):
    start_date: date
    end_date: date
    persist_alerts: bool = True


class AnomalyScanResponse(BaseModel):
    business_id: str
    scan_date: date
    total_anomalies_found: int
    critical_count: int
    warning_count: int
    info_count: int
    alerts: List[Dict[str, Any]]
    benford_conformity_status: str


# ==============================================================================
# VALUATION SCHEMAS
# ==============================================================================

class ValuationDCFRequest(BaseModel):
    as_of_date: date
    base_ebit: Decimal
    revenue_growth_rate: Decimal = Field(default=Decimal("0.1000"))
    annual_depreciation: Decimal = Field(default=Decimal("5000.0000"))
    annual_capex: Decimal = Field(default=Decimal("5000.0000"))
    annual_delta_nwc: Decimal = Field(default=Decimal("2000.0000"))
    tax_rate: Decimal = Field(default=Decimal("0.0000"))
    discount_rate_wacc: Decimal = Field(default=Decimal("0.1200"))
    terminal_growth_rate: Decimal = Field(default=Decimal("0.0250"))
    forecast_horizon_years: int = Field(default=5, ge=1, le=10)
    persist_in_db: bool = False


class ValuationDCFResponse(BaseModel):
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
    projected_fcf_stream: List[Dict[str, Any]]
    sensitivity_wacc_vs_growth: List[List[Dict[str, Any]]]
    model_assumptions: Dict[str, Any]
    disclaimer: str


# ==============================================================================
# CFO DECISION SCHEMAS
# ==============================================================================

class CFODecisionCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    business_problem: str = Field(..., min_length=1)
    financial_evidence: Dict[str, Any] = Field(default_factory=dict)
    supporting_calculations: Dict[str, Any] = Field(default_factory=dict)
    expected_benefit: Optional[Decimal] = None
    benefit_description: Optional[str] = None
    estimated_cost: Optional[Decimal] = None
    cost_description: Optional[str] = None
    risks: List[str] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    confidence_score: Decimal = Field(default=Decimal("0.9000"))
    alternatives: List[Dict[str, Any]] = Field(default_factory=list)


class CFODecisionApprovalRequest(BaseModel):
    approver_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Deprecated display hint; authoritative approver identity is bound server-side.",
    )
    current_data_hash: Optional[str] = None
    force_stale: bool = False


class CFODecisionRejectionRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=1)
    rejector_name: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Deprecated display hint; authoritative rejector identity is bound server-side.",
    )


class CFODecisionImplementRequest(BaseModel):
    implemented_by: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Deprecated display hint; authoritative implementer identity is bound server-side.",
    )
    implementation_notes: str = Field(..., min_length=1)
    metadata: Optional[Dict[str, Any]] = None


class CFODecisionOutcomeRequest(BaseModel):
    outcome_notes: str = Field(..., min_length=1)


class CFODecisionResponse(BaseModel):
    id: str
    business_id: str
    title: str
    business_problem: str
    financial_evidence: Dict[str, Any]
    supporting_calculations: Dict[str, Any]
    expected_benefit: Optional[Decimal] = None
    benefit_description: Optional[str] = None
    estimated_cost: Optional[Decimal] = None
    cost_description: Optional[str] = None
    risks: List[str]
    assumptions: List[str]
    confidence_score: Decimal
    data_sufficiency: str
    alternatives: List[Dict[str, Any]]
    requires_human_approval: bool
    approval_status: str
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    financial_objective: Optional[str] = None
    source_metrics: Dict[str, Any] = Field(default_factory=dict)
    potential_downside: Optional[str] = None
    generation_version: int = 1
    underlying_data_hash: Optional[str] = None
    rejection_reason: Optional[str] = None
    implemented_by: Optional[str] = None
    implemented_at: Optional[datetime] = None
    implementation_record: Dict[str, Any] = Field(default_factory=dict)
    outcome_tracked: Optional[str] = None


# ==============================================================================
# MANAGEMENT REPORTING SCHEMAS
# ==============================================================================

class CFOBriefRequest(BaseModel):
    start_date: date
    end_date: date


class CFOBriefResponse(BaseModel):
    business_id: str
    report_title: str
    reporting_period: str
    generated_at: str
    currency: str
    overall_health_score: str
    overall_health_status: str
    quality_gate_status: str = "READY"
    is_synthetic: bool = True
    executive_summary: str
    profitability_summary: Dict[str, Any]
    liquidity_summary: Dict[str, Any]
    solvency_summary: Dict[str, Any]
    efficiency_summary: Dict[str, Any]
    working_capital_summary: Dict[str, Any]
    thirteen_week_liquidity_outlook: Dict[str, Any]
    open_anomalies_count: int
    recommended_decisions: List[Dict[str, Any]]
    data_quality_disclosures: List[str]
    lineage_metadata: Dict[str, Any] = Field(default_factory=dict)


# ==============================================================================
# PHASE 4D GOVERNANCE, QUALITY & FORECAST ACCURACY SCHEMAS
# ==============================================================================

class QualityGateEvaluateRequest(BaseModel):
    gate_type: str = "INTELLIGENCE_PREFLIGHT"
    model_inputs: Optional[Dict[str, Any]] = None


class QualityGateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    business_id: str
    gate_type: str
    overall_status: str
    checks_summary: Dict[str, Any]
    blocking_reasons: List[str]
    warnings: List[str]
    is_blocked: bool
    evaluated_by: str
    created_at: Optional[datetime] = None
    is_persisted: bool = True


class LineageRecordResponse(BaseModel):
    id: str
    business_id: str
    entity_type: str
    entity_id: str
    metric_name: str
    reporting_period: str
    currency: str
    data_classification: str
    source_dataset: str
    calculation_method: str
    policy_version: str
    data_freshness_seconds: Optional[int] = None
    missing_inputs: List[str]
    confidence_status: str
    model_version: str
    provenance_metadata: Dict[str, Any]
    created_at: datetime


class ForecastReconcileRequest(BaseModel):
    forecast_id: str


class ForecastVarianceItemResponse(BaseModel):
    id: str
    period_start: date
    period_end: date
    category: str
    forecast_amount: Decimal
    actual_amount: Decimal
    variance_amount: Decimal
    variance_percent: Optional[Decimal] = None
    is_favorable: bool
    materiality_threshold_exceeded: bool
    explanation: Optional[str] = None
    currency: str


class ForecastAccuracyRequest(BaseModel):
    forecast_type: str = "THIRTEEN_WEEK_CASH"
    evaluation_period_start: date
    evaluation_period_end: date


class ForecastAccuracyResponse(BaseModel):
    id: str
    business_id: str
    forecast_type: str
    evaluation_period_start: date
    evaluation_period_end: date
    observation_count: int
    excluded_count: int
    mae: Optional[Decimal] = None
    rmse: Optional[Decimal] = None
    wape: Optional[Decimal] = None
    mape: Optional[Decimal] = None
    forecast_bias: Optional[Decimal] = None
    directional_accuracy: Optional[Decimal] = None
    data_sufficiency: str
    formula_metadata: Dict[str, Any]
    known_limitations: List[str]
    created_at: datetime


class ForecastRevisionRequest(BaseModel):
    original_forecast_id: str
    revision_reason: str
    revised_by: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Deprecated display hint; authoritative reviser identity is bound server-side.",
    )
    new_assumptions: Dict[str, Any]


class ForecastRevisionResponse(BaseModel):
    id: str
    business_id: str
    original_forecast_id: str
    revision_number: int
    revision_reason: str
    revised_by: str
    prior_assumptions: Dict[str, Any]
    new_assumptions: Dict[str, Any]
    prior_snapshot: Dict[str, Any]
    created_at: datetime

