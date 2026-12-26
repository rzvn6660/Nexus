import { describe, expect, it } from 'vitest';
import {
  ALL_FINANCE_TAB_IDS,
  FINANCE_TAB_CATEGORIES,
  findCategoryForTab,
  validateBankReconAmount,
} from './financeNavigation';
import {
  MAKER_CHECKER_GUIDANCE,
  OrganizationRoleKey,
  ROLE_GUIDANCE,
} from './roleGuidance';
import { getFinanceOverviewCapabilities } from './financePermissions';
import { classifyTenantAccountingMode } from './accountingReadiness';

const EXPECTED_FINANCE_TABS = [
  'overview',
  'management_intelligence',
  'financial_statements',
  'master_data',
  'commercial',
  'invoices',
  'credit_notes',
  'customer_advances',
  'vendor_prepayments',
  'opening_balances',
  'bank_reconciliation',
  'tax_fx',
  'receivables',
  'payables',
  'fixed_assets',
  'inventory',
  'journals',
  'periods',
  'accruals',
  'loans_equity',
  'health_radar',
  'quality_gates',
  'forecast_actual',
  'lineage_inspector',
  'fpa_budgets',
  'three_statement',
  'cash_forecast',
  'working_capital',
  'scenarios',
  'unit_economics',
  'anomalies',
  'valuation',
  'decisions',
  'reports',
];

describe('WP-30C finance navigation grouping (USAB-04)', () => {
  it('groups all 34 existing tabs into 4 categories with zero omissions or duplicates', () => {
    expect(FINANCE_TAB_CATEGORIES).toHaveLength(4);
    expect(ALL_FINANCE_TAB_IDS).toHaveLength(34);
    expect(new Set(ALL_FINANCE_TAB_IDS).size).toBe(34);
    expect([...ALL_FINANCE_TAB_IDS].sort()).toEqual([...EXPECTED_FINANCE_TABS].sort());
  });

  it('resolves the owning category for representative and unknown tabs', () => {
    expect(findCategoryForTab('opening_balances')).toBe('setup_foundation');
    expect(findCategoryForTab('bank_reconciliation')).toBe('setup_foundation');
    expect(findCategoryForTab('invoices')).toBe('daily_operations');
    expect(findCategoryForTab('payables')).toBe('daily_operations');
    expect(findCategoryForTab('overview')).toBe('close_reporting');
    expect(findCategoryForTab('periods')).toBe('close_reporting');
    expect(findCategoryForTab('fpa_budgets')).toBe('planning_intelligence');
    expect(findCategoryForTab('valuation')).toBe('planning_intelligence');
    expect(findCategoryForTab('unknown_tab')).toBe('close_reporting');
  });
});

describe('WP-30C team role guidance (USAB-05)', () => {
  it('matches actual RBAC capabilities across all 5 organization roles', () => {
    const roles: OrganizationRoleKey[] = [
      'owner',
      'admin',
      'member',
      'viewer',
      'compliance_officer',
    ];
    for (const role of roles) {
      const guidance = ROLE_GUIDANCE[role];
      const caps = getFinanceOverviewCapabilities(role);
      expect(guidance.canReadFinance).toBe(caps.canReadFinance);
      expect(guidance.canOperateFinance).toBe(caps.canOperateFinance);
      expect(guidance.canApproveFinance).toBe(caps.canApproveFinance);
      expect(guidance.isOwner).toBe(caps.isOwner);
      expect(guidance.label.length).toBeGreaterThan(0);
      expect(guidance.summary.length).toBeGreaterThan(10);
    }
  });

  it('enforces read-only descriptions for viewer, member, and compliance_officer and documents Maker/Checker', () => {
    expect(ROLE_GUIDANCE.viewer.canOperateFinance).toBe(false);
    expect(ROLE_GUIDANCE.viewer.canApproveFinance).toBe(false);
    expect(ROLE_GUIDANCE.viewer.canManageTeam).toBe(false);
    expect(ROLE_GUIDANCE.member.canOperateFinance).toBe(false);
    expect(ROLE_GUIDANCE.compliance_officer.canOperateFinance).toBe(false);
    expect(ROLE_GUIDANCE.admin.isOwner).toBe(false);
    expect(ROLE_GUIDANCE.owner.isOwner).toBe(true);
    expect(MAKER_CHECKER_GUIDANCE).toMatch(/cannot approve/i);
  });
});

describe('WP-30C bank reconciliation balance validation (USAB-06)', () => {
  it('rejects empty, whitespace, NaN, and non-numeric inputs distinctly from zero', () => {
    expect(validateBankReconAmount('', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('   ', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('abc', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('NaN', 'Statement closing balance').valid).toBe(false);
    expect(validateBankReconAmount('Infinity', 'Statement closing balance').valid).toBe(false);
  });

  it('accepts genuine zero, negative, and positive finite numeric values', () => {
    expect(validateBankReconAmount('0', 'Opening balance')).toEqual({
      valid: true,
      value: 0,
    });
    expect(validateBankReconAmount('0.00', 'Opening balance')).toEqual({
      valid: true,
      value: 0,
    });
    expect(validateBankReconAmount('-125.50', 'Opening balance')).toEqual({
      valid: true,
      value: -125.5,
    });
    expect(validateBankReconAmount('150000.00', 'Statement closing balance')).toEqual({
      valid: true,
      value: 150000,
    });
  });
});

describe('WP-30C tenant accounting mode indicator (USAB-07)', () => {
  it('classifies mode strictly from authoritative readiness state or explicit synthetic flag', () => {
    expect(
      classifyTenantAccountingMode({ overallStatus: 'BLOCKED' }).mode
    ).toBe('ACCOUNTING_NOT_ACTIVATED');
    expect(
      classifyTenantAccountingMode({ overallStatus: 'READY' }).mode
    ).toBe('LIVE_ACCOUNTING');
    expect(
      classifyTenantAccountingMode({ overallStatus: 'UNAVAILABLE' }).mode
    ).toBe('STATUS_UNAVAILABLE');
    expect(
      classifyTenantAccountingMode({ overallStatus: 'BLOCKED', isSyntheticTest: true }).mode
    ).toBe('SYNTHETIC_DEMO');
  });
});
