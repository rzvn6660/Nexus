/**
 * NEXUS Phase 5 — Unified Business Intelligence & Predictive Decision Support Types
 */

export interface ExecutiveMetric {
  key: string;
  label: string;
  value: string;
  numeric_value?: number | null;
  unit: string;
  change_pct?: number | null;
  trend_direction: 'UP' | 'DOWN' | 'FLAT';
  data_classification: 'ACTUAL' | 'ESTIMATE' | 'FORECAST' | 'SYNTHETIC' | 'UNAVAILABLE' | 'TARGET' | 'ASSUMPTION';
  status: 'NORMAL' | 'WARNING' | 'CRITICAL' | 'POSITIVE';
  calculation_period?: string | null;
  source_dataset?: string | null;
  calculation_method?: string | null;
  explanation?: string | null;
  warnings?: string[];
}

export interface CustomerAttentionItem {
  customer_id: string;
  name: string;
  code: string;
  segment: string;
  days_elapsed: number;
  baseline_cadence: number;
  cadence_ratio: number;
  total_lifetime_spend: number;
  urgency: 'IMMEDIATE' | 'PROACTIVE' | 'WATCHLIST' | string;
  risk_tier: 'CRITICAL' | 'HIGH' | 'MEDIUM' | string;
  is_repeat_buyer: boolean;
  why_at_risk: string;
  proposed_retention_action: string;
  margin_aware_clv?: number | null;
  cost_data_status: 'COSTED' | 'MISSING_COST';
}

export interface RevenueDriverDecomposition {
  volume_effect_pct: number | null;
  cadence_frequency_effect_pct: number | null;
  aov_pricing_effect_pct: number | null;
  data_sufficiency?: string;
  repeat_revenue_contribution: number;
  new_revenue_contribution: number;
  repeat_revenue_share: number;
  top_contributing_categories: Array<{
    category: string;
    revenue: number;
    units_sold: number;
  }>;
  explanation: string;
}

export interface EmergingRiskItem {
  risk_type: 'LIQUIDITY' | 'CREDIT_AR' | 'RETENTION' | 'CONCENTRATION' | 'MARGIN' | string;
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | string;
  title: string;
  description: string;
  metric_value: string;
  threshold: string;
  mitigation_recommendation: string;
}

export interface InvestigationTargetItem {
  target_type: 'ANOMALY' | 'MISSING_COST' | 'OVERDUE_AR' | 'COHORT_DROP' | 'DISCREPANCY' | string;
  title: string;
  description: string;
  potential_impact: string;
  recommended_investigation_step: string;
}

export interface PendingExecutiveAction {
  action_id: string;
  domain: 'CFO_DECISION' | 'CUSTOMER_RETENTION' | string;
  title: string;
  urgency: 'IMMEDIATE' | 'PROACTIVE' | 'STANDARD' | string;
  estimated_financial_impact: string;
  required_role: string;
  requires_human_approval: boolean;
  non_autonomous_guarantee: string;
}

export interface EvidenceReliabilityAssessment {
  quality_gate_status: 'READY' | 'READY_WITH_WARNINGS' | 'BLOCKED' | string;
  quality_gate_score: number;
  data_sufficiency: 'COMPLETE' | 'PARTIAL' | 'INSUFFICIENT' | string;
  confidence_score: number;
  lineage_provenance_hash?: string | null;
  model_version: string;
  missing_inputs: string[];
  known_limitations: string[];
  synthetic_mode_active: boolean;
  causal_methodology_caveat: string;
}

export interface UnifiedExecutiveOverviewResponse {
  business_id: string;
  evaluation_date: string;
  reporting_period: string;
  currency: string;
  q1_performance: Record<string, ExecutiveMetric>;
  q2_changes: {
    revenue_trajectory: string;
    mom_revenue_growth_pct: number | null;
    repeat_buyers_count: number;
    one_time_buyers_count: number;
    repeat_buyer_rate_pct: number;
    at_risk_cohort_growth: string;
    dso_movement: string;
    working_capital_shift: string;
  };
  q3_customers_needing_attention: CustomerAttentionItem[];
  q4_revenue_drivers: RevenueDriverDecomposition;
  q5_emerging_risks: EmergingRiskItem[];
  q6_investigation_targets: InvestigationTargetItem[];
  q7_actions_requiring_approval: PendingExecutiveAction[];
  q8_evidence_reliability: EvidenceReliabilityAssessment;
}

export interface PredictiveTrendPoint {
  period_name: string;
  period_start: string;
  period_end: string;
  actual_value?: number | null;
  predicted_value: number;
  confidence_lower: number;
  confidence_upper: number;
  is_forecast: boolean;
}

export interface PredictiveTrendsResponse {
  business_id: string;
  trend_type: string;
  time_series: PredictiveTrendPoint[];
  seasonality_detected: boolean;
  seasonality_index?: number | null;
  seasonality_explanation: string;
  driver_decomposition: Record<string, number>;
  forecast_accuracy_benchmark?: {
    mae: number;
    rmse?: number | null;
    wape_pct?: number | null;
    forecast_bias?: number | null;
    data_sufficiency: string;
  } | null;
  data_sufficiency: string;
  known_limitations: string[];
}

export interface CustomerSegmentPerformance {
  segment: string;
  total_customers: number;
  active_customers: number;
  repeat_customers: number;
  total_revenue: number;
  average_order_value: number;
  past_due_ar_balance: number;
  clv_empirical_average: number;
  cost_awareness_status: 'MARGIN_AWARE' | 'REVENUE_BASED_ONLY_COSTS_MISSING' | string;
}

export interface CustomerPerformanceResponse {
  business_id: string;
  total_customers: number;
  repeat_buyers_count: number;
  one_time_buyers_count: number;
  repeat_buyer_rate_pct: number;
  repeat_revenue_share_pct: number;
  segments: CustomerSegmentPerformance[];
  clv_summary: {
    average_empirical_clv: number;
    repeat_buyer_clv: number;
    one_time_buyer_aov: number;
    clv_methodology: string;
  };
  cost_data_status: 'COSTED' | 'MISSING_COST' | string;
  methodology_caveats: string[];
}

export interface RetentionFinancialBridgeResponse {
  business_id: string;
  total_revenue_at_risk: number;
  at_risk_customer_count: number;
  recoverable_revenue_potential: number;
  estimated_intervention_cost: number;
  net_projected_financial_impact: number;
  realized_intervention_outcomes: Array<{
    decision_id: number;
    recommendation_text: string;
    recommendation_type?: string | null;
    status: string;
    reviewed_by?: string | null;
    reviewed_at?: string | null;
  }>;
  cohort_comparison: {
    intervened_at_risk_cohort_recovery_rate_pct: number;
    non_intervened_at_risk_cohort_baseline_return_rate_pct: number;
    observational_lift_pct: number;
    comparison_notes: string;
  };
  causality_disclosure: string;
}
