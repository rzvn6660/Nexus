import test from 'node:test';
import assert from 'node:assert/strict';
import { FinanceIntelligenceService } from '../services/financeIntelligence';

test('WP-16 FinanceIntelligenceService exposes credit notes, advances, prepayments, and bank recon endpoints', () => {
  const expectedMethods = [
    'listCreditNotes',
    'getCreditNoteDetail',
    'createCreditNote',
    'updateCreditNote',
    'issueCreditNote',
    'cancelCreditNote',
    'applyCreditNote',
    'reverseCreditNote',
    'listCustomerAdvances',
    'getCustomerAdvanceDetail',
    'createCustomerAdvance',
    'approveCustomerAdvance',
    'applyCustomerAdvance',
    'refundCustomerAdvance',
    'cancelCustomerAdvance',
    'listVendorPrepayments',
    'getVendorPrepaymentDetail',
    'createVendorPrepayment',
    'approveVendorPrepayment',
    'applyVendorPrepayment',
    'refundVendorPrepayment',
    'cancelVendorPrepayment',
    'getSupplierStatement',
    'matchBankTransactionMulti',
    'excludeBankTransaction',
    'listBankReconciliationSessions',
    'createBankReconciliationSession',
    'submitBankReconciliationSession',
    'approveBankReconciliationSession',
    'rejectBankReconciliationSession',
    'listBankAuditEvents',
  ] as const;

  for (const method of expectedMethods) {
    assert.equal(typeof FinanceIntelligenceService[method], 'function', `Missing method: ${method}`);
  }
});
