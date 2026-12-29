import React, { useCallback, useEffect, useState } from 'react';
import {
  Building2,
  CalendarDays,
  Clock,
  Download,
  FileText,
  RefreshCw,
  UserCheck,
  Users,
  Wallet,
} from 'lucide-react';
import {
  HrApi,
  HrAttendance,
  HrBiSummary,
  HrContract,
  HrDepartment,
  HrEmployee,
  HrLeaveBalance,
  HrLeaveRequest,
  HrLeaveType,
  HrPayrollPeriod,
  HrPayrollRun,
  HrPayslip,
  HrWorkLocation,
  formatHrMoney,
} from '../services/hr';
import { getActiveBusinessId } from '../utils/activeBusiness';
import { AuthService } from '../services/auth';
import { useEffectivePermissions } from '../hooks/useEffectivePermissions';

interface Props {
  businessId?: string;
  activeRole?: string | null;
}

type HrTab = 'dashboard' | 'employees' | 'org' | 'contracts' | 'leave' | 'attendance' | 'payroll' | 'self';

export const HrPayrollPage: React.FC<Props> = ({ businessId: bizProp, activeRole: _activeRole }) => {
  const businessId = getActiveBusinessId(bizProp);
  const { hasPermission, hasAnyPermission } = useEffectivePermissions(AuthService.getActiveOrgId());
  const canOperate = hasAnyPermission('hr.employees.manage', 'hr.payroll.calculate');
  const isOwner = hasPermission('hr.payroll.approve');

  const [tab, setTab] = useState<HrTab>('dashboard');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [bi, setBi] = useState<HrBiSummary | null>(null);
  const [employees, setEmployees] = useState<HrEmployee[]>([]);
  const [search, setSearch] = useState('');
  const [departments, setDepartments] = useState<HrDepartment[]>([]);
  const [locations, setLocations] = useState<HrWorkLocation[]>([]);
  const [contracts, setContracts] = useState<HrContract[]>([]);
  const [leaveTypes, setLeaveTypes] = useState<HrLeaveType[]>([]);
  const [leaveReqs, setLeaveReqs] = useState<HrLeaveRequest[]>([]);
  const [attendance, setAttendance] = useState<HrAttendance[]>([]);
  const [periods, setPeriods] = useState<HrPayrollPeriod[]>([]);
  const [runs, setRuns] = useState<HrPayrollRun[]>([]);
  const [selectedPayslips, setSelectedPayslips] = useState<HrPayslip[]>([]);

  const [myProfile, setMyProfile] = useState<(HrEmployee & { sensitive: Record<string, string | null> }) | null>(null);
  const [myBalances, setMyBalances] = useState<HrLeaveBalance[]>([]);
  const [myLeaves, setMyLeaves] = useState<HrLeaveRequest[]>([]);
  const [myPayslips, setMyPayslips] = useState<HrPayslip[]>([]);

  const today = new Date().toISOString().slice(0, 10);
  const [empForm, setEmpForm] = useState({ num: '', name: '', email: '', deptId: '', title: '', hireDate: today });
  const [deptForm, setDeptForm] = useState({ code: '', name: '', cc: '' });
  const [conForm, setConForm] = useState({ num: '', empId: '', salary: '', currency: 'AED', start: today });
  const [ltForm, setLtForm] = useState({ code: '', name: '', days: '20', isPaid: true });
  const [lrForm, setLrForm] = useState({ num: '', empId: '', typeId: '', start: today, end: today, days: '1' });
  const [attForm, setAttForm] = useState({ empId: '', workDate: today, hours: '8', ot: '0', status: 'PRESENT' });
  const [ppForm, setPpForm] = useState({ code: '2026-12', name: 'Dec 2026', start: '2026-12-01', end: '2026-12-31', pay: '2026-12-28', currency: 'AED' });
  const [runNum, setRunNum] = useState('PRUN-2026-12');
  const [runPeriodId, setRunPeriodId] = useState('');
  const [paidModal, setPaidModal] = useState<{ runId: string; ref: string } | null>(null);
  const [reasonModal, setReasonModal] = useState<{ label: string; reason: string; onConfirm: (r: string) => Promise<void> } | null>(null);

  const loadAll = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const [biRes, empRes, dRes, lRes, ltRes] = await Promise.all([
        HrApi.getBiSummary(businessId),
        HrApi.listEmployees(businessId, search || undefined),
        HrApi.listDepartments(businessId),
        HrApi.listLocations(businessId),
        HrApi.listLeaveTypes(businessId),
      ]);
      setBi(biRes); setEmployees(empRes.items); setDepartments(dRes); setLocations(lRes); setLeaveTypes(ltRes);
      if (canOperate) {
        const [cRes, lrRes, aRes, pRes, rRes] = await Promise.all([
          HrApi.listContracts(businessId),
          HrApi.listLeaveRequests(businessId),
          HrApi.listAttendance(businessId),
          HrApi.listPayrollPeriods(businessId),
          HrApi.listPayrollRuns(businessId),
        ]);
        setContracts(cRes); setLeaveReqs(lrRes); setAttendance(aRes); setPeriods(pRes); setRuns(rRes);
        if (pRes[0] && !runPeriodId) setRunPeriodId(pRes[0].id);
      }
      if (tab === 'self') {
        // Best-effort self-service load (404 when user has no linked Employee row)
        const meP = await HrApi.getMyProfile(businessId).catch(() => null);
        setMyProfile(meP);
        if (meP) {
          const [mb, ml, mps] = await Promise.all([
            HrApi.getMyLeaveBalances(businessId).catch(() => []),
            HrApi.getMyLeaveRequests(businessId).catch(() => []),
            HrApi.getMyPayslips(businessId).catch(() => []),
          ]);
          setMyBalances(mb); setMyLeaves(ml); setMyPayslips(mps);
        }
      }
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to load HR workspace.');
    } finally {
      setLoading(false);
    }
  }, [businessId, canOperate, search, runPeriodId, tab]);

  useEffect(() => { loadAll(); }, [loadAll]);

  if (!businessId) {
    return <div className="rounded-xl border border-surface-elevated bg-surface p-6 text-sm text-slate-300">Select an active business to access HR & Payroll.</div>;
  }

  const empName = (id: string) => employees.find((e) => e.id === id)?.legal_name || id.slice(0, 8);
  const deptName = (id: string | null) => departments.find((d) => d.id === id)?.name || '—';

  const tabs: Array<{ id: HrTab; label: string; icon: React.ElementType; hrOnly?: boolean }> = [
    { id: 'dashboard', label: 'HR & BI', icon: Users },
    { id: 'employees', label: 'Directory', icon: Users },
    { id: 'org', label: 'Org Structure', icon: Building2 },
    { id: 'contracts', label: 'Contracts & Comp', icon: FileText, hrOnly: true },
    { id: 'leave', label: 'Leave', icon: CalendarDays, hrOnly: true },
    { id: 'attendance', label: 'Attendance', icon: Clock, hrOnly: true },
    { id: 'payroll', label: 'Payroll', icon: Wallet, hrOnly: true },
    { id: 'self', label: 'Self-Service', icon: UserCheck },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-surface-elevated bg-surface p-5">
        <div>
          <h1 className="text-xl font-bold text-slate-100">HR, Leave, Attendance & Payroll</h1>
          <p className="text-xs text-slate-400">Universal workforce management with privacy-separated directory, Maker/Checker approvals & auditable non-GL payroll.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => HrApi.exportDirectory(businessId)} className="inline-flex items-center gap-1.5 rounded-lg border border-surface-elevated px-3 py-1.5 text-xs text-slate-200"><Download className="h-3.5 w-3.5" /> Export Directory</button>
          <button type="button" onClick={loadAll} disabled={loading} className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white"><RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh</button>
        </div>
      </div>

      <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 px-4 py-2 text-xs text-amber-200">
        Payroll strictly enforces <code className="font-mono">gl_posted=false</code> and <code className="font-mono">payment_executed=false</code>. Calculated/Approved runs are never treated as paid without owner-verified external payment evidence.
      </div>

      {error && <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-2 text-xs text-rose-200">{error}</div>}
      {notice && <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/30 px-4 py-2 text-xs text-emerald-200">{notice}</div>}

      <div className="flex flex-wrap gap-1.5 rounded-xl border border-surface-elevated bg-surface p-1.5">
        {tabs.filter((t) => !t.hrOnly || canOperate).map((t) => {
          const Icon = t.icon;
          return (
            <button key={t.id} type="button" onClick={() => setTab(t.id)} className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${tab === t.id ? 'bg-cyan-950/60 text-cyan-300 border border-cyan-500/30' : 'text-slate-400 hover:text-white'}`}>
              <Icon className="h-3.5 w-3.5" /> {t.label}
            </button>
          );
        })}
      </div>

      {tab === 'dashboard' && bi && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
            {[['Headcount', String(bi.headcount_total)], ['Hires YTD', String(bi.new_hires_ytd)], ['Exits YTD', String(bi.terminations_ytd)], ['Leave Used (d)', bi.leave_days_used], ['Absence (d)', String(bi.absence_days_total)], ['Overtime (h)', bi.overtime_hours_total]].map(([k, v]) => (
              <div key={k} className="rounded-xl border border-surface-elevated bg-surface p-3"><div className="text-[11px] text-slate-400">{k}</div><div className="mt-1 text-lg font-bold text-slate-100">{v}</div></div>
            ))}
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><h3 className="mb-2 text-sm font-semibold text-slate-100">Active Headcount by Department</h3><div className="space-y-1 text-xs text-slate-300">{bi.headcount_by_department.map((d) => <div key={d.department} className="flex justify-between"><span>{d.department}</span><span className="font-mono font-semibold">{d.active_headcount}</span></div>)}</div></div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><h3 className="mb-2 text-sm font-semibold text-slate-100">Aggregated Payroll by Period (Non-GL)</h3><div className="space-y-1 text-xs text-slate-300">{bi.payroll_restricted ? <p className="text-slate-400">Restricted: aggregated payroll figures require Owner or Admin role.</p> : bi.payroll_by_period.map((p) => <div key={p.run_number} className="flex justify-between"><span className="font-mono">{p.period_code} ({p.status})</span><span>{formatHrMoney(p.total_gross, p.currency)} gross</span></div>)}</div></div>
          </div>
        </div>
      )}

      {tab === 'employees' && (
        <div className="space-y-4">
          <div className="flex gap-2"><input placeholder="Search employee directory..." value={search} onChange={(e) => setSearch(e.target.value)} className="w-full max-w-sm rounded border border-surface-elevated bg-slate-900/60 px-3 py-1.5 text-xs text-slate-100" /></div>
          {canOperate && (
            <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.createEmployee(businessId, { employee_number: empForm.num, legal_name: empForm.name, work_email: empForm.email || null, department_id: empForm.deptId || null, job_title: empForm.title || null, hire_date: empForm.hireDate }); setNotice(`Added ${empForm.name}.`); setEmpForm({ num: '', name: '', email: '', deptId: '', title: '', hireDate: today }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-6">
              <input required placeholder="EMP-001" value={empForm.num} onChange={(e) => setEmpForm({ ...empForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Legal Name" value={empForm.name} onChange={(e) => setEmpForm({ ...empForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Work Email" value={empForm.email} onChange={(e) => setEmpForm({ ...empForm, email: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select value={empForm.deptId} onChange={(e) => setEmpForm({ ...empForm, deptId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Dept...</option>{departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
              <input placeholder="Job Title" value={empForm.title} onChange={(e) => setEmpForm({ ...empForm, title: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Employee</button>
            </form>
          )}
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">#</th><th className="py-2">Name</th><th className="py-2">Department</th><th className="py-2">Title</th><th className="py-2">Status</th><th className="py-2">Hire Date</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">{employees.map((e) => (<tr key={e.id}><td className="py-2 font-mono">{e.employee_number}</td><td className="py-2">{e.legal_name}</td><td className="py-2">{deptName(e.department_id)}</td><td className="py-2">{e.job_title || '—'}</td><td className="py-2 font-mono text-[11px]">{e.status}</td><td className="py-2 font-mono">{e.hire_date}</td></tr>))}</tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'org' && (
        <div className="space-y-4">
          {canOperate && (
            <form onSubmit={async (e) => { e.preventDefault(); await HrApi.createDepartment(businessId, { code: deptForm.code, name: deptForm.name, cost_center: deptForm.cc || null }); setDeptForm({ code: '', name: '', cc: '' }); await loadAll(); }} className="grid grid-cols-1 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-4">
              <input required placeholder="DEPT-ENG" value={deptForm.code} onChange={(e) => setDeptForm({ ...deptForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Department Name" value={deptForm.name} onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input placeholder="Cost Center" value={deptForm.cc} onChange={(e) => setDeptForm({ ...deptForm, cc: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Department</button>
            </form>
          )}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><h3 className="mb-2 text-sm font-semibold text-slate-100">Departments</h3>{departments.map((d) => <div key={d.id} className="flex justify-between py-1 text-xs text-slate-300"><span className="font-mono">{d.code} — {d.name}</span><span className="text-slate-400">{d.cost_center || '—'}</span></div>)}</div>
            <div className="rounded-xl border border-surface-elevated bg-surface p-4"><h3 className="mb-2 text-sm font-semibold text-slate-100">Work Locations</h3>{locations.map((l) => <div key={l.id} className="flex justify-between py-1 text-xs text-slate-300"><span className="font-mono">{l.code} — {l.name}</span><span className="text-slate-400">{l.timezone}</span></div>)}</div>
          </div>
        </div>
      )}

      {tab === 'contracts' && canOperate && (
        <div className="space-y-4">
          <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.createContract(businessId, { contract_number: conForm.num, employee_id: conForm.empId, start_date: conForm.start, base_salary: conForm.salary, currency: conForm.currency }); setNotice(`Created contract ${conForm.num}.`); setConForm({ num: '', empId: '', salary: '', currency: 'AED', start: today }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-5">
            <input required placeholder="CON-001" value={conForm.num} onChange={(e) => setConForm({ ...conForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
            <select required value={conForm.empId} onChange={(e) => setConForm({ ...conForm, empId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Employee...</option>{employees.map((e) => <option key={e.id} value={e.id}>{e.employee_number}</option>)}</select>
            <input required type="number" step="0.01" placeholder="Base Salary" value={conForm.salary} onChange={(e) => setConForm({ ...conForm, salary: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
            <input required placeholder="Currency" value={conForm.currency} onChange={(e) => setConForm({ ...conForm, currency: e.target.value.toUpperCase() })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
            <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Create Contract</button>
          </form>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">Contract #</th><th className="py-2">Employee</th><th className="py-2 text-right">Base Salary</th><th className="py-2">Ver</th><th className="py-2">Status</th><th className="py-2 text-right">Action</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">{contracts.map((c) => (<tr key={c.id}><td className="py-2 font-mono">{c.contract_number}</td><td className="py-2">{empName(c.employee_id)}</td><td className="py-2 text-right">{formatHrMoney(c.base_salary, c.currency)}</td><td className="py-2 font-mono">v{c.current_version_number}</td><td className="py-2 font-mono text-[11px]">{c.status}</td><td className="py-2 text-right">{['DRAFT', 'SUBMITTED'].includes(c.status) && <button type="button" onClick={async () => { setError(null); try { await HrApi.approveContract(businessId, c.id); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button>}</td></tr>))}</tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'leave' && canOperate && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <form onSubmit={async (e) => { e.preventDefault(); await HrApi.createLeaveType(businessId, { code: ltForm.code, name: ltForm.name, annual_entitlement_days: ltForm.days, is_paid: ltForm.isPaid, effective_from: today }); setLtForm({ code: '', name: '', days: '20', isPaid: true }); await loadAll(); }} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-4">
              <input required placeholder="ANNUAL" value={ltForm.code} onChange={(e) => setLtForm({ ...ltForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Leave Name" value={ltForm.name} onChange={(e) => setLtForm({ ...ltForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input type="number" step="0.5" placeholder="Days/yr" value={ltForm.days} onChange={(e) => setLtForm({ ...ltForm, days: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Policy</button>
            </form>
            <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.createLeaveRequest(businessId, { request_number: lrForm.num, employee_id: lrForm.empId, leave_type_id: lrForm.typeId, start_date: lrForm.start, end_date: lrForm.end, requested_days: lrForm.days }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-5">
              <input required placeholder="LV-01" value={lrForm.num} onChange={(e) => setLrForm({ ...lrForm, num: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <select required value={lrForm.empId} onChange={(e) => setLrForm({ ...lrForm, empId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Emp...</option>{employees.map((e) => <option key={e.id} value={e.id}>{e.employee_number}</option>)}</select>
              <select required value={lrForm.typeId} onChange={(e) => setLrForm({ ...lrForm, typeId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Type...</option>{leaveTypes.map((t) => <option key={t.id} value={t.id}>{t.code}</option>)}</select>
              <input required type="number" step="0.5" value={lrForm.days} onChange={(e) => setLrForm({ ...lrForm, days: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Request</button>
            </form>
          </div>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">Req #</th><th className="py-2">Employee</th><th className="py-2">Dates</th><th className="py-2">Days</th><th className="py-2">Status</th><th className="py-2 text-right">Actions</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">{leaveReqs.map((r) => (<tr key={r.id}><td className="py-2 font-mono">{r.request_number}</td><td className="py-2">{empName(r.employee_id)}</td><td className="py-2 font-mono text-[11px]">{r.start_date} → {r.end_date}</td><td className="py-2">{r.requested_days}</td><td className="py-2 font-mono text-[11px]">{r.status}</td><td className="py-2 text-right space-x-1">{r.status === 'DRAFT' && <button type="button" onClick={async () => { setError(null); try { await HrApi.leaveAction(businessId, r.id, 'submit'); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to submit leave request.'); } }} className="rounded bg-amber-600 px-2 py-0.5 text-[11px] text-white">Submit</button>}{['SUBMITTED', 'UNDER_REVIEW'].includes(r.status) && (<><button type="button" onClick={async () => { setError(null); try { await HrApi.leaveAction(businessId, r.id, 'approve', {}); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button><button type="button" onClick={() => setReasonModal({ label: `Reject ${r.request_number}`, reason: '', onConfirm: async (txt) => { await HrApi.leaveAction(businessId, r.id, 'reject', { reason: txt }); } })} className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white">Reject</button></>)}</td></tr>))}</tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'attendance' && canOperate && (
        <div className="space-y-4">
          <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.recordAttendance(businessId, { employee_id: attForm.empId, work_date: attForm.workDate, worked_hours: attForm.hours, overtime_hours: attForm.ot, status: attForm.status }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 lg:grid-cols-6">
            <select required value={attForm.empId} onChange={(e) => setAttForm({ ...attForm, empId: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Emp...</option>{employees.map((e) => <option key={e.id} value={e.id}>{e.employee_number}</option>)}</select>
            <input type="date" value={attForm.workDate} onChange={(e) => setAttForm({ ...attForm, workDate: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
            <input type="number" step="0.25" placeholder="Hours" value={attForm.hours} onChange={(e) => setAttForm({ ...attForm, hours: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
            <input type="number" step="0.25" placeholder="OT Hrs" value={attForm.ot} onChange={(e) => setAttForm({ ...attForm, ot: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
            <select value={attForm.status} onChange={(e) => setAttForm({ ...attForm, status: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="PRESENT">PRESENT</option><option value="ABSENT">ABSENT</option><option value="LATE">LATE</option></select>
            <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Log Attendance</button>
          </form>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto"><table className="w-full text-left text-xs"><thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">Date</th><th className="py-2">Employee</th><th className="py-2 text-right">Worked</th><th className="py-2 text-right">OT</th><th className="py-2">Status</th></tr></thead><tbody className="divide-y divide-surface-elevated/50 text-slate-200">{attendance.map((a) => (<tr key={a.id}><td className="py-2 font-mono">{a.work_date}</td><td className="py-2">{empName(a.employee_id)}</td><td className="py-2 text-right">{a.worked_hours}h</td><td className="py-2 text-right">{a.overtime_hours}h</td><td className="py-2 font-mono text-[11px]">{a.status}</td></tr>))}</tbody></table></div>
        </div>
      )}

      {tab === 'payroll' && canOperate && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.createPayrollPeriod(businessId, { period_code: ppForm.code, name: ppForm.name, start_date: ppForm.start, end_date: ppForm.end, pay_date: ppForm.pay, currency: ppForm.currency }); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-2 gap-2 rounded-xl border border-surface-elevated bg-surface p-4 sm:grid-cols-4">
              <input required placeholder="2026-12" value={ppForm.code} onChange={(e) => setPpForm({ ...ppForm, code: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="Label" value={ppForm.name} onChange={(e) => setPpForm({ ...ppForm, name: e.target.value })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <input required placeholder="AED" value={ppForm.currency} onChange={(e) => setPpForm({ ...ppForm, currency: e.target.value.toUpperCase() })} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Add Period</button>
            </form>
            <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.calculatePayrollRun(businessId, { payroll_period_id: runPeriodId, run_number: runNum }); setNotice(`Calculated payroll run ${runNum} (non-GL).`); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="grid grid-cols-3 gap-2 rounded-xl border border-surface-elevated bg-surface p-4">
              <select required value={runPeriodId} onChange={(e) => setRunPeriodId(e.target.value)} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100"><option value="">Period...</option>{periods.map((p) => <option key={p.id} value={p.id}>{p.period_code}</option>)}</select>
              <input required placeholder="Run #" value={runNum} onChange={(e) => setRunNum(e.target.value)} className="rounded border border-surface-elevated bg-slate-900/60 px-2 py-1.5 text-xs text-slate-100" />
              <button type="submit" className="rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">Calculate</button>
            </form>
          </div>
          <div className="rounded-xl border border-surface-elevated bg-surface p-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-surface-elevated text-slate-400"><tr><th className="py-2">Run #</th><th className="py-2">Status</th><th className="py-2 text-right">Gross</th><th className="py-2 text-right">Net</th><th className="py-2">GL/Paid</th><th className="py-2 text-right">Actions</th></tr></thead>
              <tbody className="divide-y divide-surface-elevated/50 text-slate-200">{runs.map((r) => (<tr key={r.id}><td className="py-2 font-mono">{r.run_number} v{r.run_version}</td><td className="py-2 font-mono text-[11px]">{r.status}</td><td className="py-2 text-right">{formatHrMoney(r.total_gross, r.currency)}</td><td className="py-2 text-right">{formatHrMoney(r.total_net, r.currency)}</td><td className="py-2 font-mono text-[11px]">GL:NO / EX:NO</td><td className="py-2 text-right space-x-1"><button type="button" onClick={async () => { setError(null); try { setSelectedPayslips(await HrApi.listRunPayslips(businessId, r.id)); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to load payslips.'); } }} className="rounded border border-surface-elevated px-2 py-0.5 text-[11px]">Payslips</button>{r.status === 'CALCULATED' && <button type="button" onClick={async () => { setError(null); try { await HrApi.payrollAction(businessId, r.id, 'review'); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message || 'Failed to review payroll run.'); } }} className="rounded bg-amber-600 px-2 py-0.5 text-[11px] text-white">Review</button>}{r.status === 'REVIEWED' && <button type="button" onClick={async () => { setError(null); try { await HrApi.payrollAction(businessId, r.id, 'approve', {}); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="rounded bg-emerald-600 px-2 py-0.5 text-[11px] text-white">Approve</button>}{isOwner && r.status === 'APPROVED' && <button type="button" onClick={() => setPaidModal({ runId: r.id, ref: '' })} className="rounded bg-cyan-600 px-2 py-0.5 text-[11px] text-white">Record Paid Ref</button>}</td></tr>))}</tbody>
            </table>
          </div>
          {selectedPayslips.length > 0 && (
            <div className="rounded-xl border border-cyan-500/30 bg-surface p-4 text-xs">
              <div className="mb-2 flex justify-between"><span className="font-semibold text-slate-100">Payslips ({selectedPayslips.length})</span><button type="button" onClick={() => setSelectedPayslips([])} className="text-slate-400">Close</button></div>
              {selectedPayslips.map((ps) => <div key={ps.id} className="flex justify-between py-1 text-slate-300"><span className="font-mono">{ps.payslip_number} ({empName(ps.employee_id)})</span><span>Net: {formatHrMoney(ps.net_pay, ps.currency)}</span></div>)}
            </div>
          )}
        </div>
      )}

      {tab === 'self' && (
        <div className="rounded-xl border border-surface-elevated bg-surface p-5 text-xs text-slate-200 space-y-3">
          {!myProfile ? (
            <p className="text-slate-400">No employee record is currently linked to your platform login.</p>
          ) : (
            <>
              <div className="text-sm font-bold text-slate-100">{myProfile.legal_name} ({myProfile.employee_number})</div>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                <div className="rounded border border-surface-elevated p-3"><div className="font-semibold mb-1">My Leave Balances</div>{myBalances.map((b) => <div key={b.id} className="flex justify-between"><span>{b.year}</span><span>{b.remaining_days} d left</span></div>)}</div>
                <div className="rounded border border-surface-elevated p-3"><div className="font-semibold mb-1">My Leave Requests</div>{myLeaves.map((l) => <div key={l.id} className="flex justify-between"><span className="font-mono">{l.request_number}</span><span>{l.status}</span></div>)}</div>
                <div className="rounded border border-surface-elevated p-3"><div className="font-semibold mb-1">My Payslips</div>{myPayslips.map((ps) => <div key={ps.id} className="flex justify-between"><span className="font-mono">{ps.payslip_number}</span><span>{formatHrMoney(ps.net_pay, ps.currency)}</span></div>)}</div>
              </div>
            </>
          )}
        </div>
      )}

      {paidModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await HrApi.payrollAction(businessId, paidModal.runId, 'confirm-paid', { payment_evidence_ref: paidModal.ref }); setPaidModal(null); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5 text-xs">
            <h4 className="text-sm font-bold text-slate-100">Record External Payment Evidence (No Bank Execution)</h4>
            <input required minLength={3} placeholder="External bank batch reference" value={paidModal.ref} onChange={(e) => setPaidModal({ ...paidModal, ref: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-3 py-2 text-slate-100" />
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setPaidModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-slate-300">Cancel</button><button type="submit" className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white">Confirm Evidence</button></div>
          </form>
        </div>
      )}

      {reasonModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={async (e) => { e.preventDefault(); setError(null); try { await reasonModal.onConfirm(reasonModal.reason); setReasonModal(null); await loadAll(); } catch (err: any) { setError(err?.data?.detail || err?.message); } }} className="w-full max-w-md space-y-3 rounded-xl border border-surface-elevated bg-surface p-5 text-xs">
            <h4 className="text-sm font-bold text-slate-100">Reason — {reasonModal.label}</h4>
            <textarea required minLength={3} rows={3} value={reasonModal.reason} onChange={(e) => setReasonModal({ ...reasonModal, reason: e.target.value })} className="w-full rounded border border-surface-elevated bg-slate-900/60 px-3 py-2 text-slate-100" />
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setReasonModal(null)} className="rounded border border-surface-elevated px-3 py-1 text-slate-300">Cancel</button><button type="submit" className="rounded bg-cyan-600 px-3 py-1 font-semibold text-white">Confirm</button></div>
          </form>
        </div>
      )}
    </div>
  );
};
