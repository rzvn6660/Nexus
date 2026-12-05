/**
 * API client service for NEXUS Phase 5 — Unified Business Intelligence & Predictive Decision Support
 */

import { apiRequest } from './api';
import {
  CustomerPerformanceResponse,
  PredictiveTrendsResponse,
  RetentionFinancialBridgeResponse,
  UnifiedExecutiveOverviewResponse,
} from '../types/unifiedBI';

export const UnifiedBIService = {
  /**
   * Fetch the comprehensive executive workspace overview answering all eight core questions.
   */
  async getExecutiveOverview(
    businessId: string,
    asOfDate?: string,
    persist: boolean = true
  ): Promise<UnifiedExecutiveOverviewResponse> {
    const params = new URLSearchParams();
    if (asOfDate) params.append('as_of_date', asOfDate);
    params.append('persist', String(persist));
    return apiRequest<UnifiedExecutiveOverviewResponse>(
      `/api/v1/bi/${businessId}/overview?${params.toString()}`
    );
  },

  /**
   * Fetch predictive sales/revenue trends with 95% confidence intervals, seasonality, and driver analysis.
   */
  async getPredictiveTrends(
    businessId: string,
    horizonMonths: number = 6
  ): Promise<PredictiveTrendsResponse> {
    return apiRequest<PredictiveTrendsResponse>(
      `/api/v1/bi/${businessId}/predictive-trends?horizon_months=${horizonMonths}`
    );
  },

  /**
   * Fetch customer segment performance, repeat purchase contribution, and cost-aware lifetime value.
   */
  async getCustomerPerformance(
    businessId: string
  ): Promise<CustomerPerformanceResponse> {
    return apiRequest<CustomerPerformanceResponse>(
      `/api/v1/bi/${businessId}/customer-performance`
    );
  },

  /**
   * Fetch the causal-aware bridge connecting customer retention with financial ledger results.
   */
  async getRetentionFinancialBridge(
    businessId: string
  ): Promise<RetentionFinancialBridgeResponse> {
    return apiRequest<RetentionFinancialBridgeResponse>(
      `/api/v1/bi/${businessId}/retention-bridge`
    );
  },
};
