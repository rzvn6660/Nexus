"""NEXUS Phase 5 — Unified Business Intelligence & Predictive Decision Support Schemas.

Pydantic schemas for the 8 core executive questions, predictive trends,
customer retention-to-finance bridges, and evidence reliability assessments.
"""

from typing import Any

from pydantic import BaseModel, Field


class ExecutiveMetric(BaseModel):
    """Standardized KPI card with data classification, directional delta, and explainability."""
    key: str
    label: str
    value: str
    numeric_value: float | None = None
    unit: str = "AED"
    change_pct: float | None = None
    trend_direction: str = "FLAT"  # UP, DOWN, FLAT
    data_classification: str = "ACTUAL"  # ACTUAL, ESTIMATE, FORECAST, TARGET, ASSUMPTION, UNAVAILABLE, SYNTHETIC
    status: str = "NORMAL"  # NORMAL, WARNING, CRITICAL, POSITIVE, UNAVAILABLE
    calculation_period: str | None = None
    source_dataset: str | None = None
    calculation_method: str | None = None
    explanation: str | None = None
    warnings: list[str] = Field(default_factory=list)


class CustomerAttentionItem(BaseModel):
    """Customer requiring proactive retention intervention or credit oversight."""
    customer_id: str
    name: str
    code: str
    segment: str
    days_elapsed: float
    baseline_cadence: float
    cadence_ratio: float
    total_lifetime_spend: float
    urgency: str  # IMMEDIATE, PROACTIVE, WATCHLIST
    risk_tier: str  # CRITICAL, HIGH, MEDIUM
    is_repeat_buyer: bool
    why_at_risk: str
    proposed_retention_action: str
    margin_aware_clv: float | None = None
    cost_data_status: str = "COSTED"  # COSTED, MISSING_COST


class RevenueDriverDecomposition(BaseModel):
    """Decomposition of revenue movement into volume, frequency, and basket size effects."""
    volume_effect_pct: float | None = None
    cadence_frequency_effect_pct: float | None = None
    aov_pricing_effect_pct: float | None = None
    repeat_revenue_contribution: float
    new_revenue_contribution: float
    repeat_revenue_share: float
    top_contributing_categories: list[dict[str, Any]]
    explanation: str
    data_sufficiency: str = "COMPLETE"  # COMPLETE, PARTIAL, UNAVAILABLE


class EmergingRiskItem(BaseModel):
    """Structured financial or operational risk alert."""
    risk_type: str  # LIQUIDITY, CREDIT_AR, RETENTION, CONCENTRATION, MARGIN
    severity: str  # CRITICAL, HIGH, MEDIUM, LOW
    title: str
    description: str
    metric_value: str
    threshold: str
    mitigation_recommendation: str


class InvestigationTargetItem(BaseModel):
    """Specific variance, anomaly, or discrepancy requiring management inspection."""
    target_type: str  # ANOMALY, MISSING_COST, OVERDUE_AR, COHORT_DROP, DISCREPANCY
    title: str
    description: str
    potential_impact: str
    recommended_investigation_step: str


class PendingExecutiveAction(BaseModel):
    """Governance action awaiting explicit human owner sign-off."""
    action_id: str
    domain: str  # CFO_DECISION, CUSTOMER_RETENTION
    title: str
    urgency: str  # IMMEDIATE, PROACTIVE, STANDARD
    estimated_financial_impact: str
    required_role: str = "Owner-Operator"
    requires_human_approval: bool = True
    non_autonomous_guarantee: str = "Strictly non-autonomous: No payment or messaging is executed without human sign-off."


class EvidenceReliabilityAssessment(BaseModel):
    """Auditability, data sufficiency, and methodology disclosure for executive decisions."""
    quality_gate_status: str  # READY, READY_WITH_WARNINGS, BLOCKED
    quality_gate_score: float
    data_sufficiency: str  # COMPLETE, PARTIAL, INSUFFICIENT
    confidence_score: float
    lineage_provenance_hash: str | None = None
    model_version: str = "Phase5-v1.0"
    missing_inputs: list[str] = Field(default_factory=list)
    known_limitations: list[str] = Field(default_factory=list)
    synthetic_mode_active: bool = False
    causal_methodology_caveat: str = (
        "Observational associations reflect empirical historical patterns. "
        "Correlations do not prove counterfactual causation."
    )


class UnifiedExecutiveOverviewResponse(BaseModel):
    """Comprehensive executive workspace answering all eight foundational business questions."""
    business_id: str
    evaluation_date: str
    reporting_period: str
    currency: str = "AED"

    # 1. How is the business performing?
    q1_performance: dict[str, ExecutiveMetric]

    # 2. What is changing?
    q2_changes: dict[str, Any]

    # 3. Which customers need attention?
    q3_customers_needing_attention: list[CustomerAttentionItem]

    # 4. What is driving revenue movement?
    q4_revenue_drivers: RevenueDriverDecomposition

    # 5. What financial risks are emerging?
    q5_emerging_risks: list[EmergingRiskItem]

    # 6. What should management investigate?
    q6_investigation_targets: list[InvestigationTargetItem]

    # 7. Which actions require approval?
    q7_actions_requiring_approval: list[PendingExecutiveAction]

    # 8. How reliable is the available evidence?
    q8_evidence_reliability: EvidenceReliabilityAssessment


class PredictiveTrendPoint(BaseModel):
    """Individual observation or projection data point."""
    period_name: str
    period_start: str
    period_end: str
    actual_value: float | None = None
    predicted_value: float
    confidence_lower: float
    confidence_upper: float
    is_forecast: bool


class PredictiveTrendsResponse(BaseModel):
    """Multi-period predictive trends, confidence bands, seasonality, and accuracy."""
    business_id: str
    trend_type: str
    time_series: list[PredictiveTrendPoint]
    seasonality_detected: bool
    seasonality_index: float | None = None
    seasonality_explanation: str
    driver_decomposition: dict[str, Any]
    forecast_accuracy_benchmark: dict[str, Any] | None = None
    data_sufficiency: str
    known_limitations: list[str]


class CustomerSegmentPerformance(BaseModel):
    """Performance breakdown for a single customer segment."""
    segment: str
    total_customers: int
    active_customers: int
    repeat_customers: int
    total_revenue: float
    average_order_value: float
    past_due_ar_balance: float
    clv_empirical_average: float
    cost_awareness_status: str  # MARGIN_AWARE, REVENUE_BASED_ONLY_COSTS_MISSING


class CustomerPerformanceResponse(BaseModel):
    """Cross-segment performance, repeat buyer dynamics, and lifetime value analysis."""
    business_id: str
    total_customers: int
    repeat_buyers_count: int
    one_time_buyers_count: int
    repeat_buyer_rate_pct: float
    repeat_revenue_share_pct: float
    segments: list[CustomerSegmentPerformance]
    clv_summary: dict[str, Any]
    cost_data_status: str
    methodology_caveats: list[str]


class RetentionFinancialBridgeResponse(BaseModel):
    """Direct causal-aware bridge connecting customer retention with financial ledger results."""
    business_id: str
    total_revenue_at_risk: float
    at_risk_customer_count: int
    recoverable_revenue_potential: float
    estimated_intervention_cost: float
    net_projected_financial_impact: float
    realized_intervention_outcomes: list[dict[str, Any]]
    cohort_comparison: dict[str, Any]
    causality_disclosure: str
