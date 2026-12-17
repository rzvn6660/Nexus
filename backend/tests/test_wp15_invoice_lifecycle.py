"""WP-15 Backend Tests: Complete Invoice Lifecycle, GL Posting, Payments, Reversals & RBAC."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import commercial, finance
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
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
    app.include_router(commercial.router, prefix="/api/v1/commercial")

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
def env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp15_a", name="WP15 Alpha", slug="wp15-alpha", status="active")
    org_b = Organization(id="org_wp15_b", name="WP15 Beta", slug="wp15-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp15_a", organization_id=org_a.id, name="WP15 Alpha Biz", currency="AED", status="active")
    biz_b = Business(id="biz_wp15_b", organization_id=org_b.id, name="WP15 Beta Biz", currency="AED", status="active")
    db_session.add_all([biz_a, biz_b])
    db_session.flush()

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id, currency="AED")
    period = AccountingPeriod(
        business_id=biz_a.id,
        period_code="2027-01",
        period_name="January 2027",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 31),
        is_closed=False,
    )
    closed_period = AccountingPeriod(
        business_id=biz_a.id,
        period_code="2026-12",
        period_name="December 2026",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        is_closed=True,
    )
    db_session.add_all([period, closed_period])

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hash", is_active=True, is_verified=True)
        db_session.add(u)
        db_session.flush()
        db_session.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return {"id": u.id, "token": tok}

    maker = mk_user("wp15_maker", "maker@wp15.test", org_a.id, "owner")
    checker = mk_user("wp15_checker", "checker@wp15.test", org_a.id, "admin")
    viewer = mk_user("wp15_viewer", "viewer@wp15.test", org_a.id, "viewer")
    other = mk_user("wp15_other", "other@wp15.test", org_b.id, "owner")

    cust_a = Customer(
        business_id=biz_a.id,
        customer_code="C-WP15-1",
        name="Alpha Client",
        email="alpha@wp15.test",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2027, 1, 1),
    )
    cust_b = Customer(
        business_id=biz_b.id,
        customer_code="C-WP15-B",
        name="Beta Client",
        email="beta@wp15.test",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2027, 1, 1),
    )
    db_session.add_all([cust_a, cust_b])
    db_session.commit()

    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "maker": maker,
        "checker": checker,
        "viewer": viewer,
        "other": other,
        "cust_a": cust_a.id,
        "cust_b": cust_b.id,
    }


def _hdr(user: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {user['token']}"}


def test_invoice_create_detail_list_edit_cancel_and_rbac(client: TestClient, env: dict[str, Any]) -> None:
    # Create draft invoice
    create_res = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoices",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a"],
            "invoice_date": "2027-01-10",
            "due_date": "2027-02-09",
            "notes": "Initial draft",
            "lines": [{"description": "Service A", "quantity": 2, "unit_price": 100, "tax_rate": "0.05"}],
        },
    )
    assert create_res.status_code == 201
    inv_id = create_res.json()["id"]
    inv_num = create_res.json()["invoice_number"]
    assert Decimal(create_res.json()["total_amount"]) == Decimal("210.0000")

    # Detail GET
    det = client.get(f"/api/v1/finance/{env['biz_a']}/invoices/{inv_id}", headers=_hdr(env["viewer"]))
    assert det.status_code == 200
    assert det.json()["customer_name"] == "Alpha Client"
    assert len(det.json()["lines"]) == 1

    # Cross-tenant GET detail -> 403
    assert client.get(f"/api/v1/finance/{env['biz_a']}/invoices/{inv_id}", headers=_hdr(env["other"])).status_code == 403
    assert client.get(f"/api/v1/finance/{env['biz_b']}/invoices/{inv_id}", headers=_hdr(env["other"])).status_code == 404

    # Search & status filter
    lst = client.get(
        f"/api/v1/finance/{env['biz_a']}/invoices?search={inv_num}&status=DRAFT",
        headers=_hdr(env["viewer"]),
    )
    assert lst.status_code == 200
    assert len(lst.json()) == 1

    # Viewer cannot edit or cancel (403)
    assert client.patch(
        f"/api/v1/finance/{env['biz_a']}/invoices/{inv_id}",
        headers=_hdr(env["viewer"]),
        json={"notes": "Viewer hack"},
    ).status_code == 403

    # Maker edits DRAFT invoice
    upd = client.patch(
        f"/api/v1/finance/{env['biz_a']}/invoices/{inv_id}",
        headers=_hdr(env["maker"]),
        json={
            "notes": "Updated draft",
            "lines": [{"description": "Service B", "quantity": 3, "unit_price": 100, "tax_rate": "0.05"}],
        },
    )
    assert upd.status_code == 200
    assert Decimal(upd.json()["total_amount"]) == Decimal("315.0000")

    # Maker cancels DRAFT invoice -> VOIDED (zero GL impact)
    cancel_res = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoices/{inv_id}/cancel",
        headers=_hdr(env["maker"]),
        json={"reason": "Customer cancelled order"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "VOIDED"
    assert Decimal(cancel_res.json()["balance_due"]) == Decimal("0.0000")

    # Cannot edit VOIDED invoice (400)
    assert client.patch(
        f"/api/v1/finance/{env['biz_a']}/invoices/{inv_id}",
        headers=_hdr(env["maker"]),
        json={"notes": "Edit voided"},
    ).status_code == 400


def test_invoice_issue_gl_posting_payment_allocation_and_reversal(client: TestClient, db_session: Session, env: dict[str, Any]) -> None:
    # Closed period invoice cannot be issued (400)
    closed_inv = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoices",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a"],
            "invoice_date": "2026-12-15",
            "due_date": "2027-01-15",
            "lines": [{"description": "Closed period item", "quantity": 1, "unit_price": 100, "tax_rate": "0.00"}],
        },
    )
    assert closed_inv.status_code == 201
    assert (
        client.post(
            f"/api/v1/finance/{env['biz_a']}/invoices/{closed_inv.json()['id']}/issue",
            headers=_hdr(env["checker"]),
        ).status_code
        == 400
    )

    # Create open-period invoice #1 and #2
    inv1 = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoices",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a"],
            "invoice_date": "2027-01-12",
            "due_date": "2027-02-11",
            "lines": [{"description": "Item 1", "quantity": 2, "unit_price": 100, "tax_rate": "0.05"}],
        },
    ).json()
    inv2 = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoices",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a"],
            "invoice_date": "2027-01-13",
            "due_date": "2027-02-12",
            "lines": [{"description": "Item 2", "quantity": 1, "unit_price": 200, "tax_rate": "0.05"}],
        },
    ).json()

    # Maker self-issue rejected (403)
    assert (
        client.post(
            f"/api/v1/finance/{env['biz_a']}/invoices/{inv1['id']}/issue",
            headers=_hdr(env["maker"]),
        ).status_code
        == 403
    )

    # Checker issues both invoices
    iss1 = client.post(f"/api/v1/finance/{env['biz_a']}/invoices/{inv1['id']}/issue", headers=_hdr(env["checker"]))
    iss2 = client.post(f"/api/v1/finance/{env['biz_a']}/invoices/{inv2['id']}/issue", headers=_hdr(env["checker"]))
    assert iss1.status_code == 200 and iss1.json()["status"] == "ISSUED"
    assert iss2.status_code == 200 and iss2.json()["status"] == "ISSUED"
    j1_id = iss1.json()["journal_entry_id"]
    assert j1_id is not None

    # Duplicate issue rejected (400)
    assert (
        client.post(f"/api/v1/finance/{env['biz_a']}/invoices/{inv1['id']}/issue", headers=_hdr(env["checker"])).status_code
        == 400
    )

    # Cannot edit issued invoice (400)
    assert (
        client.patch(
            f"/api/v1/finance/{env['biz_a']}/invoices/{inv1['id']}",
            headers=_hdr(env["maker"]),
            json={"notes": "Post issue edit"},
        ).status_code
        == 400
    )

    # Check balanced GL journal
    j1 = db_session.get(JournalEntry, j1_id)
    assert j1 is not None and j1.status == "POSTED"
    dr = sum((ln.debit_amount for ln in j1.lines), Decimal("0.0000"))
    cr = sum((ln.credit_amount for ln in j1.lines), Decimal("0.0000"))
    assert dr == cr == Decimal("210.0000")

    # Reverse unpaid issued invoice #2 -> Maker self-reverse 403, Checker reverse 200
    assert (
        client.post(
            f"/api/v1/finance/{env['biz_a']}/invoices/{inv2['id']}/reverse",
            headers=_hdr(env["checker"]),
            json={"reason": "Self reverse"},
        ).status_code
        == 403
    )
    rev2 = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoices/{inv2['id']}/reverse",
        headers=_hdr(env["maker"]),
        json={"reason": "Issued in error"},
    )
    assert rev2.status_code == 200
    assert rev2.json()["status"] == "VOIDED"
    assert Decimal(rev2.json()["balance_due"]) == Decimal("0.0000")

    # Partial payment allocation on invoice #1 + over-allocation rejection
    over = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoice-payments/allocate-draft",
        headers=_hdr(env["maker"]),
        json={
            "total_amount": "200.00",
            "payment_date": "2027-01-18",
            "allocations": [{"invoice_id": inv1["id"], "amount": "300.00"}],
        },
    )
    assert over.status_code == 400

    partial = client.post(
        f"/api/v1/finance/{env['biz_a']}/invoice-payments/allocate-draft",
        headers=_hdr(env["maker"]),
        json={
            "total_amount": "100.00",
            "payment_date": "2027-01-18",
            "allocations": [{"invoice_id": inv1["id"], "amount": "100.00"}],
        },
    )
    assert partial.status_code == 201
    pmt_id = partial.json()["payments"][0]["id"]
    assert client.post(f"/api/v1/finance/{env['biz_a']}/invoice-payments/{pmt_id}/verify", headers=_hdr(env["checker"])).status_code == 200

    det1 = client.get(f"/api/v1/finance/{env['biz_a']}/invoices/{inv1['id']}", headers=_hdr(env["viewer"])).json()
    assert det1["status"] == "PARTIALLY_PAID"
    assert Decimal(det1["balance_due"]) == Decimal("110.0000")
    assert len(det1["payments"]) == 1

    # Audit events check
    audits = db_session.execute(
        select(FinancialAuditEvent).where(
            FinancialAuditEvent.business_id == env["biz_a"],
            FinancialAuditEvent.target_entity == "Invoice",
            FinancialAuditEvent.target_id == inv2["id"],
        )
    ).scalars().all()
    assert any(a.event_category == "INVOICE_REVERSE" for a in audits)
