"""WP-4A Backend Tests: GL-Backed Financial Statements & Trial Balance API.

Verifies:
1. Unauthenticated requests return HTTP 401 across all 4 endpoints.
2. Cross-tenant requests return HTTP 403.
3. Empty business ledgers return balanced zeroed statements / empty trial balance.
4. Posted GL journal entries produce exact Income Statement, Balance Sheet, Cash Flow, and Trial Balance figures.
5. Date filters (start_date, end_date, as_of_date) accurately scope results.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import finance
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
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
def wp4a_env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp4a_a", name="WP4A Alpha", slug="wp4a-alpha", status="active")
    org_b = Organization(id="org_wp4a_b", name="WP4A Beta", slug="wp4a-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp4a_a", organization_id=org_a.id, name="Alpha Ledger", currency="AED", status="active")
    biz_empty = Business(id="biz_wp4a_empty", organization_id=org_a.id, name="Empty Ledger", currency="AED", status="active")
    biz_b = Business(id="biz_wp4a_b", organization_id=org_b.id, name="Beta Ledger", currency="AED", status="active")
    db_session.add_all([biz_a, biz_empty, biz_b])
    db_session.flush()

    u_a = UserIdentity(
        id="usr_wp4a_a",
        email="owner@wp4a-a.test",
        full_name="Alpha Owner",
        password_hash="hash",
        is_active=True,
        is_verified=True,
    )
    u_checker = UserIdentity(
        id="usr_wp4a_checker",
        email="checker@wp4a-a.test",
        full_name="Alpha Checker",
        password_hash="hash",
        is_active=True,
        is_verified=True,
    )
    u_b = UserIdentity(
        id="usr_wp4a_b",
        email="owner@wp4a-b.test",
        full_name="Beta Owner",
        password_hash="hash",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([u_a, u_checker, u_b])
    db_session.flush()
    db_session.add_all([
        OrganizationMembership(user_id=u_a.id, organization_id=org_a.id, role="owner"),
        OrganizationMembership(user_id=u_checker.id, organization_id=org_a.id, role="admin"),
        OrganizationMembership(user_id=u_b.id, organization_id=org_b.id, role="owner"),
    ])
    db_session.flush()

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id)
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_empty.id)

    p_jan = AccountingPeriod(
        id="per_wp4a_2026_01",
        business_id=biz_a.id,
        period_code="2026-01",
        period_name="January 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        is_closed=False,
    )
    p_feb = AccountingPeriod(
        id="per_wp4a_2026_02",
        business_id=biz_a.id,
        period_code="2026-02",
        period_name="February 2026",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
        is_closed=False,
    )
    db_session.add_all([p_jan, p_feb])
    db_session.flush()

    acc_cash = ChartOfAccountsService.get_account_by_code(db_session, biz_a.id, "1010")
    acc_sales = ChartOfAccountsService.get_account_by_code(db_session, biz_a.id, "4010")
    acc_opex = ChartOfAccountsService.get_account_by_code(db_session, biz_a.id, "6010")
    assert acc_cash and acc_sales and acc_opex

    # Jan 15: Cash Sale 1,000.00
    je_sale = LedgerService.create_journal_entry(
        db_session,
        biz_a.id,
        entry_date=date(2026, 1, 15),
        accounting_date=date(2026, 1, 15),
        description="Jan Cash Sale",
        source_type="MANUAL",
        lines=[
            {"account_id": acc_cash.id, "debit_amount": Decimal("1000.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": acc_sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("1000.0000")},
        ],
        created_by=u_a.id,
    )
    LedgerService.post_entry(db_session, biz_a.id, je_sale.id, posted_by=u_checker.id, actor_role="admin")

    # Feb 10: Cash Operating Expense 250.00
    je_exp = LedgerService.create_journal_entry(
        db_session,
        biz_a.id,
        entry_date=date(2026, 2, 10),
        accounting_date=date(2026, 2, 10),
        description="Feb Operating Expense",
        source_type="MANUAL",
        lines=[
            {"account_id": acc_opex.id, "debit_amount": Decimal("250.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": acc_cash.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("250.0000")},
        ],
        created_by=u_a.id,
    )
    LedgerService.post_entry(db_session, biz_a.id, je_exp.id, posted_by=u_checker.id, actor_role="admin")
    db_session.commit()

    tok_a = AuthService.create_access_token(user_id=u_a.id, email=u_a.email, organization_id=org_a.id)
    tok_b = AuthService.create_access_token(user_id=u_b.id, email=u_b.email, organization_id=org_b.id)
    return {
        "biz_a": biz_a.id,
        "biz_empty": biz_empty.id,
        "biz_b": biz_b.id,
        "headers_a": {"Authorization": f"Bearer {tok_a}"},
        "headers_b": {"Authorization": f"Bearer {tok_b}"},
    }


def test_wp4a_statements_require_authentication(client: TestClient, wp4a_env: dict[str, Any]) -> None:
    biz = wp4a_env["biz_a"]
    assert client.get(f"/api/v1/finance/{biz}/statements/income-statement?start_date=2026-01-01&end_date=2026-02-28").status_code == 401
    assert client.get(f"/api/v1/finance/{biz}/statements/balance-sheet?as_of_date=2026-02-28").status_code == 401
    assert client.get(f"/api/v1/finance/{biz}/statements/cash-flow?start_date=2026-01-01&end_date=2026-02-28").status_code == 401
    assert client.get(f"/api/v1/finance/{biz}/trial-balance?as_of_date=2026-02-28").status_code == 401


def test_wp4a_statements_enforce_tenant_isolation(client: TestClient, wp4a_env: dict[str, Any]) -> None:
    biz_a = wp4a_env["biz_a"]
    hb = wp4a_env["headers_b"]
    assert client.get(f"/api/v1/finance/{biz_a}/statements/income-statement?start_date=2026-01-01&end_date=2026-02-28", headers=hb).status_code == 403
    assert client.get(f"/api/v1/finance/{biz_a}/statements/balance-sheet?as_of_date=2026-02-28", headers=hb).status_code == 403
    assert client.get(f"/api/v1/finance/{biz_a}/statements/cash-flow?start_date=2026-01-01&end_date=2026-02-28", headers=hb).status_code == 403
    assert client.get(f"/api/v1/finance/{biz_a}/trial-balance?as_of_date=2026-02-28", headers=hb).status_code == 403


def test_wp4a_empty_ledger_returns_zeroed_statements(client: TestClient, wp4a_env: dict[str, Any]) -> None:
    biz = wp4a_env["biz_empty"]
    ha = wp4a_env["headers_a"]

    is_res = client.get(f"/api/v1/finance/{biz}/statements/income-statement?start_date=2026-01-01&end_date=2026-12-31", headers=ha)
    assert is_res.status_code == 200
    assert Decimal(is_res.json()["primary"]["net_income"]) == Decimal(0)

    bs_res = client.get(f"/api/v1/finance/{biz}/statements/balance-sheet?as_of_date=2026-12-31", headers=ha)
    assert bs_res.status_code == 200
    assert bs_res.json()["is_balanced"] is True
    assert Decimal(bs_res.json()["assets"]["total_assets"]) == Decimal(0)

    cf_res = client.get(f"/api/v1/finance/{biz}/statements/cash-flow?start_date=2026-01-01&end_date=2026-12-31", headers=ha)
    assert cf_res.status_code == 200
    assert Decimal(cf_res.json()["primary"]["reconciliation"]["ending_cash_balance"]) == Decimal(0)

    tb_res = client.get(f"/api/v1/finance/{biz}/trial-balance?as_of_date=2026-12-31", headers=ha)
    assert tb_res.status_code == 200
    assert tb_res.json()["is_balanced"] is True
    assert tb_res.json()["line_items"] == []


def test_wp4a_gl_statements_and_date_filters(client: TestClient, wp4a_env: dict[str, Any]) -> None:
    biz = wp4a_env["biz_a"]
    ha = wp4a_env["headers_a"]

    # Full range (Jan 1 - Feb 28): Revenue 1000, Opex 250, Net Income 750
    is_full = client.get(
        f"/api/v1/finance/{biz}/statements/income-statement?start_date=2026-01-01&end_date=2026-02-28",
        headers=ha,
    )
    assert is_full.status_code == 200
    is_data = is_full.json()["primary"]
    assert Decimal(is_data["gross_sales"]) == Decimal("1000.0000")
    assert Decimal(is_data["total_operating_expenses"]) == Decimal("250.0000")
    assert Decimal(is_data["net_income"]) == Decimal("750.0000")

    # Jan-only filter: Revenue 1000, Opex 0, Net Income 1000
    is_jan = client.get(
        f"/api/v1/finance/{biz}/statements/income-statement?start_date=2026-01-01&end_date=2026-01-31",
        headers=ha,
    )
    assert is_jan.status_code == 200
    assert Decimal(is_jan.json()["primary"]["net_income"]) == Decimal("1000.0000")

    # Balance sheet as of Feb 28: Cash 750 == Equity 750, balanced
    bs_res = client.get(
        f"/api/v1/finance/{biz}/statements/balance-sheet?as_of_date=2026-02-28",
        headers=ha,
    )
    assert bs_res.status_code == 200
    bs_data = bs_res.json()
    assert bs_data["is_balanced"] is True
    assert Decimal(bs_data["assets"]["total_assets"]) == Decimal("750.0000")
    assert Decimal(bs_data["total_liabilities_and_equity"]) == Decimal("750.0000")

    # Cash Flow (Jan 1 - Feb 28): Operating inflows 1000, outflows 250, ending cash 750
    cf_res = client.get(
        f"/api/v1/finance/{biz}/statements/cash-flow?start_date=2026-01-01&end_date=2026-02-28",
        headers=ha,
    )
    assert cf_res.status_code == 200
    cf_data = cf_res.json()["primary"]
    assert Decimal(cf_data["cash_flows_from_operating_activities"]["cash_receipts_from_operations"]) == Decimal("1000.0000")
    assert Decimal(cf_data["cash_flows_from_operating_activities"]["cash_paid_for_operations_and_suppliers"]) == Decimal("250.0000")
    assert Decimal(cf_data["reconciliation"]["ending_cash_balance"]) == Decimal("750.0000")

    # Trial Balance as of Feb 28: DR 1250 == CR 1250, accounts 1010, 4010, 6010 present
    tb_res = client.get(
        f"/api/v1/finance/{biz}/trial-balance?as_of_date=2026-02-28",
        headers=ha,
    )
    assert tb_res.status_code == 200
    tb_data = tb_res.json()
    assert tb_data["is_balanced"] is True
    assert Decimal(str(tb_data["total_debits"])) == Decimal("1250.0000")
    assert Decimal(str(tb_data["total_credits"])) == Decimal("1250.0000")
    codes = {row["account_code"] for row in tb_data["line_items"]}
    assert {"1010", "4010", "6010"}.issubset(codes)
