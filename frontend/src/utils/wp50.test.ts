import { describe, expect, it } from 'vitest';
import { isNotificationAdmin, notificationStatusBadgeClass } from '../services/notifications';
import { LOCALE_DIR, TRANSLATIONS } from '../i18n/translations';
import { canAdminWorkflows, formatApprovalAmount, isApprovalOverdue } from '../services/approvals';

describe('WP-50 notifications & approvals helpers + EN/AR parity', () => {
  it('enforces owner/admin role checks for notification outbox and workflows', () => {
    expect(isNotificationAdmin('owner')).toBe(true);
    expect(isNotificationAdmin('ADMIN')).toBe(true);
    expect(isNotificationAdmin('viewer')).toBe(false);
    expect(isNotificationAdmin('member')).toBe(false);
    expect(canAdminWorkflows('owner')).toBe(true);
    expect(canAdminWorkflows('viewer')).toBe(false);
  });

  it('maps honest notification delivery states to distinct badges', () => {
    expect(notificationStatusBadgeClass('SENT')).toContain('emerald');
    expect(notificationStatusBadgeClass('QUEUED')).toContain('amber');
    expect(notificationStatusBadgeClass('DEAD_LETTER')).toContain('rose');
    expect(notificationStatusBadgeClass('NOT_CONFIGURED')).toContain('slate');
  });

  it('keeps EN/AR translation parity including notifications navigation', () => {
    expect(Object.keys(TRANSLATIONS.en).sort()).toEqual(Object.keys(TRANSLATIONS.ar).sort());
    expect(TRANSLATIONS.en['nav.notifications']).toBe('Notifications');
    expect(TRANSLATIONS.ar['nav.notifications']).toBeTruthy();
    expect(LOCALE_DIR.en).toBe('ltr');
    expect(LOCALE_DIR.ar).toBe('rtl');
  });

  it('formats approval amounts and overdue flags truthfully', () => {
    expect(formatApprovalAmount(null, 'AED')).toBe('—');
    expect(formatApprovalAmount('12500.5', 'AED')).toContain('AED');
    expect(isApprovalOverdue('2020-01-01T00:00:00Z', 'PENDING', Date.parse('2026-12-26T00:00:00Z'))).toBe(true);
    expect(isApprovalOverdue('2020-01-01T00:00:00Z', 'APPROVED', Date.parse('2026-12-26T00:00:00Z'))).toBe(false);
  });
});
