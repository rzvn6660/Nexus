"""WP-52A: P1 HR Payroll BI Privacy Remediation Regression Tests.

Verifies server-side role-based payroll masking on the actual serialized HTTP
responses of ALL HR BI endpoints:
- GET /api/v1/bi/{business_id}/hr
- GET /api/v1/hr/{business_id}/bi/summary
- GET /api/v1/bi/{business_id}/executive (consistency check)

Guarantees:
- Only `owner` and `admin` receive `payroll_by_period` / `payroll_by_department`
  (`payroll_restricted=False`).
- `viewer`, `member`, `compliance_officer`, and `actor_role=None` fail closed
  (`payroll_restricted=True`, empty lists, zero payroll values anywhere in JSON).
- Non-sensitive aggregate HR metrics (headcount, leave, attendance) stay intact.
- Cross-tenant, missing-auth, and invalid-JWT requests are denied with zero leakage.
- Zero JournalEntry postings created.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from app.api.v1.endpoints import bi, hr
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.journal import JournalEntry
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.hr_service import HrService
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
    app.include_router(bi.router, prefix="/api/v1/bi")
    app.include_router(hr.router, prefix="/api/v1/hr")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_52a_a", name="WP52A Alpha", slug="wp52a-alpha", status="active")
    org_b = Organization(id="org_52a_b", name="WP52A Beta", slug="wp52a-beta", status="active")
    db.add_all([org_a, org_b])
    db.flush()
    biz_a = Business(id="biz_52a_a", organization_id=org_a.id, name="Alpha52A", currency="AED", status="active")
    biz_empty = Business(id="biz_52a_empty", organization_id=org_a.id, name="Empty52A", currency="AED", status="active")
    biz_b = Business(id="biz_52a_b", organization_id=org_b.id, name="Beta52A", currency="AED", status="active")
    db.add_all([biz_a, biz_empty, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hashed", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return {"Authorization": f"Bearer {tok}"}

    headers = {
        "owner": mk_user("u52a_owner", "owner@wp52a.test", org_a.id, "owner"),
        "admin": mk_user("u52a_admin", "admin@wp52a.test", org_a.id, "admin"),
        "viewer": mk_user("u52a_viewer", "viewer@wp52a.test", org_a.id, "viewer"),
        "member": mk_user("u52a_member", "member@wp52a.test", org_a.id, "member"),
        "compliance_officer": mk_user("u52a_comp", "comp@wp52a.test", org_a.id, "compliance_officer"),
        "other_owner": mk_user("u52a_other", "other@wp52a.test", org_b.id, "owner"),
    }
    db.commit()
    return {"biz_a": biz_a.id, "biz_empty": biz_empty.id, "biz_b": biz_b.id, "headers": headers}


def _assert_no_payroll_leak(raw_text: str, data: dict[str, Any]) -> None:
    assert data["payroll_restricted"] is True
    assert data["payroll_by_period"] == []
    assert data["payroll_by_department"] == []
    for forbidden in ("12000", "RUN-52A-1", "total_gross", "total_net", "total_employer_cost"):
        assert forbidden not in raw_text, f"Payroll leak token {forbidden!r} found in response: {raw_text}"


def test_52a_empty_payroll_role_masking(client: TestClient, env: dict[str, Any]) -> None:
    b = env["biz_empty"]
    for url in (f"/api/v1/bi/{b}/hr", f"/api/v1/hr/{b}/bi/summary"):
        for role in ("owner", "admin"):
            r = client.get(url, headers=env["headers"][role])
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["payroll_restricted"] is False
            assert body["payroll_by_period"] == []
            assert body["payroll_by_department"] == []
            assert body["headcount_total"] == 0
        for role in ("viewer", "member", "compliance_officer"):
            r = client.get(url, headers=env["headers"][role])
            assert r.status_code == 200, r.text
            _assert_no_payroll_leak(r.text, r.json())


def test_52a_live_payroll_masked_across_all_hr_bi_endpoints(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    h = env["headers"]

    # Seed department, employee, approved contract, payroll period, and calculated payroll run
    dept = client.post(
        f"/api/v1/hr/{b}/departments",
        json={"code": "SEC52A", "name": "PayrollSecretDept"},
        headers=h["owner"],
    )
    assert dept.status_code == 201, dept.text
    emp = client.post(
        f"/api/v1/hr/{b}/employees",
        json={"employee_number": "E52A-1", "legal_name": "Emp 52A", "department_id": dept.json()["id"], "hire_date": "2026-01-01"},
        headers=h["owner"],
    )
    assert emp.status_code == 201, emp.text
    ec = client.post(
        f"/api/v1/hr/{b}/contracts",
        json={"employee_id": emp.json()["id"], "contract_number": "EC-52A-1", "start_date": "2026-01-01", "base_salary": "12000.00", "currency": "AED"},
        headers=h["owner"],
    )
    assert ec.status_code == 201, ec.text
    assert client.post(f"/api/v1/hr/{b}/contracts/{ec.json()['id']}/approve", json={}, headers=h["admin"]).status_code == 200
    pp = client.post(
        f"/api/v1/hr/{b}/payroll/periods",
        json={"period_code": "2026-12-52A", "name": "Dec 52A", "start_date": "2026-12-01", "end_date": "2026-12-31", "pay_date": "2026-12-31", "currency": "AED"},
        headers=h["owner"],
    )
    assert pp.status_code == 201, pp.text
    run = client.post(
        f"/api/v1/hr/{b}/payroll/runs",
        json={"payroll_period_id": pp.json()["id"], "run_number": "RUN-52A-1"},
        headers=h["admin"],
    )
    assert run.status_code == 201, run.text

    # 1. Both dedicated HR BI endpoints allow owner & admin and strictly mask viewer, member, compliance_officer
    for url in (f"/api/v1/bi/{b}/hr", f"/api/v1/hr/{b}/bi/summary"):
        for role in ("owner", "admin"):
            r = client.get(url, headers=h[role])
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["payroll_restricted"] is False
            assert body["headcount_total"] == 1
            assert len(body["payroll_by_period"]) == 1
            assert body["payroll_by_period"][0]["run_number"] == "RUN-52A-1"
            assert body["payroll_by_period"][0]["total_gross"] == "12000.0000"
            assert body["payroll_by_period"][0]["total_net"] == "12000.0000"
            assert body["payroll_by_period"][0]["gl_posted"] is False
            assert body["payroll_by_period"][0]["payment_executed"] is False
            assert body["payroll_by_department"] == [
                {"department": "PayrollSecretDept", "currency": "AED", "total_gross": "12000.0000"}
            ]

        for role in ("viewer", "member", "compliance_officer"):
            r = client.get(url, headers=h[role])
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["headcount_total"] == 1
            assert body["headcount_by_department"] == [{"department": "PayrollSecretDept", "active_headcount": 1}]
            _assert_no_payroll_leak(r.text, body)

        # Cross-tenant denied with zero leakage
        xt = client.get(url, headers=h["other_owner"])
        assert xt.status_code in (403, 404)
        assert "12000" not in xt.text and "RUN-52A-1" not in xt.text

        # Missing & invalid auth denied with zero leakage
        no_auth = client.get(url)
        assert no_auth.status_code in (401, 403)
        assert "12000" not in no_auth.text
        bad_auth = client.get(url, headers={"Authorization": "Bearer not-a-valid-jwt"})
        assert bad_auth.status_code in (401, 403)
        assert "12000" not in bad_auth.text

    # 2. Executive BI consistency check (nested domains.hr must also mask viewer/member/compliance_officer)
    exec_owner = client.get(f"/api/v1/bi/{b}/executive", headers=h["owner"])
    assert exec_owner.status_code == 200, exec_owner.text
    assert exec_owner.json()["domains"]["hr"]["payroll_restricted"] is False
    assert len(exec_owner.json()["domains"]["hr"]["payroll_by_period"]) == 1
    for role in ("viewer", "member", "compliance_officer"):
        exec_r = client.get(f"/api/v1/bi/{b}/executive", headers=h[role])
        assert exec_r.status_code == 200, exec_r.text
        _assert_no_payroll_leak(exec_r.text, exec_r.json()["domains"]["hr"])

    # 3. Direct service call with actor_role=None MUST fail closed
    svc_res = HrService.get_bi_summary(db, business_id=b, actor_role=None)
    assert svc_res.payroll_restricted is True
    assert svc_res.payroll_by_period == []
    assert svc_res.payroll_by_department == []

    # 4. Strictly zero JournalEntry postings created
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []
