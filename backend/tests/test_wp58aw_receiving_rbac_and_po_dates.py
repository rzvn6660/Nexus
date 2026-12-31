"""WP-58AW: Goods-receiving RBAC (`inventory.stock.manage`) and PO date validation tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import procurement
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.commercial import PurchaseOrder
from app.models.finance.payables import Supplier
from app.models.procurement import PoWorkflowStatus, ProcurementPoLink, PurchaseRequest
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.schemas.procurement import PoCreateIn, PoReviseIn, PrConvertToPoIn
from app.services.auth_service import AuthService
from app.services.procurement_service import ProcurementError, ProcurementService
from app.services.rbac_service import BUILTIN_ROLE_BLUEPRINTS, RbacService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(procurement.router, prefix="/api/v1/procurement")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


def _headers(uid: str, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {AuthService.create_access_token(user_id=uid, email=email)}"}


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org-58aw-a", name="Tenant A", slug="org-58aw-a")
    org_b = Organization(id="org-58aw-b", name="Tenant B", slug="org-58aw-b")
    biz_a = Business(id="biz-58aw-a", organization_id=org_a.id, name="Ops A", currency="AED")
    biz_b = Business(id="biz-58aw-b", organization_id=org_b.id, name="Ops B", currency="AED")

    owner = UserIdentity(id="u58aw-owner", email="owner@58aw.test", full_name="Owner", password_hash="x", is_active=True)
    inv_ops = UserIdentity(id="u58aw-inv", email="inv@58aw.test", full_name="Inv Ops", password_hash="x", is_active=True)
    inv_denied = UserIdentity(id="u58aw-inv-deny", email="invd@58aw.test", full_name="Inv Denied", password_hash="x", is_active=True)
    maker = UserIdentity(id="u58aw-maker", email="maker@58aw.test", full_name="Maker", password_hash="x", is_active=True)
    checker = UserIdentity(id="u58aw-checker", email="checker@58aw.test", full_name="Checker", password_hash="x", is_active=True)
    viewer = UserIdentity(id="u58aw-viewer", email="viewer@58aw.test", full_name="Viewer", password_hash="x", is_active=True)

    db.add_all([org_a, org_b, biz_a, biz_b, owner, inv_ops, inv_denied, maker, checker, viewer])
    db.flush()

    db.add_all([
        OrganizationMembership(organization_id=org_a.id, user_id=owner.id, role="owner"),
        OrganizationMembership(organization_id=org_a.id, user_id=inv_ops.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=inv_denied.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=maker.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=checker.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=viewer.id, role="viewer"),
    ])
    db.flush()

    bps = {bp["code"]: bp for bp in BUILTIN_ROLE_BLUEPRINTS}
    for code, target_users in [
        ("inventory_officer", [inv_ops, inv_denied]),
        ("procurement_officer", [maker]),
        ("procurement_approver", [checker]),
    ]:
        tpl = RbacService.create_role_template(
            db,
            organization_id=org_a.id,
            actor_id=owner.id,
            actor_role="owner",
            code=code,
            name=bps[code]["name"],
            description=bps[code]["description"],
            permissions=list(bps[code]["permissions"]),
        )
        for u in target_users:
            RbacService.assign_role(
                db,
                organization_id=org_a.id,
                actor_id=owner.id,
                actor_role="owner",
                target_user_id=u.id,
                role_template_id=tpl.id,
            )

    RbacService.set_permission_override(
        db,
        organization_id=org_a.id,
        actor_id=owner.id,
        actor_role="owner",
        target_user_id=inv_denied.id,
        permission_code="inventory.stock.manage",
        effect="DENY",
        reason="WP-58AW explicit DENY test",
    )

    sup = Supplier(
        id="sup-58aw-1",
        business_id=biz_a.id,
        supplier_code="SUP-58AW-1",
        supplier_name="Synthetic Supplier",
        payment_terms="NET_30",
        is_active=True,
    )
    po = PurchaseOrder(
        id="po-58aw-draft",
        business_id=biz_a.id,
        supplier_id=sup.id,
        po_number="PO-58AW-DRAFT",
        order_date=date(2026, 12, 31),
        expected_date=None,
        currency="AED",
        status="DRAFT",
        subtotal=Decimal("100.0000"),
        tax_amount=Decimal("0.0000"),
        total_amount=Decimal("100.0000"),
        created_by=maker.id,
    )
    db.add_all([sup, po])
    db.flush()
    db.add(
        ProcurementPoLink(
            organization_id=org_a.id,
            business_id=biz_a.id,
            purchase_order_id=po.id,
            workflow_status=PoWorkflowStatus.DRAFT.value,
            current_version_number=1,
        )
    )
    db.commit()

    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "sup_id": sup.id,
        "po_id": po.id,
        "inv": inv_ops,
        "inv_denied": inv_denied,
        "maker": maker,
        "checker": checker,
        "viewer": viewer,
    }


def _grn_payload() -> dict[str, Any]:
    return {
        "grn_number": "GRN-58AW-01",
        "receipt_date": "2026-12-31",
        "warehouse_location": "Main Warehouse",
        "sync_inventory": False,
        "lines": [{"po_line_id": "line-1", "quantity_received": "1"}],
    }


def test_grn_rbac_separation_and_explicit_deny(client: TestClient, env: dict[str, Any]) -> None:
    url = f"/api/v1/procurement/{env['biz_a']}/purchase-orders/{env['po_id']}/goods-receipts"

    # Authorized inv-ops passes RBAC and hits DRAFT eligibility check (400)
    r_inv = client.post(url, json=_grn_payload(), headers=_headers(env["inv"].id, env["inv"].email))
    assert r_inv.status_code == 400
    assert "DRAFT" in r_inv.json()["detail"]

    # proc-maker, proc-checker, viewer, and explicitly-DENIED inv-ops all get 403
    for key in ("maker", "checker", "viewer", "inv_denied"):
        u = env[key]
        r = client.post(url, json=_grn_payload(), headers=_headers(u.id, u.email))
        assert r.status_code == 403, f"Expected 403 for {key}, got {r.status_code}: {r.text}"
        assert "inventory.stock.manage" in r.json()["detail"]

    # Cross-tenant receiving rejected
    xt_url = f"/api/v1/procurement/{env['biz_b']}/purchase-orders/{env['po_id']}/goods-receipts"
    r_xt = client.post(xt_url, json=_grn_payload(), headers=_headers(env["inv"].id, env["inv"].email))
    assert r_xt.status_code in (403, 404)


def test_po_date_validation_schemas() -> None:
    d_order = date(2026, 12, 31)
    # Valid future date
    ok = PoCreateIn(po_number="PO-1", supplier_id="s1", order_date=d_order, expected_date=d_order + timedelta(days=3))
    assert ok.expected_date == d_order + timedelta(days=3)

    # Equal dates accepted
    eq = PoCreateIn(po_number="PO-2", supplier_id="s1", order_date=d_order, expected_date=d_order)
    assert eq.expected_date == d_order

    # Missing optional expected_date accepted
    none_ok = PoCreateIn(po_number="PO-3", supplier_id="s1", order_date=d_order, expected_date=None)
    assert none_ok.expected_date is None

    # Reversed dates rejected
    with pytest.raises(ValidationError, match="expected_date must be on or after order_date"):
        PoCreateIn(po_number="PO-4", supplier_id="s1", order_date=d_order, expected_date=d_order - timedelta(days=1))

    # PrConvertToPoIn reversed dates rejected
    with pytest.raises(ValidationError, match="expected_date must be on or after order_date"):
        PrConvertToPoIn(po_number="PO-5", order_date=d_order, expected_date=d_order - timedelta(days=1))


def test_convert_pr_past_required_by_and_revise_po_date_guard(db: Session, env: dict[str, Any]) -> None:
    today = date(2026, 12, 31)
    pr = PurchaseRequest(
        id="pr-58aw-past",
        organization_id=env["org_a"],
        business_id=env["biz_a"],
        request_number="PR-58AW-PAST",
        department="Operations",
        requester_id=env["maker"].id,
        request_date=today - timedelta(days=2),
        required_by_date=today - timedelta(days=1),
        business_justification="WP-58AW past required_by test",
        currency="AED",
        estimated_total=Decimal("50.0000"),
        status="APPROVED",
        suggested_supplier_id=env["sup_id"],
    )
    from app.models.procurement import PurchaseRequestLine

    pr.lines.append(
        PurchaseRequestLine(
            line_number=1,
            description="Synthetic item",
            quantity=Decimal("1.0000"),
            unit_of_measure="EA",
            estimated_unit_cost=Decimal("50.0000"),
            estimated_total=Decimal("50.0000"),
        )
    )
    db.add(pr)
    db.commit()

    out = ProcurementService.convert_pr_to_po(
        db,
        organization_id=env["org_a"],
        business_id=env["biz_a"],
        pr_id=pr.id,
        actor_id=env["maker"].id,
        actor_role="member",
        po_number="PO-58AW-FROM-PAST-PR",
        order_date=today,
        expected_date=None,
    )
    assert out["order_date"] == today.isoformat()
    assert out["expected_date"] is None

    # revise_po also rejects expected_date earlier than order_date
    link = db.query(ProcurementPoLink).filter_by(purchase_order_id=env["po_id"]).one()
    link.workflow_status = PoWorkflowStatus.APPROVED.value
    db.commit()
    with pytest.raises(ProcurementError, match="expected_date must be on or after order_date"):
        ProcurementService.revise_po(
            db,
            business_id=env["biz_a"],
            po_id=env["po_id"],
            actor_id=env["maker"].id,
            actor_role="member",
            payload=PoReviseIn(expected_date=date(2026, 12, 30), change_summary="Invalid earlier date"),
        )
