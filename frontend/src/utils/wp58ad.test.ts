import { describe, expect, it } from 'vitest';
import { hasStageApprover } from '../services/approvals';
import { evaluateEffectivePermission } from '../hooks/useEffectivePermissions';

describe('WP-58AD workflow stage approver & iam.roles.manage gating', () => {
  it('accepts role-only, user-ID-only, or combined approvers and rejects empty stages', () => {
    expect(hasStageApprover({ approver_roles: ['owner'], approver_user_ids: [] })).toBe(true);
    expect(hasStageApprover({ approver_roles: [], approver_user_ids: ['u-checker-1'] })).toBe(true);
    expect(hasStageApprover({ approver_roles: ['owner'], approver_user_ids: ['u-checker-1'] })).toBe(true);
    expect(hasStageApprover({ approver_roles: [], approver_user_ids: [] })).toBe(false);
    expect(hasStageApprover({})).toBe(false);
  });

  it('gates workflow admin strictly on effective iam.roles.manage (explicit DENY wins)', () => {
    const ownerSet = new Set(['iam.roles.manage', 'approvals.approve']);
    const adminDefaultSet = new Set(['approvals.approve', 'iam.members.manage']);
    expect(evaluateEffectivePermission(ownerSet, 'iam.roles.manage')).toBe(true);
    expect(evaluateEffectivePermission(adminDefaultSet, 'iam.roles.manage')).toBe(false);
    expect(
      evaluateEffectivePermission(ownerSet, 'iam.roles.manage', {
        explicitDeny: new Set(['iam.roles.manage']),
      }),
    ).toBe(false);
  });
});
