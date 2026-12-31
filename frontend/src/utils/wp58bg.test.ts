import { describe, expect, it } from 'vitest';
import { resolveSelectedProduct } from '../services/procurement';

describe('WP-58BG procurement product selector & linkage', () => {
  const catalog = [
    { id: 101, sku: 'NEPO-SKU-001', name: 'Synthetic Widget A', active: true },
    { id: 102, sku: 'NEPO-SKU-002', name: 'Archived Widget', active: false },
  ];

  it('allows optional empty selection without error', () => {
    expect(resolveSelectedProduct('', catalog)).toEqual({ productId: null, product: null, error: null });
    expect(resolveSelectedProduct(null, catalog)).toEqual({ productId: null, product: null, error: null });
  });

  it('resolves exact product_id for an active tenant-scoped product', () => {
    const res = resolveSelectedProduct('101', catalog);
    expect(res.error).toBeNull();
    expect(res.productId).toBe(101);
    expect(res.product?.sku).toBe('NEPO-SKU-001');
  });

  it('rejects inactive, cross-tenant, or non-integer product selections', () => {
    expect(resolveSelectedProduct('102', catalog).error).toContain('not active');
    expect(resolveSelectedProduct('999', catalog).error).toContain('not active');
    expect(resolveSelectedProduct('abc', catalog).error).toContain('invalid');
    expect(resolveSelectedProduct('0', catalog).error).toContain('invalid');
  });

  it('handles empty catalog cleanly (allows unlinked, blocks stale IDs)', () => {
    expect(resolveSelectedProduct('', []).productId).toBeNull();
    expect(resolveSelectedProduct('101', []).error).toContain('not active');
  });

  it('fails closed when product catalog loading fails', () => {
    const res = resolveSelectedProduct('101', catalog, '500 Internal Server Error');
    expect(res.productId).toBeNull();
    expect(res.error).toContain('Product catalog unavailable');
  });
});
