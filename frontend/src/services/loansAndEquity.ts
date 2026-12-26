import { apiRequest } from './api';

export interface LoanScheduleLine {
  id: string;
  installment_number: number;
  due_date: string;
  opening_balance: string;
  principal_due: string;
  interest_due: string;
  total_due: string;
  closing_balance: string;
  paid_principal: string;
  paid_interest: string;
  status: string;
  journal_entry_id: string | null;
}

export interface LoanTransaction {
  id: string;
  loan_id: string;
  schedule_line_id: string | null;
  tx_type: 'DISBURSEMENT' | 'REPAYMENT' | 'PREPAYMENT' | 'INTEREST_ACCRUAL';
  tx_date: string;
  principal_amount: string;
  interest_amount: string;
  total_amount: string;
  currency: string;
  reference: string | null;
  status: string;
  journal_entry_id: string | null;
  created_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  rejected_by: string | null;
  rejection_reason: string | null;
  is_self_approved: boolean;
  notes: string | null;
  created_at: string;
}

export interface LoanFacility {
  id: string;
  organization_id: string;
  business_id: string;
  facility_code: string;
  lender_name: string;
  loan_type: string;
  currency: string;
  principal_amount: string;
  outstanding_principal: string;
  annual_interest_rate: string;
  term_months: number;
  start_date: string;
  maturity_date: string;
  repayment_frequency: string;
  amortization_method: string;
  status: string;
  created_by: string | null;
  approved_by: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface LoanFacilityDetail extends LoanFacility {
  schedule_lines: LoanScheduleLine[];
  transactions: LoanTransaction[];
}

export interface EquityStakeholder {
  id: string;
  stakeholder_code: string;
  name: string;
  stakeholder_type: string;
  email: string | null;
  share_class: string;
  shares_held: string;
  capital_contributed: string;
  currency: string;
  is_active: boolean;
  ownership_percent: string;
  notes: string | null;
  created_at: string;
}

export interface EquityTransaction {
  id: string;
  stakeholder_id: string;
  counterparty_stakeholder_id: string | null;
  tx_type: string;
  tx_date: string;
  share_count: string;
  amount: string;
  price_per_share: string | null;
  currency: string;
  reference: string | null;
  status: string;
  journal_entry_id: string | null;
  created_by: string | null;
  approved_by: string | null;
  rejection_reason: string | null;
  notes: string | null;
  created_at: string;
}

export interface JournalPreview {
  source_type: string;
  source_id: string;
  currency: string;
  posting_ready: boolean;
  missing_accounts: string[];
  total_debit: string;
  total_credit: string;
  is_balanced: boolean;
  lines: Array<{
    account_id: string | null;
    account_code: string | null;
    account_name: string | null;
    role: string;
    debit_amount: string;
    credit_amount: string;
    description: string;
  }>;
}

export interface MaturityBuckets {
  due_0_3m: string;
  due_3_6m: string;
  due_6_12m: string;
  due_beyond_12m: string;
}

export interface CoaAccountOption {
  id: string;
  account_code: string;
  account_name: string;
  account_type: string;
  is_active: boolean;
}

export interface CapitalStructureSummary {
  business_id: string;
  as_of_date: string;
  debt_by_currency: Array<{
    currency: string;
    facility_count: number;
    total_principal: string;
    total_outstanding_principal: string;
    weighted_avg_interest_rate: string;
    due_next_12m_principal: string;
    due_next_12m_interest: string;
    due_next_12m_total: string;
    maturity_buckets?: MaturityBuckets;
  }>;
  equity_by_currency: Array<{
    currency: string;
    stakeholder_count: number;
    total_shares: string;
    total_capital_contributed: string;
    total_dividends_paid: string;
    total_withdrawals: string;
  }>;
  pending_loan_facilities: number;
  pending_loan_transactions: number;
  pending_equity_transactions: number;
  note: string;
}

async function downloadAuthenticatedCsv(endpoint: string, fallbackName: string): Promise<void> {
  const baseUrl = import.meta.env.VITE_API_URL || '';
  const url = `${baseUrl}${endpoint}`;
  const headers: Record<string, string> = { Accept: 'text/csv' };
  const authToken = typeof window !== 'undefined' ? localStorage.getItem('nexus_access_token') : null;
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  const activeBizId = typeof window !== 'undefined' ? localStorage.getItem('nexus_business_id') : null;
  if (activeBizId) headers['X-Business-ID'] = activeBizId;
  const resp = await fetch(url, { headers });
  if (!resp.ok) {
    const detail = await resp.text().catch(() => '');
    throw new Error(detail || `CSV export failed (${resp.status}).`);
  }
  const blob = await resp.blob();
  const objUrl = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objUrl;
  a.download = fallbackName;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(objUrl);
}

export const LoansAndEquityService = {
  listActiveAccounts(businessId: string): Promise<CoaAccountOption[]> {
    return apiRequest(`/api/v1/finance/${businessId}/coa?is_active=true`);
  },
  exportLoansCsv(businessId: string): Promise<void> {
    return downloadAuthenticatedCsv(`/api/v1/finance/${businessId}/loans/export`, 'nexus_loans_register.csv');
  },
  exportLoanScheduleCsv(businessId: string, loanId: string, facilityCode: string): Promise<void> {
    const safe = facilityCode.replace(/[^A-Za-z0-9_-]/g, '_').slice(0, 48) || 'loan';
    return downloadAuthenticatedCsv(
      `/api/v1/finance/${businessId}/loans/${loanId}/schedule/export`,
      `nexus_loan_schedule_${safe}.csv`
    );
  },
  exportCapTableCsv(businessId: string): Promise<void> {
    return downloadAuthenticatedCsv(
      `/api/v1/finance/${businessId}/equity/cap-table/export`,
      'nexus_equity_cap_table.csv'
    );
  },
  rejectLoan(businessId: string, loanId: string, reason: string): Promise<LoanFacility> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/${loanId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },
  cancelLoan(businessId: string, loanId: string, reason: string): Promise<LoanFacility> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/${loanId}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },
  getSummary(businessId: string): Promise<CapitalStructureSummary> {
    return apiRequest(`/api/v1/finance/${businessId}/capital-structure/summary`);
  },
  listLoans(businessId: string): Promise<LoanFacility[]> {
    return apiRequest(`/api/v1/finance/${businessId}/loans`);
  },
  getLoanDetail(businessId: string, loanId: string): Promise<LoanFacilityDetail> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/${loanId}`);
  },
  createLoan(businessId: string, payload: Record<string, unknown>): Promise<LoanFacilityDetail> {
    return apiRequest(`/api/v1/finance/${businessId}/loans`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  submitLoan(businessId: string, loanId: string): Promise<LoanFacility> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/${loanId}/submit`, {
      method: 'POST',
    });
  },
  approveLoan(businessId: string, loanId: string): Promise<LoanFacility> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/${loanId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ post_to_gl: false }),
    });
  },
  createLoanTx(
    businessId: string,
    loanId: string,
    payload: Record<string, unknown>
  ): Promise<LoanTransaction> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/${loanId}/transactions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  approveLoanTx(businessId: string, txId: string): Promise<LoanTransaction> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/transactions/${txId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ post_to_gl: false }),
    });
  },
  rejectLoanTx(businessId: string, txId: string, reason: string): Promise<LoanTransaction> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/transactions/${txId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },
  previewLoanTxJournal(businessId: string, txId: string): Promise<JournalPreview> {
    return apiRequest(`/api/v1/finance/${businessId}/loans/transactions/${txId}/journal-preview`);
  },
  listStakeholders(businessId: string): Promise<EquityStakeholder[]> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/stakeholders`);
  },
  createStakeholder(
    businessId: string,
    payload: Record<string, unknown>
  ): Promise<EquityStakeholder> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/stakeholders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  listEquityTxs(businessId: string): Promise<EquityTransaction[]> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/transactions`);
  },
  createEquityTx(
    businessId: string,
    payload: Record<string, unknown>
  ): Promise<EquityTransaction> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/transactions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  approveEquityTx(businessId: string, txId: string): Promise<EquityTransaction> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/transactions/${txId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ post_to_gl: false }),
    });
  },
  rejectEquityTx(businessId: string, txId: string, reason: string): Promise<EquityTransaction> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/transactions/${txId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },
  previewEquityTxJournal(businessId: string, txId: string): Promise<JournalPreview> {
    return apiRequest(`/api/v1/finance/${businessId}/equity/transactions/${txId}/journal-preview`);
  },
};

export function formatMoneyWithCurrency(value: string | number, currency: string): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return `0.00 ${currency}`;
  return `${num.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} ${currency}`;
}

export function formatRatePercent(rateDecimal: string | number): string {
  const num = Number(rateDecimal);
  if (!Number.isFinite(num)) return '0.00%';
  return `${(num * 100).toFixed(2)}%`;
}

export function validateLoanFormInput(input: {
  facilityCode: string;
  lenderName: string;
  principal: string;
  annualRatePercent: string;
  termMonths: string;
}): string | null {
  if (!input.facilityCode.trim()) return 'Facility code is required.';
  if (!input.lenderName.trim()) return 'Lender name is required.';
  const principal = Number(input.principal);
  if (!Number.isFinite(principal) || principal <= 0) {
    return 'Principal amount must be a positive number.';
  }
  const ratePct = Number(input.annualRatePercent);
  if (!Number.isFinite(ratePct) || ratePct < 0 || ratePct > 100) {
    return 'Annual interest rate must be between 0% and 100%.';
  }
  const term = Number(input.termMonths);
  if (!Number.isInteger(term) || term <= 0 || term > 600) {
    return 'Term months must be a whole number between 1 and 600.';
  }
  return null;
}

export function validateEquityTxInput(input: {
  stakeholderId: string;
  txType: string;
  counterpartyId: string;
  shareCount: string;
  amount: string;
}): string | null {
  if (!input.stakeholderId) return 'Select a stakeholder.';
  const shares = Number(input.shareCount || '0');
  const amount = Number(input.amount || '0');
  if (!Number.isFinite(shares) || shares < 0) return 'Share count must be non-negative.';
  if (!Number.isFinite(amount) || amount < 0) return 'Amount must be non-negative.';
  if (input.txType === 'SHARE_TRANSFER') {
    if (!input.counterpartyId) return 'Select a receiving stakeholder for a share transfer.';
    if (input.counterpartyId === input.stakeholderId) {
      return 'Source and receiving stakeholder must be different.';
    }
    if (shares <= 0) return 'Transfer share count must be positive.';
  } else if (input.txType === 'SHARE_ISSUANCE') {
    if (shares <= 0) return 'Share issuance requires a positive share count.';
  } else if (amount <= 0) {
    return 'Transaction amount must be positive.';
  }
  return null;
}
