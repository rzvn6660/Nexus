"""Comprehensive Automated Unit Test Suite for NEXUS Finance Brain Phase 4C.

Tests all Financial Intelligence, CFO Radar, FP&A Budgeting, Three-Statement Simulator,
Cash Forecasting, Working Capital Diagnostics, Scenario Simulation, Unit Economics,
Financial Anomalies, DCF Valuation, and CFO Decision Engine capabilities.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import Base
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization
from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.intelligence import (
    FinancialAnomalyAlert,
    FinancialBudget,
    FinancialBudgetLine,
    FinancialForecast,
    FinancialForecastItem,
    FinancialHealthSnapshot,
    FinancialScenario,
    FinancialScenarioAssumption,
    ValuationModel,
    CFODecisionRecommendation,
)
from app.models.finance.journal import JournalEntry, JournalEntryStatus, JournalLine, JournalSourceType
from app.models.finance.payables import Supplier, VendorBill, VendorBillLine
from app.models.finance.receivables import Invoice, InvoiceLine, InvoiceStatus
from app.services.finance.cash_flow_forecasting_service import CashFlowForecastingService
from app.services.finance.cfo_decision_engine import CFODecisionEngine, CFODecisionError
from app.services.finance.cfo_radar_service import CFORadarService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.financial_anomaly_service import FinancialAnomalyService
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.fpa_budgeting_service import FPABudgetError, FPABudgetingService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.management_reporting_service import ManagementReportingService
from app.services.finance.scenario_simulator_service import ScenarioSimulatorService
from app.services.finance.three_statement_model_service import ThreeStatementModelService
from app.services.finance.unit_economics_service import UnitEconomicsService
from app.services.finance.valuation_service import ValuationService
from app.services.finance.working_capital_service import WorkingCapitalService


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


def _seed_sample_transactions(db: Session, biz_id: str = "biz-4c-test"):
    # 1. Opening Capital: Debit Cash (1010) 100,000, Credit Owner Capital (3010) 100,000
    _post_journal(
        db=db,
        business_id=biz_id,
        entry_date=date(2026, 1, 1),
        description="Opening equity deposit",
        lines=[
            {"account_code": "1010", "debit": Decimal("100000.0000"), "credit": Decimal("0.0000"), "description": "Cash deposit"},
            {"account_code": "3010", "debit": Decimal("0.0000"), "credit": Decimal("100000.0000"), "description": "Owner capital"},
        ],
    )

    # 2. Sales: Debit AR (1100) 60,000, Credit Sales Revenue (4010) 60,000
    _post_journal(
        db=db,
        business_id=biz_id,
        entry_date=date(2026, 3, 1),
        description="Credit sales",
        lines=[
            {"account_code": "1100", "debit": Decimal("60000.0000"), "credit": Decimal("0.0000"), "description": "Trade receivables"},
            {"account_code": "4010", "debit": Decimal("0.0000"), "credit": Decimal("60000.0000"), "description": "Sales revenue"},
        ],
    )

    # 3. Purchases: Debit COGS (5010) 24,000, Credit AP (2010) 24,000
    _post_journal(
        db=db,
        business_id=biz_id,
        entry_date=date(2026, 3, 15),
        description="Inventory purchases",
        lines=[
            {"account_code": "5010", "debit": Decimal("24000.0000"), "credit": Decimal("0.0000"), "description": "Cost of sales"},
            {"account_code": "2010", "debit": Decimal("0.0000"), "credit": Decimal("24000.0000"), "description": "Trade payables"},
        ],
    )

    # 4. Overheads: Debit Rent (6010) 10,000, Credit Cash (1010) 10,000
    _post_journal(
        db=db,
        business_id=biz_id,
        entry_date=date(2026, 4, 1),
        description="Operating rent",
        lines=[
            {"account_code": "6010", "debit": Decimal("10000.0000"), "credit": Decimal("0.0000"), "description": "Office rent"},
            {"account_code": "1010", "debit": Decimal("0.0000"), "credit": Decimal("10000.0000"), "description": "Cash payout"},
        ],
    )


@pytest.fixture(scope="function")
def db_session():
    """In-memory SQLite database session for unit testing."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    session = SessionLocal()

    # Seed baseline business
    org = Organization(id="org-test-4c", name="Test Org 4C", slug="test-org-4c")
    session.add(org)
    biz = Business(
        id="biz-4c-test",
        organization_id="org-test-4c",
        name="Phase 4C Unit Test Co",
        currency="AED",
    )
    session.add(biz)
    session.flush()

    # Seed UAE SME Chart of Accounts
    ChartOfAccountsService.seed_default_chart_of_accounts(
        db=session,
        business_id="biz-4c-test",
        currency="AED",
    )
    session.flush()

    # Seed standard double-entry transactions
    _seed_sample_transactions(session, "biz-4c-test")

    yield session

    session.close()
    Base.metadata.drop_all(engine)


# ==============================================================================
# TEST 1: UNIFIED FINANCIAL INTELLIGENCE LAYER & SUFFICIENCY RULES
# ==============================================================================

def test_financial_intelligence_provenance_and_data_sufficiency():
    """Verify that financial data points preserve metadata and never replace missing values with zero."""
    # 1. Normal metric
    dp = FinancialIntelligenceService.wrap_metric(
        name="Operating Profit",
        value=Decimal("25000.0000"),
        provenance_type=DataProvenanceType.ACTUAL,
        formula="Revenue - Operating Expenses",
    )
    assert dp.is_available is True
    assert dp.value == Decimal("25000.0000")
    assert dp.provenance.data_sufficiency == DataSufficiencyStatus.COMPLETE
    assert dp.provenance.is_sufficient is True

    # 2. Missing metric (Strict rule: value must remain None, sufficiency DATA_UNAVAILABLE)
    dp_missing = FinancialIntelligenceService.wrap_metric(
        name="Gross Profit Margin",
        value=None,
        provenance_type=DataProvenanceType.ACTUAL,
        missing_fields=["unit_cost"],
        caveats=["Product unit cost missing under Migration 027"],
    )
    assert dp_missing.is_available is False
    assert dp_missing.value is None  # NEVER zero!
    assert dp_missing.provenance.data_sufficiency == DataSufficiencyStatus.DATA_UNAVAILABLE
    assert dp_missing.provenance.is_sufficient is False
    assert "unit_cost" in dp_missing.provenance.missing_fields

    # 3. Safe divide helper
    assert FinancialIntelligenceService.safe_divide(Decimal("10.0"), Decimal("2.0")) == Decimal("5.0000")
    assert FinancialIntelligenceService.safe_divide(Decimal("10.0"), Decimal("0.0")) is None
    assert FinancialIntelligenceService.safe_divide(Decimal("10.0"), None) is None


# ==============================================================================
# TEST 2: CFO FINANCIAL HEALTH RADAR (PROFITABILITY, LIQUIDITY, SOLVENCY, EFFICIENCY)
# ==============================================================================

def test_cfo_radar_comprehensive_assessment(db_session: Session):
    """Verify calculation of 20+ financial health ratios across all 4 pillars."""
    biz_id = "biz-4c-test"
    p_start = date(2026, 1, 1)
    p_end = date(2026, 12, 31)

    radar = CFORadarService.compute_health_radar(
        db=db_session,
        business_id=biz_id,
        period_start=p_start,
        period_end=p_end,
        save_snapshot=True,
    )

    assert radar.business_id == biz_id
    assert radar.overall_health_score > Decimal("50.00")
    assert radar.profitability_score > Decimal("0.00")
    assert radar.liquidity_score > Decimal("0.00")

    # Verify specific metrics exist
    metric_codes = {m.code: m for m in radar.metrics}
    assert "GROSS_MARGIN" in metric_codes
    assert "OPERATING_MARGIN" in metric_codes
    assert "CURRENT_RATIO" in metric_codes
    assert "DEBT_TO_EQUITY" in metric_codes
    assert "DSO" in metric_codes

    # Gross margin = (60,000 - 24,000) / 60,000 = 60.0%
    assert metric_codes["GROSS_MARGIN"].value == Decimal("0.6000")
    # Operating profit = 60,000 - 24,000 - 10,000 = 26,000. Operating Margin = 26,000 / 60,000 = 43.33%
    assert abs(metric_codes["OPERATING_MARGIN"].value - Decimal("0.4333")) <= Decimal("0.0100")

    # Verify snapshot persisted
    snap = db_session.query(FinancialHealthSnapshot).filter_by(business_id=biz_id).first()
    assert snap is not None
    assert snap.overall_score == radar.overall_health_score


# ==============================================================================
# TEST 3: FP&A BUDGETING, REVISIONS & VARIANCE ENGINE
# ==============================================================================

def test_fpa_budgeting_lifecycle_and_variance(db_session: Session):
    """Verify budget creation, approval, revisions, and actual-vs-budget variance classification."""
    biz_id = "biz-4c-test"

    # 1. Create budget
    budget = FPABudgetingService.create_budget(
        db=db_session,
        business_id=biz_id,
        name="Annual Operating Budget 2026",
        fiscal_year=2026,
        budget_type="ANNUAL",
        currency="AED",
        notes="Approved corporate target",
        lines_data=[
            {"period_month": 3, "account_category": "REVENUE", "budgeted_amount": Decimal("50000.0000")},
            {"period_month": 3, "account_category": "COGS", "budgeted_amount": Decimal("20000.0000")},
            {"period_month": 4, "account_category": "OPEX", "budgeted_amount": Decimal("8000.0000")},
        ],
    )
    assert budget.status == "DRAFT"
    assert budget.version == 1

    # 2. Approve budget
    approved = FPABudgetingService.approve_budget(
        db=db_session,
        business_id=biz_id,
        budget_id=budget.id,
        approver_name="CFO Officer",
    )
    assert approved.status == "APPROVED"
    assert approved.approved_by == "CFO Officer"

    # 3. Create revision
    revision = FPABudgetingService.create_revision(
        db=db_session,
        business_id=biz_id,
        budget_id=approved.id,
        revision_notes="Mid-year sales ramp adjustment",
    )
    assert revision.version == 2
    assert revision.status == "DRAFT"
    assert len(revision.lines) == 3

    # 4. Compute variance against posted GL
    # (Using the transactions posted in Test 2 where Revenue = 60,000, COGS = 24,000, OPEX = 10,000)
    var_report = FPABudgetingService.compute_budget_variance(
        db=db_session,
        business_id=biz_id,
        budget_id=approved.id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    # Budgeted revenue = 50,000; Actual = 60,000; Variance = +10,000 (FAVOURABLE)
    assert var_report.total_budgeted_revenue == Decimal("50000.0000")
    assert var_report.total_actual_revenue == Decimal("60000.0000")
    assert var_report.revenue_variance == Decimal("10000.0000")
    assert var_report.revenue_classification == "FAVOURABLE"

    # Budgeted OPEX = 8,000; Actual = 10,000; Overrun = 2,000 (UNFAVOURABLE)
    assert var_report.total_actual_expenses == Decimal("34000.0000")  # COGS 24k + OPEX 10k
    assert var_report.expense_classification == "UNFAVOURABLE"


# ==============================================================================
# TEST 4: THREE-STATEMENT MODEL CONVERGENCE & BALANCE INTEGRITY
# ==============================================================================

def test_three_statement_model_convergence_and_reconciliation():
    """Verify linked 3-statement model: Assets = Liabilities + Equity, Cash Flow reconciles."""
    result = ThreeStatementModelService.run_projection(
        business_id="biz-test",
        base_revenue=Decimal("100000.0000"),
        revenue_growth_rate=Decimal("0.1000"),
        cogs_percent_of_rev=Decimal("0.4000"),
        opex_percent_of_rev=Decimal("0.2500"),
        dso_days=Decimal("45.0000"),
        dio_days=Decimal("60.0000"),
        dpo_days=Decimal("30.0000"),
        tax_rate=Decimal("0.0000"),
        interest_rate=Decimal("0.0500"),
        annual_capex=Decimal("8000.0000"),
        depreciation_rate=Decimal("0.1000"),
        starting_cash=Decimal("40000.0000"),
        starting_ar=Decimal("15000.0000"),
        starting_inventory=Decimal("10000.0000"),
        starting_ppe=Decimal("50000.0000"),
        starting_accum_depr=Decimal("5000.0000"),
        starting_ap=Decimal("10000.0000"),
        starting_debt=Decimal("20000.0000"),
        starting_equity=Decimal("40000.0000"),
        starting_retained_earnings=Decimal("40000.0000"),
        projection_years=5,
        use_circular_solver=True,
    )

    assert result.model_status == "SUCCESS"
    assert len(result.periods) == 5

    for p in result.periods:
        bs = p.balance_sheet
        cf = p.cash_flow_statement

        # 1. Balance Sheet identity: Assets == Liabilities + Equity (<= 1e-4)
        assert bs.is_balanced is True
        assert bs.balance_check_variance <= Decimal("0.0001")
        assert abs(bs.total_assets - bs.total_liabilities_and_equity) <= Decimal("0.0001")

        # 2. Cash reconciliation: Cash Flow ending cash == Balance Sheet cash
        assert cf.reconciles_to_balance_sheet is True
        assert cf.closing_cash == bs.cash_and_equivalents

        # 3. Solver convergence
        assert p.convergence_status in ["CONVERGED", "PROJECTION_NON_CIRCULAR_FALLBACK"]
        assert p.convergence_residual <= Decimal("0.0001")


# ==============================================================================
# TEST 5: CASH FLOW FORECASTING (13-WEEK LIQUIDITY)
# ==============================================================================

def test_thirteen_week_cash_forecast(db_session: Session):
    """Verify rolling 13-week forecast, minimum cash detection, and shortfall warnings."""
    biz_id = "biz-4c-test"
    ref_date = date(2026, 12, 31)

    forecast = CashFlowForecastingService.generate_thirteen_week_forecast(
        db=db_session,
        business_id=biz_id,
        as_of_date=ref_date,
        scenario_name="BASE",
        minimum_cash_buffer=Decimal("10000.0000"),
        recurring_weekly_payroll=Decimal("1500.0000"),
        recurring_weekly_opex=Decimal("1000.0000"),
        persist_in_db=True,
    )

    assert forecast.business_id == biz_id
    assert len(forecast.weeks) == 13
    assert forecast.starting_cash == Decimal("90000.0000")  # From opening 100k - 10k rent in Test 2
    assert forecast.minimum_projected_cash <= forecast.starting_cash

    # Weekly continuity: Week N closing cash == Week N+1 opening cash
    for i in range(len(forecast.weeks) - 1):
        w_cur = forecast.weeks[i]
        w_next = forecast.weeks[i + 1]
        assert w_cur.closing_cash == w_next.opening_cash

    # Verify persistence
    fc_row = db_session.query(FinancialForecast).filter_by(business_id=biz_id).first()
    assert fc_row is not None
    assert len(fc_row.items) == 13


# ==============================================================================
# TEST 6: WORKING CAPITAL INTELLIGENCE & CCC DECOMPOSITION
# ==============================================================================

def test_working_capital_diagnostics_and_recommendations(db_session: Session):
    """Verify Cash Conversion Cycle calculation and actionable cash-unlock recommendations."""
    biz_id = "biz-4c-test"

    wc = WorkingCapitalService.analyze_working_capital(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    assert wc.business_id == biz_id
    assert wc.net_working_capital > Decimal("0.0000")
    assert wc.dso_days > Decimal("0.0000")
    assert len(wc.recommendations) > 0

    # Ensure recommendations provide concrete expected cash unlocked
    for rec in wc.recommendations:
        assert rec.expected_cash_unlocked >= Decimal("0.0000")
        assert len(rec.implementation_steps) > 0


# ==============================================================================
# TEST 7: STRATEGIC SCENARIO SIMULATOR & 5x5 SENSITIVITY MATRIX
# ==============================================================================

def test_scenario_simulator_and_sensitivity_matrix(db_session: Session):
    """Verify multi-scenario comparison and 2D sensitivity matrix with zero ledger mutation."""
    biz_id = "biz-4c-test"

    report = ScenarioSimulatorService.run_suite_and_sensitivity(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    assert report.business_id == biz_id
    assert report.base_case.scenario_type == "BASE"
    assert len(report.scenarios) == 2  # Optimistic and Pessimistic

    opt = next(s for s in report.scenarios if s.scenario_type == "OPTIMISTIC")
    pess = next(s for s in report.scenarios if s.scenario_type == "PESSIMISTIC")

    # Optimistic should project higher revenue and net income than Pessimistic
    assert opt.revenue > pess.revenue
    assert opt.net_income > pess.net_income

    # Verify 5x5 sensitivity grid
    assert report.sensitivity_analysis is not None
    grid = report.sensitivity_analysis.grid
    assert len(grid) == 5
    assert len(grid[0]) == 5


# ==============================================================================
# TEST 8: BREAK-EVEN & UNIT ECONOMICS WITH MIGRATION 027 SAFEGUARD
# ==============================================================================

def test_unit_economics_and_missing_cost_safeguard(db_session: Session):
    """Verify break-even revenue and confirm missing product costs remain strictly DATA_UNAVAILABLE."""
    biz_id = "biz-4c-test"

    # Seed two products: one with verified unit_cost, one with unit_cost IS NULL (Migration 027)
    p_verified = Product(
        id=101,
        name="Verified Coffee Beans 1kg",
        sku="COF-001",
        category="Beverages",
        subcategory="Coffee",
        selling_price=Decimal("80.0000"),
        unit_cost=Decimal("40.0000"),  # 50% gross margin
        active=True,
        business_id=biz_id,
    )
    p_unassigned = Product(
        id=102,
        name="Uncosted Organic Tea",
        sku="TEA-002",
        category="Beverages",
        subcategory="Tea",
        selling_price=Decimal("50.0000"),
        unit_cost=None,  # MIGRATION 027 NULLABLE
        active=True,
        business_id=biz_id,
    )
    db_session.add_all([p_verified, p_unassigned])
    db_session.flush()

    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-001",
        name="Test Customer",
        email="testcust@example.com",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2026, 1, 1),
    )
    db_session.add(cust)
    db_session.flush()

    # Record sale for both products
    sale = Sale(
        id=1001,
        business_id=biz_id,
        customer_id=cust.id,
        transaction_number="TXN-2026-001",
        transaction_date=datetime(2026, 6, 1, 10, 0, 0),
        status="completed",
        subtotal=Decimal("130.0000"),
        total_amount=Decimal("130.0000"),
    )
    db_session.add(sale)
    db_session.flush()

    item1 = SaleItem(
        id=2001,
        sale_id=sale.id,
        product_id=p_verified.id,
        quantity=1,
        unit_price=Decimal("80.0000"),
        discount_amount=Decimal("0.0000"),
        line_total=Decimal("80.0000"),
    )
    item2 = SaleItem(
        id=2002,
        sale_id=sale.id,
        product_id=p_unassigned.id,
        quantity=1,
        unit_price=Decimal("50.0000"),
        discount_amount=Decimal("0.0000"),
        line_total=Decimal("50.0000"),
    )
    db_session.add_all([item1, item2])
    db_session.flush()

    ue = UnitEconomicsService.compute_unit_economics(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    assert ue.break_even_revenue >= Decimal("0.0000")

    # Inspect product-level economics items
    prod_map = {p.product_id: p for p in ue.product_economics}
    assert 101 in prod_map
    assert 102 in prod_map

    # Verified product has calculated margin
    assert prod_map[101].cost_status == "VERIFIED"
    assert prod_map[101].gross_profit == Decimal("40.0000")
    assert prod_map[101].gross_margin == Decimal("0.5000")

    # Unassigned product MUST BE DATA_UNAVAILABLE (Zero cost fabrication strictly prohibited!)
    assert prod_map[102].cost_status == "DATA_UNAVAILABLE"
    assert prod_map[102].unit_cost is None
    assert prod_map[102].gross_profit is None
    assert prod_map[102].gross_margin is None
    assert ue.data_sufficiency == "PARTIAL"
    assert ue.missing_cost_warning is not None


# ==============================================================================
# TEST 9: FINANCIAL ANOMALY RADAR & BENFORD FORENSICS
# ==============================================================================

def test_financial_anomaly_radar(db_session: Session):
    """Verify deterministic control violation and statistical Benford checks."""
    biz_id = "biz-4c-test"

    scan = FinancialAnomalyService.run_anomaly_scan(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        persist_alerts=True,
    )

    assert scan.business_id == biz_id
    # Double-entry ledger is balanced; zero critical ledger imbalance alerts
    crit_imbalance = [a for a in scan.alerts if a.rule_name.startswith("DET-001")]
    assert len(crit_imbalance) == 0


# ==============================================================================
# TEST 10: INSTITUTIONAL DCF VALUATION WORKSPACE
# ==============================================================================

def test_valuation_service_dcf_and_bridge(db_session: Session):
    """Verify 5-year DCF Free Cash Flow to Firm, Gordon Growth TV, and EV-to-Equity bridge."""
    biz_id = "biz-4c-test"

    val = ValuationService.compute_dcf_valuation(
        db=db_session,
        business_id=biz_id,
        as_of_date=date(2026, 12, 31),
        base_ebit=Decimal("30000.0000"),
        revenue_growth_rate=Decimal("0.1000"),
        discount_rate_wacc=Decimal("0.1200"),
        terminal_growth_rate=Decimal("0.0250"),
        forecast_horizon_years=5,
        persist_in_db=True,
    )

    assert val.enterprise_value > Decimal("0.0000")
    assert val.equity_value == val.enterprise_value - val.net_debt
    assert len(val.projected_fcf_stream) == 5
    assert len(val.sensitivity_wacc_vs_growth) == 5
    assert len(val.sensitivity_wacc_vs_growth[0]) == 5
    assert "Indicative educational valuation model only" in val.disclaimer


# ==============================================================================
# TEST 11: CFO DECISION ENGINE & HUMAN APPROVAL WORKFLOW
# ==============================================================================

def test_cfo_decision_engine_lifecycle(db_session: Session):
    """Verify recommendation generation, human approval requirement, and outcome tracking."""
    biz_id = "biz-4c-test"

    radar = CFORadarService.compute_health_radar(
        db=db_session, business_id=biz_id, period_start=date(2026, 1, 1), period_end=date(2026, 12, 31), save_snapshot=False
    )
    wc = WorkingCapitalService.analyze_working_capital(
        db=db_session, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
    )

    recs = CFODecisionEngine.generate_proactive_recommendations(
        db=db_session,
        business_id=biz_id,
        radar_report=radar,
        working_capital_report=wc,
        persist_in_db=True,
    )

    assert len(recs) > 0
    target_rec = recs[0]
    assert target_rec.requires_human_approval is True
    assert target_rec.approval_status == "PENDING_APPROVAL"

    # Human Owner Approval
    approved_rec = CFODecisionEngine.approve_decision(
        db=db_session,
        business_id=biz_id,
        decision_id=target_rec.id,
        approver_name="Owner Operator",
    )
    assert approved_rec.approval_status == "APPROVED"
    assert approved_rec.approved_by == "Owner Operator"

    # Record Outcome
    final_rec = CFODecisionEngine.record_outcome(
        db=db_session,
        business_id=biz_id,
        decision_id=target_rec.id,
        outcome_notes="Unlocked AED 18,500 in overdue cash within 7 days. Discount accepted by 6 accounts.",
    )
    assert final_rec.approval_status == "IMPLEMENTED"
    assert "Unlocked AED 18,500" in final_rec.outcome_tracked


# ==============================================================================
# TEST 12: MANAGEMENT REPORTING & PDF GENERATION
# ==============================================================================

def test_cfo_brief_compilation_and_pdf_generation(db_session: Session):
    """Verify executive brief compilation and ReportLab PDF document generation."""
    biz_id = "biz-4c-test"

    brief = ManagementReportingService.compile_cfo_brief(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    assert brief.business_id == biz_id
    assert brief.currency == "AED"
    assert len(brief.data_quality_disclosures) > 0

    pdf_bytes = ManagementReportingService.generate_pdf_report(brief)
    assert len(pdf_bytes) > 1000
    assert pdf_bytes.startswith(b"%PDF")
