"""WP-47: Universal Approval Engine (9 tenant-scoped `apv_*` tables).

Revision ID: 053_universal_approval_engine
Revises: 052_bi_saved_reports
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "053_universal_approval_engine"
down_revision = "052_bi_saved_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "apv_workflows",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("module", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("transaction_type", sa.String(length=64), nullable=False, server_default="DEFAULT"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("active_version_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "code", name="uq_apv_wf_biz_code"),
    )
    for col in ("organization_id", "business_id", "module", "entity_type", "status"):
        op.create_index(f"ix_apv_workflows_{col}", "apv_workflows", [col])
    op.create_index("ix_apv_wf_biz_mod_ent", "apv_workflows", ["business_id", "module", "entity_type"])

    op.create_table(
        "apv_workflow_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workflow_id", sa.String(length=36), sa.ForeignKey("apv_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("min_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("max_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("department_scope", sa.String(length=128), nullable=True),
        sa.Column("trigger_conditions_json", sa.JSON(), nullable=False),
        sa.Column("sod_policy", sa.String(length=32), nullable=False, server_default="STRICT_DUAL_CONTROL"),
        sa.Column("require_evidence", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_self_approval_sole_prop", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("allow_withdrawal", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("allow_return_for_correction", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("allow_cancellation", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("escalation_hours", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("published_by", sa.String(length=64), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("workflow_id", "version_number", name="uq_apv_wf_ver_num"),
        sa.CheckConstraint("min_amount IS NULL OR max_amount IS NULL OR max_amount >= min_amount", name="chk_apv_ver_amount_range"),
        sa.CheckConstraint("effective_from IS NULL OR effective_to IS NULL OR effective_to >= effective_from", name="chk_apv_ver_date_range"),
        sa.CheckConstraint("escalation_hours IS NULL OR escalation_hours > 0", name="chk_apv_ver_esc_pos"),
    )
    for col in ("organization_id", "business_id", "workflow_id", "status"):
        op.create_index(f"ix_apv_workflow_versions_{col}", "apv_workflow_versions", [col])

    op.create_table(
        "apv_workflow_stages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workflow_version_id", sa.String(length=36), sa.ForeignKey("apv_workflow_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_order", sa.Integer(), nullable=False),
        sa.Column("stage_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="SEQUENTIAL"),
        sa.Column("required_approvals", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approver_roles_json", sa.JSON(), nullable=False),
        sa.Column("approver_user_ids_json", sa.JSON(), nullable=False),
        sa.Column("min_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("max_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("due_hours", sa.Integer(), nullable=True),
        sa.Column("escalation_role", sa.String(length=32), nullable=True),
        sa.Column("escalation_user_id", sa.String(length=64), nullable=True),
        sa.Column("require_comment_on_reject", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("require_evidence", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("workflow_version_id", "stage_order", name="uq_apv_stage_ver_order"),
        sa.CheckConstraint("stage_order >= 1", name="chk_apv_stage_order_pos"),
        sa.CheckConstraint("required_approvals >= 1", name="chk_apv_stage_req_pos"),
    )
    op.create_index("ix_apv_workflow_stages_workflow_version_id", "apv_workflow_stages", ["workflow_version_id"])

    op.create_table(
        "apv_instances",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workflow_id", sa.String(length=36), sa.ForeignKey("apv_workflows.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("workflow_version_id", sa.String(length=36), sa.ForeignKey("apv_workflow_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("module", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("transaction_type", sa.String(length=64), nullable=False, server_default="DEFAULT"),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("entity_ref", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("department", sa.String(length=128), nullable=True),
        sa.Column("amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="NORMAL"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="PENDING"),
        sa.Column("current_stage_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("transaction_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("submitted_by", sa.String(length=64), nullable=False),
        sa.Column("requester_id", sa.String(length=64), nullable=True),
        sa.Column("preparer_id", sa.String(length=64), nullable=True),
        sa.Column("last_editor_id", sa.String(length=64), nullable=True),
        sa.Column("bank_editor_id", sa.String(length=64), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.String(length=64), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("gl_posted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payment_executed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("transaction_version >= 1", name="chk_apv_inst_tx_ver_pos"),
        sa.CheckConstraint("amount IS NULL OR amount >= 0", name="chk_apv_inst_amt_non_neg"),
    )
    for col in ("organization_id", "business_id", "workflow_id", "workflow_version_id", "module", "entity_type", "entity_id", "department", "status", "submitted_by", "due_at"):
        op.create_index(f"ix_apv_instances_{col}", "apv_instances", [col])
    op.create_index("ix_apv_inst_biz_status_due", "apv_instances", ["business_id", "status", "due_at"])
    op.create_index("ix_apv_inst_biz_entity", "apv_instances", ["business_id", "entity_type", "entity_id"])

    op.create_table(
        "apv_instance_stages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("instance_id", sa.String(length=36), sa.ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_order", sa.Integer(), nullable=False),
        sa.Column("stage_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="SEQUENTIAL"),
        sa.Column("required_approvals", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approved_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="WAITING"),
        sa.Column("eligible_roles_json", sa.JSON(), nullable=False),
        sa.Column("eligible_user_ids_json", sa.JSON(), nullable=False),
        sa.Column("assigned_to_user_id", sa.String(length=64), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalation_role", sa.String(length=32), nullable=True),
        sa.Column("escalation_user_id", sa.String(length=64), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("require_comment_on_reject", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("require_evidence", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("instance_id", "stage_order", name="uq_apv_inst_stage_order"),
        sa.CheckConstraint("approved_count >= 0", name="chk_apv_inst_stage_cnt_non_neg"),
    )
    for col in ("instance_id", "status", "assigned_to_user_id"):
        op.create_index(f"ix_apv_instance_stages_{col}", "apv_instance_stages", [col])

    op.create_table(
        "apv_decisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("instance_id", sa.String(length=36), sa.ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("instance_stage_id", sa.String(length=36), sa.ForeignKey("apv_instance_stages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("stage_order", sa.Integer(), nullable=True),
        sa.Column("workflow_version_id", sa.String(length=36), sa.ForeignKey("apv_workflow_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("delegated_from_user_id", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("previous_state", sa.String(length=32), nullable=True),
        sa.Column("new_state", sa.String(length=32), nullable=False),
        sa.Column("transaction_version", sa.Integer(), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("business_id", "idempotency_key", name="uq_apv_decision_biz_idem"),
    )
    for col in ("organization_id", "business_id", "instance_id", "actor_id", "action", "decided_at"):
        op.create_index(f"ix_apv_decisions_{col}", "apv_decisions", [col])
    op.create_index("ix_apv_dec_inst_time", "apv_decisions", ["instance_id", "decided_at"])

    op.create_table(
        "apv_delegations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("delegator_user_id", sa.String(length=64), nullable=False),
        sa.Column("delegate_user_id", sa.String(length=64), nullable=False),
        sa.Column("module", sa.String(length=32), nullable=True),
        sa.Column("entity_type", sa.String(length=64), nullable=True),
        sa.Column("max_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("delegator_user_id <> delegate_user_id", name="chk_apv_del_no_self"),
        sa.CheckConstraint("ends_at > starts_at", name="chk_apv_del_window"),
        sa.CheckConstraint("max_amount IS NULL OR max_amount >= 0", name="chk_apv_del_amt_non_neg"),
    )
    for col in ("organization_id", "business_id", "delegator_user_id", "delegate_user_id"):
        op.create_index(f"ix_apv_delegations_{col}", "apv_delegations", [col])
    op.create_index("ix_apv_del_biz_active", "apv_delegations", ["business_id", "is_active", "delegate_user_id"])

    op.create_table(
        "apv_evidence_refs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("instance_id", sa.String(length=36), sa.ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ref_type", sa.String(length=32), nullable=False, server_default="DOCUMENT"),
        sa.Column("ref_id", sa.String(length=128), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("uri_or_path", sa.String(length=500), nullable=True),
        sa.Column("sha256_hash", sa.String(length=64), nullable=True),
        sa.Column("restricted_role", sa.String(length=32), nullable=True),
        sa.Column("uploaded_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "instance_id"):
        op.create_index(f"ix_apv_evidence_refs_{col}", "apv_evidence_refs", [col])

    op.create_table(
        "apv_notification_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("instance_id", sa.String(length=36), sa.ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("recipient_user_id", sa.String(length=64), nullable=True),
        sa.Column("recipient_role", sa.String(length=32), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False, server_default="INTERNAL_EVENT"),
        sa.Column("delivery_status", sa.String(length=32), nullable=False, server_default="RECORDED_NOT_DISPATCHED"),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "instance_id", "event_type", "created_at"):
        op.create_index(f"ix_apv_notification_events_{col}", "apv_notification_events", [col])


def downgrade() -> None:
    for tbl in (
        "apv_notification_events",
        "apv_evidence_refs",
        "apv_delegations",
        "apv_decisions",
        "apv_instance_stages",
        "apv_instances",
        "apv_workflow_stages",
        "apv_workflow_versions",
        "apv_workflows",
    ):
        op.drop_table(tbl)
