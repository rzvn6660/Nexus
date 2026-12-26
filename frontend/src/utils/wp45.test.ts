import { describe, expect, it } from 'vitest';
import { computeBudgetVariance, computeWeightedProgress, formatPrjMoney } from '../services/projects';

describe('WP-45 Projects & Cost Control helpers', () => {
  it('computes honest weighted task progress and returns 0 when no work is done', () => {
    expect(computeWeightedProgress([])).toBe(0);
    expect(computeWeightedProgress([{ estimated_hours: 10, progress_pct: 0 }])).toBe(0);
    expect(
      computeWeightedProgress([
        { estimated_hours: 30, progress_pct: 100, status: 'DONE' },
        { estimated_hours: 10, progress_pct: 0, status: 'TODO' },
        { estimated_hours: 20, progress_pct: 100, status: 'CANCELLED' },
      ]),
    ).toBe(75);
  });

  it('computes budget variance and utilization cleanly', () => {
    expect(computeBudgetVariance(100000, 82500)).toEqual({
      variance: 17500,
      utilizationPct: 82.5,
    });
    expect(computeBudgetVariance(0, 500)).toEqual({
      variance: -500,
      utilizationPct: 0,
    });
  });

  it('formats currency values explicitly', () => {
    expect(formatPrjMoney('17500.5', 'AED')).toContain('AED');
    expect(formatPrjMoney('invalid', 'USD')).toBe('0.00 USD');
  });
});
