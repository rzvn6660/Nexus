"""NEXUS Finance Brain — R0 Financial Authorization, RBAC & Authenticated Actor Identity Tests.

Covers every required verification category:
1. Unauthenticated access rejection (HTTP 401)
2. Viewer role strictly read-only (200 on reads without BI snapshot write, 403 on mutations)
3. Member role restricted to reads (403 on operational writes, postings, approvals, governance)
4. Owner role permitted across operational, approval, and owner-only governance routes
5. Admin role permitted for operational/approvals, rejected 403 on owner-only governance
6. Cross-tenant IDOR rejection (HTTP 403)
7. Cross-business isolation (multi-business within org vs foreign org, suspended org, archived biz)
8. Spoofed actor identity blocked / overwritten by authenticated principal
9. Missing actor identity rejected cleanly at API (401) and service boundaries
10. Authorized financial approvals & authentic FinancialAuditEvent attribution
11. Unauthorized financial approvals rejected (403)
12. Journal posting, operational subledgers, and period-close/reopen protection
13. Regression of legitimate read endpoints across Finance, Intelligence, and BI
"""

from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import bi, finance, finance_intelligence
from app.core.auth import (
    require_finance_approver,
    require_finance_operator,
    require_finance_owner,
    require_finance_read,
)
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.bi_unified import BIExecutiveSnapshot
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.intelligence import (
    CFODecisionRecommendation,
    FinancialBudget,
    FinancialForecast,
)
from app.models.finance.journal import JournalEntry
from app.models.finance.period import AccountingPeriod
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.cfo_decision_engine import CFODecisionEngine, CFODecisionError
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.forecast_tracking_service import (
    ForecastTrackingError,
    ForecastTrackingService,
)
from app.services.finance.fpa_budgeting_service import FPABudgetError, FPABudgetingService
from app.services.finance.ledger_service import LedgerError, LedgerService
from app.services.finance.period_closing_service import PeriodCloseError, PeriodClosingService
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
    app.include_router(bi.router, prefix="/api/v1/bi")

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
def r0_env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_r0_alpha", name="R0 Alpha", slug="r0-alpha", status="active")
    org_b = Organization(id="org_r0_beta", name="R0 Beta", slug="r0-beta", status="active")
    org_susp = Organization(id="org_r0_susp", name="R0 Suspended", slug="r0-susp", status="suspended")
    db_session.add_all([org_a, org_b, org_susp])
    db_session.flush()

    biz_a1 = Business(id="biz_r0_a1", organization_id=org_a.id, name="Alpha Primary", currency="AED", status="active")
    biz_a2 = Business(id="biz_r0_a2", organization_id=org_a.id, name="Alpha Secondary", currency="AED", status="active")
    biz_arch = Business(id="biz_r0_arch", organization_id=org_a.id, name="Alpha Archived", currency="AED", status="archived")
    biz_b = Business(id="biz_r0_b", organization_id=org_b.id, name="Beta Primary", currency="AED", status="active")
    biz_susp = Business(id="biz_r0_susp", organization_id=org_susp.id, name="Suspended Biz", currency="AED", status="active")
    db_session.add_all([biz_a1, biz_a2, biz_arch, biz_b, biz_susp])
    db_session.flush()

    def mk_user(uid: str, email: str, name: str, org_id: str, role: str) -> tuple[UserIdentity, dict[str, str]]:
        u = UserIdentity(
            id=uid,
            email=email,
            full_name=name,
            password_hash="test_hash",
            is_active=True,
            is_verified=True,
        )
        db_session.add(u)
        db_session.flush()
        db_session.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        token = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u, {"Authorization": f"Bearer {token}"}

    u_owner, h_owner = mk_user("usr_r0_owner", "owner@r0.test", "Olivia Owner", org_a.id, "owner")
    u_admin, h_admin = mk_user("usr_r0_admin", "admin@r0.test", "Adam Admin", org_a.id, "admin")
    _u_member, h_member = mk_user("usr_r0_member", "member@r0.test", "Mia Member", org_a.id, "member")
    _u_viewer, h_viewer = mk_user("usr_r0_viewer", "viewer@r0.test", "Victor Viewer", org_a.id, "viewer")
    _u_comp, h_comp = mk_user("usr_r0_comp", "comp@r0.test", "Clara Compliance", org_a.id, "compliance_officer")
    _u_revoked, h_revoked = mk_user("usr_r0_revoked", "rev@r0.test", "Rex Revoked", org_a.id, "revoked")
    _u_other, h_other = mk_user("usr_r0_other", "other@r0.test", "Oscar Beta", org_b.id, "owner")
    _u_susp, h_susp = mk_user("usr_r0_susp", "susp@r0.test", "Sam Suspended", org_susp.id, "owner")
    db_session.flush()

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a1.id, currency="AED")
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a2.id, currency="AED")

    p_a1 = AccountingPeriod(
        id="per_r0_a1_nov",
        business_id=biz_a1.id,
        period_code="2026-11",
        period_name="Nov 2026",
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        is_closed=False,
    )
    db_session.add(p_a1)
    db_session.flush()

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_a1.id, "1010")
    rev = ChartOfAccountsService.get_account_by_code(db_session, biz_a1.id, "4010")
    exp_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_a1.id, "6060")
    assert cash and rev and exp_acc

    je = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_a1.id,
        entry_date=date(2026, 11, 5),
        accounting_date=date(2026, 11, 5),
        description="Seed posted entry",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("5000.00"), "credit_amount": Decimal("0.00")},
            {"account_id": rev.id, "debit_amount": Decimal("0.00"), "credit_amount": Decimal("5000.00")},
        ],
        created_by=u_owner.id,
    )
    LedgerService.post_entry(db_session, biz_a1.id, je.id, posted_by=u_admin.id, actor_role="admin")

    cust = Customer(
        business_id=biz_a1.id,
        customer_code="CUST-R0-1",
        name="R0 Customer",
        email="cust@r0.test",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2026, 11, 1),
    )
    prod = Product(
        business_id=biz_a1.id,
        sku="SKU-R0-1",
        name="R0 SKU",
        category="General",
        subcategory="Std",
        unit_cost=Decimal("10.00"),
        selling_price=Decimal("25.00"),
        active=True,
    )
    db_session.add_all([cust, prod])
    db_session.flush()

    dec_approve = CFODecisionRecommendation(
        id="dec_r0_approve",
        business_id=biz_a1.id,
        title="Optimize vendor terms",
        business_problem="DPO below peer median",
        financial_evidence={"dpo": 18},
        supporting_calculations={"benefit": 5000},
        approval_status="PENDING_APPROVAL",
    )
    dec_reject = CFODecisionRecommendation(
        id="dec_r0_reject",
        business_id=biz_a1.id,
        title="High-risk credit line",
        business_problem="Excess interest burden",
        financial_evidence={"rate": 0.19},
        supporting_calculations={"cost": 9000},
        approval_status="PENDING_APPROVAL",
    )
    dec_impl = CFODecisionRecommendation(
        id="dec_r0_impl",
        business_id=biz_a1.id,
        title="Renegotiate freight tier",
        business_problem="Freight margin squeeze",
        financial_evidence={"freight_pct": 0.09},
        supporting_calculations={"saving": 2500},
        approval_status="APPROVED",
        approved_by=u_owner.id,
        approved_at=datetime.now(UTC),
    )
    budget = FinancialBudget(
        id="bud_r0_1",
        business_id=biz_a1.id,
        name="FY26 Operating Plan",
        fiscal_year=2026,
        budget_type="ANNUAL",
        version=1,
        status="DRAFT",
        currency="AED",
    )
    forecast = FinancialForecast(
        id="fc_r0_1",
        business_id=biz_a1.id,
        name="Base Cash Forecast",
        forecast_type="THIRTEEN_WEEK_CASH",
        start_date=date(2026, 11, 1),
        end_date=date(2027, 1, 31),
        scenario_name="BASE",
        assumptions_payload={"growth": 0.05},
    )
    db_session.add_all([dec_approve, dec_reject, dec_impl, budget, forecast])
    db_session.commit()

    return {
        "biz_a1": biz_a1.id,
        "biz_a2": biz_a2.id,
        "biz_arch": biz_arch.id,
        "biz_b": biz_b.id,
        "biz_susp": biz_susp.id,
        "period_id": p_a1.id,
        "exp_acct_id": exp_acc.id,
        "cust_id": cust.id,
        "prod_id": prod.id,
        "dec_approve_id": dec_approve.id,
        "dec_reject_id": dec_reject.id,
        "dec_impl_id": dec_impl.id,
        "budget_id": budget.id,
        "forecast_id": forecast.id,
        "u_owner": u_owner,
        "u_admin": u_admin,
        "h_owner": h_owner,
        "h_admin": h_admin,
        "h_member": h_member,
        "h_viewer": h_viewer,
        "h_comp": h_comp,
        "h_revoked": h_revoked,
        "h_other": h_other,
        "h_susp": h_susp,
    }


def test_01_unauthenticated_rejected_401(client: TestClient, r0_env: dict[str, Any]) -> None:
    b = r0_env["biz_a1"]
    p = r0_env["period_id"]
    for method, url, body in [
        ("GET", f"/api/v1/finance/{b}/statements/balance-sheet", None),
        ("POST", f"/api/v1/finance/{b}/suppliers", {"supplier_name": "Anon"}),
        ("POST", f"/api/v1/finance/{b}/periods/{p}/close", {"force": True}),
        ("POST", f"/api/v1/finance/{b}/periods/{p}/reopen", {"justification": "Unauthorized attempt"}),
        ("POST", f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_approve_id']}/approve", {}),
        ("GET", f"/api/v1/bi/{b}/overview", None),
    ]:
        r = client.request(method, url, json=body)
        assert r.status_code == 401, f"{method} {url} -> {r.status_code}: {r.text}"


def test_02_and_03_viewer_and_member_read_only_enforced(
    client: TestClient, db_session: Session, r0_env: dict[str, Any]
) -> None:
    b = r0_env["biz_a1"]
    p = r0_env["period_id"]
    before_snaps = db_session.execute(
        select(func.count(BIExecutiveSnapshot.id)).where(BIExecutiveSnapshot.business_id == b)
    ).scalar_one()

    for role_name, headers in [
        ("viewer", r0_env["h_viewer"]),
        ("member", r0_env["h_member"]),
        ("compliance_officer", r0_env["h_comp"]),
    ]:
        # Legitimate reads allowed
        for read_url in [
            f"/api/v1/finance/{b}/statements/income-statement?start_date=2026-11-01&end_date=2026-11-30",
            f"/api/v1/finance/{b}/statements/balance-sheet",
            f"/api/v1/finance/{b}/statements/cash-flow?start_date=2026-11-01&end_date=2026-11-30",
            f"/api/v1/finance/{b}/ar-aging",
            f"/api/v1/finance/{b}/ap-aging",
            f"/api/v1/finance/{b}/inventory/reconciliation",
            f"/api/v1/finance/{b}/fixed-assets/reconciliation",
            f"/api/v1/finance/{b}/periods/{p}/pre-close-checks",
            f"/api/v1/finance/intelligence/{b}/decisions",
            f"/api/v1/finance/intelligence/{b}/lineage/EXECUTIVE_REPORT/brief_1",
            f"/api/v1/finance/intelligence/{b}/forecast-vs-actual/{r0_env['forecast_id']}",
            f"/api/v1/bi/{b}/overview",
            f"/api/v1/bi/{b}/predictive-trends",
            f"/api/v1/bi/{b}/customer-performance",
            f"/api/v1/bi/{b}/retention-bridge",
        ]:
            resp = client.get(read_url, headers=headers)
            assert resp.status_code == 200, f"{role_name} GET {read_url} failed: {resp.status_code} {resp.text}"

        # Read-only BI overview must NOT mutate snapshots table
        after_snaps = db_session.execute(
            select(func.count(BIExecutiveSnapshot.id)).where(BIExecutiveSnapshot.business_id == b)
        ).scalar_one()
        assert after_snaps == before_snaps, f"{role_name} persisted BI snapshot unexpectedly!"

        # All mutating / consequential POSTs MUST fail with 403
        for url, payload in [
            (f"/api/v1/finance/{b}/suppliers", {"supplier_name": f"{role_name} Co"}),
            (
                f"/api/v1/finance/{b}/invoices",
                {
                    "customer_id": r0_env["cust_id"],
                    "invoice_date": "2026-11-10",
                    "due_date": "2026-12-10",
                    "lines": [{"description": "Item", "quantity": "1", "unit_price": "100.00", "tax_rate": "0.05"}],
                },
            ),
            (
                f"/api/v1/finance/{b}/expenses",
                {
                    "expense_date": "2026-11-10",
                    "category": "Software",
                    "description": "Unauth test",
                    "amount": "50.00",
                    "tax_amount": "0.00",
                },
            ),
            (
                f"/api/v1/finance/{b}/inventory/receipts",
                {"product_id": r0_env["prod_id"], "quantity": 5, "unit_cost": "10.00"},
            ),
            (f"/api/v1/finance/{b}/periods/{p}/close", {"force": True}),
            (f"/api/v1/finance/{b}/periods/{p}/reopen", {"justification": "Unprivileged reopen attempt"}),
            (
                f"/api/v1/finance/intelligence/{b}/budgets",
                {"name": "Unauth", "fiscal_year": 2026, "lines": []},
            ),
            (f"/api/v1/finance/intelligence/{b}/budgets/{r0_env['budget_id']}/approve", {"approver_name": "Spoof"}),
            (
                f"/api/v1/finance/intelligence/{b}/health-radar",
                {"period_start": "2026-11-01", "period_end": "2026-11-30"},
            ),
            (f"/api/v1/finance/intelligence/{b}/quality-gate/evaluate", {"gate_type": "INTELLIGENCE_PREFLIGHT"}),
            (
                f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_approve_id']}/approve",
                {"approver_name": "Impersonated_CEO", "force_stale": True},
            ),
            (
                f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_reject_id']}/reject",
                {"rejection_reason": "Not allowed"},
            ),
            (
                f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_impl_id']}/implement",
                {"implementation_notes": "Not allowed"},
            ),
            (
                f"/api/v1/finance/intelligence/{b}/forecasts/{r0_env['forecast_id']}/revision",
                {
                    "original_forecast_id": r0_env["forecast_id"],
                    "revision_reason": "Unauth rev",
                    "new_assumptions": {"growth": 0.1},
                },
            ),
        ]:
            resp = client.post(url, json=payload, headers=headers)
            assert resp.status_code == 403, f"{role_name} POST {url} -> {resp.status_code}: {resp.text}"


def test_04_cross_tenant_cross_business_and_suspended_archived_isolation(
    client: TestClient, r0_env: dict[str, Any]
) -> None:
    # Org B owner cannot touch Org A business
    r_idor = client.get(f"/api/v1/finance/{r0_env['biz_a1']}/ar-aging", headers=r0_env["h_other"])
    assert r_idor.status_code == 403

    # Org A owner CAN access second business in same Org A
    r_a2 = client.get(f"/api/v1/finance/{r0_env['biz_a2']}/ar-aging", headers=r0_env["h_owner"])
    assert r_a2.status_code == 200

    # Archived business blocked even for Org A owner
    r_arch = client.get(f"/api/v1/finance/{r0_env['biz_arch']}/ar-aging", headers=r0_env["h_owner"])
    assert r_arch.status_code == 403

    # Suspended org blocked
    r_susp = client.get(f"/api/v1/finance/{r0_env['biz_susp']}/ar-aging", headers=r0_env["h_susp"])
    assert r_susp.status_code == 403

    # Revoked role blocked
    r_rev = client.get(f"/api/v1/finance/{r0_env['biz_a1']}/ar-aging", headers=r0_env["h_revoked"])
    assert r_rev.status_code == 403


def test_05_admin_and_owner_rbacs_with_authentic_actor_and_anti_spoofing(
    client: TestClient, db_session: Session, r0_env: dict[str, Any]
) -> None:
    b = r0_env["biz_a1"]
    p = r0_env["period_id"]
    admin_id = r0_env["u_admin"].id
    owner_id = r0_env["u_owner"].id

    # Admin is blocked (403) from owner-only governance routes
    for url, payload in [
        (f"/api/v1/finance/{b}/periods/{p}/reopen", {"justification": "Admin cannot reopen period"}),
        (f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_approve_id']}/approve", {"approver_name": "Admin"}),
        (f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_reject_id']}/reject", {"rejection_reason": "Admin"}),
    ]:
        r = client.post(url, json=payload, headers=r0_env["h_admin"])
        assert r.status_code == 403, f"Admin should get 403 on {url}, got {r.status_code}"

    # Admin CAN create supplier + bill + approve bill; GL & Journal must bind admin_id + role="admin"
    r_sup = client.post(
        f"/api/v1/finance/{b}/suppliers",
        json={"supplier_name": "R0 Verified Vendor"},
        headers=r0_env["h_admin"],
    )
    assert r_sup.status_code == 201
    sup_id = r_sup.json()["id"]

    r_bill = client.post(
        f"/api/v1/finance/{b}/vendor-bills",
        json={
            "supplier_id": sup_id,
            "bill_number": "BILL-R0-001",
            "bill_date": "2026-11-12",
            "due_date": "2026-12-12",
            "tax_policy_reference": "UAE-VAT-STD-5PCT",
            "lines": [
                {
                    "description": "Audit software",
                    "quantity": "1",
                    "unit_price": "1000.00",
                    "tax_rate": "0.0500",
                    "account_id": r0_env["exp_acct_id"],
                }
            ],
        },
        headers=r0_env["h_admin"],
    )
    assert r_bill.status_code == 201
    bill_id = r_bill.json()["id"]

    r_app = client.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=r0_env["h_owner"])
    assert r_app.status_code == 200
    je_id = r_app.json()["journal_entry_id"]

    db_session.expire_all()
    bill_je = db_session.get(JournalEntry, je_id)
    assert bill_je is not None
    assert bill_je.posted_by == owner_id
    bill_audit = db_session.execute(
        select(FinancialAuditEvent).where(FinancialAuditEvent.target_id == je_id)
    ).scalar_one()
    assert bill_audit.actor_id == owner_id
    assert bill_audit.actor_role == "owner"

    # Admin approves budget WITH spoofed payload approver_name -> DB must store admin_id, NEVER "Spoofed_Board_Chair"
    r_bud_app = client.post(
        f"/api/v1/finance/intelligence/{b}/budgets/{r0_env['budget_id']}/approve",
        json={"approver_name": "Spoofed_Board_Chair"},
        headers=r0_env["h_admin"],
    )
    assert r_bud_app.status_code == 200
    assert r_bud_app.json()["approved_by"] == admin_id

    # Admin closes period -> closed_by & audit MUST store admin_id + actor_role="admin" (NOT cfo_controller/controller)
    r_close = client.post(f"/api/v1/finance/{b}/periods/{p}/close", json={"force": True}, headers=r0_env["h_admin"])
    assert r_close.status_code == 200
    assert r_close.json()["closed_by"] == admin_id
    close_audit = db_session.execute(
        select(FinancialAuditEvent).where(
            FinancialAuditEvent.target_id == p,
            FinancialAuditEvent.event_category == "PERIOD_CLOSE",
        )
    ).scalar_one()
    assert close_audit.actor_id == admin_id
    assert close_audit.actor_role == "admin"

    # Owner reopens closed period -> audit stores owner_id + actor_role="owner" (NOT literal "owner")
    r_reopen = client.post(
        f"/api/v1/finance/{b}/periods/{p}/reopen",
        json={"justification": "Owner-authorized year-end audit adjustment."},
        headers=r0_env["h_owner"],
    )
    assert r_reopen.status_code == 200
    reopen_audit = db_session.execute(
        select(FinancialAuditEvent).where(
            FinancialAuditEvent.target_id == p,
            FinancialAuditEvent.event_category == "PERIOD_REOPEN",
        )
    ).scalar_one()
    assert reopen_audit.actor_id == owner_id
    assert reopen_audit.actor_role == "owner"

    # Owner approves committed CFO decision WITHOUT force_stale and WITH spoofed approver_name -> DB stores owner_id
    dec_fresh = CFODecisionRecommendation(
        id="dec_r0_approve_fresh",
        business_id=b,
        title="Fresh approval decision",
        business_problem="Verify owner-only anti-spoof approval",
        financial_evidence={"dpo": 20},
        supporting_calculations={"benefit": 1000},
        approval_status="PENDING_APPROVAL",
        created_at=datetime.now(UTC),
    )
    db_session.add(dec_fresh)
    db_session.commit()
    db_session.expire_all()
    r_dec_app = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_fresh.id}/approve",
        json={"approver_name": "Impersonated_External_Auditor"},
        headers=r0_env["h_owner"],
    )
    assert r_dec_app.status_code == 200
    assert r_dec_app.json()["approved_by"] == owner_id

    # Admin implements pre-approved CFO decision WITH spoofed implemented_by -> DB stores admin_id
    r_dec_impl = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_impl_id']}/implement",
        json={"implemented_by": "Spoofed_Implementer", "implementation_notes": "Executed contract update."},
        headers=r0_env["h_admin"],
    )
    assert r_dec_impl.status_code == 200
    assert r_dec_impl.json()["implemented_by"] == admin_id

    # Owner rejects second decision WITH spoofed rejector_name -> DB stores owner_id
    r_dec_rej = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{r0_env['dec_reject_id']}/reject",
        json={"rejection_reason": "Excess APR", "rejector_name": "Fake_Rejector"},
        headers=r0_env["h_owner"],
    )
    assert r_dec_rej.status_code == 200
    assert owner_id in (r_dec_rej.json()["outcome_tracked"] or "")
    assert "Fake_Rejector" not in (r_dec_rej.json()["outcome_tracked"] or "")

    # Owner revises forecast WITH spoofed revised_by -> DB stores owner_id
    r_fc_rev = client.post(
        f"/api/v1/finance/intelligence/{b}/forecasts/{r0_env['forecast_id']}/revision",
        json={
            "original_forecast_id": r0_env["forecast_id"],
            "revision_reason": "Updated Q4 pipeline",
            "revised_by": "Spoofed_Analyst",
            "new_assumptions": {"growth": 0.08},
        },
        headers=r0_env["h_owner"],
    )
    assert r_fc_rev.status_code == 200
    assert r_fc_rev.json()["revised_by"] == owner_id

    # Owner BI overview commits snapshot; pure compute POSTs work cleanly
    snaps_before = db_session.execute(
        select(func.count(BIExecutiveSnapshot.id)).where(BIExecutiveSnapshot.business_id == b)
    ).scalar_one()
    r_bi = client.get(f"/api/v1/bi/{b}/overview", headers=r0_env["h_owner"])
    assert r_bi.status_code == 200
    snaps_after = db_session.execute(
        select(func.count(BIExecutiveSnapshot.id)).where(BIExecutiveSnapshot.business_id == b)
    ).scalar_one()
    assert snaps_after == snaps_before + 1

    r_3s = client.post(
        f"/api/v1/finance/intelligence/{b}/three-statement-model",
        json={"base_revenue": "100000.00", "revenue_growth_rate": "0.10", "cogs_percent_of_rev": "0.40", "opex_percent_of_rev": "0.25", "projection_years": 3},
        headers=r0_env["h_member"],
    )
    assert r_3s.status_code == 200


def test_06_missing_or_blank_actor_rejected_at_service_boundaries(
    db_session: Session, r0_env: dict[str, Any]
) -> None:
    b = r0_env["biz_a1"]
    with pytest.raises(LedgerError):
        LedgerService.resolve_actor_identity("   ", "admin", "fallback", LedgerError)
    with pytest.raises(PeriodCloseError):
        PeriodClosingService.close_period(db_session, b, r0_env["period_id"], closed_by="   ", force=True)
    with pytest.raises(PeriodCloseError):
        PeriodClosingService.reopen_period(
            db_session, b, r0_env["period_id"], reopened_by="  ", justification="Valid reason text"
        )
    with pytest.raises(FPABudgetError):
        FPABudgetingService.approve_budget(db_session, b, r0_env["budget_id"], approver_name="")
    with pytest.raises(CFODecisionError):
        CFODecisionEngine.approve_decision(db_session, b, r0_env["dec_approve_id"], approver_name=" ")
    with pytest.raises(CFODecisionError):
        CFODecisionEngine.record_outcome(db_session, b, r0_env["dec_impl_id"], "notes", implemented_by="")
    with pytest.raises(ForecastTrackingError):
        ForecastTrackingService.record_forecast_revision(
            db_session, b, r0_env["forecast_id"], "reason", revised_by=" ", new_assumptions={}
        )


def test_07_all_60_routes_rbac_dependencies_and_remaining_workflows(
    client: TestClient, db_session: Session, r0_env: dict[str, Any]
) -> None:
    """Verify static RBAC dependency wiring on all 60 routes plus remaining HTTP operational workflows."""
    expected_deps = {
        require_finance_read,
        require_finance_operator,
        require_finance_approver,
        require_finance_owner,
    }
    total_routes = 0
    for router_obj, expected_count in [
        (finance.router, 151),
        (finance_intelligence.router, 30),
        (bi.router, 19),
    ]:
        api_routes = [r for r in router_obj.routes if hasattr(r, "dependant")]
        assert len(api_routes) == expected_count
        total_routes += len(api_routes)
        for route in api_routes:
            dep_calls = {d.call for d in route.dependant.dependencies}
            assert dep_calls & expected_deps, f"Route {route.path} missing explicit R0 finance dependency!"
    assert total_routes == 200

    # Verify exact RBAC dependencies on the 4 WP-15 invoice lifecycle routes
    wp15_expected = {
        ("GET", "/{business_id}/invoices/{invoice_id}"): require_finance_read,
        ("PATCH", "/{business_id}/invoices/{invoice_id}"): require_finance_operator,
        ("POST", "/{business_id}/invoices/{invoice_id}/cancel"): require_finance_operator,
        ("POST", "/{business_id}/invoices/{invoice_id}/reverse"): require_finance_approver,
    }
    for route in finance.router.routes:
        if not hasattr(route, "dependant"):
            continue
        for method in getattr(route, "methods", set()):
            req_dep = wp15_expected.get((method, route.path))
            if req_dep is not None:
                dep_calls = {d.call for d in route.dependant.dependencies}
                assert req_dep in dep_calls, f"{method} {route.path} missing {req_dep.__name__}"

    b = r0_env["biz_a1"]
    admin_hdr = r0_env["h_admin"]
    owner_hdr = r0_env["h_owner"]
    member_hdr = r0_env["h_member"]
    viewer_hdr = r0_env["h_viewer"]
    admin_id = r0_env["u_admin"].id

    # Seed AR Invoice lifecycle + payment + credit note + statement
    r_inv = client.post(
        f"/api/v1/finance/{b}/invoices",
        json={
            "customer_id": r0_env["cust_id"],
            "invoice_date": "2026-11-08",
            "due_date": "2026-12-08",
            "lines": [{"description": "Widget", "quantity": "2", "unit_price": "100.00", "tax_rate": "0.0500"}],
        },
        headers=admin_hdr,
    )
    assert r_inv.status_code == 201
    inv_id = r_inv.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/invoices/{inv_id}/issue", headers=member_hdr).status_code == 403
    r_issue = client.post(f"/api/v1/finance/{b}/invoices/{inv_id}/issue", headers=r0_env["h_owner"])
    assert r_issue.status_code == 200
    assert db_session.get(JournalEntry, r_issue.json()["journal_entry_id"]).posted_by == r0_env["u_owner"].id

    assert (
        client.post(
            f"/api/v1/finance/{b}/invoices/{inv_id}/payments",
            json={"amount": "100.00", "payment_date": "2026-11-09"},
            headers=viewer_hdr,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/finance/{b}/invoices/{inv_id}/payments",
            json={"amount": "100.00", "payment_date": "2026-11-09"},
            headers=admin_hdr,
        ).status_code
        == 201
    )

    r_cn = client.post(
        f"/api/v1/finance/{b}/credit-notes",
        json={
            "customer_id": r0_env["cust_id"],
            "credit_note_date": "2026-11-10",
            "reason": "Partial return",
            "lines": [{"description": "Return", "quantity": "1", "unit_price": "20.00", "tax_rate": "0.0500"}],
        },
        headers=admin_hdr,
    )
    assert r_cn.status_code == 201
    cn_id = r_cn.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/credit-notes/{cn_id}/issue", headers=member_hdr).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/credit-notes/{cn_id}/issue", headers=admin_hdr).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/credit-notes/{cn_id}/issue", headers=owner_hdr).status_code == 200
    assert client.get(f"/api/v1/finance/{b}/customers/{r0_env['cust_id']}/statement", headers=viewer_hdr).status_code == 200
    assert client.get(f"/api/v1/finance/{b}/statements/account-activity/1010?start_date=2026-11-01&end_date=2026-11-30", headers=viewer_hdr).status_code == 200

    # Expense & Inventory Receipt & Stock Adjustment approval
    r_exp = client.post(
        f"/api/v1/finance/{b}/expenses",
        json={"expense_date": "2026-11-13", "category": "Software", "description": "R0 Cloud Tool", "amount": "105.00", "tax_amount": "5.00", "tax_policy_reference": "UAE-VAT-STD-5PCT"},
        headers=admin_hdr,
    )
    assert r_exp.status_code == 201
    exp_audit = db_session.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.target_id == str(r_exp.json()["expense_id"]))).scalar_one()
    assert exp_audit.actor_id == admin_id and exp_audit.actor_role == "admin"

    assert client.post(f"/api/v1/finance/{b}/inventory/receipts", json={"product_id": r0_env["prod_id"], "quantity": 10, "unit_cost": "10.00"}, headers=admin_hdr).status_code == 201
    r_adj = client.post(f"/api/v1/finance/{b}/inventory/adjustments", json={"product_id": r0_env["prod_id"], "counted_quantity": 8, "reason_code": "DAMAGE", "movement_date": "2026-11-14"}, headers=admin_hdr)
    assert r_adj.status_code == 201
    adj_id = r_adj.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/inventory/adjustments/{adj_id}/approve", headers=member_hdr).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/inventory/adjustments/{adj_id}/approve", headers=admin_hdr).status_code == 200

    # Fixed asset lifecycle
    r_fa = client.post(f"/api/v1/finance/{b}/fixed-assets", json={"name": "R0 Rack", "acquisition_date": "2026-11-01", "acquisition_cost": "1200.00", "useful_life_months": 12}, headers=admin_hdr)
    assert r_fa.status_code == 201
    fa_id = r_fa.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1010"}, headers=member_hdr).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1010"}, headers=admin_hdr).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/depreciate/1", headers=member_hdr).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/depreciate/1", headers=admin_hdr).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/dispose", json={"disposal_date": "2026-11-25", "proceeds": "500.00"}, headers=member_hdr).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/dispose", json={"disposal_date": "2026-11-25", "proceeds": "500.00"}, headers=admin_hdr).status_code == 200

    # Pure read/compute POSTs allowed for viewer/member
    for url, payload in [
        (f"/api/v1/finance/intelligence/{b}/budgets/variance", {"budget_id": r0_env["budget_id"], "start_date": "2026-11-01", "end_date": "2026-11-30"}),
        (f"/api/v1/finance/intelligence/{b}/working-capital", {"start_date": "2026-11-01", "end_date": "2026-11-30"}),
        (f"/api/v1/finance/intelligence/{b}/scenarios/compare", {"start_date": "2026-11-01", "end_date": "2026-11-30"}),
        (f"/api/v1/finance/intelligence/{b}/unit-economics", {"start_date": "2026-11-01", "end_date": "2026-11-30"}),
        (f"/api/v1/finance/intelligence/{b}/reports/cfo-brief", {"start_date": "2026-11-01", "end_date": "2026-11-30"}),
        (f"/api/v1/finance/intelligence/{b}/reports/cfo-brief/pdf", {"start_date": "2026-11-01", "end_date": "2026-11-30"}),
    ]:
        assert client.post(url, json=payload, headers=viewer_hdr).status_code == 200

    # Persisting Intelligence POSTs denied to member/viewer, permitted for owner/admin
    for url, payload in [
        (f"/api/v1/finance/intelligence/{b}/budgets/{r0_env['budget_id']}/revision", {"revision_notes": "Rev notes"}),
        (f"/api/v1/finance/intelligence/{b}/cash-forecast", {"as_of_date": "2026-11-15", "persist_in_db": True}),
        (f"/api/v1/finance/intelligence/{b}/anomalies/scan", {"start_date": "2026-11-01", "end_date": "2026-11-30", "persist_alerts": True}),
        (f"/api/v1/finance/intelligence/{b}/valuation/dcf", {"as_of_date": "2026-11-15", "base_ebit": "10000", "revenue_growth_rate": "0.05", "discount_rate_wacc": "0.12", "terminal_growth_rate": "0.025", "persist_in_db": True}),
        (f"/api/v1/finance/intelligence/{b}/forecast-vs-actual/reconcile", {"forecast_id": r0_env["forecast_id"]}),
        (f"/api/v1/finance/intelligence/{b}/forecast-accuracy/evaluate", {"forecast_type": "THIRTEEN_WEEK_CASH", "evaluation_period_start": "2026-11-01", "evaluation_period_end": "2026-11-30"}),
    ]:
        assert client.post(url, json=payload, headers=member_hdr).status_code == 403
        assert client.post(url, json=payload, headers=owner_hdr).status_code == 200


def test_08_previously_unverified_routes_and_defect_closures(
    client: TestClient, db_session: Session, r0_env: dict[str, Any]
) -> None:
    """Verify the 4 previously un-executed routes across roles/tenants plus QualityGate and datetime defect closures."""
    b = r0_env["biz_a1"]
    b2 = r0_env["biz_a2"]
    owner_hdr = r0_env["h_owner"]
    admin_hdr = r0_env["h_admin"]
    member_hdr = r0_env["h_member"]
    viewer_hdr = r0_env["h_viewer"]
    comp_hdr = r0_env["h_comp"]
    other_hdr = r0_env["h_other"]
    admin_id = r0_env["u_admin"].id
    owner_id = r0_env["u_owner"].id

    # Seed approved vendor bill for payment + supplier credit note routes
    r_sup = client.post(
        f"/api/v1/finance/{b}/suppliers",
        json={"supplier_name": "R0 Settlement Supplier"},
        headers=admin_hdr,
    )
    assert r_sup.status_code == 201
    sup_id = r_sup.json()["id"]

    r_bill = client.post(
        f"/api/v1/finance/{b}/vendor-bills",
        json={
            "supplier_id": sup_id,
            "bill_number": "BILL-R0-PAY-001",
            "bill_date": "2026-11-12",
            "due_date": "2026-12-12",
            "tax_policy_reference": "UAE-VAT-STD-5PCT",
            "lines": [
                {
                    "description": "Cloud compute",
                    "quantity": "1",
                    "unit_price": "1000.00",
                    "tax_rate": "0.0500",
                    "account_id": r0_env["exp_acct_id"],
                }
            ],
        },
        headers=admin_hdr,
    )
    assert r_bill.status_code == 201
    bill_id = r_bill.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=r0_env["h_owner"]).status_code == 200

    # 1. POST /vendor-bills/{bill_id}/payments across unauth, roles, cross-tenant, and actor attribution
    pay_url = f"/api/v1/finance/{b}/vendor-bills/{bill_id}/payments"
    pay_payload = {"amount": "200.00", "payment_date": "2026-11-16", "payment_method": "BANK_TRANSFER"}
    assert client.post(pay_url, json=pay_payload).status_code == 401
    for denied_hdr in (viewer_hdr, member_hdr, comp_hdr, other_hdr):
        assert client.post(pay_url, json=pay_payload, headers=denied_hdr).status_code == 403

    r_pmt_admin = client.post(pay_url, json=pay_payload, headers=admin_hdr)
    assert r_pmt_admin.status_code == 201
    pmt_je_id = r_pmt_admin.json()["journal_entry_id"]
    db_session.expire_all()
    assert db_session.get(JournalEntry, pmt_je_id).posted_by == admin_id
    pmt_audit = db_session.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.target_id == pmt_je_id)).scalar_one()
    assert pmt_audit.actor_id == admin_id and pmt_audit.actor_role == "admin"

    r_pmt_owner = client.post(pay_url, json={"amount": "150.00", "payment_date": "2026-11-17"}, headers=owner_hdr)
    assert r_pmt_owner.status_code == 201
    assert db_session.get(JournalEntry, r_pmt_owner.json()["journal_entry_id"]).posted_by == owner_id

    # 2. POST /supplier-credit-notes across unauth, roles, cross-tenant, and actor attribution
    scn_url = f"/api/v1/finance/{b}/supplier-credit-notes"
    scn_payload_admin = {
        "supplier_id": sup_id,
        "credit_note_number": "SCN-R0-001",
        "credit_note_date": "2026-11-18",
        "reason": "Service rebate",
        "total_amount": "105.00",
        "subtotal": "100.00",
        "tax_amount": "5.00",
        "bill_id": bill_id,
    }
    assert client.post(scn_url, json=scn_payload_admin).status_code == 401
    for denied_hdr in (viewer_hdr, member_hdr, comp_hdr, other_hdr):
        assert client.post(scn_url, json=scn_payload_admin, headers=denied_hdr).status_code == 403

    r_scn_admin = client.post(scn_url, json=scn_payload_admin, headers=admin_hdr)
    assert r_scn_admin.status_code == 201
    scn_je_id = r_scn_admin.json()["journal_entry_id"]
    db_session.expire_all()
    assert db_session.get(JournalEntry, scn_je_id).posted_by == admin_id
    scn_audit = db_session.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.target_id == scn_je_id)).scalar_one()
    assert scn_audit.actor_id == admin_id and scn_audit.actor_role == "admin"

    r_scn_owner = client.post(
        scn_url,
        json={**scn_payload_admin, "credit_note_number": "SCN-R0-002", "total_amount": "52.50", "subtotal": "50.00", "tax_amount": "2.50"},
        headers=owner_hdr,
    )
    assert r_scn_owner.status_code == 201
    assert db_session.get(JournalEntry, r_scn_owner.json()["journal_entry_id"]).posted_by == owner_id

    # 3. POST /decisions/{decision_id}/outcome across unauth, roles, cross-tenant, and actor attribution
    dec_out_admin = CFODecisionRecommendation(
        id="dec_r0_outcome_admin",
        business_id=b,
        title="Renegotiate hosting",
        business_problem="Cloud unit cost",
        financial_evidence={"spend": 1200},
        supporting_calculations={"saving": 240},
        approval_status="APPROVED",
        approved_by=owner_id,
        approved_at=datetime.now(UTC),
    )
    dec_out_owner = CFODecisionRecommendation(
        id="dec_r0_outcome_owner",
        business_id=b,
        title="Consolidate licenses",
        business_problem="Duplicate seats",
        financial_evidence={"seats": 10},
        supporting_calculations={"saving": 500},
        approval_status="APPROVED",
        approved_by=owner_id,
        approved_at=datetime.now(UTC),
    )
    db_session.add_all([dec_out_admin, dec_out_owner])
    db_session.commit()

    out_url = f"/api/v1/finance/intelligence/{b}/decisions/{dec_out_admin.id}/outcome"
    assert client.post(out_url, json={"outcome_notes": "Vendor signed."}).status_code == 401
    for denied_hdr in (viewer_hdr, member_hdr, comp_hdr, other_hdr):
        assert client.post(out_url, json={"outcome_notes": "Denied outcome"}, headers=denied_hdr).status_code == 403

    r_out_admin = client.post(out_url, json={"outcome_notes": "Admin recorded outcome."}, headers=admin_hdr)
    assert r_out_admin.status_code == 200
    assert r_out_admin.json()["implemented_by"] == admin_id
    assert r_out_admin.json()["implementation_record"]["implemented_by"] == admin_id

    r_out_owner = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_out_owner.id}/outcome",
        json={"outcome_notes": "Owner recorded outcome."},
        headers=owner_hdr,
    )
    assert r_out_owner.status_code == 200
    assert r_out_owner.json()["implemented_by"] == owner_id

    # 4. GET /quality-gate/latest (non-persisted on biz_a2, then persisted via POST /quality-gate/evaluate)
    qg_latest_b2 = f"/api/v1/finance/intelligence/{b2}/quality-gate/latest"
    qg_eval_b2 = f"/api/v1/finance/intelligence/{b2}/quality-gate/evaluate"
    assert client.get(qg_latest_b2).status_code == 401
    assert client.get(qg_latest_b2, headers=other_hdr).status_code == 403
    for read_hdr in (viewer_hdr, member_hdr, comp_hdr, admin_hdr, owner_hdr):
        r_qg_unpersisted = client.get(qg_latest_b2, headers=read_hdr)
        assert r_qg_unpersisted.status_code == 200
        qg_body = r_qg_unpersisted.json()
        assert qg_body["is_persisted"] is False
        assert qg_body["created_at"] is None
        assert qg_body["overall_status"] in ("BLOCKED", "INSUFFICIENT_DATA", "DATA_UNAVAILABLE", "READY_WITH_WARNINGS", "READY", "REQUIRES_REVIEW")

    assert client.post(qg_eval_b2, json={"gate_type": "INTELLIGENCE_PREFLIGHT"}).status_code == 401
    for denied_hdr in (viewer_hdr, member_hdr, comp_hdr, other_hdr):
        assert client.post(qg_eval_b2, json={"gate_type": "INTELLIGENCE_PREFLIGHT"}, headers=denied_hdr).status_code == 403

    r_qg_eval = client.post(qg_eval_b2, json={"gate_type": "INTELLIGENCE_PREFLIGHT"}, headers=admin_hdr)
    assert r_qg_eval.status_code == 200
    eval_body = r_qg_eval.json()
    assert eval_body["is_persisted"] is True
    assert eval_body["created_at"] is not None

    for read_hdr in (viewer_hdr, member_hdr, admin_hdr, owner_hdr):
        r_qg_persisted = client.get(qg_latest_b2, headers=read_hdr)
        assert r_qg_persisted.status_code == 200
        persisted_body = r_qg_persisted.json()
        assert persisted_body["id"] == eval_body["id"]
        assert persisted_body["is_persisted"] is True
        assert persisted_body["created_at"] == eval_body["created_at"]

    # 5. Committed SQLite CFODecisionEngine.approve_decision fresh vs stale expiry vs rejection rules
    dec_committed_fresh = CFODecisionRecommendation(
        id="dec_r0_committed_fresh",
        business_id=b,
        title="Committed fresh recommendation",
        business_problem="Test SQLite naive datetime commit",
        financial_evidence={"cash": 5000},
        supporting_calculations={"net": 300},
        approval_status="PENDING_APPROVAL",
        created_at=datetime.now(UTC) - timedelta(days=2),
    )
    dec_committed_stale = CFODecisionRecommendation(
        id="dec_r0_committed_stale",
        business_id=b,
        title="Committed stale recommendation",
        business_problem="Test 30-day staleness cutoff on committed SQLite row",
        financial_evidence={"cash": 5000},
        supporting_calculations={"net": 300},
        approval_status="PENDING_APPROVAL",
        created_at=datetime.now(UTC) - timedelta(days=45),
    )
    dec_committed_reject = CFODecisionRecommendation(
        id="dec_r0_committed_reject",
        business_id=b,
        title="Committed rejection recommendation",
        business_problem="Test rejection flow on committed row",
        financial_evidence={"cash": 5000},
        supporting_calculations={"net": 300},
        approval_status="PENDING_APPROVAL",
        created_at=datetime.now(UTC) - timedelta(days=1),
    )
    db_session.add_all([dec_committed_fresh, dec_committed_stale, dec_committed_reject])
    db_session.commit()
    db_session.expire_all()

    r_app_fresh = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_committed_fresh.id}/approve",
        json={"approver_name": "Spoofed", "force_stale": False},
        headers=owner_hdr,
    )
    assert r_app_fresh.status_code == 200
    assert r_app_fresh.json()["approved_by"] == owner_id

    # Stale >30 days MUST be rejected unless force_stale=True
    r_app_stale_blocked = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_committed_stale.id}/approve",
        json={"approver_name": "Owner", "force_stale": False},
        headers=owner_hdr,
    )
    assert r_app_stale_blocked.status_code == 400
    assert "STALE" in r_app_stale_blocked.json()["detail"]

    r_app_stale_forced = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_committed_stale.id}/approve",
        json={"approver_name": "Owner", "force_stale": True},
        headers=owner_hdr,
    )
    assert r_app_stale_forced.status_code == 200
    assert r_app_stale_forced.json()["approved_by"] == owner_id

    r_rej_committed = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_committed_reject.id}/reject",
        json={"rejection_reason": "Board declined", "rejector_name": "Spoof"},
        headers=owner_hdr,
    )
    assert r_rej_committed.status_code == 200
    assert r_rej_committed.json()["approval_status"] == "REJECTED"
    assert owner_id in (r_rej_committed.json()["outcome_tracked"] or "")

    r_app_after_rej = client.post(
        f"/api/v1/finance/intelligence/{b}/decisions/{dec_committed_reject.id}/approve",
        json={"approver_name": "Owner", "force_stale": True},
        headers=owner_hdr,
    )
    assert r_app_after_rej.status_code == 400

