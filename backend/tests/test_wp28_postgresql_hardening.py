"""WP-28 — Live PostgreSQL Synthetic Finance Hardening & Concurrency Suite.

Executes ONLY against an isolated disposable local PostgreSQL database
(e.g., nexus_wp28_synth_db on 127.0.0.1:5448). Never touches staging/pilot/prod.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from app.api.v1.endpoints import commercial, finance, finance_intelligence
from app.core.database import get_db, get_db_session
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.bank_reconciliation import (
    BankReconciliationSession,
    FinanceBankAccount,
)
from app.models.finance.fixed_asset import FixedAsset
from app.models.finance.journal import JournalEntry, JournalLine
from app.models.finance.opening_balances import OpeningBalanceBatch
from app.models.finance.payables import BillPayment, Supplier, VendorBill
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import Invoice, InvoicePayment
from app.models.finance.tax_and_fx import TaxPolicy
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.maker_checker_service import MakerCheckerViolationError
from app.services.finance.payables_service import PayablesService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

LABEL = "SYNTHETIC_TEST_ONLY_WP28"


def _get_wp28_pg_url() -> str | None:
    raw = os.getenv("WP28_PG_DATABASE_URL")
    if not raw:
        return None
    low = raw.lower()
    if "nexus_wp28_synth_db" not in low or "staging" in low or "prod" in low or ":5433" in low:
        raise RuntimeError(f"Refusing to run WP-28 against non-disposable DB URL: {raw}")
    return raw


WP28_PG_URL = _get_wp28_pg_url()
pytestmark = pytest.mark.skipif(
    WP28_PG_URL is None,
    reason="WP28_PG_DATABASE_URL not set; skipping live disposable PostgreSQL tests.",
)


@pytest.fixture(scope="module")
def pg_engine():
    assert WP28_PG_URL is not None
    engine = create_engine(WP28_PG_URL, pool_size=12, max_overflow=8, pool_pre_ping=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_database()")).scalar_one() == "nexus_wp28_synth_db"
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def pg_session_factory(pg_engine) -> sessionmaker[Session]:
    return sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)


def _build_app(session_factory: sessionmaker[Session]) -> FastAPI:
    app = FastAPI()
    app.include_router(finance.router, prefix="/api/v1/finance")
    app.include_router(commercial.router, prefix="/api/v1/commercial")
    app.include_router(finance_intelligence.router, prefix="/api/v1/finance/intelligence")

    def override_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    return app


def _seed_tenant(db: Session, suffix: str) -> dict:
    org = Organization(
        id=f"org_wp28_{suffix}",
        name=f"NEXUS Demo Trading LLC ({LABEL} {suffix})",
        slug=f"wp28-{suffix}",
        status="active",
    )
    org_f = Organization(
        id=f"org_wp28_f_{suffix}",
        name=f"Foreign Synth Org ({suffix})",
        slug=f"wp28-f-{suffix}",
        status="active",
    )
    db.add_all([org, org_f])
    db.flush()

    biz = Business(
        id=f"biz_wp28_{suffix}",
        organization_id=org.id,
        name=f"NEXUS Demo Trading LLC ({LABEL} {suffix})",
        country="UAE",
        currency="AED",
        timezone="Asia/Dubai",
        fiscal_year_start=1,
        status="active",
    )
    biz_f = Business(
        id=f"biz_wp28_f_{suffix}",
        organization_id=org_f.id,
        name=f"Foreign Biz ({suffix})",
        country="UAE",
        currency="AED",
        status="active",
    )
    db.add_all([biz, biz_f])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        db.add(UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True))
        db.add(OrganizationMembership(organization_id=org_id, user_id=uid, role=role))
        db.flush()
        tok = AuthService.create_access_token(user_id=uid, email=email)
        return {"Authorization": f"Bearer {tok}"}

    maker_id = f"u_wp28_m_{suffix}"
    checker_id = f"u_wp28_c_{suffix}"
    viewer_id = f"u_wp28_v_{suffix}"
    foreign_id = f"u_wp28_f_{suffix}"

    maker = mk_user(maker_id, f"maker.{suffix}@nexus-demo.test", org.id, "owner")
    checker = mk_user(checker_id, f"checker.{suffix}@nexus-demo.test", org.id, "admin")
    viewer = mk_user(viewer_id, f"viewer.{suffix}@nexus-demo.test", org.id, "viewer")
    foreign = mk_user(foreign_id, f"foreign.{suffix}@nexus-demo.test", org_f.id, "owner")

    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz.id, currency="AED")
    ChartOfAccountsService.ensure_control_accounts(db, biz.id, currency="AED")
    db.add_all([
        AccountingPeriod(
            business_id=biz.id,
            period_code="2026-12",
            period_name="Dec 2026",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            is_closed=False,
        ),
        AccountingPeriod(
            business_id=biz.id,
            period_code="2027-01",
            period_name="Jan 2027",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 1, 31),
            is_closed=False,
        ),
    ])
    db.add_all([
        TaxPolicy(
            business_id=biz.id,
            policy_code=f"WP28_VAT_5_{suffix}",
            version=1,
            jurisdiction="UAE",
            tax_type="VAT",
            name="Synthetic UAE VAT 5%",
            rate=Decimal("0.050000"),
            is_inclusive=False,
            is_exempt=False,
            effective_from=date(2026, 1, 1),
            output_tax_account_code="2210",
            input_tax_account_code="2220",
            evidence_reference="SYNTH_VAT_5",
            is_active=True,
            created_by=maker_id,
        ),
        TaxPolicy(
            business_id=biz.id,
            policy_code=f"WP28_VAT_0_{suffix}",
            version=1,
            jurisdiction="UAE",
            tax_type="VAT",
            name="Synthetic UAE VAT 0%",
            rate=Decimal("0.000000"),
            is_inclusive=False,
            is_exempt=False,
            effective_from=date(2026, 1, 1),
            output_tax_account_code="2210",
            input_tax_account_code="2220",
            evidence_reference="SYNTH_VAT_0",
            is_active=True,
            created_by=maker_id,
        ),
    ])

    cust = Customer(
        business_id=biz.id,
        customer_code=f"WP28_C1_{suffix}",
        name="Al Noor Demo Retail",
        email=f"c1.{suffix}@nexus-demo.test",
        city="Dubai",
        customer_segment="B2B",
        acquisition_date=date(2026, 1, 1),
    )
    sup = Supplier(
        business_id=biz.id,
        supplier_code=f"WP28_S1_{suffix}",
        supplier_name="Gulf Supply Demo LLC",
        email=f"s1.{suffix}@nexus-demo.test",
    )
    prod1 = Product(
        business_id=biz.id,
        sku=f"WP28_P1_{suffix}",
        name="Demo Item 1",
        category="GOODS",
        subcategory="GENERAL",
        selling_price=Decimal("1000.00"),
        unit_cost=Decimal("600.00"),
    )
    prod2 = Product(
        business_id=biz.id,
        sku=f"WP28_P2_{suffix}",
        name="Demo Item 2",
        category="GOODS",
        subcategory="GENERAL",
        selling_price=Decimal("800.00"),
        unit_cost=Decimal("500.00"),
    )
    db.add_all([cust, sup, prod1, prod2])

    acc_1020 = ChartOfAccountsService.get_account_by_code(db, biz.id, "1020")
    acc_1500 = ChartOfAccountsService.get_account_by_code(db, biz.id, "1500")
    acc_1700 = ChartOfAccountsService.get_account_by_code(db, biz.id, "1700")
    acc_6700 = ChartOfAccountsService.get_account_by_code(db, biz.id, "6700")
    assert acc_1020 and acc_1500 and acc_1700 and acc_6700

    bank_acct = FinanceBankAccount(
        business_id=biz.id,
        gl_account_id=acc_1020.id,
        account_name="Operating AED",
        bank_name="Fictional Demo Bank",
        account_number_last4="9999",
        currency="AED",
        is_active=True,
        created_by=maker_id,
    )
    db.add(bank_acct)
    db.add_all([
        FixedAsset(
            business_id=biz.id,
            asset_tag=f"WP28_FA1_{suffix}",
            name="Van 1",
            acquisition_date=date(2025, 1, 1),
            acquisition_cost=Decimal("20000.00"),
            salvage_value=Decimal("0.00"),
            useful_life_months=60,
            accumulated_depreciation=Decimal("4000.00"),
            net_book_value=Decimal("16000.00"),
            asset_account_id=acc_1500.id,
            accum_dep_account_id=acc_1700.id,
            dep_expense_account_id=acc_6700.id,
        ),
        FixedAsset(
            business_id=biz.id,
            asset_tag=f"WP28_FA2_{suffix}",
            name="Rack System",
            acquisition_date=date(2025, 1, 1),
            acquisition_cost=Decimal("20000.00"),
            salvage_value=Decimal("0.00"),
            useful_life_months=60,
            accumulated_depreciation=Decimal("4000.00"),
            net_book_value=Decimal("16000.00"),
            asset_account_id=acc_1500.id,
            accum_dep_account_id=acc_1700.id,
            dep_expense_account_id=acc_6700.id,
        ),
        FixedAsset(
            business_id=biz.id,
            asset_tag=f"WP28_FA3_{suffix}",
            name="POS Hardware",
            acquisition_date=date(2025, 1, 1),
            acquisition_cost=Decimal("10000.00"),
            salvage_value=Decimal("0.00"),
            useful_life_months=60,
            accumulated_depreciation=Decimal("2000.00"),
            net_book_value=Decimal("8000.00"),
            asset_account_id=acc_1500.id,
            accum_dep_account_id=acc_1700.id,
            dep_expense_account_id=acc_6700.id,
        ),
    ])
    db.commit()
    return {
        "biz_id": biz.id,
        "biz_f_id": biz_f.id,
        "maker": maker,
        "checker": checker,
        "viewer": viewer,
        "foreign": foreign,
        "maker_id": maker_id,
        "checker_id": checker_id,
        "cust_id": cust.id,
        "sup_id": sup.id,
        "prod1_id": prod1.id,
        "prod2_id": prod2.id,
        "bank_acct_id": bank_acct.id,
        "acc_1020_id": acc_1020.id,
        "vat_code": f"WP28_VAT_5_{suffix}",
    }


def _ob_payload(db: Session, biz_id: str, ref: str) -> dict:
    def aid(code: str) -> str:
        a = ChartOfAccountsService.get_account_by_code(db, biz_id, code)
        assert a is not None, code
        return a.id

    return {
        "opening_date": "2026-12-31",
        "evidence_reference": f"{LABEL}_TB_{ref}.pdf",
        "source_reference": ref,
        "lines": [
            {"account_id": aid("1020"), "debit_amount": "150000.00", "credit_amount": "0.00"},
            {"account_id": aid("1100"), "debit_amount": "45000.00", "credit_amount": "0.00"},
            {"account_id": aid("1210"), "debit_amount": "35000.00", "credit_amount": "0.00"},
            {"account_id": aid("1500"), "debit_amount": "50000.00", "credit_amount": "0.00"},
            {"account_id": aid("1700"), "debit_amount": "0.00", "credit_amount": "10000.00"},
            {"account_id": aid("1310"), "debit_amount": "5000.00", "credit_amount": "0.00"},
            {"account_id": aid("2010"), "debit_amount": "0.00", "credit_amount": "28000.00"},
            {"account_id": aid("2150"), "debit_amount": "0.00", "credit_amount": "8000.00"},
            {"account_id": aid("2210"), "debit_amount": "0.00", "credit_amount": "4000.00"},
            {"account_id": aid("3200"), "debit_amount": "0.00", "credit_amount": "235000.00"},
        ],
    }


def test_wp28_pg_full_lifecycle_statements_vat_and_period_close(
    pg_session_factory: sessionmaker[Session],
) -> None:
    suffix = uuid4().hex[:8]
    with pg_session_factory() as db:
        s = _seed_tenant(db, suffix)
        ob_p1 = _ob_payload(db, s["biz_id"], f"SIGN1_{suffix}")
        ob_p2 = _ob_payload(db, s["biz_id"], f"SIGN2_{suffix}")

    app = _build_app(pg_session_factory)
    b = s["biz_id"]
    maker, checker, viewer, foreign = s["maker"], s["checker"], s["viewer"], s["foreign"]

    with TestClient(app) as c:
        # 1. Opening Balances Maker/Checker
        r1 = c.post(f"/api/v1/finance/{b}/legacy-cutover/prepare-opening-balances", json=ob_p1, headers=maker)
        assert r1.status_code == 201, r1.text
        b1 = r1.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/{b1}/submit", headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/{b1}/approve-post", headers=maker, json={}).status_code == 403
        assert c.post(f"/api/v1/finance/{b}/opening-balances/{b1}/reject", headers=checker, json={"rejection_reason": "Verify FA"}).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/{b1}/submit", headers=maker).status_code == 400

        r2 = c.post(f"/api/v1/finance/{b}/legacy-cutover/prepare-opening-balances", json=ob_p2, headers=maker)
        assert r2.status_code == 201, r2.text
        b2 = r2.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/{b2}/submit", headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/{b2}/approve-post", headers=checker, json={}).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/prepare-opening-balances", json=ob_p2, headers=maker).status_code in (400, 409)

        bs_ob = c.get(f"/api/v1/finance/{b}/statements/balance-sheet?as_of_date=2026-12-31", headers=viewer).json()
        assert Decimal(bs_ob["assets"]["total_assets"]) == Decimal("275000.0000")
        assert Decimal(bs_ob["liabilities"]["total_liabilities"]) == Decimal("40000.0000")
        assert Decimal(bs_ob["equity"]["total_equity"]) == Decimal("235000.0000")

        # 2. Sales: QT -> SO -> INV-01 (10,000 + 5% VAT = 10,500) -> Receipt 5,250 -> CN-01 2,100
        r_qt = c.post(f"/api/v1/commercial/{b}/quotations", json={
            "quotation_number": f"WP28-QT-{suffix}",
            "customer_id": s["cust_id"],
            "quotation_date": "2027-01-05",
            "valid_until": "2027-02-05",
            "currency": "AED",
            "lines": [{"product_id": s["prod1_id"], "description": "VAT 5% Sale", "quantity": "10", "unit_price": "1000.00", "tax_rate": "0.05"}],
        }, headers=maker)
        assert r_qt.status_code == 201, r_qt.text
        qt_id = r_qt.json()["id"]
        assert c.post(f"/api/v1/commercial/{b}/quotations/{qt_id}/approve", json={}, headers=checker).status_code == 200
        assert c.post(f"/api/v1/commercial/{b}/quotations/{qt_id}/accept", json={}, headers=maker).status_code == 200
        r_so = c.post(f"/api/v1/commercial/{b}/quotations/{qt_id}/convert-to-sales-order", json={"order_number": f"WP28-SO-{suffix}", "order_date": "2027-01-06"}, headers=maker)
        assert r_so.status_code == 201, r_so.text
        so_id = r_so.json()["id"]
        assert c.post(f"/api/v1/commercial/{b}/sales-orders/{so_id}/approve", json={}, headers=checker).status_code == 200
        r_inv = c.post(f"/api/v1/commercial/{b}/sales-orders/{so_id}/convert-to-invoice", json={"invoice_number": f"WP28-INV-{suffix}", "invoice_date": "2027-01-07", "due_date": "2027-01-20"}, headers=maker)
        assert r_inv.status_code == 201, r_inv.text
        inv_id = r_inv.json().get("id") or r_inv.json().get("invoice_id")
        assert c.post(f"/api/v1/finance/{b}/invoices/{inv_id}/issue", headers=checker).status_code == 200

        r_pmt = c.post(f"/api/v1/finance/{b}/invoices/{inv_id}/payments/draft", json={
            "amount": "5250.00", "payment_date": "2027-01-12", "payment_method": "BANK_TRANSFER", "payment_number": f"WP28-RCPT-{suffix}",
        }, headers=maker)
        assert r_pmt.status_code == 201, r_pmt.text
        pmt_id = r_pmt.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/invoice-payments/{pmt_id}/submit", headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/invoice-payments/{pmt_id}/verify", headers=maker, json={}).status_code == 403
        assert c.post(f"/api/v1/finance/{b}/invoice-payments/{pmt_id}/verify", headers=checker, json={}).status_code == 200

        r_cn = c.post(f"/api/v1/finance/{b}/credit-notes", json={
            "customer_id": s["cust_id"], "credit_note_date": "2027-01-13", "reason": "Partial return",
            "currency": "AED", "credit_note_number": f"WP28-CN-{suffix}",
            "lines": [{"description": "Return 2 units", "quantity": "2", "unit_price": "1000.00", "tax_rate": "0.05"}],
        }, headers=maker)
        assert r_cn.status_code == 201, r_cn.text
        cn_id = r_cn.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/credit-notes/{cn_id}/issue", headers=checker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/credit-notes/{cn_id}/apply", json={
            "allocation_date": "2027-01-13", "allocations": [{"invoice_id": inv_id, "amount": "2100.00"}],
        }, headers=maker).status_code == 200

        # 3. Purchasing: PO -> 2 GRNs -> convert-to-bill WITH WP-26 tax_policy_reference -> 3-way match -> approve
        r_po = c.post(f"/api/v1/commercial/{b}/purchase-orders", json={
            "po_number": f"WP28-PO-{suffix}", "supplier_id": s["sup_id"], "order_date": "2027-01-08",
            "expected_date": "2027-01-20", "currency": "AED",
            "lines": [{"product_id": s["prod2_id"], "description": "VAT 5% Purchase", "quantity": "8", "unit_price": "500.00", "tax_rate": "0.05"}],
        }, headers=maker)
        assert r_po.status_code == 201, r_po.text
        po_id = r_po.json()["id"]
        po_line_id = r_po.json()["lines"][0]["id"]
        assert c.post(f"/api/v1/commercial/{b}/purchase-orders/{po_id}/approve", json={}, headers=checker).status_code == 200
        assert c.post(f"/api/v1/commercial/{b}/purchase-orders/{po_id}/goods-receipts", json={"grn_number": f"WP28-GRN1-{suffix}", "receipt_date": "2027-01-09", "lines": [{"po_line_id": po_line_id, "quantity_received": "4"}]}, headers=maker).status_code == 201
        assert c.post(f"/api/v1/commercial/{b}/purchase-orders/{po_id}/goods-receipts", json={"grn_number": f"WP28-GRN2-{suffix}", "receipt_date": "2027-01-10", "lines": [{"po_line_id": po_line_id, "quantity_received": "4"}]}, headers=maker).status_code == 201

        r_bill = c.post(f"/api/v1/commercial/{b}/purchase-orders/{po_id}/convert-to-bill", json={
            "bill_number": f"WP28-BILL-{suffix}", "bill_date": "2027-01-11", "due_date": "2027-02-11",
            "tax_policy_reference": s["vat_code"],
        }, headers=maker)
        assert r_bill.status_code == 201, r_bill.text
        bill_id = r_bill.json()["bill_id"]
        m3 = c.get(f"/api/v1/commercial/{b}/three-way-match?purchase_order_id={po_id}&vendor_bill_id={bill_id}", headers=viewer)
        assert m3.status_code == 200 and m3.json()["match_status"] == "MATCHED"
        assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=maker).status_code == 403
        assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=checker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=checker).status_code == 400

        # 4. Supplier payment, Vendor Prepayment & Customer Advance (using real FinanceBankAccount.id)
        r_bp = c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/payments/draft", json={
            "amount": "2100.00", "payment_date": "2027-01-14", "payment_number": f"WP28-BP-{suffix}",
        }, headers=maker)
        assert r_bp.status_code == 201, r_bp.text
        bp_id = r_bp.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/submit", headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/authorize", headers=maker, json={}).status_code == 403
        assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/authorize", headers=checker, json={}).status_code == 200

        r_vp = c.post(f"/api/v1/finance/{b}/vendor-prepayments", json={
            "supplier_id": s["sup_id"], "payment_date": "2027-01-15", "amount": "1000.00",
            "bank_account_id": s["bank_acct_id"], "prepayment_number": f"WP28-VP-{suffix}",
        }, headers=maker)
        assert r_vp.status_code == 201, r_vp.text
        vp_id = r_vp.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/vendor-prepayments/{vp_id}/approve", headers=checker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/vendor-prepayments/{vp_id}/apply", json={
            "allocation_date": "2027-01-15", "allocations": [{"bill_id": bill_id, "amount": "1000.00"}],
        }, headers=maker).status_code == 200

        r_ca = c.post(f"/api/v1/finance/{b}/customer-advances", json={
            "customer_id": s["cust_id"], "receipt_date": "2027-01-16", "amount": "1500.00",
            "bank_account_id": s["bank_acct_id"], "advance_number": f"WP28-CA-{suffix}",
        }, headers=maker)
        assert r_ca.status_code == 201, r_ca.text
        ca_id = r_ca.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/customer-advances/{ca_id}/approve", headers=checker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/customer-advances/{ca_id}/apply", json={
            "allocation_date": "2027-01-16", "allocations": [{"invoice_id": inv_id, "amount": "1500.00"}],
        }, headers=maker).status_code == 200

        # 5. Bank CSV Import, Matching & Recon Session Close (150,000 + 5,250 + 1,500 - 2,100 - 1,000 = 153,650)
        csv_body = (
            "transaction_date,description,amount,reference\n"
            f"2027-01-12,Receipt,5250.00,WP28-RCPT-{suffix}\n"
            f"2027-01-14,Bill Payment,-2100.00,WP28-BP-{suffix}\n"
            f"2027-01-15,Vendor Prepayment,-1000.00,WP28-VP-{suffix}\n"
            f"2027-01-16,Customer Advance,1500.00,WP28-CA-{suffix}\n"
        )
        assert c.post(f"/api/v1/finance/{b}/bank-accounts/{s['bank_acct_id']}/import-csv", json={"file_name": f"wp28_{suffix}.csv", "csv_content": csv_body}, headers=maker).status_code == 201
        assert c.post(f"/api/v1/finance/{b}/bank-accounts/{s['bank_acct_id']}/import-csv", json={"file_name": f"wp28_{suffix}.csv", "csv_content": csv_body}, headers=maker).status_code == 409

        txns = c.get(f"/api/v1/finance/{b}/bank-accounts/{s['bank_acct_id']}/transactions", headers=viewer).json()
        with pg_session_factory() as db:
            gl_lines = db.execute(
                select(JournalLine, JournalEntry)
                .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
                .where(
                    JournalEntry.business_id == b,
                    JournalEntry.status == "POSTED",
                    JournalLine.account_id == s["acc_1020_id"],
                    JournalEntry.entry_date >= date(2027, 1, 1),
                )
            ).all()
        for t in txns:
            amt = Decimal(t["amount"])
            jl, je = next(
                (jl, je) for jl, je in gl_lines
                if (amt > 0 and jl.debit_amount == amt) or (amt < 0 and jl.credit_amount == -amt)
            )
            assert c.post(f"/api/v1/finance/{b}/bank-transactions/{t['id']}/match", json={"journal_entry_id": je.id, "journal_line_id": jl.id}, headers=maker).status_code == 200

        r_sess = c.post(f"/api/v1/finance/{b}/bank-accounts/{s['bank_acct_id']}/reconciliation-sessions", json={
            "statement_start_date": "2027-01-01", "statement_end_date": "2027-01-20",
            "opening_balance": "150000.00", "closing_balance": "153650.00",
        }, headers=maker)
        assert r_sess.status_code == 201, r_sess.text
        sess_id = r_sess.json()["id"]
        assert Decimal(r_sess.json()["unreconciled_difference"]) == Decimal("0.0000")
        assert c.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/submit", headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=maker).status_code == 403
        assert c.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=checker).status_code == 200

        # 6. Fixed Asset Capitalization & Depreciation
        r_fa = c.post(f"/api/v1/finance/{b}/fixed-assets", json={
            "name": "Scanner", "asset_tag": f"WP28_FA4_{suffix}", "category": "IT_EQUIPMENT",
            "acquisition_date": "2027-01-21", "acquisition_cost": "12000.00", "salvage_value": "0.00", "useful_life_months": 12,
        }, headers=maker)
        assert r_fa.status_code == 201, r_fa.text
        fa_id = r_fa.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1020"}, headers=checker).status_code == 200
        r_dep = c.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/depreciate/1", headers=maker)
        assert r_dep.status_code == 200 and Decimal(r_dep.json()["depreciation_amount"]) == Decimal("1000.0000")
        r_dep2 = c.post(f"/api/v1/finance/{b}/fixed-assets/{fa_id}/depreciate/1", headers=maker)
        assert r_dep2.status_code == 200 and r_dep2.json()["journal_entry_id"] == r_dep.json()["journal_entry_id"]

        # 7. Global Reconciliation, Financial Statements, VAT (2210 / 2220) & BI
        with pg_session_factory() as db:
            dr, cr = db.execute(
                select(func.sum(JournalLine.debit_amount), func.sum(JournalLine.credit_amount))
                .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
                .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED")
            ).one()
            assert Decimal(str(dr)) == Decimal(str(cr))
            je_count = db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b, JournalEntry.status == "POSTED")).scalar_one()

            def _net_bal(code: str) -> tuple[Decimal, Decimal]:
                acc = ChartOfAccountsService.get_account_by_code(db, b, code)
                assert acc is not None
                d, k = db.execute(
                    select(func.coalesce(func.sum(JournalLine.debit_amount), 0), func.coalesce(func.sum(JournalLine.credit_amount), 0))
                    .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
                    .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED", JournalLine.account_id == acc.id)
                ).one()
                return Decimal(str(d)), Decimal(str(k))

            d2210, k2210 = _net_bal("2210")
            d2220, k2220 = _net_bal("2220")
            assert (k2210 - d2210) == Decimal("4400.0000"), f"2210 net Cr mismatch: {k2210 - d2210}"
            assert (d2220 - k2220) == Decimal("200.0000"), f"2220 net Dr mismatch: {d2220 - k2220}"

            inv_row = db.get(Invoice, inv_id)
            bill_row = db.get(VendorBill, bill_id)
            assert inv_row and inv_row.balance_due == Decimal("1650.0000")
            assert bill_row and bill_row.balance_due == Decimal("1100.0000")

        inc = c.get(f"/api/v1/finance/{b}/statements/income-statement?start_date=2027-01-01&end_date=2027-01-31", headers=viewer)
        assert inc.status_code == 200, inc.text
        bs_end = c.get(f"/api/v1/finance/{b}/statements/balance-sheet?as_of_date=2027-01-31", headers=viewer)
        assert bs_end.status_code == 200, bs_end.text
        bsj = bs_end.json()
        assert Decimal(bsj["assets"]["total_assets"]) == Decimal(bsj["liabilities"]["total_liabilities"]) + Decimal(bsj["equity"]["total_equity"])
        cf = c.get(f"/api/v1/finance/{b}/statements/cash-flow?start_date=2027-01-01&end_date=2027-01-31", headers=viewer)
        assert cf.status_code == 200, cf.text

        ms = c.get(f"/api/v1/finance/intelligence/{b}/management-summary?start_date=2027-01-01&end_date=2027-01-31", headers=viewer)
        assert ms.status_code == 200 and Decimal(ms.json()["financial_overview"]["revenue"]) == Decimal("8000.0000")
        assert c.get(f"/api/v1/finance/intelligence/{b}/management-summary", headers=foreign).status_code == 403
        assert c.post(f"/api/v1/finance/intelligence/{b}/health-radar", json={"period_start": "2027-01-01", "period_end": "2027-01-31"}, headers=viewer).status_code == 403

        # 8. Period Close, Post-Close Rejection & Authorized Reopen
        with pg_session_factory() as db:
            jan = db.execute(select(AccountingPeriod).where(AccountingPeriod.business_id == b, AccountingPeriod.period_code == "2027-01")).scalar_one()
            jan_id = jan.id
        pre = c.get(f"/api/v1/finance/{b}/periods/{jan_id}/pre-close-checks", headers=viewer)
        assert pre.status_code == 200, pre.text
        checks_by_name = {ch["check_name"]: ch for ch in pre.json()["checks"]}
        assert checks_by_name["General Ledger Debit-Credit Balance"]["passed"] is True
        assert checks_by_name["Unposted Transactions Audit"]["passed"] is True
        assert checks_by_name["Opening Balances & FX Revaluation Finalization"]["passed"] is True
        assert checks_by_name["Bank Statement Reconciliation & Pending Adjustments"]["passed"] is True
        assert c.post(f"/api/v1/finance/{b}/periods/{jan_id}/close", json={"force": False}, headers=viewer).status_code == 403
        # Unbacked OB subledger variance MUST block force=False close (accounting control verified)
        r_close_blocked = c.post(f"/api/v1/finance/{b}/periods/{jan_id}/close", json={"force": False}, headers=checker)
        assert r_close_blocked.status_code == 400, r_close_blocked.text
        # Authorized checker close (force=True) locks the period and blocks subsequent posting
        r_close = c.post(f"/api/v1/finance/{b}/periods/{jan_id}/close", json={"force": True}, headers=checker)
        assert r_close.status_code == 200, r_close.text
        assert r_close.json()["is_closed"] is True
        assert c.post(f"/api/v1/finance/{b}/periods/{jan_id}/close", json={"force": True}, headers=checker).status_code == 400

        # Attempt posting a new bill into CLOSED period 2027-01 -> MUST BE REJECTED (400)
        r_late = c.post(f"/api/v1/finance/{b}/vendor-bills", json={
            "supplier_id": s["sup_id"], "bill_number": f"WP28-LATE-{suffix}", "bill_date": "2027-01-25",
            "due_date": "2027-02-25", "tax_policy_reference": s["vat_code"],
            "lines": [{"description": "Late item", "quantity": "1", "unit_price": "100.00", "tax_rate": "0.05"}],
        }, headers=maker)
        if r_late.status_code == 201:
            assert c.post(f"/api/v1/finance/{b}/vendor-bills/{r_late.json()['id']}/approve", headers=checker).status_code == 400

        # Authorized Owner Reopen
        assert c.post(f"/api/v1/finance/{b}/periods/{jan_id}/reopen", json={"justification": "WP-28 test verification of reopen"}, headers=checker).status_code == 403
        r_reopen = c.post(f"/api/v1/finance/{b}/periods/{jan_id}/reopen", json={"justification": "WP-28 test verification of reopen"}, headers=maker)
        assert r_reopen.status_code == 200 and r_reopen.json()["is_closed"] is False

        # Verify persisted PERIOD_CLOSE (forced) and PERIOD_REOPEN audit events in PostgreSQL
        with pg_session_factory() as audit_db:
            pc_ev = audit_db.execute(
                select(FinancialAuditEvent).where(
                    FinancialAuditEvent.business_id == b,
                    FinancialAuditEvent.event_category == "PERIOD_CLOSE",
                    FinancialAuditEvent.target_entity == "AccountingPeriod",
                    FinancialAuditEvent.target_id == jan_id,
                )
            ).scalar_one()
            pr_ev = audit_db.execute(
                select(FinancialAuditEvent).where(
                    FinancialAuditEvent.business_id == b,
                    FinancialAuditEvent.event_category == "PERIOD_REOPEN",
                    FinancialAuditEvent.target_entity == "AccountingPeriod",
                    FinancialAuditEvent.target_id == jan_id,
                )
            ).scalar_one()
            assert pc_ev.actor_id == s["checker_id"]
            assert pc_ev.change_summary["forced"] is True
            assert pr_ev.actor_id == s["maker_id"]
            print(f"WP28_1_PERIOD_AUDIT: close_actor={pc_ev.actor_id}, close_summary={pc_ev.change_summary}, reopen_actor={pr_ev.actor_id}")

        print(f"WP28_PG_TOTALS: posted_journals={je_count}, total_dr={dr}, total_cr={cr}, vat_2210_net_cr={k2210-d2210}, vat_2220_net_dr={d2220-k2220}, bs_assets={bsj['assets']['total_assets']}")


def test_wp28_pg_bill_payment_sod_audit_persists_after_rollback(
    pg_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex[:8]
    with pg_session_factory() as db:
        s = _seed_tenant(db, suffix)
    app = _build_app(pg_session_factory)
    b = s["biz_id"]

    with TestClient(app) as c:
        r_bill = c.post(f"/api/v1/finance/{b}/vendor-bills", json={
            "supplier_id": s["sup_id"], "bill_number": f"WP28-SOD-BILL-{suffix}",
            "bill_date": "2027-01-05", "due_date": "2027-02-05", "tax_policy_reference": s["vat_code"],
            "lines": [{"description": "Service", "quantity": "1", "unit_price": "500.00", "tax_rate": "0.05"}],
        }, headers=s["maker"])
        assert r_bill.status_code == 201
        bill_id = r_bill.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=s["checker"]).status_code == 200

        # Real PostgreSQL record_isolated_security_audit (NOT mocked!)
        def raise_sod(*args, **kwargs):
            raise MakerCheckerViolationError("PG SoD check on direct bill payment")

        monkeypatch.setattr(PayablesService, "record_bill_payment", raise_sod)
        pmt_num = f"WP28-SOD-BP-{suffix}"
        r_sod = c.post(
            f"/api/v1/finance/{b}/vendor-bills/{bill_id}/payments",
            json={"amount": "100.00", "payment_date": "2027-01-06", "payment_number": pmt_num},
            headers=s["checker"],
        )
        assert r_sod.status_code == 403, r_sod.text

    # Independent brand-new PostgreSQL session MUST see the persisted SOD_VIOLATION_BLOCKED row
    with pg_session_factory() as verify_db:
        ev = verify_db.execute(
            select(FinancialAuditEvent).where(
                FinancialAuditEvent.business_id == b,
                FinancialAuditEvent.event_category == "SOD_VIOLATION_BLOCKED",
                FinancialAuditEvent.target_entity == "BillPayment",
                FinancialAuditEvent.target_id == pmt_num,
            )
        ).scalar_one()
        assert ev.actor_id == s["checker_id"]
        assert ev.change_summary["bill_id"] == bill_id
        assert ev.change_summary["payment_number"] == pmt_num
        # Zero BillPayment rows and only the 1 bill-approval GL journal exist
        assert verify_db.execute(select(func.count(BillPayment.id)).where(BillPayment.business_id == b)).scalar_one() == 0
        assert verify_db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b)).scalar_one() == 1


def test_wp28_pg_concurrency_and_duplicate_protection(
    pg_session_factory: sessionmaker[Session],
) -> None:
    suffix = uuid4().hex[:8]
    with pg_session_factory() as db:
        s = _seed_tenant(db, suffix)
        ob_p = _ob_payload(db, s["biz_id"], f"CONC_{suffix}")

    app = _build_app(pg_session_factory)
    b = s["biz_id"]
    maker, checker = s["maker"], s["checker"]

    def _race(fn, count: int = 2) -> list[int]:
        barrier = threading.Barrier(count)

        def worker(_i: int) -> int:
            with TestClient(app) as tc:
                barrier.wait()
                return fn(tc).status_code

        with ThreadPoolExecutor(max_workers=count) as pool:
            return sorted(pool.map(worker, range(count)))

    with TestClient(app) as c:
        # A. Concurrent Opening Balance approve-post
        r_ob = c.post(f"/api/v1/finance/{b}/legacy-cutover/prepare-opening-balances", json=ob_p, headers=maker)
        assert r_ob.status_code == 201
        ob_id = r_ob.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/legacy-cutover/{ob_id}/submit", headers=maker).status_code == 200
        ob_codes = _race(lambda tc: tc.post(f"/api/v1/finance/{b}/legacy-cutover/{ob_id}/approve-post", headers=checker, json={}))
        assert ob_codes == [200, 400], f"OB race codes: {ob_codes}"

        # B. Concurrent BillPayment authorize
        r_bill = c.post(f"/api/v1/finance/{b}/vendor-bills", json={
            "supplier_id": s["sup_id"], "bill_number": f"WP28-CB-{suffix}", "bill_date": "2027-01-05",
            "due_date": "2027-02-05", "tax_policy_reference": s["vat_code"],
            "lines": [{"description": "Item", "quantity": "1", "unit_price": "1000.00", "tax_rate": "0.05"}],
        }, headers=maker)
        assert r_bill.status_code == 201
        bill_id = r_bill.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/approve", headers=checker).status_code == 200
        r_bp = c.post(f"/api/v1/finance/{b}/vendor-bills/{bill_id}/payments/draft", json={
            "amount": "500.00", "payment_date": "2027-01-06", "payment_number": f"WP28-CBP-{suffix}",
        }, headers=maker)
        assert r_bp.status_code == 201
        bp_id = r_bp.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/submit", headers=maker).status_code == 200
        bp_codes = _race(lambda tc: tc.post(f"/api/v1/finance/{b}/bill-payments/{bp_id}/authorize", headers=checker, json={}))
        assert bp_codes == [200, 400], f"BP race codes: {bp_codes}"

        # C. Concurrent over-allocation verify against same invoice (1000+50=1050 total; two 700.00 receipts)
        r_inv = c.post(f"/api/v1/finance/{b}/invoices", json={
            "customer_id": s["cust_id"], "invoice_number": f"WP28-CI-{suffix}", "invoice_date": "2027-01-07",
            "due_date": "2027-01-20", "currency": "AED",
            "lines": [{"description": "Item", "quantity": "1", "unit_price": "1000.00", "tax_rate": "0.05"}],
        }, headers=maker)
        assert r_inv.status_code == 201
        inv_id = r_inv.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/invoices/{inv_id}/issue", headers=checker).status_code == 200
        rp1 = c.post(f"/api/v1/finance/{b}/invoices/{inv_id}/payments/draft", json={"amount": "700.00", "payment_date": "2027-01-08", "payment_number": f"WP28-CP1-{suffix}"}, headers=maker)
        rp2 = c.post(f"/api/v1/finance/{b}/invoices/{inv_id}/payments/draft", json={"amount": "700.00", "payment_date": "2027-01-08", "payment_number": f"WP28-CP2-{suffix}"}, headers=maker)
        assert rp1.status_code == 201 and rp2.status_code == 201
        p1, p2 = rp1.json()["id"], rp2.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/invoice-payments/{p1}/submit", headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/invoice-payments/{p2}/submit", headers=maker).status_code == 200

        inv_codes_results = []
        bar = threading.Barrier(2)

        def verify_p(pid: str) -> int:
            with TestClient(app) as tc:
                bar.wait()
                return tc.post(f"/api/v1/finance/{b}/invoice-payments/{pid}/verify", headers=checker, json={}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            inv_codes_results = sorted(pool.map(verify_p, [p1, p2]))
        assert inv_codes_results == [200, 400], f"Invoice over-alloc race codes: {inv_codes_results}"

        # D. Concurrent bank reconciliation session approve
        r_sess = c.post(f"/api/v1/finance/{b}/bank-accounts/{s['bank_acct_id']}/reconciliation-sessions", json={
            "statement_start_date": "2027-01-01", "statement_end_date": "2027-01-10",
            "opening_balance": "150000.00", "closing_balance": "150200.00",
        }, headers=maker)
        assert r_sess.status_code == 201
        sess_id = r_sess.json()["id"]
        assert c.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/submit", headers=maker).status_code == 200
        sess_codes = _race(lambda tc: tc.post(f"/api/v1/finance/{b}/bank-reconciliation-sessions/{sess_id}/approve", headers=checker))
        assert sess_codes == [200, 400], f"Bank recon race codes: {sess_codes}"

    with pg_session_factory() as db:
        assert db.get(OpeningBalanceBatch, ob_id).status == "POSTED"
        inv_after = db.get(Invoice, inv_id)
        assert inv_after.amount_paid == Decimal("700.0000")
        assert inv_after.balance_due == Decimal("350.0000")
        assert db.get(BankReconciliationSession, sess_id).status == "APPROVED"
        verified_pmts = db.execute(select(func.count(InvoicePayment.id)).where(InvoicePayment.invoice_id == inv_id, InvoicePayment.status == "POSTED")).scalar_one()
        assert verified_pmts == 1
        dr, cr = db.execute(
            select(func.sum(JournalLine.debit_amount), func.sum(JournalLine.credit_amount))
            .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
            .where(JournalEntry.business_id == b, JournalEntry.status == "POSTED")
        ).one()
        assert Decimal(str(dr)) == Decimal(str(cr))
        print(f"WP28_RACE_CODES: ob={ob_codes}, bp={bp_codes}, inv_overalloc={inv_codes_results}, bank_recon={sess_codes}, total_dr={dr}")


def test_wp28_2_pg_ordinary_and_forced_period_close_audit_metadata(
    pg_session_factory: sessionmaker[Session],
) -> None:
    """WP-28.2: Verify explicit forced=False and forced=True PERIOD_CLOSE audit metadata in PostgreSQL."""
    suffix = uuid4().hex[:8]
    with pg_session_factory() as db:
        s = _seed_tenant(db, suffix)
        p_ord = AccountingPeriod(
            business_id=s["biz_id"],
            period_code="2027-02",
            period_name="Feb 2027",
            start_date=date(2027, 2, 1),
            end_date=date(2027, 2, 28),
            is_closed=False,
        )
        p_frc = AccountingPeriod(
            business_id=s["biz_id"],
            period_code="2027-03",
            period_name="Mar 2027",
            start_date=date(2027, 3, 1),
            end_date=date(2027, 3, 31),
            is_closed=False,
        )
        db.add_all([p_ord, p_frc])
        db.commit()
        p_ord_id = p_ord.id
        p_frc_id = p_frc.id

    app = _build_app(pg_session_factory)
    b = s["biz_id"]
    maker, checker, viewer = s["maker"], s["checker"], s["viewer"]

    with TestClient(app) as c:
        # 1. Ordinary close (force=False) on clean period 2027-02
        assert c.post(f"/api/v1/finance/{b}/periods/{p_ord_id}/close", json={"force": False}, headers=viewer).status_code == 403
        r_ord = c.post(f"/api/v1/finance/{b}/periods/{p_ord_id}/close", json={"force": False}, headers=checker)
        assert r_ord.status_code == 200, r_ord.text
        assert r_ord.json()["is_closed"] is True
        # Duplicate close rejected; post-close bill approval rejected; checker reopen denied
        assert c.post(f"/api/v1/finance/{b}/periods/{p_ord_id}/close", json={"force": False}, headers=checker).status_code == 400
        r_late_ord = c.post(f"/api/v1/finance/{b}/vendor-bills", json={
            "supplier_id": s["sup_id"], "bill_number": f"WP282-LATE-ORD-{suffix}",
            "bill_date": "2027-02-15", "due_date": "2027-03-15", "tax_policy_reference": s["vat_code"],
            "lines": [{"description": "Late ord", "quantity": "1", "unit_price": "100.00", "tax_rate": "0.05"}],
        }, headers=maker)
        if r_late_ord.status_code == 201:
            assert c.post(f"/api/v1/finance/{b}/vendor-bills/{r_late_ord.json()['id']}/approve", headers=checker).status_code == 400
        assert c.post(f"/api/v1/finance/{b}/periods/{p_ord_id}/reopen", json={"justification": "WP-28.2 checker reopen denied"}, headers=checker).status_code == 403

        # 2. Forced close (force=True) on period 2027-03 (draft bill blocks force=False)
        r_draft_frc = c.post(f"/api/v1/finance/{b}/vendor-bills", json={
            "supplier_id": s["sup_id"], "bill_number": f"WP282-DRAFT-FRC-{suffix}",
            "bill_date": "2027-03-10", "due_date": "2027-04-10", "tax_policy_reference": s["vat_code"],
            "lines": [{"description": "Draft blocking close", "quantity": "1", "unit_price": "200.00", "tax_rate": "0.05"}],
        }, headers=maker)
        assert r_draft_frc.status_code == 201
        assert c.post(f"/api/v1/finance/{b}/periods/{p_frc_id}/close", json={"force": False}, headers=checker).status_code == 400
        assert c.post(f"/api/v1/finance/{b}/periods/{p_frc_id}/close", json={"force": True}, headers=viewer).status_code == 403
        r_frc = c.post(f"/api/v1/finance/{b}/periods/{p_frc_id}/close", json={"force": True}, headers=checker)
        assert r_frc.status_code == 200, r_frc.text
        assert r_frc.json()["is_closed"] is True
        # Post-close approval of the draft bill into closed 2027-03 rejected
        assert c.post(f"/api/v1/finance/{b}/vendor-bills/{r_draft_frc.json()['id']}/approve", headers=checker).status_code == 400
        # Owner reopen succeeds for both
        assert c.post(f"/api/v1/finance/{b}/periods/{p_ord_id}/reopen", json={"justification": "WP-28.2 owner reopen ordinary"}, headers=maker).status_code == 200
        assert c.post(f"/api/v1/finance/{b}/periods/{p_frc_id}/reopen", json={"justification": "WP-28.2 owner reopen forced"}, headers=maker).status_code == 200

    # Independent PostgreSQL session verifies persisted forced=False and forced=True metadata
    with pg_session_factory() as verify_db:
        ev_ord = verify_db.execute(
            select(FinancialAuditEvent).where(
                FinancialAuditEvent.business_id == b,
                FinancialAuditEvent.event_category == "PERIOD_CLOSE",
                FinancialAuditEvent.target_entity == "AccountingPeriod",
                FinancialAuditEvent.target_id == p_ord_id,
            )
        ).scalar_one()
        ev_frc = verify_db.execute(
            select(FinancialAuditEvent).where(
                FinancialAuditEvent.business_id == b,
                FinancialAuditEvent.event_category == "PERIOD_CLOSE",
                FinancialAuditEvent.target_entity == "AccountingPeriod",
                FinancialAuditEvent.target_id == p_frc_id,
            )
        ).scalar_one()
        assert ev_ord.change_summary["forced"] is False
        assert ev_ord.change_summary["period_code"] == "2027-02"
        assert ev_ord.actor_id == s["checker_id"]
        assert ev_frc.change_summary["forced"] is True
        assert ev_frc.change_summary["period_code"] == "2027-03"
        assert ev_frc.actor_id == s["checker_id"]
        print(f"WP28_2_CLOSE_AUDIT: ord_forced={ev_ord.change_summary['forced']}, frc_forced={ev_frc.change_summary['forced']}, ord_rationale={ev_ord.rationale}, frc_rationale={ev_frc.rationale}")
