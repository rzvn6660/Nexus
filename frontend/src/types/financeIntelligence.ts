/**
 * TypeScript type definitions for NEXUS Finance Brain (Phase 4C).
 * Financial Intelligence, Health Radar, FP&A, 3-Statement Simulator,
 * 13-Week Cash Forecasting, Working Capital, Scenarios, Unit Economics,
 * Anomalies, Valuation Studio, and CFO Decision Centre.
 */

export interface HealthMetric {
  code: string;
  name: string;
  category: 'PROFITABILITY' | 'LIQUIDITY' | 'SOLVENCY' | 'EFFICIENCY';
  value: string | null;
  display_unit: 'PERCENTAGE' | 'RATIO' | 'DAYS' | 'CURRENCY';
  formula: string;
  interpretation: string;
  status: 'HEALTHY' | 'WARNING' | 'CRITICAL' | 'DATA_UNAVAILABLE' | 'NOT_APPLICABLE';
  trend: 'IMPROVING' | 'STABLE' | 'DETERIORATING' | 'INSUFFICIENT_DATA';
  benchmark_policy: string;
  data_sufficiency: string;
  supporting_sources: string[];
  caveats: string[];
}

export interface CFORadarReport {
  business_id: string;
  as_of_date: string;
  period_start: string;
  period_end: string;
  profitability_score: string;
  liquidity_score: string;
  solvency_score: string;
  efficiency_score: string;
  overall_health_score: string;
  overall_status: 'EXCELLENT' | 'HEALTHY' | 'WATCHLIST' | 'DISTRESSED';
  metrics: HealthMetric[];
  summary_findings: string[];
  missing_data_warnings: string[];
}

export interface BudgetLineItem {
  id?: string;
  period_month: number;
  account_id?: string;
  account_category: string;
  department?: string;
  budgeted_amount: string;
  notes?: string;
}

export interface Budget {
  id: string;
  business_id: string;
  name: string;
  fiscal_year: number;
  budget_type: string;
  version: number;
  status: string;
  currency: string;
  notes?: string;
  approved_by?: string;
  approved_at?: string;
}

export interface VarianceInvestigation {
  category: string;
  observed_variance: string;
  variance_pct?: string;
  underlying_balances: Record<string, string>;
  confirmed_facts: string[];
  hypotheses: string[];
  recommended_investigation: string;
  potential_corrective_action: string;
}

export interface BudgetVarianceReport {
  business_id: string;
  budget_id: string;
  budget_name: string;
  fiscal_year: number;
  period_start: string;
  period_end: string;
  total_budgeted_revenue: string;
  total_actual_revenue: string;
  revenue_variance: string;
  revenue_variance_pct?: string;
  revenue_classification: string;
  total_budgeted_expenses: string;
  total_actual_expenses: string;
  expense_variance: string;
  expense_variance_pct?: string;
  expense_classification: string;
  budgeted_net_operating_profit: string;
  actual_net_operating_profit: string;
  operating_profit_variance: string;
  line_variances: Array<{
    category: string;
    account_name: string;
    budgeted_amount: string;
    actual_amount: string;
    absolute_variance: string;
    percentage_variance?: string;
    variance_classification: string;
    is_significant: boolean;
    investigation_notes?: string;
  }>;
  investigations: VarianceInvestigation[];
}

export interface ProjectedIncomeStatement {
  period_index: number;
  period_year: number;
  revenue: string;
  cogs: string;
  gross_profit: string;
  operating_expenses: string;
  ebitda: string;
  depreciation: string;
  ebit: string;
  interest_expense: string;
  ebt: string;
  tax_expense: string;
  net_income: string;
}

export interface ProjectedBalanceSheet {
  period_index: number;
  period_year: number;
  cash_and_equivalents: string;
  accounts_receivable: string;
  inventory: string;
  total_current_assets: string;
  gross_ppe: string;
  accumulated_depreciation: string;
  net_ppe: string;
  total_assets: string;
  accounts_payable: string;
  short_term_debt: string;
  total_current_liabilities: string;
  long_term_debt: string;
  total_liabilities: string;
  common_stock: string;
  retained_earnings: string;
  total_equity: string;
  total_liabilities_and_equity: string;
  balance_check_variance: string;
  is_balanced: boolean;
}

export interface ProjectedCashFlowStatement {
  period_index: number;
  period_year: number;
  net_income: string;
  depreciation_addback: string;
  delta_ar: string;
  delta_inventory: string;
  delta_ap: string;
  cash_from_operations: string;
  capital_expenditures: string;
  cash_from_investing: string;
  debt_issuance_or_repayment: string;
  dividends_paid: string;
  cash_from_financing: string;
  net_cash_change: string;
  opening_cash: string;
  closing_cash: string;
  reconciles_to_balance_sheet: boolean;
}

export interface PeriodModelOutput {
  period_index: number;
  period_year: number;
  income_statement: ProjectedIncomeStatement;
  balance_sheet: ProjectedBalanceSheet;
  cash_flow_statement: ProjectedCashFlowStatement;
  iterations_run: number;
  convergence_residual: string;
  convergence_status: string;
}

export interface ThreeStatementModelResult {
  business_id: string;
  scenario_name: string;
  model_status: 'SUCCESS' | 'FAILED_CONVERGENCE';
  periods: PeriodModelOutput[];
  error_message?: string;
}

export interface WeeklyCashBucket {
  week_number: number;
  start_date: string;
  end_date: string;
  opening_cash: string;
  contractual_collections: string;
  expected_collections: string;
  contractual_supplier_payments: string;
  expected_supplier_payments: string;
  payroll_and_recurring_opex: string;
  tax_and_statutory_obligations: string;
  debt_service: string;
  capex_disbursements: string;
  total_cash_inflows: string;
  total_cash_outflows: string;
  net_cash_movement: string;
  closing_cash: string;
  is_shortfall: boolean;
  confidence_level: string;
}

export interface ThirteenWeekForecastResult {
  business_id: string;
  scenario_name: string;
  as_of_date: string;
  starting_cash: string;
  minimum_projected_cash: string;
  minimum_cash_week: number;
  ending_cash: string;
  total_projected_inflows: string;
  total_projected_outflows: string;
  net_13_week_change: string;
  has_liquidity_shortfall: boolean;
  minimum_buffer_threshold: string;
  shortfall_amount: string;
  overall_confidence_score: string;
  weeks: WeeklyCashBucket[];
  key_assumptions: string[];
  forecast_id?: string;
}

export interface WorkingCapitalRecommendation {
  code: string;
  title: string;
  focus_area: 'RECEIVABLES' | 'PAYABLES' | 'INVENTORY' | 'LIQUIDITY';
  evidence_data: string;
  expected_cash_unlocked: string;
  urgency: 'HIGH' | 'MEDIUM' | 'LOW';
  implementation_steps: string[];
  risks_and_considerations: string;
}

export interface WorkingCapitalReport {
  business_id: string;
  as_of_date: string;
  period_start: string;
  period_end: string;
  total_current_assets: string;
  total_current_liabilities: string;
  net_working_capital: string;
  dso_days: string;
  dio_days?: string;
  dpo_days: string;
  cash_conversion_cycle_days?: string;
  ar_total_balance: string;
  ar_past_due_balance: string;
  ar_past_due_percent: string;
  ap_total_balance: string;
  ap_past_due_balance: string;
  inventory_balance: string;
  slow_moving_inventory_count: number;
  recommendations: WorkingCapitalRecommendation[];
}

export interface ScenarioSimulationOutput {
  scenario_id?: string;
  scenario_name: string;
  scenario_type: 'BASE' | 'OPTIMISTIC' | 'PESSIMISTIC' | 'CUSTOM';
  revenue: string;
  gross_profit: string;
  gross_margin: string;
  operating_expenses: string;
  ebit: string;
  net_income: string;
  projected_ending_cash: string;
  net_working_capital: string;
  break_even_revenue: string;
  revenue_impact_vs_base: string;
  net_income_impact_vs_base: string;
  cash_impact_vs_base: string;
  liquidity_risk_level: 'LOW' | 'MODERATE' | 'HIGH' | 'CRITICAL';
  driver_assumptions: Record<string, any>;
}

export interface SensitivityMatrixResult {
  row_driver_name: string;
  row_driver_unit: string;
  row_steps: string[];
  col_driver_name: string;
  col_driver_unit: string;
  col_steps: string[];
  grid: Array<Array<{
    revenue_growth: string;
    cogs_inflation: string;
    net_income: string;
    ending_cash: string;
    is_profitable: boolean;
  }>>;
}

export interface ScenarioComparisonReport {
  business_id: string;
  as_of_date: string;
  base_case: ScenarioSimulationOutput;
  scenarios: ScenarioSimulationOutput[];
  sensitivity_analysis?: SensitivityMatrixResult;
}

export type InventoryCostStatus =
  | 'KNOWN_COST'
  | 'UNKNOWN_COST'
  | 'EXPLICIT_ZERO_COST'
  | 'NOT_APPLICABLE';

export interface ProductEconomicsItem {
  product_id: number;
  product_name: string;
  sku?: string;
  units_sold: string;
  total_revenue: string;
  average_selling_price: string;
  unit_cost?: string;
  total_cogs?: string;
  gross_profit?: string;
  gross_margin?: string;
  cost_status: 'VERIFIED' | 'DATA_UNAVAILABLE' | InventoryCostStatus;
}

export interface ConcentrationMetric {
  name: string;
  top_5_share_pct: string;
  top_10_share_pct: string;
  herfindahl_index: string;
  risk_assessment: 'LOW' | 'MODERATE' | 'HIGH_CONCENTRATION';
}

export interface UnitEconomicsReport {
  business_id: string;
  period_start: string;
  period_end: string;
  total_revenue: string;
  variable_costs: string;
  fixed_costs: string;
  contribution_margin: string;
  contribution_margin_ratio: string;
  break_even_revenue: string;
  margin_of_safety_revenue: string;
  margin_of_safety_percent: string;
  product_economics: ProductEconomicsItem[];
  customer_concentration: ConcentrationMetric;
  product_concentration: ConcentrationMetric;
  data_sufficiency: string;
  missing_cost_warning?: string;
}

export interface AnomalyItem {
  rule_name: string;
  severity: 'CRITICAL' | 'WARNING' | 'INFO';
  category: string;
  affected_area: string;
  period_date?: string;
  observed_value?: string;
  expected_value?: string;
  variance?: string;
  evidence_payload: Record<string, any>;
  investigation_recommendation: string;
  false_positive_risk: string;
}

export interface AnomalyScanReport {
  business_id: string;
  scan_date: string;
  total_anomalies_found: number;
  critical_count: number;
  warning_count: number;
  info_count: number;
  alerts: AnomalyItem[];
  benford_conformity_status: string;
}

export interface ForecastCashFlowYear {
  year: number;
  ebit: string;
  tax_rate: string;
  nopat: string;
  depreciation: string;
  capex: string;
  change_in_nwc: string;
  free_cash_flow_to_firm: string;
  discount_period: string;
  discount_factor: string;
  present_value: string;
}

export interface DCFValuationReport {
  business_id: string;
  valuation_date: string;
  currency: string;
  forecast_years: number;
  discount_rate_wacc: string;
  terminal_growth_rate: string;
  present_value_of_forecast_cash_flows: string;
  terminal_year_fcf: string;
  terminal_value_undiscounted: string;
  present_value_of_terminal_value: string;
  enterprise_value: string;
  total_debt: string;
  cash_and_equivalents: string;
  net_debt: string;
  equity_value: string;
  projected_fcf_stream: ForecastCashFlowYear[];
  sensitivity_wacc_vs_growth: Array<Array<{
    wacc: string;
    growth_rate: string;
    enterprise_value: string;
    equity_value: string;
  }>>;
  model_assumptions: Record<string, any>;
  disclaimer: string;
}

export interface CFODecisionRecommendation {
  id: string;
  business_id: string;
  title: string;
  business_problem: string;
  financial_evidence: Record<string, any>;
  supporting_calculations: Record<string, any>;
  expected_benefit?: string;
  benefit_description?: string;
  estimated_cost?: string;
  cost_description?: string;
  risks: string[];
  assumptions: string[];
  confidence_score: string;
  data_sufficiency: string;
  alternatives: Array<{ name: string; impact: string }>;
  requires_human_approval: boolean;
  approval_status: 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED' | 'IMPLEMENTED';
  approved_by?: string;
  approved_at?: string;
  financial_objective?: string;
  source_metrics?: Record<string, any>;
  potential_downside?: string;
  generation_version?: number;
  underlying_data_hash?: string;
  rejection_reason?: string;
  implemented_by?: string;
  implemented_at?: string;
  implementation_record?: Record<string, any>;
  outcome_tracked?: string;
}

export interface CFODecisionBrief {
  business_id: string;
  report_title: string;
  reporting_period: string;
  generated_at: string;
  currency: string;
  overall_health_score: string;
  overall_health_status: string;
  quality_gate_status: string;
  is_synthetic: boolean;
  executive_summary: string;
  profitability_summary: Record<string, any>;
  liquidity_summary: Record<string, any>;
  solvency_summary: Record<string, any>;
  efficiency_summary: Record<string, any>;
  working_capital_summary: Record<string, any>;
  thirteen_week_liquidity_outlook: Record<string, any>;
  open_anomalies_count: number;
  recommended_decisions: Array<{
    code: string;
    title: string;
    expected_cash_unlocked: string;
    urgency: string;
    steps?: string[];
  }>;
  data_quality_disclosures: string[];
  lineage_metadata?: Record<string, any>;
}

export interface QualityGateCheck {
  status: 'PASS' | 'WARNING' | 'INSUFFICIENT' | 'BLOCKED' | 'REQUIRES_REVIEW';
  details: string;
}

export interface QualityGateReport {
  id: string;
  business_id: string;
  gate_type: string;
  overall_status: 'READY' | 'READY_WITH_WARNINGS' | 'INSUFFICIENT_DATA' | 'BLOCKED' | 'DATA_UNAVAILABLE' | 'REQUIRES_REVIEW';
  checks_summary: Record<string, QualityGateCheck>;
  blocking_reasons: string[];
  warnings: string[];
  is_blocked: boolean;
  evaluated_by: string;
  created_at: string;
}

export interface LineageRecord {
  id: string;
  business_id: string;
  entity_type: string;
  entity_id: string;
  metric_name: string;
  reporting_period: string;
  currency: string;
  data_classification: 'ACTUAL' | 'ESTIMATE' | 'FORECAST' | 'ASSUMPTION' | 'SYNTHETIC' | 'UNAVAILABLE';
  source_dataset: string;
  calculation_method: string;
  policy_version: string;
  data_freshness_seconds?: number;
  missing_inputs: string[];
  confidence_status: string;
  model_version: string;
  provenance_metadata: Record<string, any>;
  created_at: string;
}

export interface ForecastVarianceItem {
  id: string;
  period_start: string;
  period_end: string;
  category: string;
  forecast_amount: string;
  actual_amount: string;
  variance_amount: string;
  variance_percent?: string;
  is_favorable: boolean;
  materiality_threshold_exceeded: boolean;
  explanation?: string;
  currency: string;
}

export interface ForecastAccuracyReport {
  id: string;
  business_id: string;
  forecast_type: string;
  evaluation_period_start: string;
  evaluation_period_end: string;
  observation_count: number;
  excluded_count: number;
  mae?: string;
  rmse?: string;
  wape?: string;
  mape?: string;
  forecast_bias?: string;
  directional_accuracy?: string;
  data_sufficiency: 'SUFFICIENT' | 'INSUFFICIENT' | 'LOW_SAMPLE';
  formula_metadata: Record<string, any>;
  known_limitations: string[];
  created_at: string;
}

// ==============================================================================
// GL-BACKED FINANCIAL STATEMENTS & TRIAL BALANCE (WP-4A)
// ==============================================================================

export interface GLIncomeStatementMetrics {
  gross_sales: string;
  discounts_allowed: string;
  returns_and_allowances: string;
  net_revenue: string;
  cogs: string;
  gross_profit: string;
  uncosted_inventory_hold_balance: string;
  cost_disclosure: string;
  operating_expenses: Record<string, string>;
  total_operating_expenses: string;
  ebitda: string;
  depreciation: string;
  operating_income_ebit: string;
  other_income: string;
  tax_expense: string;
  net_income: string;
}

export interface GLIncomeStatementResponse {
  business_id: string;
  report_name: string;
  currency: string;
  period: {
    start_date: string;
    end_date: string;
  };
  primary: GLIncomeStatementMetrics;
  comparative?: GLIncomeStatementMetrics | null;
}

export interface GLBalanceSheetResponse {
  business_id: string;
  report_name: string;
  as_of_date: string;
  currency: string;
  is_balanced: boolean;
  balance_discrepancy: string;
  assets: {
    current_assets: Record<string, string>;
    total_current_assets: string;
    non_current_assets: {
      gross_fixed_assets: string;
      accumulated_depreciation: string;
      net_fixed_assets: string;
    };
    total_assets: string;
  };
  liabilities: {
    current_liabilities: Record<string, string>;
    total_current_liabilities: string;
    non_current_liabilities: Record<string, string>;
    total_liabilities: string;
  };
  equity: {
    contributed_capital: Record<string, string>;
    retained_earnings_historical: string;
    current_period_earnings: string;
    total_equity: string;
  };
  total_liabilities_and_equity: string;
}

export interface GLCashFlowMetrics {
  cash_flows_from_operating_activities: {
    cash_receipts_from_operations: string;
    cash_paid_for_operations_and_suppliers: string;
    net_cash_from_operating_activities: string;
  };
  cash_flows_from_investing_activities: {
    capital_expenditures_and_asset_transactions: string;
    net_cash_from_investing_activities: string;
  };
  cash_flows_from_financing_activities: {
    owner_capital_drawings_and_borrowings: string;
    net_cash_from_financing_activities: string;
  };
  reconciliation: {
    net_change_in_cash: string;
    opening_cash_balance: string;
    ending_cash_balance: string;
  };
}

export interface GLCashFlowResponse {
  business_id: string;
  report_name: string;
  currency: string;
  period: {
    start_date: string;
    end_date: string;
  };
  primary: GLCashFlowMetrics;
  comparative?: GLCashFlowMetrics | null;
}

export interface GLTrialBalanceLineItem {
  account_id: string;
  account_code: string;
  account_name: string;
  account_type: string;
  normal_balance: string;
  debit_total: string | number;
  credit_total: string | number;
  net_debit: string | number;
  net_credit: string | number;
}

export interface GLTrialBalanceResponse {
  business_id: string;
  as_of_date?: string | null;
  period_id?: string | null;
  currency: string;
  is_balanced: boolean;
  total_debits: string | number;
  total_credits: string | number;
  imbalance_variance: string | number;
  line_items: GLTrialBalanceLineItem[];
}

// ==============================================================================
// MASTER DATA TYPES (WP-4C)
// ==============================================================================

export interface CustomerMasterRecord {
  id: number;
  business_id?: string;
  customer_code: string;
  name: string;
  email?: string;
  phone?: string | null;
  city?: string;
  customer_segment: string;
  acquisition_date?: string;
}

export interface ProductMasterRecord {
  id: number;
  business_id?: string;
  sku: string;
  name: string;
  category: string;
  subcategory?: string;
  unit_cost?: string | number | null;
  selling_price: string | number;
  active: boolean;
}

export interface SupplierMasterRecord {
  id: string;
  business_id?: string;
  supplier_code: string;
  name?: string;
  supplier_name?: string;
  tax_id?: string | null;
  email?: string | null;
  phone?: string | null;
  payment_terms: string;
  is_active: boolean;
}

// ==============================================================================
// PENDING PAYMENT QUEUES & ALLOCATION TYPES (WP-4D)
// ==============================================================================

export interface PaymentAuditHistoryItem {
  id: string;
  actor_id: string;
  actor_role: string;
  event_category: string;
  event_timestamp: string;
  rationale?: string | null;
  change_summary: Record<string, any>;
}

export interface PaymentQueueItem {
  id: string;
  business_id: string;
  invoice_id?: string;
  invoice_number?: string;
  invoice_balance_due?: string;
  customer_id?: number;
  customer_name?: string;
  bill_id?: string;
  bill_number?: string;
  bill_balance_due?: string;
  supplier_id?: string;
  supplier_name?: string;
  payment_number: string;
  payment_date: string;
  amount: string;
  currency: string;
  payment_method: string;
  reference?: string | null;
  status: string;
  journal_entry_id?: string | null;
  created_by?: string | null;
  verified_by?: string | null;
  verified_at?: string | null;
  authorized_by?: string | null;
  authorized_at?: string | null;
  is_self_approved: boolean;
  created_at?: string | null;
  audit_history: PaymentAuditHistoryItem[];
}

export interface BatchAllocationResult {
  currency: string;
  total_payment_amount: string;
  allocated_total: string;
  unapplied_amount: string;
  reconciliation_status: 'FULLY_APPLIED' | 'PARTIALLY_APPLIED';
  payments: Array<{
    id: string;
    invoice_id?: string;
    bill_id?: string;
    payment_number: string;
    amount: string;
    status: string;
  }>;
}
