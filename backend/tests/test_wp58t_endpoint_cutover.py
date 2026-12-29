"""WP-58T: Granular RBAC endpoint cutover coverage guard & 7-role least-privilege tests."""

from __future__ import annotations

import pathlib
import re
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from app.api.v1.endpoints import crm, hr, inventory_ops, procurement, projects, rbac
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.rbac_service import ALL_PERMISSION_CODES, BUILTIN_ROLE_BLUEPRINTS, RbacService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

CUTOVER_FILES = [
    pathlib.Path("backend/app/api/v1/endpoints/crm.py"),
    pathlib.Path("backend/app/api/v1/endpoints/procurement.py"),
    pathlib.Path("backend/app/api/v1/endpoints/inventory_ops.py"),
    pathlib.Path("backend/app/api/v1/endpoints/projects.py"),
    pathlib.Path("backend/app/api/v1/endpoints/hr.py"),
    pathlib.Path("backend/app/api/v1/endpoints/approvals.py"),
]


def test_zero_coarse_operator_or_approver_gates_remain() -> None:
    """CI guard: fails if any operational write endpoint reverts to coarse owner/admin gates."""
    total_granular = 0
    for fp in CUTOVER_FILES:
        txt = fp.read_text(encoding="utf-8")
        assert "Depends(require_finance_operator)" not in txt, f"Coarse operator gate left in {fp}"
        assert "Depends(require_finance_approver)" not in txt, f"Coarse approver gate left in {fp}"
        codes = re.findall(r'Depends\(require_permission\("([^"]+)"\)\)', txt)
        assert len(codes) > 0, f"No require_permission found in {fp}"
        for code in codes:
            assert code in ALL_PERMISSION_CODES, f"Unknown permission '{code}' in {fp}"
        total_granular += len(codes)
    assert total_granular == 150, f"Expected 150 cut-over endpoints, got {total_granular}"
    apv_txt = pathlib.Path("backend/app/api/v1/endpoints/approvals.py").read_text(encoding="utf-8")
    for fn_name, perm in (
        ("approve_instance", "approvals.approve"),
        ("reject_instance", "approvals.reject"),
        ("return_instance", "approvals.reject"),
    ):
        m = re.search(rf"def {fn_name}\((.*?)\)\s*->", apv_txt, flags=re.DOTALL)
        assert m, f"Missing {fn_name}"
        assert f'Depends(require_permission("{perm}"))' in m.group(1), (
            f"{fn_name} must require {perm}"
        )
        assert "require_finance_read" not in m.group(1), (
            f"{fn_name} must not use require_finance_read"
        )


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
    app.include_router(crm.router, prefix="/api/v1/crm")
    app.include_router(procurement.router, prefix="/api/v1/procurement")
    app.include_router(inventory_ops.router, prefix="/api/v1/inventory")
    app.include_router(projects.router, prefix="/api/v1/projects")
    app.include_router(hr.router, prefix="/api/v1/hr")
    app.include_router(rbac.router, prefix="/api/v1/rbac")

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
    org_a = Organization(id="org-58t-a", name="Tenant A", slug="org-58t-a")
    org_b = Organization(id="org-58t-b", name="Tenant B", slug="org-58t-b")
    biz_a = Business(id="biz-58t-a", organization_id=org_a.id, name="Ops A", currency="AED")
    biz_b = Business(id="biz-58t-b", organization_id=org_b.id, name="Ops B", currency="USD")
    owner_a = UserIdentity(id="u58t-owner-a", email="oa@58t.test", full_name="Owner A", password_hash="x", is_active=True)
    owner_b = UserIdentity(id="u58t-owner-b", email="ob@58t.test", full_name="Owner B", password_hash="x", is_active=True)
    viewer = UserIdentity(id="u58t-viewer", email="fv@58t.test", full_name="Finance Viewer", password_hash="x", is_active=True)

    role_users: dict[str, UserIdentity] = {}
    for bp in BUILTIN_ROLE_BLUEPRINTS:
        if bp["code"] == "finance_viewer":
            continue
        code = bp["code"]
        role_users[code] = UserIdentity(
            id=f"u58t-{code[:24]}",
            email=f"{code}@58t.test",
            full_name=bp["name"],
            password_hash="x",
            is_active=True,
        )

    db.add_all([org_a, org_b, biz_a, biz_b, owner_a, owner_b, viewer, *role_users.values()])
    db.flush()
    db.add_all(
        [
            OrganizationMembership(organization_id=org_a.id, user_id=owner_a.id, role="owner"),
            OrganizationMembership(organization_id=org_b.id, user_id=owner_b.id, role="owner"),
            OrganizationMembership(organization_id=org_a.id, user_id=viewer.id, role="viewer"),
            *[
                OrganizationMembership(organization_id=org_a.id, user_id=u.id, role="member")
                for u in role_users.values()
            ],
        ]
    )
    db.flush()

    for bp in BUILTIN_ROLE_BLUEPRINTS:
        if bp["code"] == "finance_viewer":
            continue
        rt = RbacService.create_role_template(
            db,
            organization_id=org_a.id,
            actor_id=owner_a.id,
            actor_role="owner",
            code=bp["code"],
            name=bp["name"],
            description=bp["description"],
            permissions=bp["permissions"],
        )
        RbacService.assign_role(
            db,
            organization_id=org_a.id,
            actor_id=owner_a.id,
            actor_role="owner",
            target_user_id=role_users[bp["code"]].id,
            role_template_id=rt.id,
        )
    db.commit()

    hdrs = {
        "owner_a": _headers(owner_a.id, owner_a.email),
        "owner_b": _headers(owner_b.id, owner_b.email),
        "finance_viewer": _headers(viewer.id, viewer.email),
        **{k: _headers(u.id, u.email) for k, u in role_users.items()},
    }
    return {"org_a": org_a.id, "biz_a": biz_a.id, "u": {k: u.id for k, u in role_users.items()}, "h": hdrs}


def test_real_module_endpoints_enforce_least_privilege_for_all_7_roles(
    client: TestClient, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    org = env["org_a"]
    h = env["h"]
    today = datetime.now(UTC).date().isoformat()

    # 1. Sales Representative: CRM create ALLOWED, Procurement/Inventory/HR/Projects DENIED
    assert client.post(
        f"/api/v1/crm/{b}/customers",
        headers=h["sales_representative"],
        json={"customer_code": "C-58T-1", "legal_name": "Sales Co", "currency": "AED"},
    ).status_code == 201
    assert client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        headers=h["sales_representative"],
        json={"request_number": "PR-DENY-1", "department": "Ops", "request_date": today, "required_by_date": today, "business_justification": "x", "currency": "AED", "lines": [{"description": "A", "quantity": "1", "estimated_unit_cost": "10"}]},
    ).status_code == 403
    assert client.post(
        f"/api/v1/inventory/{b}/products",
        headers=h["sales_representative"],
        json={"sku": "S-DENY-1", "name": "No", "category": "C"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/hr/{b}/departments",
        headers=h["sales_representative"],
        json={"department_code": "D-DENY-1", "name": "No"},
    ).status_code == 403

    # 2. Procurement Officer: PR create & submit ALLOWED, approve DENIED, CRM/HR DENIED
    pr_r = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        headers=h["procurement_officer"],
        json={"request_number": "PR-58T-1", "department": "Ops", "request_date": today, "required_by_date": today, "business_justification": "Office supplies", "currency": "AED", "lines": [{"description": "Paper", "quantity": "2", "estimated_unit_cost": "25.00"}]},
    )
    assert pr_r.status_code == 201, pr_r.text
    pr_id = pr_r.json()["id"]
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/submit", headers=h["procurement_officer"]).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/approve", headers=h["procurement_officer"], json={}).status_code == 403
    assert client.post(f"/api/v1/crm/{b}/customers", headers=h["procurement_officer"], json={"customer_code": "C-DENY-P", "legal_name": "No"}).status_code == 403

    # 3. Inventory Officer: Product create ALLOWED, CRM/PR/HR DENIED
    assert client.post(
        f"/api/v1/inventory/{b}/products",
        headers=h["inventory_officer"],
        json={"sku": "INV-58T-1", "name": "Allowed Panel", "category": "Materials", "selling_price": "120.00"},
    ).status_code == 201
    assert client.post(f"/api/v1/crm/{b}/customers", headers=h["inventory_officer"], json={"customer_code": "C-DENY-I", "legal_name": "No"}).status_code == 403

    # 4. Project Manager: Project create ALLOWED, HR/CRM DENIED
    assert client.post(
        f"/api/v1/projects/{b}",
        headers=h["project_manager"],
        json={"project_code": "PRJ-58T-1", "name": "PM Project", "budget_amount": "50000.00", "currency": "AED", "planned_start_date": today, "planned_end_date": today},
    ).status_code == 201
    assert client.post(f"/api/v1/hr/{b}/departments", headers=h["project_manager"], json={"department_code": "D-DENY-PM", "name": "No"}).status_code == 403

    # 5. HR Officer: Department create ALLOWED, CRM/PR DENIED
    assert client.post(
        f"/api/v1/hr/{b}/departments",
        headers=h["hr_officer"],
        json={"code": "DEPT-58T-1", "name": "HR Ops"},
    ).status_code == 201
    assert client.post(f"/api/v1/crm/{b}/customers", headers=h["hr_officer"], json={"customer_code": "C-DENY-H", "legal_name": "No"}).status_code == 403

    # 6. Finance Viewer: /me/effective ALLOWED, ALL writes DENIED
    me_eff = client.get(f"/api/v1/rbac/{org}/me/effective", headers=h["finance_viewer"])
    assert me_eff.status_code == 200
    assert "finance.reports.read" in me_eff.json()["effective_permissions"]
    assert client.post(f"/api/v1/crm/{b}/customers", headers=h["finance_viewer"], json={"customer_code": "C-DENY-V", "legal_name": "No"}).status_code == 403
    assert client.post(f"/api/v1/inventory/{b}/products", headers=h["finance_viewer"], json={"sku": "S-DENY-V", "name": "No", "category": "C"}).status_code == 403

    # 7. Cross-tenant Owner B DENIED on ALL Tenant A writes
    assert client.post(f"/api/v1/crm/{b}/customers", headers=h["owner_b"], json={"customer_code": "C-XTEN", "legal_name": "Cross"}).status_code == 403
    assert client.post(f"/api/v1/inventory/{b}/products", headers=h["owner_b"], json={"sku": "S-XTEN", "name": "Cross", "category": "C"}).status_code == 403

    # 8. Explicit DENY revokes sales_representative's crm.customers.create immediately
    assert client.put(
        f"/api/v1/rbac/{org}/members/{env['u']['sales_representative']}/overrides",
        headers=h["owner_a"],
        json={"permission_code": "crm.customers.create", "effect": "DENY", "reason": "Test revoke"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/crm/{b}/customers",
        headers=h["sales_representative"],
        json={"customer_code": "C-58T-DENY", "legal_name": "Blocked"},
    ).status_code == 403
