"""WP-44: Universal multi-tenant HR, Employee, Leave, Attendance & Payroll ORM models.

Strictly separated from live GL postings and payments:
- `PayrollRun.gl_posted` stays `False` and `PayrollRun.payment_executed` stays `False`.
- No hardcoded country tax/social or statutory leave rules — all policies are
  explicit and tenant-configurable.
- Ordinary directory serialization excludes compensation, emergency contacts, and
  national IDs.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

ZERO = Decimal("0.0000")
ZERO_2 = Decimal("0.00")


class EmploymentStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    SUSPENDED = "SUSPENDED"
    TERMINATED = "TERMINATED"


class EmploymentType(str, Enum):
    FULL_TIME = "FULL_TIME"
    PART_TIME = "PART_TIME"
    CONTRACT = "CONTRACT"
    INTERN = "INTERN"


class ContractType(str, Enum):
    PERMANENT = "PERMANENT"
    FIXED_TERM = "FIXED_TERM"
    PROBATION = "PROBATION"
    CONSULTANT = "CONSULTANT"


class ContractStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    EXPIRED = "EXPIRED"
    TERMINATED = "TERMINATED"
    SUPERSEDED = "SUPERSEDED"


class LeaveStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class AttendanceStatus(str, Enum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    LATE = "LATE"
    LEAVE = "LEAVE"
    HOLIDAY = "HOLIDAY"
    CORRECTION_PENDING = "CORRECTION_PENDING"


class PayrollPeriodStatus(str, Enum):
    OPEN = "OPEN"
    PROCESSING = "PROCESSING"
    CLOSED = "CLOSED"


class PayrollRunStatus(str, Enum):
    CALCULATED = "CALCULATED"
    REVIEWED = "REVIEWED"
    APPROVED = "APPROVED"
    PAID_CONFIRMED = "PAID_CONFIRMED"
    SUPERSEDED = "SUPERSEDED"


class ComponentType(str, Enum):
    EARNING = "EARNING"
    DEDUCTION = "DEDUCTION"
    EMPLOYER_COST = "EMPLOYER_COST"


class CalcMethod(str, Enum):
    FIXED = "FIXED"
    PCT_OF_BASE = "PCT_OF_BASE"
    HOURLY_OVERTIME = "HOURLY_OVERTIME"


class Department(Base, TimestampMixin):
    __tablename__ = "hr_departments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    parent_department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True)
    manager_employee_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (UniqueConstraint("business_id", "code", name="uq_hr_dept_biz_code"),)


class Team(Base, TimestampMixin):
    __tablename__ = "hr_teams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    lead_employee_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (UniqueConstraint("business_id", "code", name="uq_hr_team_biz_code"),)


class Position(Base, TimestampMixin):
    __tablename__ = "hr_positions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    employment_category: Mapped[str] = mapped_column(String(64), nullable=False, default="GENERAL")
    grade: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (UniqueConstraint("business_id", "code", name="uq_hr_pos_biz_code"),)


class WorkLocation(Base, TimestampMixin):
    __tablename__ = "hr_work_locations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    city: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (UniqueConstraint("business_id", "code", name="uq_hr_loc_biz_code"),)


class WorkSchedule(Base, TimestampMixin):
    __tablename__ = "hr_work_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    weekly_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("40.00"))
    working_days_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=lambda: ["MON", "TUE", "WED", "THU", "FRI"])
    start_time: Mapped[str] = mapped_column(String(8), nullable=False, default="09:00")
    end_time: Mapped[str] = mapped_column(String(8), nullable=False, default="17:00")
    grace_late_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_hr_sched_biz_code"),
        CheckConstraint("weekly_hours > 0", name="chk_hr_sched_hours_pos"),
        CheckConstraint("grace_late_minutes >= 0", name="chk_hr_sched_grace_non_neg"),
    )


class Employee(Base, TimestampMixin):
    __tablename__ = "hr_employees"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_number: Mapped[str] = mapped_column(String(32), nullable=False)
    external_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    legal_name: Mapped[str] = mapped_column(String(160), nullable=False)
    preferred_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    work_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    work_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Sensitive personal details — restricted to HR/owner/admin or self-service!
    personal_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    personal_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    emergency_contact_relation: Mapped[str | None] = mapped_column(String(64), nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    national_id_masked: Mapped[str | None] = mapped_column(String(48), nullable=True)
    # Structure & role
    department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True, index=True)
    team_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_teams.id", ondelete="SET NULL"), nullable=True)
    position_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_positions.id", ondelete="SET NULL"), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(128), nullable=True)
    manager_employee_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True, index=True)
    work_location_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_work_locations.id", ondelete="SET NULL"), nullable=True)
    work_schedule_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_work_schedules.id", ondelete="SET NULL"), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    employment_type: Mapped[str] = mapped_column(String(24), nullable=False, default=EmploymentType.FULL_TIME.value)
    employment_category: Mapped[str] = mapped_column(String(64), nullable=False, default="GENERAL")
    contract_type: Mapped[str] = mapped_column(String(24), nullable=False, default=ContractType.PERMANENT.value)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=EmploymentStatus.ACTIVE.value, index=True)
    hire_date: Mapped[date] = mapped_column(Date, nullable=False)
    termination_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "employee_number", name="uq_hr_emp_biz_num"),
        CheckConstraint("termination_date IS NULL OR termination_date >= hire_date", name="chk_hr_emp_dates"),
        Index("ix_hr_emp_biz_status", "business_id", "status"),
    )


class EmployeeHistoryEvent(Base):
    __tablename__ = "hr_employee_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    change_type: Mapped[str] = mapped_column(String(48), nullable=False)
    previous_value_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    new_value_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    changed_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployeeDocument(Base):
    __tablename__ = "hr_employee_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, default="EMPLOYEE")
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, default="GENERAL")
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_restricted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (CheckConstraint("size_bytes >= 0", name="chk_hr_doc_size_non_neg"),)


class EmploymentContract(Base, TimestampMixin):
    __tablename__ = "hr_employment_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_type: Mapped[str] = mapped_column(String(24), nullable=False, default=ContractType.PERMANENT.value)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    weekly_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("40.00"))
    base_salary: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    pay_frequency: Mapped[str] = mapped_column(String(16), nullable=False, default="MONTHLY")
    allowances_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    deductions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    employer_cost_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=ContractStatus.DRAFT.value, index=True)
    current_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    versions: Mapped[list[ContractVersion]] = relationship(
        "ContractVersion", back_populates="contract", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "contract_number", name="uq_hr_contract_biz_num"),
        CheckConstraint("base_salary >= 0", name="chk_hr_contract_salary_non_neg"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="chk_hr_contract_dates"),
    )


class ContractVersion(Base):
    __tablename__ = "hr_contract_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    contract_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employment_contracts.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    base_salary: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    change_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    contract: Mapped[EmploymentContract] = relationship("EmploymentContract", back_populates="versions")

    __table_args__ = (UniqueConstraint("contract_id", "version_number", name="uq_hr_contract_ver_num"),)


class HolidayCalendar(Base, TimestampMixin):
    __tablename__ = "hr_holiday_calendars"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    holidays_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)

    __table_args__ = (UniqueConstraint("business_id", "code", "year", name="uq_hr_hol_cal_biz_code_yr"),)


class LeaveType(Base, TimestampMixin):
    __tablename__ = "hr_leave_types"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    annual_entitlement_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    accrual_method: Mapped[str] = mapped_column(String(24), nullable=False, default="ANNUAL_UPFRONT")
    carry_forward_limit_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    requires_hr_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    allow_partial_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_hr_leave_type_biz_code"),
        CheckConstraint("annual_entitlement_days >= 0", name="chk_hr_lt_ent_non_neg"),
        CheckConstraint("carry_forward_limit_days >= 0", name="chk_hr_lt_cf_non_neg"),
    )


class LeaveBalance(Base, TimestampMixin):
    __tablename__ = "hr_leave_balances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True)
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_leave_types.id", ondelete="CASCADE"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    entitled_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    carried_forward_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    accrued_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    used_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    pending_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)

    @property
    def remaining_days(self) -> Decimal:
        return (
            Decimal(str(self.entitled_days))
            + Decimal(str(self.carried_forward_days))
            + Decimal(str(self.accrued_days))
            - Decimal(str(self.used_days))
            - Decimal(str(self.pending_days))
        ).quantize(Decimal("0.01"))

    __table_args__ = (
        UniqueConstraint("business_id", "employee_id", "leave_type_id", "year", name="uq_hr_leave_bal_emp_type_yr"),
        CheckConstraint("used_days >= 0", name="chk_hr_lbal_used_non_neg"),
        CheckConstraint("pending_days >= 0", name="chk_hr_lbal_pend_non_neg"),
    )


class LeaveRequest(Base, TimestampMixin):
    __tablename__ = "hr_leave_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True)
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_leave_types.id", ondelete="RESTRICT"), nullable=False, index=True)
    request_number: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    requested_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    is_partial_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    partial_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    employee_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=LeaveStatus.DRAFT.value, index=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manager_approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manager_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hr_approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hr_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    __table_args__ = (
        UniqueConstraint("business_id", "request_number", name="uq_hr_leave_req_biz_num"),
        CheckConstraint("end_date >= start_date", name="chk_hr_lreq_dates"),
        CheckConstraint("requested_days > 0", name="chk_hr_lreq_days_pos"),
    )


class AttendanceRecord(Base, TimestampMixin):
    __tablename__ = "hr_attendance_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False, index=True)
    schedule_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_work_schedules.id", ondelete="SET NULL"), nullable=True)
    work_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    clock_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    worked_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    late_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    early_departure_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overtime_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=AttendanceStatus.PRESENT.value)
    timesheet_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_corrected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "employee_id", "work_date", name="uq_hr_att_emp_date"),
        CheckConstraint("worked_hours >= 0", name="chk_hr_att_worked_non_neg"),
        CheckConstraint("overtime_hours >= 0", name="chk_hr_att_ot_non_neg"),
    )


class AttendanceCorrection(Base, TimestampMixin):
    __tablename__ = "hr_attendance_corrections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    attendance_record_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_attendance_records.id", ondelete="CASCADE"), nullable=False, index=True)
    orig_clock_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    orig_clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    orig_status: Mapped[str] = mapped_column(String(24), nullable=False)
    new_clock_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    new_clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    requested_by: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PayrollPeriod(Base, TimestampMixin):
    __tablename__ = "hr_payroll_periods"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    period_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    pay_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=PayrollPeriodStatus.OPEN.value)

    __table_args__ = (
        UniqueConstraint("business_id", "period_code", name="uq_hr_pay_period_biz_code"),
        CheckConstraint("end_date >= start_date", name="chk_hr_pp_dates"),
    )


class PayrollComponent(Base, TimestampMixin):
    __tablename__ = "hr_payroll_components"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    component_type: Mapped[str] = mapped_column(String(24), nullable=False)
    calc_method: Mapped[str] = mapped_column(String(24), nullable=False, default=CalcMethod.FIXED.value)
    default_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    rule_version: Mapped[str] = mapped_column(String(24), nullable=False, default="v1")
    policy_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_hr_pay_comp_biz_code"),
        CheckConstraint("default_value >= 0", name="chk_hr_pc_val_non_neg"),
    )


class PayrollRun(Base, TimestampMixin):
    __tablename__ = "hr_payroll_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    payroll_period_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_payroll_periods.id", ondelete="RESTRICT"), nullable=False, index=True)
    run_number: Mapped[str] = mapped_column(String(64), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False, default="ALL")
    run_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    supersedes_run_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_payroll_runs.id", ondelete="SET NULL"), nullable=True)
    rule_version: Mapped[str] = mapped_column(String(24), nullable=False, default="v1")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=PayrollRunStatus.CALCULATED.value, index=True)
    total_gross: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    total_deductions: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    total_net: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    total_employer_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    employee_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    calculation_inputs_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    # Explicit posting & payment safety flags — ALWAYS False in WP-44!
    gl_posted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    payment_executed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    payment_evidence_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    paid_confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    paid_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    payslips: Mapped[list[Payslip]] = relationship("Payslip", back_populates="payroll_run", cascade="all, delete-orphan", lazy="selectin")

    __table_args__ = (
        UniqueConstraint("business_id", "run_number", name="uq_hr_pay_run_biz_num"),
        UniqueConstraint("business_id", "payroll_period_id", "scope_key", "run_version", name="uq_hr_pay_run_period_scope_ver"),
        CheckConstraint("total_gross >= 0", name="chk_hr_pr_gross_non_neg"),
        CheckConstraint("total_deductions >= 0", name="chk_hr_pr_ded_non_neg"),
    )


class Payslip(Base, TimestampMixin):
    __tablename__ = "hr_payslips"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    payroll_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_payroll_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    payslip_number: Mapped[str] = mapped_column(String(64), nullable=False)
    department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    base_salary: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    allowances_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    overtime_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    overtime_pay: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    unpaid_leave_days: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    unpaid_leave_deduction: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    gross_pay: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    deductions_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    net_pay: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    employer_cost_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO)
    breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=PayrollRunStatus.CALCULATED.value)

    payroll_run: Mapped[PayrollRun] = relationship("PayrollRun", back_populates="payslips")

    __table_args__ = (
        UniqueConstraint("business_id", "payslip_number", name="uq_hr_payslip_biz_num"),
        UniqueConstraint("payroll_run_id", "employee_id", name="uq_hr_payslip_run_emp"),
    )
