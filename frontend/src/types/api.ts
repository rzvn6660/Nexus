/**
 * Core TypeScript definitions for NEXUS API interfaces.
 * Maps 1:1 with FastAPI backend schemas across Phases 1 through 7.
 */

// ==========================================
// 1. System Health & Infrastructure
// ==========================================

export interface DatabaseHealth {
  status: 'connected' | 'disconnected' | 'unknown';
  latency_ms?: number | null;
  error?: string | null;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  database?: DatabaseHealth | null;
}

// ==========================================
// 2. Evidence & Provenance
// ==========================================

export interface EvidenceRecord {
  evidence_id?: string;
  analysis_id?: string;
  metric?: string;
  calculation_type?: string;
  method?: string;
  source_tables?: string[];
  source_columns?: string[];
  supporting_sources?: string[];
  filter_predicates?: Record<string, any>;
  filters?: Record<string, any>;
  parameters_used?: Record<string, any>;
  period_start?: string | null;
  period_end?: string | null;
  date_range?: { start?: string | null; end?: string | null } | null;
  comparison_period?: { start?: string | null; end?: string | null } | null;
  row_count?: number | null;
  sample_size?: number | null;
  mathematical_formula?: string;
  calculation?: string;
  execution_time_ms?: number | null;
  latency_ms?: number | null;
  generated_at?: string;
  checksum?: string | null;
  assumptions?: string[];
  limitations?: string[];
  data_quality_status?: string;
  result_summary?: Record<string, any>;
}

export interface RAGEvidence {
  evidence_id: string;
  query: string;
  document_title: string;
  document_source: string;
  business_domain: string;
  chunk_index: number;
  content: string;
  relevance_score: number;
  retrieval_method: string;
  retrieved_at: string;
}

// ==========================================
// 3. Deterministic Analytics Engine
// ==========================================

export interface SummaryMetricItem {
  value: number;
  previous_value?: number | null;
  absolute_change?: number | null;
  percentage_change?: number | null;
}

export interface SummaryData {
  gross_revenue?: SummaryMetricItem;
  gross_sales?: SummaryMetricItem;
  discounts?: SummaryMetricItem;
  returns?: SummaryMetricItem;
  net_revenue?: SummaryMetricItem;
  net_sales?: SummaryMetricItem;
  cogs?: SummaryMetricItem;
  gross_profit?: SummaryMetricItem;
  gross_margin?: SummaryMetricItem;
  operating_expenses?: SummaryMetricItem;
  operating_profit?: SummaryMetricItem;
  net_profit?: SummaryMetricItem;
  net_margin?: SummaryMetricItem;
  orders_count?: SummaryMetricItem;
  orders?: SummaryMetricItem;
  average_order_value?: SummaryMetricItem;
  units_sold?: SummaryMetricItem;
  customers_count?: SummaryMetricItem;
  gross_margin_pct?: number | null;
  operating_margin_pct?: number | null;
  comparison?: Record<string, any> | null;
}

export interface SummaryResponse {
  success: boolean;
  data: SummaryData;
  evidence: EvidenceRecord;
}

export interface TimeSeriesPoint {
  period_start: string;
  period_end: string;
  period_label: string;
  value: number;
  comparison_value?: number | null;
  growth_rate?: number | null;
  moving_average?: number | null;
}

export interface TimeSeriesData {
  metric: string;
  granularity: string;
  points: TimeSeriesPoint[];
  summary: {
    total_value: number;
    average_value: number;
    min_value: number;
    max_value: number;
    overall_growth_rate?: number | null;
  };
}

export interface TimeSeriesResponse {
  success: boolean;
  data: TimeSeriesData;
  evidence: EvidenceRecord;
}

export interface ProductRankingItem {
  rank: number;
  product_id: number;
  product_name: string;
  sku: string;
  category: string;
  metric_value: number;
  metric_name: string;
  units_sold: number;
  revenue: number;
  gross_profit: number;
  margin_pct: number;
}

export interface ProductRankingResponse {
  success: boolean;
  data: {
    ranking_metric?: string;
    total_products_evaluated?: number;
    items?: ProductRankingItem[];
  };
  evidence: EvidenceRecord;
}

export interface BreakdownItem {
  dimension_value?: string;
  metric_value: number;
  percentage_of_total: number;
  order_count?: number;
  unit_count?: number;
  key?: string;
  label?: string;
  value?: number;
  count?: number;
  formatted_value?: string;
  metadata?: Record<string, any>;
}

export interface BreakdownResponse {
  success: boolean;
  data: {
    dimension: string;
    metric: string;
    total_value: number;
    items: BreakdownItem[];
  };
  evidence: EvidenceRecord;
}

export interface InventoryOverviewData {
  total_skus: number;
  total_inventory_value: number;
  low_stock_items_count: number;
  out_of_stock_items_count: number;
  reorder_needed_items_count: number;
  warehouses: string[];
}

export interface InventoryOverviewResponse {
  success: boolean;
  data: InventoryOverviewData;
  evidence: EvidenceRecord;
}

// ==========================================
// 4. LangGraph Agent Analytics
// ==========================================

export interface AgentAnalyzeRequest {
  query: string;
  explanation_level?: string;
  reference_date?: string | null;
  is_investigation?: boolean;
  is_forecast?: boolean;
}

export interface AgentExecutionMetadata {
  request_id: string;
  elapsed_ms: float;
  iterations: number;
  tool_call_count: number;
  tools_executed: string[];
  evidence_status: string;
  timestamp: string;
}

export interface AgentResponse {
  answer: string;
  intent: string;
  explanation_level: string;
  evidence: EvidenceRecord[];
  rag_evidence: RAGEvidence[];
  semantic_context?: Record<string, any> | null;
  diagnostic_summary?: Record<string, any> | null;
  forecast_summary?: Record<string, any> | null;
  calculations: Array<Record<string, any>>;
  assumptions: string[];
  limitations: string[];
  tools_used: string[];
  follow_up_questions: string[];
  needs_clarification: boolean;
  clarification_prompt?: string | null;
  status: string;
  execution_metadata: AgentExecutionMetadata;
}

// ==========================================
// 5. Diagnostic Investigation Engine
// ==========================================

export interface InvestigationObservation {
  observation_id: string;
  metric: string;
  dimension?: string | null;
  period: string;
  observed_value: number;
  baseline_value: number;
  variance_amount: number;
  variance_pct: number;
  is_material: boolean;
  finding: string;
}

export interface InvestigationHypothesis {
  hypothesis_id: string;
  statement: string;
  status: 'confirmed' | 'rejected' | 'inconclusive' | 'SUPPORTED' | 'NOT_SUPPORTED' | 'PARTIALLY_SUPPORTED' | string;
  confidence?: number;
  support_score?: number;
  evidence_summary?: string;
  evidence_ids?: string[];
  evidence_strength?: string;
  confidence_reason?: string;
  supporting_evidence?: any[];
  contradicting_evidence?: any[];
}

export interface InvestigationConclusion {
  conclusion_id: string;
  statement: string;
  primary_driver: string;
  contributing_factors: string[];
  confidence_rating: 'high' | 'medium' | 'low';
  causality_caveat: string;
}

export interface InvestigationStep {
  step_number: number;
  action_type: string;
  description: string;
  tool_invoked: string;
  findings: string;
}

export interface EvidenceGap {
  gap_id: string;
  area: string;
  description: string;
  impact_assessment: string;
}

export interface InvestigationRequest {
  query: string;
  explanation_level?: string;
  reference_date?: string | null;
}

export interface InvestigationResponse {
  status: string;
  question: string;
  summary: string;
  investigation_type: string;
  observations: InvestigationObservation[];
  hypotheses: InvestigationHypothesis[];
  conclusions: InvestigationConclusion[];
  evidence: EvidenceRecord[];
  rag_evidence: RAGEvidence[];
  evidence_gaps: EvidenceGap[];
  assumptions: string[];
  limitations: string[];
  tools_used: string[];
  investigation_steps: InvestigationStep[];
  stopped_reason: string;
  follow_up_questions: string[];
  explanation: string;
}

// ==========================================
// 6. Predictive Intelligence & Forecasting
// ==========================================

export interface ForecastDataQuality {
  status: 'READY' | 'READY_WITH_WARNINGS' | 'INSUFFICIENT_DATA' | 'INVALID';
  observation_count: number;
  frequency: string;
  date_from?: string | null;
  date_to?: string | null;
  missing_periods: number | string[];
  missing_values: number;
  warnings: string[];
  blocking_reasons: string[];
}

export interface EvaluationMetrics {
  mae: number;
  rmse: number;
  smape: number;
  mape?: number | null;
  wape?: number | null;
}

export interface ForecastPredictionPoint {
  period: string;
  period_start: string;
  period_end: string;
  point_forecast: number;
  lower_bound: number;
  upper_bound: number;
  confidence_level: number;
}

export interface ForecastModelInfo {
  name: string;
  version: string;
  model_type: string;
  parameters: Record<string, any>;
  is_baseline: boolean;
}

export interface ForecastEvidence {
  forecast_id: string;
  request_id?: string;
  target_metric: string;
  frequency: string;
  forecast_horizon: number;
  source_tables?: string[];
  source_columns?: string[];
  telemetry_source?: string;
  filter_predicates?: Record<string, any>;
  training_range?: { from?: string | null; to?: string | null };
  training_range_start?: string;
  training_range_end?: string;
  forecast_range_start?: string;
  forecast_range_end?: string;
  model?: string;
  selected_model?: string;
  model_version?: string;
  model_parameters?: Record<string, any>;
  validation_method?: string;
  validation_metrics?: EvaluationMetrics;
  candidate_evaluations?: Record<string, EvaluationMetrics>;
  selection_reason?: string;
  selected_model_rationale?: string;
  assumptions?: string[];
  limitations?: string[];
  data_quality_status?: string;
  generated_at?: string;
}

export interface ForecastRequest {
  target_metric?: string;
  entity_type?: string | null;
  entity_id?: string | null;
  forecast_horizon?: number;
  frequency?: string;
  model_policy?: 'validated_best' | 'baseline_only' | 'specific_model';
  specific_model?: string | null;
  confidence_level?: number;
}

export interface ForecastAnalyzeRequest {
  query: string;
  explanation_level?: string;
  reference_date?: string | null;
}

export interface ForecastResponse {
  status: 'completed' | 'insufficient_data' | 'unavailable' | 'error';
  target_metric: string;
  entity_type?: string | null;
  entity_id?: string | null;
  frequency: string;
  training_period: {
    from: string;
    to: string;
  };
  forecast_period: {
    from: string;
    to: string;
  };
  model: ForecastModelInfo;
  predictions: ForecastPredictionPoint[];
  evaluation: EvaluationMetrics;
  data_quality: ForecastDataQuality;
  evidence: ForecastEvidence;
  assumptions: string[];
  limitations: string[];
  explanation: string;
}

// ==========================================
// 7. Data Layer & Profiling
// ==========================================

export interface DataHealthResponse {
  status: string;
  layer: string;
  registered_models: number;
  tables: string[];
  total_records: number;
}

export interface TableSummary {
  table_name: string;
  row_count: number;
  column_count: number;
  columns: Array<{
    name: string;
    type: string;
    nullable: boolean;
  }>;
}

export interface ColumnProfile {
  column_name: string;
  data_type: string;
  inferred_type?: string;
  total_count?: number;
  null_count: number;
  null_percentage: number;
  distinct_count: number;
  unique_count?: number;
  is_unique?: boolean;
  min_value?: any;
  max_value?: any;
}

export interface DatasetProfile {
  table_name: string;
  row_count: number;
  total_rows?: number;
  column_count: number;
  total_columns?: number;
  columns: Record<string, ColumnProfile>;
  generated_at?: string;
  profiled_at?: string;
}

export interface QualityRuleResult {
  rule_id?: string;
  rule_name?: string;
  check_name?: string;
  rule_description?: string;
  severity: string;
  status?: string;
  passed?: boolean;
  message?: string;
  violation_count?: number;
  affected_rows_count?: number;
}

export interface QualityReport {
  dataset?: string;
  dataset_name?: string;
  overall_status?: 'passed' | 'warning' | 'failed' | string;
  status?: 'PASSED' | 'WARNING' | 'FAILED' | string;
  total_rules?: number;
  checks_executed?: number;
  passed_rules?: number;
  checks_passed?: number;
  failed_rules?: number;
  checks_failed?: number;
  warnings_count?: number;
  errors_count?: number;
  rule_results?: QualityRuleResult[];
  checks?: QualityRuleResult[];
  audited_at?: string;
  executed_at?: string;
}

// ==========================================
// 8. Semantic Layer & KPI Catalog
// ==========================================

export interface KPIResponse {
  canonical_name: string;
  display_name: string;
  description: string;
  synonyms: string[];
  analytics_tool: string;
  metric_field: string;
  calculation_reference: string;
  unit: string;
  business_domain: string;
  status: string;
  supported_dimensions?: string[];
  supported_filters?: string[];
  default_dimension?: string | null;
}

export interface MetricAvailability {
  canonical_name: string;
  display_name: string;
  description: string;
  status: string; // AVAILABLE, REQUIRES_COST_DATA, INSUFFICIENT_HISTORY, UNAVAILABLE
  source_table: string;
  source_field: string;
  calculation_formula: string;
  unit: string;
  business_domain: string;
  missing_prerequisites: string[];
}

export interface EntityUnderstanding {
  entity_name: string;
  record_count: number;
  mapped_fields: Record<string, string>;
  sample_identifiers: string[];
  date_range_start?: string | null;
  date_range_end?: string | null;
}

export interface DimensionUnderstanding {
  dimension_name: string;
  source_table: string;
  source_column: string;
  cardinality: number;
  sample_values: string[];
}

export interface BusinessDataSummary {
  sales_count: number;
  sales_date_start?: string | null;
  sales_date_end?: string | null;
  customers_count: number;
  products_count: number;
  inventory_count: number;
  expenses_count: number;
  supported_analytics: string[];
  unsupported_analytics: string[];
  warnings: string[];
}

export interface BusinessUnderstandingResponse {
  business_id: string;
  version: number;
  status: string; // NOT_ACTIVATED, ACTIVATING, ACTIVE, REQUIRES_REVIEW, FAILED
  source_dataset_id?: string | null;
  summary: BusinessDataSummary;
  entities: Record<string, EntityUnderstanding>;
  metrics: Record<string, MetricAvailability>;
  dimensions: Record<string, DimensionUnderstanding>;
  synonyms: Record<string, string>;
  ambiguous_terms: Record<string, any>;
  has_conflicts: boolean;
  conflicts: Array<Record<string, any>>;
  activated_at?: string | null;
}

export interface SemanticRevisionSummary {
  id: string;
  version: number;
  status: string;
  source_dataset_id?: string | null;
  created_at: string;
  entities_count: number;
  metrics_available_count: number;
}

export interface SemanticActivationRequest {
  force_refresh?: boolean;
  custom_synonyms?: Record<string, string>;
}

export interface SemanticActivationResponse {
  business_id: string;
  version: number;
  status: string;
  message: string;
  understanding: BusinessUnderstandingResponse;
}

export interface SemanticResolveResponse {
  query: string;
  resolved_kpi?: KPIResponse | null;
  canonical_name?: string | null;
  canonical_kpi?: string | null;
  display_name?: string | null;
  analytics_tool?: string | null;
  metric_field?: string | null;
  availability_status?: string;
  source_table?: string | null;
  source_field?: string | null;
  calculation_formula?: string | null;
  unit?: string | null;
  is_ambiguous: boolean;
  candidate_kpis: KPIResponse[];
  is_supported: boolean;
  unsupported_message?: string | null;
  clarification_prompt?: string | null;
  ambiguity_candidates?: string[];
  matched_synonym?: string | null;
  evidence_provenance?: Record<string, any>;
  semantic_version?: number | null;
  semantic_revision_id?: string | null;
}

export interface MetricDiffItem {
  metric_name: string;
  change_type: 'ADDED' | 'REMOVED' | 'CHANGED' | 'UNCHANGED';
  previous_definition?: string | null;
  proposed_definition?: string | null;
  previous_formula?: string | null;
  proposed_formula?: string | null;
  previous_availability?: string | null;
  proposed_availability?: string | null;
  source_data?: string | null;
  has_conflict: boolean;
  conflict_reason?: string | null;
}

export interface EntityDiffItem {
  entity_name: string;
  change_type: 'ADDED' | 'REMOVED' | 'CHANGED' | 'UNCHANGED';
  previous_count?: number | null;
  proposed_count?: number | null;
  previous_fields?: Record<string, string>;
  proposed_fields?: Record<string, string>;
}

export interface SynonymDiffItem {
  term: string;
  change_type: 'ADDED' | 'REMOVED' | 'CHANGED' | 'UNCHANGED';
  previous_target?: string | null;
  proposed_target?: string | null;
}

export interface AmbiguousTermDiffItem {
  term: string;
  change_type: 'ADDED' | 'REMOVED' | 'CHANGED' | 'UNCHANGED';
  previous_candidates?: string[];
  proposed_candidates?: string[];
}

export interface SemanticDiffResponse {
  base_revision_id?: string | null;
  base_version?: number | null;
  target_revision_id: string;
  target_version: number;
  has_conflicts: boolean;
  conflicts_count: number;
  summary_diff: Record<string, any>;
  metric_diffs: MetricDiffItem[];
  entity_diffs: EntityDiffItem[];
  synonym_diffs: SynonymDiffItem[];
  ambiguous_term_diffs: AmbiguousTermDiffItem[];
}

export interface SemanticReviewActionRequest {
  comment?: string;
}

export interface SemanticModifyRequest {
  metrics_override: Record<string, Record<string, any>>;
  custom_synonyms?: Record<string, string>;
  comment?: string;
}

export interface SemanticReviewActionResponse {
  revision_id: string;
  version: number;
  previous_status: string;
  new_status: string;
  action: 'APPROVED' | 'REJECTED' | 'MODIFIED';
  message: string;
  reviewed_by?: string | null;
  reviewed_at: string;
  decision_record_id?: number | null;
  active_version?: number | null;
}

// ==========================================
// 9. Knowledge & Business Context RAG
// ==========================================

export interface DocumentSummaryResponse {
  id: string;
  title: string;
  business_domain: string;
  version: string;
  source: string;
  chunk_count: number;
  created_at: string;
  tags: string[];
}

export interface KnowledgeSearchResponse {
  query: string;
  top_k: number;
  domain_filter?: string | null;
  results: Array<{
    document_title: string;
    business_domain: string;
    content: string;
    score: number;
  }>;
}

// ==========================================
// 10. History, Decisions & Governance (Phase 11)
// ==========================================

export interface DecisionRecordItem {
  id: number;
  business_id?: string | null;
  organization_id?: string | null;
  analysis_id?: number | null;
  recommendation_text: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'MODIFIED' | 'DEFERRED' | string;
  reviewer_notes?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  recommendation_type?: string | null;
  action_target_type?: string | null;
  action_target_id?: string | null;
  recommendation_payload?: Record<string, any> | null;
  baseline_metrics_snapshot?: Record<string, any> | null;
  current_revision?: number;
  outcome_window_days?: number | null;
  created_at: string;
  updated_at: string;
}

export interface DecisionReviewRequest {
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'MODIFIED' | 'DEFERRED' | string;
  reviewer_notes?: string;
  reviewed_by?: string;
  modified_parameters?: Record<string, any>;
  idempotency_key?: string;
}

export interface DatasetDateCoverage {
  start?: string | null;
  end?: string | null;
  days?: number | null;
}

export interface AnalysisRunItem {
  id: number;
  business_id?: string | null;
  organization_id?: string | null;
  request_id: string;
  query: string;
  intent?: string | null;
  status: string;
  explanation_level: string;
  execution_time_ms?: number | null;
  created_at: string;
  // Phase 19: Semantic snapshot (immutable — captured at run creation)
  semantic_version?: number | null;
  semantic_revision_id?: string | null;
  // Phase 19: Dataset snapshot (immutable — captured at run creation)
  dataset_id?: string | null;
  dataset_content_hash?: string | null;
  ingestion_job_id?: string | null;
  dataset_date_coverage?: DatasetDateCoverage | null;
}

export interface AnalysisRunDetail extends AnalysisRunItem {
  answer: string;
  tools_used?: string[] | null;
  calculations?: Array<Record<string, any>> | null;
  assumptions?: string[] | null;
  limitations?: string[] | null;
  evidence_records?: Array<Record<string, any>> | null;
  rag_citations?: Array<Record<string, any>> | null;
  decisions: DecisionRecordItem[];
}

export interface ReportExportResponse {
  report_id: string;
  analysis_id: number;
  title: string;
  format: string;
  generated_at: string;
  content: string;
}

// Alias for numeric compatibility
export type float = number;
export type str = string;

// ==========================================
// Phase 1H.2: Customer Cadence & Pilot Safety Gates
// ==========================================

export type CadenceRiskTier = 'low' | 'medium' | 'high' | 'critical' | 'insufficient_history';
export type CadenceEligibilityStatus = 'actionable' | 'diagnostic_only' | 'blocked';
export type SeasonalContextType = 'confirmed_seasonal' | 'confirmed_non_seasonal' | 'unknown_seasonal_context';

export interface SeasonalCautionDisclosure {
  has_seasonal_caution: boolean;
  context_type: SeasonalContextType;
  caution_title?: string | null;
  caution_message?: string | null;
  customer_level_claim_permitted: boolean;
  advisory_notes: string[];
}

export interface CadenceSafetyVerdict {
  eligibility_status: CadenceEligibilityStatus;
  is_actionable: boolean;
  reason_code: string;
  explanation: string;
  non_actionable_notice?: string | null;
  effective_watermark_status?: string | null;
  effective_complete_through_dt?: string | null;
  as_of_date_requested: string;
  eligible_repeat_buyers_count: number;
  min_required_repeat_buyers: number;
  seasonal_disclosure: SeasonalCautionDisclosure;
  human_review_policy: string;
  diagnostic_details: Record<string, any>;
}

export interface CustomerCadenceRecord {
  customer_id: number;
  customer_code: string;
  name: string;
  customer_segment?: string | null;
  eligible_order_count: number;
  distinct_purchase_dates_count: number;
  is_repeat_buyer: boolean;
  mean_ipi_days?: number | null;
  std_ipi_days?: number | null;
  median_ipi_days?: number | null;
  last_purchase_date?: string | null;
  days_since_last_purchase?: number | null;
  baseline_cadence_days?: number | null;
  cadence_source: string;
  cadence_ratio?: number | null;
  risk_tier: CadenceRiskTier;
  explanation: {
    summary: string;
    provisional_notice: string;
    cadence_source: string;
    risk_drivers: string[];
  };
}

export interface CustomerCadenceSummary {
  as_of_date: string;
  business_id?: string | null;
  total_customers_evaluated: number;
  customers_scored: number;
  insufficient_history_count: number;
  repeat_buyers_count: number;
  one_time_buyers_count: number;
  risk_tier_counts: Record<string, number>;
  segment_fallbacks_used: number;
  segment_baselines: Record<string, number | null>;
  records: CustomerCadenceRecord[];
  methodology: string;
  limitations: string[];
}

export interface CadenceResponseData {
  summary: CustomerCadenceSummary;
  safety_verdict: CadenceSafetyVerdict;
}

export interface CadenceResponse {
  success: boolean;
  data: CadenceResponseData;
  evidence?: EvidenceRecord;
}

// ==========================================
// Customer Retention & Churn Intelligence
// ==========================================

export type RetentionActionType =
  | 'personal_follow_up'
  | 'product_recommendation'
  | 'reengagement_checkin'
  | 'service_experience_review'
  | 'loyalty_retention_offer'
  | 'onboarding_nurture'
  | 'monitor_only';

export type InterventionUrgency = 'immediate' | 'proactive' | 'watchlist' | 'healthy' | 'insufficient_history';
export type RetentionConfidenceLevel = 'high' | 'medium' | 'low' | 'insufficient_history';

export interface CustomerRetentionRecommendation {
  recommendation_id: string;
  customer_id: number;
  customer_code: string;
  customer_name: string;
  action_type: RetentionActionType;
  title: string;
  summary: string;
  urgency: InterventionUrgency;
  recommended_window: string;
  suggested_channel: string;
  action_steps: string[];
  rationale: string;
  trade_offs: string[];
  estimated_cost_usd: number;
  expected_margin_impact_usd: number;
  requires_human_approval: boolean;
  decision_record_id?: number | null;
  decision_status?: string | null;
}

export interface CustomerRiskDetail {
  customer_id: number;
  customer_code: string;
  customer_name: string;
  customer_segment?: string | null;
  email?: string | null;
  city?: string | null;
  acquisition_date?: string | null;
  total_lifetime_orders: number;
  distinct_purchase_dates: number;
  total_lifetime_spend: number;
  average_order_value: number;
  last_purchase_date?: string | null;
  days_since_last_purchase?: number | null;
  top_categories_purchased: string[];
  recent_refund_or_cancelled_count: number;
  is_repeat_buyer: boolean;
  baseline_cadence_days?: number | null;
  cadence_source: string;
  cadence_ratio?: number | null;
  risk_tier: CadenceRiskTier;
  urgency: InterventionUrgency;
  evidence_sufficiency_score: number;
  confidence_level: RetentionConfidenceLevel;
  uncertainty_notice: string;
  cadence_trend: string;
  recent_intervals_days: number[];
  last_order_amount?: number | null;
  spend_trend: string;
  why_at_risk_summary: string;
  risk_factors: string[];
  recommended_action?: CustomerRetentionRecommendation | null;
  existing_decision_id?: number | null;
  decision_status?: string | null;
  action_execution_status?: string | null;
  action_executed_at?: string | null;
  action_channel?: string | null;
  latest_customer_response?: string | null;
  customer_responded_at?: string | null;
  subsequent_outcome?: string | null;
}

export interface RetentionOverview {
  as_of_date: string;
  business_id?: string | null;
  total_customers_evaluated: number;
  repeat_buyers_count: number;
  one_time_buyers_count: number;
  zero_purchase_count: number;
  risk_distribution: Record<string, number>;
  urgency_distribution: Record<string, number>;
  total_revenue_at_risk_usd: number;
  customers_requiring_attention_count: number;
  safety_verdict: CadenceSafetyVerdict;
  data_freshness_days?: number | null;
  limitations: string[];
}

export interface RetentionCustomerListResponse {
  total_count: number;
  page: number;
  page_size: number;
  items: CustomerRiskDetail[];
}

export interface RetentionOutcomeEvaluation {
  business_id?: string | null;
  as_of_date: string;
  evaluation_window_days: number;
  total_actions_recorded: number;
  total_actions_approved: number;
  total_actions_executed: number;
  intervened_customers_count: number;
  intervened_reordered_count: number;
  intervened_reorder_rate_pct: number;
  intervened_subsequent_revenue_usd: number;
  comparison_customers_count: number;
  comparison_reordered_count: number;
  comparison_reorder_rate_pct: number;
  retention_lift_pct_points: number;
  relative_lift_ratio?: number | null;
  precision?: number | null;
  recall?: number | null;
  false_positive_rate?: number | null;
  false_negative_rate?: number | null;
  average_lead_time_days?: number | null;
  segment_performance: Record<string, any>;
  methodology_disclaimer: string;
  limitations: string[];
}

export interface RetentionOverviewResponse {
  success: boolean;
  data: RetentionOverview;
  evidence?: EvidenceRecord;
}

export interface RetentionCustomerListApiResponse {
  success: boolean;
  data: RetentionCustomerListResponse;
  evidence?: EvidenceRecord;
}

export interface RetentionCustomerDetailResponse {
  success: boolean;
  data: CustomerRiskDetail;
  evidence?: EvidenceRecord;
}

export interface RetentionOutcomeEvaluationResponse {
  success: boolean;
  data: RetentionOutcomeEvaluation;
  evidence?: EvidenceRecord;
}

// ==========================================
// 18. NEXUS Pulse (Management Intelligence & Automated Reporting)
// ==========================================

export type PulseKPICategory =
  | 'FINANCIAL'
  | 'CUSTOMER'
  | 'CHURN'
  | 'RETENTION'
  | 'PRODUCT'
  | 'OPERATIONAL';

export type PulseReportFrequency = 'MONTHLY' | 'WEEKLY' | 'DAILY' | 'EVENT_DRIVEN';
export type PulseReportType = 'DAILY_BUSINESS' | 'MONTHLY_EXECUTIVE' | 'WEEKLY_MANAGEMENT' | 'CUSTOM';
export type PulseDeliveryChannel = 'WHATSAPP' | 'TELEGRAM' | 'EMAIL';
export type PulseDeliveryStatus =
  | 'PENDING'
  | 'SENT'
  | 'DELIVERED'
  | 'FAILED'
  | 'MOCKED'
  | 'OPENED_FOR_SHARING'
  | 'CONFIRMED_SENT';
export type PulseRecipientOptStatus = 'OPTED_IN' | 'OPTED_OUT' | 'PENDING_CONFIRMATION';
export type PulseInsightType =
  | 'OBSERVED_FACT'
  | 'CALCULATED_KPI'
  | 'STATISTICAL_OBSERVATION'
  | 'MODEL_INTERPRETATION'
  | 'RECOMMENDED_ACTION';
export type PulseInsightSeverity = 'INFO' | 'POSITIVE' | 'WARNING' | 'CRITICAL';

export interface PulseKPIDefinition {
  key: string;
  name: string;
  category: PulseKPICategory;
  value: number | string | null;
  unit: string;
  formatted_value: string;
  comparison_value?: number | null;
  change_pct?: number | null;
  change_direction?: 'positive' | 'negative' | 'neutral' | null;
  definition: string;
  calculation: string;
  source: string;
  time_window: string;
  limitations?: string | null;
}

export interface PulseTopProductItem {
  product_id: number;
  name: string;
  sku: string;
  category: string;
  units_sold: number;
  revenue: number;
  revenue_share_pct?: number | null;
}

export interface PulseCategoryItem {
  category: string;
  revenue: number;
  units_sold: number;
  share_pct: number;
}

export interface PulseRevenuePoint {
  date: string;
  revenue: number;
  orders: number;
}

export interface PulseKPIPayload {
  financial: Record<string, PulseKPIDefinition>;
  customer: Record<string, PulseKPIDefinition>;
  churn: Record<string, PulseKPIDefinition>;
  retention: Record<string, PulseKPIDefinition>;
  product: Record<string, PulseKPIDefinition>;
  operational: Record<string, PulseKPIDefinition>;
  top_products: PulseTopProductItem[];
  category_performance: PulseCategoryItem[];
  risk_distribution: Record<string, number>;
  urgency_distribution: Record<string, number>;
  revenue_trend: PulseRevenuePoint[];
}

export interface PulseInsightItem {
  insight_id: string;
  type: PulseInsightType;
  category: PulseKPICategory;
  severity: PulseInsightSeverity;
  title: string;
  description: string;
  evidence_kpis: string[];
  action_suggestion?: string | null;
}

export interface PulseCrossPillarAlert {
  id: string;
  pillar: 'FINANCE' | 'INTELLIGENCE' | 'RETENTION' | 'OPERATIONS' | 'SECURITY' | string;
  severity: 'CRITICAL' | 'WARNING' | 'INFO' | string;
  title: string;
  detail: string;
  target_route: string;
}

export interface PulseDashboardOverview {
  as_of_date: string;
  period_start: string;
  period_end: string;
  comparison_period_start?: string | null;
  comparison_period_end?: string | null;
  currency?: string;
  kpi_payload: PulseKPIPayload;
  insights: PulseInsightItem[];
  active_alerts_count: number;
  critical_risk_count: number;
  revenue_at_risk_usd: number;
  retention_pending_count: number;
  watermark_status: string;
  is_actionable: boolean;
  data_freshness_hours?: number | null;
  quality_gate_status?: string;
  quality_gate_score?: number | null;
  quality_gate_blocking_reasons?: string[];
  quality_gate_warnings?: string[];
  ledger_integrity_status?: string;
  ledger_posted_entries_count?: number;
  ingestion_health?: Record<string, any>;
  intelligence_findings?: Record<string, any>;
  security_and_backup_status?: Record<string, any>;
  cross_pillar_alerts?: PulseCrossPillarAlert[];
}

export interface PulsePlainLanguageGuidance {
  title: string;
  what_happened: string;
  what_it_means: string;
  why_it_matters: string;
  suggested_action: string;
}

export interface PulseReportListItem {
  id: string;
  report_title: string;
  report_type: PulseReportType;
  period_start: string;
  period_end: string;
  created_at: string;
  watermark_status: string;
  pdf_available: boolean;
  access_token: string;
  token_expires_at: string;
  deliveries_count: number;
  approval_status?: string;
  sharing_status?: string;
}

export interface PulseReportDetail {
  id: string;
  business_id: string;
  report_title: string;
  report_type: PulseReportType;
  period_start: string;
  period_end: string;
  comparison_period_start?: string | null;
  comparison_period_end?: string | null;
  kpi_payload: PulseKPIPayload;
  insights: PulseInsightItem[];
  executive_summary: string;
  messaging_summary: string;
  pdf_available: boolean;
  pdf_sha256?: string | null;
  watermark_status: string;
  access_token: string;
  token_expires_at: string;
  created_at: string;
  deliveries_count: number;
  approval_status?: 'DRAFT' | 'PENDING_APPROVAL' | 'APPROVED';
  approved_at?: string | null;
  approved_by?: string | null;
  sharing_status?: 'GENERATED' | 'APPROVED' | 'OPENED_FOR_SHARING' | 'CONFIRMED_SENT';
  sharing_history?: Array<{
    status: string;
    channel: string;
    timestamp: string;
    approved_by?: string;
    recipient_name?: string;
    recipient_destination?: string;
    notes?: string;
  }>;
  plain_language_narrative?: Record<string, PulsePlainLanguageGuidance>;
}

export interface PulseWhatsAppShareResponse {
  report_id: string;
  recipient_destination?: string | null;
  recipient_name?: string | null;
  formatted_summary: string;
  whatsapp_url: string;
  web_whatsapp_url: string;
  instructions: string[];
}

export interface PulseRecipientConfig {
  name: string;
  channel: PulseDeliveryChannel;
  destination: string;
  role: string;
}

export interface PulseScheduleCreateRequest {
  schedule_name: string;
  report_type?: PulseReportType;
  frequency?: PulseReportFrequency;
  day_of_month?: number | null;
  day_of_week?: number | null;
  time_of_day?: string;
  timezone?: string;
  is_enabled?: boolean;
  channel_types?: PulseDeliveryChannel[];
  recipients?: PulseRecipientConfig[];
  kpi_categories?: PulseKPICategory[];
  alert_triggers?: Record<string, boolean>;
}

export interface PulseScheduleUpdateRequest {
  schedule_name?: string;
  report_type?: PulseReportType;
  frequency?: PulseReportFrequency;
  day_of_month?: number | null;
  day_of_week?: number | null;
  time_of_day?: string;
  timezone?: string;
  is_enabled?: boolean;
  channel_types?: PulseDeliveryChannel[];
  recipients?: PulseRecipientConfig[];
  kpi_categories?: PulseKPICategory[];
  alert_triggers?: Record<string, boolean>;
}

export interface PulseScheduleResponse {
  id: number;
  business_id: string;
  schedule_name: string;
  report_type: PulseReportType;
  frequency: PulseReportFrequency;
  day_of_month?: number | null;
  day_of_week?: number | null;
  time_of_day: string;
  timezone: string;
  is_enabled: boolean;
  channel_types: PulseDeliveryChannel[];
  recipients: PulseRecipientConfig[];
  kpi_categories: PulseKPICategory[];
  alert_triggers: Record<string, any>;
  last_run_at?: string | null;
  next_run_at?: string | null;
  created_at: string;
}

export interface PulseGenerateReportRequest {
  report_type: PulseReportType;
  date_from: string;
  date_to: string;
  comparison_date_from?: string;
  comparison_date_to?: string;
  report_title?: string;
  force_regenerate?: boolean;
  idempotency_key?: string;
}

export interface PulseTestDispatchRequest {
  report_id: string;
  channel: PulseDeliveryChannel;
  destination: string;
  recipient_name?: string;
}

export interface PulseDeliveryLogItem {
  id: number;
  report_id: string;
  channel: PulseDeliveryChannel;
  recipient_destination: string;
  recipient_name?: string | null;
  status: PulseDeliveryStatus;
  external_message_id?: string | null;
  error_message?: string | null;
  attempts: number;
  dispatched_at?: string | null;
  delivered_at?: string | null;
  created_at: string;
}

export interface PulseRecipientItem {
  id: number;
  recipient_name: string;
  channel: PulseDeliveryChannel;
  destination: string;
  role: string;
  opt_status: PulseRecipientOptStatus;
  opted_at: string;
  opt_out_reason?: string | null;
}

export interface PulseRecipientOptRequest {
  recipient_name: string;
  channel: PulseDeliveryChannel;
  destination: string;
  role?: string;
  opt_status: PulseRecipientOptStatus;
  opt_out_reason?: string | null;
}

export type PulseChannelStatusType = 'LIVE_CONFIGURED' | 'LOCAL_MAILPIT' | 'SANDBOX_MOCK' | 'DISCONNECTED';

export interface PulseChannelStatusItem {
  channel: PulseDeliveryChannel;
  status: PulseChannelStatusType;
  is_live: boolean;
  destination_hint?: string | null;
  provider_details?: Record<string, any>;
  setup_guide: string;
}

export interface PulseChannelConfigureRequest {
  channel: PulseDeliveryChannel;
  smtp_host?: string;
  smtp_port?: number;
  smtp_user?: string;
  smtp_password?: string;
  from_email?: string;
  use_mailpit?: boolean;
  bot_token?: string;
  whatsapp_api_token?: string;
  whatsapp_phone_number_id?: string;
  whatsapp_business_account_id?: string;
}

export interface PulseDestinationVerifyRequest {
  channel: PulseDeliveryChannel;
  destination: string;
}

export interface PulseDestinationVerifyResponse {
  valid: boolean;
  channel: PulseDeliveryChannel;
  destination: string;
  normalized_destination?: string | null;
  error?: string | null;
  metadata?: Record<string, any>;
}

