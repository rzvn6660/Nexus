"""WP-13.2A Backend Tests: Draft Quotation Editing (PATCH)."""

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
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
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
    org_a = Organization(id="org_qt_a", name="QT Alpha", slug="qt-alpha", status="active")
    org_b = Organization(id="org_qt_b", name="QT Beta", slug="qt-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_qt_a", organization_id=org_a.id, name="Alpha", currency="AED", status="active")
    biz_b = Business(id="biz_qt_b", organization_id=org_b.id, name="Beta", currency="AED", status="active")
    db_session.add_all([biz_a, biz_b])
    db_session.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hash", is_active=True, is_verified=True)
        db_session.add(u)
        db_session.flush()
        db_session.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return {"id": u.id, "token": tok}

    maker = mk_user("qt_maker", "maker@qt.test", org_a.id, "owner")
    checker = mk_user("qt_checker", "checker@qt.test", org_a.id, "admin")
    viewer = mk_user("qt_viewer", "viewer@qt.test", org_a.id, "viewer")
    other = mk_user("qt_other", "other@qt.test", org_b.id, "owner")

    cust_a1 = Customer(business_id=biz_a.id, customer_code="C-QT-1", name="Cust One", email="c1@qt.test", city="Dubai", customer_segment="Corporate", acquisition_date=date(2027, 1, 1))
    cust_a2 = Customer(business_id=biz_a.id, customer_code="C-QT-2", name="Cust Two", email="c2@qt.test", city="Dubai", customer_segment="Corporate", acquisition_date=date(2027, 1, 1))
    cust_b = Customer(business_id=biz_b.id, customer_code="C-QT-B", name="Cust Beta", email="cb@qt.test", city="Dubai", customer_segment="Corporate", acquisition_date=date(2027, 1, 1))
    db_session.add_all([cust_a1, cust_a2, cust_b])
    db_session.commit()

    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "maker": maker,
        "checker": checker,
        "viewer": viewer,
        "other": other,
        "cust_a1": cust_a1.id,
        "cust_a2": cust_a2.id,
        "cust_b": cust_b.id,
    }


def _hdr(user: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {user['token']}"}


def test_draft_quotation_edit_partial_recalc_and_audit(client: TestClient, db_session: Session, env: dict[str, Any]) -> None:
    create_res = client.post(
        f"/api/v1/commercial/{env['biz_a']}/quotations",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a1"],
            "quotation_number": "QT-EDIT-001",
            "quotation_date": "2027-01-10",
            "valid_until": "2027-01-31",
            "currency": "AED",
            "notes": "Initial draft note",
            "lines": [{"description": "Item A", "quantity": 2, "unit_price": 100, "tax_rate": "0.05"}],
        },
    )
    assert create_res.status_code == 201
    qid = create_res.json()["id"]
    assert Decimal(create_res.json()["total_amount"]) == Decimal("210.0000")

    # Partial update by Maker: only notes and valid_until -> preserves customer, date, currency, lines
    patch_partial = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"notes": "Updated draft note", "valid_until": "2027-02-15"},
    )
    assert patch_partial.status_code == 200
    body = patch_partial.json()
    assert body["customer_id"] == env["cust_a1"]
    assert body["quotation_date"] == "2027-01-10"
    assert body["valid_until"] == "2027-02-15"
    assert body["notes"] == "Updated draft note"
    assert Decimal(body["total_amount"]) == Decimal("210.0000")

    # Line + customer update by Checker (authorized finance operator) -> recalculates totals & records actor
    patch_lines = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["checker"]),
        json={
            "customer_id": env["cust_a2"],
            "lines": [{"description": "Item B", "quantity": 3, "unit_price": 200, "tax_rate": "0.05"}],
        },
    )
    assert patch_lines.status_code == 200
    body2 = patch_lines.json()
    assert body2["customer_id"] == env["cust_a2"]
    assert body2["notes"] == "Updated draft note"
    assert Decimal(body2["subtotal"]) == Decimal("600.0000")
    assert Decimal(body2["tax_amount"]) == Decimal("30.0000")
    assert Decimal(body2["total_amount"]) == Decimal("630.0000")

    # Audit events check
    audits = db_session.execute(
        select(FinancialAuditEvent)
        .where(
            FinancialAuditEvent.target_entity == "CustomerQuotation",
            FinancialAuditEvent.target_id == qid,
            FinancialAuditEvent.event_category == "QUOTATION_UPDATE",
        )
        .order_by(FinancialAuditEvent.created_at.asc())
    ).scalars().all()
    assert len(audits) == 2
    assert audits[0].actor_id == env["maker"]["id"]
    assert audits[1].actor_id == env["checker"]["id"]


def test_quotation_edit_rbac_and_tenant_isolation(client: TestClient, env: dict[str, Any]) -> None:
    create_res = client.post(
        f"/api/v1/commercial/{env['biz_a']}/quotations",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a1"],
            "quotation_number": "QT-EDIT-002",
            "quotation_date": "2027-01-10",
            "valid_until": "2027-01-31",
            "lines": [{"description": "Item", "quantity": 1, "unit_price": 50, "tax_rate": "0"}],
        },
    )
    assert create_res.status_code == 201
    qid = create_res.json()["id"]

    # Viewer cannot edit (403)
    res_viewer = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["viewer"]),
        json={"notes": "Viewer hack"},
    )
    assert res_viewer.status_code == 403

    # Cross-tenant org B user rejected on biz A (403)
    res_cross_biz = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["other"]),
        json={"notes": "Cross tenant"},
    )
    assert res_cross_biz.status_code == 403

    # Cross-tenant quotation ID in biz B rejected (404)
    res_cross_id = client.patch(
        f"/api/v1/commercial/{env['biz_b']}/quotations/{qid}",
        headers=_hdr(env["other"]),
        json={"notes": "Cross id"},
    )
    assert res_cross_id.status_code == 404

    # Invalid date range rejected (400)
    res_bad_date = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"valid_until": "2027-01-01"},
    )
    assert res_bad_date.status_code == 400


def test_non_draft_quotations_cannot_be_edited(client: TestClient, env: dict[str, Any]) -> None:
    create_res = client.post(
        f"/api/v1/commercial/{env['biz_a']}/quotations",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a1"],
            "quotation_number": "QT-EDIT-003",
            "quotation_date": "2027-01-10",
            "valid_until": "2027-01-31",
            "lines": [{"description": "Item", "quantity": 1, "unit_price": 100, "tax_rate": "0"}],
        },
    )
    assert create_res.status_code == 201
    qid = create_res.json()["id"]

    # APPROVED -> 400
    assert client.post(f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}/approve", headers=_hdr(env["checker"])).status_code == 200
    assert client.patch(f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}", headers=_hdr(env["maker"]), json={"notes": "x"}).status_code == 400

    # ACCEPTED -> 400
    assert client.post(f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}/accept", headers=_hdr(env["maker"])).status_code == 200
    assert client.patch(f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}", headers=_hdr(env["maker"]), json={"notes": "x"}).status_code == 400

    # CONVERTED -> 400
    assert client.post(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}/convert-to-sales-order",
        headers=_hdr(env["maker"]),
        json={"order_number": "SO-EDIT-003", "order_date": "2027-01-11"},
    ).status_code == 201
    assert client.patch(f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}", headers=_hdr(env["maker"]), json={"notes": "x"}).status_code == 400


def test_quotation_edit_hardening_validation_multiline_and_product_refs(client: TestClient, env: dict[str, Any]) -> None:
    create_res = client.post(
        f"/api/v1/commercial/{env['biz_a']}/quotations",
        headers=_hdr(env["maker"]),
        json={
            "customer_id": env["cust_a1"],
            "quotation_number": "QT-EDIT-004",
            "quotation_date": "2027-01-10",
            "valid_until": "2027-01-31",
            "currency": "AED",
            "notes": "Will be cleared",
            "lines": [
                {"product_id": 101, "description": "Prod 101", "quantity": 1, "unit_price": 100, "tax_rate": "0.05"},
                {"product_id": 102, "description": "Prod 102", "quantity": 2, "unit_price": 50, "tax_rate": "0.00"},
            ],
        },
    )
    assert create_res.status_code == 201
    qid = create_res.json()["id"]

    # Empty lines rejected (422)
    assert client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"lines": []},
    ).status_code == 422

    # Negative quantity, negative unit_price, negative tax_rate rejected (422)
    assert client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"lines": [{"description": "Bad qty", "quantity": -1, "unit_price": 10, "tax_rate": "0"}]},
    ).status_code == 422
    assert client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"lines": [{"description": "Bad price", "quantity": 1, "unit_price": -10, "tax_rate": "0"}]},
    ).status_code == 422
    assert client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"lines": [{"description": "Bad tax", "quantity": 1, "unit_price": 10, "tax_rate": "-0.05"}]},
    ).status_code == 422

    # Currency > 3 characters rejected (422)
    assert client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"currency": "AEDD"},
    ).status_code == 422

    # Explicit notes=null clears notes while preserving product_id references on existing lines
    clear_notes = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={"notes": None},
    )
    assert clear_notes.status_code == 200
    assert clear_notes.json()["notes"] is None
    assert [ln["product_id"] for ln in clear_notes.json()["lines"]] == [101, 102]

    # Multi-line PATCH replacement recalculates totals and preserves product_id associations
    multi = client.patch(
        f"/api/v1/commercial/{env['biz_a']}/quotations/{qid}",
        headers=_hdr(env["maker"]),
        json={
            "currency": "AED",
            "lines": [
                {"product_id": 201, "description": "Updated A", "quantity": 2, "unit_price": 150, "tax_rate": "0.05"},
                {"product_id": 202, "description": "Updated B", "quantity": 3, "unit_price": 40, "tax_rate": "0.05"},
            ],
        },
    )
    assert multi.status_code == 200
    mdata = multi.json()
    assert mdata["currency"] == "AED"
    assert Decimal(mdata["subtotal"]) == Decimal("420.0000")
    assert Decimal(mdata["tax_amount"]) == Decimal("21.0000")
    assert Decimal(mdata["total_amount"]) == Decimal("441.0000")
    assert [ln["product_id"] for ln in mdata["lines"]] == [201, 202]
