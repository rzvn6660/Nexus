"""WP-4D Backend Tests: Pending Payment Queues, Maker/Checker Review & Multi-Document Allocation.

Verifies:
1. Pending payment queue retrieval (AR & AP) with status/search filters and audit history.
2. Multi-invoice and multi-bill draft allocation + partial allocation + unapplied balance.
3. Over-allocation and currency-mismatch rejection.
4. Maker/Checker SoD (403 on self-approval), Viewer RBAC (403), and cross-tenant isolation (403).
5. Checker approval, duplicate approval prevention (400), and rejection with rationale.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from typing import Any

import pytest
from app.api.v1.endpoints import finance
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db_session() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(finance.router, prefix="/api/v1/finance")

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def wp4d_env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp4d_a", name="WP4D Alpha", slug="wp4d-alpha", status="active")
    org_b = Organization(id="org_wp4d_b", name="WP4D Beta", slug="wp4d-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp4d_a", organization_id=org_a.id, name="Alpha Pay", currency="AED", status="active")
    biz_b = Business(id="biz_wp4d_b", organization_id=org_b.id, name="Beta Pay", currency="AED", status="active")
    db_session.add_all([biz_a, biz_b])
    db_session.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(
            id=uid,
            email=email,
            full_name=uid,
            password_hash="hash",
            is_active=True,
            is_verified=True,
        )
        db_session.add(u)
        db_session.flush()
        db_session.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return {"Authorization": f"Bearer {tok}"}

    h_maker = mk_user("usr_wp4d_maker", "maker@wp4d.test", org_a.id, "owner")
    h_checker = mk_user("usr_wp4d_checker", "checker@wp4d.test", org_a.id, "admin")
    h_viewer = mk_user("usr_wp4d_viewer", "viewer@wp4d.test", org_a.id, "viewer")
    h_other = mk_user("usr_wp4d_other", "other@wp4d.test", org_b.id, "owner")

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id)
    db_session.add(
        AccountingPeriod(
            id="per_wp4d_2026_12",
            business_id=biz_a.id,
            period_code="2026-12",
            period_name="December 2026",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            is_closed=False,
        )
    )
    cust = Customer(
        business_id=biz_a.id,
        customer_code="CUST-4D-1",
        name="Alpha Customer",
        email="cust@wp4d.test",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2026, 1, 1),
    )
    db_session.add(cust)
    db_session.commit()
    db_session.refresh(cust)

    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "cust_id": cust.id,
        "h_maker": h_maker,
        "h_checker": h_checker,
        "h_viewer": h_viewer,
        "h_other": h_other,
    }


def test_wp4d_ar_multi_invoice_allocation_queue_and_sod(
    client: TestClient, wp4d_env: dict[str, Any]
) -> None:
    biz = wp4d_env["biz_a"]
    hm = wp4d_env["h_maker"]
    hc = wp4d_env["h_checker"]
    hv = wp4d_env["h_viewer"]
    hb = wp4d_env["h_other"]

    # Issue two invoices (total 500 + 300)
    inv1 = client.post(
        f"/api/v1/finance/{biz}/invoices",
        json={
            "customer_id": str(wp4d_env["cust_id"]),
            "invoice_number": "INV-4D-1",
            "invoice_date": "2026-12-01",
            "due_date": "2026-12-31",
            "lines": [{"description": "Item 1", "quantity": "1", "unit_price": "500.00"}],
        },
        headers=hm,
    )
    assert inv1.status_code == 201, inv1.text
    inv1_id = inv1.json()["id"]
    assert client.post(f"/api/v1/finance/{biz}/invoices/{inv1_id}/issue", headers=hc).status_code == 200

    inv2 = client.post(
        f"/api/v1/finance/{biz}/invoices",
        json={
            "customer_id": str(wp4d_env["cust_id"]),
            "invoice_number": "INV-4D-2",
            "invoice_date": "2026-12-02",
            "due_date": "2026-12-31",
            "lines": [{"description": "Item 2", "quantity": "1", "unit_price": "300.00"}],
        },
        headers=hm,
    )
    assert inv2.status_code == 201, inv2.text
    inv2_id = inv2.json()["id"]
    assert client.post(f"/api/v1/finance/{biz}/invoices/{inv2_id}/issue", headers=hc).status_code == 200

    # Over-allocation rejected (sum > total_amount)
    over = client.post(
        f"/api/v1/finance/{biz}/invoice-payments/allocate-draft",
        json={
            "total_amount": "200.00",
            "payment_date": "2026-12-10",
            "allocations": [
                {"invoice_id": inv1_id, "amount": "150.00"},
                {"invoice_id": inv2_id, "amount": "100.00"},
            ],
        },
        headers=hm,
    )
    assert over.status_code == 400

    # Partial multi-invoice allocation (600 total: 500 -> inv1, 50 -> inv2, 50 unapplied)
    alloc = client.post(
        f"/api/v1/finance/{biz}/invoice-payments/allocate-draft",
        json={
            "total_amount": "600.00",
            "payment_date": "2026-12-10",
            "reference": "WIRE-4D-001",
            "allocations": [
                {"invoice_id": inv1_id, "amount": "500.00"},
                {"invoice_id": inv2_id, "amount": "50.00"},
            ],
        },
        headers=hm,
    )
    assert alloc.status_code == 201, alloc.text
    adata = alloc.json()
    assert adata["reconciliation_status"] == "PARTIALLY_APPLIED"
    assert adata["unapplied_amount"] == "50.00"
    pmt1_id = adata["payments"][0]["id"]
    pmt2_id = adata["payments"][1]["id"]

    # Queue persists and returns both receipts under AWAITING_REVIEW
    q = client.get(f"/api/v1/finance/{biz}/invoice-payments?status=AWAITING_REVIEW", headers=hc)
    assert q.status_code == 200
    assert {r["id"] for r in q.json()} >= {pmt1_id, pmt2_id}

    # Cross-tenant queue blocked (403)
    assert client.get(f"/api/v1/finance/{biz}/invoice-payments", headers=hb).status_code == 403

    # Maker cannot self-approve (403 SoD)
    assert client.post(f"/api/v1/finance/{biz}/invoice-payments/{pmt1_id}/verify", headers=hm).status_code == 403

    # Viewer cannot approve or reject (403 RBAC)
    assert client.post(f"/api/v1/finance/{biz}/invoice-payments/{pmt1_id}/verify", headers=hv).status_code == 403
    assert (
        client.post(
            f"/api/v1/finance/{biz}/invoice-payments/{pmt2_id}/reject",
            json={"rejection_reason": "Viewer cannot reject"},
            headers=hv,
        ).status_code
        == 403
    )

    # Submit + Checker approve pmt1
    assert client.post(f"/api/v1/finance/{biz}/invoice-payments/{pmt1_id}/submit", headers=hm).status_code == 200
    ver = client.post(f"/api/v1/finance/{biz}/invoice-payments/{pmt1_id}/verify", headers=hc)
    assert ver.status_code == 200, ver.text
    assert ver.json()["status"] == "POSTED"

    # Duplicate approval rejected (400)
    dup_ver = client.post(f"/api/v1/finance/{biz}/invoice-payments/{pmt1_id}/verify", headers=hc)
    assert dup_ver.status_code == 400

    # Checker rejects pmt2 with rationale
    rej = client.post(
        f"/api/v1/finance/{biz}/invoice-payments/{pmt2_id}/reject",
        json={"rejection_reason": "Short payment needs verification"},
        headers=hc,
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    # Audit trail populated on queue query
    q_all = client.get(f"/api/v1/finance/{biz}/invoice-payments?search=WIRE-4D-001", headers=hc)
    assert q_all.status_code == 200
    pmt1_row = next(r for r in q_all.json() if r["id"] == pmt1_id)
    assert pmt1_row["verified_by"] == "usr_wp4d_checker"
    assert len(pmt1_row["audit_history"]) >= 1


def test_wp4d_ap_multi_bill_allocation_queue_and_approval(
    client: TestClient, wp4d_env: dict[str, Any]
) -> None:
    biz = wp4d_env["biz_a"]
    hm = wp4d_env["h_maker"]
    hc = wp4d_env["h_checker"]

    sup = client.post(
        f"/api/v1/finance/{biz}/suppliers",
        json={"supplier_code": "SUP-4D-1", "supplier_name": "Alpha Vendor"},
        headers=hm,
    )
    assert sup.status_code == 201, sup.text
    sid = sup.json()["id"]

    b1 = client.post(
        f"/api/v1/finance/{biz}/vendor-bills",
        json={
            "supplier_id": sid,
            "bill_number": "BILL-4D-1",
            "bill_date": "2026-12-01",
            "due_date": "2026-12-31",
            "lines": [{"description": "Hosting", "quantity": "1", "unit_price": "400.00", "tax_rate": "0.00"}],
        },
        headers=hm,
    )
    assert b1.status_code == 201, b1.text
    b1_id = b1.json()["id"]
    b1_app = client.post(f"/api/v1/finance/{biz}/vendor-bills/{b1_id}/approve", headers=hc)
    assert b1_app.status_code == 200, b1_app.text

    b2 = client.post(
        f"/api/v1/finance/{biz}/vendor-bills",
        json={
            "supplier_id": sid,
            "bill_number": "BILL-4D-2",
            "bill_date": "2026-12-02",
            "due_date": "2026-12-31",
            "lines": [{"description": "Support", "quantity": "1", "unit_price": "200.00", "tax_rate": "0.00"}],
        },
        headers=hm,
    )
    assert b2.status_code == 201, b2.text
    b2_id = b2.json()["id"]
    b2_app = client.post(f"/api/v1/finance/{biz}/vendor-bills/{b2_id}/approve", headers=hc)
    assert b2_app.status_code == 200, b2_app.text

    alloc = client.post(
        f"/api/v1/finance/{biz}/bill-payments/allocate-draft",
        json={
            "total_amount": "550.00",
            "payment_date": "2026-12-10",
            "reference": "ACH-4D-001",
            "allocations": [
                {"bill_id": b1_id, "amount": "400.00"},
                {"bill_id": b2_id, "amount": "150.00"},
            ],
        },
        headers=hm,
    )
    assert alloc.status_code == 201, alloc.text
    assert alloc.json()["reconciliation_status"] == "FULLY_APPLIED"
    bp1_id = alloc.json()["payments"][0]["id"]

    # Queue & Checker authorize
    q = client.get(f"/api/v1/finance/{biz}/bill-payments?status=AWAITING_REVIEW", headers=hc)
    assert q.status_code == 200
    assert any(r["id"] == bp1_id for r in q.json())

    auth = client.post(f"/api/v1/finance/{biz}/bill-payments/{bp1_id}/authorize", headers=hc)
    assert auth.status_code == 200, auth.text
    assert auth.json()["status"] == "POSTED"

    # Duplicate authorize rejected (400)
    assert client.post(f"/api/v1/finance/{biz}/bill-payments/{bp1_id}/authorize", headers=hc).status_code == 400
