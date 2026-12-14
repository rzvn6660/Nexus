import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { MasterDataWorkspace } from './MasterDataWorkspace';

test('FinanceIntelligenceService calls Master Data CRUD endpoints with exact methods and paths', async () => {
  const requests: Array<{ url: string; method: string }> = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    requests.push({ url: String(input), method: init?.method || 'GET' });
    return new Response(JSON.stringify({ id: 1 }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  try {
    await FinanceIntelligenceService.getCustomerDetail('biz_4c', 12);
    await FinanceIntelligenceService.createCustomer('biz_4c', { customer_code: 'C1', name: 'Acme', email: 'a@b.c' });
    await FinanceIntelligenceService.updateCustomer('biz_4c', 12, { name: 'Acme Updated' });
    await FinanceIntelligenceService.listProducts('biz_4c', 'retainer', true);
    await FinanceIntelligenceService.createProduct('biz_4c', { sku: 'S1', name: 'Svc', category: 'Service', selling_price: '100' });
    await FinanceIntelligenceService.updateProduct('biz_4c', 5, { active: false });
    await FinanceIntelligenceService.updateSupplier('biz_4c', 'sup_1', { is_active: false });
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.deepEqual(
    requests.map((r) => `${r.method} ${r.url}`),
    [
      'GET /api/v1/finance/biz_4c/customers/12',
      'POST /api/v1/finance/biz_4c/customers',
      'PATCH /api/v1/finance/biz_4c/customers/12',
      'GET /api/v1/finance/biz_4c/products?search=retainer&include_inactive=true',
      'POST /api/v1/finance/biz_4c/products',
      'PATCH /api/v1/finance/biz_4c/products/5',
      'PATCH /api/v1/finance/biz_4c/suppliers/sup_1',
    ]
  );
});

test('MasterDataWorkspace requires explicit businessId and renders tabs when businessId is set', () => {
  const emptyHtml = renderToStaticMarkup(
    React.createElement(MasterDataWorkspace, { businessId: '' })
  );
  assert.match(emptyHtml, /data-testid="master-data-business-required"/);

  const activeHtml = renderToStaticMarkup(
    React.createElement(MasterDataWorkspace, { businessId: 'biz_4c_01' })
  );
  assert.match(activeHtml, /data-testid="master-data-workspace"/);
  assert.match(activeHtml, /data-testid="master-tab-customers"/);
  assert.match(activeHtml, /data-testid="master-tab-products"/);
  assert.match(activeHtml, /data-testid="master-tab-suppliers"/);
});
