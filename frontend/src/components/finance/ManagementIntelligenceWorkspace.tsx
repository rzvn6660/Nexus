import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  BookOpen,
  CheckCircle2,
  DollarSign,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';

interface ManagementIntelligenceWorkspaceProps {
  businessId: string;
  onDrillDown?: (tab: string) => void;
}

const fmtMoney = (val: string | number | null | undefined, currency: string): string => {
  if (val === null || val === undefined || val === '') return 'Unavailable';
  const n = Number(val);
  if (Number.isNaN(n)) return 'Unavailable';
  return `${currency} ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

export const ManagementIntelligenceWorkspace: React.FC<ManagementIntelligenceWorkspaceProps> = ({
  businessId,
  onDrillDown,
}) => {
  const today = new Date().toISOString().slice(0, 10);
  const yearStart = `${today.slice(0, 4)}-01-01`;

  const [startDate, setStartDate] = useState(yearStart);
  const [endDate, setEndDate] = useState(today);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<Record<string, any> | null>(null);
  const [kpis, setKpis] = useState<Array<Record<string, any>>>([]);
  const [subView, setSubView] = useState<'overview' | 'trends' | 'kpis' | 'quality'>('overview');

  const loadData = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [sumRes, kpiRes] = await Promise.all([
        FinanceIntelligenceService.getManagementSummary(businessId, {
          start_date: startDate,
          end_date: endDate,
        }),
        FinanceIntelligenceService.getKpiCatalogue(businessId, {
          start_date: startDate,
          end_date: endDate,
        }),
      ]);
      setSummary(sumRes);
      setKpis(kpiRes?.kpis || []);
    } catch (err: any) {
      setError(err?.message || 'Management intelligence data unavailable.');
    } finally {
      setLoading(false);
    }
  }, [businessId, startDate, endDate]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const currency = summary?.currency || 'AED';
  const fo = summary?.financial_overview;
  const bp = summary?.business_performance;
  const wc = summary?.working_capital_metrics;
  const cf = summary?.cash_forecast;
  const dq = summary?.data_quality;
  const attention: Array<Record<string, any>> = summary?.management_attention || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white flex items-center gap-2">
            <TrendingUp className="w-5 h-5 text-cyan-400" />
            Management Intelligence &amp; Business Performance
          </h2>
          <p className="text-xs text-slate-400">
            GL-grounded executive reporting, working capital controls, explainable local forecast, and data quality.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            aria-label="Start date"
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            aria-label="End date"
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white"
          />
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {/* Sub-navigation */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
        {[
          { id: 'overview', label: 'Executive & Attention', icon: DollarSign },
          { id: 'trends', label: 'Trends & Concentration', icon: BarChart3 },
          { id: 'kpis', label: 'KPI Catalogue', icon: BookOpen },
          { id: 'quality', label: 'Data Quality & Controls', icon: ShieldCheck },
        ].map((t) => {
          const Icon = t.icon;
          const active = subView === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubView(t.id as any)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium ${
                active
                  ? 'bg-cyan-600/20 text-cyan-300 border border-cyan-500/40'
                  : 'bg-slate-900/60 text-slate-400 hover:text-slate-200 border border-slate-800'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-950/60 border border-rose-500/40 text-rose-200 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && (
        <div className="p-6 text-center text-xs text-slate-400">
          Loading GL-backed management intelligence...
        </div>
      )}

      {!loading && summary && subView === 'overview' && (
        <div className="space-y-6">
          {/* Financial Overview KPIs */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {[
              { label: 'Net Revenue', value: fmtMoney(fo?.revenue, currency), tab: 'financial_statements' },
              { label: 'Gross Profit', value: fmtMoney(fo?.gross_profit, currency), tab: 'financial_statements' },
              { label: 'Operating Profit (EBIT)', value: fmtMoney(fo?.operating_profit, currency), tab: 'financial_statements' },
              { label: 'Net Profit', value: fmtMoney(fo?.net_profit, currency), tab: 'financial_statements' },
              { label: 'Cash & Bank', value: fmtMoney(fo?.cash_and_bank, currency), tab: 'bank_reconciliation' },
              { label: 'Accounts Receivable (1100)', value: fmtMoney(fo?.accounts_receivable, currency), tab: 'invoices' },
              { label: 'Accounts Payable (2010)', value: fmtMoney(fo?.accounts_payable, currency), tab: 'payables' },
              { label: 'Working Capital', value: fmtMoney(fo?.working_capital, currency), tab: 'financial_statements' },
            ].map((card) => (
              <button
                key={card.label}
                type="button"
                onClick={() => onDrillDown?.(card.tab)}
                className="text-left p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 hover:border-cyan-500/40 transition"
              >
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>{card.label}</span>
                  <ArrowUpRight className="w-3 h-3 text-slate-500" />
                </div>
                <div className="mt-1 text-sm font-semibold font-mono text-white">{card.value}</div>
              </button>
            ))}
          </div>

          {/* Secondary Position & Liquidity Strip */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-slate-900/50 border border-slate-800">
              <div className="text-[10px] text-slate-400">Total Assets / Equity</div>
              <div className="text-white font-mono mt-0.5">
                {fmtMoney(fo?.total_assets, currency)} / {fmtMoney(fo?.equity, currency)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/50 border border-slate-800">
              <div className="text-[10px] text-slate-400">Customer Advances (2150)</div>
              <div className="text-emerald-300 font-mono mt-0.5">
                {fmtMoney(fo?.customer_advances_2150, currency)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/50 border border-slate-800">
              <div className="text-[10px] text-slate-400">Vendor Prepayments (1310)</div>
              <div className="text-amber-300 font-mono mt-0.5">
                {fmtMoney(fo?.vendor_prepayments_1310, currency)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/50 border border-slate-800">
              <div className="text-[10px] text-slate-400">Current / Quick Ratio</div>
              <div className="text-white font-mono mt-0.5">
                {fo?.current_ratio ? `${fo.current_ratio}x` : 'Unavailable'} /{' '}
                {fo?.quick_ratio ? `${fo.quick_ratio}x` : 'Unavailable'}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/50 border border-slate-800">
              <div className="text-[10px] text-slate-400">DSO / DPO</div>
              <div className="text-white font-mono mt-0.5">
                {wc?.dso_days ? `${wc.dso_days}d` : 'Unavailable'} /{' '}
                {wc?.dpo_days ? `${wc.dpo_days}d` : 'Unavailable'}
              </div>
            </div>
          </div>

          {/* Management Attention & Explainable Cash Forecast */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-3">
              <div className="text-xs font-semibold text-white flex items-center gap-1.5">
                <Activity className="w-4 h-4 text-amber-400" />
                Management Attention ({attention.length})
              </div>
              {attention.length === 0 ? (
                <div className="text-xs text-emerald-300 flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4" />
                  No critical exceptions or overdue items detected.
                </div>
              ) : (
                <div className="space-y-2">
                  {attention.map((item, idx) => (
                    <div
                      key={idx}
                      className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2 text-xs"
                    >
                      <div>
                        <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-800 text-amber-300 mr-2">
                          {item.severity}
                        </span>
                        <span className="text-slate-200">{item.message}</span>
                      </div>
                      {item.drill_down_tab && onDrillDown && (
                        <button
                          type="button"
                          onClick={() => onDrillDown(item.drill_down_tab)}
                          className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-cyan-300 shrink-0"
                        >
                          Inspect
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-3">
              <div className="text-xs font-semibold text-white">
                Explainable 30-Day Cash Position (No External LLM)
              </div>
              {cf?.status === 'UNAVAILABLE' ? (
                <div className="text-xs text-slate-400">{cf.reason}</div>
              ) : (
                <div className="space-y-2 text-xs">
                  <div className="grid grid-cols-2 gap-2">
                    <div className="p-2.5 rounded bg-slate-950/70">
                      <div className="text-[10px] text-slate-400">Current Cash (Actual)</div>
                      <div className="text-white font-mono">{fmtMoney(cf?.current_cash_actual, currency)}</div>
                    </div>
                    <div className="p-2.5 rounded bg-slate-950/70">
                      <div className="text-[10px] text-slate-400">Projected Cash (30d)</div>
                      <div className="text-cyan-300 font-mono">
                        {fmtMoney(cf?.projected_cash_position, currency)}
                      </div>
                    </div>
                    <div className="p-2.5 rounded bg-slate-950/70">
                      <div className="text-[10px] text-slate-400">Expected AR Receipts</div>
                      <div className="text-emerald-300 font-mono">
                        +{fmtMoney(cf?.expected_ar_receipts, currency)}
                      </div>
                    </div>
                    <div className="p-2.5 rounded bg-slate-950/70">
                      <div className="text-[10px] text-slate-400">Expected AP Payments</div>
                      <div className="text-amber-300 font-mono">
                        -{fmtMoney(cf?.expected_ap_payments, currency)}
                      </div>
                    </div>
                  </div>
                  <ul className="list-disc pl-4 text-[11px] text-slate-400 space-y-0.5">
                    {(cf?.assumptions || []).map((a: string, i: number) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {!loading && summary && subView === 'trends' && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
              <div className="text-[10px] text-slate-400">Sales Orders</div>
              <div className="text-white font-mono mt-0.5">
                {bp?.sales_orders_count ?? 0} ({fmtMoney(bp?.sales_orders_total, currency)})
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
              <div className="text-[10px] text-slate-400">Invoiced Sales</div>
              <div className="text-white font-mono mt-0.5">
                {bp?.invoiced_sales_count ?? 0} ({fmtMoney(bp?.invoiced_sales_total, currency)})
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
              <div className="text-[10px] text-slate-400">Sales Pipeline</div>
              <div className="text-cyan-300 font-mono mt-0.5">
                {fmtMoney(bp?.sales_pipeline_total, currency)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
              <div className="text-[10px] text-slate-400">Purchase Commitments</div>
              <div className="text-amber-300 font-mono mt-0.5">
                {fmtMoney(bp?.purchase_commitments_total, currency)}
              </div>
            </div>
          </div>

          <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-3">
            <div className="text-xs font-semibold text-white">Monthly GL Revenue vs Expenses</div>
            {(bp?.monthly_trends || []).length === 0 ? (
              <div className="text-xs text-slate-400">No posted GL entries in the selected range.</div>
            ) : (
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={(bp?.monthly_trends || []).map((m: any) => ({
                      month: m.month,
                      revenue: Number(m.revenue),
                      expenses: Number(m.expenses),
                      net_profit: Number(m.net_profit),
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="month" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={11} />
                    <Tooltip />
                    <Line type="monotone" dataKey="revenue" stroke="#22d3ee" strokeWidth={2} />
                    <Line type="monotone" dataKey="expenses" stroke="#f59e0b" strokeWidth={2} />
                    <Line type="monotone" dataKey="net_profit" stroke="#10b981" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </div>
      )}

      {!loading && subView === 'kpis' && (
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
          <table className="w-full text-xs text-left text-slate-300">
            <thead className="bg-slate-950/70 text-slate-400 uppercase text-[10px]">
              <tr>
                <th className="px-4 py-2.5">KPI</th>
                <th className="px-4 py-2.5">Live Value</th>
                <th className="px-4 py-2.5">Formula</th>
                <th className="px-4 py-2.5">Source &amp; Limitations</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {kpis.map((k) => (
                <tr key={k.code}>
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-white">{k.name}</div>
                    <div className="text-[11px] text-slate-400">{k.business_meaning}</div>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-cyan-300">
                    {k.value === null || k.value === undefined ? 'Unavailable' : `${k.value} ${k.unit}`}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px]">{k.formula}</td>
                  <td className="px-4 py-2.5 text-[11px] text-slate-400">
                    <div>{k.source}</div>
                    <div className="text-amber-300/80">{k.limitations}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!loading && dq && subView === 'quality' && (
        <div className="space-y-3">
          <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between text-xs">
            <span className="text-slate-300">Overall Reporting Data Quality Status</span>
            <span className="px-2.5 py-0.5 rounded bg-slate-800 font-semibold text-cyan-300">
              {dq.overall_status}
            </span>
          </div>
          {(dq.checks || []).map((c: any) => (
            <div
              key={c.check_id}
              className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between text-xs"
            >
              <div>
                <div className="font-medium text-white">{c.check_id}</div>
                <div className="text-slate-400">{c.message}</div>
              </div>
              <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] font-semibold">
                {c.status}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
