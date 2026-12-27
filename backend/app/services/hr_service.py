"""WP-44 Service: Universal HR, Employee Management, Leave, Attendance & Payroll.

Security & Finance guarantees:
- Ordinary directory endpoints NEVER expose salary, emergency contacts, or national IDs.
- Compensation, contracts, payroll runs, and other employees' payslips require `owner`/`admin`.
- Audit events NEVER log salary amounts, bank refs, national IDs, or emergency contact phones.
- All payroll runs use deterministic `Decimal` math + SHA-256 `input_snapshot_hash`.
- `gl_posted = False` and `payment_executed = False` strictly enforced (zero real GL postings/payments).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.hr import (
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceStatus,
    CalcMethod,
    ComponentType,
    ContractStatus,
    ContractVersion,
    Department,
    Employee,
    EmployeeDocument,
    EmployeeHistoryEvent,
    EmploymentContract,
    EmploymentStatus,
    HolidayCalendar,
    LeaveBalance,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    PayrollComponent,
    PayrollPeriod,
    PayrollRun,
    PayrollRunStatus,
    Payslip,
    Position,
    Team,
    WorkLocation,
    WorkSchedule,
)
from app.schemas.hr import (
    AttendanceCorrectionIn,
    AttendanceRecordIn,
    ContractAmendIn,
    ContractCreateIn,
    DepartmentCreateIn,
    EmployeeCreateIn,
    EmployeeUpdateIn,
    HolidayCalendarIn,
    HrBiSummaryOut,
    LeaveBalanceInitIn,
    LeaveRequestCreateIn,
    LeaveTypeCreateIn,
    PayrollComponentCreateIn,
    PayrollPeriodCreateIn,
    PayrollRunCreateIn,
    PositionCreateIn,
    SelfContactUpdateIn,
    TeamCreateIn,
    WorkLocationCreateIn,
    WorkScheduleCreateIn,
)
from app.security import sanitize_filename
from app.services.finance.maker_checker_service import (
    record_financial_audit_event,
)

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")
ZERO = Decimal(0)
ACTIVE_LEAVE_OVERLAP_STATUSES = (
    LeaveStatus.DRAFT.value,
    LeaveStatus.SUBMITTED.value,
    LeaveStatus.UNDER_REVIEW.value,
    LeaveStatus.APPROVED.value,
    LeaveStatus.COMPLETED.value,
)
ALLOWED_DOC_EXTS = frozenset({".pdf", ".docx", ".doc", ".txt", ".png", ".jpg", ".jpeg", ".csv"})
MAX_DOC_BYTES = 15 * 1024 * 1024


class HrError(ValueError):
    """Domain validation or workflow state error."""


class HrNotFoundError(LookupError):
    """Entity not found within tenant business scope."""


class HrConflictError(ValueError):
    """Duplicate record conflict."""


class HrForbiddenError(PermissionError):
    """Privacy / authorization restriction."""


def _q4(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q4, rounding=ROUND_HALF_UP)


def _q2(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q2, rounding=ROUND_HALF_UP)


def _mask_id(raw: str | None) -> str | None:
    if not raw:
        return None
    clean = "".join(ch for ch in raw if ch.isalnum())
    if len(clean) <= 4:
        return "****"
    return f"{'*' * (len(clean) - 4)}{clean[-4:]}"


def _sum_comp_list(items: list[dict[str, Any]]) -> Decimal:
    return sum((_q4(it.get("amount", 0)) for it in items), ZERO)


class HrService:
    """Service layer implementing WP-44 HR, Leave, Attendance & Payroll workflows."""

    # ------------------------------------------------------------------
    # Serialization (strict privacy separation!)
    # ------------------------------------------------------------------
    @staticmethod
    def serialize_employee_directory(emp: Employee) -> dict[str, Any]:
        """Safe directory projection — NEVER contains salary, emergency contact, or PII."""
        return {
            "id": emp.id,
            "user_id": emp.user_id,
            "employee_number": emp.employee_number,
            "legal_name": emp.legal_name,
            "preferred_name": emp.preferred_name,
            "work_email": emp.work_email,
            "work_phone": emp.work_phone,
            "department_id": emp.department_id,
            "team_id": emp.team_id,
            "position_id": emp.position_id,
            "job_title": emp.job_title,
            "manager_employee_id": emp.manager_employee_id,
            "work_location_id": emp.work_location_id,
            "work_schedule_id": emp.work_schedule_id,
            "cost_center": emp.cost_center,
            "employment_type": emp.employment_type,
            "employment_category": emp.employment_category,
            "contract_type": emp.contract_type,
            "status": emp.status,
            "hire_date": emp.hire_date.isoformat(),
            "termination_date": emp.termination_date.isoformat() if emp.termination_date else None,
            "country": emp.country,
            "timezone": emp.timezone,
        }

    @staticmethod
    def serialize_employee_sensitive(emp: Employee) -> dict[str, Any]:
        return {
            "employee_id": emp.id,
            "personal_email": emp.personal_email,
            "personal_phone": emp.personal_phone,
            "address": emp.address,
            "emergency_contact_name": emp.emergency_contact_name,
            "emergency_contact_relation": emp.emergency_contact_relation,
            "emergency_contact_phone": emp.emergency_contact_phone,
            "national_id_masked": emp.national_id_masked,
        }

    @staticmethod
    def serialize_contract(c: EmploymentContract) -> dict[str, Any]:
        return {
            "id": c.id,
            "employee_id": c.employee_id,
            "contract_number": c.contract_number,
            "contract_type": c.contract_type,
            "start_date": c.start_date.isoformat(),
            "end_date": c.end_date.isoformat() if c.end_date else None,
            "weekly_hours": str(c.weekly_hours),
            "base_salary": str(c.base_salary),
            "currency": c.currency,
            "pay_frequency": c.pay_frequency,
            "allowances": c.allowances_json,
            "deductions": c.deductions_json,
            "employer_costs": c.employer_cost_json,
            "status": c.status,
            "current_version_number": c.current_version_number,
            "approved_by": c.approved_by,
            "versions": [
                {
                    "version_number": v.version_number,
                    "status": v.status,
                    "effective_date": v.effective_date.isoformat(),
                    "base_salary": str(v.base_salary),
                    "currency": v.currency,
                    "change_reason": v.change_reason,
                }
                for v in sorted(c.versions, key=lambda x: x.version_number)
            ],
        }

    @staticmethod
    def serialize_payslip(p: Payslip) -> dict[str, Any]:
        return {
            "id": p.id,
            "payroll_run_id": p.payroll_run_id,
            "employee_id": p.employee_id,
            "payslip_number": p.payslip_number,
            "department_id": p.department_id,
            "cost_center": p.cost_center,
            "currency": p.currency,
            "base_salary": str(p.base_salary),
            "allowances_total": str(p.allowances_total),
            "overtime_hours": str(p.overtime_hours),
            "overtime_pay": str(p.overtime_pay),
            "unpaid_leave_days": str(p.unpaid_leave_days),
            "unpaid_leave_deduction": str(p.unpaid_leave_deduction),
            "gross_pay": str(p.gross_pay),
            "deductions_total": str(p.deductions_total),
            "net_pay": str(p.net_pay),
            "employer_cost_total": str(p.employer_cost_total),
            "breakdown": p.breakdown_json,
            "status": p.status,
            "gl_posted": False,
            "payment_executed": False,
        }

    @staticmethod
    def serialize_run(r: PayrollRun) -> dict[str, Any]:
        return {
            "id": r.id,
            "payroll_period_id": r.payroll_period_id,
            "run_number": r.run_number,
            "scope_key": r.scope_key,
            "run_version": r.run_version,
            "supersedes_run_id": r.supersedes_run_id,
            "rule_version": r.rule_version,
            "currency": r.currency,
            "status": r.status,
            "total_gross": str(r.total_gross),
            "total_deductions": str(r.total_deductions),
            "total_net": str(r.total_net),
            "total_employer_cost": str(r.total_employer_cost),
            "employee_count": r.employee_count,
            "input_snapshot_hash": r.input_snapshot_hash,
            "gl_posted": r.gl_posted,
            "payment_executed": r.payment_executed,
            "payment_evidence_ref": r.payment_evidence_ref,
            "reviewed_by": r.reviewed_by,
            "approved_by": r.approved_by,
            "paid_confirmed_by": r.paid_confirmed_by,
        }

    # ------------------------------------------------------------------
    # Organization Structure
    # ------------------------------------------------------------------
    @classmethod
    def create_department(cls, db: Session, *, organization_id: str, business_id: str, payload: DepartmentCreateIn) -> Department:
        if db.execute(select(Department.id).where(and_(Department.business_id == business_id, Department.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Department '{payload.code}' already exists.")
        d = Department(
            organization_id=organization_id, business_id=business_id,
            code=payload.code, name=payload.name.strip(),
            parent_department_id=payload.parent_department_id,
            manager_employee_id=payload.manager_employee_id,
            cost_center=payload.cost_center,
        )
        db.add(d)
        db.flush()
        return d

    @classmethod
    def create_team(cls, db: Session, *, organization_id: str, business_id: str, payload: TeamCreateIn) -> Team:
        dept = db.execute(select(Department).where(and_(Department.id == payload.department_id, Department.business_id == business_id))).scalar_one_or_none()
        if not dept:
            raise HrNotFoundError("Department not found.")
        if db.execute(select(Team.id).where(and_(Team.business_id == business_id, Team.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Team '{payload.code}' already exists.")
        t = Team(organization_id=organization_id, business_id=business_id, department_id=dept.id, code=payload.code, name=payload.name.strip(), lead_employee_id=payload.lead_employee_id)
        db.add(t)
        db.flush()
        return t

    @classmethod
    def create_position(cls, db: Session, *, organization_id: str, business_id: str, payload: PositionCreateIn) -> Position:
        if db.execute(select(Position.id).where(and_(Position.business_id == business_id, Position.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Position '{payload.code}' already exists.")
        p = Position(
            organization_id=organization_id, business_id=business_id,
            department_id=payload.department_id, code=payload.code,
            title=payload.title.strip(), employment_category=payload.employment_category.upper(),
            grade=payload.grade,
        )
        db.add(p)
        db.flush()
        return p

    @classmethod
    def create_work_location(cls, db: Session, *, organization_id: str, business_id: str, payload: WorkLocationCreateIn) -> WorkLocation:
        if db.execute(select(WorkLocation.id).where(and_(WorkLocation.business_id == business_id, WorkLocation.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Work location '{payload.code}' already exists.")
        loc = WorkLocation(
            organization_id=organization_id, business_id=business_id,
            code=payload.code, name=payload.name.strip(), country=payload.country,
            city=payload.city, timezone=payload.timezone or "UTC", address=payload.address,
        )
        db.add(loc)
        db.flush()
        return loc

    @classmethod
    def create_work_schedule(cls, db: Session, *, organization_id: str, business_id: str, payload: WorkScheduleCreateIn) -> WorkSchedule:
        if db.execute(select(WorkSchedule.id).where(and_(WorkSchedule.business_id == business_id, WorkSchedule.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Work schedule '{payload.code}' already exists.")
        ws = WorkSchedule(
            organization_id=organization_id, business_id=business_id,
            code=payload.code, name=payload.name.strip(), timezone=payload.timezone or "UTC",
            weekly_hours=_q2(payload.weekly_hours),
            working_days_json=[d.strip().upper()[:3] for d in payload.working_days],
            start_time=payload.start_time, end_time=payload.end_time,
            grace_late_minutes=payload.grace_late_minutes,
        )
        db.add(ws)
        db.flush()
        return ws

    # ------------------------------------------------------------------
    # Employees & History
    # ------------------------------------------------------------------
    @classmethod
    def _get_emp(cls, db: Session, business_id: str, emp_id: str) -> Employee:
        emp = db.execute(select(Employee).where(and_(Employee.id == emp_id, Employee.business_id == business_id))).scalar_one_or_none()
        if not emp:
            raise HrNotFoundError("Employee not found in this business.")
        return emp

    @classmethod
    def get_my_employee(cls, db: Session, business_id: str, user_id: str) -> Employee:
        emp = db.execute(select(Employee).where(and_(Employee.business_id == business_id, Employee.user_id == user_id))).scalar_one_or_none()
        if not emp:
            raise HrNotFoundError("No employee profile linked to the current user.")
        return emp

    @classmethod
    def create_employee(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: EmployeeCreateIn,
    ) -> Employee:
        if db.execute(select(Employee.id).where(and_(Employee.business_id == business_id, Employee.employee_number == payload.employee_number))).scalar_one_or_none():
            raise HrConflictError(f"Employee number '{payload.employee_number}' already exists.")
        emp = Employee(
            organization_id=organization_id, business_id=business_id,
            user_id=payload.user_id, employee_number=payload.employee_number,
            external_reference=payload.external_reference,
            legal_name=payload.legal_name.strip(), preferred_name=payload.preferred_name,
            work_email=payload.work_email.strip().lower() if payload.work_email else None,
            work_phone=payload.work_phone,
            personal_email=payload.personal_email, personal_phone=payload.personal_phone,
            address=payload.address,
            emergency_contact_name=payload.emergency_contact_name,
            emergency_contact_relation=payload.emergency_contact_relation,
            emergency_contact_phone=payload.emergency_contact_phone,
            national_id_masked=_mask_id(payload.national_id),
            department_id=payload.department_id, team_id=payload.team_id,
            position_id=payload.position_id, job_title=payload.job_title,
            manager_employee_id=payload.manager_employee_id,
            work_location_id=payload.work_location_id,
            work_schedule_id=payload.work_schedule_id,
            cost_center=payload.cost_center,
            employment_type=payload.employment_type.value,
            employment_category=payload.employment_category.upper(),
            contract_type=payload.contract_type.value,
            status=EmploymentStatus.ACTIVE.value,
            hire_date=payload.hire_date, country=payload.country,
            timezone=payload.timezone or "UTC", notes=payload.notes,
        )
        db.add(emp)
        db.flush()
        db.add(EmployeeHistoryEvent(
            organization_id=organization_id, business_id=business_id, employee_id=emp.id,
            effective_date=payload.hire_date, change_type="HIRED",
            previous_value_json={}, new_value_json={"status": emp.status, "department_id": emp.department_id},
            reason="Initial onboarding", changed_by=actor_id, created_at=datetime.now(UTC),
        ))
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_EMPLOYEE_CREATED", target_entity="Employee", target_id=emp.id,
            change_summary={"employee_number": emp.employee_number, "department_id": emp.department_id, "status": emp.status},
        )
        return emp

    @classmethod
    def update_employee(
        cls, db: Session, *, business_id: str, emp_id: str,
        actor_id: str, actor_role: str, payload: EmployeeUpdateIn,
    ) -> Employee:
        emp = cls._get_emp(db, business_id, emp_id)
        data = payload.model_dump(exclude_unset=True)
        eff = data.pop("effective_date", None) or datetime.now(UTC).date()
        reason = data.pop("reason", None)
        if data.get("status") == EmploymentStatus.TERMINATED and not data.get("termination_date") and not emp.termination_date:
            data["termination_date"] = eff
        prev_snap: dict[str, Any] = {}
        new_snap: dict[str, Any] = {}
        sensitive_fields = {"personal_email", "personal_phone", "address", "emergency_contact_name", "emergency_contact_relation", "emergency_contact_phone"}
        for k, v in data.items():
            val = v.value if hasattr(v, "value") else v
            old = getattr(emp, k)
            if old != val:
                if k not in sensitive_fields:
                    prev_snap[k] = str(old) if isinstance(old, date) else old
                    new_snap[k] = str(val) if isinstance(val, date) else val
                setattr(emp, k, val)
        if new_snap:
            db.add(EmployeeHistoryEvent(
                organization_id=emp.organization_id, business_id=business_id, employee_id=emp.id,
                effective_date=eff, change_type="PROFILE_UPDATED",
                previous_value_json=prev_snap, new_value_json=new_snap,
                reason=reason, changed_by=actor_id, created_at=datetime.now(UTC),
            ))
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_EMPLOYEE_UPDATED", target_entity="Employee", target_id=emp.id,
            change_summary={"fields_changed": sorted(k for k in data if k not in sensitive_fields), "pii_updated": any(k in sensitive_fields for k in data)},
            rationale=reason,
        )
        db.flush()
        return emp

    @classmethod
    def update_self_contact(
        cls, db: Session, *, business_id: str, user_id: str, actor_role: str, payload: SelfContactUpdateIn
    ) -> Employee:
        emp = cls.get_my_employee(db, business_id, user_id)
        data = payload.model_dump(exclude_unset=True)
        for k, v in data.items():
            setattr(emp, k, v)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=user_id, actor_role=actor_role,
            event_category="HR_SELF_CONTACT_UPDATED", target_entity="Employee", target_id=emp.id,
            change_summary={"fields_count": len(data)},
        )
        db.flush()
        return emp

    @classmethod
    def list_employees(
        cls, db: Session, *, business_id: str, search: str | None = None,
        department_id: str | None = None, status: str | None = None,
        page: int = 1, page_size: int = 25,
    ) -> tuple[list[dict[str, Any]], int]:
        filters = [Employee.business_id == business_id]
        if department_id:
            filters.append(Employee.department_id == department_id)
        if status:
            filters.append(Employee.status == status.upper())
        if search and search.strip():
            pat = f"%{search.strip()}%"
            filters.append(or_(Employee.legal_name.ilike(pat), Employee.preferred_name.ilike(pat), Employee.employee_number.ilike(pat), Employee.work_email.ilike(pat)))
        rows = list(db.execute(select(Employee).where(and_(*filters)).order_by(asc(Employee.employee_number))).scalars().all())
        total = len(rows)
        start = (page - 1) * page_size
        return [cls.serialize_employee_directory(e) for e in rows[start : start + page_size]], total

    # ------------------------------------------------------------------
    # Contracts & Compensation History (HR/Admin/Owner ONLY!)
    # ------------------------------------------------------------------
    @classmethod
    def create_contract(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: ContractCreateIn,
    ) -> EmploymentContract:
        emp = cls._get_emp(db, business_id, payload.employee_id)
        if db.execute(select(EmploymentContract.id).where(and_(EmploymentContract.business_id == business_id, EmploymentContract.contract_number == payload.contract_number))).scalar_one_or_none():
            raise HrConflictError(f"Contract '{payload.contract_number}' already exists.")
        allow_j = [{"code": x.code.upper(), "name": x.name, "amount": str(_q4(x.amount))} for x in payload.allowances]
        ded_j = [{"code": x.code.upper(), "name": x.name, "amount": str(_q4(x.amount))} for x in payload.deductions]
        ec_j = [{"code": x.code.upper(), "name": x.name, "amount": str(_q4(x.amount))} for x in payload.employer_costs]
        c = EmploymentContract(
            organization_id=organization_id, business_id=business_id, employee_id=emp.id,
            contract_number=payload.contract_number.strip(),
            contract_type=payload.contract_type.value,
            start_date=payload.start_date, end_date=payload.end_date,
            weekly_hours=_q2(payload.weekly_hours),
            base_salary=_q4(payload.base_salary),
            currency=payload.currency.upper(), pay_frequency=payload.pay_frequency.upper(),
            allowances_json=allow_j, deductions_json=ded_j, employer_cost_json=ec_j,
            status=ContractStatus.DRAFT.value, current_version_number=1,
            created_by=actor_id, notes=payload.notes,
        )
        c.versions = [
            ContractVersion(
                version_number=1, status=ContractStatus.DRAFT.value,
                effective_date=payload.start_date, base_salary=c.base_salary, currency=c.currency,
                snapshot_json={"allowances": allow_j, "deductions": ded_j, "employer_costs": ec_j, "weekly_hours": str(c.weekly_hours)},
                change_reason="Initial contract", created_by=actor_id, created_at=datetime.now(UTC),
            )
        ]
        db.add(c)
        db.flush()
        # Audit intentionally omits salary figures
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_CONTRACT_CREATED", target_entity="EmploymentContract", target_id=c.id,
            change_summary={"contract_number": c.contract_number, "employee_id": emp.id, "currency": c.currency},
        )
        return c

    @classmethod
    def amend_contract(
        cls, db: Session, *, business_id: str, contract_id: str,
        actor_id: str, actor_role: str, payload: ContractAmendIn,
    ) -> EmploymentContract:
        c = db.execute(select(EmploymentContract).where(and_(EmploymentContract.id == contract_id, EmploymentContract.business_id == business_id))).scalar_one_or_none()
        if not c:
            raise HrNotFoundError("Employment contract not found.")
        if payload.base_salary is not None:
            c.base_salary = _q4(payload.base_salary)
        if payload.end_date is not None:
            c.end_date = payload.end_date
        if payload.weekly_hours is not None:
            c.weekly_hours = _q2(payload.weekly_hours)
        if payload.allowances is not None:
            c.allowances_json = [{"code": x.code.upper(), "name": x.name, "amount": str(_q4(x.amount))} for x in payload.allowances]
        if payload.deductions is not None:
            c.deductions_json = [{"code": x.code.upper(), "name": x.name, "amount": str(_q4(x.amount))} for x in payload.deductions]
        if payload.employer_costs is not None:
            c.employer_cost_json = [{"code": x.code.upper(), "name": x.name, "amount": str(_q4(x.amount))} for x in payload.employer_costs]
        next_v = c.current_version_number + 1
        c.current_version_number = next_v
        c.status = ContractStatus.SUBMITTED.value
        c.versions.append(
            ContractVersion(
                version_number=next_v, status="AMENDED_PENDING_APPROVAL",
                effective_date=payload.effective_date, base_salary=c.base_salary, currency=c.currency,
                snapshot_json={"allowances": c.allowances_json, "deductions": c.deductions_json, "employer_costs": c.employer_cost_json, "weekly_hours": str(c.weekly_hours)},
                change_reason=payload.change_reason, created_by=actor_id, created_at=datetime.now(UTC),
            )
        )
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_CONTRACT_AMENDED", target_entity="EmploymentContract", target_id=c.id,
            change_summary={"contract_number": c.contract_number, "new_version": next_v},
            rationale=payload.change_reason,
        )
        db.flush()
        return c

    @classmethod
    def approve_contract(
        cls, db: Session, *, business_id: str, contract_id: str,
        actor_id: str, actor_role: str, emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> EmploymentContract:
        c = db.execute(select(EmploymentContract).where(and_(EmploymentContract.id == contract_id, EmploymentContract.business_id == business_id))).scalar_one_or_none()
        if not c:
            raise HrNotFoundError("Employment contract not found.")
        if c.status not in (ContractStatus.DRAFT.value, ContractStatus.SUBMITTED.value):
            raise HrError(f"Contract in '{c.status}' cannot be approved.")
        last_creator = max(c.versions, key=lambda v: v.version_number).created_by if c.versions else c.created_by
        if _from_universal_engine:
            is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                db, business_id=business_id, organization_id=c.organization_id,
                module="HR", entity_type="EMPLOYEE_CHANGE", entity_id=c.id,
                actor_id=actor_id, actor_role=actor_role,
                record_created_by=last_creator, record_description=f"EmploymentContract {c.contract_number}",
                target_entity="EmploymentContract", amount=c.base_salary, currency=c.currency,
                allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                error_cls=HrError,
            )
        if not fully_approved:
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="HR_CONTRACT_STAGE_ADVANCED", target_entity="EmploymentContract",
                target_id=c.id, change_summary={"approval_instance_id": apv_id, "status": c.status},
            )
            db.flush()
            return c
        c.status = ContractStatus.APPROVED.value
        c.approved_by = actor_id
        c.approved_at = datetime.now(UTC)
        c.is_self_approved = is_self
        for v in c.versions:
            if v.version_number == c.current_version_number:
                v.status = "APPROVED"
            elif v.status == "APPROVED":
                v.status = "SUPERSEDED"
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_CONTRACT_APPROVED", target_entity="EmploymentContract", target_id=c.id,
            change_summary={"contract_number": c.contract_number, "version": c.current_version_number},
        )
        db.flush()
        return c

    # ------------------------------------------------------------------
    # Leave Policies, Calendars, Balances & Requests
    # ------------------------------------------------------------------
    @classmethod
    def create_holiday_calendar(cls, db: Session, *, organization_id: str, business_id: str, payload: HolidayCalendarIn) -> HolidayCalendar:
        if db.execute(select(HolidayCalendar.id).where(and_(HolidayCalendar.business_id == business_id, HolidayCalendar.code == payload.code, HolidayCalendar.year == payload.year))).scalar_one_or_none():
            raise HrConflictError("Holiday calendar already exists for this code and year.")
        hc = HolidayCalendar(
            organization_id=organization_id, business_id=business_id,
            code=payload.code, name=payload.name.strip(), country=payload.country,
            year=payload.year, holidays_json=payload.holidays,
        )
        db.add(hc)
        db.flush()
        return hc

    @classmethod
    def create_leave_type(cls, db: Session, *, organization_id: str, business_id: str, payload: LeaveTypeCreateIn) -> LeaveType:
        if db.execute(select(LeaveType.id).where(and_(LeaveType.business_id == business_id, LeaveType.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Leave type '{payload.code}' already exists.")
        lt = LeaveType(
            organization_id=organization_id, business_id=business_id,
            code=payload.code, name=payload.name.strip(),
            annual_entitlement_days=_q2(payload.annual_entitlement_days),
            accrual_method=payload.accrual_method.upper(),
            carry_forward_limit_days=_q2(payload.carry_forward_limit_days),
            is_paid=payload.is_paid, requires_hr_review=payload.requires_hr_review,
            allow_partial_day=payload.allow_partial_day,
            effective_from=payload.effective_from,
        )
        db.add(lt)
        db.flush()
        return lt

    @classmethod
    def init_leave_balance(cls, db: Session, *, organization_id: str, business_id: str, payload: LeaveBalanceInitIn) -> LeaveBalance:
        emp = cls._get_emp(db, business_id, payload.employee_id)
        lt = db.execute(select(LeaveType).where(and_(LeaveType.id == payload.leave_type_id, LeaveType.business_id == business_id))).scalar_one_or_none()
        if not lt:
            raise HrNotFoundError("Leave type not found.")
        bal = db.execute(
            select(LeaveBalance).where(
                and_(LeaveBalance.business_id == business_id, LeaveBalance.employee_id == emp.id, LeaveBalance.leave_type_id == lt.id, LeaveBalance.year == payload.year)
            )
        ).scalar_one_or_none()
        cf = min(_q2(payload.carried_forward_days), _q2(lt.carry_forward_limit_days)) if lt.carry_forward_limit_days > 0 else _q2(payload.carried_forward_days)
        ent = _q2(payload.entitled_days) if payload.entitled_days is not None else _q2(lt.annual_entitlement_days)
        if bal:
            bal.entitled_days = ent
            bal.carried_forward_days = cf
            bal.accrued_days = _q2(payload.accrued_days)
        else:
            bal = LeaveBalance(
                organization_id=organization_id, business_id=business_id,
                employee_id=emp.id, leave_type_id=lt.id, year=payload.year,
                entitled_days=ent, carried_forward_days=cf, accrued_days=_q2(payload.accrued_days),
            )
            db.add(bal)
        db.flush()
        return bal

    @classmethod
    def _get_or_init_balance(cls, db: Session, emp: Employee, lt: LeaveType, year: int) -> LeaveBalance:
        bal = db.execute(
            select(LeaveBalance).where(
                and_(LeaveBalance.business_id == emp.business_id, LeaveBalance.employee_id == emp.id, LeaveBalance.leave_type_id == lt.id, LeaveBalance.year == year)
            )
        ).scalar_one_or_none()
        if not bal:
            bal = LeaveBalance(
                organization_id=emp.organization_id, business_id=emp.business_id,
                employee_id=emp.id, leave_type_id=lt.id, year=year,
                entitled_days=_q2(lt.annual_entitlement_days),
            )
            db.add(bal)
            db.flush()
        return bal

    @classmethod
    def create_leave_request(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, emp: Employee, payload: LeaveRequestCreateIn,
    ) -> LeaveRequest:
        lt = db.execute(select(LeaveType).where(and_(LeaveType.id == payload.leave_type_id, LeaveType.business_id == business_id))).scalar_one_or_none()
        if not lt or not lt.is_active:
            raise HrNotFoundError("Active leave type not found.")
        if payload.is_partial_day and not lt.allow_partial_day:
            raise HrError(f"Leave type '{lt.code}' does not permit partial-day requests.")
        if db.execute(select(LeaveRequest.id).where(and_(LeaveRequest.business_id == business_id, LeaveRequest.request_number == payload.request_number))).scalar_one_or_none():
            raise HrConflictError(f"Leave request '{payload.request_number}' already exists.")
        # Prevent overlapping leave requests
        overlap = db.execute(
            select(LeaveRequest.id).where(
                and_(
                    LeaveRequest.business_id == business_id,
                    LeaveRequest.employee_id == emp.id,
                    LeaveRequest.status.in_(ACTIVE_LEAVE_OVERLAP_STATUSES),
                    LeaveRequest.start_date <= payload.end_date,
                    LeaveRequest.end_date >= payload.start_date,
                )
            )
        ).scalar_one_or_none()
        if overlap:
            raise HrError("Overlapping leave request already exists for this employee.")
        req_days = _q2(payload.requested_days)
        bal = cls._get_or_init_balance(db, emp, lt, payload.start_date.year)
        if lt.is_paid and bal.remaining_days < req_days:
            raise HrError(f"Insufficient leave balance: remaining {bal.remaining_days}, requested {req_days}.")
        lr = LeaveRequest(
            organization_id=organization_id, business_id=business_id,
            employee_id=emp.id, leave_type_id=lt.id,
            request_number=payload.request_number.strip(),
            start_date=payload.start_date, end_date=payload.end_date,
            requested_days=req_days, is_partial_day=payload.is_partial_day,
            partial_hours=_q2(payload.partial_hours) if payload.partial_hours is not None else None,
            employee_comment=payload.employee_comment, status=LeaveStatus.DRAFT.value,
            created_by=actor_id,
        )
        db.add(lr)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_LEAVE_CREATED", target_entity="LeaveRequest", target_id=lr.id,
            change_summary={"request_number": lr.request_number, "days": str(req_days)},
        )
        return lr

    @classmethod
    def transition_leave(
        cls, db: Session, *, business_id: str, leave_id: str, action: str,
        actor_id: str, actor_role: str, reason: str | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> LeaveRequest:
        lr = db.execute(select(LeaveRequest).where(and_(LeaveRequest.id == leave_id, LeaveRequest.business_id == business_id))).scalar_one_or_none()
        if not lr:
            raise HrNotFoundError("Leave request not found.")
        emp = cls._get_emp(db, business_id, lr.employee_id)
        lt = db.get(LeaveType, lr.leave_type_id)
        assert lt is not None
        bal = cls._get_or_init_balance(db, emp, lt, lr.start_date.year)
        days = _q2(lr.requested_days)
        now = datetime.now(UTC)

        if action == "submit":
            if lr.status != LeaveStatus.DRAFT.value:
                raise HrError(f"Only DRAFT leave requests can be submitted (got {lr.status}).")
            if lt.is_paid and bal.remaining_days < days:
                raise HrError(f"Insufficient leave balance: remaining {bal.remaining_days}, requested {days}.")
            lr.status = LeaveStatus.SUBMITTED.value
            bal.pending_days = _q2(bal.pending_days + days)
        elif action == "review":
            if lr.status != LeaveStatus.SUBMITTED.value:
                raise HrError(f"Only SUBMITTED leave requests can enter UNDER_REVIEW (got {lr.status}).")
            lr.status = LeaveStatus.UNDER_REVIEW.value
        elif action == "approve":
            if lr.status not in (LeaveStatus.SUBMITTED.value, LeaveStatus.UNDER_REVIEW.value):
                raise HrError(f"Leave request in '{lr.status}' cannot be approved.")
            is_hr = actor_role.lower() in ("owner", "admin")
            is_mgr = False
            if emp.manager_employee_id:
                mgr = db.get(Employee, emp.manager_employee_id)
                is_mgr = bool(mgr and mgr.user_id == actor_id)
            if _from_universal_engine:
                is_self, fully_approved = _universal_is_self_approved, True
                is_hr = True
            else:
                # Allow owner/admin OR employee's linked manager
                if not (is_hr or is_mgr):
                    raise HrForbiddenError("Only HR (owner/admin) or the assigned manager can approve leave.")
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                is_self, fully_approved, _apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=lr.organization_id,
                    module="HR", entity_type="LEAVE_REQUEST", entity_id=lr.id,
                    actor_id=actor_id, actor_role="admin" if is_mgr and not is_hr else actor_role,
                    record_created_by=lr.created_by, record_description=f"LeaveRequest {lr.request_number}",
                    target_entity="LeaveRequest",
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=HrError,
                )
            if is_mgr and not lr.manager_approved_by:
                lr.manager_approved_by = actor_id
                lr.manager_approved_at = now
            if is_hr:
                lr.hr_approved_by = actor_id
                lr.hr_approved_at = now
            if not fully_approved or (lt.requires_hr_review and not is_hr):
                lr.status = LeaveStatus.UNDER_REVIEW.value
            else:
                lr.status = LeaveStatus.APPROVED.value
                bal.pending_days = _q2(max(ZERO, bal.pending_days - days))
                bal.used_days = _q2(bal.used_days + days)
                lr.is_self_approved = is_self
        elif action == "reject":
            if lr.status not in (LeaveStatus.SUBMITTED.value, LeaveStatus.UNDER_REVIEW.value):
                raise HrError(f"Leave request in '{lr.status}' cannot be rejected.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="LEAVE_REQUEST", entity_id=lr.id,
                    action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=HrError,
                )
            lr.status = LeaveStatus.REJECTED.value
            lr.rejection_reason = (reason or "").strip()
            bal.pending_days = _q2(max(ZERO, bal.pending_days - days))
        elif action == "cancel":
            if lr.status in (LeaveStatus.REJECTED.value, LeaveStatus.CANCELLED.value, LeaveStatus.COMPLETED.value):
                raise HrError(f"Leave request in '{lr.status}' cannot be cancelled.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="LEAVE_REQUEST", entity_id=lr.id,
                    action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=HrError,
                )
            if lr.status in (LeaveStatus.SUBMITTED.value, LeaveStatus.UNDER_REVIEW.value):
                bal.pending_days = _q2(max(ZERO, bal.pending_days - days))
            elif lr.status == LeaveStatus.APPROVED.value:
                bal.used_days = _q2(max(ZERO, bal.used_days - days))
            lr.status = LeaveStatus.CANCELLED.value
            lr.cancellation_reason = (reason or "").strip()
        elif action == "complete":
            if lr.status != LeaveStatus.APPROVED.value:
                raise HrError("Only APPROVED leave requests can be completed.")
            lr.status = LeaveStatus.COMPLETED.value
        else:
            raise HrError(f"Unsupported leave action '{action}'.")

        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"HR_LEAVE_{action.upper()}", target_entity="LeaveRequest", target_id=lr.id,
            change_summary={"request_number": lr.request_number, "status": lr.status},
            rationale=reason,
        )
        db.flush()
        return lr

    # ------------------------------------------------------------------
    # Attendance & Corrections (preserves original record!)
    # ------------------------------------------------------------------
    @classmethod
    def record_attendance(cls, db: Session, *, organization_id: str, business_id: str, payload: AttendanceRecordIn) -> AttendanceRecord:
        emp = cls._get_emp(db, business_id, payload.employee_id)
        if db.execute(select(AttendanceRecord.id).where(and_(AttendanceRecord.business_id == business_id, AttendanceRecord.employee_id == emp.id, AttendanceRecord.work_date == payload.work_date))).scalar_one_or_none():
            raise HrConflictError("Attendance record already exists for this employee and date.")
        worked = _q2(payload.worked_hours) if payload.worked_hours is not None else Decimal("0.00")
        if payload.clock_in_at and payload.clock_out_at:
            if payload.clock_out_at < payload.clock_in_at:
                raise HrError("clock_out_at must be after clock_in_at.")
            secs = (payload.clock_out_at - payload.clock_in_at).total_seconds()
            worked = _q2(Decimal(str(secs)) / Decimal(3600))
        rec = AttendanceRecord(
            organization_id=organization_id, business_id=business_id,
            employee_id=emp.id, schedule_id=emp.work_schedule_id,
            work_date=payload.work_date, timezone=payload.timezone or emp.timezone or "UTC",
            clock_in_at=payload.clock_in_at, clock_out_at=payload.clock_out_at,
            worked_hours=worked, overtime_hours=_q2(payload.overtime_hours),
            status=payload.status.value, timesheet_ref=payload.timesheet_ref, notes=payload.notes,
        )
        db.add(rec)
        db.flush()
        return rec

    @classmethod
    def request_attendance_correction(
        cls, db: Session, *, organization_id: str, business_id: str,
        attendance_id: str, actor_id: str, payload: AttendanceCorrectionIn,
    ) -> AttendanceCorrection:
        rec = db.execute(select(AttendanceRecord).where(and_(AttendanceRecord.id == attendance_id, AttendanceRecord.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise HrNotFoundError("Attendance record not found.")
        corr = AttendanceCorrection(
            organization_id=organization_id, business_id=business_id,
            attendance_record_id=rec.id,
            orig_clock_in_at=rec.clock_in_at, orig_clock_out_at=rec.clock_out_at, orig_status=rec.status,
            new_clock_in_at=payload.new_clock_in_at, new_clock_out_at=payload.new_clock_out_at,
            new_status=payload.new_status.value, reason=payload.reason.strip(),
            status="PENDING", requested_by=actor_id,
        )
        rec.status = AttendanceStatus.CORRECTION_PENDING.value
        db.add(corr)
        db.flush()
        return corr

    @classmethod
    def review_attendance_correction(
        cls, db: Session, *, business_id: str, correction_id: str,
        approve: bool, actor_id: str, actor_role: str,
        _from_universal_engine: bool = False,
    ) -> AttendanceCorrection:
        corr = db.execute(select(AttendanceCorrection).where(and_(AttendanceCorrection.id == correction_id, AttendanceCorrection.business_id == business_id))).scalar_one_or_none()
        if not corr:
            raise HrNotFoundError("Attendance correction not found.")
        if corr.status != "PENDING":
            raise HrError("Correction already reviewed.")
        rec = db.get(AttendanceRecord, corr.attendance_record_id)
        assert rec is not None
        if approve:
            if _from_universal_engine:
                fully_approved, apv_id = True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                _, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=corr.organization_id,
                    module="HR", entity_type="ATTENDANCE_CORRECTION", entity_id=corr.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=corr.requested_by, record_description=f"AttendanceCorrection {corr.id}",
                    target_entity="AttendanceCorrection",
                    error_cls=HrError,
                )
            if not fully_approved:
                record_financial_audit_event(
                    db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                    event_category="HR_ATTENDANCE_STAGE_ADVANCED", target_entity="AttendanceCorrection",
                    target_id=corr.id, change_summary={"approval_instance_id": apv_id, "status": corr.status},
                )
                db.flush()
                return corr
            corr.status = "APPROVED"
            rec.clock_in_at = corr.new_clock_in_at if corr.new_clock_in_at is not None else rec.clock_in_at
            rec.clock_out_at = corr.new_clock_out_at if corr.new_clock_out_at is not None else rec.clock_out_at
            if rec.clock_in_at and rec.clock_out_at and rec.clock_out_at >= rec.clock_in_at:
                rec.worked_hours = _q2(Decimal(str((rec.clock_out_at - rec.clock_in_at).total_seconds())) / Decimal(3600))
            rec.status = corr.new_status
            rec.is_corrected = True
        else:
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="ATTENDANCE_CORRECTION", entity_id=corr.id,
                    action="reject", actor_id=actor_id, actor_role=actor_role, reason=corr.reason,
                    error_cls=HrError,
                )
            corr.status = "REJECTED"
            rec.status = corr.orig_status
        corr.reviewed_by = actor_id
        corr.reviewed_at = datetime.now(UTC)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_ATTENDANCE_CORRECTION_REVIEWED", target_entity="AttendanceCorrection", target_id=corr.id,
            change_summary={"decision": corr.status}, rationale=corr.reason,
        )
        db.flush()
        return corr

    # ------------------------------------------------------------------
    # Payroll Engine (Deterministic Decimal, Reproducible, Non-GL!)
    # ------------------------------------------------------------------
    @classmethod
    def create_payroll_period(cls, db: Session, *, organization_id: str, business_id: str, payload: PayrollPeriodCreateIn) -> PayrollPeriod:
        if db.execute(select(PayrollPeriod.id).where(and_(PayrollPeriod.business_id == business_id, PayrollPeriod.period_code == payload.period_code))).scalar_one_or_none():
            raise HrConflictError(f"Payroll period '{payload.period_code}' already exists.")
        pp = PayrollPeriod(
            organization_id=organization_id, business_id=business_id,
            period_code=payload.period_code, name=payload.name.strip(),
            start_date=payload.start_date, end_date=payload.end_date,
            pay_date=payload.pay_date, currency=payload.currency.upper(),
        )
        db.add(pp)
        db.flush()
        return pp

    @classmethod
    def create_payroll_component(cls, db: Session, *, organization_id: str, business_id: str, payload: PayrollComponentCreateIn) -> PayrollComponent:
        if db.execute(select(PayrollComponent.id).where(and_(PayrollComponent.business_id == business_id, PayrollComponent.code == payload.code))).scalar_one_or_none():
            raise HrConflictError(f"Payroll component '{payload.code}' already exists.")
        pc = PayrollComponent(
            organization_id=organization_id, business_id=business_id,
            code=payload.code, name=payload.name.strip(),
            component_type=payload.component_type.value, calc_method=payload.calc_method.value,
            default_value=_q4(payload.default_value), rule_version=payload.rule_version,
            policy_note=payload.policy_note,
        )
        db.add(pc)
        db.flush()
        return pc

    @classmethod
    def calculate_payroll_run(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: PayrollRunCreateIn,
    ) -> PayrollRun:
        pp = db.execute(select(PayrollPeriod).where(and_(PayrollPeriod.id == payload.payroll_period_id, PayrollPeriod.business_id == business_id))).scalar_one_or_none()
        if not pp:
            raise HrNotFoundError("Payroll period not found.")
        scope = payload.scope_key.strip().upper() or "ALL"
        if db.execute(select(PayrollRun.id).where(and_(PayrollRun.business_id == business_id, PayrollRun.run_number == payload.run_number))).scalar_one_or_none():
            raise HrConflictError(f"Payroll run '{payload.run_number}' already exists.")

        existing_runs = list(
            db.execute(
                select(PayrollRun)
                .where(and_(PayrollRun.business_id == business_id, PayrollRun.payroll_period_id == pp.id, PayrollRun.scope_key == scope))
                .order_by(desc(PayrollRun.run_version))
            ).scalars().all()
        )
        active_existing = next((r for r in existing_runs if r.status != PayrollRunStatus.SUPERSEDED.value), None)
        if active_existing and not payload.is_adjustment:
            raise HrConflictError(
                f"Active payroll run '{active_existing.run_number}' already exists for period {pp.period_code} ({scope}). "
                "Use is_adjustment=true to create a new versioned run while preserving the prior run."
            )
        next_ver = (existing_runs[0].run_version + 1) if existing_runs else 1
        supersedes_id = active_existing.id if active_existing else None
        if active_existing and payload.is_adjustment:
            active_existing.status = PayrollRunStatus.SUPERSEDED.value

        # Gather active employees with approved contracts matching currency
        emps = list(
            db.execute(
                select(Employee)
                .where(and_(Employee.business_id == business_id, Employee.status == EmploymentStatus.ACTIVE.value))
                .order_by(asc(Employee.employee_number))
            ).scalars().all()
        )
        components = list(
            db.execute(
                select(PayrollComponent)
                .where(and_(PayrollComponent.business_id == business_id, PayrollComponent.is_active.is_(True)))
                .order_by(asc(PayrollComponent.code))
            ).scalars().all()
        )
        ot_mult = _q4(payload.overtime_multiplier)
        rule_ver = components[0].rule_version if components else "v1"

        calc_inputs: list[dict[str, Any]] = []
        payslips: list[Payslip] = []
        tot_gross = tot_ded = tot_net = tot_ec = ZERO

        for emp in emps:
            contract = db.execute(
                select(EmploymentContract)
                .where(
                    and_(
                        EmploymentContract.business_id == business_id,
                        EmploymentContract.employee_id == emp.id,
                        EmploymentContract.status == ContractStatus.APPROVED.value,
                        EmploymentContract.currency == pp.currency,
                        EmploymentContract.start_date <= pp.end_date,
                        or_(EmploymentContract.end_date.is_(None), EmploymentContract.end_date >= pp.start_date),
                    )
                )
                .order_by(desc(EmploymentContract.start_date))
            ).scalars().first()
            if not contract:
                continue

            base = _q4(contract.base_salary)
            allow = _sum_comp_list(contract.allowances_json)
            ded = _sum_comp_list(contract.deductions_json)
            ec = _sum_comp_list(contract.employer_cost_json)

            # Overtime hours from AttendanceRecord in period
            ot_hrs = _q2(
                db.execute(
                    select(func.coalesce(func.sum(AttendanceRecord.overtime_hours), 0)).where(
                        and_(
                            AttendanceRecord.business_id == business_id,
                            AttendanceRecord.employee_id == emp.id,
                            AttendanceRecord.work_date >= pp.start_date,
                            AttendanceRecord.work_date <= pp.end_date,
                        )
                    )
                ).scalar_one()
            )
            monthly_hrs = (_q4(contract.weekly_hours) * Decimal(52) / Decimal(12))
            hourly_rate = (base / monthly_hrs).quantize(Q4, rounding=ROUND_HALF_UP) if monthly_hrs > 0 else ZERO
            ot_pay = _q4(_q4(ot_hrs) * hourly_rate * ot_mult)

            # Approved unpaid leave days overlapping period
            unpaid_days = ZERO
            unpaid_reqs = db.execute(
                select(LeaveRequest, LeaveType)
                .join(LeaveType, LeaveRequest.leave_type_id == LeaveType.id)
                .where(
                    and_(
                        LeaveRequest.business_id == business_id,
                        LeaveRequest.employee_id == emp.id,
                        LeaveType.is_paid.is_(False),
                        LeaveRequest.status.in_((LeaveStatus.APPROVED.value, LeaveStatus.COMPLETED.value)),
                        LeaveRequest.start_date <= pp.end_date,
                        LeaveRequest.end_date >= pp.start_date,
                    )
                )
            ).all()
            for req, _lt in unpaid_reqs:
                unpaid_days += _q2(req.requested_days)
            daily_rate = (base / Decimal(30)).quantize(Q4, rounding=ROUND_HALF_UP)
            unpaid_ded = _q4(_q4(unpaid_days) * daily_rate)

            comp_breakdown: list[dict[str, str]] = []
            for comp in components:
                amt = ZERO
                if comp.calc_method == CalcMethod.FIXED.value:
                    amt = _q4(comp.default_value)
                elif comp.calc_method == CalcMethod.PCT_OF_BASE.value:
                    amt = _q4(base * _q4(comp.default_value) / Decimal(100))
                elif comp.calc_method == CalcMethod.HOURLY_OVERTIME.value:
                    amt = _q4(_q4(ot_hrs) * _q4(comp.default_value))
                if comp.component_type == ComponentType.EARNING.value:
                    allow += amt
                elif comp.component_type == ComponentType.DEDUCTION.value:
                    ded += amt
                elif comp.component_type == ComponentType.EMPLOYER_COST.value:
                    ec += amt
                comp_breakdown.append({"code": comp.code, "type": comp.component_type, "amount": str(amt)})

            gross = _q4(max(ZERO, base + allow + ot_pay - unpaid_ded))
            net = _q4(gross - ded)
            emp_cost_tot = _q4(gross + ec)
            tot_gross += gross
            tot_ded += ded
            tot_net += net
            tot_ec += emp_cost_tot

            calc_inputs.append({
                "employee_id": emp.id,
                "contract_version": contract.current_version_number,
                "base_salary": str(base),
                "ot_hours": str(ot_hrs),
                "unpaid_days": str(_q2(unpaid_days)),
                "components": comp_breakdown,
            })
            payslips.append(
                Payslip(
                    organization_id=organization_id, business_id=business_id,
                    employee_id=emp.id,
                    payslip_number=f"PS-{payload.run_number}-{emp.employee_number}",
                    department_id=emp.department_id, cost_center=emp.cost_center,
                    currency=pp.currency, base_salary=base, allowances_total=_q4(allow),
                    overtime_hours=ot_hrs, overtime_pay=ot_pay,
                    unpaid_leave_days=_q2(unpaid_days), unpaid_leave_deduction=unpaid_ded,
                    gross_pay=gross, deductions_total=_q4(ded), net_pay=net,
                    employer_cost_total=emp_cost_tot,
                    breakdown_json={"daily_rate_basis": "30_days", "ot_multiplier": str(ot_mult), "components": comp_breakdown},
                    status=PayrollRunStatus.CALCULATED.value,
                )
            )

        snap_payload = {"period": pp.period_code, "scope": scope, "rule_version": rule_ver, "ot_multiplier": str(ot_mult), "inputs": calc_inputs}
        snap_hash = hashlib.sha256(json.dumps(snap_payload, sort_keys=True).encode("utf-8")).hexdigest()

        run = PayrollRun(
            organization_id=organization_id, business_id=business_id,
            payroll_period_id=pp.id, run_number=payload.run_number.strip(),
            scope_key=scope, run_version=next_ver, supersedes_run_id=supersedes_id,
            rule_version=rule_ver, currency=pp.currency,
            status=PayrollRunStatus.CALCULATED.value,
            total_gross=_q4(tot_gross), total_deductions=_q4(tot_ded),
            total_net=_q4(tot_net), total_employer_cost=_q4(tot_ec),
            employee_count=len(payslips), input_snapshot_hash=snap_hash,
            calculation_inputs_json=snap_payload,
            gl_posted=False, payment_executed=False,
            created_by=actor_id, notes=payload.notes,
        )
        run.payslips = payslips
        db.add(run)
        db.flush()
        # Audit omits monetary totals for privacy hygiene
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_PAYROLL_CALCULATED", target_entity="PayrollRun", target_id=run.id,
            change_summary={"run_number": run.run_number, "version": next_ver, "employee_count": len(payslips), "snapshot_hash": snap_hash, "gl_posted": False},
        )
        return run

    @classmethod
    def transition_payroll_run(
        cls, db: Session, *, business_id: str, run_id: str, action: str,
        actor_id: str, actor_role: str, payment_evidence_ref: str | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> PayrollRun:
        run = db.execute(select(PayrollRun).where(and_(PayrollRun.id == run_id, PayrollRun.business_id == business_id))).scalar_one_or_none()
        if not run:
            raise HrNotFoundError("Payroll run not found.")
        now = datetime.now(UTC)
        if action == "review":
            if run.status != PayrollRunStatus.CALCULATED.value:
                raise HrError(f"Only CALCULATED runs can be reviewed (got {run.status}).")
            run.status = PayrollRunStatus.REVIEWED.value
            run.reviewed_by = actor_id
            run.reviewed_at = now
        elif action == "approve":
            if run.status != PayrollRunStatus.REVIEWED.value:
                raise HrError(f"Payroll run must be REVIEWED before approval (got {run.status}).")
            if _from_universal_engine:
                is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=run.organization_id,
                    module="HR", entity_type="PAYROLL_RUN", entity_id=run.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=run.created_by, record_description=f"PayrollRun {run.run_number}",
                    target_entity="PayrollRun", amount=run.total_gross, currency=run.currency,
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=HrError,
                )
            if not fully_approved:
                record_financial_audit_event(
                    db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                    event_category="HR_PAYROLL_STAGE_ADVANCED", target_entity="PayrollRun",
                    target_id=run.id, change_summary={"approval_instance_id": apv_id, "status": run.status, "gl_posted": False, "payment_executed": False},
                )
                db.flush()
                return run
            run.status = PayrollRunStatus.APPROVED.value
            run.approved_by = actor_id
            run.approved_at = now
            run.is_self_approved = is_self
        elif action == "confirm-paid":
            if run.status != PayrollRunStatus.APPROVED.value:
                raise HrError("Only APPROVED payroll runs can record external payment evidence.")
            if actor_role.lower() != "owner":
                raise HrForbiddenError("Only organization owners can confirm external payroll payment evidence.")
            if not payment_evidence_ref or len(payment_evidence_ref.strip()) < 3:
                raise HrError("External payment evidence reference is required.")
            run.status = PayrollRunStatus.PAID_CONFIRMED.value
            run.payment_evidence_ref = payment_evidence_ref.strip()
            run.paid_confirmed_by = actor_id
            run.paid_confirmed_at = now
            # Strictly keep gl_posted=False & payment_executed=False (NEXUS executed zero bank payment)
            run.gl_posted = False
            run.payment_executed = False
        else:
            raise HrError(f"Unsupported payroll action '{action}'.")
        for ps in run.payslips:
            ps.status = run.status
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"HR_PAYROLL_{action.upper().replace('-', '_')}", target_entity="PayrollRun", target_id=run.id,
            change_summary={"run_number": run.run_number, "status": run.status, "gl_posted": False, "payment_executed": False},
        )
        db.flush()
        return run

    @classmethod
    def get_payroll_finance_summary(cls, db: Session, *, business_id: str, run_id: str) -> dict[str, Any]:
        """Draft unposted accounting preparation — ZERO GL entries created."""
        run = db.execute(select(PayrollRun).where(and_(PayrollRun.id == run_id, PayrollRun.business_id == business_id))).scalar_one_or_none()
        if not run:
            raise HrNotFoundError("Payroll run not found.")
        dept_map = {d.id: d for d in db.execute(select(Department).where(Department.business_id == business_id)).scalars()}
        alloc: dict[tuple[str, str], dict[str, Decimal]] = {}
        for ps in run.payslips:
            d_code = dept_map[ps.department_id].code if ps.department_id and ps.department_id in dept_map else "UNASSIGNED"
            cc = ps.cost_center or (dept_map[ps.department_id].cost_center if ps.department_id and ps.department_id in dept_map else None) or "DEFAULT"
            b = alloc.setdefault((d_code, cc), {"gross": ZERO, "deductions": ZERO, "net": ZERO, "employer_cost": ZERO})
            b["gross"] += _q4(ps.gross_pay)
            b["deductions"] += _q4(ps.deductions_total)
            b["net"] += _q4(ps.net_pay)
            b["employer_cost"] += _q4(ps.employer_cost_total)
        draft_lines = [
            {"account_role": "PAYROLL_EXPENSE", "debit": str(_q4(run.total_gross)), "credit": "0.0000"},
            {"account_role": "PAYROLL_LIABILITIES_DEDUCTIONS", "debit": "0.0000", "credit": str(_q4(run.total_deductions))},
            {"account_role": "SALARIES_PAYABLE_NET", "debit": "0.0000", "credit": str(_q4(run.total_net))},
        ]
        return {
            "payroll_run_id": run.id,
            "run_number": run.run_number,
            "status": run.status,
            "currency": run.currency,
            "gl_posted": False,
            "payment_executed": False,
            "allocations": [
                {
                    "department_code": d_code,
                    "cost_center": cc,
                    "gross_pay": str(_q4(v["gross"])),
                    "deductions_total": str(_q4(v["deductions"])),
                    "net_pay": str(_q4(v["net"])),
                    "employer_cost_total": str(_q4(v["employer_cost"])),
                }
                for (d_code, cc), v in sorted(alloc.items())
            ],
            "draft_journal_preview": {
                "posted": False,
                "balanced": _q4(run.total_gross) == _q4(run.total_deductions + run.total_net),
                "lines": draft_lines,
            },
            "note": "Read-only draft accounting preview. No JournalEntry or bank payment has been created.",
        }

    # ------------------------------------------------------------------
    # Secure Documents
    # ------------------------------------------------------------------
    @classmethod
    def save_document(
        cls, db: Session, *, organization_id: str, business_id: str,
        employee_id: str, entity_type: str, entity_id: str, category: str,
        filename: str, content_type: str, data: bytes, actor_id: str, actor_role: str,
    ) -> EmployeeDocument:
        emp = cls._get_emp(db, business_id, employee_id)
        if not data or len(data) > MAX_DOC_BYTES:
            raise HrError("Uploaded document must be non-empty and <= 15 MiB.")
        safe_orig = sanitize_filename(filename or "hr_doc.pdf")
        ext = Path(safe_orig).suffix.lower()
        if ext not in ALLOWED_DOC_EXTS:
            raise HrError(f"Unsupported file extension '{ext}'.")
        base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
        target_dir = (base / "tenants" / sanitize_filename(business_id) / "hr" / sanitize_filename(emp.id)).resolve()
        if not target_dir.is_relative_to(base):
            raise HrError("Invalid storage path.")
        target_dir.mkdir(parents=True, exist_ok=True)
        stored = f"{uuid4().hex}_{safe_orig}"
        fp = (target_dir / stored).resolve()
        if not fp.is_relative_to(target_dir):
            raise HrError("Path traversal detected.")
        fp.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        doc = EmployeeDocument(
            organization_id=organization_id, business_id=business_id, employee_id=emp.id,
            entity_type=entity_type.upper(), entity_id=entity_id, category=category.upper(),
            original_filename=safe_orig, stored_filename=stored,
            storage_key=str(fp.relative_to(base)).replace("\\", "/"),
            content_type=(content_type or "application/octet-stream")[:128],
            size_bytes=len(data), sha256_hash=digest, is_restricted=True,
            uploaded_by=actor_id, created_at=datetime.now(UTC),
        )
        db.add(doc)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="HR_DOCUMENT_UPLOADED", target_entity="EmployeeDocument", target_id=doc.id,
            change_summary={"category": doc.category, "size_bytes": doc.size_bytes},
        )
        return doc

    # ------------------------------------------------------------------
    # Privacy-Aware BI Summary (aggregated only!)
    # ------------------------------------------------------------------
    @staticmethod
    def is_payroll_privileged_role(role: str | None) -> bool:
        """Only owner/admin roles may access aggregated payroll BI (fail-closed)."""
        return bool(role and role.strip().lower() in ("owner", "admin"))

    @classmethod
    def get_bi_summary(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_role: str | None = None,
        as_of_date: date | None = None,
    ) -> HrBiSummaryOut:
        ref = as_of_date or datetime.now(UTC).date()
        yr_start = date(ref.year, 1, 1)
        is_payroll_allowed = cls.is_payroll_privileged_role(actor_role)
        emps = list(db.execute(select(Employee).where(Employee.business_id == business_id)).scalars().all())
        dept_map = {d.id: d for d in db.execute(select(Department).where(Department.business_id == business_id)).scalars()}

        by_status: dict[str, int] = {}
        by_dept: dict[str, int] = {}
        hires_ytd = term_ytd = 0
        for e in emps:
            by_status[e.status] = by_status.get(e.status, 0) + 1
            d_label = dept_map[e.department_id].name if e.department_id and e.department_id in dept_map else "Unassigned"
            if e.status == EmploymentStatus.ACTIVE.value:
                by_dept[d_label] = by_dept.get(d_label, 0) + 1
            if yr_start <= e.hire_date <= ref:
                hires_ytd += 1
            if e.termination_date and yr_start <= e.termination_date <= ref:
                term_ytd += 1

        bals = list(db.execute(select(LeaveBalance).where(and_(LeaveBalance.business_id == business_id, LeaveBalance.year == ref.year))).scalars().all())
        l_used = sum((_q2(b.used_days) for b in bals), ZERO)
        l_pend = sum((_q2(b.pending_days) for b in bals), ZERO)
        l_rem = sum((b.remaining_days for b in bals), ZERO)

        atts = list(db.execute(select(AttendanceRecord).where(and_(AttendanceRecord.business_id == business_id, AttendanceRecord.work_date >= yr_start, AttendanceRecord.work_date <= ref))).scalars().all())
        abs_cnt = sum(1 for a in atts if a.status == AttendanceStatus.ABSENT.value)
        ot_tot = sum((_q2(a.overtime_hours) for a in atts), ZERO)

        payroll_by_period: list[dict[str, Any]] = []
        payroll_by_department: list[dict[str, Any]] = []
        if is_payroll_allowed:
            runs = list(db.execute(select(PayrollRun).where(and_(PayrollRun.business_id == business_id, PayrollRun.status != PayrollRunStatus.SUPERSEDED.value)).order_by(desc(PayrollRun.created_at))).scalars().all())
            periods = {p.id: p.period_code for p in db.execute(select(PayrollPeriod).where(PayrollPeriod.business_id == business_id)).scalars()}
            pay_by_dept: dict[tuple[str, str], Decimal] = {}
            for r in runs:
                for ps in r.payslips:
                    d_label = dept_map[ps.department_id].name if ps.department_id and ps.department_id in dept_map else "Unassigned"
                    pay_by_dept[(d_label, ps.currency)] = pay_by_dept.get((d_label, ps.currency), ZERO) + _q4(ps.gross_pay)
            payroll_by_period = [
                {
                    "period_code": periods.get(r.payroll_period_id, r.payroll_period_id),
                    "run_number": r.run_number,
                    "status": r.status,
                    "currency": r.currency,
                    "employee_count": r.employee_count,
                    "total_gross": str(_q4(r.total_gross)),
                    "total_net": str(_q4(r.total_net)),
                    "total_employer_cost": str(_q4(r.total_employer_cost)),
                    "gl_posted": r.gl_posted,
                    "payment_executed": r.payment_executed,
                }
                for r in runs
            ]
            payroll_by_department = [
                {"department": d, "currency": c, "total_gross": str(_q4(v))}
                for (d, c), v in sorted(pay_by_dept.items())
            ]

        return HrBiSummaryOut(
            business_id=business_id,
            as_of_date=ref,
            headcount_total=len(emps),
            headcount_by_status=by_status,
            headcount_by_department=[{"department": k, "active_headcount": v} for k, v in sorted(by_dept.items())],
            new_hires_ytd=hires_ytd,
            terminations_ytd=term_ytd,
            leave_days_used=str(_q2(l_used)),
            leave_days_pending=str(_q2(l_pend)),
            leave_days_remaining=str(_q2(l_rem)),
            attendance_days_total=len(atts),
            absence_days_total=abs_cnt,
            overtime_hours_total=str(_q2(ot_tot)),
            payroll_by_period=payroll_by_period,
            payroll_by_department=payroll_by_department,
            payroll_restricted=not is_payroll_allowed,
        )
