"""WP-26 regression tests for WP25-GAP-01, WP25-GAP-02, and WP25-GAP-03.

Disposable in-memory SQLite only. Fictional data only.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal

import pytest
from app.api.v1.endpoints import commercial, finance
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.bank_reconciliation import FinanceBankAccount
from app.models.finance.journal import JournalEntry, JournalLine
from app.models.finance.payables import Supplier
from app.models.finance.period import AccountingPeriod
from app.models.finance.tax_and_fx import TaxPolicy
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.maker_checker_service import MakerCheckerViolationError
from app.services.finance.payables_service import PayablesService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture()
def env() -> Generator[dict, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = session_factory()

    app = FastAPI()
    app.include_router(finance.router, prefix="/api/v1/finance")
    app.include_router(commercial.router, prefix="/api/v1/commercial")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db

    org = Organization(id="org_wp26_a", name="WP26 Demo LLC", slug="wp26-demo", status="active")
    org_b = Organization(id="org_wp26_b", name="WP26 Foreign LLC", slug="wp26-foreign", status="active")
    db.add_all([org, org_b])
    db.flush()

    biz = Business(id="biz_wp26_a", organization_id=org.id, name="WP26 Demo LLC", country="UAE", currency="AED", status="active")
    biz_b = Business(id="biz_wp26_b", organization_id=org_b.id, name="WP26 Foreign LLC", country="UAE", currency="AED", status="active")
    db.add_all([biz, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        db.add(UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True))
        db.add(OrganizationMembership(organization_id=org_id, user_id=uid, role=role))
        db.flush()
        return {"Authorization": f"Bearer {AuthService.create_access_token(user_id=uid, email=email)}"}

    maker = mk_user("u_wp26_maker", "maker@wp26.test", org.id, "owner")
    checker = mk_user("u_wp26_checker", "checker@wp26.test", org.id, "admin")
    viewer = mk_user("u_wp26_viewer", "viewer@wp26.test", org.id, "viewer")
    foreign = mk_user("u_wp26_foreign", "foreign@wp26.test", org_b.id, "owner")

    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz.id, currency="AED")
    ChartOfAccountsService.ensure_control_accounts(db, biz.id, currency="AED")
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_b.id, currency="AED")
    db.add(AccountingPeriod(business_id=biz.id, period_code="2027-01", period_name="Jan 2027", start_date=date(2027, 1, 1), end_date=date(2027, 1, 31), is_closed=False))

    db.add_all([
        TaxPolicy(business_id=biz.id, policy_code="WP26_VAT_5", version=1, jurisdiction="UAE", tax_type="VAT", name="UAE 5%", rate=Decimal("0.050000"), is_inclusive=False, is_exempt=False, effective_from=date(2026, 1, 1), output_tax_account_code="2210", input_tax_account_code="2220", evidence_reference="SYNTH_VAT", is_active=True, created_by="u_wp26_maker"),
        TaxPolicy(business_id=biz.id, policy_code="WP26_VAT_INACTIVE", version=1, jurisdiction="UAE", tax_type="VAT", name="Inactive VAT", rate=Decimal("0.050000"), is_inclusive=False, is_exempt=False, effective_from=date(2026, 1, 1), output_tax_account_code="2210", input_tax_account_code="2220", evidence_reference="SYNTH_INACTIVE", is_active=False, created_by="u_wp26_maker"),
        TaxPolicy(business_id=biz_b.id, policy_code="WP26_FOREIGN_VAT", version=1, jurisdiction="UAE", tax_type="VAT", name="Foreign VAT", rate=Decimal("0.050000"), is_inclusive=False, is_exempt=False, effective_from=date(2026, 1, 1), output_tax_account_code="2210", input_tax_account_code="2220", evidence_reference="SYNTH_FOREIGN", is_active=True, created_by="u_wp26_foreign"),
    ])

    cust = Customer(business_id=biz.id, customer_code="WP26_C1", name="WP26 Customer", email="c@wp26.test", city="Dubai", customer_segment="B2B", acquisition_date=date(2026, 1, 1))
    sup = Supplier(business_id=biz.id, supplier_code="WP26_S1", supplier_name="WP26 Supplier", email="s@wp26.test")
    prod = Product(business_id=biz.id, sku="WP26_P1", name="WP26 Item", category="GOODS", subcategory="GENERAL", selling_price=Decimal("200.00"), unit_cost=Decimal("100.00"))
    db.add_all([cust, sup, prod])

    acc_1020 = ChartOfAccountsService.get_account_by_code(db, biz.id, "1020")
    acc_1020_b = ChartOfAccountsService.get_account_by_code(db, biz_b.id, "1020")
    assert acc_1020 and acc_1020_b

    bank_active = FinanceBankAccount(business_id=biz.id, gl_account_id=acc_1020.id, account_name="Active AED", bank_name="Demo Bank", account_number_last4="1111", currency="AED", is_active=True, created_by="u_wp26_maker")
    bank_inactive = FinanceBankAccount(business_id=biz.id, gl_account_id=acc_1020.id, account_name="Inactive AED", bank_name="Demo Bank", account_number_last4="2222", currency="AED", is_active=False, created_by="u_wp26_maker")
    bank_foreign = FinanceBankAccount(business_id=biz_b.id, gl_account_id=acc_1020_b.id, account_name="Foreign AED", bank_name="Demo Bank", account_number_last4="3333", currency="AED", is_active=True, created_by="u_wp26_foreign")
    db.add_all([bank_active, bank_inactive, bank_foreign])
    db.commit()

    with TestClient(app) as client:
        yield {
            "client": client,
            "db": db,
            "biz": biz,
            "biz_b": biz_b,
            "maker": maker,
            "checker": checker,
            "viewer": viewer,
            "foreign": foreign,
            "cust": cust,
            "sup": sup,
            "prod": prod,
            "acc_1020": acc_1020,
            "bank_active": bank_active,
            "bank_inactive": bank_inactive,
            "bank_foreign": bank_foreign,
        }
    db.close()


def _create_approved_po(client: TestClient, biz_id: str, sup_id: str, prod_id: str, po_num: str, maker: dict, checker: dict) -> str:
    r_po = client.post(
        f"/api/v1/commercial/{biz_id}/purchase-orders",
        json={
            "po_number": po_num,
            "supplier_id": sup_id,
            "order_date": "2027-01-05",
            "expected_date": "2027-01-10",
            "currency": "AED",
            "lines": [{"product_id": prod_id, "description": "5% VAT item", "quantity": "10", "unit_price": "100.00", "tax_rate": "0.05"}],
        },
        headers=maker,
    )
    assert r_po.status_code == 201, r_po.text
    po_id = r_po.json()["id"]
    assert client.post(f"/api/v1/commercial/{biz_id}/purchase-orders/{po_id}/approve", json={}, headers=checker).status_code == 200
    return po_id


def test_gap01_po_to_bill_vat_evidence_and_draft_update(env: dict) -> None:
    c, db, b = env["client"], env["db"], env["biz"].id
    maker, checker, viewer, foreign = env["maker"], env["checker"], env["viewer"], env["foreign"]

    # 1. PO conversion WITH valid active tax evidence -> carries through -> Checker approves -> balanced GL
    po1 = _create_approved_po(c, b, env["sup"].id, env["prod"].id, "WP26-PO-1", maker, checker)
    r_conv1 = c.post(
        f"/api/v1/commercial/{b}/purchase-orders/{po1}/convert-to-bill",
        json={"bill_number": "WP26-BILL-1", "bill_date": "2027-01-06", "due_date": "2027-02-06", "tax_policy_reference": "WP26_VAT_5"},
        headers=maker,
    )
    assert r_conv1.status_code == 201, r_conv1.text
    assert r_conv1.json()["tax_policy_reference"] == "WP26_VAT_5"
    bill1_id = r_conv1.json()["bill_id"]
    assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill1_id}/approve", headers=maker).status_code == 403
    r_app1 = c.post(f"/api/v1/finance/{b}/vendor-bills/{bill1_id}/approve", headers=checker)
    assert r_app1.status_code == 200, r_app1.text
    assert r_app1.json()["tax_policy_reference"] == "WP26_VAT_5"
    assert Decimal(str(r_app1.json()["tax_amount"])) == Decimal("50.0000")

    # 2. PO conversion rejects cross-tenant / invalid / inactive tax policy references
    po2 = _create_approved_po(c, b, env["sup"].id, env["prod"].id, "WP26-PO-2", maker, checker)
    for bad_ref in ("WP26_FOREIGN_VAT", "WP26_VAT_INACTIVE", "DOES_NOT_EXIST"):
        rb = c.post(
            f"/api/v1/commercial/{b}/purchase-orders/{po2}/convert-to-bill",
            json={"bill_number": "WP26-BILL-2", "bill_date": "2027-01-06", "due_date": "2027-02-06", "tax_policy_reference": bad_ref},
            headers=maker,
        )
        assert rb.status_code == 400, f"{bad_ref}: {rb.text}"

    # 3. PO conversion WITHOUT evidence -> approve blocked (400) -> PATCH draft adds valid evidence -> Checker approves
    r_conv2 = c.post(
        f"/api/v1/commercial/{b}/purchase-orders/{po2}/convert-to-bill",
        json={"bill_number": "WP26-BILL-2", "bill_date": "2027-01-06", "due_date": "2027-02-06"},
        headers=maker,
    )
    assert r_conv2.status_code == 201, r_conv2.text
    bill2_id = r_conv2.json()["bill_id"]
    assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}/approve", headers=checker).status_code == 400

    # RBAC & tenant isolation on PATCH draft bill
    assert c.patch(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}", json={"tax_policy_reference": "WP26_VAT_5"}, headers=viewer).status_code == 403
    assert c.patch(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}", json={"tax_policy_reference": "WP26_VAT_5"}, headers=foreign).status_code == 403
    assert c.patch(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}", json={"tax_policy_reference": "WP26_FOREIGN_VAT"}, headers=maker).status_code == 400

    r_patch = c.patch(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}", json={"tax_policy_reference": "WP26_VAT_5"}, headers=maker)
    assert r_patch.status_code == 200, r_patch.text
    assert r_patch.json()["tax_policy_reference"] == "WP26_VAT_5"
    assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}/approve", headers=checker).status_code == 200
    # Approved bill cannot be edited
    assert c.patch(f"/api/v1/finance/{b}/vendor-bills/{bill2_id}", json={"tax_policy_reference": "WP26_VAT_5"}, headers=maker).status_code == 400

    # Verify balanced GL entries (2 bills × 1,050.00 = 2,100.00 Dr = Cr)
    dr, cr = db.execute(
        select(func.sum(JournalLine.debit_amount), func.sum(JournalLine.credit_amount))
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED")
    ).one()
    assert Decimal(str(dr)) == Decimal(str(cr)) == Decimal("2100.0000")


def test_gap02_bill_payment_sod_audit_no_attribute_error(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    c, db, b = env["client"], env["db"], env["biz"].id
    maker, checker = env["maker"], env["checker"]

    r_bill = c.post(
        f"/api/v1/finance/{b}/vendor-bills",
        json={
            "supplier_id": env["sup"].id,
            "bill_number": "WP26-BP-BILL",
            "bill_date": "2027-01-05",
            "due_date": "2027-02-05",
            "tax_policy_reference": "WP26_VAT_5",
            "lines": [{"description": "Service", "quantity": "1", "unit_price": "500.00", "tax_rate": "0.05"}],
        },
        headers=maker,
    )
    assert r_bill.status_code == 201, r_bill.text
    bill_id = r_bill.json()["id"]
    assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=checker).status_code == 200

    # Force MakerCheckerViolationError on direct record_bill_payment to verify audit handler returns 403 (not AttributeError/500)
    # Note: record_isolated_security_audit intentionally skips persistence on ':memory:' SQLite URLs, so capture its exact kwargs.
    orig_record = PayablesService.record_bill_payment
    captured_audits: list[dict] = []

    def raise_sod(*args, **kwargs):
        raise MakerCheckerViolationError("Simulated SoD violation on direct bill payment")

    def capture_audit(**kwargs):
        captured_audits.append(kwargs)

    monkeypatch.setattr(PayablesService, "record_bill_payment", raise_sod)
    monkeypatch.setattr(finance, "record_isolated_security_audit", capture_audit)
    r_sod = c.post(
        f"/api/v1/finance/{b}/vendor-bills/{bill_id}/payments",
        json={"amount": "100.00", "payment_date": "2027-01-06", "payment_number": "WP26-BP-SOD-1"},
        headers=checker,
    )
    assert r_sod.status_code == 403, r_sod.text
    assert len(captured_audits) == 1
    audit = captured_audits[0]
    assert audit["event_category"] == "SOD_VIOLATION_BLOCKED"
    assert audit["target_entity"] == "BillPayment"
    assert audit["target_id"] == "WP26-BP-SOD-1"
    assert audit["actor_id"] == "u_wp26_checker"
    assert audit["change_summary"]["bill_id"] == bill_id
    assert audit["change_summary"]["payment_number"] == "WP26-BP-SOD-1"
    # Confirm zero payment GL entries posted for the rejected attempt
    assert db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b)).scalar_one() == 1

    # Restore and verify normal Maker/Checker staged payment lifecycle
    monkeypatch.setattr(PayablesService, "record_bill_payment", orig_record)
    r_draft = c.post(
        f"/api/v1/finance/{b}/vendor-bills/{bill_id}/payments/draft",
        json={"amount": "200.00", "payment_date": "2027-01-06", "payment_number": "WP26-BP-OK-1"},
        headers=maker,
    )
    assert r_draft.status_code == 201, r_draft.text
    bp_id = r_draft.json()["id"]
    assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/submit", headers=maker).status_code == 200
    assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/authorize", headers=maker, json={}).status_code == 403
    assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/authorize", headers=checker, json={}).status_code == 200
    assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/authorize", headers=checker, json={}).status_code == 400


def test_gap03_advances_prepayments_bank_account_contract(env: dict) -> None:
    c, db, b = env["client"], env["db"], env["biz"].id
    maker, checker = env["maker"], env["checker"]

    # Reject inactive, cross-tenant, and unknown bank_account_id
    for bad_id in (env["bank_inactive"].id, env["bank_foreign"].id, "non-existent-bank-id"):
        assert c.post(
            f"/api/v1/finance/{b}/customer-advances",
            json={"customer_id": env["cust"].id, "receipt_date": "2027-01-10", "amount": "100.00", "bank_account_id": bad_id},
            headers=maker,
        ).status_code == 400
        assert c.post(
            f"/api/v1/finance/{b}/vendor-prepayments",
            json={"supplier_id": env["sup"].id, "payment_date": "2027-01-10", "amount": "100.00", "bank_account_id": bad_id},
            headers=maker,
        ).status_code == 400

    # Accept real FinanceBankAccount.id for both customer advance and vendor prepayment
    r_ca = c.post(
        f"/api/v1/finance/{b}/customer-advances",
        json={"customer_id": env["cust"].id, "receipt_date": "2027-01-10", "amount": "300.00", "bank_account_id": env["bank_active"].id},
        headers=maker,
    )
    assert r_ca.status_code == 201, r_ca.text
    assert c.post(f"/api/v1/finance/{b}/customer-advances/{r_ca.json()['id']}/approve", headers=checker).status_code == 200

    r_vp = c.post(
        f"/api/v1/finance/{b}/vendor-prepayments",
        json={"supplier_id": env["sup"].id, "payment_date": "2027-01-10", "amount": "200.00", "bank_account_id": env["bank_active"].id},
        headers=maker,
    )
    assert r_vp.status_code == 201, r_vp.text
    assert c.post(f"/api/v1/finance/{b}/vendor-prepayments/{r_vp.json()['id']}/approve", headers=checker).status_code == 200

    # Backwards compatibility: legacy GL account ID (1020) still works
    r_legacy = c.post(
        f"/api/v1/finance/{b}/customer-advances",
        json={"customer_id": env["cust"].id, "receipt_date": "2027-01-11", "amount": "50.00", "bank_account_id": env["acc_1020"].id},
        headers=maker,
    )
    assert r_legacy.status_code == 201, r_legacy.text
    assert c.post(f"/api/v1/finance/{b}/customer-advances/{r_legacy.json()['id']}/approve", headers=checker).status_code == 200

    # Posted GL balanced: 300 + 200 + 50 = 550.00 Dr = Cr
    dr, cr = db.execute(
        select(func.sum(JournalLine.debit_amount), func.sum(JournalLine.credit_amount))
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED")
    ).one()
    assert Decimal(str(dr)) == Decimal(str(cr)) == Decimal("550.0000")
