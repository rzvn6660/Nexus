export type FinanceTabCategoryId =
  | 'setup_foundation'
  | 'daily_operations'
  | 'close_reporting'
  | 'planning_intelligence';

export interface FinanceTabCategory {
  id: FinanceTabCategoryId;
  label: string;
  description: string;
  tabIds: readonly string[];
}

export const FINANCE_TAB_CATEGORIES: readonly FinanceTabCategory[] = [
  {
    id: 'setup_foundation',
    label: 'Setup & Foundation',
    description: 'Opening balances, bank reconciliation, tax/FX, master data, assets & inventory.',
    tabIds: [
      'opening_balances',
      'bank_reconciliation',
      'tax_fx',
      'master_data',
      'fixed_assets',
      'inventory',
    ],
  },
  {
    id: 'daily_operations',
    label: 'Daily Operations',
    description: 'Commercial purchasing, invoices, credit notes, advances, AR/AP & journals.',
    tabIds: [
      'commercial',
      'invoices',
      'credit_notes',
      'customer_advances',
      'vendor_prepayments',
      'receivables',
      'payables',
      'journals',
      'accruals',
      'loans_equity',
    ],
  },
  {
    id: 'close_reporting',
    label: 'Close & Reporting',
    description: 'CFO overview, BI, financial statements, period close, controls & executive brief.',
    tabIds: [
      'overview',
      'management_intelligence',
      'financial_statements',
      'periods',
      'quality_gates',
      'lineage_inspector',
      'reports',
    ],
  },
  {
    id: 'planning_intelligence',
    label: 'Planning & Intelligence',
    description: 'Health radar, FP&A budgets, forecasting, scenarios, anomalies & valuation.',
    tabIds: [
      'health_radar',
      'forecast_actual',
      'fpa_budgets',
      'three_statement',
      'cash_forecast',
      'working_capital',
      'scenarios',
      'unit_economics',
      'anomalies',
      'valuation',
      'decisions',
    ],
  },
] as const;

export const ALL_FINANCE_TAB_IDS: readonly string[] = FINANCE_TAB_CATEGORIES.flatMap(
  (category) => [...category.tabIds]
);

export function findCategoryForTab(tabId: string): FinanceTabCategoryId {
  const match = FINANCE_TAB_CATEGORIES.find((cat) => cat.tabIds.includes(tabId));
  return match ? match.id : 'close_reporting';
}

export interface BankReconAmountValidation {
  valid: boolean;
  value?: number;
  error?: string;
}

/**
 * Explicitly validates bank reconciliation opening/closing balances.
 * Keeps missing, whitespace, and non-numeric values distinct from genuine zero.
 */
export function validateBankReconAmount(
  raw: string,
  fieldLabel: string
): BankReconAmountValidation {
  const trimmed = raw.trim();
  if (!trimmed) {
    return {
      valid: false,
      error: `${fieldLabel} is required. Enter 0 explicitly if the verified balance is zero.`,
    };
  }
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed)) {
    return {
      valid: false,
      error: `${fieldLabel} must be a valid finite number (e.g., 0, 1250.50, or -50.00).`,
    };
  }
  return { valid: true, value: parsed };
}

export function setRowTaxPolicyRef(
  current: Record<string, string>,
  poId: string,
  value: string
): Record<string, string> {
  return { ...current, [poId]: value };
}

export function clearRowTaxPolicyRef(
  current: Record<string, string>,
  poId: string
): Record<string, string> {
  const next = { ...current };
  delete next[poId];
  return next;
}

export function buildConvertPoToBillPayload(
  po: { id: string; po_number: string; order_date: string },
  refsByPoId: Record<string, string>
): Record<string, string> {
  const payload: Record<string, string> = {
    bill_number: `BILL-${po.po_number}`,
    bill_date: po.order_date,
    due_date: po.order_date,
  };
  const taxRef = (refsByPoId[po.id] || '').trim();
  if (taxRef) {
    payload.tax_policy_reference = taxRef;
  }
  return payload;
}
