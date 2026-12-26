import { describe, expect, it } from 'vitest';
import {
  canAdminWorkflows,
  formatApprovalAmount,
  isApprovalOverdue,
  shortHash,
} from '../services/approvals';

describe('WP-47 Universal Approval helpers', () => {
  it('gates workflow administration strictly to owner and admin roles', () => {
    expect(canAdminWorkflows('owner')).toBe(true);
    expect(canAdminWorkflows('ADMIN')).toBe(true);
    expect(canAdminWorkflows('maker')).toBe(false);
    expect(canAdminWorkflows('checker')).toBe(false);
    expect(canAdminWorkflows('viewer')).toBe(false);
    expect(canAdminWorkflows(null)).toBe(false);
  });

  it('detects overdue status only on active PENDING items', () => {
    const now = Date.parse('2026-12-26T12:00:00Z');
    expect(isApprovalOverdue('2026-12-26T11:00:00Z', 'PENDING', now)).toBe(true);
    expect(isApprovalOverdue('2026-12-26T13:00:00Z', 'PENDING', now)).toBe(false);
    expect(isApprovalOverdue('2026-12-26T11:00:00Z', 'APPROVED', now)).toBe(false);
    expect(isApprovalOverdue(null, 'PENDING', now)).toBe(false);
  });

  it('formats amounts and snapshot hashes cleanly', () => {
    expect(formatApprovalAmount('12500.5', 'AED')).toContain('AED');
    expect(formatApprovalAmount(null, 'AED')).toBe('—');
    expect(shortHash('abcdef1234567890')).toBe('abcdef123456…');
    expect(shortHash(null)).toBe('—');
  });
});
