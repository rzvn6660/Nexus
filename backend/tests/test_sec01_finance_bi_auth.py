"""Unit & integration security test suite for Phase 1: SEC-01.

Validates authentication and IDOR access control enforcement on:
- Operational Accounting (/api/v1/finance/{business_id}/...)
- Finance Intelligence (/api/v1/finance/intelligence/{business_id}/...)
- Unified Business Intelligence (/api/v1/bi/{business_id}/...)

Test matrix:
1. Unauthenticated requests are rejected with HTTP 401 Unauthorized.
2. Cross-tenant (IDOR) access attempts are rejected with HTTP 403 Forbidden.
3. Non-existent business workspaces return HTTP 404 Not Found.
4. Authorized tenant requests succeed with HTTP 200.
"""

from typing import Any, Generator
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.models.finance.receivables import Invoice, CreditNote
from app.models.finance.intelligence import CFODecisionRecommendation
from app.models.finance.governance import FinanceForecastAccuracyEvaluation
from app.models.bi_unified import BIExecutiveSnapshot, BIPredictiveTrend
from app.models.sale import Sale
from app.models.customer import Customer
from app.models.product import Product
from app.api.v1.endpoints import finance, finance_intelligence, bi
from app.core.database import get_db, get_db_session
from app.services.auth_service import AuthService


TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db_session() -> Generator[Session, None, None]:
    Organization.__table__.create(engine)
    UserIdentity.__table__.create(engine)
    OrganizationMembership.__table__.create(engine)
    Business.__table__.create(engine)
    Customer.__table__.create(engine)
    Product.__table__.create(engine)
    Sale.__table__.create(engine)
    Invoice.__table__.create(engine)
    CreditNote.__table__.create(engine)
    CFODecisionRecommendation.__table__.create(engine)
    FinanceForecastAccuracyEvaluation.__table__.create(engine)
    BIExecutiveSnapshot.__table__.create(engine)
    BIPredictiveTrend.__table__.create(engine)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def test_app(db_session: Session) -> FastAPI:
    app = FastAPI()
    app.include_router(finance.router, prefix="/api/v1/finance")
    app.include_router(finance_intelligence.router, prefix="/api/v1/finance/intelligence")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_db_session] = override_get_db
    return app


@pytest.fixture(scope="module")
def client(test_app: FastAPI) -> Generator[TestClient, None, None]:
    with TestClient(test_app) as c:
        yield c


@pytest.fixture(scope="module")
def two_tenants(db_session: Session) -> dict[str, Any]:
    """Provisions two completely isolated organizations and businesses without bcrypt overhead."""
    # Tenant Alpha
    org_a = Organization(id="org_sec01_alpha", name="Alpha Corp", slug="alpha-corp")
    db_session.add(org_a)
    user_a = UserIdentity(
        id="usr_sec01_alpha",
        email="alpha_owner@alpha.com",
        full_name="Alice Alpha",
        password_hash="test_hash_alpha",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_a)
    mem_a = OrganizationMembership(user_id=user_a.id, organization_id=org_a.id, role="owner")
    db_session.add(mem_a)
    biz_a = Business(
        id="biz_sec01_alpha",
        organization_id=org_a.id,
        name="Alpha Business",
        currency="AED",
        status="active",
    )
    db_session.add(biz_a)

    # Tenant Beta
    org_b = Organization(id="org_sec01_beta", name="Beta Corp", slug="beta-corp")
    db_session.add(org_b)
    user_b = UserIdentity(
        id="usr_sec01_beta",
        email="beta_owner@beta.com",
        full_name="Bob Beta",
        password_hash="test_hash_beta",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_b)
    mem_b = OrganizationMembership(user_id=user_b.id, organization_id=org_b.id, role="owner")
    db_session.add(mem_b)
    biz_b = Business(
        id="biz_sec01_beta",
        organization_id=org_b.id,
        name="Beta Business",
        currency="AED",
        status="active",
    )
    db_session.add(biz_b)
    db_session.commit()

    token_a = AuthService.create_access_token(
        user_id=user_a.id,
        email=user_a.email,
        organization_id=org_a.id,
        business_id=biz_a.id,
    )
    token_b = AuthService.create_access_token(
        user_id=user_b.id,
        email=user_b.email,
        organization_id=org_b.id,
        business_id=biz_b.id,
    )

    return {
        "biz_a_id": biz_a.id,
        "token_a": token_a,
        "biz_b_id": biz_b.id,
        "token_b": token_b,
    }


def test_unauthenticated_access_rejected_on_all_finance_and_bi_routes(
    client: TestClient, two_tenants: dict[str, Any]
):
    biz_a = two_tenants["biz_a_id"]

    # 1. Finance endpoint
    resp = client.get(f"/api/v1/finance/{biz_a}/ar-aging")
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    # 2. Finance invoice creation
    resp = client.post(
        f"/api/v1/finance/{biz_a}/invoices",
        json={"customer_id": "cust-01", "invoice_date": "2026-01-01", "due_date": "2026-01-31", "lines": []},
    )
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    # 3. Finance Intelligence endpoint
    resp = client.get(f"/api/v1/finance/intelligence/{biz_a}/decisions")
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    # 4. Unified BI overview endpoint
    resp = client.get(f"/api/v1/bi/{biz_a}/overview")
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"


def test_cross_tenant_idor_rejected_with_403(client: TestClient, two_tenants: dict[str, Any]):
    biz_a = two_tenants["biz_a_id"]
    token_b = two_tenants["token_b"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Tenant B tries to access Tenant A's AR Aging
    resp = client.get(f"/api/v1/finance/{biz_a}/ar-aging", headers=headers_b)
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"
    assert "Access denied" in resp.json()["detail"]

    # Tenant B tries to access Tenant A's CFO Decisions
    resp = client.get(f"/api/v1/finance/intelligence/{biz_a}/decisions", headers=headers_b)
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"

    # Tenant B tries to access Tenant A's Unified BI Overview
    resp = client.get(f"/api/v1/bi/{biz_a}/overview", headers=headers_b)
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"


def test_nonexistent_business_returns_404(client: TestClient, two_tenants: dict[str, Any]):
    token_a = two_tenants["token_a"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    resp = client.get("/api/v1/finance/nonexistent-biz-id/ar-aging", headers=headers_a)
    assert resp.status_code == 404, f"Expected 404, got {resp.status_code}: {resp.text}"
    assert "does not exist" in resp.json()["detail"]


def test_authorized_access_succeeds(client: TestClient, two_tenants: dict[str, Any]):
    biz_a = two_tenants["biz_a_id"]
    token_a = two_tenants["token_a"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 1. Finance AR Aging for authorized business
    resp = client.get(f"/api/v1/finance/{biz_a}/ar-aging", headers=headers_a)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    # 2. Finance Intelligence Decisions for authorized business
    resp = client.get(f"/api/v1/finance/intelligence/{biz_a}/decisions", headers=headers_a)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    # 3. Unified BI Predictive Trends for authorized business
    resp = client.get(f"/api/v1/bi/{biz_a}/predictive-trends", headers=headers_a)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
