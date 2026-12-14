import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import { PaymentQueueAndAllocationPanel } from './PaymentQueueAndAllocationPanel';

test('FinanceIntelligenceService calls payment queue, allocation, and reject endpoints with rejection_reason', async () => {
  const calls: Array<{ url: string; method: string; body?: string }> = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({
      url: String(input),
      method: init?.method || 'GET',
      body: init?.body ? String(init.body) : undefined,
    });
    return new Response(JSON.stringify([]), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  try {
    await FinanceIntelligenceService.listInvoicePayments('biz_4d', {
      status: 'AWAITING_REVIEW',
      search: 'WIRE',
    });
    await FinanceIntelligenceService.allocateInvoicePayments('biz_4d', {
      total_amount: '100.00',
      payment_date: '2026-12-10',
      allocations: [{ invoice_id: 'inv_1', amount: '100.00' }],
    });
    await FinanceIntelligenceService.rejectInvoicePayment('biz_4d', 'pmt_1', 'Mismatch');
    await FinanceIntelligenceService.listBillPayments('biz_4d', { status: 'POSTED' });
    await FinanceIntelligenceService.allocateBillPayments('biz_4d', {
      total_amount: '50.00',
      payment_date: '2026-12-10',
      allocations: [{ bill_id: 'bill_1', amount: '50.00' }],
    });
    await FinanceIntelligenceService.rejectBillPayment('biz_4d', 'bp_1', 'Duplicate');
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.equal(calls[0].url, '/api/v1/finance/biz_4d/invoice-payments?status=AWAITING_REVIEW&search=WIRE');
  assert.equal(calls[1].method, 'POST');
  assert.equal(calls[1].url, '/api/v1/finance/biz_4d/invoice-payments/allocate-draft');
  assert.equal(calls[2].body, JSON.stringify({ rejection_reason: 'Mismatch' }));
  assert.equal(calls[3].url, '/api/v1/finance/biz_4d/bill-payments?status=POSTED');
  assert.equal(calls[4].url, '/api/v1/finance/biz_4d/bill-payments/allocate-draft');
  assert.equal(calls[5].body, JSON.stringify({ rejection_reason: 'Duplicate' }));
});

test('PaymentQueueAndAllocationPanel renders queue & multi-document allocation without manual payment ID input', () => {
  const html = renderToStaticMarkup(
    React.createElement(PaymentQueueAndAllocationPanel, {
      mode: 'receivables',
      businessId: 'biz_4d',
      openDocuments: [
        {
          id: 'inv_1',
          document_number: 'INV-1001',
          document_date: '2026-12-01',
          status: 'ISSUED',
          currency: 'AED',
          total_amount: '500.00',
          balance_due: '500.00',
        },
      ],
    })
  );

  assert.match(html, /data-testid="payment-queue-panel-receivables"/);
  assert.match(html, /data-testid="alloc-input-INV-1001"/);
  assert.match(html, /data-testid="queue-status-filter-receivables"/);
  assert.doesNotMatch(html, /Staged Payment ID/);
});
