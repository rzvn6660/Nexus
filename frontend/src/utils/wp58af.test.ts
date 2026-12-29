import { describe, expect, it } from 'vitest';
import {
  ApprovalWorkflowVersion,
  buildVersionDraftFromLatest,
  buildVersionPayload,
  getLatestWorkflowVersion,
} from '../services/approvals';

const V1: ApprovalWorkflowVersion = {
  id: 'ver-id-1',
  version_number: 1,
  status: 'RETIRED',
  effective_from: '2026-01-01',
  effective_to: '2026-12-31',
  min_amount: '100.0000',
  max_amount: '10000.0000',
  currency: 'USD',
  department_scope: 'Ops',
  trigger_conditions_json: { category: 'OPEX' },
  sod_policy: 'CREATOR_NE_APPROVER',
  require_evidence: false,
  allow_self_approval_sole_prop: false,
  allow_withdrawal: true,
  allow_return_for_correction: true,
  allow_cancellation: true,
  escalation_hours: 48,
  published_by: 'u-old',
  published_at: '2026-01-01T00:00:00Z',
  stages: [
    {
      id: 'st-id-1',
      stage_order: 1,
      stage_key: 'REV_1',
      name: 'Old Review',
      mode: 'SEQUENTIAL',
      required_approvals: 1,
      approver_roles: ['owner'],
      approver_user_ids: [],
      due_hours: 24,
      require_evidence: false,
    },
  ],
};

const V2: ApprovalWorkflowVersion = {
  id: 'ver-id-2',
  version_number: 2,
  status: 'ACTIVE',
  effective_from: '2026-06-01',
  effective_to: '2027-12-31',
  min_amount: '500.0000',
  max_amount: '50000.0000',
  currency: 'AED',
  department_scope: 'Procurement',
  trigger_conditions_json: { category: 'CAPEX', nested: { flag: true } },
  sod_policy: 'REQUESTER_NE_APPROVER',
  require_evidence: true,
  allow_self_approval_sole_prop: false,
  allow_withdrawal: false,
  allow_return_for_correction: true,
  allow_cancellation: false,
  escalation_hours: 36,
  published_by: 'u-owner',
  published_at: '2026-06-01T12:00:00Z',
  stages: [
    {
      id: 'st-id-2',
      stage_order: 1,
      stage_key: 'PROC_REV',
      name: 'Procurement Review',
      mode: 'PARALLEL',
      required_approvals: 2,
      approver_roles: ['owner'],
      approver_user_ids: ['u-checker-1'],
      min_amount: '500.0000',
      max_amount: '50000.0000',
      due_hours: null,
      escalation_role: 'admin',
      escalation_user_id: 'u-esc-1',
      require_comment_on_reject: false,
      require_evidence: true,
    },
  ],
};

describe('WP-58AF workflow version configuration preservation', () => {
  it('selects highest version_number regardless of array ordering (DESC, ASC, unsorted)', () => {
    expect(getLatestWorkflowVersion([V2, V1])?.id).toBe('ver-id-2');
    expect(getLatestWorkflowVersion([V1, V2])?.id).toBe('ver-id-2');
    expect(getLatestWorkflowVersion([])).toBeNull();
    expect(getLatestWorkflowVersion(undefined)).toBeNull();
  });

  it('preserves all workflow-level and stage-level settings without copying immutable metadata', () => {
    const latest = getLatestWorkflowVersion([V2, V1]);
    const draft = buildVersionDraftFromLatest(latest);
    const payload = buildVersionPayload(draft);

    expect(payload).toEqual({
      effective_from: '2026-06-01',
      effective_to: '2027-12-31',
      min_amount: '500.0000',
      max_amount: '50000.0000',
      currency: 'AED',
      department_scope: 'Procurement',
      trigger_conditions_json: { category: 'CAPEX', nested: { flag: true } },
      sod_policy: 'REQUESTER_NE_APPROVER',
      require_evidence: true,
      allow_self_approval_sole_prop: false,
      allow_withdrawal: false,
      allow_return_for_correction: true,
      allow_cancellation: false,
      escalation_hours: 36,
      stages: [
        {
          stage_order: 1,
          stage_key: 'PROC_REV',
          name: 'Procurement Review',
          mode: 'PARALLEL',
          required_approvals: 2,
          approver_roles: ['owner'],
          approver_user_ids: ['u-checker-1'],
          min_amount: '500.0000',
          max_amount: '50000.0000',
          due_hours: null,
          escalation_role: 'admin',
          escalation_user_id: 'u-esc-1',
          require_comment_on_reject: false,
          require_evidence: true,
        },
      ],
    });

    // Immutable metadata must never leak into the new version payload
    for (const forbidden of ['id', 'version_number', 'status', 'published_by', 'published_at', 'created_at', 'updated_at']) {
      expect(forbidden in payload).toBe(false);
    }
    const stagePayload = (payload.stages as Array<Record<string, unknown>>)[0];
    expect('id' in stagePayload).toBe(false);
    expect('workflow_version_id' in stagePayload).toBe(false);
  });

  it('deep-clones draft so edits do not mutate source version and clears only explicitly changed fields', () => {
    const draft = buildVersionDraftFromLatest(V2);
    draft.department_scope = '';
    draft.currency = 'eur';
    draft.stages[0].approver_user_ids.push('u-checker-2');
    (draft.trigger_conditions_json.nested as { flag: boolean }).flag = false;

    const payload = buildVersionPayload(draft);
    expect(payload.department_scope).toBeNull();
    expect(payload.currency).toBe('EUR');
    expect(payload.sod_policy).toBe('REQUESTER_NE_APPROVER');
    expect(payload.escalation_hours).toBe(36);
    expect(payload.allow_withdrawal).toBe(false);

    // Original V2 remains completely untouched
    expect(V2.department_scope).toBe('Procurement');
    expect(V2.currency).toBe('AED');
    expect(V2.stages[0].approver_user_ids).toEqual(['u-checker-1']);
    expect((V2.trigger_conditions_json?.nested as { flag: boolean }).flag).toBe(true);
  });
});
