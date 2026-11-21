"""Unified Business Intelligence & Predictive Decision Support Schema (Phase 5).

Revision ID: 034_unified_business_intelligence
Revises: 033_finance_governance_and_quality
Create Date: 2026-11-20

Implements the persistence layer for NEXUS Phase 5:
1. bi_executive_snapshots: Comprehensive executive workspace snapshots answering the eight
   foundational business performance questions, synthesizing financial metrics, customer
   retention health, revenue drivers, emerging risks, and pending governance decisions.
2. bi_predictive_trends: Statistical predictive projections with confidence intervals,
   seasonality indices, driver decomposition, and data sufficiency disclosures.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "034_unified_business_intelligence"
down_revision: Union[str, None] = "033_finance_governance_and_quality"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. bi_executive_snapshots
    op.create_table(
        "bi_executive_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("reporting_period", sa.String(64), nullable=False),
        sa.Column("topline_revenue", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("gross_profit", sa.Numeric(18, 4), nullable=True),
        sa.Column("net_profit", sa.Numeric(18, 4), nullable=True),
        sa.Column("cash_balance", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("runway_months", sa.Numeric(8, 2), nullable=True),
        sa.Column("repeat_revenue_share", sa.Numeric(6, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_customers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("at_risk_customers_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("revenue_at_risk", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("pending_cfo_decisions_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pending_retention_actions_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data_sufficiency", sa.String(32), nullable=False, server_default="COMPLETE"),
        sa.Column("data_classification", sa.String(32), nullable=False, server_default="ACTUAL"),
        sa.Column("provenance_hash", sa.String(64), nullable=True),
        sa.Column("executive_summary_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_bi_exec_snapshots_biz_date", "bi_executive_snapshots", ["business_id", "snapshot_date"])
    op.create_index("ix_bi_exec_snapshots_biz_period", "bi_executive_snapshots", ["business_id", "reporting_period"])

    # 2. bi_predictive_trends
    op.create_table(
        "bi_predictive_trends",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("trend_type", sa.String(64), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("observed_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("predicted_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("confidence_lower", sa.Numeric(18, 4), nullable=False),
        sa.Column("confidence_upper", sa.Numeric(18, 4), nullable=False),
        sa.Column("confidence_score", sa.Numeric(6, 4), nullable=False, server_default="0.8500"),
        sa.Column("seasonality_index", sa.Numeric(6, 4), nullable=True),
        sa.Column("driver_decomposition", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("data_sufficiency", sa.String(32), nullable=False, server_default="SUFFICIENT"),
        sa.Column("known_limitations", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_bi_predictive_trends_biz_type", "bi_predictive_trends", ["business_id", "trend_type"])
    op.create_index("ix_bi_predictive_trends_period", "bi_predictive_trends", ["business_id", "period_start", "period_end"])


def downgrade() -> None:
    op.drop_table("bi_predictive_trends")
    op.drop_table("bi_executive_snapshots")
