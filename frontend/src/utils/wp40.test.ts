import { describe, expect, it } from 'vitest';
import {
  formatMoneyWithCurrency,
  formatRatePercent,
  validateEquityTxInput,
  validateLoanFormInput,
} from '../services/loansAndEquity';
import { findCategoryForTab } from './financeNavigation';

describe('WP-40 Loans & Equity helpers and validation', () => {
  it('routes loans_equity tab to daily_operations', () => {
    expect(findCategoryForTab('loans_equity')).toBe('daily_operations');
  });

  it('formats currency values and interest rates cleanly without blending', () => {
    expect(formatMoneyWithCurrency('12500.5000', 'AED')).toContain('AED');
    expect(formatRatePercent('0.065000')).toBe('6.50%');
    expect(formatRatePercent('0')).toBe('0.00%');
  });

  it('validates loan facility inputs strictly', () => {
    expect(
      validateLoanFormInput({
        facilityCode: 'LN-01',
        lenderName: 'Synthetic Bank',
        principal: '100000',
        annualRatePercent: '6.5',
        termMonths: '12',
      })
    ).toBeNull();
    expect(
      validateLoanFormInput({
        facilityCode: '',
        lenderName: 'Bank',
        principal: '100',
        annualRatePercent: '5',
        termMonths: '12',
      })
    ).toMatch(/code/i);
    expect(
      validateLoanFormInput({
        facilityCode: 'LN-01',
        lenderName: 'Bank',
        principal: '0',
        annualRatePercent: '5',
        termMonths: '12',
      })
    ).toMatch(/positive/i);
    expect(
      validateLoanFormInput({
        facilityCode: 'LN-01',
        lenderName: 'Bank',
        principal: '100',
        annualRatePercent: '150',
        termMonths: '12',
      })
    ).toMatch(/0% and 100%/i);
  });

  it('validates equity transaction inputs including distinct share transfer counterparty', () => {
    expect(
      validateEquityTxInput({
        stakeholderId: 'a',
        txType: 'SHARE_TRANSFER',
        counterpartyId: 'a',
        shareCount: '10',
        amount: '0',
      })
    ).toMatch(/different/i);
    expect(
      validateEquityTxInput({
        stakeholderId: 'a',
        txType: 'SHARE_TRANSFER',
        counterpartyId: 'b',
        shareCount: '10',
        amount: '0',
      })
    ).toBeNull();
    expect(
      validateEquityTxInput({
        stakeholderId: 'a',
        txType: 'CAPITAL_CONTRIBUTION',
        counterpartyId: '',
        shareCount: '0',
        amount: '0',
      })
    ).toMatch(/positive/i);
  });
});
