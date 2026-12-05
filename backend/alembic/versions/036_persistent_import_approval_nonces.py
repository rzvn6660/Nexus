"""Persistent Import Approval Nonces & Replay Protection (Phase 8).

Revision ID: 036_persistent_import_approval_nonces
Revises: 035_merchant_onboarding_and_data_import
Create Date: 2026-11-20

Implements database-backed persistent replay protection for cryptographic owner approvals:
1. merchant_import_approval_nonces table enforces strict database-level UNIQUE constraint on nonce.
2. Atomically records consumed nonces during import execution transaction.
3. Guarantees replay prevention surviving application restarts and across multi-worker deployments.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "036_persistent_import_approval_nonces"
down_revision: Union[str, None] = "035_merchant_onboarding_and_data_import"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "merchant_import_approval_nonces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "business_id",
            sa.String(36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "batch_id",
            sa.String(36),
            sa.ForeignKey("merchant_import_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_user_id", sa.String(36), nullable=False),
        sa.Column("nonce", sa.String(64), nullable=False),
        sa.Column("challenge_digest", sa.String(64), nullable=False),
        sa.Column("signature_hex", sa.String(128), nullable=False),
        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "key_id",
            sa.String(64),
            nullable=False,
            server_default="tenant_signing_key",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_approval_nonce_lookup",
        "merchant_import_approval_nonces",
        ["nonce"],
        unique=True,
    )
    op.create_index(
        "ix_approval_nonce_batch",
        "merchant_import_approval_nonces",
        ["business_id", "batch_id"],
    )
    op.create_index(
        "ix_approval_nonce_owner",
        "merchant_import_approval_nonces",
        ["owner_user_id"],
    )


def downgrade() -> None:
    op.drop_table("merchant_import_approval_nonces")
