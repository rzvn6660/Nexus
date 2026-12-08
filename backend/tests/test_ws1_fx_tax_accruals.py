"""Workstream 1 Tests: OD-002 FX Revaluation (T+1 Reversal), OD-001 Signed Tax Policy Loader, Accruals/Prepayments, and Subledger List APIs."""

import json
import os
from collections.abc import Generator
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.finance.account import Account
from app.models.finance.bank_reconciliation import FinanceBankAccount
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.tax_and_fx_service import TaxAndFxService
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    require_pg = os.getenv("REQUIRE_POSTGRES", "").strip().lower() in ("true", "1")
    if require_pg:
        raw_url = (os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()
        if not raw_url.startswith("postgresql") and not raw_url.startswith("postgres://"):
            raise RuntimeError("REQUIRE_POSTGRES=true but no PostgreSQL TEST_DATABASE_URL/DATABASE_URL is configured.")
        if raw_url.startswith("postgresql://"):
            raw_url = raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
        elif raw_url.startswith("postgres://"):
            raw_url = raw_url.replace("postgres://", "postgresql+psycopg://", 1)
        engine = create_engine(raw_url)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        assert session.bind is not None and session.bind.dialect.name == "postgresql"
        try:
            yield session
        finally:
            session.rollback()
            session.close()
            engine.dispose()
    else:
        engine = create_engine(
            "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        session = session_factory()
        try:
            yield session
        finally:
            session.close()


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_db_session] = _override_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def _seed_ws1_tenant(db: Session, suffix: str = "a") -> dict:
    uid = uuid4().hex[:6]
    tag = f"{suffix}_{uid}"
    org = Organization(id=f"org_ws1_{tag}", name=f"WS1 Org {tag}", slug=f"ws1-org-{tag}", status="active")
    biz = Business(id=f"biz_ws1_{tag}", organization_id=org.id, name=f"WS1 Biz {tag}", currency="AED", status="active")
    maker = UserIdentity(id=f"u_maker_{tag}", email=f"maker_{tag}@ws1.test", full_name="Maker", password_hash="x", is_active=True, is_verified=True)
    checker = UserIdentity(id=f"u_checker_{tag}", email=f"checker_{tag}@ws1.test", full_name="Checker", password_hash="x", is_active=True, is_verified=True)
    db.add_all([org, biz, maker, checker])
    db.flush()
    db.add_all([
        OrganizationMembership(user_id=maker.id, organization_id=org.id, role="admin"),
        OrganizationMembership(user_id=checker.id, organization_id=org.id, role="owner"),
    ])
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz.id, currency="AED")
    p_dec = AccountingPeriod(
        business_id=biz.id, period_code="2026-12", period_name="2026-12",
        start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), is_closed=False,
    )
    p_jan = AccountingPeriod(
        business_id=biz.id, period_code="2027-01", period_name="2027-01",
        start_date=date(2027, 1, 1), end_date=date(2027, 1, 31), is_closed=False,
    )
    db.add_all([p_dec, p_jan])
    db.commit()
    t_maker = AuthService.create_access_token(user_id=maker.id, email=maker.email, organization_id=org.id, business_id=biz.id)
    t_checker = AuthService.create_access_token(user_id=checker.id, email=checker.email, organization_id=org.id, business_id=biz.id)
    return {
        "org_id": org.id,
        "biz_id": biz.id,
        "period_dec_id": p_dec.id,
        "period_jan_id": p_jan.id,
        "h_maker": {"Authorization": f"Bearer {t_maker}"},
        "h_checker": {"Authorization": f"Bearer {t_checker}"},
    }


def _gen_ed25519_pair() -> tuple[ed25519.Ed25519PrivateKey, str]:
    priv = ed25519.Ed25519PrivateKey.generate()
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv, pub_pem


def test_od002_fx_revaluation_t_plus_1_auto_reversal_and_realized_fx(db_session: Session, client: TestClient):
    ctx = _seed_ws1_tenant(db_session, "fx")
    biz_id = ctx["biz_id"]

    # Ensure USD bank account & GL account exist
    gl_bank = db_session.query(Account).filter(Account.business_id == biz_id, Account.account_code == "1010").first()
    assert gl_bank is not None
    bank = FinanceBankAccount(
        business_id=biz_id, bank_name="Emirates NBD", account_name="USD Operating",
        currency="USD", gl_account_id=gl_bank.id, is_active=True,
    )
    db_session.add(bank)
    db_session.commit()

    csv_body = "transaction_date,description,amount,reference,currency\n2026-12-15,USD Wire,1000.00,WIRE-1,USD\n"
    imp_res = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank.id}/import-csv",
        json={"file_name": "usd.csv", "csv_content": csv_body},
        headers=ctx["h_maker"],
    )
    assert imp_res.status_code == 201

    # Missing closing rate must fail closed on draft
    bad_draft = client.post(
        f"/api/v1/finance/{biz_id}/fx-revaluations/draft",
        json={"period_id": ctx["period_dec_id"], "revaluation_date": "2026-12-31"},
        headers=ctx["h_maker"],
    )
    assert bad_draft.status_code == 400

    # Record historical (3.67) and closing (3.70) rates
    assert client.post(f"/api/v1/finance/{biz_id}/fx-rates", json={"from_currency": "USD", "to_currency": "AED", "rate": "3.6700", "effective_date": "2026-12-15", "source": "CBUAE"}, headers=ctx["h_maker"]).status_code == 201
    assert client.post(f"/api/v1/finance/{biz_id}/fx-rates", json={"from_currency": "USD", "to_currency": "AED", "rate": "3.7000", "effective_date": "2026-12-31", "source": "CBUAE"}, headers=ctx["h_maker"]).status_code == 201

    draft = client.post(
        f"/api/v1/finance/{biz_id}/fx-revaluations/draft",
        json={"period_id": ctx["period_dec_id"], "revaluation_date": "2026-12-31"},
        headers=ctx["h_maker"],
    )
    assert draft.status_code == 201
    run_id = draft.json()["id"]
    assert Decimal(draft.json()["unrealized_gain_loss"]) == Decimal("30.0000")

    # Self-approval by maker must be rejected (403)
    sod_fail = client.post(f"/api/v1/finance/{biz_id}/fx-revaluations/{run_id}/approve-post", headers=ctx["h_maker"])
    assert sod_fail.status_code == 403

    # Independent checker approves -> posts revaluation + T+1 reversal on 2027-01-01
    ok = client.post(f"/api/v1/finance/{biz_id}/fx-revaluations/{run_id}/approve-post", headers=ctx["h_checker"])
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "POSTED"
    assert body["journal_entry_id"] is not None
    assert body["reversal_date"] == "2027-01-01"
    assert body["reversal_journal_entry_id"] is not None

    # Idempotency: second approve-post fails
    dup = client.post(f"/api/v1/finance/{biz_id}/fx-revaluations/{run_id}/approve-post", headers=ctx["h_checker"])
    assert dup.status_code == 400

    # Realized FX gain/loss separation check
    realized_ar = TaxAndFxService.compute_realized_fx_gain_loss(Decimal(1000), Decimal("3.67"), Decimal("3.72"), is_receivable=True)
    assert realized_ar == Decimal("50.0000")


def test_od001_signed_tax_policy_loader_verification_and_revocation(db_session: Session, client: TestClient):
    ctx = _seed_ws1_tenant(db_session, "tax")
    biz_id = ctx["biz_id"]
    priv, pub_pem = _gen_ed25519_pair()

    # Non-owner cannot register signing keys
    assert client.post(f"/api/v1/finance/{biz_id}/tax-keys", json={"key_id": "k1", "public_key_pem": pub_pem}, headers=ctx["h_maker"]).status_code == 403
    assert client.post(f"/api/v1/finance/{biz_id}/tax-keys", json={"key_id": "k1", "public_key_pem": pub_pem}, headers=ctx["h_checker"]).status_code == 201

    pkg = {
        "policy_code": "AE-VAT-5",
        "jurisdiction": "AE",
        "tax_type": "VAT",
        "name": "UAE Standard VAT 5%",
        "rate": "0.05",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "gazette_reference": "Federal Decree-Law No. 8",
    }
    canonical = json.dumps(pkg, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig_hex = priv.sign(canonical).hex()

    # Tampered package rejected
    tampered = dict(pkg, rate="0.00")
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/import-signed", json={"package_payload": tampered, "signature_hex": sig_hex, "key_id": "k1"}, headers=ctx["h_maker"]).status_code == 400

    # Valid import succeeds as INACTIVE (never auto-activated)
    imp = client.post(f"/api/v1/finance/{biz_id}/tax-policies/import-signed", json={"package_payload": pkg, "signature_hex": sig_hex, "key_id": "k1"}, headers=ctx["h_maker"])
    assert imp.status_code == 201
    pol_id = imp.json()["id"]
    assert imp.json()["is_active"] is False

    # Inactive policy fails closed on calculation
    calc_before = client.post(f"/api/v1/finance/{biz_id}/tax-policies/calculate", json={"amount": "1000.00", "jurisdiction": "AE", "tax_type": "VAT", "as_of_date": "2026-06-01"}, headers=ctx["h_maker"])
    assert calc_before.json()["status"] == "UNAVAILABLE"

    # Self-activation blocked (403); checker activates
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/{pol_id}/activate", headers=ctx["h_maker"]).status_code == 403
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/{pol_id}/activate", headers=ctx["h_checker"]).status_code == 200

    # Active calculation succeeds on effective date, fails closed on expired/future/unsupported jurisdiction
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/calculate", json={"amount": "1000.00", "jurisdiction": "AE", "tax_type": "VAT", "as_of_date": "2026-06-01"}, headers=ctx["h_maker"]).json()["tax_amount"] == "50.0000"
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/calculate", json={"amount": "1000.00", "jurisdiction": "AE", "tax_type": "VAT", "as_of_date": "2027-01-01"}, headers=ctx["h_maker"]).json()["status"] == "UNAVAILABLE"
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/calculate", json={"amount": "1000.00", "jurisdiction": "US", "tax_type": "VAT", "as_of_date": "2026-06-01"}, headers=ctx["h_maker"]).json()["status"] == "UNAVAILABLE"

    # Revoking key immediately blocks calculation under that key
    assert client.post(f"/api/v1/finance/{biz_id}/tax-keys/k1/revoke", json={"reason": "Key rotated"}, headers=ctx["h_checker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{biz_id}/tax-policies/calculate", json={"amount": "1000.00", "jurisdiction": "AE", "tax_type": "VAT", "as_of_date": "2026-06-01"}, headers=ctx["h_maker"]).json()["status"] == "UNAVAILABLE"


def test_accruals_prepayments_and_subledger_lists_with_tenant_isolation(db_session: Session, client: TestClient):
    ctx_a = _seed_ws1_tenant(db_session, "a")
    ctx_b = _seed_ws1_tenant(db_session, "b")
    biz_a = ctx_a["biz_id"]

    pl_acct = db_session.query(Account).filter(Account.business_id == biz_a, Account.account_type == "EXPENSE").first()
    bs_acct = db_session.query(Account).filter(Account.business_id == biz_a, Account.account_type == "LIABILITY").first()
    assert pl_acct and bs_acct

    # Missing evidence fails
    bad = client.post(
        f"/api/v1/finance/{biz_a}/accruals",
        json={"schedule_type": "ACCRUAL", "description": "Dec Rent", "total_amount": "1200.00", "start_date": "2026-12-31", "periods_count": 1, "pl_account_id": pl_acct.id, "bs_account_id": bs_acct.id, "evidence_reference": ""},
        headers=ctx_a["h_maker"],
    )
    assert bad.status_code == 400

    # Create accrual -> Maker/Checker approve -> Post -> T+1 reverse
    created = client.post(
        f"/api/v1/finance/{biz_a}/accruals",
        json={"schedule_type": "ACCRUAL", "description": "Dec Utilities Accrual", "total_amount": "500.00", "start_date": "2026-12-31", "periods_count": 1, "pl_account_id": pl_acct.id, "bs_account_id": bs_acct.id, "evidence_reference": "INV-UTIL-2026-12"},
        headers=ctx_a["h_maker"],
    )
    assert created.status_code == 201
    sched_id = created.json()["id"]

    assert client.post(f"/api/v1/finance/{biz_a}/accruals/{sched_id}/approve", headers=ctx_a["h_maker"]).status_code == 403
    assert client.post(f"/api/v1/finance/{biz_a}/accruals/{sched_id}/approve", headers=ctx_a["h_checker"]).status_code == 200

    listed = client.get(f"/api/v1/finance/{biz_a}/accruals", headers=ctx_a["h_maker"])
    assert listed.status_code == 200
    line_id = listed.json()[0]["lines"][0]["id"]

    posted = client.post(f"/api/v1/finance/{biz_a}/accruals/lines/{line_id}/post", headers=ctx_a["h_checker"])
    assert posted.status_code == 200 and posted.json()["status"] == "POSTED"
    # Per-line Maker/Checker: creator cannot post a line (even if they had approver role, checked below on a 2nd schedule)
    sched2 = client.post(
        f"/api/v1/finance/{biz_a}/accruals",
        json={"schedule_type": "PREPAYMENT", "description": "Annual Ins", "total_amount": "300.00", "start_date": "2026-12-01", "periods_count": 3, "pl_account_id": pl_acct.id, "bs_account_id": bs_acct.id, "evidence_reference": "POL-INS-1"},
        headers=ctx_a["h_checker"],
    )
    assert sched2.status_code == 201
    s2_id = sched2.json()["id"]
    assert client.post(f"/api/v1/finance/{biz_a}/accruals/{s2_id}/approve", headers=ctx_a["h_maker"]).status_code == 200
    s2_lines = next(s for s in client.get(f"/api/v1/finance/{biz_a}/accruals", headers=ctx_a["h_maker"]).json() if s["id"] == s2_id)["lines"]
    # Owner (creator of sched2) blocked from self-posting line (403)
    assert client.post(f"/api/v1/finance/{biz_a}/accruals/lines/{s2_lines[0]['id']}/post", headers=ctx_a["h_checker"]).status_code == 403
    # Duplicate post rejected
    assert client.post(f"/api/v1/finance/{biz_a}/accruals/lines/{line_id}/post", headers=ctx_a["h_checker"]).status_code == 400

    rev = client.post(f"/api/v1/finance/{biz_a}/accruals/lines/{line_id}/reverse", headers=ctx_a["h_checker"])
    assert rev.status_code == 200 and rev.json()["status"] == "REVERSED"

    # Subledger GET endpoints: 200 for tenant A, 401 unauth, 403 cross-tenant B
    for ep in ("invoices", "suppliers", "vendor-bills", "fixed-assets", "inventory/movements", "periods", "tax-keys", "accruals"):
        assert client.get(f"/api/v1/finance/{biz_a}/{ep}").status_code == 401
        assert client.get(f"/api/v1/finance/{biz_a}/{ep}", headers=ctx_b["h_checker"]).status_code == 403
        assert client.get(f"/api/v1/finance/{biz_a}/{ep}", headers=ctx_a["h_maker"]).status_code == 200


def test_realized_fx_settlement_ar_and_ap_partial_full_and_fail_closed(db_session: Session, client: TestClient):
    from app.models.customer import Customer
    from app.models.finance.journal import JournalLine
    from app.models.finance.payables import BillStatus, Supplier, VendorBill
    from app.models.finance.receivables import Invoice, InvoiceStatus
    from app.services.finance.payables_service import PayablesService

    ctx = _seed_ws1_tenant(db_session, "rfx")
    biz_id = ctx["biz_id"]
    cust = Customer(business_id=biz_id, customer_code="C-RFX", name="FX Cust", email="fx@cust.test", city="Dubai", customer_segment="B2B", acquisition_date=date(2026, 1, 1))
    sup = Supplier(business_id=biz_id, supplier_code="S-RFX", supplier_name="FX Sup")
    db_session.add_all([cust, sup])
    db_session.flush()

    inv = Invoice(business_id=biz_id, customer_id=cust.id, invoice_number="INV-FX-1", invoice_date=date(2026, 12, 1), due_date=date(2026, 12, 31), currency="USD", subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("100.0000"), amount_paid=Decimal("0.0000"), balance_due=Decimal("100.0000"), status=InvoiceStatus.ISSUED.value)
    bill = VendorBill(business_id=biz_id, supplier_id=sup.id, bill_number="BILL-FX-1", bill_date=date(2026, 12, 1), due_date=date(2026, 12, 31), currency="USD", subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("100.0000"), amount_paid=Decimal("0.0000"), balance_due=Decimal("100.0000"), status=BillStatus.APPROVED.value)
    db_session.add_all([inv, bill])
    db_session.commit()

    # Missing FX rate fails closed (400)
    d_fail = client.post(f"/api/v1/finance/{biz_id}/invoices/{inv.id}/payments/draft", json={"amount": "40.00", "payment_date": "2026-12-10", "payment_method": "BANK_TRANSFER"}, headers=ctx["h_maker"])
    assert d_fail.status_code == 201
    p_id = d_fail.json()["id"]
    assert client.post(f"/api/v1/finance/{biz_id}/invoice-payments/{p_id}/verify", headers=ctx["h_checker"]).status_code == 400

    # Record explicit booking (3.67) and settlement (3.72) FX rates
    TaxAndFxService.record_exchange_rate(db_session, biz_id, "USD", "AED", Decimal("3.6700"), date(2026, 12, 1), "CBUAE")
    TaxAndFxService.record_exchange_rate(db_session, biz_id, "USD", "AED", Decimal("3.7200"), date(2026, 12, 10), "CBUAE")
    db_session.commit()

    # Partial AR settlement ($40): realized gain = 40 * (3.72 - 3.67) = +2.0000 AED
    ok_ar = client.post(f"/api/v1/finance/{biz_id}/invoice-payments/{p_id}/verify", headers=ctx["h_checker"])
    assert ok_ar.status_code == 200
    je_id = ok_ar.json()["journal_entry_id"]
    je_lines = db_session.query(JournalLine).filter(JournalLine.journal_entry_id == je_id).all()
    assert sum(ln.debit_amount for ln in je_lines) == sum(ln.credit_amount for ln in je_lines) == Decimal("148.8000")

    # Full AP settlement ($100): realized FX loss = 100 * (3.67 - 3.72) = -5.0000 AED
    ap_pay = PayablesService.record_bill_payment(db_session, biz_id, bill.id, Decimal("100.00"), date(2026, 12, 10), posted_by="u_checker_rfx", actor_role="owner")
    ap_lines = db_session.query(JournalLine).filter(JournalLine.journal_entry_id == ap_pay.journal_entry_id).all()
    assert sum(ln.debit_amount for ln in ap_lines) == sum(ln.credit_amount for ln in ap_lines) == Decimal("372.0000")


def test_list_invoices_serialization_paid_states_and_isolation(db_session: Session, client: TestClient):
    from app.models.customer import Customer
    from app.models.finance.receivables import Invoice, InvoiceStatus

    ctx_a = _seed_ws1_tenant(db_session, "inva")
    ctx_b = _seed_ws1_tenant(db_session, "invb")
    biz_a = ctx_a["biz_id"]

    # Business with no invoices -> 200 []
    empty_res = client.get(f"/api/v1/finance/{biz_a}/invoices", headers=ctx_a["h_maker"])
    assert empty_res.status_code == 200
    assert empty_res.json() == []

    cust = Customer(
        business_id=biz_a,
        customer_code="C-INV-SER",
        name="Serialization Cust",
        email="invser@cust.test",
        city="Dubai",
        customer_segment="B2B",
        acquisition_date=date(2026, 1, 1),
    )
    db_session.add(cust)
    db_session.flush()

    inv_zero = Invoice(
        business_id=biz_a, customer_id=cust.id, invoice_number="INV-ZERO",
        invoice_date=date(2026, 12, 1), due_date=date(2026, 12, 31), currency="AED",
        subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("100.0000"),
        amount_paid=Decimal("0.0000"), balance_due=Decimal("100.0000"), status=InvoiceStatus.ISSUED.value,
    )
    inv_partial = Invoice(
        business_id=biz_a, customer_id=cust.id, invoice_number="INV-PART",
        invoice_date=date(2026, 12, 2), due_date=date(2026, 12, 31), currency="AED",
        subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("100.0000"),
        amount_paid=Decimal("40.0000"), balance_due=Decimal("60.0000"), status=InvoiceStatus.PARTIALLY_PAID.value,
    )
    inv_full = Invoice(
        business_id=biz_a, customer_id=cust.id, invoice_number="INV-FULL",
        invoice_date=date(2026, 12, 3), due_date=date(2026, 12, 31), currency="AED",
        subtotal=Decimal("50.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("50.0000"),
        amount_paid=Decimal("50.0000"), balance_due=Decimal("0.0000"), status=InvoiceStatus.PAID.value,
    )
    db_session.add_all([inv_zero, inv_partial, inv_full])
    db_session.commit()

    # Auth & cross-tenant isolation
    assert client.get(f"/api/v1/finance/{biz_a}/invoices").status_code == 401
    assert client.get(f"/api/v1/finance/{biz_a}/invoices", headers=ctx_b["h_checker"]).status_code == 403

    res = client.get(f"/api/v1/finance/{biz_a}/invoices", headers=ctx_a["h_maker"])
    assert res.status_code == 200
    by_num = {row["invoice_number"]: row for row in res.json()}
    assert by_num["INV-ZERO"]["paid_amount"] == "0.0000"
    assert by_num["INV-ZERO"]["balance_due"] == "100.0000"
    assert by_num["INV-PART"]["paid_amount"] == "40.0000"
    assert by_num["INV-PART"]["balance_due"] == "60.0000"
    assert by_num["INV-FULL"]["paid_amount"] == "50.0000"
    assert by_num["INV-FULL"]["balance_due"] == "0.0000"


def test_fx_rate_duplicate_returns_409_and_preserves_integrity(db_session: Session, client: TestClient, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    ctx_a = _seed_ws1_tenant(db_session, "fxa")
    ctx_b = _seed_ws1_tenant(db_session, "fxb")
    biz_a = ctx_a["biz_id"]
    biz_b = ctx_b["biz_id"]

    payload = {
        "from_currency": "USD",
        "to_currency": "AED",
        "rate": "3.6725",
        "effective_date": "2026-12-15",
        "source": "CBUAE",
    }

    # First valid insertion -> 201
    r1 = client.post(f"/api/v1/finance/{biz_a}/fx-rates", json=payload, headers=ctx_a["h_maker"])
    assert r1.status_code == 201

    # Exact duplicate -> 409 Conflict
    r_dup = client.post(f"/api/v1/finance/{biz_a}/fx-rates", json=payload, headers=ctx_a["h_maker"])
    assert r_dup.status_code == 409

    # Different effective date or currency pair -> 201
    r_diff_date = client.post(
        f"/api/v1/finance/{biz_a}/fx-rates",
        json={**payload, "effective_date": "2026-12-16"},
        headers=ctx_a["h_maker"],
    )
    assert r_diff_date.status_code == 201
    r_diff_pair = client.post(
        f"/api/v1/finance/{biz_a}/fx-rates",
        json={**payload, "from_currency": "EUR", "rate": "4.0100"},
        headers=ctx_a["h_maker"],
    )
    assert r_diff_pair.status_code == 201

    # Cross-tenant isolation: Tenant B cannot write to Tenant A (403), but can write same tuple to Tenant B (201)
    assert client.post(f"/api/v1/finance/{biz_a}/fx-rates", json=payload, headers=ctx_b["h_maker"]).status_code == 403
    assert client.post(f"/api/v1/finance/{biz_b}/fx-rates", json=payload, headers=ctx_b["h_maker"]).status_code == 201

    # Simulate concurrent race where unique constraint triggers during flush -> 409 Conflict
    from app.models.finance.tax_and_fx import FxExchangeRate

    orig_flush = db_session.flush

    def _race_flush(*args, **kwargs):
        if any(isinstance(obj, FxExchangeRate) for obj in db_session.new):
            raise IntegrityError(
                "INSERT",
                {},
                Exception('duplicate key value violates unique constraint "uq_fx_rate_biz_pair_date_source"'),
            )
        return orig_flush(*args, **kwargs)

    monkeypatch.setattr(db_session, "flush", _race_flush)
    r_race = client.post(
        f"/api/v1/finance/{biz_a}/fx-rates",
        json={**payload, "effective_date": "2026-12-17"},
        headers=ctx_a["h_maker"],
    )
    assert r_race.status_code == 409

    # Unrelated IntegrityError must NOT be converted to TaxAndFxConflictError
    def _other_integrity_error(*args, **kwargs):
        if any(isinstance(obj, FxExchangeRate) for obj in db_session.new):
            raise IntegrityError("INSERT", {}, Exception("NOT NULL constraint failed: other_column"))
        return orig_flush(*args, **kwargs)

    monkeypatch.setattr(db_session, "flush", _other_integrity_error)
    with pytest.raises(IntegrityError):
        TaxAndFxService.record_exchange_rate(
            db=db_session,
            business_id=biz_a,
            from_currency="GBP",
            to_currency="AED",
            rate=Decimal("4.6500"),
            effective_date=date(2026, 12, 18),
            source="CBUAE",
        )
    monkeypatch.setattr(db_session, "flush", orig_flush)


def test_list_vendor_bills_serialization_paid_states_and_isolation(db_session: Session, client: TestClient):
    from app.models.finance.payables import BillStatus, Supplier, VendorBill

    ctx_a = _seed_ws1_tenant(db_session, "billa")
    ctx_b = _seed_ws1_tenant(db_session, "billb")
    biz_a = ctx_a["biz_id"]

    # Business with no vendor bills -> 200 []
    empty_res = client.get(f"/api/v1/finance/{biz_a}/vendor-bills", headers=ctx_a["h_maker"])
    assert empty_res.status_code == 200
    assert empty_res.json() == []

    sup = Supplier(business_id=biz_a, supplier_code="S-BILL-SER", supplier_name="Serialization Sup")
    db_session.add(sup)
    db_session.flush()

    bill_unpaid = VendorBill(
        business_id=biz_a, supplier_id=sup.id, bill_number="BILL-ZERO",
        bill_date=date(2026, 12, 1), due_date=date(2026, 12, 31), currency="AED",
        subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("100.0000"),
        amount_paid=Decimal("0.0000"), balance_due=Decimal("100.0000"), status=BillStatus.APPROVED.value,
    )
    bill_partial = VendorBill(
        business_id=biz_a, supplier_id=sup.id, bill_number="BILL-PART",
        bill_date=date(2026, 12, 2), due_date=date(2026, 12, 31), currency="AED",
        subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("100.0000"),
        amount_paid=Decimal("40.0000"), balance_due=Decimal("60.0000"), status=BillStatus.PARTIALLY_PAID.value,
    )
    bill_full = VendorBill(
        business_id=biz_a, supplier_id=sup.id, bill_number="BILL-FULL",
        bill_date=date(2026, 12, 3), due_date=date(2026, 12, 31), currency="AED",
        subtotal=Decimal("50.0000"), tax_amount=Decimal("0.0000"), total_amount=Decimal("50.0000"),
        amount_paid=Decimal("50.0000"), balance_due=Decimal("0.0000"), status=BillStatus.PAID.value,
    )
    db_session.add_all([bill_unpaid, bill_partial, bill_full])
    db_session.commit()

    # Auth & cross-tenant isolation
    assert client.get(f"/api/v1/finance/{biz_a}/vendor-bills").status_code == 401
    assert client.get(f"/api/v1/finance/{biz_a}/vendor-bills", headers=ctx_b["h_checker"]).status_code == 403

    res = client.get(f"/api/v1/finance/{biz_a}/vendor-bills", headers=ctx_a["h_maker"])
    assert res.status_code == 200
    by_num = {row["bill_number"]: row for row in res.json()}
    assert by_num["BILL-ZERO"]["paid_amount"] == "0.0000"
    assert by_num["BILL-ZERO"]["balance_due"] == "100.0000"
    assert by_num["BILL-PART"]["paid_amount"] == "40.0000"
    assert by_num["BILL-PART"]["balance_due"] == "60.0000"
    assert by_num["BILL-FULL"]["paid_amount"] == "50.0000"
    assert by_num["BILL-FULL"]["balance_due"] == "0.0000"


def test_lookup_customers_and_products_tenant_isolation_and_non_sensitive(db_session: Session, client: TestClient):
    from app.models.customer import Customer
    from app.models.product import Product

    ctx_a = _seed_ws1_tenant(db_session, "lka")
    ctx_b = _seed_ws1_tenant(db_session, "lkb")
    biz_a = ctx_a["biz_id"]
    biz_b = ctx_b["biz_id"]

    # Empty state -> 200 []
    assert client.get(f"/api/v1/finance/{biz_a}/customers", headers=ctx_a["h_maker"]).json() == []
    assert client.get(f"/api/v1/finance/{biz_a}/products", headers=ctx_a["h_maker"]).json() == []

    c_a = Customer(
        business_id=biz_a, customer_code="CUST-ALPHA", name="Alpha Trading",
        email="secret-pii@alpha.test", phone="+971500000001", city="Dubai",
        customer_segment="B2B", acquisition_date=date(2026, 1, 1),
    )
    c_b = Customer(
        business_id=biz_b, customer_code="CUST-BETA", name="Beta Corp",
        email="pii@beta.test", city="Abu Dhabi", customer_segment="Retail",
        acquisition_date=date(2026, 1, 1),
    )
    p_a = Product(
        business_id=biz_a, sku="SKU-100", name="Widget Pro",
        category="Hardware", subcategory="Components",
        unit_cost=Decimal("10.0000"), selling_price=Decimal("25.0000"), active=True,
    )
    p_b = Product(
        business_id=biz_b, sku="SKU-200", name="Other Biz Item",
        category="Other", subcategory="Sub",
        unit_cost=Decimal("5.0000"), selling_price=Decimal("15.0000"), active=True,
    )
    db_session.add_all([c_a, c_b, p_a, p_b])
    db_session.commit()

    # Unauthenticated -> 401; Cross-tenant -> 403
    assert client.get(f"/api/v1/finance/{biz_a}/customers").status_code == 401
    assert client.get(f"/api/v1/finance/{biz_a}/products").status_code == 401
    assert client.get(f"/api/v1/finance/{biz_a}/customers", headers=ctx_b["h_maker"]).status_code == 403
    assert client.get(f"/api/v1/finance/{biz_a}/products", headers=ctx_b["h_maker"]).status_code == 403

    # Authorized lookup returns only tenant A & omits email/phone PII
    c_res = client.get(f"/api/v1/finance/{biz_a}/customers?search=alpha", headers=ctx_a["h_maker"])
    assert c_res.status_code == 200
    c_rows = c_res.json()
    assert len(c_rows) == 1
    assert c_rows[0]["customer_code"] == "CUST-ALPHA"
    assert c_rows[0]["name"] == "Alpha Trading"
    assert "email" not in c_rows[0] and "phone" not in c_rows[0]

    p_res = client.get(f"/api/v1/finance/{biz_a}/products?search=widget", headers=ctx_a["h_maker"])
    assert p_res.status_code == 200
    p_rows = p_res.json()
    assert len(p_rows) == 1
    assert p_rows[0]["sku"] == "SKU-100"
    assert p_rows[0]["name"] == "Widget Pro"
