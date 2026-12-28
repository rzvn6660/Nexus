"""WP-58N: Focused regression tests for NEPO operational blockers.

Covers:
1. Blocker 1 — PR submit creates a PENDING ApprovalInstance when an active
   PURCHASE_REQUEST workflow matches (never auto-approves, no duplicates,
   tenant-isolated, backward-compatible when no workflow is configured).
2. Blocker 2 — POST /api/v1/inventory/{business_id}/products creates a
   tenant-scoped catalog product with zero stock movements, preserves
   UNKNOWN_COST when unit_cost is omitted, rejects duplicates (409), invalid
   inputs (400), Viewer role (403), and cross-tenant requests (403).
3. Blocker 3 — CRM prospect qualification (PROSPECT -> ACTIVE) via PATCH
   /api/v1/crm/{business_id}/customers/{id} preserves opportunities, audits
   CRM_CUSTOMER_UPDATED, and enforces tenant isolation.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from app.api.v1.endpoints import approvals, crm, inventory_ops, procurement
from app.core.database import get_db, get_db_session
from app.models.approvals import ApprovalInstance
from app.models.base import Base
from app.models.crm import CrmCustomer, CrmOpportunity
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.inventory_movement import InventoryMovement
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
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
    app.include_router(approvals.router, prefix="/api/v1/approvals")
    app.include_router(crm.router, prefix="/api/v1/crm")
    app.include_router(inventory_ops.router, prefix="/api/v1/inventory")
    app.include_router(procurement.router, prefix="/api/v1/procurement")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


def _headers(user_id: str, email: str) -> dict[str, str]:
    tok = AuthService.create_access_token(user_id=user_id, email=email)
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(scope="module")
def seed(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org-58n-a", name="NEPO Synthetic A", slug="nepo-58n-a")
    org_b = Organization(id="org-58n-b", name="Other Tenant B", slug="other-58n-b")
    biz_a = Business(id="biz-58n-a", organization_id=org_a.id, name="NEPO Ops A", currency="AED")
    biz_b = Business(id="biz-58n-b", organization_id=org_b.id, name="Other Ops B", currency="USD")
    owner_a = UserIdentity(
        id="usr-58n-owner-a",
        email="owner-a@58n.test",
        full_name="Owner A",
        password_hash="x",
        is_active=True,
    )
    viewer_a = UserIdentity(
        id="usr-58n-viewer-a",
        email="viewer-a@58n.test",
        full_name="Viewer A",
        password_hash="x",
        is_active=True,
    )
    owner_b = UserIdentity(
        id="usr-58n-owner-b",
        email="owner-b@58n.test",
        full_name="Owner B",
        password_hash="x",
        is_active=True,
    )
    db.add_all([org_a, org_b, biz_a, biz_b, owner_a, viewer_a, owner_b])
    db.flush()
    db.add_all(
        [
            OrganizationMembership(organization_id=org_a.id, user_id=owner_a.id, role="owner"),
            OrganizationMembership(organization_id=org_a.id, user_id=viewer_a.id, role="viewer"),
            OrganizationMembership(organization_id=org_b.id, user_id=owner_b.id, role="owner"),
        ]
    )
    db.commit()
    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "h_owner_a": _headers(owner_a.id, owner_a.email),
        "h_viewer_a": _headers(viewer_a.id, viewer_a.email),
        "h_owner_b": _headers(owner_b.id, owner_b.email),
        "owner_a_id": owner_a.id,
        "owner_b_id": owner_b.id,
    }


def _create_pr(client: TestClient, biz_id: str, headers: dict[str, str], req_num: str) -> dict[str, Any]:
    resp = client.post(
        f"/api/v1/procurement/{biz_id}/purchase-requests",
        headers=headers,
        json={
            "request_number": req_num,
            "department": "Operations",
            "request_date": datetime.now(UTC).date().isoformat(),
            "required_by_date": datetime.now(UTC).date().isoformat(),
            "business_justification": f"WP-58N test {req_num}",
            "currency": "AED",
            "lines": [
                {
                    "description": "Synthetic item",
                    "quantity": "2",
                    "unit_of_measure": "EA",
                    "estimated_unit_cost": "1000.00",
                }
            ],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_blocker1_pr_submit_without_workflow_is_backward_compatible(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    pr = _create_pr(client, seed["biz_a"], seed["h_owner_a"], "PR-58N-NOWF")
    sub = client.post(
        f"/api/v1/procurement/{seed['biz_a']}/purchase-requests/{pr['id']}/submit",
        headers=seed["h_owner_a"],
    )
    assert sub.status_code == 200, sub.text
    assert sub.json()["status"] == "SUBMITTED"
    insts = (
        db.execute(
            select(ApprovalInstance).where(
                ApprovalInstance.business_id == seed["biz_a"],
                ApprovalInstance.entity_type == "PURCHASE_REQUEST",
                ApprovalInstance.entity_id == pr["id"],
            )
        )
        .scalars()
        .all()
    )
    assert insts == []


def test_blocker1_pr_submit_with_active_workflow_creates_single_pending_instance(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    r_wf = client.post(
        f"/api/v1/approvals/{seed['biz_a']}/workflows",
        headers=seed["h_owner_a"],
        json={
            "name": "PR Approval Workflow",
            "code": "WF-PR-58N",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "transaction_type": "DEFAULT",
            "version": {
                "currency": "AED",
                "min_amount": "0",
                "allow_cancellation": True,
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "REV",
                        "name": "Finance Review",
                        "mode": "SEQUENTIAL",
                        "required_approvals": 1,
                        "approver_roles": ["admin"],
                        "due_hours": 48,
                        "require_comment_on_reject": True,
                    }
                ],
            },
        },
    )
    assert r_wf.status_code == 201, r_wf.text
    wf_data = r_wf.json()
    pub = client.post(
        f"/api/v1/approvals/{seed['biz_a']}/workflows/{wf_data['id']}/versions/{wf_data['versions'][0]['id']}/publish",
        headers=seed["h_owner_a"],
    )
    assert pub.status_code == 200, pub.text
    wf_id = wf_data["id"]

    # Tenant B PR must NOT trigger Tenant A's workflow
    pr_b = _create_pr(client, seed["biz_b"], seed["h_owner_b"], "PR-58N-TENANTB")
    sub_b = client.post(
        f"/api/v1/procurement/{seed['biz_b']}/purchase-requests/{pr_b['id']}/submit",
        headers=seed["h_owner_b"],
    )
    assert sub_b.status_code == 200, sub_b.text
    assert (
        db.execute(
            select(ApprovalInstance).where(
                ApprovalInstance.entity_type == "PURCHASE_REQUEST",
                ApprovalInstance.entity_id == pr_b["id"],
            )
        )
        .scalars()
        .all()
        == []
    )

    # Tenant A PR MUST create exactly 1 PENDING ApprovalInstance and never auto-approve
    pr_a = _create_pr(client, seed["biz_a"], seed["h_owner_a"], "PR-58N-WF")
    sub_a = client.post(
        f"/api/v1/procurement/{seed['biz_a']}/purchase-requests/{pr_a['id']}/submit",
        headers=seed["h_owner_a"],
    )
    assert sub_a.status_code == 200, sub_a.text
    assert sub_a.json()["status"] == "SUBMITTED"

    insts = (
        db.execute(
            select(ApprovalInstance).where(
                ApprovalInstance.business_id == seed["biz_a"],
                ApprovalInstance.entity_type == "PURCHASE_REQUEST",
                ApprovalInstance.entity_id == pr_a["id"],
            )
        )
        .scalars()
        .all()
    )
    assert len(insts) == 1
    assert insts[0].status == "PENDING"
    assert insts[0].workflow_id == wf_id

    # Duplicate approval instance submission must return 409 Conflict
    dup_apv = client.post(
        f"/api/v1/approvals/{seed['biz_a']}/instances",
        headers=seed["h_owner_a"],
        json={"use_source_record": True, "entity_type": "PURCHASE_REQUEST", "entity_id": pr_a["id"]},
    )
    assert dup_apv.status_code == 409, dup_apv.text

    audit = (
        db.execute(
            select(FinancialAuditEvent).where(
                FinancialAuditEvent.business_id == seed["biz_a"],
                FinancialAuditEvent.event_category == "PR_SUBMIT",
                FinancialAuditEvent.target_id == pr_a["id"],
            )
        )
        .scalars()
        .all()
    )
    assert len(audit) == 1
    assert audit[0].change_summary["approval_instance_id"] == insts[0].id


def test_blocker2_inventory_create_product_validation_rbac_and_zero_stock(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    url = f"/api/v1/inventory/{seed['biz_a']}/products"

    # Viewer denied
    r_viewer = client.post(
        url,
        headers=seed["h_viewer_a"],
        json={"sku": "NEPO-SKU-V", "name": "Viewer Item", "category": "Tools"},
    )
    assert r_viewer.status_code == 403

    # Cross-tenant denied
    r_cross = client.post(
        url,
        headers=seed["h_owner_b"],
        json={"sku": "NEPO-SKU-X", "name": "Cross Item", "category": "Tools"},
    )
    assert r_cross.status_code == 403

    # Validation errors
    assert (
        client.post(url, headers=seed["h_owner_a"], json={"sku": "", "name": "X", "category": "C"}).status_code
        == 400
    )
    assert (
        client.post(
            url,
            headers=seed["h_owner_a"],
            json={"sku": "NEPO-SKU-NEG", "name": "Neg", "category": "C", "unit_cost": "-1"},
        ).status_code
        == 400
    )

    # Valid creation with omitted unit_cost -> UNKNOWN_COST and zero movements
    r_ok = client.post(
        url,
        headers=seed["h_owner_a"],
        json={
            "sku": "NEPO-SKU-58N",
            "name": "Synthetic Fit-Out Panel",
            "category": "Materials",
            "selling_price": "250.00",
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    body = r_ok.json()
    assert body["sku"] == "NEPO-SKU-58N"
    assert body["unit_cost"] is None
    assert body["cost_status"] == "UNKNOWN_COST"

    # Duplicate SKU -> 409
    r_dup = client.post(
        url,
        headers=seed["h_owner_a"],
        json={"sku": "NEPO-SKU-58N", "name": "Dup", "category": "Materials"},
    )
    assert r_dup.status_code == 409

    # Zero stock movements created
    movs = (
        db.execute(select(InventoryMovement).where(InventoryMovement.product_id == body["id"]))
        .scalars()
        .all()
    )
    assert movs == []

    # Tenant isolation on product listing
    list_a = client.get(url, headers=seed["h_owner_a"])
    list_b = client.get(f"/api/v1/inventory/{seed['biz_b']}/products", headers=seed["h_owner_b"])
    assert list_a.status_code == 200
    assert list_b.status_code == 200
    assert any(p["sku"] == "NEPO-SKU-58N" for p in list_a.json())
    assert all(p["sku"] != "NEPO-SKU-58N" for p in list_b.json())
    assert db.get(Product, body["id"]).business_id == seed["biz_a"]

    # WP-58O: Same SKU allowed in Tenant B, still rejected (409) as duplicate in Tenant A
    r_same_sku_b = client.post(
        f"/api/v1/inventory/{seed['biz_b']}/products",
        headers=seed["h_owner_b"],
        json={
            "sku": "NEPO-SKU-58N",
            "name": "Tenant B Item Same SKU",
            "category": "Materials",
            "selling_price": "199.00",
        },
    )
    assert r_same_sku_b.status_code == 201, r_same_sku_b.text
    assert r_same_sku_b.json()["id"] != body["id"]
    list_b2 = client.get(f"/api/v1/inventory/{seed['biz_b']}/products", headers=seed["h_owner_b"])
    assert any(p["sku"] == "NEPO-SKU-58N" and p["name"] == "Tenant B Item Same SKU" for p in list_b2.json())
    assert all(p["name"] != "Tenant B Item Same SKU" for p in list_a.json())


def test_blocker3_crm_prospect_qualification_preserves_opportunity_and_isolates_tenant(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    c_resp = client.post(
        f"/api/v1/crm/{seed['biz_a']}/customers",
        headers=seed["h_owner_a"],
        json={
            "customer_code": "CUST-58N-01",
            "legal_name": "Synthetic Prospect LLC",
            "currency": "AED",
        },
    )
    assert c_resp.status_code == 201, c_resp.text
    cust = c_resp.json()
    assert cust["lifecycle_status"] == "PROSPECT"

    opp_resp = client.post(
        f"/api/v1/crm/{seed['biz_a']}/opportunities",
        headers=seed["h_owner_a"],
        json={
            "opportunity_code": "OPP-58N-01",
            "title": "Fit-Out Deal",
            "customer_id": cust["id"],
            "expected_value": "45000.00",
            "currency": "AED",
            "probability_pct": "40",
            "expected_close_date": datetime.now(UTC).date().isoformat(),
        },
    )
    assert opp_resp.status_code == 201, opp_resp.text

    # Cross-tenant qualification denied
    r_cross = client.patch(
        f"/api/v1/crm/{seed['biz_a']}/customers/{cust['id']}",
        headers=seed["h_owner_b"],
        json={"lifecycle_status": "ACTIVE"},
    )
    assert r_cross.status_code == 403

    # Authorized qualification succeeds
    r_qual = client.patch(
        f"/api/v1/crm/{seed['biz_a']}/customers/{cust['id']}",
        headers=seed["h_owner_a"],
        json={"lifecycle_status": "ACTIVE"},
    )
    assert r_qual.status_code == 200, r_qual.text
    assert r_qual.json()["lifecycle_status"] == "ACTIVE"

    # Existing customer & opportunity preserved
    assert db.get(CrmCustomer, cust["id"]).lifecycle_status == "ACTIVE"
    assert db.get(CrmOpportunity, opp_resp.json()["id"]).customer_id == cust["id"]
    audit = (
        db.execute(
            select(FinancialAuditEvent).where(
                FinancialAuditEvent.business_id == seed["biz_a"],
                FinancialAuditEvent.event_category == "CRM_CUSTOMER_UPDATED",
                FinancialAuditEvent.target_id == cust["id"],
            )
        )
        .scalars()
        .all()
    )
    assert len(audit) == 1
