import { apiRequest } from './api';

export interface NotificationInboxItem {
  id: string;
  event_type: string;
  title: string;
  message: string;
  source_entity_type: string | null;
  source_entity_id: string | null;
  priority: string;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface NotificationOutboxItem {
  id: string;
  event_type: string;
  channel: string;
  recipient_user_id: string | null;
  recipient_email_masked: string | null;
  recipient_role: string | null;
  subject: string;
  priority: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  next_attempt_at: string | null;
  last_error: string | null;
  provider_name: string | null;
  external_message_id: string | null;
  source_entity_type: string | null;
  source_entity_id: string | null;
  dispatched_at: string | null;
  created_at: string | null;
}

export interface NotificationOutboxSummary {
  counts: {
    QUEUED: number;
    PROCESSING: number;
    SENT: number;
    FAILED: number;
    DEAD_LETTER: number;
    NOT_CONFIGURED: number;
  };
  total: number;
  attention_required: number;
}

export interface NotificationProviderStatus {
  in_app: { status: string; mode: string };
  email: {
    status: string;
    provider_name: string;
    configured: boolean;
    scheduler_enabled: boolean;
    dispatch_mode: string;
  };
}

function buildQs(params: Record<string, string | number | boolean | undefined>): string {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') qs.set(k, String(v).trim());
  });
  const s = qs.toString();
  return s ? `?${s}` : '';
}

export const NotificationsApi = {
  getStatus: (bizId: string): Promise<NotificationProviderStatus> =>
    apiRequest(`/api/v1/notifications/${bizId}/status`),

  getUnreadCount: (bizId: string): Promise<{ unread_count: number }> =>
    apiRequest(`/api/v1/notifications/${bizId}/unread-count`),

  getInbox: (
    bizId: string,
    params: { unread_only?: boolean; page?: number; page_size?: number } = {}
  ): Promise<{ items: NotificationInboxItem[]; total: number; page: number; page_size: number }> =>
    apiRequest(`/api/v1/notifications/${bizId}/inbox${buildQs({ ...params })}`),

  markRead: (bizId: string, itemId: string, is_read = true): Promise<NotificationInboxItem> =>
    apiRequest(`/api/v1/notifications/${bizId}/inbox/${encodeURIComponent(itemId)}/read`, {
      method: 'POST',
      body: JSON.stringify({ is_read }),
    }),

  markAllRead: (bizId: string): Promise<{ updated_count: number }> =>
    apiRequest(`/api/v1/notifications/${bizId}/inbox/mark-all-read`, { method: 'POST' }),

  getOutboxSummary: (bizId: string): Promise<NotificationOutboxSummary> =>
    apiRequest(`/api/v1/notifications/${bizId}/outbox/summary`),

  getOutbox: (
    bizId: string,
    params: { status?: string; channel?: string; page?: number; page_size?: number } = {}
  ): Promise<{ items: NotificationOutboxItem[]; total: number; page: number; page_size: number }> =>
    apiRequest(`/api/v1/notifications/${bizId}/outbox${buildQs({ ...params })}`),

  processOutbox: (
    bizId: string,
    payload: { batch_size?: number; include_not_configured?: boolean } = {}
  ): Promise<{
    processed: number;
    sent: number;
    failed: number;
    dead_letter: number;
    not_configured: number;
    skipped_backoff: number;
  }> =>
    apiRequest(`/api/v1/notifications/${bizId}/outbox/process`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  retryOutboxItem: (bizId: string, outboxId: string, reset_attempts = false): Promise<NotificationOutboxItem> =>
    apiRequest(`/api/v1/notifications/${bizId}/outbox/${encodeURIComponent(outboxId)}/retry`, {
      method: 'POST',
      body: JSON.stringify({ reset_attempts }),
    }),
};

export function isNotificationAdmin(role?: string | null): boolean {
  const norm = (role || '').trim().toLowerCase();
  return norm === 'owner' || norm === 'admin';
}

export function notificationStatusBadgeClass(status: string): string {
  switch (status) {
    case 'SENT':
      return 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60';
    case 'QUEUED':
    case 'PROCESSING':
      return 'bg-amber-950/60 text-amber-300 border-amber-700/60';
    case 'FAILED':
    case 'DEAD_LETTER':
      return 'bg-rose-950/60 text-rose-300 border-rose-700/60';
    case 'NOT_CONFIGURED':
      return 'bg-slate-800 text-slate-300 border-slate-600/60';
    default:
      return 'bg-slate-900 text-slate-400 border-slate-700/60';
  }
}
