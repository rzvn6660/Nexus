import { describe, expect, it } from 'vitest';
import { evaluateEffectivePermission } from './useEffectivePermissions';

const ROLE_TEMPLATES: Record<string, string[]> = {
  sales_representative: [
    'crm.customers.read',
    'crm.customers.create',
    'crm.customers.update',
    'crm.opportunities.read',
    'crm.opportunities.manage',
  ],
  procurement_officer: [
    'procurement.suppliers.read',
    'procurement.requests.read',
    'procurement.requests.create',
    'procurement.requests.submit',
    'procurement.orders.manage',
  ],
  procurement_approver: [
    'procurement.requests.read',
    'approvals.read',
    'approvals.approve',
    'approvals.reject',
  ],
  inventory_officer: [
    'inventory.products.read',
    'inventory.products.create',
    'inventory.products.update',
    'inventory.stock.read',
    'inventory.stock.manage',
  ],
  project_manager: [
    'projects.read',
    'projects.manage',
    'projects.timesheets.read',
    'projects.timesheets.submit',
    'projects.timesheets.approve',
  ],
  hr_officer: ['hr.employees.read', 'hr.employees.manage', 'hr.payroll.calculate'],
  finance_viewer: ['finance.reports.read', 'finance.journals.read', 'settings.business.read'],
};

describe('WP-58U granular RBAC frontend evaluator', () => {
  it('fails closed during loading, error, or missing permission set', () => {
    const set = new Set(['crm.customers.create']);
    expect(evaluateEffectivePermission(set, 'crm.customers.create', { loading: true })).toBe(false);
    expect(evaluateEffectivePermission(set, 'crm.customers.create', { error: 'Network error' })).toBe(false);
    expect(evaluateEffectivePermission(null, 'crm.customers.create')).toBe(false);
    expect(evaluateEffectivePermission(undefined, 'crm.customers.create')).toBe(false);
    expect(evaluateEffectivePermission(new Set(), 'crm.customers.create')).toBe(false);
  });

  it('allows granted permissions and enforces explicit DENY precedence', () => {
    const set = new Set(['crm.customers.create', 'crm.customers.update']);
    expect(evaluateEffectivePermission(set, 'crm.customers.create')).toBe(true);
    expect(
      evaluateEffectivePermission(set, 'crm.customers.create', {
        explicitDeny: new Set(['crm.customers.create']),
      }),
    ).toBe(false);
    expect(evaluateEffectivePermission(set, 'hr.employees.manage')).toBe(false);
  });

  it('enforces least-privilege separation across all 7 role templates', () => {
    const sales = new Set(ROLE_TEMPLATES.sales_representative);
    expect(evaluateEffectivePermission(sales, 'crm.customers.create')).toBe(true);
    expect(evaluateEffectivePermission(sales, 'settings.business.manage')).toBe(false);
    expect(evaluateEffectivePermission(sales, 'hr.payroll.calculate')).toBe(false);

    const proc = new Set(ROLE_TEMPLATES.procurement_officer);
    expect(evaluateEffectivePermission(proc, 'procurement.requests.submit')).toBe(true);
    expect(evaluateEffectivePermission(proc, 'approvals.approve')).toBe(false);
    expect(evaluateEffectivePermission(proc, 'finance.journals.post')).toBe(false);

    const appr = new Set(ROLE_TEMPLATES.procurement_approver);
    expect(evaluateEffectivePermission(appr, 'approvals.approve')).toBe(true);
    expect(evaluateEffectivePermission(appr, 'finance.journals.post')).toBe(false);
    expect(evaluateEffectivePermission(appr, 'finance.payments.manage')).toBe(false);

    const inv = new Set(ROLE_TEMPLATES.inventory_officer);
    expect(evaluateEffectivePermission(inv, 'inventory.products.create')).toBe(true);
    expect(evaluateEffectivePermission(inv, 'procurement.orders.manage')).toBe(false);

    const pm = new Set(ROLE_TEMPLATES.project_manager);
    expect(evaluateEffectivePermission(pm, 'projects.timesheets.approve')).toBe(true);
    expect(evaluateEffectivePermission(pm, 'hr.payroll.calculate')).toBe(false);

    const hr = new Set(ROLE_TEMPLATES.hr_officer);
    expect(evaluateEffectivePermission(hr, 'hr.payroll.calculate')).toBe(true);
    expect(evaluateEffectivePermission(hr, 'hr.payroll.disburse')).toBe(false);
    expect(evaluateEffectivePermission(hr, 'hr.payroll.approve')).toBe(false);

    const fv = new Set(ROLE_TEMPLATES.finance_viewer);
    expect(evaluateEffectivePermission(fv, 'finance.reports.read')).toBe(true);
    expect(evaluateEffectivePermission(fv, 'finance.journals.post')).toBe(false);
    expect(evaluateEffectivePermission(fv, 'finance.payments.manage')).toBe(false);
    expect(evaluateEffectivePermission(fv, 'crm.customers.create')).toBe(false);
  });

  it('reflects permission updates cleanly after refresh (new Set)', () => {
    const before = new Set(['crm.customers.read']);
    const after = new Set(['crm.customers.read', 'crm.customers.create']);
    expect(evaluateEffectivePermission(before, 'crm.customers.create')).toBe(false);
    expect(evaluateEffectivePermission(after, 'crm.customers.create')).toBe(true);
  });
});
