import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { InvoiceManagementWorkspace } from './InvoiceManagementWorkspace';

test('FinanceIntelligenceService calls WP-15 invoice lifecycle endpoints', async () => {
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
    await FinanceIntelligenceService.listInvoicesFiltered('biz_15', { search: 'INV', status: 'DRAFT' });
    await FinanceIntelligenceService.getInvoice('biz_15', 'inv_1');
    await FinanceIntelligenceService.updateDraftInvoice('biz_15', 'inv_1', { notes: 'Updated' });
    await FinanceIntelligenceService.cancelDraftInvoice('biz_15', 'inv_1', 'Cancelled');
    await FinanceIntelligenceService.reverseIssuedInvoice('biz_15', 'inv_1', 'Reversed');
    await FinanceIntelligenceService.getCustomerStatement('biz_15', 10);
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.deepEqual(calls, [
    'GET /api/v1/finance/biz_15/invoices?search=INV&status=DRAFT',
    'GET /api/v1/finance/biz_15/invoices/inv_1',
    'PATCH /api/v1/finance/biz_15/invoices/inv_1',
    'POST /api/v1/finance/biz_15/invoices/inv_1/cancel',
    'POST /api/v1/finance/biz_15/invoices/inv_1/reverse',
    'GET /api/v1/finance/biz_15/customers/10/statement',
  ]);
});

test('InvoiceManagementWorkspace requires businessId and renders workspace when set', () => {
  const emptyHtml = renderToStaticMarkup(
    React.createElement(InvoiceManagementWorkspace, { businessId: '' })
  );
  assert.match(emptyHtml, /data-testid="invoice-business-required"/);

  const activeHtml = renderToStaticMarkup(
    React.createElement(InvoiceManagementWorkspace, { businessId: 'biz_15' })
  );
  assert.match(activeHtml, /data-testid="invoice-workspace"/);
  assert.match(activeHtml, /data-testid="create-invoice-btn"/);
});
