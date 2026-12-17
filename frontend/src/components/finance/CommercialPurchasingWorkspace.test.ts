import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { CommercialPurchasingWorkspace } from './CommercialPurchasingWorkspace';

test('FinanceIntelligenceService calls WP-4E commercial, purchasing, and 3-way match endpoints', async () => {
  const calls: string[] = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push(`${init?.method || 'GET'} ${String(input)}`);
    return new Response(JSON.stringify([]), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  try {
    await FinanceIntelligenceService.listQuotations('biz_4e');
    await FinanceIntelligenceService.updateQuotation('biz_4e', 'qt_1', { notes: 'Updated draft' });
    await FinanceIntelligenceService.convertQuotationToSO('biz_4e', 'qt_1', { order_number: 'SO-1', order_date: '2026-12-01' });
    await FinanceIntelligenceService.convertSOToInvoice('biz_4e', 'so_1', { invoice_number: 'INV-1', invoice_date: '2026-12-01', due_date: '2026-12-31' });
    await FinanceIntelligenceService.createGoodsReceipt('biz_4e', 'po_1', { grn_number: 'GRN-1', receipt_date: '2026-12-02', lines: [] });
    await FinanceIntelligenceService.convertPOToBill('biz_4e', 'po_1', { bill_number: 'BILL-1', bill_date: '2026-12-02', due_date: '2026-12-31' });
    await FinanceIntelligenceService.evaluateThreeWayMatch('biz_4e', 'po_1', 'bill_1');
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.deepEqual(calls, [
    'GET /api/v1/commercial/biz_4e/quotations',
    'PATCH /api/v1/commercial/biz_4e/quotations/qt_1',
    'POST /api/v1/commercial/biz_4e/quotations/qt_1/convert-to-sales-order',
    'POST /api/v1/commercial/biz_4e/sales-orders/so_1/convert-to-invoice',
    'POST /api/v1/commercial/biz_4e/purchase-orders/po_1/goods-receipts',
    'POST /api/v1/commercial/biz_4e/purchase-orders/po_1/convert-to-bill',
    'GET /api/v1/commercial/biz_4e/three-way-match?purchase_order_id=po_1&vendor_bill_id=bill_1',
  ]);
});

test('CommercialPurchasingWorkspace requires explicit businessId and renders all 3 tabs when set', () => {
  const emptyHtml = renderToStaticMarkup(
    React.createElement(CommercialPurchasingWorkspace, { businessId: '' })
  );
  assert.match(emptyHtml, /data-testid="commercial-business-required"/);

  const activeHtml = renderToStaticMarkup(
    React.createElement(CommercialPurchasingWorkspace, { businessId: 'biz_4e_01' })
  );
  assert.match(activeHtml, /data-testid="commercial-workspace"/);
  assert.match(activeHtml, /data-testid="commercial-tab-sales"/);
  assert.match(activeHtml, /data-testid="commercial-tab-purchasing"/);
  assert.match(activeHtml, /data-testid="commercial-tab-three_way_match"/);
  assert.doesNotMatch(activeHtml, /data-testid="edit-quotation-form"/);
});
