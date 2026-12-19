"""WP-18 Automated Acceptance Tests: Management Intelligence, KPI Catalogue & Data Quality."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import finance, finance_intelligence
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.account import Account
from app.models.finance.journal import JournalEntry, JournalLine
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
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
    org_a = Organization(id="org_wp18_a", name="WP18 Org A", slug="wp18-org-a", status="active")
    org_b = Organization(id="org_wp18_b", name="WP18 Org B", slug="wp18-org-b", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp18_a", organization_id=org_a.id, name="WP18 Biz A", currency="AED", status="active")
    biz_empty = Business(id="biz_wp18_empty", organization_id=org_a.id, name="WP18 Empty", currency="AED", status="active")
    biz_b = Business(id="biz_wp18_b", organization_id=org_b.id, name="WP18 Biz B", currency="AED", status="active")
    db_session.add_all([biz_a, biz_empty, biz_b])
    db_session.flush()

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id, currency="AED")
    period = AccountingPeriod(
        business_id=biz_a.id,
        period_code="2027-01",
        period_name="January 2027",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 31),
        is_closed=False,
    )
    db_session.add(period)

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True)
        m = OrganizationMembership(organization_id=org_id, user_id=uid, role=role)
        db_session.add_all([u, m])
        db_session.flush()
        tok = AuthService.create_access_token(user_id=uid, email=email)
        return {"Authorization": f"Bearer {tok}"}

    maker = mk_user("u_wp18_maker", "maker@wp18.test", org_a.id, "owner")
    checker = mk_user("u_wp18_checker", "checker@wp18.test", org_a.id, "admin")
    viewer = mk_user("u_wp18_viewer", "viewer@wp18.test", org_a.id, "viewer")
    foreign = mk_user("u_wp18_foreign", "foreign@wp18.test", org_b.id, "owner")

    cust = Customer(
        business_id=biz_a.id,
        customer_code="CUST-WP18-1",
        name="WP18 Customer",
        email="cust@wp18.test",
        city="Dubai",
        customer_segment="B2B",
        acquisition_date=date(2027, 1, 1),
    )
    db_session.add(cust)
    db_session.commit()

    return {
        "biz_a": biz_a.id,
        "biz_empty": biz_empty.id,
        "biz_b": biz_b.id,
        "customer_id": cust.id,
        "maker": maker,
        "checker": checker,
        "viewer": viewer,
        "foreign": foreign,
    }


def test_wp18_empty_and_missing_mappings_behavior(client: TestClient, env: dict[str, Any]) -> None:
    b_empty = env["biz_empty"]
    r = client.get(
        f"/api/v1/finance/intelligence/{b_empty}/management-summary?start_date=2027-01-01&end_date=2027-01-31",
        headers=env["viewer"],
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["financial_overview"]["gross_margin_pct"] is None
    assert data["financial_overview"]["current_ratio"] is None
    assert data["working_capital_metrics"]["dso_days"] is None
    assert data["cash_forecast"]["status"] == "UNAVAILABLE"
    coa_chk = next(c for c in data["data_quality"]["checks"] if c["check_id"] == "COA_CONTROL_MAPPINGS")
    assert coa_chk["status"] == "WARN"


def test_wp18_gl_reconciled_management_intelligence_kpis_and_rbac(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_a"]

    # Create & issue an invoice (500.00, due 2027-01-10 -> overdue by 2027-01-31)
    r_inv = client.post(
        f"/api/v1/finance/{b}/invoices",
        json={
            "customer_id": env["customer_id"],
            "invoice_date": "2027-01-05",
            "due_date": "2027-01-10",
            "currency": "AED",
            "lines": [{"description": "Service", "quantity": "1", "unit_price": "500.00", "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    assert r_inv.status_code == 201, r_inv.text
    inv_id = r_inv.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/invoices/{inv_id}/issue", headers=env["checker"]).status_code == 200

    # Create a DRAFT invoice (must NOT appear in GL revenue or AR control reconciliation!)
    r_draft = client.post(
        f"/api/v1/finance/{b}/invoices",
        json={
            "customer_id": env["customer_id"],
            "invoice_date": "2027-01-15",
            "due_date": "2027-02-15",
            "currency": "AED",
            "lines": [{"description": "Draft", "quantity": "1", "unit_price": "999.00", "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    assert r_draft.status_code == 201

    # Record & approve Customer Advance (200.00 -> Dr 1020 / Cr 2150)
    r_adv = client.post(
        f"/api/v1/finance/{b}/customer-advances",
        json={"customer_id": env["customer_id"], "receipt_date": "2027-01-12", "amount": "200.00", "currency": "AED"},
        headers=env["maker"],
    )
    assert r_adv.status_code == 201
    assert client.post(f"/api/v1/finance/{b}/customer-advances/{r_adv.json()['id']}/approve", headers=env["checker"]).status_code == 200

    # Post OpEx journal (100.00 -> Dr 6060 / Cr 1020)
    exp_acc = db_session.execute(select(Account).where(Account.business_id == b, Account.account_code == "6060")).scalar_one()
    bank_acc = db_session.execute(select(Account).where(Account.business_id == b, Account.account_code == "1020")).scalar_one()
    je = LedgerService.create_journal_entry(
        db_session,
        business_id=b,
        entry_date=date(2027, 1, 14),
        accounting_date=date(2027, 1, 14),
        description="Admin expense",
        lines=[
            {"account_id": exp_acc.id, "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": bank_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
        ],
        created_by="u_wp18_maker",
    )
    LedgerService.post_entry(
        db_session, business_id=b, entry_id=je.id, posted_by="u_wp18_checker", rationale="OpEx", actor_role="admin", is_system_origin=True
    )
    db_session.commit()

    # Create & approve Budget (Rev 400, Exp 150 for Jan 2027)
    r_bud = client.post(
        f"/api/v1/finance/intelligence/{b}/budgets",
        json={
            "name": "FY2027 Plan",
            "fiscal_year": 2027,
            "currency": "AED",
            "lines": [
                {"account_category": "REVENUE", "period_month": 1, "budgeted_amount": "400.00"},
                {"account_category": "OPEX", "period_month": 1, "budgeted_amount": "150.00"},
            ],
        },
        headers=env["maker"],
    )
    assert r_bud.status_code == 201, r_bud.text
    bud_id = r_bud.json()["id"]
    assert client.post(f"/api/v1/finance/intelligence/{b}/budgets/{bud_id}/approve", json={"rationale": "Approved"}, headers=env["checker"]).status_code == 200
    assert len(client.get(f"/api/v1/finance/intelligence/{b}/budgets", headers=env["viewer"]).json()["budgets"]) == 1

    # Verify Management Summary matches independent SQL
    ms = client.get(
        f"/api/v1/finance/intelligence/{b}/management-summary?start_date=2027-01-01&end_date=2027-01-31",
        headers=env["viewer"],
    )
    assert ms.status_code == 200, ms.text
    body = ms.json()
    fo = body["financial_overview"]
    assert Decimal(fo["revenue"]) == Decimal("500.0000")
    assert Decimal(fo["operating_expenses"]) == Decimal("100.0000")
    assert Decimal(fo["net_profit"]) == Decimal("400.0000")
    assert Decimal(fo["accounts_receivable"]) == Decimal("500.0000")
    assert Decimal(fo["customer_advances_2150"]) == Decimal("200.0000")
    assert Decimal(fo["cash_and_bank"]) == Decimal("100.0000")

    # Independent SQL check of total posted debits == credits
    dr_cr = db_session.execute(
        select(func.sum(JournalLine.debit_amount), func.sum(JournalLine.credit_amount))
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED")
    ).one()
    assert Decimal(str(dr_cr[0])) == Decimal(str(dr_cr[1]))

    # Overdue AR attention & Data Quality PASS (draft excluded cleanly)
    assert any(a["category"] == "OVERDUE_RECEIVABLES" for a in body["management_attention"])
    assert body["data_quality"]["overall_status"] == "PASS"
    assert body["cash_forecast"]["status"] == "AVAILABLE"
    assert Decimal(body["cash_forecast"]["expected_ar_receipts"]) == Decimal("500.0000")

    # KPI Catalogue
    kc = client.get(
        f"/api/v1/finance/intelligence/{b}/kpi-catalogue?start_date=2027-01-01&end_date=2027-01-31",
        headers=env["viewer"],
    )
    assert kc.status_code == 200
    assert len(kc.json()["kpis"]) == 10

    # Cross-tenant isolation & invalid date range
    assert client.get(f"/api/v1/finance/intelligence/{b}/management-summary", headers=env["foreign"]).status_code == 403
    assert (
        client.get(
            f"/api/v1/finance/intelligence/{b}/management-summary?start_date=2027-02-01&end_date=2027-01-01",
            headers=env["viewer"],
        ).status_code
        == 400
    )
