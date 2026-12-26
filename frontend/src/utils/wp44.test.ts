import { describe, expect, it } from 'vitest';
import { computeLeaveRemaining, computeNetPayPreview, formatHrMoney } from '../services/hr';

describe('WP-44 HR & Payroll helpers', () => {
  it('calculates remaining leave balance accurately', () => {
    expect(computeLeaveRemaining(20, 3, 2, 5.5, 2)).toBe(17.5);
    expect(computeLeaveRemaining(10, 0, 0, 10, 0)).toBe(0);
  });

  it('computes deterministic gross and net pay preview without negative gross', () => {
    expect(computeNetPayPreview(15000, 2000, 500, 1000, 750)).toEqual({
      gross: 16500,
      net: 15750,
    });
    expect(computeNetPayPreview(1000, 0, 0, 2500, 100)).toEqual({
      gross: 0,
      net: -100,
    });
  });

  it('formats currency amounts cleanly', () => {
    expect(formatHrMoney('15750.5', 'AED')).toContain('AED');
    expect(formatHrMoney('bad', 'USD')).toBe('0.00 USD');
  });
});
