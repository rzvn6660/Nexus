import { apiRequest } from './api';
import { downloadProtectedFile } from './crm';

export interface BiMetricDefinition {
  id: string;
  name: string;
  description: string;
  domain: string;
  source_tables: string[];
  source_fields: string[];
  formula: string;
  aggregation: string;
  unit: string;
  currency_policy: string;
  time_dimension: string;
  scope: string;
  data_freshness: string;
  null_behavior: string;
  required_permission: string;
  value_nature: string;
  anti_double_count_rule: string;
  drilldown_supported: boolean;
  restricted_for_current_role?: boolean;
}

export interface BiKpiCard {
  metric_id: string;
  label: string;
  value: string | null;
  previous_value: string | null;
  change_amount: string | null;
  change_pct: string | null;
  unit: string;
  nature: string;
  status: string;
  drilldown: boolean;
}

export interface BiExecutiveResponse {
  business_id: string;
  period: {
    start: string;
    end: string;
    comparison_start: string;
    comparison_end: string;
  };
  filters: {
    currency: string | null;
    department_id: string | null;
    project_id: string | null;
    customer_id: string | null;
    supplier_id: string | null;
    warehouse_id: string | null;
  };
  freshness: {
    computed_at: string;
    source_mode: string;
  };
  gl_status: {
    posted_entries_in_period: number;
    recognized_revenue: string | null;
    status: string;
  };
  kpis: BiKpiCard[];
  domains: {
    finance: {
      ar_invoiced: Record<string, string>;
      ar_outstanding: Record<string, string>;
      ar_aging: Record<string, Record<string, string>>;
      ap_billed: Record<string, string>;
      ap_outstanding: Record<string, string>;
      ap_aging: Record<string, Record<string, string>>;
      invoice_count: number;
      bill_count: number;
    };
    capital: {
      debt_by_currency?: Array<{ currency: string; total_outstanding_principal: string }>;
      equity_by_currency?: Array<{ currency: string; total_shares?: string; total_capital_contributed?: string }>;
      pending_loan_facilities?: number;
      pending_loan_transactions?: number;
      pending_equity_transactions?: number;
      [key: string]: unknown;
    };
    crm: {
      pipeline_by_currency?: Array<{
        currency: string;
        unweighted_pipeline_value: string;
        weighted_forecast_value: string;
      }>;
      contracts_by_currency?: Array<{
        currency: string;
        active_contract_value: string;
        approved_contract_value: string;
        active_count?: number;
        approved_count?: number;
      }>;
      [key: string]: unknown;
    };
    procurement: {
      pr_count_by_status?: Record<string, number>;
      spend_by_currency: Array<Record<string, string>>;
      overdue_po_count?: number;
      [key: string]: unknown;
    };
    inventory: {
      total_available_qty: string;
      valuation_by_currency: Array<Record<string, string>>;
      by_warehouse: Array<Record<string, string>>;
      uncosted_layer_count?: number;
      [key: string]: unknown;
    };
    hr: {
      headcount_by_status: Record<string, number>;
      headcount_by_department?: Record<string, number>;
      payroll_by_period: Array<Record<string, string>>;
      payroll_by_department: Array<Record<string, string>>;
      payroll_restricted: boolean;
      [key: string]: unknown;
    };
    projects: {
      project_count: number;
      avg_progress_pct: string;
      budget_by_currency: Array<Record<string, string>>;
      projects: Array<Record<string, unknown>>;
      [key: string]: unknown;
    };
    approvals?: {
      pending_count: number;
      overdue_count: number;
      approved_count: number;
      rejected_count: number;
      returned_count: number;
      cancelled_count: number;
      avg_turnaround_hours: string | null;
      rejection_rate_pct: string | null;
      volume_by_module: Record<string, number>;
      bottlenecks: Array<{ stage_key: string; pending_count: number; avg_pending_age_hours: string }>;
    };
  };
  metric_catalog_count: number;
  note: string;
}

export interface BiCrossModuleResponse {
  business_id: string;
  items: Array<{
    project_id: string;
    project_code: string;
    project_name: string;
    customer_name: string | null;
    contract_number: string | null;
    linked_pr_count: number;
    linked_po_count: number;
    active_employee_allocations: number;
    inventory_consumption_cost: string;
    project_timesheet_labor_cost: string;
    currency: string;
  }>;
  total: number;
  page: number;
  page_size: number;
  payroll_labor_reconciliation: Array<{
    currency: string;
    hr_payroll_gross: string;
    project_timesheet_labor: string;
    unallocated_or_variance: string;
    double_count_prevented: boolean;
  }> | null;
  payroll_restricted: boolean;
  note: string;
}

export interface BiDrilldownResponse {
  metric_id: string;
  items: Array<Record<string, unknown>>;
  total: number;
  page: number;
  page_size: number;
}

export interface BiDataQualityCheck {
  id: string;
  severity: 'ERROR' | 'WARNING' | 'INFO' | 'NOT_APPLICABLE' | string;
  domain: string;
  count: number;
  sample_refs?: string[];
  message: string;
  remediation: string;
}

export interface BiDataQualityResponse {
  business_id: string;
  as_of_date: string;
  counts: Record<string, number>;
  checks: BiDataQualityCheck[];
}

export interface BiSavedReport {
  id: string;
  name: string;
  report_key: string;
  description: string | null;
  filters_json: Record<string, string | null>;
  columns_json: string[];
  is_shared: boolean;
  created_by: string;
}

export interface BiFilterParams {
  period_start?: string;
  period_end?: string;
  currency?: string;
  project_id?: string;
  warehouse_id?: string;
}

function buildQs(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') {
      qs.set(k, String(v).trim());
    }
  });
  const s = qs.toString();
  return s ? `?${s}` : '';
}

export const ExecutiveBiApi = {
  getMetricCatalog: (bizId: string, domain?: string): Promise<BiMetricDefinition[]> =>
    apiRequest(`/api/v1/bi/${bizId}/metrics${buildQs({ domain })}`),

  getExecutive: (bizId: string, filters: BiFilterParams = {}): Promise<BiExecutiveResponse> =>
    apiRequest(`/api/v1/bi/${bizId}/executive${buildQs({ ...filters })}`),

  getCrossModule: (
    bizId: string,
    params: { project_id?: string; page?: number; page_size?: number } = {}
  ): Promise<BiCrossModuleResponse> =>
    apiRequest(`/api/v1/bi/${bizId}/cross-module${buildQs({ ...params })}`),

  getDrilldown: (
    bizId: string,
    metricId: string,
    params: { currency?: string; status?: string; page?: number; page_size?: number } = {}
  ): Promise<BiDrilldownResponse> =>
    apiRequest(`/api/v1/bi/${bizId}/drilldown/${encodeURIComponent(metricId)}${buildQs({ ...params })}`),

  getDataQuality: (bizId: string, asOfDate?: string): Promise<BiDataQualityResponse> =>
    apiRequest(`/api/v1/bi/${bizId}/data-quality${buildQs({ as_of_date: asOfDate })}`),

  listSavedReports: (bizId: string): Promise<BiSavedReport[]> =>
    apiRequest(`/api/v1/bi/${bizId}/reports/saved`),

  createSavedReport: (
    bizId: string,
    payload: {
      name: string;
      report_key: string;
      description?: string;
      filters_json: Record<string, string | null>;
      columns_json?: string[];
      is_shared: boolean;
    }
  ): Promise<{ id: string; name: string; report_key: string; is_shared: boolean }> =>
    apiRequest(`/api/v1/bi/${bizId}/reports/saved`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteSavedReport: (bizId: string, reportId: string): Promise<{ deleted: string }> =>
    apiRequest(`/api/v1/bi/${bizId}/reports/saved/${encodeURIComponent(reportId)}`, {
      method: 'DELETE',
    }),

  exportCsv: (
    bizId: string,
    reportKey: string,
    filters: { period_start?: string; period_end?: string; currency?: string } = {}
  ): Promise<void> =>
    downloadProtectedFile(
      `/api/v1/bi/${bizId}/reports/${encodeURIComponent(reportKey)}/export${buildQs({ ...filters })}`,
      `nexus_bi_${reportKey}.csv`
    ),
};

export function hasPayrollAccess(role?: string | null): boolean {
  const norm = (role || '').trim().toLowerCase();
  return norm === 'owner' || norm === 'admin';
}

export function formatBiValue(value: string | number | null | undefined, unit?: string): string {
  if (value === null || value === undefined || value === '') return 'Unavailable';
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value);
  if (unit === 'COUNT' || unit === 'EMPLOYEES') {
    return num.toLocaleString(undefined, { maximumFractionDigits: 0 });
  }
  if (unit === 'PERCENT') {
    return `${num.toFixed(2)}%`;
  }
  if (unit === 'UNITS') {
    return num.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 4 });
  }
  const formatted = num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return unit && unit !== 'CURRENCY' ? `${formatted} ${unit}` : formatted;
}

export function formatBiDelta(changeAmount: string | null, changePct: string | null): string {
  if (changeAmount === null || changeAmount === undefined) return 'No prior period';
  const diff = Number(changeAmount);
  if (!Number.isFinite(diff)) return 'No prior period';
  const sign = diff > 0 ? '+' : '';
  const diffStr = `${sign}${diff.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  if (changePct === null || changePct === undefined) return `${diffStr} (n/a %)`;
  const pct = Number(changePct);
  if (!Number.isFinite(pct)) return `${diffStr} (n/a %)`;
  return `${diffStr} (${pct > 0 ? '+' : ''}${pct.toFixed(2)}%)`;
}
