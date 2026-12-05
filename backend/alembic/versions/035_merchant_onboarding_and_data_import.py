"""Merchant Onboarding & Data Import Engine Schema (Phase 6).

Revision ID: 035_merchant_onboarding_and_data_import
Revises: 034_unified_business_intelligence
Create Date: 2026-11-20

Implements the persistence layer for NEXUS Phase 6:
1. merchant_import_mapping_templates: Reusable field/column mappings per tenant business.
2. merchant_import_batches: Batch lifecycle, reconciliation totals, and authorization records.
3. merchant_import_quarantine_rows: Detailed row-level quarantine storage for rejected/warning records.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "035_merchant_onboarding_and_data_import"
down_revision: Union[str, None] = "034_unified_business_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. merchant_import_mapping_templates
    op.create_table(
        "merchant_import_mapping_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("target_domain", sa.String(64), nullable=False),
        sa.Column("column_mapping", sa.JSON(), nullable=False),
        sa.Column("date_format", sa.String(32), nullable=True, server_default="%Y-%m-%d"),
        sa.Column("currency_code", sa.String(10), nullable=True, server_default="USD"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_mapping_biz_domain",
        "merchant_import_mapping_templates",
        ["business_id", "target_domain"],
    )
    op.create_index(
        "ix_mapping_template_biz",
        "merchant_import_mapping_templates",
        ["business_id"],
    )

    # 2. merchant_import_batches
    op.create_table(
        "merchant_import_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_user_id", sa.String(36), nullable=False),
        sa.Column("source_filename", sa.String(255), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("target_domain", sa.String(64), nullable=False),
        sa.Column(
            "mapping_template_id",
            sa.String(36),
            sa.ForeignKey("merchant_import_mapping_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="PREVIEWED"),
        sa.Column("rows_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_valid", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_quarantined", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_imported", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("financial_total_amount", sa.Numeric(15, 2), nullable=True, server_default="0.00"),
        sa.Column("reconciliation_summary", sa.JSON(), nullable=True),
        sa.Column("authorization_record", sa.JSON(), nullable=True),
        sa.Column("rollback_record", sa.JSON(), nullable=True),
        sa.Column("lineage_hash", sa.String(64), nullable=True),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rolled_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_import_batch_biz_status",
        "merchant_import_batches",
        ["business_id", "status"],
    )
    op.create_index(
        "ix_import_batch_sha256",
        "merchant_import_batches",
        ["business_id", "source_sha256"],
    )
    op.create_index(
        "ix_import_batch_owner",
        "merchant_import_batches",
        ["owner_user_id"],
    )
    op.create_index(
        "ix_import_batch_lineage",
        "merchant_import_batches",
        ["lineage_hash"],
    )

    # 3. merchant_import_quarantine_rows
    op.create_table(
        "merchant_import_quarantine_rows",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "batch_id",
            sa.String(36),
            sa.ForeignKey("merchant_import_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "business_id",
            sa.String(36),
            sa.ForeignKey("businesses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("raw_data", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False, server_default="BLOCKING"),
        sa.Column("error_message", sa.String(512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_quarantine_batch_severity",
        "merchant_import_quarantine_rows",
        ["batch_id", "severity"],
    )
    op.create_index(
        "ix_quarantine_row_error_code",
        "merchant_import_quarantine_rows",
        ["error_code"],
    )
    op.create_index(
        "ix_quarantine_row_biz",
        "merchant_import_quarantine_rows",
        ["business_id"],
    )


def downgrade() -> None:
    op.drop_table("merchant_import_quarantine_rows")
    op.drop_table("merchant_import_batches")
    op.drop_table("merchant_import_mapping_templates")
