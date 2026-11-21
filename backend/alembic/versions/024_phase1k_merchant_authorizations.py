"""NEXUS Phase 1K.1: Merchant legal authorization records migration.

Revision ID: 024_phase1k_merchant_authorizations
Revises: 023_analyst_engine_user_id
Create Date: 2026-11-15

Adds:
- merchant_authorization_records table for authentic, auditable legal authorization records.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "024_phase1k_merchant_authorizations"
down_revision: Union[str, None] = "023_analyst_engine_user_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = insp.get_table_names()

    if "merchant_authorization_records" not in tables:
        op.create_table(
            "merchant_authorization_records",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "business_id",
                sa.String(36),
                sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("authorization_ref", sa.String(128), nullable=False),
            sa.Column("scope", sa.JSON(), nullable=False),
            sa.Column("approval_date", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
            sa.Column("agreement_dpa_ref", sa.String(255), nullable=False),
            sa.Column("verified_by", sa.String(128), nullable=True),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_reason", sa.Text(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
            sa.UniqueConstraint("business_id", "authorization_ref", name="uq_merchant_auth_biz_ref"),
        )
        op.create_index(
            "ix_merchant_authorization_records_business_id",
            "merchant_authorization_records",
            ["business_id"],
        )
        op.create_index(
            "ix_merchant_authorization_records_authorization_ref",
            "merchant_authorization_records",
            ["authorization_ref"],
        )
        op.create_index(
            "ix_merchant_authorization_records_status",
            "merchant_authorization_records",
            ["status"],
        )
        op.create_index(
            "ix_merchant_auth_status",
            "merchant_authorization_records",
            ["business_id", "status"],
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = insp.get_table_names()

    if "merchant_authorization_records" in tables:
        op.drop_table("merchant_authorization_records")
