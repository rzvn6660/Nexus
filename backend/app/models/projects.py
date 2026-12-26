"""WP-45: Universal Projects, Tasks, Milestones, Allocations, Timesheets & Cost Ledger ORM models.

Design invariants:
- Reuses WP-41 (`crm_customers`, `crm_contracts`), WP-42 (`procurement_purchase_requests`,
  `finance_purchase_orders`, `finance_goods_receipt_notes`, `finance_vendor_bills`),
  WP-43 (`finance_inventory_movements`), and WP-44 (`hr_employees`, `hr_departments`, `hr_teams`,
  `hr_attendance_records`). Zero duplicate ledgers.
- All operational project cost entries enforce `gl_posted = False`.
- No automatic contract revenue recognition.
- Project directory/task/allocation APIs never leak HR salary or PII fields.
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
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

ZERO_4 = Decimal("0.0000")
ZERO_2 = Decimal("0.00")


class ProjectStatus(str, Enum):
    DRAFT = "DRAFT"
    PLANNING = "PLANNING"
    APPROVED = "APPROVED"
    ACTIVE = "ACTIVE"
    ON_HOLD = "ON_HOLD"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class ProjectPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ProjectClassification(str, Enum):
    CLIENT = "CLIENT"
    INTERNAL = "INTERNAL"
    R_AND_D = "R_AND_D"
    CAPEX = "CAPEX"
    OPERATIONS = "OPERATIONS"


class TaskStatus(str, Enum):
    TODO = "TODO"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


class MilestoneStatus(str, Enum):
    OPEN = "OPEN"
    COMPLETED = "COMPLETED"
    MISSED = "MISSED"


class TimesheetStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    LOCKED = "LOCKED"


class CostCategory(str, Enum):
    LABOR = "LABOR"
    TIMESHEET = "TIMESHEET"
    PROCUREMENT = "PROCUREMENT"
    SUPPLIER_BILL = "SUPPLIER_BILL"
    INVENTORY = "INVENTORY"
    EXPENSE = "EXPENSE"
    OTHER = "OTHER"


class CostStage(str, Enum):
    COMMITTED = "COMMITTED"
    ACTUAL = "ACTUAL"


class Project(Base, TimestampMixin):
    __tablename__ = "prj_projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    objectives: Mapped[str | None] = mapped_column(Text, nullable=True)
    customer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("crm_customers.id", ondelete="SET NULL"), nullable=True, index=True)
    contract_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("crm_contracts.id", ondelete="SET NULL"), nullable=True, index=True)
    project_manager_employee_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True)
    department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True)
    team_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_teams.id", ondelete="SET NULL"), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    classification: Mapped[str] = mapped_column(String(24), nullable=False, default=ProjectClassification.INTERNAL.value)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default=ProjectPriority.MEDIUM.value)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=ProjectStatus.DRAFT.value, index=True)
    planned_start_date: Mapped[date] = mapped_column(Date, nullable=False)
    planned_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_completion_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    budget_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=ZERO_4)
    budget_warning_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("80.00"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    is_restricted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    hold_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    __table_args__ = (
        UniqueConstraint("business_id", "project_code", name="uq_prj_proj_biz_code"),
        CheckConstraint("planned_end_date >= planned_start_date", name="chk_prj_dates"),
        CheckConstraint("budget_amount >= 0", name="chk_prj_budget_non_neg"),
        CheckConstraint("budget_warning_pct > 0 AND budget_warning_pct <= 100", name="chk_prj_warn_pct"),
        Index("ix_prj_projects_biz_status", "business_id", "status"),
    )


class ProjectBudgetRevision(Base, TimestampMixin):
    __tablename__ = "prj_budget_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_budget: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    new_budget: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="SUBMITTED")
    requested_by: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_prj_bud_rev_ver"),
        CheckConstraint("new_budget >= 0", name="chk_prj_bud_rev_non_neg"),
    )


class ProjectMilestone(Base, TimestampMixin):
    __tablename__ = "prj_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=MilestoneStatus.OPEN.value)
    contract_milestone_ref: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ProjectTask(Base, TimestampMixin):
    __tablename__ = "prj_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    milestone_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("prj_milestones.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_employee_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True)
    assigned_employee_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default=ProjectPriority.MEDIUM.value)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=TaskStatus.TODO.value, index=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    estimated_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    actual_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    progress_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=ZERO_2)

    __table_args__ = (
        CheckConstraint("estimated_hours >= 0", name="chk_prj_task_est_non_neg"),
        CheckConstraint("actual_hours >= 0", name="chk_prj_task_act_non_neg"),
        CheckConstraint("progress_pct >= 0 AND progress_pct <= 100", name="chk_prj_task_prog_range"),
    )


class TaskDependency(Base):
    __tablename__ = "prj_task_dependencies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    depends_on_task_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_tasks.id", ondelete="CASCADE"), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("task_id", "depends_on_task_id", name="uq_prj_task_dep_pair"),
        CheckConstraint("task_id <> depends_on_task_id", name="chk_prj_task_dep_not_self"),
    )


class TaskComment(Base):
    __tablename__ = "prj_task_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id: Mapped[str] = mapped_column(String(64), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProjectAllocation(Base, TimestampMixin):
    __tablename__ = "prj_allocations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    project_role: Mapped[str] = mapped_column(String(64), nullable=False, default="CONTRIBUTOR")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    planned_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False, default=ZERO_2)
    allocation_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("100.00"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="chk_prj_alloc_dates"),
        CheckConstraint("planned_hours >= 0", name="chk_prj_alloc_hours_non_neg"),
        CheckConstraint("allocation_pct > 0 AND allocation_pct <= 100", name="chk_prj_alloc_pct"),
    )


class TimesheetEntry(Base, TimestampMixin):
    __tablename__ = "prj_timesheets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("prj_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    attendance_record_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_attendance_records.id", ondelete="SET NULL"), nullable=True)
    work_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    is_billable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Restricted internal operational rate — never exposed in ordinary directory/project views!
    hourly_cost_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=TimesheetStatus.DRAFT.value, index=True)
    amendment_of_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("prj_timesheets.id", ondelete="SET NULL"), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    __table_args__ = (
        CheckConstraint("hours > 0 AND hours <= 24", name="chk_prj_ts_hours_range"),
        CheckConstraint("hourly_cost_rate IS NULL OR hourly_cost_rate >= 0", name="chk_prj_ts_rate_non_neg"),
        Index("ix_prj_ts_biz_emp_date", "business_id", "employee_id", "work_date"),
    )


class ProjectCostEntry(Base, TimestampMixin):
    """Single operational project cost ledger with strict deduplication & zero GL posting."""

    __tablename__ = "prj_cost_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("prj_tasks.id", ondelete="SET NULL"), nullable=True)
    milestone_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("prj_milestones.id", ondelete="SET NULL"), nullable=True)
    department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    cost_stage: Mapped[str] = mapped_column(String(16), nullable=False, default=CostStage.ACTUAL.value)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    gl_posted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "project_id", "source_type", "source_id", "cost_stage", name="uq_prj_cost_dedup"),
        CheckConstraint("amount >= 0", name="chk_prj_cost_amt_non_neg"),
    )


class ProjectDocument(Base):
    __tablename__ = "prj_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, default="PROJECT")
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (CheckConstraint("size_bytes >= 0", name="chk_prj_doc_size_non_neg"),)


class ProjectActivityEvent(Base):
    __tablename__ = "prj_activity_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
