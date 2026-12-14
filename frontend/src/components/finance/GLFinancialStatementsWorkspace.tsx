import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Calendar,
  CheckCircle2,
  FileSpreadsheet,
  Landmark,
  RefreshCw,
  Scale,
  TrendingUp,
} from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import {
  GLBalanceSheetResponse,
  GLCashFlowResponse,
  GLIncomeStatementMetrics,
  GLIncomeStatementResponse,
  GLTrialBalanceResponse,
} from '../../types/financeIntelligence';
import { formatCurrency, getGlobalCurrencyCode } from '../../utils/formatters';

export type GLReportTab =
  | 'income_statement'
  | 'balance_sheet'
  | 'cash_flow'
  | 'trial_balance';

interface GLFinancialStatementsWorkspaceProps {
  businessId: string;
  startDate: string;
  endDate: string;
  initialReport?: GLReportTab;
}

function parseNumeric(val: string | number | null | undefined): number | null {
  if (val === null || val === undefined || val === '') return null;
  const num = typeof val === 'number' ? val : Number(val);
  return Number.isFinite(num) ? num : null;
}

export function formatStatementAmount(
  val: string | number | null | undefined,
  currencyCode?: string
): string {
  const num = parseNumeric(val);
  if (num === null) return '—';
  const code = (currencyCode || getGlobalCurrencyCode() || 'AED').toUpperCase();
  const symbol = code === 'USD' ? '$' : code === 'EUR' ? '€' : code === 'GBP' ? '£' : `${code} `;
  return formatCurrency(num, false, symbol);
}

export function isIncomeStatementEmpty(data: GLIncomeStatementResponse | null): boolean {
  if (!data?.primary) return false;
  const p = data.primary;
  const keys: Array<keyof GLIncomeStatementMetrics> = [
    'gross_sales',
    'discounts_allowed',
    'returns_and_allowances',
    'net_revenue',
    'cogs',
    'gross_profit',
    'total_operating_expenses',
    'other_income',
    'tax_expense',
    'net_income',
  ];
  const allZeroMain = keys.every((k) => (parseNumeric(p[k] as string) ?? 0) === 0);
  const noOpex = Object.keys(p.operating_expenses || {}).length === 0;
  return allZeroMain && noOpex;
}

export function isBalanceSheetEmpty(data: GLBalanceSheetResponse | null): boolean {
  if (!data) return false;
  const noCurrAssets = Object.keys(data.assets.current_assets || {}).length === 0;
  const noCurrLiab = Object.keys(data.liabilities.current_liabilities || {}).length === 0;
  const noLtLiab = Object.keys(data.liabilities.non_current_liabilities || {}).length === 0;
  const noCap = Object.keys(data.equity.contributed_capital || {}).length === 0;
  return (
    noCurrAssets &&
    noCurrLiab &&
    noLtLiab &&
    noCap &&
    (parseNumeric(data.assets.total_assets) ?? 0) === 0 &&
    (parseNumeric(data.liabilities.total_liabilities) ?? 0) === 0 &&
    (parseNumeric(data.equity.total_equity) ?? 0) === 0
  );
}

export function isCashFlowEmpty(data: GLCashFlowResponse | null): boolean {
  if (!data?.primary) return false;
  const p = data.primary;
  return (
    (parseNumeric(p.cash_flows_from_operating_activities.cash_receipts_from_operations) ?? 0) === 0 &&
    (parseNumeric(p.cash_flows_from_operating_activities.cash_paid_for_operations_and_suppliers) ?? 0) === 0 &&
    (parseNumeric(p.cash_flows_from_investing_activities.net_cash_from_investing_activities) ?? 0) === 0 &&
    (parseNumeric(p.cash_flows_from_financing_activities.net_cash_from_financing_activities) ?? 0) === 0 &&
    (parseNumeric(p.reconciliation.opening_cash_balance) ?? 0) === 0 &&
    (parseNumeric(p.reconciliation.ending_cash_balance) ?? 0) === 0
  );
}

const REPORT_TABS: Array<{ id: GLReportTab; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'income_statement', label: 'Income Statement', icon: TrendingUp },
  { id: 'balance_sheet', label: 'Balance Sheet', icon: Landmark },
  { id: 'cash_flow', label: 'Cash Flow Statement', icon: FileSpreadsheet },
  { id: 'trial_balance', label: 'Trial Balance', icon: BookOpen },
];

export const GLFinancialStatementsWorkspace: React.FC<GLFinancialStatementsWorkspaceProps> = ({
  businessId,
  startDate: initialStartDate,
  endDate: initialEndDate,
  initialReport = 'income_statement',
}) => {
  const [activeReport, setActiveReport] = useState<GLReportTab>(initialReport);
  const [filterStartDate, setFilterStartDate] = useState<string>(initialStartDate);
  const [filterEndDate, setFilterEndDate] = useState<string>(initialEndDate);
  const [tbUseStartDate, setTbUseStartDate] = useState<boolean>(false);

  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [incomeStatement, setIncomeStatement] = useState<GLIncomeStatementResponse | null>(null);
  const [balanceSheet, setBalanceSheet] = useState<GLBalanceSheetResponse | null>(null);
  const [cashFlow, setCashFlow] = useState<GLCashFlowResponse | null>(null);
  const [trialBalance, setTrialBalance] = useState<GLTrialBalanceResponse | null>(null);

  useEffect(() => {
    setActiveReport(initialReport);
  }, [initialReport]);

  useEffect(() => {
    setFilterStartDate(initialStartDate);
    setFilterEndDate(initialEndDate);
  }, [initialStartDate, initialEndDate]);

  const fetchActiveReport = useCallback(async () => {
    if (!businessId) {
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      if (activeReport === 'income_statement') {
        const res = await FinanceIntelligenceService.getGLIncomeStatement(businessId, {
          start_date: filterStartDate,
          end_date: filterEndDate,
        });
        setIncomeStatement(res);
      } else if (activeReport === 'balance_sheet') {
        const res = await FinanceIntelligenceService.getGLBalanceSheet(businessId, {
          as_of_date: filterEndDate,
        });
        setBalanceSheet(res);
      } else if (activeReport === 'cash_flow') {
        const res = await FinanceIntelligenceService.getGLCashFlowStatement(businessId, {
          start_date: filterStartDate,
          end_date: filterEndDate,
        });
        setCashFlow(res);
      } else if (activeReport === 'trial_balance') {
        const res = await FinanceIntelligenceService.getGLTrialBalance(businessId, {
          start_date: tbUseStartDate ? filterStartDate : undefined,
          as_of_date: filterEndDate,
        });
        setTrialBalance(res);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load GL financial statement.');
    } finally {
      setLoading(false);
    }
  }, [businessId, activeReport, filterStartDate, filterEndDate, tbUseStartDate]);

  useEffect(() => {
    fetchActiveReport();
  }, [fetchActiveReport]);

  if (!businessId) {
    return (
      <div
        data-testid="gl-business-required"
        className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 flex items-start gap-3"
      >
        <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <h3 className="text-sm font-semibold text-amber-100">Active Business Selection Required</h3>
          <p className="text-xs text-amber-200/80 mt-1">
            No active business workspace is selected. Select or onboard a business before viewing General Ledger
            financial statements. NEXUS will never substitute pilot or demo ledger data.
          </p>
        </div>
      </div>
    );
  }

  const activeCurrency =
    (activeReport === 'income_statement' && incomeStatement?.currency) ||
    (activeReport === 'balance_sheet' && balanceSheet?.currency) ||
    (activeReport === 'cash_flow' && cashFlow?.currency) ||
    (activeReport === 'trial_balance' && trialBalance?.currency) ||
    getGlobalCurrencyCode() ||
    'AED';

  const renderEmptyNotice = (title: string, subtitle: string) => (
    <div
      data-testid="gl-empty-state"
      className="p-6 rounded-xl bg-surface-elevated/20 border border-surface-elevated text-center space-y-1.5"
    >
      <p className="text-sm font-medium text-slate-200">{title}</p>
      <p className="text-xs text-slate-400">{subtitle}</p>
    </div>
  );

  return (
    <div className="space-y-5" data-testid="gl-statements-workspace">
      {/* Header & Controls */}
      <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
            <Scale className="w-4 h-4 text-cyan-400" />
            GL-Backed Financial Statements
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/20">
              Posted General Ledger
            </span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Formal statutory statements computed directly from posted journal lines (separate from FP&amp;A projections).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {(activeReport === 'income_statement' ||
            activeReport === 'cash_flow' ||
            (activeReport === 'trial_balance' && tbUseStartDate)) && (
            <label className="flex items-center gap-1.5 bg-surface-elevated/40 border border-surface-elevated rounded-lg px-2.5 py-1.5 text-xs text-slate-300">
              <Calendar className="w-3.5 h-3.5 text-slate-400" />
              <span className="text-slate-400">From</span>
              <input
                type="date"
                aria-label="Statement start date"
                data-testid="gl-filter-start-date"
                value={filterStartDate}
                onChange={(e) => setFilterStartDate(e.target.value)}
                className="bg-transparent border-none text-slate-200 focus:outline-none text-xs"
              />
            </label>
          )}

          <label className="flex items-center gap-1.5 bg-surface-elevated/40 border border-surface-elevated rounded-lg px-2.5 py-1.5 text-xs text-slate-300">
            <Calendar className="w-3.5 h-3.5 text-slate-400" />
            <span className="text-slate-400">
              {activeReport === 'balance_sheet' || activeReport === 'trial_balance' ? 'As of' : 'To'}
            </span>
            <input
              type="date"
              aria-label="Statement end or as-of date"
              data-testid="gl-filter-end-date"
              value={filterEndDate}
              onChange={(e) => setFilterEndDate(e.target.value)}
              className="bg-transparent border-none text-slate-200 focus:outline-none text-xs"
            />
          </label>

          {activeReport === 'trial_balance' && (
            <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer select-none px-2 py-1 rounded border border-surface-elevated bg-surface-elevated/20">
              <input
                type="checkbox"
                checked={tbUseStartDate}
                onChange={(e) => setTbUseStartDate(e.target.checked)}
                className="rounded border-slate-600"
              />
              Period range
            </label>
          )}

          <button
            type="button"
            data-testid="gl-statements-refresh"
            onClick={() => fetchActiveReport()}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-white rounded-lg text-xs font-medium transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Report Selector Sub-Tabs */}
      <div className="flex flex-wrap gap-2">
        {REPORT_TABS.map((rt) => {
          const Icon = rt.icon;
          const isActive = activeReport === rt.id;
          return (
            <button
              key={rt.id}
              type="button"
              data-testid={`gl-report-tab-${rt.id}`}
              onClick={() => setActiveReport(rt.id)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium border transition-colors ${
                isActive
                  ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                  : 'bg-surface border-surface-elevated text-slate-400 hover:text-slate-200'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {rt.label}
            </button>
          );
        })}
      </div>

      {/* Error State */}
      {error && (
        <div
          data-testid="gl-error-state"
          className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-center justify-between gap-4"
        >
          <div className="flex items-center gap-2.5 text-rose-200 text-xs">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => fetchActiveReport()}
            className="px-3 py-1 rounded bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium shrink-0"
          >
            Retry
          </button>
        </div>
      )}

      {/* Loading State */}
      {loading && (
        <div
          data-testid="gl-loading-state"
          className="p-8 rounded-xl bg-surface border border-surface-elevated text-center text-xs text-slate-400"
        >
          Loading General Ledger report...
        </div>
      )}

      {/* 1. INCOME STATEMENT */}
      {!loading && !error && activeReport === 'income_statement' && incomeStatement && (
        <div className="space-y-4" data-testid="gl-income-statement-panel">
          {incomeStatement.primary.cost_disclosure && incomeStatement.primary.cost_disclosure !== 'Complete' && (
            <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
              <span>{incomeStatement.primary.cost_disclosure}</span>
            </div>
          )}

          {isIncomeStatementEmpty(incomeStatement) ? (
            renderEmptyNotice(
              'No posted Income Statement activity for this period',
              `No posted revenue or expense journal entries were found between ${filterStartDate} and ${filterEndDate}.`
            )
          ) : (
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Income Statement Line</th>
                    <th className="py-2.5 text-right">Amount ({activeCurrency})</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                  <tr>
                    <td className="py-2">Gross Sales</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.gross_sales, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Less: Discounts Allowed</td>
                    <td className="py-2 text-right font-mono text-amber-300">{formatStatementAmount(incomeStatement.primary.discounts_allowed, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Less: Returns &amp; Allowances</td>
                    <td className="py-2 text-right font-mono text-amber-300">{formatStatementAmount(incomeStatement.primary.returns_and_allowances, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-surface-elevated/20 font-semibold">
                    <td className="py-2.5 text-cyan-300">Net Revenue</td>
                    <td className="py-2.5 text-right font-mono text-cyan-300">{formatStatementAmount(incomeStatement.primary.net_revenue, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Cost of Goods Sold (COGS)</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.cogs, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-surface-elevated/20 font-semibold">
                    <td className="py-2.5 text-slate-100">Gross Profit</td>
                    <td className="py-2.5 text-right font-mono">{formatStatementAmount(incomeStatement.primary.gross_profit, activeCurrency)}</td>
                  </tr>
                  {Object.entries(incomeStatement.primary.operating_expenses || {}).map(([name, val]) => (
                    <tr key={name}>
                      <td className="py-2 pl-4 text-slate-300">{name}</td>
                      <td className="py-2 text-right font-mono text-slate-300">{formatStatementAmount(val, activeCurrency)}</td>
                    </tr>
                  ))}
                  <tr className="font-medium">
                    <td className="py-2 text-slate-200">Total Operating Expenses</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.total_operating_expenses, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-surface-elevated/20 font-semibold">
                    <td className="py-2.5">EBITDA</td>
                    <td className="py-2.5 text-right font-mono">{formatStatementAmount(incomeStatement.primary.ebitda, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Depreciation</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.depreciation, activeCurrency)}</td>
                  </tr>
                  <tr className="font-medium">
                    <td className="py-2">Operating Income (EBIT)</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.operating_income_ebit, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Other Income</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.other_income, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Tax Expense</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(incomeStatement.primary.tax_expense, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-emerald-500/10 font-bold text-emerald-300">
                    <td className="py-3">Net Income</td>
                    <td className="py-3 text-right font-mono">{formatStatementAmount(incomeStatement.primary.net_income, activeCurrency)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* 2. BALANCE SHEET */}
      {!loading && !error && activeReport === 'balance_sheet' && balanceSheet && (
        <div className="space-y-4" data-testid="gl-balance-sheet-panel">
          <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-lg bg-surface border border-surface-elevated text-xs">
            <span className="text-slate-300">
              {balanceSheet.report_name} · As of <span className="font-mono text-slate-100">{balanceSheet.as_of_date}</span>
            </span>
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-mono border ${
                balanceSheet.is_balanced
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                  : 'bg-rose-500/10 text-rose-300 border-rose-500/30'
              }`}
            >
              {balanceSheet.is_balanced ? <CheckCircle2 className="w-3.5 h-3.5" /> : <AlertTriangle className="w-3.5 h-3.5" />}
              {balanceSheet.is_balanced
                ? 'Balanced (A = L + E)'
                : `Imbalance: ${formatStatementAmount(balanceSheet.balance_discrepancy, balanceSheet.currency)}`}
            </span>
          </div>

          {isBalanceSheetEmpty(balanceSheet) ? (
            renderEmptyNotice(
              'No posted Balance Sheet balances',
              `No posted asset, liability, or equity balances were found as of ${balanceSheet.as_of_date}.`
            )
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Assets */}
              <div className="p-5 rounded-xl bg-surface border border-surface-elevated">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300 mb-3">Assets</h3>
                <table className="w-full text-xs">
                  <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                    {Object.entries(balanceSheet.assets.current_assets || {}).map(([name, val]) => (
                      <tr key={name}>
                        <td className="py-2 text-slate-300">{name}</td>
                        <td className="py-2 text-right font-mono">{formatStatementAmount(val, balanceSheet.currency)}</td>
                      </tr>
                    ))}
                    <tr className="font-medium bg-surface-elevated/20">
                      <td className="py-2">Total Current Assets</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.assets.total_current_assets, balanceSheet.currency)}</td>
                    </tr>
                    <tr>
                      <td className="py-2 text-slate-400">Gross Fixed Assets</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.assets.non_current_assets.gross_fixed_assets, balanceSheet.currency)}</td>
                    </tr>
                    <tr>
                      <td className="py-2 text-slate-400">Less: Accumulated Depreciation</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.assets.non_current_assets.accumulated_depreciation, balanceSheet.currency)}</td>
                    </tr>
                    <tr className="font-medium">
                      <td className="py-2">Net Fixed Assets</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.assets.non_current_assets.net_fixed_assets, balanceSheet.currency)}</td>
                    </tr>
                    <tr className="bg-cyan-500/10 font-bold text-cyan-200">
                      <td className="py-2.5">Total Assets</td>
                      <td className="py-2.5 text-right font-mono">{formatStatementAmount(balanceSheet.assets.total_assets, balanceSheet.currency)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Liabilities & Equity */}
              <div className="p-5 rounded-xl bg-surface border border-surface-elevated">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-300 mb-3">Liabilities &amp; Equity</h3>
                <table className="w-full text-xs">
                  <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                    {Object.entries(balanceSheet.liabilities.current_liabilities || {}).map(([name, val]) => (
                      <tr key={`cl-${name}`}>
                        <td className="py-2 text-slate-300">{name}</td>
                        <td className="py-2 text-right font-mono">{formatStatementAmount(val, balanceSheet.currency)}</td>
                      </tr>
                    ))}
                    <tr className="font-medium bg-surface-elevated/20">
                      <td className="py-2">Total Current Liabilities</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.liabilities.total_current_liabilities, balanceSheet.currency)}</td>
                    </tr>
                    {Object.entries(balanceSheet.liabilities.non_current_liabilities || {}).map(([name, val]) => (
                      <tr key={`ltl-${name}`}>
                        <td className="py-2 text-slate-300">{name}</td>
                        <td className="py-2 text-right font-mono">{formatStatementAmount(val, balanceSheet.currency)}</td>
                      </tr>
                    ))}
                    <tr className="font-medium">
                      <td className="py-2">Total Liabilities</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.liabilities.total_liabilities, balanceSheet.currency)}</td>
                    </tr>
                    {Object.entries(balanceSheet.equity.contributed_capital || {}).map(([name, val]) => (
                      <tr key={`eq-${name}`}>
                        <td className="py-2 text-slate-300">{name}</td>
                        <td className="py-2 text-right font-mono">{formatStatementAmount(val, balanceSheet.currency)}</td>
                      </tr>
                    ))}
                    <tr>
                      <td className="py-2 text-slate-400">Retained Earnings (Historical)</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.equity.retained_earnings_historical, balanceSheet.currency)}</td>
                    </tr>
                    <tr>
                      <td className="py-2 text-slate-400">Current Period Earnings</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.equity.current_period_earnings, balanceSheet.currency)}</td>
                    </tr>
                    <tr className="font-medium">
                      <td className="py-2">Total Equity</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(balanceSheet.equity.total_equity, balanceSheet.currency)}</td>
                    </tr>
                    <tr className="bg-indigo-500/10 font-bold text-indigo-200">
                      <td className="py-2.5">Total Liabilities &amp; Equity</td>
                      <td className="py-2.5 text-right font-mono">{formatStatementAmount(balanceSheet.total_liabilities_and_equity, balanceSheet.currency)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 3. CASH FLOW STATEMENT */}
      {!loading && !error && activeReport === 'cash_flow' && cashFlow && (
        <div className="space-y-4" data-testid="gl-cash-flow-panel">
          {isCashFlowEmpty(cashFlow) ? (
            renderEmptyNotice(
              'No posted Cash Flow activity for this period',
              `No posted cash-account movements were found between ${filterStartDate} and ${filterEndDate}.`
            )
          ) : (
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Cash Flow Section</th>
                    <th className="py-2.5 text-right">Amount ({activeCurrency})</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                  <tr>
                    <td className="py-2">Cash Receipts from Operations</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(cashFlow.primary.cash_flows_from_operating_activities.cash_receipts_from_operations, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Cash Paid for Operations &amp; Suppliers</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(cashFlow.primary.cash_flows_from_operating_activities.cash_paid_for_operations_and_suppliers, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-surface-elevated/20 font-semibold">
                    <td className="py-2.5 text-cyan-300">Net Cash from Operating Activities</td>
                    <td className="py-2.5 text-right font-mono text-cyan-300">{formatStatementAmount(cashFlow.primary.cash_flows_from_operating_activities.net_cash_from_operating_activities, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Capital Expenditures &amp; Asset Transactions</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(cashFlow.primary.cash_flows_from_investing_activities.capital_expenditures_and_asset_transactions, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-surface-elevated/20 font-semibold">
                    <td className="py-2.5">Net Cash from Investing Activities</td>
                    <td className="py-2.5 text-right font-mono">{formatStatementAmount(cashFlow.primary.cash_flows_from_investing_activities.net_cash_from_investing_activities, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Owner Capital, Drawings &amp; Borrowings</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(cashFlow.primary.cash_flows_from_financing_activities.owner_capital_drawings_and_borrowings, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-surface-elevated/20 font-semibold">
                    <td className="py-2.5">Net Cash from Financing Activities</td>
                    <td className="py-2.5 text-right font-mono">{formatStatementAmount(cashFlow.primary.cash_flows_from_financing_activities.net_cash_from_financing_activities, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2">Net Change in Cash</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(cashFlow.primary.reconciliation.net_change_in_cash, activeCurrency)}</td>
                  </tr>
                  <tr>
                    <td className="py-2 text-slate-400">Opening Cash Balance</td>
                    <td className="py-2 text-right font-mono">{formatStatementAmount(cashFlow.primary.reconciliation.opening_cash_balance, activeCurrency)}</td>
                  </tr>
                  <tr className="bg-emerald-500/10 font-bold text-emerald-300">
                    <td className="py-3">Ending Cash Balance</td>
                    <td className="py-3 text-right font-mono">{formatStatementAmount(cashFlow.primary.reconciliation.ending_cash_balance, activeCurrency)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* 4. TRIAL BALANCE */}
      {!loading && !error && activeReport === 'trial_balance' && trialBalance && (
        <div className="space-y-4" data-testid="gl-trial-balance-panel">
          <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-lg bg-surface border border-surface-elevated text-xs">
            <span className="text-slate-300">
              Accounts: <span className="font-mono text-slate-100">{trialBalance.line_items.length}</span>
              {trialBalance.as_of_date && (
                <>
                  {' · '}As of <span className="font-mono text-slate-100">{trialBalance.as_of_date}</span>
                </>
              )}
            </span>
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-mono border ${
                trialBalance.is_balanced
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                  : 'bg-rose-500/10 text-rose-300 border-rose-500/30'
              }`}
            >
              {trialBalance.is_balanced ? <CheckCircle2 className="w-3.5 h-3.5" /> : <AlertTriangle className="w-3.5 h-3.5" />}
              {trialBalance.is_balanced
                ? 'Balanced (DR = CR)'
                : `Variance: ${formatStatementAmount(trialBalance.imbalance_variance, trialBalance.currency)}`}
            </span>
          </div>

          {trialBalance.line_items.length === 0 ? (
            renderEmptyNotice(
              'No posted Trial Balance lines',
              'Post at least one journal entry to populate the General Ledger Trial Balance.'
            )
          ) : (
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
              <table className="w-full text-left text-xs min-w-[760px]">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Code</th>
                    <th className="py-2.5">Account Name</th>
                    <th className="py-2.5">Type</th>
                    <th className="py-2.5 text-right">Debit Total</th>
                    <th className="py-2.5 text-right">Credit Total</th>
                    <th className="py-2.5 text-right">Net Debit</th>
                    <th className="py-2.5 text-right">Net Credit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/50 text-slate-200">
                  {trialBalance.line_items.map((item) => (
                    <tr key={item.account_id} className="hover:bg-surface-elevated/20">
                      <td className="py-2 font-mono text-cyan-300">{item.account_code}</td>
                      <td className="py-2">{item.account_name}</td>
                      <td className="py-2 text-slate-400 font-mono">{item.account_type}</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(item.debit_total, trialBalance.currency)}</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(item.credit_total, trialBalance.currency)}</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(item.net_debit, trialBalance.currency)}</td>
                      <td className="py-2 text-right font-mono">{formatStatementAmount(item.net_credit, trialBalance.currency)}</td>
                    </tr>
                  ))}
                  <tr className="bg-surface-elevated/40 font-bold text-slate-100">
                    <td className="py-2.5" colSpan={3}>Total ({trialBalance.currency})</td>
                    <td className="py-2.5 text-right font-mono">{formatStatementAmount(trialBalance.total_debits, trialBalance.currency)}</td>
                    <td className="py-2.5 text-right font-mono">{formatStatementAmount(trialBalance.total_credits, trialBalance.currency)}</td>
                    <td className="py-2.5 text-right font-mono" colSpan={2}>
                      {trialBalance.is_balanced ? 'Balanced' : `Diff: ${formatStatementAmount(trialBalance.imbalance_variance, trialBalance.currency)}`}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
