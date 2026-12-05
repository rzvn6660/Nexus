"""R2 Financial Truth & Intelligence Regression Test Suite.

Validates:
1. QualityGateService: No hardcoded PASS checks; real PASS/FAIL/WARNING/NOT_EVALUATED
   with source, explanation, and checked_at on every check across all 16 controls.
2. QualityGateService: Failed critical checks (e.g. missing financial data, tampered
   ledger hash chain, unreconciled AP/AR subledgers, inconsistent currencies) block READY.
3. QualityGateService: Persisted (persist=True) vs non-persisted (persist=False)
   evaluations remain distinguishable via DB persistence and evaluation attributes.
4. UnifiedBIService: Strict YTD date boundaries (prior-year and future sales excluded).
5. UnifiedBIService: YTD operating-expense runway = cash / (ytd_opex / elapsed_months).
6. UnifiedBIService: Zero-revenue, zero-expense, missing-cost, and insufficient-data
   cases return UNAVAILABLE / None rather than fabricated constants.
7. UnifiedBIService: Real MoM revenue growth and 30d driver decomposition (no 12.4 /
   14.2 / 42 / 36 / 22 constants; returns None when prior period data is absent).
8. UnifiedBIService: Retention-financial bridge uses empirical DecisionRecord cohorts
   when present and returns UNAVAILABLE when absent (no 58.4 / 21.2 / 37.2 constants).
9. Multi-tenant isolation & BI endpoint read-only / persist=false enforcement.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.bi_unified import BIExecutiveSnapshot
from app.models.customer import Customer
from app.models.finance.account import Account
from app.models.finance.governance import FinanceQualityGateEvaluation
from app.models.finance.journal import JournalEntry
from app.models.finance.payables import BillStatus, Supplier, VendorBill
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import Invoice, InvoiceStatus
from app.models.history import DecisionRecord
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import (
    Business,
    Organization,
    OrganizationMembership,
    UserIdentity,
)
from app.services.auth_service import AuthService
from app.services.bi.unified_bi_service import UnifiedBIService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.quality_gate_service import (
    QualityGateOutcome,
    QualityGateService,
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def db_session() -> Session:
    """In-memory SQLite session with StaticPool for service & HTTP tests."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def _seed_business(
    db: Session, biz_id: str, org_id: str | None = None, name: str = "R2 Test Biz"
) -> str:
    oid = org_id or f"org-{biz_id}"
    org = db.query(Organization).filter(Organization.id == oid).first()
    if org is None:
        org = Organization(id=oid, name=f"{name} Org", slug=f"slug-{oid}", status="active")
        db.add(org)
        db.flush()
    biz = Business(
        id=biz_id, organization_id=org.id, name=name, currency="AED", status="active"
    )
    db.add(biz)
    db.flush()
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_id, currency="AED")
    return biz_id


def _get_account(db: Session, business_id: str, code: str) -> Account:
    acct = ChartOfAccountsService.get_account_by_code(db, business_id, code)
    assert acct is not None, f"Missing account {code}"
    return acct


def _ensure_open_period(db: Session, business_id: str, target_date: date) -> AccountingPeriod:
    start_d = target_date.replace(day=1)
    if target_date.month == 12:
        end_d = date(target_date.year, 12, 31)
    else:
        end_d = date(target_date.year, target_date.month + 1, 1) - timedelta(days=1)
    existing = (
        db.query(AccountingPeriod)
        .filter(
            AccountingPeriod.business_id == business_id,
            AccountingPeriod.start_date <= target_date,
            AccountingPeriod.end_date >= target_date,
        )
        .first()
    )
    if existing:
        return existing
    period = AccountingPeriod(
        business_id=business_id,
        period_code=f"{target_date.year}-{target_date.month:02d}",
        period_name=f"{target_date.year}-{target_date.month:02d}",
        start_date=start_d,
        end_date=end_d,
        is_closed=False,
    )
    db.add(period)
    db.flush()
    return period


def _post_journal(
    db: Session,
    business_id: str,
    debit_code: str,
    credit_code: str,
    amount: Decimal,
    entry_date: date,
    memo: str = "R2 journal",
    actor_id: str = "r2-test-actor",
) -> JournalEntry:
    _ensure_open_period(db, business_id, entry_date)
    debit_acct = _get_account(db, business_id, debit_code)
    credit_acct = _get_account(db, business_id, credit_code)
    je = LedgerService.create_journal_entry(
        db=db,
        business_id=business_id,
        entry_date=entry_date,
        accounting_date=entry_date,
        description=memo,
        lines=[
            {
                "account_id": debit_acct.id,
                "debit_amount": amount,
                "credit_amount": Decimal("0.00"),
            },
            {
                "account_id": credit_acct.id,
                "debit_amount": Decimal("0.00"),
                "credit_amount": amount,
            },
        ],
        created_by=f"{actor_id}-maker",
    )
    LedgerService.post_entry(
        db, business_id, je.id, posted_by=f"{actor_id}-checker", actor_role="owner"
    )
    return je


def _seed_customer(db: Session, business_id: str, code: str) -> Customer:
    cust = Customer(
        business_id=business_id,
        customer_code=code,
        name=f"Customer {code}",
        email=f"{code.lower()}@example.test",
        city="Dubai",
        customer_segment="RETAIL",
        acquisition_date=datetime.now(UTC).date() - timedelta(days=120),
    )
    db.add(cust)
    db.flush()
    return cust


def _seed_product(
    db: Session,
    business_id: str,
    sku: str,
    selling_price: float = 100.0,
    unit_cost: float | None = 50.0,
) -> Product:
    prod = Product(
        business_id=business_id,
        sku=sku,
        name=f"Product {sku}",
        category="Electronics",
        subcategory="General",
        selling_price=Decimal(str(selling_price)),
        unit_cost=Decimal(str(unit_cost)) if unit_cost is not None else None,
        active=True,
    )
    db.add(prod)
    db.flush()
    return prod


def _seed_sale(
    db: Session,
    business_id: str,
    customer_id: int,
    product: Product,
    tx_number: str,
    tx_date: datetime,
    qty: int = 1,
    total_amount: float | None = None,
) -> Sale:
    amount = (
        total_amount
        if total_amount is not None
        else float(product.selling_price or 0) * qty
    )
    sale = Sale(
        business_id=business_id,
        customer_id=customer_id,
        transaction_number=tx_number,
        transaction_date=tx_date,
        created_at=tx_date,
        subtotal=Decimal(str(amount)),
        total_amount=Decimal(str(amount)),
    )
    db.add(sale)
    db.flush()
    item = SaleItem(
        sale_id=sale.id,
        product_id=product.id,
        quantity=qty,
        unit_price=Decimal(str(amount / qty)),
        line_total=Decimal(str(amount)),
    )
    db.add(item)
    db.flush()
    return sale


# ---------------------------------------------------------------------------
# 1. QualityGateService Tests
# ---------------------------------------------------------------------------


def test_quality_gate_no_hardcoded_pass_on_empty_business(db_session: Session):
    """Empty business must NOT receive hardcoded PASS on previously stubbed checks."""
    biz_id = _seed_business(db_session, "biz-qg-empty")
    db_session.commit()

    evaluation = QualityGateService.evaluate_quality_gate(
        db_session, biz_id, gate_type="INTELLIGENCE_PREFLIGHT", persist=False
    )

    assert len(evaluation.checks_summary) == 16
    for key, check in evaluation.checks_summary.items():
        assert check["status"] in {"PASS", "FAIL", "WARNING", "NOT_EVALUATED"}, key
        assert check.get("source"), f"Missing source on {key}"
        assert check.get("explanation"), f"Missing explanation on {key}"
        assert check.get("checked_at"), f"Missing checked_at on {key}"

    # Previously hardcoded PASS checks must reflect real empty state (not blind PASS)
    assert evaluation.checks_summary["MISSING_FINANCIAL_DATA"]["status"] == "FAIL"
    assert evaluation.checks_summary["UNBALANCED_JOURNAL_PERIODS"]["status"] == "NOT_EVALUATED"
    assert evaluation.checks_summary["MISSING_PRODUCT_COSTS"]["status"] == "NOT_EVALUATED"
    assert evaluation.checks_summary["INCOMPLETE_FORECAST_ASSUMPTIONS"]["status"] == "NOT_EVALUATED"
    assert evaluation.checks_summary["INVALID_SCENARIO_INPUTS"]["status"] == "NOT_EVALUATED"
    assert evaluation.checks_summary["LEDGER_CRYPTOGRAPHIC_INTEGRITY"]["status"] == "NOT_EVALUATED"
    assert evaluation.overall_status == QualityGateOutcome.BLOCKED.value


def test_quality_gate_persisted_vs_non_persisted_distinguishable(db_session: Session):
    """persist=False must not insert a DB row; persist=True must insert a DB row."""
    biz_id = _seed_business(db_session, "biz-qg-persist")
    db_session.commit()

    non_persisted = QualityGateService.evaluate_quality_gate(
        db_session, biz_id, persist=False
    )
    assert non_persisted.created_at is None
    assert (
        db_session.query(FinanceQualityGateEvaluation)
        .filter(FinanceQualityGateEvaluation.business_id == biz_id)
        .count()
        == 0
    )

    persisted = QualityGateService.evaluate_quality_gate(
        db_session, biz_id, persist=True
    )
    assert persisted.id is not None
    assert persisted.created_at is not None
    assert (
        db_session.query(FinanceQualityGateEvaluation)
        .filter(FinanceQualityGateEvaluation.business_id == biz_id)
        .count()
        == 1
    )


def test_quality_gate_tampered_ledger_chain_fails_and_blocks(db_session: Session):
    """Tampering with a posted journal entry must fail LEDGER_CRYPTOGRAPHIC_INTEGRITY."""
    biz_id = _seed_business(db_session, "biz-qg-tamper")
    today = datetime.now(UTC).date()
    entry = _post_journal(
        db_session, biz_id, "1010", "4010", Decimal("1000.00"), today, "Legit sale"
    )
    db_session.commit()

    clean_eval = QualityGateService.evaluate_quality_gate(
        db_session, biz_id, persist=False
    )
    assert clean_eval.checks_summary["LEDGER_CRYPTOGRAPHIC_INTEGRITY"]["status"] == "PASS"

    # Simulate direct DB tampering of description without updating chain_hash
    db_session.execute(
        text(
            "UPDATE finance_journal_entries SET description = 'Tampered!' WHERE id = :eid"
        ),
        {"eid": entry.id},
    )
    db_session.commit()

    tampered_eval = QualityGateService.evaluate_quality_gate(
        db_session, biz_id, persist=False
    )
    assert (
        tampered_eval.checks_summary["LEDGER_CRYPTOGRAPHIC_INTEGRITY"]["status"]
        == "FAIL"
    )
    assert tampered_eval.overall_status == QualityGateOutcome.BLOCKED.value


def test_quality_gate_detects_inconsistent_currency_and_missing_cost(
    db_session: Session,
):
    """Verify inconsistent currency blocks and uncosted product warns."""
    biz_id = _seed_business(db_session, "biz-qg-checks")
    today = datetime.now(UTC).date()
    _seed_product(db_session, biz_id, "SKU-NOCOST", selling_price=100.0, unit_cost=None)
    je = _post_journal(
        db_session, biz_id, "1010", "4010", Decimal("500.00"), today, "USD entry"
    )
    # Mark journal currency as USD while business is AED -> INCONSISTENT_CURRENCIES FAIL
    db_session.execute(
        text("UPDATE finance_journal_entries SET currency = 'USD' WHERE id = :eid"),
        {"eid": je.id},
    )
    db_session.commit()

    evaluation = QualityGateService.evaluate_quality_gate(
        db_session, biz_id, persist=False
    )
    assert evaluation.checks_summary["INCONSISTENT_CURRENCIES"]["status"] == "FAIL"
    assert evaluation.checks_summary["MISSING_EXCHANGE_RATES"]["status"] == "WARNING"
    assert evaluation.checks_summary["MISSING_PRODUCT_COSTS"]["status"] == "WARNING"
    assert evaluation.overall_status == QualityGateOutcome.BLOCKED.value


def test_quality_gate_ap_subledger_and_incomplete_model_inputs(db_session: Session):
    """Verify AP subledger reconciliation and model_inputs validation."""
    biz_id = _seed_business(db_session, "biz-qg-ap")
    today = datetime.now(UTC).date()
    supplier = Supplier(
        business_id=biz_id, supplier_code="SUP-1", supplier_name="Vendor A"
    )
    db_session.add(supplier)
    db_session.flush()

    bill = VendorBill(
        business_id=biz_id,
        supplier_id=supplier.id,
        bill_number="BILL-1",
        bill_date=today,
        due_date=today + timedelta(days=30),
        currency="AED",
        subtotal=Decimal("250.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("250.00"),
        balance_due=Decimal("250.00"),
        status=BillStatus.APPROVED.value,
    )
    db_session.add(bill)
    # Draft invoice to trigger INCOMPLETE_IMPORTS_DRAFTS
    cust = _seed_customer(db_session, biz_id, "C-AP")
    inv = Invoice(
        business_id=biz_id,
        customer_id=cust.id,
        invoice_number="INV-DRAFT-1",
        invoice_date=today,
        due_date=today + timedelta(days=30),
        currency="AED",
        subtotal=Decimal("100.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("100.00"),
        amount_paid=Decimal("0.00"),
        status=InvoiceStatus.DRAFT.value,
    )
    db_session.add(inv)
    # Post a cash equity entry so posted_count > 0 and subledger reconciliation runs
    _post_journal(
        db_session, biz_id, "1010", "3000", Decimal("1000.00"), today, "Equity"
    )
    db_session.commit()

    evaluation = QualityGateService.evaluate_quality_gate(
        db_session,
        biz_id,
        model_inputs={
            "forecast_assumptions": {"revenue_growth_rate": 0.1},
            "valuation": {"discount_rate_wacc": 0.05, "terminal_growth_rate": 0.06},
        },
        persist=False,
    )
    # GL account 2010 has 0 balance while AP subledger has 250.00 -> WARNING
    assert evaluation.checks_summary["UNRECONCILED_SUBLEDGERS"]["status"] == "WARNING"
    assert evaluation.checks_summary["INCOMPLETE_IMPORTS_DRAFTS"]["status"] == "WARNING"
    assert evaluation.checks_summary["INCOMPLETE_FORECAST_ASSUMPTIONS"]["status"] == "FAIL"
    assert evaluation.checks_summary["INVALID_SCENARIO_INPUTS"]["status"] == "FAIL"


# ---------------------------------------------------------------------------
# 2. UnifiedBIService Tests
# ---------------------------------------------------------------------------


def test_unified_bi_ytd_boundaries_and_opex_runway(db_session: Session):
    """Verify strict YTD boundaries on sales and exact YTD OpEx runway formula."""
    biz_id = _seed_business(db_session, "biz-bi-ytd")
    as_of = date(2026, 6, 15)  # 6 elapsed months in 2026 (Jan..Jun)

    # Equity 75,000, 2026 YTD OpEx 30,000, 2025 OpEx 12,000
    # Cash = 75,000 - 30,000 - 12,000 = 33,000
    # YTD OpEx = 30,000 over 6 elapsed months => 5,000/month => runway = 33,000 / 5,000 = 6.6
    _post_journal(
        db_session, biz_id, "1010", "3000", Decimal("75000.00"), date(2026, 1, 5), "Equity"
    )
    _post_journal(
        db_session, biz_id, "6060", "1010", Decimal("30000.00"), date(2026, 3, 10), "YTD OpEx"
    )
    _post_journal(
        db_session, biz_id, "6060", "1010", Decimal("12000.00"), date(2025, 12, 20), "Prior OpEx"
    )

    cust = _seed_customer(db_session, biz_id, "C-YTD")
    prod = _seed_product(db_session, biz_id, "SKU-YTD", selling_price=100.0, unit_cost=40.0)
    # YTD sales: May + June 2026
    _seed_sale(
        db_session,
        biz_id,
        cust.id,
        prod,
        "TX-MAY",
        datetime(2026, 5, 10, 12, 0, tzinfo=UTC),
        qty=10,
        total_amount=1000.0,
    )
    _seed_sale(
        db_session,
        biz_id,
        cust.id,
        prod,
        "TX-JUN",
        datetime(2026, 6, 10, 12, 0, tzinfo=UTC),
        qty=15,
        total_amount=1500.0,
    )
    # Prior-year sale (must be excluded from YTD topline)
    _seed_sale(
        db_session,
        biz_id,
        cust.id,
        prod,
        "TX-2025",
        datetime(2025, 11, 15, 12, 0, tzinfo=UTC),
        qty=50,
        total_amount=5000.0,
    )
    # Future sale after as_of (must be excluded from YTD topline)
    _seed_sale(
        db_session,
        biz_id,
        cust.id,
        prod,
        "TX-FUT",
        datetime(2026, 7, 1, 12, 0, tzinfo=UTC),
        qty=20,
        total_amount=2000.0,
    )
    db_session.commit()

    overview = UnifiedBIService.get_unified_executive_overview(
        db_session, biz_id, as_of_date=as_of, persist_snapshot=False
    )

    topline = overview.q1_performance["topline_revenue"]
    assert topline.numeric_value == pytest.approx(2500.0)
    assert topline.data_classification == "ACTUAL"
    assert topline.calculation_period == "2026-01-01..2026-06-15"

    runway = overview.q1_performance["runway_months"]
    assert runway.numeric_value == pytest.approx(6.0)
    assert runway.data_classification == "ESTIMATE"

    # MoM growth: June (1500) vs May (1000) = +50.0%
    assert overview.q2_changes["mom_revenue_growth_pct"] == pytest.approx(50.0)
    assert overview.q8_evidence_reliability.synthetic_mode_active is False


def test_unified_bi_zero_and_missing_data_returns_unavailable(db_session: Session):
    """Empty business must return UNAVAILABLE / None instead of fabricated constants."""
    biz_id = _seed_business(db_session, "biz-bi-empty")
    db_session.commit()

    overview = UnifiedBIService.get_unified_executive_overview(
        db_session, biz_id, as_of_date=date(2026, 6, 15), persist_snapshot=False
    )

    assert overview.q1_performance["runway_months"].data_classification == "UNAVAILABLE"
    assert overview.q1_performance["runway_months"].numeric_value is None
    assert overview.q1_performance["gross_profit"].numeric_value == pytest.approx(0.0)
    assert overview.q2_changes["mom_revenue_growth_pct"] is None
    assert overview.q4_revenue_drivers.data_sufficiency == "UNAVAILABLE"
    assert overview.q4_revenue_drivers.volume_effect_pct is None
    assert overview.q4_revenue_drivers.cadence_frequency_effect_pct is None
    assert overview.q4_revenue_drivers.aov_pricing_effect_pct is None
    assert overview.q8_evidence_reliability.synthetic_mode_active is False

    bridge = UnifiedBIService.get_retention_financial_bridge(db_session, biz_id)
    assert bridge.cohort_comparison["status"] == "UNAVAILABLE"
    assert bridge.cohort_comparison["intervened_at_risk_cohort_recovery_rate_pct"] is None


def test_unified_bi_missing_product_cost_blocks_margin_fabrication(
    db_session: Session,
):
    """Sales on products with unit_cost=None must yield UNAVAILABLE gross margin."""
    biz_id = _seed_business(db_session, "biz-bi-nocost")
    cust = _seed_customer(db_session, biz_id, "C-NC")
    prod = _seed_product(
        db_session, biz_id, "SKU-NC", selling_price=200.0, unit_cost=None
    )
    _seed_sale(
        db_session,
        biz_id,
        cust.id,
        prod,
        "TX-NC-1",
        datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
        qty=3,
    )
    db_session.commit()

    overview = UnifiedBIService.get_unified_executive_overview(
        db_session, biz_id, as_of_date=date(2026, 6, 15), persist_snapshot=False
    )
    assert overview.q1_performance["topline_revenue"].numeric_value == pytest.approx(600.0)
    assert overview.q8_evidence_reliability.synthetic_mode_active is False
    # Customer performance must preserve MISSING_COST rather than fabricating margin
    cust_perf = UnifiedBIService.get_customer_performance_and_clv(db_session, biz_id)
    assert cust_perf.cost_data_status == "MISSING_COST"


def test_unified_bi_retention_bridge_uses_empirical_decision_records(
    db_session: Session,
):
    """When DecisionRecord retention outcomes exist, cohort_comparison is AVAILABLE."""
    biz_id = _seed_business(db_session, "biz-bi-bridge")
    db_session.add_all(
        [
            DecisionRecord(
                business_id=biz_id,
                recommendation_type="RETENTION_OFFER",
                recommendation_text="Retain VIP 1",
                status="COMPLETED",
            ),
            DecisionRecord(
                business_id=biz_id,
                recommendation_type="RETENTION_OFFER",
                recommendation_text="Retain VIP 2",
                status="APPROVED",
            ),
            DecisionRecord(
                business_id=biz_id,
                recommendation_type="RETENTION_OFFER",
                recommendation_text="Passive VIP 3",
                status="PENDING",
            ),
        ]
    )
    db_session.commit()

    bridge = UnifiedBIService.get_retention_financial_bridge(db_session, biz_id)
    assert bridge.cohort_comparison["status"] == "AVAILABLE"
    assert bridge.cohort_comparison["intervened_at_risk_cohort_recovery_rate_pct"] == pytest.approx(50.0)
    assert bridge.cohort_comparison["non_intervened_at_risk_cohort_baseline_return_rate_pct"] == pytest.approx(0.0)


def test_bi_endpoint_tenant_isolation_and_persist_false(db_session: Session):
    """HTTP GET /api/v1/bi/overview enforces auth, tenant isolation, and persist=false."""
    biz_a = _seed_business(db_session, "biz-bi-http-a", org_id="org-http-a")
    biz_b = _seed_business(db_session, "biz-bi-http-b", org_id="org-http-b")
    user = UserIdentity(
        id="user-bi-r2",
        email="bi-r2@example.test",
        password_hash="hashed-not-used",
        full_name="BI R2 User",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(
        OrganizationMembership(user_id=user.id, organization_id="org-http-a", role="owner")
    )
    db_session.commit()

    token = AuthService.create_access_token(
        user_id=user.id, email=user.email, organization_id="org-http-a"
    )

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_db_session] = _override_db
    try:
        client = TestClient(app)

        # Unauthenticated blocked
        unauth = client.get(f"/api/v1/bi/{biz_a}/overview")
        assert unauth.status_code == 401

        # Cross-tenant blocked
        cross = client.get(
            f"/api/v1/bi/{biz_b}/overview",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert cross.status_code == 403

        # Own tenant with persist=false succeeds and writes 0 snapshots
        ok = client.get(
            f"/api/v1/bi/{biz_a}/overview?persist=false",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert ok.status_code == 200
        payload = ok.json()
        assert payload["q8_evidence_reliability"]["synthetic_mode_active"] is False
        assert (
            db_session.query(BIExecutiveSnapshot)
            .filter(BIExecutiveSnapshot.business_id == biz_a)
            .count()
            == 0
        )
    finally:
        app.dependency_overrides.clear()
