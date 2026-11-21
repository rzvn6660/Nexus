"""Finance Governance, Quality & Traceability Schema (Phase 4D).

Revision ID: 033_finance_governance_and_quality
Revises: 032_finance_intelligence_and_cfo_engine
Create Date: 2026-11-20

Implements the persistence layer for NEXUS Finance Brain Phase 4D:
1. Enhances finance_cfo_decisions with governance lifecycle attributes, audit hash,
   and implementation records.
2. finance_data_lineage: End-to-end evidence provenance, calculation method,
   data classification, and policy versioning.
3. finance_forecast_actual_variances: Period-by-period forecast-vs-actual variance tracking.
4. finance_forecast_revisions: Preserved baseline forecasts and immutable revision audit trail.
5. finance_forecast_accuracy_evaluations: Statistical forecast accuracy scorecards (MAE, RMSE, WAPE, MAPE, Bias).
6. finance_quality_gate_evaluations: Centralized financial intelligence quality assessments and audit runs.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "033_finance_governance_and_quality"
down_revision: Union[str, None] = "032_finance_intelligence_and_cfo_engine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Enhance finance_cfo_decisions with governance and audit attributes
    op.add_column("finance_cfo_decisions", sa.Column("financial_objective", sa.Text(), nullable=True))
    op.add_column("finance_cfo_decisions", sa.Column("source_metrics", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("finance_cfo_decisions", sa.Column("potential_downside", sa.Text(), nullable=True))
    op.add_column("finance_cfo_decisions", sa.Column("generation_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("finance_cfo_decisions", sa.Column("underlying_data_hash", sa.String(64), nullable=True))
    op.add_column("finance_cfo_decisions", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.add_column("finance_cfo_decisions", sa.Column("implemented_by", sa.String(255), nullable=True))
    op.add_column("finance_cfo_decisions", sa.Column("implemented_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("finance_cfo_decisions", sa.Column("implementation_record", sa.JSON(), nullable=False, server_default="{}"))

    # 2. finance_data_lineage
    op.create_table(
        "finance_data_lineage",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("metric_name", sa.String(128), nullable=False),
        sa.Column("reporting_period", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("data_classification", sa.String(32), nullable=False),
        sa.Column("source_dataset", sa.String(255), nullable=False),
        sa.Column("calculation_method", sa.Text(), nullable=False),
        sa.Column("policy_version", sa.String(32), nullable=False, server_default="v1.0.0"),
        sa.Column("data_freshness_seconds", sa.Integer(), nullable=True),
        sa.Column("missing_inputs", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("confidence_status", sa.String(32), nullable=False, server_default="COMPLETE"),
        sa.Column("model_version", sa.String(32), nullable=False, server_default="Phase4D-v1.0"),
        sa.Column("provenance_metadata", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_lineage_biz_id", "finance_data_lineage", ["business_id"])
    op.create_index("ix_finance_lineage_entity_id", "finance_data_lineage", ["entity_id"])
    op.create_index("ix_finance_lineage_biz_entity", "finance_data_lineage", ["business_id", "entity_type", "entity_id"])
    op.create_index("ix_finance_lineage_classification", "finance_data_lineage", ["business_id", "data_classification"])

    # 3. finance_forecast_actual_variances
    op.create_table(
        "finance_forecast_actual_variances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("forecast_id", sa.String(36), sa.ForeignKey("finance_forecasts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("forecast_item_id", sa.String(36), sa.ForeignKey("finance_forecast_items.id", ondelete="SET NULL"), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("forecast_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("actual_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("variance_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("variance_percent", sa.Numeric(8, 4), nullable=True),
        sa.Column("is_favorable", sa.Boolean(), nullable=False),
        sa.Column("materiality_threshold_exceeded", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_forecast_variances_biz_id", "finance_forecast_actual_variances", ["business_id"])
    op.create_index("ix_forecast_variances_forecast_id", "finance_forecast_actual_variances", ["forecast_id"])
    op.create_index("ix_forecast_variances_biz_cat", "finance_forecast_actual_variances", ["business_id", "category"])
    op.create_index("ix_forecast_variances_period", "finance_forecast_actual_variances", ["forecast_id", "period_start", "period_end"])

    # 4. finance_forecast_revisions
    op.create_table(
        "finance_forecast_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("original_forecast_id", sa.String(36), sa.ForeignKey("finance_forecasts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("revision_reason", sa.Text(), nullable=False),
        sa.Column("revised_by", sa.String(255), nullable=False),
        sa.Column("prior_assumptions", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("new_assumptions", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("prior_snapshot", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_forecast_revisions_biz_id", "finance_forecast_revisions", ["business_id"])
    op.create_index("ix_forecast_revisions_orig_id", "finance_forecast_revisions", ["original_forecast_id"])
    op.create_index("ix_forecast_revisions_orig_rev", "finance_forecast_revisions", ["original_forecast_id", "revision_number"])

    # 5. finance_forecast_accuracy_evaluations
    op.create_table(
        "finance_forecast_accuracy_evaluations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("forecast_type", sa.String(64), nullable=False),
        sa.Column("evaluation_period_start", sa.Date(), nullable=False),
        sa.Column("evaluation_period_end", sa.Date(), nullable=False),
        sa.Column("observation_count", sa.Integer(), nullable=False),
        sa.Column("excluded_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mae", sa.Numeric(18, 4), nullable=True),
        sa.Column("rmse", sa.Numeric(18, 4), nullable=True),
        sa.Column("wape", sa.Numeric(8, 4), nullable=True),
        sa.Column("mape", sa.Numeric(8, 4), nullable=True),
        sa.Column("forecast_bias", sa.Numeric(18, 4), nullable=True),
        sa.Column("directional_accuracy", sa.Numeric(8, 4), nullable=True),
        sa.Column("data_sufficiency", sa.String(32), nullable=False, server_default="SUFFICIENT"),
        sa.Column("formula_metadata", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("known_limitations", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_forecast_accuracy_biz_id", "finance_forecast_accuracy_evaluations", ["business_id"])
    op.create_index("ix_forecast_accuracy_biz_type", "finance_forecast_accuracy_evaluations", ["business_id", "forecast_type"])

    # 6. finance_quality_gate_evaluations
    op.create_table(
        "finance_quality_gate_evaluations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("gate_type", sa.String(64), nullable=False, server_default="INTELLIGENCE_PREFLIGHT"),
        sa.Column("overall_status", sa.String(32), nullable=False),
        sa.Column("checks_summary", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("blocking_reasons", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("warnings", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("evaluated_by", sa.String(255), nullable=False, server_default="SystemQualityGateEngine"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_quality_gate_biz_id", "finance_quality_gate_evaluations", ["business_id"])
    op.create_index("ix_quality_gate_biz_status", "finance_quality_gate_evaluations", ["business_id", "overall_status"])


def downgrade() -> None:
    op.drop_table("finance_quality_gate_evaluations")
    op.drop_table("finance_forecast_accuracy_evaluations")
    op.drop_table("finance_forecast_revisions")
    op.drop_table("finance_forecast_actual_variances")
    op.drop_table("finance_data_lineage")

    op.drop_column("finance_cfo_decisions", "implementation_record")
    op.drop_column("finance_cfo_decisions", "implemented_at")
    op.drop_column("finance_cfo_decisions", "implemented_by")
    op.drop_column("finance_cfo_decisions", "rejection_reason")
    op.drop_column("finance_cfo_decisions", "underlying_data_hash")
    op.drop_column("finance_cfo_decisions", "generation_version")
    op.drop_column("finance_cfo_decisions", "potential_downside")
    op.drop_column("finance_cfo_decisions", "source_metrics")
    op.drop_column("finance_cfo_decisions", "financial_objective")
