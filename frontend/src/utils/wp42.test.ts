import { describe, expect, it } from 'vitest';
import { formatProcMoney, maskBankDisplay, validateReceiptQty } from '../services/procurement';

describe('WP-42 Procurement helpers', () => {
  it('masks banking references strictly to last 4 digits', () => {
    expect(maskBankDisplay('9876')).toBe('•••• 9876');
    expect(maskBankDisplay(null)).toBe('—');
  });

  it('rejects zero, negative, and over-receipt quantities', () => {
    expect(validateReceiptQty('0', '10')).toMatch(/positive/i);
    expect(validateReceiptQty('-2', '10')).toMatch(/positive/i);
    expect(validateReceiptQty('11', '10')).toMatch(/over-receipt/i);
    expect(validateReceiptQty('6', '10')).toBeNull();
  });

  it('formats amounts with explicit ISO currency codes', () => {
    expect(formatProcMoney('12500.5', 'AED')).toContain('AED');
    expect(formatProcMoney('bad', 'USD')).toBe('0.00 USD');
  });
});
