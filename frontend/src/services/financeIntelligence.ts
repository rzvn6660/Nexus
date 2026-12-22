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
  GLBalanceSheetResponse,
  GLCashFlowResponse,
  GLIncomeStatementResponse,
  GLTrialBalanceResponse,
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

  // ------------------------------------------------------------------
  // Workstream 1 & 2: Operational Subledgers, Journals, Periods, Accruals & Signed Tax
  // ------------------------------------------------------------------

  async listInvoices(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/invoices`);
  },

  async createInvoice(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoices`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async issueInvoice(businessId: string, invoiceId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoices/${invoiceId}/issue`, {
      method: 'POST',
    });
  },

  async getArAging(businessId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/ar-aging`);
  },

  async listSuppliers(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/suppliers`);
  },

  async createSupplier(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/suppliers`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listVendorBills(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/vendor-bills`);
  },

  async createVendorBill(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/vendor-bills`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async approveVendorBill(businessId: string, billId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/vendor-bills/${billId}/approve`, {
      method: 'POST',
    });
  },

  async updateDraftVendorBill(
    businessId: string,
    billId: string,
    payload: {
      due_date?: string;
      tax_jurisdiction?: string;
      tax_policy_reference?: string;
      is_tax_recoverable?: boolean;
      document_reference?: string;
    }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/vendor-bills/${billId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async getApAging(businessId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/ap-aging`);
  },

  async listFixedAssets(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/fixed-assets`);
  },

  async createFixedAsset(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/fixed-assets`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async capitalizeFixedAsset(businessId: string, assetId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/fixed-assets/${assetId}/capitalize`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async depreciateFixedAsset(businessId: string, assetId: string, periodNumber: number): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/fixed-assets/${assetId}/depreciate/${periodNumber}`, {
      method: 'POST',
    });
  },

  async listInventoryMovements(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/inventory/movements`);
  },

  async recordInventoryReceipt(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/inventory/receipts`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async createInventoryAdjustment(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/inventory/adjustments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async approveInventoryAdjustment(businessId: string, movementId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/inventory/adjustments/${movementId}/approve`, {
      method: 'POST',
    });
  },

  async listJournals(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/journals`);
  },

  async createJournal(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/journals`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async postJournal(businessId: string, entryId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/journals/${entryId}/post`, {
      method: 'POST',
    });
  },

  async reverseJournal(businessId: string, entryId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/journals/${entryId}/reverse`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async verifyLedger(businessId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/ledger/verify`);
  },

  async listAuditEvents(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/audit-events`);
  },

  async listPeriods(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/periods`);
  },

  async getPreCloseChecks(businessId: string, periodId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/periods/${periodId}/pre-close-checks`);
  },

  async closePeriod(businessId: string, periodId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/periods/${periodId}/close`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async reopenPeriod(businessId: string, periodId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/periods/${periodId}/reopen`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async listAccrualSchedules(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/accruals`);
  },

  async createAccrualSchedule(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/accruals`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async approveAccrualSchedule(businessId: string, scheduleId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/accruals/${scheduleId}/approve`, {
      method: 'POST',
    });
  },

  async postAccrualLine(businessId: string, lineId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/accruals/lines/${lineId}/post`, {
      method: 'POST',
    });
  },

  async reverseAccrualLine(businessId: string, lineId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/accruals/lines/${lineId}/reverse`, {
      method: 'POST',
    });
  },

  async draftInvoicePayment(businessId: string, invoiceId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoices/${invoiceId}/payments/draft`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async submitInvoicePayment(businessId: string, paymentId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoice-payments/${paymentId}/submit`, { method: 'POST' });
  },

  async verifyInvoicePayment(businessId: string, paymentId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoice-payments/${paymentId}/verify`, { method: 'POST' });
  },

  async rejectInvoicePayment(businessId: string, paymentId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoice-payments/${paymentId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason: reason }),
    });
  },

  async listInvoicePayments(
    businessId: string,
    params?: { status?: string; search?: string }
  ): Promise<Array<Record<string, any>>> {
    const search = new URLSearchParams();
    if (params?.status) search.set('status', params.status);
    if (params?.search?.trim()) search.set('search', params.search.trim());
    const qs = search.toString();
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/invoice-payments${qs ? `?${qs}` : ''}`
    );
  },

  async allocateInvoicePayments(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/invoice-payments/allocate-draft`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  async draftBillPayment(businessId: string, billId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/vendor-bills/${billId}/payments/draft`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async submitBillPayment(businessId: string, paymentId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/bill-payments/${paymentId}/submit`, { method: 'POST' });
  },

  async authorizeBillPayment(businessId: string, paymentId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/bill-payments/${paymentId}/authorize`, { method: 'POST' });
  },

  async rejectBillPayment(businessId: string, paymentId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/bill-payments/${paymentId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ rejection_reason: reason }),
    });
  },

  async listBillPayments(
    businessId: string,
    params?: { status?: string; search?: string }
  ): Promise<Array<Record<string, any>>> {
    const search = new URLSearchParams();
    if (params?.status) search.set('status', params.status);
    if (params?.search?.trim()) search.set('search', params.search.trim());
    const qs = search.toString();
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/bill-payments${qs ? `?${qs}` : ''}`
    );
  },

  async allocateBillPayments(
    businessId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/bill-payments/allocate-draft`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  // Commercial & Purchasing (WP-4E)
  async listQuotations(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/commercial/${businessId}/quotations`);
  },
  async createQuotation(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/quotations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async updateQuotation(
    businessId: string,
    id: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/quotations/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },
  async approveQuotation(businessId: string, id: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/quotations/${id}/approve`, { method: 'POST' });
  },
  async acceptQuotation(businessId: string, id: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/quotations/${id}/accept`, { method: 'POST' });
  },
  async convertQuotationToSO(businessId: string, id: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/quotations/${id}/convert-to-sales-order`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async listSalesOrders(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/commercial/${businessId}/sales-orders`);
  },
  async createSalesOrder(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/sales-orders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async approveSalesOrder(businessId: string, id: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/sales-orders/${id}/approve`, { method: 'POST' });
  },
  async convertSOToInvoice(businessId: string, id: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/sales-orders/${id}/convert-to-invoice`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async listPurchaseOrders(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/commercial/${businessId}/purchase-orders`);
  },
  async createPurchaseOrder(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/purchase-orders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async approvePurchaseOrder(businessId: string, id: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/purchase-orders/${id}/approve`, { method: 'POST' });
  },
  async listGoodsReceipts(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/commercial/${businessId}/goods-receipts`);
  },
  async createGoodsReceipt(businessId: string, poId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/purchase-orders/${poId}/goods-receipts`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async convertPOToBill(businessId: string, poId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/purchase-orders/${poId}/convert-to-bill`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  async evaluateThreeWayMatch(businessId: string, poId: string, billId: string): Promise<Record<string, any>> {
    const qs = new URLSearchParams({ purchase_order_id: poId, vendor_bill_id: billId }).toString();
    return apiRequest<Record<string, any>>(`/api/v1/commercial/${businessId}/three-way-match?${qs}`);
  },

  async disposeFixedAsset(businessId: string, assetId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/fixed-assets/${assetId}/dispose`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listTaxKeys(businessId: string): Promise<Array<Record<string, any>>> {
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/tax-keys`);
  },

  async registerTaxKey(businessId: string, payload: { key_id: string; public_key_pem: string }): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/tax-keys`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async revokeTaxKey(businessId: string, keyId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/tax-keys/${keyId}/revoke`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async importSignedTaxPolicy(
    businessId: string,
    payload: { package_payload: Record<string, any>; signature_hex: string; key_id: string }
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/tax-policies/import-signed`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async rollbackTaxPolicy(businessId: string, policyId: string, reason: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/tax-policies/${policyId}/rollback`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async listCustomers(businessId: string, search?: string): Promise<Array<Record<string, any>>> {
    const q = search?.trim() ? `?search=${encodeURIComponent(search.trim())}` : '';
    return apiRequest<Array<Record<string, any>>>(`/api/v1/finance/${businessId}/customers${q}`);
  },

  async getCustomerDetail(businessId: string, customerId: number): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/customers/${customerId}`);
  },

  async createCustomer(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/customers`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async updateCustomer(
    businessId: string,
    customerId: number,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/customers/${customerId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async listProducts(
    businessId: string,
    search?: string,
    includeInactive: boolean = false
  ): Promise<Array<Record<string, any>>> {
    const params = new URLSearchParams();
    if (search?.trim()) params.set('search', search.trim());
    if (includeInactive) params.set('include_inactive', 'true');
    const qs = params.toString();
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/products${qs ? `?${qs}` : ''}`
    );
  },

  async getProductDetail(businessId: string, productId: number): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/products/${productId}`);
  },

  async createProduct(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/products`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async updateProduct(
    businessId: string,
    productId: number,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/products/${productId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async updateSupplier(
    businessId: string,
    supplierId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/suppliers/${supplierId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async getGLIncomeStatement(
    businessId: string,
    params: {
      start_date: string;
      end_date: string;
      comparative_start_date?: string;
      comparative_end_date?: string;
    }
  ): Promise<GLIncomeStatementResponse> {
    const search = new URLSearchParams({
      start_date: params.start_date,
      end_date: params.end_date,
    });
    if (params.comparative_start_date) {
      search.set('comparative_start_date', params.comparative_start_date);
    }
    if (params.comparative_end_date) {
      search.set('comparative_end_date', params.comparative_end_date);
    }
    return apiRequest<GLIncomeStatementResponse>(
      `/api/v1/finance/${businessId}/statements/income-statement?${search.toString()}`
    );
  },

  async getGLBalanceSheet(
    businessId: string,
    params?: { as_of_date?: string }
  ): Promise<GLBalanceSheetResponse> {
    const search = new URLSearchParams();
    if (params?.as_of_date) {
      search.set('as_of_date', params.as_of_date);
    }
    const qs = search.toString();
    return apiRequest<GLBalanceSheetResponse>(
      `/api/v1/finance/${businessId}/statements/balance-sheet${qs ? `?${qs}` : ''}`
    );
  },

  async getGLCashFlowStatement(
    businessId: string,
    params: { start_date: string; end_date: string }
  ): Promise<GLCashFlowResponse> {
    const search = new URLSearchParams({
      start_date: params.start_date,
      end_date: params.end_date,
    });
    return apiRequest<GLCashFlowResponse>(
      `/api/v1/finance/${businessId}/statements/cash-flow?${search.toString()}`
    );
  },

  async getGLTrialBalance(
    businessId: string,
    params?: { start_date?: string; as_of_date?: string }
  ): Promise<GLTrialBalanceResponse> {
    const search = new URLSearchParams();
    if (params?.start_date) {
      search.set('start_date', params.start_date);
    }
    if (params?.as_of_date) {
      search.set('as_of_date', params.as_of_date);
    }
    const qs = search.toString();
    return apiRequest<GLTrialBalanceResponse>(
      `/api/v1/finance/${businessId}/trial-balance${qs ? `?${qs}` : ''}`
    );
  },

  // Invoice Lifecycle (WP-15)
  async listInvoicesFiltered(
    businessId: string,
    params?: {
      search?: string;
      status?: string;
      customer_id?: number;
      sort_by?: string;
      sort_dir?: 'asc' | 'desc';
      offset?: number;
      limit?: number;
    }
  ): Promise<Array<Record<string, any>>> {
    const search = new URLSearchParams();
    if (params?.search) search.set('search', params.search);
    if (params?.status && params.status !== 'ALL') search.set('status', params.status);
    if (params?.customer_id !== undefined) search.set('customer_id', String(params.customer_id));
    if (params?.sort_by) search.set('sort_by', params.sort_by);
    if (params?.sort_dir) search.set('sort_dir', params.sort_dir);
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    const qs = search.toString();
    return apiRequest<Array<Record<string, any>>>(
      `/api/v1/finance/${businessId}/invoices${qs ? `?${qs}` : ''}`
    );
  },

  async getInvoice(businessId: string, invoiceId: string): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoices/${invoiceId}`);
  },

  async updateDraftInvoice(
    businessId: string,
    invoiceId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(`/api/v1/finance/${businessId}/invoices/${invoiceId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async cancelDraftInvoice(
    businessId: string,
    invoiceId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/invoices/${invoiceId}/cancel`,
      { method: 'POST', body: JSON.stringify({ reason }) }
    );
  },

  async reverseIssuedInvoice(
    businessId: string,
    invoiceId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/invoices/${invoiceId}/reverse`,
      { method: 'POST', body: JSON.stringify({ reason }) }
    );
  },

  async getCustomerStatement(businessId: string, customerId: number): Promise<Record<string, any>> {
    return apiRequest<Record<string, any>>(
      `/api/v1/finance/${businessId}/customers/${customerId}/statement`
    );
  },

  // --- WP-16: Credit Notes ---
  async listCreditNotes(
    businessId: string,
    params?: { search?: string; status?: string; customer_id?: number; skip?: number; limit?: number }
  ): Promise<{ total: number; credit_notes: Array<Record<string, any>> }> {
    const q = new URLSearchParams();
    if (params?.search) q.set('search', params.search);
    if (params?.status) q.set('status', params.status);
    if (params?.customer_id !== undefined) q.set('customer_id', String(params.customer_id));
    if (params?.skip !== undefined) q.set('skip', String(params.skip));
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    const qs = q.toString();
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes${qs ? `?${qs}` : ''}`);
  },

  async getCreditNoteDetail(businessId: string, creditNoteId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes/${creditNoteId}`);
  },

  async createCreditNote(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async updateCreditNote(
    businessId: string,
    creditNoteId: string,
    payload: Record<string, any>
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes/${creditNoteId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async issueCreditNote(businessId: string, creditNoteId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes/${creditNoteId}/issue`, {
      method: 'POST',
    });
  },

  async cancelCreditNote(
    businessId: string,
    creditNoteId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes/${creditNoteId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async applyCreditNote(
    businessId: string,
    creditNoteId: string,
    payload: {
      allocation_date: string;
      notes?: string;
      allocations: Array<{ invoice_id: string; amount: string | number }>;
    }
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes/${creditNoteId}/apply`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async reverseCreditNote(
    businessId: string,
    creditNoteId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/credit-notes/${creditNoteId}/reverse`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  // --- WP-16: Customer Advances ---
  async listCustomerAdvances(
    businessId: string,
    params?: { search?: string; status?: string; customer_id?: number; skip?: number; limit?: number }
  ): Promise<{ total: number; customer_advances: Array<Record<string, any>> }> {
    const q = new URLSearchParams();
    if (params?.search) q.set('search', params.search);
    if (params?.status) q.set('status', params.status);
    if (params?.customer_id !== undefined) q.set('customer_id', String(params.customer_id));
    if (params?.skip !== undefined) q.set('skip', String(params.skip));
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    const qs = q.toString();
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances${qs ? `?${qs}` : ''}`);
  },

  async getCustomerAdvanceDetail(businessId: string, advanceId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances/${advanceId}`);
  },

  async createCustomerAdvance(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async approveCustomerAdvance(businessId: string, advanceId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances/${advanceId}/approve`, {
      method: 'POST',
    });
  },

  async applyCustomerAdvance(
    businessId: string,
    advanceId: string,
    payload: {
      allocation_date: string;
      notes?: string;
      allocations: Array<{ invoice_id: string; amount: string | number }>;
    }
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances/${advanceId}/apply`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async refundCustomerAdvance(
    businessId: string,
    advanceId: string,
    payload: { refund_amount: string | number; refund_date: string; reason: string }
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances/${advanceId}/refund`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async cancelCustomerAdvance(
    businessId: string,
    advanceId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/customer-advances/${advanceId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  // --- WP-16: Vendor Prepayments & Supplier Statement ---
  async listVendorPrepayments(
    businessId: string,
    params?: { search?: string; status?: string; supplier_id?: string; skip?: number; limit?: number }
  ): Promise<{ total: number; vendor_prepayments: Array<Record<string, any>> }> {
    const q = new URLSearchParams();
    if (params?.search) q.set('search', params.search);
    if (params?.status) q.set('status', params.status);
    if (params?.supplier_id) q.set('supplier_id', params.supplier_id);
    if (params?.skip !== undefined) q.set('skip', String(params.skip));
    if (params?.limit !== undefined) q.set('limit', String(params.limit));
    const qs = q.toString();
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments${qs ? `?${qs}` : ''}`);
  },

  async getVendorPrepaymentDetail(businessId: string, prepaymentId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments/${prepaymentId}`);
  },

  async createVendorPrepayment(businessId: string, payload: Record<string, any>): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async approveVendorPrepayment(businessId: string, prepaymentId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments/${prepaymentId}/approve`, {
      method: 'POST',
    });
  },

  async applyVendorPrepayment(
    businessId: string,
    prepaymentId: string,
    payload: {
      allocation_date: string;
      notes?: string;
      allocations: Array<{ bill_id: string; amount: string | number }>;
    }
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments/${prepaymentId}/apply`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async refundVendorPrepayment(
    businessId: string,
    prepaymentId: string,
    payload: { refund_amount: string | number; refund_date: string; reason: string }
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments/${prepaymentId}/refund`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async cancelVendorPrepayment(
    businessId: string,
    prepaymentId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/vendor-prepayments/${prepaymentId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async getSupplierStatement(businessId: string, supplierId: string): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/suppliers/${supplierId}/statement`);
  },

  // --- WP-16: Bank Reconciliation Enhancements ---
  async matchBankTransactionMulti(
    businessId: string,
    txnId: string,
    journalLineIds: string[]
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/bank-transactions/${txnId}/match-multi`, {
      method: 'POST',
      body: JSON.stringify({ journal_line_ids: journalLineIds }),
    });
  },

  async excludeBankTransaction(
    businessId: string,
    txnId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest(`/api/v1/finance/${businessId}/bank-transactions/${txnId}/exclude`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async listBankReconciliationSessions(
    businessId: string,
    bankAccountId: string
  ): Promise<Array<Record<string, any>>> {
    return apiRequest(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/reconciliation-sessions`
    );
  },

  async createBankReconciliationSession(
    businessId: string,
    bankAccountId: string,
    payload: {
      statement_start_date: string;
      statement_end_date: string;
      opening_balance: number | string;
      closing_balance: number | string;
      notes?: string;
    }
  ): Promise<Record<string, any>> {
    return apiRequest(
      `/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/reconciliation-sessions`,
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  async submitBankReconciliationSession(
    businessId: string,
    sessionId: string
  ): Promise<Record<string, any>> {
    return apiRequest(
      `/api/v1/finance/${businessId}/bank-reconciliation-sessions/${sessionId}/submit`,
      { method: 'POST' }
    );
  },

  async approveBankReconciliationSession(
    businessId: string,
    sessionId: string
  ): Promise<Record<string, any>> {
    return apiRequest(
      `/api/v1/finance/${businessId}/bank-reconciliation-sessions/${sessionId}/approve`,
      { method: 'POST' }
    );
  },

  async rejectBankReconciliationSession(
    businessId: string,
    sessionId: string,
    reason: string
  ): Promise<Record<string, any>> {
    return apiRequest(
      `/api/v1/finance/${businessId}/bank-reconciliation-sessions/${sessionId}/reject`,
      { method: 'POST', body: JSON.stringify({ reason }) }
    );
  },

  async listBankAuditEvents(
    businessId: string,
    bankAccountId: string
  ): Promise<Array<Record<string, any>>> {
    return apiRequest(`/api/v1/finance/${businessId}/bank-accounts/${bankAccountId}/audit`);
  },

  // --- WP-18: Management Intelligence & Business Performance ---
  async listBudgets(businessId: string): Promise<{ budgets: Array<Record<string, any>> }> {
    return apiRequest(`/api/v1/finance/intelligence/${businessId}/budgets`);
  },

  async getManagementSummary(
    businessId: string,
    params?: { start_date?: string; end_date?: string }
  ): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (params?.start_date) q.set('start_date', params.start_date);
    if (params?.end_date) q.set('end_date', params.end_date);
    const qs = q.toString();
    return apiRequest(
      `/api/v1/finance/intelligence/${businessId}/management-summary${qs ? `?${qs}` : ''}`
    );
  },

  async getReportingDataQuality(
    businessId: string,
    asOfDate?: string
  ): Promise<Record<string, any>> {
    const qs = asOfDate ? `?as_of_date=${asOfDate}` : '';
    return apiRequest(`/api/v1/finance/intelligence/${businessId}/data-quality${qs}`);
  },

  async getKpiCatalogue(
    businessId: string,
    params?: { start_date?: string; end_date?: string }
  ): Promise<Record<string, any>> {
    const q = new URLSearchParams();
    if (params?.start_date) q.set('start_date', params.start_date);
    if (params?.end_date) q.set('end_date', params.end_date);
    const qs = q.toString();
    return apiRequest(
      `/api/v1/finance/intelligence/${businessId}/kpi-catalogue${qs ? `?${qs}` : ''}`
    );
  },
};
