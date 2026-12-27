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
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.bi_saved_report import BISavedReport
from app.schemas.bi_unified import (
    CustomerPerformanceResponse,
    PredictiveTrendsResponse,
    RetentionFinancialBridgeResponse,
    UnifiedExecutiveOverviewResponse,
)
from app.core.auth import FinanceAuthContext, require_finance_operator, require_finance_read
from app.services.bi.cross_module_bi_service import (
    CrossModuleBiError,
    CrossModuleBiForbiddenError,
    CrossModuleBIService,
)
from app.services.bi.cross_module_metrics import get_metric_catalog
from app.services.bi.unified_bi_service import UnifiedBIService
from app.services.crm_service import CrmService
from app.schemas.crm import CrmBiSummaryOut
from app.schemas.procurement import ProcurementBiSummaryOut
from app.services.procurement_service import ProcurementService
from app.schemas.inventory_ops import InventoryBiSummaryOut
from app.services.inventory_ops_service import InventoryOpsService
from app.schemas.hr import HrBiSummaryOut
from app.services.hr_service import HrService
from app.schemas.projects import ProjectsBiSummaryOut
from app.services.projects_service import ProjectsService
from app.services.approval_engine_service import ApprovalEngineService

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
    "/{business_id}/crm-contracts",
    response_model=CrmBiSummaryOut,
    summary="CRM Pipeline, Forecasts & Contract Commitments (Distinct from Recognized Revenue)",
)
def get_bi_crm_contracts_summary(
    business_id: str,
    as_of_date: Optional[date] = Query(None, description="Cutoff date for renewal/expiry evaluation"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> CrmBiSummaryOut:
    """Return tenant-scoped CRM & contract metrics without blending forecasts into recognized revenue."""
    return CrmService.get_bi_summary(db, business_id=auth_ctx.business.id, as_of_date=as_of_date)


@router.get(
    "/{business_id}/procurement",
    response_model=ProcurementBiSummaryOut,
    summary="Procurement Spend Funnel (Requested / Approved / Ordered / Received / Invoiced / Paid)",
)
def get_bi_procurement_summary(
    business_id: str,
    as_of_date: Optional[date] = Query(None, description="Cutoff date for overdue PO evaluation"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> ProcurementBiSummaryOut:
    """Return tenant-scoped procurement BI distinguishing draft PRs from committed PO spend."""
    return ProcurementService.get_bi_summary(db, business_id=auth_ctx.business.id, as_of_date=as_of_date)


@router.get(
    "/{business_id}/inventory",
    response_model=InventoryBiSummaryOut,
    summary="Multi-Warehouse Inventory Balances, Availability & Operational Valuation",
)
def get_bi_inventory_summary(
    business_id: str,
    as_of_date: Optional[date] = Query(None, description="Cutoff date for valuation summary"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> InventoryBiSummaryOut:
    """Return tenant-scoped operational inventory BI strictly separated from GL-posted balances."""
    return InventoryOpsService.get_bi_summary(db, business_id=auth_ctx.business.id, as_of_date=as_of_date)


@router.get(
    "/{business_id}/hr",
    response_model=HrBiSummaryOut,
    summary="Privacy-Aware HR, Headcount, Leave, Attendance & Aggregated Payroll BI",
)
def get_bi_hr_summary(
    business_id: str,
    as_of_date: Optional[date] = Query(None, description="Cutoff date for HR reporting"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> HrBiSummaryOut:
    """Return aggregated HR & payroll BI with server-side payroll masking for non-owner/admin roles."""
    return HrService.get_bi_summary(
        db,
        business_id=auth_ctx.business.id,
        actor_role=auth_ctx.role,
        as_of_date=as_of_date,
    )


@router.get(
    "/{business_id}/projects",
    response_model=ProjectsBiSummaryOut,
    summary="Projects Portfolio, Progress, Hours & Operational Cost BI (Non-GL)",
)
def get_bi_projects_summary(
    business_id: str,
    as_of_date: Optional[date] = Query(None, description="Cutoff date for overdue tasks and reporting"),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> ProjectsBiSummaryOut:
    """Return tenant-scoped project portfolio metrics without automatic revenue recognition."""
    return ProjectsService.get_bi_summary(db, business_id=auth_ctx.business.id, as_of_date=as_of_date)


@router.get(
    "/{business_id}/approvals",
    summary="Universal Approval Engine Metrics, SLA Turnaround & Bottlenecks",
)
def get_bi_approvals_summary(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return tenant-scoped approval BI excluding cancelled workflows and duplicate votes."""
    return ApprovalEngineService.get_bi_summary(db, business_id=auth_ctx.business.id)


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


# ======================================================================
# WP-46: Unified Cross-Module BI, Executive Intelligence & Data Quality
# ======================================================================
class SavedReportIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    report_key: str = Field(..., min_length=1, max_length=48)
    description: Optional[str] = None
    filters_json: dict[str, Any] = Field(default_factory=dict)
    columns_json: list[str] = Field(default_factory=list)
    is_shared: bool = False


@router.get("/{business_id}/metrics", summary="Governed Cross-Module Metric Dictionary (AI-Ready Metadata)")
def get_bi_metric_catalog(
    business_id: str,
    domain: Optional[str] = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
) -> list[dict[str, Any]]:
    is_hr = auth_ctx.role.lower() in ("owner", "admin")
    return get_metric_catalog(domain=domain, is_hr_authorized=is_hr)


@router.get("/{business_id}/executive", summary="WP-46 Executive Intelligence Across All Modules")
def get_bi_executive_intelligence(
    business_id: str,
    period_start: Optional[date] = Query(None),
    period_end: Optional[date] = Query(None),
    currency: Optional[str] = Query(None),
    department_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    customer_id: Optional[str] = Query(None),
    supplier_id: Optional[str] = Query(None),
    warehouse_id: Optional[str] = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return CrossModuleBIService.get_executive_intelligence(
            db, business_id=auth_ctx.business.id, actor_role=auth_ctx.role,
            period_start=period_start, period_end=period_end, currency=currency,
            department_id=department_id, project_id=project_id,
            customer_id=customer_id, supplier_id=supplier_id, warehouse_id=warehouse_id,
        )
    except CrossModuleBiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{business_id}/cross-module", summary="Customer-to-Contract-to-Project-to-Cost Lineage & Payroll Reconciliation")
def get_bi_cross_module_lineage(
    business_id: str,
    project_id: Optional[str] = Query(None),
    customer_id: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return CrossModuleBIService.get_cross_module_lineage(
        db, business_id=auth_ctx.business.id, actor_role=auth_ctx.role,
        project_id=project_id, customer_id=customer_id, page=page, page_size=page_size,
    )


@router.get("/{business_id}/drilldown/{metric_id}", summary="Server-Side Paginated Metric Source Drill-Down")
def get_bi_metric_drilldown(
    business_id: str,
    metric_id: str,
    currency: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return CrossModuleBIService.get_drilldown(
            db, business_id=auth_ctx.business.id, metric_id=metric_id, actor_role=auth_ctx.role,
            currency=currency, status_filter=status_filter, page=page, page_size=page_size,
        )
    except CrossModuleBiForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except CrossModuleBiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{business_id}/data-quality", summary="Read-Only BI Data Quality & Reconciliation Diagnostics")
def get_bi_data_quality(
    business_id: str,
    as_of_date: Optional[date] = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return CrossModuleBIService.get_data_quality_report(db, business_id=auth_ctx.business.id, as_of_date=as_of_date)


@router.get("/{business_id}/reports/saved", summary="List Saved BI Report Configurations")
def list_saved_bi_reports(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = CrossModuleBIService.list_saved_reports(db, business_id=auth_ctx.business.id, user_id=auth_ctx.user.id)
    return [
        {
            "id": r.id, "name": r.name, "report_key": r.report_key,
            "description": r.description, "filters_json": r.filters_json,
            "columns_json": r.columns_json, "is_shared": r.is_shared, "created_by": r.created_by,
        }
        for r in rows
    ]


@router.post("/{business_id}/reports/saved", status_code=status.HTTP_201_CREATED, summary="Save BI Report Configuration")
def create_saved_bi_report(
    business_id: str,
    payload: SavedReportIn,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rec = BISavedReport(
        organization_id=auth_ctx.organization_id,
        business_id=auth_ctx.business.id,
        name=payload.name.strip(),
        report_key=payload.report_key.strip().lower(),
        description=payload.description,
        filters_json=payload.filters_json,
        columns_json=payload.columns_json,
        is_shared=payload.is_shared,
        created_by=auth_ctx.user.id,
    )
    db.add(rec)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Saved report with this name already exists.")
    return {"id": rec.id, "name": rec.name, "report_key": rec.report_key, "is_shared": rec.is_shared}


@router.delete("/{business_id}/reports/saved/{report_id}", summary="Delete Saved BI Report Configuration")
def delete_saved_bi_report(
    business_id: str,
    report_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    rec = db.get(BISavedReport, report_id)
    if not rec or rec.business_id != auth_ctx.business.id:
        raise HTTPException(status_code=404, detail="Saved report not found.")
    db.delete(rec)
    db.commit()
    return {"deleted": report_id}


@router.get("/{business_id}/reports/{report_key}/export", summary="Formula-Safe Audited CSV Report Export")
def export_bi_report_csv(
    business_id: str,
    report_key: str,
    period_start: Optional[date] = Query(None),
    period_end: Optional[date] = Query(None),
    currency: Optional[str] = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    try:
        fname, content = CrossModuleBIService.export_report_csv(
            db, business_id=auth_ctx.business.id, report_key=report_key,
            actor_id=auth_ctx.user.id, actor_role=auth_ctx.role,
            period_start=period_start, period_end=period_end, currency=currency,
        )
        return StreamingResponse(
            iter([content]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except CrossModuleBiForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except CrossModuleBiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
