"""WP-45: Projects, Tasks, Milestones, Allocations, Timesheets & Project Cost Management (11 tables).

Revision ID: 051_projects_and_timesheets
Revises: 050_hr_and_payroll
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "051_projects_and_timesheets"
down_revision = "050_hr_and_payroll"
branch_labels = None
depends_on = None


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
    ]


def _ts_cols() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def _idx_org_biz(tbl: str) -> None:
    op.create_index(f"ix_{tbl}_organization_id", tbl, ["organization_id"])
    op.create_index(f"ix_{tbl}_business_id", tbl, ["business_id"])


def upgrade() -> None:
    op.create_table(
        "prj_projects", *_base_cols(),
        sa.Column("project_code", sa.String(48), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("objectives", sa.Text(), nullable=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("crm_customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("contract_id", sa.String(36), sa.ForeignKey("crm_contracts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("project_manager_employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("team_id", sa.String(36), sa.ForeignKey("hr_teams.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("classification", sa.String(24), nullable=False, server_default="INTERNAL"),
        sa.Column("priority", sa.String(16), nullable=False, server_default="MEDIUM"),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("planned_start_date", sa.Date(), nullable=False),
        sa.Column("planned_end_date", sa.Date(), nullable=False),
        sa.Column("actual_completion_date", sa.Date(), nullable=True),
        sa.Column("budget_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("budget_warning_pct", sa.Numeric(5, 2), nullable=False, server_default="80.00"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("is_restricted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("hold_reason", sa.String(500), nullable=True),
        sa.Column("cancellation_reason", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "project_code", name="uq_prj_proj_biz_code"),
        sa.CheckConstraint("planned_end_date >= planned_start_date", name="chk_prj_dates"),
        sa.CheckConstraint("budget_amount >= 0", name="chk_prj_budget_non_neg"),
        sa.CheckConstraint("budget_warning_pct > 0 AND budget_warning_pct <= 100", name="chk_prj_warn_pct"),
    )
    _idx_org_biz("prj_projects")
    for col in ("customer_id", "contract_id", "status"):
        op.create_index(f"ix_prj_projects_{col}", "prj_projects", [col])
    op.create_index("ix_prj_projects_biz_status", "prj_projects", ["business_id", "status"])

    op.create_table(
        "prj_budget_revisions", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("previous_budget", sa.Numeric(18, 4), nullable=False),
        sa.Column("new_budget", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="SUBMITTED"),
        sa.Column("requested_by", sa.String(64), nullable=False),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("project_id", "version_number", name="uq_prj_bud_rev_ver"),
        sa.CheckConstraint("new_budget >= 0", name="chk_prj_bud_rev_non_neg"),
    )
    _idx_org_biz("prj_budget_revisions")
    op.create_index("ix_prj_budget_revisions_project_id", "prj_budget_revisions", ["project_id"])

    op.create_table(
        "prj_milestones", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("contract_milestone_ref", sa.String(36), nullable=True),
        *_ts_cols(),
    )
    _idx_org_biz("prj_milestones")
    op.create_index("ix_prj_milestones_project_id", "prj_milestones", ["project_id"])

    op.create_table(
        "prj_tasks", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("milestone_id", sa.String(36), sa.ForeignKey("prj_milestones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("owner_employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("priority", sa.String(16), nullable=False, server_default="MEDIUM"),
        sa.Column("status", sa.String(24), nullable=False, server_default="TODO"),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("estimated_hours", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("actual_hours", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("progress_pct", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        *_ts_cols(),
        sa.CheckConstraint("estimated_hours >= 0", name="chk_prj_task_est_non_neg"),
        sa.CheckConstraint("actual_hours >= 0", name="chk_prj_task_act_non_neg"),
        sa.CheckConstraint("progress_pct >= 0 AND progress_pct <= 100", name="chk_prj_task_prog_range"),
    )
    _idx_org_biz("prj_tasks")
    for col in ("project_id", "status"):
        op.create_index(f"ix_prj_tasks_{col}", "prj_tasks", [col])

    op.create_table(
        "prj_task_dependencies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("prj_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("depends_on_task_id", sa.String(36), sa.ForeignKey("prj_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("task_id", "depends_on_task_id", name="uq_prj_task_dep_pair"),
        sa.CheckConstraint("task_id <> depends_on_task_id", name="chk_prj_task_dep_not_self"),
    )
    for col in ("project_id", "task_id", "depends_on_task_id"):
        op.create_index(f"ix_prj_task_dependencies_{col}", "prj_task_dependencies", [col])

    op.create_table(
        "prj_task_comments", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("prj_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.String(64), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    _idx_org_biz("prj_task_comments")
    op.create_index("ix_prj_task_comments_project_id", "prj_task_comments", ["project_id"])
    op.create_index("ix_prj_task_comments_task_id", "prj_task_comments", ["task_id"])

    op.create_table(
        "prj_allocations", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_role", sa.String(64), nullable=False, server_default="CONTRIBUTOR"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("planned_hours", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("allocation_pct", sa.Numeric(5, 2), nullable=False, server_default="100.00"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.String(500), nullable=True),
        *_ts_cols(),
        sa.CheckConstraint("end_date >= start_date", name="chk_prj_alloc_dates"),
        sa.CheckConstraint("planned_hours >= 0", name="chk_prj_alloc_hours_non_neg"),
        sa.CheckConstraint("allocation_pct > 0 AND allocation_pct <= 100", name="chk_prj_alloc_pct"),
    )
    _idx_org_biz("prj_allocations")
    op.create_index("ix_prj_allocations_project_id", "prj_allocations", ["project_id"])
    op.create_index("ix_prj_allocations_employee_id", "prj_allocations", ["employee_id"])

    op.create_table(
        "prj_timesheets", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("prj_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("attendance_record_id", sa.String(36), sa.ForeignKey("hr_attendance_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("hours", sa.Numeric(6, 2), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("is_billable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("hourly_cost_rate", sa.Numeric(18, 4), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("amendment_of_id", sa.String(36), sa.ForeignKey("prj_timesheets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_ts_cols(),
        sa.CheckConstraint("hours > 0 AND hours <= 24", name="chk_prj_ts_hours_range"),
        sa.CheckConstraint("hourly_cost_rate IS NULL OR hourly_cost_rate >= 0", name="chk_prj_ts_rate_non_neg"),
    )
    _idx_org_biz("prj_timesheets")
    for col in ("project_id", "task_id", "employee_id", "work_date", "status"):
        op.create_index(f"ix_prj_timesheets_{col}", "prj_timesheets", [col])
    op.create_index("ix_prj_ts_biz_emp_date", "prj_timesheets", ["business_id", "employee_id", "work_date"])

    op.create_table(
        "prj_cost_entries", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("prj_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("milestone_id", sa.String(36), sa.ForeignKey("prj_milestones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("cost_stage", sa.String(16), nullable=False, server_default="ACTUAL"),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("gl_posted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(64), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "project_id", "source_type", "source_id", "cost_stage", name="uq_prj_cost_dedup"),
        sa.CheckConstraint("amount >= 0", name="chk_prj_cost_amt_non_neg"),
    )
    _idx_org_biz("prj_cost_entries")
    for col in ("project_id", "category", "entry_date"):
        op.create_index(f"ix_prj_cost_entries_{col}", "prj_cost_entries", [col])

    op.create_table(
        "prj_documents", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False, server_default="PROJECT"),
        sa.Column("entity_id", sa.String(36), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("stored_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("content_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(64), nullable=False),
        sa.Column("uploaded_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("size_bytes >= 0", name="chk_prj_doc_size_non_neg"),
    )
    _idx_org_biz("prj_documents")
    op.create_index("ix_prj_documents_project_id", "prj_documents", ["project_id"])

    op.create_table(
        "prj_activity_events", *_base_cols(),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("prj_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    _idx_org_biz("prj_activity_events")
    op.create_index("ix_prj_activity_events_project_id", "prj_activity_events", ["project_id"])


def downgrade() -> None:
    for tbl in (
        "prj_activity_events",
        "prj_documents",
        "prj_cost_entries",
        "prj_timesheets",
        "prj_allocations",
        "prj_task_comments",
        "prj_task_dependencies",
        "prj_tasks",
        "prj_milestones",
        "prj_budget_revisions",
        "prj_projects",
    ):
        op.drop_table(tbl)
