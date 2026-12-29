import { apiRequest } from './api';

export interface ApprovalCatalogItem {
  module: string;
  entity_type: string;
  label: string;
}

export interface ApprovalStage {
  id: string;
  stage_order: number;
  stage_key: string;
  name: string;
  mode: string;
  required_approvals: number;
  approved_count?: number;
  status?: string;
  eligible_roles?: string[];
  eligible_user_ids?: string[];
  approver_roles?: string[];
  approver_user_ids?: string[];
  assigned_to_user_id?: string | null;
  min_amount?: string | null;
  max_amount?: string | null;
  due_at?: string | null;
  due_hours?: number | null;
  escalation_role?: string | null;
  escalation_user_id?: string | null;
  require_comment_on_reject?: boolean;
  escalated_at?: string | null;
  require_evidence?: boolean;
}

export interface ApprovalWorkflowVersion {
  id: string;
  version_number: number;
  status: string;
  effective_from: string | null;
  effective_to: string | null;
  min_amount: string | null;
  max_amount: string | null;
  currency: string | null;
  department_scope: string | null;
  trigger_conditions_json?: Record<string, unknown>;
  sod_policy: string;
  require_evidence: boolean;
  allow_self_approval_sole_prop: boolean;
  allow_withdrawal: boolean;
  allow_return_for_correction: boolean;
  allow_cancellation: boolean;
  escalation_hours: number | null;
  published_by: string | null;
  published_at: string | null;
  stages: ApprovalStage[];
}

export interface ApprovalWorkflow {
  id: string;
  code: string;
  name: string;
  description: string | null;
  module: string;
  entity_type: string;
  transaction_type: string;
  status: string;
  active_version_id: string | null;
  created_by: string;
  version_count: number;
  versions?: ApprovalWorkflowVersion[];
}

export interface ApprovalInstance {
  id: string;
  workflow_id: string;
  workflow_version_id: string;
  module: string;
  entity_type: string;
  transaction_type: string;
  entity_id: string;
  entity_ref: string;
  title: string;
  department: string | null;
  amount: string | null;
  currency: string | null;
  priority: string;
  status: string;
  current_stage_order: number;
  transaction_version: number;
  snapshot_hash: string;
  snapshot_json: Record<string, unknown>;
  submitted_by: string;
  requester_id: string | null;
  preparer_id: string | null;
  last_editor_id: string | null;
  due_at: string | null;
  escalated_at: string | null;
  completed_at: string | null;
  is_self_approved: boolean;
  gl_posted: boolean;
  payment_executed: boolean;
  created_at: string | null;
  stages: ApprovalStage[];
}

export interface ApprovalDecisionItem {
  id: string;
  stage_order: number | null;
  actor_id: string;
  actor_role: string;
  delegated_from_user_id: string | null;
  action: string;
  previous_state: string | null;
  new_state: string;
  transaction_version: number;
  snapshot_hash: string;
  reason: string | null;
  decided_at: string;
}

export interface ApprovalEvidenceItem {
  id: string;
  ref_type: string;
  ref_id: string | null;
  title: string;
  sha256_hash: string | null;
  restricted_role: string | null;
  uploaded_by: string;
}

export interface ApprovalDetailResponse {
  instance: ApprovalInstance;
  policy: ApprovalWorkflowVersion | null;
  decisions: ApprovalDecisionItem[];
  evidence: ApprovalEvidenceItem[];
}

export interface ApprovalDelegation {
  id: string;
  delegator_user_id: string;
  delegate_user_id: string;
  module: string | null;
  entity_type: string | null;
  max_amount: string | null;
  currency: string | null;
  starts_at: string;
  ends_at: string;
  reason: string | null;
  is_active: boolean;
}

export interface ApprovalNotificationEvent {
  id: string;
  instance_id: string;
  event_type: string;
  recipient_user_id: string | null;
  recipient_role: string | null;
  channel: string;
  delivery_status: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ApprovalBiSummary {
  business_id: string;
  total_instances: number;
  pending_count: number;
  overdue_count: number;
  approved_count: number;
  rejected_count: number;
  returned_count: number;
  cancelled_count: number;
  withdrawn_count: number;
  rejection_rate_pct: string | null;
  return_rate_pct: string | null;
  avg_turnaround_hours: string | null;
  volume_by_module: Record<string, number>;
  volume_by_department: Record<string, number>;
  bottlenecks: Array<{ stage_key: string; pending_count: number; avg_pending_age_hours: string }>;
  note: string;
}

function buildQs(params: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') qs.set(k, String(v).trim());
  });
  const s = qs.toString();
  return s ? `?${s}` : '';
}

export const ApprovalsApi = {
  getCatalog: (bizId: string): Promise<ApprovalCatalogItem[]> =>
    apiRequest(`/api/v1/approvals/${bizId}/catalog`),

  getBiSummary: (bizId: string): Promise<ApprovalBiSummary> =>
    apiRequest(`/api/v1/approvals/${bizId}/bi/summary`),

  getInbox: (
    bizId: string,
    params: {
      tab?: string;
      module?: string;
      priority?: string;
      search?: string;
      sort_by?: string;
      sort_dir?: 'asc' | 'desc';
      page?: number;
      page_size?: number;
    } = {}
  ): Promise<{ items: ApprovalInstance[]; total: number; page: number; page_size: number }> =>
    apiRequest(`/api/v1/approvals/${bizId}/inbox${buildQs({ ...params })}`),

  getInstanceDetail: (bizId: string, instanceId: string): Promise<ApprovalDetailResponse> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}`),

  submitInstance: (bizId: string, payload: Record<string, unknown>): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances`, { method: 'POST', body: JSON.stringify(payload) }),

  approve: (bizId: string, instanceId: string, payload: Record<string, unknown>): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/approve`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  reject: (bizId: string, instanceId: string, payload: Record<string, unknown>): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/reject`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  returnForCorrection: (bizId: string, instanceId: string, payload: Record<string, unknown>): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/return`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  resubmit: (bizId: string, instanceId: string, payload: Record<string, unknown>): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/resubmit`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  withdraw: (bizId: string, instanceId: string, comment?: string): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/withdraw`, {
      method: 'POST',
      body: JSON.stringify({ comment }),
    }),

  cancel: (bizId: string, instanceId: string, comment?: string): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ comment }),
    }),

  escalate: (bizId: string, instanceId: string, comment?: string): Promise<ApprovalInstance> =>
    apiRequest(`/api/v1/approvals/${bizId}/instances/${encodeURIComponent(instanceId)}/escalate`, {
      method: 'POST',
      body: JSON.stringify({ comment }),
    }),

  escalateOverdue: (bizId: string): Promise<{ escalated_count: number; instance_ids: string[] }> =>
    apiRequest(`/api/v1/approvals/${bizId}/escalate-overdue`, { method: 'POST' }),

  expireOverdue: (bizId: string): Promise<{ expired_count: number; instance_ids: string[] }> =>
    apiRequest(`/api/v1/approvals/${bizId}/expire-overdue`, { method: 'POST' }),

  listWorkflows: (bizId: string): Promise<ApprovalWorkflow[]> =>
    apiRequest(`/api/v1/approvals/${bizId}/workflows`),

  createWorkflow: (bizId: string, payload: Record<string, unknown>): Promise<ApprovalWorkflow> =>
    apiRequest(`/api/v1/approvals/${bizId}/workflows`, { method: 'POST', body: JSON.stringify(payload) }),

  addWorkflowVersion: (
    bizId: string,
    workflowId: string,
    payload: Record<string, unknown>
  ): Promise<ApprovalWorkflowVersion> =>
    apiRequest(`/api/v1/approvals/${bizId}/workflows/${encodeURIComponent(workflowId)}/versions`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  publishWorkflowVersion: (
    bizId: string,
    workflowId: string,
    versionId: string
  ): Promise<ApprovalWorkflowVersion> =>
    apiRequest(
      `/api/v1/approvals/${bizId}/workflows/${encodeURIComponent(workflowId)}/versions/${encodeURIComponent(versionId)}/publish`,
      { method: 'POST' }
    ),

  toggleWorkflow: (bizId: string, workflowId: string, status: 'ACTIVE' | 'INACTIVE'): Promise<ApprovalWorkflow> =>
    apiRequest(`/api/v1/approvals/${bizId}/workflows/${encodeURIComponent(workflowId)}/toggle`, {
      method: 'POST',
      body: JSON.stringify({ status }),
    }),

  previewWorkflow: (
    bizId: string,
    payload: { module: string; entity_type: string; amount?: string; currency?: string; department?: string }
  ): Promise<{
    matched: boolean;
    reason?: string;
    workflow?: ApprovalWorkflow;
    version?: ApprovalWorkflowVersion;
    route_preview?: Array<{
      stage_order: number;
      stage_key: string;
      name: string;
      mode: string;
      required_approvals: number;
      approver_roles: string[];
      approver_user_ids: string[];
    }>;
    overlap_warnings?: string[];
  }> =>
    apiRequest(`/api/v1/approvals/${bizId}/workflows/preview`, { method: 'POST', body: JSON.stringify(payload) }),

  listDelegations: (bizId: string): Promise<ApprovalDelegation[]> =>
    apiRequest(`/api/v1/approvals/${bizId}/delegations`),

  createDelegation: (bizId: string, payload: Record<string, unknown>): Promise<{ id: string }> =>
    apiRequest(`/api/v1/approvals/${bizId}/delegations`, { method: 'POST', body: JSON.stringify(payload) }),

  revokeDelegation: (bizId: string, delegationId: string): Promise<{ id: string; is_active: boolean }> =>
    apiRequest(`/api/v1/approvals/${bizId}/delegations/${encodeURIComponent(delegationId)}/revoke`, {
      method: 'POST',
    }),

  listNotifications: (bizId: string): Promise<ApprovalNotificationEvent[]> =>
    apiRequest(`/api/v1/approvals/${bizId}/notifications`),
};

export function hasStageApprover(stage: {
  approver_roles?: string[];
  approver_user_ids?: string[];
}): boolean {
  return (stage.approver_roles?.length ?? 0) > 0 || (stage.approver_user_ids?.length ?? 0) > 0;
}

export interface DraftApprovalStage {
  stage_key: string;
  name: string;
  mode: 'SEQUENTIAL' | 'PARALLEL';
  required_approvals: number;
  approver_roles: string[];
  approver_user_ids: string[];
  min_amount: string;
  max_amount: string;
  due_hours: string;
  escalation_role: string;
  escalation_user_id: string;
  require_comment_on_reject: boolean;
  require_evidence: boolean;
}

export interface DraftWorkflowVersion {
  effective_from: string;
  effective_to: string;
  min_amount: string;
  max_amount: string;
  currency: string;
  department_scope: string;
  trigger_conditions_json: Record<string, unknown>;
  sod_policy: string;
  require_evidence: boolean;
  allow_self_approval_sole_prop: boolean;
  allow_withdrawal: boolean;
  allow_return_for_correction: boolean;
  allow_cancellation: boolean;
  escalation_hours: string;
  stages: DraftApprovalStage[];
}

export function getLatestWorkflowVersion(
  versions?: ApprovalWorkflowVersion[] | null
): ApprovalWorkflowVersion | null {
  if (!versions || versions.length === 0) return null;
  return versions.reduce((best, curr) =>
    curr.version_number > best.version_number ? curr : best
  );
}

function cloneJsonObject(value?: Record<string, unknown> | null): Record<string, unknown> {
  if (!value || typeof value !== 'object') return {};
  return JSON.parse(JSON.stringify(value)) as Record<string, unknown>;
}

export function buildVersionDraftFromLatest(
  latest: ApprovalWorkflowVersion | null
): DraftWorkflowVersion {
  const orderedStages = [...(latest?.stages || [])].sort(
    (a, b) => a.stage_order - b.stage_order
  );
  return {
    effective_from: latest?.effective_from ?? '',
    effective_to: latest?.effective_to ?? '',
    min_amount: latest?.min_amount ?? '',
    max_amount: latest?.max_amount ?? '',
    currency: latest?.currency ?? '',
    department_scope: latest?.department_scope ?? '',
    trigger_conditions_json: cloneJsonObject(latest?.trigger_conditions_json),
    sod_policy: latest?.sod_policy || 'STRICT_DUAL_CONTROL',
    require_evidence: Boolean(latest?.require_evidence),
    allow_self_approval_sole_prop: Boolean(latest?.allow_self_approval_sole_prop),
    allow_withdrawal: latest ? Boolean(latest.allow_withdrawal) : true,
    allow_return_for_correction: latest ? Boolean(latest.allow_return_for_correction) : true,
    allow_cancellation: latest ? Boolean(latest.allow_cancellation) : true,
    escalation_hours:
      latest?.escalation_hours !== null && latest?.escalation_hours !== undefined
        ? String(latest.escalation_hours)
        : '',
    stages: orderedStages.map((s) => ({
      stage_key: s.stage_key,
      name: s.name,
      mode: s.mode === 'PARALLEL' ? 'PARALLEL' : 'SEQUENTIAL',
      required_approvals: Math.max(1, Number(s.required_approvals || 1)),
      approver_roles: [...(s.approver_roles || [])],
      approver_user_ids: [...(s.approver_user_ids || [])],
      min_amount: s.min_amount ?? '',
      max_amount: s.max_amount ?? '',
      due_hours:
        s.due_hours !== null && s.due_hours !== undefined ? String(s.due_hours) : '',
      escalation_role: s.escalation_role ?? '',
      escalation_user_id: s.escalation_user_id ?? '',
      require_comment_on_reject:
        s.require_comment_on_reject !== undefined ? Boolean(s.require_comment_on_reject) : true,
      require_evidence: Boolean(s.require_evidence),
    })),
  };
}

export function buildVersionPayload(draft: DraftWorkflowVersion): Record<string, unknown> {
  const escHours = draft.escalation_hours.trim();
  return {
    effective_from: draft.effective_from.trim() || null,
    effective_to: draft.effective_to.trim() || null,
    min_amount: draft.min_amount.trim() || null,
    max_amount: draft.max_amount.trim() || null,
    currency: draft.currency.trim().toUpperCase() || null,
    department_scope: draft.department_scope.trim() || null,
    trigger_conditions_json: cloneJsonObject(draft.trigger_conditions_json),
    sod_policy: draft.sod_policy,
    require_evidence: draft.require_evidence,
    allow_self_approval_sole_prop: draft.allow_self_approval_sole_prop,
    allow_withdrawal: draft.allow_withdrawal,
    allow_return_for_correction: draft.allow_return_for_correction,
    allow_cancellation: draft.allow_cancellation,
    escalation_hours: escHours ? Number(escHours) : null,
    stages: draft.stages.map((s, idx) => {
      const stageDue = s.due_hours.trim();
      return {
        stage_order: idx + 1,
        stage_key: s.stage_key.trim().toUpperCase(),
        name: s.name.trim() || `Stage ${idx + 1}`,
        mode: s.mode,
        required_approvals: Math.max(1, Number(s.required_approvals || 1)),
        approver_roles: [...s.approver_roles],
        approver_user_ids: [...s.approver_user_ids],
        min_amount: s.min_amount.trim() || null,
        max_amount: s.max_amount.trim() || null,
        due_hours: stageDue ? Number(stageDue) : null,
        escalation_role: s.escalation_role.trim().toLowerCase() || null,
        escalation_user_id: s.escalation_user_id.trim() || null,
        require_comment_on_reject: s.require_comment_on_reject,
        require_evidence: s.require_evidence,
      };
    }),
  };
}

export function canAdminWorkflows(role?: string | null): boolean {
  const norm = (role || '').trim().toLowerCase();
  return norm === 'owner' || norm === 'admin';
}

export function isApprovalOverdue(dueAt: string | null | undefined, status: string, nowMs = Date.now()): boolean {
  if (status !== 'PENDING' || !dueAt) return false;
  const t = Date.parse(dueAt);
  return Number.isFinite(t) && t < nowMs;
}

export function formatApprovalAmount(amount: string | null | undefined, currency: string | null | undefined): string {
  if (amount === null || amount === undefined || amount === '') return '—';
  const n = Number(amount);
  if (!Number.isFinite(n)) return `${amount} ${currency || ''}`.trim();
  const f = n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return currency ? `${f} ${currency}` : f;
}

export function shortHash(hash: string | null | undefined): string {
  if (!hash) return '—';
  return hash.length > 12 ? `${hash.slice(0, 12)}…` : hash;
}
