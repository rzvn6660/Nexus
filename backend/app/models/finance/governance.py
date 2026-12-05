"""NEXUS Finance Brain — Governance, Quality & Traceability ORM Models (Phase 4D).

Implements data models for:
1. finance_data_lineage: End-to-end evidence provenance and calculation lineage.
2. finance_forecast_actual_variances: Period-by-period forecast-vs-actual tracking.
3. finance_forecast_revisions: Preserved baseline forecasts and revision history.
4. finance_forecast_accuracy_evaluations: Statistical forecast accuracy scorecards.
5. finance_quality_gate_evaluations: Centralized financial intelligence quality assessments.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class FinanceDataLineage(Base, TimestampMixin):
    """End-to-end data lineage and evidence provenance record for financial metrics and models."""

    __tablename__ = "finance_data_lineage"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    entity_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="METRIC, FORECAST, SCENARIO, VALUATION, DECISION, REPORT",
    )
    entity_id: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="ID of the model, metric, or run"
    )
    metric_name: Mapped[str] = mapped_column(
        String(128), nullable=False, doc="Name of the specific metric or model output"
    )
    reporting_period: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="e.g. 2026-Q1, 2026-01-01..2026-12-31"
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="AED", nullable=False
    )
    data_classification: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        doc="ACTUAL, ESTIMATE, FORECAST, ASSUMPTION, SYNTHETIC, UNAVAILABLE",
    )
    source_dataset: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        doc="Source table, file, or synthetic fixture identifier",
    )
    calculation_method: Mapped[str] = mapped_column(
        Text, nullable=False, doc="Formula, mathematical algorithm, or ledger query method"
    )
    policy_version: Mapped[str] = mapped_column(
        String(32), default="v1.0.0", nullable=False, doc="Accounting policy or tax version"
    )
    data_freshness_seconds: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, doc="Seconds since newest underlying transaction timestamp"
    )
    missing_inputs: Mapped[List[str]] = mapped_column(
        JSON, default=list, nullable=False, doc="List of missing or imputed parameters"
    )
    confidence_status: Mapped[str] = mapped_column(
        String(32),
        default="COMPLETE",
        nullable=False,
        doc="COMPLETE, PARTIAL, DEGRADED, INSUFFICIENT",
    )
    model_version: Mapped[str] = mapped_column(
        String(32), default="Phase4D-v1.0", nullable=False
    )
    provenance_metadata: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False, doc="Additional diagnostic lineage details"
    )

    __table_args__ = (
        Index("ix_finance_lineage_biz_entity", "business_id", "entity_type", "entity_id"),
        Index("ix_finance_lineage_classification", "business_id", "data_classification"),
    )


class FinanceForecastActualVariance(Base, TimestampMixin):
    """Period-by-period tracking of forecast projections against realized accounting actuals."""

    __tablename__ = "finance_forecast_actual_variances"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    forecast_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_forecasts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    forecast_item_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("finance_forecast_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="CASH_INFLOW, CASH_OUTFLOW, REVENUE, OPEX, COGS, WORKING_CAPITAL",
    )
    forecast_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    actual_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    variance_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000"), doc="actual - forecast"
    )
    variance_percent: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(8, 4), nullable=True, doc="(variance_amount / forecast_amount) * 100"
    )
    is_favorable: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        doc="True if variance positively impacts cash or profit",
    )
    materiality_threshold_exceeded: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, doc="True if |variance %| > 10% or |variance| > 5,000"
    )
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3), default="AED", nullable=False
    )

    __table_args__ = (
        Index("ix_forecast_variances_biz_cat", "business_id", "category"),
        Index("ix_forecast_variances_period", "forecast_id", "period_start", "period_end"),
    )


class FinanceForecastRevision(Base, TimestampMixin):
    """Historical preservation of forecast runs when revisions occur, preventing overwrite."""

    __tablename__ = "finance_forecast_revisions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    original_forecast_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_forecasts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )
    revision_reason: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    revised_by: Mapped[str] = mapped_column(
        String(255), nullable=False
    )
    prior_assumptions: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    new_assumptions: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    prior_snapshot: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False, doc="Full snapshot of items prior to revision"
    )

    __table_args__ = (
        Index("ix_forecast_revisions_orig_rev", "original_forecast_id", "revision_number"),
    )


class FinanceForecastAccuracyEvaluation(Base, TimestampMixin):
    """Statistical forecast accuracy scorecard (MAE, RMSE, WAPE, MAPE, Bias, Directional)."""

    __tablename__ = "finance_forecast_accuracy_evaluations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    forecast_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        doc="THIRTEEN_WEEK_CASH, MONTHLY_ROLLING, THREE_STATEMENT",
    )
    evaluation_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    evaluation_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    observation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    excluded_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mae: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    rmse: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    wape: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 4), nullable=True)
    mape: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(8, 4), nullable=True, doc="None if any actual == 0"
    )
    forecast_bias: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True, doc="Mean error: >0 overforecast, <0 underforecast"
    )
    directional_accuracy: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(8, 4), nullable=True, doc="Percentage of periods where change direction matched"
    )
    data_sufficiency: Mapped[str] = mapped_column(
        String(32),
        default="SUFFICIENT",
        nullable=False,
        doc="SUFFICIENT, INSUFFICIENT, LOW_SAMPLE",
    )
    formula_metadata: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    known_limitations: Mapped[List[str]] = mapped_column(
        JSON, default=list, nullable=False
    )

    __table_args__ = (
        Index("ix_forecast_accuracy_biz_type", "business_id", "forecast_type"),
    )


class FinanceQualityGateEvaluation(Base, TimestampMixin):
    """Centralized financial intelligence quality gate audit run."""

    __tablename__ = "finance_quality_gate_evaluations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False
    )
    gate_type: Mapped[str] = mapped_column(
        String(64),
        default="INTELLIGENCE_PREFLIGHT",
        nullable=False,
        doc="INTELLIGENCE_PREFLIGHT, CLOSING_GATE, FORECAST_GATE, VALUATION_GATE",
    )
    overall_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        doc="READY, READY_WITH_WARNINGS, INSUFFICIENT_DATA, BLOCKED, DATA_UNAVAILABLE, REQUIRES_REVIEW",
    )
    checks_summary: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    blocking_reasons: Mapped[List[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    warnings: Mapped[List[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    is_blocked: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    evaluated_by: Mapped[str] = mapped_column(
        String(255), default="SystemQualityGateEngine", nullable=False
    )

    __table_args__ = (
        Index("ix_quality_gate_biz_status", "business_id", "overall_status"),
    )
