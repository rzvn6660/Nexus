"""WP-58BA: End-to-end Purchase Order approval workflow tests (reusing universal approval engine)."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import approvals, procurement
from app.core.database import get_db, get_db_session
from app.models.approvals import ApprovalDecision, ApprovalInstance
from app.models.base import Base
from app.models.finance.commercial import PurchaseOrder
from app.models.finance.payables import Supplier
from app.models.procurement import PoWorkflowStatus, ProcurementPoLink
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.approval_engine_service import ApprovalEngineService, ApprovalError
from app.services.auth_service import AuthService
from app.services.procurement_service import ProcurementError, ProcurementService
from app.services.rbac_service import BUILTIN_ROLE_BLUEPRINTS, RbacService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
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
    app.include_router(approvals.router, prefix="/api/v1/approvals")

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
    org_a = Organization(id="org-58ba-a", name="Org A", slug="org-58ba-a")
    org_b = Organization(id="org-58ba-b", name="Org B", slug="org-58ba-b")
    biz_a = Business(id="biz-58ba-a", organization_id=org_a.id, name="Ops A", currency="AED")
    biz_b = Business(id="biz-58ba-b", organization_id=org_b.id, name="Ops B", currency="AED")

    owner = UserIdentity(id="u58ba-owner", email="owner@58ba.test", full_name="Owner", password_hash="x", is_active=True)
    maker = UserIdentity(id="u58ba-maker", email="maker@58ba.test", full_name="Maker", password_hash="x", is_active=True)
    checker = UserIdentity(id="u58ba-checker", email="checker@58ba.test", full_name="Checker", password_hash="x", is_active=True)
    denied = UserIdentity(id="u58ba-denied", email="denied@58ba.test", full_name="Denied", password_hash="x", is_active=True)
    inv_ops = UserIdentity(id="u58ba-inv", email="inv@58ba.test", full_name="Inv Ops", password_hash="x", is_active=True)
    inactive = UserIdentity(id="u58ba-inactive", email="inactive@58ba.test", full_name="Inactive", password_hash="x", is_active=False)
    outsider = UserIdentity(id="u58ba-outsider", email="outsider@58ba.test", full_name="Outsider", password_hash="x", is_active=True)

    db.add_all([org_a, org_b, biz_a, biz_b, owner, maker, checker, denied, inv_ops, inactive, outsider])
    db.flush()

    db.add_all([
        OrganizationMembership(organization_id=org_a.id, user_id=owner.id, role="owner"),
        OrganizationMembership(organization_id=org_a.id, user_id=maker.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=checker.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=denied.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=inv_ops.id, role="member"),
        OrganizationMembership(organization_id=org_a.id, user_id=inactive.id, role="member"),
        OrganizationMembership(organization_id=org_b.id, user_id=outsider.id, role="owner"),
    ])
    db.flush()

    bps = {bp["code"]: bp for bp in BUILTIN_ROLE_BLUEPRINTS}
    for code, users in [
        ("procurement_officer", [maker]),
        ("procurement_approver", [checker, denied]),
        ("inventory_officer", [inv_ops]),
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
        for u in users:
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
        target_user_id=denied.id,
        permission_code="approvals.approve",
        effect="DENY",
        reason="WP-58BA explicit DENY test",
    )

    sup = Supplier(
        id="sup-58ba-1",
        business_id=biz_a.id,
        supplier_code="SUP-58BA-1",
        supplier_name="Synthetic Vendor",
        payment_terms="NET_30",
        is_active=True,
    )
    db.add(sup)

    # Create & publish PURCHASE_ORDER workflow assigning checker explicitly via approver_user_ids
    wf = ApprovalEngineService.create_workflow(
        db,
        organization_id=org_a.id,
        business_id=biz_a.id,
        actor_id=owner.id,
        actor_role="owner",
        code="WF_TEST_PO_STD",
        name="Standard PO Approval",
        module="PROCUREMENT",
        entity_type="PURCHASE_ORDER",
        transaction_type="DEFAULT",
        description="WP-58BA PO approval workflow",
        version_data={
            "currency": "AED",
            "min_amount": "0",
            "sod_policy": "STRICT_DUAL_CONTROL",
            "allow_return_for_correction": True,
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PO_REVIEW",
                    "name": "PO Review",
                    "mode": "SEQUENTIAL",
                    "required_approvals": 1,
                    "approver_roles": ["admin", "owner"],
                    "approver_user_ids": [checker.id],
                    "due_hours": 24,
                }
            ],
        },
        publish_immediately=True,
    )
    db.commit()

    return {
        "org_a": org_a.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "sup_id": sup.id,
        "wf_id": wf.id,
        "owner": owner,
        "maker": maker,
        "checker": checker,
        "denied": denied,
        "inv_ops": inv_ops,
        "inactive": inactive,
        "outsider": outsider,
    }


def _make_po(db: Session, env: dict[str, Any], po_id: str, po_num: str, *, expected_date: date | None = date(2027, 1, 10)) -> PurchaseOrder:
    po = PurchaseOrder(
        id=po_id,
        business_id=env["biz_a"],
        supplier_id=env["sup_id"],
        po_number=po_num,
        order_date=date(2026, 12, 31),
        expected_date=expected_date,
        currency="AED",
        status="DRAFT",
        subtotal=Decimal("200.0000"),
        tax_amount=Decimal("0.0000"),
        total_amount=Decimal("200.0000"),
        created_by=env["maker"].id,
    )
    db.add(po)
    db.flush()
    db.add(
        ProcurementPoLink(
            organization_id=env["org_a"],
            business_id=env["biz_a"],
            purchase_order_id=po.id,
            workflow_status=PoWorkflowStatus.DRAFT.value,
            current_version_number=1,
        )
    )
    db.commit()
    return po


def test_po_workflow_rejects_inactive_and_cross_tenant_approvers(db: Session, env: dict[str, Any]) -> None:
    with pytest.raises(ApprovalError):
        ApprovalEngineService.add_workflow_version(
            db,
            business_id=env["biz_a"],
            workflow_id=env["wf_id"],
            actor_id=env["owner"].id,
            actor_role="owner",
            version_data={
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "PO_REVIEW",
                        "name": "PO Review",
                        "approver_roles": ["owner"],
                        "approver_user_ids": [env["inactive"].id],
                    }
                ]
            },
        )
    with pytest.raises(ApprovalError):
        ApprovalEngineService.add_workflow_version(
            db,
            business_id=env["biz_a"],
            workflow_id=env["wf_id"],
            actor_id=env["owner"].id,
            actor_role="owner",
            version_data={
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "PO_REVIEW",
                        "name": "PO Review",
                        "approver_roles": ["owner"],
                        "approver_user_ids": [env["outsider"].id],
                    }
                ]
            },
        )


def test_po_full_approval_lifecycle_and_security(client: TestClient, db: Session, env: dict[str, Any]) -> None:
    po = _make_po(db, env, "po-58ba-1", "PO-58BA-01")
    biz = env["biz_a"]

    # 1. Maker submits DRAFT PO -> auto-creates exactly 1 PENDING ApprovalInstance
    r_sub = client.post(
        f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/submit",
        headers=_headers(env["maker"].id, env["maker"].email),
    )
    assert r_sub.status_code == 200, r_sub.text
    assert r_sub.json()["workflow_status"] == "PENDING_APPROVAL"

    apvs = db.execute(
        select(ApprovalInstance).where(
            ApprovalInstance.business_id == biz,
            ApprovalInstance.entity_type == "PURCHASE_ORDER",
            ApprovalInstance.entity_id == po.id,
        )
    ).scalars().all()
    assert len(apvs) == 1
    assert apvs[0].status == "PENDING"
    apv_id = apvs[0].id

    # 2. Cannot issue or receive before approval
    r_iss_early = client.post(
        f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/issue",
        headers=_headers(env["maker"].id, env["maker"].email),
    )
    assert r_iss_early.status_code == 400
    r_grn_early = client.post(
        f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/goods-receipts",
        json={"grn_number": "GRN-EARLY", "receipt_date": "2026-12-31", "sync_inventory": False, "lines": [{"po_line_id": "x", "quantity_received": "1"}]},
        headers=_headers(env["inv_ops"].id, env["inv_ops"].email),
    )
    assert r_grn_early.status_code == 400

    # 3. Maker self-approval blocked (403); explicit DENY blocked (403); inv-ops blocked (403)
    for key in ("maker", "denied", "inv_ops"):
        u = env[key]
        r_bad = client.post(
            f"/api/v1/approvals/{biz}/instances/{apv_id}/approve",
            json={"comment": "unauthorized"},
            headers=_headers(u.id, u.email),
        )
        assert r_bad.status_code == 403, f"Expected 403 for {key}, got {r_bad.status_code}"

    # 4. Authorized checker approves via universal engine -> PO moves to APPROVED (NOT auto-issued!)
    r_app = client.post(
        f"/api/v1/approvals/{biz}/instances/{apv_id}/approve",
        json={"comment": "WP-58BA checker approval"},
        headers=_headers(env["checker"].id, env["checker"].email),
    )
    assert r_app.status_code == 200, r_app.text
    link = db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po.id)).scalar_one()
    db.refresh(link)
    assert link.workflow_status == PoWorkflowStatus.APPROVED.value
    assert link.issued_at is None  # Never auto-issued!

    # 5. Immutable decision history has SUBMIT + APPROVE + COMPLETE
    actions = [
        d.action
        for d in db.execute(
            select(ApprovalDecision).where(ApprovalDecision.instance_id == apv_id).order_by(ApprovalDecision.decided_at)
        ).scalars().all()
    ]
    assert actions == ["SUBMIT", "APPROVE", "COMPLETE"]

    # 6. Duplicate decision blocked (400/409)
    r_dup = client.post(
        f"/api/v1/approvals/{biz}/instances/{apv_id}/approve",
        json={"comment": "dup"},
        headers=_headers(env["checker"].id, env["checker"].email),
    )
    assert r_dup.status_code in (400, 409)

    # 7. Checker / inv-ops cannot issue; maker issues APPROVED PO -> ISSUED
    for key in ("checker", "inv_ops"):
        u = env[key]
        assert client.post(f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/issue", headers=_headers(u.id, u.email)).status_code == 403

    r_iss = client.post(
        f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/issue",
        headers=_headers(env["maker"].id, env["maker"].email),
    )
    assert r_iss.status_code == 200
    assert r_iss.json()["workflow_status"] == "ISSUED"


def test_po_return_to_draft_and_reversed_date_issue_guard(client: TestClient, db: Session, env: dict[str, Any]) -> None:
    biz = env["biz_a"]
    po = _make_po(db, env, "po-58ba-ret", "PO-58BA-RET")

    assert client.post(f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/submit", headers=_headers(env["maker"].id, env["maker"].email)).status_code == 200
    r_ret = client.post(
        f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/return",
        json={"reason": "Fix delivery date"},
        headers=_headers(env["checker"].id, env["checker"].email),
    )
    assert r_ret.status_code == 200
    assert r_ret.json()["workflow_status"] == "DRAFT"

    # Reversed-date PO cannot be issued even if APPROVED
    po_bad = _make_po(db, env, "po-58ba-baddate", "PO-58BA-BADDATE", expected_date=date(2026, 12, 30))
    link = db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po_bad.id)).scalar_one()
    link.workflow_status = PoWorkflowStatus.APPROVED.value
    db.commit()
    with pytest.raises(ProcurementError, match="expected_date is earlier than order_date"):
        ProcurementService.po_action(
            db, business_id=biz, po_id=po_bad.id, action="issue",
            actor_id=env["maker"].id, actor_role="member",
        )


def test_receiving_requires_issued_or_partially_received_status(client: TestClient, db: Session, env: dict[str, Any]) -> None:
    """WP-58BC: DRAFT, PENDING_APPROVAL, and APPROVED (unissued) POs must reject GRN creation."""
    from app.models.finance.commercial import GoodsReceiptNote
    from app.models.finance.inventory_movement import InventoryMovement

    biz = env["biz_a"]
    po = _make_po(db, env, "po-58bc-gate", "PO-58BC-GATE")
    link = db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po.id)).scalar_one()
    grn_payload = {
        "grn_number": "GRN-58BC-TEST",
        "receipt_date": "2026-12-31",
        "warehouse_location": "Main Warehouse",
        "sync_inventory": False,
        "lines": [{"po_line_id": "missing-line", "quantity_received": "1"}],
    }

    for blocked_status in (
        PoWorkflowStatus.DRAFT.value,
        PoWorkflowStatus.PENDING_APPROVAL.value,
        PoWorkflowStatus.APPROVED.value,
    ):
        link.workflow_status = blocked_status
        db.commit()
        r = client.post(
            f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/goods-receipts",
            json=grn_payload,
            headers=_headers(env["inv_ops"].id, env["inv_ops"].email),
        )
        assert r.status_code == 400, f"Expected 400 for {blocked_status}, got {r.status_code}: {r.text}"
        assert f"'{blocked_status}'" in r.json()["detail"]

    # Zero GRNs or inventory movements created by blocked attempts
    assert db.execute(select(GoodsReceiptNote).where(GoodsReceiptNote.purchase_order_id == po.id)).scalars().all() == []
    assert db.execute(select(InventoryMovement).where(InventoryMovement.business_id == biz)).scalars().all() == []

    # ISSUED and PARTIALLY_RECEIVED pass the workflow_status gate (hit line validation instead)
    for eligible_status in (PoWorkflowStatus.ISSUED.value, PoWorkflowStatus.PARTIALLY_RECEIVED.value):
        link.workflow_status = eligible_status
        db.commit()
        r_ok = client.post(
            f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/goods-receipts",
            json=grn_payload,
            headers=_headers(env["inv_ops"].id, env["inv_ops"].email),
        )
        assert r_ok.status_code == 400
        assert "Cannot receive goods for PO in" not in r_ok.json()["detail"]

    # Unauthorized roles and cross-tenant remain blocked even when PO is ISSUED
    link.workflow_status = PoWorkflowStatus.ISSUED.value
    db.commit()
    for key in ("maker", "checker"):
        u = env[key]
        assert client.post(
            f"/api/v1/procurement/{biz}/purchase-orders/{po.id}/goods-receipts",
            json=grn_payload,
            headers=_headers(u.id, u.email),
        ).status_code == 403
    assert client.post(
        f"/api/v1/procurement/{env['biz_b']}/purchase-orders/{po.id}/goods-receipts",
        json=grn_payload,
        headers=_headers(env["inv_ops"].id, env["inv_ops"].email),
    ).status_code in (403, 404)

