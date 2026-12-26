"""Pydantic v2 schemas for WP-45 Projects, Tasks, Timesheets & Project Cost Management."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.projects import (
    CostCategory,
    CostStage,
    MilestoneStatus,
    ProjectClassification,
    ProjectPriority,
    TaskStatus,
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


class ProjectCreateIn(BaseModel):
    project_code: str = Field(..., min_length=1, max_length=48)
    name: str = Field(..., min_length=1, max_length=160)
    description: str | None = None
    objectives: str | None = None
    customer_id: str | None = None
    contract_id: str | None = None
    project_manager_employee_id: str | None = None
    department_id: str | None = None
    team_id: str | None = None
    cost_center: str | None = Field(default=None, max_length=64)
    classification: ProjectClassification = ProjectClassification.INTERNAL
    priority: ProjectPriority = ProjectPriority.MEDIUM
    planned_start_date: date
    planned_end_date: date
    budget_amount: Decimal = Field(default=Decimal(0), ge=0)
    budget_warning_pct: Decimal = Field(default=Decimal("80.00"), gt=0, le=100)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    is_restricted: bool = False

    _code = field_validator("project_code")(_norm_code)
    _cur = field_validator("currency")(_norm_cur)

    @model_validator(mode="after")
    def check_dates(self) -> ProjectCreateIn:
        if self.planned_end_date < self.planned_start_date:
            raise ValueError("planned_end_date must be on or after planned_start_date.")
        return self


class ProjectFromContractIn(BaseModel):
    project_code: str = Field(..., min_length=1, max_length=48)
    name: str | None = Field(default=None, max_length=160)
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    budget_amount: Decimal = Field(default=Decimal(0), ge=0)
    department_id: str | None = None
    project_manager_employee_id: str | None = None
    cost_center: str | None = Field(default=None, max_length=64)

    _code = field_validator("project_code")(_norm_code)


class ProjectUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    objectives: str | None = None
    priority: ProjectPriority | None = None
    planned_end_date: date | None = None
    project_manager_employee_id: str | None = None
    department_id: str | None = None
    cost_center: str | None = None
    budget_warning_pct: Decimal | None = Field(default=None, gt=0, le=100)
    is_restricted: bool | None = None


class BudgetRevisionIn(BaseModel):
    new_budget: Decimal = Field(..., ge=0)
    reason: str = Field(..., min_length=3, max_length=500)


class MilestoneCreateIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    description: str | None = None
    due_date: date
    contract_milestone_ref: str | None = None


class MilestoneStatusIn(BaseModel):
    status: MilestoneStatus


class TaskCreateIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    milestone_id: str | None = None
    owner_employee_id: str | None = None
    assigned_employee_id: str | None = None
    priority: ProjectPriority = ProjectPriority.MEDIUM
    start_date: date | None = None
    due_date: date | None = None
    estimated_hours: Decimal = Field(default=Decimal(0), ge=0)


class TaskUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    milestone_id: str | None = None
    assigned_employee_id: str | None = None
    priority: ProjectPriority | None = None
    status: TaskStatus | None = None
    due_date: date | None = None
    estimated_hours: Decimal | None = Field(default=None, ge=0)
    progress_pct: Decimal | None = Field(default=None, ge=0, le=100)


class TaskDependencyIn(BaseModel):
    depends_on_task_id: str = Field(..., min_length=1, max_length=36)


class TaskCommentIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=2000)


class AllocationCreateIn(BaseModel):
    employee_id: str
    project_role: str = Field(default="CONTRIBUTOR", max_length=64)
    start_date: date
    end_date: date
    planned_hours: Decimal = Field(default=Decimal(0), ge=0)
    allocation_pct: Decimal = Field(default=Decimal("100.00"), gt=0, le=100)
    notes: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def check_dates(self) -> AllocationCreateIn:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        return self


class TimesheetCreateIn(BaseModel):
    project_id: str
    task_id: str | None = None
    employee_id: str | None = None
    attendance_record_id: str | None = None
    work_date: date
    hours: Decimal = Field(..., gt=0, le=24)
    description: str = Field(..., min_length=1, max_length=500)
    is_billable: bool = True
    cost_center: str | None = Field(default=None, max_length=64)


class TimesheetApproveIn(BaseModel):
    hourly_cost_rate: Decimal | None = Field(default=None, ge=0)
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class TimesheetAmendIn(BaseModel):
    hours: Decimal = Field(..., gt=0, le=24)
    description: str = Field(..., min_length=3, max_length=500)
    is_billable: bool = True


class ManualCostIn(BaseModel):
    category: CostCategory = CostCategory.OTHER
    cost_stage: CostStage = CostStage.ACTUAL
    task_id: str | None = None
    milestone_id: str | None = None
    entry_date: date
    amount: Decimal = Field(..., ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    source_type: str = Field(default="MANUAL", max_length=32)
    source_id: str = Field(..., min_length=1, max_length=64)
    description: str = Field(..., min_length=1, max_length=255)

    _cur = field_validator("currency")(_norm_cur)


class LinkInventoryCostIn(BaseModel):
    inventory_movement_id: str = Field(..., min_length=1, max_length=36)
    task_id: str | None = None
    description: str | None = Field(default=None, max_length=255)


class ApprovalIn(BaseModel):
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class ProjectsBiSummaryOut(BaseModel):
    business_id: str
    as_of_date: date
    project_count: int
    projects_by_status: dict[str, int]
    avg_progress_pct: str
    overdue_task_count: int
    open_milestone_count: int
    total_planned_hours: str
    total_actual_hours: str
    billable_hours: str
    non_billable_hours: str
    budget_by_currency: list[dict[str, Any]]
    cost_by_category: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    note: str = (
        "Operational project costs only (gl_posted=false). "
        "Budget, committed, actual operational, invoiced, and paid amounts are reported separately per currency. "
        "No automatic CRM contract revenue recognition."
    )
