"""FastAPI REST API endpoints for NEXUS Finance Brain Intelligence & CFO Engine (Phase 4C)."""

import io
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    FinanceAuthContext,
    require_finance_approver,
    require_finance_operator,
    require_finance_owner,
    require_finance_read,
)
from app.core.database import get_db
from app.models.finance.governance import FinanceQualityGateEvaluation
from app.schemas.finance_intelligence import (
    AnomalyScanRequest,
    AnomalyScanResponse,
    BudgetApprovalRequest,
    BudgetCreateRequest,
    BudgetResponse,
    BudgetRevisionRequest,
    BudgetVarianceRequest,
    BudgetVarianceResponse,
    CFOBriefRequest,
    CFOBriefResponse,
    CFODecisionApprovalRequest,
    CFODecisionCreateRequest,
    CFODecisionImplementRequest,
    CFODecisionOutcomeRequest,
    CFODecisionRejectionRequest,
    CFODecisionResponse,
    ForecastAccuracyRequest,
    ForecastAccuracyResponse,
    ForecastReconcileRequest,
    ForecastRevisionRequest,
    ForecastRevisionResponse,
    ForecastVarianceItemResponse,
    HealthRadarRequest,
    HealthRadarResponse,
    LineageRecordResponse,
    QualityGateEvaluateRequest,
    QualityGateResponse,
    ScenarioComparisonResponse,
    ScenarioSimulateRequest,
    ThirteenWeekForecastRequest,
    ThirteenWeekForecastResponse,
    ThreeStatementModelRequest,
    ThreeStatementModelResponse,
    UnitEconomicsRequest,
    UnitEconomicsResponse,
    ValuationDCFRequest,
    ValuationDCFResponse,
    WorkingCapitalRequest,
    WorkingCapitalResponse,
)
from app.services.finance.cash_flow_forecasting_service import CashFlowForecastingService
from app.services.finance.cfo_decision_engine import CFODecisionEngine, CFODecisionError
from app.services.finance.cfo_radar_service import CFORadarService
from app.services.finance.financial_anomaly_service import FinancialAnomalyService
from app.services.finance.forecast_accuracy_service import ForecastAccuracyService
from app.services.finance.forecast_tracking_service import (
    ForecastTrackingError,
    ForecastTrackingService,
)
from app.services.finance.fpa_budgeting_service import FPABudgetError, FPABudgetingService
from app.services.finance.lineage_provenance_service import LineageProvenanceService
from app.services.finance.management_intelligence_service import ManagementIntelligenceService
from app.services.finance.management_reporting_service import ManagementReportingService
from app.services.finance.quality_gate_service import QualityGateBlockedError, QualityGateService
from app.services.finance.scenario_simulator_service import ScenarioSimulatorService
from app.services.finance.three_statement_model_service import ThreeStatementModelService
from app.services.finance.unit_economics_service import UnitEconomicsService
from app.services.finance.valuation_service import ValuationService
from app.services.finance.working_capital_service import WorkingCapitalService

router = APIRouter(dependencies=[Depends(require_finance_read)])


# ==============================================================================
# CFO HEALTH RADAR
# ==============================================================================

@router.post("/{business_id}/health-radar", response_model=HealthRadarResponse)
def get_cfo_health_radar(
    business_id: str,
    payload: HealthRadarRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Compute 4-pillar financial health assessment across Profitability, Liquidity, Solvency, and Efficiency."""
    try:
        report = CFORadarService.compute_health_radar(
            db=db,
            business_id=business_id,
            period_start=payload.period_start,
            period_end=payload.period_end,
            comparison_period_start=payload.comparison_period_start,
            comparison_period_end=payload.comparison_period_end,
            thresholds=payload.thresholds,
            save_snapshot=payload.save_snapshot,
        )
        db.commit()
        return report.to_dict()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# FP&A BUDGETING
# ==============================================================================

@router.post("/{business_id}/budgets", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    business_id: str,
    payload: BudgetCreateRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a new budget package in DRAFT status."""
    try:
        lines_data = [l.model_dump() for l in payload.lines]
        budget = FPABudgetingService.create_budget(
            db=db,
            business_id=business_id,
            name=payload.name,
            fiscal_year=payload.fiscal_year,
            budget_type=payload.budget_type,
            currency=payload.currency,
            notes=payload.notes,
            lines_data=lines_data,
        )
        db.commit()
        return budget
    except FPABudgetError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/budgets/{budget_id}/approve", response_model=BudgetResponse)
def approve_budget(
    business_id: str,
    budget_id: str,
    payload: BudgetApprovalRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Record formal management approval for a budget."""
    try:
        budget = FPABudgetingService.approve_budget(
            db=db,
            business_id=business_id,
            budget_id=budget_id,
            approver_name=auth_ctx.actor_id,
        )
        db.commit()
        return budget
    except FPABudgetError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/budgets/{budget_id}/revision", response_model=BudgetResponse)
def create_budget_revision(
    business_id: str,
    budget_id: str,
    payload: BudgetRevisionRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Create a new version revision from an existing budget package."""
    try:
        new_rev = FPABudgetingService.create_revision(
            db=db,
            business_id=business_id,
            budget_id=budget_id,
            revision_notes=payload.revision_notes,
        )
        db.commit()
        return new_rev
    except FPABudgetError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/budgets/variance", response_model=BudgetVarianceResponse)
def compute_budget_variance(
    business_id: str,
    payload: BudgetVarianceRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Compute budget versus actual performance with root-cause variance diagnostics."""
    try:
        rpt = FPABudgetingService.compute_budget_variance(
            db=db,
            business_id=business_id,
            budget_id=payload.budget_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return rpt.to_dict()
    except FPABudgetError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# THREE-STATEMENT MODEL
# ==============================================================================

@router.post("/{business_id}/three-statement-model", response_model=ThreeStatementModelResponse)
def run_three_statement_model(
    business_id: str,
    payload: ThreeStatementModelRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
) -> Any:
    """Run forward dynamic 3-statement financial simulation with circular convergence safeguards."""
    res = ThreeStatementModelService.run_projection(
        business_id=business_id,
        base_revenue=payload.base_revenue,
        revenue_growth_rate=payload.revenue_growth_rate,
        cogs_percent_of_rev=payload.cogs_percent_of_rev,
        opex_percent_of_rev=payload.opex_percent_of_rev,
        dso_days=payload.dso_days,
        dio_days=payload.dio_days,
        dpo_days=payload.dpo_days,
        tax_rate=payload.tax_rate,
        interest_rate=payload.interest_rate,
        annual_capex=payload.annual_capex,
        depreciation_rate=payload.depreciation_rate,
        starting_cash=payload.starting_cash,
        starting_ar=payload.starting_ar,
        starting_inventory=payload.starting_inventory,
        starting_ppe=payload.starting_ppe,
        starting_accum_depr=payload.starting_accum_depr,
        starting_ap=payload.starting_ap,
        starting_debt=payload.starting_debt,
        starting_equity=payload.starting_equity,
        starting_retained_earnings=payload.starting_retained_earnings,
        dividend_payout_ratio=payload.dividend_payout_ratio,
        projection_years=payload.projection_years,
        use_circular_solver=payload.use_circular_solver,
        start_year=payload.start_year,
    )
    if res.model_status == "FAILED_NON_CONVERGENCE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=res.to_dict(),
        )
    return res.to_dict()


# ==============================================================================
# CASH FORECASTING & WORKING CAPITAL
# ==============================================================================

@router.post("/{business_id}/cash-forecast", response_model=ThirteenWeekForecastResponse)
def generate_cash_forecast(
    business_id: str,
    payload: ThirteenWeekForecastRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Generate 13-week direct cash flow forecast from open subledgers and recurring commitments."""
    try:
        res = CashFlowForecastingService.generate_thirteen_week_forecast(
            db=db,
            business_id=business_id,
            as_of_date=payload.as_of_date,
            scenario_name=payload.scenario_name,
            minimum_cash_buffer=payload.minimum_cash_buffer,
            recurring_weekly_payroll=payload.recurring_weekly_payroll,
            recurring_weekly_opex=payload.recurring_weekly_opex,
            persist_in_db=payload.persist_in_db,
        )
        if payload.persist_in_db:
            db.commit()
        return res.to_dict()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/working-capital", response_model=WorkingCapitalResponse)
def analyze_working_capital(
    business_id: str,
    payload: WorkingCapitalRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Analyze Cash Conversion Cycle and identify working capital drags and optimization levers."""
    try:
        res = WorkingCapitalService.analyze_working_capital(
            db=db,
            business_id=business_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return res.to_dict()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# SCENARIOS & UNIT ECONOMICS
# ==============================================================================

@router.post("/{business_id}/scenarios/compare", response_model=ScenarioComparisonResponse)
def compare_scenarios_and_sensitivity(
    business_id: str,
    payload: ScenarioSimulateRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Simulate Base, Optimistic, and Pessimistic scenarios plus 5x5 sensitivity matrix."""
    try:
        res = ScenarioSimulatorService.run_suite_and_sensitivity(
            db=db,
            business_id=business_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return res.to_dict()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/unit-economics", response_model=UnitEconomicsResponse)
def compute_unit_economics(
    business_id: str,
    payload: UnitEconomicsRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Compute contribution margin, break-even revenue, and concentration metrics (Migration 027 safe)."""
    try:
        res = UnitEconomicsService.compute_unit_economics(
            db=db,
            business_id=business_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return res.to_dict()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# ANOMALIES & VALUATION
# ==============================================================================

@router.post("/{business_id}/anomalies/scan", response_model=AnomalyScanResponse)
def run_financial_anomaly_scan(
    business_id: str,
    payload: AnomalyScanRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Scan journal records and subledgers for deterministic control breaches and Benford forensic signals."""
    try:
        res = FinancialAnomalyService.run_anomaly_scan(
            db=db,
            business_id=business_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            persist_alerts=payload.persist_alerts,
        )
        if payload.persist_alerts:
            db.commit()
        return res.to_dict()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/valuation/dcf", response_model=ValuationDCFResponse)
def run_dcf_valuation(
    business_id: str,
    payload: ValuationDCFRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Execute 5-year DCF corporate valuation model with Gordon Growth terminal value and sensitivity."""
    try:
        res = ValuationService.compute_dcf_valuation(
            db=db,
            business_id=business_id,
            as_of_date=payload.as_of_date,
            base_ebit=payload.base_ebit,
            revenue_growth_rate=payload.revenue_growth_rate,
            annual_depreciation=payload.annual_depreciation,
            annual_capex=payload.annual_capex,
            annual_delta_nwc=payload.annual_delta_nwc,
            tax_rate=payload.tax_rate,
            discount_rate_wacc=payload.discount_rate_wacc,
            terminal_growth_rate=payload.terminal_growth_rate,
            forecast_horizon_years=payload.forecast_horizon_years,
            persist_in_db=payload.persist_in_db,
        )
        if payload.persist_in_db:
            db.commit()
        return res.to_dict()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# CFO DECISION CENTRE
# ==============================================================================

@router.get("/{business_id}/decisions", response_model=List[CFODecisionResponse])
def list_cfo_decisions(
    business_id: str,
    approval_status: Optional[str] = Query(None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """List structured CFO recommendations and their approval status."""
    return CFODecisionEngine.list_decisions(
        db=db, business_id=business_id, approval_status=approval_status
    )


@router.post("/{business_id}/decisions/{decision_id}/approve", response_model=CFODecisionResponse)
def approve_cfo_decision(
    business_id: str,
    decision_id: str,
    payload: CFODecisionApprovalRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_owner),
    db: Session = Depends(get_db),
) -> Any:
    """Record human owner-operator approval for a strategic recommendation."""
    try:
        dec = CFODecisionEngine.approve_decision(
            db=db,
            business_id=business_id,
            decision_id=decision_id,
            approver_name=auth_ctx.actor_id,
            current_data_hash=payload.current_data_hash,
            force_stale=payload.force_stale,
        )
        db.commit()
        return dec
    except CFODecisionError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/decisions/{decision_id}/reject", response_model=CFODecisionResponse)
def reject_cfo_decision(
    business_id: str,
    decision_id: str,
    payload: CFODecisionRejectionRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_owner),
    db: Session = Depends(get_db),
) -> Any:
    """Record owner rejection for a strategic recommendation."""
    try:
        dec = CFODecisionEngine.reject_decision(
            db=db,
            business_id=business_id,
            decision_id=decision_id,
            rejection_reason=payload.rejection_reason,
            rejector_name=auth_ctx.actor_id,
        )
        db.commit()
        return dec
    except CFODecisionError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/decisions/{decision_id}/implement", response_model=CFODecisionResponse)
def implement_cfo_decision(
    business_id: str,
    decision_id: str,
    payload: CFODecisionImplementRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Transition an APPROVED decision to IMPLEMENTED with execution audit trail."""
    try:
        dec = CFODecisionEngine.implement_decision(
            db=db,
            business_id=business_id,
            decision_id=decision_id,
            implemented_by=auth_ctx.actor_id,
            implementation_notes=payload.implementation_notes,
            implementation_metadata=payload.metadata,
        )
        db.commit()
        return dec
    except CFODecisionError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/decisions/{decision_id}/outcome", response_model=CFODecisionResponse)
def record_decision_outcome(
    business_id: str,
    decision_id: str,
    payload: CFODecisionOutcomeRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> Any:
    """Record real-world outcome notes following implementation."""
    try:
        dec = CFODecisionEngine.record_outcome(
            db=db,
            business_id=business_id,
            decision_id=decision_id,
            outcome_notes=payload.outcome_notes,
            implemented_by=auth_ctx.actor_id,
        )
        db.commit()
        return dec
    except CFODecisionError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# PHASE 4D QUALITY GATES, DATA LINEAGE & ACCURACY
# ==============================================================================

def _build_quality_gate_response(gate: FinanceQualityGateEvaluation, *, is_persisted: bool) -> QualityGateResponse:
    """Serialize persisted or live unpersisted quality gate evaluation without fabricating timestamps."""
    return QualityGateResponse(
        id=gate.id,
        business_id=gate.business_id,
        gate_type=gate.gate_type,
        overall_status=gate.overall_status,
        checks_summary=gate.checks_summary,
        blocking_reasons=gate.blocking_reasons,
        warnings=gate.warnings,
        is_blocked=gate.is_blocked,
        evaluated_by=gate.evaluated_by,
        created_at=gate.created_at if is_persisted else None,
        is_persisted=is_persisted,
    )


@router.post("/{business_id}/quality-gate/evaluate", response_model=QualityGateResponse)
def evaluate_quality_gate(
    business_id: str,
    payload: QualityGateEvaluateRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Run centralized 13-control quality gate evaluation for financial intelligence."""
    try:
        gate = QualityGateService.evaluate_quality_gate(
            db=db,
            business_id=business_id,
            gate_type=payload.gate_type,
            model_inputs=payload.model_inputs,
            persist=True,
        )
        db.commit()
        db.refresh(gate)
        return _build_quality_gate_response(gate, is_persisted=True)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/quality-gate/latest", response_model=QualityGateResponse)
def get_latest_quality_gate(
    business_id: str,
    gate_type: str = "INTELLIGENCE_PREFLIGHT",
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Fetch latest persisted quality gate evaluation or live unpersisted check if none exists."""
    latest = db.execute(
        select(FinanceQualityGateEvaluation)
        .where(
            FinanceQualityGateEvaluation.business_id == business_id,
            FinanceQualityGateEvaluation.gate_type == gate_type,
        )
        .order_by(
            FinanceQualityGateEvaluation.created_at.desc(),
            FinanceQualityGateEvaluation.id.desc(),
        )
        .limit(1)
    ).scalar_one_or_none()
    if latest is not None:
        return _build_quality_gate_response(latest, is_persisted=True)

    gate = QualityGateService.evaluate_quality_gate(
        db=db,
        business_id=business_id,
        gate_type=gate_type,
        persist=False,
    )
    return _build_quality_gate_response(gate, is_persisted=False)


@router.get("/{business_id}/lineage/{entity_type}/{entity_id}", response_model=List[LineageRecordResponse])
def get_entity_data_lineage(
    business_id: str,
    entity_type: str,
    entity_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Query data lineage and evidence provenance history for a metric or model."""
    records = LineageProvenanceService.get_lineage_for_entity(
        db=db,
        business_id=business_id,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    return records


@router.post("/{business_id}/forecast-vs-actual/reconcile", response_model=List[ForecastVarianceItemResponse])
def reconcile_forecast_vs_actual(
    business_id: str,
    payload: ForecastReconcileRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Reconcile forecast projections against realized posted ledger actuals."""
    try:
        variances = ForecastTrackingService.reconcile_forecast_against_actuals(
            db=db,
            business_id=business_id,
            forecast_id=payload.forecast_id,
            persist=True,
        )
        db.commit()
        return variances
    except ForecastTrackingError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/forecast-vs-actual/{forecast_id}", response_model=List[ForecastVarianceItemResponse])
def get_forecast_variances(
    business_id: str,
    forecast_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Retrieve recorded forecast-versus-actual variances for a forecast run."""
    return ForecastTrackingService.get_forecast_variances(
        db=db,
        business_id=business_id,
        forecast_id=forecast_id,
    )


@router.post("/{business_id}/forecast-accuracy/evaluate", response_model=ForecastAccuracyResponse)
def evaluate_forecast_accuracy(
    business_id: str,
    payload: ForecastAccuracyRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Evaluate statistical forecast quality metrics (MAE, RMSE, WAPE, MAPE, Bias)."""
    try:
        acc = ForecastAccuracyService.evaluate_forecast_accuracy(
            db=db,
            business_id=business_id,
            forecast_type=payload.forecast_type,
            evaluation_period_start=payload.evaluation_period_start,
            evaluation_period_end=payload.evaluation_period_end,
            persist=True,
        )
        db.commit()
        return acc
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/forecasts/{forecast_id}/revision", response_model=ForecastRevisionResponse)
def create_forecast_revision(
    business_id: str,
    forecast_id: str,
    payload: ForecastRevisionRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_operator),
    db: Session = Depends(get_db),
) -> Any:
    """Preserve current forecast snapshot and register a new revision audit."""
    try:
        rev = ForecastTrackingService.record_forecast_revision(
            db=db,
            business_id=business_id,
            original_forecast_id=forecast_id,
            revision_reason=payload.revision_reason,
            revised_by=auth_ctx.actor_id,
            new_assumptions=payload.new_assumptions,
        )
        db.commit()
        return rev
    except ForecastTrackingError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# MANAGEMENT REPORTING & PDF EXPORT
# ==============================================================================

@router.post("/{business_id}/reports/cfo-brief", response_model=CFOBriefResponse)
def get_cfo_brief_report(
    business_id: str,
    payload: CFOBriefRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Compile comprehensive executive CFO decision brief."""
    try:
        brief = ManagementReportingService.compile_cfo_brief(
            db=db,
            business_id=business_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return brief.to_dict()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{business_id}/reports/cfo-brief/pdf")
def export_cfo_brief_pdf(
    business_id: str,
    payload: CFOBriefRequest,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Generate and download publication-ready executive CFO Decision Brief in PDF format."""
    try:
        brief = ManagementReportingService.compile_cfo_brief(
            db=db,
            business_id=business_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        pdf_bytes = ManagementReportingService.generate_pdf_report(brief)
        filename = f"NEXUS_CFO_Brief_{business_id}_{payload.end_date.isoformat()}.pdf"
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{business_id}/budgets")
def list_fpa_budgets(
    business_id: str,
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """List all FP&A budgets for the active business."""
    return {
        "business_id": business_id,
        "budgets": ManagementIntelligenceService.list_budgets(db, business_id),
    }


@router.get("/{business_id}/management-summary")
def get_management_summary_endpoint(
    business_id: str,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Return GL-grounded executive management summary, profitability, working capital, attention alerts, and forecast."""
    today = datetime.now(UTC).date()
    eff_end = end_date or today
    eff_start = start_date or date(eff_end.year, 1, 1)
    if eff_end < eff_start:
        raise HTTPException(status_code=400, detail="end_date cannot be before start_date.")
    return ManagementIntelligenceService.get_management_summary(
        db, business_id, start_date=eff_start, end_date=eff_end
    )


@router.get("/{business_id}/data-quality")
def get_reporting_data_quality_endpoint(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Run reporting data-quality and subledger-to-GL reconciliation checks."""
    return ManagementIntelligenceService.evaluate_data_quality(
        db, business_id, as_of_date=as_of_date
    )


@router.get("/{business_id}/kpi-catalogue")
def get_kpi_catalogue_endpoint(
    business_id: str,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    auth_ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> Any:
    """Return documented KPI catalogue with live GL-backed values and formulas."""
    today = datetime.now(UTC).date()
    eff_end = end_date or today
    eff_start = start_date or date(eff_end.year, 1, 1)
    if eff_end < eff_start:
        raise HTTPException(status_code=400, detail="end_date cannot be before start_date.")
    return ManagementIntelligenceService.get_kpi_catalogue(
        db, business_id, start_date=eff_start, end_date=eff_end
    )
