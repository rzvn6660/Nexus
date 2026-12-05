"""NEXUS Phase 5 — Unified Business Intelligence & Predictive Decision Support API Endpoints.

Exposes REST APIs for:
1. GET /api/v1/bi/{business_id}/overview
   The unified executive command workspace answering the eight foundational questions.
2. GET /api/v1/bi/{business_id}/predictive-trends
   Statistical projections, 95% confidence bands, seasonality, and accuracy scorecards.
3. GET /api/v1/bi/{business_id}/customer-performance
   Cross-segment performance, repeat purchase dynamics, and cost-aware lifetime value.
4. GET /api/v1/bi/{business_id}/retention-bridge
   Direct connection between customer retention interventions and financial ledger outcomes.
"""

from datetime import date
import logging
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.bi_unified import (
    CustomerPerformanceResponse,
    PredictiveTrendsResponse,
    RetentionFinancialBridgeResponse,
    UnifiedExecutiveOverviewResponse,
)
from app.core.auth import FinanceAuthContext, require_finance_read
from app.services.bi.unified_bi_service import UnifiedBIService

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(require_finance_read)])


@router.get(
    "/{business_id}/overview",
    response_model=UnifiedExecutiveOverviewResponse,
    summary="Unified Executive Workspace Overview (The Eight Core Questions)",
)
def get_unified_executive_overview(
    business_id: str,
    as_of_date: Optional[date] = Query(None, description="Cutoff date for evaluation"),
    persist: bool = Query(True, description="Whether to persist an immutable BI executive snapshot"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Return the synthesized executive command workspace connecting finance, sales, and retention."""
    try:
        effective_persist = persist and not auth_ctx.is_read_only
        res = UnifiedBIService.get_unified_executive_overview(
            db=db,
            business_id=business_id,
            as_of_date=as_of_date,
            persist_snapshot=effective_persist,
        )
        if effective_persist:
            db.commit()
        return res
    except Exception:
        db.rollback()
        logger.exception("Failed to generate executive overview for business_id=%s", business_id)
        raise HTTPException(status_code=500, detail="Failed to generate executive overview.")


@router.get(
    "/{business_id}/predictive-trends",
    response_model=PredictiveTrendsResponse,
    summary="Predictive Sales & Revenue Trends with Confidence Bands",
)
def get_predictive_trends(
    business_id: str,
    horizon_months: int = Query(6, ge=1, le=24, description="Forecast horizon in months"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Return multi-period sales trajectory, 95% confidence intervals, seasonality, and driver analysis."""
    try:
        return UnifiedBIService.get_predictive_trends(
            db=db,
            business_id=business_id,
            horizon_months=horizon_months,
        )
    except Exception:
        logger.exception("Failed to calculate predictive trends for business_id=%s", business_id)
        raise HTTPException(status_code=500, detail="Failed to calculate predictive trends.")


@router.get(
    "/{business_id}/customer-performance",
    response_model=CustomerPerformanceResponse,
    summary="Customer Segment Performance & Lifetime Value",
)
def get_customer_performance(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Return cross-segment analysis, repeat customer contribution, and cost-aware lifetime value."""
    try:
        return UnifiedBIService.get_customer_performance_and_clv(
            db=db,
            business_id=business_id,
        )
    except Exception:
        logger.exception("Failed to analyze customer performance for business_id=%s", business_id)
        raise HTTPException(status_code=500, detail="Failed to analyze customer performance.")


@router.get(
    "/{business_id}/retention-bridge",
    response_model=RetentionFinancialBridgeResponse,
    summary="Customer Retention to Financial Performance Bridge",
)
def get_retention_financial_bridge(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Return customer churn risk directly connected to financial revenue at risk and intervention outcomes."""
    try:
        return UnifiedBIService.get_retention_financial_bridge(
            db=db,
            business_id=business_id,
        )
    except Exception:
        logger.exception("Failed to calculate retention-financial bridge for business_id=%s", business_id)
        raise HTTPException(status_code=500, detail="Failed to calculate retention-financial bridge.")
