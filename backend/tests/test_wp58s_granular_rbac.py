"""WP-58S: Comprehensive tests for Granular RBAC & Separation of Duties."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from app.api.v1.endpoints import rbac
from app.core.auth import FinanceAuthContext, require_permission
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.rbac import IamPermissionAuditEvent
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.rbac_service import (
    ALL_PERMISSION_CODES,
    BUILTIN_ROLE_BLUEPRINTS,
    COARSE_ROLE_DEFAULTS,
    RbacForbiddenError,
    RbacService,
)
from fastapi import Depends, FastAPI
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
    app.include_router(rbac.router, prefix="/api/v1/rbac")

    # Test probe endpoints using centralized require_permission dependency
    @app.post("/probe/{business_id}/crm-create")
    def _probe_crm_create(
        business_id: str,
        ctx: FinanceAuthContext = Depends(require_permission("crm.customers.create")),
    ) -> dict[str, str]:
        return {"ok": "crm", "business_id": ctx.business.id}

    @app.post("/probe/{business_id}/hr-manage")
    def _probe_hr_manage(
        business_id: str,
        ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")),
    ) -> dict[str, str]:
        return {"ok": "hr", "business_id": ctx.business.id}

    @app.post("/probe/{business_id}/gl-post")
    def _probe_gl_post(
        business_id: str,
        ctx: FinanceAuthContext = Depends(require_permission("finance.journals.post")),
    ) -> dict[str, str]:
        return {"ok": "gl", "business_id": ctx.business.id}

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
    org_a = Organization(id="org-58s-a", name="Org A", slug="org-58s-a")
    org_b = Organization(id="org-58s-b", name="Org B", slug="org-58s-b")
    biz_a = Business(id="biz-58s-a", organization_id=org_a.id, name="Biz A", currency="AED")
    biz_b = Business(id="biz-58s-b", organization_id=org_b.id, name="Biz B", currency="USD")
    users = {
        "owner_a": UserIdentity(id="u58s-owner-a", email="oa@58s.test", full_name="Owner A", password_hash="x", is_active=True),
        "admin_a": UserIdentity(id="u58s-admin-a", email="aa@58s.test", full_name="Admin A", password_hash="x", is_active=True),
        "member_a": UserIdentity(id="u58s-mem-a", email="ma@58s.test", full_name="Member A", password_hash="x", is_active=True),
        "viewer_a": UserIdentity(id="u58s-view-a", email="va@58s.test", full_name="Viewer A", password_hash="x", is_active=True),
        "owner_b": UserIdentity(id="u58s-owner-b", email="ob@58s.test", full_name="Owner B", password_hash="x", is_active=True),
    }
    db.add_all([org_a, org_b, biz_a, biz_b, *users.values()])
    db.flush()
    db.add_all(
        [
            OrganizationMembership(organization_id=org_a.id, user_id=users["owner_a"].id, role="owner"),
            OrganizationMembership(organization_id=org_a.id, user_id=users["admin_a"].id, role="admin"),
            OrganizationMembership(organization_id=org_a.id, user_id=users["member_a"].id, role="member"),
            OrganizationMembership(organization_id=org_a.id, user_id=users["viewer_a"].id, role="viewer"),
            OrganizationMembership(organization_id=org_b.id, user_id=users["owner_b"].id, role="owner"),
        ]
    )
    db.commit()
    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "u": {k: v.id for k, v in users.items()},
        "h": {k: _headers(v.id, v.email) for k, v in users.items()},
    }


def test_blueprints_and_coarse_role_separation_of_duties() -> None:
    by_code = {b["code"]: set(b["permissions"]) for b in BUILTIN_ROLE_BLUEPRINTS}
    assert len(by_code) == 7
    for perms in by_code.values():
        assert perms.issubset(ALL_PERMISSION_CODES)

    # Strict SoD invariants
    assert "approvals.approve" not in by_code["procurement_officer"]
    assert "finance.journals.post" not in by_code["procurement_officer"]
    assert "finance.journals.post" not in by_code["procurement_approver"]
    assert "hr.payroll.calculate" in by_code["hr_officer"]
    assert "hr.payroll.disburse" not in by_code["hr_officer"]
    assert "hr.payroll.approve" not in by_code["hr_officer"]
    assert "finance.journals.post" not in by_code["finance_viewer"]
    assert "finance.payments.manage" not in by_code["finance_viewer"]

    # Coarse admin must NOT implicitly receive critical finance/IAM/disburse permissions
    admin_defaults = COARSE_ROLE_DEFAULTS["admin"]
    for critical in ("finance.journals.post", "finance.payments.manage", "hr.payroll.disburse", "iam.roles.manage"):
        assert critical not in admin_defaults

    # Coarse member defaults to zero write permissions
    assert not any(p.endswith((".create", ".update", ".manage", ".post", ".approve", ".disburse")) for p in COARSE_ROLE_DEFAULTS["member"])


def test_custom_role_assignment_explicit_deny_and_probe_enforcement(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    org_a, biz_a = seed["org_a"], seed["biz_a"]
    h_owner, h_member, h_viewer = seed["h"]["owner_a"], seed["h"]["member_a"], seed["h"]["viewer_a"]

    # Member initially denied CRM create & HR manage
    assert client.post(f"/probe/{biz_a}/crm-create", headers=h_member).status_code == 403
    assert client.post(f"/probe/{biz_a}/hr-manage", headers=h_member).status_code == 403
    # Viewer cannot post GL
    assert client.post(f"/probe/{biz_a}/gl-post", headers=h_viewer).status_code == 403

    # Owner creates Sales Representative template from blueprint permissions
    r_role = client.post(
        f"/api/v1/rbac/{org_a}/roles",
        headers=h_owner,
        json={
            "code": "sales_rep_58s",
            "name": "Sales Representative",
            "permissions": [
                "crm.customers.read",
                "crm.customers.create",
                "crm.customers.update",
                "crm.opportunities.read",
                "crm.opportunities.manage",
            ],
        },
    )
    assert r_role.status_code == 201, r_role.text
    role_id = r_role.json()["id"]

    # Duplicate code rejected (409)
    r_dup = client.post(
        f"/api/v1/rbac/{org_a}/roles",
        headers=h_owner,
        json={"code": "sales_rep_58s", "name": "Dup", "permissions": []},
    )
    assert r_dup.status_code == 409

    # Assign role to member_a
    r_asgn = client.post(
        f"/api/v1/rbac/{org_a}/members/{seed['u']['member_a']}/roles",
        headers=h_owner,
        json={"role_template_id": role_id},
    )
    assert r_asgn.status_code == 201, r_asgn.text

    # Now member_a CAN create CRM customers, still CANNOT manage HR or post GL
    assert client.post(f"/probe/{biz_a}/crm-create", headers=h_member).status_code == 200
    assert client.post(f"/probe/{biz_a}/hr-manage", headers=h_member).status_code == 403
    assert client.post(f"/probe/{biz_a}/gl-post", headers=h_member).status_code == 403

    # Explicit DENY wins over assigned role template!
    r_deny = client.put(
        f"/api/v1/rbac/{org_a}/members/{seed['u']['member_a']}/overrides",
        headers=h_owner,
        json={"permission_code": "crm.customers.create", "effect": "DENY", "reason": "Audit freeze"},
    )
    assert r_deny.status_code == 200, r_deny.text
    assert client.post(f"/probe/{biz_a}/crm-create", headers=h_member).status_code == 403

    # Effective endpoint reports DENY accurately
    eff = client.get(f"/api/v1/rbac/{org_a}/members/{seed['u']['member_a']}/effective", headers=h_owner)
    assert eff.status_code == 200
    assert "crm.customers.create" in eff.json()["deny_overrides"]
    assert "crm.customers.create" not in eff.json()["effective_permissions"]

    # Audit events emitted cleanly
    events = db.execute(
        select(IamPermissionAuditEvent.event_type).where(IamPermissionAuditEvent.organization_id == org_a)
    ).scalars().all()
    assert "ROLE_TEMPLATE_CREATED" in events
    assert "ROLE_TEMPLATE_ASSIGNED" in events
    assert "PERMISSION_OVERRIDE_SET" in events
    assert "PERMISSION_DENIED" in events


def test_privilege_escalation_and_cross_tenant_isolation(
    client: TestClient, db: Session, seed: dict[str, Any]
) -> None:
    org_a, org_b = seed["org_a"], seed["org_b"]
    h_owner_a, h_admin_a, h_owner_b = seed["h"]["owner_a"], seed["h"]["admin_a"], seed["h"]["owner_b"]

    # Admin without iam.roles.manage cannot create roles or set overrides
    r_adm = client.post(
        f"/api/v1/rbac/{org_a}/roles",
        headers=h_admin_a,
        json={"code": "esc_role", "name": "Esc", "permissions": ["finance.journals.post"]},
    )
    assert r_adm.status_code == 403

    # Service-level grant check blocks granting unheld permissions even if called directly
    with pytest.raises(RbacForbiddenError):
        RbacService.create_role_template(
            db,
            organization_id=org_a,
            actor_id=seed["u"]["admin_a"],
            actor_role="admin",
            code="esc_svc",
            name="Esc Svc",
            description=None,
            permissions=["finance.journals.post"],
        )

    # Owner cannot self-modify their own permission overrides or self-assign roles
    r_self = client.put(
        f"/api/v1/rbac/{org_a}/members/{seed['u']['owner_a']}/overrides",
        headers=h_owner_a,
        json={"permission_code": "finance.journals.post", "effect": "DENY"},
    )
    assert r_self.status_code == 403

    # Cross-tenant access strictly denied
    assert client.get(f"/api/v1/rbac/{org_a}/roles", headers=h_owner_b).status_code == 403
    assert client.get(f"/api/v1/rbac/{org_a}/members/{seed['u']['member_a']}/effective", headers=h_owner_b).status_code == 403
    assert client.post(
        f"/api/v1/rbac/{org_a}/roles",
        headers=h_owner_b,
        json={"code": "x_tenant", "name": "X", "permissions": []},
    ).status_code == 403
    assert client.get(f"/api/v1/rbac/{org_b}/audit", headers=h_owner_a).status_code == 403
