"""Pydantic v2 schemas for WP-44 HR, Employee Management, Leave, Attendance & Payroll."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.hr import (
    AttendanceStatus,
    CalcMethod,
    ComponentType,
    ContractType,
    EmploymentStatus,
    EmploymentType,
)


def _norm_cur(v: str) -> str:
    c = v.strip().upper()
    if len(c) != 3 or not c.isalpha():
        raise ValueError("Currency must be a 3-letter ISO code.")
    return c


def _norm_code(v: str) -> str:
    c = v.strip().upper()
    if not c:
        raise ValueError("Code must not be blank.")
    return c


class DepartmentCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    parent_department_id: str | None = None
    manager_employee_id: str | None = None
    cost_center: str | None = Field(default=None, max_length=64)

    _code = field_validator("code")(_norm_code)


class TeamCreateIn(BaseModel):
    department_id: str
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    lead_employee_id: str | None = None

    _code = field_validator("code")(_norm_code)


class PositionCreateIn(BaseModel):
    department_id: str | None = None
    code: str = Field(..., min_length=1, max_length=32)
    title: str = Field(..., min_length=1, max_length=128)
    employment_category: str = Field(default="GENERAL", max_length=64)
    grade: str | None = Field(default=None, max_length=32)

    _code = field_validator("code")(_norm_code)


class WorkLocationCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    city: str | None = Field(default=None, max_length=64)
    timezone: str = Field(default="UTC", max_length=64)
    address: str | None = None

    _code = field_validator("code")(_norm_code)


class WorkScheduleCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    timezone: str = Field(default="UTC", max_length=64)
    weekly_hours: Decimal = Field(default=Decimal("40.00"), gt=0)
    working_days: list[str] = Field(default_factory=lambda: ["MON", "TUE", "WED", "THU", "FRI"])
    start_time: str = Field(default="09:00", max_length=8)
    end_time: str = Field(default="17:00", max_length=8)
    grace_late_minutes: int = Field(default=10, ge=0)

    _code = field_validator("code")(_norm_code)


class EmployeeCreateIn(BaseModel):
    employee_number: str = Field(..., min_length=1, max_length=32)
    user_id: str | None = None
    external_reference: str | None = Field(default=None, max_length=64)
    legal_name: str = Field(..., min_length=1, max_length=160)
    preferred_name: str | None = Field(default=None, max_length=128)
    work_email: str | None = Field(default=None, max_length=255)
    work_phone: str | None = Field(default=None, max_length=64)
    personal_email: str | None = Field(default=None, max_length=255)
    personal_phone: str | None = Field(default=None, max_length=64)
    address: str | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=128)
    emergency_contact_relation: str | None = Field(default=None, max_length=64)
    emergency_contact_phone: str | None = Field(default=None, max_length=64)
    national_id: str | None = Field(default=None, max_length=64)
    department_id: str | None = None
    team_id: str | None = None
    position_id: str | None = None
    job_title: str | None = Field(default=None, max_length=128)
    manager_employee_id: str | None = None
    work_location_id: str | None = None
    work_schedule_id: str | None = None
    cost_center: str | None = Field(default=None, max_length=64)
    employment_type: EmploymentType = EmploymentType.FULL_TIME
    employment_category: str = Field(default="GENERAL", max_length=64)
    contract_type: ContractType = ContractType.PERMANENT
    hire_date: date
    country: str | None = Field(default=None, max_length=64)
    timezone: str = Field(default="UTC", max_length=64)
    notes: str | None = None

    _num = field_validator("employee_number")(_norm_code)


class EmployeeUpdateIn(BaseModel):
    preferred_name: str | None = None
    work_email: str | None = None
    work_phone: str | None = None
    personal_email: str | None = None
    personal_phone: str | None = None
    address: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_relation: str | None = None
    emergency_contact_phone: str | None = None
    department_id: str | None = None
    team_id: str | None = None
    position_id: str | None = None
    job_title: str | None = None
    manager_employee_id: str | None = None
    work_location_id: str | None = None
    work_schedule_id: str | None = None
    cost_center: str | None = None
    status: EmploymentStatus | None = None
    termination_date: date | None = None
    effective_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)
    notes: str | None = None


class SelfContactUpdateIn(BaseModel):
    personal_email: str | None = Field(default=None, max_length=255)
    personal_phone: str | None = Field(default=None, max_length=64)
    address: str | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=128)
    emergency_contact_relation: str | None = Field(default=None, max_length=64)
    emergency_contact_phone: str | None = Field(default=None, max_length=64)


class CompItemIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=80)
    amount: Decimal = Field(..., ge=0)


class ContractCreateIn(BaseModel):
    employee_id: str
    contract_number: str = Field(..., min_length=1, max_length=64)
    contract_type: ContractType = ContractType.PERMANENT
    start_date: date
    end_date: date | None = None
    weekly_hours: Decimal = Field(default=Decimal("40.00"), gt=0)
    base_salary: Decimal = Field(..., ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    pay_frequency: str = Field(default="MONTHLY", max_length=16)
    allowances: list[CompItemIn] = Field(default_factory=list)
    deductions: list[CompItemIn] = Field(default_factory=list)
    employer_costs: list[CompItemIn] = Field(default_factory=list)
    notes: str | None = None

    _cur = field_validator("currency")(_norm_cur)

    @model_validator(mode="after")
    def check_dates(self) -> ContractCreateIn:
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        return self


class ContractAmendIn(BaseModel):
    effective_date: date
    base_salary: Decimal | None = Field(default=None, ge=0)
    end_date: date | None = None
    weekly_hours: Decimal | None = Field(default=None, gt=0)
    allowances: list[CompItemIn] | None = None
    deductions: list[CompItemIn] | None = None
    employer_costs: list[CompItemIn] | None = None
    change_reason: str = Field(..., min_length=3, max_length=500)


class HolidayCalendarIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    country: str | None = None
    year: int = Field(..., ge=2000, le=2100)
    holidays: list[dict[str, str]] = Field(default_factory=list)

    _code = field_validator("code")(_norm_code)


class LeaveTypeCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    annual_entitlement_days: Decimal = Field(default=Decimal(0), ge=0)
    accrual_method: str = Field(default="ANNUAL_UPFRONT", max_length=24)
    carry_forward_limit_days: Decimal = Field(default=Decimal(0), ge=0)
    is_paid: bool = True
    requires_hr_review: bool = False
    allow_partial_day: bool = True
    effective_from: date

    _code = field_validator("code")(_norm_code)


class LeaveBalanceInitIn(BaseModel):
    employee_id: str
    leave_type_id: str
    year: int = Field(..., ge=2000, le=2100)
    entitled_days: Decimal | None = Field(default=None, ge=0)
    carried_forward_days: Decimal = Field(default=Decimal(0), ge=0)
    accrued_days: Decimal = Field(default=Decimal(0), ge=0)


class LeaveRequestCreateIn(BaseModel):
    employee_id: str | None = None
    leave_type_id: str
    request_number: str = Field(..., min_length=1, max_length=64)
    start_date: date
    end_date: date
    requested_days: Decimal = Field(..., gt=0)
    is_partial_day: bool = False
    partial_hours: Decimal | None = Field(default=None, gt=0)
    employee_comment: str | None = None

    @model_validator(mode="after")
    def check_dates(self) -> LeaveRequestCreateIn:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        return self


class AttendanceRecordIn(BaseModel):
    employee_id: str
    work_date: date
    timezone: str = Field(default="UTC", max_length=64)
    clock_in_at: datetime | None = None
    clock_out_at: datetime | None = None
    worked_hours: Decimal | None = Field(default=None, ge=0)
    overtime_hours: Decimal = Field(default=Decimal(0), ge=0)
    status: AttendanceStatus = AttendanceStatus.PRESENT
    timesheet_ref: str | None = Field(default=None, max_length=64)
    notes: str | None = None


class AttendanceCorrectionIn(BaseModel):
    new_clock_in_at: datetime | None = None
    new_clock_out_at: datetime | None = None
    new_status: AttendanceStatus
    reason: str = Field(..., min_length=3, max_length=500)


class PayrollPeriodCreateIn(BaseModel):
    period_code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=80)
    start_date: date
    end_date: date
    pay_date: date
    currency: str = Field(default="AED", min_length=3, max_length=3)

    _code = field_validator("period_code")(_norm_code)
    _cur = field_validator("currency")(_norm_cur)

    @model_validator(mode="after")
    def check_dates(self) -> PayrollPeriodCreateIn:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        return self


class PayrollComponentCreateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=128)
    component_type: ComponentType
    calc_method: CalcMethod = CalcMethod.FIXED
    default_value: Decimal = Field(..., ge=0)
    rule_version: str = Field(default="v1", max_length=24)
    policy_note: str | None = Field(default=None, max_length=255)

    _code = field_validator("code")(_norm_code)


class PayrollRunCreateIn(BaseModel):
    payroll_period_id: str
    run_number: str = Field(..., min_length=1, max_length=64)
    scope_key: str = Field(default="ALL", max_length=64)
    overtime_multiplier: Decimal = Field(default=Decimal("1.00"), ge=0)
    is_adjustment: bool = False
    notes: str | None = None


class PaymentEvidenceIn(BaseModel):
    payment_evidence_ref: str = Field(..., min_length=3, max_length=128)


class ApprovalIn(BaseModel):
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class HrBiSummaryOut(BaseModel):
    business_id: str
    as_of_date: date
    headcount_total: int
    headcount_by_status: dict[str, int]
    headcount_by_department: list[dict[str, Any]]
    new_hires_ytd: int
    terminations_ytd: int
    leave_days_used: str
    leave_days_pending: str
    leave_days_remaining: str
    attendance_days_total: int
    absence_days_total: int
    overtime_hours_total: str
    payroll_by_period: list[dict[str, Any]]
    payroll_by_department: list[dict[str, Any]]
    payroll_restricted: bool = False
    note: str = (
        "Privacy-aware aggregated HR & payroll BI only. Individual compensation, emergency contacts, "
        "and payslip details are excluded. Payroll remains non-GL (gl_posted=false, payment_executed=false)."
    )
