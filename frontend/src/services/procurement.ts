import { apiRequest } from './api';
import { evaluateEffectivePermission } from '../hooks/useEffectivePermissions';
import { downloadProtectedFile } from './crm';

export interface ProcSupplier {
  id: string;
  supplier_code: string;
  supplier_name: string;
  trading_name: string | null;
  category: string;
  tax_id: string | null;
  email: string | null;
  currency: string;
  payment_terms: string;
  bank_name: string | null;
  bank_account_last4: string | null;
  bank_iban_masked: string | null;
  lifecycle_status: string;
  is_archived: boolean;
  contacts: Array<{ id: string; full_name: string; role: string; email: string | null; is_primary: boolean }>;
}

export interface ProcPurchaseRequest {
  id: string;
  request_number: string;
  department: string;
  request_date: string;
  required_by_date: string;
  business_justification: string;
  currency: string;
  estimated_total: string;
  status: string;
  suggested_supplier_id?: string | null;
  converted_po_id: string | null;
  rejection_reason: string | null;
  return_reason: string | null;
  lines: Array<{ id: string; product_id?: number | null; description: string; quantity: string; unit_of_measure: string; estimated_unit_cost: string; estimated_total: string }>;
}

export interface ProcQuotation {
  id: string;
  quotation_number: string;
  purchase_request_id: string | null;
  supplier_id: string;
  supplier_name?: string;
  currency: string;
  total_amount: string;
  delivery_lead_days: number;
  payment_terms: string;
  valid_until: string;
  status: string;
  is_selected: boolean;
  selection_rationale: string | null;
}

export interface ProcPo {
  id: string;
  po_number: string;
  supplier_id: string;
  order_date: string;
  expected_date: string | null;
  currency: string;
  workflow_status: string;
  total_amount: string;
  converted_bill_id: string | null;
  current_version_number: number;
  approved_version_number: number | null;
  lines: Array<{ id: string; product_id: number | null; description: string; quantity_ordered: string; quantity_received: string; unit_price: string; line_total: string }>;
  versions: Array<{ version_number: number; status: string; total_amount: string; change_summary: string | null }>;
}

export interface ProcBiSummary {
  business_id: string;
  as_of_date: string;
  pr_by_status: Record<string, number>;
  po_by_status: Record<string, number>;
  avg_pr_approval_hours: string | null;
  overdue_po_count: number;
  partial_delivery_po_count: number;
  spend_by_currency: Array<{
    currency: string;
    requested_draft_total: string;
    approved_pr_total: string;
    ordered_po_total: string;
    outstanding_po_total: string;
    received_grn_total: string;
    linked_invoiced_total: string;
    paid_total: string;
  }>;
  spend_by_supplier: Array<{ supplier_id: string; supplier_name: string; currency: string; ordered_total: string }>;
  spend_by_category: Array<{ category: string; currency: string; ordered_total: string }>;
  note: string;
}

export const ProcApi = {
  getBiSummary: (bizId: string): Promise<ProcBiSummary> => apiRequest(`/api/v1/procurement/${bizId}/bi/summary`),
  listVendorBills: (bizId: string): Promise<Array<{ id: string; bill_number: string; supplier_id: string; currency: string; status: string; total_amount: string }>> =>
    apiRequest(`/api/v1/procurement/${bizId}/vendor-bills`),
  listSuppliers: (bizId: string, search?: string): Promise<{ items: ProcSupplier[]; total: number }> =>
    apiRequest(`/api/v1/procurement/${bizId}/suppliers${search ? `?search=${encodeURIComponent(search)}` : ''}`),
  createSupplier: (bizId: string, payload: Record<string, unknown>): Promise<ProcSupplier> =>
    apiRequest(`/api/v1/procurement/${bizId}/suppliers`, { method: 'POST', body: JSON.stringify(payload) }),
  archiveSupplier: (bizId: string, id: string): Promise<ProcSupplier> =>
    apiRequest(`/api/v1/procurement/${bizId}/suppliers/${id}/archive`, { method: 'POST' }),
  listPrs: (bizId: string): Promise<ProcPurchaseRequest[]> => apiRequest(`/api/v1/procurement/${bizId}/purchase-requests`),
  createPr: (bizId: string, payload: Record<string, unknown>): Promise<ProcPurchaseRequest> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-requests`, { method: 'POST', body: JSON.stringify(payload) }),
  prAction: (bizId: string, id: string, action: 'submit' | 'review' | 'approve' | 'reject' | 'return' | 'cancel', body?: Record<string, unknown>): Promise<ProcPurchaseRequest> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-requests/${id}/${action}`, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  convertPrToPo: (bizId: string, prId: string, payload: { po_number: string; supplier_id?: string | null; order_date?: string; expected_date?: string | null; payment_terms?: string; notes?: string }): Promise<ProcPo> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-requests/${prId}/convert-to-po`, { method: 'POST', body: JSON.stringify(payload) }),
  listQuotations: (bizId: string, prId?: string): Promise<ProcQuotation[]> =>
    apiRequest(`/api/v1/procurement/${bizId}/quotations${prId ? `?purchase_request_id=${encodeURIComponent(prId)}` : ''}`),
  compareQuotations: (bizId: string, prId: string): Promise<{ auto_selected: boolean; single_currency: boolean; lowest_price_quotation_id: string | null; fastest_lead_time_quotation_id: string | null; quotations: ProcQuotation[] }> =>
    apiRequest(`/api/v1/procurement/${bizId}/quotations/compare?purchase_request_id=${encodeURIComponent(prId)}`),
  createQuotation: (bizId: string, payload: Record<string, unknown>): Promise<ProcQuotation> =>
    apiRequest(`/api/v1/procurement/${bizId}/quotations`, { method: 'POST', body: JSON.stringify(payload) }),
  selectQuotation: (bizId: string, id: string, rationale: string): Promise<ProcQuotation> =>
    apiRequest(`/api/v1/procurement/${bizId}/quotations/${id}/select`, { method: 'POST', body: JSON.stringify({ rationale }) }),
  listPos: (bizId: string): Promise<ProcPo[]> => apiRequest(`/api/v1/procurement/${bizId}/purchase-orders`),
  createPo: (bizId: string, payload: Record<string, unknown>): Promise<ProcPo> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-orders`, { method: 'POST', body: JSON.stringify(payload) }),
  poAction: (bizId: string, id: string, action: 'submit' | 'approve' | 'reject' | 'return' | 'issue' | 'cancel', body?: Record<string, unknown>): Promise<ProcPo> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-orders/${id}/${action}`, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  receiveGoods: (bizId: string, poId: string, payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-orders/${poId}/goods-receipts`, { method: 'POST', body: JSON.stringify(payload) }),
  linkBill: (bizId: string, poId: string, vendorBillId: string): Promise<{ match: { match_status: string; exceptions: Array<{ code: string; message: string }> } }> =>
    apiRequest(`/api/v1/procurement/${bizId}/purchase-orders/${poId}/link-bill`, { method: 'POST', body: JSON.stringify({ vendor_bill_id: vendorBillId }) }),
  exportCsv: (bizId: string, kind: 'suppliers' | 'purchase-requests' | 'purchase-orders'): Promise<void> =>
    downloadProtectedFile(`/api/v1/procurement/${bizId}/${kind}/export`, `nexus_${kind.replace('-', '_')}.csv`),
};

export function formatProcMoney(val: string | number, currency: string): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return `0.00 ${currency}`;
  return `${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}

export function validateReceiptQty(receivedQty: string, remainingQty: string): string | null {
  const recv = Number(receivedQty);
  const rem = Number(remainingQty);
  if (!Number.isFinite(recv) || recv <= 0) return 'Received quantity must be strictly positive.';
  if (Number.isFinite(rem) && recv > rem) return `Over-receipt blocked: ${recv} exceeds remaining ${rem}.`;
  return null;
}

export function maskBankDisplay(last4?: string | null): string {
  return last4 ? `•••• ${last4}` : '—';
}

export function validatePoDates(orderDate: string, expectedDate?: string | null): string | null {
  if (!expectedDate) return null;
  if (orderDate && expectedDate < orderDate) {
    return 'Expected delivery date cannot be earlier than order date.';
  }
  return null;
}

export interface ProductOptionLike {
  id: number;
  sku: string;
  name: string;
  active: boolean;
}

export function resolveSelectedProduct(
  rawProductId: string | number | null | undefined,
  products: ReadonlyArray<ProductOptionLike>,
  loadError?: string | null,
): { productId: number | null; product: ProductOptionLike | null; error: string | null } {
  const raw = rawProductId === null || rawProductId === undefined ? '' : String(rawProductId).trim();
  if (!raw) return { productId: null, product: null, error: null };
  if (loadError) {
    return {
      productId: null,
      product: null,
      error: 'Product catalog unavailable — clear product selection or refresh before submitting.',
    };
  }
  const parsed = Number(raw);
  if (!Number.isInteger(parsed) || parsed <= 0) {
    return { productId: null, product: null, error: 'Selected product ID is invalid.' };
  }
  const match = products.find((p) => p.id === parsed && p.active);
  if (!match) {
    return {
      productId: null,
      product: null,
      error: 'Selected product is not active in this business workspace.',
    };
  }
  return { productId: match.id, product: match, error: null };
}

export interface ProcurementCapabilities {
  canCreatePr: boolean;
  canSubmitPr: boolean;
  canManageOrders: boolean;
  canReceiveGoods: boolean;
  canApprove: boolean;
  canReject: boolean;
  isReadOnly: boolean;
}

/**
 * Pure fail-closed capability mapper mirroring backend `procurement.py` permissions.
 * PR/PO approval requires `approvals.approve`; reject & return require `approvals.reject`;
 * goods receiving requires `inventory.stock.manage`.
 */
export function getProcurementCapabilities(
  effective: ReadonlySet<string> | null | undefined,
  options?: { loading?: boolean; error?: string | null; explicitDeny?: ReadonlySet<string> },
): ProcurementCapabilities {
  const canCreatePr = evaluateEffectivePermission(effective, 'procurement.requests.create', options);
  const canSubmitPr = evaluateEffectivePermission(effective, 'procurement.requests.submit', options);
  const canManageOrders = evaluateEffectivePermission(effective, 'procurement.orders.manage', options);
  const canReceiveGoods = evaluateEffectivePermission(effective, 'inventory.stock.manage', options);
  const canApprove = evaluateEffectivePermission(effective, 'approvals.approve', options);
  const canReject = evaluateEffectivePermission(effective, 'approvals.reject', options);
  return {
    canCreatePr,
    canSubmitPr,
    canManageOrders,
    canReceiveGoods,
    canApprove,
    canReject,
    isReadOnly: !(canCreatePr || canSubmitPr || canManageOrders || canReceiveGoods || canApprove || canReject),
  };
}
