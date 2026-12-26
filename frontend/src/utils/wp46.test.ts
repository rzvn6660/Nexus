import { describe, expect, it } from 'vitest';
import { formatBiDelta, formatBiValue, hasPayrollAccess } from '../services/executiveBi';

describe('WP-46 Executive BI helpers', () => {
  it('never fabricates zero for null or unavailable metrics', () => {
    expect(formatBiValue(null, 'AED')).toBe('Unavailable');
    expect(formatBiValue(undefined, 'COUNT')).toBe('Unavailable');
    expect(formatBiValue('', 'PERCENT')).toBe('Unavailable');
  });

  it('formats currency, percentage, count, and inventory units cleanly', () => {
    expect(formatBiValue('12500.5', 'AED')).toContain('AED');
    expect(formatBiValue('75.25', 'PERCENT')).toBe('75.25%');
    expect(formatBiValue('42', 'EMPLOYEES')).toBe('42');
    expect(formatBiValue('11.375', 'UNITS')).toBe('11.375');
  });

  it('formats comparison deltas honestly when prior period is missing', () => {
    expect(formatBiDelta(null, null)).toBe('No prior period');
    expect(formatBiDelta('500', '25')).toBe('+500.00 (+25.00%)');
    expect(formatBiDelta('-100', '-10')).toBe('-100.00 (-10.00%)');
    expect(formatBiDelta('200', null)).toBe('+200.00 (n/a %)');
  });

  it('restricts payroll visibility strictly to owner and admin roles', () => {
    expect(hasPayrollAccess('owner')).toBe(true);
    expect(hasPayrollAccess('ADMIN')).toBe(true);
    expect(hasPayrollAccess('maker')).toBe(false);
    expect(hasPayrollAccess('viewer')).toBe(false);
    expect(hasPayrollAccess('member')).toBe(false);
    expect(hasPayrollAccess(null)).toBe(false);
  });
});
