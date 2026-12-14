import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import {
  GLFinancialStatementsWorkspace,
  formatStatementAmount,
  isBalanceSheetEmpty,
  isCashFlowEmpty,
  isIncomeStatementEmpty,
} from './GLFinancialStatementsWorkspace';

test('FinanceIntelligenceService calls all 4 GL statement endpoints with exact query params', async () => {
  const calls: string[] = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    calls.push(String(input));
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  try {
    await FinanceIntelligenceService.getGLIncomeStatement('biz_123', {
      start_date: '2026-01-01',
      end_date: '2026-06-30',
    });
    await FinanceIntelligenceService.getGLBalanceSheet('biz_123', {
      as_of_date: '2026-06-30',
    });
    await FinanceIntelligenceService.getGLCashFlowStatement('biz_123', {
      start_date: '2026-01-01',
      end_date: '2026-06-30',
    });
    await FinanceIntelligenceService.getGLTrialBalance('biz_123', {
      start_date: '2026-01-01',
      as_of_date: '2026-06-30',
    });
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.equal(calls.length, 4);
  assert.match(
    calls[0],
    /\/api\/v1\/finance\/biz_123\/statements\/income-statement\?start_date=2026-01-01&end_date=2026-06-30$/
  );
  assert.match(
    calls[1],
    /\/api\/v1\/finance\/biz_123\/statements\/balance-sheet\?as_of_date=2026-06-30$/
  );
  assert.match(
    calls[2],
    /\/api\/v1\/finance\/biz_123\/statements\/cash-flow\?start_date=2026-01-01&end_date=2026-06-30$/
  );
  assert.match(
    calls[3],
    /\/api\/v1\/finance\/biz_123\/trial-balance\?start_date=2026-01-01&as_of_date=2026-06-30$/
  );
});

test('GL statement empty-state and currency formatting helpers behave accurately', () => {
  assert.equal(
    isIncomeStatementEmpty({
      business_id: 'biz_1',
      report_name: 'Profit and Loss Statement (Income Statement)',
      currency: 'AED',
      period: { start_date: '2026-01-01', end_date: '2026-12-31' },
      primary: {
        gross_sales: '0.0000',
        discounts_allowed: '0.0000',
        returns_and_allowances: '0.0000',
        net_revenue: '0.0000',
        cogs: '0.0000',
        gross_profit: '0.0000',
        uncosted_inventory_hold_balance: '0.0000',
        cost_disclosure: 'Complete',
        operating_expenses: {},
        total_operating_expenses: '0.0000',
        ebitda: '0.0000',
        depreciation: '0.0000',
        operating_income_ebit: '0.0000',
        other_income: '0.0000',
        tax_expense: '0.0000',
        net_income: '0.0000',
      },
      comparative: null,
    }),
    true
  );

  assert.equal(
    isBalanceSheetEmpty({
      business_id: 'biz_1',
      report_name: 'Balance Sheet',
      as_of_date: '2026-12-31',
      currency: 'AED',
      is_balanced: true,
      balance_discrepancy: '0.0000',
      assets: {
        current_assets: {},
        total_current_assets: '0.0000',
        non_current_assets: {
          gross_fixed_assets: '0.0000',
          accumulated_depreciation: '0.0000',
          net_fixed_assets: '0.0000',
        },
        total_assets: '0.0000',
      },
      liabilities: {
        current_liabilities: {},
        total_current_assets: undefined as never,
        total_current_liabilities: '0.0000',
        non_current_liabilities: {},
        total_liabilities: '0.0000',
      } as any,
      equity: {
        contributed_capital: {},
        retained_earnings_historical: '0.0000',
        current_period_earnings: '0.0000',
        total_equity: '0.0000',
      },
      total_liabilities_and_equity: '0.0000',
    }),
    true
  );

  assert.equal(
    isCashFlowEmpty({
      business_id: 'biz_1',
      report_name: 'Statement of Cash Flows',
      currency: 'AED',
      period: { start_date: '2026-01-01', end_date: '2026-12-31' },
      primary: {
        cash_flows_from_operating_activities: {
          cash_receipts_from_operations: '0.0000',
          cash_paid_for_operations_and_suppliers: '0.0000',
          net_cash_from_operating_activities: '0.0000',
        },
        cash_flows_from_investing_activities: {
          capital_expenditures_and_asset_transactions: '0.0000',
          net_cash_from_investing_activities: '0.0000',
        },
        cash_flows_from_financing_activities: {
          owner_capital_drawings_and_borrowings: '0.0000',
          net_cash_from_financing_activities: '0.0000',
        },
        reconciliation: {
          net_change_in_cash: '0.0000',
          opening_cash_balance: '0.0000',
          ending_cash_balance: '0.0000',
        },
      },
      comparative: null,
    }),
    true
  );

  assert.match(formatStatementAmount('1250.50', 'AED'), /AED\s+1,250\.50/);
  assert.equal(formatStatementAmount(null, 'AED'), '—');
});

test('GLFinancialStatementsWorkspace requires explicit businessId and never falls back to pilot data', () => {
  const html = renderToStaticMarkup(
    React.createElement(GLFinancialStatementsWorkspace, {
      businessId: '',
      startDate: '2026-01-01',
      endDate: '2026-12-31',
    })
  );
  assert.match(html, /data-testid="gl-business-required"/);
  assert.match(html, /Active Business Selection Required/);
  assert.doesNotMatch(html, /biz-pilot-001/);
});

test('GLFinancialStatementsWorkspace renders all 4 report tabs and date controls when businessId is set', () => {
  const html = renderToStaticMarkup(
    React.createElement(GLFinancialStatementsWorkspace, {
      businessId: 'biz_test_01',
      startDate: '2026-01-01',
      endDate: '2026-12-31',
    })
  );
  assert.match(html, /data-testid="gl-statements-workspace"/);
  assert.match(html, /data-testid="gl-report-tab-income_statement"/);
  assert.match(html, /data-testid="gl-report-tab-balance_sheet"/);
  assert.match(html, /data-testid="gl-report-tab-cash_flow"/);
  assert.match(html, /data-testid="gl-report-tab-trial_balance"/);
  assert.match(html, /data-testid="gl-filter-start-date"/);
  assert.match(html, /data-testid="gl-filter-end-date"/);
  assert.match(html, /data-testid="gl-statements-refresh"/);
});
