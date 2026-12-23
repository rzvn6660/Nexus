import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Clock, RefreshCw, ShieldAlert } from 'lucide-react';
import { FinanceIntelligenceService } from '../../services/financeIntelligence';
import {
  AccountingReadinessResult,
  ReadinessItemStatus,
  classifyTenantAccountingMode,
  evaluateAccountingReadiness,
} from '../../utils/accountingReadiness';

interface AccountingReadinessBannerProps {
  businessId: string;
}

const statusBadge = (status: ReadinessItemStatus) => {
  switch (status) {
    case 'COMPLETE':
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
          <CheckCircle2 className="w-3 h-3" /> Complete
        </span>
      );
    case 'PENDING_APPROVAL':
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
          <Clock className="w-3 h-3" /> Pending Approval
        </span>
      );
    case 'UNAVAILABLE':
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-500/20 text-slate-300 border border-slate-500/30">
          <AlertTriangle className="w-3 h-3" /> Unavailable
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/15 text-rose-300 border border-rose-500/30">
          <ShieldAlert className="w-3 h-3" /> Missing Evidence
        </span>
      );
  }
};

export const AccountingReadinessBanner: React.FC<AccountingReadinessBannerProps> = ({
  businessId,
}) => {
  const [loading, setLoading] = useState<boolean>(false);
  const [readiness, setReadiness] = useState<AccountingReadinessResult | null>(null);
  const [authExpired, setAuthExpired] = useState<boolean>(false);

  const loadReadiness = useCallback(async () => {
    if (!businessId) {
      setReadiness(null);
      setAuthExpired(false);
      return;
    }
    setLoading(true);
    setAuthExpired(false);
    try {
      const [coaRes, bankRes, taxRes, obRes] = await Promise.all([
        FinanceIntelligenceService.listChartOfAccounts(businessId),
        FinanceIntelligenceService.listBankAccounts(businessId),
        FinanceIntelligenceService.listTaxPolicies(businessId),
        FinanceIntelligenceService.listOpeningBalanceBatches(businessId),
      ]);
      setReadiness(
        evaluateAccountingReadiness({
          coaAccounts: Array.isArray(coaRes) ? coaRes : [],
          bankAccounts: Array.isArray(bankRes) ? bankRes : [],
          taxPolicies: Array.isArray(taxRes) ? taxRes : [],
          openingBalanceBatches: Array.isArray(obRes) ? obRes : [],
        })
      );
    } catch (err: any) {
      const isUnauthorized = err?.status === 401;
      setAuthExpired(isUnauthorized);
      setReadiness(
        evaluateAccountingReadiness({
          coaAccounts: [],
          bankAccounts: [],
          taxPolicies: [],
          openingBalanceBatches: [],
          fetchError: isUnauthorized
            ? 'Session expired. Please sign in again.'
            : err?.message || 'Unable to fetch accounting readiness status.',
        })
      );
    } finally {
      setLoading(false);
    }
  }, [businessId]);

  useEffect(() => {
    loadReadiness();
  }, [loadReadiness]);

  if (!businessId) {
    return null;
  }

  if (!readiness) {
    return (
      <section
        data-testid="accounting-readiness-loading"
        aria-label="Loading Accounting Activation Readiness"
        className="rounded-xl border border-slate-500/30 bg-slate-900/50 p-4 flex items-center gap-2 text-xs text-slate-300"
      >
        <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400 shrink-0" />
        <span>Verifying persisted accounting setup status (no activation state assumed)...</span>
      </section>
    );
  }

  const tenantMode = classifyTenantAccountingMode({ overallStatus: readiness.overallStatus });
  const tenantModeBadgeClass =
    tenantMode.mode === 'LIVE_ACCOUNTING'
      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
      : tenantMode.mode === 'SYNTHETIC_DEMO'
        ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30'
        : tenantMode.mode === 'STATUS_UNAVAILABLE'
          ? 'bg-slate-500/20 text-slate-300 border-slate-500/30'
          : 'bg-amber-500/15 text-amber-300 border-amber-500/30';

  const isBlocked = readiness.overallStatus === 'BLOCKED';
  const isUnavailable = readiness.overallStatus === 'UNAVAILABLE';
  const containerClass = isBlocked
    ? 'bg-amber-950/30 border-amber-500/40'
    : isUnavailable
      ? 'bg-slate-900/60 border-slate-500/40'
      : 'bg-emerald-950/20 border-emerald-500/30';

  return (
    <section
      data-testid="accounting-readiness-banner"
      aria-label="Accounting Activation Readiness"
      className={`rounded-xl border p-4 space-y-3 ${containerClass}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {isBlocked ? (
            <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0" />
          ) : isUnavailable ? (
            <AlertTriangle className="w-4 h-4 text-slate-400 shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          )}
          <div>
            <h2 className="text-xs font-bold tracking-wide uppercase text-slate-100">
              {readiness.headline}
            </h2>
            <div className="flex flex-wrap items-center gap-2 mt-1">
              <span
                data-testid="tenant-accounting-mode-badge"
                data-mode={tenantMode.mode}
                title={tenantMode.description}
                className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border ${tenantModeBadgeClass}`}
              >
                {tenantMode.label}
              </span>
              <span className="text-[11px] text-slate-400">
                {authExpired
                  ? 'Your session has expired. Sign in again to verify persisted accounting setup status.'
                  : 'Read-only status from persisted setup data. Missing evidence is never treated as zero; no posting is triggered here.'}
              </span>
              {authExpired && (
                <a
                  href="/login"
                  data-testid="readiness-signin-link"
                  className="inline-flex items-center px-2 py-0.5 rounded bg-cyan-600 hover:bg-cyan-500 text-[10px] font-semibold text-white"
                >
                  Sign In
                </a>
              )}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={loadReadiness}
          disabled={loading}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-surface-elevated border border-surface-elevated/80 text-[11px] text-slate-200 hover:bg-surface-elevated/90 disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
          Refresh Status
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
        {readiness.items.map((item) => (
          <div
            key={item.id}
            className="rounded-lg bg-surface-primary/60 border border-surface-elevated/60 p-2.5 space-y-1"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold text-slate-200">{item.label}</span>
              {statusBadge(item.status)}
            </div>
            <p className="text-[11px] text-slate-400">{item.detail}</p>
            <p className="text-[10px] text-slate-500">Next action: {item.nextApprover}</p>
          </div>
        ))}
      </div>
    </section>
  );
};
