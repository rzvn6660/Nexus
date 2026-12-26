"""WP-44: Universal HR, Employee Management, Leave, Attendance & Payroll schema (20 tables).

Revision ID: 050_hr_and_payroll
Revises: 049_multi_warehouse_inventory
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "050_hr_and_payroll"
down_revision = "049_multi_warehouse_inventory"
branch_labels = None
depends_on = None


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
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
        "hr_departments", *_base_cols(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("parent_department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("manager_employee_id", sa.String(36), nullable=True),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_dept_biz_code"),
    )
    _idx_org_biz("hr_departments")

    op.create_table(
        "hr_teams", *_base_cols(),
        sa.Column("department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("lead_employee_id", sa.String(36), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_team_biz_code"),
    )
    _idx_org_biz("hr_teams")
    op.create_index("ix_hr_teams_department_id", "hr_teams", ["department_id"])

    op.create_table(
        "hr_positions", *_base_cols(),
        sa.Column("department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("employment_category", sa.String(64), nullable=False, server_default="GENERAL"),
        sa.Column("grade", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_pos_biz_code"),
    )
    _idx_org_biz("hr_positions")

    op.create_table(
        "hr_work_locations", *_base_cols(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("country", sa.String(64), nullable=True),
        sa.Column("city", sa.String(64), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_loc_biz_code"),
    )
    _idx_org_biz("hr_work_locations")

    op.create_table(
        "hr_work_schedules", *_base_cols(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("weekly_hours", sa.Numeric(6, 2), nullable=False, server_default="40.00"),
        sa.Column("working_days_json", sa.JSON(), nullable=False),
        sa.Column("start_time", sa.String(8), nullable=False, server_default="09:00"),
        sa.Column("end_time", sa.String(8), nullable=False, server_default="17:00"),
        sa.Column("grace_late_minutes", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_sched_biz_code"),
        sa.CheckConstraint("weekly_hours > 0", name="chk_hr_sched_hours_pos"),
        sa.CheckConstraint("grace_late_minutes >= 0", name="chk_hr_sched_grace_non_neg"),
    )
    _idx_org_biz("hr_work_schedules")

    op.create_table(
        "hr_employees", *_base_cols(),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("employee_number", sa.String(32), nullable=False),
        sa.Column("external_reference", sa.String(64), nullable=True),
        sa.Column("legal_name", sa.String(160), nullable=False),
        sa.Column("preferred_name", sa.String(128), nullable=True),
        sa.Column("work_email", sa.String(255), nullable=True),
        sa.Column("work_phone", sa.String(64), nullable=True),
        sa.Column("personal_email", sa.String(255), nullable=True),
        sa.Column("personal_phone", sa.String(64), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("emergency_contact_name", sa.String(128), nullable=True),
        sa.Column("emergency_contact_relation", sa.String(64), nullable=True),
        sa.Column("emergency_contact_phone", sa.String(64), nullable=True),
        sa.Column("national_id_masked", sa.String(48), nullable=True),
        sa.Column("department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("team_id", sa.String(36), sa.ForeignKey("hr_teams.id", ondelete="SET NULL"), nullable=True),
        sa.Column("position_id", sa.String(36), sa.ForeignKey("hr_positions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("job_title", sa.String(128), nullable=True),
        sa.Column("manager_employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("work_location_id", sa.String(36), sa.ForeignKey("hr_work_locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("work_schedule_id", sa.String(36), sa.ForeignKey("hr_work_schedules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("employment_type", sa.String(24), nullable=False, server_default="FULL_TIME"),
        sa.Column("employment_category", sa.String(64), nullable=False, server_default="GENERAL"),
        sa.Column("contract_type", sa.String(24), nullable=False, server_default="PERMANENT"),
        sa.Column("status", sa.String(24), nullable=False, server_default="ACTIVE"),
        sa.Column("hire_date", sa.Date(), nullable=False),
        sa.Column("termination_date", sa.Date(), nullable=True),
        sa.Column("country", sa.String(64), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "employee_number", name="uq_hr_emp_biz_num"),
        sa.CheckConstraint("termination_date IS NULL OR termination_date >= hire_date", name="chk_hr_emp_dates"),
    )
    _idx_org_biz("hr_employees")
    for col in ("user_id", "department_id", "manager_employee_id", "status"):
        op.create_index(f"ix_hr_employees_{col}", "hr_employees", [col])
    op.create_index("ix_hr_emp_biz_status", "hr_employees", ["business_id", "status"])

    op.create_table(
        "hr_employee_history", *_base_cols(),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("change_type", sa.String(48), nullable=False),
        sa.Column("previous_value_json", sa.JSON(), nullable=False),
        sa.Column("new_value_json", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("changed_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    _idx_org_biz("hr_employee_history")
    op.create_index("ix_hr_employee_history_employee_id", "hr_employee_history", ["employee_id"])

    op.create_table(
        "hr_employee_documents", *_base_cols(),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False, server_default="EMPLOYEE"),
        sa.Column("entity_id", sa.String(36), nullable=False),
        sa.Column("category", sa.String(48), nullable=False, server_default="GENERAL"),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("stored_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("content_type", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(64), nullable=False),
        sa.Column("is_restricted", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("uploaded_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("size_bytes >= 0", name="chk_hr_doc_size_non_neg"),
    )
    _idx_org_biz("hr_employee_documents")
    op.create_index("ix_hr_employee_documents_employee_id", "hr_employee_documents", ["employee_id"])

    op.create_table(
        "hr_employment_contracts", *_base_cols(),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contract_number", sa.String(64), nullable=False),
        sa.Column("contract_type", sa.String(24), nullable=False, server_default="PERMANENT"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("weekly_hours", sa.Numeric(6, 2), nullable=False, server_default="40.00"),
        sa.Column("base_salary", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("pay_frequency", sa.String(16), nullable=False, server_default="MONTHLY"),
        sa.Column("allowances_json", sa.JSON(), nullable=False),
        sa.Column("deductions_json", sa.JSON(), nullable=False),
        sa.Column("employer_cost_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("current_version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "contract_number", name="uq_hr_contract_biz_num"),
        sa.CheckConstraint("base_salary >= 0", name="chk_hr_contract_salary_non_neg"),
        sa.CheckConstraint("end_date IS NULL OR end_date >= start_date", name="chk_hr_contract_dates"),
    )
    _idx_org_biz("hr_employment_contracts")
    for col in ("employee_id", "status"):
        op.create_index(f"ix_hr_employment_contracts_{col}", "hr_employment_contracts", [col])

    op.create_table(
        "hr_contract_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("contract_id", sa.String(36), sa.ForeignKey("hr_employment_contracts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("base_salary", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("change_reason", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("contract_id", "version_number", name="uq_hr_contract_ver_num"),
    )
    op.create_index("ix_hr_contract_versions_contract_id", "hr_contract_versions", ["contract_id"])

    op.create_table(
        "hr_holiday_calendars", *_base_cols(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("country", sa.String(64), nullable=True),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("holidays_json", sa.JSON(), nullable=False),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", "year", name="uq_hr_hol_cal_biz_code_yr"),
    )
    _idx_org_biz("hr_holiday_calendars")

    op.create_table(
        "hr_leave_types", *_base_cols(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("annual_entitlement_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("accrual_method", sa.String(24), nullable=False, server_default="ANNUAL_UPFRONT"),
        sa.Column("carry_forward_limit_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("is_paid", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("requires_hr_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_partial_day", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_leave_type_biz_code"),
        sa.CheckConstraint("annual_entitlement_days >= 0", name="chk_hr_lt_ent_non_neg"),
        sa.CheckConstraint("carry_forward_limit_days >= 0", name="chk_hr_lt_cf_non_neg"),
    )
    _idx_org_biz("hr_leave_types")

    op.create_table(
        "hr_leave_balances", *_base_cols(),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("hr_leave_types.id", ondelete="CASCADE"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("entitled_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("carried_forward_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("accrued_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("used_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("pending_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "employee_id", "leave_type_id", "year", name="uq_hr_leave_bal_emp_type_yr"),
        sa.CheckConstraint("used_days >= 0", name="chk_hr_lbal_used_non_neg"),
        sa.CheckConstraint("pending_days >= 0", name="chk_hr_lbal_pend_non_neg"),
    )
    _idx_org_biz("hr_leave_balances")
    op.create_index("ix_hr_leave_balances_employee_id", "hr_leave_balances", ["employee_id"])
    op.create_index("ix_hr_leave_balances_leave_type_id", "hr_leave_balances", ["leave_type_id"])

    op.create_table(
        "hr_leave_requests", *_base_cols(),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("hr_leave_types.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("request_number", sa.String(64), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("requested_days", sa.Numeric(8, 2), nullable=False),
        sa.Column("is_partial_day", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("partial_hours", sa.Numeric(5, 2), nullable=True),
        sa.Column("employee_comment", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("cancellation_reason", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("manager_approved_by", sa.String(64), nullable=True),
        sa.Column("manager_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hr_approved_by", sa.String(64), nullable=True),
        sa.Column("hr_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "request_number", name="uq_hr_leave_req_biz_num"),
        sa.CheckConstraint("end_date >= start_date", name="chk_hr_lreq_dates"),
        sa.CheckConstraint("requested_days > 0", name="chk_hr_lreq_days_pos"),
    )
    _idx_org_biz("hr_leave_requests")
    for col in ("employee_id", "leave_type_id", "start_date", "status"):
        op.create_index(f"ix_hr_leave_requests_{col}", "hr_leave_requests", [col])

    op.create_table(
        "hr_attendance_records", *_base_cols(),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schedule_id", sa.String(36), sa.ForeignKey("hr_work_schedules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("clock_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("clock_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worked_hours", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("late_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("early_departure_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("overtime_hours", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(24), nullable=False, server_default="PRESENT"),
        sa.Column("timesheet_ref", sa.String(64), nullable=True),
        sa.Column("is_corrected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "employee_id", "work_date", name="uq_hr_att_emp_date"),
        sa.CheckConstraint("worked_hours >= 0", name="chk_hr_att_worked_non_neg"),
        sa.CheckConstraint("overtime_hours >= 0", name="chk_hr_att_ot_non_neg"),
    )
    _idx_org_biz("hr_attendance_records")
    op.create_index("ix_hr_attendance_records_employee_id", "hr_attendance_records", ["employee_id"])
    op.create_index("ix_hr_attendance_records_work_date", "hr_attendance_records", ["work_date"])

    op.create_table(
        "hr_attendance_corrections", *_base_cols(),
        sa.Column("attendance_record_id", sa.String(36), sa.ForeignKey("hr_attendance_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("orig_clock_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("orig_clock_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("orig_status", sa.String(24), nullable=False),
        sa.Column("new_clock_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_clock_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_status", sa.String(24), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("requested_by", sa.String(64), nullable=False),
        sa.Column("reviewed_by", sa.String(64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        *_ts_cols(),
    )
    _idx_org_biz("hr_attendance_corrections")
    op.create_index("ix_hr_attendance_corrections_attendance_record_id", "hr_attendance_corrections", ["attendance_record_id"])

    op.create_table(
        "hr_payroll_periods", *_base_cols(),
        sa.Column("period_code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("pay_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "period_code", name="uq_hr_pay_period_biz_code"),
        sa.CheckConstraint("end_date >= start_date", name="chk_hr_pp_dates"),
    )
    _idx_org_biz("hr_payroll_periods")

    op.create_table(
        "hr_payroll_components", *_base_cols(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("component_type", sa.String(24), nullable=False),
        sa.Column("calc_method", sa.String(24), nullable=False, server_default="FIXED"),
        sa.Column("default_value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("rule_version", sa.String(24), nullable=False, server_default="v1"),
        sa.Column("policy_note", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "code", name="uq_hr_pay_comp_biz_code"),
        sa.CheckConstraint("default_value >= 0", name="chk_hr_pc_val_non_neg"),
    )
    _idx_org_biz("hr_payroll_components")

    op.create_table(
        "hr_payroll_runs", *_base_cols(),
        sa.Column("payroll_period_id", sa.String(36), sa.ForeignKey("hr_payroll_periods.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("run_number", sa.String(64), nullable=False),
        sa.Column("scope_key", sa.String(64), nullable=False, server_default="ALL"),
        sa.Column("run_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_run_id", sa.String(36), sa.ForeignKey("hr_payroll_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rule_version", sa.String(24), nullable=False, server_default="v1"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(24), nullable=False, server_default="CALCULATED"),
        sa.Column("total_gross", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_deductions", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_net", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_employer_cost", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("employee_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_snapshot_hash", sa.String(64), nullable=False),
        sa.Column("calculation_inputs_json", sa.JSON(), nullable=False),
        sa.Column("gl_posted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payment_executed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payment_evidence_ref", sa.String(128), nullable=True),
        sa.Column("paid_confirmed_by", sa.String(64), nullable=True),
        sa.Column("paid_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("reviewed_by", sa.String(64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text(), nullable=True),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "run_number", name="uq_hr_pay_run_biz_num"),
        sa.UniqueConstraint("business_id", "payroll_period_id", "scope_key", "run_version", name="uq_hr_pay_run_period_scope_ver"),
        sa.CheckConstraint("total_gross >= 0", name="chk_hr_pr_gross_non_neg"),
        sa.CheckConstraint("total_deductions >= 0", name="chk_hr_pr_ded_non_neg"),
    )
    _idx_org_biz("hr_payroll_runs")
    op.create_index("ix_hr_payroll_runs_payroll_period_id", "hr_payroll_runs", ["payroll_period_id"])
    op.create_index("ix_hr_payroll_runs_status", "hr_payroll_runs", ["status"])

    op.create_table(
        "hr_payslips", *_base_cols(),
        sa.Column("payroll_run_id", sa.String(36), sa.ForeignKey("hr_payroll_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.String(36), sa.ForeignKey("hr_employees.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payslip_number", sa.String(64), nullable=False),
        sa.Column("department_id", sa.String(36), sa.ForeignKey("hr_departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("base_salary", sa.Numeric(18, 4), nullable=False),
        sa.Column("allowances_total", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("overtime_hours", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("overtime_pay", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("unpaid_leave_days", sa.Numeric(8, 2), nullable=False, server_default="0.00"),
        sa.Column("unpaid_leave_deduction", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("gross_pay", sa.Numeric(18, 4), nullable=False),
        sa.Column("deductions_total", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("net_pay", sa.Numeric(18, 4), nullable=False),
        sa.Column("employer_cost_total", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("breakdown_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="CALCULATED"),
        *_ts_cols(),
        sa.UniqueConstraint("business_id", "payslip_number", name="uq_hr_payslip_biz_num"),
        sa.UniqueConstraint("payroll_run_id", "employee_id", name="uq_hr_payslip_run_emp"),
    )
    _idx_org_biz("hr_payslips")
    op.create_index("ix_hr_payslips_payroll_run_id", "hr_payslips", ["payroll_run_id"])
    op.create_index("ix_hr_payslips_employee_id", "hr_payslips", ["employee_id"])


def downgrade() -> None:
    for tbl in (
        "hr_payslips",
        "hr_payroll_runs",
        "hr_payroll_components",
        "hr_payroll_periods",
        "hr_attendance_corrections",
        "hr_attendance_records",
        "hr_leave_requests",
        "hr_leave_balances",
        "hr_leave_types",
        "hr_holiday_calendars",
        "hr_contract_versions",
        "hr_employment_contracts",
        "hr_employee_documents",
        "hr_employee_history",
        "hr_employees",
        "hr_work_schedules",
        "hr_work_locations",
        "hr_positions",
        "hr_teams",
        "hr_departments",
    ):
        op.drop_table(tbl)
