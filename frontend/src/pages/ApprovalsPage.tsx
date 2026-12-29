import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  GitBranch,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react';
import {
  ApprovalBiSummary,
  ApprovalCatalogItem,
  ApprovalDelegation,
  ApprovalDetailResponse,
  ApprovalInstance,
  ApprovalNotificationEvent,
  ApprovalsApi,
  ApprovalWorkflow,
  ApprovalWorkflowVersion,
  buildVersionDraftFromLatest,
  buildVersionPayload,
  DraftWorkflowVersion,
  formatApprovalAmount,
  getLatestWorkflowVersion,
  hasStageApprover,
  isApprovalOverdue,
  shortHash,
} from '../services/approvals';
import { AuthService } from '../services/auth';
import { OrganizationMember, OrganizationService } from '../services/organizations';
import { useEffectivePermissions } from '../hooks/useEffectivePermissions';

interface ApprovalsPageProps {
  businessId?: string;
  activeRole?: string;
}

type MainTab =
  | 'my_pending'
  | 'submitted_by_me'
  | 'delegated'
  | 'overdue'
  | 'completed'
  | 'rejected_returned'
  | 'submit'
  | 'workflows'
  | 'delegations'
  | 'notifications';

const INBOX_TABS: Array<{ key: MainTab; label: string }> = [
  { key: 'my_pending', label: 'My Pending' },
  { key: 'submitted_by_me', label: 'Submitted by Me' },
  { key: 'delegated', label: 'Delegated' },
  { key: 'overdue', label: 'Overdue' },
  { key: 'completed', label: 'Completed' },
  { key: 'rejected_returned', label: 'Rejected / Returned' },
];

const STATUS_BADGE: Record<string, string> = {
  PENDING: 'bg-amber-950/60 text-amber-300 border-amber-700/60',
  APPROVED: 'bg-emerald-950/60 text-emerald-300 border-emerald-700/60',
  REJECTED: 'bg-rose-950/60 text-rose-300 border-rose-700/60',
  RETURNED: 'bg-orange-950/60 text-orange-300 border-orange-700/60',
  WITHDRAWN: 'bg-slate-800 text-slate-300 border-slate-600/60',
  CANCELLED: 'bg-slate-900 text-slate-400 border-slate-700/60',
  SUPERSEDED: 'bg-slate-900 text-slate-400 border-slate-700/60',
};

export const ApprovalsPage: React.FC<ApprovalsPageProps> = ({ businessId, activeRole }) => {
  const [tab, setTab] = useState<MainTab>('my_pending');
  const [search, setSearch] = useState('');
  const [moduleFilter, setModuleFilter] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');
  const [sortBy, setSortBy] = useState('created_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);

  const [catalog, setCatalog] = useState<ApprovalCatalogItem[]>([]);
  const [bi, setBi] = useState<ApprovalBiSummary | null>(null);
  const [items, setItems] = useState<ApprovalInstance[]>([]);
  const [total, setTotal] = useState(0);
  const [workflows, setWorkflows] = useState<ApprovalWorkflow[]>([]);
  const [delegations, setDelegations] = useState<ApprovalDelegation[]>([]);
  const [notifications, setNotifications] = useState<ApprovalNotificationEvent[]>([]);
  const [selected, setSelected] = useState<ApprovalDetailResponse | null>(null);
  const [actionComment, setActionComment] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Submit form state
  const [subEntityType, setSubEntityType] = useState('PURCHASE_REQUEST');
  const [subEntityId, setSubEntityId] = useState('');
  const [subUseSource, setSubUseSource] = useState(false);
  const [subEntityRef, setSubEntityRef] = useState('');
  const [subTitle, setSubTitle] = useState('');
  const [subDept, setSubDept] = useState('Operations');
  const [subAmount, setSubAmount] = useState('');
  const [subCurrency, setSubCurrency] = useState('AED');
  const [subPriority, setSubPriority] = useState('NORMAL');
  const [subComment, setSubComment] = useState('');

  // Multi-Stage Workflow Admin form state (WP-50A)
  type DraftStage = {
    stage_key: string;
    name: string;
    mode: 'SEQUENTIAL' | 'PARALLEL';
    required_approvals: number;
    approver_roles: string[];
    approver_user_ids: string[];
    due_hours: string;
    require_evidence: boolean;
  };
  const [wfCode, setWfCode] = useState('');
  const [wfName, setWfName] = useState('');
  const [wfModule, setWfModule] = useState('PROCUREMENT');
  const [wfEntityType, setWfEntityType] = useState('PURCHASE_REQUEST');
  const [wfMinAmt, setWfMinAmt] = useState('');
  const [wfMaxAmt, setWfMaxAmt] = useState('');
  const [wfCurrency, setWfCurrency] = useState('');
  const [wfDeptScope, setWfDeptScope] = useState('');
  const [wfSod, setWfSod] = useState('STRICT_DUAL_CONTROL');
  const [wfDueHours, setWfDueHours] = useState('24');
  const [wfPublishNow, setWfPublishNow] = useState(true);
  const [wfStages, setWfStages] = useState<DraftStage[]>([
    { stage_key: 'STAGE_1', name: 'Primary Review', mode: 'SEQUENTIAL', required_approvals: 1, approver_roles: ['admin'], approver_user_ids: [], due_hours: '24', require_evidence: false },
  ]);
  const [orgMembers, setOrgMembers] = useState<OrganizationMember[]>([]);
  const [versionTargetWf, setVersionTargetWf] = useState<ApprovalWorkflow | null>(null);
  const [versionDraft, setVersionDraft] = useState<DraftWorkflowVersion | null>(null);
  const [versionSourceNumber, setVersionSourceNumber] = useState<number | null>(null);
  const [confirmPublish, setConfirmPublish] = useState<{ wf: ApprovalWorkflow; ver: ApprovalWorkflowVersion } | null>(null);
  const [previewData, setPreviewData] = useState<{
    matched: boolean;
    reason?: string;
    workflowCode?: string;
    versionNumber?: number;
    sodPolicy?: string;
    stages?: Array<{ stage_order: number; stage_key: string; name: string; mode: string; required_approvals: number; approver_roles: string[] }>;
    warnings?: string[];
  } | null>(null);
  const [confirmToggleWf, setConfirmToggleWf] = useState<ApprovalWorkflow | null>(null);

  // Delegation form state
  const [delUser, setDelUser] = useState('');
  const [delModule, setDelModule] = useState('');
  const [delMaxAmt, setDelMaxAmt] = useState('');
  const [delEndDays, setDelEndDays] = useState('7');
  const [delReason, setDelReason] = useState('');

  const activeOrgId = AuthService.getActiveOrgId();
  const { hasPermission } = useEffectivePermissions(activeOrgId);
  const isAdmin = hasPermission('iam.roles.manage');
  const isReadOnly = (activeRole || '').toLowerCase() === 'viewer';

  const loadData = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [catRes, biRes] = await Promise.all([
        ApprovalsApi.getCatalog(businessId),
        ApprovalsApi.getBiSummary(businessId),
      ]);
      setCatalog(catRes);
      setBi(biRes);
      if (INBOX_TABS.some((t) => t.key === tab)) {
        const res = await ApprovalsApi.getInbox(businessId, {
          tab,
          module: moduleFilter || undefined,
          priority: priorityFilter || undefined,
          search: search || undefined,
          sort_by: sortBy,
          sort_dir: sortDir,
          page,
          page_size: 20,
        });
        setItems(res.items);
        setTotal(res.total);
      } else if (tab === 'workflows') {
        const wfList = await ApprovalsApi.listWorkflows(businessId);
        setWorkflows(wfList);
        if (activeOrgId && isAdmin) {
          OrganizationService.listMembers(activeOrgId)
            .then(setOrgMembers)
            .catch(() => setOrgMembers([]));
        }
      } else if (tab === 'delegations') {
        setDelegations(await ApprovalsApi.listDelegations(businessId));
      } else if (tab === 'notifications') {
        setNotifications(await ApprovalsApi.listNotifications(businessId));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load approvals workspace.');
    } finally {
      setLoading(false);
    }
  }, [businessId, tab, moduleFilter, priorityFilter, search, sortBy, sortDir, page, activeOrgId, isAdmin]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openDetail = async (id: string) => {
    if (!businessId) return;
    setError(null);
    try {
      setSelected(await ApprovalsApi.getInstanceDetail(businessId, id));
      setActionComment('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load approval detail.');
    }
  };

  const runAction = async (kind: 'approve' | 'reject' | 'return' | 'resubmit' | 'withdraw' | 'cancel' | 'escalate') => {
    if (!businessId || !selected) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    const inst = selected.instance;
    try {
      const payload = {
        comment: actionComment.trim() || undefined,
        expected_transaction_version: inst.transaction_version,
        expected_snapshot_hash: inst.snapshot_hash,
      };
      if (kind === 'approve') await ApprovalsApi.approve(businessId, inst.id, payload);
      if (kind === 'reject') await ApprovalsApi.reject(businessId, inst.id, payload);
      if (kind === 'return') await ApprovalsApi.returnForCorrection(businessId, inst.id, payload);
      if (kind === 'resubmit') await ApprovalsApi.resubmit(businessId, inst.id, { comment: actionComment.trim() || undefined });
      if (kind === 'withdraw') await ApprovalsApi.withdraw(businessId, inst.id, actionComment.trim() || undefined);
      if (kind === 'cancel') await ApprovalsApi.cancel(businessId, inst.id, actionComment.trim() || undefined);
      if (kind === 'escalate') await ApprovalsApi.escalate(businessId, inst.id, actionComment.trim() || undefined);
      setNotice(`Recorded ${kind.toUpperCase()} for ${inst.entity_ref} (zero GL/payment side effects).`);
      await openDetail(inst.id);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Action '${kind}' failed.`);
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!businessId || !subEntityId.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await ApprovalsApi.submitInstance(businessId, subUseSource ? {
        entity_type: subEntityType,
        entity_id: subEntityId.trim(),
        use_source_record: true,
        priority: subPriority,
        comment: subComment.trim() || undefined,
      } : {
        entity_type: subEntityType,
        entity_id: subEntityId.trim(),
        entity_ref: subEntityRef.trim() || subEntityId.trim(),
        title: subTitle.trim() || `${subEntityType} ${subEntityRef || subEntityId}`,
        department: subDept.trim() || undefined,
        amount: subAmount ? subAmount : undefined,
        currency: subCurrency.trim().toUpperCase() || undefined,
        priority: subPriority,
        comment: subComment.trim() || undefined,
      });
      setNotice(`Submitted ${created.entity_ref} (v${created.transaction_version}) for approval.`);
      setSubEntityId('');
      setSubEntityRef('');
      setSubTitle('');
      setSubAmount('');
      setSubComment('');
      setTab('submitted_by_me');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit approval request.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateWorkflow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!businessId || !wfCode.trim() || !wfName.trim()) return;
    setError(null);
    setNotice(null);

    if (wfStages.length === 0) {
      setError('Define at least one approval stage before saving.');
      return;
    }
    const keys = new Set<string>();
    for (let i = 0; i < wfStages.length; i += 1) {
      const st = wfStages[i];
      const k = st.stage_key.trim().toUpperCase();
      if (!k || keys.has(k)) {
        setError(`Stage ${i + 1} has an empty or duplicate stage key '${k}'.`);
        return;
      }
      keys.add(k);
      if (!hasStageApprover(st)) {
        setError(`Stage ${i + 1} ('${st.name}') requires at least one approver role or organization member.`);
        return;
      }
    }
    if (wfMinAmt && wfMaxAmt && Number(wfMaxAmt) < Number(wfMinAmt)) {
      setError('Max amount must be greater than or equal to min amount.');
      return;
    }

    setBusy(true);
    try {
      await ApprovalsApi.createWorkflow(businessId, {
        code: wfCode.trim().toUpperCase(),
        name: wfName.trim(),
        module: wfModule,
        entity_type: wfEntityType,
        transaction_type: 'DEFAULT',
        publish_immediately: wfPublishNow,
        version: {
          sod_policy: wfSod,
          min_amount: wfMinAmt || null,
          max_amount: wfMaxAmt || null,
          currency: wfCurrency.trim().toUpperCase() || null,
          department_scope: wfDeptScope.trim() || null,
          escalation_hours: wfDueHours ? Number(wfDueHours) : null,
          stages: wfStages.map((s, idx) => ({
            stage_order: idx + 1,
            stage_key: s.stage_key.trim().toUpperCase(),
            name: s.name.trim() || `Stage ${idx + 1}`,
            mode: s.mode,
            required_approvals: Math.max(1, Number(s.required_approvals || 1)),
            approver_roles: s.approver_roles,
            approver_user_ids: s.approver_user_ids,
            due_hours: s.due_hours ? Number(s.due_hours) : null,
            require_evidence: s.require_evidence,
          })),
        },
      });
      setWfCode('');
      setWfName('');
      setWfMinAmt('');
      setWfMaxAmt('');
      setWfCurrency('');
      setWfDeptScope('');
      setNotice(wfPublishNow ? 'Created and published multi-stage workflow policy.' : 'Saved workflow draft (not yet active).');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Workflow creation failed.');
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    if (!businessId) return;
    try {
      const res = await ApprovalsApi.previewWorkflow(businessId, {
        module: wfModule,
        entity_type: wfEntityType,
        amount: wfMinAmt || undefined,
        currency: wfCurrency.trim().toUpperCase() || undefined,
        department: wfDeptScope.trim() || undefined,
      });
      setPreviewData(
        res.matched
          ? {
              matched: true,
              workflowCode: res.workflow?.code,
              versionNumber: res.version?.version_number,
              sodPolicy: res.version?.sod_policy,
              stages: res.route_preview || res.version?.stages.map((s) => ({
                stage_order: s.stage_order,
                stage_key: s.stage_key,
                name: s.name,
                mode: s.mode,
                required_approvals: s.required_approvals,
                approver_roles: s.approver_roles || s.eligible_roles || [],
              })),
              warnings: res.overlap_warnings || [],
            }
          : { matched: false, reason: res.reason || 'NO_MATCHING_WORKFLOW' }
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Preview failed.');
    }
  };

  const handleCreateDelegation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!businessId || !delUser.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const start = new Date();
      const end = new Date(start.getTime() + Math.max(1, Number(delEndDays || '7')) * 86400000);
      await ApprovalsApi.createDelegation(businessId, {
        delegate_user_id: delUser.trim(),
        module: delModule || undefined,
        max_amount: delMaxAmt || undefined,
        starts_at: start.toISOString(),
        ends_at: end.toISOString(),
        reason: delReason.trim() || undefined,
      });
      setDelUser('');
      setDelMaxAmt('');
      setDelReason('');
      setNotice('Created time-bound delegation.');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delegation failed.');
    } finally {
      setBusy(false);
    }
  };

  if (!businessId) {
    return (
      <div className="p-6 rounded-lg bg-surface border border-surface-elevated text-sm text-slate-300">
        Select an active business workspace to manage approvals.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 pb-4 border-b border-surface-elevated">
        <div>
          <h1 className="text-xl font-semibold text-slate-100 tracking-tight flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-cyan-400" />
            Universal Approvals & Workflow Governance
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Maker/Checker SoD · Immutable decision history · Zero auto GL postings or payments · Internal notification events only
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin ? (
            <>
              <button
                type="button"
                onClick={async () => {
                  setError(null);
                  try {
                    const res = await ApprovalsApi.escalateOverdue(businessId);
                    setNotice(`Manual escalation sweep completed: ${res.escalated_count} escalated.`);
                    await loadData();
                  } catch (err) {
                    setError(err instanceof Error ? err.message : 'Escalation sweep failed.');
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-700/50 bg-amber-950/30 text-xs text-amber-200 hover:bg-amber-900/40"
              >
                <AlertTriangle className="w-3.5 h-3.5" /> Escalate Overdue
              </button>
              <button
                type="button"
                onClick={async () => {
                  setError(null);
                  try {
                    const res = await ApprovalsApi.expireOverdue(businessId);
                    setNotice(`Manual expiry sweep completed: ${res.expired_count} expired.`);
                    await loadData();
                  } catch (err) {
                    setError(err instanceof Error ? err.message : 'Expiry sweep failed.');
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-600/60 bg-slate-900/60 text-xs text-slate-200 hover:bg-slate-800"
              >
                Expire Overdue
              </button>
            </>
          ) : null}
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-surface-elevated bg-surface text-xs text-slate-200 hover:bg-surface-elevated disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      {bi && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {[
            ['Pending', bi.pending_count, 'text-amber-300'],
            ['Overdue', bi.overdue_count, 'text-rose-300'],
            ['Approved', bi.approved_count, 'text-emerald-300'],
            ['Rejected', bi.rejected_count, 'text-rose-300'],
            ['Returned', bi.returned_count, 'text-orange-300'],
            ['Avg SLA (h)', bi.avg_turnaround_hours ?? '—', 'text-slate-100'],
          ].map(([label, val, cls]) => (
            <div key={String(label)} className="p-3 rounded-lg bg-surface border border-surface-elevated">
              <div className="text-[10px] uppercase tracking-wide text-slate-400">{label}</div>
              <div className={`text-xl font-semibold tabular-nums mt-0.5 ${cls}`}>{val}</div>
            </div>
          ))}
        </div>
      )}

      {error && (
        <div className="px-3 py-2 rounded-lg border border-rose-700/60 bg-rose-950/50 text-xs text-rose-200 flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)}><X className="w-3.5 h-3.5" /></button>
        </div>
      )}
      {notice && (
        <div className="px-3 py-2 rounded-lg border border-emerald-700/50 bg-emerald-950/40 text-xs text-emerald-200 flex items-center justify-between">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)}><X className="w-3.5 h-3.5" /></button>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex items-center gap-1 overflow-x-auto border-b border-surface-elevated pb-px">
        {INBOX_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => { setTab(t.key); setPage(1); }}
            className={`px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 ${
              tab === t.key ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
        {!isReadOnly && (
          <button type="button" onClick={() => setTab('submit')} className={`px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 inline-flex items-center gap-1 ${tab === 'submit' ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}>
            <Plus className="w-3.5 h-3.5" /> Submit
          </button>
        )}
        <button type="button" onClick={() => setTab('workflows')} className={`px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 inline-flex items-center gap-1 ${tab === 'workflows' ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}>
          <GitBranch className="w-3.5 h-3.5" /> Workflows
        </button>
        <button type="button" onClick={() => setTab('delegations')} className={`px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 ${tab === 'delegations' ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}>
          Delegations
        </button>
        <button type="button" onClick={() => setTab('notifications')} className={`px-3 py-2 text-xs font-medium whitespace-nowrap border-b-2 inline-flex items-center gap-1 ${tab === 'notifications' ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}>
          <Bell className="w-3.5 h-3.5" /> Events
        </button>
      </div>

      {/* Inbox List */}
      {INBOX_TABS.some((t) => t.key === tab) && (
        <div className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
            <input
              type="text"
              placeholder="Search reference or title..."
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100 sm:col-span-2"
            />
            <select aria-label="Filter by module" value={moduleFilter} onChange={(e) => { setModuleFilter(e.target.value); setPage(1); }} className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100">
              <option value="">All Modules</option>
              {['FINANCE', 'PROCUREMENT', 'INVENTORY', 'HR', 'PROJECTS', 'CRM'].map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
            <select aria-label="Filter by priority" value={priorityFilter} onChange={(e) => { setPriorityFilter(e.target.value); setPage(1); }} className="px-3 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100">
              <option value="">All Priorities</option>
              {['LOW', 'NORMAL', 'HIGH', 'URGENT'].map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
            <div className="flex gap-1">
              <select aria-label="Sort inbox by" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setPage(1); }} className="flex-1 px-2 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-100">
                <option value="created_at">Created</option>
                <option value="due_at">Due</option>
                <option value="amount">Amount</option>
                <option value="priority">Priority</option>
              </select>
              <button
                type="button"
                aria-label="Toggle sort direction"
                onClick={() => { setSortDir((d) => (d === 'desc' ? 'asc' : 'desc')); setPage(1); }}
                className="px-2 py-1.5 rounded-lg bg-void border border-surface-elevated text-xs text-slate-200 font-mono"
              >
                {sortDir === 'desc' ? '↓' : '↑'}
              </button>
            </div>
          </div>

          <div className="rounded-lg bg-surface border border-surface-elevated overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-void text-slate-400 border-b border-surface-elevated">
                <tr>
                  <th className="px-3 py-2 font-medium">Ref</th>
                  <th className="px-3 py-2 font-medium">Title</th>
                  <th className="px-3 py-2 font-medium">Module / Type</th>
                  <th className="px-3 py-2 font-medium text-right">Amount</th>
                  <th className="px-3 py-2 font-medium">Stage</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated text-slate-200">
                {items.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-3 py-8 text-center text-slate-400">
                      No approval items in this view.
                    </td>
                  </tr>
                ) : (
                  items.map((row) => (
                    <tr key={row.id} className="hover:bg-surface-elevated/40">
                      <td className="px-3 py-2 font-mono text-slate-100 whitespace-nowrap">
                        {row.entity_ref}
                        <span className="ml-1 text-[10px] text-slate-500">v{row.transaction_version}</span>
                      </td>
                      <td className="px-3 py-2">
                        <div>{row.title}</div>
                        {isApprovalOverdue(row.due_at, row.status) ? (
                          <span className="text-[10px] text-rose-400 font-mono">OVERDUE</span>
                        ) : null}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-400">
                        {row.module} · {row.entity_type}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">
                        {formatApprovalAmount(row.amount, row.currency)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">{row.current_stage_order} / {row.stages.length}</td>
                      <td className="px-3 py-2">
                        <span className={`px-2 py-0.5 rounded border font-mono text-[10px] ${STATUS_BADGE[row.status] || STATUS_BADGE.CANCELLED}`}>
                          {row.status}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button type="button" onClick={() => openDetail(row.id)} className="text-cyan-400 hover:text-cyan-300 font-medium">
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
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
      )}

      {/* Submit Tab */}
      {tab === 'submit' && (
        <form onSubmit={handleSubmitRequest} className="p-4 rounded-lg bg-surface border border-surface-elevated space-y-3 max-w-2xl">
          <h2 className="text-sm font-semibold text-slate-100">Submit Eligible Transaction for Approval</h2>
          <label className="inline-flex items-center gap-2 text-xs text-slate-300">
            <input type="checkbox" checked={subUseSource} onChange={(e) => setSubUseSource(e.target.checked)} className="rounded border-surface-elevated bg-void" />
            Extract authoritative snapshot directly from module record ID
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <label className="flex flex-col gap-1 text-slate-400">
              Entity Type
              <select value={subEntityType} onChange={(e) => setSubEntityType(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
                {catalog.map((c) => (
                  <option key={c.entity_type} value={c.entity_type}>{c.module} — {c.label}</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-slate-400">
              Transaction ID *
              <input type="text" required value={subEntityId} onChange={(e) => setSubEntityId(e.target.value)} placeholder="e.g. pr-001" className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 font-mono" />
            </label>
            <label className="flex flex-col gap-1 text-slate-400">
              Reference Code
              <input type="text" value={subEntityRef} onChange={(e) => setSubEntityRef(e.target.value)} placeholder="e.g. PR-2026-001" className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 font-mono" />
            </label>
            <label className="flex flex-col gap-1 text-slate-400">
              Department
              <input type="text" value={subDept} onChange={(e) => setSubDept(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100" />
            </label>
            <label className="flex flex-col gap-1 text-slate-400 sm:col-span-2">
              Title
              <input type="text" value={subTitle} onChange={(e) => setSubTitle(e.target.value)} placeholder="Clear business summary" className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100" />
            </label>
            <label className="flex flex-col gap-1 text-slate-400">
              Amount (optional)
              <input type="number" step="0.01" min="0" value={subAmount} onChange={(e) => setSubAmount(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 tabular-nums" />
            </label>
            <label className="flex flex-col gap-1 text-slate-400">
              Currency / Priority
              <div className="flex gap-2">
                <input type="text" maxLength={3} value={subCurrency} onChange={(e) => setSubCurrency(e.target.value.toUpperCase())} className="w-20 px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 font-mono" />
                <select value={subPriority} onChange={(e) => setSubPriority(e.target.value)} className="flex-1 px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
                  {['LOW', 'NORMAL', 'HIGH', 'URGENT'].map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </div>
            </label>
            <label className="flex flex-col gap-1 text-slate-400 sm:col-span-2">
              Justification / Comment
              <textarea rows={2} value={subComment} onChange={(e) => setSubComment(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100" />
            </label>
          </div>
          <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-cyan-950 border border-cyan-600/60 text-xs text-cyan-200 hover:bg-cyan-900 disabled:opacity-50">
            Submit for Approval
          </button>
        </form>
      )}

      {/* Workflows Admin Tab */}
      {tab === 'workflows' && (
        <div className="space-y-4">
          {isAdmin && (
            <form onSubmit={handleCreateWorkflow} className="p-4 rounded-lg bg-surface border border-surface-elevated space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-100">Multi-Stage Workflow Policy Builder</h2>
                <button type="button" onClick={handlePreview} className="px-2.5 py-1 rounded border border-cyan-700/50 text-xs text-cyan-300 hover:bg-cyan-950/40">
                  Preview Active Route
                </button>
              </div>
              {previewData && (
                <div className="p-3 rounded-lg bg-void border border-surface-elevated space-y-2 text-xs">
                  {previewData.matched ? (
                    <>
                      <div className="font-mono text-emerald-300">
                        Matched: {previewData.workflowCode} v{previewData.versionNumber} · SoD: {previewData.sodPolicy}
                      </div>
                      {previewData.warnings && previewData.warnings.length > 0 && (
                        <div className="text-amber-300 text-[11px]">{previewData.warnings.join(' | ')}</div>
                      )}
                      <div className="flex flex-wrap items-center gap-2">
                        {(previewData.stages || []).map((st, idx) => (
                          <div key={st.stage_key} className="px-2.5 py-1 rounded bg-surface border border-surface-elevated font-mono text-[11px] text-slate-200">
                            {idx + 1}. {st.name} ({st.mode} · {st.required_approvals}× [{st.approver_roles.join(', ')}])
                          </div>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="font-mono text-amber-300">No active workflow matches: {previewData.reason}</div>
                  )}
                </div>
              )}
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
                <input required placeholder="Workflow code (e.g. PR_MULTI)" value={wfCode} onChange={(e) => setWfCode(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 font-mono" />
                <input required placeholder="Workflow name" value={wfName} onChange={(e) => setWfName(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 md:col-span-2" />
                <select aria-label="SoD Policy" value={wfSod} onChange={(e) => setWfSod(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
                  {['STRICT_DUAL_CONTROL', 'CREATOR_NE_APPROVER', 'REQUESTER_NE_APPROVER', 'PREPARER_NE_FINAL', 'EDITOR_NE_APPROVER'].map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
                <select aria-label="Module" value={wfModule} onChange={(e) => setWfModule(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
                  {['PROCUREMENT', 'FINANCE', 'INVENTORY', 'HR', 'PROJECTS', 'CRM'].map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
                <select aria-label="Entity type" value={wfEntityType} onChange={(e) => setWfEntityType(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
                  {catalog.map((c) => <option key={c.entity_type} value={c.entity_type}>{c.entity_type}</option>)}
                </select>
                <div className="flex gap-2">
                  <input type="number" min="0" placeholder="Min amt" value={wfMinAmt} onChange={(e) => setWfMinAmt(e.target.value)} className="w-1/2 px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 tabular-nums" />
                  <input type="number" min="0" placeholder="Max amt" value={wfMaxAmt} onChange={(e) => setWfMaxAmt(e.target.value)} className="w-1/2 px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 tabular-nums" />
                </div>
                <div className="flex gap-2">
                  <input type="text" maxLength={3} placeholder="CCY" value={wfCurrency} onChange={(e) => setWfCurrency(e.target.value.toUpperCase())} className="w-16 px-2 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 font-mono" />
                  <input type="text" placeholder="Dept scope" value={wfDeptScope} onChange={(e) => setWfDeptScope(e.target.value)} className="flex-1 px-2 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100" />
                  <input type="number" min="1" placeholder="SLA h" value={wfDueHours} onChange={(e) => setWfDueHours(e.target.value)} className="w-16 px-2 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 tabular-nums" />
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-200">Approval Stages ({wfStages.length})</span>
                  <button
                    type="button"
                    onClick={() =>
                      setWfStages((prev) => [
                        ...prev,
                        {
                          stage_key: `STAGE_${prev.length + 1}`,
                          name: `Stage ${prev.length + 1}`,
                          mode: 'SEQUENTIAL',
                          required_approvals: 1,
                          approver_roles: ['owner'],
                          approver_user_ids: [],
                          due_hours: wfDueHours || '24',
                          require_evidence: false,
                        },
                      ])
                    }
                    className="inline-flex items-center gap-1 px-2 py-1 rounded border border-cyan-700/50 text-cyan-300 hover:bg-cyan-950/40"
                  >
                    <Plus className="w-3 h-3" /> Add Stage
                  </button>
                </div>
                {wfStages.map((st, idx) => (
                  <div key={idx} className="p-3 rounded-lg bg-void border border-surface-elevated grid grid-cols-1 lg:grid-cols-12 gap-2 items-center text-xs">
                    <div className="lg:col-span-2 flex items-center gap-1">
                      <span className="font-mono text-slate-400">#{idx + 1}</span>
                      <input
                        value={st.stage_key}
                        onChange={(e) => setWfStages((p) => p.map((x, i) => (i === idx ? { ...x, stage_key: e.target.value } : x)))}
                        placeholder="KEY"
                        className="w-full px-2 py-1 rounded bg-surface border border-surface-elevated font-mono text-slate-100"
                      />
                    </div>
                    <input
                      value={st.name}
                      onChange={(e) => setWfStages((p) => p.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))}
                      placeholder="Stage name"
                      className="lg:col-span-2 px-2 py-1 rounded bg-surface border border-surface-elevated text-slate-100"
                    />
                    <select
                      aria-label={`Stage ${idx + 1} mode`}
                      value={st.mode}
                      onChange={(e) => setWfStages((p) => p.map((x, i) => (i === idx ? { ...x, mode: e.target.value === 'PARALLEL' ? 'PARALLEL' : 'SEQUENTIAL' } : x)))}
                      className="lg:col-span-2 px-2 py-1 rounded bg-surface border border-surface-elevated text-slate-100"
                    >
                      <option value="SEQUENTIAL">SEQUENTIAL</option>
                      <option value="PARALLEL">PARALLEL</option>
                    </select>
                    <input
                      type="number"
                      min="1"
                      max="10"
                      aria-label={`Stage ${idx + 1} required approvals`}
                      value={st.required_approvals}
                      onChange={(e) => setWfStages((p) => p.map((x, i) => (i === idx ? { ...x, required_approvals: Math.max(1, Number(e.target.value || 1)) } : x)))}
                      className="lg:col-span-1 px-2 py-1 rounded bg-surface border border-surface-elevated text-slate-100 tabular-nums"
                      title="Required approvals"
                    />
                    <div className="lg:col-span-3 flex flex-wrap gap-2">
                      {['owner', 'admin', 'checker'].map((role) => (
                        <label key={role} className="inline-flex items-center gap-1 text-[11px] text-slate-300">
                          <input
                            type="checkbox"
                            checked={st.approver_roles.includes(role)}
                            onChange={() =>
                              setWfStages((p) =>
                                p.map((x, i) =>
                                  i === idx
                                    ? {
                                        ...x,
                                        approver_roles: x.approver_roles.includes(role)
                                          ? x.approver_roles.filter((r) => r !== role)
                                          : [...x.approver_roles, role],
                                      }
                                    : x
                                )
                              )
                            }
                          />
                          {role}
                        </label>
                      ))}
                      <label className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                        <input
                          type="checkbox"
                          checked={st.require_evidence}
                          onChange={(e) => setWfStages((p) => p.map((x, i) => (i === idx ? { ...x, require_evidence: e.target.checked } : x)))}
                        />
                        evid
                      </label>
                      {orgMembers.length > 0 && (
                        <div className="w-full pt-1 flex flex-wrap gap-2 border-t border-surface-elevated/60 mt-1">
                          <span className="text-[10px] text-slate-500 w-full">Specific Approver Members (optional):</span>
                          {orgMembers.map((m) => (
                            <label key={m.user_id} className="inline-flex items-center gap-1 text-[11px] text-cyan-200">
                              <input
                                type="checkbox"
                                aria-label={`Stage ${idx + 1} member ${m.email}`}
                                checked={st.approver_user_ids.includes(m.user_id)}
                                onChange={() =>
                                  setWfStages((p) =>
                                    p.map((x, i) =>
                                      i === idx
                                        ? {
                                            ...x,
                                            approver_user_ids: x.approver_user_ids.includes(m.user_id)
                                              ? x.approver_user_ids.filter((u) => u !== m.user_id)
                                              : [...x.approver_user_ids, m.user_id],
                                          }
                                        : x
                                    )
                                  )
                                }
                              />
                              <span className="font-mono">{m.email}</span>
                            </label>
                          ))}
                        </div>
                      )}
                    </div>
                    <div className="lg:col-span-2 flex items-center justify-end gap-1">
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() =>
                          setWfStages((p) => {
                            const copy = [...p];
                            [copy[idx - 1], copy[idx]] = [copy[idx], copy[idx - 1]];
                            return copy;
                          })
                        }
                        className="px-1.5 py-0.5 rounded border border-surface-elevated disabled:opacity-30"
                        title="Move up"
                      >
                        ↑
                      </button>
                      <button
                        type="button"
                        disabled={idx === wfStages.length - 1}
                        onClick={() =>
                          setWfStages((p) => {
                            const copy = [...p];
                            [copy[idx + 1], copy[idx]] = [copy[idx], copy[idx + 1]];
                            return copy;
                          })
                        }
                        className="px-1.5 py-0.5 rounded border border-surface-elevated disabled:opacity-30"
                        title="Move down"
                      >
                        ↓
                      </button>
                      <button
                        type="button"
                        disabled={wfStages.length <= 1}
                        onClick={() => setWfStages((p) => p.filter((_, i) => i !== idx))}
                        className="px-1.5 py-0.5 rounded border border-rose-800/60 text-rose-300 disabled:opacity-30"
                        title="Remove stage"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex items-center gap-2 text-xs text-slate-300">
                  <input type="checkbox" checked={wfPublishNow} onChange={(e) => setWfPublishNow(e.target.checked)} />
                  Activate immediately after validation
                </label>
                <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-cyan-950 border border-cyan-600/60 text-xs text-cyan-200 hover:bg-cyan-900">
                  {wfPublishNow ? 'Validate, Create & Publish' : 'Save Draft Workflow'}
                </button>
              </div>
            </form>
          )}
          <div className="rounded-lg bg-surface border border-surface-elevated divide-y divide-surface-elevated">
            {workflows.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">No workflows configured for this business yet.</div>
            ) : (
              workflows.map((wf) => (
                <div key={wf.id} className="p-4 space-y-2 text-xs">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <div className="font-semibold text-slate-100">
                        <span className="font-mono text-cyan-300 mr-2">{wf.code}</span>
                        {wf.name}
                      </div>
                      <div className="text-[11px] text-slate-400 font-mono mt-0.5">
                        {wf.module} / {wf.entity_type} · {wf.version_count} version(s) · Status: {wf.status}
                      </div>
                    </div>
                    {isAdmin && (
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            const latest = getLatestWorkflowVersion(wf.versions);
                            setVersionDraft(buildVersionDraftFromLatest(latest));
                            setVersionSourceNumber(latest?.version_number ?? null);
                            setVersionTargetWf(wf);
                          }}
                          className="px-2.5 py-1 rounded border border-cyan-700/60 text-cyan-300 hover:bg-cyan-950/40"
                        >
                          Add Version
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmToggleWf(wf)}
                          className="px-2.5 py-1 rounded border border-surface-elevated text-slate-200 hover:bg-surface-elevated"
                        >
                          {wf.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}
                        </button>
                      </div>
                    )}
                  </div>
                  {wf.versions && wf.versions.length > 0 && (
                    <div className="space-y-1 pl-2 border-l border-surface-elevated">
                      {wf.versions.map((ver) => (
                        <div key={ver.id} className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-300">
                          <div className="font-mono">
                            v{ver.version_number} · <span className={ver.status === 'ACTIVE' ? 'text-emerald-300' : 'text-slate-400'}>{ver.status}</span>
                            {ver.stages?.map((s) => {
                              const users = s.approver_user_ids?.length ? ` users:[${s.approver_user_ids.map((uid) => orgMembers.find((m) => m.user_id === uid)?.email || uid.slice(0, 8)).join(', ')}]` : '';
                              return ` · ${s.stage_key}(roles:[${(s.approver_roles || []).join(',')}]${users})`;
                            })}
                          </div>
                          {isAdmin && ver.status === 'DRAFT' && (
                            <button
                              type="button"
                              onClick={() => setConfirmPublish({ wf, ver })}
                              className="px-2 py-0.5 rounded bg-emerald-800/80 text-emerald-100 hover:bg-emerald-700"
                            >
                              Publish v{ver.version_number}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
          {versionTargetWf && versionDraft && (
            <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
              <div className="w-full max-w-2xl rounded-lg bg-void border border-surface-elevated p-4 space-y-3 text-xs max-h-[85vh] overflow-y-auto">
                <h3 className="text-sm font-semibold text-slate-100">
                  Add Draft Version for <span className="font-mono text-cyan-300">{versionTargetWf.code}</span>
                </h3>
                <p className="text-slate-400">
                  Initialized from {versionSourceNumber ? `latest v${versionSourceNumber}` : 'defaults'}. Saves a new DRAFT version without affecting active v{versionTargetWf.versions?.find((v) => v.status === 'ACTIVE')?.version_number ?? 1} or pending approvals.
                </p>

                <div className="p-2.5 rounded border border-surface-elevated bg-surface space-y-2.5">
                  <div className="font-semibold text-slate-200">Workflow-Level Configuration</div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <label className="flex flex-col gap-1 text-slate-400">
                      SoD Policy
                      <select
                        aria-label="Draft version SoD policy"
                        value={versionDraft.sod_policy}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, sod_policy: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100"
                      >
                        {['STRICT_DUAL_CONTROL', 'CREATOR_NE_APPROVER', 'REQUESTER_NE_APPROVER', 'PREPARER_NE_FINAL', 'EDITOR_NE_APPROVER'].map((s) => (
                          <option key={s} value={s}>{s}</option>
                        ))}
                      </select>
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Currency
                      <input
                        type="text"
                        maxLength={3}
                        aria-label="Draft version currency"
                        placeholder="Any"
                        value={versionDraft.currency}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, currency: e.target.value.toUpperCase() } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100 font-mono"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Department Scope
                      <input
                        type="text"
                        aria-label="Draft version department scope"
                        placeholder="All departments"
                        value={versionDraft.department_scope}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, department_scope: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Min Amount
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        aria-label="Draft version min amount"
                        placeholder="No min"
                        value={versionDraft.min_amount}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, min_amount: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100 tabular-nums"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Max Amount
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        aria-label="Draft version max amount"
                        placeholder="No max"
                        value={versionDraft.max_amount}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, max_amount: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100 tabular-nums"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Escalation Hours
                      <input
                        type="number"
                        min="1"
                        aria-label="Draft version escalation hours"
                        placeholder="None"
                        value={versionDraft.escalation_hours}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, escalation_hours: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100 tabular-nums"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Effective From
                      <input
                        type="date"
                        aria-label="Draft version effective from"
                        value={versionDraft.effective_from}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, effective_from: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-slate-400">
                      Effective To
                      <input
                        type="date"
                        aria-label="Draft version effective to"
                        value={versionDraft.effective_to}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, effective_to: e.target.value } : d))}
                        className="px-2 py-1 rounded bg-void border border-surface-elevated text-slate-100"
                      />
                    </label>
                  </div>
                  <div className="flex flex-wrap gap-3 pt-1 text-[11px] text-slate-300">
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={versionDraft.require_evidence}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, require_evidence: e.target.checked } : d))}
                      />
                      Require evidence
                    </label>
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={versionDraft.allow_withdrawal}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, allow_withdrawal: e.target.checked } : d))}
                      />
                      Allow withdrawal
                    </label>
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={versionDraft.allow_return_for_correction}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, allow_return_for_correction: e.target.checked } : d))}
                      />
                      Allow return
                    </label>
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={versionDraft.allow_cancellation}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, allow_cancellation: e.target.checked } : d))}
                      />
                      Allow cancellation
                    </label>
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={versionDraft.allow_self_approval_sole_prop}
                        onChange={(e) => setVersionDraft((d) => (d ? { ...d, allow_self_approval_sole_prop: e.target.checked } : d))}
                      />
                      Sole-prop self-approval
                    </label>
                  </div>
                  {Object.keys(versionDraft.trigger_conditions_json).length > 0 && (
                    <div className="text-[10px] font-mono text-slate-400">
                      Preserved trigger conditions: {JSON.stringify(versionDraft.trigger_conditions_json)}
                    </div>
                  )}
                </div>

                {versionDraft.stages.map((st, idx) => (
                  <div key={idx} className="p-2.5 rounded border border-surface-elevated bg-surface space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-mono text-slate-200">Stage #{idx + 1}: {st.stage_key} — {st.name}</div>
                      <div className="font-mono text-[10px] text-slate-400">
                        {st.mode} · {st.required_approvals}×
                        {st.due_hours ? ` · SLA ${st.due_hours}h` : ''}
                        {st.escalation_role ? ` · esc:${st.escalation_role}` : ''}
                        {st.escalation_user_id ? ` · escUser:${st.escalation_user_id.slice(0, 8)}` : ''}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {['owner', 'admin', 'checker'].map((role) => (
                        <label key={role} className="inline-flex items-center gap-1 text-[11px] text-slate-300">
                          <input
                            type="checkbox"
                            checked={st.approver_roles.includes(role)}
                            onChange={() =>
                              setVersionDraft((d) =>
                                d
                                  ? {
                                      ...d,
                                      stages: d.stages.map((x, i) =>
                                        i === idx
                                          ? {
                                              ...x,
                                              approver_roles: x.approver_roles.includes(role)
                                                ? x.approver_roles.filter((r) => r !== role)
                                                : [...x.approver_roles, role],
                                            }
                                          : x
                                      ),
                                    }
                                  : d
                              )
                            }
                          />
                          {role}
                        </label>
                      ))}
                    </div>
                    {orgMembers.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-1 border-t border-surface-elevated/60">
                        {orgMembers.map((m) => (
                          <label key={m.user_id} className="inline-flex items-center gap-1 text-[11px] text-cyan-200">
                            <input
                              type="checkbox"
                              checked={st.approver_user_ids.includes(m.user_id)}
                              onChange={() =>
                                setVersionDraft((d) =>
                                  d
                                    ? {
                                        ...d,
                                        stages: d.stages.map((x, i) =>
                                          i === idx
                                            ? {
                                                ...x,
                                                approver_user_ids: x.approver_user_ids.includes(m.user_id)
                                                  ? x.approver_user_ids.filter((u) => u !== m.user_id)
                                                  : [...x.approver_user_ids, m.user_id],
                                              }
                                            : x
                                        ),
                                      }
                                    : d
                                )
                              }
                            />
                            <span className="font-mono">{m.email}</span>
                          </label>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setVersionTargetWf(null);
                      setVersionDraft(null);
                      setVersionSourceNumber(null);
                    }}
                    className="px-3 py-1.5 rounded border border-surface-elevated text-slate-200"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      if (!businessId || !versionTargetWf || !versionDraft) return;
                      if (versionDraft.stages.length === 0) {
                        setError('Define at least one approval stage before saving.');
                        return;
                      }
                      if (
                        versionDraft.min_amount.trim() &&
                        versionDraft.max_amount.trim() &&
                        Number(versionDraft.max_amount) < Number(versionDraft.min_amount)
                      ) {
                        setError('Max amount must be greater than or equal to min amount.');
                        return;
                      }
                      if (
                        versionDraft.effective_from.trim() &&
                        versionDraft.effective_to.trim() &&
                        versionDraft.effective_to < versionDraft.effective_from
                      ) {
                        setError('Effective to date must be on or after effective from date.');
                        return;
                      }
                      if (
                        versionDraft.escalation_hours.trim() &&
                        (!Number.isFinite(Number(versionDraft.escalation_hours)) || Number(versionDraft.escalation_hours) < 1)
                      ) {
                        setError('Escalation hours must be a positive number.');
                        return;
                      }
                      for (let i = 0; i < versionDraft.stages.length; i += 1) {
                        if (!hasStageApprover(versionDraft.stages[i])) {
                          setError(`Stage ${i + 1} requires at least one approver role or member.`);
                          return;
                        }
                      }
                      setBusy(true);
                      setError(null);
                      try {
                        const created = await ApprovalsApi.addWorkflowVersion(
                          businessId,
                          versionTargetWf.id,
                          buildVersionPayload(versionDraft)
                        );
                        setNotice(`Created DRAFT version v${created.version_number} for ${versionTargetWf.code}.`);
                        setVersionTargetWf(null);
                        setVersionDraft(null);
                        setVersionSourceNumber(null);
                        await loadData();
                      } catch (err) {
                        setError(err instanceof Error ? err.message : 'Failed to create workflow version.');
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="px-3 py-1.5 rounded bg-cyan-950 border border-cyan-600/60 text-cyan-200 hover:bg-cyan-900"
                  >
                    Save Draft Version
                  </button>
                </div>
              </div>
            </div>
          )}
          {confirmPublish && (
            <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
              <div className="w-full max-w-md rounded-lg bg-void border border-surface-elevated p-4 space-y-3 text-xs">
                <h3 className="text-sm font-semibold text-slate-100">Confirm Publish v{confirmPublish.ver.version_number}</h3>
                <p className="text-slate-300">
                  Publish <span className="font-mono text-cyan-300">{confirmPublish.wf.code}</span> <strong>v{confirmPublish.ver.version_number}</strong>? The previously active version will be marked <strong>RETIRED</strong>; existing pending approvals remain pinned to their original version.
                </p>
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setConfirmPublish(null)} className="px-3 py-1.5 rounded border border-surface-elevated text-slate-200">Cancel</button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      const target = confirmPublish;
                      setConfirmPublish(null);
                      setBusy(true);
                      setError(null);
                      try {
                        await ApprovalsApi.publishWorkflowVersion(businessId, target.wf.id, target.ver.id);
                        setNotice(`Published ${target.wf.code} v${target.ver.version_number}.`);
                        await loadData();
                      } catch (err) {
                        setError(err instanceof Error ? err.message : 'Publish failed.');
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="px-3 py-1.5 rounded bg-emerald-800 border border-emerald-600/60 text-emerald-100 hover:bg-emerald-700"
                  >
                    Confirm Publish
                  </button>
                </div>
              </div>
            </div>
          )}
          {confirmToggleWf && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
              <div className="w-full max-w-md rounded-lg bg-void border border-surface-elevated p-4 space-y-3 text-xs">
                <h3 className="text-sm font-semibold text-slate-100">
                  Confirm Workflow {confirmToggleWf.status === 'ACTIVE' ? 'Deactivation' : 'Activation'}
                </h3>
                <p className="text-slate-300">
                  Change <span className="font-mono text-cyan-300">{confirmToggleWf.code}</span> ({confirmToggleWf.module}/{confirmToggleWf.entity_type}) to{' '}
                  <strong>{confirmToggleWf.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE'}</strong>? This action is recorded in the immutable audit chain.
                </p>
                <div className="flex justify-end gap-2">
                  <button type="button" onClick={() => setConfirmToggleWf(null)} className="px-3 py-1.5 rounded border border-surface-elevated text-slate-200">
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      const target = confirmToggleWf;
                      setConfirmToggleWf(null);
                      try {
                        await ApprovalsApi.toggleWorkflow(businessId, target.id, target.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE');
                        setNotice(`Workflow ${target.code} set to ${target.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE'}.`);
                        await loadData();
                      } catch (err) {
                        setError(err instanceof Error ? err.message : 'Toggle failed.');
                      }
                    }}
                    className="px-3 py-1.5 rounded bg-cyan-950 border border-cyan-600/60 text-cyan-200 hover:bg-cyan-900"
                  >
                    Confirm
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Delegations Tab */}
      {tab === 'delegations' && (
        <div className="space-y-4">
          {!isReadOnly && (
            <form onSubmit={handleCreateDelegation} className="p-4 rounded-lg bg-surface border border-surface-elevated grid grid-cols-1 md:grid-cols-5 gap-3 text-xs">
              <input required placeholder="Delegate user ID" value={delUser} onChange={(e) => setDelUser(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 font-mono" />
              <select value={delModule} onChange={(e) => setDelModule(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100">
                <option value="">All Modules</option>
                {['FINANCE', 'PROCUREMENT', 'INVENTORY', 'HR', 'PROJECTS', 'CRM'].map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
              <input type="number" min="0" placeholder="Max amt (opt)" value={delMaxAmt} onChange={(e) => setDelMaxAmt(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 tabular-nums" />
              <input type="number" min="1" max="90" placeholder="Days" value={delEndDays} onChange={(e) => setDelEndDays(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 tabular-nums" />
              <button type="submit" disabled={busy} className="px-3 py-1.5 rounded-lg bg-cyan-950 border border-cyan-600/60 text-cyan-200 hover:bg-cyan-900">
                Add Delegation
              </button>
              <input placeholder="Reason / note" value={delReason} onChange={(e) => setDelReason(e.target.value)} className="px-2.5 py-1.5 rounded-lg bg-void border border-surface-elevated text-slate-100 md:col-span-5" />
            </form>
          )}
          <div className="rounded-lg bg-surface border border-surface-elevated divide-y divide-surface-elevated text-xs">
            {delegations.length === 0 ? (
              <div className="p-6 text-center text-slate-400">No delegations recorded.</div>
            ) : (
              delegations.map((d) => (
                <div key={d.id} className="p-3 flex items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-slate-100">{d.delegator_user_id} → {d.delegate_user_id}</span>
                    <span className="ml-2 text-slate-400">{d.module || 'ALL'} · Max {formatApprovalAmount(d.max_amount, d.currency)} · {d.is_active ? 'ACTIVE' : 'REVOKED'}</span>
                  </div>
                  {d.is_active && !isReadOnly && (
                    <button
                      type="button"
                      onClick={async () => {
                        await ApprovalsApi.revokeDelegation(businessId, d.id);
                        await loadData();
                      }}
                      className="text-rose-300 hover:text-rose-200"
                    >
                      Revoke
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Internal Notification Log Tab */}
      {tab === 'notifications' && (
        <div className="rounded-lg bg-surface border border-surface-elevated overflow-x-auto">
          <div className="px-4 py-2 border-b border-surface-elevated text-[11px] text-amber-300">
            Internal event log only (`RECORDED_NOT_DISPATCHED`) — no external email or scheduler is active.
          </div>
          <table className="w-full text-xs text-left">
            <thead className="bg-void text-slate-400 border-b border-surface-elevated">
              <tr>
                <th className="px-3 py-2">Event</th>
                <th className="px-3 py-2">Recipient</th>
                <th className="px-3 py-2">Delivery Status</th>
                <th className="px-3 py-2">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-elevated text-slate-200 font-mono text-[11px]">
              {notifications.length === 0 ? (
                <tr><td colSpan={4} className="px-3 py-6 text-center text-slate-400 font-sans">No internal events recorded.</td></tr>
              ) : (
                notifications.map((n) => (
                  <tr key={n.id}>
                    <td className="px-3 py-2">{n.event_type}</td>
                    <td className="px-3 py-2">{n.recipient_user_id || n.recipient_role || '—'}</td>
                    <td className="px-3 py-2 text-amber-300">{n.delivery_status}</td>
                    <td className="px-3 py-2 text-slate-400">{n.created_at}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Instance Detail Drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60">
          <div className="w-full max-w-2xl h-full bg-void border-l border-surface-elevated flex flex-col">
            <div className="px-4 py-3 border-b border-surface-elevated flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">{selected.instance.title}</h3>
                <p className="text-[11px] font-mono text-slate-400">
                  {selected.instance.entity_ref} · v{selected.instance.transaction_version} · Hash {shortHash(selected.instance.snapshot_hash)}
                </p>
              </div>
              <button type="button" onClick={() => setSelected(null)} className="p-1 text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-auto p-4 space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-3 p-3 rounded-lg bg-surface border border-surface-elevated">
                <div><span className="text-slate-400">Status:</span> <strong className="font-mono text-slate-100">{selected.instance.status}</strong></div>
                <div><span className="text-slate-400">Amount:</span> <strong className="tabular-nums text-slate-100">{formatApprovalAmount(selected.instance.amount, selected.instance.currency)}</strong></div>
                <div><span className="text-slate-400">Submitted by:</span> <span className="font-mono text-slate-200">{selected.instance.submitted_by}</span></div>
                <div><span className="text-slate-400">SoD Policy:</span> <span className="font-mono text-cyan-300">{selected.policy?.sod_policy || '—'}</span></div>
                <div><span className="text-slate-400">GL Posted:</span> <span className="font-mono text-slate-300">{String(selected.instance.gl_posted)}</span></div>
                <div><span className="text-slate-400">Payment Exec:</span> <span className="font-mono text-slate-300">{String(selected.instance.payment_executed)}</span></div>
              </div>

              <div>
                <h4 className="font-semibold text-slate-200 mb-2">Stages</h4>
                <div className="space-y-1.5">
                  {selected.instance.stages.map((st) => (
                    <div key={st.id} className="p-2.5 rounded bg-surface border border-surface-elevated flex justify-between">
                      <span>Stage {st.stage_order}: {st.name} ({st.mode})</span>
                      <span className="font-mono text-slate-300">{st.status} · {st.approved_count}/{st.required_approvals}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h4 className="font-semibold text-slate-200 mb-2">Immutable Decision History ({selected.decisions.length})</h4>
                <div className="divide-y divide-surface-elevated rounded bg-surface border border-surface-elevated">
                  {selected.decisions.map((d) => (
                    <div key={d.id} className="p-2.5 space-y-0.5">
                      <div className="flex justify-between font-mono text-[11px]">
                        <span className="text-cyan-300">{d.action} · {d.new_state}</span>
                        <span className="text-slate-400">v{d.transaction_version}</span>
                      </div>
                      <div className="text-slate-300">
                        Actor: <span className="font-mono">{d.actor_id}</span> ({d.actor_role})
                        {d.delegated_from_user_id ? ` [delegated from ${d.delegated_from_user_id}]` : ''}
                      </div>
                      {d.reason ? <div className="text-slate-400">{d.reason}</div> : null}
                    </div>
                  ))}
                </div>
              </div>

              {selected.evidence.length > 0 && (
                <div>
                  <h4 className="font-semibold text-slate-200 mb-2">Supporting Evidence ({selected.evidence.length})</h4>
                  <ul className="space-y-1 text-slate-300">
                    {selected.evidence.map((ev) => (
                      <li key={ev.id} className="p-2 rounded bg-surface border border-surface-elevated flex justify-between">
                        <span>{ev.title}</span>
                        <span className="font-mono text-[10px] text-slate-400">{ev.ref_type}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {!isReadOnly && (selected.instance.status === 'PENDING' || selected.instance.status === 'RETURNED') && (
                <div className="p-3 rounded-lg bg-surface border border-surface-elevated space-y-2.5">
                  <textarea
                    rows={2}
                    placeholder="Decision rationale / comment (required for reject or return)..."
                    value={actionComment}
                    onChange={(e) => setActionComment(e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded bg-void border border-surface-elevated text-slate-100"
                  />
                  <div className="flex flex-wrap gap-2">
                    {selected.instance.status === 'PENDING' && (
                      <>
                        <button type="button" disabled={busy} onClick={() => runAction('approve')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-emerald-950 border border-emerald-700/60 text-emerald-200 hover:bg-emerald-900">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                        </button>
                        <button type="button" disabled={busy} onClick={() => runAction('return')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-amber-950 border border-amber-700/60 text-amber-200 hover:bg-amber-900">
                          <RotateCcw className="w-3.5 h-3.5" /> Return
                        </button>
                        <button type="button" disabled={busy} onClick={() => runAction('reject')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-rose-950 border border-rose-700/60 text-rose-200 hover:bg-rose-900">
                          <XCircle className="w-3.5 h-3.5" /> Reject
                        </button>
                        <button type="button" disabled={busy} onClick={() => runAction('withdraw')} className="px-3 py-1.5 rounded border border-surface-elevated text-slate-200 hover:bg-surface-elevated">
                          Withdraw
                        </button>
                        <button type="button" disabled={busy} onClick={() => runAction('cancel')} className="px-3 py-1.5 rounded border border-surface-elevated text-slate-400 hover:bg-surface-elevated">
                          Cancel
                        </button>
                      </>
                    )}
                    {selected.instance.status === 'RETURNED' && (
                      <button type="button" disabled={busy} onClick={() => runAction('resubmit')} className="px-3 py-1.5 rounded bg-cyan-950 border border-cyan-600/60 text-cyan-200 hover:bg-cyan-900">
                        Resubmit Corrected Version
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
