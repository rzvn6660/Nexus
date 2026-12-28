import React, { useCallback, useEffect, useState } from 'react';
import { Bell, CheckCheck, RefreshCw, RotateCcw, Send, X } from 'lucide-react';
import {
  isNotificationAdmin,
  NotificationInboxItem,
  NotificationOutboxItem,
  NotificationOutboxSummary,
  NotificationProviderStatus,
  NotificationsApi,
  notificationStatusBadgeClass,
} from '../services/notifications';
import { useI18n } from '../i18n/I18nProvider';

interface NotificationsPageProps {
  businessId?: string;
  activeRole?: string;
}

export const NotificationsPage: React.FC<NotificationsPageProps> = ({ businessId, activeRole }) => {
  const { formatDateTime } = useI18n();
  const isAdmin = isNotificationAdmin(activeRole);
  const [tab, setTab] = useState<'inbox' | 'outbox'>('inbox');
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [outboxStatus, setOutboxStatus] = useState('');
  const [outboxChannel, setOutboxChannel] = useState('');
  const [page, setPage] = useState(1);

  const [inboxItems, setInboxItems] = useState<NotificationInboxItem[]>([]);
  const [inboxTotal, setInboxTotal] = useState(0);
  const [outboxItems, setOutboxItems] = useState<NotificationOutboxItem[]>([]);
  const [outboxTotal, setOutboxTotal] = useState(0);
  const [outboxSummary, setOutboxSummary] = useState<NotificationOutboxSummary | null>(null);
  const [status, setStatus] = useState<NotificationProviderStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      if (tab === 'inbox') {
        const res = await NotificationsApi.getInbox(businessId, {
          unread_only: unreadOnly,
          page,
          page_size: 20,
        });
        setInboxItems(res.items);
        setInboxTotal(res.total);
      } else if (isAdmin) {
        const [stRes, sumRes, obRes] = await Promise.all([
          NotificationsApi.getStatus(businessId),
          NotificationsApi.getOutboxSummary(businessId),
          NotificationsApi.getOutbox(businessId, {
            status: outboxStatus || undefined,
            channel: outboxChannel || undefined,
            page,
            page_size: 20,
          }),
        ]);
        setStatus(stRes);
        setOutboxSummary(sumRes);
        setOutboxItems(obRes.items);
        setOutboxTotal(obRes.total);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load notifications.');
    } finally {
      setLoading(false);
    }
  }, [businessId, tab, unreadOnly, outboxStatus, outboxChannel, page, isAdmin]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleToggleRead = async (item: NotificationInboxItem) => {
    if (!businessId) return;
    setBusy(true);
    try {
      await NotificationsApi.markRead(businessId, item.id, !item.is_read);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update read status.');
    } finally {
      setBusy(false);
    }
  };

  const handleMarkAllRead = async () => {
    if (!businessId) return;
    setBusy(true);
    try {
      const res = await NotificationsApi.markAllRead(businessId);
      setNotice(`Marked ${res.updated_count} notification(s) as read.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to mark notifications read.');
    } finally {
      setBusy(false);
    }
  };

  const handleProcessOutbox = async () => {
    if (!businessId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await NotificationsApi.processOutbox(businessId, { batch_size: 50 });
      setNotice(
        `Processed ${res.processed}: sent=${res.sent}, failed=${res.failed}, dead_letter=${res.dead_letter}, not_configured=${res.not_configured}.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to process outbox.');
    } finally {
      setBusy(false);
    }
  };

  const handleRetry = async (outboxId: string) => {
    if (!businessId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await NotificationsApi.retryOutboxItem(businessId, outboxId, false);
      setNotice(`Retry result: ${res.status}${res.last_error ? ` — ${res.last_error}` : ''}`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Manual retry failed.');
    } finally {
      setBusy(false);
    }
  };

  if (!businessId) {
    return (
      <div className="p-6 rounded-lg bg-surface border border-surface-elevated text-sm text-slate-300">
        Select an active business workspace to view notifications.
      </div>
    );
  }

  const total = tab === 'inbox' ? inboxTotal : outboxTotal;

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-4 border-b border-surface-elevated">
        <div>
          <h1 className="text-xl font-semibold text-slate-100 tracking-tight flex items-center gap-2">
            <Bell className="w-5 h-5 text-cyan-400" />
            Notifications Inbox & Delivery Outbox
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Recipient-isolated in-app alerts · Deduplicated durable outbox · Manual dispatch only (no background scheduler)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {tab === 'inbox' && inboxItems.some((i) => !i.is_read) && (
            <button
              type="button"
              disabled={busy}
              onClick={handleMarkAllRead}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-surface-elevated bg-surface text-xs text-slate-200 hover:bg-surface-elevated"
            >
              <CheckCheck className="w-3.5 h-3.5" /> Mark All Read
            </button>
          )}
          {tab === 'outbox' && isAdmin && (
            <button
              type="button"
              disabled={busy}
              onClick={handleProcessOutbox}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-cyan-600/60 bg-cyan-950/60 text-xs text-cyan-200 hover:bg-cyan-900/60"
            >
              <Send className="w-3.5 h-3.5" /> Process Outbox Now
            </button>
          )}
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-surface-elevated bg-surface text-xs text-slate-200 hover:bg-surface-elevated"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="px-3 py-2 rounded-lg border border-rose-700/60 bg-rose-950/50 text-xs text-rose-200 flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} aria-label="Dismiss error"><X className="w-3.5 h-3.5" /></button>
        </div>
      )}
      {notice && (
        <div role="status" className="px-3 py-2 rounded-lg border border-emerald-700/50 bg-emerald-950/40 text-xs text-emerald-200 flex items-center justify-between">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice"><X className="w-3.5 h-3.5" /></button>
        </div>
      )}

      <div className="flex items-center gap-1 border-b border-surface-elevated pb-px">
        <button
          type="button"
          onClick={() => { setTab('inbox'); setPage(1); }}
          className={`px-3 py-2 text-xs font-medium border-b-2 ${tab === 'inbox' ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}
        >
          In-App Inbox
        </button>
        {isAdmin && (
          <button
            type="button"
            onClick={() => { setTab('outbox'); setPage(1); }}
            className={`px-3 py-2 text-xs font-medium border-b-2 ${tab === 'outbox' ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}
          >
            Delivery Outbox (Admin)
          </button>
        )}
      </div>

      {tab === 'inbox' && (
        <div className="space-y-3">
          <label className="inline-flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(e) => { setUnreadOnly(e.target.checked); setPage(1); }}
              className="rounded border-surface-elevated bg-void"
            />
            Show unread only
          </label>
          <div className="rounded-lg bg-surface border border-surface-elevated divide-y divide-surface-elevated">
            {inboxItems.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-400">
                No notifications in your inbox{unreadOnly ? ' (no unread items)' : ''}.
              </div>
            ) : (
              inboxItems.map((item) => (
                <div
                  key={item.id}
                  className={`p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3 ${item.is_read ? 'opacity-75' : 'bg-cyan-950/15'}`}
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      {!item.is_read && <span className="w-2 h-2 rounded-full bg-cyan-400 shrink-0" aria-label="Unread" />}
                      <span className="text-sm font-medium text-slate-100">{item.title}</span>
                      <span className="px-1.5 py-0.5 rounded bg-void border border-surface-elevated font-mono text-[10px] text-slate-400">
                        {item.event_type}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">{item.priority}</span>
                    </div>
                    <p className="text-xs text-slate-300">{item.message}</p>
                    <div className="text-[11px] font-mono text-slate-500">
                      {formatDateTime(item.created_at)}
                      {item.source_entity_type ? ` · ${item.source_entity_type}` : ''}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleToggleRead(item)}
                    className="px-2.5 py-1 rounded border border-surface-elevated text-xs text-slate-200 hover:bg-surface-elevated shrink-0"
                  >
                    {item.is_read ? 'Mark Unread' : 'Mark Read'}
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {tab === 'outbox' && isAdmin && (
        <div className="space-y-3">
          {status && (
            <div className={`p-3 rounded-lg border text-xs ${status.email.configured ? 'border-emerald-700/50 bg-emerald-950/30 text-emerald-200' : 'border-amber-700/50 bg-amber-950/30 text-amber-200'}`}>
              <strong>Email channel:</strong> {status.email.status} ({status.email.provider_name}) ·
              <strong> In-app channel:</strong> {status.in_app.status} ·
              <strong> Scheduler:</strong> Disabled (manual dispatch only).
              {!status.email.configured && ' Emails remain marked NOT_CONFIGURED and are never claimed sent.'}
            </div>
          )}
          {outboxSummary && (
            <div className="grid grid-cols-2 sm:grid-cols-6 gap-2 text-xs">
              {(['QUEUED', 'PROCESSING', 'SENT', 'FAILED', 'DEAD_LETTER', 'NOT_CONFIGURED'] as const).map((k) => (
                <div key={k} className="px-2.5 py-2 rounded-lg bg-void border border-surface-elevated">
                  <div className="font-mono text-[10px] text-slate-400">{k}</div>
                  <div className={`text-sm font-semibold tabular-nums ${k === 'DEAD_LETTER' || k === 'FAILED' ? (outboxSummary.counts[k] > 0 ? 'text-rose-300' : 'text-slate-200') : 'text-slate-100'}`}>
                    {outboxSummary.counts[k]}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-w-md text-xs">
            <select aria-label="Filter outbox by status" value={outboxStatus} onChange={(e) => { setOutboxStatus(e.target.value); setPage(1); }} className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
              <option value="">All Statuses</option>
              {['QUEUED', 'PROCESSING', 'SENT', 'FAILED', 'DEAD_LETTER', 'NOT_CONFIGURED'].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <select aria-label="Filter outbox by channel" value={outboxChannel} onChange={(e) => { setOutboxChannel(e.target.value); setPage(1); }} className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
              <option value="">All Channels</option>
              <option value="IN_APP">IN_APP</option>
              <option value="EMAIL">EMAIL</option>
            </select>
          </div>
          <div className="rounded-lg bg-surface border border-surface-elevated overflow-x-auto">
            <table className="w-full text-xs text-start">
              <thead className="bg-void text-slate-400 border-b border-surface-elevated">
                <tr>
                  <th className="px-3 py-2 font-medium">Event / Subject</th>
                  <th className="px-3 py-2 font-medium">Channel</th>
                  <th className="px-3 py-2 font-medium">Recipient</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Attempts</th>
                  <th className="px-3 py-2 font-medium">Error / Provider</th>
                  <th className="px-3 py-2 font-medium text-end">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated text-slate-200">
                {outboxItems.length === 0 ? (
                  <tr><td colSpan={7} className="px-3 py-8 text-center text-slate-400">No outbox entries match these filters.</td></tr>
                ) : (
                  outboxItems.map((row) => (
                    <tr key={row.id}>
                      <td className="px-3 py-2">
                        <div className="font-medium text-slate-100">{row.subject}</div>
                        <div className="font-mono text-[10px] text-slate-400">{row.event_type}</div>
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">{row.channel}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-300">
                        {row.recipient_email_masked || row.recipient_user_id || row.recipient_role || '—'}
                      </td>
                      <td className="px-3 py-2">
                        <span className={`px-2 py-0.5 rounded border font-mono text-[10px] ${notificationStatusBadgeClass(row.status)}`}>
                          {row.status}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono tabular-nums">{row.attempt_count}/{row.max_attempts}</td>
                      <td className="px-3 py-2 text-[11px] text-slate-400 max-w-xs truncate" title={row.last_error || row.provider_name || ''}>
                        {row.last_error || row.provider_name || '—'}
                      </td>
                      <td className="px-3 py-2 text-end">
                        {row.status !== 'SENT' && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleRetry(row.id)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-surface-elevated text-cyan-300 hover:bg-surface-elevated"
                          >
                            <RotateCcw className="w-3 h-3" /> Retry
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {total > 20 && (
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>{total} records · Page {page}</span>
          <div className="flex gap-2">
            <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="px-2.5 py-1 rounded border border-surface-elevated disabled:opacity-40">Prev</button>
            <button type="button" disabled={page * 20 >= total} onClick={() => setPage((p) => p + 1)} className="px-2.5 py-1 rounded border border-surface-elevated disabled:opacity-40">Next</button>
          </div>
        </div>
      )}
    </div>
  );
};
