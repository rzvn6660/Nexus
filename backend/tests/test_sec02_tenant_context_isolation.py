"""Unit & integration security test suite for Phase 1: SEC-02.

Validates Tenant Context Isolation across analytics and financial metrics:
1. Unauthenticated requests are rejected with HTTP 401.
2. Active membership accepted with HTTP 200.
3. Inactive/revoked organization membership rejected with HTTP 403 / 400.
4. Suspended/inactive organization rejected with HTTP 403 / 400.
5. Missing business context (user without active workspace) returns HTTP 400.
6. Cross-tenant workspace access attempts (IDOR via X-Business-ID) are rejected with HTTP 403.
7. Tenant data isolation is strictly enforced (no cross-tenant aggregation).
8. Defensive calculator assertions raise ValueError when business_id is missing across all database-backed modules.
9. Legitimate internal agent workflows (AnalyticsService with tenant context) remain functional.
"""

from datetime import datetime, timezone, date
from decimal import Decimal
from typing import Any, Generator
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.customer import Customer
from app.models.product import Product
from app.models.expense import Expense
from app.models.inventory import Inventory
from app.api.v1.endpoints import analytics
from app.core.database import get_db, get_db_session
from app.api.deps import get_db_session as deps_get_db_session
from app.services.auth_service import AuthService
from app.core.auth import get_auth_context, TenantContext
from app.analytics.core.context import AnalysisContext
from app.analytics.service import AnalyticsService
from app.analytics.metrics.financial import FinancialMetricsCalculator
from app.analytics.metrics.expenses import ExpenseAnalyticsCalculator
from app.analytics.customer.cadence import CustomerCadenceAnalyzer
from app.analytics.customer.cohorts import CustomerCohortAnalyzer
from app.analytics.customer.repeat_purchase import RepeatPurchaseAnalyzer
from app.analytics.customer.rfm import RFMAnalyzer
from app.analytics.descriptive.time_series import TimeSeriesAnalyzer
from app.analytics.diagnostic.decomposition import PriceVolumeMixAnalyzer
from app.analytics.diagnostic.variance import VarianceDiagnosticAnalyzer
from app.analytics.inventory.turnover import InventoryTurnoverCalculator
from app.analytics.inventory.stock import InventoryStockAnalyzer
from app.analytics.product.performance import ProductAnalyticsService
from app.analytics.product.velocity import ProductVelocityCalculator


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
    SaleItem.__table__.create(engine)
    Expense.__table__.create(engine)
    Inventory.__table__.create(engine)

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def test_app(db_session: Session) -> FastAPI:
    app = FastAPI()
    app.include_router(analytics.router, prefix="/api/v1/analytics")

    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_db_session] = override_get_db
    app.dependency_overrides[deps_get_db_session] = override_get_db
    return app


@pytest.fixture(scope="module")
def client(test_app: FastAPI) -> Generator[TestClient, None, None]:
    yield TestClient(test_app)


@pytest.fixture(scope="module")
def multi_tenants(db_session: Session) -> dict[str, Any]:
    """Provisions isolated organizations/businesses covering active, revoked, and suspended states."""
    # Tenant Alpha: Active organization & active membership
    org_a = Organization(id="org_sec02_alpha", name="Alpha Corp", slug="alpha-corp", status="active")
    db_session.add(org_a)
    user_a = UserIdentity(
        id="usr_sec02_alpha",
        email="alice@alpha.com",
        full_name="Alice Alpha",
        password_hash="hash_a",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_a)
    mem_a = OrganizationMembership(user_id=user_a.id, organization_id=org_a.id, role="owner")
    db_session.add(mem_a)
    biz_a = Business(
        id="biz_sec02_alpha",
        organization_id=org_a.id,
        name="Alpha Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_a)

    prod_a = Product(
        id=901,
        business_id=biz_a.id,
        sku="SKU-A-SEC02",
        name="Alpha Product",
        category="General",
        subcategory="Standard",
        unit_cost=Decimal("20.00"),
        selling_price=Decimal("50.00"),
        active=True,
    )
    db_session.add(prod_a)
    inv_a = Inventory(
        business_id=biz_a.id,
        product_id=prod_a.id,
        stock_quantity=100,
        reorder_threshold=10,
        warehouse_location="WH-A",
    )
    db_session.add(inv_a)

    # Customer and Sale for Tenant Alpha ($5,000 net sales)
    cust_a = Customer(
        id=901,
        business_id=biz_a.id,
        customer_code="CUST-SEC02-A",
        name="Customer Alpha",
        email="cust_a@alpha.com",
        city="New York",
        customer_segment="Corporate",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust_a)
    sale_a = Sale(
        id=9001,
        business_id=biz_a.id,
        customer_id=cust_a.id,
        transaction_number="TXN-SEC02-A1",
        transaction_date=datetime(2025, 6, 15, 12, 0, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("5000.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("400.00"),
        total_amount=Decimal("5400.00"),
    )
    db_session.add(sale_a)
    sale_item_a = SaleItem(
        sale_id=sale_a.id,
        product_id=prod_a.id,
        quantity=100,
        unit_price=Decimal("50.00"),
        line_total=Decimal("5000.00"),
    )
    db_session.add(sale_item_a)

    # Tenant Beta: Active organization & active membership
    org_b = Organization(id="org_sec02_beta", name="Beta Corp", slug="beta-corp", status="active")
    db_session.add(org_b)
    user_b = UserIdentity(
        id="usr_sec02_beta",
        email="bob@beta.com",
        full_name="Bob Beta",
        password_hash="hash_b",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_b)
    mem_b = OrganizationMembership(user_id=user_b.id, organization_id=org_b.id, role="owner")
    db_session.add(mem_b)
    biz_b = Business(
        id="biz_sec02_beta",
        organization_id=org_b.id,
        name="Beta Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_b)

    # Customer and Sale for Tenant Beta ($12,000 net sales)
    cust_b = Customer(
        id=902,
        business_id=biz_b.id,
        customer_code="CUST-SEC02-B",
        name="Customer Beta",
        email="cust_b@beta.com",
        city="Los Angeles",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust_b)
    sale_b = Sale(
        id=9002,
        business_id=biz_b.id,
        customer_id=cust_b.id,
        transaction_number="TXN-SEC02-B1",
        transaction_date=datetime(2025, 6, 20, 12, 0, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("12000.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("960.00"),
        total_amount=Decimal("12960.00"),
    )
    db_session.add(sale_b)

    # Tenant Charlie: Active organization with NO business workspace
    org_c = Organization(id="org_sec02_charlie", name="Charlie Corp", slug="charlie-corp", status="active")
    db_session.add(org_c)
    user_c = UserIdentity(
        id="usr_sec02_charlie",
        email="charlie@charlie.com",
        full_name="Charlie NoBiz",
        password_hash="hash_c",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_c)
    mem_c = OrganizationMembership(user_id=user_c.id, organization_id=org_c.id, role="member")
    db_session.add(mem_c)

    # Tenant Delta: User Dave with REVOKED membership in active org
    org_d = Organization(id="org_sec02_delta", name="Delta Corp", slug="delta-corp", status="active")
    db_session.add(org_d)
    user_d = UserIdentity(
        id="usr_sec02_delta",
        email="dave@delta.com",
        full_name="Dave Revoked",
        password_hash="hash_d",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_d)
    mem_d = OrganizationMembership(user_id=user_d.id, organization_id=org_d.id, role="revoked")
    db_session.add(mem_d)
    biz_d = Business(
        id="biz_sec02_delta",
        organization_id=org_d.id,
        name="Delta Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_d)

    # Tenant Echo: User Eve with active membership in SUSPENDED org
    org_e = Organization(id="org_sec02_echo", name="Echo Corp", slug="echo-corp", status="suspended")
    db_session.add(org_e)
    user_e = UserIdentity(
        id="usr_sec02_echo",
        email="eve@echo.com",
        full_name="Eve SuspendedOrg",
        password_hash="hash_e",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_e)
    mem_e = OrganizationMembership(user_id=user_e.id, organization_id=org_e.id, role="member")
    db_session.add(mem_e)
    biz_e = Business(
        id="biz_sec02_echo",
        organization_id=org_e.id,
        name="Echo Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_e)

    # Tenant Admin: User with "admin" role
    org_adm = Organization(id="org_sec02_adm", name="Admin Corp", slug="admin-corp", status="active")
    db_session.add(org_adm)
    user_adm = UserIdentity(
        id="usr_sec02_adm",
        email="admin@adm.com",
        full_name="Adam Admin",
        password_hash="hash_adm",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_adm)
    mem_adm = OrganizationMembership(user_id=user_adm.id, organization_id=org_adm.id, role="admin")
    db_session.add(mem_adm)
    biz_adm = Business(
        id="biz_sec02_adm",
        organization_id=org_adm.id,
        name="Admin Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_adm)

    # Tenant Member: User with "member" role
    org_mem = Organization(id="org_sec02_mem", name="Member Corp", slug="member-corp", status="active")
    db_session.add(org_mem)
    user_mem = UserIdentity(
        id="usr_sec02_mem",
        email="member@mem.com",
        full_name="Mary Member",
        password_hash="hash_mem",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_mem)
    mem_mem = OrganizationMembership(user_id=user_mem.id, organization_id=org_mem.id, role="member")
    db_session.add(mem_mem)
    biz_mem = Business(
        id="biz_sec02_mem",
        organization_id=org_mem.id,
        name="Member Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_mem)

    # Tenant Inactive: User with "inactive" role
    org_ina = Organization(id="org_sec02_ina", name="Inactive Corp", slug="inactive-corp", status="active")
    db_session.add(org_ina)
    user_ina = UserIdentity(
        id="usr_sec02_ina",
        email="inactive@ina.com",
        full_name="Ian Inactive",
        password_hash="hash_ina",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_ina)
    mem_ina = OrganizationMembership(user_id=user_ina.id, organization_id=org_ina.id, role="inactive")
    db_session.add(mem_ina)
    biz_ina = Business(
        id="biz_sec02_ina",
        organization_id=org_ina.id,
        name="Inactive Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_ina)

    # Tenant Disabled: User with "disabled" role
    org_dis = Organization(id="org_sec02_dis", name="Disabled Corp", slug="disabled-corp", status="active")
    db_session.add(org_dis)
    user_dis = UserIdentity(
        id="usr_sec02_dis",
        email="disabled@dis.com",
        full_name="Dan Disabled",
        password_hash="hash_dis",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_dis)
    mem_dis = OrganizationMembership(user_id=user_dis.id, organization_id=org_dis.id, role="disabled")
    db_session.add(mem_dis)
    biz_dis = Business(
        id="biz_sec02_dis",
        organization_id=org_dis.id,
        name="Disabled Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_dis)

    # Tenant Unknown: User with unknown/unrecognized role
    org_unk = Organization(id="org_sec02_unk", name="Unknown Corp", slug="unknown-corp", status="active")
    db_session.add(org_unk)
    user_unk = UserIdentity(
        id="usr_sec02_unk",
        email="unknown@unk.com",
        full_name="Uma Unknown",
        password_hash="hash_unk",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_unk)
    mem_unk = OrganizationMembership(user_id=user_unk.id, organization_id=org_unk.id, role="contractor")
    db_session.add(mem_unk)
    biz_unk = Business(
        id="biz_sec02_unk",
        organization_id=org_unk.id,
        name="Unknown Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_unk)

    # Tenant Empty: User with empty role string
    org_emp = Organization(id="org_sec02_emp", name="Empty Corp", slug="empty-corp", status="active")
    db_session.add(org_emp)
    user_emp = UserIdentity(
        id="usr_sec02_emp",
        email="empty@emp.com",
        full_name="Eli Empty",
        password_hash="hash_emp",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user_emp)
    mem_emp = OrganizationMembership(user_id=user_emp.id, organization_id=org_emp.id, role="")
    db_session.add(mem_emp)
    biz_emp = Business(
        id="biz_sec02_emp",
        organization_id=org_emp.id,
        name="Empty Business",
        currency="USD",
        status="active",
    )
    db_session.add(biz_emp)

    db_session.commit()

    token_a = AuthService.create_access_token(user_id=user_a.id, email=user_a.email, organization_id=org_a.id)
    token_b = AuthService.create_access_token(user_id=user_b.id, email=user_b.email, organization_id=org_b.id)
    token_c = AuthService.create_access_token(user_id=user_c.id, email=user_c.email, organization_id=org_c.id)
    token_d = AuthService.create_access_token(user_id=user_d.id, email=user_d.email, organization_id=org_d.id)
    token_e = AuthService.create_access_token(user_id=user_e.id, email=user_e.email, organization_id=org_e.id)
    token_adm = AuthService.create_access_token(user_id=user_adm.id, email=user_adm.email, organization_id=org_adm.id)
    token_mem = AuthService.create_access_token(user_id=user_mem.id, email=user_mem.email, organization_id=org_mem.id)
    token_ina = AuthService.create_access_token(user_id=user_ina.id, email=user_ina.email, organization_id=org_ina.id)
    token_dis = AuthService.create_access_token(user_id=user_dis.id, email=user_dis.email, organization_id=org_dis.id)
    token_unk = AuthService.create_access_token(user_id=user_unk.id, email=user_unk.email, organization_id=org_unk.id)
    token_emp = AuthService.create_access_token(user_id=user_emp.id, email=user_emp.email, organization_id=org_emp.id)

    return {
        "biz_a": biz_a.id,
        "token_a": token_a,
        "user_a": user_a,
        "biz_b": biz_b.id,
        "token_b": token_b,
        "user_b": user_b,
        "token_c": token_c,
        "user_c": user_c,
        "biz_d": biz_d.id,
        "token_d": token_d,
        "user_d": user_d,
        "biz_e": biz_e.id,
        "token_e": token_e,
        "user_e": user_e,
        "biz_adm": biz_adm.id,
        "token_adm": token_adm,
        "user_adm": user_adm,
        "biz_mem": biz_mem.id,
        "token_mem": token_mem,
        "user_mem": user_mem,
        "biz_ina": biz_ina.id,
        "token_ina": token_ina,
        "user_ina": user_ina,
        "biz_dis": biz_dis.id,
        "token_dis": token_dis,
        "user_dis": user_dis,
        "biz_unk": biz_unk.id,
        "token_unk": token_unk,
        "user_unk": user_unk,
        "biz_emp": biz_emp.id,
        "token_emp": token_emp,
        "user_emp": user_emp,
    }


def test_unauthenticated_access_rejected_with_401(client: TestClient, multi_tenants: dict[str, Any]):
    """Anonymous request without Authorization header must be rejected with 401."""
    resp = client.get("/api/v1/analytics/summary")
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    resp_rev = client.get("/api/v1/analytics/revenue")
    assert resp_rev.status_code == 401, f"Expected 401, got {resp_rev.status_code}: {resp_rev.text}"

    resp_prod = client.get("/api/v1/analytics/products")
    assert resp_prod.status_code == 401, f"Expected 401, got {resp_prod.status_code}: {resp_prod.text}"


def test_active_membership_accepted(client: TestClient, multi_tenants: dict[str, Any]):
    """Authenticated user with active membership in active org can query workspace."""
    headers = {
        "Authorization": f"Bearer {multi_tenants['token_a']}",
        "X-Business-ID": multi_tenants["biz_a"],
    }
    resp = client.get("/api/v1/analytics/summary", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_owner_role_accepted(client: TestClient, multi_tenants: dict[str, Any]):
    """User with owner role is accepted."""
    headers = {
        "Authorization": f"Bearer {multi_tenants['token_a']}",
        "X-Business-ID": multi_tenants["biz_a"],
    }
    resp = client.get("/api/v1/analytics/summary", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_admin_role_accepted(client: TestClient, multi_tenants: dict[str, Any]):
    """User with admin role is accepted."""
    headers = {
        "Authorization": f"Bearer {multi_tenants['token_adm']}",
        "X-Business-ID": multi_tenants["biz_adm"],
    }
    resp = client.get("/api/v1/analytics/summary", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_member_role_accepted(client: TestClient, multi_tenants: dict[str, Any]):
    """User with member role is accepted."""
    headers = {
        "Authorization": f"Bearer {multi_tenants['token_mem']}",
        "X-Business-ID": multi_tenants["biz_mem"],
    }
    resp = client.get("/api/v1/analytics/summary", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_inactive_role_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User with inactive role is rejected."""
    # 1. Explicit header attempt
    headers_exp = {
        "Authorization": f"Bearer {multi_tenants['token_ina']}",
        "X-Business-ID": multi_tenants["biz_ina"],
    }
    resp_exp = client.get("/api/v1/analytics/summary", headers=headers_exp)
    assert resp_exp.status_code == 403
    assert "Access denied" in resp_exp.json()["detail"]

    # 2. Fallback attempt without header
    headers_fb = {
        "Authorization": f"Bearer {multi_tenants['token_ina']}",
    }
    resp_fb = client.get("/api/v1/analytics/summary", headers=headers_fb)
    assert resp_fb.status_code == 400
    assert "Tenant context required" in resp_fb.json()["detail"]


def test_revoked_role_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User with revoked role is rejected."""
    # 1. Explicit header attempt
    headers_exp = {
        "Authorization": f"Bearer {multi_tenants['token_d']}",
        "X-Business-ID": multi_tenants["biz_d"],
    }
    resp_exp = client.get("/api/v1/analytics/summary", headers=headers_exp)
    assert resp_exp.status_code == 403
    assert "Access denied" in resp_exp.json()["detail"]

    # 2. Fallback attempt without header
    headers_fb = {
        "Authorization": f"Bearer {multi_tenants['token_d']}",
    }
    resp_fb = client.get("/api/v1/analytics/summary", headers=headers_fb)
    assert resp_fb.status_code == 400
    assert "Tenant context required" in resp_fb.json()["detail"]


def test_disabled_role_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User with disabled role is rejected."""
    # 1. Explicit header attempt
    headers_exp = {
        "Authorization": f"Bearer {multi_tenants['token_dis']}",
        "X-Business-ID": multi_tenants["biz_dis"],
    }
    resp_exp = client.get("/api/v1/analytics/summary", headers=headers_exp)
    assert resp_exp.status_code == 403
    assert "Access denied" in resp_exp.json()["detail"]

    # 2. Fallback attempt without header
    headers_fb = {
        "Authorization": f"Bearer {multi_tenants['token_dis']}",
    }
    resp_fb = client.get("/api/v1/analytics/summary", headers=headers_fb)
    assert resp_fb.status_code == 400
    assert "Tenant context required" in resp_fb.json()["detail"]


def test_unknown_role_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User with unknown/unrecognized role is rejected."""
    # 1. Explicit header attempt
    headers_exp = {
        "Authorization": f"Bearer {multi_tenants['token_unk']}",
        "X-Business-ID": multi_tenants["biz_unk"],
    }
    resp_exp = client.get("/api/v1/analytics/summary", headers=headers_exp)
    assert resp_exp.status_code == 403
    assert "Access denied" in resp_exp.json()["detail"]

    # 2. Fallback attempt without header
    headers_fb = {
        "Authorization": f"Bearer {multi_tenants['token_unk']}",
    }
    resp_fb = client.get("/api/v1/analytics/summary", headers=headers_fb)
    assert resp_fb.status_code == 400
    assert "Tenant context required" in resp_fb.json()["detail"]


def test_empty_role_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User with empty role string is rejected."""
    # 1. Explicit header attempt
    headers_exp = {
        "Authorization": f"Bearer {multi_tenants['token_emp']}",
        "X-Business-ID": multi_tenants["biz_emp"],
    }
    resp_exp = client.get("/api/v1/analytics/summary", headers=headers_exp)
    assert resp_exp.status_code == 403
    assert "Access denied" in resp_exp.json()["detail"]

    # 2. Fallback attempt without header
    headers_fb = {
        "Authorization": f"Bearer {multi_tenants['token_emp']}",
    }
    resp_fb = client.get("/api/v1/analytics/summary", headers=headers_fb)
    assert resp_fb.status_code == 400
    assert "Tenant context required" in resp_fb.json()["detail"]


def test_fallback_resolution_rejects_unauthorized_memberships(client: TestClient, multi_tenants: dict[str, Any]):
    """Fallback business resolution rejects unauthorized memberships across all invalid roles."""
    for token_key in ["token_ina", "token_d", "token_dis", "token_unk", "token_emp"]:
        resp = client.get(
            "/api/v1/analytics/summary",
            headers={"Authorization": f"Bearer {multi_tenants[token_key]}"},
        )
        assert resp.status_code == 400, f"Expected 400 for {token_key}, got {resp.status_code}: {resp.text}"
        assert "Tenant context required" in resp.json()["detail"]


def test_get_auth_context_enforces_membership_allowlist(db_session: Session, multi_tenants: dict[str, Any]):
    """Direct verification that get_auth_context enforces the membership role allowlist."""
    req = Request({"type": "http", "headers": [], "query_string": b""})

    # 1. Authorized roles succeed in fallback
    ctx_owner = get_auth_context(request=req, current_user=multi_tenants["user_a"], db=db_session)
    assert ctx_owner.business.id == multi_tenants["biz_a"]
    assert ctx_owner.role == "owner"

    ctx_admin = get_auth_context(request=req, current_user=multi_tenants["user_adm"], db=db_session)
    assert ctx_admin.business.id == multi_tenants["biz_adm"]
    assert ctx_admin.role == "admin"

    ctx_member = get_auth_context(request=req, current_user=multi_tenants["user_mem"], db=db_session)
    assert ctx_member.business.id == multi_tenants["biz_mem"]
    assert ctx_member.role == "member"

    # 2. Unauthorized roles fail with HTTP 403 in fallback
    for user_key in ["user_ina", "user_d", "user_dis", "user_unk", "user_emp"]:
        with pytest.raises(HTTPException) as exc_info:
            get_auth_context(request=req, current_user=multi_tenants[user_key], db=db_session)
        assert exc_info.value.status_code == 403, f"Expected 403 for {user_key}, got {exc_info.value.status_code}"

    # 3. Unauthorized roles fail with HTTP 403 in explicit business selection
    with pytest.raises(HTTPException) as exc_info:
        get_auth_context(
            request=req,
            current_user=multi_tenants["user_d"],
            x_business_id=multi_tenants["biz_d"],
            db=db_session,
        )
    assert exc_info.value.status_code == 403

    # 4. Authorized user accessing other business fails with HTTP 403 (IDOR)
    with pytest.raises(HTTPException) as exc_info:
        get_auth_context(
            request=req,
            current_user=multi_tenants["user_a"],
            x_business_id=multi_tenants["biz_adm"],
            db=db_session,
        )
    assert exc_info.value.status_code == 403


def test_inactive_or_revoked_membership_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User with revoked membership must be rejected from both explicit and fallback resolution."""
    # 1. Explicit header attempt
    headers_explicit = {
        "Authorization": f"Bearer {multi_tenants['token_d']}",
        "X-Business-ID": multi_tenants["biz_d"],
    }
    resp_explicit = client.get("/api/v1/analytics/summary", headers=headers_explicit)
    assert resp_explicit.status_code == 403
    assert "Access denied" in resp_explicit.json()["detail"]

    # 2. Fallback attempt without header
    headers_fallback = {
        "Authorization": f"Bearer {multi_tenants['token_d']}",
    }
    resp_fallback = client.get("/api/v1/analytics/summary", headers=headers_fallback)
    assert resp_fallback.status_code == 400
    assert "Tenant context required" in resp_fallback.json()["detail"]


def test_suspended_organization_rejected(client: TestClient, multi_tenants: dict[str, Any]):
    """User belonging to a suspended organization must be rejected from accessing workspaces."""
    # 1. Explicit header attempt
    headers_explicit = {
        "Authorization": f"Bearer {multi_tenants['token_e']}",
        "X-Business-ID": multi_tenants["biz_e"],
    }
    resp_explicit = client.get("/api/v1/analytics/summary", headers=headers_explicit)
    assert resp_explicit.status_code == 403
    assert "Access denied" in resp_explicit.json()["detail"]

    # 2. Fallback attempt without header
    headers_fallback = {
        "Authorization": f"Bearer {multi_tenants['token_e']}",
    }
    resp_fallback = client.get("/api/v1/analytics/summary", headers=headers_fallback)
    assert resp_fallback.status_code == 400
    assert "Tenant context required" in resp_fallback.json()["detail"]


def test_missing_business_context_rejected_with_400(client: TestClient, multi_tenants: dict[str, Any]):
    """Authenticated user with no configured business workspace receives 400 Bad Request."""
    headers_c = {"Authorization": f"Bearer {multi_tenants['token_c']}"}
    resp = client.get("/api/v1/analytics/summary", headers=headers_c)
    assert resp.status_code == 400, f"Expected 400, got {resp.status_code}: {resp.text}"
    assert "Tenant context required" in resp.json()["detail"]


def test_cross_tenant_idor_rejected_with_403(client: TestClient, multi_tenants: dict[str, Any]):
    """User A attempting to query Tenant B's analytics via X-Business-ID receives 403 Forbidden."""
    headers_attack = {
        "Authorization": f"Bearer {multi_tenants['token_a']}",
        "X-Business-ID": multi_tenants["biz_b"],
    }
    resp = client.get("/api/v1/analytics/summary", headers=headers_attack)
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"
    assert "Access denied" in resp.json()["detail"]


def test_tenant_data_isolation_enforced(client: TestClient, multi_tenants: dict[str, Any]):
    """
    Verify strict tenant data isolation:
    1. Tenant A receives only $5,000 net sales.
    2. Tenant B receives only $12,000 net sales.
    3. Tenant A without X-Business-ID falls back safely to primary workspace ($5,000).
    4. Cross-tenant summation ($17,000) NEVER occurs.
    """
    # 1. Tenant A with explicit header
    headers_a = {
        "Authorization": f"Bearer {multi_tenants['token_a']}",
        "X-Business-ID": multi_tenants["biz_a"],
    }
    resp_a = client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2025-06-01T00:00:00Z", "date_to": "2025-06-30T23:59:59Z"},
        headers=headers_a,
    )
    assert resp_a.status_code == 200
    data_a = resp_a.json()["data"]
    assert float(data_a["net_sales"]["value"]) == 5000.00

    # 2. Tenant B with explicit header
    headers_b = {
        "Authorization": f"Bearer {multi_tenants['token_b']}",
        "X-Business-ID": multi_tenants["biz_b"],
    }
    resp_b = client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2025-06-01T00:00:00Z", "date_to": "2025-06-30T23:59:59Z"},
        headers=headers_b,
    )
    assert resp_b.status_code == 200
    data_b = resp_b.json()["data"]
    assert float(data_b["net_sales"]["value"]) == 12000.00

    # 3. Tenant A without X-Business-ID (implicit fallback to primary active workspace)
    headers_a_implicit = {
        "Authorization": f"Bearer {multi_tenants['token_a']}",
    }
    resp_a_implicit = client.get(
        "/api/v1/analytics/summary",
        params={"date_from": "2025-06-01T00:00:00Z", "date_to": "2025-06-30T23:59:59Z"},
        headers=headers_a_implicit,
    )
    assert resp_a_implicit.status_code == 200
    data_a_implicit = resp_a_implicit.json()["data"]
    assert float(data_a_implicit["net_sales"]["value"]) == 5000.00


def test_defensive_calculator_assertions_all_modules(db_session: Session):
    """Calculators directly called with missing business_id must raise ValueError."""
    ctx_missing_biz = AnalysisContext(business_id=None)

    # Financial & Expenses
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        FinancialMetricsCalculator.compute_sales_aggregates(db_session, ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        ExpenseAnalyticsCalculator.evaluate(db_session, ctx_missing_biz)

    # Customer modules
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        CustomerCadenceAnalyzer.evaluate(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        CustomerCohortAnalyzer.evaluate(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        RepeatPurchaseAnalyzer.evaluate(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        RFMAnalyzer.evaluate(db_session, context=ctx_missing_biz)

    # Sales & Diagnostic modules
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        TimeSeriesAnalyzer.evaluate(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        PriceVolumeMixAnalyzer.decompose(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        VarianceDiagnosticAnalyzer.analyze_revenue_variance(db_session, context=ctx_missing_biz)

    # Inventory & Product modules
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        InventoryTurnoverCalculator.evaluate(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        InventoryStockAnalyzer.evaluate(db_session, business_id=None)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        ProductAnalyticsService.get_product_rankings(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        ProductAnalyticsService.get_category_breakdown(db_session, context=ctx_missing_biz)
    with pytest.raises(ValueError, match="requires non-empty business_id"):
        ProductVelocityCalculator.evaluate(db_session, context=ctx_missing_biz)


def test_legitimate_internal_agent_workflows_functional(db_session: Session, multi_tenants: dict[str, Any]):
    """AnalyticsService initialized with tenant context executes and returns tenant-isolated metrics."""
    service = AnalyticsService(db_session, business_id=multi_tenants["biz_a"])

    # 1. Financial summary
    ctx_summary = AnalysisContext(
        date_from=datetime(2025, 6, 1, tzinfo=timezone.utc),
        date_to=datetime(2025, 6, 30, tzinfo=timezone.utc),
    )
    summary, evidence = service.get_financial_summary(ctx_summary)
    assert float(summary.net_sales.value) == 5000.00
    assert evidence.metric == "financial_summary"

    # 2. Time series
    ts, _ = service.get_timeseries_analytics(ctx_summary, metric="revenue")
    assert float(ts.total) == 5000.00

    # 3. Repeat purchase rate
    rp, _ = service.get_repeat_purchase_metrics(ctx_summary)
    assert rp.total_customers_with_orders == 1

    # 4. Inventory stock
    inv, _ = service.get_inventory_overview()
    assert inv.total_skus == 1
    assert inv.total_physical_units == 100
