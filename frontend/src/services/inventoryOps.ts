import { apiRequest } from './api';
import { downloadProtectedFile } from './crm';
import type { InventoryCostStatus } from '../types/financeIntelligence';

export interface InvLocation {
  id: string;
  warehouse_id: string;
  code: string;
  name: string;
  zone: string | null;
  aisle: string | null;
  rack: string | null;
  shelf: string | null;
  bin: string | null;
  capacity_qty: string | null;
  is_quarantine: boolean;
  is_active: boolean;
}

export interface InvWarehouse {
  id: string;
  code: string;
  name: string;
  warehouse_type: string;
  address: string | null;
  timezone: string;
  status: string;
  allow_negative_stock: boolean;
  locations: InvLocation[];
}

export interface InvUom {
  id: string;
  code: string;
  name: string;
  precision_decimals: number;
  allow_fractional: boolean;
  is_active: boolean;
}

export interface InvProduct {
  id: number;
  sku: string;
  name: string;
  category: string;
  unit_cost: string | null;
  cost_applicability?: 'APPLICABLE' | 'NOT_APPLICABLE';
  cost_status?: InventoryCostStatus;
  selling_price: string;
  active: boolean;
}

export interface InvBalance {
  id: string;
  warehouse_id: string;
  warehouse_code: string;
  location_id: string;
  location_code: string;
  product_id: number;
  sku: string;
  product_name: string;
  on_hand_qty: string;
  reserved_qty: string;
  in_transit_in_qty: string;
  quarantined_qty: string;
  damaged_qty: string;
  available_qty: string;
  reorder_level: string;
  reorder_qty: string;
}

export interface InvTransferLine {
  id: string;
  product_id: number;
  source_location_id: string;
  destination_location_id: string;
  quantity_requested: string;
  quantity_dispatched: string;
  quantity_received: string;
  quantity_damaged: string;
  quantity_missing: string;
  unit_cost: string | null;
  currency: string;
}

export interface InvTransfer {
  id: string;
  transfer_number: string;
  source_warehouse_id: string;
  destination_warehouse_id: string;
  transfer_date: string;
  status: string;
  dispatch_reference: string | null;
  receipt_reference: string | null;
  rejection_reason: string | null;
  cancellation_reason: string | null;
  lines: InvTransferLine[];
}

export interface InvReservation {
  id: string;
  reservation_number: string;
  warehouse_id: string;
  location_id: string;
  product_id: number;
  quantity: string;
  consumed_qty: string;
  remaining_qty: string;
  source_type: string;
  source_ref: string | null;
  status: string;
}

export interface InvStockCount {
  id: string;
  count_number: string;
  warehouse_id: string;
  count_type: string;
  count_date: string;
  status: string;
  rejection_reason: string | null;
  lines: Array<{
    id: string;
    location_id: string;
    product_id: number;
    expected_qty: string;
    counted_qty: string | null;
    variance_qty: string | null;
    reason_code: string | null;
    adjustment_movement_id: string | null;
  }>;
}

export interface InvMovement {
  id: string;
  product_id: number;
  warehouse_id: string | null;
  location_id: string | null;
  uom_code: string | null;
  movement_date: string;
  movement_type: string;
  quantity: string;
  unit_cost: string | null;
  total_cost: string | null;
  valuation_status: string;
  reason_code: string | null;
  stock_before: string;
  stock_after: string;
  reference: string | null;
  status: string;
  gl_posted: boolean;
}

export interface InvBiSummary {
  business_id: string;
  as_of_date: string;
  active_warehouse_count: number;
  tracked_sku_count: number;
  total_on_hand_qty: string;
  total_reserved_qty: string;
  total_in_transit_qty: string;
  total_quarantined_qty: string;
  total_damaged_qty: string;
  total_available_qty: string;
  low_stock_alert_count: number;
  out_of_stock_count: number;
  pending_transfer_count: number;
  open_stock_count_count: number;
  valuation_by_currency: Array<{
    currency: string;
    costed_qty: string;
    total_value: string | null;
    weighted_avg_unit_cost: string | null;
    uncosted_qty: string;
    explicit_zero_qty?: string;
    not_applicable_qty?: string;
    valuation_complete?: boolean;
    valuation_method: string;
    is_gl_posted: boolean;
  }>;
  by_warehouse: Array<{
    warehouse_id: string;
    code: string;
    name: string;
    status: string;
    on_hand_qty: string;
    reserved_qty: string;
    in_transit_qty: string;
    available_qty: string;
  }>;
  low_stock_items: Array<{
    warehouse_code: string;
    product_id: number;
    sku: string;
    name: string;
    available_qty: string;
    reorder_level: string;
    reorder_qty: string;
  }>;
  gl_posted_movement_count: number;
  note: string;
}

export const InventoryOpsApi = {
  getBiSummary: (bizId: string): Promise<InvBiSummary> => apiRequest(`/api/v1/inventory/${bizId}/bi/summary`),
  listProducts: (bizId: string): Promise<InvProduct[]> => apiRequest(`/api/v1/inventory/${bizId}/products`),
  createProduct: (bizId: string, payload: Record<string, unknown>): Promise<InvProduct> =>
    apiRequest(`/api/v1/inventory/${bizId}/products`, { method: 'POST', body: JSON.stringify(payload) }),
  listUoms: (bizId: string): Promise<InvUom[]> => apiRequest(`/api/v1/inventory/${bizId}/uoms`),
  createUom: (bizId: string, payload: Record<string, unknown>): Promise<InvUom> =>
    apiRequest(`/api/v1/inventory/${bizId}/uoms`, { method: 'POST', body: JSON.stringify(payload) }),
  listWarehouses: (bizId: string, includeInactive = true): Promise<InvWarehouse[]> =>
    apiRequest(`/api/v1/inventory/${bizId}/warehouses?include_inactive=${includeInactive}`),
  createWarehouse: (bizId: string, payload: Record<string, unknown>): Promise<InvWarehouse> =>
    apiRequest(`/api/v1/inventory/${bizId}/warehouses`, { method: 'POST', body: JSON.stringify(payload) }),
  updateWarehouse: (bizId: string, whId: string, payload: Record<string, unknown>): Promise<InvWarehouse> =>
    apiRequest(`/api/v1/inventory/${bizId}/warehouses/${whId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  createLocation: (bizId: string, whId: string, payload: Record<string, unknown>): Promise<InvLocation> =>
    apiRequest(`/api/v1/inventory/${bizId}/warehouses/${whId}/locations`, { method: 'POST', body: JSON.stringify(payload) }),
  listBalances: (bizId: string, warehouseId?: string): Promise<{ items: InvBalance[]; total: number }> =>
    apiRequest(`/api/v1/inventory/${bizId}/balances${warehouseId ? `?warehouse_id=${encodeURIComponent(warehouseId)}` : ''}`),
  recordOperation: (bizId: string, payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
    apiRequest(`/api/v1/inventory/${bizId}/operations`, { method: 'POST', body: JSON.stringify(payload) }),
  listMovements: (bizId: string): Promise<InvMovement[]> => apiRequest(`/api/v1/inventory/${bizId}/movements`),
  listTransfers: (bizId: string): Promise<InvTransfer[]> => apiRequest(`/api/v1/inventory/${bizId}/transfers`),
  createTransfer: (bizId: string, payload: Record<string, unknown>): Promise<InvTransfer> =>
    apiRequest(`/api/v1/inventory/${bizId}/transfers`, { method: 'POST', body: JSON.stringify(payload) }),
  transferAction: (
    bizId: string,
    trId: string,
    action: 'submit' | 'approve' | 'reject' | 'cancel',
    body?: Record<string, unknown>,
  ): Promise<InvTransfer> =>
    apiRequest(`/api/v1/inventory/${bizId}/transfers/${trId}/${action}`, {
      method: 'POST',
      body: body ? JSON.stringify(body) : undefined,
    }),
  dispatchTransfer: (bizId: string, trId: string, payload: Record<string, unknown>): Promise<InvTransfer> =>
    apiRequest(`/api/v1/inventory/${bizId}/transfers/${trId}/dispatch`, { method: 'POST', body: JSON.stringify(payload) }),
  receiveTransfer: (bizId: string, trId: string, payload: Record<string, unknown>): Promise<InvTransfer> =>
    apiRequest(`/api/v1/inventory/${bizId}/transfers/${trId}/receive`, { method: 'POST', body: JSON.stringify(payload) }),
  listReservations: (bizId: string): Promise<InvReservation[]> => apiRequest(`/api/v1/inventory/${bizId}/reservations`),
  createReservation: (bizId: string, payload: Record<string, unknown>): Promise<InvReservation> =>
    apiRequest(`/api/v1/inventory/${bizId}/reservations`, { method: 'POST', body: JSON.stringify(payload) }),
  releaseReservation: (bizId: string, resId: string): Promise<InvReservation> =>
    apiRequest(`/api/v1/inventory/${bizId}/reservations/${resId}/release`, { method: 'POST' }),
  consumeReservation: (bizId: string, resId: string, payload: Record<string, unknown>): Promise<InvReservation> =>
    apiRequest(`/api/v1/inventory/${bizId}/reservations/${resId}/consume`, { method: 'POST', body: JSON.stringify(payload) }),
  listCounts: (bizId: string): Promise<InvStockCount[]> => apiRequest(`/api/v1/inventory/${bizId}/stock-counts`),
  createCount: (bizId: string, payload: Record<string, unknown>): Promise<InvStockCount> =>
    apiRequest(`/api/v1/inventory/${bizId}/stock-counts`, { method: 'POST', body: JSON.stringify(payload) }),
  recordCount: (bizId: string, countId: string, payload: Record<string, unknown>): Promise<InvStockCount> =>
    apiRequest(`/api/v1/inventory/${bizId}/stock-counts/${countId}/record`, { method: 'POST', body: JSON.stringify(payload) }),
  countAction: (
    bizId: string,
    countId: string,
    action: 'submit' | 'approve' | 'reject',
    body?: Record<string, unknown>,
  ): Promise<InvStockCount> =>
    apiRequest(`/api/v1/inventory/${bizId}/stock-counts/${countId}/${action}`, {
      method: 'POST',
      body: body ? JSON.stringify(body) : undefined,
    }),
  exportCsv: (bizId: string, kind: 'balances' | 'movements' | 'transfers'): Promise<void> =>
    downloadProtectedFile(`/api/v1/inventory/${bizId}/${kind}/export`, `nexus_inventory_${kind}.csv`),
};

/** Exact operational availability formula — excludes in-transit stock! */
export function computeAvailableQty(
  onHand: string | number,
  reserved: string | number,
  quarantined: string | number,
  damaged: string | number,
): number {
  const raw = Number(onHand) - Number(reserved) - Number(quarantined) - Number(damaged);
  return Math.round(raw * 10000) / 10000;
}

export function formatQty(val: string | number | null | undefined, maxDecimals = 4): string {
  if (val === null || val === undefined || val === '') return '0';
  const n = Number(val);
  if (!Number.isFinite(n)) return '0';
  return n.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: maxDecimals });
}

export function validateUomQty(qtyStr: string, uom?: Pick<InvUom, 'code' | 'allow_fractional' | 'precision_decimals'>): string | null {
  const n = Number(qtyStr);
  if (!Number.isFinite(n) || n <= 0) return 'Quantity must be strictly positive.';
  if (uom) {
    const parts = qtyStr.trim().split('.');
    const decimals = parts.length === 2 ? parts[1].replace(/0+$/, '').length : 0;
    if (!uom.allow_fractional && decimals > 0) return `UoM ${uom.code} does not permit fractional quantities.`;
    if (decimals > uom.precision_decimals) return `UoM ${uom.code} allows at most ${uom.precision_decimals} decimal place(s).`;
  }
  return null;
}

export function validateTransferReceipt(
  received: string | number,
  damaged: string | number,
  missing: string | number,
  outstanding: string | number,
): string | null {
  const r = Number(received) || 0;
  const d = Number(damaged) || 0;
  const m = Number(missing) || 0;
  const out = Number(outstanding) || 0;
  if (r < 0 || d < 0 || m < 0) return 'Receipt, damaged, and missing quantities must be non-negative.';
  const tot = r + d + m;
  if (tot <= 0) return 'Enter a positive received, damaged, or missing quantity.';
  if (tot > out + 1e-9) return `Total (${tot}) exceeds outstanding dispatched quantity (${out}).`;
  return null;
}
