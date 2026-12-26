import { apiRequest } from './api';

export interface CrmContact {
  id: string;
  customer_id: string;
  full_name: string;
  job_title: string | null;
  contact_role: string;
  email: string | null;
  phone: string | null;
  is_primary: boolean;
  is_active: boolean;
}

export interface CrmCustomer {
  id: string;
  customer_code: string;
  legal_name: string;
  trading_name: string | null;
  classification: string;
  lifecycle_status: string;
  tax_identifier: string | null;
  currency: string;
  email: string | null;
  phone: string | null;
  city: string | null;
  country: string | null;
  billing_address: string | null;
  service_address: string | null;
  finance_customer_id: number | null;
  is_archived: boolean;
  tags: string[];
  notes: string | null;
  contacts: CrmContact[];
}

export interface CrmLead {
  id: string;
  lead_code: string;
  company_name: string;
  contact_name: string;
  email: string | null;
  phone: string | null;
  source: string;
  status: string;
  disqualification_reason: string | null;
  estimated_value: string | null;
  currency: string;
  converted_customer_id: string | null;
  converted_opportunity_id: string | null;
}

export interface CrmOpportunity {
  id: string;
  opportunity_code: string;
  title: string;
  customer_id: string;
  stage: string;
  expected_value: string;
  currency: string;
  probability_pct: string;
  weighted_value: string;
  expected_close_date: string;
  loss_reason: string | null;
  next_action: string | null;
}

export interface CrmActivity {
  id: string;
  entity_type: string;
  entity_id: string;
  activity_type: string;
  summary: string;
  details: string | null;
  actor_id: string;
  actor_role: string;
  created_at: string;
}

export interface CrmContractType {
  id: string;
  code: string;
  name: string;
  default_notice_days: number;
  requires_approval: boolean;
}

export interface CrmContractVersion {
  id: string;
  version_number: number;
  status: string;
  title: string;
  contract_value: string;
  currency: string;
  start_date: string;
  end_date: string;
  change_summary: string | null;
  approved_by: string | null;
  created_at: string;
}

export interface CrmContractDocument {
  id: string;
  version_number: number | null;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  sha256_hash: string;
  uploaded_by: string;
  created_at: string;
}

export interface CrmContractMilestone {
  id: string;
  contract_id: string;
  milestone_code: string;
  title: string;
  due_date: string;
  amount: string;
  currency: string;
  status: string;
  linked_invoice_id: string | null;
  linked_invoice_number: string | null;
  linked_invoice_status: string | null;
}

export interface CrmContract {
  id: string;
  contract_number: string;
  title: string;
  contract_type_id: string | null;
  customer_id: string;
  opportunity_id: string | null;
  counterparty_name: string;
  status: string;
  contract_value: string;
  currency: string;
  start_date: string;
  end_date: string;
  notice_period_days: number;
  auto_renew: boolean;
  renewal_status: string;
  payment_terms: string;
  terms_summary: string | null;
  obligations_summary: string | null;
  current_version_number: number;
  approved_version_number: number | null;
  rejection_reason: string | null;
  cancellation_reason: string | null;
  termination_reason: string | null;
  renewed_from_contract_id: string | null;
  renewed_to_contract_id: string | null;
}

export interface CrmContractDetail extends CrmContract {
  versions: CrmContractVersion[];
  documents: CrmContractDocument[];
  milestones: CrmContractMilestone[];
}

export interface CrmBiSummary {
  business_id: string;
  as_of_date: string;
  customers_by_lifecycle: Record<string, number>;
  leads_by_source: Record<string, number>;
  leads_by_status: Record<string, number>;
  lead_conversion_rate_pct: string;
  pipeline_by_stage: Record<string, number>;
  pipeline_by_currency: Array<{
    currency: string;
    open_count: number;
    unweighted_pipeline_value: string;
    weighted_forecast_value: string;
    won_count: number;
    won_value: string;
    lost_count: number;
    lost_value: string;
  }>;
  contracts_by_status: Record<string, number>;
  contracts_by_currency: Array<{
    currency: string;
    active_count: number;
    active_contract_value: string;
    approved_count: number;
    approved_contract_value: string;
    expired_count: number;
    expiring_90d_count: number;
    milestone_total: string;
    linked_invoice_total: string;
  }>;
  renewals_due_90d: number;
  upcoming_notice_deadlines: number;
  pending_contract_approvals: number;
  linked_milestones_count: number;
  total_milestones_count: number;
  revenue_distinction_note: string;
}

function buildAuthHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const headers: Record<string, string> = { ...extra };
  const token = typeof window !== 'undefined' ? localStorage.getItem('nexus_access_token') : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  const biz = typeof window !== 'undefined' ? localStorage.getItem('nexus_business_id') : null;
  if (biz) headers['X-Business-ID'] = biz;
  return headers;
}

export async function downloadProtectedFile(endpoint: string, fallbackName: string): Promise<void> {
  const baseUrl = import.meta.env.VITE_API_URL || '';
  const resp = await fetch(`${baseUrl}${endpoint}`, { headers: buildAuthHeaders() });
  if (!resp.ok) {
    throw new Error(`Download failed (${resp.status}).`);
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

export const CrmApi = {
  getBiSummary: (bizId: string): Promise<CrmBiSummary> =>
    apiRequest(`/api/v1/crm/${bizId}/bi/summary`),
  listFinanceCustomers: (bizId: string): Promise<Array<{ id: number; customer_code: string; name: string }>> =>
    apiRequest(`/api/v1/crm/${bizId}/finance-customers`),
  listFinanceInvoices: (bizId: string): Promise<Array<{ id: string; invoice_number: string; customer_id: number; status: string; currency: string; total_amount: string }>> =>
    apiRequest(`/api/v1/crm/${bizId}/finance-invoices`),
  listCustomers: (
    bizId: string,
    params: { search?: string; lifecycle_status?: string; include_archived?: boolean; page?: number; page_size?: number } = {}
  ): Promise<{ items: CrmCustomer[]; total: number; page: number; page_size: number }> => {
    const qs = new URLSearchParams();
    if (params.search) qs.set('search', params.search);
    if (params.lifecycle_status) qs.set('lifecycle_status', params.lifecycle_status);
    if (params.include_archived) qs.set('include_archived', 'true');
    if (params.page) qs.set('page', String(params.page));
    if (params.page_size) qs.set('page_size', String(params.page_size));
    const s = qs.toString();
    return apiRequest(`/api/v1/crm/${bizId}/customers${s ? `?${s}` : ''}`);
  },
  createCustomer: (bizId: string, payload: Record<string, unknown>): Promise<CrmCustomer> =>
    apiRequest(`/api/v1/crm/${bizId}/customers`, { method: 'POST', body: JSON.stringify(payload) }),
  updateCustomer: (bizId: string, id: string, payload: Record<string, unknown>): Promise<CrmCustomer> =>
    apiRequest(`/api/v1/crm/${bizId}/customers/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  archiveCustomer: (bizId: string, id: string): Promise<CrmCustomer> =>
    apiRequest(`/api/v1/crm/${bizId}/customers/${id}/archive`, { method: 'POST' }),
  linkFinanceCustomer: (bizId: string, id: string, financeCustomerId: number): Promise<CrmCustomer> =>
    apiRequest(`/api/v1/crm/${bizId}/customers/${id}/link-finance`, {
      method: 'POST',
      body: JSON.stringify({ finance_customer_id: financeCustomerId }),
    }),
  addContact: (bizId: string, customerId: string, payload: Record<string, unknown>): Promise<CrmContact> =>
    apiRequest(`/api/v1/crm/${bizId}/customers/${customerId}/contacts`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listLeads: (bizId: string): Promise<CrmLead[]> => apiRequest(`/api/v1/crm/${bizId}/leads`),
  createLead: (bizId: string, payload: Record<string, unknown>): Promise<CrmLead> =>
    apiRequest(`/api/v1/crm/${bizId}/leads`, { method: 'POST', body: JSON.stringify(payload) }),
  updateLeadStatus: (bizId: string, id: string, status: string, reason?: string): Promise<CrmLead> =>
    apiRequest(`/api/v1/crm/${bizId}/leads/${id}/status`, {
      method: 'POST',
      body: JSON.stringify({ status, reason: reason || null }),
    }),
  convertLead: (bizId: string, id: string, payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
    apiRequest(`/api/v1/crm/${bizId}/leads/${id}/convert`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listOpportunities: (bizId: string): Promise<CrmOpportunity[]> =>
    apiRequest(`/api/v1/crm/${bizId}/opportunities`),
  createOpportunity: (bizId: string, payload: Record<string, unknown>): Promise<CrmOpportunity> =>
    apiRequest(`/api/v1/crm/${bizId}/opportunities`, { method: 'POST', body: JSON.stringify(payload) }),
  transitionOpportunity: (bizId: string, id: string, payload: Record<string, unknown>): Promise<CrmOpportunity> =>
    apiRequest(`/api/v1/crm/${bizId}/opportunities/${id}/stage`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listActivities: (bizId: string, entityType: string, entityId: string): Promise<CrmActivity[]> =>
    apiRequest(`/api/v1/crm/${bizId}/activities?entity_type=${entityType}&entity_id=${entityId}`),
  createActivity: (bizId: string, payload: Record<string, unknown>): Promise<CrmActivity> =>
    apiRequest(`/api/v1/crm/${bizId}/activities`, { method: 'POST', body: JSON.stringify(payload) }),
  listContractTypes: (bizId: string): Promise<CrmContractType[]> =>
    apiRequest(`/api/v1/crm/${bizId}/contract-types`),
  createContractType: (bizId: string, payload: Record<string, unknown>): Promise<CrmContractType> =>
    apiRequest(`/api/v1/crm/${bizId}/contract-types`, { method: 'POST', body: JSON.stringify(payload) }),
  listContracts: (bizId: string): Promise<CrmContract[]> => apiRequest(`/api/v1/crm/${bizId}/contracts`),
  getContract: (bizId: string, id: string): Promise<CrmContractDetail> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts/${id}`),
  createContract: (bizId: string, payload: Record<string, unknown>): Promise<CrmContractDetail> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts`, { method: 'POST', body: JSON.stringify(payload) }),
  reviseContract: (bizId: string, id: string, payload: Record<string, unknown>): Promise<CrmContractDetail> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts/${id}/revise`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  contractAction: (
    bizId: string,
    id: string,
    action: 'review' | 'submit' | 'approve' | 'activate' | 'reject' | 'cancel' | 'renew',
    body?: Record<string, unknown>
  ): Promise<CrmContractDetail> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts/${id}/${action}`, {
      method: 'POST',
      body: body ? JSON.stringify(body) : undefined,
    }),
  markExpired: (bizId: string): Promise<{ expired_count: number }> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts/mark-expired`, { method: 'POST' }),
  uploadDocument: async (bizId: string, contractId: string, file: File): Promise<Record<string, unknown>> => {
    const baseUrl = import.meta.env.VITE_API_URL || '';
    const fd = new FormData();
    fd.append('file', file);
    const resp = await fetch(`${baseUrl}/api/v1/crm/${bizId}/contracts/${contractId}/documents`, {
      method: 'POST',
      headers: buildAuthHeaders(),
      body: fd,
    });
    if (!resp.ok) {
      const msg = await resp.text().catch(() => '');
      throw new Error(msg || `Upload failed (${resp.status})`);
    }
    return resp.json();
  },
  downloadDocument: (bizId: string, contractId: string, docId: string, filename: string): Promise<void> =>
    downloadProtectedFile(`/api/v1/crm/${bizId}/contracts/${contractId}/documents/${docId}`, filename),
  addMilestone: (bizId: string, contractId: string, payload: Record<string, unknown>): Promise<CrmContractMilestone> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts/${contractId}/milestones`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  linkMilestoneInvoice: (
    bizId: string,
    contractId: string,
    milestoneId: string,
    invoiceId: string
  ): Promise<CrmContractMilestone> =>
    apiRequest(`/api/v1/crm/${bizId}/contracts/${contractId}/milestones/${milestoneId}/link-invoice`, {
      method: 'POST',
      body: JSON.stringify({ invoice_id: invoiceId }),
    }),
  exportCsv: (bizId: string, kind: 'customers' | 'opportunities' | 'contracts'): Promise<void> =>
    downloadProtectedFile(`/api/v1/crm/${bizId}/${kind}/export`, `nexus_crm_${kind}.csv`),
};

export const OPPORTUNITY_STAGES = [
  'IDENTIFIED',
  'QUALIFIED',
  'PROPOSAL',
  'NEGOTIATION',
  'WON',
  'LOST',
] as const;

export function formatCrmMoney(value: string | number, currency: string): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return `0.00 ${currency}`;
  return `${num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}

export function computeWeightedForecast(expectedValue: string | number, probabilityPct: string | number): number {
  const val = Number(expectedValue);
  const pct = Number(probabilityPct);
  if (!Number.isFinite(val) || !Number.isFinite(pct)) return 0;
  return Number(((val * pct) / 100).toFixed(2));
}

export function validateContractDates(startDate: string, endDate: string): string | null {
  if (!startDate || !endDate) return 'Start date and end date are required.';
  if (endDate < startDate) return 'End date must be on or after start date.';
  return null;
}
