"""NEXUS Phase 5 — Unified Business Intelligence & Predictive Decision Support Models.

Defines persistence structures for:
1. BIExecutiveSnapshot: Comprehensive periodic executive workspace snapshots answering the
   eight core business questions, integrating financial metrics, customer retention health,
   revenue drivers, risk alerts, and pending governance decisions.
2. BIPredictiveTrend: Statistical trend projections with confidence bands, seasonality indices,
   driver decomposition, and data sufficiency disclosures.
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
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class BIExecutiveSnapshot(Base, TimestampMixin):
    """Periodic executive workspace snapshot synthesizing financial, sales, and customer retention metrics."""

    __tablename__ = "bi_executive_snapshots"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    snapshot_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True, doc="Evaluation cutoff date"
    )
    reporting_period: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="e.g. 2026-Q1, 2026-03"
    )
    topline_revenue: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    gross_profit: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True, doc="Gross profit from GL/costed sales; NULL if costs missing"
    )
    net_profit: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True, doc="Net operating income from GL"
    )
    cash_balance: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False, doc="Cash and equivalents"
    )
    runway_months: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(8, 2), nullable=True, doc="Estimated operational cash runway in months"
    )
    repeat_revenue_share: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0.0000"), nullable=False, doc="Share of revenue from repeat buyers (0.0 to 1.0)"
    )
    total_customers: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    at_risk_customers_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, doc="Repeat buyers in CRITICAL or HIGH risk tier"
    )
    revenue_at_risk: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    pending_cfo_decisions_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    pending_retention_actions_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    data_sufficiency: Mapped[str] = mapped_column(
        String(32), default="COMPLETE", nullable=False, doc="COMPLETE, PARTIAL, INSUFFICIENT"
    )
    data_classification: Mapped[str] = mapped_column(
        String(32), default="ACTUAL", nullable=False, doc="ACTUAL, ESTIMATE, FORECAST, SYNTHETIC"
    )
    provenance_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="SHA-256 evidence fingerprint"
    )
    executive_summary_payload: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False, doc="Detailed responses to the 8 core executive questions"
    )

    __table_args__ = (
        Index("ix_bi_exec_snapshots_biz_date", "business_id", "snapshot_date"),
        Index("ix_bi_exec_snapshots_biz_period", "business_id", "reporting_period"),
    )


class BIPredictiveTrend(Base, TimestampMixin):
    """Statistical predictive trend projection with confidence bands and driver decomposition."""

    __tablename__ = "bi_predictive_trends"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business ownership"
    )
    trend_type: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="REVENUE_TRAJECTORY, CUSTOMER_CADENCE, PRODUCT_DEMAND, CHURN_VELOCITY"
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    observed_value: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 4), nullable=True, doc="Historical actual value if period completed"
    )
    predicted_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="Projected mean value"
    )
    confidence_lower: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="Lower bound of 95% confidence interval"
    )
    confidence_upper: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, doc="Upper bound of 95% confidence interval"
    )
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0.8500"), nullable=False
    )
    seasonality_index: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(6, 4), nullable=True, doc="Seasonality adjustment factor (e.g. 1.15 for peak month)"
    )
    driver_decomposition: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False, doc="Volume effect, pricing effect, retention effect contributions"
    )
    data_sufficiency: Mapped[str] = mapped_column(
        String(32), default="SUFFICIENT", nullable=False, doc="SUFFICIENT, INSUFFICIENT"
    )
    known_limitations: Mapped[List[str]] = mapped_column(
        JSON, default=list, nullable=False, doc="Assumptions, unobserved factors, causal caveats"
    )

    __table_args__ = (
        Index("ix_bi_predictive_trends_biz_type", "business_id", "trend_type"),
        Index("ix_bi_predictive_trends_period", "business_id", "period_start", "period_end"),
    )
