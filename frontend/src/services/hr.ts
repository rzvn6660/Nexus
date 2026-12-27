import { apiRequest } from './api';
import { downloadProtectedFile } from './crm';

export interface HrDepartment { id: string; code: string; name: string; cost_center: string | null; }
export interface HrTeam { id: string; department_id: string; code: string; name: string; }
export interface HrPosition { id: string; code: string; title: string; grade: string | null; }
export interface HrWorkLocation { id: string; code: string; name: string; country: string | null; city: string | null; timezone: string; }
export interface HrWorkSchedule { id: string; code: string; name: string; timezone: string; weekly_hours: string; working_days: string[]; start_time: string; end_time: string; }

export interface HrEmployee {
  id: string;
  user_id: string | null;
  employee_number: string;
  legal_name: string;
  preferred_name: string | null;
  work_email: string | null;
  department_id: string | null;
  job_title: string | null;
  manager_employee_id: string | null;
  employment_type: string;
  status: string;
  hire_date: string;
  timezone: string;
}

export interface HrContract {
  id: string;
  employee_id: string;
  contract_number: string;
  contract_type: string;
  start_date: string;
  end_date: string | null;
  base_salary: string;
  currency: string;
  status: string;
  current_version_number: number;
  versions: Array<{ version_number: number; status: string; effective_date: string; base_salary: string; change_reason: string | null }>;
}

export interface HrLeaveType {
  id: string;
  code: string;
  name: string;
  annual_entitlement_days: string;
  carry_forward_limit_days: string;
  is_paid: boolean;
  requires_hr_review: boolean;
  allow_partial_day: boolean;
}

export interface HrLeaveRequest {
  id: string;
  request_number: string;
  employee_id: string;
  leave_type_id: string;
  start_date: string;
  end_date: string;
  requested_days: string;
  status: string;
  rejection_reason: string | null;
}

export interface HrLeaveBalance {
  id: string;
  employee_id?: string;
  leave_type_id: string;
  year: number;
  entitled_days: string;
  used_days: string;
  pending_days: string;
  remaining_days: string;
}

export interface HrAttendance {
  id: string;
  employee_id: string;
  work_date: string;
  timezone: string;
  worked_hours: string;
  overtime_hours: string;
  status: string;
  is_corrected: boolean;
}

export interface HrPayrollPeriod {
  id: string;
  period_code: string;
  name: string;
  start_date: string;
  end_date: string;
  pay_date: string;
  currency: string;
  status: string;
}

export interface HrPayrollRun {
  id: string;
  payroll_period_id: string;
  run_number: string;
  run_version: number;
  status: string;
  currency: string;
  total_gross: string;
  total_deductions: string;
  total_net: string;
  total_employer_cost: string;
  employee_count: number;
  input_snapshot_hash: string;
  gl_posted: boolean;
  payment_executed: boolean;
  payment_evidence_ref: string | null;
}

export interface HrPayslip {
  id: string;
  payroll_run_id: string;
  employee_id: string;
  payslip_number: string;
  currency: string;
  base_salary: string;
  allowances_total: string;
  overtime_pay: string;
  unpaid_leave_deduction: string;
  gross_pay: string;
  deductions_total: string;
  net_pay: string;
  status: string;
  gl_posted: boolean;
  payment_executed: boolean;
}

export interface HrBiSummary {
  business_id: string;
  as_of_date: string;
  headcount_total: number;
  headcount_by_status: Record<string, number>;
  headcount_by_department: Array<{ department: string; active_headcount: number }>;
  new_hires_ytd: number;
  terminations_ytd: number;
  leave_days_used: string;
  leave_days_pending: string;
  leave_days_remaining: string;
  attendance_days_total: number;
  absence_days_total: number;
  overtime_hours_total: string;
  payroll_by_period: Array<{ period_code: string; run_number: string; status: string; currency: string; employee_count: number; total_gross: string; total_net: string; gl_posted: boolean; payment_executed: boolean }>;
  payroll_by_department: Array<{ department: string; currency: string; total_gross: string }>;
  payroll_restricted?: boolean;
  note: string;
}

export const HrApi = {
  getBiSummary: (bizId: string): Promise<HrBiSummary> => apiRequest(`/api/v1/hr/${bizId}/bi/summary`),
  listDepartments: (bizId: string): Promise<HrDepartment[]> => apiRequest(`/api/v1/hr/${bizId}/departments`),
  createDepartment: (bizId: string, p: Record<string, unknown>): Promise<HrDepartment> => apiRequest(`/api/v1/hr/${bizId}/departments`, { method: 'POST', body: JSON.stringify(p) }),
  listLocations: (bizId: string): Promise<HrWorkLocation[]> => apiRequest(`/api/v1/hr/${bizId}/work-locations`),
  createLocation: (bizId: string, p: Record<string, unknown>): Promise<HrWorkLocation> => apiRequest(`/api/v1/hr/${bizId}/work-locations`, { method: 'POST', body: JSON.stringify(p) }),
  listSchedules: (bizId: string): Promise<HrWorkSchedule[]> => apiRequest(`/api/v1/hr/${bizId}/work-schedules`),
  listEmployees: (bizId: string, search?: string): Promise<{ items: HrEmployee[]; total: number }> =>
    apiRequest(`/api/v1/hr/${bizId}/employees${search ? `?search=${encodeURIComponent(search)}` : ''}`),
  createEmployee: (bizId: string, p: Record<string, unknown>): Promise<HrEmployee> => apiRequest(`/api/v1/hr/${bizId}/employees`, { method: 'POST', body: JSON.stringify(p) }),
  exportDirectory: (bizId: string): Promise<void> => downloadProtectedFile(`/api/v1/hr/${bizId}/employees/export`, 'nexus_employee_directory.csv'),
  listContracts: (bizId: string): Promise<HrContract[]> => apiRequest(`/api/v1/hr/${bizId}/contracts`),
  createContract: (bizId: string, p: Record<string, unknown>): Promise<HrContract> => apiRequest(`/api/v1/hr/${bizId}/contracts`, { method: 'POST', body: JSON.stringify(p) }),
  approveContract: (bizId: string, id: string): Promise<HrContract> => apiRequest(`/api/v1/hr/${bizId}/contracts/${id}/approve`, { method: 'POST', body: JSON.stringify({}) }),
  listLeaveTypes: (bizId: string): Promise<HrLeaveType[]> => apiRequest(`/api/v1/hr/${bizId}/leave-types`),
  createLeaveType: (bizId: string, p: Record<string, unknown>): Promise<HrLeaveType> => apiRequest(`/api/v1/hr/${bizId}/leave-types`, { method: 'POST', body: JSON.stringify(p) }),
  listLeaveRequests: (bizId: string): Promise<HrLeaveRequest[]> => apiRequest(`/api/v1/hr/${bizId}/leave-requests`),
  createLeaveRequest: (bizId: string, p: Record<string, unknown>): Promise<HrLeaveRequest> => apiRequest(`/api/v1/hr/${bizId}/leave-requests`, { method: 'POST', body: JSON.stringify(p) }),
  leaveAction: (bizId: string, id: string, action: 'submit' | 'approve' | 'reject' | 'cancel', body?: Record<string, unknown>): Promise<HrLeaveRequest> =>
    apiRequest(`/api/v1/hr/${bizId}/leave-requests/${id}/${action}`, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  listAttendance: (bizId: string): Promise<HrAttendance[]> => apiRequest(`/api/v1/hr/${bizId}/attendance`),
  recordAttendance: (bizId: string, p: Record<string, unknown>): Promise<HrAttendance> => apiRequest(`/api/v1/hr/${bizId}/attendance`, { method: 'POST', body: JSON.stringify(p) }),
  listPayrollPeriods: (bizId: string): Promise<HrPayrollPeriod[]> => apiRequest(`/api/v1/hr/${bizId}/payroll/periods`),
  createPayrollPeriod: (bizId: string, p: Record<string, unknown>): Promise<HrPayrollPeriod> => apiRequest(`/api/v1/hr/${bizId}/payroll/periods`, { method: 'POST', body: JSON.stringify(p) }),
  listPayrollRuns: (bizId: string): Promise<HrPayrollRun[]> => apiRequest(`/api/v1/hr/${bizId}/payroll/runs`),
  calculatePayrollRun: (bizId: string, p: Record<string, unknown>): Promise<HrPayrollRun> => apiRequest(`/api/v1/hr/${bizId}/payroll/runs`, { method: 'POST', body: JSON.stringify(p) }),
  payrollAction: (bizId: string, id: string, action: 'review' | 'approve' | 'confirm-paid', body?: Record<string, unknown>): Promise<HrPayrollRun> =>
    apiRequest(`/api/v1/hr/${bizId}/payroll/runs/${id}/${action}`, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  listRunPayslips: (bizId: string, runId: string): Promise<HrPayslip[]> => apiRequest(`/api/v1/hr/${bizId}/payroll/runs/${runId}/payslips`),
  // Self-service
  getMyProfile: (bizId: string): Promise<HrEmployee & { sensitive: Record<string, string | null> }> => apiRequest(`/api/v1/hr/${bizId}/me/profile`),
  updateMyContact: (bizId: string, p: Record<string, unknown>): Promise<Record<string, string | null>> => apiRequest(`/api/v1/hr/${bizId}/me/contact`, { method: 'PATCH', body: JSON.stringify(p) }),
  getMyLeaveBalances: (bizId: string): Promise<HrLeaveBalance[]> => apiRequest(`/api/v1/hr/${bizId}/me/leave-balances`),
  getMyLeaveRequests: (bizId: string): Promise<HrLeaveRequest[]> => apiRequest(`/api/v1/hr/${bizId}/me/leave-requests`),
  getMyAttendance: (bizId: string): Promise<HrAttendance[]> => apiRequest(`/api/v1/hr/${bizId}/me/attendance`),
  getMyPayslips: (bizId: string): Promise<HrPayslip[]> => apiRequest(`/api/v1/hr/${bizId}/me/payslips`),
};

export function computeLeaveRemaining(entitled: number, carried: number, accrued: number, used: number, pending: number): number {
  return Math.round((entitled + carried + accrued - used - pending) * 100) / 100;
}

export function computeNetPayPreview(base: number, allowances: number, overtimePay: number, unpaidDeduction: number, deductions: number): { gross: number; net: number } {
  const gross = Math.max(0, Math.round((base + allowances + overtimePay - unpaidDeduction) * 10000) / 10000);
  const net = Math.round((gross - deductions) * 10000) / 10000;
  return { gross, net };
}

export function formatHrMoney(val: string | number, currency: string): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return `0.00 ${currency}`;
  return `${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}
