import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { getActiveBusinessId, requireActiveBusinessId } from './activeBusiness';
import { MerchantOnboardingService } from '../services/merchantOnboarding';
import { downloadPulseReportPdf } from '../services/pulse';
import { OverviewPage } from '../pages/OverviewPage';
import { ConnectorsPage } from '../pages/ConnectorsPage';
import { FinanceBrainPage } from '../pages/FinanceBrainPage';

function installMockStorage(initial: Record<string, string> = {}) {
  const store = new Map<string, string>(Object.entries(initial));
  const mockStorage = {
    getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
    setItem: (k: string, v: string) => {
      store.set(k, String(v));
    },
    removeItem: (k: string) => {
      store.delete(k);
    },
    clear: () => {
      store.clear();
    },
    key: (i: number) => Array.from(store.keys())[i] ?? null,
    get length() {
      return store.size;
    },
  };
  (globalThis as any).window = { localStorage: mockStorage, location: { search: '' } };
  (globalThis as any).localStorage = mockStorage;
  return mockStorage;
}

test('No selected business returns empty ID, throws on require, and never falls back to pilot/demo IDs', () => {
  installMockStorage({ nexus_active_business_id: 'biz-pilot-001' });

  assert.equal(getActiveBusinessId(), '');
  assert.equal(getActiveBusinessId('   '), '');
  assert.throws(() => requireActiveBusinessId(), /No active business selected/);

  const overviewHtml = renderToStaticMarkup(
    React.createElement(OverviewPage, { onNavigate: () => {}, onAskQuery: () => {} })
  );
  assert.match(overviewHtml, /data-testid="overview-business-required"/);
  assert.doesNotMatch(overviewHtml, /biz-pilot-001/);

  const connectorsHtml = renderToStaticMarkup(
    React.createElement(ConnectorsPage, { onNavigate: () => {} })
  );
  assert.match(connectorsHtml, /data-testid="connectors-business-required"/);
  assert.doesNotMatch(connectorsHtml, /ab044b1a-835a-4a38-bf45-62fe38624151/);

  const financeHtml = renderToStaticMarkup(
    React.createElement(FinanceBrainPage, { onNavigate: () => {} })
  );
  assert.match(financeHtml, /data-testid="finance-business-required-banner"/);
  assert.doesNotMatch(financeHtml, /biz-pilot-001/);
});

test('Valid business selection and business switch resolve exact ID cleanly', () => {
  const storage = installMockStorage({ nexus_business_id: 'biz_alpha_01' });
  assert.equal(getActiveBusinessId(), 'biz_alpha_01');
  assert.equal(requireActiveBusinessId(), 'biz_alpha_01');

  // Switching business updates active ID immediately
  storage.setItem('nexus_business_id', 'biz_beta_02');
  assert.equal(getActiveBusinessId(), 'biz_beta_02');

  // Explicit prop overrides localStorage
  assert.equal(getActiveBusinessId('biz_explicit_03'), 'biz_explicit_03');

  // Clearing storage simulates refresh/logout without selection
  storage.removeItem('nexus_business_id');
  assert.equal(getActiveBusinessId(), '');
});

test('Business-scoped service actions fail fast without firing API calls when no business is selected', async () => {
  installMockStorage({});
  let fetchCalled = 0;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async () => {
    fetchCalled += 1;
    return new Response('{}', { status: 200 });
  }) as typeof fetch;

  try {
    await assert.rejects(
      () => MerchantOnboardingService.signAuthorizationChallenge('batch_1', 'sig_1'),
      /No active business selected/
    );
    await assert.rejects(
      () => downloadPulseReportPdf('rep_1'),
      /No active business selected/
    );
    assert.equal(fetchCalled, 0);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
