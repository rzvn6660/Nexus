"""WP-46: Saved BI report configurations table.

Revision ID: 052_bi_saved_reports
Revises: 051_projects_and_timesheets
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "052_bi_saved_reports"
down_revision = "051_projects_and_timesheets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bi_saved_reports",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("report_key", sa.String(length=48), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("filters_json", sa.JSON(), nullable=False),
        sa.Column("columns_json", sa.JSON(), nullable=False),
        sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "name", "created_by", name="uq_bi_saved_report_biz_name_owner"),
    )
    for col in ("organization_id", "business_id", "report_key", "created_by"):
        op.create_index(f"ix_bi_saved_reports_{col}", "bi_saved_reports", [col])


def downgrade() -> None:
    op.drop_table("bi_saved_reports")
