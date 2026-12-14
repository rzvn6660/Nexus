import React, { useEffect, useState, useCallback } from 'react';
import {
  SearchCode,
  ArrowRight,
  Activity,
  Radio,
  AlertTriangle,
  Users,
  Scale,
  ArrowUpRight,
  Lock,
} from 'lucide-react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import {
  getFinancialSummary,
  getRevenueTimeSeries,
  getCategoryBreakdown,
  getInventoryOverview,
} from '../services/analytics';
import { UnifiedBIService } from '../services/unifiedBI';
import {
  SummaryResponse,
  TimeSeriesResponse,
  BreakdownResponse,
  InventoryOverviewResponse,
  EvidenceRecord,
} from '../types/api';
import {
  UnifiedExecutiveOverviewResponse,
  PredictiveTrendsResponse,
} from '../types/unifiedBI';
import {
  formatCurrency,
  formatNumber,
  formatPercent,
  getGlobalCurrencySymbol,
} from '../utils/formatters';
import { CardSkeleton } from '../components/common/LoadingState';
import { EvidencePanel } from '../components/common/EvidencePanel';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { DemonstrationModeBanner } from '../components/common/DemonstrationModeBanner';
import { MetricStatement, MetricItem } from '../components/intelligence/MetricStatement';
import { SignalRow, SignalData } from '../components/intelligence/SignalRow';

interface OverviewPageProps {
  onNavigate: (route: string) => void;
  onAskQuery: (query: string) => void;
  businessId?: string;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  onNavigate,
  onAskQuery,
  businessId: businessIdProp,
}) => {
  const [activeViewMode, setActiveViewMode] = useState<'unified_executive' | 'classic_telemetry'>('unified_executive');
  const [executiveOverview, setExecutiveOverview] = useState<UnifiedExecutiveOverviewResponse | null>(null);
  const [predictiveTrends, setPredictiveTrends] = useState<PredictiveTrendsResponse | null>(null);
  const [loadingExecutive, setLoadingExecutive] = useState(true);

  // Classic telemetry state
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [revenueSeries, setRevenueSeries] = useState<TimeSeriesResponse | null>(null);
  const [categoryBreakdown, setCategoryBreakdown] = useState<BreakdownResponse | null>(null);
  const [inventory, setInventory] = useState<InventoryOverviewResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showErrorDetails, setShowErrorDetails] = useState(false);
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceRecord | null>(null);
  const [chartGranularity, setChartGranularity] = useState<'monthly' | 'weekly'>('monthly');

  const businessId = getActiveBusinessId(businessIdProp);

  const loadUnifiedExecutiveData = useCallback(async () => {
    if (!businessId) {
      setExecutiveOverview(null);
      setPredictiveTrends(null);
      setLoadingExecutive(false);
      return;
    }
    setLoadingExecutive(true);
    try {
      const [execRes, trendRes] = await Promise.allSettled([
        UnifiedBIService.getExecutiveOverview(businessId, undefined, false),
        UnifiedBIService.getPredictiveTrends(businessId, 6),
      ]);
      if (execRes.status === 'fulfilled') {
        setExecutiveOverview(execRes.value);
      }
      if (trendRes.status === 'fulfilled') {
        setPredictiveTrends(trendRes.value);
      }
    } catch (err) {
      console.warn('Unified executive overview fallback notice:', err);
    } finally {
      setLoadingExecutive(false);
    }
  }, [businessId]);

  const loadDashboardData = useCallback(async () => {
    if (!businessId) {
      setSummary(null);
      setRevenueSeries(null);
      setCategoryBreakdown(null);
      setInventory(null);
      setError(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const results = await Promise.allSettled([
        getFinancialSummary(),
        getRevenueTimeSeries({ granularity: chartGranularity }),
        getCategoryBreakdown({ metric: 'revenue' }),
        getInventoryOverview(),
      ]);

      const [sumRes, revRes, catRes, invRes] = results;

      if (sumRes.status === 'fulfilled') {
        setSummary(sumRes.value);
      } else {
        setError(sumRes.reason?.message || 'Failed to load executive overview analytics.');
      }

      if (revRes.status === 'fulfilled') {
        setRevenueSeries(revRes.value);
      } else {
        setRevenueSeries(null);
      }

      if (catRes.status === 'fulfilled') {
        setCategoryBreakdown(catRes.value);
      } else {
        setCategoryBreakdown(null);
      }

      if (invRes.status === 'fulfilled') {
        setInventory(invRes.value);
      } else {
        setInventory(null);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load executive overview analytics.');
    } finally {
      setLoading(false);
    }
  }, [businessId, chartGranularity]);

  useEffect(() => {
    setExecutiveOverview(null);
    setPredictiveTrends(null);
    setSummary(null);
    setRevenueSeries(null);
    setCategoryBreakdown(null);
    setInventory(null);
    loadDashboardData();
    loadUnifiedExecutiveData();
  }, [businessId, loadDashboardData, loadUnifiedExecutiveData]);

  if (!businessId) {
    return (
      <div
        data-testid="overview-business-required"
        className="p-6 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-amber-200 space-y-3"
      >
        <div className="flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
          <div>
            <h2 className="text-sm font-semibold text-amber-100">Active Business Selection Required</h2>
            <p className="text-xs text-amber-200/80 mt-1">
              Select or onboard a business workspace before viewing executive overview metrics. NEXUS does not fall back to pilot or demo data.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => onNavigate('/business')}
          className="px-3.5 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium transition-colors"
        >
          Open Business Settings
        </button>
      </div>
    );
  }

  if (loading && !summary && loadingExecutive && !executiveOverview) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-24 rounded-2xl bg-surface/60 border border-surface-elevated" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <CardSkeleton rows={2} />
          <CardSkeleton rows={2} />
          <CardSkeleton rows={2} />
          <CardSkeleton rows={2} />
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 h-80 rounded-2xl bg-surface/60 border border-surface-elevated" />
          <div className="h-80 rounded-2xl bg-surface/60 border border-surface-elevated" />
        </div>
      </div>
    );
  }

  const s = summary?.data;
  const invData = inventory?.data;
  const netSalesMetric = s?.net_sales || s?.net_revenue;
  const ordersMetric = s?.orders || s?.orders_count;
  const ordersValue = Number(ordersMetric?.value ?? 0);

  const netSalesPctChange =
    netSalesMetric?.percentage_change ??
    s?.comparison?.net_sales?.percentage_change ??
    s?.comparison?.net_revenue?.percentage_change;

  const ordersPctChange =
    ordersMetric?.percentage_change ??
    s?.comparison?.orders?.percentage_change ??
    s?.comparison?.orders_count?.percentage_change;

  const grossProfitPctChange =
    s?.gross_profit?.percentage_change ??
    s?.comparison?.gross_profit?.percentage_change;

  const marginPctChange =
    s?.gross_margin?.percentage_change ??
    s?.comparison?.gross_margin?.percentage_change ??
    s?.comparison?.gross_margin_pct?.percentage_change;

  const grossMarginVal =
    s?.gross_margin?.value !== undefined && s?.gross_margin?.value !== null
      ? Number(s.gross_margin.value)
      : s?.gross_margin_pct !== undefined && s?.gross_margin_pct !== null
      ? Number(s.gross_margin_pct)
      : null;

  const hasInventoryData = Boolean(invData && (invData.total_skus ?? 0) > 0);

  const businessMetrics: MetricItem[] = [
    {
      label: 'NET REVENUE (EXCL. TAX)',
      value: formatCurrency(netSalesMetric?.value, true),
      change: netSalesPctChange !== null && netSalesPctChange !== undefined
        ? `${netSalesPctChange >= 0 ? '+' : ''}${formatPercent(netSalesPctChange)}`
        : undefined,
      changeType: (netSalesPctChange ?? 0) >= 0 ? 'positive' : 'negative',
      annotation: `${formatNumber(ordersValue)} orders (${formatCurrency(Number(netSalesMetric?.value ?? 0) * 1.08, true)} gross incl. 8% tax)`,
      onClick: () => onNavigate('/analytics'),
    },
    {
      label: 'GROSS MARGIN',
      value: grossMarginVal !== null ? `${grossMarginVal.toFixed(1)}%` : '—',
      change: marginPctChange !== null && marginPctChange !== undefined && grossMarginVal !== null
        ? `${marginPctChange >= 0 ? '+' : ''}${formatPercent(marginPctChange)}`
        : grossProfitPctChange !== null && grossProfitPctChange !== undefined && grossMarginVal !== null
        ? `${grossProfitPctChange >= 0 ? '+' : ''}${formatPercent(grossProfitPctChange)}`
        : undefined,
      changeType: (marginPctChange ?? grossProfitPctChange ?? 0) >= 0 ? 'positive' : 'negative',
      annotation: s?.gross_profit?.value !== null && s?.gross_profit?.value !== undefined
        ? `Profit: ${formatCurrency(s.gross_profit.value, true)}`
        : 'Incomplete cost data',
      onClick: () => onAskQuery('Why did gross margin change?'),
    },
    {
      label: 'COMMERCIAL ORDERS',
      value: formatNumber(ordersValue),
      change: ordersPctChange !== null && ordersPctChange !== undefined
        ? `${ordersPctChange >= 0 ? '+' : ''}${formatPercent(ordersPctChange)}`
        : undefined,
      changeType: (ordersPctChange ?? 0) >= 0 ? 'positive' : 'negative',
      annotation: s?.average_order_value?.value
        ? `AOV: ${formatCurrency(s.average_order_value.value, true)}`
        : 'Order volume',
      onClick: () => onNavigate('/analytics'),
    },
    {
      label: 'INVENTORY POSTURE',
      value: hasInventoryData
        ? ((invData?.out_of_stock_items_count ?? 0) === 0 ? 'Healthy' : 'Attention Required')
        : 'Not Ingested',
      changeType: hasInventoryData
        ? ((invData?.out_of_stock_items_count ?? 0) === 0 ? 'positive' : 'negative')
        : 'neutral',
      annotation: hasInventoryData
        ? `${invData?.low_stock_items_count ?? 0} low-stock SKUs flagged`
        : 'Connect inventory ledger',
      onClick: hasInventoryData
        ? () => onAskQuery('What is our inventory turnover ratio and stock health?')
        : () => onNavigate('/data'),
    },
  ];

  const signals: SignalData[] = [];
  if (grossMarginVal !== null && grossMarginVal !== undefined) {
    const isSalesExpanding = (netSalesPctChange ?? 0) >= 0;
    const volumeDesc = isSalesExpanding ? 'with sustained order volume' : 'amid volume contraction';
    signals.push({
      id: 'signal-margin',
      category: 'Margin Retention',
      severity: grossMarginVal < 25 ? 'warning' : 'positive',
      what: `Gross Margin registered at ${grossMarginVal.toFixed(1)}% ${volumeDesc}`,
      whyItMatters: isSalesExpanding
        ? 'Net sales volume expanded; monitor COGS and category mix shifts to maintain retention.'
        : 'Net sales volume contracted; evaluate pricing tiers and supplier cost structures to defend profit margins.',
      onInvestigate: () => onNavigate('/investigations'),
      onViewEvidence: () => setSelectedEvidence(summary?.evidence || null),
    });
  }

  const chartData = revenueSeries?.data?.points?.map((pt) => ({
    label: pt.period_label,
    value: pt.value,
  })) || [];

  return (
    <div className="space-y-6 sm:space-y-8 animate-in fade-in duration-200">
      <DemonstrationModeBanner onInspectData={() => setSelectedEvidence(summary?.evidence || null)} />

      {/* HEADER WITH UNIFIED / CLASSIC MODE TOGGLE */}
      <section className="p-5 sm:p-6 rounded-2xl bg-surface/70 border border-surface-elevated shadow-obsidian flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div className="space-y-1 max-w-2xl">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-cyan-950/60 border border-cyan-500/30 text-[10px] font-sans font-semibold text-cyan-300">
              <Radio className="w-2.5 h-2.5 text-cyan-400 animate-pulse" />
              <span>PHASE 5 UNIFIED EXECUTIVE WORKSPACE</span>
            </span>
            <span className="text-[11px] text-slate-400 font-sans hidden sm:inline">
              • Predictive Intelligence • Retention • Pulse • Finance Brain
            </span>
          </div>

          <h2 className="text-xl sm:text-2xl font-bold text-white font-sans tracking-tight">
            Executive Business Performance & Predictive Command
          </h2>

          <p className="text-xs text-slate-300 font-sans leading-relaxed">
            Synthesized view answering the eight core business questions with cross-domain financial and retention evidence.
          </p>
        </div>

        {/* View Mode Toggle & Cross-Domain Navigation */}
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <div className="inline-flex rounded-xl bg-void border border-surface-elevated p-1">
            <button
              onClick={() => setActiveViewMode('unified_executive')}
              className={`py-1 px-3 text-xs font-medium rounded-lg transition-colors ${
                activeViewMode === 'unified_executive'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Unified Command
            </button>
            <button
              onClick={() => setActiveViewMode('classic_telemetry')}
              className={`py-1 px-3 text-xs font-medium rounded-lg transition-colors ${
                activeViewMode === 'classic_telemetry'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Classic Telemetry
            </button>
          </div>

          <button
            onClick={() => onNavigate('/finance')}
            className="btn-secondary py-1.5 px-3 text-xs"
            title="Open NEXUS Finance Brain"
          >
            <Scale className="w-3.5 h-3.5 text-cyan-400" />
            <span>Finance Brain</span>
          </button>

          <button
            onClick={() => onNavigate('/retention')}
            className="btn-secondary py-1.5 px-3 text-xs"
            title="Open Customer Retention Center"
          >
            <Users className="w-3.5 h-3.5 text-emerald-400" />
            <span>Retention</span>
          </button>

          <button
            onClick={() => onNavigate('/pulse')}
            className="btn-secondary py-1.5 px-3 text-xs"
            title="Open Management Pulse Reports"
          >
            <Activity className="w-3.5 h-3.5 text-rose-400" />
            <span>Pulse</span>
          </button>
        </div>
      </section>

      {error && (
        <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-500/30 text-rose-300 text-xs flex items-center justify-between">
          <span>{error}</span>
          <button
            onClick={() => setShowErrorDetails(!showErrorDetails)}
            className="text-rose-400 underline font-mono text-[11px] ml-2"
          >
            {showErrorDetails ? 'Hide' : 'Details'}
          </button>
        </div>
      )}

      {/* VIEW MODE A: UNIFIED EXECUTIVE COMMAND (PHASE 5 CORE) */}
      {activeViewMode === 'unified_executive' && executiveOverview && (
        <div className="space-y-6">
          {/* Q1: HOW IS THE BUSINESS PERFORMING? */}
          <section className="space-y-3">
            <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
              <div className="flex items-center gap-2">
                <span className="w-5 h-5 rounded-full bg-cyan-950/80 border border-cyan-500/30 flex items-center justify-center text-[10px] font-bold text-cyan-300">
                  1
                </span>
                <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                  How Is The Business Performing?
                </h3>
              </div>
              <button
                onClick={() => onNavigate('/finance')}
                className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1 font-sans"
              >
                <span>Drill down into General Ledger</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              {Object.entries(executiveOverview.q1_performance).map(([k, m]) => (
                <div
                  key={k}
                  className="p-4 rounded-xl bg-surface/70 border border-surface-elevated space-y-2 shadow-sm"
                >
                  <div className="text-[11px] font-mono text-slate-400 uppercase">{m.label}</div>
                  <div className="text-lg sm:text-xl font-bold font-mono text-white truncate">{m.value}</div>
                  <div className="flex items-center justify-between text-[10px]">
                    <span className={`px-1.5 py-0.5 rounded font-mono ${
                      m.status === 'POSITIVE' ? 'bg-emerald-950/70 text-emerald-300' :
                      m.status === 'CRITICAL' ? 'bg-rose-950/70 text-rose-300' :
                      m.status === 'WARNING' ? 'bg-amber-950/70 text-amber-300' : 'bg-surface-elevated text-slate-300'
                    }`}>
                      {m.data_classification}
                    </span>
                    {m.change_pct !== null && m.change_pct !== undefined && (
                      <span className={`font-mono ${m.change_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {m.change_pct >= 0 ? `+${m.change_pct}` : m.change_pct}%
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Q2 & Q4: WHAT IS CHANGING & WHAT IS DRIVING REVENUE? */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Q2: What Is Changing? */}
            <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-4 shadow-obsidian">
              <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-violet-950/80 border border-violet-500/30 flex items-center justify-center text-[10px] font-bold text-violet-300">
                    2
                  </span>
                  <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                    What Is Changing?
                  </h3>
                </div>
                <button
                  onClick={() => onNavigate('/pulse')}
                  className="text-xs text-violet-400 hover:text-violet-300 flex items-center gap-1 font-sans"
                >
                  <span>View Pulse Brief</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                  <span className="text-[10px] font-mono text-slate-400 block">MoM REVENUE GROWTH</span>
                  {executiveOverview.q2_changes.mom_revenue_growth_pct !== null && executiveOverview.q2_changes.mom_revenue_growth_pct !== undefined ? (
                    <span className={`text-base font-bold font-mono ${executiveOverview.q2_changes.mom_revenue_growth_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {executiveOverview.q2_changes.mom_revenue_growth_pct >= 0 ? `+${executiveOverview.q2_changes.mom_revenue_growth_pct}` : executiveOverview.q2_changes.mom_revenue_growth_pct}%
                    </span>
                  ) : (
                    <span className="text-base font-bold font-mono text-slate-400">Unavailable</span>
                  )}
                  <p className="text-[10px] text-slate-500">Commercial transaction expansion</p>
                </div>
                <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                  <span className="text-[10px] font-mono text-slate-400 block">REPEAT BUYER PROPORTION</span>
                  <span className="text-base font-bold font-mono text-cyan-300">{executiveOverview.q2_changes.repeat_buyer_rate_pct}%</span>
                  <p className="text-[10px] text-slate-500">{executiveOverview.q2_changes.repeat_buyers_count} repeat / {executiveOverview.q2_changes.one_time_buyers_count} one-time</p>
                </div>
                <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                  <span className="text-[10px] font-mono text-slate-400 block">DAYS SALES OUTSTANDING (DSO)</span>
                  <span className="text-base font-bold font-mono text-amber-300">{executiveOverview.q2_changes.dso_movement}</span>
                  <p className="text-[10px] text-slate-500">Cash conversion velocity</p>
                </div>
                <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                  <span className="text-[10px] font-mono text-slate-400 block">AT-RISK RETENTION COHORT</span>
                  <span className="text-base font-bold font-mono text-emerald-400">{executiveOverview.q2_changes.at_risk_cohort_growth}</span>
                  <p className="text-[10px] text-slate-500">Cadence deviation trajectory</p>
                </div>
              </div>

              <p className="text-xs text-slate-300 font-sans leading-relaxed pt-1 border-t border-surface-elevated/60">
                {executiveOverview.q2_changes.working_capital_shift}
              </p>

              {predictiveTrends && (
                <div className="pt-2 border-t border-surface-elevated/60 flex items-center justify-between text-[11px] text-slate-400">
                  <span>Forecast Horizon: <strong className="text-cyan-300 font-mono">{predictiveTrends.time_series.filter(t => t.is_forecast).length} periods</strong></span>
                  <span className="font-mono text-slate-500">Seasonality: {predictiveTrends.seasonality_detected ? 'Detected' : 'Neutral'}</span>
                </div>
              )}
            </section>

            {/* Q4: What Is Driving Revenue Movement? */}
            <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-4 shadow-obsidian">
              <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-emerald-950/80 border border-emerald-500/30 flex items-center justify-center text-[10px] font-bold text-emerald-300">
                    4
                  </span>
                  <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                    What Is Driving Revenue Movement?
                  </h3>
                </div>
                <button
                  onClick={() => onNavigate('/forecasts')}
                  className="text-xs text-emerald-400 hover:text-emerald-300 flex items-center gap-1 font-sans"
                >
                  <span>Forecast Simulator</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Driver decomposition progress bars */}
              <div className="space-y-2.5 text-xs">
                <div>
                  <div className="flex justify-between text-slate-300 mb-1">
                    <span>Customer Volume Effect</span>
                    <span className="font-mono text-cyan-300">
                      {executiveOverview.q4_revenue_drivers.volume_effect_pct !== null && executiveOverview.q4_revenue_drivers.volume_effect_pct !== undefined
                        ? `${executiveOverview.q4_revenue_drivers.volume_effect_pct}%`
                        : 'Unavailable'}
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-void overflow-hidden">
                    <div
                      className="h-full bg-cyan-400 rounded-full"
                      style={{ width: `${Math.max(0, Math.min(100, executiveOverview.q4_revenue_drivers.volume_effect_pct ?? 0))}%` }}
                    />
                  </div>
                </div>
                <div>
                  <div className="flex justify-between text-slate-300 mb-1">
                    <span>Repurchase Cadence & Frequency</span>
                    <span className="font-mono text-emerald-300">
                      {executiveOverview.q4_revenue_drivers.cadence_frequency_effect_pct !== null && executiveOverview.q4_revenue_drivers.cadence_frequency_effect_pct !== undefined
                        ? `${executiveOverview.q4_revenue_drivers.cadence_frequency_effect_pct}%`
                        : 'Unavailable'}
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-void overflow-hidden">
                    <div
                      className="h-full bg-emerald-400 rounded-full"
                      style={{ width: `${Math.max(0, Math.min(100, executiveOverview.q4_revenue_drivers.cadence_frequency_effect_pct ?? 0))}%` }}
                    />
                  </div>
                </div>
                <div>
                  <div className="flex justify-between text-slate-300 mb-1">
                    <span>Average Order Value / Pricing</span>
                    <span className="font-mono text-violet-300">
                      {executiveOverview.q4_revenue_drivers.aov_pricing_effect_pct !== null && executiveOverview.q4_revenue_drivers.aov_pricing_effect_pct !== undefined
                        ? `${executiveOverview.q4_revenue_drivers.aov_pricing_effect_pct}%`
                        : 'Unavailable'}
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-void overflow-hidden">
                    <div
                      className="h-full bg-violet-400 rounded-full"
                      style={{ width: `${Math.max(0, Math.min(100, executiveOverview.q4_revenue_drivers.aov_pricing_effect_pct ?? 0))}%` }}
                    />
                  </div>
                </div>
              </div>

              <div className="pt-2 border-t border-surface-elevated/60 text-xs text-slate-300 font-sans leading-relaxed">
                {executiveOverview.q4_revenue_drivers.explanation}
              </div>
            </section>
          </div>

          {/* Q3: WHICH CUSTOMERS NEED ATTENTION? */}
          <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-4 shadow-obsidian">
            <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
              <div className="flex items-center gap-2">
                <span className="w-5 h-5 rounded-full bg-amber-950/80 border border-amber-500/30 flex items-center justify-center text-[10px] font-bold text-amber-300">
                  3
                </span>
                <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                  Which Customers Need Attention?
                </h3>
                <span className="px-2 py-0.5 rounded-full bg-amber-950/60 border border-amber-500/30 text-amber-300 text-[10px] font-mono">
                  {executiveOverview.q3_customers_needing_attention.length} Accounts
                </span>
              </div>
              <button
                onClick={() => onNavigate('/retention')}
                className="text-xs text-amber-400 hover:text-amber-300 flex items-center gap-1 font-sans"
              >
                <span>Open Full Retention Workspace</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            {executiveOverview.q3_customers_needing_attention.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs font-sans">
                  <thead>
                    <tr className="border-b border-surface-elevated/80 text-slate-400 text-[11px] font-mono">
                      <th className="py-2 px-3">CUSTOMER</th>
                      <th className="py-2 px-3">SEGMENT</th>
                      <th className="py-2 px-3 text-right">DAYS ELAPSED</th>
                      <th className="py-2 px-3 text-right">CADENCE RATIO</th>
                      <th className="py-2 px-3 text-right">LIFETIME SPEND</th>
                      <th className="py-2 px-3">URGENCY</th>
                      <th className="py-2 px-3">PROPOSED RETENTION ACTION</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-surface-elevated/40">
                    {executiveOverview.q3_customers_needing_attention.map((c) => (
                      <tr key={c.customer_id} className="hover:bg-surface-elevated/30 transition-colors">
                        <td className="py-2.5 px-3">
                          <div className="font-semibold text-white">{c.name}</div>
                          <div className="font-mono text-[10px] text-slate-500">{c.code}</div>
                        </td>
                        <td className="py-2.5 px-3">
                          <span className="px-2 py-0.5 rounded bg-surface border border-surface-elevated font-mono text-[10px] text-slate-300">
                            {c.segment}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                          {c.days_elapsed}d <span className="text-slate-500">(vs {c.baseline_cadence}d)</span>
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono font-bold text-amber-400">
                          {c.cadence_ratio}x
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono font-medium text-white">
                          {formatCurrency(c.total_lifetime_spend, true)}
                        </td>
                        <td className="py-2.5 px-3">
                          <span className={`px-2 py-0.5 rounded-full font-mono text-[10px] uppercase ${
                            c.urgency === 'immediate' ? 'bg-rose-950/70 text-rose-300 border border-rose-500/30' :
                            c.urgency === 'proactive' ? 'bg-amber-950/70 text-amber-300 border border-amber-500/30' :
                            'bg-surface-elevated text-slate-300'
                          }`}>
                            {c.urgency}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-slate-300 font-sans">
                          {c.proposed_retention_action.replace(/_/g, ' ')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-4 rounded-xl bg-surface/40 text-xs text-slate-400 italic">
                All repeat customer accounts are purchasing within normal baseline cadence windows. Single-order accounts are routed to standard onboarding nurture.
              </div>
            )}

            <div className="text-[11px] text-slate-500 font-sans border-t border-surface-elevated/50 pt-2 flex items-center justify-between">
              <span>* One-time buyers (&lt; 2 orders) are safeguarded against false churn alarms per the Five Essential Retention Capabilities.</span>
              <span className="text-cyan-400 font-mono">HITL Approval Required</span>
            </div>
          </section>

          {/* Q5 & Q6: EMERGING RISKS & INVESTIGATION TARGETS */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Q5: What Financial Risks Are Emerging? */}
            <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-4 shadow-obsidian">
              <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-rose-950/80 border border-rose-500/30 flex items-center justify-center text-[10px] font-bold text-rose-300">
                    5
                  </span>
                  <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                    What Financial Risks Are Emerging?
                  </h3>
                </div>
                <span className="px-2 py-0.5 rounded-full bg-surface-elevated text-[10px] font-mono text-slate-300">
                  {executiveOverview.q5_emerging_risks.length} Detected
                </span>
              </div>

              <div className="space-y-3">
                {executiveOverview.q5_emerging_risks.length > 0 ? (
                  executiveOverview.q5_emerging_risks.map((risk, idx) => (
                    <div key={idx} className="p-3.5 rounded-xl bg-void/60 border border-surface-elevated space-y-1.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-white font-sans flex items-center gap-1.5">
                          <AlertTriangle className={`w-3.5 h-3.5 ${
                            risk.severity === 'CRITICAL' ? 'text-rose-400' :
                            risk.severity === 'HIGH' ? 'text-amber-400' : 'text-cyan-400'
                          }`} />
                          {risk.title}
                        </span>
                        <span className={`px-2 py-0.5 rounded font-mono text-[10px] ${
                          risk.severity === 'CRITICAL' ? 'bg-rose-950/70 text-rose-300' :
                          risk.severity === 'HIGH' ? 'bg-amber-950/70 text-amber-300' : 'bg-surface-elevated text-slate-300'
                        }`}>
                          {risk.severity}
                        </span>
                      </div>
                      <p className="text-slate-300 font-sans">{risk.description}</p>
                      <div className="text-[11px] text-cyan-300/90 font-sans pt-1 border-t border-surface-elevated/40">
                        Mitigation: {risk.mitigation_recommendation}
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="p-4 rounded-xl bg-surface/40 text-xs text-slate-400 italic">
                    No critical liquidity, customer concentration, or AR aging risks detected for this accounting period.
                  </div>
                )}
              </div>
            </section>

            {/* Q6: What Should Management Investigate? */}
            <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-4 shadow-obsidian">
              <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-cyan-950/80 border border-cyan-500/30 flex items-center justify-center text-[10px] font-bold text-cyan-300">
                    6
                  </span>
                  <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                    What Should Management Investigate?
                  </h3>
                </div>
                <button
                  onClick={() => onNavigate('/investigations')}
                  className="text-xs text-cyan-400 hover:text-cyan-300 flex items-center gap-1 font-sans"
                >
                  <span>Launch Deep-Dive</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="space-y-3">
                {executiveOverview.q6_investigation_targets.length > 0 ? (
                  executiveOverview.q6_investigation_targets.map((target, idx) => (
                    <div key={idx} className="p-3.5 rounded-xl bg-void/60 border border-surface-elevated space-y-1.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-white font-sans flex items-center gap-1.5">
                          <SearchCode className="w-3.5 h-3.5 text-cyan-400" />
                          {target.title}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-surface border border-surface-elevated text-slate-400 font-mono text-[10px]">
                          {target.target_type}
                        </span>
                      </div>
                      <p className="text-slate-300 font-sans">{target.description}</p>
                      <div className="text-[11px] text-emerald-300/90 font-sans pt-1 border-t border-surface-elevated/40">
                        Action: {target.recommended_investigation_step}
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="p-4 rounded-xl bg-surface/40 text-xs text-slate-400 italic">
                    Financial Anomaly Radar confirms all posted ledger journals conform to double-entry integrity and Benford distribution standards.
                  </div>
                )}
              </div>
            </section>
          </div>

          {/* Q7: WHICH ACTIONS REQUIRE APPROVAL? (HITL GOVERNANCE) */}
          <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-4 shadow-obsidian">
            <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
              <div className="flex items-center gap-2">
                <span className="w-5 h-5 rounded-full bg-rose-950/80 border border-rose-500/30 flex items-center justify-center text-[10px] font-bold text-rose-300">
                  7
                </span>
                <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                  Which Actions Require Approval?
                </h3>
                <span className="px-2.5 py-0.5 rounded-full bg-rose-950/60 border border-rose-500/30 text-rose-300 text-[10px] font-mono">
                  {executiveOverview.q7_actions_requiring_approval.length} Pending Sign-Off
                </span>
              </div>
              <div className="flex items-center gap-1.5 text-[11px] font-mono text-slate-400">
                <Lock className="w-3 h-3 text-cyan-400" />
                <span>Non-Autonomous Boundary Active</span>
              </div>
            </div>

            {executiveOverview.q7_actions_requiring_approval.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {executiveOverview.q7_actions_requiring_approval.map((act) => (
                  <div
                    key={act.action_id}
                    className="p-4 rounded-xl bg-void/70 border border-surface-elevated hover:border-cyan-500/40 transition-colors space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-white font-sans truncate">{act.title}</span>
                      <span className="px-2 py-0.5 rounded bg-surface border border-surface-elevated font-mono text-[10px] text-cyan-300">
                        {act.domain}
                      </span>
                    </div>
                    <div className="text-slate-300 font-sans">
                      Impact: <span className="text-emerald-400 font-medium">{act.estimated_financial_impact}</span>
                    </div>
                    <div className="pt-2 border-t border-surface-elevated/50 flex items-center justify-between">
                      <span className="text-[10px] text-slate-500">Sign-Off Role: {act.required_role}</span>
                      <button
                        onClick={() => act.domain === 'CFO_DECISION' ? onNavigate('/finance?tab=decisions') : onNavigate('/retention')}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-950/70 border border-cyan-500/30 text-cyan-300 hover:text-white text-[11px] font-medium transition-colors"
                      >
                        <span>Review & Authorize</span>
                        <ArrowUpRight className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="p-4 rounded-xl bg-surface/40 text-xs text-slate-400 italic">
                All strategic CFO recommendations and customer retention proposals have been evaluated. No pending approvals remain.
              </div>
            )}
          </section>

          {/* Q8: HOW RELIABLE IS THE AVAILABLE EVIDENCE? */}
          <section className="p-5 rounded-2xl bg-surface/70 border border-surface-elevated space-y-3 shadow-obsidian text-xs">
            <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2">
              <div className="flex items-center gap-2">
                <span className="w-5 h-5 rounded-full bg-emerald-950/80 border border-emerald-500/30 flex items-center justify-center text-[10px] font-bold text-emerald-300">
                  8
                </span>
                <h3 className="text-sm font-bold text-white font-sans uppercase tracking-wider">
                  How Reliable Is The Available Evidence?
                </h3>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => onNavigate('/finance?tab=quality_gates')}
                  className={`px-2 py-0.5 rounded font-mono text-[10px] hover:underline ${
                    executiveOverview.q8_evidence_reliability.quality_gate_status === 'READY' ? 'bg-emerald-950/70 text-emerald-300' : 'bg-amber-950/70 text-amber-300'
                  }`}
                >
                  Quality Gate: {executiveOverview.q8_evidence_reliability.quality_gate_status}
                </button>
                <button
                  onClick={() => onNavigate('/pulse?tab=data_quality')}
                  className="px-2 py-0.5 rounded font-mono text-[10px] bg-surface-elevated text-cyan-300 hover:text-white"
                >
                  Pulse Monitor
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                <span className="text-[10px] font-mono text-slate-400 block">DATA SUFFICIENCY</span>
                <span className="text-sm font-bold font-mono text-cyan-300">{executiveOverview.q8_evidence_reliability.data_sufficiency}</span>
                <p className="text-[10px] text-slate-500">Confidence score: {(executiveOverview.q8_evidence_reliability.confidence_score * 100).toFixed(0)}%</p>
              </div>
              <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                <span className="text-[10px] font-mono text-slate-400 block">PROVENANCE SHA-256 HASH</span>
                <span className="text-[11px] font-mono text-slate-300 truncate block">
                  {executiveOverview.q8_evidence_reliability.lineage_provenance_hash || 'SHA-256 Registered in Lineage'}
                </span>
                <p className="text-[10px] text-slate-500">Immutable ledger audit fingerprint</p>
              </div>
              <div className="p-3 rounded-xl bg-void/60 border border-surface-elevated space-y-1">
                <span className="text-[10px] font-mono text-slate-400 block">POLICY / MODEL VERSION</span>
                <span className="text-sm font-bold font-mono text-emerald-300">{executiveOverview.q8_evidence_reliability.model_version}</span>
                <p className="text-[10px] text-slate-500">Local-first ₹0 operating budget</p>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-void/40 border border-surface-elevated/70 text-[11px] text-slate-400 font-sans leading-relaxed space-y-1">
              <p className="text-slate-300 font-semibold font-mono text-[10px] uppercase">Methodology & Causal Caveat:</p>
              <p>{executiveOverview.q8_evidence_reliability.causal_methodology_caveat}</p>
            </div>
          </section>
        </div>
      )}

      {/* VIEW MODE B: CLASSIC TELEMETRY VIEW */}
      {activeViewMode === 'classic_telemetry' && (
        <div className="space-y-6">
          <MetricStatement
            title="PRIMARY COMMERCIAL TELEMETRY"
            metrics={businessMetrics}
          />

          <section className="space-y-3">
            <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2.5">
              <div className="flex items-center gap-2">
                <h3 className="text-sm sm:text-base font-bold text-white font-sans flex items-center gap-2">
                  <Activity className="w-4 h-4 text-cyan-400" />
                  <span>Observed Variance Signals</span>
                </h3>
                <span className="px-2 py-0.5 rounded-full bg-surface-elevated text-slate-300 text-[10px] font-mono">
                  {signals.length} Active
                </span>
              </div>
            </div>
            <div className="space-y-3">
              {signals.map((sig) => (
                <SignalRow key={sig.id} signal={sig} />
              ))}
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <section className="lg:col-span-2 rounded-2xl bg-surface/70 border border-surface-elevated p-5 sm:p-6 space-y-4 shadow-obsidian">
              <div className="flex justify-between items-center border-b border-surface-elevated/80 pb-3">
                <h3 className="text-base font-bold text-white font-sans">Commercial Revenue Trajectory</h3>
                <button
                  onClick={() => setChartGranularity(chartGranularity === 'monthly' ? 'weekly' : 'monthly')}
                  className="btn-secondary py-1 px-2.5 text-xs font-mono"
                >
                  {chartGranularity === 'monthly' ? 'Monthly' : 'Weekly'}
                </button>
              </div>
              <div className="h-64 w-full">
                {chartData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" vertical={false} />
                      <XAxis dataKey="label" stroke="#64748B" fontSize={11} />
                      <YAxis stroke="#64748B" fontSize={11} tickFormatter={(v) => `${getGlobalCurrencySymbol()}${(v / 1000).toFixed(0)}K`} />
                      <Tooltip />
                      <Area type="monotone" dataKey="value" stroke="#06B6D4" strokeWidth={2.5} fill="#06B6D4" fillOpacity={0.15} />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-full flex items-center justify-center text-slate-500 text-xs">No chart points</div>
                )}
              </div>
            </section>

            <section className="rounded-2xl bg-surface/70 border border-surface-elevated p-5 sm:p-6 space-y-4 shadow-obsidian">
              <h3 className="text-base font-bold text-white font-sans">Category Contribution</h3>
              <div className="space-y-3">
                {categoryBreakdown?.data?.items?.slice(0, 4).map((cat, idx) => (
                  <div key={idx} className="space-y-1 text-xs">
                    <div className="flex justify-between text-slate-200">
                      <span>{cat.dimension_value}</span>
                      <span className="font-mono">{formatCurrency(cat.metric_value, true)}</span>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>
        </div>
      )}

      {/* Evidence Provenance Modal */}
      {selectedEvidence && (
        <EvidencePanel
          evidence={selectedEvidence}
          isOpen={Boolean(selectedEvidence)}
          onClose={() => setSelectedEvidence(null)}
          asModal
        />
      )}
    </div>
  );
};
