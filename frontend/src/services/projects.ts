import { apiRequest } from './api';
import { downloadProtectedFile } from './crm';

export interface PrjSummary {
  id: string;
  project_code: string;
  name: string;
  description: string | null;
  customer_id: string | null;
  contract_id: string | null;
  department_id: string | null;
  cost_center: string | null;
  classification: string;
  priority: string;
  status: string;
  planned_start_date: string;
  planned_end_date: string;
  budget_amount: string;
  budget_warning_pct: string;
  currency: string;
  progress_pct: string;
  is_restricted: boolean;
  is_archived: boolean;
  hold_reason: string | null;
}

export interface PrjTask {
  id: string;
  project_id: string;
  milestone_id: string | null;
  title: string;
  priority: string;
  status: string;
  due_date: string | null;
  estimated_hours: string;
  actual_hours: string;
  progress_pct: string;
}

export interface PrjMilestone {
  id: string;
  title: string;
  due_date: string;
  status: string;
  contract_milestone_ref: string | null;
}

export interface PrjAllocation {
  id: string;
  employee_id: string;
  project_role: string;
  start_date: string;
  end_date: string;
  planned_hours: string;
  allocation_pct: string;
  total_overlapping_pct?: string;
  conflict_warning?: boolean;
}

export interface PrjTimesheet {
  id: string;
  project_id: string;
  task_id: string | null;
  employee_id: string;
  work_date: string;
  hours: string;
  description: string;
  is_billable: boolean;
  status: string;
  rejection_reason: string | null;
}

export interface PrjCostSummary {
  project_id: string;
  project_code: string;
  currency: string;
  budget_amount: string;
  committed_cost: string;
  actual_operational_cost: string;
  invoiced_amount_separate: string;
  paid_amount_separate: string;
  accounting_posted_cost: string;
  forecast_remaining_cost: string;
  estimated_at_completion: string;
  budget_variance: string;
  budget_utilization_pct: string;
  threshold_warning: boolean;
  by_category: Array<{ category: string; amount: string }>;
  gl_posted: boolean;
}

export interface PrjBiSummary {
  business_id: string;
  as_of_date: string;
  project_count: number;
  projects_by_status: Record<string, number>;
  avg_progress_pct: string;
  overdue_task_count: number;
  open_milestone_count: number;
  total_planned_hours: string;
  total_actual_hours: string;
  billable_hours: string;
  non_billable_hours: string;
  budget_by_currency: Array<{ currency: string; budget: string; committed: string; actual: string }>;
  cost_by_category: Array<{ category: string; currency: string; amount: string }>;
  projects: Array<{ id: string; project_code: string; name: string; status: string; currency: string; progress_pct: string; budget_amount: string; committed_cost: string; actual_operational_cost: string; budget_variance: string }>;
  note: string;
}

export const ProjectsApi = {
  getBiSummary: (bizId: string): Promise<PrjBiSummary> => apiRequest(`/api/v1/projects/${bizId}/bi/summary`),
  listProjects: (bizId: string, search?: string): Promise<{ items: PrjSummary[]; total: number }> =>
    apiRequest(`/api/v1/projects/${bizId}${search ? `?search=${encodeURIComponent(search)}` : ''}`),
  createProject: (bizId: string, p: Record<string, unknown>): Promise<PrjSummary> =>
    apiRequest(`/api/v1/projects/${bizId}`, { method: 'POST', body: JSON.stringify(p) }),
  projectAction: (bizId: string, id: string, action: 'plan' | 'approve' | 'activate' | 'hold' | 'complete' | 'cancel' | 'archive', body?: Record<string, unknown>): Promise<PrjSummary> =>
    apiRequest(`/api/v1/projects/${bizId}/${id}/${action}`, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  listTasks: (bizId: string, prjId: string): Promise<PrjTask[]> => apiRequest(`/api/v1/projects/${bizId}/${prjId}/tasks`),
  createTask: (bizId: string, prjId: string, p: Record<string, unknown>): Promise<PrjTask> =>
    apiRequest(`/api/v1/projects/${bizId}/${prjId}/tasks`, { method: 'POST', body: JSON.stringify(p) }),
  updateTask: (bizId: string, taskId: string, p: Record<string, unknown>): Promise<PrjTask> =>
    apiRequest(`/api/v1/projects/${bizId}/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(p) }),
  listMilestones: (bizId: string, prjId: string): Promise<PrjMilestone[]> => apiRequest(`/api/v1/projects/${bizId}/${prjId}/milestones`),
  createMilestone: (bizId: string, prjId: string, p: Record<string, unknown>): Promise<PrjMilestone> =>
    apiRequest(`/api/v1/projects/${bizId}/${prjId}/milestones`, { method: 'POST', body: JSON.stringify(p) }),
  listAllocations: (bizId: string, prjId: string): Promise<PrjAllocation[]> => apiRequest(`/api/v1/projects/${bizId}/${prjId}/allocations`),
  createAllocation: (bizId: string, prjId: string, p: Record<string, unknown>): Promise<PrjAllocation> =>
    apiRequest(`/api/v1/projects/${bizId}/${prjId}/allocations`, { method: 'POST', body: JSON.stringify(p) }),
  listTimesheets: (bizId: string, prjId?: string): Promise<PrjTimesheet[]> =>
    apiRequest(`/api/v1/projects/${bizId}/timesheets${prjId ? `?project_id=${encodeURIComponent(prjId)}` : ''}`),
  createTimesheet: (bizId: string, p: Record<string, unknown>): Promise<PrjTimesheet> =>
    apiRequest(`/api/v1/projects/${bizId}/timesheets`, { method: 'POST', body: JSON.stringify(p) }),
  timesheetAction: (bizId: string, id: string, action: 'submit' | 'approve' | 'reject' | 'lock', body?: Record<string, unknown>): Promise<PrjTimesheet> =>
    apiRequest(`/api/v1/projects/${bizId}/timesheets/${id}/${action}`, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  getCostSummary: (bizId: string, prjId: string): Promise<PrjCostSummary> => apiRequest(`/api/v1/projects/${bizId}/${prjId}/costs/summary`),
  syncProcurement: (bizId: string, prjId: string): Promise<{ po_commitments_added: number; grn_actuals_added: number }> =>
    apiRequest(`/api/v1/projects/${bizId}/${prjId}/costs/sync-procurement`, { method: 'POST' }),
  listActivity: (bizId: string, prjId: string): Promise<Array<{ id: string; event_type: string; summary: string; actor_id: string; created_at: string }>> =>
    apiRequest(`/api/v1/projects/${bizId}/${prjId}/activity`),
  exportCsv: (bizId: string): Promise<void> => downloadProtectedFile(`/api/v1/projects/${bizId}/export`, 'nexus_projects.csv'),
};

/** Honest progress helper matching backend weighted/mean task calculation. */
export function computeWeightedProgress(tasks: Array<{ estimated_hours: number; progress_pct: number; status?: string }>): number {
  const active = tasks.filter((t) => t.status !== 'CANCELLED');
  if (active.length === 0) return 0;
  const totalEst = active.reduce((s, t) => s + Math.max(0, t.estimated_hours), 0);
  if (totalEst > 0) {
    const weighted = active.reduce((s, t) => s + Math.max(0, t.estimated_hours) * t.progress_pct, 0);
    return Math.round((weighted / totalEst) * 100) / 100;
  }
  return Math.round((active.reduce((s, t) => s + t.progress_pct, 0) / active.length) * 100) / 100;
}

export function computeBudgetVariance(budget: number, actual: number): { variance: number; utilizationPct: number } {
  const variance = Math.round((budget - actual) * 10000) / 10000;
  const utilizationPct = budget > 0 ? Math.round(((actual * 100) / budget) * 100) / 100 : 0;
  return { variance, utilizationPct };
}

export function formatPrjMoney(val: string | number, currency: string): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return `0.00 ${currency}`;
  return `${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}
