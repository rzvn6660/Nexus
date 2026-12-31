import { describe, expect, it } from 'vitest';
import { getProcurementCapabilities } from '../services/procurement';

describe('WP-58AO ProcurementPage granular RBAC capabilities', () => {
  it('proc-maker: can create/submit/manage procurement but sees zero approval actions', () => {
    const caps = getProcurementCapabilities(
      new Set([
        'procurement.requests.read',
        'procurement.requests.create',
        'procurement.requests.submit',
        'procurement.orders.manage',
        'procurement.suppliers.read',
      ]),
      { explicitDeny: new Set(['approvals.approve']) },
    );
    expect(caps).toEqual({
      canCreatePr: true,
      canSubmitPr: true,
      canManageOrders: true,
      canReceiveGoods: false,
      canApprove: false,
      canReject: false,
      isReadOnly: false,
    });
  });

  it('proc-checker: sees approval actions only when authorized, never PR create/submit/manage', () => {
    const allowed = getProcurementCapabilities(
      new Set(['procurement.requests.read', 'approvals.read', 'approvals.approve', 'approvals.reject']),
    );
    expect(allowed).toEqual({
      canCreatePr: false,
      canSubmitPr: false,
      canManageOrders: false,
      canReceiveGoods: false,
      canApprove: true,
      canReject: true,
      isReadOnly: false,
    });

    const deniedApprove = getProcurementCapabilities(
      new Set(['procurement.requests.read', 'approvals.read', 'approvals.approve', 'approvals.reject']),
      { explicitDeny: new Set(['approvals.approve']) },
    );
    expect(deniedApprove.canApprove).toBe(false);
    expect(deniedApprove.canReject).toBe(true);

    const deniedReject = getProcurementCapabilities(
      new Set(['procurement.requests.read', 'approvals.read', 'approvals.approve', 'approvals.reject']),
      { explicitDeny: new Set(['approvals.reject']) },
    );
    expect(deniedReject.canApprove).toBe(true);
    expect(deniedReject.canReject).toBe(false);
  });

  it('viewer: zero mutation or approval actions and marked read-only', () => {
    const caps = getProcurementCapabilities(
      new Set(['procurement.requests.read', 'procurement.suppliers.read', 'approvals.read']),
    );
    expect(caps).toEqual({
      canCreatePr: false,
      canSubmitPr: false,
      canManageOrders: false,
      canReceiveGoods: false,
      canApprove: false,
      canReject: false,
      isReadOnly: true,
    });
  });

  it('owner: retains all procurement and approval actions', () => {
    const caps = getProcurementCapabilities(
      new Set([
        'procurement.requests.create',
        'procurement.requests.submit',
        'procurement.orders.manage',
        'inventory.stock.manage',
        'approvals.approve',
        'approvals.reject',
      ]),
    );
    expect(caps).toEqual({
      canCreatePr: true,
      canSubmitPr: true,
      canManageOrders: true,
      canReceiveGoods: true,
      canApprove: true,
      canReject: true,
      isReadOnly: false,
    });
  });

  it('fails closed during loading, permission errors, or missing permission set', () => {
    const all = new Set([
      'procurement.requests.create',
      'procurement.requests.submit',
      'procurement.orders.manage',
      'approvals.approve',
      'approvals.reject',
    ]);
    expect(getProcurementCapabilities(all, { loading: true }).isReadOnly).toBe(true);
    expect(getProcurementCapabilities(all, { error: 'network error' }).isReadOnly).toBe(true);
    expect(getProcurementCapabilities(null).isReadOnly).toBe(true);
    expect(getProcurementCapabilities(undefined).isReadOnly).toBe(true);
  });
});
