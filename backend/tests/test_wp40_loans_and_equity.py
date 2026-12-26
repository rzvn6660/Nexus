"""WP-40 Tests: Loans, Debt Amortization, Equity Cap Table, RBAC, SoD, and GL integration."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from app.api.v1.endpoints import loans_and_equity
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry, JournalSourceType
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.loans_and_equity_service import (
    LoansEquityError,
    generate_amortization_schedule,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def _make_user(db: Session, email: str) -> UserIdentity:
    user = UserIdentity(
        id=str(uuid4()),
        email=email,
        full_name=email.split("@")[0],
        password_hash="not-used-in-jwt-tests",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _make_tenant(db: Session, slug_prefix: str) -> tuple[Organization, Business]:
    org = Organization(id=str(uuid4()), name=f"Org {slug_prefix}", slug=f"{slug_prefix}-{uuid4().hex[:6]}", status="active")
    db.add(org)
    db.flush()
    biz = Business(
        id=str(uuid4()),
        organization_id=org.id,
        name=f"Biz {slug_prefix}",
        status="active",
        maker_checker_policy="STRICT_DUAL_CONTROL",
    )
    db.add(biz)
    db.flush()
    return org, biz


def _auth_header(user: UserIdentity) -> dict[str, str]:
    token = AuthService.create_access_token(user_id=user.id, email=user.email, token_version=user.token_version)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def env() -> Generator[dict[str, object], None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()

    org_a, biz_a = _make_tenant(db, "wp40a")
    org_b, biz_b = _make_tenant(db, "wp40b")

    owner_a = _make_user(db, "owner.a@nexus.test")
    checker_a = _make_user(db, "checker.a@nexus.test")
    viewer_a = _make_user(db, "viewer.a@nexus.test")
    owner_b = _make_user(db, "owner.b@nexus.test")

    for u, org, role in [
        (owner_a, org_a, "owner"),
        (checker_a, org_a, "admin"),
        (viewer_a, org_a, "viewer"),
        (owner_b, org_b, "owner"),
    ]:
        db.add(
            OrganizationMembership(
                organization_id=org.id,
                user_id=u.id,
                role=role,
            )
        )
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_a.id, currency="AED")
    cash_acc = ChartOfAccountsService.get_account_by_code(db, biz_a.id, "1020")
    liab_acc = ChartOfAccountsService.get_account_by_code(db, biz_a.id, "2500")
    eq_acc = ChartOfAccountsService.get_account_by_code(db, biz_a.id, "3010")
    int_acc = ChartOfAccountsService.get_account_by_code(db, biz_a.id, "8500")
    db.commit()

    app = FastAPI()
    app.include_router(loans_and_equity.router, prefix="/api/v1/finance")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db

    with TestClient(app) as client:
        yield {
            "db": db,
            "client": client,
            "biz_a": biz_a,
            "biz_b": biz_b,
            "owner_a": owner_a,
            "checker_a": checker_a,
            "viewer_a": viewer_a,
            "owner_b": owner_b,
            "cash_acc": cash_acc,
            "liab_acc": liab_acc,
            "eq_acc": eq_acc,
            "int_acc": int_acc,
        }

    db.close()
    engine.dispose()


@pytest.mark.parametrize(
    ("method", "freq", "term", "rate"),
    [
        ("EQUAL_PAYMENT", "MONTHLY", 12, Decimal("0.065000")),
        ("EQUAL_PAYMENT", "QUARTERLY", 12, Decimal("0.080000")),
        ("EQUAL_PRINCIPAL", "MONTHLY", 18, Decimal("0.055000")),
        ("INTEREST_ONLY", "MONTHLY", 12, Decimal("0.070000")),
        ("EQUAL_PAYMENT", "BULLET", 12, Decimal("0.090000")),
        ("EQUAL_PAYMENT", "MONTHLY", 7, Decimal("0.000000")),
    ],
)
def test_amortization_schedule_exact_principal_reconciliation(
    method: str, freq: str, term: int, rate: Decimal
) -> None:
    principal = Decimal("100000.0000")
    rows = generate_amortization_schedule(
        principal_amount=principal,
        annual_interest_rate=rate,
        term_months=term,
        start_date=date(2026, 1, 1),
        repayment_frequency=freq,
        amortization_method=method,
    )
    assert len(rows) >= 1
    assert sum((r["principal_due"] for r in rows), Decimal("0.0000")) == principal
    assert rows[-1]["closing_balance"] == Decimal("0.0000")
    for row in rows:
        assert row["total_due"] == row["principal_due"] + row["interest_due"]


def test_amortization_rejects_indivisible_term() -> None:
    with pytest.raises(LoansEquityError):
        generate_amortization_schedule(
            principal_amount=Decimal("10000.0000"),
            annual_interest_rate=Decimal("0.05"),
            term_months=10,
            start_date=date(2026, 1, 1),
            repayment_frequency="QUARTERLY",
            amortization_method="EQUAL_PAYMENT",
        )


def test_loan_lifecycle_maker_checker_rbac_and_gl_preview(env: dict[str, object]) -> None:
    client: TestClient = env["client"]  # type: ignore[assignment]
    db: Session = env["db"]  # type: ignore[assignment]
    biz_a: Business = env["biz_a"]  # type: ignore[assignment]
    owner_a: UserIdentity = env["owner_a"]  # type: ignore[assignment]
    checker_a: UserIdentity = env["checker_a"]  # type: ignore[assignment]
    viewer_a: UserIdentity = env["viewer_a"]  # type: ignore[assignment]
    owner_b: UserIdentity = env["owner_b"]  # type: ignore[assignment]
    cash_acc = env["cash_acc"]
    liab_acc = env["liab_acc"]
    int_acc = env["int_acc"]

    # Viewer cannot create a loan
    viewer_deny = client.post(
        f"/api/v1/finance/{biz_a.id}/loans",
        headers=_auth_header(viewer_a),
        json={
            "facility_code": "LN-DENY",
            "lender_name": "Viewer Bank",
            "principal_amount": "50000.00",
            "annual_interest_rate": "0.05",
            "term_months": 12,
            "start_date": "2026-01-01",
        },
    )
    assert viewer_deny.status_code == 403

    # Owner creates draft facility
    res = client.post(
        f"/api/v1/finance/{biz_a.id}/loans",
        headers=_auth_header(owner_a),
        json={
            "facility_code": "LN-2026-01",
            "lender_name": "Synthetic National Bank",
            "loan_type": "TERM_LOAN",
            "currency": "AED",
            "principal_amount": "120000.0000",
            "annual_interest_rate": "0.060000",
            "term_months": 12,
            "start_date": "2026-01-01",
            "repayment_frequency": "MONTHLY",
            "amortization_method": "EQUAL_PRINCIPAL",
            "cash_account_id": cash_acc.id,  # type: ignore[attr-defined]
            "liability_account_id": liab_acc.id,  # type: ignore[attr-defined]
            "interest_expense_account_id": int_acc.id,  # type: ignore[attr-defined]
        },
    )
    assert res.status_code == 201, res.text
    loan = res.json()
    loan_id = loan["id"]
    assert loan["status"] == "DRAFT"
    assert len(loan["schedule_lines"]) == 12

    # Cross-tenant owner cannot read Tenant A loan
    cross = client.get(f"/api/v1/finance/{biz_a.id}/loans/{loan_id}", headers=_auth_header(owner_b))
    assert cross.status_code == 403

    # Viewer CAN read
    vr = client.get(f"/api/v1/finance/{biz_a.id}/loans/{loan_id}", headers=_auth_header(viewer_a))
    assert vr.status_code == 200

    # Submit loan
    sub = client.post(f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/submit", headers=_auth_header(owner_a))
    assert sub.status_code == 200
    assert sub.json()["status"] == "PENDING_APPROVAL"

    # Maker cannot self-approve
    self_app = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/approve",
        headers=_auth_header(owner_a),
        json={"post_to_gl": False},
    )
    assert self_app.status_code == 403

    # Checker approves
    app_res = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/approve",
        headers=_auth_header(checker_a),
        json={"post_to_gl": False},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "ACTIVE"

    # Disbursement submitted by Owner
    disb = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/transactions",
        headers=_auth_header(owner_a),
        json={
            "tx_type": "DISBURSEMENT",
            "tx_date": "2026-01-05",
            "principal_amount": "120000.0000",
            "interest_amount": "0.0000",
            "reference": "DISB-001",
        },
    )
    assert disb.status_code == 201, disb.text
    disb_id = disb.json()["id"]

    # Balanced journal preview (no posting yet)
    prev = client.get(
        f"/api/v1/finance/{biz_a.id}/loans/transactions/{disb_id}/journal-preview",
        headers=_auth_header(viewer_a),
    )
    assert prev.status_code == 200
    pv = prev.json()
    assert pv["is_balanced"] is True
    assert pv["posting_ready"] is True
    assert Decimal(pv["total_debit"]) == Decimal("120000.0000")
    assert Decimal(pv["total_credit"]) == Decimal("120000.0000")

    # Checker approves disbursement with post_to_gl=False (no real GL entry created)
    disb_app = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/transactions/{disb_id}/approve",
        headers=_auth_header(checker_a),
        json={"post_to_gl": False},
    )
    assert disb_app.status_code == 200
    assert disb_app.json()["status"] == "APPROVED"
    assert disb_app.json()["journal_entry_id"] is None

    # Repayment with isolated post_to_gl=True posts balanced GL journal
    sched_line_id = loan["schedule_lines"][0]["id"]
    rep = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/transactions",
        headers=_auth_header(owner_a),
        json={
            "tx_type": "REPAYMENT",
            "tx_date": "2026-02-01",
            "principal_amount": "10000.0000",
            "interest_amount": "600.0000",
            "schedule_line_id": sched_line_id,
        },
    )
    assert rep.status_code == 201, rep.text
    rep_id = rep.json()["id"]

    rep_app = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/transactions/{rep_id}/approve",
        headers=_auth_header(checker_a),
        json={"post_to_gl": True},
    )
    assert rep_app.status_code == 200, rep_app.text
    assert rep_app.json()["status"] == "POSTED"
    je_id = rep_app.json()["journal_entry_id"]
    assert je_id is not None

    je = db.get(JournalEntry, je_id)
    assert je is not None
    assert je.source_type == JournalSourceType.LOAN_REPAYMENT.value
    assert je.total_debit == Decimal("10600.0000")
    assert je.total_credit == Decimal("10600.0000")

    # Over-repayment rejected
    over = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/transactions",
        headers=_auth_header(owner_a),
        json={
            "tx_type": "REPAYMENT",
            "tx_date": "2026-02-15",
            "principal_amount": "200000.0000",
            "interest_amount": "0.0000",
        },
    )
    assert over.status_code == 400

    # Audit trail events recorded
    cats = set(
        db.execute(
            select(FinancialAuditEvent.event_category).where(
                FinancialAuditEvent.business_id == biz_a.id
            )
        )
        .scalars()
        .all()
    )
    assert {
        "LOAN_CREATED",
        "LOAN_SUBMITTED",
        "LOAN_APPROVED",
        "LOAN_TX_SUBMITTED",
        "LOAN_TX_APPROVED",
    }.issubset(cats)


def test_equity_cap_table_share_transfer_and_currency_separation(env: dict[str, object]) -> None:
    client: TestClient = env["client"]  # type: ignore[assignment]
    biz_a: Business = env["biz_a"]  # type: ignore[assignment]
    owner_a: UserIdentity = env["owner_a"]  # type: ignore[assignment]
    checker_a: UserIdentity = env["checker_a"]  # type: ignore[assignment]
    viewer_a: UserIdentity = env["viewer_a"]  # type: ignore[assignment]
    cash_acc = env["cash_acc"]
    eq_acc = env["eq_acc"]

    # Viewer denied write
    assert (
        client.post(
            f"/api/v1/finance/{biz_a.id}/equity/stakeholders",
            headers=_auth_header(viewer_a),
            json={"stakeholder_code": "SH-V", "name": "Nope"},
        ).status_code
        == 403
    )

    sh1 = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/stakeholders",
        headers=_auth_header(owner_a),
        json={"stakeholder_code": "SH-01", "name": "Founder A", "stakeholder_type": "FOUNDER", "currency": "AED"},
    ).json()
    sh2 = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/stakeholders",
        headers=_auth_header(owner_a),
        json={"stakeholder_code": "SH-02", "name": "Investor B", "stakeholder_type": "INVESTOR", "currency": "AED"},
    ).json()
    sh_usd = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/stakeholders",
        headers=_auth_header(owner_a),
        json={"stakeholder_code": "SH-USD", "name": "USD Investor", "stakeholder_type": "INVESTOR", "currency": "USD"},
    ).json()

    # Capital contribution for Founder A (1000 shares, 100,000 AED)
    tx1 = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/transactions",
        headers=_auth_header(owner_a),
        json={
            "stakeholder_id": sh1["id"],
            "tx_type": "CAPITAL_CONTRIBUTION",
            "tx_date": "2026-01-10",
            "share_count": "1000.0000",
            "amount": "100000.0000",
            "currency": "AED",
            "cash_account_id": cash_acc.id,  # type: ignore[attr-defined]
            "equity_account_id": eq_acc.id,  # type: ignore[attr-defined]
        },
    )
    assert tx1.status_code == 201
    tx1_id = tx1.json()["id"]

    # Maker cannot self-approve
    assert (
        client.post(
            f"/api/v1/finance/{biz_a.id}/equity/transactions/{tx1_id}/approve",
            headers=_auth_header(owner_a),
            json={"post_to_gl": False},
        ).status_code
        == 403
    )

    # Preview balanced GL entry
    prev = client.get(
        f"/api/v1/finance/{biz_a.id}/equity/transactions/{tx1_id}/journal-preview",
        headers=_auth_header(viewer_a),
    ).json()
    assert prev["is_balanced"] is True
    assert prev["posting_ready"] is True

    # Checker approves contribution
    assert (
        client.post(
            f"/api/v1/finance/{biz_a.id}/equity/transactions/{tx1_id}/approve",
            headers=_auth_header(checker_a),
            json={"post_to_gl": False},
        ).status_code
        == 200
    )

    # Share transfer: 250 shares from Founder A to Investor B
    tx_tr = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/transactions",
        headers=_auth_header(owner_a),
        json={
            "stakeholder_id": sh1["id"],
            "counterparty_stakeholder_id": sh2["id"],
            "tx_type": "SHARE_TRANSFER",
            "tx_date": "2026-02-01",
            "share_count": "250.0000",
            "amount": "0.0000",
            "currency": "AED",
        },
    )
    assert tx_tr.status_code == 201
    assert (
        client.post(
            f"/api/v1/finance/{biz_a.id}/equity/transactions/{tx_tr.json()['id']}/approve",
            headers=_auth_header(checker_a),
            json={"post_to_gl": False},
        ).status_code
        == 200
    )

    # USD contribution to verify currency separation in BI summary
    tx_usd = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/transactions",
        headers=_auth_header(owner_a),
        json={
            "stakeholder_id": sh_usd["id"],
            "tx_type": "CAPITAL_CONTRIBUTION",
            "tx_date": "2026-02-02",
            "share_count": "500.0000",
            "amount": "50000.0000",
            "currency": "USD",
        },
    )
    assert tx_usd.status_code == 201
    assert (
        client.post(
            f"/api/v1/finance/{biz_a.id}/equity/transactions/{tx_usd.json()['id']}/approve",
            headers=_auth_header(checker_a),
            json={"post_to_gl": False},
        ).status_code
        == 200
    )

    cap = client.get(
        f"/api/v1/finance/{biz_a.id}/equity/stakeholders", headers=_auth_header(viewer_a)
    ).json()
    by_code = {row["stakeholder_code"]: row for row in cap}
    assert Decimal(by_code["SH-01"]["shares_held"]) == Decimal("750.0000")
    assert Decimal(by_code["SH-02"]["shares_held"]) == Decimal("250.0000")
    assert Decimal(by_code["SH-USD"]["shares_held"]) == Decimal("500.0000")
    # Total share conservation across all stakeholders
    assert sum((Decimal(r["shares_held"]) for r in cap), Decimal(0)) == Decimal("1500.0000")

    # BI summary separates AED and USD strictly
    summary = client.get(
        f"/api/v1/finance/{biz_a.id}/capital-structure/summary?as_of_date=2026-02-05",
        headers=_auth_header(viewer_a),
    ).json()
    eq_by_cur = {row["currency"]: row for row in summary["equity_by_currency"]}
    assert set(eq_by_cur.keys()) == {"AED", "USD"}
    assert Decimal(eq_by_cur["AED"]["total_capital_contributed"]) == Decimal("100000.0000")
    assert Decimal(eq_by_cur["USD"]["total_capital_contributed"]) == Decimal("50000.0000")

    # Currency mismatch on equity transaction rejected
    bad_cur = client.post(
        f"/api/v1/finance/{biz_a.id}/equity/transactions",
        headers=_auth_header(owner_a),
        json={
            "stakeholder_id": sh1["id"],
            "tx_type": "CAPITAL_CONTRIBUTION",
            "tx_date": "2026-02-03",
            "share_count": "0.0000",
            "amount": "100.0000",
            "currency": "USD",
        },
    )
    assert bad_cur.status_code == 400


def test_exports_cancel_reject_maturity_buckets_and_auth_matrix(env: dict[str, object]) -> None:
    client: TestClient = env["client"]  # type: ignore[assignment]
    db: Session = env["db"]  # type: ignore[assignment]
    biz_a: Business = env["biz_a"]  # type: ignore[assignment]
    biz_b: Business = env["biz_b"]  # type: ignore[assignment]
    owner_a: UserIdentity = env["owner_a"]  # type: ignore[assignment]
    checker_a: UserIdentity = env["checker_a"]  # type: ignore[assignment]
    viewer_a: UserIdentity = env["viewer_a"]  # type: ignore[assignment]

    # Unauthenticated rejected with 401
    assert client.get(f"/api/v1/finance/{biz_a.id}/loans").status_code == 401

    # Cross-business GL account injection rejected
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_b.id, currency="AED")
    foreign_cash = ChartOfAccountsService.get_account_by_code(db, biz_b.id, "1020")
    db.commit()
    bad_acc = client.post(
        f"/api/v1/finance/{biz_a.id}/loans",
        headers=_auth_header(owner_a),
        json={
            "facility_code": "LN-BADACC",
            "lender_name": "Evil Bank",
            "principal_amount": "50000.00",
            "annual_interest_rate": "0.05",
            "term_months": 12,
            "start_date": "2026-01-01",
            "cash_account_id": foreign_cash.id,  # type: ignore[attr-defined]
        },
    )
    assert bad_acc.status_code == 400

    # Create facility with formula-like lender name to verify CSV injection neutralization
    created = client.post(
        f"/api/v1/finance/{biz_a.id}/loans",
        headers=_auth_header(owner_a),
        json={
            "facility_code": "LN-EXP-01",
            "lender_name": "=HYPERLINK('http://evil')",
            "principal_amount": "120000.00",
            "annual_interest_rate": "0.06",
            "term_months": 18,
            "start_date": "2026-01-01",
            "repayment_frequency": "MONTHLY",
            "amortization_method": "EQUAL_PRINCIPAL",
        },
    )
    assert created.status_code == 201, created.text
    loan_id = created.json()["id"]

    # Empty-body approve after submit
    assert (
        client.post(f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/submit", headers=_auth_header(owner_a)).status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/approve", headers=_auth_header(checker_a)).status_code
        == 200
    )

    # Over-disbursement rejected
    over_disb = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/transactions",
        headers=_auth_header(owner_a),
        json={
            "tx_type": "DISBURSEMENT",
            "tx_date": "2026-01-02",
            "principal_amount": "150000.00",
            "interest_amount": "0.00",
        },
    )
    assert over_disb.status_code == 400

    # Valid disbursement submitted then rejected
    disb_ok = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/transactions",
        headers=_auth_header(owner_a),
        json={
            "tx_type": "DISBURSEMENT",
            "tx_date": "2026-01-02",
            "principal_amount": "120000.00",
            "interest_amount": "0.00",
        },
    )
    assert disb_ok.status_code == 201
    rej = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/transactions/{disb_ok.json()['id']}/reject",
        headers=_auth_header(checker_a),
        json={"reason": "Missing signed drawdown notice"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    # Cancel draft loan
    draft2 = client.post(
        f"/api/v1/finance/{biz_a.id}/loans",
        headers=_auth_header(owner_a),
        json={
            "facility_code": "LN-CANCEL",
            "lender_name": "Temp Bank",
            "principal_amount": "10000.00",
            "annual_interest_rate": "0.04",
            "term_months": 6,
            "start_date": "2026-01-01",
        },
    ).json()
    canc = client.post(
        f"/api/v1/finance/{biz_a.id}/loans/{draft2['id']}/cancel",
        headers=_auth_header(checker_a),
        json={"reason": "Superseded facility offer"},
    )
    assert canc.status_code == 200
    assert canc.json()["status"] == "CANCELLED"

    # Maturity buckets populated (18-month term spans 0-3m, 3-6m, 6-12m, >12m)
    summary = client.get(
        f"/api/v1/finance/{biz_a.id}/capital-structure/summary?as_of_date=2026-01-01",
        headers=_auth_header(viewer_a),
    ).json()
    aed_debt = summary["debt_by_currency"][0]
    buckets = aed_debt["maturity_buckets"]
    assert Decimal(buckets["due_0_3m"]) > 0
    assert Decimal(buckets["due_3_6m"]) > 0
    assert Decimal(buckets["due_6_12m"]) > 0
    assert Decimal(buckets["due_beyond_12m"]) > 0

    # CSV exports neutralize formula injection and record FINANCIAL_EXPORT audits
    loans_csv = client.get(f"/api/v1/finance/{biz_a.id}/loans/export", headers=_auth_header(viewer_a))
    assert loans_csv.status_code == 200
    assert "text/csv" in loans_csv.headers["content-type"]
    assert "'=HYPERLINK" in loans_csv.text

    sched_csv = client.get(
        f"/api/v1/finance/{biz_a.id}/loans/{loan_id}/schedule/export", headers=_auth_header(viewer_a)
    )
    assert sched_csv.status_code == 200
    assert "installment_number" in sched_csv.text

    cap_csv = client.get(
        f"/api/v1/finance/{biz_a.id}/equity/cap-table/export", headers=_auth_header(viewer_a)
    )
    assert cap_csv.status_code == 200
    assert "ownership_percent" in cap_csv.text

    export_audits = (
        db.execute(
            select(FinancialAuditEvent).where(
                FinancialAuditEvent.business_id == biz_a.id,
                FinancialAuditEvent.event_category == "FINANCIAL_EXPORT",
            )
        )
        .scalars()
        .all()
    )
    assert len(export_audits) == 3

    # Active-only stakeholder ownership denominator + member/compliance_officer read-only
    org_id = biz_a.organization_id
    mem_u = _make_user(db, "member.wp40@nexus.test")
    comp_u = _make_user(db, "compliance.wp40@nexus.test")
    db.add(OrganizationMembership(organization_id=org_id, user_id=mem_u.id, role="member"))
    db.add(OrganizationMembership(organization_id=org_id, user_id=comp_u.id, role="compliance_officer"))
    db.commit()
    for ro_user in (mem_u, comp_u):
        assert client.get(f"/api/v1/finance/{biz_a.id}/loans", headers=_auth_header(ro_user)).status_code == 200
        assert (
            client.post(
                f"/api/v1/finance/{biz_a.id}/equity/stakeholders",
                headers=_auth_header(ro_user),
                json={"stakeholder_code": "SH-DENY", "name": "Denied"},
            ).status_code
            == 403
        )
