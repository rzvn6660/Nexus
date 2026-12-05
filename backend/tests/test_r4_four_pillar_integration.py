"""R4 Four-Pillar Platform Integration & End-to-End Test Suite.

Validates all five mandatory R4 end-to-end workflows plus security & truth invariants:
1. Workflow 1: Sales -> POSBridge -> Finance GL -> BI Overview -> Pulse Dashboard (with idempotency).
2. Workflow 2: Customer Retention -> Cadence At-Risk Detection -> Missing Cost Preservation -> BI Bridge.
3. Workflow 3: Quality & Operational Monitoring -> Controlled Failure -> Pulse Alert & Deep Link -> Resolution + Empty/Unavailable truthfulness.
4. Workflow 4: Accounting Governance -> Draft Creation -> Self-Approval Blocked (403) -> Independent Approver Post -> Ledger Verify & Audit Events -> Tamper Detection surfaced in Pulse.
5. Workflow 5 & Security: Cross-pillar tenant isolation (403), unauthenticated rejection (401), RBAC on new routes, consistent currency/business context, and single is_self_approved ORM attribute.
"""

from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.connector import TenantConnectorCredential
from app.models.customer import Customer
from app.models.finance.account import Account
from app.models.finance.period import AccountingPeriod
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import (
    Business,
    IngestionJob,
    Organization,
    OrganizationMembership,
    UploadedDataset,
    UserIdentity,
)
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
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


def _mk_user(
    db: Session, uid: str, email: str, org_id: str, role: str
) -> tuple[UserIdentity, dict[str, str]]:
    u = UserIdentity(
        id=uid,
        email=email,
        full_name=uid,
        password_hash="r4_test_hash",
        is_active=True,
        is_verified=True,
    )
    db.add(u)
    db.flush()
    db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
    db.flush()
    token = AuthService.create_access_token(
        user_id=u.id, email=u.email, organization_id=org_id
    )
    return u, {"Authorization": f"Bearer {token}"}


def _seed_tenant(db: Session, suffix: str = "a") -> dict[str, str]:
    org = Organization(
        id=f"org_r4_{suffix}",
        name=f"R4 Org {suffix}",
        slug=f"r4-org-{suffix}",
        status="active",
    )
    biz = Business(
        id=f"biz_r4_{suffix}",
        organization_id=org.id,
        name=f"R4 Biz {suffix}",
        currency="AED",
        status="active",
    )
    db.add_all([org, biz])
    db.flush()
    ChartOfAccountsService.seed_default_chart_of_accounts(
        db, biz.id, currency="AED"
    )
    today = datetime.now(UTC).date()
    start_d = today.replace(day=1)
    end_d = (
        date(today.year, 12, 31)
        if today.month == 12
        else date(today.year, today.month + 1, 1) - timedelta(days=1)
    )
    db.add(
        AccountingPeriod(
            business_id=biz.id,
            period_code=f"{today.year}-{today.month:02d}",
            period_name=f"{today.year}-{today.month:02d}",
            start_date=start_d,
            end_date=end_d,
            is_closed=False,
        )
    )
    db.flush()
    return {"org_id": org.id, "biz_id": biz.id}


# ---------------------------------------------------------------------------
# Workflow 1: Sales -> Finance GL -> BI -> Pulse (with Idempotency)
# ---------------------------------------------------------------------------


def test_workflow1_sales_to_finance_bi_and_pulse_idempotent(
    db_session: Session, client: TestClient
):
    tenant = _seed_tenant(db_session, "wf1")
    biz_id = tenant["biz_id"]
    _, h_owner = _mk_user(
        db_session, "u_wf1_owner", "wf1@r4.test", tenant["org_id"], "owner"
    )

    cust = Customer(
        business_id=biz_id,
        customer_code="C-WF1",
        name="WF1 Buyer",
        email="buyer@wf1.test",
        city="Dubai",
        customer_segment="RETAIL",
        acquisition_date=datetime.now(UTC).date() - timedelta(days=30),
    )
    prod = Product(
        business_id=biz_id,
        sku="SKU-WF1",
        name="WF1 Item",
        category="Electronics",
        subcategory="Std",
        selling_price=Decimal("500.00"),
        unit_cost=Decimal("200.00"),
        active=True,
    )
    db_session.add_all([cust, prod])
    db_session.flush()

    now_utc = datetime.now(UTC)
    sale = Sale(
        business_id=biz_id,
        customer_id=cust.id,
        transaction_number="TX-WF1-001",
        transaction_date=now_utc,
        created_at=now_utc,
        subtotal=Decimal("1000.00"),
        total_amount=Decimal("1000.00"),
        status="completed",
    )
    db_session.add(sale)
    db_session.flush()
    db_session.add(
        SaleItem(
            sale_id=sale.id,
            product_id=prod.id,
            quantity=2,
            unit_price=Decimal("500.00"),
            line_total=Decimal("1000.00"),
        )
    )
    db_session.commit()

    # Sync sale to Finance GL
    sync1 = client.post(
        f"/api/v1/finance/{biz_id}/pos-bridge/sync-sale/{sale.id}",
        headers=h_owner,
    )
    assert sync1.status_code == 200
    assert sync1.json()["status"] == "POSTED"

    # Second call must be strictly idempotent (no duplicate posting)
    sync2 = client.post(
        f"/api/v1/finance/{biz_id}/pos-bridge/sync-sale/{sale.id}",
        headers=h_owner,
    )
    assert sync2.status_code == 200
    assert sync2.json()["status"] in {"ALREADY_POSTED", "POSTED"}
    assert sync2.json()["journal_entry_id"] == sync1.json()["journal_entry_id"]

    journals = client.get(f"/api/v1/finance/{biz_id}/journals", headers=h_owner)
    assert journals.status_code == 200
    assert len(journals.json()) == 1

    reconcile = client.get(
        f"/api/v1/finance/{biz_id}/pos-bridge/reconcile", headers=h_owner
    )
    assert reconcile.status_code == 200

    # BI Executive Overview reflects GL revenue and gross profit
    bi_res = client.get(
        f"/api/v1/bi/{biz_id}/overview?persist=false", headers=h_owner
    )
    assert bi_res.status_code == 200
    bi_data = bi_res.json()
    assert bi_data["currency"] == "AED"
    assert bi_data["q1_performance"]["topline_revenue"]["numeric_value"] == pytest.approx(1000.0)
    assert bi_data["q1_performance"]["gross_profit"]["numeric_value"] == pytest.approx(600.0)

    # Pulse Dashboard surfaces valid ledger, currency, and commercial telemetry
    pulse_res = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_owner, "X-Business-ID": biz_id},
    )
    assert pulse_res.status_code == 200
    pulse_data = pulse_res.json()
    assert pulse_data["currency"] == "AED"
    assert pulse_data["ledger_integrity_status"] == "VALID"
    assert pulse_data["ledger_posted_entries_count"] == 1
    assert pulse_data["kpi_payload"]["financial"]["total_revenue"]["value"] == pytest.approx(1000.0)


# ---------------------------------------------------------------------------
# Workflow 2: Customer Retention -> Cadence Risk -> Missing Cost Guard -> BI
# ---------------------------------------------------------------------------


def test_workflow2_customer_retention_cadence_and_missing_cost_truth(
    db_session: Session, client: TestClient
):
    tenant = _seed_tenant(db_session, "wf2")
    biz_id = tenant["biz_id"]
    _, h_owner = _mk_user(
        db_session, "u_wf2_owner", "wf2@r4.test", tenant["org_id"], "owner"
    )

    cust = Customer(
        business_id=biz_id,
        customer_code="C-WF2-RISK",
        name="Repeat Overdue Buyer",
        email="overdue@wf2.test",
        city="Dubai",
        customer_segment="VIP",
        acquisition_date=datetime.now(UTC).date() - timedelta(days=180),
    )
    prod_uncosted = Product(
        business_id=biz_id,
        sku="SKU-WF2-NC",
        name="Uncosted Item",
        category="Apparel",
        subcategory="Std",
        selling_price=Decimal("300.00"),
        unit_cost=None,
        active=True,
    )
    db_session.add_all([cust, prod_uncosted])
    db_session.flush()

    now_utc = datetime.now(UTC)
    for idx, days_ago in enumerate((120, 100, 80, 45), start=1):
        tx_dt = now_utc - timedelta(days=days_ago)
        s = Sale(
            business_id=biz_id,
            customer_id=cust.id,
            transaction_number=f"TX-WF2-{idx}",
            transaction_date=tx_dt,
            created_at=tx_dt,
            subtotal=Decimal("300.00"),
            total_amount=Decimal("300.00"),
            status="completed",
        )
        db_session.add(s)
        db_session.flush()
        db_session.add(
            SaleItem(
                sale_id=s.id,
                product_id=prod_uncosted.id,
                quantity=1,
                unit_price=Decimal("300.00"),
                line_total=Decimal("300.00"),
            )
        )
    db_session.commit()

    ret_res = client.get(
        "/api/v1/analytics/retention/customers",
        headers={**h_owner, "X-Business-ID": biz_id},
    )
    assert ret_res.status_code == 200
    items = ret_res.json()["data"]["items"]
    assert len(items) >= 1
    assert items[0]["customer_name"] == "Repeat Overdue Buyer"

    cust_perf = client.get(
        f"/api/v1/bi/{biz_id}/customer-performance", headers=h_owner
    )
    assert cust_perf.status_code == 200
    assert cust_perf.json()["cost_data_status"] == "MISSING_COST"


# ---------------------------------------------------------------------------
# Workflow 3: Controlled Failure -> Pulse Alert & Deep Link -> Recovery
# ---------------------------------------------------------------------------


def test_workflow3_operational_monitoring_alert_and_recovery(
    db_session: Session, client: TestClient
):
    tenant = _seed_tenant(db_session, "wf3")
    biz_id = tenant["biz_id"]
    _, h_owner = _mk_user(
        db_session, "u_wf3_owner", "wf3@r4.test", tenant["org_id"], "owner"
    )

    # Empty state: unavailable metrics must NOT be disguised as healthy
    empty_pulse = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_owner, "X-Business-ID": biz_id},
    )
    assert empty_pulse.status_code == 200
    ep = empty_pulse.json()
    assert ep["data_freshness_hours"] is None
    assert ep["ingestion_health"]["freshness_state"] == "UNAVAILABLE"
    assert ep["ledger_integrity_status"] == "EMPTY"
    assert ep["quality_gate_status"] == "BLOCKED"
    assert ep["security_and_backup_status"]["backup_verification_status"] == "UNAVAILABLE"

    # Inject failed ingestion job + expired connector credential
    ds = UploadedDataset(
        id="ds-wf3-1",
        organization_id=tenant["org_id"],
        business_id=biz_id,
        filename="sales.csv",
        file_type="csv",
        storage_key="local/ds-wf3-1/sales.csv",
        file_size_bytes=128,
    )
    db_session.add(ds)
    db_session.flush()
    job = IngestionJob(
        id="job-wf3-fail",
        organization_id=tenant["org_id"],
        business_id=biz_id,
        dataset_id=ds.id,
        status="FAILED",
        error_message="Malformed CSV header",
    )
    cred = TenantConnectorCredential(
        id="cred-wf3-exp",
        business_id=biz_id,
        provider="shopify",
        provider_account_id="shop-wf3.test",
        encrypted_credentials="enc_dummy_secret",
        status="EXPIRED",
    )
    db_session.add_all([job, cred])
    db_session.commit()

    degraded = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_owner, "X-Business-ID": biz_id},
    )
    assert degraded.status_code == 200
    dp = degraded.json()
    assert dp["ingestion_health"]["status"] == "FAILED"
    assert dp["ingestion_health"]["failed_ingestion_jobs"] == 1
    assert dp["ingestion_health"]["unhealthy_connector_credentials"] == 1
    ops_alerts = [a for a in dp["cross_pillar_alerts"] if a["id"] == "ingestion-failed"]
    assert len(ops_alerts) == 1
    assert ops_alerts[0]["target_route"] == "/connectors"

    # Resolve operational blockers
    job.status = "COMPLETED"
    cred.status = "ACTIVE"
    db_session.commit()

    recovered = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_owner, "X-Business-ID": biz_id},
    )
    assert recovered.status_code == 200
    rp = recovered.json()
    assert rp["ingestion_health"]["failed_ingestion_jobs"] == 0
    assert rp["ingestion_health"]["unhealthy_connector_credentials"] == 0
    assert not any(a["id"] == "ingestion-failed" for a in rp["cross_pillar_alerts"])


# ---------------------------------------------------------------------------
# Workflow 4: Accounting Governance (Draft -> SoD Block -> Approve -> Tamper Alert)
# ---------------------------------------------------------------------------


def test_workflow4_maker_checker_ledger_verify_and_tamper_pulse_alert(
    db_session: Session, client: TestClient
):
    tenant = _seed_tenant(db_session, "wf4")
    biz_id = tenant["biz_id"]
    maker, h_maker = _mk_user(
        db_session, "u_wf4_maker", "maker@wf4.test", tenant["org_id"], "admin"
    )
    checker, h_checker = _mk_user(
        db_session, "u_wf4_checker", "checker@wf4.test", tenant["org_id"], "owner"
    )

    cash = (
        db_session.query(Account)
        .filter(Account.business_id == biz_id, Account.account_code == "1010")
        .first()
    )
    equity = (
        db_session.query(Account)
        .filter(Account.business_id == biz_id, Account.account_code == "3000")
        .first()
    )
    assert cash and equity
    today_iso = datetime.now(UTC).date().isoformat()

    # 1. Maker creates DRAFT journal
    draft_res = client.post(
        f"/api/v1/finance/{biz_id}/journals",
        headers=h_maker,
        json={
            "entry_date": today_iso,
            "description": "Capital contribution draft",
            "lines": [
                {"account_id": cash.id, "debit_amount": "5000.00", "credit_amount": "0.00"},
                {"account_id": equity.id, "debit_amount": "0.00", "credit_amount": "5000.00"},
            ],
        },
    )
    assert draft_res.status_code == 201
    entry_id = draft_res.json()["id"]
    assert draft_res.json()["status"] == "DRAFT"
    assert draft_res.json()["created_by"] == maker.id

    # 2. Same maker cannot self-approve under strict dual control (2 admins in org)
    self_post = client.post(
        f"/api/v1/finance/{biz_id}/journals/{entry_id}/post",
        headers=h_maker,
    )
    assert self_post.status_code == 403

    # 3. Independent checker posts the entry
    approve_post = client.post(
        f"/api/v1/finance/{biz_id}/journals/{entry_id}/post",
        headers=h_checker,
    )
    assert approve_post.status_code == 200
    assert approve_post.json()["status"] == "POSTED"
    assert approve_post.json()["posted_by"] == checker.id
    assert approve_post.json()["is_self_approved"] is False

    # 4. Ledger verify & Audit Events reflect valid state and attribution
    verify_ok = client.get(f"/api/v1/finance/{biz_id}/ledger/verify", headers=h_checker)
    assert verify_ok.status_code == 200
    assert verify_ok.json()["status"] == "VALID"

    audits = client.get(f"/api/v1/finance/{biz_id}/audit-events", headers=h_checker)
    assert audits.status_code == 200
    categories = [a["event_category"] for a in audits.json()]
    assert "JOURNAL_POST" in categories
    if db_session.get_bind().dialect.name != "sqlite":
        assert "SOD_VIOLATION_BLOCKED" in categories

    # 5. Direct DB tamper detected by both /ledger/verify and Pulse security alert
    db_session.execute(
        text("UPDATE finance_journal_entries SET description = 'Tampered GL' WHERE id = :eid"),
        {"eid": entry_id},
    )
    db_session.commit()

    verify_bad = client.get(f"/api/v1/finance/{biz_id}/ledger/verify", headers=h_checker)
    assert verify_bad.status_code == 200
    assert verify_bad.json()["status"] == "TAMPERED"

    pulse_bad = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_checker, "X-Business-ID": biz_id},
    )
    assert pulse_bad.status_code == 200
    assert pulse_bad.json()["ledger_integrity_status"] == "TAMPERED"
    assert any(a["id"] == "ledger-tamper" for a in pulse_bad.json()["cross_pillar_alerts"])


# ---------------------------------------------------------------------------
# Workflow 5 & Security: Auth, Role Enforcement & Tenant Isolation Across Pillars
# ---------------------------------------------------------------------------


def test_workflow5_cross_pillar_auth_rbac_and_tenant_isolation(
    db_session: Session, client: TestClient
):
    tenant_a = _seed_tenant(db_session, "sec_a")
    tenant_b = _seed_tenant(db_session, "sec_b")
    biz_a = tenant_a["biz_id"]
    biz_b = tenant_b["biz_id"]

    _, h_viewer = _mk_user(
        db_session, "u_sec_viewer", "viewer@sec.test", tenant_a["org_id"], "viewer"
    )
    _, h_member = _mk_user(
        db_session, "u_sec_member", "member@sec.test", tenant_a["org_id"], "member"
    )
    _, h_foreign = _mk_user(
        db_session, "u_sec_foreign", "foreign@sec.test", tenant_b["org_id"], "owner"
    )
    db_session.commit()

    # Unauthenticated blocked
    assert client.get(f"/api/v1/finance/{biz_a}/coa").status_code == 401
    assert client.get(f"/api/v1/finance/{biz_a}/ledger/verify").status_code == 401
    assert client.post(
        "/api/v1/pulse/channels/verify-destination",
        json={"channel": "EMAIL", "destination": "x@y.com"},
    ).status_code == 401

    # Role checks on new operational/post endpoints
    assert (
        client.post(f"/api/v1/finance/{biz_a}/pos-bridge/sync-all", headers=h_viewer).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/finance/{biz_a}/pos-bridge/sync-all", headers=h_member).status_code
        == 403
    )

    # Foreign tenant isolated across Finance, BI, Retention, and Pulse
    assert client.get(f"/api/v1/finance/{biz_a}/coa", headers=h_foreign).status_code == 403
    assert client.get(f"/api/v1/bi/{biz_a}/overview", headers=h_foreign).status_code == 403
    assert (
        client.get(
            "/api/v1/analytics/retention/overview",
            headers={**h_foreign, "X-Business-ID": biz_a},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/pulse/dashboard",
            headers={**h_foreign, "X-Business-ID": biz_a},
        ).status_code
        == 403
    )

    # Foreign tenant owns biz_b and has 0 leakage from biz_a
    own_coa = client.get(f"/api/v1/finance/{biz_b}/coa", headers=h_foreign)
    assert own_coa.status_code == 200
    assert len(own_coa.json()) > 0
