"""WP-16 Backend Tests: Credit Notes, Customer Advances, Vendor Prepayments, Bank Reconciliation Close & Controls."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import finance
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.account import Account
from app.models.finance.journal import JournalLine
from app.models.finance.payables import Supplier
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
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
def env(db_session: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp16_a", name="WP16 Alpha", slug="wp16-alpha", status="active")
    org_b = Organization(id="org_wp16_b", name="WP16 Beta", slug="wp16-beta", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp16_a", organization_id=org_a.id, name="WP16 Alpha Biz", currency="AED", status="active")
    biz_b = Business(id="biz_wp16_b", organization_id=org_b.id, name="WP16 Beta Biz", currency="AED", status="active")
    db_session.add_all([biz_a, biz_b])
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
    closed_period = AccountingPeriod(
        business_id=biz_a.id,
        period_code="2026-12",
        period_name="December 2026",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        is_closed=True,
    )
    db_session.add_all([period, closed_period])

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True)
        m = OrganizationMembership(organization_id=org_id, user_id=uid, role=role)
        db_session.add_all([u, m])
        db_session.flush()
        tok = AuthService.create_access_token(user_id=uid, email=email)
        return {"Authorization": f"Bearer {tok}"}

    maker_hdr = mk_user("u_wp16_maker", "maker@wp16.test", org_a.id, "owner")
    checker_hdr = mk_user("u_wp16_checker", "checker@wp16.test", org_a.id, "admin")
    viewer_hdr = mk_user("u_wp16_viewer", "viewer@wp16.test", org_a.id, "viewer")
    foreign_hdr = mk_user("u_wp16_foreign", "foreign@wp16.test", org_b.id, "owner")

    cust = Customer(
        business_id=biz_a.id,
        customer_code="CUST-WP16-1",
        name="WP16 Customer LLC",
        email="cust@wp16.test",
        city="Dubai",
        customer_segment="SME",
        acquisition_date=date(2027, 1, 1),
    )
    sup = Supplier(
        business_id=biz_a.id,
        supplier_code="SUP-WP16-1",
        supplier_name="WP16 Supplier LLC",
        is_active=True,
    )
    db_session.add_all([cust, sup])
    db_session.commit()

    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "customer_id": cust.id,
        "supplier_id": sup.id,
        "maker": maker_hdr,
        "checker": checker_hdr,
        "viewer": viewer_hdr,
        "foreign": foreign_hdr,
    }


def _assert_journal_balanced(db: Session, journal_id: str) -> None:
    lines = db.execute(select(JournalLine).where(JournalLine.journal_entry_id == journal_id)).scalars().all()
    assert len(lines) >= 2
    tot_dr = sum((l.debit_amount for l in lines), Decimal("0.0000"))
    tot_cr = sum((l.credit_amount for l in lines), Decimal("0.0000"))
    assert tot_dr == tot_cr
    assert tot_dr > Decimal("0.0000")


def _issue_invoice(client: TestClient, env: dict[str, Any], amount: str) -> dict[str, Any]:
    b = env["biz_a"]
    r = client.post(
        f"/api/v1/finance/{b}/invoices",
        json={
            "customer_id": env["customer_id"],
            "invoice_date": "2027-01-10",
            "due_date": "2027-02-10",
            "currency": "AED",
            "lines": [{"description": "Goods", "quantity": "1", "unit_price": amount, "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    assert r.status_code == 201, r.text
    inv = r.json()
    ri = client.post(f"/api/v1/finance/{b}/invoices/{inv['id']}/issue", headers=env["checker"])
    assert ri.status_code == 200, ri.text
    return ri.json()


def test_wp16_credit_note_full_lifecycle_and_controls(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_a"]
    inv1 = _issue_invoice(client, env, "100.00")
    inv2 = _issue_invoice(client, env, "80.00")

    # Viewer blocked from creating credit note
    rv = client.post(
        f"/api/v1/finance/{b}/credit-notes",
        json={
            "customer_id": env["customer_id"],
            "credit_note_date": "2027-01-12",
            "reason": "Damaged goods",
            "currency": "AED",
            "lines": [{"description": "Allowance", "quantity": "1", "unit_price": "50.00", "tax_rate": "0.00"}],
        },
        headers=env["viewer"],
    )
    assert rv.status_code == 403

    # Linked credit note exceeding invoice balance is rejected
    r_over = client.post(
        f"/api/v1/finance/{b}/credit-notes",
        json={
            "customer_id": env["customer_id"],
            "invoice_id": inv1["id"],
            "credit_note_date": "2027-01-12",
            "reason": "Over credit",
            "currency": "AED",
            "lines": [{"description": "Too much", "quantity": "1", "unit_price": "150.00", "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    assert r_over.status_code == 400

    # Create standalone credit note in DRAFT
    rc = client.post(
        f"/api/v1/finance/{b}/credit-notes",
        json={
            "customer_id": env["customer_id"],
            "credit_note_date": "2027-01-12",
            "reason": "Volume rebate",
            "currency": "AED",
            "lines": [{"description": "Rebate", "quantity": "1", "unit_price": "60.00", "tax_rate": "0.05"}],
        },
        headers=env["maker"],
    )
    assert rc.status_code == 201, rc.text
    cn = rc.json()
    assert cn["status"] == "DRAFT"
    assert Decimal(cn["total_amount"]) == Decimal("63.0000")

    # Edit DRAFT credit note
    re = client.patch(
        f"/api/v1/finance/{b}/credit-notes/{cn['id']}",
        json={
            "reason": "Updated rebate",
            "lines": [{"description": "Rebate updated", "quantity": "1", "unit_price": "70.00", "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    assert re.status_code == 200, re.text
    assert Decimal(re.json()["total_amount"]) == Decimal("70.0000")

    # Self-approval blocked (403)
    rsod = client.post(f"/api/v1/finance/{b}/credit-notes/{cn['id']}/issue", headers=env["maker"])
    assert rsod.status_code == 403

    # Checker issues credit note -> balanced GL entry
    riss = client.post(f"/api/v1/finance/{b}/credit-notes/{cn['id']}/issue", headers=env["checker"])
    assert riss.status_code == 200, riss.text
    issued_cn = riss.json()
    assert issued_cn["status"] == "ISSUED"
    _assert_journal_balanced(db_session, issued_cn["journal_entry_id"])

    # Issued credit note cannot be edited
    re2 = client.patch(
        f"/api/v1/finance/{b}/credit-notes/{cn['id']}",
        json={"reason": "Should fail"},
        headers=env["maker"],
    )
    assert re2.status_code == 400

    # Apply partial credit across inv1 (40) and inv2 (30)
    ra = client.post(
        f"/api/v1/finance/{b}/credit-notes/{cn['id']}/apply",
        json={
            "allocation_date": "2027-01-13",
            "allocations": [
                {"invoice_id": inv1["id"], "amount": "40.00"},
                {"invoice_id": inv2["id"], "amount": "30.00"},
            ],
        },
        headers=env["maker"],
    )
    assert ra.status_code == 200, ra.text
    assert ra.json()["status"] == "APPLIED"
    assert Decimal(ra.json()["remaining_credit"]) == Decimal("0.0000")

    # Applied credit note cannot be reversed
    rrev = client.post(
        f"/api/v1/finance/{b}/credit-notes/{cn['id']}/reverse",
        json={"reason": "Attempt reverse"},
        headers=env["maker"],
    )
    assert rrev.status_code == 400

    # Detail & audit trail + cross-tenant check
    rd = client.get(f"/api/v1/finance/{b}/credit-notes/{cn['id']}", headers=env["viewer"])
    assert rd.status_code == 200
    assert len(rd.json()["allocations"]) == 2
    assert len(rd.json()["audit_events"]) >= 3

    rf = client.get(f"/api/v1/finance/{b}/credit-notes/{cn['id']}", headers=env["foreign"])
    assert rf.status_code == 403

    # Unapplied credit note can be reversed by Maker (different from Checker who issued)
    rc2 = client.post(
        f"/api/v1/finance/{b}/credit-notes",
        json={
            "customer_id": env["customer_id"],
            "credit_note_date": "2027-01-14",
            "reason": "Error CN",
            "currency": "AED",
            "lines": [{"description": "Err", "quantity": "1", "unit_price": "25.00", "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    cn2 = rc2.json()
    client.post(f"/api/v1/finance/{b}/credit-notes/{cn2['id']}/issue", headers=env["checker"])
    rrev2 = client.post(
        f"/api/v1/finance/{b}/credit-notes/{cn2['id']}/reverse",
        json={"reason": "Issued in error"},
        headers=env["maker"],
    )
    assert rrev2.status_code == 200, rrev2.text
    assert rrev2.json()["status"] == "VOIDED"


def test_wp16_customer_advances_liability_allocation_and_refund(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_a"]
    inv = _issue_invoice(client, env, "120.00")

    # Create advance
    rc = client.post(
        f"/api/v1/finance/{b}/customer-advances",
        json={
            "customer_id": env["customer_id"],
            "receipt_date": "2027-01-15",
            "amount": "200.00",
            "currency": "AED",
            "payment_method": "BANK_TRANSFER",
            "reference": "ADV-REF-01",
        },
        headers=env["maker"],
    )
    assert rc.status_code == 201, rc.text
    adv = rc.json()
    assert adv["status"] == "DRAFT"

    # Self-approve blocked
    assert (
        client.post(f"/api/v1/finance/{b}/customer-advances/{adv['id']}/approve", headers=env["maker"]).status_code
        == 403
    )

    # Checker approves -> posts Dr Bank / Cr 2150 Liability (NOT Revenue!)
    ra = client.post(f"/api/v1/finance/{b}/customer-advances/{adv['id']}/approve", headers=env["checker"])
    assert ra.status_code == 200, ra.text
    posted_adv = ra.json()
    assert posted_adv["status"] == "POSTED"
    _assert_journal_balanced(db_session, posted_adv["journal_entry_id"])

    jlines = db_session.execute(
        select(JournalLine).where(JournalLine.journal_entry_id == posted_adv["journal_entry_id"])
    ).scalars().all()
    cr_accounts = [db_session.get(Account, l.account_id) for l in jlines if l.credit_amount > 0]
    assert cr_accounts[0].account_code == "2150"
    assert cr_accounts[0].account_type == "LIABILITY"

    # Apply 120.00 to invoice -> invoice PAID, advance PARTIALLY_APPLIED (80.00 remaining)
    rapp = client.post(
        f"/api/v1/finance/{b}/customer-advances/{adv['id']}/apply",
        json={"allocation_date": "2027-01-16", "allocations": [{"invoice_id": inv["id"], "amount": "120.00"}]},
        headers=env["maker"],
    )
    assert rapp.status_code == 200, rapp.text
    assert rapp.json()["status"] == "PARTIALLY_APPLIED"
    assert Decimal(rapp.json()["unapplied_balance"]) == Decimal("80.0000")

    # Over-refund rejected
    rovr = client.post(
        f"/api/v1/finance/{b}/customer-advances/{adv['id']}/refund",
        json={"refund_amount": "90.00", "refund_date": "2027-01-17", "reason": "Too much"},
        headers=env["maker"],
    )
    assert rovr.status_code == 400

    # Valid refund of remaining 80.00 by Maker (distinct from Checker who approved)
    rref = client.post(
        f"/api/v1/finance/{b}/customer-advances/{adv['id']}/refund",
        json={"refund_amount": "80.00", "refund_date": "2027-01-17", "reason": "Return excess deposit"},
        headers=env["maker"],
    )
    assert rref.status_code == 200, rref.text
    assert Decimal(rref.json()["unapplied_balance"]) == Decimal("0.0000")
    _assert_journal_balanced(db_session, rref.json()["refund_journal_entry_id"])

    # Customer statement reflects credit notes & advances
    rstmt = client.get(f"/api/v1/finance/{b}/customers/{env['customer_id']}/statement", headers=env["viewer"])
    assert rstmt.status_code == 200
    assert "credit_notes" in rstmt.json()
    assert "customer_advances" in rstmt.json()


def test_wp16_vendor_prepayments_asset_allocation_and_supplier_statement(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_a"]
    exp_acc = db_session.execute(
        select(Account).where(Account.business_id == b, Account.account_code == "6060")
    ).scalar_one()

    # Create & approve vendor bill
    rb = client.post(
        f"/api/v1/finance/{b}/vendor-bills",
        json={
            "supplier_id": env["supplier_id"],
            "bill_number": "BILL-WP16-001",
            "bill_date": "2027-01-10",
            "due_date": "2027-02-10",
            "currency": "AED",
            "lines": [
                {
                    "description": "Office Supplies",
                    "quantity": "1",
                    "unit_price": "150.00",
                    "tax_rate": "0.00",
                    "account_id": exp_acc.id,
                }
            ],
        },
        headers=env["maker"],
    )
    assert rb.status_code == 201, rb.text
    bill = rb.json()
    rba = client.post(f"/api/v1/finance/{b}/vendor-bills/{bill['id']}/approve", headers=env["checker"])
    assert rba.status_code == 200, rba.text

    # Create vendor prepayment
    rp = client.post(
        f"/api/v1/finance/{b}/vendor-prepayments",
        json={
            "supplier_id": env["supplier_id"],
            "payment_date": "2027-01-11",
            "amount": "250.00",
            "currency": "AED",
            "reference": "VPP-001",
        },
        headers=env["maker"],
    )
    assert rp.status_code == 201, rp.text
    pp = rp.json()

    # Approve -> posts Dr 1310 Asset (NOT Expense!) / Cr Bank
    rpa = client.post(f"/api/v1/finance/{b}/vendor-prepayments/{pp['id']}/approve", headers=env["checker"])
    assert rpa.status_code == 200, rpa.text
    _assert_journal_balanced(db_session, rpa.json()["journal_entry_id"])

    jlines = db_session.execute(
        select(JournalLine).where(JournalLine.journal_entry_id == rpa.json()["journal_entry_id"])
    ).scalars().all()
    dr_accounts = [db_session.get(Account, l.account_id) for l in jlines if l.debit_amount > 0]
    assert dr_accounts[0].account_code == "1310"
    assert dr_accounts[0].account_type == "ASSET"

    # Apply 150.00 to bill
    rapp = client.post(
        f"/api/v1/finance/{b}/vendor-prepayments/{pp['id']}/apply",
        json={"allocation_date": "2027-01-12", "allocations": [{"bill_id": bill["id"], "amount": "150.00"}]},
        headers=env["maker"],
    )
    assert rapp.status_code == 200, rapp.text
    assert rapp.json()["status"] == "PARTIALLY_APPLIED"
    assert Decimal(rapp.json()["unapplied_balance"]) == Decimal("100.0000")

    # Supplier statement includes bill and prepayment
    rss = client.get(
        f"/api/v1/finance/{b}/suppliers/{env['supplier_id']}/statement?as_of_date=2027-01-31",
        headers=env["viewer"],
    )
    assert rss.status_code == 200, rss.text
    assert len(rss.json()["bills"]) >= 1
    assert len(rss.json()["vendor_prepayments"]) >= 1


def test_wp16_bank_reconciliation_multi_match_exclude_and_close_session(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_a"]
    bank_gl = db_session.execute(
        select(Account).where(Account.business_id == b, Account.account_code == "1020")
    ).scalar_one()
    rev_gl = db_session.execute(
        select(Account).where(Account.business_id == b, Account.account_code == "4010")
    ).scalar_one()

    # Create bank account
    rba = client.post(
        f"/api/v1/finance/{b}/bank-accounts",
        json={
            "gl_account_id": bank_gl.id,
            "account_name": "WP16 Emirates NBD",
            "bank_name": "Emirates NBD",
            "currency": "AED",
        },
        headers=env["maker"],
    )
    assert rba.status_code == 201, rba.text
    bank_acct_id = rba.json()["id"]

    # Post two GL entries totaling 100.00 into bank_gl
    jl_ids: list[str] = []
    for idx, amt in enumerate(["60.0000", "40.0000"], start=1):
        je = LedgerService.create_journal_entry(
            db_session,
            business_id=b,
            entry_date=date(2027, 1, 20),
            accounting_date=date(2027, 1, 20),
            description=f"Deposit {idx}",
            lines=[
                {"account_id": bank_gl.id, "debit_amount": Decimal(amt), "credit_amount": Decimal("0.0000")},
                {"account_id": rev_gl.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal(amt)},
            ],
            created_by="u_wp16_maker",
        )
        posted = LedgerService.post_entry(
            db_session,
            business_id=b,
            entry_id=je.id,
            posted_by="u_wp16_checker",
            rationale="Bank deposit",
            actor_role="admin",
            is_system_origin=True,
        )
        bank_line = next(l for l in posted.lines if l.account_id == bank_gl.id)
        jl_ids.append(bank_line.id)
    db_session.commit()

    # Import CSV with 100.00 deposit + 10.00 excluded info line
    csv_body = (
        "transaction_date,description,amount,reference\n"
        "2027-01-20,Batch Deposit,100.00,DEP-100\n"
        "2027-01-21,Memo Entry,-10.00,MEMO-1\n"
    )
    rimp = client.post(
        f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/import-csv",
        json={"file_name": "stmt_jan27.csv", "csv_content": csv_body},
        headers=env["maker"],
    )
    assert rimp.status_code in (200, 201), rimp.text

    txns = client.get(f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/transactions", headers=env["viewer"]).json()
    dep_txn = next(t for t in txns if t["reference"] == "DEP-100")
    memo_txn = next(t for t in txns if t["reference"] == "MEMO-1")

    # Multi-match 100.00 to 60 + 40 GL lines
    rmm = client.post(
        f"/api/v1/finance/{b}/bank-transactions/{dep_txn['id']}/match-multi",
        json={"journal_line_ids": jl_ids},
        headers=env["maker"],
    )
    assert rmm.status_code == 200, rmm.text
    assert rmm.json()["reconciliation_status"] == "MATCHED"

    # Exclude memo line
    rex = client.post(
        f"/api/v1/finance/{b}/bank-transactions/{memo_txn['id']}/exclude",
        json={"reason": "Bank memo non-posting item"},
        headers=env["maker"],
    )
    assert rex.status_code == 200, rex.text
    assert rex.json()["reconciliation_status"] == "EXCLUDED"

    # Create reconciliation close session
    rsess = client.post(
        f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/reconciliation-sessions",
        json={
            "statement_start_date": "2027-01-01",
            "statement_end_date": "2027-01-31",
            "opening_balance": "0.00",
            "closing_balance": "100.00",
            "notes": "Jan 2027 close",
        },
        headers=env["maker"],
    )
    assert rsess.status_code == 201, rsess.text
    sess_id = rsess.json()["id"]
    assert rsess.json()["unmatched_count"] == 0

    # Submit + Maker/Checker approve
    assert (
        client.post(
            f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/submit", headers=env["maker"]
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=env["maker"]
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=env["checker"]
        ).status_code
        == 200
    )

    # Unmatching a transaction inside an APPROVED period is blocked
    rum = client.post(
        f"/api/v1/finance/{b}/bank-transactions/{dep_txn['id']}/unmatch",
        json={"reason": "Should fail"},
        headers=env["maker"],
    )
    assert rum.status_code == 400

    # Audit trail endpoint returns history
    raud = client.get(f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/audit", headers=env["viewer"])
    assert raud.status_code == 200
    assert len(raud.json()) >= 2


def test_wp16_closed_period_protection(client: TestClient, env: dict[str, Any]) -> None:
    b = env["biz_a"]
    # Create advance in closed period 2026-12 -> approval must fail
    rc = client.post(
        f"/api/v1/finance/{b}/customer-advances",
        json={
            "customer_id": env["customer_id"],
            "receipt_date": "2026-12-15",
            "amount": "50.00",
            "currency": "AED",
        },
        headers=env["maker"],
    )
    assert rc.status_code == 201
    ra = client.post(
        f"/api/v1/finance/{b}/customer-advances/{rc.json()['id']}/approve", headers=env["checker"]
    )
    assert ra.status_code == 400
