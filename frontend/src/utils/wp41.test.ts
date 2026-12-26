import { describe, expect, it } from 'vitest';
import {
  OPPORTUNITY_STAGES,
  computeWeightedForecast,
  formatCrmMoney,
  validateContractDates,
} from '../services/crm';

describe('WP-41 CRM & Contracts helpers', () => {
  it('defines the full 6-stage opportunity pipeline', () => {
    expect(OPPORTUNITY_STAGES).toEqual([
      'IDENTIFIED',
      'QUALIFIED',
      'PROPOSAL',
      'NEGOTIATION',
      'WON',
      'LOST',
    ]);
  });

  it('computes weighted forecast strictly separately from raw contract value', () => {
    expect(computeWeightedForecast('100000.00', '35.50')).toBe(35500);
    expect(computeWeightedForecast('50000', '0')).toBe(0);
    expect(computeWeightedForecast('50000', '100')).toBe(50000);
    expect(computeWeightedForecast('invalid', '50')).toBe(0);
  });

  it('formats monetary values with explicit ISO currency codes', () => {
    expect(formatCrmMoney('25000.5000', 'AED')).toContain('AED');
    expect(formatCrmMoney('1000', 'USD')).toContain('USD');
  });

  it('validates contract start and end dates', () => {
    expect(validateContractDates('2026-01-01', '2026-12-31')).toBeNull();
    expect(validateContractDates('2026-12-31', '2026-01-01')).toMatch(/after start date/i);
    expect(validateContractDates('', '2026-01-01')).toMatch(/required/i);
  });
});
