"""Financial Intelligence & CFO Decision Engine Schema (Phase 4C).

Revision ID: 032_finance_intelligence_and_cfo_engine
Revises: 031_finance_operational_subledgers
Create Date: 2026-11-20

Implements the persistence layer for NEXUS Finance Brain Phase 4C:
1. finance_budgets: FP&A annual and monthly budget packages with approval workflow.
2. finance_budget_lines: Period-specific line items categorized by COA and financial group.
3. finance_forecasts: Rolling 13-week cash and monthly liquidity forecasts.
4. finance_forecast_items: Periodic projected cash flows by category and confidence.
5. finance_scenarios: Strategic what-if simulation scenarios.
6. finance_scenario_assumptions: Driver assumptions for scenario modeling.
7. finance_financial_health_snapshots: Persisted multi-dimension CFO health radar scores.
8. finance_financial_anomalies: Control breaches and investigative anomaly signals.
9. finance_valuation_models: Institutional DCF and multiples valuation analyses.
10. finance_cfo_decisions: Structured CFO decision recommendations with human-in-the-loop tracking.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "032_finance_intelligence_and_cfo_engine"
down_revision: Union[str, None] = "031_finance_operational_subledgers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. finance_budgets
    op.create_table(
        "finance_budgets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("budget_type", sa.String(32), nullable=False, server_default="ANNUAL"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DRAFT"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="AED"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("approved_by", sa.String(255), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "name", "version", name="uq_finance_budgets_biz_name_ver"),
    )
    op.create_index("ix_finance_budgets_biz_id", "finance_budgets", ["business_id"])
    op.create_index("ix_finance_budgets_biz_year", "finance_budgets", ["business_id", "fiscal_year"])
    op.create_index("ix_finance_budgets_status", "finance_budgets", ["business_id", "status"])

    # 2. finance_budget_lines
    op.create_table(
        "finance_budget_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("budget_id", sa.String(36), sa.ForeignKey("finance_budgets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_month", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("account_category", sa.String(64), nullable=False),
        sa.Column("department", sa.String(64), nullable=True),
        sa.Column("budgeted_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_budget_lines_budget_id", "finance_budget_lines", ["budget_id"])
    op.create_index("ix_finance_budget_lines_account_id", "finance_budget_lines", ["account_id"])
    op.create_index("ix_budget_lines_month_cat", "finance_budget_lines", ["budget_id", "period_month", "account_category"])

    # 3. finance_forecasts
    op.create_table(
        "finance_forecasts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("forecast_type", sa.String(32), nullable=False, server_default="THIRTEEN_WEEK_CASH"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("scenario_name", sa.String(64), nullable=False, server_default="BASE"),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=False, server_default="0.8500"),
        sa.Column("assumptions_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_forecasts_biz_id", "finance_forecasts", ["business_id"])
    op.create_index("ix_finance_forecasts_biz_type", "finance_forecasts", ["business_id", "forecast_type"])

    # 4. finance_forecast_items
    op.create_table(
        "finance_forecast_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("forecast_id", sa.String(36), sa.ForeignKey("finance_forecasts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_index", sa.Integer(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("expected_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("contractual_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("confidence_level", sa.String(32), nullable=False, server_default="HIGH"),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_forecast_items_forecast_id", "finance_forecast_items", ["forecast_id"])
    op.create_index("ix_forecast_items_period_cat", "finance_forecast_items", ["forecast_id", "period_index", "category"])

    # 5. finance_scenarios
    op.create_table(
        "finance_scenarios",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("scenario_type", sa.String(32), nullable=False, server_default="CUSTOM"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "name", name="uq_finance_scenarios_biz_name"),
    )
    op.create_index("ix_finance_scenarios_biz_id", "finance_scenarios", ["business_id"])

    # 6. finance_scenario_assumptions
    op.create_table(
        "finance_scenario_assumptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scenario_id", sa.String(36), sa.ForeignKey("finance_scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("driver_name", sa.String(64), nullable=False),
        sa.Column("value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("unit", sa.String(32), nullable=False, server_default="PERCENTAGE"),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_scenario_assumptions_scenario_id", "finance_scenario_assumptions", ["scenario_id"])

    # 7. finance_financial_health_snapshots
    op.create_table(
        "finance_financial_health_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("period_id", sa.String(36), nullable=True),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("profitability_score", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("liquidity_score", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("solvency_score", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("efficiency_score", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("overall_score", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("metrics_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("data_sufficiency_status", sa.String(32), nullable=False, server_default="COMPLETE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_health_biz_id", "finance_financial_health_snapshots", ["business_id"])
    op.create_index("ix_health_snapshots_biz_date", "finance_financial_health_snapshots", ["business_id", "as_of_date"])

    # 8. finance_financial_anomalies
    op.create_table(
        "finance_financial_anomalies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False, server_default="WARNING"),
        sa.Column("rule_name", sa.String(100), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("affected_account_id", sa.String(36), nullable=True),
        sa.Column("period_date", sa.Date(), nullable=True),
        sa.Column("observed_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("expected_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("variance", sa.Numeric(18, 4), nullable=True),
        sa.Column("evidence_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("investigation_recommendation", sa.Text(), nullable=False),
        sa.Column("false_positive_risk", sa.Text(), nullable=False),
        sa.Column("resolution_status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_anomalies_biz_id", "finance_financial_anomalies", ["business_id"])
    op.create_index("ix_anomalies_biz_severity_status", "finance_financial_anomalies", ["business_id", "severity", "resolution_status"])

    # 9. finance_valuation_models
    op.create_table(
        "finance_valuation_models",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("valuation_date", sa.Date(), nullable=False),
        sa.Column("methodology", sa.String(64), nullable=False, server_default="DCF"),
        sa.Column("discount_rate_wacc", sa.Numeric(8, 4), nullable=False, server_default="0.1200"),
        sa.Column("terminal_growth_rate", sa.Numeric(8, 4), nullable=False, server_default="0.0250"),
        sa.Column("forecast_years", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("enterprise_value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("equity_value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("sensitivity_matrix", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("assumptions_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("disclaimer", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_valuation_biz_id", "finance_valuation_models", ["business_id"])
    op.create_index("ix_valuation_biz_date", "finance_valuation_models", ["business_id", "valuation_date"])

    # 10. finance_cfo_decisions
    op.create_table(
        "finance_cfo_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("business_problem", sa.Text(), nullable=False),
        sa.Column("financial_evidence", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("supporting_calculations", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("expected_benefit", sa.Numeric(18, 4), nullable=True),
        sa.Column("benefit_description", sa.Text(), nullable=True),
        sa.Column("estimated_cost", sa.Numeric(18, 4), nullable=True),
        sa.Column("cost_description", sa.Text(), nullable=True),
        sa.Column("risks", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("assumptions", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=False, server_default="0.9000"),
        sa.Column("data_sufficiency", sa.String(32), nullable=False, server_default="COMPLETE"),
        sa.Column("alternatives", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("requires_human_approval", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("approval_status", sa.String(32), nullable=False, server_default="PENDING_APPROVAL"),
        sa.Column("approved_by", sa.String(255), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome_tracked", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_finance_decisions_biz_id", "finance_cfo_decisions", ["business_id"])
    op.create_index("ix_cfo_decisions_biz_status", "finance_cfo_decisions", ["business_id", "approval_status"])


def downgrade() -> None:
    op.drop_table("finance_cfo_decisions")
    op.drop_table("finance_valuation_models")
    op.drop_table("finance_financial_anomalies")
    op.drop_table("finance_financial_health_snapshots")
    op.drop_table("finance_scenario_assumptions")
    op.drop_table("finance_scenarios")
    op.drop_table("finance_forecast_items")
    op.drop_table("finance_forecasts")
    op.drop_table("finance_budget_lines")
    op.drop_table("finance_budgets")
