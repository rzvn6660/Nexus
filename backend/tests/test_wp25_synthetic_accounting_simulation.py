"""WP-25 Synthetic Company End-to-End Accounting Simulation (SYNTHETIC_TEST_ONLY_WP25).

Isolated disposable SQLite simulation for fictional company 'NEXUS Demo Trading LLC'.
Zero impact on NEXUS Internal Pilot or staging databases.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal

import pytest
from app.api.v1.endpoints import commercial, finance, finance_intelligence
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.bank_reconciliation import FinanceBankAccount
from app.models.finance.fixed_asset import FixedAsset
from app.models.finance.journal import JournalEntry, JournalLine
from app.models.finance.payables import Supplier
from app.models.finance.period import AccountingPeriod
from app.models.finance.tax_and_fx import TaxPolicy
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

LABEL = "SYNTHETIC_TEST_ONLY_WP25"

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db_session() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    s = TestingSessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(finance.router, prefix="/api/v1/finance")
    app.include_router(commercial.router, prefix="/api/v1/commercial")
    app.include_router(finance_intelligence.router, prefix="/api/v1/finance/intelligence")

    def override_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


def test_wp25_synthetic_company_full_lifecycle(client: TestClient, db_session: Session) -> None:
    # 1. Fictional Tenant & Identities (.test emails only)
    org = Organization(id="org_wp25_demo", name=f"NEXUS Demo Trading LLC ({LABEL})", slug="wp25-demo", status="active")
    org_foreign = Organization(id="org_wp25_foreign", name="Foreign Synth Org", slug="wp25-foreign", status="active")
    db_session.add_all([org, org_foreign])
    db_session.flush()

    biz = Business(
        id="biz_wp25_demo",
        organization_id=org.id,
        name=f"NEXUS Demo Trading LLC ({LABEL})",
        country="UAE",
        currency="AED",
        timezone="Asia/Dubai",
        fiscal_year_start=1,
        status="active",
    )
    biz_foreign = Business(id="biz_wp25_foreign", organization_id=org_foreign.id, name="Foreign Biz", currency="AED", status="active")
    db_session.add_all([biz, biz_foreign])
    db_session.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        db_session.add(UserIdentity(id=uid, email=email, full_name=f"{LABEL}_{role}", password_hash="x", is_active=True))
        db_session.add(OrganizationMembership(organization_id=org_id, user_id=uid, role=role))
        db_session.flush()
        return {"Authorization": f"Bearer {AuthService.create_access_token(user_id=uid, email=email)}"}

    maker = mk_user("u_wp25_maker", "maker.wp25@nexus-demo.test", org.id, "owner")
    checker = mk_user("u_wp25_checker", "checker.wp25@nexus-demo.test", org.id, "admin")
    viewer = mk_user("u_wp25_viewer", "viewer.wp25@nexus-demo.test", org.id, "viewer")
    foreign = mk_user("u_wp25_foreign", "foreign.wp25@nexus-demo.test", org_foreign.id, "owner")

    # 2. COA + Open Period (2026-12 for OB cutover & 2027-01 for operations) + Synthetic UAE VAT Policy
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz.id, currency="AED")
    ChartOfAccountsService.ensure_control_accounts(db_session, biz.id, currency="AED")
    db_session.add_all([
        AccountingPeriod(business_id=biz.id, period_code="2026-12", period_name="Dec 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), is_closed=False),
        AccountingPeriod(business_id=biz.id, period_code="2027-01", period_name="Jan 2027", start_date=date(2027, 1, 1), end_date=date(2027, 1, 31), is_closed=False),
    ])
    db_session.add_all([
        TaxPolicy(
            business_id=biz.id,
            policy_code=f"{LABEL}_UAE_VAT_5",
            version=1,
            jurisdiction="UAE",
            tax_type="VAT",
            name=f"{LABEL} UAE Standard VAT 5%",
            rate=Decimal("0.050000"),
            is_inclusive=False,
            is_exempt=False,
            effective_from=date(2026, 1, 1),
            output_tax_account_code="2210",
            input_tax_account_code="2220",
            evidence_reference=f"{LABEL}_SYNTH_VAT",
            is_active=True,
            created_by="u_wp25_maker",
        ),
        TaxPolicy(
            business_id=biz.id,
            policy_code=f"{LABEL}_UAE_VAT_ZERO",
            version=1,
            jurisdiction="UAE",
            tax_type="VAT",
            name=f"{LABEL} UAE Zero-Rated 0%",
            rate=Decimal("0.000000"),
            is_inclusive=False,
            is_exempt=False,
            effective_from=date(2026, 1, 1),
            output_tax_account_code="2210",
            input_tax_account_code="2220",
            evidence_reference=f"{LABEL}_SYNTH_VAT_ZERO",
            is_active=True,
            created_by="u_wp25_maker",
        ),
    ])

    # 3. Supporting Schedules Reconciling to Opening Balances
    # 3 Customers (15k + 20k + 10k = 45,000), 3 Suppliers (10k + 12k + 6k = 28,000), 5 Products (35,000), 3 Fixed Assets (50k gross / 10k accum depr), Bank (150k)
    c1 = Customer(business_id=biz.id, customer_code=f"{LABEL}_C1", name=f"{LABEL} Al Noor Retail", email="c1@demo.test", city="Dubai", customer_segment="B2B", acquisition_date=date(2026, 1, 1))
    c2 = Customer(business_id=biz.id, customer_code=f"{LABEL}_C2", name=f"{LABEL} Desert Oasis LLC", email="c2@demo.test", city="Abu Dhabi", customer_segment="B2B", acquisition_date=date(2026, 1, 1))
    c3 = Customer(business_id=biz.id, customer_code=f"{LABEL}_C3", name=f"{LABEL} Horizon Gulf", email="c3@demo.test", city="Sharjah", customer_segment="B2B", acquisition_date=date(2026, 1, 1))
    db_session.add_all([c1, c2, c3])

    s1 = Supplier(business_id=biz.id, supplier_code=f"{LABEL}_S1", supplier_name=f"{LABEL} Gulf Supply", email="s1@demo.test")
    s2 = Supplier(business_id=biz.id, supplier_code=f"{LABEL}_S2", supplier_name=f"{LABEL} Crescent Logistics", email="s2@demo.test")
    s3 = Supplier(business_id=biz.id, supplier_code=f"{LABEL}_S3", supplier_name=f"{LABEL} Marina Imports", email="s3@demo.test")
    db_session.add_all([s1, s2, s3])

    products = [
        Product(business_id=biz.id, sku=f"{LABEL}_P1", name=f"{LABEL} Item 1", category="GOODS", subcategory="GENERAL", selling_price=Decimal("1500.00"), unit_cost=Decimal("1000.00")),
        Product(business_id=biz.id, sku=f"{LABEL}_P2", name=f"{LABEL} Item 2", category="GOODS", subcategory="GENERAL", selling_price=Decimal("800.00"), unit_cost=Decimal("500.00")),
        Product(business_id=biz.id, sku=f"{LABEL}_P3", name=f"{LABEL} Item 3", category="GOODS", subcategory="GENERAL", selling_price=Decimal("1500.00"), unit_cost=Decimal("1000.00")),
        Product(business_id=biz.id, sku=f"{LABEL}_P4", name=f"{LABEL} Item 4", category="GOODS", subcategory="GENERAL", selling_price=Decimal("3000.00"), unit_cost=Decimal("2000.00")),
        Product(business_id=biz.id, sku=f"{LABEL}_P5", name=f"{LABEL} Item 5", category="GOODS", subcategory="GENERAL", selling_price=Decimal("1500.00"), unit_cost=Decimal("1000.00")),
    ]
    db_session.add_all(products)

    acc_1020 = ChartOfAccountsService.get_account_by_code(db_session, biz.id, "1020")
    acc_1500 = ChartOfAccountsService.get_account_by_code(db_session, biz.id, "1500")
    acc_1700 = ChartOfAccountsService.get_account_by_code(db_session, biz.id, "1700")
    acc_6700 = ChartOfAccountsService.get_account_by_code(db_session, biz.id, "6700")
    assert acc_1020 and acc_1500 and acc_1700 and acc_6700
    assert acc_1700.account_type == "ASSET" and acc_1700.normal_balance == "CREDIT"  # contra-asset

    bank_acct = FinanceBankAccount(business_id=biz.id, gl_account_id=acc_1020.id, account_name=f"{LABEL} Operating AED", bank_name="Fictional Emirates Demo Bank", account_number_last4="9999", currency="AED", created_by="u_wp25_maker")
    db_session.add(bank_acct)
    db_session.add_all([
        FixedAsset(business_id=biz.id, asset_tag=f"{LABEL}_FA1", name=f"{LABEL} Van 1", acquisition_date=date(2025, 1, 1), acquisition_cost=Decimal("20000.00"), salvage_value=Decimal("0.00"), useful_life_months=60, accumulated_depreciation=Decimal("4000.00"), net_book_value=Decimal("16000.00"), asset_account_id=acc_1500.id, accum_dep_account_id=acc_1700.id, dep_expense_account_id=acc_6700.id),
        FixedAsset(business_id=biz.id, asset_tag=f"{LABEL}_FA2", name=f"{LABEL} Rack System", acquisition_date=date(2025, 1, 1), acquisition_cost=Decimal("20000.00"), salvage_value=Decimal("0.00"), useful_life_months=60, accumulated_depreciation=Decimal("4000.00"), net_book_value=Decimal("16000.00"), asset_account_id=acc_1500.id, accum_dep_account_id=acc_1700.id, dep_expense_account_id=acc_6700.id),
        FixedAsset(business_id=biz.id, asset_tag=f"{LABEL}_FA3", name=f"{LABEL} POS Hardware", acquisition_date=date(2025, 1, 1), acquisition_cost=Decimal("10000.00"), salvage_value=Decimal("0.00"), useful_life_months=60, accumulated_depreciation=Decimal("2000.00"), net_book_value=Decimal("8000.00"), asset_account_id=acc_1500.id, accum_dep_account_id=acc_1700.id, dep_expense_account_id=acc_6700.id),
    ])
    db_session.commit()

    # 4. Opening Balance Maker/Checker Lifecycle (Total Dr = Cr = 285,000; Net Assets = 275,000)
    def aid(code: str) -> str:
        a = ChartOfAccountsService.get_account_by_code(db_session, biz.id, code)
        assert a is not None, code
        return a.id

    ob_payload = {
        "opening_date": "2026-12-31",
        "evidence_reference": f"{LABEL}_TB_20261231.pdf",
        "source_reference": f"{LABEL}_SIGN_001",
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

    r_prep = client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/prepare-opening-balances", json=ob_payload, headers=maker)
    assert r_prep.status_code == 201, r_prep.text
    batch_id = r_prep.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/{batch_id}/submit", headers=maker).status_code == 200
    # Self-approval blocked (403)
    assert client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/{batch_id}/approve-post", headers=maker, json={}).status_code == 403
    # Checker rejects -> rejected batch cannot be resubmitted (400) -> Maker prepares new batch -> submits -> Checker approves & posts
    assert client.post(f"/api/v1/finance/{biz.id}/opening-balances/{batch_id}/reject", headers=checker, json={"rejection_reason": "Verify FA schedule"}).status_code == 200
    assert client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/{batch_id}/submit", headers=maker).status_code == 400
    ob_payload_v2 = {**ob_payload, "source_reference": f"{LABEL}_SIGN_002"}
    r_prep2 = client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/prepare-opening-balances", json=ob_payload_v2, headers=maker)
    assert r_prep2.status_code == 201, r_prep2.text
    batch_id2 = r_prep2.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/{batch_id2}/submit", headers=maker).status_code == 200
    r_post = client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/{batch_id2}/approve-post", headers=checker, json={})
    assert r_post.status_code == 200, r_post.text

    # Duplicate batch prevention after posting
    r_dup = client.post(f"/api/v1/finance/{biz.id}/legacy-cutover/prepare-opening-balances", json=ob_payload, headers=maker)
    assert r_dup.status_code in (400, 409)

    # Verify Balance Sheet at 2026-12-31: Net Assets = 275,000, Liabilities + Equity = 275,000
    bs_ob = client.get(f"/api/v1/finance/{biz.id}/statements/balance-sheet?as_of_date=2026-12-31", headers=viewer).json()
    assert Decimal(bs_ob["assets"]["total_assets"]) == Decimal("275000.0000")
    assert Decimal(bs_ob["liabilities"]["total_liabilities"]) == Decimal("40000.0000")
    assert Decimal(bs_ob["equity"]["total_equity"]) == Decimal("235000.0000")

    # 5. Sales Workflow (Quotation -> Approve -> Accept -> SO -> Approve -> Draft Invoice -> Issue -> Receipt -> Credit Note)
    r_qt = client.post(f"/api/v1/commercial/{biz.id}/quotations", json={
        "quotation_number": f"{LABEL}-QT-01",
        "customer_id": c1.id,
        "quotation_date": "2027-01-05",
        "valid_until": "2027-02-05",
        "currency": "AED",
        "lines": [{"product_id": products[0].id, "description": "Standard 5% VAT Sale", "quantity": "10", "unit_price": "1000.00", "tax_rate": "0.05"}],
    }, headers=maker)
    assert r_qt.status_code == 201, r_qt.text
    qt_id = r_qt.json()["id"]
    assert client.post(f"/api/v1/commercial/{biz.id}/quotations/{qt_id}/approve", json={}, headers=checker).status_code == 200
    assert client.post(f"/api/v1/commercial/{biz.id}/quotations/{qt_id}/accept", json={}, headers=maker).status_code == 200

    r_so = client.post(f"/api/v1/commercial/{biz.id}/quotations/{qt_id}/convert-to-sales-order", json={"order_number": f"{LABEL}-SO-01", "order_date": "2027-01-06"}, headers=maker)
    assert r_so.status_code == 201, r_so.text
    so_id = r_so.json()["id"]
    assert client.post(f"/api/v1/commercial/{biz.id}/sales-orders/{so_id}/approve", json={}, headers=checker).status_code == 200

    r_inv = client.post(f"/api/v1/commercial/{biz.id}/sales-orders/{so_id}/convert-to-invoice", json={"invoice_number": f"{LABEL}-INV-01", "invoice_date": "2027-01-07", "due_date": "2027-01-20"}, headers=maker)
    assert r_inv.status_code == 201, r_inv.text
    inv_id = r_inv.json().get("id") or r_inv.json().get("invoice_id")
    assert client.post(f"/api/v1/finance/{biz.id}/invoices/{inv_id}/issue", headers=checker).status_code == 200

    # Customer partial receipt via Maker/Checker (5,250.00 of 10,500.00)
    r_pmt = client.post(f"/api/v1/finance/{biz.id}/invoices/{inv_id}/payments/draft", json={
        "amount": "5250.00",
        "payment_date": "2027-01-12",
        "payment_method": "BANK_TRANSFER",
        "reference": f"{LABEL}-RCPT-REF-01",
        "payment_number": f"{LABEL}-RCPT-01",
    }, headers=maker)
    assert r_pmt.status_code == 201, r_pmt.text
    pmt_id = r_pmt.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/invoice-payments/{pmt_id}/submit", headers=maker).status_code == 200
    assert client.post(f"/api/v1/finance/{biz.id}/invoice-payments/{pmt_id}/verify", headers=maker, json={}).status_code == 403
    r_pmt_v = client.post(f"/api/v1/finance/{biz.id}/invoice-payments/{pmt_id}/verify", headers=checker, json={})
    assert r_pmt_v.status_code == 200, r_pmt_v.text

    # Customer credit note lifecycle (2,000.00 + 5% VAT = 2,100.00) created unapplied, issued, then explicitly applied to INV-01
    r_cn = client.post(f"/api/v1/finance/{biz.id}/credit-notes", json={
        "customer_id": c1.id,
        "credit_note_date": "2027-01-13",
        "reason": f"{LABEL} partial return",
        "currency": "AED",
        "credit_note_number": f"{LABEL}-CN-01",
        "lines": [{"description": "Returned 2 units", "quantity": "2", "unit_price": "1000.00", "tax_rate": "0.05"}],
    }, headers=maker)
    assert r_cn.status_code == 201, r_cn.text
    cn_id = r_cn.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/credit-notes/{cn_id}/issue", headers=checker).status_code == 200
    r_cn_apply = client.post(f"/api/v1/finance/{biz.id}/credit-notes/{cn_id}/apply", json={
        "allocation_date": "2027-01-13",
        "notes": f"{LABEL} apply CN-01 to INV-01",
        "allocations": [{"invoice_id": inv_id, "amount": "2100.00"}],
    }, headers=maker)
    assert r_cn_apply.status_code == 200, r_cn_apply.text
    assert Decimal(r_cn_apply.json()["allocated_amount"]) == Decimal("2100.0000")
    assert Decimal(r_cn_apply.json()["remaining_credit"]) == Decimal("0.0000")

    inv_after = client.get(f"/api/v1/finance/{biz.id}/invoices/{inv_id}", headers=viewer)
    assert inv_after.status_code == 200, inv_after.text
    assert Decimal(inv_after.json()["balance_due"]) == Decimal("3150.0000")

    # 6. Purchasing Workflow (PO -> Approve -> Partial & Full GRN -> Bill -> 3-way match)
    r_po = client.post(f"/api/v1/commercial/{biz.id}/purchase-orders", json={
        "po_number": f"{LABEL}-PO-01",
        "supplier_id": s1.id,
        "order_date": "2027-01-08",
        "expected_date": "2027-01-20",
        "currency": "AED",
        "lines": [{"product_id": products[1].id, "description": "Standard 5% VAT Purchase", "quantity": "8", "unit_price": "500.00", "tax_rate": "0.05"}],
    }, headers=maker)
    assert r_po.status_code == 201, r_po.text
    po_id = r_po.json()["id"]
    po_line_id = r_po.json()["lines"][0]["id"]
    assert client.post(f"/api/v1/commercial/{biz.id}/purchase-orders/{po_id}/approve", json={}, headers=checker).status_code == 200
    assert client.post(f"/api/v1/commercial/{biz.id}/purchase-orders/{po_id}/goods-receipts", json={"grn_number": f"{LABEL}-GRN-1", "receipt_date": "2027-01-09", "lines": [{"po_line_id": po_line_id, "quantity_received": "4"}]}, headers=maker).status_code == 201
    assert client.post(f"/api/v1/commercial/{biz.id}/purchase-orders/{po_id}/goods-receipts", json={"grn_number": f"{LABEL}-GRN-2", "receipt_date": "2027-01-10", "lines": [{"po_line_id": po_line_id, "quantity_received": "4"}]}, headers=maker).status_code == 201

    r_bill = client.post(f"/api/v1/commercial/{biz.id}/purchase-orders/{po_id}/convert-to-bill", json={"bill_number": f"{LABEL}-BILL-01", "bill_date": "2027-01-11", "due_date": "2027-02-11"}, headers=maker)
    assert r_bill.status_code == 201, r_bill.text
    bill_id = r_bill.json().get("id") or r_bill.json().get("bill_id")
    m3 = client.get(f"/api/v1/commercial/{biz.id}/three-way-match?purchase_order_id={po_id}&vendor_bill_id={bill_id}", headers=viewer)
    assert m3.status_code == 200 and m3.json()["match_status"] == "MATCHED"

    # 6b. Vendor Bill Approval & Posting (Maker/Checker) + Supplier Payment (Maker/Checker)
    # PO-converted bill lacks tax_policy_reference -> approve MUST fail with 400 (gap recorded in WP-25 register)
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill_id}/approve", headers=viewer).status_code == 403
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill_id}/approve", headers=foreign).status_code == 403
    r_bill_missing_tax = client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill_id}/approve", headers=checker)
    assert r_bill_missing_tax.status_code == 400 and "Missing tax evidence" in r_bill_missing_tax.text

    # Direct vendor bill with explicit UAE VAT policy evidence (4,000.00 + 5% VAT = 4,200.00)
    r_bill2 = client.post(f"/api/v1/finance/{biz.id}/vendor-bills", json={
        "supplier_id": s1.id,
        "bill_number": f"{LABEL}-BILL-02",
        "bill_date": "2027-01-11",
        "due_date": "2027-02-11",
        "currency": "AED",
        "tax_jurisdiction": "AE",
        "tax_policy_reference": f"{LABEL}_UAE_VAT_5",
        "is_tax_recoverable": True,
        "document_reference": f"{LABEL}_SUP_INV_02",
        "lines": [{"description": "Standard 5% VAT Purchase", "quantity": "8", "unit_price": "500.00", "tax_rate": "0.05"}],
    }, headers=maker)
    assert r_bill2.status_code == 201, r_bill2.text
    bill2_id = r_bill2.json()["id"]
    # Maker self-approval blocked (403); Checker approves & posts (200)
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill2_id}/approve", headers=maker).status_code == 403
    r_bill_app = client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill2_id}/approve", headers=checker)
    assert r_bill_app.status_code == 200, r_bill_app.text
    assert r_bill_app.json()["status"] == "APPROVED"
    # Duplicate approval blocked
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill2_id}/approve", headers=checker).status_code == 400

    # Partial supplier payment draft (2,100.00 of 4,200.00) -> submit -> Maker self-authorize 403 -> Checker authorize 200
    r_bp = client.post(f"/api/v1/finance/{biz.id}/vendor-bills/{bill2_id}/payments/draft", json={
        "amount": "2100.00",
        "payment_date": "2027-01-14",
        "payment_method": "BANK_TRANSFER",
        "reference": f"{LABEL}-BP-REF-01",
        "payment_number": f"{LABEL}-BP-01",
    }, headers=maker)
    assert r_bp.status_code == 201, r_bp.text
    bp_id = r_bp.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/bill-payments/{bp_id}/submit", headers=maker).status_code == 200
    assert client.post(f"/api/v1/finance/{biz.id}/bill-payments/{bp_id}/authorize", headers=maker, json={}).status_code == 403
    r_bp_auth = client.post(f"/api/v1/finance/{biz.id}/bill-payments/{bp_id}/authorize", headers=checker, json={})
    assert r_bp_auth.status_code == 200, r_bp_auth.text
    # Duplicate authorization blocked
    assert client.post(f"/api/v1/finance/{biz.id}/bill-payments/{bp_id}/authorize", headers=checker, json={}).status_code == 400

    # 6c. Vendor Prepayment Lifecycle (1,000.00 via 1310 -> approve -> apply to BILL-02)
    r_vp = client.post(f"/api/v1/finance/{biz.id}/vendor-prepayments", json={
        "supplier_id": s1.id,
        "payment_date": "2027-01-15",
        "amount": "1000.00",
        "payment_method": "BANK_TRANSFER",
        "bank_account_id": bank_acct.id,
        "currency": "AED",
        "reference": f"{LABEL}-VP-REF-01",
        "prepayment_number": f"{LABEL}-VP-01",
    }, headers=maker)
    assert r_vp.status_code == 201, r_vp.text
    vp_id = r_vp.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-prepayments/{vp_id}/approve", headers=viewer).status_code == 403
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-prepayments/{vp_id}/approve", headers=foreign).status_code == 403
    r_vp_app = client.post(f"/api/v1/finance/{biz.id}/vendor-prepayments/{vp_id}/approve", headers=checker)
    assert r_vp_app.status_code == 200, r_vp_app.text
    assert client.post(f"/api/v1/finance/{biz.id}/vendor-prepayments/{vp_id}/approve", headers=checker).status_code == 400
    r_vp_apply = client.post(f"/api/v1/finance/{biz.id}/vendor-prepayments/{vp_id}/apply", json={
        "allocation_date": "2027-01-15",
        "notes": f"{LABEL} apply VP-01 to BILL-02",
        "allocations": [{"bill_id": bill2_id, "amount": "1000.00"}],
    }, headers=maker)
    assert r_vp_apply.status_code == 200, r_vp_apply.text
    assert Decimal(r_vp_apply.json()["unapplied_balance"]) == Decimal("0.0000")

    # 6d. Customer Advance Lifecycle (1,500.00 via 2150 -> approve -> apply to INV-01)
    r_ca = client.post(f"/api/v1/finance/{biz.id}/customer-advances", json={
        "customer_id": c1.id,
        "receipt_date": "2027-01-16",
        "amount": "1500.00",
        "payment_method": "BANK_TRANSFER",
        "bank_account_id": bank_acct.id,
        "currency": "AED",
        "reference": f"{LABEL}-CA-REF-01",
        "advance_number": f"{LABEL}-CA-01",
    }, headers=maker)
    assert r_ca.status_code == 201, r_ca.text
    ca_id = r_ca.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/customer-advances/{ca_id}/approve", headers=viewer).status_code == 403
    assert client.post(f"/api/v1/finance/{biz.id}/customer-advances/{ca_id}/approve", headers=foreign).status_code == 403
    r_ca_app = client.post(f"/api/v1/finance/{biz.id}/customer-advances/{ca_id}/approve", headers=checker)
    assert r_ca_app.status_code == 200, r_ca_app.text
    assert client.post(f"/api/v1/finance/{biz.id}/customer-advances/{ca_id}/approve", headers=checker).status_code == 400
    r_ca_apply = client.post(f"/api/v1/finance/{biz.id}/customer-advances/{ca_id}/apply", json={
        "allocation_date": "2027-01-16",
        "notes": f"{LABEL} apply CA-01 to INV-01",
        "allocations": [{"invoice_id": inv_id, "amount": "1500.00"}],
    }, headers=maker)
    assert r_ca_apply.status_code == 200, r_ca_apply.text
    assert Decimal(r_ca_apply.json()["unapplied_balance"]) == Decimal("0.0000")
    inv_after_adv = client.get(f"/api/v1/finance/{biz.id}/invoices/{inv_id}", headers=viewer)
    assert inv_after_adv.status_code == 200
    assert Decimal(inv_after_adv.json()["balance_due"]) == Decimal("1650.0000")

    # 6e. Bank Statement Import, Matching, Reconciliation & Close Approval (account 1020)
    # Jan 2027 cash movements on 1020: +5,250 (RCPT-01), +1,500 (CA-01), -2,100 (BP-01), -1,000 (VP-01) -> Net +3,650.00
    # Opening 150,000.00 -> Closing 153,650.00
    csv_body = (
        "transaction_date,description,amount,reference\n"
        f"2027-01-12,{LABEL} Customer Receipt RCPT-01,5250.00,{LABEL}-RCPT-01\n"
        f"2027-01-14,{LABEL} Supplier Payment BP-01,-2100.00,{LABEL}-BP-01\n"
        f"2027-01-15,{LABEL} Vendor Prepayment VP-01,-1000.00,{LABEL}-VP-01\n"
        f"2027-01-16,{LABEL} Customer Advance CA-01,1500.00,{LABEL}-CA-01\n"
    )
    assert client.post(
        f"/api/v1/finance/{biz.id}/bank-accounts/{bank_acct.id}/import-csv",
        json={"file_name": f"{LABEL}_jan_2027.csv", "csv_content": csv_body},
        headers=viewer,
    ).status_code == 403
    r_imp = client.post(
        f"/api/v1/finance/{biz.id}/bank-accounts/{bank_acct.id}/import-csv",
        json={"file_name": f"{LABEL}_jan_2027.csv", "csv_content": csv_body},
        headers=maker,
    )
    assert r_imp.status_code == 201, r_imp.text
    assert r_imp.json()["imported_count"] == 4
    # Duplicate CSV import blocked (409)
    assert client.post(
        f"/api/v1/finance/{biz.id}/bank-accounts/{bank_acct.id}/import-csv",
        json={"file_name": f"{LABEL}_jan_2027.csv", "csv_content": csv_body},
        headers=maker,
    ).status_code == 409

    # Match each imported statement line to its posted GL line on 1020
    txns_r = client.get(f"/api/v1/finance/{biz.id}/bank-accounts/{bank_acct.id}/transactions", headers=viewer)
    assert txns_r.status_code == 200, txns_r.text
    gl_1020_lines = db_session.execute(
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.business_id == biz.id,
            JournalEntry.status == "POSTED",
            JournalLine.account_id == acc_1020.id,
            JournalEntry.entry_date >= date(2027, 1, 1),
        )
    ).all()
    for txn in txns_r.json():
        amt = Decimal(txn["amount"])
        match = next(
            (
                (jl, je)
                for jl, je in gl_1020_lines
                if (amt > 0 and jl.debit_amount == amt) or (amt < 0 and jl.credit_amount == -amt)
            ),
            None,
        )
        assert match is not None, f"No GL line matched bank txn {txn}"
        jl, je = match
        rm = client.post(
            f"/api/v1/finance/{biz.id}/bank-transactions/{txn['id']}/match",
            json={"journal_entry_id": je.id, "journal_line_id": jl.id},
            headers=maker,
        )
        assert rm.status_code == 200, rm.text

    # Create reconciliation session -> submit -> Maker self-approve 403 -> Checker approve 200
    r_sess = client.post(
        f"/api/v1/finance/{biz.id}/bank-accounts/{bank_acct.id}/reconciliation-sessions",
        json={
            "statement_start_date": "2027-01-01",
            "statement_end_date": "2027-01-20",
            "opening_balance": "150000.00",
            "closing_balance": "153650.00",
            "notes": f"{LABEL} Jan 2027 interim bank recon",
        },
        headers=maker,
    )
    assert r_sess.status_code == 201, r_sess.text
    sess_id = r_sess.json()["id"]
    assert Decimal(r_sess.json()["unreconciled_difference"]) == Decimal("0.0000")
    assert r_sess.json()["unmatched_count"] == 0
    assert client.post(f"/api/v1/finance/{biz.id}/bank-reconciliation-sessions/{sess_id}/submit", headers=maker).status_code == 200
    assert client.post(f"/api/v1/finance/{biz.id}/bank-reconciliation-sessions/{sess_id}/approve", headers=maker).status_code == 403
    r_sess_app = client.post(f"/api/v1/finance/{biz.id}/bank-reconciliation-sessions/{sess_id}/approve", headers=checker)
    assert r_sess_app.status_code == 200, r_sess_app.text
    assert r_sess_app.json()["status"] == "APPROVED"

    # 6f. Fixed-Asset Capitalization & Monthly Depreciation Posting (12,000.00 / 12 mo = 1,000.00/mo)
    r_fa = client.post(f"/api/v1/finance/{biz.id}/fixed-assets", json={
        "name": f"{LABEL} Delivery Scanner",
        "asset_tag": f"{LABEL}_FA4",
        "category": "IT_EQUIPMENT",
        "acquisition_date": "2027-01-21",
        "acquisition_cost": "12000.00",
        "salvage_value": "0.00",
        "useful_life_months": 12,
    }, headers=maker)
    assert r_fa.status_code == 201, r_fa.text
    fa_id = r_fa.json()["id"]
    assert client.post(f"/api/v1/finance/{biz.id}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1020"}, headers=viewer).status_code == 403
    assert client.post(f"/api/v1/finance/{biz.id}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1020"}, headers=foreign).status_code == 403
    r_fa_cap = client.post(f"/api/v1/finance/{biz.id}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1020"}, headers=checker)
    assert r_fa_cap.status_code == 200, r_fa_cap.text
    assert client.post(f"/api/v1/finance/{biz.id}/fixed-assets/{fa_id}/capitalize", json={"payment_source_account": "1020"}, headers=checker).status_code == 400

    r_dep = client.post(f"/api/v1/finance/{biz.id}/fixed-assets/{fa_id}/depreciate/1", headers=maker)
    assert r_dep.status_code == 200, r_dep.text
    assert Decimal(r_dep.json()["depreciation_amount"]) == Decimal("1000.0000")
    # Duplicate depreciation posting must either be rejected (400) or idempotently return the same journal_entry_id
    r_dep2 = client.post(f"/api/v1/finance/{biz.id}/fixed-assets/{fa_id}/depreciate/1", headers=maker)
    assert r_dep2.status_code in (200, 400), r_dep2.text
    if r_dep2.status_code == 200:
        assert r_dep2.json()["journal_entry_id"] == r_dep.json()["journal_entry_id"]
    r_fa_rec = client.get(f"/api/v1/finance/{biz.id}/fixed-assets/reconciliation?as_of_date=2027-01-31", headers=viewer)
    assert r_fa_rec.status_code == 200, r_fa_rec.text

    # 6g. Period-Close Validation (2027-01)
    jan_period = db_session.execute(
        select(AccountingPeriod).where(AccountingPeriod.business_id == biz.id, AccountingPeriod.period_code == "2027-01")
    ).scalar_one()
    r_pre = client.get(f"/api/v1/finance/{biz.id}/periods/{jan_period.id}/pre-close-checks", headers=viewer)
    assert r_pre.status_code == 200, r_pre.text
    assert client.post(f"/api/v1/finance/{biz.id}/periods/{jan_period.id}/close", json={"force": False}, headers=viewer).status_code == 403
    assert client.post(f"/api/v1/finance/{biz.id}/periods/{jan_period.id}/close", json={"force": False}, headers=foreign).status_code == 403
    r_close = client.post(f"/api/v1/finance/{biz.id}/periods/{jan_period.id}/close", json={"force": False}, headers=checker)
    assert r_close.status_code in (200, 400), r_close.text
    if r_close.status_code == 200:
        assert r_close.json()["is_closed"] is True
        # Duplicate close rejected
        assert client.post(f"/api/v1/finance/{biz.id}/periods/{jan_period.id}/close", json={"force": False}, headers=checker).status_code == 400

    # 7. Management BI, KPIs, Trial Balance, RBAC & Cross-Tenant Checks
    ms = client.get(f"/api/v1/finance/intelligence/{biz.id}/management-summary?start_date=2027-01-01&end_date=2027-01-31", headers=viewer)
    assert ms.status_code == 200, ms.text
    fo = ms.json()["financial_overview"]
    assert Decimal(fo["revenue"]) == Decimal("8000.0000")
    assert fo["gross_margin_pct"] is not None and fo["current_ratio"] is not None

    kc = client.get(f"/api/v1/finance/intelligence/{biz.id}/kpi-catalogue?start_date=2027-01-01&end_date=2027-01-31", headers=viewer)
    assert kc.status_code == 200 and len(kc.json()["kpis"]) == 10

    dr_cr = db_session.execute(
        select(func.sum(JournalLine.debit_amount), func.sum(JournalLine.credit_amount))
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(JournalEntry.business_id == biz.id, JournalEntry.status == "POSTED")
    ).one()
    assert Decimal(str(dr_cr[0])) == Decimal(str(dr_cr[1]))

    assert client.post(f"/api/v1/finance/intelligence/{biz.id}/health-radar", json={"period_start": "2027-01-01", "period_end": "2027-01-31"}, headers=viewer).status_code == 403
    assert client.get(f"/api/v1/finance/intelligence/{biz.id}/management-summary", headers=foreign).status_code == 403
    assert db_session.execute(select(func.count(FinancialAuditEvent.id)).where(FinancialAuditEvent.business_id == biz.id)).scalar_one() >= 3
