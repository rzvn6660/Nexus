import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatCoaStatusLabel,
  formatOverviewMetrics,
} from './financialTruthfulness';

test('Real zero values display as zero rather than unavailable or fallback figures', () => {
  const res = formatOverviewMetrics({
    radarData: { overall_health_score: 0, overall_status: 'CRITICAL' },
    wcData: {
      net_working_capital: 0,
      dso_days: 0,
      dpo_days: 0,
      ar_past_due_balance: 0,
    },
    cashForecast: { ending_cash: 0 },
    currency: 'AED',
  });

  assert.equal(res.healthScoreDisplay, '0');
  assert.equal(res.healthStatusDisplay, 'CRITICAL');
  assert.equal(res.nwcDisplay, 'AED 0.00');
  assert.equal(res.dsoDisplay, '0.0d');
  assert.equal(res.dpoDisplay, '0.0d');
  assert.equal(res.endingCashDisplay, 'AED 0.00');
  assert.equal(res.arPastDueDisplay, 'AED 0.00');
});

test('Missing API data displays Unavailable / Data unavailable and never demo literals', () => {
  const res = formatOverviewMetrics({
    radarData: null,
    wcData: null,
    cashForecast: null,
    currency: 'AED',
  });

  assert.equal(res.healthScoreDisplay, 'Unavailable');
  assert.equal(res.healthStatusDisplay, 'Unavailable');
  assert.equal(res.nwcDisplay, 'Data unavailable');
  assert.equal(res.dsoDisplay, 'Unavailable');
  assert.equal(res.dpoDisplay, 'Unavailable');
  assert.equal(res.endingCashDisplay, 'Data unavailable');
  assert.equal(res.arPastDueDisplay, 'Data unavailable');

  const serialized = JSON.stringify(res);
  assert.doesNotMatch(serialized, /105,600|82\.50|HEALTHY|68,400/);
});

test('API failure on COA displays error state and never displays 0 accounts', () => {
  const label = formatCoaStatusLabel('error', 0, 'Authentication service temporarily unavailable.');
  assert.match(label, /Error/);
  assert.match(label, /Authentication service temporarily unavailable/);
  assert.doesNotMatch(label, /Existing COA Accounts: 0/);
});

test('COA loading state is clearly distinguishable from empty uninitialized COA', () => {
  const loadingLabel = formatCoaStatusLabel('loading', 0);
  const emptyLabel = formatCoaStatusLabel('loaded_empty', 0);

  assert.equal(loadingLabel, 'Existing COA Accounts: Loading...');
  assert.equal(emptyLabel, 'Existing COA Accounts: 0 (Uninitialized)');
  assert.notEqual(loadingLabel, emptyLabel);
});

test('Successfully loaded 38-account COA displays 38', () => {
  const loadedLabel = formatCoaStatusLabel('loaded', 38);
  assert.equal(loadedLabel, 'Existing COA Accounts: 38');
});
