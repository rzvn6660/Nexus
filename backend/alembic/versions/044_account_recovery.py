"""WP-37B: Secure password reset and account recovery schema.

Adds:
- users.token_version (INTEGER NOT NULL DEFAULT 0) for O(1) global session invalidation
- password_reset_tokens (hashed single-use time-limited reset tokens)
- auth_recovery_audit_events (append-only recovery event audit log, zero secrets)

Revision ID: 044_account_recovery
Revises: 043_wp16_finance_operations
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "044_account_recovery"
down_revision = "043_wp16_finance_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_ip", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"]
    )
    op.create_index(
        "ix_password_reset_tokens_token_hash",
        "password_reset_tokens",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_password_reset_tokens_expires_at", "password_reset_tokens", ["expires_at"]
    )

    op.create_table(
        "auth_recovery_audit_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_auth_recovery_audit_events_user_id",
        "auth_recovery_audit_events",
        ["user_id"],
    )
    op.create_index(
        "ix_auth_recovery_audit_events_event_type",
        "auth_recovery_audit_events",
        ["event_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_auth_recovery_audit_events_event_type", table_name="auth_recovery_audit_events")
    op.drop_index("ix_auth_recovery_audit_events_user_id", table_name="auth_recovery_audit_events")
    op.drop_table("auth_recovery_audit_events")

    op.drop_index("ix_password_reset_tokens_expires_at", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_token_hash", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")

    op.drop_column("users", "token_version")
