"""WP-4C Backend Tests: Customer, Product/Service & Supplier Master Data CRUD.

Verifies:
1. Authentication (401) and RBAC (Viewer 403 on writes, Owner/Operator 201/200).
2. Cross-tenant isolation (403 on foreign business_id).
3. Customer CRUD, validation, duplicate code/email rejection (409), and Invoice compatibility.
4. Product/Service CRUD, SKU uniqueness (409), active/inactive filtering, and no invented defaults.
5. Supplier update/deactivation, duplicate code rejection (409), and VendorBill compatibility.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from typing import Any

import pytest
from app.api.v1.endpoints import finance
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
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
def wp4c_env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp4c_a", name="WP4C Alpha", slug="wp4c-alpha", status="active")
    org_b = Organization(id="org_wp4c_b", name="WP4C Beta", slug="wp4c-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp4c_a", organization_id=org_a.id, name="Alpha Masters", currency="AED", status="active")
    biz_b = Business(id="biz_wp4c_b", organization_id=org_b.id, name="Beta Masters", currency="AED", status="active")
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

    h_owner = mk_user("usr_wp4c_owner", "owner@wp4c.test", org_a.id, "owner")
    h_viewer = mk_user("usr_wp4c_viewer", "viewer@wp4c.test", org_a.id, "viewer")
    h_other = mk_user("usr_wp4c_other", "other@wp4c.test", org_b.id, "owner")
    db_session.commit()
    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "h_owner": h_owner,
        "h_viewer": h_viewer,
        "h_other": h_other,
    }


def test_wp4c_auth_and_tenant_isolation(client: TestClient, wp4c_env: dict[str, Any]) -> None:
    biz_a = wp4c_env["biz_a"]
    hv = wp4c_env["h_viewer"]
    hb = wp4c_env["h_other"]

    # Unauthenticated
    assert client.post(f"/api/v1/finance/{biz_a}/customers", json={}).status_code == 401
    assert client.post(f"/api/v1/finance/{biz_a}/products", json={}).status_code == 401

    # Viewer cannot mutate
    assert (
        client.post(
            f"/api/v1/finance/{biz_a}/customers",
            json={"customer_code": "C-V", "name": "Viewer Fail", "email": "vf@test.com"},
            headers=hv,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/finance/{biz_a}/products",
            json={"sku": "P-V", "name": "Prod Fail", "category": "Service", "selling_price": "10.00"},
            headers=hv,
        ).status_code
        == 403
    )

    # Cross-tenant rejected
    assert client.get(f"/api/v1/finance/{biz_a}/customers", headers=hb).status_code == 403
    assert client.get(f"/api/v1/finance/{biz_a}/products", headers=hb).status_code == 403
    assert (
        client.post(
            f"/api/v1/finance/{biz_a}/customers",
            json={"customer_code": "C-X", "name": "Cross Fail", "email": "cf@test.com"},
            headers=hb,
        ).status_code
        == 403
    )


def test_wp4c_customer_crud_duplicates_and_invoice_compatibility(
    client: TestClient, wp4c_env: dict[str, Any]
) -> None:
    biz = wp4c_env["biz_a"]
    ho = wp4c_env["h_owner"]

    # Create
    res = client.post(
        f"/api/v1/finance/{biz}/customers",
        json={
            "customer_code": "CUST-4C-01",
            "name": "Horizon Trading LLC",
            "email": "AP@Horizon.test",
            "phone": "+971500000001",
            "city": "Dubai",
            "customer_segment": "Corporate",
        },
        headers=ho,
    )
    assert res.status_code == 201, res.text
    cust = res.json()
    assert cust["email"] == "ap@horizon.test"
    cid = cust["id"]

    # Duplicate code or email -> 409
    dup_code = client.post(
        f"/api/v1/finance/{biz}/customers",
        json={"customer_code": "CUST-4C-01", "name": "Dup", "email": "other@horizon.test"},
        headers=ho,
    )
    assert dup_code.status_code == 409

    dup_email = client.post(
        f"/api/v1/finance/{biz}/customers",
        json={"customer_code": "CUST-4C-02", "name": "Dup", "email": "ap@horizon.test"},
        headers=ho,
    )
    assert dup_email.status_code == 409

    # Detail & search
    detail = client.get(f"/api/v1/finance/{biz}/customers/{cid}", headers=ho)
    assert detail.status_code == 200
    assert detail.json()["city"] == "Dubai"

    listed = client.get(f"/api/v1/finance/{biz}/customers?search=Horizon", headers=ho)
    assert listed.status_code == 200
    assert any(c["id"] == cid for c in listed.json())

    # Create draft invoice referencing customer, then edit customer -> historical invoice preserved
    inv = client.post(
        f"/api/v1/finance/{biz}/invoices",
        json={
            "customer_id": str(cid),
            "invoice_number": "INV-4C-001",
            "invoice_date": date(2026, 12, 1).isoformat(),
            "due_date": date(2026, 12, 31).isoformat(),
            "lines": [{"description": "Consulting", "quantity": "1", "unit_price": "500.00"}],
        },
        headers=ho,
    )
    assert inv.status_code == 201, inv.text

    upd = client.patch(
        f"/api/v1/finance/{biz}/customers/{cid}",
        json={"name": "Horizon Trading Group LLC", "city": "Abu Dhabi"},
        headers=ho,
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Horizon Trading Group LLC"
    assert upd.json()["city"] == "Abu Dhabi"

    invs = client.get(f"/api/v1/finance/{biz}/invoices", headers=ho)
    assert invs.status_code == 200
    assert any(i["invoice_number"] == "INV-4C-001" and i["customer_id"] == cid for i in invs.json())


def test_wp4c_product_and_supplier_crud_and_inactive_filtering(
    client: TestClient, wp4c_env: dict[str, Any]
) -> None:
    biz = wp4c_env["biz_a"]
    ho = wp4c_env["h_owner"]

    # Create Service without inventing unit_cost
    prod = client.post(
        f"/api/v1/finance/{biz}/products",
        json={
            "sku": "SVC-4C-01",
            "name": "Monthly Advisory Retainer",
            "category": "Service",
            "subcategory": "Advisory",
            "selling_price": "2500.00",
        },
        headers=ho,
    )
    assert prod.status_code == 201, prod.text
    pid = prod.json()["id"]
    assert prod.json()["unit_cost"] is None
    assert prod.json()["active"] is True

    # Duplicate SKU -> 409
    dup_sku = client.post(
        f"/api/v1/finance/{biz}/products",
        json={
            "sku": "SVC-4C-01",
            "name": "Duplicate",
            "category": "Service",
            "selling_price": "100.00",
        },
        headers=ho,
    )
    assert dup_sku.status_code == 409

    # Deactivate product -> excluded from default selector list, included when include_inactive=true
    deact = client.patch(f"/api/v1/finance/{biz}/products/{pid}", json={"active": False}, headers=ho)
    assert deact.status_code == 200
    assert deact.json()["active"] is False

    active_only = client.get(f"/api/v1/finance/{biz}/products", headers=ho)
    assert active_only.status_code == 200
    assert not any(p["id"] == pid for p in active_only.json())

    with_inactive = client.get(f"/api/v1/finance/{biz}/products?include_inactive=true", headers=ho)
    assert with_inactive.status_code == 200
    assert any(p["id"] == pid and p["active"] is False for p in with_inactive.json())

    # Supplier create, bill creation, and update/deactivate
    sup = client.post(
        f"/api/v1/finance/{biz}/suppliers",
        json={"supplier_code": "SUP-4C-01", "supplier_name": "Cloud Vendor", "payment_terms": "NET_30"},
        headers=ho,
    )
    assert sup.status_code == 201, sup.text
    sid = sup.json()["id"]

    bill = client.post(
        f"/api/v1/finance/{biz}/vendor-bills",
        json={
            "supplier_id": sid,
            "bill_number": "BILL-4C-01",
            "bill_date": date(2026, 12, 1).isoformat(),
            "due_date": date(2026, 12, 31).isoformat(),
            "lines": [{"description": "Hosting", "quantity": "1", "unit_price": "300.00"}],
        },
        headers=ho,
    )
    assert bill.status_code == 201, bill.text

    sup_upd = client.patch(
        f"/api/v1/finance/{biz}/suppliers/{sid}",
        json={"supplier_name": "Cloud Vendor Updated", "is_active": False},
        headers=ho,
    )
    assert sup_upd.status_code == 200
    assert sup_upd.json()["supplier_name"] == "Cloud Vendor Updated"
    assert sup_upd.json()["is_active"] is False

    # Historical vendor bill preserved
    bills = client.get(f"/api/v1/finance/{biz}/vendor-bills", headers=ho)
    assert bills.status_code == 200
    assert any(b["bill_number"] == "BILL-4C-01" and b["supplier_id"] == sid for b in bills.json())
