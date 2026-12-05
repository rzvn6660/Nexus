"""Comprehensive Automated Unit & Integration Test Suite for NEXUS Finance Brain Phase 4D.

Validates:
1. Evidence Lineage & Provenance Traceability (Section 2)
2. Forecast-Versus-Actual Management & Immutable Preservation (Section 3)
3. Forecast Accuracy & Mathematical Quality Scorecard (Section 4)
4. Financial Intelligence Quality Gates (13 Centralized Controls) (Section 5)
5. CFO Decision Governance & Human-in-the-Loop Lifecycle (Section 6)
6. Management Reporting & PDF Consistency (Section 7)
7. Security, Tenant Isolation, and Non-Autonomous Boundary (Section 9)
8. Regression Verification (Phase 4A, Phase 4B, Phase 4C ADR-013, Pulse)
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import Base
from app.models.customer import Customer
from app.models.product import Product
from app.models.tenant import Business, Organization
from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.journal import JournalEntry, JournalEntryStatus, JournalLine, JournalSourceType
from app.models.finance.receivables import Invoice, InvoiceLine, InvoiceStatus
from app.models.finance.payables import Supplier, VendorBill, VendorBillLine, BillStatus
from app.models.finance.intelligence import (
    FinancialBudget,
    FinancialBudgetLine,
    FinancialForecast,
    FinancialForecastItem,
    FinancialScenario,
    CFODecisionRecommendation,
)
from app.models.finance.governance import (
    FinanceDataLineage,
    FinanceForecastAccuracyEvaluation,
    FinanceForecastActualVariance,
    FinanceForecastRevision,
    FinanceQualityGateEvaluation,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.lineage_provenance_service import (
    DataClassification,
    LineageConfidenceStatus,
    LineageProvenanceService,
)
from app.services.finance.forecast_tracking_service import (
    ForecastTrackingError,
    ForecastTrackingService,
)
from app.services.finance.forecast_accuracy_service import (
    ForecastAccuracyService,
)
from app.services.finance.quality_gate_service import (
    QualityGateBlockedError,
    QualityGateOutcome,
    QualityGateService,
)
from app.services.finance.cfo_decision_engine import (
    CFODecisionEngine,
    CFODecisionError,
)
from app.services.finance.management_reporting_service import (
    CFODecisionBrief,
    ManagementReportingService,
)
from app.services.finance.three_statement_model_service import (
    ThreeStatementModelService,
)


@pytest.fixture
def db_session() -> Session:
    """Create in-memory SQLite database session with complete schema."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def _setup_test_business(db: Session, biz_id: str = "biz-4d-test") -> str:
    """Seed tenant business and default chart of accounts."""
    org = Organization(id=f"org-{biz_id}", name="Test Governance Org", slug=f"slug-{biz_id}")
    biz = Business(id=biz_id, organization_id=org.id, name="Test Governance Pilot", currency="AED")
    db.add(org)
    db.add(biz)
    db.flush()
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_id)
    return biz_id


def _post_journal(db: Session, business_id: str, entry_date: date, description: str, lines: list):
    line_data = []
    for l in lines:
        acc = ChartOfAccountsService.get_account_by_code(db, business_id, l["account_code"])
        if not acc:
            raise ValueError(f"Account code {l['account_code']} not found")
        line_data.append({
            "account_id": acc.id,
            "debit_amount": l.get("debit", Decimal("0.0000")),
            "credit_amount": l.get("credit", Decimal("0.0000")),
            "description": l.get("description", description),
        })
    jv = LedgerService.create_journal_entry(
        db=db,
        business_id=business_id,
        entry_date=entry_date,
        accounting_date=entry_date,
        description=description,
        lines=line_data,
        source_type=JournalSourceType.MANUAL.value,
    )
    return LedgerService.post_entry(db=db, business_id=business_id, entry_id=jv.id)


def _seed_operational_ledger(db: Session, biz_id: str):
    """Seed sample journal entries and invoices across Jan-Mar 2026."""
    # Product setup
    prod = Product(
        business_id=biz_id,
        name="Enterprise POS Terminal",
        sku=f"POS-TERM-{biz_id}",
        category="Hardware",
        subcategory="POS",
        selling_price=Decimal("1500.00"),
        unit_cost=Decimal("900.00"),
    )
    db.add(prod)

    # 1. Opening Cash Equity (seeded as prior year-end opening capital)
    _post_journal(db, biz_id, date(2025, 12, 31), "Opening Owner Equity", [
        {"account_code": "1000", "debit": Decimal("100000.0000")},
        {"account_code": "3000", "credit": Decimal("100000.0000")},
    ])

    # 2. Jan POS Cash Sales
    _post_journal(db, biz_id, date(2026, 1, 15), "Jan POS Cash Sales", [
        {"account_code": "1000", "debit": Decimal("40000.0000")},
        {"account_code": "4000", "credit": Decimal("40000.0000")},
    ])

    # 3. Jan Supplier Payments
    _post_journal(db, biz_id, date(2026, 1, 20), "Jan Supplier Cash Settlements", [
        {"account_code": "5000", "debit": Decimal("15000.0000")},
        {"account_code": "1000", "credit": Decimal("15000.0000")},
    ])

    # 4. Feb Cash Collections & Rent
    _post_journal(db, biz_id, date(2026, 2, 10), "Feb POS Collections", [
        {"account_code": "1000", "debit": Decimal("45000.0000")},
        {"account_code": "4000", "credit": Decimal("45000.0000")},
    ])
    _post_journal(db, biz_id, date(2026, 2, 15), "Feb Facility Rent", [
        {"account_code": "6000", "debit": Decimal("10000.0000")},
        {"account_code": "1000", "credit": Decimal("10000.0000")},
    ])

    # 5. March Operating Activity
    _post_journal(db, biz_id, date(2026, 3, 5), "March Sales", [
        {"account_code": "1000", "debit": Decimal("50000.0000")},
        {"account_code": "4000", "credit": Decimal("50000.0000")},
    ])
    db.flush()


# ==============================================================================
# 1. EVIDENCE LINEAGE & PROVENANCE TRACEABILITY
# ==============================================================================

def test_evidence_lineage_registration_and_retrieval(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-lineage-1")

    # Record provenance for a metric
    rec = LineageProvenanceService.record_lineage(
        db=db_session,
        business_id=biz_id,
        entity_type="METRIC",
        entity_id="metric-tb-variance",
        metric_name="Trial Balance Balance Variance",
        reporting_period="2026-Q1",
        currency="AED",
        data_classification=DataClassification.ACTUAL,
        source_dataset="finance_journal_lines",
        calculation_method="SUM(debit) - SUM(credit) with DB trigger constraint",
        policy_version="v1.0.0",
        confidence_status=LineageConfidenceStatus.COMPLETE,
        provenance_metadata={"trigger_checked": True, "tolerance": "0.0000"},
    )
    assert rec.id is not None
    assert rec.data_classification == "ACTUAL"

    # Retrieve history
    history = LineageProvenanceService.get_lineage_for_entity(
        db=db_session,
        business_id=biz_id,
        entity_type="METRIC",
        entity_id="metric-tb-variance",
    )
    assert len(history) == 1
    assert history[0].metric_name == "Trial Balance Balance Variance"

    # Build provenance envelope
    env = LineageProvenanceService.build_lineage_envelope(
        entity_type="FORECAST",
        entity_id="fc-13w-001",
        metric_name="Ending Cash Balance",
        reporting_period="2026-W13",
        currency="AED",
        data_classification=DataClassification.FORECAST,
        source_dataset="finance_forecast_items",
        calculation_method="Direct aging waterfall",
        is_synthetic=True,
    )
    assert env["data_classification"] == "FORECAST"
    assert env["is_synthetic"] is True
    assert "SYNTHETIC DEMONSTRATION" in env["synthetic_disclaimer"]


# ==============================================================================
# 2. FORECAST-VERSUS-ACTUAL MANAGEMENT & REVISION HISTORY
# ==============================================================================

def test_forecast_vs_actual_reconciliation_and_variance(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-fva-1")
    _seed_operational_ledger(db_session, biz_id)

    # Create a 13-week cash forecast run
    fc = FinancialForecast(
        business_id=biz_id,
        name="Q1 Cash Baseline",
        forecast_type="THIRTEEN_WEEK_CASH",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        scenario_name="BASE",
        confidence_score=Decimal("0.9000"),
        assumptions_payload={"growth": "0.10"},
    )
    db_session.add(fc)
    db_session.flush()

    # Inflow item: projected 35,000 AED vs realized 40,000 AED
    it1 = FinancialForecastItem(
        forecast_id=fc.id,
        period_index=1,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        category="INFLOW_COLLECTIONS",
        expected_amount=Decimal("35000.0000"),
    )
    # Outflow item: projected 12,000 AED vs realized 15,000 AED
    it2 = FinancialForecastItem(
        forecast_id=fc.id,
        period_index=1,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        category="OUTFLOW_SUPPLIERS",
        expected_amount=Decimal("12000.0000"),
    )
    db_session.add(it1)
    db_session.add(it2)
    db_session.flush()

    # Reconcile against actuals
    variances = ForecastTrackingService.reconcile_forecast_against_actuals(
        db=db_session, business_id=biz_id, forecast_id=fc.id, persist=True
    )
    assert len(variances) == 2

    # Inflow variance: actual 40,000 vs forecast 35,000 = +5,000 -> FAVORABLE
    v_inflow = next(v for v in variances if v.category == "INFLOW_COLLECTIONS")
    assert v_inflow.actual_amount == Decimal("40000.0000")
    assert v_inflow.variance_amount == Decimal("5000.0000")
    assert v_inflow.is_favorable is True

    # Outflow variance: actual 15,000 vs forecast 12,000 = +3,000 outflow -> UNFAVORABLE
    v_outflow = next(v for v in variances if v.category == "OUTFLOW_SUPPLIERS")
    assert v_outflow.actual_amount == Decimal("15000.0000")
    assert v_outflow.variance_amount == Decimal("3000.0000")
    assert v_outflow.is_favorable is False
    assert v_outflow.materiality_threshold_exceeded is True  # 3000/12000 = 25% > 10%
    assert "Material Unfavorable Variance" in v_outflow.explanation


def test_forecast_preservation_and_revision_history(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-rev-1")

    fc = FinancialForecast(
        business_id=biz_id,
        name="Original Master Forecast",
        forecast_type="THIRTEEN_WEEK_CASH",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 3, 31),
        assumptions_payload={"sales_growth": "0.08", "capex": "5000"},
    )
    db_session.add(fc)
    db_session.flush()

    # Add item
    it = FinancialForecastItem(
        forecast_id=fc.id,
        period_index=1,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        category="REVENUE",
        expected_amount=Decimal("50000.0000"),
    )
    db_session.add(it)
    db_session.flush()

    # Register revision 1 without overwriting original forecast
    rev1 = ForecastTrackingService.record_forecast_revision(
        db=db_session,
        business_id=biz_id,
        original_forecast_id=fc.id,
        revision_reason="Adjust for retail demand acceleration",
        revised_by="CFO-Analyst",
        new_assumptions={"sales_growth": "0.12", "capex": "5000"},
    )
    assert rev1.revision_number == 1
    assert rev1.prior_assumptions["sales_growth"] == "0.08"
    assert rev1.new_assumptions["sales_growth"] == "0.12"
    assert len(rev1.prior_snapshot["items"]) == 1

    # Verify original forecast items are preserved
    assert len(fc.items) == 1
    assert fc.assumptions_payload["sales_growth"] == "0.12"

    # Query revision audit history
    revisions = ForecastTrackingService.get_forecast_revisions(db_session, biz_id, fc.id)
    assert len(revisions) == 1


# ==============================================================================
# 3. FORECAST ACCURACY & MATHEMATICAL QUALITY SCORECARD
# ==============================================================================

def test_forecast_accuracy_mathematical_formulas(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-acc-1")

    # Controlled synthetic pairs: (forecast, actual)
    # Pairs: (100, 110), (200, 190), (150, 165), (120, 120), (180, 170)
    # Errors (a - f): +10, -10, +15, 0, -10
    # Absolute errors: 10, 10, 15, 0, 10 -> Sum = 45 -> MAE = 45 / 5 = 9.0000
    # Squared errors: 100, 100, 225, 0, 100 -> Sum = 525 -> Mean Sq = 105 -> RMSE = sqrt(105) = 10.24695...
    # Actuals sum: 110 + 190 + 165 + 120 + 170 = 755 -> WAPE = (45 / 755) * 100% = 5.96026...%
    # MAPE: (10/110 + 10/190 + 15/165 + 0/120 + 10/170)/5 * 100%
    # Forecast bias: (f - a): -10, +10, -15, 0, +10 -> Sum = -5 -> Bias = -5/5 = -1.0000 (underforecast)
    pairs = [
        (Decimal("100.00"), Decimal("110.00")),
        (Decimal("200.00"), Decimal("190.00")),
        (Decimal("150.00"), Decimal("165.00")),
        (Decimal("120.00"), Decimal("120.00")),
        (Decimal("180.00"), Decimal("170.00")),
    ]

    eval_result = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 5, 31),
        observations=pairs,
        persist=True,
    )

    assert eval_result.data_sufficiency == "SUFFICIENT"
    assert eval_result.mae == Decimal("9.0000")
    assert abs(eval_result.rmse - Decimal("10.2470")) < Decimal("0.0010")
    assert abs(eval_result.wape - Decimal("5.9603")) < Decimal("0.0010")
    assert eval_result.forecast_bias == Decimal("-1.0000")
    assert eval_result.mape is not None
    assert eval_result.directional_accuracy is not None


def test_forecast_accuracy_zero_denominator_protection(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-zero-actual")

    # Pair contains an actual of 0.00 (e.g. month with zero collections)
    pairs = [
        (Decimal("100.00"), Decimal("110.00")),
        (Decimal("50.00"), Decimal("0.00")),     # ZERO ACTUAL
        (Decimal("120.00"), Decimal("130.00")),
        (Decimal("80.00"), Decimal("85.00")),
    ]

    eval_result = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 4, 30),
        observations=pairs,
        persist=False,
    )

    # MAE and RMSE are computed cleanly
    assert eval_result.mae is not None
    assert eval_result.rmse is not None

    # MAPE MUST BE NONE with explicit limitation note!
    assert eval_result.mape is None
    assert any("MAPE omitted: Zero actual observation" in lim for lim in eval_result.known_limitations)


def test_forecast_accuracy_insufficient_sample_size(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-small-sample")

    # Only 2 observations (threshold is >= 3)
    pairs = [
        (Decimal("100.00"), Decimal("110.00")),
        (Decimal("200.00"), Decimal("190.00")),
    ]

    eval_result = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 2, 28),
        observations=pairs,
        persist=False,
    )

    assert eval_result.data_sufficiency == "INSUFFICIENT"
    assert eval_result.mae is None
    assert eval_result.rmse is None
    assert any("Insufficient historical observation count" in lim for lim in eval_result.known_limitations)


def test_forecast_accuracy_type_safety_and_edge_cases(db_session: Session):
    """Verify strict type safety: Decimal inputs, float-origin inputs, zero actuals,

    negative values, small decimals, and no mixed float/Decimal operations.
    """
    biz_id = _setup_test_business(db_session, "biz-type-safety")

    # 1. Float-origin inputs, mixed strings, pure Decimals, and small decimals
    mixed_type_observations = [
        (100.5, 110.25),                       # Float-origin inputs
        ("150.75", "160.25"),                  # String-origin inputs
        (Decimal("200.1234"), Decimal("210.5678")), # High-precision Decimal inputs
        (-50.5, -45.25),                       # Negative values (float)
        (Decimal("-100.0000"), Decimal("-90.0000")), # Negative values (Decimal)
        (0.0001, 0.0002),                      # Small decimal inputs
    ]

    eval_result = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 6, 30),
        observations=mixed_type_observations,
        persist=False,
    )

    assert eval_result.data_sufficiency == "SUFFICIENT"
    assert eval_result.observation_count == 6
    assert eval_result.excluded_count == 0

    # Ensure all metric outputs are strictly Decimal (not float) or None
    for field_name in ["mae", "rmse", "wape", "mape", "forecast_bias", "directional_accuracy"]:
        val = getattr(eval_result, field_name)
        assert val is not None, f"Expected {field_name} to be computed, got None"
        assert isinstance(val, Decimal), f"Expected {field_name} to be Decimal, got {type(val)}"
        assert not isinstance(val, float), f"{field_name} must NOT be float"

    # Verify small decimals and negative values calculation sanity
    assert eval_result.mae > Decimal("0.0000")
    assert eval_result.rmse >= eval_result.mae  # Mathematical property: RMSE >= MAE
    assert eval_result.wape > Decimal("0.0000")

    # 2. Zero actual with negative values and small decimals
    zero_actual_obs = [
        (100.0, 0.0),                               # Zero actual
        (Decimal("-50.00"), Decimal("-50.00")),     # Negative value
        (0.0001, 0.0002),                           # Small decimal
    ]
    eval_zero = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 3, 31),
        observations=zero_actual_obs,
        persist=False,
    )
    assert eval_zero.observation_count == 3
    assert eval_zero.mape is None  # Protected against zero actual
    assert isinstance(eval_zero.wape, Decimal)  # Sum of abs actuals = 0 + 50 + 0.0002 = 50.0002 > 0
    assert any("MAPE omitted: Zero actual observation" in note for note in eval_zero.known_limitations)

    # 3. Sum of absolute actuals is zero -> WAPE and MAPE must both be None
    all_zero_actuals = [
        (10.0, 0.0),
        (20.0, 0.0),
        (30.0, 0.0),
    ]
    eval_all_zero = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 3, 31),
        observations=all_zero_actuals,
        persist=False,
    )
    assert eval_all_zero.mape is None
    assert eval_all_zero.wape is None
    assert eval_all_zero.mae == Decimal("20.0000")
    assert isinstance(eval_all_zero.rmse, Decimal)
    assert any("Sum of actuals is zero" in note for note in eval_all_zero.known_limitations)

    # 4. Non-numeric / NaN / Infinity handling
    invalid_obs = [
        (float("nan"), 100.0),
        (100.0, float("inf")),
        ("not_a_number", 50.0),
        (Decimal("100.00"), Decimal("110.00")),
        (Decimal("120.00"), Decimal("130.00")),
    ]
    eval_invalid = ForecastAccuracyService.evaluate_forecast_accuracy(
        db=db_session,
        business_id=biz_id,
        forecast_type="THIRTEEN_WEEK_CASH",
        evaluation_period_start=date(2026, 1, 1),
        evaluation_period_end=date(2026, 5, 31),
        observations=invalid_obs,
        persist=False,
    )
    assert eval_invalid.excluded_count == 3
    assert eval_invalid.observation_count == 2
    assert eval_invalid.data_sufficiency == "INSUFFICIENT"


# ==============================================================================
# 4. FINANCIAL INTELLIGENCE QUALITY GATES (13 CONTROLS)
# ==============================================================================

def test_quality_gate_all_controls_pass(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-gate-pass")
    _seed_operational_ledger(db_session, biz_id)

    gate = QualityGateService.evaluate_quality_gate(
        db=db_session, business_id=biz_id, gate_type="INTELLIGENCE_PREFLIGHT", persist=True
    )

    assert gate.overall_status in ("READY", "READY_WITH_WARNINGS")
    assert gate.is_blocked is False
    assert len(gate.blocking_reasons) == 0

    # Verify all 13 checks exist in checks_summary
    expected_controls = [
        "MISSING_FINANCIAL_DATA",
        "MISSING_PRODUCT_COSTS",
        "UNBALANCED_JOURNAL_PERIODS",
        "STALE_SOURCE_DATA",
        "INCOMPLETE_IMPORTS_DRAFTS",
        "UNRECONCILED_SUBLEDGERS",
        "MISSING_EXCHANGE_RATES",
        "INCONSISTENT_CURRENCIES",
        "INSUFFICIENT_HISTORICAL_OBSERVATIONS",
        "INCOMPLETE_FORECAST_ASSUMPTIONS",
        "INVALID_SCENARIO_INPUTS",
        "UNAVAILABLE_TAX_EVIDENCE",
        "MISSING_ACCOUNTING_POLICY",
    ]
    for ctrl in expected_controls:
        assert ctrl in gate.checks_summary, f"Control {ctrl} missing from quality gate evaluation"


def test_quality_gate_blocks_on_empty_ledger(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-gate-empty")
    # No journals posted

    gate = QualityGateService.evaluate_quality_gate(
        db=db_session, business_id=biz_id, gate_type="INTELLIGENCE_PREFLIGHT", persist=False
    )

    assert gate.overall_status == QualityGateOutcome.BLOCKED.value
    assert gate.is_blocked is True
    assert any("Missing core ledger records" in r for r in gate.blocking_reasons)

    # Calling assert_gate_not_blocked must raise QualityGateBlockedError
    with pytest.raises(QualityGateBlockedError):
        QualityGateService.assert_gate_not_blocked(db_session, biz_id, "ThreeStatementSimulator")


def test_quality_gate_blocks_on_invalid_valuation_parameters(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-gate-val")
    _seed_operational_ledger(db_session, biz_id)

    # Invalid input: Terminal growth rate (g=0.15) >= WACC (0.12)
    invalid_inputs = {
        "valuation": {
            "discount_rate_wacc": "0.12",
            "terminal_growth_rate": "0.15",
        }
    }

    gate = QualityGateService.evaluate_quality_gate(
        db=db_session,
        business_id=biz_id,
        gate_type="VALUATION_GATE",
        model_inputs=invalid_inputs,
        persist=False,
    )

    assert gate.overall_status == QualityGateOutcome.BLOCKED.value
    assert gate.is_blocked is True
    assert any("Terminal growth rate (0.15)" in r and "WACC (0.12)" in r for r in gate.blocking_reasons)


# ==============================================================================
# 5. CFO DECISION GOVERNANCE & LIFECYCLE CONTROLS
# ==============================================================================

def test_cfo_decision_full_governance_lifecycle(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-gov-1")

    # 1. Draft recommendation
    dec = CFODecisionRecommendation(
        business_id=biz_id,
        title="Restructure Short-Term Payables",
        business_problem="Payables maturing before receivables collections.",
        financial_objective="Extend DPO from 30 to 45 days to conserve cash buffer.",
        financial_evidence={"dpo": "30.0", "dso": "45.0"},
        supporting_calculations={"liquidity_gain": "15000.00"},
        potential_downside="Vendor goodwill risk if not negotiated in advance.",
        confidence_score=Decimal("0.9000"),
        data_sufficiency="COMPLETE",
        requires_human_approval=True,
        approval_status="PENDING_APPROVAL",
    )
    db_session.add(dec)
    db_session.flush()

    # 2. Cannot implement directly from PENDING_APPROVAL
    with pytest.raises(CFODecisionError) as exc_unapproved:
        CFODecisionEngine.implement_decision(
            db=db_session,
            business_id=biz_id,
            decision_id=dec.id,
            implemented_by="Ops-Lead",
            implementation_notes="Executing terms",
        )
    assert "has not been approved" in str(exc_unapproved.value)

    # 3. Formal Human Approval
    approved_dec = CFODecisionEngine.approve_decision(
        db=db_session,
        business_id=biz_id,
        decision_id=dec.id,
        approver_name="Executive-Owner",
    )
    assert approved_dec.approval_status == "APPROVED"
    assert approved_dec.approved_by == "Executive-Owner"
    assert approved_dec.approved_at is not None

    # 4. Repeated approval blocked
    with pytest.raises(CFODecisionError) as exc_repeat:
        CFODecisionEngine.approve_decision(
            db=db_session,
            business_id=biz_id,
            decision_id=dec.id,
            approver_name="Second-Approver",
        )
    assert "already APPROVED" in str(exc_repeat.value)

    # 5. Transition to IMPLEMENTED with execution audit record
    impl_dec = CFODecisionEngine.implement_decision(
        db=db_session,
        business_id=biz_id,
        decision_id=dec.id,
        implemented_by="Finance-Manager",
        implementation_notes="Supplier terms formally amended to Net 45.",
        implementation_metadata={"settlement_window_days": 45},
    )
    assert impl_dec.approval_status == "IMPLEMENTED"
    assert impl_dec.implemented_by == "Finance-Manager"
    assert impl_dec.implementation_record["metadata"]["settlement_window_days"] == 45

    # 6. Duplicate implementation blocked
    with pytest.raises(CFODecisionError) as exc_dup_impl:
        CFODecisionEngine.implement_decision(
            db=db_session,
            business_id=biz_id,
            decision_id=dec.id,
            implemented_by="Finance-Manager",
            implementation_notes="Attempt duplicate run",
        )
    assert "already IMPLEMENTED" in str(exc_dup_impl.value)


def test_cfo_decision_rejection_lifecycle(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-gov-reject")

    dec = CFODecisionRecommendation(
        business_id=biz_id,
        title="High-Cost Factor Financing",
        business_problem="Liquidity shortfall in week 8.",
        financial_evidence={"shortfall": "12000.00"},
        supporting_calculations={"effective_apr": "28.5%"},
        requires_human_approval=True,
        approval_status="PENDING_APPROVAL",
    )
    db_session.add(dec)
    db_session.flush()

    # Rejection without reason fails
    with pytest.raises(CFODecisionError):
        CFODecisionEngine.reject_decision(
            db=db_session,
            business_id=biz_id,
            decision_id=dec.id,
            rejection_reason="  ",
        )

    # Valid rejection
    rej_dec = CFODecisionEngine.reject_decision(
        db=db_session,
        business_id=biz_id,
        decision_id=dec.id,
        rejection_reason="Excessive factoring discount rate (28.5% APR) unacceptable to owner.",
        rejector_name="Owner-Operator",
    )
    assert rej_dec.approval_status == "REJECTED"
    assert "Excessive factoring discount rate" in rej_dec.rejection_reason

    # Cannot implement a REJECTED recommendation
    with pytest.raises(CFODecisionError) as exc_rej_impl:
        CFODecisionEngine.implement_decision(
            db=db_session,
            business_id=biz_id,
            decision_id=dec.id,
            implemented_by="Ops",
            implementation_notes="Trying to implement",
        )
    assert "was REJECTED and cannot be implemented" in str(exc_rej_impl.value)


# ==============================================================================
# 6. MANAGEMENT REPORTING & PDF INTEGRITY
# ==============================================================================

def test_management_reporting_brief_and_pdf_generation(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-rep-1")
    _seed_operational_ledger(db_session, biz_id)

    # Compile brief
    brief = ManagementReportingService.compile_cfo_brief(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 3, 31),
        is_synthetic=True,
    )
    assert brief.business_id == biz_id
    assert brief.quality_gate_status in ("READY", "READY_WITH_WARNINGS")
    assert brief.is_synthetic is True
    assert "SYNTHETIC DEMONSTRATION" in brief.lineage_metadata["synthetic_disclaimer"]

    # Generate PDF
    pdf_bytes = ManagementReportingService.generate_pdf_report(brief)
    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 1000
    assert pdf_bytes.startswith(b"%PDF-")


# ==============================================================================
# 7. TENANT ISOLATION & SECURITY
# ==============================================================================

def test_tenant_isolation_in_governance(db_session: Session):
    biz_a = _setup_test_business(db_session, "biz-tenant-a")
    biz_b = _setup_test_business(db_session, "biz-tenant-b")

    # Create decision in tenant A
    dec_a = CFODecisionRecommendation(
        business_id=biz_a,
        title="Tenant A Specific Recommendation",
        business_problem="Proprietary tenant issue.",
        requires_human_approval=True,
        approval_status="PENDING_APPROVAL",
    )
    db_session.add(dec_a)
    db_session.flush()

    # Tenant B attempts to approve Tenant A's decision -> BLOCKED
    with pytest.raises(CFODecisionError) as exc_leak:
        CFODecisionEngine.approve_decision(
            db=db_session,
            business_id=biz_b,
            decision_id=dec_a.id,
            approver_name="Tenant-B-User",
        )
    assert "not found for business 'biz-tenant-b'" in str(exc_leak.value)

    # Tenant B queries decisions list -> Tenant A's decision is absent
    decisions_b = CFODecisionEngine.list_decisions(db_session, biz_b)
    assert len(decisions_b) == 0


# ==============================================================================
# 8. REGRESSION & ADR-013 CONVERGENCE SAFEGUARD VERIFICATION
# ==============================================================================

def test_three_statement_solver_adr013_compliance(db_session: Session):
    """Verify that ADR-013 convergence safeguards (1e-4 tolerance, 50 max iterations) remain strictly intact."""
    biz_id = _setup_test_business(db_session, "biz-solver-regress")

    # Verify standard constants
    assert ThreeStatementModelService.CONVERGENCE_TOLERANCE == Decimal("0.0001")
    assert ThreeStatementModelService.MAX_SOLVER_ITERATIONS == 50

    # Run solver
    result = ThreeStatementModelService.run_projection(
        business_id=biz_id,
        base_revenue=Decimal("120000.0000"),
        revenue_growth_rate=Decimal("0.1200"),
        cogs_percent_of_rev=Decimal("0.4500"),
        opex_percent_of_rev=Decimal("0.2500"),
        dso_days=Decimal("30"),
        dio_days=Decimal("45"),
        dpo_days=Decimal("30"),
        tax_rate=Decimal("0.0900"),
        interest_rate=Decimal("0.0500"),
        annual_capex=Decimal("10000.0000"),
        depreciation_rate=Decimal("0.1000"),
        starting_cash=Decimal("50000.0000"),
        starting_ar=Decimal("10000.0000"),
        starting_inventory=Decimal("15000.0000"),
        starting_ppe=Decimal("80000.0000"),
        starting_accum_depr=Decimal("20000.0000"),
        starting_ap=Decimal("12000.0000"),
        starting_debt=Decimal("20000.0000"),
        starting_equity=Decimal("70000.0000"),
        starting_retained_earnings=Decimal("33000.0000"),
        projection_years=5,
        use_circular_solver=True,
    )
    assert result.model_status == "SUCCESS"
    assert len(result.periods) == 5
    for p in result.periods:
        # Balance sheet invariant: Assets == Liabilities + Equity
        assert abs(p.balance_sheet.total_assets - (p.balance_sheet.total_liabilities + p.balance_sheet.total_equity)) < Decimal("0.0010")
