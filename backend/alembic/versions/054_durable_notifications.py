"""WP-50B: Durable notification outbox and in-app inbox tables.

Revision ID: 054_durable_notifications
Revises: 053_universal_approval_engine
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "054_durable_notifications"
down_revision = "053_universal_approval_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ntf_outbox",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dedup_key", sa.String(length=160), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False, server_default="IN_APP"),
        sa.Column("recipient_user_id", sa.String(length=64), nullable=True),
        sa.Column("recipient_email", sa.String(length=255), nullable=True),
        sa.Column("recipient_role", sa.String(length=32), nullable=True),
        sa.Column("subject", sa.String(length=240), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="NORMAL"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="QUEUED"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("provider_name", sa.String(length=64), nullable=True),
        sa.Column("external_message_id", sa.String(length=128), nullable=True),
        sa.Column("source_entity_type", sa.String(length=64), nullable=True),
        sa.Column("source_entity_id", sa.String(length=64), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "dedup_key", name="uq_ntf_outbox_biz_dedup"),
        sa.CheckConstraint("attempt_count >= 0", name="chk_ntf_outbox_attempts_non_neg"),
        sa.CheckConstraint("max_attempts >= 1", name="chk_ntf_outbox_max_attempts_pos"),
        sa.CheckConstraint("channel IN ('IN_APP', 'EMAIL')", name="chk_ntf_outbox_channel"),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'PROCESSING', 'SENT', 'FAILED', 'DEAD_LETTER', 'NOT_CONFIGURED')",
            name="chk_ntf_outbox_status",
        ),
    )
    for col in (
        "organization_id",
        "business_id",
        "event_type",
        "channel",
        "recipient_user_id",
        "status",
        "next_attempt_at",
    ):
        op.create_index(f"ix_ntf_outbox_{col}", "ntf_outbox", [col])
    op.create_index(
        "ix_ntf_outbox_biz_status_next",
        "ntf_outbox",
        ["business_id", "status", "next_attempt_at"],
    )

    op.create_table(
        "ntf_inbox",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(length=36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "outbox_id",
            sa.String(length=36),
            sa.ForeignKey("ntf_outbox.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("recipient_user_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("source_entity_type", sa.String(length=64), nullable=True),
        sa.Column("source_entity_id", sa.String(length=64), nullable=True),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="NORMAL"),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("outbox_id", "recipient_user_id", name="uq_ntf_inbox_outbox_user"),
    )
    for col in ("organization_id", "business_id", "outbox_id", "recipient_user_id", "is_read", "created_at"):
        op.create_index(f"ix_ntf_inbox_{col}", "ntf_inbox", [col])
    op.create_index(
        "ix_ntf_inbox_biz_user_read_crt",
        "ntf_inbox",
        ["business_id", "recipient_user_id", "is_read", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("ntf_inbox")
    op.drop_table("ntf_outbox")
