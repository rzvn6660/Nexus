import { describe, expect, it } from 'vitest';
import { getProcurementCapabilities, validatePoDates } from '../services/procurement';

describe('WP-58AW goods-receiving RBAC & PO date validation', () => {
  it('separates goods receiving (inventory.stock.manage) from PO management', () => {
    const invOps = getProcurementCapabilities(new Set(['inventory.stock.manage', 'inventory.stock.read', 'procurement.requests.read']));
    expect(invOps.canReceiveGoods).toBe(true);
    expect(invOps.canManageOrders).toBe(false);
    expect(invOps.isReadOnly).toBe(false);

    const procMaker = getProcurementCapabilities(new Set(['procurement.orders.manage', 'procurement.requests.create', 'procurement.requests.submit']));
    expect(procMaker.canManageOrders).toBe(true);
    expect(procMaker.canReceiveGoods).toBe(false);

    const procChecker = getProcurementCapabilities(new Set(['approvals.approve', 'approvals.reject', 'procurement.requests.read']));
    expect(procChecker.canApprove).toBe(true);
    expect(procChecker.canReceiveGoods).toBe(false);
    expect(procChecker.canManageOrders).toBe(false);

    const viewer = getProcurementCapabilities(new Set(['procurement.requests.read', 'inventory.stock.read']));
    expect(viewer.canReceiveGoods).toBe(false);
    expect(viewer.isReadOnly).toBe(true);
  });

  it('enforces explicit DENY and fail-closed loading/error states for receiving', () => {
    const denied = getProcurementCapabilities(
      new Set(['inventory.stock.manage']),
      { explicitDeny: new Set(['inventory.stock.manage']) },
    );
    expect(denied.canReceiveGoods).toBe(false);
    expect(denied.isReadOnly).toBe(true);

    expect(getProcurementCapabilities(new Set(['inventory.stock.manage']), { loading: true }).canReceiveGoods).toBe(false);
    expect(getProcurementCapabilities(new Set(['inventory.stock.manage']), { error: 'boom' }).canReceiveGoods).toBe(false);
  });

  it('validates PO order_date and expected_date rules', () => {
    expect(validatePoDates('2026-12-31', '2027-01-05')).toBeNull();
    expect(validatePoDates('2026-12-31', '2026-12-31')).toBeNull();
    expect(validatePoDates('2026-12-31', null)).toBeNull();
    expect(validatePoDates('2026-12-31', '')).toBeNull();
    expect(validatePoDates('2026-12-31', '2026-12-30')).toBe('Expected delivery date cannot be earlier than order date.');
  });
});
