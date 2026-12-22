import { describe, expect, it } from 'vitest';
import {
  evaluateAccountingReadiness,
  formatNullableMetric,
  formatSanitizedTabError,
} from './accountingReadiness';

const FULL_COA = ['1020', '1100', '1310', '2010', '2150', '2210', '2220', '3200'].map((code) => ({
  account_code: code,
  is_active: true,
}));

describe('evaluateAccountingReadiness', () => {
  it('reports BLOCKED with WP24-01..03 missing for unactivated internal pilot baseline', () => {
    const res = evaluateAccountingReadiness({
      coaAccounts: FULL_COA,
      bankAccounts: [],
      taxPolicies: [],
      openingBalanceBatches: [],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    expect(res.headline).toBe('NOT READY — ACCOUNTING ACTIVATION BLOCKED');
    const byId = Object.fromEntries(res.items.map((i) => [i.id, i]));
    expect(byId.COA.status).toBe('COMPLETE');
    expect(byId['WP24-01'].status).toBe('MISSING_EVIDENCE');
    expect(byId['WP24-02'].status).toBe('MISSING_EVIDENCE');
    expect(byId['WP24-03'].status).toBe('MISSING_EVIDENCE');
    expect(byId['WP24-01'].detail).toContain('not zero');
    expect(byId['WP24-02'].detail).toContain('not zero');
  });

  it('reports PENDING_APPROVAL when an OB batch is awaiting checker approval', () => {
    const res = evaluateAccountingReadiness({
      coaAccounts: FULL_COA,
      bankAccounts: [{ is_active: true }],
      taxPolicies: [{ is_active: true }],
      openingBalanceBatches: [{ status: 'SUBMITTED' }],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    const ob = res.items.find((i) => i.id === 'WP24-01');
    const ap = res.items.find((i) => i.id === 'APPROVALS');
    expect(ob?.status).toBe('PENDING_APPROVAL');
    expect(ap?.status).toBe('PENDING_APPROVAL');
  });

  it('reports READY only when all foundation items are complete with posted OB', () => {
    const res = evaluateAccountingReadiness({
      coaAccounts: FULL_COA,
      bankAccounts: [{ is_active: true }],
      taxPolicies: [{ is_active: true }],
      openingBalanceBatches: [{ status: 'POSTED' }],
    });
    expect(res.overallStatus).toBe('READY');
    expect(res.items.every((i) => i.status === 'COMPLETE')).toBe(true);
  });

  it('never reports false READY when API fetch fails', () => {
    const res = evaluateAccountingReadiness({
      coaAccounts: FULL_COA,
      bankAccounts: [{ is_active: true }],
      taxPolicies: [{ is_active: true }],
      openingBalanceBatches: [{ status: 'POSTED' }],
      fetchError: 'Network error',
    });
    expect(res.overallStatus).toBe('UNAVAILABLE');
    expect(res.headline).toBe('ACCOUNTING READINESS UNAVAILABLE');
  });
});

describe('formatNullableMetric & formatSanitizedTabError', () => {
  it('preserves genuine zero and renders null/undefined as Unavailable', () => {
    expect(formatNullableMetric(0)).toBe('0.00');
    expect(formatNullableMetric('0.0000')).toBe('0.00');
    expect(formatNullableMetric(null)).toBe('Unavailable');
    expect(formatNullableMetric(undefined)).toBe('Unavailable');
    expect(formatNullableMetric('')).toBe('Unavailable');
  });

  it('sanitizes tracebacks and multiline technical details', () => {
    expect(formatSanitizedTabError('forecast actual', 'Traceback (most recent call last):\n...')).toBe(
      'Unable to load forecast actual. The backend did not return data for this module.'
    );
    expect(formatSanitizedTabError('forecast actual', 'Permission denied')).toBe(
      'Unable to load forecast actual. Permission denied'
    );
  });
});
