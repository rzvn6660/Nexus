import { describe, expect, it } from 'vitest';
import {
  computeAvailableQty,
  formatQty,
  validateTransferReceipt,
  validateUomQty,
} from '../services/inventoryOps';

describe('WP-43 Multi-Warehouse Inventory helpers', () => {
  it('computes availability strictly excluding reserved, quarantined, damaged, and in-transit', () => {
    expect(computeAvailableQty('100.5000', '12.2500', '5.0000', '3.0000')).toBe(80.25);
    expect(computeAvailableQty(10, 10, 0, 0)).toBe(0);
    expect(computeAvailableQty('12.3750', '0', '0', '0')).toBe(12.375);
  });

  it('enforces UoM fractional precision rules', () => {
    const pcs = { code: 'PCS', allow_fractional: false, precision_decimals: 0 };
    const kg = { code: 'KG', allow_fractional: true, precision_decimals: 3 };
    expect(validateUomQty('10', pcs)).toBeNull();
    expect(validateUomQty('10.5', pcs)).toMatch(/does not permit fractional/);
    expect(validateUomQty('12.375', kg)).toBeNull();
    expect(validateUomQty('12.3755', kg)).toMatch(/at most 3 decimal/);
    expect(validateUomQty('0', kg)).toMatch(/strictly positive/);
  });

  it('validates transfer partial, damaged, missing, and over-receipt quantities', () => {
    expect(validateTransferReceipt('6', '1', '1', '10')).toBeNull();
    expect(validateTransferReceipt('8', '2', '2', '10')).toMatch(/exceeds outstanding/);
    expect(validateTransferReceipt('0', '0', '0', '5')).toMatch(/positive/);
    expect(validateTransferReceipt('-1', '0', '0', '5')).toMatch(/non-negative/);
  });

  it('formats decimal quantities without trailing junk', () => {
    expect(formatQty('12.3750')).toBe('12.375');
    expect(formatQty('42.0000')).toBe('42');
    expect(formatQty(null)).toBe('0');
  });
});
