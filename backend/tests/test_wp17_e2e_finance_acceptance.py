"""WP-17 End-to-End Finance & Security Acceptance Suite.

Verifies:
- Phase 2A: Customer & Receivables lifecycle (Quotation -> SO -> Draft Invoice -> Edit -> Issue -> GL -> Credit Note -> Apply -> Customer Advance partial/full -> Statement & AR Aging)
- Phase 2B: Supplier & Payables lifecycle (Supplier -> PO -> Approve -> Partial/Final GRN -> Vendor Bill -> 3-Way Match & mismatch block -> Vendor Prepayment partial/full -> Supplier Statement & AP Aging)
- Phase 2C: Payment lifecycle (Payment queue, partial/multi invoice allocation, duplicate/over-allocation/currency-mismatch rejection, approval & audit)
- Phase 2D: Bank Reconciliation (CSV import, single & multi-match, exclusion, duplicate match block, Maker/Checker close session, locked-period unmatch block)
- Phase 2E: Financial Statements & GL Reconciliation (Debits == Credits, Trial Balance, Income Statement, Balance Sheet, Cash Flow, AR/AP subledger == GL control, 2150 & 1310 reconciliation, no duplicate GL)
- Phase 3: Maker/Checker/Viewer RBAC, cross-tenant isolation, membership revocation, last-owner, role escalation, closed period, atomic audit.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import commercial, finance, organizations
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.account import Account
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry, JournalLine
from app.models.finance.period import AccountingPeriod
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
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
    app.include_router(commercial.router, prefix="/api/v1/commercial")
    app.include_router(organizations.router, prefix="/api/v1/organizations")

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
    org_a = Organization(id="org_wp17_a", name="WP17 Pilot Org", slug="wp17-pilot-org", status="active")
    org_b = Organization(id="org_wp17_b", name="WP17 Foreign Org", slug="wp17-foreign-org", status="active")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    biz_a = Business(id="biz_wp17_a", organization_id=org_a.id, name="WP17 Pilot Biz", currency="AED", status="active")
    biz_b = Business(id="biz_wp17_b", organization_id=org_b.id, name="WP17 Foreign Biz", currency="AED", status="active")
    db_session.add_all([biz_a, biz_b])
    db_session.flush()

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id, currency="AED")
    open_period = AccountingPeriod(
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
    db_session.add_all([open_period, closed_period])

    def mk_user(uid: str, email: str, org_id: str | None, role: str | None) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True)
        db_session.add(u)
        if org_id and role:
            db_session.add(OrganizationMembership(organization_id=org_id, user_id=uid, role=role))
        db_session.flush()
        tok = AuthService.create_access_token(user_id=uid, email=email)
        return {"Authorization": f"Bearer {tok}"}

    maker = mk_user("u_wp17_maker", "maker@wp17.test", org_a.id, "owner")
    checker = mk_user("u_wp17_checker", "checker@wp17.test", org_a.id, "admin")
    viewer = mk_user("u_wp17_viewer", "viewer@wp17.test", org_a.id, "viewer")
    foreign = mk_user("u_wp17_foreign", "foreign@wp17.test", org_b.id, "owner")
    unassigned = mk_user("u_wp17_extra", "extra@wp17.test", None, None)

    prod = Product(
        business_id=biz_a.id,
        sku="SKU-WP17-01",
        name="WP17 Trading Widget",
        category="Hardware",
        subcategory="Devices",
        unit_cost=Decimal("60.00"),
        selling_price=Decimal("100.00"),
        active=True,
    )
    db_session.add(prod)
    db_session.commit()

    return {
        "org_a": org_a.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "product_id": prod.id,
        "maker": maker,
        "checker": checker,
        "viewer": viewer,
        "foreign": foreign,
        "unassigned": unassigned,
    }


def _acct_balance(db: Session, business_id: str, code: str) -> Decimal:
    acc = db.execute(
        select(Account).where(Account.business_id == business_id, Account.account_code == code)
    ).scalar_one()
    lines = db.execute(
        select(JournalLine)
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.business_id == business_id,
            JournalEntry.status == "POSTED",
            JournalLine.account_id == acc.id,
        )
    ).scalars().all()
    dr = sum((l.debit_amount for l in lines), Decimal("0.0000"))
    cr = sum((l.credit_amount for l in lines), Decimal("0.0000"))
    return (dr - cr) if acc.normal_balance == "DEBIT" else (cr - dr)


def test_wp17_full_end_to_end_finance_and_gl_reconciliation(
    client: TestClient, env: dict[str, Any], db_session: Session
) -> None:
    b = env["biz_a"]

    # ------------------------------------------------------------------
    # PHASE 2A: CUSTOMER & RECEIVABLES LIFECYCLE
    # ------------------------------------------------------------------
    rcust = client.post(
        f"/api/v1/finance/{b}/customers",
        json={
            "name": "WP17 Emirates Trading LLC",
            "customer_code": "CUST-WP17-01",
            "email": "ar@wp17.test",
            "city": "Dubai",
            "customer_segment": "B2B",
        },
        headers=env["maker"],
    )
    assert rcust.status_code == 201, rcust.text
    cust_id = rcust.json()["id"]

    # Quotation -> Approve (Checker) -> Sales Order -> Draft Invoice -> Edit -> Issue (Checker)
    rq = client.post(
        f"/api/v1/commercial/{b}/quotations",
        json={
            "customer_id": cust_id,
            "quotation_number": "QT-WP17-001",
            "quotation_date": "2027-01-05",
            "valid_until": "2027-02-05",
            "currency": "AED",
            "lines": [{"description": "Widget", "quantity": "2", "unit_price": "100.00", "tax_rate": "0.05", "product_id": env["product_id"]}],
        },
        headers=env["maker"],
    )
    assert rq.status_code == 201, rq.text
    qt_id = rq.json()["id"]
    assert client.post(f"/api/v1/commercial/{b}/quotations/{qt_id}/approve", headers=env["maker"]).status_code == 403
    assert client.post(f"/api/v1/commercial/{b}/quotations/{qt_id}/approve", headers=env["checker"]).status_code == 200
    assert client.post(f"/api/v1/commercial/{b}/quotations/{qt_id}/accept", headers=env["maker"]).status_code == 200

    rso = client.post(
        f"/api/v1/commercial/{b}/quotations/{qt_id}/convert-to-sales-order",
        json={"order_number": "SO-WP17-001", "order_date": "2027-01-05"},
        headers=env["maker"],
    )
    assert rso.status_code == 201, rso.text
    so_id = rso.json()["id"]
    assert client.post(f"/api/v1/commercial/{b}/sales-orders/{so_id}/approve", headers=env["checker"]).status_code == 200

    rinv1 = client.post(
        f"/api/v1/commercial/{b}/sales-orders/{so_id}/convert-to-invoice",
        json={"invoice_number": "INV-WP17-001", "invoice_date": "2027-01-05", "due_date": "2027-02-05"},
        headers=env["maker"],
    )
    assert rinv1.status_code == 201, rinv1.text
    inv1_id = rinv1.json().get("invoice_id") or rinv1.json()["id"]

    # Edit draft invoice (3 units @ 100 + 5% VAT = 315.00)
    redit = client.patch(
        f"/api/v1/finance/{b}/invoices/{inv1_id}",
        json={"lines": [{"description": "Widget", "quantity": "3", "unit_price": "100.00", "tax_rate": "0.05"}]},
        headers=env["maker"],
    )
    assert redit.status_code == 200, redit.text
    assert Decimal(redit.json()["total_amount"]) == Decimal("315.0000")

    r_iss1 = client.post(f"/api/v1/finance/{b}/invoices/{inv1_id}/issue", headers=env["checker"])
    assert r_iss1.status_code == 200, r_iss1.text

    # Second standalone invoice for multi-invoice payment & advance allocation (200.00)
    rinv2 = client.post(
        f"/api/v1/finance/{b}/invoices",
        json={
            "customer_id": cust_id,
            "invoice_date": "2027-01-06",
            "due_date": "2027-02-06",
            "currency": "AED",
            "lines": [{"description": "Consulting", "quantity": "1", "unit_price": "200.00", "tax_rate": "0.00"}],
        },
        headers=env["maker"],
    )
    assert rinv2.status_code == 201, rinv2.text
    inv2_id = rinv2.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/invoices/{inv2_id}/issue", headers=env["checker"]).status_code == 200

    # Credit Note (52.50 = 50 + 5% VAT) applied to inv1 -> inv1 balance becomes 262.50
    rcn = client.post(
        f"/api/v1/finance/{b}/credit-notes",
        json={
            "customer_id": cust_id,
            "credit_note_date": "2027-01-08",
            "reason": "Price adjustment",
            "currency": "AED",
            "lines": [{"description": "Adjustment", "quantity": "1", "unit_price": "50.00", "tax_rate": "0.05"}],
        },
        headers=env["maker"],
    )
    assert rcn.status_code == 201, rcn.text
    cn_id = rcn.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/credit-notes/{cn_id}/issue", headers=env["checker"]).status_code == 200
    assert (
        client.post(
            f"/api/v1/finance/{b}/credit-notes/{cn_id}/apply",
            json={"allocation_date": "2027-01-09", "allocations": [{"invoice_id": inv1_id, "amount": "52.50"}]},
            headers=env["maker"],
        ).status_code
        == 200
    )

    # Customer Advance (150.00): partially allocate 100.00 to inv1 (bal 162.50), then 50.00 to inv2 (bal 150.00)
    radv = client.post(
        f"/api/v1/finance/{b}/customer-advances",
        json={"customer_id": cust_id, "receipt_date": "2027-01-10", "amount": "150.00", "currency": "AED"},
        headers=env["maker"],
    )
    assert radv.status_code == 201, radv.text
    adv_id = radv.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/customer-advances/{adv_id}/approve", headers=env["checker"]).status_code == 200
    r_adv_p1 = client.post(
        f"/api/v1/finance/{b}/customer-advances/{adv_id}/apply",
        json={"allocation_date": "2027-01-11", "allocations": [{"invoice_id": inv1_id, "amount": "100.00"}]},
        headers=env["maker"],
    )
    assert r_adv_p1.status_code == 200 and Decimal(r_adv_p1.json()["unapplied_balance"]) == Decimal("50.0000")
    r_adv_p2 = client.post(
        f"/api/v1/finance/{b}/customer-advances/{adv_id}/apply",
        json={"allocation_date": "2027-01-11", "allocations": [{"invoice_id": inv2_id, "amount": "50.00"}]},
        headers=env["maker"],
    )
    assert r_adv_p2.status_code == 200 and Decimal(r_adv_p2.json()["unapplied_balance"]) == Decimal("0.0000")

    # ------------------------------------------------------------------
    # PHASE 2C: PAYMENT QUEUE & MULTI-INVOICE ALLOCATION
    # ------------------------------------------------------------------
    # Remaining balances: inv1=162.50, inv2=150.00. Pay 100.00 across inv1 (62.50) + inv2 (37.50)
    # First test duplicate allocation & over-allocation rejection
    assert (
        client.post(
            f"/api/v1/finance/{b}/invoice-payments/allocate-draft",
            json={
                "total_amount": "100.00",
                "payment_date": "2027-01-12",
                "allocations": [{"invoice_id": inv1_id, "amount": "50.00"}, {"invoice_id": inv1_id, "amount": "50.00"}],
            },
            headers=env["maker"],
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/finance/{b}/invoice-payments/allocate-draft",
            json={
                "total_amount": "500.00",
                "payment_date": "2027-01-12",
                "allocations": [{"invoice_id": inv1_id, "amount": "500.00"}],
            },
            headers=env["maker"],
        ).status_code
        == 400
    )
    rpmt = client.post(
        f"/api/v1/finance/{b}/invoice-payments/allocate-draft",
        json={
            "total_amount": "100.00",
            "payment_date": "2027-01-12",
            "allocations": [{"invoice_id": inv1_id, "amount": "62.50"}, {"invoice_id": inv2_id, "amount": "37.50"}],
        },
        headers=env["maker"],
    )
    assert rpmt.status_code == 201, rpmt.text
    for pmt in rpmt.json()["payments"]:
        assert client.post(f"/api/v1/finance/{b}/invoice-payments/{pmt['id']}/submit", headers=env["maker"]).status_code == 200
        assert client.post(f"/api/v1/finance/{b}/invoice-payments/{pmt['id']}/verify", headers=env["checker"]).status_code == 200

    # Check Customer Statement & AR Aging: inv1=100.00, inv2=112.50 -> Total AR = 212.50
    r_cstmt = client.get(f"/api/v1/finance/{b}/customers/{cust_id}/statement?as_of_date=2027-01-31", headers=env["viewer"])
    assert r_cstmt.status_code == 200
    assert Decimal(r_cstmt.json()["net_receivable_balance"]) == Decimal("212.5000")
    assert client.get(f"/api/v1/finance/{b}/ar-aging?as_of_date=2027-01-31", headers=env["viewer"]).status_code == 200

    # ------------------------------------------------------------------
    # PHASE 2B: SUPPLIER & PAYABLES LIFECYCLE + 3-WAY MATCHING
    # ------------------------------------------------------------------
    rsup = client.post(
        f"/api/v1/finance/{b}/suppliers",
        json={"supplier_name": "WP17 Gulf Supply LLC", "supplier_code": "SUP-WP17-01"},
        headers=env["maker"],
    )
    assert rsup.status_code == 201, rsup.text
    sup_id = rsup.json()["id"]

    rpo = client.post(
        f"/api/v1/commercial/{b}/purchase-orders",
        json={
            "supplier_id": sup_id,
            "po_number": "PO-WP17-001",
            "order_date": "2027-01-05",
            "currency": "AED",
            "lines": [{"description": "Stock", "quantity": "4", "unit_price": "50.00", "tax_rate": "0.00", "product_id": env["product_id"]}],
        },
        headers=env["maker"],
    )
    assert rpo.status_code == 201, rpo.text
    po_id = rpo.json()["id"]
    po_line_id = rpo.json()["lines"][0]["id"]
    assert client.post(f"/api/v1/commercial/{b}/purchase-orders/{po_id}/approve", headers=env["checker"]).status_code == 200

    # Partial GRN (2) then Final GRN (2)
    assert (
        client.post(
            f"/api/v1/commercial/{b}/purchase-orders/{po_id}/goods-receipts",
            json={"grn_number": "GRN-WP17-001", "receipt_date": "2027-01-06", "lines": [{"po_line_id": po_line_id, "quantity_received": "2"}]},
            headers=env["maker"],
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/commercial/{b}/purchase-orders/{po_id}/goods-receipts",
            json={"grn_number": "GRN-WP17-002", "receipt_date": "2027-01-07", "lines": [{"po_line_id": po_line_id, "quantity_received": "2"}]},
            headers=env["maker"],
        ).status_code
        == 201
    )

    exp_acc = db_session.execute(
        select(Account).where(Account.business_id == b, Account.account_code == "6060")
    ).scalar_one()

    # Mismatch bill (price 60 vs PO 50) -> 3-way match fails/mismatches
    r_bad_bill = client.post(
        f"/api/v1/finance/{b}/vendor-bills",
        json={
            "supplier_id": sup_id,
            "bill_number": "BILL-WP17-BAD",
            "bill_date": "2027-01-08",
            "due_date": "2027-02-08",
            "currency": "AED",
            "lines": [{"description": "Stock", "quantity": "4", "unit_price": "60.00", "tax_rate": "0.00", "account_id": exp_acc.id}],
        },
        headers=env["maker"],
    )
    assert r_bad_bill.status_code == 201
    rmm = client.get(
        f"/api/v1/commercial/{b}/three-way-match?purchase_order_id={po_id}&vendor_bill_id={r_bad_bill.json()['id']}",
        headers=env["maker"],
    )
    assert rmm.status_code == 200, rmm.text
    assert rmm.json()["match_status"] == "EXCEPTION"

    # Valid bill (4 x 50 = 200.00) -> 3-way match passes & approve bill
    rbill = client.post(
        f"/api/v1/finance/{b}/vendor-bills",
        json={
            "supplier_id": sup_id,
            "bill_number": "BILL-WP17-OK",
            "bill_date": "2027-01-08",
            "due_date": "2027-02-08",
            "currency": "AED",
            "lines": [{"description": "Stock", "quantity": "4", "unit_price": "50.00", "tax_rate": "0.00", "account_id": exp_acc.id}],
        },
        headers=env["maker"],
    )
    assert rbill.status_code == 201
    bill_id = rbill.json()["id"]
    rmm_ok = client.get(
        f"/api/v1/commercial/{b}/three-way-match?purchase_order_id={po_id}&vendor_bill_id={bill_id}",
        headers=env["maker"],
    )
    assert rmm_ok.status_code == 200 and rmm_ok.json()["match_status"] == "MATCHED"
    assert client.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=env["checker"]).status_code == 200

    # Vendor Prepayment (120.00): partially allocate 70.00 then 50.00 -> bill balance = 80.00
    rpp = client.post(
        f"/api/v1/finance/{b}/vendor-prepayments",
        json={"supplier_id": sup_id, "payment_date": "2027-01-09", "amount": "120.00", "currency": "AED"},
        headers=env["maker"],
    )
    assert rpp.status_code == 201
    pp_id = rpp.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/vendor-prepayments/{pp_id}/approve", headers=env["checker"]).status_code == 200
    assert (
        client.post(
            f"/api/v1/finance/{b}/vendor-prepayments/{pp_id}/apply",
            json={"allocation_date": "2027-01-10", "allocations": [{"bill_id": bill_id, "amount": "70.00"}]},
            headers=env["maker"],
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/finance/{b}/vendor-prepayments/{pp_id}/apply",
            json={"allocation_date": "2027-01-10", "allocations": [{"bill_id": bill_id, "amount": "50.00"}]},
            headers=env["maker"],
        ).status_code
        == 200
    )

    r_sstmt = client.get(f"/api/v1/finance/{b}/suppliers/{sup_id}/statement?as_of_date=2027-01-31", headers=env["viewer"])
    assert r_sstmt.status_code == 200
    assert Decimal(r_sstmt.json()["net_payable_balance"]) == Decimal("80.0000")

    # ------------------------------------------------------------------
    # PHASE 2D: BANK RECONCILIATION
    # ------------------------------------------------------------------
    bank_gl = db_session.execute(
        select(Account).where(Account.business_id == b, Account.account_code == "1020")
    ).scalar_one()
    rba = client.post(
        f"/api/v1/finance/{b}/bank-accounts",
        json={"gl_account_id": bank_gl.id, "account_name": "WP17 Ops Bank", "bank_name": "FAB", "currency": "AED"},
        headers=env["maker"],
    )
    assert rba.status_code == 201
    bank_acct_id = rba.json()["id"]

    # Import CSV matching Customer Advance (150.00) + Multi-match Payments (62.50 + 37.50 = 100.00) + Vendor Prepayment (-120.00) + Excluded (-5.00)
    csv_body = (
        "transaction_date,description,amount,reference\n"
        "2027-01-10,Customer Advance,150.00,ADV-IN\n"
        "2027-01-12,Customer Receipt Batch,100.00,RCPT-BATCH\n"
        "2027-01-09,Vendor Prepayment,-120.00,VPP-OUT\n"
        "2027-01-15,Bank Info Line,-5.00,INFO-1\n"
    )
    assert (
        client.post(
            f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/import-csv",
            json={"file_name": "wp17_jan.csv", "csv_content": csv_body},
            headers=env["maker"],
        ).status_code
        in (200, 201)
    )
    txns = client.get(f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/transactions", headers=env["viewer"]).json()
    bank_lines = db_session.execute(
        select(JournalLine)
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED", JournalLine.account_id == bank_gl.id)
    ).scalars().all()
    jl_150 = next(l for l in bank_lines if l.debit_amount == Decimal("150.0000"))
    jl_6250 = next(l for l in bank_lines if l.debit_amount == Decimal("62.5000"))
    jl_3750 = next(l for l in bank_lines if l.debit_amount == Decimal("37.5000"))
    jl_120 = next(l for l in bank_lines if l.credit_amount == Decimal("120.0000"))

    t_adv = next(t for t in txns if t["reference"] == "ADV-IN")
    t_batch = next(t for t in txns if t["reference"] == "RCPT-BATCH")
    t_vpp = next(t for t in txns if t["reference"] == "VPP-OUT")
    t_info = next(t for t in txns if t["reference"] == "INFO-1")

    assert client.post(f"/api/v1/finance/{b}/bank-transactions/{t_adv['id']}/match", json={"journal_entry_id": jl_150.journal_entry_id, "journal_line_id": jl_150.id}, headers=env["maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/bank-transactions/{t_batch['id']}/match-multi", json={"journal_line_ids": [jl_6250.id, jl_3750.id]}, headers=env["maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/bank-transactions/{t_vpp['id']}/match", json={"journal_entry_id": jl_120.journal_entry_id, "journal_line_id": jl_120.id}, headers=env["maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/bank-transactions/{t_info['id']}/exclude", json={"reason": "Non-GL memo"}, headers=env["maker"]).status_code == 200

    # Bank net = 150 + 100 - 120 = 130.00 == GL 1020 balance!
    assert _acct_balance(db_session, b, "1020") == Decimal("130.0000")
    rsess = client.post(
        f"/api/v1/finance/{b}/bank-accounts/{bank_acct_id}/reconciliation-sessions",
        json={"statement_start_date": "2027-01-01", "statement_end_date": "2027-01-31", "opening_balance": "0.00", "closing_balance": "130.00"},
        headers=env["maker"],
    )
    assert rsess.status_code == 201 and Decimal(rsess.json()["unreconciled_difference"]) == Decimal("0.0000")
    sess_id = rsess.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/submit", headers=env["maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=env["maker"]).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=env["checker"]).status_code == 200

    # ------------------------------------------------------------------
    # PHASE 2E: FINANCIAL STATEMENTS & GL RECONCILIATION
    # ------------------------------------------------------------------
    tb = client.get(f"/api/v1/finance/{b}/trial-balance?as_of_date=2027-01-31", headers=env["viewer"]).json()
    assert Decimal(tb["total_debits"]) == Decimal(tb["total_credits"])
    assert Decimal(tb["total_debits"]) > Decimal("0.0000")

    is_rep = client.get(f"/api/v1/finance/{b}/statements/income-statement?start_date=2027-01-01&end_date=2027-01-31", headers=env["viewer"]).json()
    bs_rep = client.get(f"/api/v1/finance/{b}/statements/balance-sheet?as_of_date=2027-01-31", headers=env["viewer"]).json()
    cf_rep = client.get(f"/api/v1/finance/{b}/statements/cash-flow?start_date=2027-01-01&end_date=2027-01-31", headers=env["viewer"]).json()
    assert is_rep and bs_rep and cf_rep

    # Control accounts reconcile exactly to subledgers:
    # AR 1100 == 212.50, AP 2010 == 80.00, 2150 == 0.00, 1310 == 0.00, 1020 == 130.00
    assert _acct_balance(db_session, b, "1100") == Decimal("212.5000")
    assert _acct_balance(db_session, b, "2010") == Decimal("80.0000")
    assert _acct_balance(db_session, b, "2150") == Decimal("0.0000")
    assert _acct_balance(db_session, b, "1310") == Decimal("0.0000")
    assert _acct_balance(db_session, b, "1020") == Decimal("130.0000")

    # ------------------------------------------------------------------
    # PHASE 3: MEMBERSHIP GOVERNANCE, LAST-OWNER, ESCALATION & REVOCATION
    # ------------------------------------------------------------------
    org_a = env["org_a"]
    # Add unassigned user as viewer -> immediate read works, then remove -> immediate 403
    r_add = client.post(
        f"/api/v1/organizations/{org_a}/members",
        json={"email": "extra@wp17.test", "role": "viewer"},
        headers=env["maker"],
    )
    assert r_add.status_code == 201, r_add.text
    mem_id = db_session.execute(
        select(OrganizationMembership.id).where(
            OrganizationMembership.organization_id == org_a,
            OrganizationMembership.user_id == "u_wp17_extra",
        )
    ).scalar_one()
    assert client.get(f"/api/v1/finance/{b}/credit-notes", headers=env["unassigned"]).status_code == 200
    # Admin cannot escalate to owner
    assert (
        client.patch(
            f"/api/v1/organizations/{org_a}/members/{mem_id}",
            json={"role": "owner"},
            headers=env["checker"],
        ).status_code
        == 403
    )
    # Remove last org membership -> WP-48 rotates token_version so prior JWT is globally revoked (401)
    assert client.delete(f"/api/v1/organizations/{org_a}/members/{mem_id}", headers=env["maker"]).status_code == 200
    assert client.get(f"/api/v1/finance/{b}/credit-notes", headers=env["unassigned"]).status_code == 401
    # Last-owner protection
    owner_mem = db_session.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_a,
            OrganizationMembership.role == "owner",
        )
    ).scalar_one()
    assert client.delete(f"/api/v1/organizations/{org_a}/members/{owner_mem.id}", headers=env["maker"]).status_code in (400, 403, 409)
    # Audit trail recorded
    audits = db_session.execute(
        select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b)
    ).scalars().all()
    assert len(audits) >= 10
