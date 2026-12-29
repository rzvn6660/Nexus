"""WP-58AD: Regression tests for approver_user_ids org-membership guard and workflow versioning."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from app.api.v1.endpoints import approvals, procurement
from app.core.database import get_db, get_db_session
from app.models.approvals import ApprovalInstance, ApprovalWorkflowVersion
from app.models.base import Base
from app.models.rbac import IamPermissionAuditEvent
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.rbac_service import RbacService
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
def seed(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org-58ad-a", name="Org A", slug="org-58ad-a")
    org_b = Organization(id="org-58ad-b", name="Org B", slug="org-58ad-b")
    biz_a = Business(id="biz-58ad-a", organization_id=org_a.id, name="Biz A", currency="AED")
    owner_a = UserIdentity(id="u58ad-owner-a", email="oa@58ad.test", full_name="Owner A", password_hash="x", is_active=True)
    admin_a = UserIdentity(id="u58ad-admin-a", email="aa@58ad.test", full_name="Admin A", password_hash="x", is_active=True)
    maker_a = UserIdentity(id="u58ad-maker-a", email="mk@58ad.test", full_name="Maker A", password_hash="x", is_active=True)
    checker_a = UserIdentity(id="u58ad-check-a", email="ck@58ad.test", full_name="Checker A", password_hash="x", is_active=True)
    inactive_a = UserIdentity(id="u58ai-inactive-a", email="ia@58ad.test", full_name="Inactive A", password_hash="x", is_active=False)
    other_b = UserIdentity(id="u58ad-other-b", email="ob@58ad.test", full_name="Other B", password_hash="x", is_active=True)
    db.add_all([org_a, org_b, biz_a, owner_a, admin_a, maker_a, checker_a, inactive_a, other_b])
    db.flush()
    db.add_all(
        [
            OrganizationMembership(organization_id=org_a.id, user_id=owner_a.id, role="owner"),
            OrganizationMembership(organization_id=org_a.id, user_id=admin_a.id, role="admin"),
            OrganizationMembership(organization_id=org_a.id, user_id=maker_a.id, role="member"),
            OrganizationMembership(organization_id=org_a.id, user_id=checker_a.id, role="member"),
            OrganizationMembership(organization_id=org_a.id, user_id=inactive_a.id, role="member"),
            OrganizationMembership(organization_id=org_b.id, user_id=other_b.id, role="owner"),
        ]
    )
    db.flush()
    rt_checker = RbacService.create_role_template(
        db,
        organization_id=org_a.id,
        actor_id=owner_a.id,
        actor_role="owner",
        code="proc_checker_58ad",
        name="Procurement Checker",
        description="Scoped checker",
        permissions=["procurement.requests.read", "approvals.read", "approvals.approve", "approvals.reject"],
    )
    RbacService.assign_role(
        db,
        organization_id=org_a.id,
        actor_id=owner_a.id,
        actor_role="owner",
        target_user_id=checker_a.id,
        role_template_id=rt_checker.id,
    )
    db.commit()
    return {
        "org_a": org_a.id,
        "biz_a": biz_a.id,
        "u_owner": owner_a.id,
        "u_admin": admin_a.id,
        "u_checker": checker_a.id,
        "u_inactive": inactive_a.id,
        "u_other_b": other_b.id,
        "h_owner": _headers(owner_a.id, owner_a.email),
        "h_admin": _headers(admin_a.id, admin_a.email),
        "h_maker": _headers(maker_a.id, maker_a.email),
        "h_checker": _headers(checker_a.id, checker_a.email),
    }


def test_approver_user_ids_rejects_cross_tenant_and_non_members(
    client: TestClient, seed: dict[str, Any]
) -> None:
    b = seed["biz_a"]
    # Cross-tenant user rejected (400)
    r_xt = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_XT_BAD",
            "name": "Cross Tenant",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "version": {
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "REV",
                        "name": "Review",
                        "approver_roles": [],
                        "approver_user_ids": [seed["u_other_b"]],
                    }
                ]
            },
        },
    )
    assert r_xt.status_code == 400, r_xt.text

    # Non-existent user rejected (400)
    r_ne = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_NE_BAD",
            "name": "Nonexistent",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "version": {
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "REV",
                        "name": "Review",
                        "approver_roles": [],
                        "approver_user_ids": ["nonexistent-user-id"],
                    }
                ]
            },
        },
    )
    assert r_ne.status_code == 400, r_ne.text

    # Inactive org member rejected in approver_user_ids (400)
    r_ia_apv = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_IA_APV_BAD",
            "name": "Inactive Approver",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "version": {
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "REV",
                        "name": "Review",
                        "approver_roles": [],
                        "approver_user_ids": [seed["u_inactive"]],
                    }
                ]
            },
        },
    )
    assert r_ia_apv.status_code == 400, r_ia_apv.text
    assert "inactive" in r_ia_apv.json()["detail"].lower()

    # Inactive org member rejected in escalation_user_id (400)
    r_ia_esc = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_IA_ESC_BAD",
            "name": "Inactive Escalation",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "version": {
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "REV",
                        "name": "Review",
                        "approver_roles": ["owner"],
                        "escalation_user_id": seed["u_inactive"],
                    }
                ]
            },
        },
    )
    assert r_ia_esc.status_code == 400, r_ia_esc.text
    assert "inactive" in r_ia_esc.json()["detail"].lower()


def test_v2_publish_preserves_v1_pending_and_allows_non_admin_checker(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    b = seed["biz_a"]
    today = datetime.now(UTC).date().isoformat()

    # Create & publish v1 (owner only)
    r_wf = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_58AD_VER",
            "name": "Versioned PR WF",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "publish_immediately": True,
            "version": {
                "currency": "AED",
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "FIN_REVIEW",
                        "name": "Finance Review",
                        "approver_roles": ["owner"],
                        "approver_user_ids": [],
                    }
                ],
            },
        },
    )
    assert r_wf.status_code == 201, r_wf.text
    wf = r_wf.json()
    v1_id = wf["versions"][0]["id"]

    # Create pending PR on v1 (owner submits -> pinned to v1)
    pr1 = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        headers=seed["h_owner"],
        json={
            "request_number": "PR-58AD-V1",
            "department": "Ops",
            "request_date": today,
            "required_by_date": today,
            "business_justification": "Pinned v1 check",
            "currency": "AED",
            "lines": [{"description": "Item", "quantity": "1", "estimated_unit_cost": "100.00"}],
        },
    )
    assert pr1.status_code == 201, pr1.text
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr1.json()['id']}/submit", headers=seed["h_owner"]).status_code == 200
    inst_v1 = db.execute(
        select(ApprovalInstance).where(
            ApprovalInstance.business_id == b,
            ApprovalInstance.entity_id == pr1.json()["id"],
        )
    ).scalar_one()
    assert inst_v1.workflow_version_id == v1_id

    # Admin without iam.roles.manage CANNOT add workflow version (403)
    assert (
        client.post(
            f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
            headers=seed["h_admin"],
            json={"stages": [{"stage_order": 1, "stage_key": "REV", "name": "R", "approver_roles": ["owner"]}]},
        ).status_code
        == 403
    )

    # Owner adds DRAFT v2 authorizing dedicated member-based checker via approver_user_ids
    r_v2 = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "currency": "AED",
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "FIN_REVIEW",
                    "name": "Finance Review",
                    "approver_roles": ["owner"],
                    "approver_user_ids": [seed["u_checker"]],
                }
            ],
        },
    )
    assert r_v2.status_code == 201, r_v2.text
    v2 = r_v2.json()
    assert v2["status"] == "DRAFT"
    assert v2["version_number"] == 2
    assert db.get(ApprovalWorkflowVersion, v1_id).status == "ACTIVE"

    # Publish v2 -> v1 becomes RETIRED, PR-58AD-V1 remains pinned to v1
    r_pub = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions/{v2['id']}/publish",
        headers=seed["h_owner"],
    )
    assert r_pub.status_code == 200, r_pub.text
    db.expire_all()
    assert db.get(ApprovalWorkflowVersion, v1_id).status == "RETIRED"
    assert db.get(ApprovalWorkflowVersion, v2["id"]).status == "ACTIVE"
    assert db.get(ApprovalInstance, inst_v1.id).workflow_version_id == v1_id

    # New PR routes to v2; non-admin member checker approves cleanly (200)
    pr2 = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        headers=seed["h_owner"],
        json={
            "request_number": "PR-58AD-V2",
            "department": "Ops",
            "request_date": today,
            "required_by_date": today,
            "business_justification": "Routed v2 check",
            "currency": "AED",
            "lines": [{"description": "Item", "quantity": "1", "estimated_unit_cost": "200.00"}],
        },
    )
    assert pr2.status_code == 201, pr2.text
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr2.json()['id']}/submit", headers=seed["h_owner"]).status_code == 200
    inst_v2 = db.execute(
        select(ApprovalInstance).where(
            ApprovalInstance.business_id == b,
            ApprovalInstance.entity_id == pr2.json()["id"],
        )
    ).scalar_one()
    assert inst_v2.workflow_version_id == v2["id"]

    # Self-approval by maker (owner) denied (403); dedicated non-admin checker succeeds (200)
    assert (
        client.post(
            f"/api/v1/approvals/{b}/instances/{inst_v2.id}/approve",
            headers=seed["h_owner"],
            json={"comment": "Self approve attempt"},
        ).status_code
        == 403
    )
    r_chk = client.post(
        f"/api/v1/approvals/{b}/instances/{inst_v2.id}/approve",
        headers=seed["h_checker"],
        json={"comment": "Approved by dedicated member checker"},
    )
    assert r_chk.status_code == 200, r_chk.text
    assert r_chk.json()["status"] == "APPROVED"


def test_add_version_preserves_latest_config_and_does_not_copy_metadata(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    b = seed["biz_a"]
    today = datetime.now(UTC).date().isoformat()

    r_wf = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_58AF_PRESERVE",
            "name": "Preserved Config WF",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "publish_immediately": True,
            "version": {
                "effective_from": "2026-01-01",
                "effective_to": "2027-12-31",
                "min_amount": "500.00",
                "max_amount": "50000.00",
                "currency": "AED",
                "department_scope": "Procurement",
                "trigger_conditions_json": {"category": "CAPEX", "tier": 2},
                "sod_policy": "REQUESTER_NE_APPROVER",
                "require_evidence": True,
                "allow_self_approval_sole_prop": False,
                "allow_withdrawal": False,
                "allow_return_for_correction": True,
                "allow_cancellation": False,
                "escalation_hours": 36,
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "PROC_REV",
                        "name": "Procurement Review",
                        "mode": "PARALLEL",
                        "required_approvals": 1,
                        "approver_roles": ["owner"],
                        "approver_user_ids": [seed["u_checker"]],
                        "min_amount": "500.00",
                        "max_amount": "50000.00",
                        "due_hours": 12,
                        "escalation_role": "admin",
                        "escalation_user_id": seed["u_checker"],
                        "require_comment_on_reject": False,
                        "require_evidence": True,
                    }
                ],
            },
        },
    )
    assert r_wf.status_code == 201, r_wf.text
    wf = r_wf.json()
    v1 = wf["versions"][0]
    assert v1["trigger_conditions_json"] == {"category": "CAPEX", "tier": 2}
    assert v1["published_at"] is not None
    assert v1["published_by"] is not None

    # Pending PR pinned to v1 (department="Procurement", amount=1000 matches v1)
    pr1 = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        headers=seed["h_owner"],
        json={
            "request_number": "PR-58AF-V1",
            "department": "Procurement",
            "request_date": today,
            "required_by_date": today,
            "business_justification": "Pinned v1 preservation check",
            "currency": "AED",
            "lines": [{"description": "Server", "quantity": "1", "estimated_unit_cost": "1000.00"}],
        },
    )
    assert pr1.status_code == 201, pr1.text
    assert (
        client.post(
            f"/api/v1/procurement/{b}/purchase-requests/{pr1.json()['id']}/submit",
            headers=seed["h_owner"],
        ).status_code
        == 200
    )
    inst_v1 = db.execute(
        select(ApprovalInstance).where(
            ApprovalInstance.business_id == b,
            ApprovalInstance.entity_id == pr1.json()["id"],
        )
    ).scalar_one()
    assert inst_v1.workflow_version_id == v1["id"]

    # Add v2 omitting workflow-level settings -> must inherit all from v1, never copy immutable metadata
    r_v2 = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PROC_REV",
                    "name": "Procurement Review",
                    "mode": "PARALLEL",
                    "required_approvals": 1,
                    "approver_roles": ["owner"],
                    "approver_user_ids": [seed["u_checker"]],
                    "min_amount": "500.00",
                    "max_amount": "50000.00",
                    "due_hours": 12,
                    "escalation_role": "admin",
                    "escalation_user_id": seed["u_checker"],
                    "require_comment_on_reject": False,
                    "require_evidence": True,
                }
            ]
        },
    )
    assert r_v2.status_code == 201, r_v2.text
    v2 = r_v2.json()
    assert v2["id"] != v1["id"]
    assert v2["version_number"] == 2
    assert v2["status"] == "DRAFT"
    assert v2["published_by"] is None
    assert v2["published_at"] is None
    for key in (
        "effective_from",
        "effective_to",
        "min_amount",
        "max_amount",
        "currency",
        "department_scope",
        "trigger_conditions_json",
        "sod_policy",
        "require_evidence",
        "allow_self_approval_sole_prop",
        "allow_withdrawal",
        "allow_return_for_correction",
        "allow_cancellation",
        "escalation_hours",
    ):
        assert v2[key] == v1[key], f"Expected {key}={v1[key]!r}, got {v2[key]!r}"
    assert v2["stages"][0]["id"] != v1["stages"][0]["id"]

    # Add v3 overriding only department_scope=None and max_amount="75000.00" -> inherits remaining from v2
    r_v3 = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "department_scope": None,
            "max_amount": "75000.00",
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PROC_REV",
                    "name": "Procurement Review",
                    "approver_roles": ["owner"],
                    "approver_user_ids": [seed["u_checker"]],
                }
            ],
        },
    )
    assert r_v3.status_code == 201, r_v3.text
    v3 = r_v3.json()
    assert v3["version_number"] == 3
    assert v3["department_scope"] is None
    assert v3["max_amount"] == "75000.0000"
    assert v3["currency"] == "AED"
    assert v3["sod_policy"] == "REQUESTER_NE_APPROVER"
    assert v3["min_amount"] == "500.0000"
    assert v3["escalation_hours"] == 36
    assert v3["trigger_conditions_json"] == {"category": "CAPEX", "tier": 2}
    assert v3["allow_withdrawal"] is False
    assert v3["allow_cancellation"] is False
    assert v3["require_evidence"] is True

    # v1 and pending PR remain completely unchanged & pinned to v1
    db.expire_all()
    v1_db = db.get(ApprovalWorkflowVersion, v1["id"])
    assert v1_db.status == "ACTIVE"
    assert v1_db.department_scope == "Procurement"
    assert str(v1_db.max_amount) == "50000.0000"
    assert db.get(ApprovalInstance, inst_v1.id).workflow_version_id == v1["id"]

    # Cross-tenant escalation_user_id still rejected (400)
    r_bad_esc = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PROC_REV",
                    "name": "Procurement Review",
                    "approver_roles": ["owner"],
                    "escalation_user_id": seed["u_other_b"],
                }
            ]
        },
    )
    assert r_bad_esc.status_code == 400, r_bad_esc.text

    # Inactive org member rejected on add_workflow_version for both approver_user_ids & escalation_user_id (400)
    r_ia_v_apv = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PROC_REV",
                    "name": "Procurement Review",
                    "approver_roles": [],
                    "approver_user_ids": [seed["u_inactive"]],
                }
            ]
        },
    )
    assert r_ia_v_apv.status_code == 400, r_ia_v_apv.text

    r_ia_v_esc = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PROC_REV",
                    "name": "Procurement Review",
                    "approver_roles": ["owner"],
                    "escalation_user_id": seed["u_inactive"],
                }
            ]
        },
    )
    assert r_ia_v_esc.status_code == 400, r_ia_v_esc.text

    # Unknown user rejected on add_workflow_version (400)
    r_unk_v = client.post(
        f"/api/v1/approvals/{b}/workflows/{wf['id']}/versions",
        headers=seed["h_owner"],
        json={
            "stages": [
                {
                    "stage_order": 1,
                    "stage_key": "PROC_REV",
                    "name": "Procurement Review",
                    "approver_roles": [],
                    "approver_user_ids": ["unknown-user-58ai"],
                }
            ]
        },
    )
    assert r_unk_v.status_code == 400, r_unk_v.text


def test_explicit_deny_and_role_permissions_on_approve_reject_return(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    """WP-58AJ: approve/reject/return enforce granular RBAC; explicit DENY wins over role & blueprint grants."""
    b = seed["biz_a"]
    org_a = seed["org_a"]
    today = datetime.now(UTC).date().isoformat()

    # Dedicated workflow allowing admin role + checker member user ID
    r_wf = client.post(
        f"/api/v1/approvals/{b}/workflows",
        headers=seed["h_owner"],
        json={
            "code": "WF_58AJ_RBAC",
            "name": "RBAC Action Gate WF",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "publish_immediately": True,
            "version": {
                "currency": "AED",
                "department_scope": "SecurityTest",
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "SEC_REV",
                        "name": "Security Review",
                        "approver_roles": ["owner", "admin"],
                        "approver_user_ids": [seed["u_checker"]],
                    }
                ],
            },
        },
    )
    assert r_wf.status_code == 201, r_wf.text

    def _new_pending_pr(num: str) -> str:
        pr = client.post(
            f"/api/v1/procurement/{b}/purchase-requests",
            headers=seed["h_owner"],
            json={
                "request_number": num,
                "department": "SecurityTest",
                "request_date": today,
                "required_by_date": today,
                "business_justification": f"WP-58AJ {num}",
                "currency": "AED",
                "lines": [{"description": "Item", "quantity": "1", "estimated_unit_cost": "100.00"}],
            },
        )
        assert pr.status_code == 201, pr.text
        sub = client.post(
            f"/api/v1/procurement/{b}/purchase-requests/{pr.json()['id']}/submit",
            headers=seed["h_owner"],
        )
        assert sub.status_code == 200, sub.text
        return (
            db.execute(
                select(ApprovalInstance.id).where(
                    ApprovalInstance.business_id == b,
                    ApprovalInstance.entity_id == pr.json()["id"],
                )
            ).scalar_one()
        )

    # 1. Existing role-based approval (admin without blueprint) still succeeds (200)
    inst_role = _new_pending_pr("PR-58AJ-ROLE")
    r_adm_ok = client.post(
        f"/api/v1/approvals/{b}/instances/{inst_role}/approve",
        headers=seed["h_admin"],
        json={"comment": "Role-based admin approval"},
    )
    assert r_adm_ok.status_code == 200, r_adm_ok.text
    assert r_adm_ok.json()["status"] == "APPROVED"

    # 2. Unauthorized member (no blueprint) receives 403 on approve, reject, return
    inst_unauth = _new_pending_pr("PR-58AJ-UNAUTH")
    for act in ("approve", "reject", "return"):
        r_un = client.post(
            f"/api/v1/approvals/{b}/instances/{inst_unauth}/{act}",
            headers=seed["h_maker"],
            json={"comment": f"Unauthorized {act}"},
        )
        assert r_un.status_code == 403, f"Expected 403 on {act}, got {r_un.status_code}: {r_un.text}"

    # 3. Maker (owner) still cannot self-approve own request (403)
    assert (
        client.post(
            f"/api/v1/approvals/{b}/instances/{inst_unauth}/approve",
            headers=seed["h_owner"],
            json={"comment": "Self-approve blocked"},
        ).status_code
        == 403
    )

    # 4. Authorized member checker approves another user's request (200)
    r_chk_ok = client.post(
        f"/api/v1/approvals/{b}/instances/{inst_unauth}/approve",
        headers=seed["h_checker"],
        json={"comment": "Authorized checker approval"},
    )
    assert r_chk_ok.status_code == 200, r_chk_ok.text

    # 5. Explicit DENY approvals.approve overrides BOTH blueprint (checker) AND base role (admin)
    inst_deny = _new_pending_pr("PR-58AJ-DENY")
    ov_chk_apv = RbacService.set_permission_override(
        db,
        organization_id=org_a,
        actor_id=seed["u_owner"],
        actor_role="owner",
        target_user_id=seed["u_checker"],
        permission_code="approvals.approve",
        effect="DENY",
        reason="Test DENY approve on blueprint checker",
    )
    ov_adm_apv = RbacService.set_permission_override(
        db,
        organization_id=org_a,
        actor_id=seed["u_owner"],
        actor_role="owner",
        target_user_id=seed["u_admin"],
        permission_code="approvals.approve",
        effect="DENY",
        reason="Test DENY approve on admin base role",
    )
    ov_chk_rej = RbacService.set_permission_override(
        db,
        organization_id=org_a,
        actor_id=seed["u_owner"],
        actor_role="owner",
        target_user_id=seed["u_checker"],
        permission_code="approvals.reject",
        effect="DENY",
        reason="Test DENY reject/return on blueprint checker",
    )
    db.commit()
    try:
        # Both checker and admin blocked on /approve (403)
        for label, hdr in (("checker", seed["h_checker"]), ("admin", seed["h_admin"])):
            r_da = client.post(
                f"/api/v1/approvals/{b}/instances/{inst_deny}/approve",
                headers=hdr,
                json={"comment": "Blocked by DENY"},
            )
            assert r_da.status_code == 403, f"DENY approve failed for {label}: {r_da.status_code}"

        # Checker blocked on BOTH /reject AND /return (403)
        for act in ("reject", "return"):
            r_dr = client.post(
                f"/api/v1/approvals/{b}/instances/{inst_deny}/{act}",
                headers=seed["h_checker"],
                json={"comment": f"Blocked by DENY {act}"},
            )
            assert r_dr.status_code == 403, f"DENY {act} failed: {r_dr.status_code}"

        # Instance must remain PENDING and redacted PERMISSION_DENIED audit event recorded
        db.expire_all()
        assert db.get(ApprovalInstance, inst_deny).status == "PENDING"
        audits = (
            db.execute(
                select(IamPermissionAuditEvent).where(
                    IamPermissionAuditEvent.organization_id == org_a,
                    IamPermissionAuditEvent.event_type == "PERMISSION_DENIED",
                    IamPermissionAuditEvent.actor_id == seed["u_checker"],
                )
            )
            .scalars()
            .all()
        )
        assert any(a.permission_code == "approvals.approve" for a in audits)
        assert any(a.permission_code == "approvals.reject" for a in audits)
        # Redacted detail check: no comment payload leaked into audit detail_json
        for a in audits:
            assert "Blocked by DENY" not in str(a.detail_json or {})
    finally:
        for ov in (ov_chk_apv, ov_adm_apv, ov_chk_rej):
            db.delete(ov)
        db.commit()
