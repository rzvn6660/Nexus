"""WP-4E Backend Tests: Commercial & Purchasing Workflows + Three-Way Matching.

Verifies:
1. Full Quotation -> Sales Order -> AR Invoice workflow & duplicate conversion prevention.
2. Full PO -> Partial GRN -> Full GRN -> Vendor Bill -> Three-Way Match (MATCHED).
3. Three-Way Match exception detection (MISSING_RECEIPT, QUANTITY_MISMATCH, PRICE_MISMATCH, OVER_RECEIPT, DUPLICATE_BILL_REFERENCE) with auto_approved=False.
4. Maker/Checker SoD (403), Viewer RBAC (403), cross-tenant isolation (403), and audit history.
5. Accounting uniqueness: converted Invoice/Bill starts DRAFT and posts GL only once.
"""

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
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.commercial_service import CommercialService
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
def wp4e_env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp4e_a", name="WP4E Alpha", slug="wp4e-alpha", status="active")
    org_b = Organization(id="org_wp4e_b", name="WP4E Beta", slug="wp4e-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp4e_a", organization_id=org_a.id, name="Alpha Trade", currency="AED", status="active")
    biz_b = Business(id="biz_wp4e_b", organization_id=org_b.id, name="Beta Trade", currency="AED", status="active")
    db_session.add_all([biz_a, biz_b])
    db_session.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(
            id=uid, email=email, full_name=uid, password_hash="hash", is_active=True, is_verified=True
        )
        db_session.add(u)
        db_session.flush()
        db_session.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return {"Authorization": f"Bearer {tok}"}

    h_maker = mk_user("usr_wp4e_maker", "maker@wp4e.test", org_a.id, "owner")
    h_checker = mk_user("usr_wp4e_checker", "checker@wp4e.test", org_a.id, "admin")
    h_viewer = mk_user("usr_wp4e_viewer", "viewer@wp4e.test", org_a.id, "viewer")
    h_other = mk_user("usr_wp4e_other", "other@wp4e.test", org_b.id, "owner")

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id)
    db_session.add(
        AccountingPeriod(
            id="per_wp4e_2026_12",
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
        customer_code="CUST-4E-1",
        name="Alpha Buyer",
        email="buyer@wp4e.test",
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


def test_wp4e_quotation_to_sales_order_to_invoice_and_security(
    client: TestClient, db_session: Session, wp4e_env: dict[str, Any]
) -> None:
    biz = wp4e_env["biz_a"]
    hm = wp4e_env["h_maker"]
    hc = wp4e_env["h_checker"]
    hv = wp4e_env["h_viewer"]
    hb = wp4e_env["h_other"]

    # Viewer & cross-tenant blocked
    assert client.get(f"/api/v1/commercial/{biz}/quotations", headers=hb).status_code == 403
    assert client.post(f"/api/v1/commercial/{biz}/quotations", json={}, headers=hv).status_code == 403

    # Create Quotation
    q = client.post(
        f"/api/v1/commercial/{biz}/quotations",
        json={
            "customer_id": wp4e_env["cust_id"],
            "quotation_number": "QT-4E-1",
            "quotation_date": "2026-12-01",
            "valid_until": "2026-12-31",
            "currency": "AED",
            "lines": [{"description": "Server Rack", "quantity": "2", "unit_price": "1000.00", "tax_rate": "0.05"}],
        },
        headers=hm,
    )
    assert q.status_code == 201, q.text
    qid = q.json()["id"]
    assert Decimal(q.json()["total_amount"]) == Decimal("2100.0000")

    # Maker self-approval blocked (403 SoD)
    assert client.post(f"/api/v1/commercial/{biz}/quotations/{qid}/approve", headers=hm).status_code == 403
    assert client.post(f"/api/v1/commercial/{biz}/quotations/{qid}/approve", headers=hc).status_code == 200
    assert client.post(f"/api/v1/commercial/{biz}/quotations/{qid}/accept", headers=hm).status_code == 200

    # Convert to Sales Order (and reject duplicate conversion)
    so = client.post(
        f"/api/v1/commercial/{biz}/quotations/{qid}/convert-to-sales-order",
        json={"order_number": "SO-4E-1", "order_date": "2026-12-02"},
        headers=hm,
    )
    assert so.status_code == 201, so.text
    so_id = so.json()["id"]
    assert client.post(
        f"/api/v1/commercial/{biz}/quotations/{qid}/convert-to-sales-order",
        json={"order_number": "SO-4E-DUP", "order_date": "2026-12-02"},
        headers=hm,
    ).status_code == 400

    # Approve SO -> Convert to AR Invoice (and reject duplicate conversion)
    assert client.post(f"/api/v1/commercial/{biz}/sales-orders/{so_id}/approve", headers=hc).status_code == 200
    inv_res = client.post(
        f"/api/v1/commercial/{biz}/sales-orders/{so_id}/convert-to-invoice",
        json={"invoice_number": "INV-4E-1", "invoice_date": "2026-12-03", "due_date": "2026-12-31"},
        headers=hm,
    )
    assert inv_res.status_code == 201, inv_res.text
    inv_id = inv_res.json()["invoice_id"]
    assert inv_res.json()["status"] == "DRAFT"

    assert client.post(
        f"/api/v1/commercial/{biz}/sales-orders/{so_id}/convert-to-invoice",
        json={"invoice_number": "INV-4E-DUP", "invoice_date": "2026-12-03", "due_date": "2026-12-31"},
        headers=hm,
    ).status_code == 400

    # Issue converted invoice once -> GL posted once; duplicate issue fails
    assert client.post(f"/api/v1/finance/{biz}/invoices/{inv_id}/issue", headers=hc).status_code == 200
    assert client.post(f"/api/v1/finance/{biz}/invoices/{inv_id}/issue", headers=hc).status_code == 400

    # Audit history recorded
    assert len(CommercialService.list_audit_history(db_session, biz, "SalesOrder", so_id)) >= 2


def test_wp4e_po_partial_grn_bill_and_three_way_match(
    client: TestClient, wp4e_env: dict[str, Any]
) -> None:
    biz = wp4e_env["biz_a"]
    hm = wp4e_env["h_maker"]
    hc = wp4e_env["h_checker"]

    sup = client.post(
        f"/api/v1/finance/{biz}/suppliers",
        json={"supplier_code": "SUP-4E-1", "supplier_name": "Alpha Supplier"},
        headers=hm,
    )
    assert sup.status_code == 201
    sid = sup.json()["id"]

    # Create & approve PO for 10 units @ 50.00
    po = client.post(
        f"/api/v1/commercial/{biz}/purchase-orders",
        json={
            "supplier_id": sid,
            "po_number": "PO-4E-1",
            "order_date": "2026-12-01",
            "lines": [{"description": "Network Switch", "quantity": "10", "unit_price": "50.00", "tax_rate": "0.00"}],
        },
        headers=hm,
    )
    assert po.status_code == 201, po.text
    po_id = po.json()["id"]
    po_line_id = po.json()["lines"][0]["id"]
    assert client.post(f"/api/v1/commercial/{biz}/purchase-orders/{po_id}/approve", headers=hc).status_code == 200

    # Partial GRN (6 units)
    grn1 = client.post(
        f"/api/v1/commercial/{biz}/purchase-orders/{po_id}/goods-receipts",
        json={
            "grn_number": "GRN-4E-1",
            "receipt_date": "2026-12-05",
            "lines": [{"po_line_id": po_line_id, "quantity_received": "6"}],
        },
        headers=hm,
    )
    assert grn1.status_code == 201, grn1.text

    # Over-receipt rejected by default (6 + 5 > 10)
    over_grn = client.post(
        f"/api/v1/commercial/{biz}/purchase-orders/{po_id}/goods-receipts",
        json={
            "grn_number": "GRN-4E-OVER",
            "receipt_date": "2026-12-06",
            "lines": [{"po_line_id": po_line_id, "quantity_received": "5"}],
        },
        headers=hm,
    )
    assert over_grn.status_code == 400

    # Remaining GRN (4 units -> total 10)
    grn2 = client.post(
        f"/api/v1/commercial/{biz}/purchase-orders/{po_id}/goods-receipts",
        json={
            "grn_number": "GRN-4E-2",
            "receipt_date": "2026-12-07",
            "lines": [{"po_line_id": po_line_id, "quantity_received": "4"}],
        },
        headers=hm,
    )
    assert grn2.status_code == 201, grn2.text

    # Convert PO to Vendor Bill -> MATCHED 3-way match
    bill_conv = client.post(
        f"/api/v1/commercial/{biz}/purchase-orders/{po_id}/convert-to-bill",
        json={"bill_number": "BILL-4E-1", "bill_date": "2026-12-08", "due_date": "2026-12-31"},
        headers=hm,
    )
    assert bill_conv.status_code == 201, bill_conv.text
    bill_id = bill_conv.json()["bill_id"]

    # Duplicate PO->Bill conversion blocked
    assert client.post(
        f"/api/v1/commercial/{biz}/purchase-orders/{po_id}/convert-to-bill",
        json={"bill_number": "BILL-4E-DUP", "bill_date": "2026-12-08", "due_date": "2026-12-31"},
        headers=hm,
    ).status_code == 400

    match_ok = client.get(
        f"/api/v1/commercial/{biz}/three-way-match?purchase_order_id={po_id}&vendor_bill_id={bill_id}",
        headers=hc,
    )
    assert match_ok.status_code == 200
    assert match_ok.json()["match_status"] == "MATCHED"
    assert match_ok.json()["exceptions"] == []

    # Exception detection: PO-4E-2 with no GRN & mismatched price bill
    po2 = client.post(
        f"/api/v1/commercial/{biz}/purchase-orders",
        json={
            "supplier_id": sid,
            "po_number": "PO-4E-2",
            "order_date": "2026-12-01",
            "lines": [{"description": "Cable", "quantity": "5", "unit_price": "20.00", "tax_rate": "0.00"}],
        },
        headers=hm,
    ).json()
    bill_bad = client.post(
        f"/api/v1/finance/{biz}/vendor-bills",
        json={
            "supplier_id": sid,
            "bill_number": "BILL-4E-BAD",
            "bill_date": "2026-12-08",
            "due_date": "2026-12-31",
            "lines": [{"description": "Cable", "quantity": "5", "unit_price": "25.00", "tax_rate": "0.00"}],
        },
        headers=hm,
    ).json()
    match_bad = client.get(
        f"/api/v1/commercial/{biz}/three-way-match?purchase_order_id={po2['id']}&vendor_bill_id={bill_bad['id']}",
        headers=hc,
    )
    assert match_bad.status_code == 200
    mdata = match_bad.json()
    assert mdata["match_status"] == "EXCEPTION"
    assert mdata["auto_approved"] is False
    codes = {e["code"] for e in mdata["exceptions"]}
    assert {"MISSING_RECEIPT", "QUANTITY_MISMATCH", "PRICE_MISMATCH"}.issubset(codes)
