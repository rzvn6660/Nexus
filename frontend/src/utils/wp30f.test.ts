import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { evaluateAccountingReadiness } from './accountingReadiness';
import {
  buildConvertPoToBillPayload,
  clearRowTaxPolicyRef,
  setRowTaxPolicyRef,
  validateBankReconAmount,
} from './financeNavigation';

const FULL_COA = ['1020', '1100', '1310', '2010', '2150', '2210', '2220', '3200'].map((code) => ({
  account_code: code,
  is_active: true,
}));

describe('WP-30F P2-02 — bank opening balance must not default to zero', () => {
  it('initializes sessOpenBal to empty string rather than 0 in R5AccountingWorkspace.tsx', () => {
    const src = readFileSync(
      resolve(process.cwd(), 'src/components/finance/R5AccountingWorkspace.tsx'),
      'utf8'
    );
    expect(src).toContain("const [sessOpenBal, setSessOpenBal] = useState<string>('');");
    expect(src).not.toContain("const [sessOpenBal, setSessOpenBal] = useState<string>('0');");
  });

  it('distinguishes blank, invalid, zero, and positive opening balance inputs', () => {
    expect(validateBankReconAmount('', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('   ', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('abc', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('NaN', 'Opening balance').valid).toBe(false);
    expect(validateBankReconAmount('0', 'Opening balance')).toEqual({ valid: true, value: 0 });
    expect(validateBankReconAmount('12500.75', 'Opening balance')).toEqual({
      valid: true,
      value: 12500.75,
    });
  });
});

describe('WP-30F P2-03 — accounting readiness approval state', () => {
  const baseFoundation = {
    coaAccounts: FULL_COA,
    bankAccounts: [{ is_active: true }],
    taxPolicies: [{ is_active: true }],
  };

  it('reports READY only when POSTED batch exists and no approvals remain pending', () => {
    const res = evaluateAccountingReadiness({
      ...baseFoundation,
      openingBalanceBatches: [{ status: 'POSTED' }],
    });
    expect(res.overallStatus).toBe('READY');
    expect(res.items.find((i) => i.id === 'WP24-01')?.status).toBe('COMPLETE');
    expect(res.items.find((i) => i.id === 'APPROVALS')?.status).toBe('COMPLETE');
  });

  it('blocks READY when SUBMITTED batch is pending', () => {
    const res = evaluateAccountingReadiness({
      ...baseFoundation,
      openingBalanceBatches: [{ status: 'SUBMITTED' }],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    expect(res.items.find((i) => i.id === 'WP24-01')?.status).toBe('PENDING_APPROVAL');
    expect(res.items.find((i) => i.id === 'APPROVALS')?.status).toBe('PENDING_APPROVAL');
  });

  it('blocks READY when POSTED and SUBMITTED batches coexist', () => {
    const res = evaluateAccountingReadiness({
      ...baseFoundation,
      openingBalanceBatches: [{ status: 'POSTED' }, { status: 'SUBMITTED' }],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    const wp2401 = res.items.find((i) => i.id === 'WP24-01');
    expect(wp2401?.status).toBe('PENDING_APPROVAL');
    expect(wp2401?.detail).toContain('1 opening-balance batch(es) posted');
    expect(wp2401?.detail).toContain('1 additional batch(es) await independent approval');
    expect(res.items.find((i) => i.id === 'APPROVALS')?.status).toBe('PENDING_APPROVAL');
  });

  it('blocks READY when only REJECTED batch exists and explains rejection', () => {
    const res = evaluateAccountingReadiness({
      ...baseFoundation,
      openingBalanceBatches: [{ status: 'REJECTED' }],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    const wp2401 = res.items.find((i) => i.id === 'WP24-01');
    expect(wp2401?.status).toBe('MISSING_EVIDENCE');
    expect(wp2401?.detail).toContain('rejected');
  });

  it('blocks READY when only DRAFT batch exists', () => {
    const res = evaluateAccountingReadiness({
      ...baseFoundation,
      openingBalanceBatches: [{ status: 'DRAFT' }],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    expect(res.items.find((i) => i.id === 'WP24-01')?.status).toBe('PENDING_APPROVAL');
  });

  it('blocks READY when no opening balance batches exist', () => {
    const res = evaluateAccountingReadiness({
      ...baseFoundation,
      openingBalanceBatches: [],
    });
    expect(res.overallStatus).toBe('BLOCKED');
    expect(res.items.find((i) => i.id === 'WP24-01')?.status).toBe('MISSING_EVIDENCE');
  });
});

describe('WP-30F P3-01 — PO tax-policy reference isolated per row', () => {
  it('keeps distinct tax policy references for two PO rows and clears only the converted row', () => {
    const poA = { id: 'po-a', po_number: 'PO-101', order_date: '2026-12-01' };
    const poB = { id: 'po-b', po_number: 'PO-102', order_date: '2026-12-02' };

    let refs: Record<string, string> = {};
    refs = setRowTaxPolicyRef(refs, poA.id, 'UAE-VAT-5');
    refs = setRowTaxPolicyRef(refs, poB.id, 'UAE-VAT-ZERO');

    expect(buildConvertPoToBillPayload(poA, refs).tax_policy_reference).toBe('UAE-VAT-5');
    expect(buildConvertPoToBillPayload(poB, refs).tax_policy_reference).toBe('UAE-VAT-ZERO');

    refs = clearRowTaxPolicyRef(refs, poA.id);
    expect(buildConvertPoToBillPayload(poA, refs).tax_policy_reference).toBeUndefined();
    expect(buildConvertPoToBillPayload(poB, refs).tax_policy_reference).toBe('UAE-VAT-ZERO');
  });
});
