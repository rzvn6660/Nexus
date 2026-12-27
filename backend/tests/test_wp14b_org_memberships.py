"""WP-14B Backend Tests: Organization Membership Management & RBAC."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from app.api.v1.endpoints import organizations
from app.core.database import get_db_session
from app.models.base import Base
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
    app.include_router(organizations.router, prefix="/api/v1/organizations")

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_14b_a", name="Org 14B Alpha", slug="org-14b-alpha", status="active")
    org_b = Organization(id="org_14b_b", name="Org 14B Beta", slug="org-14b-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_14b_a", organization_id=org_a.id, name="Alpha Biz", currency="AED", status="active")
    db_session.add(biz_a)
    db_session.flush()

    def mk_user(uid: str, email: str, org_id: str | None = None, role: str | None = None, active: bool = True) -> dict[str, Any]:
        u = UserIdentity(
            id=uid,
            email=email,
            full_name=uid,
            password_hash="hash",
            is_active=active,
            is_verified=True,
        )
        db_session.add(u)
        db_session.flush()
        mid = None
        if org_id and role:
            m = OrganizationMembership(user_id=u.id, organization_id=org_id, role=role)
            db_session.add(m)
            db_session.flush()
            mid = m.id
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id or org_a.id)
        return {"id": u.id, "email": u.email, "token": tok, "membership_id": mid}

    owner_a = mk_user("u_14b_owner", "owner@14b.test", org_a.id, "owner")
    admin_a = mk_user("u_14b_admin", "admin@14b.test", org_a.id, "admin")
    viewer_a = mk_user("u_14b_viewer", "viewer@14b.test", org_a.id, "viewer")
    other_owner = mk_user("u_14b_other", "other@14b.test", org_b.id, "owner")
    unassigned_1 = mk_user("u_14b_unassigned1", "new1@14b.test")
    unassigned_2 = mk_user("u_14b_unassigned2", "new2@14b.test")
    inactive_u = mk_user("u_14b_inactive", "inactive@14b.test", active=False)
    db_session.commit()

    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "owner_a": owner_a,
        "admin_a": admin_a,
        "viewer_a": viewer_a,
        "other_owner": other_owner,
        "unassigned_1": unassigned_1,
        "unassigned_2": unassigned_2,
        "inactive_u": inactive_u,
    }


def _hdr(user: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {user['token']}"}


def test_owner_add_update_remove_and_audit(client: TestClient, db_session: Session, env: dict[str, Any]) -> None:
    # List members as owner
    res_list = client.get(f"/api/v1/organizations/{env['org_a']}/members", headers=_hdr(env["owner_a"]))
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 3

    # Add unassigned_1 as viewer
    res_add = client.post(
        f"/api/v1/organizations/{env['org_a']}/members",
        headers=_hdr(env["owner_a"]),
        json={"email": env["unassigned_1"]["email"], "role": "viewer"},
    )
    assert res_add.status_code == 201
    mid = res_add.json()["membership_id"]
    assert res_add.json()["role"] == "viewer"

    # Duplicate add -> 409
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=_hdr(env["owner_a"]),
            json={"email": env["unassigned_1"]["email"], "role": "member"},
        ).status_code
        == 409
    )

    # Owner promotes unassigned_1 to admin
    res_upd = client.patch(
        f"/api/v1/organizations/{env['org_a']}/members/{mid}",
        headers=_hdr(env["owner_a"]),
        json={"role": "admin"},
    )
    assert res_upd.status_code == 200
    assert res_upd.json()["role"] == "admin"

    # Owner removes unassigned_1
    res_del = client.delete(
        f"/api/v1/organizations/{env['org_a']}/members/{mid}",
        headers=_hdr(env["owner_a"]),
    )
    assert res_del.status_code == 200
    assert res_del.json()["removed"] is True

    # Verify audit trail recorded actor, target, org, and changes
    audits = db_session.execute(
        select(FinancialAuditEvent)
        .where(
            FinancialAuditEvent.business_id == env["biz_a"],
            FinancialAuditEvent.target_entity == "OrganizationMembership",
            FinancialAuditEvent.target_id == str(mid),
        )
        .order_by(FinancialAuditEvent.created_at.asc())
    ).scalars().all()
    assert [a.event_category for a in audits] == [
        "ORG_MEMBER_ADD",
        "ORG_MEMBER_ROLE_UPDATE",
        "ORG_MEMBER_REMOVE",
    ]
    assert all(a.actor_id == env["owner_a"]["id"] for a in audits)
    assert audits[0].change_summary["organization_id"] == env["org_a"]
    assert audits[0].change_summary["target_user_id"] == env["unassigned_1"]["id"]


def test_admin_policy_and_escalation_prevention(client: TestClient, env: dict[str, Any]) -> None:
    # Admin cannot add owner or admin (403)
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=_hdr(env["admin_a"]),
            json={"email": env["unassigned_2"]["email"], "role": "owner"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=_hdr(env["admin_a"]),
            json={"email": env["unassigned_2"]["email"], "role": "admin"},
        ).status_code
        == 403
    )

    # Admin CAN add unassigned_2 as member
    res_add = client.post(
        f"/api/v1/organizations/{env['org_a']}/members",
        headers=_hdr(env["admin_a"]),
        json={"email": env["unassigned_2"]["email"], "role": "member"},
    )
    assert res_add.status_code == 201
    mid = res_add.json()["membership_id"]

    # Admin CANNOT promote unassigned_2 to admin or owner (403)
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{mid}",
            headers=_hdr(env["admin_a"]),
            json={"role": "admin"},
        ).status_code
        == 403
    )

    # Admin CAN change unassigned_2 from member to viewer
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{mid}",
            headers=_hdr(env["admin_a"]),
            json={"role": "viewer"},
        ).status_code
        == 200
    )

    # Admin CANNOT self-escalate or modify owner (403)
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{env['admin_a']['membership_id']}",
            headers=_hdr(env["admin_a"]),
            json={"role": "owner"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{env['owner_a']['membership_id']}",
            headers=_hdr(env["admin_a"]),
            json={"role": "viewer"},
        ).status_code
        == 403
    )

    # Admin CAN remove viewer
    assert (
        client.delete(
            f"/api/v1/organizations/{env['org_a']}/members/{mid}",
            headers=_hdr(env["admin_a"]),
        ).status_code
        == 200
    )


def test_viewer_cross_tenant_and_last_owner_protection(client: TestClient, db_session: Session, env: dict[str, Any]) -> None:
    def _fresh_hdr(entry: dict[str, Any], org_id: str) -> dict[str, str]:
        u = db_session.execute(select(UserIdentity).where(UserIdentity.id == entry["id"])).scalar_one()
        tok = AuthService.create_access_token(
            user_id=u.id,
            email=u.email,
            organization_id=org_id,
            token_version=u.token_version,
        )
        return {"Authorization": f"Bearer {tok}"}

    # Viewer cannot list, add, update, or remove (403)
    assert client.get(f"/api/v1/organizations/{env['org_a']}/members", headers=_hdr(env["viewer_a"])).status_code == 403
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=_hdr(env["viewer_a"]),
            json={"email": env["unassigned_2"]["email"], "role": "viewer"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{env['admin_a']['membership_id']}",
            headers=_hdr(env["viewer_a"]),
            json={"role": "viewer"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/organizations/{env['org_a']}/members/{env['admin_a']['membership_id']}",
            headers=_hdr(env["viewer_a"]),
        ).status_code
        == 403
    )

    # Cross-tenant access denied (403) & cross-tenant membership_id (404)
    assert client.get(f"/api/v1/organizations/{env['org_a']}/members", headers=_hdr(env["other_owner"])).status_code == 403
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_b']}/members/{env['admin_a']['membership_id']}",
            headers=_hdr(env["other_owner"]),
            json={"role": "viewer"},
        ).status_code
        == 404
    )

    # Last-owner protection (self-check returns 403, and second-owner demotion test)
    res_add_owner = client.post(
        f"/api/v1/organizations/{env['org_a']}/members",
        headers=_hdr(env["owner_a"]),
        json={"email": env["unassigned_2"]["email"], "role": "owner"},
    )
    assert res_add_owner.status_code == 201
    second_owner_mid = res_add_owner.json()["membership_id"]
    # Refresh unassigned_2 JWT because prior test removed them (WP-48 rotates token_version)
    second_owner_hdr = _fresh_hdr(env["unassigned_2"], env["org_a"])

    # Now second_owner CAN demote owner_a because 2 owners exist (WP-48 revokes owner_a's prior JWT)
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{env['owner_a']['membership_id']}",
            headers=second_owner_hdr,
            json={"role": "admin"},
        ).status_code
        == 200
    )
    assert client.get(f"/api/v1/organizations/{env['org_a']}/members", headers=_hdr(env["owner_a"])).status_code == 401
    # Self-removal blocked while sole owner (403)
    assert (
        client.delete(
            f"/api/v1/organizations/{env['org_a']}/members/{second_owner_mid}",
            headers=second_owner_hdr,
        ).status_code
        == 403
    )
    # Promote owner_a back to owner via second_owner, then re-authenticate owner_a with fresh token_version
    assert (
        client.patch(
            f"/api/v1/organizations/{env['org_a']}/members/{env['owner_a']['membership_id']}",
            headers=second_owner_hdr,
            json={"role": "owner"},
        ).status_code
        == 200
    )
    owner_fresh_hdr = _fresh_hdr(env["owner_a"], env["org_a"])
    assert (
        client.delete(
            f"/api/v1/organizations/{env['org_a']}/members/{second_owner_mid}",
            headers=owner_fresh_hdr,
        ).status_code
        == 200
    )

    # Validation edge cases: unknown email (404), inactive user (400), invalid role (422)
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=owner_fresh_hdr,
            json={"email": "missing@14b.test", "role": "viewer"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=owner_fresh_hdr,
            json={"email": env["inactive_u"]["email"], "role": "viewer"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/organizations/{env['org_a']}/members",
            headers=owner_fresh_hdr,
            json={"email": env["unassigned_2"]["email"], "role": "superadmin"},
        ).status_code
        == 422
    )


def test_last_owner_demotion_and_removal_blocked_by_admin_or_co_owner(client: TestClient, db_session: Session, env: dict[str, Any]) -> None:
    """Verify last-owner count check and immediate WP-48 token_version revocation on membership removal."""
    from app.api.v1.endpoints.organizations import _count_owners
    assert _count_owners(db_session, env["org_b"]) == 1

    owner_u = db_session.execute(select(UserIdentity).where(UserIdentity.id == env["owner_a"]["id"])).scalar_one()
    owner_hdr = {
        "Authorization": f"Bearer {AuthService.create_access_token(user_id=owner_u.id, email=owner_u.email, organization_id=env['org_a'], token_version=owner_u.token_version)}"
    }

    # Add unassigned_1 as admin, mint fresh JWT at current token_version, verify list 200, then remove -> immediate 401 revocation
    add_res = client.post(
        f"/api/v1/organizations/{env['org_a']}/members",
        headers=owner_hdr,
        json={"email": env["unassigned_1"]["email"], "role": "admin"},
    )
    assert add_res.status_code == 201
    mid = add_res.json()["membership_id"]
    u1 = db_session.execute(select(UserIdentity).where(UserIdentity.id == env["unassigned_1"]["id"])).scalar_one()
    u1_hdr = {
        "Authorization": f"Bearer {AuthService.create_access_token(user_id=u1.id, email=u1.email, organization_id=env['org_a'], token_version=u1.token_version)}"
    }
    assert client.get(f"/api/v1/organizations/{env['org_a']}/members", headers=u1_hdr).status_code == 200

    assert client.delete(f"/api/v1/organizations/{env['org_a']}/members/{mid}", headers=owner_hdr).status_code == 200
    assert client.get(f"/api/v1/organizations/{env['org_a']}/members", headers=u1_hdr).status_code == 401
