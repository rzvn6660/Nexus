import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../../services/api';
import { useI18n } from '../../i18n/I18nProvider';

interface SubsystemEntry {
  status: string;
  [key: string]: unknown;
}

interface OperationalHealthResponse {
  timestamp: string;
  environment: string;
  subsystems: Record<string, SubsystemEntry>;
}

interface SecurityAuditResponse {
  organization_id: string;
  total: number;
  page: number;
  page_size: number;
  items: Array<{
    id: string;
    actor_id: string;
    actor_role: string;
    event_category: string;
    target_entity: string;
    target_id: string;
    audit_sequence: number | null;
    event_hash: string | null;
    event_timestamp: string | null;
  }>;
}

const BADGE_CLASS: Record<string, string> = {
  HEALTHY: 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60',
  ENABLED_ENFORCED: 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60',
  DEGRADED: 'bg-amber-950/60 text-amber-300 border-amber-700/60',
  CONFIGURED_PENDING_MIGRATION_056: 'bg-amber-950/60 text-amber-300 border-amber-700/60',
  UNAVAILABLE: 'bg-rose-950/60 text-rose-300 border-rose-700/60',
  MIGRATION_056_UNENFORCED_ROLE: 'bg-rose-950/60 text-rose-300 border-rose-700/60',
  NOT_CONFIGURED: 'bg-slate-800 text-slate-300 border-slate-600/60',
  NOT_VERIFIED: 'bg-slate-900 text-slate-400 border-slate-700/60',
};

export const SecurityOperationsPanel: React.FC<{ organizationId?: string }> = ({ organizationId }) => {
  const { t, formatDateTime, locale, setLocale, timezone, setTimezone } = useI18n();
  const [ops, setOps] = useState<OperationalHealthResponse | null>(null);
  const [audit, setAudit] = useState<SecurityAuditResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [opsRes, audRes] = await Promise.all([
        apiRequest<OperationalHealthResponse>('/api/v1/health/operations'),
        organizationId
          ? apiRequest<SecurityAuditResponse>(`/api/v1/organizations/${encodeURIComponent(organizationId)}/security-audit?page=1&page_size=25`)
          : Promise.resolve(null),
      ]);
      setOps(opsRes);
      setAudit(audRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load operational diagnostics.');
    } finally {
      setLoading(false);
    }
  }, [organizationId]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-cyan-400" />
            {t('security.ops_title')}
          </h3>
          <p className="text-xs text-slate-400">{t('security.ops_subtitle')}</p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <select
            aria-label="Language"
            value={locale}
            onChange={(e) => setLocale(e.target.value === 'ar' ? 'ar' : 'en')}
            className="px-2.5 py-1 rounded-lg bg-void border border-surface-elevated text-slate-100"
          >
            <option value="en">English (LTR)</option>
            <option value="ar">العربية (RTL)</option>
          </select>
          <select
            aria-label="Timezone"
            value={timezone}
            onChange={(e) => setTimezone(e.target.value)}
            className="px-2.5 py-1 rounded-lg bg-void border border-surface-elevated text-slate-100"
          >
            <option value="UTC">UTC</option>
            <option value="Asia/Dubai">Asia/Dubai (UTC+4)</option>
            <option value="Asia/Riyadh">Asia/Riyadh (UTC+3)</option>
            <option value="Europe/London">Europe/London</option>
            <option value="America/New_York">America/New_York</option>
          </select>
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-surface-elevated text-slate-200 hover:bg-surface-elevated"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            {t('action.refresh')}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg border border-rose-700/60 bg-rose-950/40 text-xs text-rose-200">
          {error}
        </div>
      )}

      {ops && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 text-xs">
          {Object.entries(ops.subsystems).map(([name, info]) => (
            <div key={name} className="p-3 rounded-lg bg-void border border-surface-elevated space-y-1">
              <div className="font-mono text-[10px] uppercase text-slate-400">{name}</div>
              <span className={`inline-block px-2 py-0.5 rounded border font-mono text-[10px] ${BADGE_CLASS[info.status] || BADGE_CLASS.NOT_VERIFIED}`}>
                {info.status}
              </span>
              {info.revision ? <div className="font-mono text-[10px] text-slate-300 truncate">{String(info.revision)}</div> : null}
              {info.mode ? <div className="font-mono text-[10px] text-slate-400 truncate">{String(info.mode)}</div> : null}
              {info.local_status ? <div className="font-mono text-[10px] text-slate-300">local={String(info.local_status)}</div> : null}
              {info.last_backup_id ? <div className="font-mono text-[10px] text-slate-300 truncate" title={String(info.last_backup_id)}>{String(info.last_backup_id)}</div> : null}
              {typeof info.backup_count === 'number' ? <div className="font-mono text-[10px] text-slate-400">local_sets={info.backup_count}</div> : null}
              {typeof info.offsite_verified === 'boolean' ? <div className="font-mono text-[10px] text-slate-400">offsite_verified={String(info.offsite_verified)}</div> : null}
              {typeof info.worm_verified === 'boolean' ? <div className="font-mono text-[10px] text-slate-400">worm_verified={String(info.worm_verified)}</div> : null}
              {typeof info.app_role_non_bypass === 'boolean' ? <div className="font-mono text-[10px] text-slate-400">non_bypass={String(info.app_role_non_bypass)}</div> : null}
            </div>
          ))}
        </div>
      )}

      {audit && (
        <div className="rounded-lg bg-void border border-surface-elevated overflow-x-auto">
          <div className="px-3 py-2 border-b border-surface-elevated text-xs font-medium text-slate-200">
            {t('security.audit_log')} ({audit.total})
          </div>
          <table className="w-full text-xs text-start">
            <thead className="bg-surface text-slate-400 border-b border-surface-elevated">
              <tr>
                <th className="px-3 py-2 font-mono font-normal">Seq</th>
                <th className="px-3 py-2 font-normal">Category</th>
                <th className="px-3 py-2 font-normal">Actor</th>
                <th className="px-3 py-2 font-normal">Target</th>
                <th className="px-3 py-2 font-mono font-normal">Hash</th>
                <th className="px-3 py-2 font-normal">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-elevated text-slate-200">
              {audit.items.length === 0 ? (
                <tr><td colSpan={6} className="px-3 py-5 text-center text-slate-400">{t('security.no_events')}</td></tr>
              ) : (
                audit.items.map((ev) => (
                  <tr key={ev.id}>
                    <td className="px-3 py-2 font-mono tabular-nums">{ev.audit_sequence ?? '—'}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{ev.event_category}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{ev.actor_id} ({ev.actor_role})</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{ev.target_entity}</td>
                    <td className="px-3 py-2 font-mono text-[10px] text-slate-400">{ev.event_hash || '—'}</td>
                    <td className="px-3 py-2 tabular-nums text-slate-400">{formatDateTime(ev.event_timestamp)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
