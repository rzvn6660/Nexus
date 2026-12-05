/**
 * API client service for NEXUS Finance Brain (Phase 4C).
 * Financial Intelligence & CFO Decision Engine.
 */

import { apiRequest } from './api';
import {
  AnomalyScanReport,
  Budget,
  BudgetVarianceReport,
  CFODecisionBrief,
  CFODecisionRecommendation,
  CFORadarReport,
  DCFValuationReport,
  ForecastAccuracyReport,
  ForecastVarianceItem,
  LineageRecord,
  QualityGateReport,
  ScenarioComparisonReport,
  ThirteenWeekForecastResult,
  ThreeStatementModelResult,
  UnitEconomicsReport,
  WorkingCapitalReport,
} from '../types/financeIntelligence';

export const FinanceIntelligenceService = {
  /**
   * CFO Health Radar: Profitability, Liquidity, Solvency, Efficiency
   */
  async getHealthRadar(
    businessId: string,
    payload: {
      period_start: string;
      period_end: string;
      comparison_period_start?: string;
      comparison_period_end?: string;
      save_snapshot?: boolean;
    }
  ): Promise<CFORadarReport> {
    return apiRequest<CFORadarReport>(
      `/api/v1/finance/intelligence/${businessId}/health-radar`,
      {
        method: 'POST',
        body: JSON.stringify({
          period_start: payload.period_start,
          period_end: payload.period_end,
          comparison_period_start: payload.comparison_period_start,
          comparison_period_end: payload.comparison_period_end,
          save_snapshot: payload.save_snapshot ?? false,
        }),
      }
    );
  },

  /**
   * FP&A Budgets: Create Budget
   */
  async createBudget(
    businessId: string,
    payload: {
      name: string;
      fiscal_year: number;
      budget_type?: string;
      currency?: string;
      notes?: string;
      lines?: any[];
    }
  ): Promise<Budget> {
    return apiRequest<Budget>(
      `/api/v1/finance/intelligence/${businessId}/budgets`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * FP&A Budgets: Approve Budget
   */
  async approveBudget(
    businessId: string,
    budgetId: string,
    approverName: string
  ): Promise<Budget> {
    return apiRequest<Budget>(
      `/api/v1/finance/intelligence/${businessId}/budgets/${budgetId}/approve`,
      {
        method: 'POST',
        body: JSON.stringify({ approver_name: approverName }),
      }
    );
  },

  /**
   * FP&A Budgets: Create Revision
   */
  async createBudgetRevision(
    businessId: string,
    budgetId: string,
    revisionNotes: string
  ): Promise<Budget> {
    return apiRequest<Budget>(
      `/api/v1/finance/intelligence/${businessId}/budgets/${budgetId}/revision`,
      {
        method: 'POST',
        body: JSON.stringify({ revision_notes: revisionNotes }),
      }
    );
  },

  /**
   * FP&A: Compute Budget Variance
   */
  async computeBudgetVariance(
    businessId: string,
    payload: {
      budget_id: string;
      start_date: string;
      end_date: string;
    }
  ): Promise<BudgetVarianceReport> {
    return apiRequest<BudgetVarianceReport>(
      `/api/v1/finance/intelligence/${businessId}/budgets/variance`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Three-Statement Financial Simulator
   */
  async runThreeStatementModel(
    businessId: string,
    payload: Record<string, any>
  ): Promise<ThreeStatementModelResult> {
    return apiRequest<ThreeStatementModelResult>(
      `/api/v1/finance/intelligence/${businessId}/three-statement-model`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * 13-Week Cash Flow Forecast
   */
  async getCashForecast(
    businessId: string,
    payload: {
      as_of_date: string;
      scenario_name?: string;
      minimum_cash_buffer?: string;
      recurring_weekly_payroll?: string;
      recurring_weekly_opex?: string;
      persist_in_db?: boolean;
    }
  ): Promise<ThirteenWeekForecastResult> {
    return apiRequest<ThirteenWeekForecastResult>(
      `/api/v1/finance/intelligence/${businessId}/cash-forecast`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Working Capital Diagnostics
   */
  async getWorkingCapital(
    businessId: string,
    payload: {
      start_date: string;
      end_date: string;
    }
  ): Promise<WorkingCapitalReport> {
    return apiRequest<WorkingCapitalReport>(
      `/api/v1/finance/intelligence/${businessId}/working-capital`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Strategic Scenario Simulator & Sensitivity Matrix
   */
  async compareScenarios(
    businessId: string,
    payload: {
      start_date: string;
      end_date: string;
    }
  ): Promise<ScenarioComparisonReport> {
    return apiRequest<ScenarioComparisonReport>(
      `/api/v1/finance/intelligence/${businessId}/scenarios/compare`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Unit Economics & Break-Even
   */
  async getUnitEconomics(
    businessId: string,
    payload: {
      start_date: string;
      end_date: string;
    }
  ): Promise<UnitEconomicsReport> {
    return apiRequest<UnitEconomicsReport>(
      `/api/v1/finance/intelligence/${businessId}/unit-economics`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Financial Anomalies & Risk Radar
   */
  async scanAnomalies(
    businessId: string,
    payload: {
      start_date: string;
      end_date: string;
      persist_alerts?: boolean;
    }
  ): Promise<AnomalyScanReport> {
    return apiRequest<AnomalyScanReport>(
      `/api/v1/finance/intelligence/${businessId}/anomalies/scan`,
      {
        method: 'POST',
        body: JSON.stringify({
          start_date: payload.start_date,
          end_date: payload.end_date,
          persist_alerts: payload.persist_alerts ?? false,
        }),
      }
    );
  },

  /**
   * Valuation Studio: DCF Analysis
   */
  async runDCFValuation(
    businessId: string,
    payload: Record<string, any>
  ): Promise<DCFValuationReport> {
    return apiRequest<DCFValuationReport>(
      `/api/v1/finance/intelligence/${businessId}/valuation/dcf`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * CFO Decision Recommendations: List
   */
  async listDecisions(
    businessId: string,
    approvalStatus?: string
  ): Promise<CFODecisionRecommendation[]> {
    const q = approvalStatus ? `?approval_status=${approvalStatus}` : '';
    return apiRequest<CFODecisionRecommendation[]>(
      `/api/v1/finance/intelligence/${businessId}/decisions${q}`
    );
  },

  /**
   * CFO Decision Recommendations: Approve
   */
  async approveDecision(
    businessId: string,
    decisionId: string,
    approverName: string
  ): Promise<CFODecisionRecommendation> {
    return apiRequest<CFODecisionRecommendation>(
      `/api/v1/finance/intelligence/${businessId}/decisions/${decisionId}/approve`,
      {
        method: 'POST',
        body: JSON.stringify({ approver_name: approverName }),
      }
    );
  },

  /**
   * CFO Decision Recommendations: Reject
   */
  async rejectDecision(
    businessId: string,
    decisionId: string,
    rejectionReason: string
  ): Promise<CFODecisionRecommendation> {
    return apiRequest<CFODecisionRecommendation>(
      `/api/v1/finance/intelligence/${businessId}/decisions/${decisionId}/reject`,
      {
        method: 'POST',
        body: JSON.stringify({ rejection_reason: rejectionReason }),
      }
    );
  },

  /**
   * CFO Decision Recommendations: Record Outcome
   */
  async recordDecisionOutcome(
    businessId: string,
    decisionId: string,
    outcomeNotes: string
  ): Promise<CFODecisionRecommendation> {
    return apiRequest<CFODecisionRecommendation>(
      `/api/v1/finance/intelligence/${businessId}/decisions/${decisionId}/outcome`,
      {
        method: 'POST',
        body: JSON.stringify({ outcome_notes: outcomeNotes }),
      }
    );
  },

  /**
   * Executive CFO Brief: Aggregate
   */
  async getCFOBrief(
    businessId: string,
    payload: {
      start_date: string;
      end_date: string;
    }
  ): Promise<CFODecisionBrief> {
    return apiRequest<CFODecisionBrief>(
      `/api/v1/finance/intelligence/${businessId}/reports/cfo-brief`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Executive CFO Brief: Download PDF
   */
  async downloadCFOBriefPDF(
    businessId: string,
    payload: {
      start_date: string;
      end_date: string;
    }
  ): Promise<Blob> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      Accept: 'application/pdf',
    };
    const authToken = typeof window !== 'undefined' ? localStorage.getItem('nexus_access_token') : null;
    if (authToken) {
      headers['Authorization'] = `Bearer ${authToken}`;
    }
    const response = await fetch(
      `/api/v1/finance/intelligence/${businessId}/reports/cfo-brief/pdf`,
      {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
      }
    );
    if (!response.ok) {
      throw new Error(`PDF generation failed: ${response.statusText}`);
    }
    return response.blob();
  },

  /**
   * CFO Decision Recommendations: Implement Decision
   */
  async implementDecision(
    businessId: string,
    decisionId: string,
    payload: {
      implemented_by: string;
      implementation_notes: string;
      metadata?: Record<string, any>;
    }
  ): Promise<CFODecisionRecommendation> {
    return apiRequest<CFODecisionRecommendation>(
      `/api/v1/finance/intelligence/${businessId}/decisions/${decisionId}/implement`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Centralized Financial Intelligence Quality Gate: Evaluate
   */
  async evaluateQualityGate(
    businessId: string,
    payload?: {
      gate_type?: string;
      model_inputs?: Record<string, any>;
    }
  ): Promise<QualityGateReport> {
    return apiRequest<QualityGateReport>(
      `/api/v1/finance/intelligence/${businessId}/quality-gate/evaluate`,
      {
        method: 'POST',
        body: JSON.stringify(payload || {}),
      }
    );
  },

  /**
   * Centralized Financial Intelligence Quality Gate: Latest
   */
  async getLatestQualityGate(
    businessId: string,
    gateType: string = 'INTELLIGENCE_PREFLIGHT'
  ): Promise<QualityGateReport> {
    return apiRequest<QualityGateReport>(
      `/api/v1/finance/intelligence/${businessId}/quality-gate/latest?gate_type=${gateType}`,
      {
        method: 'GET',
      }
    );
  },

  /**
   * Data Lineage & Provenance: Get History
   */
  async getEntityLineage(
    businessId: string,
    entityType: string,
    entityId: string
  ): Promise<LineageRecord[]> {
    return apiRequest<LineageRecord[]>(
      `/api/v1/finance/intelligence/${businessId}/lineage/${entityType}/${entityId}`,
      {
        method: 'GET',
      }
    );
  },

  /**
   * Forecast vs Actual: Reconcile and calculate variances
   */
  async reconcileForecastVsActual(
    businessId: string,
    forecastId: string
  ): Promise<ForecastVarianceItem[]> {
    return apiRequest<ForecastVarianceItem[]>(
      `/api/v1/finance/intelligence/${businessId}/forecast-vs-actual/reconcile`,
      {
        method: 'POST',
        body: JSON.stringify({ forecast_id: forecastId }),
      }
    );
  },

  /**
   * Forecast vs Actual: Fetch recorded variances
   */
  async getForecastVariances(
    businessId: string,
    forecastId: string
  ): Promise<ForecastVarianceItem[]> {
    return apiRequest<ForecastVarianceItem[]>(
      `/api/v1/finance/intelligence/${businessId}/forecast-vs-actual/${forecastId}`,
      {
        method: 'GET',
      }
    );
  },

  /**
   * Forecast Accuracy: Statistical scorecards (MAE, RMSE, WAPE, MAPE, Bias)
   */
  async evaluateForecastAccuracy(
    businessId: string,
    payload: {
      forecast_type: string;
      evaluation_period_start: string;
      evaluation_period_end: string;
    }
  ): Promise<ForecastAccuracyReport> {
    return apiRequest<ForecastAccuracyReport>(
      `/api/v1/finance/intelligence/${businessId}/forecast-accuracy/evaluate`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  // =========================================================================
  // R5 ESSENTIAL ACCOUNTING: COA, OPENING BALANCES, BANK REC, TAX & FX
  // =========================================================================

  async listChartOfAccounts(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/coa`);
  },

  async listOpeningBalanceBatches(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/opening-balances`);
  },

  async createOpeningBalanceBatch(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/opening-balances`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async submitOpeningBalanceBatch(businessId: string, batchId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/opening-balances/${batchId}/submit`,
      { method: 'POST' }
    );
  },

  async approvePostOpeningBalanceBatch(businessId: string, batchId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/opening-balances/${batchId}/approve-post`,
      { method: 'POST' }
    );
  },

  async reconcileOpeningBalanceBatch(businessId: string, batchId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/opening-balances/${batchId}/reconcile`
    );
  },

  async listBankAccounts(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/bank-accounts`);
  },

  async createBankAccount(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/bank-accounts`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async importBankStatementCsv(
    businessId: string,
    bankAccountId: string,
    payload: { file_name: string; csv_content: string }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/import-csv`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async listBankStatementImports(
    businessId: string,
    bankAccountId: string
  ): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/imports`
    );
  },

  async listBankTransactions(
    businessId: string,
    bankAccountId: string
  ): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/transactions`
    );
  },

  async getBankSummary(businessId: string, bankAccountId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/summary`
    );
  },

  async getBankSuggestions(
    businessId: string,
    bankAccountId: string
  ): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/suggestions`
    );
  },

  async matchBankTransaction(
    businessId: string,
    txnId: string,
    payload: { journal_entry_id: string; journal_line_id: string }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bank-transactions/${txnId}/match`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async unmatchBankTransaction(
    businessId: string,
    txnId: string,
    reason?: string
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bank-transactions/${txnId}/unmatch`,
      { method: 'POST', body: JSON.stringify({ reason }) }
    );
  },

  async draftBankAdjustment(
    businessId: string,
    txnId: string,
    payload: { adjustment_type: string; counterpart_account_code?: string; description?: string }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bank-transactions/${txnId}/adjustment-draft`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async approveBankAdjustment(businessId: string, txnId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bank-transactions/${txnId}/adjustment-approve`,
      { method: 'POST' }
    );
  },

  async listTaxPolicies(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/tax-policies`);
  },

  async createTaxPolicy(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/tax-policies`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async calculateTaxPreview(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/tax-policies/calculate`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async listFxRates(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/fx-rates`);
  },

  async createFxRate(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/fx-rates`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listFxRevaluations(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/fx-revaluations`);
  },

  async createFxRevaluationDraft(
    businessId: string,
    payload: { period_id: string; revaluation_date: string }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/fx-revaluations/draft`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async approvePostFxRevaluation(businessId: string, runId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/fx-revaluations/${runId}/approve-post`,
      { method: 'POST' }
    );
  },

  async getLegacyCutoverStatus(businessId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/legacy-cutover/status`);
  },

  async initializeLegacyCoa(
    businessId: string,
    payload: { cutover_date: string; account_mappings?: Record<string, string> }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/legacy-cutover/initialize-coa`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },
};
