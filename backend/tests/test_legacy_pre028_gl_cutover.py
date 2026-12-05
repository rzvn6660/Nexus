"""Regression tests for Legacy Pre-028 GL Cutover & Reconciliation Boundary.

Verifies:
1. Pre-028 businesses with empty ledger chains report UNINITIALIZED_PRE_028_GL and
   reconciliation_healthy=False (never false-positive reconciliation_healthy=True).
2. Quality Gate remains BLOCKED when COA/journals are missing.
3. Businesses with verified ledger chains report RECONCILED and reconciliation_healthy=True.
4. COA validation and invalid account mapping rejection.
5. Unbalanced opening balances rejected before submission.
6. Maker/Checker SoD enforcement (403 on self-approval).
7. Duplicate submission and duplicate posting prevention.
8. Immutable FinancialAuditEvent enforcement.
9. Cross-tenant isolation (403 on unauthorized business).
10. End-to-end synthetic cutover in a disposable SQLite DB.
"""

from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.customer import Customer
from app.models.expense import Expense
from app.models.finance.audit import AuditImmutabilityError, FinancialAuditEvent
from app.models.finance.period import AccountingPeriod
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_integrity import verify_business_ledger_chain
from app.services.finance.pos_bridge_service import POSBridgeService
from app.services.finance.quality_gate_service import QualityGateService
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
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


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_db_session] = _override_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def _seed_tenant_actors(db: Session, suffix: str = "a") -> dict[str, str]:
    org = Organization(
        id=f"org-cut-{suffix}",
        name=f"Legacy Org {suffix}",
        slug=f"legacy-org-{suffix}",
        status="active",
    )
    biz = Business(
        id=f"biz-cut-{suffix}",
        organization_id=org.id,
        name=f"Legacy Biz {suffix}",
        currency="AED",
        status="active",
    )
    maker = UserIdentity(
        id=f"usr-maker-{suffix}",
        email=f"maker-{suffix}@example.com",
        password_hash=AuthService.hash_password("StrongPass123!"),
        full_name="Maker Operator",
        is_active=True,
        is_verified=True,
    )
    checker = UserIdentity(
        id=f"usr-checker-{suffix}",
        email=f"checker-{suffix}@example.com",
        password_hash=AuthService.hash_password("StrongPass123!"),
        full_name="Checker Owner",
        is_active=True,
        is_verified=True,
    )
    db.add_all([org, biz, maker, checker])
    db.flush()
    db.add_all(
        [
            OrganizationMembership(
                organization_id=org.id,
                user_id=maker.id,
                role="admin",
            ),
            OrganizationMembership(
                organization_id=org.id,
                user_id=checker.id,
                role="owner",
            ),
        ]
    )
    db.flush()
    return {
        "org_id": org.id,
        "biz_id": biz.id,
        "maker_id": maker.id,
        "maker_email": maker.email,
        "checker_id": checker.id,
        "checker_email": checker.email,
    }


def _seed_completed_sale(db: Session, biz_id: str, suffix: str, amount: Decimal, tx_dt: datetime) -> Sale:
    cust = Customer(
        business_id=biz_id,
        customer_code=f"CUST-{suffix}",
        name=f"Customer {suffix}",
        email=f"cust-{suffix}@example.com",
        city="Dubai",
        customer_segment="RETAIL",
        acquisition_date=(tx_dt - timedelta(days=10)).date(),
    )
    prod = Product(
        business_id=biz_id,
        sku=f"SKU-{suffix}",
        name=f"Item {suffix}",
        category="General",
        subcategory="Std",
        selling_price=amount,
        unit_cost=(amount * Decimal("0.40")).quantize(Decimal("0.01")),
        active=True,
    )
    db.add_all([cust, prod])
    db.flush()
    sale = Sale(
        business_id=biz_id,
        customer_id=cust.id,
        transaction_number=f"TX-{suffix}",
        transaction_date=tx_dt,
        created_at=tx_dt,
        subtotal=amount,
        total_amount=amount,
        status="completed",
    )
    db.add(sale)
    db.flush()
    db.add(
        SaleItem(
            sale_id=sale.id,
            product_id=prod.id,
            quantity=1,
            unit_price=amount,
            line_total=amount,
        )
    )
    db.flush()
    return sale


def _auth_headers(user_id: str, email: str, org_id: str, biz_id: str) -> dict[str, str]:
    tok = AuthService.create_access_token(
        user_id=user_id,
        email=email,
        organization_id=org_id,
        business_id=biz_id,
    )
    return {"Authorization": f"Bearer {tok}"}


def test_pre028_empty_gl_never_reports_reconciliation_healthy(
    db_session: Session, client: TestClient
) -> None:
    ctx = _seed_tenant_actors(db_session, "pre028")
    biz_id = ctx["biz_id"]

    _seed_completed_sale(
        db_session, biz_id, "PRE028-1", Decimal("2500.00"), datetime(2025, 6, 15, tzinfo=UTC)
    )
    db_session.add(
        Expense(
            business_id=biz_id,
            category="rent",
            description="Pre-028 store rent",
            amount=Decimal("500.00"),
            expense_date=date(2025, 6, 15),
        )
    )
    db_session.commit()

    h_checker = _auth_headers(ctx["checker_id"], ctx["checker_email"], ctx["org_id"], biz_id)
    recon_resp = client.get(f"/api/v1/finance/{biz_id}/pos-bridge/reconcile", headers=h_checker)
    assert recon_resp.status_code == 200
    recon = recon_resp.json()
    assert recon["reconciliation_status"] == "UNINITIALIZED_PRE_028_GL"
    assert recon["reconciliation_healthy"] is False
    assert recon["requires_owner_cutover"] is True
    assert recon["ledger_chain_status"] == "EMPTY"
    assert Decimal(recon["operational_completed_sales_total"]) == Decimal("2500.00")
    assert Decimal(recon["gl_sales_credit_total"]) == Decimal("0.00")

    status_resp = client.get(f"/api/v1/finance/{biz_id}/legacy-cutover/status", headers=h_checker)
    assert status_resp.status_code == 200
    st = status_resp.json()
    assert st["cutover_status"] == "UNINITIALIZED_PRE_028_GL"
    assert st["quality_gate_status"] == "BLOCKED"
    assert st["historical_records_fabricated"] is False
    assert st["operational_sales_count"] == 1
    assert st["operational_expenses_count"] == 1

    qg = QualityGateService.evaluate_quality_gate(db_session, biz_id, persist=False)
    assert qg.overall_status == "BLOCKED"


def test_verified_ledger_chain_reconciles_healthy(db_session: Session) -> None:
    ctx = _seed_tenant_actors(db_session, "verified")
    biz_id = ctx["biz_id"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id, currency="AED")
    db_session.add(
        AccountingPeriod(
            business_id=biz_id,
            period_code="2026-11",
            period_name="Nov 2026",
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 30),
            is_closed=False,
        )
    )
    _seed_completed_sale(
        db_session, biz_id, "POST028-1", Decimal("400.00"), datetime(2026, 11, 20, tzinfo=UTC)
    )
    db_session.commit()

    POSBridgeService.sync_all_operational_data(db_session, biz_id)
    db_session.commit()

    recon = POSBridgeService.reconcile_operational_vs_ledger(db_session, biz_id)
    assert recon["reconciliation_status"] == "RECONCILED"
    assert recon["reconciliation_healthy"] is True
    assert recon["ledger_chain_status"] == "VALID"
    assert recon["requires_owner_cutover"] is False


def test_legacy_cutover_workflow_validation_sod_duplication_audit_and_isolation(
    db_session: Session, client: TestClient
) -> None:
    ctx_a = _seed_tenant_actors(db_session, "a")
    ctx_b = _seed_tenant_actors(db_session, "b")
    biz_a = ctx_a["biz_id"]
    biz_b = ctx_b["biz_id"]

    _seed_completed_sale(
        db_session, biz_a, "HIST-A", Decimal("10000.00"), datetime(2025, 12, 31, tzinfo=UTC)
    )
    db_session.commit()

    h_maker_a = _auth_headers(ctx_a["maker_id"], ctx_a["maker_email"], ctx_a["org_id"], biz_a)
    h_checker_a = _auth_headers(ctx_a["checker_id"], ctx_a["checker_email"], ctx_a["org_id"], biz_a)
    h_checker_b = _auth_headers(ctx_b["checker_id"], ctx_b["checker_email"], ctx_b["org_id"], biz_b)

    # Tenant isolation: biz_b owner cannot access biz_a cutover status
    assert client.get(f"/api/v1/finance/{biz_a}/legacy-cutover/status", headers=h_checker_b).status_code == 403

    # COA validation: preparing opening balances before COA initialization fails
    pre_coa = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/prepare-opening-balances",
        headers=h_maker_a,
        json={
            "opening_date": "2026-01-01",
            "lines": [
                {"account_id": "nonexistent-1", "debit_amount": "1000.00"},
                {"account_id": "nonexistent-2", "credit_amount": "1000.00"},
            ],
            "evidence_reference": "TB-2025-12-31.pdf",
            "source_reference": "OWNER-SIGN-001",
        },
    )
    assert pre_coa.status_code == 400

    # 1. Initialize COA & period (Maker/Operator)
    init_resp = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/initialize-coa",
        headers=h_maker_a,
        json={"cutover_date": "2026-01-01", "account_mappings": {"cash": "1010", "equity": "3200"}},
    )
    assert init_resp.status_code == 200
    assert init_resp.json()["status"] == "COA_INITIALIZED_AWAITING_OPENING_BALANCE"

    # Invalid account mapping rejected
    bad_map = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/initialize-coa",
        headers=h_maker_a,
        json={"cutover_date": "2026-01-01", "account_mappings": {"cash": "9999"}},
    )
    assert bad_map.status_code == 400

    acc_cash = ChartOfAccountsService.get_account_by_code(db_session, biz_a, "1010")
    acc_eq = ChartOfAccountsService.get_account_by_code(db_session, biz_a, "3200")
    assert acc_cash is not None and acc_eq is not None

    # 2. Unbalanced opening balance batch cannot be submitted
    unbal = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/prepare-opening-balances",
        headers=h_maker_a,
        json={
            "opening_date": "2026-01-01",
            "lines": [
                {"account_id": acc_cash.id, "debit_amount": "1000.00"},
                {"account_id": acc_eq.id, "credit_amount": "900.00"},
            ],
            "evidence_reference": "TB-2025-12-31.pdf",
            "source_reference": "OWNER-SIGN-002",
        },
    )
    assert unbal.status_code == 201
    unbal_id = unbal.json()["id"]
    assert client.post(f"/api/v1/finance/{biz_a}/legacy-cutover/{unbal_id}/submit", headers=h_maker_a).status_code == 400

    # 3. Balanced opening balance batch prepared & submitted by Maker
    prep = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/prepare-opening-balances",
        headers=h_maker_a,
        json={
            "opening_date": "2026-01-01",
            "lines": [
                {"account_id": acc_cash.id, "debit_amount": "10000.00"},
                {"account_id": acc_eq.id, "credit_amount": "10000.00"},
            ],
            "evidence_reference": "TB-2025-12-31-SIGNED.pdf",
            "source_reference": "OWNER-SIGN-003",
        },
    )
    assert prep.status_code == 201
    batch_id = prep.json()["id"]

    sub = client.post(f"/api/v1/finance/{biz_a}/legacy-cutover/{batch_id}/submit", headers=h_maker_a)
    assert sub.status_code == 200
    assert sub.json()["status"] == "SUBMITTED"

    # Duplicate submission rejected
    assert client.post(f"/api/v1/finance/{biz_a}/legacy-cutover/{batch_id}/submit", headers=h_maker_a).status_code == 400

    # Duplicate cutover batch preparation blocked while SUBMITTED exists
    dup_prep = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/prepare-opening-balances",
        headers=h_maker_a,
        json={
            "opening_date": "2026-01-01",
            "lines": [
                {"account_id": acc_cash.id, "debit_amount": "500.00"},
                {"account_id": acc_eq.id, "credit_amount": "500.00"},
            ],
            "evidence_reference": "DUP.pdf",
            "source_reference": "DUP",
        },
    )
    assert dup_prep.status_code == 400

    # Maker/Checker SoD: Maker cannot approve/post own batch
    assert client.post(f"/api/v1/finance/{biz_a}/legacy-cutover/{batch_id}/approve-post", headers=h_maker_a).status_code == 403

    # 4. Independent Checker approves & posts
    post_resp = client.post(
        f"/api/v1/finance/{biz_a}/legacy-cutover/{batch_id}/approve-post",
        headers=h_checker_a,
    )
    assert post_resp.status_code == 200
    assert post_resp.json()["status"] == "POSTED"
    assert post_resp.json()["journal_entry_id"] is not None

    # Duplicate posting rejected
    assert client.post(f"/api/v1/finance/{biz_a}/legacy-cutover/{batch_id}/approve-post", headers=h_checker_a).status_code == 400

    # 5. Post-posting verification
    verify_resp = client.get(f"/api/v1/finance/{biz_a}/legacy-cutover/{batch_id}/verify", headers=h_checker_a)
    assert verify_resp.status_code == 200
    v = verify_resp.json()
    assert v["cutover_verified"] is True
    assert v["operational_reconciliation"]["reconciliation_status"] == "CUTOVER_OPENING_BALANCE_INITIALIZED"
    assert v["operational_reconciliation"]["reconciliation_healthy"] is True
    assert v["ledger_chain_verification"]["status"] == "VALID"
    assert verify_business_ledger_chain(db_session, biz_a)["status"] == "VALID"

    # 6. Audit immutability enforced
    audit_ev = db_session.execute(
        select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == biz_a)
    ).scalars().first()
    assert audit_ev is not None
    audit_ev.rationale = "tampered"
    with pytest.raises(AuditImmutabilityError):
        db_session.flush()
    db_session.rollback()
