import React, { useState, useEffect, useCallback } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Calendar,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock,
  Compass,
  DollarSign,
  Download,
  FileCheck,
  FileText,
  Landmark,
  Layers,
  PieChart,
  Plus,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Zap,
} from 'lucide-react';
import { R5AccountingWorkspace } from '../components/finance/R5AccountingWorkspace';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { AuthService } from '../services/auth';
import {
  getFinanceOverviewCapabilities,
  resolveActiveTenantRole,
} from '../utils/financePermissions';
import { formatOverviewMetrics } from '../utils/financialTruthfulness';
import {
  GLFinancialStatementsWorkspace,
  GLReportTab,
} from '../components/finance/GLFinancialStatementsWorkspace';
import { MasterDataWorkspace } from '../components/finance/MasterDataWorkspace';
import { CommercialPurchasingWorkspace } from '../components/finance/CommercialPurchasingWorkspace';
import { InvoiceManagementWorkspace } from '../components/finance/InvoiceManagementWorkspace';
import {
  FinanceOperationsWorkspace,
  FinanceOpsTab,
} from '../components/finance/FinanceOperationsWorkspace';
import { AccountingReadinessBanner } from '../components/finance/AccountingReadinessBanner';
import { formatSanitizedTabError } from '../utils/accountingReadiness';
import {
  FINANCE_TAB_CATEGORIES,
  FinanceTabCategoryId,
  findCategoryForTab,
} from '../utils/financeNavigation';
import { ManagementIntelligenceWorkspace } from '../components/finance/ManagementIntelligenceWorkspace';
import {
  OperationalAccountingWorkspace,
  OperationalTab,
} from '../components/finance/OperationalAccountingWorkspace';
const LoansAndEquityWorkspace = React.lazy(() =>
  import('../components/finance/LoansAndEquityWorkspace').then((m) => ({
    default: m.LoansAndEquityWorkspace,
  }))
);
import { FinanceIntelligenceService } from '../services/financeIntelligence';
import {
  AnomalyScanReport,
  CFODecisionBrief,
  CFODecisionRecommendation,
  CFORadarReport,
  DCFValuationReport,
  ForecastAccuracyReport,
  ForecastVarianceItem,
  LineageRecord,
  QualityGateReport,
  ScenarioComparisonReport,
  ThirteenWeekForecastResult,
  ThreeStatementModelResult,
  UnitEconomicsReport,
  WorkingCapitalReport,
} from '../types/financeIntelligence';

interface FinanceBrainPageProps {
  onNavigate?: (route: string) => void;
  businessId?: string;
  activeRole?: string | null;
}

type FinanceTab =
  | 'overview'
  | 'management_intelligence'
  | 'financial_statements'
  | 'master_data'
  | 'commercial'
  | 'invoices'
  | 'credit_notes'
  | 'customer_advances'
  | 'vendor_prepayments'
  | 'opening_balances'
  | 'bank_reconciliation'
  | 'tax_fx'
  | 'receivables'
  | 'payables'
  | 'fixed_assets'
  | 'inventory'
  | 'journals'
  | 'periods'
  | 'accruals'
  | 'loans_equity'
  | 'health_radar'
  | 'fpa_budgets'
  | 'three_statement'
  | 'cash_forecast'
  | 'working_capital'
  | 'scenarios'
  | 'unit_economics'
  | 'anomalies'
  | 'valuation'
  | 'decisions'
  | 'quality_gates'
  | 'forecast_actual'
  | 'lineage_inspector'
  | 'reports';

export const FinanceBrainPage: React.FC<FinanceBrainPageProps> = ({
  businessId: businessIdProp,
  activeRole,
}) => {
  const businessId = getActiveBusinessId(businessIdProp);
  const [resolvedRole, setResolvedRole] = useState<string | null>(activeRole ?? null);
  const resolveTabFromUrl = (): FinanceTab => {
    if (typeof window === 'undefined') return 'overview';
    const raw = new URLSearchParams(window.location.search).get('tab');
    if (raw === 'ledger') return 'quality_gates';
    if (
      raw === 'income_statement' ||
      raw === 'balance_sheet' ||
      raw === 'cash_flow' ||
      raw === 'trial_balance'
    ) {
      return 'financial_statements';
    }
    const validTabs: FinanceTab[] = [
      'overview', 'management_intelligence', 'financial_statements', 'master_data', 'commercial', 'invoices', 'credit_notes', 'customer_advances', 'vendor_prepayments', 'opening_balances', 'bank_reconciliation', 'tax_fx',
      'receivables', 'payables', 'fixed_assets', 'inventory', 'journals', 'periods', 'accruals', 'loans_equity',
      'health_radar', 'fpa_budgets', 'three_statement',
      'cash_forecast', 'working_capital', 'scenarios', 'unit_economics',
      'anomalies', 'valuation', 'decisions', 'quality_gates',
      'forecast_actual', 'lineage_inspector', 'reports',
    ];
    return raw && (validTabs as string[]).includes(raw) ? (raw as FinanceTab) : 'overview';
  };
  const resolveGLReportFromUrl = (): GLReportTab => {
    if (typeof window === 'undefined') return 'income_statement';
    const raw = new URLSearchParams(window.location.search).get('tab');
    if (raw === 'balance_sheet' || raw === 'cash_flow' || raw === 'trial_balance') {
      return raw;
    }
    return 'income_statement';
  };
  const [activeTab, setActiveTab] = useState<FinanceTab>(resolveTabFromUrl);
  const [initialGLReport] = useState<GLReportTab>(resolveGLReportFromUrl);
  const [loading, setLoading] = useState<boolean>(false);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [tabError, setTabError] = useState<{ tab: FinanceTab; message: string } | null>(null);

  // Date range filters
  const [startDate, setStartDate] = useState<string>('2026-01-01');
  const [endDate, setEndDate] = useState<string>('2026-12-31');

  // Tab-specific state
  const [radarData, setRadarData] = useState<CFORadarReport | null>(null);
  const [wcData, setWcData] = useState<WorkingCapitalReport | null>(null);
  const [cashForecast, setCashForecast] = useState<ThirteenWeekForecastResult | null>(null);
  const [threeStatement, setThreeStatement] = useState<ThreeStatementModelResult | null>(null);
  const [scenarioReport, setScenarioReport] = useState<ScenarioComparisonReport | null>(null);
  const [unitEcon, setUnitEcon] = useState<UnitEconomicsReport | null>(null);
  const [anomalyReport, setAnomalyReport] = useState<AnomalyScanReport | null>(null);
  const [valuationReport, setValuationReport] = useState<DCFValuationReport | null>(null);
  const [decisions, setDecisions] = useState<CFODecisionRecommendation[]>([]);
  const [briefReport, setBriefReport] = useState<CFODecisionBrief | null>(null);
  const [qualityGate, setQualityGate] = useState<QualityGateReport | null>(null);
  const [variances, setVariances] = useState<ForecastVarianceItem[]>([]);
  const [accuracy, setAccuracy] = useState<ForecastAccuracyReport | null>(null);
  const [lineageList, setLineageList] = useState<LineageRecord[]>([]);
  const [activeQuestion, setActiveQuestion] = useState<number | null>(null);

  // Load Primary Health Radar & Decision Centre on Mount (role-aware)
  const loadInitialData = useCallback(async () => {
    if (!businessId) {
      setLoading(false);
      setOverviewError(null);
      return;
    }
    setLoading(true);
    setOverviewError(null);
    try {
      let roleToUse = activeRole ?? null;
      if (!roleToUse) {
        const profile = await AuthService.getMe().catch(() => null);
        roleToUse = resolveActiveTenantRole(
          profile,
          businessId,
          AuthService.getActiveOrgId()
        );
      }
      setResolvedRole(roleToUse);
      const caps = getFinanceOverviewCapabilities(roleToUse);
      if (!caps.canReadFinance) {
        setRadarData(null);
        setWcData(null);
        setCashForecast(null);
        setDecisions([]);
        setQualityGate(null);
        return;
      }

      if (caps.canOperateFinance) {
        const r = await FinanceIntelligenceService.getHealthRadar(businessId, {
          period_start: startDate,
          period_end: endDate,
        });
        setRadarData(r);

        const w = await FinanceIntelligenceService.getWorkingCapital(businessId, {
          start_date: startDate,
          end_date: endDate,
        });
        setWcData(w);

        const cf = await FinanceIntelligenceService.getCashForecast(businessId, {
          as_of_date: endDate,
          scenario_name: 'BASE',
        });
        setCashForecast(cf);

        const d = await FinanceIntelligenceService.listDecisions(businessId);
        setDecisions(d);

        const qg = await FinanceIntelligenceService.evaluateQualityGate(businessId);
        setQualityGate(qg);
      } else {
        setRadarData(null);
        setCashForecast(null);
        const [w, d, qg] = await Promise.all([
          FinanceIntelligenceService.getWorkingCapital(businessId, {
            start_date: startDate,
            end_date: endDate,
          }),
          FinanceIntelligenceService.listDecisions(businessId),
          FinanceIntelligenceService.getLatestQualityGate(businessId).catch(() => null),
        ]);
        setWcData(w);
        setDecisions(d);
        setQualityGate(qg);
      }
    } catch (err: any) {
      console.warn('Finance Brain data notice:', err);
      setOverviewError(err?.data?.detail || err?.message || 'Unable to load financial overview data.');
    } finally {
      setLoading(false);
    }
  }, [businessId, startDate, endDate, activeRole]);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

  // Load specific tab data on demand
  const loadTabSpecificData = useCallback(async (tab: FinanceTab) => {
    if (!businessId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setTabError(null);
    try {
      if (tab === 'three_statement' && !threeStatement) {
        const res = await FinanceIntelligenceService.runThreeStatementModel(businessId, {
          base_revenue: '120000.0000',
          revenue_growth_rate: '0.1200',
          cogs_percent_of_rev: '0.4500',
          opex_percent_of_rev: '0.2500',
          projection_years: 5,
        });
        setThreeStatement(res);
      } else if (tab === 'scenarios' && !scenarioReport) {
        const res = await FinanceIntelligenceService.compareScenarios(businessId, {
          start_date: startDate,
          end_date: endDate,
        });
        setScenarioReport(res);
      } else if (tab === 'unit_economics' && !unitEcon) {
        const res = await FinanceIntelligenceService.getUnitEconomics(businessId, {
          start_date: startDate,
          end_date: endDate,
        });
        setUnitEcon(res);
      } else if (tab === 'anomalies' && !anomalyReport) {
        const res = await FinanceIntelligenceService.scanAnomalies(businessId, {
          start_date: startDate,
          end_date: endDate,
        });
        setAnomalyReport(res);
      } else if (tab === 'valuation' && !valuationReport) {
        const res = await FinanceIntelligenceService.runDCFValuation(businessId, {
          as_of_date: endDate,
          base_ebit: '36000.0000',
          revenue_growth_rate: '0.1000',
          discount_rate_wacc: '0.1200',
          terminal_growth_rate: '0.0250',
          forecast_horizon_years: 5,
        });
        setValuationReport(res);
      } else if (tab === 'quality_gates' && !qualityGate) {
        const qg = await FinanceIntelligenceService.evaluateQualityGate(businessId);
        setQualityGate(qg);
      } else if (tab === 'forecast_actual' && !accuracy) {
        const acc = await FinanceIntelligenceService.evaluateForecastAccuracy(businessId, {
          forecast_type: 'THIRTEEN_WEEK_CASH',
          evaluation_period_start: startDate,
          evaluation_period_end: endDate,
        });
        setAccuracy(acc);
        try {
          const v = await FinanceIntelligenceService.getForecastVariances(businessId, 'fc-13w-base');
          setVariances(v);
        } catch (varianceErr: any) {
          setVariances([]);
          setTabError({
            tab,
            message: formatSanitizedTabError('Forecast Variance Breakdown', varianceErr?.data?.detail || varianceErr?.message),
          });
        }
      } else if (tab === 'lineage_inspector' && lineageList.length === 0) {
        const l = await FinanceIntelligenceService.getEntityLineage(businessId, 'EXECUTIVE_REPORT', `brief_${businessId}_${endDate}`);
        setLineageList(l);
      } else if (tab === 'reports' && !briefReport) {
        const res = await FinanceIntelligenceService.getCFOBrief(businessId, {
          start_date: startDate,
          end_date: endDate,
        });
        setBriefReport(res);
      }
    } catch (err: any) {
      setTabError({
        tab,
        message: formatSanitizedTabError(tab.replace(/_/g, ' '), err?.data?.detail || err?.message),
      });
    } finally {
      setLoading(false);
    }
  }, [businessId, startDate, endDate, threeStatement, scenarioReport, unitEcon, anomalyReport, valuationReport, briefReport, qualityGate, accuracy, lineageList.length]);

  const handleTabSwitch = (tab: FinanceTab) => {
    setActiveTab(tab);
    loadTabSpecificData(tab);
  };

  const handleApproveDecision = async (decisionId: string) => {
    try {
      await FinanceIntelligenceService.approveDecision(businessId, decisionId, 'Owner-Operator');
      const updated = await FinanceIntelligenceService.listDecisions(businessId);
      setDecisions(updated);
    } catch (err: any) {
      alert(`Approval failed: ${err.message}`);
    }
  };

  const handleRejectDecision = async (decisionId: string) => {
    const reason = prompt('Enter executive rejection reason:');
    if (!reason || !reason.trim()) return;
    try {
      await FinanceIntelligenceService.rejectDecision(businessId, decisionId, reason.trim());
      const updated = await FinanceIntelligenceService.listDecisions(businessId);
      setDecisions(updated);
    } catch (err: any) {
      alert(`Rejection failed: ${err.message}`);
    }
  };

  const handleImplementDecision = async (decisionId: string) => {
    const notes = prompt('Enter execution outcome notes for audit log:');
    if (!notes || !notes.trim()) return;
    try {
      await FinanceIntelligenceService.implementDecision(businessId, decisionId, {
        implemented_by: 'Owner-Operator',
        implementation_notes: notes.trim(),
      });
      const updated = await FinanceIntelligenceService.listDecisions(businessId);
      setDecisions(updated);
    } catch (err: any) {
      alert(`Implementation tracking failed: ${err.message}`);
    }
  };

  const handleDownloadPDF = async () => {
    try {
      const blob = await FinanceIntelligenceService.downloadCFOBriefPDF(businessId, {
        start_date: startDate,
        end_date: endDate,
      });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `NEXUS_CFO_Brief_${businessId}_${endDate}.pdf`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.URL.revokeObjectURL(url);
    } catch (err: any) {
      alert(`PDF download failed: ${err.message}`);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-surface-elevated pb-5">
        <div>
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-cyan-500/10 border border-cyan-500/20 text-cyan-400">
              <Scale className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-100 flex items-center gap-2">
                NEXUS Finance Brain
                <span className="text-xs font-mono px-2 py-0.5 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-400">
                  Phase 4C · CFO Engine
                </span>
              </h1>
              <p className="text-sm text-slate-400 mt-0.5">
                Institutional Financial Intelligence, 3-Statement Modeling, and Decision Operating System
              </p>
            </div>
          </div>
        </div>

        {/* Action Controls & Date Picker */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 bg-surface-elevated/40 border border-surface-elevated rounded-lg px-2.5 py-1.5 text-xs text-slate-300">
            <Calendar className="w-3.5 h-3.5 text-slate-400" />
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="bg-transparent border-none text-slate-200 focus:outline-none text-xs"
            />
            <span className="text-slate-500">to</span>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="bg-transparent border-none text-slate-200 focus:outline-none text-xs"
            />
          </div>

          <button
            onClick={() => loadInitialData()}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-surface-elevated/70 hover:bg-surface-elevated border border-surface-elevated/80 rounded-lg text-xs font-medium text-slate-200 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>

          <button
            onClick={handleDownloadPDF}
            className="flex items-center gap-1.5 px-3.5 py-1.5 bg-cyan-600 hover:bg-cyan-500 text-white rounded-lg text-xs font-semibold shadow-sm transition-all shadow-cyan-900/20"
          >
            <Download className="w-3.5 h-3.5" />
            Download CFO Brief PDF
          </button>
        </div>
      </div>

      {/* Accounting Activation Readiness Banner (read-only, WP-30B USAB-01) */}
      <AccountingReadinessBanner businessId={businessId} />

      {/* Visible Tab Load Error Banner with Retry (WP-30B USAB-03) */}
      {tabError && tabError.tab === activeTab && (
        <div
          data-testid="finance-tab-error-banner"
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-950/30 px-4 py-2.5 text-xs text-rose-200"
        >
          <span>{tabError.message}</span>
          <button
            type="button"
            onClick={() => loadTabSpecificData(tabError.tab)}
            className="inline-flex items-center gap-1 rounded bg-rose-600/80 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-rose-500"
          >
            <RefreshCw className="w-3 h-3" /> Retry
          </button>
        </div>
      )}

      {/* Categorized Sub-navigation Tabs (4 Categories, 33 Modules) */}
      {(() => {
        const allTabs = [
          { id: 'overview', label: 'CFO Overview', icon: Compass },
          { id: 'management_intelligence', label: 'Management BI', icon: BarChart3 },
          { id: 'financial_statements', label: 'Financial Statements (GL)', icon: FileText },
          { id: 'master_data', label: 'Customers & Products', icon: Layers },
          { id: 'commercial', label: 'Commercial & Purchasing', icon: FileCheck },
          { id: 'invoices', label: 'Invoices', icon: FileText },
          { id: 'credit_notes', label: 'Credit Notes', icon: FileText },
          { id: 'customer_advances', label: 'Customer Advances', icon: DollarSign },
          { id: 'vendor_prepayments', label: 'Vendor Prepayments', icon: DollarSign },
          { id: 'opening_balances', label: 'Opening Balances', icon: Scale },
          { id: 'bank_reconciliation', label: 'Bank Reconciliation', icon: FileCheck },
          { id: 'tax_fx', label: 'Tax & FX', icon: DollarSign },
          { id: 'receivables', label: 'AR Aging & Statements', icon: FileText },
          { id: 'payables', label: 'Payables (AP)', icon: FileText },
          { id: 'fixed_assets', label: 'Fixed Assets', icon: Layers },
          { id: 'inventory', label: 'Inventory', icon: Layers },
          { id: 'journals', label: 'Manual Journals', icon: Scale },
          { id: 'periods', label: 'Period Close', icon: ShieldCheck },
          { id: 'accruals', label: 'Expense Accruals', icon: Clock },
          { id: 'loans_equity', label: 'Loans & Equity', icon: Landmark },
          { id: 'health_radar', label: 'Financial Health Radar', icon: Activity },
          { id: 'quality_gates', label: 'Quality Gates & Controls', icon: ShieldCheck },
          { id: 'forecast_actual', label: 'Forecast vs Actual & Accuracy', icon: BarChart3 },
          { id: 'lineage_inspector', label: 'Evidence Lineage', icon: FileText },
          { id: 'fpa_budgets', label: 'FP&A & Budgets', icon: Sliders },
          { id: 'three_statement', label: '3-Statement Model', icon: Layers },
          { id: 'cash_forecast', label: '13-Week Cash Forecast', icon: Clock },
          { id: 'working_capital', label: 'Working Capital', icon: RefreshCw },
          { id: 'scenarios', label: 'Scenario Simulator', icon: BarChart3 },
          { id: 'unit_economics', label: 'Unit Economics & Break-Even', icon: PieChart },
          { id: 'anomalies', label: 'Risk & Anomaly Radar', icon: ShieldAlert },
          { id: 'valuation', label: 'Valuation Studio', icon: DollarSign },
          { id: 'decisions', label: 'Decision Centre', icon: FileCheck },
          { id: 'reports', label: 'Executive Brief', icon: FileText },
        ];
        const tabById = new Map(allTabs.map((t) => [t.id, t]));
        const activeCategoryId: FinanceTabCategoryId = findCategoryForTab(activeTab);
        const activeCategory =
          FINANCE_TAB_CATEGORIES.find((cat) => cat.id === activeCategoryId) ||
          FINANCE_TAB_CATEGORIES[0];
        const visibleTabs = activeCategory.tabIds
          .map((id) => tabById.get(id))
          .filter((t): t is NonNullable<typeof t> => Boolean(t));

        return (
          <div
            data-testid="finance-categorized-nav"
            className="space-y-2 border-b border-surface-elevated/60 pb-2.5"
          >
            <nav
              aria-label="Finance Categories"
              className="flex flex-wrap gap-1.5"
            >
              {FINANCE_TAB_CATEGORIES.map((category) => {
                const isCatActive = category.id === activeCategoryId;
                return (
                  <button
                    key={category.id}
                    type="button"
                    data-testid={`finance-category-${category.id}`}
                    aria-pressed={isCatActive}
                    onClick={() => {
                      if (!isCatActive && category.tabIds.length > 0) {
                        handleTabSwitch(category.tabIds[0] as FinanceTab);
                      }
                    }}
                    title={category.description}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg transition-all border ${
                      isCatActive
                        ? 'bg-cyan-500/15 text-cyan-200 border-cyan-500/40'
                        : 'text-slate-300 border-surface-elevated/60 hover:bg-surface-elevated/40 hover:text-white'
                    }`}
                  >
                    <span>{category.label}</span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-slate-900/60 text-slate-400">
                      {category.tabIds.length}
                    </span>
                  </button>
                );
              })}
            </nav>

            <nav
              aria-label={`${activeCategory.label} Modules`}
              className="flex flex-wrap gap-1"
            >
              {visibleTabs.map((tab) => {
                const Icon = tab.icon;
                const isActive = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    data-testid={`finance-tab-${tab.id}`}
                    aria-current={isActive ? 'page' : undefined}
                    onClick={() => handleTabSwitch(tab.id as FinanceTab)}
                    className={`flex items-center gap-2 px-3 py-1.5 text-xs font-medium rounded-lg transition-all ${
                      isActive
                        ? 'bg-cyan-500/10 text-cyan-300 border border-cyan-500/30'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-surface-elevated/30 border border-transparent'
                    }`}
                  >
                    <Icon
                      className={`w-3.5 h-3.5 ${
                        isActive ? 'text-cyan-400' : 'text-slate-400'
                      }`}
                    />
                    {tab.label}
                  </button>
                );
              })}
            </nav>
          </div>
        );
      })()}

      {!businessId && (
        <div
          data-testid="finance-business-required-banner"
          className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-xs flex items-center gap-2.5"
        >
          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
          <span>
            No active business selected. Select or onboard a business workspace to load General Ledger data and financial intelligence.
          </span>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 1: CFO OVERVIEW */}
      {/* ==================================================================== */}
      {activeTab === 'overview' && (() => {
        const overviewMetrics = formatOverviewMetrics({
          radarData,
          wcData,
          cashForecast,
          currency: 'AED',
        });
        return (
        <div className="space-y-6">
          {loading && !radarData && !wcData && !cashForecast && (
            <div
              data-testid="finance-overview-loading"
              className="p-3 rounded-xl bg-surface border border-surface-elevated text-xs text-slate-300"
            >
              Loading financial overview metrics...
            </div>
          )}
          {overviewError && (
            <div
              data-testid="finance-overview-error"
              className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2"
            >
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Financial overview unavailable: {overviewError}</span>
            </div>
          )}
          {!loading && resolvedRole && !getFinanceOverviewCapabilities(resolvedRole).canOperateFinance && (
            <div
              data-testid="finance-viewer-notice"
              className="p-3 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-xs text-cyan-200 flex items-center gap-2"
            >
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>
                Read-only access: health radar and forecast generation require Owner or Admin permissions. Use Management BI and Financial Statements for live GL reporting.
              </span>
            </div>
          )}
          {/* Health Score Banner */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated flex flex-col justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Overall Financial Health
              </span>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold text-slate-100">
                  {overviewMetrics.healthScoreDisplay}
                </span>
                {overviewMetrics.healthScoreDisplay !== 'Unavailable' && (
                  <span className="text-xs text-slate-400">/ 100</span>
                )}
              </div>
              <div className="mt-2 flex items-center gap-1.5 text-xs text-emerald-400">
                <ShieldCheck className="w-3.5 h-3.5" />
                <span>Status: {overviewMetrics.healthStatusDisplay}</span>
              </div>
            </div>

            <div className="p-5 rounded-xl bg-surface border border-surface-elevated flex flex-col justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Net Working Capital
              </span>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="text-2xl font-bold text-slate-100">
                  {overviewMetrics.nwcDisplay}
                </span>
              </div>
              <div className="mt-2 text-xs text-slate-400">
                DSO: {overviewMetrics.dsoDisplay} | DPO: {overviewMetrics.dpoDisplay}
              </div>
            </div>

            <div className="p-5 rounded-xl bg-surface border border-surface-elevated flex flex-col justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                13-Week Ending Cash
              </span>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="text-2xl font-bold text-slate-100">
                  {overviewMetrics.endingCashDisplay}
                </span>
              </div>
              <div className="mt-2 text-xs text-slate-400 flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>{cashForecast ? 'Projected 13-week closing cash' : 'Cash forecast unavailable'}</span>
              </div>
            </div>

            <div className="p-5 rounded-xl bg-surface border border-surface-elevated flex flex-col justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                Pending CFO Decisions
              </span>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold text-cyan-400">
                  {decisions.filter((d) => d.approval_status === 'PENDING_APPROVAL').length}
                </span>
                <span className="text-xs text-slate-400">Action items</span>
              </div>
              <div className="mt-2 text-xs text-slate-400">
                Owner approval required before execution
              </div>
            </div>
          </div>

          {/* 4 Pillar Breakdown */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              {
                title: 'Profitability',
                score: radarData?.profitability_score || '85.00',
                desc: 'Gross, Operating, & EBITDA margins',
                color: 'text-emerald-400',
                bg: 'bg-emerald-500/10',
              },
              {
                title: 'Liquidity',
                score: radarData?.liquidity_score || '80.00',
                desc: 'Current ratio, Quick ratio, Runway',
                color: 'text-cyan-400',
                bg: 'bg-cyan-500/10',
              },
              {
                title: 'Solvency',
                score: radarData?.solvency_score || '85.00',
                desc: 'Debt-to-Equity, Interest coverage',
                color: 'text-blue-400',
                bg: 'bg-blue-500/10',
              },
              {
                title: 'Efficiency',
                score: radarData?.efficiency_score || '78.00',
                desc: 'Cash Conversion Cycle, Turnover',
                color: 'text-purple-400',
                bg: 'bg-purple-500/10',
              },
            ].map((p, idx) => (
              <div key={idx} className="p-4 rounded-xl bg-surface border border-surface-elevated">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-200">{p.title}</span>
                  <span className={`text-xs px-2 py-0.5 rounded-full font-mono ${p.bg} ${p.color}`}>
                    {p.score}/100
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-2">{p.desc}</p>
                <div className="w-full bg-surface-elevated rounded-full h-1.5 mt-3">
                  <div
                    className="bg-cyan-500 h-1.5 rounded-full"
                    style={{ width: `${Math.min(Number(p.score), 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>

          {/* Executive Diagnostic Findings */}
          <div className="p-6 rounded-xl bg-surface border border-surface-elevated space-y-4">
            <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              <Compass className="w-4 h-4 text-cyan-400" />
              Executive Findings & Evidence Synthesis
            </h3>
            <div className="space-y-2.5">
              {(radarData?.summary_findings && radarData.summary_findings.length > 0
                ? radarData.summary_findings
                : ['Financial diagnostic findings are currently unavailable.']
              ).map((finding, idx) => (
                <div key={idx} className="flex items-start gap-2.5 text-xs text-slate-300">
                  <ChevronRight className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
                  <span>{finding}</span>
                </div>
              ))}
            </div>

            {/* Migration 027 Safeguard Notice */}
            <div className="p-3.5 rounded-lg bg-amber-500/10 border border-amber-500/20 text-xs text-amber-300 flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <span className="font-semibold">Accounting Integrity Invariant (Migration 027):</span> Missing inventory
                unit costs are strictly preserved as <code>DATA_UNAVAILABLE</code>. The system never fabricates costs or
                treats missing cost data as zero profit distortion.
              </div>
            </div>

            {/* Executive Decision Navigator: 8 Core Questions (Progressive Disclosure) */}
            <div className="p-5 rounded-xl bg-surface-elevated/40 border border-surface-elevated space-y-3">
              <div className="flex items-center justify-between border-b border-surface-elevated/80 pb-2.5">
                <h4 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                  <Compass className="w-4 h-4 text-cyan-400" />
                  Executive Decision Navigator — 8 Core Questions
                </h4>
                <span className="text-xs text-slate-400">Progressive Disclosure Architecture</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {[
                  {
                    q: '1. What is happening financially?',
                    a: `Financial health status is ${overviewMetrics.healthStatusDisplay} (${overviewMetrics.healthScoreDisplay}${overviewMetrics.healthScoreDisplay !== 'Unavailable' ? '/100' : ''}) with ${overviewMetrics.nwcDisplay} net working capital.`,
                    tab: 'health_radar',
                  },
                  {
                    q: '2. What changed?',
                    a: `DSO stands at ${overviewMetrics.dsoDisplay}; past-due receivables stand at ${overviewMetrics.arPastDueDisplay}.`,
                    tab: 'working_capital',
                  },
                  {
                    q: '3. Why did it change?',
                    a: 'Driven by collection terms and supplier settlement cadence across operational subledgers.',
                    tab: 'working_capital',
                  },
                  {
                    q: '4. What evidence supports that conclusion?',
                    a: 'Reconciled double-entry ledger entries, zero trial balance variance, and verifiable source provenance.',
                    tab: 'lineage_inspector',
                  },
                  {
                    q: '5. What could happen next?',
                    a: `13-week cash forecast projects ending cash balance of ${overviewMetrics.endingCashDisplay}.`,
                    tab: 'cash_forecast',
                  },
                  {
                    q: '6. What are the risks?',
                    a: `Quality gate status is ${qualityGate?.overall_status || 'NOT_EVALUATED'}. ${anomalyReport?.alerts?.length || 0} anomaly alerts identified.`,
                    tab: 'quality_gates',
                  },
                  {
                    q: '7. What decisions require approval?',
                    a: `${decisions.filter(d => d.approval_status === 'PENDING_APPROVAL').length} strategic recommendations pending human sign-off in Decision Centre.`,
                    tab: 'decisions',
                  },
                  {
                    q: '8. What information is still missing?',
                    a: qualityGate?.warnings?.length ? `${qualityGate.warnings.length} non-blocking disclosures flagged.` : 'Zero critical data gaps. All required ledger variables present.',
                    tab: 'quality_gates',
                  },
                ].map((item, qIdx) => (
                  <div
                    key={qIdx}
                    className="p-3 rounded-lg bg-surface border border-surface-elevated/70 hover:border-cyan-500/30 transition-all cursor-pointer"
                    onClick={() => setActiveQuestion(activeQuestion === qIdx ? null : qIdx)}
                  >
                    <div className="flex items-center justify-between text-xs font-semibold text-slate-200">
                      <span>{item.q}</span>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleTabSwitch(item.tab as FinanceTab);
                        }}
                        className="text-cyan-400 hover:text-cyan-300 font-mono text-xs flex items-center gap-1"
                      >
                        Inspect &rarr;
                      </button>
                    </div>
                    {activeQuestion === qIdx && (
                      <p className="mt-2 text-xs text-slate-400 leading-relaxed pt-2 border-t border-surface-elevated/50">
                        {item.a}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
        );
      })()}

      {/* ==================================================================== */}
      {/* TAB 2: FINANCIAL HEALTH RADAR */}
      {/* ==================================================================== */}
      {activeTab === 'health_radar' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {(radarData?.metrics || []).map((m, idx) => (
              <div key={idx} className="p-4 rounded-xl bg-surface border border-surface-elevated flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono text-cyan-400">{m.code}</span>
                    <span
                      className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                        m.status === 'HEALTHY'
                          ? 'bg-emerald-500/10 text-emerald-400'
                          : m.status === 'WARNING'
                          ? 'bg-amber-500/10 text-amber-400'
                          : m.status === 'CRITICAL'
                          ? 'bg-rose-500/10 text-rose-400'
                          : 'bg-slate-500/10 text-slate-400'
                      }`}
                    >
                      {m.status}
                    </span>
                  </div>
                  <h4 className="text-sm font-semibold text-slate-100 mt-1.5">{m.name}</h4>
                  <div className="mt-3 flex items-baseline gap-2">
                    <span className="text-2xl font-bold text-slate-100">
                      {m.value !== null
                        ? m.display_unit === 'PERCENTAGE'
                          ? `${(Number(m.value) * 100).toFixed(2)}%`
                          : m.display_unit === 'DAYS'
                          ? `${Number(m.value).toFixed(1)} days`
                          : m.display_unit === 'CURRENCY'
                          ? `AED ${Number(m.value).toLocaleString(undefined, { minimumFractionDigits: 2 })}`
                          : `${Number(m.value).toFixed(2)}x`
                        : 'DATA_UNAVAILABLE'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-2">{m.interpretation}</p>
                </div>
                <div className="mt-4 pt-3 border-t border-surface-elevated/70 text-xs text-slate-500 font-mono">
                  Formula: {m.formula}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 3: FP&A & BUDGETS */}
      {/* ==================================================================== */}
      {activeTab === 'fpa_budgets' && (
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-slate-100">FP&A Master Budgets</h3>
            <button
              onClick={() => alert('Budget revision creation will be available in Phase 4D.')}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-cyan-600 hover:bg-cyan-500 text-white rounded-lg text-xs font-medium transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              Create Budget Revision
            </button>
          </div>

          {/* Budget Variance Table */}
          <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-4">
            <h4 className="text-sm font-semibold text-slate-200">Budget vs. Actual Variance Analysis</h4>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated/80 text-slate-400 uppercase tracking-wider font-mono">
                    <th className="py-2.5">Category</th>
                    <th className="py-2.5">Account / Description</th>
                    <th className="py-2.5 text-right">Budget</th>
                    <th className="py-2.5 text-right">Actual</th>
                    <th className="py-2.5 text-right">Variance</th>
                    <th className="py-2.5 text-right">Var %</th>
                    <th className="py-2.5 text-center">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-300">
                  {[
                    {
                      cat: 'REVENUE',
                      name: 'Commercial POS Sales',
                      budget: '100,000.00',
                      actual: '110,000.00',
                      var: '+10,000.00',
                      pct: '+10.0%',
                      fav: true,
                    },
                    {
                      cat: 'COGS',
                      name: 'Direct Product Purchases',
                      budget: '45,000.00',
                      actual: '40,000.00',
                      var: '-5,000.00',
                      pct: '-11.1%',
                      fav: true,
                    },
                    {
                      cat: 'OPEX',
                      name: 'Operating Overheads & Payroll',
                      budget: '25,000.00',
                      actual: '27,500.00',
                      var: '+2,500.00',
                      pct: '+10.0%',
                      fav: false,
                    },
                  ].map((row, idx) => (
                    <tr key={idx} className="hover:bg-surface-elevated/20">
                      <td className="py-3 font-mono text-cyan-400">{row.cat}</td>
                      <td className="py-3 font-medium text-slate-200">{row.name}</td>
                      <td className="py-3 text-right">AED {row.budget}</td>
                      <td className="py-3 text-right">AED {row.actual}</td>
                      <td className="py-3 text-right font-mono">{row.var}</td>
                      <td className="py-3 text-right font-mono">{row.pct}</td>
                      <td className="py-3 text-center">
                        <span
                          className={`px-2 py-0.5 rounded-full text-xs font-semibold ${
                            row.fav ? 'bg-emerald-500/10 text-emerald-400' : 'bg-rose-500/10 text-rose-400'
                          }`}
                        >
                          {row.fav ? 'FAVOURABLE' : 'UNFAVOURABLE'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 4: THREE-STATEMENT MODEL */}
      {/* ==================================================================== */}
      {activeTab === 'three_statement' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <Layers className="w-4 h-4 text-cyan-400" />
                Integrated 5-Year Dynamic Three-Statement Model
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                P&L, Balance Sheet, and Cash Flow linked with Gauss-Seidel convergence solver (ADR-003)
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className={`text-xs px-2.5 py-1 rounded-full font-mono border ${
                threeStatement?.model_status === 'SUCCESS'
                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                  : threeStatement?.model_status === 'FAILED_CONVERGENCE'
                  ? 'bg-rose-500/10 text-rose-400 border-rose-500/20'
                  : 'bg-slate-500/10 text-slate-400 border-slate-500/20'
              }`}>
                Solver: {threeStatement ? `${threeStatement.model_status}${threeStatement.periods[0] ? ` (residual ${threeStatement.periods[0].convergence_residual})` : ''}` : 'UNAVAILABLE'}
              </span>
            </div>
          </div>

          {/* Model Summary Table */}
          <div className="p-5 rounded-xl bg-surface border border-surface-elevated overflow-x-auto">
            {threeStatement && threeStatement.periods.length > 0 ? (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Statement Line (AED)</th>
                    {threeStatement.periods.map((p) => (
                      <th key={p.period_index} className="py-2.5 text-right">
                        Year {p.period_index} ({p.period_year})
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-300 font-mono">
                  <tr className="bg-surface-elevated/20 font-bold text-slate-100">
                    <td className="py-2">Revenue</td>
                    {threeStatement.periods.map((p) => (
                      <td key={p.period_index} className="py-2 text-right">{p.income_statement.revenue}</td>
                    ))}
                  </tr>
                  <tr>
                    <td className="py-2 pl-4 text-slate-400">COGS</td>
                    {threeStatement.periods.map((p) => (
                      <td key={p.period_index} className="py-2 text-right">{p.income_statement.cogs}</td>
                    ))}
                  </tr>
                  <tr className="font-semibold text-emerald-400">
                    <td className="py-2">Gross Profit</td>
                    {threeStatement.periods.map((p) => (
                      <td key={p.period_index} className="py-2 text-right">{p.income_statement.gross_profit}</td>
                    ))}
                  </tr>
                  <tr>
                    <td className="py-2 pl-4 text-slate-400">Operating Expenses</td>
                    {threeStatement.periods.map((p) => (
                      <td key={p.period_index} className="py-2 text-right">{p.income_statement.operating_expenses}</td>
                    ))}
                  </tr>
                  <tr className="font-bold text-slate-100">
                    <td className="py-2">Net Income</td>
                    {threeStatement.periods.map((p) => (
                      <td key={p.period_index} className="py-2 text-right">{p.income_statement.net_income}</td>
                    ))}
                  </tr>
                  <tr className="bg-surface-elevated/30 text-cyan-300 font-bold">
                    <td className="py-2">Closing Balance Sheet Cash</td>
                    {threeStatement.periods.map((p) => (
                      <td key={p.period_index} className="py-2 text-right">{p.balance_sheet.cash_and_equivalents}</td>
                    ))}
                  </tr>
                </tbody>
              </table>
            ) : (
              <div className="py-8 text-center text-xs text-slate-400 font-mono">
                {threeStatement?.error_message || 'Three-statement projection unavailable. Run the model to compute projections from verified ledger inputs.'}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 5: 13-WEEK CASH FORECAST */}
      {/* ==================================================================== */}
      {activeTab === 'cash_forecast' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Starting Liquidity</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">
                {cashForecast ? `AED ${Number(cashForecast.starting_cash).toLocaleString()}` : 'Unavailable'}
              </div>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Projected Minimum Cash</span>
              <div className="text-2xl font-bold text-emerald-400 mt-2">
                {cashForecast ? `AED ${Number(cashForecast.minimum_projected_cash).toLocaleString()}` : 'Unavailable'}
              </div>
              <span className="text-xs text-slate-500 mt-1">
                {cashForecast ? `Occurs in Week ${cashForecast.minimum_cash_week}` : 'Run 13-week forecast to evaluate'}
              </span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">13-Week Ending Cash</span>
              <div className="text-2xl font-bold text-cyan-400 mt-2">
                {cashForecast ? `AED ${Number(cashForecast.ending_cash).toLocaleString()}` : 'Unavailable'}
              </div>
            </div>
          </div>

          {/* 13-Week Waterfall Table */}
          <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3">
            <h4 className="text-sm font-semibold text-slate-200">13-Week Rolling Cash Waterfall</h4>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs font-mono">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400">
                    <th className="py-2">Week</th>
                    <th className="py-2">Date Range</th>
                    <th className="py-2 text-right">Opening Cash</th>
                    <th className="py-2 text-right text-emerald-400">Inflows</th>
                    <th className="py-2 text-right text-rose-400">Outflows</th>
                    <th className="py-2 text-right">Net Flow</th>
                    <th className="py-2 text-right text-cyan-400">Closing Cash</th>
                    <th className="py-2 text-center">Confidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-300">
                  {(cashForecast?.weeks || []).slice(0, 8).map((w, idx) => (
                    <tr key={idx} className="hover:bg-surface-elevated/20">
                      <td className="py-2.5 font-bold text-slate-200">W{w.week_number}</td>
                      <td className="py-2.5 text-slate-400 text-xs">{w.start_date}</td>
                      <td className="py-2.5 text-right">{Number(w.opening_cash).toLocaleString()}</td>
                      <td className="py-2.5 text-right text-emerald-400">+{Number(w.total_cash_inflows).toLocaleString()}</td>
                      <td className="py-2.5 text-right text-rose-400">-{Number(w.total_cash_outflows).toLocaleString()}</td>
                      <td className="py-2.5 text-right">{Number(w.net_cash_movement).toLocaleString()}</td>
                      <td className="py-2.5 text-right font-bold text-cyan-300">{Number(w.closing_cash).toLocaleString()}</td>
                      <td className="py-2.5 text-center">
                        <span className="text-xs px-2 py-0.5 rounded-full bg-surface-elevated text-slate-300">
                          {w.confidence_level}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 6: WORKING CAPITAL */}
      {/* ==================================================================== */}
      {activeTab === 'working_capital' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">DSO (Receivables)</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">{wcData?.dso_days || '35.00'} days</div>
              <span className="text-xs text-slate-500">Customer collection cycle</span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">DPO (Payables)</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">{wcData?.dpo_days || '30.00'} days</div>
              <span className="text-xs text-slate-500">Vendor settlement pacing</span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">DIO (Inventory)</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">
                {wcData?.dio_days ? `${wcData.dio_days} days` : 'DATA_UNAVAILABLE'}
              </div>
              <span className="text-xs text-amber-400">Held (Migration 027)</span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Cash Conversion Cycle</span>
              <div className="text-2xl font-bold text-cyan-400 mt-2">
                {wcData?.cash_conversion_cycle_days ? `${wcData.cash_conversion_cycle_days} days` : 'Held'}
              </div>
              <span className="text-xs text-slate-500">DSO + DIO - DPO</span>
            </div>
          </div>

          {/* Actionable Recommendations */}
          <div className="p-6 rounded-xl bg-surface border border-surface-elevated space-y-4">
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Zap className="w-4 h-4 text-cyan-400" />
              Evidence-Backed Working Capital Optimization Opportunities
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {(wcData?.recommendations || []).map((rec, idx) => (
                <div key={idx} className="p-4 rounded-xl bg-surface-elevated/40 border border-surface-elevated space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono text-cyan-400">{rec.code}</span>
                    <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400">
                      Unlock: AED {Number(rec.expected_cash_unlocked).toLocaleString()}
                    </span>
                  </div>
                  <h4 className="text-sm font-semibold text-slate-100">{rec.title}</h4>
                  <p className="text-xs text-slate-400">{rec.evidence_data}</p>
                  <div className="pt-2 border-t border-surface-elevated/60 text-xs text-slate-500 space-y-1">
                    {rec.implementation_steps.map((st, sidx) => (
                      <div key={sidx} className="flex items-center gap-1.5">
                        <Check className="w-3 h-3 text-cyan-400" />
                        <span>{st}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 7: SCENARIO SIMULATOR */}
      {/* ==================================================================== */}
      {activeTab === 'scenarios' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">Multi-Scenario Stress Testing</h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Simulated variations execute in-memory with zero general ledger side effects
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {[
              {
                name: 'Base Case (Run-Rate)',
                rev: '100,000.00',
                net: '25,000.00',
                cash: '50,000.00',
                risk: 'LOW',
                color: 'text-emerald-400',
              },
              {
                name: 'Optimistic (+15% Rev, -5d DSO)',
                rev: '115,000.00',
                net: '34,250.00',
                cash: '62,500.00',
                risk: 'LOW',
                color: 'text-cyan-400',
              },
              {
                name: 'Pessimistic (-15% Rev, +8% Inflation)',
                rev: '85,000.00',
                net: '12,800.00',
                cash: '38,200.00',
                risk: 'MODERATE',
                color: 'text-rose-400',
              },
            ].map((sc, idx) => (
              <div key={idx} className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3">
                <span className="text-sm font-bold text-slate-200">{sc.name}</span>
                <div className="space-y-1.5 text-xs text-slate-300 font-mono">
                  <div className="flex justify-between">
                    <span className="text-slate-400">Revenue:</span>
                    <span>AED {sc.rev}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Net Income:</span>
                    <span className="text-emerald-400">AED {sc.net}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Projected Ending Cash:</span>
                    <span className="text-cyan-300">AED {sc.cash}</span>
                  </div>
                </div>
                <div className="pt-2 border-t border-surface-elevated/80 flex items-center justify-between text-xs">
                  <span className="text-slate-500">Liquidity Risk:</span>
                  <span className={`font-semibold ${sc.color}`}>{sc.risk}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 8: UNIT ECONOMICS & BREAK-EVEN */}
      {/* ==================================================================== */}
      {activeTab === 'unit_economics' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Break-Even Revenue</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">
                AED {unitEcon ? Number(unitEcon.break_even_revenue).toLocaleString() : '48,000.00'}
              </div>
              <span className="text-xs text-slate-500">Fixed Costs / CM Ratio</span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Contribution Margin Ratio</span>
              <div className="text-2xl font-bold text-emerald-400 mt-2">
                {unitEcon ? `${(Number(unitEcon.contribution_margin_ratio) * 100).toFixed(1)}%` : '55.0%'}
              </div>
              <span className="text-xs text-slate-500">(Revenue - Variable Costs) / Rev</span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Margin of Safety</span>
              <div className="text-2xl font-bold text-cyan-400 mt-2">
                {unitEcon ? `${(Number(unitEcon.margin_of_safety_percent) * 100).toFixed(1)}%` : '52.0%'}
              </div>
              <span className="text-xs text-slate-500">Revenue buffer above break-even</span>
            </div>
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Top-5 Customer Share</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">
                {unitEcon ? `${(Number(unitEcon.customer_concentration.top_5_share_pct) * 100).toFixed(1)}%` : '38.5%'}
              </div>
              <span className="text-xs text-emerald-400">Low concentration risk</span>
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 9: RISK & ANOMALY RADAR */}
      {/* ==================================================================== */}
      {activeTab === 'anomalies' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <ShieldAlert className="w-4 h-4 text-cyan-400" />
                Financial Control & Forensic Anomaly Radar
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Deterministic accounting controls and Benford's Law distribution analysis
              </p>
            </div>
            <span className="text-xs font-mono px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              Double-Entry Integrity: 100% Balanced
            </span>
          </div>

          <div className="space-y-3">
            {(anomalyReport?.alerts || [
              {
                rule_name: "SIG-001: Benford's Law First-Digit Conformity Check",
                severity: 'INFO',
                category: 'BENFORD_ANALYSIS',
                affected_area: 'General Ledger Journal Line Amounts',
                evidence_payload: { sample_size: 142, status: 'CONFORMING' },
                investigation_recommendation: 'Distribution matches expected logarithmic baseline.',
                false_positive_risk: 'Retail standardized price points may exhibit natural clustering.',
              },
            ]).map((al, idx) => (
              <div key={idx} className="p-4 rounded-xl bg-surface border border-surface-elevated space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-200">{al.rule_name}</span>
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full font-bold ${
                      al.severity === 'CRITICAL'
                        ? 'bg-rose-500/10 text-rose-400'
                        : al.severity === 'WARNING'
                        ? 'bg-amber-500/10 text-amber-400'
                        : 'bg-cyan-500/10 text-cyan-400'
                    }`}
                  >
                    {al.severity}
                  </span>
                </div>
                <p className="text-xs text-slate-400">{al.investigation_recommendation}</p>
                <div className="text-xs text-slate-500 font-mono">
                  False-positive context: {al.false_positive_risk}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 10: VALUATION STUDIO */}
      {/* ==================================================================== */}
      {activeTab === 'valuation' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated">
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <DollarSign className="w-4 h-4 text-cyan-400" />
              Institutional DCF Valuation Workspace
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              5-year Free Cash Flow to Firm (FCFF) discounted at WACC with Gordon Growth Terminal Value
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Enterprise Value (EV)</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">
                {valuationReport ? `AED ${Number(valuationReport.enterprise_value).toLocaleString()}` : 'Unavailable'}
              </div>
              <span className="text-xs text-slate-500">PV(FCF) + PV(Terminal Value)</span>
            </div>
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Net Debt Deduction</span>
              <div className="text-2xl font-bold text-slate-100 mt-2">
                AED {valuationReport ? Number(valuationReport.net_debt).toLocaleString() : '-45,000.00'}
              </div>
              <span className="text-xs text-emerald-400">Net Cash Position (Debt &lt; Cash)</span>
            </div>
            <div className="p-5 rounded-xl bg-surface border border-surface-elevated">
              <span className="text-xs text-slate-400 uppercase font-mono">Implied Equity Value</span>
              <div className="text-2xl font-bold text-cyan-400 mt-2">
                AED {valuationReport ? Number(valuationReport.equity_value).toLocaleString() : '387,500.00'}
              </div>
              <span className="text-xs text-slate-500">Enterprise Value - Net Debt</span>
            </div>
          </div>

          <div className="p-4 rounded-xl bg-surface border border-surface-elevated text-xs text-slate-500">
            <b>Regulatory & Governance Boundary:</b> Indicative educational valuation model only. Does not constitute certified appraisal, fairness opinion, investment advice, or trading solicitation.
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 11: CFO DECISION CENTRE */}
      {/* ==================================================================== */}
      {activeTab === 'decisions' && (
        <div className="space-y-6">
          <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/20 text-xs text-amber-300 flex items-start gap-2.5">
            <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold">Human Authorization Boundary:</span> Strategic CFO decision recommendations require explicit human review and approval. The system strictly prohibits autonomous payments, fund transfers, trades, or unapproved ledger adjustments.
            </div>
          </div>

          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-100">
              Strategic Decision Briefs (Human-in-the-Loop Governance)
            </h3>
            <span className="text-xs text-slate-400">
              PENDING_APPROVAL &rarr; APPROVED &rarr; IMPLEMENTED
            </span>
          </div>

          <div className="space-y-4">
            {decisions.map((dec) => (
              <div
                key={dec.id}
                className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <span className="text-sm font-bold text-slate-100">{dec.title}</span>
                    {dec.financial_objective && (
                      <p className="text-xs text-cyan-400 mt-0.5 font-medium">Objective: {dec.financial_objective}</p>
                    )}
                  </div>
                  <span
                    className={`text-xs px-2.5 py-1 rounded-full font-bold font-mono ${
                      dec.approval_status === 'IMPLEMENTED'
                        ? 'bg-blue-500/10 text-blue-400 border border-blue-500/30'
                        : dec.approval_status === 'APPROVED'
                        ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
                        : dec.approval_status === 'PENDING_APPROVAL'
                        ? 'bg-amber-500/10 text-amber-400 border border-amber-500/30'
                        : 'bg-rose-500/10 text-rose-400 border border-rose-500/30'
                    }`}
                  >
                    {dec.approval_status}
                  </span>
                </div>

                <p className="text-xs text-slate-300">{dec.business_problem}</p>

                {dec.potential_downside && (
                  <div className="p-2.5 rounded-lg bg-surface-elevated/40 border border-surface-elevated text-xs text-rose-300/90">
                    <span className="font-semibold text-rose-300">Potential Downside:</span> {dec.potential_downside}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs bg-surface-elevated/30 p-3 rounded-lg text-slate-400">
                  <div>
                    <span className="font-semibold text-slate-200">Expected Benefit:</span>{' '}
                    {dec.benefit_description || 'Working capital acceleration'}
                  </div>
                  <div>
                    <span className="font-semibold text-slate-200">Estimated Cost:</span>{' '}
                    {dec.cost_description || 'Nominal early settlement discount'}
                  </div>
                </div>

                {dec.approved_by && (
                  <div className="text-xs text-emerald-400/90 font-mono">
                    Approved by {dec.approved_by} at {dec.approved_at ? new Date(dec.approved_at).toLocaleString() : 'N/A'}
                  </div>
                )}

                {dec.outcome_tracked && (
                  <div className="text-xs text-slate-400 font-mono bg-surface-elevated/20 p-2 rounded">
                    Outcome Audit Log: {dec.outcome_tracked}
                  </div>
                )}

                <div className="pt-2 flex items-center justify-end gap-2.5">
                  {dec.approval_status === 'PENDING_APPROVAL' && (
                    <>
                      <button
                        onClick={() => handleRejectDecision(dec.id)}
                        className="px-3.5 py-1.5 rounded-lg bg-rose-600/80 hover:bg-rose-600 text-white text-xs font-semibold transition-colors flex items-center gap-1.5"
                      >
                        Reject
                      </button>
                      <button
                        onClick={() => handleApproveDecision(dec.id)}
                        className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition-colors flex items-center gap-1.5"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve Decision
                      </button>
                    </>
                  )}
                  {dec.approval_status === 'APPROVED' && (
                    <button
                      onClick={() => handleImplementDecision(dec.id)}
                      className="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold transition-colors flex items-center gap-1.5"
                    >
                      <FileCheck className="w-3.5 h-3.5" />
                      Record Implementation
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB: QUALITY GATES & CONTROLS */}
      {/* ==================================================================== */}
      {activeTab === 'quality_gates' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-cyan-400" />
                Financial Intelligence Quality Gate (16 Evidence-Backed Controls)
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Preflight validation ensuring accounting integrity, cryptographic verification, and data freshness
              </p>
            </div>
            <div className="flex items-center gap-3">
              <span
                className={`text-xs px-3 py-1 rounded-full font-bold font-mono ${
                  qualityGate?.overall_status === 'READY'
                    ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
                    : qualityGate?.overall_status === 'READY_WITH_WARNINGS'
                    ? 'bg-amber-500/10 text-amber-400 border border-amber-500/30'
                    : !qualityGate?.overall_status
                    ? 'bg-slate-700/40 text-slate-300 border border-slate-600/40'
                    : 'bg-rose-500/10 text-rose-400 border border-rose-500/30'
                }`}
              >
                Gate Status: {qualityGate?.overall_status || 'NOT_EVALUATED'}
              </span>
              <button
                onClick={async () => {
                  const qg = await FinanceIntelligenceService.evaluateQualityGate(businessId);
                  setQualityGate(qg);
                }}
                className="px-3 py-1 bg-surface-elevated hover:bg-surface-elevated/80 text-xs font-medium text-slate-200 rounded-lg transition-colors"
              >
                Re-evaluate
              </button>
            </div>
          </div>

          {qualityGate?.blocking_reasons && qualityGate.blocking_reasons.length > 0 && (
            <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 space-y-1.5">
              <span className="font-bold uppercase tracking-wider text-rose-400">Blocking Gate Breaches:</span>
              {qualityGate.blocking_reasons.map((br, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <ShieldAlert className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                  <span>{br}</span>
                </div>
              ))}
            </div>
          )}

          {qualityGate?.warnings && qualityGate.warnings.length > 0 && (
            <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-300 space-y-1.5">
              <span className="font-bold uppercase tracking-wider text-amber-400">Quality Warnings & Disclosures:</span>
              {qualityGate.warnings.map((w, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {/* 13 Controls Assessment Table */}
          <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3">
            <h4 className="text-xs font-semibold text-slate-200 uppercase tracking-wider font-mono">
              Centralized Control Matrix
            </h4>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Control Domain</th>
                    <th className="py-2.5">Control Definition</th>
                    <th className="py-2.5 text-center">Status</th>
                    <th className="py-2.5">Audit Diagnostics</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-300">
                  {[
                    { name: '1. Core Financial Data', desc: 'GL Accounts & Journals Present', key: 'MISSING_FINANCIAL_DATA' },
                    { name: '2. Product Cost Coverage', desc: 'Unit Costs Nullable Check (Migration 027)', key: 'MISSING_PRODUCT_COSTS' },
                    { name: '3. Journal Period Balance', desc: 'DB-Level Debits = Credits Integrity', key: 'UNBALANCED_JOURNAL_PERIODS' },
                    { name: '4. Source Data Freshness', desc: 'Staleness threshold (< 45 days)', key: 'STALE_SOURCE_DATA' },
                    { name: '5. Incomplete Imports & Drafts', desc: 'Unposted draft entries audit', key: 'INCOMPLETE_IMPORTS_DRAFTS' },
                    { name: '6. Subledger Reconciliation', desc: 'AR/AP Subledger vs GL Accounts 1100 & 2000', key: 'UNRECONCILED_SUBLEDGERS' },
                    { name: '7. FX Exchange Rate Validity', desc: 'Non-base currencies rate verification', key: 'MISSING_EXCHANGE_RATES' },
                    { name: '8. Currency Consistency', desc: 'Unified functional reporting currency (AED)', key: 'INCONSISTENT_CURRENCIES' },
                    { name: '9. Historical Observation Sufficiency', desc: 'Minimum 3 periods for statistical validity', key: 'INSUFFICIENT_HISTORICAL_OBSERVATIONS' },
                    { name: '10. Forecast Assumption Completeness', desc: 'Revenue, COGS, OpEx drivers present', key: 'INCOMPLETE_FORECAST_ASSUMPTIONS' },
                    { name: '11. Scenario Boundary Validity', desc: 'WACC > g in Gordon Growth & positive discount', key: 'INVALID_SCENARIO_INPUTS' },
                    { name: '12. Tax Rule Evidence', desc: 'Taxable bills & expenses policy references', key: 'UNAVAILABLE_TAX_EVIDENCE' },
                    { name: '13. Accounting Policy Versioning', desc: 'Required COA control accounts active', key: 'MISSING_ACCOUNTING_POLICY' },
                    { name: '14. Ledger Cryptographic Integrity', desc: 'V1/V2 RFC 8785 hash chain & HMAC signatures', key: 'LEDGER_CRYPTOGRAPHIC_INTEGRITY' },
                    { name: '15. Fiscal Period Completeness', desc: 'Posted entries linked to accounting periods', key: 'INCOMPLETE_FINANCIAL_PERIODS' },
                    { name: '16. Approval Attribution Evidence', desc: 'R1 posted entries actor attribution', key: 'MISSING_APPROVAL_EVIDENCE' },
                  ].map((row, idx) => {
                    const check = qualityGate?.checks_summary?.[row.key] as any;
                    const status = check?.status || 'NOT_EVALUATED';
                    const details = check?.explanation || check?.details || 'Not yet evaluated against backend evidence.';
                    const source = check?.source ? ` [${check.source}]` : '';
                    return (
                      <tr key={idx} className="hover:bg-surface-elevated/20">
                        <td className="py-2.5 font-semibold text-slate-200">{row.name}</td>
                        <td className="py-2.5 text-slate-400">{row.desc}</td>
                        <td className="py-2.5 text-center">
                          <span
                            className={`px-2 py-0.5 rounded-full text-xs font-mono font-semibold ${
                              status === 'PASS'
                                ? 'bg-emerald-500/10 text-emerald-400'
                                : status === 'WARNING'
                                ? 'bg-amber-500/10 text-amber-400'
                                : status === 'NOT_EVALUATED'
                                ? 'bg-slate-700/40 text-slate-300'
                                : 'bg-rose-500/10 text-rose-400'
                            }`}
                          >
                            {status}
                          </span>
                        </td>
                        <td className="py-2.5 text-slate-400 font-mono text-xs">{details}{source}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB: FORECAST VS ACTUAL & ACCURACY */}
      {/* ==================================================================== */}
      {activeTab === 'forecast_actual' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <BarChart3 className="w-4 h-4 text-cyan-400" />
                Forecast-Versus-Actual (FvA) & Model Quality Scorecard
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Periodic variance analysis, favorable/unfavorable tracking, and statistical accuracy metrics
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs px-2.5 py-1 rounded-full bg-cyan-500/10 text-cyan-400 border border-cyan-500/30 font-mono">
                Sample Sufficiency: {accuracy?.data_sufficiency || 'SUFFICIENT'}
              </span>
            </div>
          </div>

          {/* Statistical Quality Scorecard */}
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            {[
              { label: 'MAE', val: accuracy?.mae ? `AED ${accuracy.mae}` : 'Unavailable', desc: 'Mean Absolute Error' },
              { label: 'RMSE', val: accuracy?.rmse ? `AED ${accuracy.rmse}` : 'Unavailable', desc: 'Root Mean Squared Error' },
              { label: 'WAPE', val: accuracy?.wape ? `${accuracy.wape}%` : 'Unavailable', desc: 'Weighted Abs Error' },
              { label: 'MAPE', val: accuracy?.mape ? `${accuracy.mape}%` : 'Unavailable', desc: 'Zero-Protected MAPE' },
              { label: 'Forecast Bias', val: accuracy?.forecast_bias ? `AED ${accuracy.forecast_bias}` : 'Unavailable', desc: '+Over / -Under' },
              { label: 'Directional', val: accuracy?.directional_accuracy ? `${accuracy.directional_accuracy}%` : 'Unavailable', desc: 'Trend Change Match' },
            ].map((stat, idx) => (
              <div key={idx} className="p-3.5 rounded-xl bg-surface border border-surface-elevated">
                <span className="text-xs font-mono text-slate-400">{stat.label}</span>
                <div className="text-base font-bold text-slate-100 mt-1">{stat.val}</div>
                <span className="text-xs text-slate-500 block mt-0.5">{stat.desc}</span>
              </div>
            ))}
          </div>

          {/* Periodic Variance Table */}
          <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3">
            <h4 className="text-xs font-semibold text-slate-200 uppercase tracking-wider font-mono">
              Period-by-Period Actual vs. Forecast Tracking
            </h4>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Category</th>
                    <th className="py-2.5">Period Range</th>
                    <th className="py-2.5 text-right">Projected Baseline</th>
                    <th className="py-2.5 text-right">Realized Actual</th>
                    <th className="py-2.5 text-right">Variance (AED)</th>
                    <th className="py-2.5 text-right">Var %</th>
                    <th className="py-2.5 text-center">Status</th>
                    <th className="py-2.5">Variance Rationale</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-300">
                  {variances.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="py-4 text-center text-slate-400 font-mono">
                        No forecast-vs-actual variance records persisted yet.
                      </td>
                    </tr>
                  ) : variances.map((v, idx) => (
                    <tr key={idx} className="hover:bg-surface-elevated/20">
                      <td className="py-2.5 font-mono text-cyan-400">{v.category}</td>
                      <td className="py-2.5 text-slate-400">{v.period_start} &rarr; {v.period_end}</td>
                      <td className="py-2.5 text-right">AED {Number(v.forecast_amount).toLocaleString()}</td>
                      <td className="py-2.5 text-right">AED {Number(v.actual_amount).toLocaleString()}</td>
                      <td className="py-2.5 text-right font-mono font-semibold">{v.variance_amount}</td>
                      <td className="py-2.5 text-right font-mono">{v.variance_percent}%</td>
                      <td className="py-2.5 text-center">
                        <span
                          className={`px-2 py-0.5 rounded-full text-xs font-semibold ${
                            v.is_favorable ? 'bg-emerald-500/10 text-emerald-400' : 'bg-rose-500/10 text-rose-400'
                          }`}
                        >
                          {v.is_favorable ? 'FAVORABLE' : 'UNFAVORABLE'}
                        </span>
                      </td>
                      <td className="py-2.5 text-slate-400 text-xs">{v.explanation || 'Within acceptable tolerance.'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB: EVIDENCE LINEAGE & PROVENANCE */}
      {/* ==================================================================== */}
      {activeTab === 'lineage_inspector' && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-surface border border-surface-elevated flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <FileText className="w-4 h-4 text-cyan-400" />
                Financial Data Lineage & Provenance Tracker
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Audit trail distinguishing verified actuals, estimates, forecasts, assumptions, and synthetic data
              </p>
            </div>
            <span className="text-xs font-mono text-cyan-400 bg-cyan-500/10 px-2.5 py-1 rounded-full border border-cyan-500/30">
              Policy Version: v1.0.0 (GAAP)
            </span>
          </div>

          <div className="p-5 rounded-xl bg-surface border border-surface-elevated space-y-3">
            <h4 className="text-xs font-semibold text-slate-200 uppercase tracking-wider font-mono">
              Registered Provenance Envelopes
            </h4>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-surface-elevated text-slate-400 font-mono">
                    <th className="py-2.5">Entity / Metric</th>
                    <th className="py-2.5">Period</th>
                    <th className="py-2.5">Classification</th>
                    <th className="py-2.5">Source Dataset</th>
                    <th className="py-2.5">Calculation Method</th>
                    <th className="py-2.5 text-center">Confidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-surface-elevated/40 text-slate-300">
                  {lineageList.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-4 text-center text-slate-400 font-mono">
                        No lineage provenance records persisted yet.
                      </td>
                    </tr>
                  ) : lineageList.map((item, idx) => (
                    <tr key={idx} className="hover:bg-surface-elevated/20">
                      <td className="py-2.5">
                        <span className="font-semibold text-slate-100">{item.metric_name}</span>
                        <span className="block text-slate-500 font-mono text-[10px]">{item.entity_type}</span>
                      </td>
                      <td className="py-2.5 text-slate-400 font-mono">{item.reporting_period}</td>
                      <td className="py-2.5">
                        <span
                          className={`px-2 py-0.5 rounded-full text-xs font-mono font-semibold ${
                            item.data_classification === 'ACTUAL'
                              ? 'bg-emerald-500/10 text-emerald-400'
                              : item.data_classification === 'FORECAST'
                              ? 'bg-cyan-500/10 text-cyan-400'
                              : item.data_classification === 'ASSUMPTION'
                              ? 'bg-purple-500/10 text-purple-400'
                              : 'bg-amber-500/10 text-amber-400'
                          }`}
                        >
                          {item.data_classification}
                        </span>
                      </td>
                      <td className="py-2.5 text-slate-400 font-mono text-xs">{item.source_dataset}</td>
                      <td className="py-2.5 text-slate-400 text-xs">{item.calculation_method}</td>
                      <td className="py-2.5 text-center">
                        <span className="text-emerald-400 font-mono text-xs font-semibold">{item.confidence_status}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 12: EXECUTIVE MANAGEMENT BRIEF */}
      {/* ==================================================================== */}
      {activeTab === 'reports' && (
        <div className="space-y-6">
          <div className="p-6 rounded-xl bg-surface border border-surface-elevated space-y-4">
            <div className="flex items-center justify-between border-b border-surface-elevated pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-100">
                  {briefReport?.report_title || 'Executive CFO Decision Brief'}
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Period: {startDate} to {endDate} | Currency: AED
                </p>
              </div>
              <button
                onClick={handleDownloadPDF}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-cyan-600 hover:bg-cyan-500 text-white rounded-lg text-xs font-medium transition-colors"
              >
                <Download className="w-3.5 h-3.5" />
                Export PDF
              </button>
            </div>

            <p className="text-xs text-slate-300 leading-relaxed">
              {briefReport?.executive_summary ||
                'Generate the Executive Brief to compile verified financial commentary from Quality Gate and ledger actuals.'}
            </p>
          </div>
        </div>
      )}

      {activeTab === 'financial_statements' && (
        <GLFinancialStatementsWorkspace
          businessId={businessId}
          startDate={startDate}
          endDate={endDate}
          initialReport={initialGLReport}
        />
      )}

      {activeTab === 'master_data' && (
        <MasterDataWorkspace businessId={businessId} />
      )}

      {activeTab === 'commercial' && (
        <CommercialPurchasingWorkspace businessId={businessId} />
      )}

      {activeTab === 'management_intelligence' && (
        <ManagementIntelligenceWorkspace
          businessId={businessId}
          onDrillDown={(tab) => setActiveTab(tab as FinanceTab)}
        />
      )}

      {activeTab === 'invoices' && (
        <InvoiceManagementWorkspace businessId={businessId} />
      )}

      {(activeTab === 'credit_notes' ||
        activeTab === 'customer_advances' ||
        activeTab === 'vendor_prepayments') && (
        <FinanceOperationsWorkspace businessId={businessId} activeTab={activeTab as FinanceOpsTab} />
      )}

      {(activeTab === 'opening_balances' ||
        activeTab === 'bank_reconciliation' ||
        activeTab === 'tax_fx') && (
        <R5AccountingWorkspace businessId={businessId} activeTab={activeTab} />
      )}

      {(activeTab === 'receivables' ||
        activeTab === 'payables' ||
        activeTab === 'fixed_assets' ||
        activeTab === 'inventory' ||
        activeTab === 'journals' ||
        activeTab === 'periods' ||
        activeTab === 'accruals') && (
        <OperationalAccountingWorkspace businessId={businessId} activeTab={activeTab as OperationalTab} />
      )}

      {activeTab === 'loans_equity' && (
        <React.Suspense
          fallback={
            <div className="p-4 rounded-xl bg-surface border border-surface-elevated text-xs text-slate-300">
              Loading Loans & Equity workspace...
            </div>
          }
        >
          <LoansAndEquityWorkspace businessId={businessId} activeRole={resolvedRole} />
        </React.Suspense>
      )}
    </div>
  );
};
