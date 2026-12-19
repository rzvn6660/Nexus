"""WP-19 Automated Acceptance Tests: Idempotent COA Control Mapping & RBAC Hardening."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from app.api.v1.endpoints import finance, finance_intelligence
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.account import Account
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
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
    app.include_router(finance_intelligence.router, prefix="/api/v1/finance/intelligence")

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
    org_a = Organization(id="org_wp19_a", name="WP19 Org A", slug="wp19-org-a", status="active")
    org_b = Organization(id="org_wp19_b", name="WP19 Org B", slug="wp19-org-b", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_pilot = Business(id="biz_wp19_pilot", organization_id=org_a.id, name="WP19 Pilot", currency="AED", status="active")
    biz_other = Business(id="biz_wp19_other", organization_id=org_b.id, name="WP19 Other", currency="AED", status="active")
    db_session.add_all([biz_pilot, biz_other])
    db_session.flush()

    # Seed default COA then delete 1310 and 2150 to mirror WP-9 pilot state (38 accounts)
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_pilot.id, currency="AED")
    for code in ("1310", "2150"):
        acc = ChartOfAccountsService.get_account_by_code(db_session, biz_pilot.id, code)
        if acc is not None:
            db_session.delete(acc)

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_other.id, currency="AED")
    other_1310 = ChartOfAccountsService.get_account_by_code(db_session, biz_other.id, "1310")
    if other_1310 is not None:
        db_session.delete(other_1310)
    db_session.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True)
        m = OrganizationMembership(organization_id=org_id, user_id=uid, role=role)
        db_session.add_all([u, m])
        db_session.flush()
        tok = AuthService.create_access_token(user_id=uid, email=email)
        return {"Authorization": f"Bearer {tok}"}

    owner = mk_user("u_wp19_owner", "owner@wp19.test", org_a.id, "owner")
    admin = mk_user("u_wp19_admin", "admin@wp19.test", org_a.id, "admin")
    viewer = mk_user("u_wp19_viewer", "viewer@wp19.test", org_a.id, "viewer")
    foreign = mk_user("u_wp19_foreign", "foreign@wp19.test", org_b.id, "owner")
    db_session.commit()

    return {
        "biz_pilot": biz_pilot.id,
        "biz_other": biz_other.id,
        "owner": owner,
        "admin": admin,
        "viewer": viewer,
        "foreign": foreign,
    }


def test_wp19_idempotent_control_account_mapping_clears_data_quality_and_preserves_invariants(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_pilot"]
    other = env["biz_other"]

    # 1. Confirm pre-state data quality reports missing 2150 and 1310
    dq_before = client.get(f"/api/v1/finance/intelligence/{b}/data-quality", headers=env["viewer"])
    assert dq_before.status_code == 200
    assert dq_before.json()["overall_status"] == "WARN"
    coa_chk_before = next(c for c in dq_before.json()["checks"] if c["check_id"] == "COA_CONTROL_MAPPINGS")
    assert coa_chk_before["status"] == "WARN"
    assert set(coa_chk_before["details"]["missing_codes"]) == {"2150", "1310"}

    # 2. Viewer and cross-tenant users are blocked (403)
    assert client.post(f"/api/v1/finance/{b}/coa/ensure-control-accounts", headers=env["viewer"]).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/coa/ensure-control-accounts", headers=env["foreign"]).status_code == 403

    # Also confirm Viewer cannot call operator-only health-radar endpoint
    assert (
        client.post(
            f"/api/v1/finance/intelligence/{b}/health-radar",
            json={"period_start": "2027-01-01", "period_end": "2027-01-31"},
            headers=env["viewer"],
        ).status_code
        == 403
    )

    before_count = db_session.execute(select(func.count(Account.id)).where(Account.business_id == b)).scalar_one()
    other_before = db_session.execute(select(func.count(Account.id)).where(Account.business_id == other)).scalar_one()

    # 3. Owner executes idempotent control-account mapping
    res1 = client.post(f"/api/v1/finance/{b}/coa/ensure-control-accounts", headers=env["owner"])
    assert res1.status_code == 200, res1.text
    body1 = res1.json()
    assert set(body1["created_codes"]) == {"1310", "2150"}
    assert body1["existing_codes"] == []

    # Verify classifications, currency, and no GL postings created
    a1310 = ChartOfAccountsService.get_account_by_code(db_session, b, "1310")
    a2150 = ChartOfAccountsService.get_account_by_code(db_session, b, "2150")
    assert a1310 is not None and a1310.account_type == "ASSET" and a1310.currency == "AED"
    assert a2150 is not None and a2150.account_type == "LIABILITY" and a2150.currency == "AED"
    assert db_session.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b)).scalar_one() == 0

    after_count = db_session.execute(select(func.count(Account.id)).where(Account.business_id == b)).scalar_one()
    assert after_count == before_count + 2

    # 4. Re-running is idempotent: zero new accounts, zero extra audit events
    audit_before = db_session.execute(
        select(func.count(FinancialAuditEvent.id)).where(FinancialAuditEvent.business_id == b)
    ).scalar_one()
    res2 = client.post(f"/api/v1/finance/{b}/coa/ensure-control-accounts", headers=env["admin"])
    assert res2.status_code == 200
    body2 = res2.json()
    assert body2["created_codes"] == []
    assert set(body2["existing_codes"]) == {"1310", "2150"}
    assert (
        db_session.execute(select(func.count(FinancialAuditEvent.id)).where(FinancialAuditEvent.business_id == b)).scalar_one()
        == audit_before
    )

    # 5. Data quality warning clears and other business remains untouched
    dq_after = client.get(f"/api/v1/finance/intelligence/{b}/data-quality", headers=env["viewer"])
    assert dq_after.status_code == 200
    assert dq_after.json()["overall_status"] == "PASS"
    coa_chk_after = next(c for c in dq_after.json()["checks"] if c["check_id"] == "COA_CONTROL_MAPPINGS")
    assert coa_chk_after["status"] == "PASS"
    assert db_session.execute(select(func.count(Account.id)).where(Account.business_id == other)).scalar_one() == other_before

    # 6. Advances & Prepayments read endpoints work cleanly with resolved accounts
    assert client.get(f"/api/v1/finance/{b}/customer-advances", headers=env["viewer"]).status_code == 200
    assert client.get(f"/api/v1/finance/{b}/vendor-prepayments", headers=env["viewer"]).status_code == 200
