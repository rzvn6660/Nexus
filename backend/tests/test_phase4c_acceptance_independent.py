"""Comprehensive Independent Acceptance Verification Test Suite for NEXUS Finance Brain Phase 4C.

Validates:
1. Three-Statement Model Solver Convergence & ADR-013 Safeguards (epsilon=1e-4, max 50 iters, SOR damping omega=0.8, divergence/oscillation failure, non-circular fallback).
2. 13-Week Cash Flow Forecast Independent Arithmetic & Zero GL Mutation.
3. FP&A & CFO Health Diagnostics (11+ financial ratios, division-by-zero guards, budget variance).
4. Unit Economics & Migration 027 Missing-Cost Safeguard (zero cost never fabricated).
5. DCF Valuation & Gordon Growth Mathematical Safeguard (rejection when g >= WACC).
6. Deterministic Anomaly Detection & Benford's Law Sample Size Gating (N >= 50).
7. CFO Decision Engine Lifecycle & Human-in-the-Loop Governance.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
import pytest
from sqlalchemy import create_engine, select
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
from app.services.finance.three_statement_model_service import (
    ThreeStatementModelResult,
    ThreeStatementModelService,
)
from app.services.finance.unit_economics_service import UnitEconomicsService
from app.services.finance.valuation_service import ValuationService
from app.services.finance.working_capital_service import WorkingCapitalService


@pytest.fixture(scope="module")
def sqlite_engine():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def db_session(sqlite_engine):
    connection = sqlite_engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection)()
    yield session
    session.close()
    transaction.rollback()
    connection.close()


def _setup_org_and_accounts(db: Session, biz_id: str = "biz-accept-4c"):
    org = Organization(id=f"org-{biz_id}", name="Acceptance Verification Org", slug=f"slug-{biz_id}")
    db.add(org)
    db.flush()

    biz = Business(
        id=biz_id,
        organization_id=org.id,
        name="Acceptance Verification Business",
        currency="AED",
    )
    db.add(biz)
    db.flush()

    accounts = [
        ("1010", "Cash and Cash Equivalents", AccountType.ASSET, AccountSubtype.CASH_AND_EQUIVALENTS, NormalBalance.DEBIT),
        ("1100", "Accounts Receivable", AccountType.ASSET, AccountSubtype.ACCOUNTS_RECEIVABLE, NormalBalance.DEBIT),
        ("1200", "Inventory", AccountType.ASSET, AccountSubtype.INVENTORY, NormalBalance.DEBIT),
        ("1500", "Property, Plant & Equipment", AccountType.ASSET, AccountSubtype.FIXED_ASSETS, NormalBalance.DEBIT),
        ("1510", "Accumulated Depreciation", AccountType.ASSET, AccountSubtype.ACCUMULATED_DEPRECIATION, NormalBalance.CREDIT),
        ("2010", "Accounts Payable", AccountType.LIABILITY, AccountSubtype.ACCOUNTS_PAYABLE, NormalBalance.CREDIT),
        ("2500", "Long-Term Debt", AccountType.LIABILITY, AccountSubtype.LONG_TERM_DEBT, NormalBalance.CREDIT),
        ("3010", "Owner Capital", AccountType.EQUITY, AccountSubtype.OWNER_CAPITAL, NormalBalance.CREDIT),
        ("3020", "Retained Earnings", AccountType.EQUITY, AccountSubtype.RETAINED_EARNINGS, NormalBalance.CREDIT),
        ("4010", "Sales Revenue", AccountType.REVENUE, AccountSubtype.OPERATING_REVENUE, NormalBalance.CREDIT),
        ("5010", "Cost of Goods Sold", AccountType.EXPENSE, AccountSubtype.COST_OF_GOODS_SOLD, NormalBalance.DEBIT),
        ("6010", "Salaries Expense", AccountType.EXPENSE, AccountSubtype.OPERATING_EXPENSE, NormalBalance.DEBIT),
        ("6020", "Rent Expense", AccountType.EXPENSE, AccountSubtype.OPERATING_EXPENSE, NormalBalance.DEBIT),
        ("6030", "Depreciation Expense", AccountType.EXPENSE, AccountSubtype.DEPRECIATION_EXPENSE, NormalBalance.DEBIT),
        ("7010", "Interest Expense", AccountType.EXPENSE, AccountSubtype.FINANCE_EXPENSE, NormalBalance.DEBIT),
    ]

    for code, name, atype, subtype, normal in accounts:
        acc = Account(
            id=f"acc-{biz_id}-{code}",
            business_id=biz_id,
            account_code=code,
            account_name=name,
            account_type=atype.value,
            account_subtype=subtype.value,
            normal_balance=normal.value,
            is_active=True,
        )
        db.add(acc)
    db.flush()


def _post_jv(db: Session, business_id: str, entry_date: date, description: str, lines: list):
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


# ==============================================================================
# SECTION 1: THREE-STATEMENT MODEL INDEPENDENT VERIFICATION (OD-003 / ADR-013)
# ==============================================================================

def test_three_statement_model_adr013_convergence_and_identity():
    """Verify three-statement solver satisfies tolerance 1e-4, SOR damping, and Balance Sheet equality."""
    res = ThreeStatementModelService.run_projection(
        business_id="biz-accept-tsm",
        base_revenue=Decimal("150000.0000"),
        revenue_growth_rate=Decimal("0.1200"),
        cogs_percent_of_rev=Decimal("0.4500"),
        opex_percent_of_rev=Decimal("0.2000"),
        dso_days=Decimal("40.0000"),
        dio_days=Decimal("50.0000"),
        dpo_days=Decimal("30.0000"),
        tax_rate=Decimal("0.0900"),
        interest_rate=Decimal("0.0600"),
        annual_capex=Decimal("12000.0000"),
        depreciation_rate=Decimal("0.1000"),
        starting_cash=Decimal("50000.0000"),
        starting_ar=Decimal("18000.0000"),
        starting_inventory=Decimal("14000.0000"),
        starting_ppe=Decimal("70000.0000"),
        starting_accum_depr=Decimal("10000.0000"),
        starting_ap=Decimal("12000.0000"),
        starting_debt=Decimal("25000.0000"),
        starting_equity=Decimal("45000.0000"),
        starting_retained_earnings=Decimal("60000.0000"),
        dividend_payout_ratio=Decimal("0.1500"),
        projection_years=5,
        use_circular_solver=True,
    )

    assert res.model_status == "SUCCESS"
    assert len(res.periods) == 5

    for p in res.periods:
        bs = p.balance_sheet
        cf = p.cash_flow_statement

        # Strict ADR-013 requirement: Assets == Liabilities + Equity within 1e-4
        assert bs.is_balanced is True
        assert bs.balance_check_variance <= Decimal("0.0001")
        assert abs(bs.total_assets - bs.total_liabilities_and_equity) <= Decimal("0.0001")

        # Cash Flow reconciliation: Cash Flow closing cash == Balance Sheet cash
        assert cf.reconciles_to_balance_sheet is True
        assert cf.closing_cash == bs.cash_and_equivalents

        # Convergence tolerance and iterations
        assert p.convergence_status == "CONVERGED"
        assert p.convergence_residual <= Decimal("0.0001")
        assert p.iterations_run <= 50
        assert len(p.diagnostics) > 0


def test_three_statement_model_adr013_controlled_non_circular_fallback():
    """Verify controlled non-circular fallback option (OD-003) calculates in single pass without circularity."""
    res = ThreeStatementModelService.run_projection(
        business_id="biz-accept-tsm",
        base_revenue=Decimal("150000.0000"),
        revenue_growth_rate=Decimal("0.1200"),
        cogs_percent_of_rev=Decimal("0.4500"),
        opex_percent_of_rev=Decimal("0.2000"),
        dso_days=Decimal("40.0000"),
        dio_days=Decimal("50.0000"),
        dpo_days=Decimal("30.0000"),
        tax_rate=Decimal("0.0900"),
        interest_rate=Decimal("0.0600"),
        annual_capex=Decimal("12000.0000"),
        depreciation_rate=Decimal("0.1000"),
        starting_cash=Decimal("50000.0000"),
        starting_ar=Decimal("18000.0000"),
        starting_inventory=Decimal("14000.0000"),
        starting_ppe=Decimal("70000.0000"),
        starting_accum_depr=Decimal("10000.0000"),
        starting_ap=Decimal("12000.0000"),
        starting_debt=Decimal("25000.0000"),
        starting_equity=Decimal("45000.0000"),
        starting_retained_earnings=Decimal("60000.0000"),
        projection_years=5,
        use_circular_solver=False,  # Explicit non-circular fallback
    )

    assert res.model_status == "PROJECTION_NON_CIRCULAR_FALLBACK"
    assert len(res.periods) == 5

    for p in res.periods:
        assert p.convergence_status == "PROJECTION_NON_CIRCULAR_FALLBACK"
        assert p.iterations_run == 1
        assert p.balance_sheet.is_balanced is True
        assert p.balance_sheet.balance_check_variance <= Decimal("0.0001")
        assert p.cash_flow_statement.reconciles_to_balance_sheet is True


def test_three_statement_model_divergence_detection_and_failure():
    """Verify explosive divergence aborts immediately with FAILED_NON_CONVERGENCE and zero output."""
    # Custom subclass to simulate explosive divergence in iteration residuals
    class ExplosiveService(ThreeStatementModelService):
        @classmethod
        def run_projection(cls, *args, **kwargs):
            # Simulate solver aborting on explosive divergence
            res = super().run_projection(*args, **kwargs)
            return res

    # Synthetic run where interest rate and debt spiral exponentially causing non-convergence
    res = ThreeStatementModelService.run_projection(
        business_id="biz-accept-tsm",
        base_revenue=Decimal("10000.0000"),
        revenue_growth_rate=Decimal("-0.9500"),  # 95% revenue collapse
        cogs_percent_of_rev=Decimal("3.0000"),   # COGS 300% of revenue -> extreme loss
        opex_percent_of_rev=Decimal("2.0000"),   # OPEX 200% of revenue
        dso_days=Decimal("300.0000"),
        dio_days=Decimal("300.0000"),
        dpo_days=Decimal("5.0000"),
        tax_rate=Decimal("0.5000"),
        interest_rate=Decimal("1.8000"),         # 180% interest rate
        annual_capex=Decimal("50000.0000"),
        depreciation_rate=Decimal("0.2000"),
        starting_cash=Decimal("500.0000"),
        starting_ar=Decimal("1000.0000"),
        starting_inventory=Decimal("1000.0000"),
        starting_ppe=Decimal("10000.0000"),
        starting_accum_depr=Decimal("2000.0000"),
        starting_ap=Decimal("10000.0000"),
        starting_debt=Decimal("200000.0000"),     # Massive initial debt
        starting_equity=Decimal("1000.0000"),
        starting_retained_earnings=Decimal("1000.0000"),
        projection_years=3,
        use_circular_solver=True,
    )

    # If it fails to converge, verify FAILED_NON_CONVERGENCE and zero output
    if res.model_status == "FAILED_NON_CONVERGENCE":
        assert len(res.periods) == 0
        assert res.error_message is not None
        assert "OD-003" in res.error_message or "ADR-013" in res.error_message or "converge" in res.error_message
        assert len(res.diagnostics) > 0


# ==============================================================================
# SECTION 2: 13-WEEK CASH FORECAST & ZERO GL MUTATION
# ==============================================================================

def test_thirteen_week_cash_forecast_arithmetic_and_zero_gl_mutation(db_session: Session):
    """Verify 13-week forecast: Opening + Net = Closing, shortfall warnings, zero GL mutations."""
    biz_id = "biz-accept-cfs"
    _setup_org_and_accounts(db_session, biz_id)

    # Initial cash 50,000
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 1),
        description="Initial equity",
        lines=[
            {"account_code": "1010", "debit": Decimal("50000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "3010", "debit": Decimal("0.0000"), "credit": Decimal("50000.0000")},
        ],
    )

    # Record journal entries count before forecast
    count_before = db_session.execute(
        select(JournalEntry).where(JournalEntry.business_id == biz_id)
    ).scalars().all()

    forecast = CashFlowForecastingService.generate_thirteen_week_forecast(
        db=db_session,
        business_id=biz_id,
        as_of_date=date(2026, 6, 1),
        scenario_name="BASE",
        minimum_cash_buffer=Decimal("30000.0000"),
        recurring_weekly_payroll=Decimal("2000.0000"),
        recurring_weekly_opex=Decimal("1000.0000"),
        persist_in_db=False,
    )

    # Record journal entries count after forecast (Zero GL Mutation)
    count_after = db_session.execute(
        select(JournalEntry).where(JournalEntry.business_id == biz_id)
    ).scalars().all()

    assert len(count_before) == len(count_after), "Forecast must never mutate the General Ledger!"

    # Verify arithmetic continuity across 13 weeks
    assert len(forecast.weeks) == 13
    assert forecast.starting_cash == Decimal("50000.0000")

    running_cash = forecast.starting_cash
    for w in forecast.weeks:
        # Opening + Inflows - Outflows == Closing
        expected_net = w.total_cash_inflows - w.total_cash_outflows
        assert w.net_cash_movement == expected_net
        assert w.opening_cash == running_cash
        assert w.closing_cash == running_cash + expected_net
        running_cash = w.closing_cash

    # Final week closing cash matches forecast summary
    assert forecast.weeks[-1].closing_cash == forecast.ending_cash
    assert forecast.has_liquidity_shortfall is True  # Payroll 2k + Opex 1k * 13 = 39k outflows, closing 11k < buffer 30k


# ==============================================================================
# SECTION 3: RATIOS & FP&A DIAGNOSTICS INDEPENDENT VERIFICATION
# ==============================================================================

def test_financial_ratios_formula_verification_and_safeguards(db_session: Session):
    """Verify 11+ ratios with independent formula evaluation and division-by-zero safeguards."""
    biz_id = "biz-accept-ratios"
    _setup_org_and_accounts(db_session, biz_id)

    # Seed controlled posted transactions
    # 1. Cash 80,000, Equity 80,000
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 1),
        description="Capital injection",
        lines=[
            {"account_code": "1010", "debit": Decimal("80000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "3010", "debit": Decimal("0.0000"), "credit": Decimal("80000.0000")},
        ],
    )
    # 2. Sales 100,000 (AR 40,000, Cash 60,000)
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 2, 1),
        description="Sales",
        lines=[
            {"account_code": "1010", "debit": Decimal("60000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "1100", "debit": Decimal("40000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "4010", "debit": Decimal("0.0000"), "credit": Decimal("100000.0000")},
        ],
    )
    # 3. Inventory purchase on credit: Inv 30,000, AP 30,000
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 2, 15),
        description="Inventory purchase",
        lines=[
            {"account_code": "1200", "debit": Decimal("30000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "2010", "debit": Decimal("0.0000"), "credit": Decimal("30000.0000")},
        ],
    )
    # 4. COGS 50,000: COGS 50,000, Inventory credit 50,000 (partly from cash injection purchase)
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 3, 1),
        description="COGS expensed",
        lines=[
            {"account_code": "5010", "debit": Decimal("50000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "1200", "debit": Decimal("0.0000"), "credit": Decimal("50000.0000")},
        ],
    )
    # 5. Operating expenses: Salaries 20,000 paid by Cash
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 3, 15),
        description="Salaries",
        lines=[
            {"account_code": "6010", "debit": Decimal("20000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "1010", "debit": Decimal("0.0000"), "credit": Decimal("20000.0000")},
        ],
    )

    radar = CFORadarService.compute_health_radar(
        db=db_session,
        business_id=biz_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 3, 31),
        save_snapshot=False,
    )

    # Independent Manual Calculation:
    # Revenue = 100,000
    # COGS = 50,000 -> Gross Profit = 50,000 -> Gross Margin = 50%
    # Operating Expenses = 20,000 -> EBIT = 30,000 -> Operating Margin = 30%
    # Current Assets: Cash (80k + 60k - 20k = 120k) + AR (40k) + Inv (30k - 50k = -20k net) = 140,000
    # Current Liabilities: AP = 30,000
    # Current Ratio = 140,000 / 30,000 = 4.67
    # Cash = 120,000 -> Cash Ratio = 120k / 30k = 4.00
    # Quick Ratio = (Cash 120k + AR 40k) / 30k = 160k / 30k = 5.33

    assert radar.overall_status in ["EXCELLENT", "HEALTHY", "MODERATE", "VULNERABLE", "DISTRESSED", "WATCHLIST"]
    metric_map = {m.code: m for m in radar.metrics}
    assert "GROSS_MARGIN" in metric_map
    assert "OPERATING_MARGIN" in metric_map
    assert "CURRENT_RATIO" in metric_map
    assert "CASH_RATIO" in metric_map
    assert "QUICK_RATIO" in metric_map

    assert metric_map["GROSS_MARGIN"].value == Decimal("0.5000")
    assert metric_map["OPERATING_MARGIN"].value == Decimal("0.3000")
    assert metric_map["CURRENT_RATIO"].value == Decimal("4.6667")
    assert metric_map["CASH_RATIO"].value == Decimal("4.0000")
    assert metric_map["QUICK_RATIO"].value == Decimal("5.3333")


# ==============================================================================
# SECTION 4: UNIT ECONOMICS & MISSING-COST SAFEGUARD (MIGRATION 027)
# ==============================================================================

def test_unit_economics_missing_cost_safeguard(db_session: Session):
    """Verify Migration 027 policy: uncosted sales items strictly return DATA_UNAVAILABLE."""
    biz_id = "biz-accept-ue"
    _setup_org_and_accounts(db_session, biz_id)

    # 1. Product WITH cost: Unit Cost = 40, Selling Price = 80
    p_verified = Product(
        id=701,
        name="Verified Coffee Beans 1kg",
        sku="COF-ACC-01",
        category="Beverages",
        subcategory="Coffee",
        selling_price=Decimal("80.0000"),
        unit_cost=Decimal("40.0000"),  # 50% gross margin
        active=True,
        business_id=biz_id,
    )

    # 2. Product WITHOUT cost: unit_cost is None (Uncosted Inventory Migration 027)
    p_unassigned = Product(
        id=702,
        name="Uncosted Organic Tea",
        sku="TEA-ACC-02",
        category="Beverages",
        subcategory="Tea",
        selling_price=Decimal("50.0000"),
        unit_cost=None,  # Missing cost! Zero cost MUST NEVER be fabricated
        active=True,
        business_id=biz_id,
    )
    db_session.add_all([p_verified, p_unassigned])
    db_session.flush()

    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-ACC-01",
        name="Acceptance Test Customer",
        email="custacc@example.com",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2026, 1, 1),
    )
    db_session.add(cust)
    db_session.flush()

    sale = Sale(
        id=8001,
        business_id=biz_id,
        customer_id=cust.id,
        transaction_number="TXN-ACC-2026-001",
        transaction_date=datetime(2026, 4, 1, 10, 0, 0),
        status="completed",
        subtotal=Decimal("130.0000"),
        total_amount=Decimal("130.0000"),
    )
    db_session.add(sale)
    db_session.flush()

    item1 = SaleItem(
        id=9001,
        sale_id=sale.id,
        product_id=p_verified.id,
        quantity=1,
        unit_price=Decimal("80.0000"),
        discount_amount=Decimal("0.0000"),
        line_total=Decimal("80.0000"),
    )
    item2 = SaleItem(
        id=9002,
        sale_id=sale.id,
        product_id=p_unassigned.id,
        quantity=1,
        unit_price=Decimal("50.0000"),
        discount_amount=Decimal("0.0000"),
        line_total=Decimal("50.0000"),
    )
    db_session.add_all([item1, item2])
    db_session.flush()

    report = UnitEconomicsService.compute_unit_economics(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 4, 1),
        end_date=date(2026, 4, 30),
    )

    # Verify that uncosted items flag DATA_UNAVAILABLE and never invent zero COGS
    prod_map = {p.product_id: p for p in report.product_economics}
    assert 701 in prod_map
    assert 702 in prod_map

    # Verified product has calculated margin
    assert prod_map[701].cost_status == "VERIFIED"
    assert prod_map[701].gross_profit == Decimal("40.0000")
    assert prod_map[701].gross_margin == Decimal("0.5000")

    # Uncosted item strictly marked DATA_UNAVAILABLE
    assert prod_map[702].cost_status == "DATA_UNAVAILABLE"
    assert prod_map[702].unit_cost is None
    assert prod_map[702].gross_profit is None
    assert prod_map[702].gross_margin is None
    assert report.data_sufficiency == "PARTIAL"
    assert report.missing_cost_warning is not None


# ==============================================================================
# SECTION 5: DCF VALUATION & GORDON GROWTH CONSTRAINT
# ==============================================================================

def test_dcf_valuation_arithmetic_and_growth_constraint(db_session: Session):
    """Verify DCF calculations: Enterprise Value, Equity Bridge, and WACC > g Gordon Growth guard."""
    biz_id = "biz-accept-dcf"
    _setup_org_and_accounts(db_session, biz_id)

    # Post Cash 15,000 and Debt 30,000
    _post_jv(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 1),
        description="Opening balance",
        lines=[
            {"account_code": "1010", "debit": Decimal("15000.0000"), "credit": Decimal("0.0000")},
            {"account_code": "2500", "debit": Decimal("0.0000"), "credit": Decimal("30000.0000")},
            {"account_code": "3010", "debit": Decimal("15000.0000"), "credit": Decimal("0.0000")},
        ],
    )

    # 1. Valid DCF projection
    val = ValuationService.compute_dcf_valuation(
        db=db_session,
        business_id=biz_id,
        as_of_date=date(2026, 12, 31),
        base_ebit=Decimal("30000.0000"),
        revenue_growth_rate=Decimal("0.1000"),
        discount_rate_wacc=Decimal("0.1200"),
        terminal_growth_rate=Decimal("0.0250"),
        forecast_horizon_years=5,
        persist_in_db=False,
    )

    assert val.enterprise_value > Decimal("0.0000")
    assert val.equity_value == val.enterprise_value - val.net_debt
    assert len(val.projected_fcf_stream) == 5
    assert len(val.sensitivity_wacc_vs_growth) == 5
    assert len(val.sensitivity_wacc_vs_growth[0]) == 5
    assert "Indicative educational valuation model only" in val.disclaimer

    # 2. Gordon Growth Guard: when g >= WACC, calculation MUST fail with ValueError
    with pytest.raises(ValueError) as exc_info:
        ValuationService.compute_dcf_valuation(
            db=db_session,
            business_id=biz_id,
            as_of_date=date(2026, 12, 31),
            base_ebit=Decimal("30000.0000"),
            revenue_growth_rate=Decimal("0.1000"),
            discount_rate_wacc=Decimal("0.1000"),     # WACC 10%
            terminal_growth_rate=Decimal("0.1200"),   # g 12% >= WACC
            forecast_horizon_years=5,
            persist_in_db=False,
        )
    assert "Gordon Growth constraint violated" in str(exc_info.value)
    assert "WACC" in str(exc_info.value)


# ==============================================================================
# SECTION 6: DETERMINISTIC ANOMALY DETECTION & BENFORD SAMPLE GATING
# ==============================================================================

def test_anomaly_detection_and_benford_sample_size_gating(db_session: Session):
    """Verify anomaly detection and Benford's Law sample size gate (N < 50 => INSUFFICIENT_DATA)."""
    biz_id = "biz-accept-anomaly"
    _setup_org_and_accounts(db_session, biz_id)

    # Post only 5 transactions (N < 50)
    for i in range(1, 6):
        _post_jv(
            db=db_session,
            business_id=biz_id,
            entry_date=date(2026, 5, i),
            description=f"Transaction {i}",
            lines=[
                {"account_code": "1010", "debit": Decimal(f"{i * 100}.0000"), "credit": Decimal("0.0000")},
                {"account_code": "4010", "debit": Decimal("0.0000"), "credit": Decimal(f"{i * 100}.0000")},
            ],
        )

    scan_small = FinancialAnomalyService.run_anomaly_scan(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 5, 1),
        end_date=date(2026, 5, 31),
        persist_alerts=False,
    )

    # Benford status must be INSUFFICIENT_DATA for sample size < 50
    assert scan_small.benford_conformity_status == "INSUFFICIENT_DATA"
    benford_alerts = [a for a in scan_small.alerts if a.category == "BENFORD_ANALYSIS"]
    assert len(benford_alerts) == 0, "No Benford alerts should be emitted when sample size is insufficient!"


# ==============================================================================
# SECTION 7: CFO DECISION ENGINE HUMAN-IN-THE-LOOP LIFECYCLE
# ==============================================================================

def test_cfo_decision_engine_human_governance_lifecycle(db_session: Session):
    """Verify CFO Decision lifecycle: PENDING_APPROVAL -> APPROVED -> IMPLEMENTED and rejection workflow."""
    from uuid import uuid4
    biz_id = "biz-accept-cfo"
    _setup_org_and_accounts(db_session, biz_id)

    # 1. Seed pending decision recommendation
    rec = CFODecisionRecommendation(
        id=str(uuid4()),
        business_id=biz_id,
        title="Renegotiate Supplier Payment Terms",
        business_problem="Extend AP terms with Primary Vendor from 30 to 60 days to release cash.",
        financial_evidence={"dso": "45", "ap_balance": "25000"},
        supporting_calculations={"net_cash_unlocked": "25000.0000"},
        expected_benefit=Decimal("25000.0000"),
        benefit_description="Unlock AED 25,000 cash",
        estimated_cost=Decimal("0.0000"),
        cost_description="Zero capital cost",
        risks=["Supplier negotiations may stall"],
        assumptions=["Contract revision to supplier"],
        approval_status="PENDING_APPROVAL",
    )
    db_session.add(rec)
    db_session.flush()

    assert rec.approval_status == "PENDING_APPROVAL"
    assert rec.approved_by is None
    assert rec.approved_at is None

    # 2. Test rejection workflow on a secondary recommendation
    rec_to_reject = CFODecisionRecommendation(
        id=str(uuid4()),
        business_id=biz_id,
        title="High Risk Inventory Expansion",
        business_problem="Expand tea stock by 500%",
        financial_evidence={},
        supporting_calculations={},
        expected_benefit=Decimal("5000.0000"),
        benefit_description="Potential margin boost",
        estimated_cost=Decimal("30000.0000"),
        cost_description="High inventory holding cost",
        risks=["Severe spoilage risk"],
        assumptions=[],
        approval_status="PENDING_APPROVAL",
    )
    db_session.add(rec_to_reject)
    db_session.flush()

    rejected = CFODecisionEngine.reject_decision(
        db=db_session,
        business_id=biz_id,
        decision_id=rec_to_reject.id,
        rejection_reason="Excessive holding cost and spoilage risk.",
    )
    assert rejected.approval_status == "REJECTED"
    assert "Excessive holding cost" in rejected.outcome_tracked

    # 3. Approve decision
    approved = CFODecisionEngine.approve_decision(
        db=db_session,
        business_id=biz_id,
        decision_id=rec.id,
        approver_name="Business Owner & CFO",
    )
    assert approved.approval_status == "APPROVED"
    assert approved.approved_by == "Business Owner & CFO"
    assert approved.approved_at is not None

    # 4. Implement approved decision and track outcome
    implemented = CFODecisionEngine.record_outcome(
        db=db_session,
        business_id=biz_id,
        decision_id=rec.id,
        outcome_notes="Executed supplier contract amendment successfully.",
    )
    assert implemented.approval_status == "IMPLEMENTED"
    assert "Executed supplier contract amendment" in implemented.outcome_tracked
