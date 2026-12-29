"""WP-58S: Create tenant-scoped Granular RBAC tables.

Zero silent permission grants: all four tables are created empty.
Fully reversible via downgrade().
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "058_granular_rbac_permissions"
down_revision: str | None = "057_tenant_scoped_product_sku"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "iam_role_templates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("permissions_json", sa.JSON(), nullable=False),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "code", name="uq_iam_role_templates_org_code"),
    )
    op.create_index("ix_iam_role_templates_organization_id", "iam_role_templates", ["organization_id"])
    op.create_index(
        "ix_iam_role_templates_org_active", "iam_role_templates", ["organization_id", "is_active"]
    )

    op.create_table(
        "iam_user_role_assignments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "role_template_id",
            sa.String(length=36),
            sa.ForeignKey("iam_role_templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("assigned_by", sa.String(length=36), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "user_id", "role_template_id", name="uq_iam_user_role_assignment"
        ),
    )
    op.create_index(
        "ix_iam_user_role_assignments_organization_id",
        "iam_user_role_assignments",
        ["organization_id"],
    )
    op.create_index("ix_iam_user_role_assignments_user_id", "iam_user_role_assignments", ["user_id"])
    op.create_index(
        "ix_iam_user_role_assignments_role_template_id",
        "iam_user_role_assignments",
        ["role_template_id"],
    )

    op.create_table(
        "iam_user_permission_overrides",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("permission_code", sa.String(length=96), nullable=False),
        sa.Column("effect", sa.String(length=8), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("granted_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "user_id", "permission_code", name="uq_iam_user_perm_override"
        ),
        sa.CheckConstraint("effect IN ('ALLOW', 'DENY')", name="chk_iam_override_effect"),
    )
    op.create_index(
        "ix_iam_user_permission_overrides_organization_id",
        "iam_user_permission_overrides",
        ["organization_id"],
    )
    op.create_index(
        "ix_iam_user_permission_overrides_user_id", "iam_user_permission_overrides", ["user_id"]
    )

    op.create_table(
        "iam_permission_audit_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("business_id", sa.String(length=36), nullable=True),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("target_user_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("permission_code", sa.String(length=96), nullable=True),
        sa.Column("detail_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_iam_permission_audit_events_organization_id",
        "iam_permission_audit_events",
        ["organization_id"],
    )
    op.create_index(
        "ix_iam_permission_audit_events_event_type", "iam_permission_audit_events", ["event_type"]
    )
    op.create_index(
        "ix_iam_permission_audit_events_created_at", "iam_permission_audit_events", ["created_at"]
    )


def downgrade() -> None:
    op.drop_table("iam_permission_audit_events")
    op.drop_table("iam_user_permission_overrides")
    op.drop_table("iam_user_role_assignments")
    op.drop_table("iam_role_templates")
