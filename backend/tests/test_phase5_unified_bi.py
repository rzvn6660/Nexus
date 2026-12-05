"""Automated Unit & Integration Test Suite for NEXUS Phase 5 — Unified Business Intelligence.

Validates:
1. Multi-Tenant Customer Segment Breakdown (VIP, Wholesale, Retail, Corporate)
2. Repeat Buyers vs One-Time Buyers & Retention Safeguard (< 2 orders excluded from churn tiers)
3. Migration 027 Invariant: Missing Product Cost Preservation (No margin fabrication)
4. Missing Periods & Time-Series Gap Handling (Zero-denominator & missing month resilience)
5. Predictive Trends with 95% Confidence Intervals & Empirical Seasonality Detection
6. Customer Performance & Empirical CLV Estimation
7. Retention-Financial Bridge (Revenue at risk, intervention ROI, causal disclosures)
8. Unified Executive Overview 8-Question Synthesis & Lineage Provenance Registration
9. Multi-Tenant Data Isolation
10. Strict Non-Autonomous Operations & HITL Approval Boundary
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.base import Base
from app.models.tenant import Business, Organization
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.finance.account import Account, AccountType, AccountSubtype, NormalBalance
from app.models.finance.receivables import Invoice, InvoiceLine, InvoiceStatus
from app.models.finance.governance import FinanceDataLineage
from app.models.finance.intelligence import CFODecisionRecommendation
from app.models.bi_unified import BIExecutiveSnapshot, BIPredictiveTrend
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.receivables_service import ReceivablesService
from app.services.bi.unified_bi_service import UnifiedBIService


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


def _setup_test_business(db: Session, biz_id: str = "biz-p5-test", name: str = "Test Phase 5 Pilot") -> str:
    """Seed tenant business and default chart of accounts."""
    org = Organization(id=f"org-{biz_id}", name=f"{name} Org", slug=f"slug-{biz_id}")
    biz = Business(id=biz_id, organization_id=org.id, name=name, currency="AED")
    db.add(org)
    db.add(biz)
    db.flush()
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_id)
    return biz_id


def _create_synthetic_customer(
    db: Session,
    business_id: str,
    code: str,
    name: str,
    segment: str = "RETAIL"
) -> Customer:
    """Helper to seed customer accounts."""
    cust = Customer(
        business_id=business_id,
        customer_code=code,
        name=name,
        email=f"{code.lower()}@synthetic-nexus.local",
        city="Dubai",
        customer_segment=segment,
        acquisition_date=date.today() - timedelta(days=120)
    )
    db.add(cust)
    db.flush()
    return cust


def _create_synthetic_sale(
    db: Session,
    business_id: str,
    customer_id: int,
    tx_number: str,
    tx_date: datetime,
    subtotal: Decimal,
    items: list[tuple[int, int, Decimal]] | None = None
) -> Sale:
    """Helper to seed sales transactions and line items."""
    sale = Sale(
        business_id=business_id,
        transaction_number=tx_number,
        customer_id=customer_id,
        transaction_date=tx_date,
        status="completed",
        subtotal=subtotal,
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=subtotal,
    )
    db.add(sale)
    db.flush()

    if items:
        for prod_id, qty, unit_price in items:
            line_tot = Decimal(qty) * unit_price
            item = SaleItem(
                sale_id=sale.id,
                product_id=prod_id,
                quantity=qty,
                unit_price=unit_price,
                discount_amount=Decimal("0.00"),
                line_total=line_tot,
            )
            db.add(item)
        db.flush()

    return sale


# =========================================================================
# TEST 1: Multi-Tenant Customer Segment Breakdown
# =========================================================================

def test_multi_tenant_customer_segments(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-p5-seg")

    # Seed customers across 4 standard segments
    c_vip = _create_synthetic_customer(db_session, biz_id, "C-VIP-1", "Ahmad VIP", "VIP")
    c_ws = _create_synthetic_customer(db_session, biz_id, "C-WS-1", "Al-Noor Wholesale", "WHOLESALE")
    c_ret = _create_synthetic_customer(db_session, biz_id, "C-RET-1", "Fatima Retail", "RETAIL")
    c_corp = _create_synthetic_customer(db_session, biz_id, "C-CORP-1", "Apex Corp", "CORPORATE")

    now = datetime.now(timezone.utc)
    _create_synthetic_sale(db_session, biz_id, c_vip.id, "TX-VIP-1", now - timedelta(days=10), Decimal("15000.00"))
    _create_synthetic_sale(db_session, biz_id, c_vip.id, "TX-VIP-2", now - timedelta(days=2), Decimal("18000.00"))
    _create_synthetic_sale(db_session, biz_id, c_ws.id, "TX-WS-1", now - timedelta(days=15), Decimal("50000.00"))
    _create_synthetic_sale(db_session, biz_id, c_ret.id, "TX-RET-1", now - timedelta(days=5), Decimal("1200.00"))
    _create_synthetic_sale(db_session, biz_id, c_corp.id, "TX-CORP-1", now - timedelta(days=20), Decimal("25000.00"))

    res = UnifiedBIService.get_customer_performance_and_clv(db_session, biz_id)
    assert res.total_customers == 4
    assert res.repeat_buyers_count == 1  # c_vip has 2 orders
    assert res.one_time_buyers_count == 3
    assert res.repeat_buyer_rate_pct == 25.0

    segment_map = {s.segment: s for s in res.segments}
    assert "VIP" in segment_map
    assert "WHOLESALE" in segment_map
    assert segment_map["VIP"].total_revenue == 33000.0
    assert segment_map["VIP"].repeat_customers == 1
    assert segment_map["WHOLESALE"].total_revenue == 50000.0


# =========================================================================
# TEST 2: Repeat Buyers vs One-Time Buyers & Retention Safeguard
# =========================================================================

def test_repeat_vs_onetime_buyers_and_churn_protection(db_session: Session):
    """
    Validates that one-time buyers (< 2 orders) are protected against false churn classification,
    while repeat buyers with cadence deviation are properly classified.
    """
    biz_id = _setup_test_business(db_session, "biz-p5-ret")

    # One-time buyer: purchased 90 days ago, ONLY 1 order
    c_onetime = _create_synthetic_customer(db_session, biz_id, "C-ONE-1", "Single Buyer", "RETAIL")
    now = datetime.now(timezone.utc)
    _create_synthetic_sale(db_session, biz_id, c_onetime.id, "TX-ONE-1", now - timedelta(days=90), Decimal("500.00"))

    # Repeat buyer: 3 orders, baseline cadence ~30 days, last purchase was 80 days ago (> 2x baseline)
    c_repeat = _create_synthetic_customer(db_session, biz_id, "C-REP-1", "Loyal Merchant", "WHOLESALE")
    _create_synthetic_sale(db_session, biz_id, c_repeat.id, "TX-REP-1", now - timedelta(days=140), Decimal("4000.00"))
    _create_synthetic_sale(db_session, biz_id, c_repeat.id, "TX-REP-2", now - timedelta(days=110), Decimal("4200.00"))
    _create_synthetic_sale(db_session, biz_id, c_repeat.id, "TX-REP-3", now - timedelta(days=80), Decimal("4500.00"))

    # Run executive overview
    overview = UnifiedBIService.get_unified_executive_overview(db_session, biz_id)

    # Check Q2 repeat buyer counts
    assert overview.q2_changes["repeat_buyers_count"] == 1
    assert overview.q2_changes["one_time_buyers_count"] == 1

    # Check Q3 customers needing attention:
    # ONLY repeat buyers should be flagged for cadence deviation / churn risk;
    # One-time buyers must NOT appear in Q3 churn attention list.
    attention_codes = [c.code for c in overview.q3_customers_needing_attention]
    assert "C-ONE-1" not in attention_codes
    assert all(c.is_repeat_buyer for c in overview.q3_customers_needing_attention)


# =========================================================================
# TEST 3: Migration 027 Invariant: Missing Product Cost Preservation
# =========================================================================

def test_missing_product_cost_preservation_migration_027(db_session: Session):
    """
    Migration 027 allows nullable unit_cost.
    When product costs are NULL, the system must NOT fabricate margins.
    It must report cost awareness status as REVENUE_BASED_ONLY_COSTS_MISSING or MISSING_COST.
    """
    biz_id = _setup_test_business(db_session, "biz-p5-cost")

    # Product 1 has known unit_cost
    p_costed = Product(
        business_id=biz_id,
        sku="SKU-COSTED-01",
        name="Costed Item",
        category="Hardware",
        subcategory="Tools",
        selling_price=Decimal("100.00"),
        unit_cost=Decimal("60.00"),
    )
    # Product 2 has NULL unit_cost (Migration 027)
    p_uncosted = Product(
        business_id=biz_id,
        sku="SKU-UNCOSTED-01",
        name="Uncosted Service Unit",
        category="Services",
        subcategory="Consulting",
        selling_price=Decimal("200.00"),
        unit_cost=None,  # Nullable cost
    )
    db_session.add(p_costed)
    db_session.add(p_uncosted)
    db_session.flush()

    c = _create_synthetic_customer(db_session, biz_id, "C-COST-1", "Test Buyer", "RETAIL")
    now = datetime.now(timezone.utc)
    _create_synthetic_sale(
        db_session,
        biz_id,
        c.id,
        "TX-COST-1",
        now - timedelta(days=5),
        Decimal("300.00"),
        items=[(p_costed.id, 1, Decimal("100.00")), (p_uncosted.id, 1, Decimal("200.00"))]
    )

    overview = UnifiedBIService.get_unified_executive_overview(db_session, biz_id)
    # Check Q1 metrics: has_uncosted_products must be flagged
    uncosted_metric = overview.q1_performance.get("uncosted_products")
    assert uncosted_metric is not None
    assert uncosted_metric.status == "WARNING"

    # Check Q6 investigation targets: missing unit cost must be scheduled for investigation
    inv_types = [t.target_type for t in overview.q6_investigation_targets]
    assert "MISSING_COST" in inv_types

    # Check Customer Performance endpoint: cost awareness status reflects missing costs
    cust_perf = UnifiedBIService.get_customer_performance_and_clv(db_session, biz_id)
    for seg in cust_perf.segments:
        assert seg.cost_awareness_status == "REVENUE_BASED_ONLY_COSTS_MISSING"


# =========================================================================
# TEST 4: Missing Periods & Time-Series Gap Handling
# =========================================================================

def test_missing_periods_and_time_series_gap_handling(db_session: Session):
    """
    Ensures that months with zero sales do not cause division-by-zero,
    NaNs, or crashes in predictive trend modeling.
    """
    biz_id = _setup_test_business(db_session, "biz-p5-gaps")
    c = _create_synthetic_customer(db_session, biz_id, "C-GAP-1", "Sporadic Buyer", "RETAIL")

    # Create sales in month 1 and month 5 (months 2, 3, 4 are empty)
    now = datetime.now(timezone.utc)
    _create_synthetic_sale(db_session, biz_id, c.id, "TX-GAP-1", now - timedelta(days=150), Decimal("1000.00"))
    _create_synthetic_sale(db_session, biz_id, c.id, "TX-GAP-2", now - timedelta(days=10), Decimal("2000.00"))

    # Generate trends for 6 future periods
    trends = UnifiedBIService.get_predictive_trends(db_session, biz_id, forecast_periods=6)
    assert trends.business_id == biz_id
    assert len(trends.time_series) > 0
    # Confirm predicted values are non-negative real numbers
    for pt in trends.time_series:
        assert pt.predicted_value >= 0.0
        assert pt.confidence_lower >= 0.0
        assert pt.confidence_upper >= pt.confidence_lower


# =========================================================================
# TEST 5: Predictive Trends with 95% Confidence Intervals & Empirical Seasonality
# =========================================================================

def test_predictive_trends_confidence_and_seasonality(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-p5-trend")
    c = _create_synthetic_customer(db_session, biz_id, "C-TREND-1", "Steady Buyer", "WHOLESALE")

    now = datetime.now(timezone.utc)
    # Seed 8 consecutive monthly sales to evaluate seasonality
    for i in range(8):
        dt = now - timedelta(days=(7 - i) * 30 + 5)
        amount = Decimal("10000.00") + Decimal(str(i * 1500))
        _create_synthetic_sale(db_session, biz_id, c.id, f"TX-TR-{i}", dt, amount)

    trends = UnifiedBIService.get_predictive_trends(db_session, biz_id, forecast_periods=6)
    assert len(trends.time_series) >= 6
    forecast_points = [p for p in trends.time_series if p.is_forecast]
    assert len(forecast_points) == 6

    # Verify 95% confidence intervals
    for fp in forecast_points:
        assert fp.confidence_lower <= fp.predicted_value
        assert fp.confidence_upper >= fp.predicted_value
        assert fp.confidence_lower >= 0.0

    # Seasonality check: 8 periods is >= 6 periods, so seasonality evaluation occurs
    assert trends.seasonality_index is not None
    assert "empirical seasonality" in trends.seasonality_explanation.lower() or "neutral" in trends.seasonality_explanation.lower()


# =========================================================================
# TEST 6: Customer Performance & Empirical CLV Estimation
# =========================================================================

def test_customer_performance_and_clv_metrics(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-p5-clv")

    c1 = _create_synthetic_customer(db_session, biz_id, "C-CLV-1", "Merchant Alpha", "VIP")
    c2 = _create_synthetic_customer(db_session, biz_id, "C-CLV-2", "Merchant Beta", "RETAIL")

    now = datetime.now(timezone.utc)
    # C1 has 3 orders: total 30,000 AED
    _create_synthetic_sale(db_session, biz_id, c1.id, "TX-CLV-1", now - timedelta(days=60), Decimal("10000.00"))
    _create_synthetic_sale(db_session, biz_id, c1.id, "TX-CLV-2", now - timedelta(days=30), Decimal("10000.00"))
    _create_synthetic_sale(db_session, biz_id, c1.id, "TX-CLV-3", now - timedelta(days=5), Decimal("10000.00"))

    # C2 has 1 order: 2,000 AED
    _create_synthetic_sale(db_session, biz_id, c2.id, "TX-CLV-4", now - timedelta(days=10), Decimal("2000.00"))

    perf = UnifiedBIService.get_customer_performance_and_clv(db_session, biz_id)
    assert perf.total_customers == 2
    assert perf.repeat_buyers_count == 1
    assert perf.one_time_buyers_count == 1
    assert perf.repeat_buyer_rate_pct == 50.0

    # Repeat buyer CLV should be 30,000.0
    assert perf.clv_summary["repeat_buyer_clv"] == 30000.0
    # One-time buyer AOV should be 2,000.0
    assert perf.clv_summary["one_time_buyer_aov"] == 2000.0
    # Average empirical CLV = (30,000 + 2,000) / 2 = 16,000.0
    assert perf.clv_summary["average_empirical_clv"] == 16000.0


# =========================================================================
# TEST 7: Retention-Financial Bridge
# =========================================================================

def test_retention_financial_bridge(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-p5-bridge")

    # Repeat buyer at risk
    c = _create_synthetic_customer(db_session, biz_id, "C-BR-1", "Bridge Customer", "WHOLESALE")
    now = datetime.now(timezone.utc)
    _create_synthetic_sale(db_session, biz_id, c.id, "TX-BR-1", now - timedelta(days=120), Decimal("8000.00"))
    _create_synthetic_sale(db_session, biz_id, c.id, "TX-BR-2", now - timedelta(days=90), Decimal("8000.00"))
    _create_synthetic_sale(db_session, biz_id, c.id, "TX-BR-3", now - timedelta(days=60), Decimal("8000.00"))

    bridge = UnifiedBIService.get_retention_financial_bridge(db_session, biz_id)
    assert bridge.business_id == biz_id
    assert bridge.at_risk_customer_count >= 0
    assert bridge.total_revenue_at_risk >= 0.0
    assert bridge.net_projected_financial_impact >= 0.0

    # Causal methodology caveat must be explicitly communicated
    assert "observational" in bridge.causality_disclosure.lower() or "correlation" in bridge.causality_disclosure.lower()


# =========================================================================
# TEST 8: Executive Overview 8-Question Synthesis & Lineage Provenance
# =========================================================================

def test_executive_overview_eight_questions_synthesis(db_session: Session):
    biz_id = _setup_test_business(db_session, "biz-p5-exec")

    # Add customer and sale
    c = _create_synthetic_customer(db_session, biz_id, "C-EX-1", "Executive Client", "VIP")
    now = datetime.now(timezone.utc)
    _create_synthetic_sale(db_session, biz_id, c.id, "TX-EX-1", now - timedelta(days=15), Decimal("50000.00"))

    overview = UnifiedBIService.get_unified_executive_overview(db_session, biz_id)

    # 1. Q1: Performance
    assert "cash_and_equivalents" in overview.q1_performance
    assert "runway_months" in overview.q1_performance
    assert "net_revenue" in overview.q1_performance
    assert "uncosted_products" in overview.q1_performance

    # 2. Q2: What is changing
    assert "revenue_trajectory" in overview.q2_changes
    assert "repeat_buyer_rate_pct" in overview.q2_changes
    assert "working_capital_shift" in overview.q2_changes

    # 3. Q3: Customers needing attention
    assert isinstance(overview.q3_customers_needing_attention, list)

    # 4. Q4: Revenue drivers
    assert hasattr(overview.q4_revenue_drivers, "volume_effect_pct")
    assert hasattr(overview.q4_revenue_drivers, "repeat_revenue_share")

    # 5. Q5: Emerging risks
    assert isinstance(overview.q5_emerging_risks, list)

    # 6. Q6: Investigation targets
    assert isinstance(overview.q6_investigation_targets, list)

    # 7. Q7: Pending approvals
    assert isinstance(overview.q7_actions_requiring_approval, list)

    # 8. Q8: Evidence reliability & Lineage hash
    assert overview.q8_evidence_reliability.quality_gate_status in ["READY", "READY_WITH_WARNINGS", "BLOCKED"]
    assert overview.q8_evidence_reliability.lineage_provenance_hash is not None
    assert len(overview.q8_evidence_reliability.lineage_provenance_hash) == 64  # SHA-256

    # Verify registered in FinanceDataLineage
    lineage = db_session.query(FinanceDataLineage).filter(
        FinanceDataLineage.business_id == biz_id,
        FinanceDataLineage.entity_type == "UNIFIED_BI"
    ).first()
    assert lineage is not None
    assert lineage.provenance_metadata.get("lineage_hash") == overview.q8_evidence_reliability.lineage_provenance_hash


# =========================================================================
# TEST 9: Multi-Tenant Data Isolation
# =========================================================================

def test_multi_tenant_isolation(db_session: Session):
    biz_a = _setup_test_business(db_session, "biz-p5-tenant-a", "Tenant A")
    biz_b = _setup_test_business(db_session, "biz-p5-tenant-b", "Tenant B")

    c_a = _create_synthetic_customer(db_session, biz_a, "C-A-1", "Client A", "VIP")
    c_b = _create_synthetic_customer(db_session, biz_b, "C-B-1", "Client B", "RETAIL")

    now = datetime.now(timezone.utc)
    _create_synthetic_sale(db_session, biz_a, c_a.id, "TX-A-1", now - timedelta(days=5), Decimal("99999.00"))
    _create_synthetic_sale(db_session, biz_b, c_b.id, "TX-B-1", now - timedelta(days=5), Decimal("111.00"))

    perf_a = UnifiedBIService.get_customer_performance_and_clv(db_session, biz_a)
    perf_b = UnifiedBIService.get_customer_performance_and_clv(db_session, biz_b)

    assert perf_a.total_customers == 1
    assert perf_b.total_customers == 1
    assert perf_a.segments[0].total_revenue == 99999.0
    assert perf_b.segments[0].total_revenue == 111.0


# =========================================================================
# TEST 10: Strict Non-Autonomous Operations & HITL Approval Boundary
# =========================================================================

def test_strict_non_autonomous_enforcement(db_session: Session):
    """
    Validates that all proposed executive actions require explicit human sign-off
    and carry non-autonomous guarantees prohibiting automatic execution.
    """
    biz_id = _setup_test_business(db_session, "biz-p5-hitl")

    # Seed an open CFO decision recommendation
    rec = CFODecisionRecommendation(
        business_id=biz_id,
        title="Restructure Vendor Payment Terms",
        business_problem="Negotiate 60-day terms with top supplier to preserve 45,000 AED working capital.",
        financial_evidence={"working_capital": 45000},
        supporting_calculations={},
        expected_benefit=Decimal("45000.0000"),
        approval_status="PENDING_APPROVAL",
        requires_human_approval=True,
    )
    db_session.add(rec)
    db_session.flush()

    overview = UnifiedBIService.get_unified_executive_overview(db_session, biz_id)
    pending = overview.q7_actions_requiring_approval
    assert len(pending) > 0

    for action in pending:
        assert action.requires_human_approval is True
        assert "non-autonomous" in action.non_autonomous_guarantee.lower() or "human" in action.non_autonomous_guarantee.lower()


def test_bi_overview_endpoint_commits_snapshot_and_shields_errors(monkeypatch: pytest.MonkeyPatch):
    """Verify GET /api/v1/bi/{business_id}/overview commits snapshots to DB and shields 500 errors."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.pool import StaticPool
    from app.api.v1.endpoints import bi
    from app.core.database import get_db, get_db_session
    from app.models.tenant import OrganizationMembership, UserIdentity
    from app.services.auth_service import AuthService

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with LocalSession() as setup_db:
        org = Organization(id="org-bi-commit", name="BI Commit Org", slug="bi-commit-org", status="active")
        user = UserIdentity(
            id="usr-bi-commit",
            email="bi_owner@nexus.test",
            full_name="BI Owner",
            password_hash="hash",
            is_active=True,
            is_verified=True,
        )
        mem = OrganizationMembership(user_id=user.id, organization_id=org.id, role="owner")
        biz = Business(id="biz-bi-commit", organization_id=org.id, name="BI Commit Biz", currency="USD", status="active")
        setup_db.add_all([org, user, mem, biz])
        setup_db.commit()
        token = AuthService.create_access_token(
            user_id=user.id,
            email=user.email,
            organization_id=org.id,
            business_id=biz.id,
        )

    app = FastAPI()
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_get_db():
        s = LocalSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_db_session] = override_get_db

    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        resp = client.get("/api/v1/bi/biz-bi-commit/overview?persist=true", headers=headers)
        assert resp.status_code == 200, resp.text

        # Independent session must observe committed BIExecutiveSnapshot
        with LocalSession() as verify_db:
            snaps = verify_db.query(BIExecutiveSnapshot).filter(BIExecutiveSnapshot.business_id == "biz-bi-commit").all()
            assert len(snaps) == 1
            assert snaps[0].reporting_period == resp.json()["reporting_period"]

        # Verify internal error strings are not leaked in 500 responses
        def _boom(*args, **kwargs):
            raise RuntimeError("INTERNAL_SQL_SECRET_DO_NOT_LEAK")

        monkeypatch.setattr(UnifiedBIService, "get_unified_executive_overview", _boom)
        err_resp = client.get("/api/v1/bi/biz-bi-commit/overview", headers=headers)
        assert err_resp.status_code == 500
        assert err_resp.json()["detail"] == "Failed to generate executive overview."
        assert "INTERNAL_SQL_SECRET_DO_NOT_LEAK" not in err_resp.text
