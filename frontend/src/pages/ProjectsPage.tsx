import React, { useCallback, useEffect, useState } from 'react';
import { Download, RefreshCw } from 'lucide-react';
import { HrApi, HrEmployee } from '../services/hr';
import {
  PrjAllocation,
  PrjBiSummary,
  PrjCostSummary,
  PrjMilestone,
  PrjSummary,
  PrjTask,
  PrjTimesheet,
  ProjectsApi,
  formatPrjMoney,
} from '../services/projects';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { AuthService } from '../services/auth';
import { useEffectivePermissions } from '../hooks/useEffectivePermissions';

interface Props {
  businessId?: string;
  activeRole?: string | null;
}

type PrjTab = 'portfolio' | 'register' | 'tasks' | 'allocations' | 'timesheets' | 'costs' | 'activity';

/**
 * WP-45 Projects, Tasks, Timesheets & Project Cost Management workspace.
 * Designed per Phase 17 enterprise standard: restrained palette, tabular numerals,
 * no decorative gradients/glows, real backend state, explicit non-GL & governance boundaries.
 */
export const ProjectsPage: React.FC<Props> = ({ businessId: bizProp, activeRole: _activeRole }) => {
  const businessId = getActiveBusinessId(bizProp);
  const { hasAnyPermission } = useEffectivePermissions(AuthService.getActiveOrgId());
  const canOperate = hasAnyPermission('projects.manage', 'projects.timesheets.submit', 'projects.timesheets.approve');

  const [tab, setTab] = useState<PrjTab>('portfolio');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [bi, setBi] = useState<PrjBiSummary | null>(null);
  const [projects, setProjects] = useState<PrjSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [search, setSearch] = useState('');
  const [employees, setEmployees] = useState<HrEmployee[]>([]);

  const [tasks, setTasks] = useState<PrjTask[]>([]);
  const [milestones, setMilestones] = useState<PrjMilestone[]>([]);
  const [allocations, setAllocations] = useState<PrjAllocation[]>([]);
  const [timesheets, setTimesheets] = useState<PrjTimesheet[]>([]);
  const [costSummary, setCostSummary] = useState<PrjCostSummary | null>(null);
  const [activity, setActivity] = useState<Array<{ id: string; event_type: string; summary: string; actor_id: string; created_at: string }>>([]);

  const today = new Date().toISOString().slice(0, 10);
  const [prjForm, setPrjForm] = useState({ code: '', name: '', start: today, end: today, budget: '0', currency: 'AED', cls: 'INTERNAL' });
  const [taskForm, setTaskForm] = useState({ title: '', est: '8', due: today });
  const [msForm, setMsForm] = useState({ title: '', due: today });
  const [allocForm, setAllocForm] = useState({ empId: '', role: 'CONTRIBUTOR', start: today, end: today, hours: '40', pct: '50' });
  const [tsForm, setTsForm] = useState({ empId: '', taskId: '', date: today, hours: '4', desc: '', billable: true });
  const [reasonModal, setReasonModal] = useState<{ label: string; reason: string; onConfirm: (r: string) => Promise<void> } | null>(null);

  const loadPortfolio = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [biRes, prjRes, empRes] = await Promise.all([
        ProjectsApi.getBiSummary(businessId),
        ProjectsApi.listProjects(businessId, search || undefined),
        HrApi.listEmployees(businessId).catch(() => ({ items: [], total: 0 })),
      ]);
      setBi(biRes);
      setProjects(prjRes.items);
      setEmployees(empRes.items);
      if (prjRes.items.length > 0 && !selectedId) {
        setSelectedId(prjRes.items[0].id);
      }
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to load project portfolio.');
    } finally {
      setLoading(false);
    }
  }, [businessId, search, selectedId]);

  const loadSelected = useCallback(async () => {
    if (!businessId || !selectedId) return;
    try {
      const [tRes, mRes, aRes, tsRes, csRes, actRes] = await Promise.all([
        ProjectsApi.listTasks(businessId, selectedId),
        ProjectsApi.listMilestones(businessId, selectedId),
        ProjectsApi.listAllocations(businessId, selectedId),
        ProjectsApi.listTimesheets(businessId, selectedId),
        ProjectsApi.getCostSummary(businessId, selectedId),
        ProjectsApi.listActivity(businessId, selectedId),
      ]);
      setTasks(tRes); setMilestones(mRes); setAllocations(aRes); setTimesheets(tsRes); setCostSummary(csRes); setActivity(actRes);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Unable to load project details.');
    }
  }, [businessId, selectedId]);

  useEffect(() => { loadPortfolio(); }, [loadPortfolio]);
  useEffect(() => { loadSelected(); }, [loadSelected]);

  if (!businessId) {
    return (
      <div className="rounded-lg border border-surface-elevated bg-surface p-6 text-sm text-slate-300">
        Select an active business workspace to manage projects and timesheets.
      </div>
    );
  }

  const selectedProject = projects.find((p) => p.id === selectedId) || null;
  const empName = (id: string) => employees.find((e) => e.id === id)?.employee_number || id.slice(0, 8);

  const tabs: Array<{ id: PrjTab; label: string }> = [
    { id: 'portfolio', label: 'Portfolio' },
    { id: 'register', label: 'Projects' },
    { id: 'tasks', label: 'Tasks & Milestones' },
    { id: 'allocations', label: 'Allocations' },
    { id: 'timesheets', label: 'Timesheets' },
    { id: 'costs', label: 'Costs & Budget' },
    { id: 'activity', label: 'Activity' },
  ];

  const statusTone = (st: string) => {
    if (['APPROVED', 'ACTIVE', 'COMPLETED', 'DONE', 'LOCKED'].includes(st)) return 'border-emerald-700/60 text-emerald-300 bg-emerald-950/30';
    if (['ON_HOLD', 'REJECTED', 'CANCELLED', 'BLOCKED'].includes(st)) return 'border-rose-700/60 text-rose-300 bg-rose-950/30';
    return 'border-slate-600 text-slate-300 bg-slate-900/50';
  };

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-surface-elevated bg-surface px-5 py-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Projects, Timesheets & Cost Control</h1>
          <p className="text-xs text-slate-400">
            Operational project delivery linked to CRM contracts, HR allocations, procurement commitments, and inventory movements.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {projects.length > 0 && (
            <select
              aria-label="Active project"
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              className="rounded border border-surface-elevated bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>{p.project_code} — {p.name}</option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={() => ProjectsApi.exportCsv(businessId)}
            className="inline-flex items-center gap-1.5 rounded border border-surface-elevated px-3 py-1.5 text-xs text-slate-200 hover:bg-surface-elevated"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </button>
          <button
            type="button"
            onClick={() => { loadPortfolio(); loadSelected(); }}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-900 hover:bg-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </header>

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-surface-elevated bg-slate-950/60 px-4 py-2 text-[11px] text-slate-300">
        <span><strong>Governance:</strong> Maker/Checker enforced on approvals &amp; timesheets. Project costs are operational only (<code className="font-mono">gl_posted=false</code>). No automatic revenue recognition.</span>
        <span className="font-mono text-slate-400">AI agents: disabled (human-controlled mode)</span>
      </div>

      {error && <div role="alert" className="rounded-lg border border-rose-700/60 bg-rose-950/30 px-4 py-2 text-xs text-rose-200">{error}</div>}
      {notice && <div role="status" className="rounded-lg border border-emerald-700/60 bg-emerald-950/30 px-4 py-2 text-xs text-emerald-200">{notice}</div>}

      <nav className="flex flex-wrap gap-1 border-b border-surface-elevated" aria-label="Project sections">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-3 py-2 text-xs font-medium border-b-2 transition-colors ${
              tab === t.id ? 'border-cyan-400 text-slate-100' : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {tab === 'portfolio' && bi && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
            {[
              ['Projects', String(bi.project_count)],
              ['Avg Progress', `${bi.avg_progress_pct}%`],
              ['Overdue Tasks', String(bi.overdue_task_count)],
              ['Open Milestones', String(bi.open_milestone_count)],
              ['Approved Hours', `${bi.total_actual_hours}h`],
              ['Billable Hours', `${bi.billable_hours}h`],
            ].map(([label, value]) => (
              <div key={label} className="rounded-lg border border-surface-elevated bg-surface px-4 py-3">
                <div className="text-[11px] text-slate-400">{label}</div>
                <div className="mt-1 text-lg font-semibold tabular-nums text-slate-100">{value}</div>
              </div>
            ))}
          </div>

          <div className="rounded-lg border border-surface-elevated bg-surface overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated bg-slate-900/40 text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Code</th>
                  <th className="px-4 py-2.5">Project</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Progress</th>
                  <th className="px-4 py-2.5 text-right">Budget</th>
                  <th className="px-4 py-2.5 text-right">Committed</th>
                  <th className="px-4 py-2.5 text-right">Actual (Non-GL)</th>
                  <th className="px-4 py-2.5 text-right">Variance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/60 text-slate-200 tabular-nums">
                {bi.projects.length === 0 ? (
                  <tr><td colSpan={8} className="px-4 py-6 text-center text-slate-400">No projects recorded yet. Create a project under the Projects tab.</td></tr>
                ) : (
                  bi.projects.map((p) => (
                    <tr key={p.id} className="hover:bg-slate-900/40">
                      <td className="px-4 py-2 font-mono">{p.project_code}</td>
                      <td className="px-4 py-2">{p.name}</td>
                      <td className="px-4 py-2"><span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${statusTone(p.status)}`}>{p.status}</span></td>
                      <td className="px-4 py-2 text-right">{p.progress_pct}%</td>
                      <td className="px-4 py-2 text-right">{formatPrjMoney(p.budget_amount, p.currency)}</td>
                      <td className="px-4 py-2 text-right">{formatPrjMoney(p.committed_cost, p.currency)}</td>
                      <td className="px-4 py-2 text-right">{formatPrjMoney(p.actual_operational_cost, p.currency)}</td>
                      <td className="px-4 py-2 text-right">{formatPrjMoney(p.budget_variance, p.currency)}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'register' && (
        <div className="space-y-4">
          <input placeholder="Filter by code or name..." value={search} onChange={(e) => setSearch(e.target.value)} className="w-full max-w-xs rounded border border-surface-elevated bg-slate-900 px-3 py-1.5 text-xs text-slate-100" />
          {canOperate && (
            <form
              onSubmit={async (e) => {
                e.preventDefault(); setError(null);
                try {
                  const created = await ProjectsApi.createProject(businessId, {
                    project_code: prjForm.code, name: prjForm.name, planned_start_date: prjForm.start,
                    planned_end_date: prjForm.end, budget_amount: prjForm.budget, currency: prjForm.currency,
                    classification: prjForm.cls,
                  });
                  setNotice(`Created project ${created.project_code}.`);
                  setSelectedId(created.id);
                  setPrjForm({ code: '', name: '', start: today, end: today, budget: '0', currency: 'AED', cls: 'INTERNAL' });
                  await loadPortfolio();
                } catch (err: any) { setError(err?.data?.detail || err?.message); }
              }}
              className="grid grid-cols-2 gap-2 rounded-lg border border-surface-elevated bg-surface p-4 lg:grid-cols-7"
            >
              <input required placeholder="PRJ-001" value={prjForm.code} onChange={(e) => setPrjForm({ ...prjForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Project name" value={prjForm.name} onChange={(e) => setPrjForm({ ...prjForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input type="date" value={prjForm.start} onChange={(e) => setPrjForm({ ...prjForm, start: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input type="date" value={prjForm.end} onChange={(e) => setPrjForm({ ...prjForm, end: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" step="0.01" placeholder="Budget" value={prjForm.budget} onChange={(e) => setPrjForm({ ...prjForm, budget: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="AED" value={prjForm.currency} onChange={(e) => setPrjForm({ ...prjForm, currency: e.target.value.toUpperCase() })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-900 hover:bg-white">Create Project</button>
            </form>
          )}
          <div className="rounded-lg border border-surface-elevated bg-surface overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated bg-slate-900/40 text-slate-400">
                <tr><th className="px-4 py-2.5">Code</th><th className="px-4 py-2.5">Name</th><th className="px-4 py-2.5">Dates</th><th className="px-4 py-2.5">Status</th><th className="px-4 py-2.5 text-right">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-surface-elevated/60 text-slate-200">
                {projects.map((p) => (
                  <tr key={p.id}>
                    <td className="px-4 py-2 font-mono">{p.project_code}</td>
                    <td className="px-4 py-2">{p.name}</td>
                    <td className="px-4 py-2 font-mono text-[11px]">{p.planned_start_date} – {p.planned_end_date}</td>
                    <td className="px-4 py-2"><span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${statusTone(p.status)}`}>{p.status}</span></td>
                    <td className="px-4 py-2 text-right space-x-1">
                      {canOperate && p.status === 'DRAFT' && <button type="button" onClick={async () => { setError(null); try { await ProjectsApi.projectAction(businessId, p.id, 'plan'); await loadPortfolio(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to move project to planning.'); } }} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px]">Plan</button>}
                      {canOperate && ['DRAFT', 'PLANNING'].includes(p.status) && <button type="button" onClick={async () => { setError(null); try { await ProjectsApi.projectAction(businessId, p.id, 'approve', {}); await loadPortfolio(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-700 px-2 py-0.5 text-[11px] text-white">Approve</button>}
                      {canOperate && p.status === 'APPROVED' && <button type="button" onClick={async () => { setError(null); try { await ProjectsApi.projectAction(businessId, p.id, 'activate'); await loadPortfolio(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to activate project.'); } }} className="rounded bg-cyan-700 px-2 py-0.5 text-[11px] text-white">Activate</button>}
                      {canOperate && p.status === 'ACTIVE' && (
                        <>
                          <button type="button" onClick={() => setReasonModal({ label: `Hold ${p.project_code}`, reason: '', onConfirm: async (r) => { await ProjectsApi.projectAction(businessId, p.id, 'hold', { reason: r }); } })} className="rounded border border-amber-700/60 px-2 py-0.5 text-[11px] text-amber-300">Hold</button>
                          <button type="button" onClick={async () => { setError(null); try { await ProjectsApi.projectAction(businessId, p.id, 'complete'); await loadPortfolio(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to complete project.'); } }} className="rounded bg-emerald-700 px-2 py-0.5 text-[11px] text-white">Complete</button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'tasks' && selectedProject && (
        <div className="space-y-4">
          {canOperate && (
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <form onSubmit={async (e) => { e.preventDefault(); await ProjectsApi.createTask(businessId, selectedProject.id, { title: taskForm.title, estimated_hours: taskForm.est, due_date: taskForm.due }); setTaskForm({ title: '', est: '8', due: today }); await loadSelected(); await loadPortfolio(); }} className="flex flex-wrap gap-2 rounded-lg border border-surface-elevated bg-surface p-3">
                <input required placeholder="Task title" value={taskForm.title} onChange={(e) => setTaskForm({ ...taskForm, title: e.target.value })} className="flex-1 rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
                <input type="number" step="0.5" placeholder="Est hrs" value={taskForm.est} onChange={(e) => setTaskForm({ ...taskForm, est: e.target.value })} className="w-20 rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
                <button type="submit" className="rounded bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-900">Add Task</button>
              </form>
              <form onSubmit={async (e) => { e.preventDefault(); await ProjectsApi.createMilestone(businessId, selectedProject.id, { title: msForm.title, due_date: msForm.due }); setMsForm({ title: '', due: today }); await loadSelected(); }} className="flex flex-wrap gap-2 rounded-lg border border-surface-elevated bg-surface p-3">
                <input required placeholder="Milestone title" value={msForm.title} onChange={(e) => setMsForm({ ...msForm, title: e.target.value })} className="flex-1 rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
                <input type="date" value={msForm.due} onChange={(e) => setMsForm({ ...msForm, due: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
                <button type="submit" className="rounded bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-900">Add Milestone</button>
              </form>
            </div>
          )}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2 rounded-lg border border-surface-elevated bg-surface overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-surface-elevated bg-slate-900/40 text-slate-400"><tr><th className="px-4 py-2">Task</th><th className="px-4 py-2">Status</th><th className="px-4 py-2 text-right">Est / Act</th><th className="px-4 py-2 text-right">Progress</th><th className="px-4 py-2 text-right">Action</th></tr></thead>
                <tbody className="divide-y divide-surface-elevated/60 text-slate-200 tabular-nums">{tasks.map((t) => (<tr key={t.id}><td className="px-4 py-2">{t.title}</td><td className="px-4 py-2"><span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${statusTone(t.status)}`}>{t.status}</span></td><td className="px-4 py-2 text-right">{t.estimated_hours}h / {t.actual_hours}h</td><td className="px-4 py-2 text-right">{t.progress_pct}%</td><td className="px-4 py-2 text-right">{canOperate && t.status !== 'DONE' && <button type="button" onClick={async () => { setError(null); try { await ProjectsApi.updateTask(businessId, t.id, { status: 'DONE', progress_pct: '100' }); await loadSelected(); await loadPortfolio(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to update task.'); } }} className="rounded bg-emerald-700 px-2 py-0.5 text-[11px] text-white">Mark Done</button>}</td></tr>))}</tbody>
              </table>
            </div>
            <div className="rounded-lg border border-surface-elevated bg-surface p-4"><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Milestones</h3>{milestones.map((m) => <div key={m.id} className="flex justify-between py-1.5 text-xs text-slate-200 border-b border-surface-elevated/40 last:border-0"><span>{m.title}</span><span className="font-mono text-[11px] text-slate-400">{m.due_date} · {m.status}</span></div>)}</div>
          </div>
        </div>
      )}

      {tab === 'allocations' && selectedProject && (
        <div className="space-y-4">
          {canOperate && (
            <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { const res = await ProjectsApi.createAllocation(businessId, selectedProject.id, { employee_id: allocForm.empId, project_role: allocForm.role, start_date: allocForm.start, end_date: allocForm.end, planned_hours: allocForm.hours, allocation_pct: allocForm.pct }); setNotice(res.conflict_warning ? `Allocated with conflict warning: ${res.total_overlapping_pct}% overlapping allocation.` : 'Employee allocated.'); await loadSelected(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-lg border border-surface-elevated bg-surface p-4 lg:grid-cols-6">
              <select required value={allocForm.empId} onChange={(e) => setAllocForm({ ...allocForm, empId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100"><option value="">Employee...</option>{employees.map((e) => <option key={e.id} value={e.id}>{e.employee_number} — {e.legal_name}</option>)}</select>
              <input placeholder="Role" value={allocForm.role} onChange={(e) => setAllocForm({ ...allocForm, role: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" step="1" placeholder="Hours" value={allocForm.hours} onChange={(e) => setAllocForm({ ...allocForm, hours: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" step="5" min={1} max={100} placeholder="%" value={allocForm.pct} onChange={(e) => setAllocForm({ ...allocForm, pct: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <input type="date" value={allocForm.end} onChange={(e) => setAllocForm({ ...allocForm, end: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-900">Allocate</button>
            </form>
          )}
          <div className="rounded-lg border border-surface-elevated bg-surface overflow-x-auto"><table className="w-full text-left text-xs"><thead className="border-b border-surface-elevated bg-slate-900/40 text-slate-400"><tr><th className="px-4 py-2">Employee</th><th className="px-4 py-2">Role</th><th className="px-4 py-2">Dates</th><th className="px-4 py-2 text-right">Planned Hrs</th><th className="px-4 py-2 text-right">Alloc %</th></tr></thead><tbody className="divide-y divide-surface-elevated/60 text-slate-200 tabular-nums">{allocations.map((a) => (<tr key={a.id}><td className="px-4 py-2 font-mono">{empName(a.employee_id)}</td><td className="px-4 py-2">{a.project_role}</td><td className="px-4 py-2 font-mono text-[11px]">{a.start_date} – {a.end_date}</td><td className="px-4 py-2 text-right">{a.planned_hours}h</td><td className="px-4 py-2 text-right">{a.allocation_pct}%</td></tr>))}</tbody></table></div>
        </div>
      )}

      {tab === 'timesheets' && selectedProject && (
        <div className="space-y-4">
          <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await ProjectsApi.createTimesheet(businessId, { project_id: selectedProject.id, task_id: tsForm.taskId || null, employee_id: tsForm.empId || null, work_date: tsForm.date, hours: tsForm.hours, description: tsForm.desc, is_billable: tsForm.billable }); setTsForm({ ...tsForm, desc: '' }); await loadSelected(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-lg border border-surface-elevated bg-surface p-4 lg:grid-cols-6">
            {canOperate && <select value={tsForm.empId} onChange={(e) => setTsForm({ ...tsForm, empId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100"><option value="">My Employee</option>{employees.map((e) => <option key={e.id} value={e.id}>{e.employee_number}</option>)}</select>}
            <select value={tsForm.taskId} onChange={(e) => setTsForm({ ...tsForm, taskId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100"><option value="">Task (opt)</option>{tasks.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select>
            <input type="date" value={tsForm.date} onChange={(e) => setTsForm({ ...tsForm, date: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
            <input required type="number" step="0.25" min={0.25} max={24} value={tsForm.hours} onChange={(e) => setTsForm({ ...tsForm, hours: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
            <input required placeholder="Work description" value={tsForm.desc} onChange={(e) => setTsForm({ ...tsForm, desc: e.target.value })} className="rounded border border-surface-elevated bg-slate-900 px-2 py-1.5 text-xs text-slate-100" />
            <button type="submit" className="rounded bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-900">Log Time</button>
          </form>
          <div className="rounded-lg border border-surface-elevated bg-surface overflow-x-auto"><table className="w-full text-left text-xs"><thead className="border-b border-surface-elevated bg-slate-900/40 text-slate-400"><tr><th className="px-4 py-2">Date</th><th className="px-4 py-2">Employee</th><th className="px-4 py-2">Description</th><th className="px-4 py-2 text-right">Hours</th><th className="px-4 py-2">Status</th><th className="px-4 py-2 text-right">Actions</th></tr></thead><tbody className="divide-y divide-surface-elevated/60 text-slate-200 tabular-nums">{timesheets.map((ts) => (<tr key={ts.id}><td className="px-4 py-2 font-mono">{ts.work_date}</td><td className="px-4 py-2 font-mono">{empName(ts.employee_id)}</td><td className="px-4 py-2">{ts.description}</td><td className="px-4 py-2 text-right">{ts.hours}h</td><td className="px-4 py-2"><span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${statusTone(ts.status)}`}>{ts.status}</span></td><td className="px-4 py-2 text-right space-x-1">{ts.status === 'DRAFT' && <button type="button" onClick={async () => { setError(null); try { await ProjectsApi.timesheetAction(businessId, ts.id, 'submit'); await loadSelected(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit timesheet.'); } }} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px]">Submit</button>}{canOperate && ts.status === 'SUBMITTED' && (<><button type="button" onClick={async () => { setError(null); try { await ProjectsApi.timesheetAction(businessId, ts.id, 'approve', {}); await loadSelected(); await loadPortfolio(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-700 px-2 py-0.5 text-[11px] text-white">Approve</button><button type="button" onClick={() => setReasonModal({ label: 'Reject timesheet', reason: '', onConfirm: async (r) => { await ProjectsApi.timesheetAction(businessId, ts.id, 'reject', { reason: r }); } })} className="rounded bg-rose-800 px-2 py-0.5 text-[11px] text-white">Reject</button></>)}</td></tr>))}</tbody></table></div>
        </div>
      )}

      {tab === 'costs' && selectedProject && costSummary && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-100">{selectedProject.project_code} — Cost Breakdown ({costSummary.currency})</h3>
            {canOperate && (
              <button type="button" onClick={async () => { const res = await ProjectsApi.syncProcurement(businessId, selectedProject.id); setNotice(`Synced +${res.po_commitments_added} PO commitments, +${res.grn_actuals_added} GRN actuals.`); await loadSelected(); await loadPortfolio(); }} className="rounded border border-surface-elevated bg-surface px-3 py-1.5 text-xs text-slate-100 hover:bg-surface-elevated">Sync Procurement Costs</button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-6 tabular-nums">
            {[
              ['Budget', formatPrjMoney(costSummary.budget_amount, costSummary.currency)],
              ['Committed (PO)', formatPrjMoney(costSummary.committed_cost, costSummary.currency)],
              ['Actual (Non-GL)', formatPrjMoney(costSummary.actual_operational_cost, costSummary.currency)],
              ['Invoiced (Sep.)', formatPrjMoney(costSummary.invoiced_amount_separate, costSummary.currency)],
              ['Variance', formatPrjMoney(costSummary.budget_variance, costSummary.currency)],
              ['GL Posted', formatPrjMoney(costSummary.accounting_posted_cost, costSummary.currency)],
            ].map(([k, v]) => (
              <div key={k} className="rounded-lg border border-surface-elevated bg-surface px-4 py-3"><div className="text-[11px] text-slate-400">{k}</div><div className="mt-1 text-sm font-semibold text-slate-100">{v}</div></div>
            ))}
          </div>
        </div>
      )}

      {tab === 'activity' && selectedProject && (
        <div className="rounded-lg border border-surface-elevated bg-surface divide-y divide-surface-elevated/60">
          {activity.length === 0 ? <div className="p-4 text-xs text-slate-400">No activity recorded yet.</div> : activity.map((ev) => (
            <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs">
              <span><span className="font-mono text-[11px] text-slate-400">{ev.event_type}</span> — <span className="text-slate-200">{ev.summary}</span></span>
              <span className="font-mono text-[11px] text-slate-500">{ev.created_at.slice(0, 19).replace('T', ' ')}</span>
            </div>
          ))}
        </div>
      )}

      {reasonModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await reasonModal.onConfirm(reasonModal.reason); setReasonModal(null); await loadPortfolio(); await loadSelected(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="w-full max-w-md space-y-3 rounded-lg border border-surface-elevated bg-surface p-5 text-xs">
            <h4 className="text-sm font-semibold text-slate-100">Reason — {reasonModal.label}</h4>
            <textarea required minLength={3} rows={3} value={reasonModal.reason} onChange={(e) => setReasonModal({ ...reasonModal, reason: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900 px-3 py-2 text-slate-100" />
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setReasonModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-slate-300">Cancel</button><button type="submit" className="rounded bg-slate-100 px-3 py-1 font-medium text-slate-900">Confirm</button></div>
          </form>
        </div>
      )}
    </div>
  );
};
