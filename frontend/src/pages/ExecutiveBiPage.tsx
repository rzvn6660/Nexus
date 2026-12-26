import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Download,
  RefreshCw,
  Save,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react';
import {
  BiCrossModuleResponse,
  BiDataQualityResponse,
  BiDrilldownResponse,
  BiExecutiveResponse,
  BiMetricDefinition,
  BiSavedReport,
  ExecutiveBiApi,
  formatBiDelta,
  formatBiValue,
  hasPayrollAccess,
} from '../services/executiveBi';

interface ExecutiveBiPageProps {
  businessId?: string;
  activeRole?: string;
}

type TabKey =
  | 'executive'
  | 'finance_capital'
  | 'commercial'
  | 'procurement'
  | 'inventory'
  | 'hr'
  | 'projects'
  | 'data_quality'
  | 'saved_reports';

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'executive', label: 'Executive' },
  { key: 'finance_capital', label: 'Finance & Capital' },
  { key: 'commercial', label: 'Commercial' },
  { key: 'procurement', label: 'Procurement' },
  { key: 'inventory', label: 'Inventory' },
  { key: 'hr', label: 'HR & Payroll' },
  { key: 'projects', label: 'Projects' },
  { key: 'data_quality', label: 'Data Quality' },
  { key: 'saved_reports', label: 'Saved Reports' },
];

const SEVERITY_STYLES: Record<string, string> = {
  ERROR: 'bg-rose-950/60 text-rose-300 border-rose-700/60',
  WARNING: 'bg-amber-950/60 text-amber-300 border-amber-700/60',
  INFO: 'bg-slate-800 text-slate-300 border-slate-600/60',
  NOT_APPLICABLE: 'bg-slate-900 text-slate-400 border-slate-700/60',
};

function defaultPeriod(): { start: string; end: string } {
  const now = new Date();
  const end = now.toISOString().slice(0, 10);
  const start = `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, '0')}-01`;
  return { start, end };
}

export const ExecutiveBiPage: React.FC<ExecutiveBiPageProps> = ({ businessId, activeRole }) => {
  const initPeriod = defaultPeriod();
  const [tab, setTab] = useState<TabKey>('executive');
  const [periodStart, setPeriodStart] = useState(initPeriod.start);
  const [periodEnd, setPeriodEnd] = useState(initPeriod.end);
  const [currency, setCurrency] = useState('');
  const [warehouseId, setWarehouseId] = useState('');
  const [projectId, setProjectId] = useState('');

  const [executive, setExecutive] = useState<BiExecutiveResponse | null>(null);
  const [crossModule, setCrossModule] = useState<BiCrossModuleResponse | null>(null);
  const [dataQuality, setDataQuality] = useState<BiDataQualityResponse | null>(null);
  const [savedReports, setSavedReports] = useState<BiSavedReport[]>([]);
  const [metrics, setMetrics] = useState<BiMetricDefinition[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [catalogOpen, setCatalogOpen] = useState(false);
  const [catalogDomain, setCatalogDomain] = useState('');
  const [drilldown, setDrilldown] = useState<BiDrilldownResponse | null>(null);
  const [drillMetricId, setDrillMetricId] = useState<string | null>(null);
  const [drillPage, setDrillPage] = useState(1);
  const [drillLoading, setDrillLoading] = useState(false);

  const [reportName, setReportName] = useState('');
  const [reportKey, setReportKey] = useState('executive_summary');
  const [reportShared, setReportShared] = useState(true);
  const [reportDesc, setReportDesc] = useState('');

  const canOperate = hasPayrollAccess(activeRole) || (activeRole || '').toLowerCase() === 'maker';
  const canPayroll = hasPayrollAccess(activeRole);

  const loadWorkspace = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [execRes, xmRes, dqRes, savedRes, metricRes] = await Promise.all([
        ExecutiveBiApi.getExecutive(businessId, {
          period_start: periodStart,
          period_end: periodEnd,
          currency: currency || undefined,
          warehouse_id: warehouseId || undefined,
          project_id: projectId || undefined,
        }),
        ExecutiveBiApi.getCrossModule(businessId, {
          project_id: projectId || undefined,
          page: 1,
          page_size: 50,
        }),
        ExecutiveBiApi.getDataQuality(businessId, periodEnd),
        ExecutiveBiApi.listSavedReports(businessId),
        ExecutiveBiApi.getMetricCatalog(businessId),
      ]);
      setExecutive(execRes);
      setCrossModule(xmRes);
      setDataQuality(dqRes);
      setSavedReports(savedRes);
      setMetrics(metricRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load Executive BI data.');
    } finally {
      setLoading(false);
    }
  }, [businessId, periodStart, periodEnd, currency, warehouseId, projectId]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  const openDrilldown = async (metricId: string, page = 1) => {
    if (!businessId) return;
    setDrillMetricId(metricId);
    setDrillPage(page);
    setDrillLoading(true);
    setError(null);
    try {
      const res = await ExecutiveBiApi.getDrilldown(businessId, metricId, {
        currency: currency || undefined,
        page,
        page_size: 20,
      });
      setDrilldown(res);
    } catch (err) {
      setDrilldown(null);
      setError(err instanceof Error ? err.message : 'Unable to load drill-down records.');
    } finally {
      setDrillLoading(false);
    }
  };

  const handleExport = async (key: string) => {
    if (!businessId) return;
    setError(null);
    setNotice(null);
    try {
      await ExecutiveBiApi.exportCsv(businessId, key, {
        period_start: periodStart,
        period_end: periodEnd,
        currency: currency || undefined,
      });
      setNotice(`Exported ${key} CSV with active filters.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'CSV export failed.');
    }
  };

  const handleSaveReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!businessId || !reportName.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await ExecutiveBiApi.createSavedReport(businessId, {
        name: reportName.trim(),
        report_key: reportKey,
        description: reportDesc.trim() || undefined,
        filters_json: {
          period_start: periodStart,
          period_end: periodEnd,
          currency: currency || null,
          warehouse_id: warehouseId || null,
          project_id: projectId || null,
        },
        is_shared: reportShared,
      });
      setReportName('');
      setReportDesc('');
      setNotice('Saved report configuration.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save report preset.');
    }
  };

  const handleApplySaved = (rep: BiSavedReport) => {
    const f = rep.filters_json || {};
    if (f.period_start) setPeriodStart(f.period_start);
    if (f.period_end) setPeriodEnd(f.period_end);
    setCurrency(f.currency || '');
    setWarehouseId(f.warehouse_id || '');
    setProjectId(f.project_id || '');
    setNotice(`Applied preset "${rep.name}".`);
  };

  const handleDeleteSaved = async (reportId: string) => {
    if (!businessId) return;
    setError(null);
    try {
      await ExecutiveBiApi.deleteSavedReport(businessId, reportId);
      setNotice('Deleted saved report.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete saved report.');
    }
  };

  const filteredCatalog = catalogDomain
    ? metrics.filter((m) => m.domain === catalogDomain)
    : metrics;

  if (!businessId) {
    return (
      <div className="p-6 rounded-lg bg-surface border border-surface-elevated text-sm text-slate-300">
        Select an active business workspace to view Executive BI.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 pb-4 border-b border-surface-elevated">
        <div>
          <h1 className="text-xl font-semibold text-slate-100 tracking-tight">
            Executive BI & Cross-Module Intelligence
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Strict currency separation · Zero double-counting · Governed read-only metrics ({executive?.metric_catalog_count ?? metrics.length})
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setCatalogOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-surface-elevated bg-surface text-xs text-slate-200 hover:bg-surface-elevated"
          >
            <BookOpen className="w-3.5 h-3.5" />
            Metric Catalog
          </button>
          <button
            type="button"
            onClick={() => handleExport('executive_summary')}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-surface-elevated bg-surface text-xs text-slate-200 hover:bg-surface-elevated"
          >
            <Download className="w-3.5 h-3.5" />
            Export Executive CSV
          </button>
          <button
            type="button"
            onClick={loadWorkspace}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-cyan-600/50 bg-cyan-950/40 text-xs text-cyan-200 hover:bg-cyan-900/50 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Global Permission-Aware Filter Bar */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 p-3 rounded-lg bg-surface border border-surface-elevated">
        <label className="text-[11px] text-slate-400 flex flex-col gap-1">
          Period Start
          <input
            type="date"
            value={periodStart}
            onChange={(e) => setPeriodStart(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 tabular-nums"
          />
        </label>
        <label className="text-[11px] text-slate-400 flex flex-col gap-1">
          Period End
          <input
            type="date"
            value={periodEnd}
            onChange={(e) => setPeriodEnd(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 tabular-nums"
          />
        </label>
        <label className="text-[11px] text-slate-400 flex flex-col gap-1">
          Currency Filter (ISO)
          <input
            type="text"
            placeholder="All (no blending)"
            maxLength={3}
            value={currency}
            onChange={(e) => setCurrency(e.target.value.toUpperCase())}
            className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 uppercase font-mono"
          />
        </label>
        <label className="text-[11px] text-slate-400 flex flex-col gap-1">
          Project ID (Optional)
          <input
            type="text"
            placeholder="All projects"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 font-mono"
          />
        </label>
        <label className="text-[11px] text-slate-400 flex flex-col gap-1">
          Warehouse ID (Optional)
          <input
            type="text"
            placeholder="All warehouses"
            value={warehouseId}
            onChange={(e) => setWarehouseId(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 font-mono"
          />
        </label>
      </div>

      {/* GL Activation & Freshness Notice */}
      {executive && (
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 px-3 py-2 rounded-lg border border-surface-elevated bg-void text-xs text-slate-300">
          <div className="flex items-center gap-2">
            {executive.gl_status.status === 'UNAVAILABLE_NO_POSTED_GL' ? (
              <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0" />
            ) : null}
            <span>
              GL Status:{' '}
              <strong className="font-mono text-slate-100">{executive.gl_status.status}</strong>
              {executive.gl_status.status === 'UNAVAILABLE_NO_POSTED_GL'
                ? ' — Recognized GL revenue and expense remain explicitly unavailable (never fabricated as zero).'
                : ''}
            </span>
          </div>
          <div className="text-[11px] text-slate-400 font-mono tabular-nums shrink-0">
            Compare: {executive.period.comparison_start}..{executive.period.comparison_end}
          </div>
        </div>
      )}

      {error && (
        <div className="px-3 py-2 rounded-lg border border-rose-700/60 bg-rose-950/50 text-xs text-rose-200 flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} className="text-rose-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {notice && (
        <div className="px-3 py-2 rounded-lg border border-emerald-700/50 bg-emerald-950/40 text-xs text-emerald-200 flex items-center justify-between">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} className="text-emerald-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex items-center gap-1 overflow-x-auto border-b border-surface-elevated pb-px">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={`px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 transition-colors ${
              tab === t.key
                ? 'border-cyan-400 text-cyan-300'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
            {t.key === 'data_quality' && dataQuality && dataQuality.counts.ERROR + dataQuality.counts.WARNING > 0 ? (
              <span className="ml-1.5 px-1.5 py-0.5 text-[10px] font-mono rounded bg-amber-950/80 text-amber-300 border border-amber-700/50 tabular-nums">
                {dataQuality.counts.ERROR + dataQuality.counts.WARNING}
              </span>
            ) : null}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {tab === 'executive' && executive && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {executive.kpis.map((kpi) => (
              <div
                key={kpi.metric_id}
                className="p-4 rounded-lg bg-surface border border-surface-elevated flex flex-col justify-between gap-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-xs font-medium text-slate-300">{kpi.label}</div>
                    <div className="text-[10px] font-mono text-slate-500 mt-0.5">{kpi.nature} · {kpi.metric_id}</div>
                  </div>
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-void border border-surface-elevated text-slate-400">
                    {kpi.status}
                  </span>
                </div>
                <div className="text-2xl font-semibold text-slate-100 tabular-nums">
                  {formatBiValue(kpi.value, kpi.unit)}
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1 border-t border-surface-elevated">
                  <span className="tabular-nums">{formatBiDelta(kpi.change_amount, kpi.change_pct)}</span>
                  {kpi.drilldown ? (
                    <button
                      type="button"
                      onClick={() => openDrilldown(kpi.metric_id, 1)}
                      className="text-cyan-400 hover:text-cyan-300 font-medium"
                    >
                      Inspect rows
                    </button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>

          {/* Cross-Module Lineage Table */}
          <div className="rounded-lg bg-surface border border-surface-elevated overflow-hidden">
            <div className="px-4 py-3 border-b border-surface-elevated flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">
                  Cross-Module Lineage (Customer → Contract → Project → Cost)
                </h2>
                <p className="text-[11px] text-slate-400">{crossModule?.note}</p>
              </div>
              <button
                type="button"
                onClick={() => handleExport('cross_module')}
                className="text-xs text-cyan-400 hover:text-cyan-300 inline-flex items-center gap-1"
              >
                <Download className="w-3.5 h-3.5" /> CSV
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-void text-slate-400 border-b border-surface-elevated">
                  <tr>
                    <th className="px-3 py-2 font-medium">Project</th>
                    <th className="px-3 py-2 font-medium">Customer</th>
                    <th className="px-3 py-2 font-medium">Contract</th>
                    <th className="px-3 py-2 font-medium text-right">PRs</th>
                    <th className="px-3 py-2 font-medium text-right">POs</th>
                    <th className="px-3 py-2 font-medium text-right">Allocations</th>
                    <th className="px-3 py-2 font-medium text-right">Inventory Cost</th>
                    <th className="px-3 py-2 font-medium text-right">Labor Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated text-slate-200">
                  {(crossModule?.items || []).length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-3 py-6 text-center text-slate-400">
                        No linked projects found for the active scope.
                      </td>
                    </tr>
                  ) : (
                    crossModule?.items.map((row) => (
                      <tr key={row.project_id} className="hover:bg-surface-elevated/40">
                        <td className="px-3 py-2 font-mono text-slate-100">{row.project_code}</td>
                        <td className="px-3 py-2">{row.customer_name || '—'}</td>
                        <td className="px-3 py-2 font-mono">{row.contract_number || '—'}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{row.linked_pr_count}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{row.linked_po_count}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{row.active_employee_allocations}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatBiValue(row.inventory_consumption_cost, row.currency)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{formatBiValue(row.project_timesheet_labor_cost, row.currency)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Payroll vs Labor Reconciliation */}
          <div className="rounded-lg bg-surface border border-surface-elevated p-4">
            <h2 className="text-sm font-semibold text-slate-100 mb-2">
              Payroll vs Project Labor Reconciliation (Non-Additive)
            </h2>
            {crossModule?.payroll_restricted ? (
              <p className="text-xs text-amber-300">
                Restricted view: aggregated payroll reconciliation requires owner or admin role.
              </p>
            ) : (crossModule?.payroll_labor_reconciliation || []).length === 0 ? (
              <p className="text-xs text-slate-400">No payroll or project timesheet labor entries recorded.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="text-slate-400 border-b border-surface-elevated">
                    <tr>
                      <th className="py-1.5 pr-3">Currency</th>
                      <th className="py-1.5 px-3 text-right">HR Payroll Gross</th>
                      <th className="py-1.5 px-3 text-right">Project Timesheet Labor</th>
                      <th className="py-1.5 px-3 text-right">Unallocated / Variance</th>
                      <th className="py-1.5 pl-3">Anti-Double-Count</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated tabular-nums text-slate-200">
                    {crossModule?.payroll_labor_reconciliation?.map((r) => (
                      <tr key={r.currency}>
                        <td className="py-2 pr-3 font-mono">{r.currency}</td>
                        <td className="py-2 px-3 text-right">{formatBiValue(r.hr_payroll_gross, r.currency)}</td>
                        <td className="py-2 px-3 text-right">{formatBiValue(r.project_timesheet_labor, r.currency)}</td>
                        <td className="py-2 px-3 text-right">{formatBiValue(r.unallocated_or_variance, r.currency)}</td>
                        <td className="py-2 pl-3 font-mono text-emerald-300">{r.double_count_prevented ? 'ENFORCED' : 'CHECK'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'finance_capital' && executive && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-100">AR Invoiced & Outstanding</h2>
              <button type="button" onClick={() => openDrilldown('fin_ar_invoiced', 1)} className="text-xs text-cyan-400 hover:text-cyan-300">Drill down</button>
            </div>
            <p className="text-[11px] text-slate-400">Invoices in period: {executive.domains.finance.invoice_count}</p>
            {Object.keys(executive.domains.finance.ar_invoiced).length === 0 ? (
              <p className="text-xs text-slate-400">No issued invoices in selected period.</p>
            ) : (
              Object.entries(executive.domains.finance.ar_invoiced).map(([cur, val]) => (
                <div key={cur} className="flex justify-between text-xs border-t border-surface-elevated pt-2 tabular-nums">
                  <span className="font-mono text-slate-300">{cur}</span>
                  <span className="text-slate-100">Invoiced {formatBiValue(val, cur)} · Open {formatBiValue(executive.domains.finance.ar_outstanding[cur] || '0', cur)}</span>
                </div>
              ))
            )}
          </div>
          <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-100">AP Bills & Outstanding</h2>
              <button type="button" onClick={() => openDrilldown('fin_ap_billed', 1)} className="text-xs text-cyan-400 hover:text-cyan-300">Drill down</button>
            </div>
            <p className="text-[11px] text-slate-400">Approved bills in period: {executive.domains.finance.bill_count}</p>
            {Object.keys(executive.domains.finance.ap_billed).length === 0 ? (
              <p className="text-xs text-slate-400">No approved vendor bills in selected period.</p>
            ) : (
              Object.entries(executive.domains.finance.ap_billed).map(([cur, val]) => (
                <div key={cur} className="flex justify-between text-xs border-t border-surface-elevated pt-2 tabular-nums">
                  <span className="font-mono text-slate-300">{cur}</span>
                  <span className="text-slate-100">Billed {formatBiValue(val, cur)} · Open {formatBiValue(executive.domains.finance.ap_outstanding[cur] || '0', cur)}</span>
                </div>
              ))
            )}
          </div>
          <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-3 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-100">Capital Structure (WP-40 Loans & Equity)</h2>
              <button type="button" onClick={() => openDrilldown('cap_loan_outstanding', 1)} className="text-xs text-cyan-400 hover:text-cyan-300">Inspect loans</button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
                <div className="font-medium text-slate-300">Active Debt by Currency</div>
                {(executive.domains.capital.debt_by_currency || []).length === 0 ? (
                  <p className="text-slate-400">No active loan facilities.</p>
                ) : (
                  (executive.domains.capital.debt_by_currency || []).map((d) => (
                    <div key={d.currency} className="flex justify-between tabular-nums">
                      <span className="font-mono text-slate-400">{d.currency}</span>
                      <span className="text-slate-100">{formatBiValue(d.total_outstanding_principal, d.currency)}</span>
                    </div>
                  ))
                )}
              </div>
              <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
                <div className="font-medium text-slate-300">Equity Summary by Currency</div>
                {(executive.domains.capital.equity_by_currency || []).length === 0 ? (
                  <p className="text-slate-400">No equity stakeholders recorded.</p>
                ) : (
                  (executive.domains.capital.equity_by_currency || []).map((eq) => (
                    <div key={eq.currency} className="flex justify-between tabular-nums">
                      <span className="font-mono text-slate-400">{eq.currency}</span>
                      <span className="text-slate-100">
                        {eq.total_shares ? `${eq.total_shares} sh` : ''} {eq.total_capital_contributed ? formatBiValue(eq.total_capital_contributed, eq.currency) : ''}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === 'commercial' && executive && (
        <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">CRM Pipeline & Contract Commitments</h2>
              <p className="text-[11px] text-slate-400">Forecasts and contracts are strictly separated from recognized revenue.</p>
            </div>
            <div className="flex gap-3 text-xs">
              <button type="button" onClick={() => openDrilldown('crm_pipeline_unweighted', 1)} className="text-cyan-400 hover:text-cyan-300">Pipeline rows</button>
              <button type="button" onClick={() => openDrilldown('crm_contract_value_active', 1)} className="text-cyan-400 hover:text-cyan-300">Contract rows</button>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
              <div className="font-medium text-slate-300">Open Pipeline by Currency (Forecast)</div>
              {(executive.domains.crm.pipeline_by_currency || []).length === 0 ? (
                <p className="text-slate-400">No open sales opportunities.</p>
              ) : (
                (executive.domains.crm.pipeline_by_currency || []).map((p) => (
                  <div key={p.currency} className="flex justify-between tabular-nums">
                    <span className="font-mono text-slate-400">{p.currency}</span>
                    <span className="text-slate-100">Open {formatBiValue(p.unweighted_pipeline_value, p.currency)} · Weighted {formatBiValue(p.weighted_forecast_value, p.currency)}</span>
                  </div>
                ))
              )}
            </div>
            <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
              <div className="font-medium text-slate-300">Active Contract Commitments</div>
              {(executive.domains.crm.contracts_by_currency || []).length === 0 ? (
                <p className="text-slate-400">No approved or active contracts.</p>
              ) : (
                (executive.domains.crm.contracts_by_currency || []).map((c) => (
                  <div key={c.currency} className="flex justify-between tabular-nums">
                    <span className="font-mono text-slate-400">{c.currency}</span>
                    <span className="text-slate-100">Active {formatBiValue(c.active_contract_value, c.currency)} · Approved {formatBiValue(c.approved_contract_value, c.currency)}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === 'procurement' && executive && (
        <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Procurement Funnel (PR → PO → GRN)</h2>
              <p className="text-[11px] text-slate-400">Draft PRs and committed POs are never added to AP bills or cash paid.</p>
            </div>
            <div className="flex gap-3 text-xs">
              <button type="button" onClick={() => openDrilldown('proc_pr_draft_total', 1)} className="text-cyan-400 hover:text-cyan-300">PR rows</button>
              <button type="button" onClick={() => openDrilldown('proc_po_committed', 1)} className="text-cyan-400 hover:text-cyan-300">PO rows</button>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-void text-slate-400 border-b border-surface-elevated">
                <tr>
                  <th className="px-3 py-2">Currency</th>
                  <th className="px-3 py-2 text-right">Requested</th>
                  <th className="px-3 py-2 text-right">Ordered (Committed)</th>
                  <th className="px-3 py-2 text-right">Received</th>
                  <th className="px-3 py-2 text-right">Invoiced</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated tabular-nums text-slate-200">
                {(executive.domains.procurement.spend_by_currency || []).length === 0 ? (
                  <tr><td colSpan={5} className="px-3 py-5 text-center text-slate-400">No procurement spend records.</td></tr>
                ) : (
                  executive.domains.procurement.spend_by_currency.map((row) => (
                    <tr key={row.currency}>
                      <td className="px-3 py-2 font-mono">{row.currency}</td>
                      <td className="px-3 py-2 text-right">{formatBiValue(row.requested_draft_total, row.currency)}</td>
                      <td className="px-3 py-2 text-right">{formatBiValue(row.ordered_po_total, row.currency)}</td>
                      <td className="px-3 py-2 text-right">{formatBiValue(row.received_grn_total, row.currency)}</td>
                      <td className="px-3 py-2 text-right">{formatBiValue(row.linked_invoiced_total, row.currency)}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'inventory' && executive && (
        <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Multi-Warehouse Inventory & Non-GL Valuation</h2>
              <p className="text-[11px] text-slate-400">Available quantity: {executive.domains.inventory.total_available_qty} units</p>
            </div>
            <button type="button" onClick={() => openDrilldown('inv_available_qty', 1)} className="text-xs text-cyan-400 hover:text-cyan-300">Inspect balances</button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
              <div className="font-medium text-slate-300">Operational Valuation (Non-GL)</div>
              {(executive.domains.inventory.valuation_by_currency || []).length === 0 ? (
                <p className="text-slate-400">No costed valuation layers.</p>
              ) : (
                executive.domains.inventory.valuation_by_currency.map((v) => (
                  <div key={v.currency} className="flex justify-between tabular-nums">
                    <span className="font-mono text-slate-400">{v.currency}</span>
                    <span className="text-slate-100">{formatBiValue(v.total_value ?? v.valuation, v.currency)}</span>
                  </div>
                ))
              )}
            </div>
            <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
              <div className="font-medium text-slate-300">Balances by Warehouse</div>
              {(executive.domains.inventory.by_warehouse || []).length === 0 ? (
                <p className="text-slate-400">No warehouse balances recorded.</p>
              ) : (
                executive.domains.inventory.by_warehouse.map((w, idx) => (
                  <div key={w.warehouse_id || idx} className="flex justify-between tabular-nums">
                    <span className="font-mono text-slate-300">{w.warehouse_code || w.warehouse_id}</span>
                    <span className="text-slate-100">{w.available_qty ?? w.on_hand_qty} units</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === 'hr' && executive && (
        <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">HR Directory & Aggregated Payroll</h2>
              <p className="text-[11px] text-slate-400">
                {executive.domains.hr.payroll_restricted
                  ? 'Payroll figures masked server-side for your current role.'
                  : 'Aggregated payroll totals visible (non-GL, non-payment).'}
              </p>
            </div>
            <div className="flex gap-3 text-xs">
              <button type="button" onClick={() => openDrilldown('hr_headcount_active', 1)} className="text-cyan-400 hover:text-cyan-300">Headcount</button>
              {canPayroll ? (
                <>
                  <button type="button" onClick={() => openDrilldown('hr_payroll_gross', 1)} className="text-cyan-400 hover:text-cyan-300">Payroll runs</button>
                  <button type="button" onClick={() => handleExport('hr_payroll')} className="text-slate-300 hover:text-white inline-flex items-center gap-1">
                    <Download className="w-3.5 h-3.5" /> CSV
                  </button>
                </>
              ) : null}
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
              <div className="font-medium text-slate-300">Headcount by Status</div>
              {Object.keys(executive.domains.hr.headcount_by_status || {}).length === 0 ? (
                <p className="text-slate-400">No employees registered.</p>
              ) : (
                Object.entries(executive.domains.hr.headcount_by_status).map(([st, cnt]) => (
                  <div key={st} className="flex justify-between tabular-nums">
                    <span className="font-mono text-slate-400">{st}</span>
                    <span className="text-slate-100">{cnt}</span>
                  </div>
                ))
              )}
            </div>
            <div className="p-3 rounded bg-void border border-surface-elevated space-y-2">
              <div className="font-medium text-slate-300">Aggregated Payroll by Period</div>
              {executive.domains.hr.payroll_restricted ? (
                <p className="text-amber-300">Restricted to owner/admin roles.</p>
              ) : (executive.domains.hr.payroll_by_period || []).length === 0 ? (
                <p className="text-slate-400">No payroll runs recorded.</p>
              ) : (
                executive.domains.hr.payroll_by_period.map((p, idx) => (
                  <div key={`${p.period_code || idx}-${p.currency || idx}`} className="flex justify-between tabular-nums">
                    <span className="font-mono text-slate-400">{p.period_code || p.period || 'Period'}</span>
                    <span className="text-slate-100">{formatBiValue(p.total_gross ?? p.gross, p.currency)}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === 'projects' && executive && (
        <div className="rounded-lg bg-surface border border-surface-elevated p-4 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Projects Portfolio & Operational Cost Ledger</h2>
              <p className="text-[11px] text-slate-400">
                Projects: {executive.domains.projects.project_count} · Average progress: {executive.domains.projects.avg_progress_pct}%
              </p>
            </div>
            <div className="flex gap-3 text-xs">
              <button type="button" onClick={() => openDrilldown('prj_portfolio_progress', 1)} className="text-cyan-400 hover:text-cyan-300">Projects</button>
              <button type="button" onClick={() => openDrilldown('prj_cost_actual_operational', 1)} className="text-cyan-400 hover:text-cyan-300">Cost entries</button>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-void text-slate-400 border-b border-surface-elevated">
                <tr>
                  <th className="px-3 py-2">Currency</th>
                  <th className="px-3 py-2 text-right">Approved Budget</th>
                  <th className="px-3 py-2 text-right">Operational Actual</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated tabular-nums text-slate-200">
                {(executive.domains.projects.budget_by_currency || []).length === 0 ? (
                  <tr><td colSpan={3} className="px-3 py-5 text-center text-slate-400">No project budgets recorded.</td></tr>
                ) : (
                  executive.domains.projects.budget_by_currency.map((b) => (
                    <tr key={b.currency}>
                      <td className="px-3 py-2 font-mono">{b.currency}</td>
                      <td className="px-3 py-2 text-right">{formatBiValue(b.budget_total ?? b.budget_amount, b.currency)}</td>
                      <td className="px-3 py-2 text-right">{formatBiValue(b.actual_total ?? b.actual_cost, b.currency)}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'data_quality' && dataQuality && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {(['ERROR', 'WARNING', 'INFO', 'NOT_APPLICABLE'] as const).map((sev) => (
              <div key={sev} className={`p-3 rounded-lg border ${SEVERITY_STYLES[sev]}`}>
                <div className="text-[10px] font-mono uppercase">{sev}</div>
                <div className="text-xl font-semibold tabular-nums mt-0.5">{dataQuality.counts[sev] ?? 0}</div>
              </div>
            ))}
          </div>
          <div className="rounded-lg bg-surface border border-surface-elevated overflow-hidden">
            <div className="px-4 py-3 border-b border-surface-elevated flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-400" />
                Read-Only Diagnostics (as of {dataQuality.as_of_date})
              </h2>
              <button type="button" onClick={() => handleExport('data_quality')} className="text-xs text-cyan-400 hover:text-cyan-300 inline-flex items-center gap-1">
                <Download className="w-3.5 h-3.5" /> CSV
              </button>
            </div>
            <div className="divide-y divide-surface-elevated">
              {dataQuality.checks.map((chk) => (
                <div key={chk.id} className="p-4 space-y-1 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`px-2 py-0.5 rounded border font-mono text-[10px] ${SEVERITY_STYLES[chk.severity] || SEVERITY_STYLES.INFO}`}>
                      {chk.severity}
                    </span>
                    <span className="font-mono text-slate-300">{chk.id}</span>
                    <span className="text-slate-500">· {chk.domain}</span>
                  </div>
                  <p className="text-slate-100">{chk.message}</p>
                  <p className="text-slate-400 text-[11px]">Remediation: {chk.remediation}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {tab === 'saved_reports' && (
        <div className="space-y-4">
          {canOperate ? (
            <form onSubmit={handleSaveReport} className="p-4 rounded-lg bg-surface border border-surface-elevated space-y-3">
              <h2 className="text-sm font-semibold text-slate-100">Save Current Filter Preset</h2>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <input
                  type="text"
                  required
                  placeholder="Preset name (e.g. Monthly Executive AED)"
                  value={reportName}
                  onChange={(e) => setReportName(e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 md:col-span-2"
                />
                <select
                  value={reportKey}
                  onChange={(e) => setReportKey(e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100"
                >
                  <option value="executive_summary">Executive Summary</option>
                  <option value="cross_module">Cross-Module Lineage</option>
                  <option value="data_quality">Data Quality</option>
                  <option value="fin_ar_invoiced">AR Invoices</option>
                  <option value="fin_ap_billed">AP Vendor Bills</option>
                  <option value="proc_po_committed">Committed POs</option>
                </select>
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-950 border border-cyan-600/60 text-xs text-cyan-200 hover:bg-cyan-900"
                >
                  <Save className="w-3.5 h-3.5" /> Save Preset
                </button>
              </div>
              <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                <input
                  type="text"
                  placeholder="Optional description"
                  value={reportDesc}
                  onChange={(e) => setReportDesc(e.target.value)}
                  className="flex-1 px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100"
                />
                <label className="inline-flex items-center gap-2 text-xs text-slate-300">
                  <input type="checkbox" checked={reportShared} onChange={(e) => setReportShared(e.target.checked)} />
                  Share with business workspace
                </label>
              </div>
            </form>
          ) : (
            <div className="p-3 rounded-lg bg-surface border border-surface-elevated text-xs text-slate-400">
              Read-only role: you can apply shared report presets and run permitted CSV exports.
            </div>
          )}

          <div className="rounded-lg bg-surface border border-surface-elevated divide-y divide-surface-elevated">
            {savedReports.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">No saved report presets yet.</div>
            ) : (
              savedReports.map((rep) => (
                <div key={rep.id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                  <div>
                    <div className="font-medium text-slate-100">
                      {rep.name}{' '}
                      <span className="ml-1 font-mono text-[10px] text-slate-400">{rep.report_key}</span>
                    </div>
                    {rep.description ? <p className="text-slate-400 text-[11px] mt-0.5">{rep.description}</p> : null}
                  </div>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => handleApplySaved(rep)} className="px-2.5 py-1 rounded border border-surface-elevated text-slate-200 hover:bg-surface-elevated">
                      Apply
                    </button>
                    <button type="button" onClick={() => handleExport(rep.report_key)} className="px-2.5 py-1 rounded border border-surface-elevated text-cyan-300 hover:bg-surface-elevated">
                      Export CSV
                    </button>
                    {canOperate ? (
                      <button type="button" onClick={() => handleDeleteSaved(rep.id)} className="p-1.5 rounded border border-rose-800/60 text-rose-300 hover:bg-rose-950/60" aria-label="Delete report">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    ) : null}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Drill-Down Drawer */}
      {drillMetricId && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60">
          <div className="w-full max-w-3xl h-full bg-void border-l border-surface-elevated flex flex-col">
            <div className="px-4 py-3 border-b border-surface-elevated flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">Source Drill-Down</h3>
                <p className="text-[11px] font-mono text-slate-400">{drillMetricId}</p>
              </div>
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => handleExport(drillMetricId)} className="px-2.5 py-1 rounded border border-surface-elevated text-xs text-cyan-300">
                  CSV
                </button>
                <button type="button" onClick={() => { setDrillMetricId(null); setDrilldown(null); }} className="p-1.5 text-slate-400 hover:text-white">
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-auto p-4">
              {drillLoading ? (
                <p className="text-xs text-slate-400">Loading source records...</p>
              ) : !drilldown || drilldown.items.length === 0 ? (
                <p className="text-xs text-slate-400">No source rows match the active filter.</p>
              ) : (
                <table className="w-full text-xs text-left border-collapse">
                  <thead className="bg-surface text-slate-400 border-b border-surface-elevated">
                    <tr>
                      {Object.keys(drilldown.items[0]).map((col) => (
                        <th key={col} className="px-2.5 py-2 font-mono font-normal">{col}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated text-slate-200 tabular-nums">
                    {drilldown.items.map((row, idx) => (
                      <tr key={String(row.id ?? idx)}>
                        {Object.keys(drilldown.items[0]).map((col) => (
                          <td key={col} className="px-2.5 py-2 font-mono text-[11px]">
                            {String(row[col] ?? '—')}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
            {drilldown && drilldown.total > drilldown.page_size && (
              <div className="px-4 py-2.5 border-t border-surface-elevated flex items-center justify-between text-xs text-slate-400">
                <span>Total: {drilldown.total} rows · Page {drillPage}</span>
                <div className="flex gap-2">
                  <button type="button" disabled={drillPage <= 1} onClick={() => openDrilldown(drillMetricId, drillPage - 1)} className="px-2.5 py-1 rounded border border-surface-elevated disabled:opacity-40">
                    Prev
                  </button>
                  <button type="button" disabled={drillPage * drilldown.page_size >= drilldown.total} onClick={() => openDrilldown(drillMetricId, drillPage + 1)} className="px-2.5 py-1 rounded border border-surface-elevated disabled:opacity-40">
                    Next
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Metric Catalog Modal */}
      {catalogOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-4xl max-h-[85vh] bg-void border border-surface-elevated rounded-lg flex flex-col">
            <div className="px-4 py-3 border-b border-surface-elevated flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">Governed Metric Dictionary ({filteredCatalog.length})</h3>
                <p className="text-[11px] text-slate-400">Read-only semantic metadata for analysts and future governed AI tools.</p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={catalogDomain}
                  onChange={(e) => setCatalogDomain(e.target.value)}
                  className="px-2.5 py-1 rounded bg-surface border border-surface-elevated text-xs text-slate-100"
                >
                  <option value="">All Domains</option>
                  <option value="FINANCE">FINANCE</option>
                  <option value="CAPITAL">CAPITAL</option>
                  <option value="CRM">CRM</option>
                  <option value="PROCUREMENT">PROCUREMENT</option>
                  <option value="INVENTORY">INVENTORY</option>
                  <option value="HR">HR</option>
                  <option value="PROJECTS">PROJECTS</option>
                  <option value="CROSS_MODULE">CROSS_MODULE</option>
                </select>
                <button type="button" onClick={() => setCatalogOpen(false)} className="p-1 text-slate-400 hover:text-white">
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-auto p-4 space-y-2.5">
              {filteredCatalog.map((m) => (
                <div key={m.id} className="p-3 rounded-lg bg-surface border border-surface-elevated text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100">{m.name}</span>
                    <span className="font-mono text-[10px] text-slate-400">{m.id} · {m.domain} · {m.value_nature}</span>
                  </div>
                  <p className="text-slate-300">{m.description}</p>
                  <p className="font-mono text-[11px] text-cyan-300/90">Formula: {m.formula}</p>
                  <p className="text-[11px] text-slate-400">
                    Sources: {m.source_tables.join(', ')} · Rule: {m.anti_double_count_rule}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
