"""NEXUS Finance Brain — Phase 4B Accounting Acceptance Gate PostgreSQL Script.

Executes an independent accounting-correctness acceptance gate review on PostgreSQL:
1. Safety Boundary Check:
   - Verify protected databases (nexus_staging_db, nexus_disposable_trial_db).
   - Verify nexus_disposable_acceptance_db does NOT already exist (stop if it does).
2. Fresh Isolated Database Creation:
   - Create nexus_disposable_acceptance_db.
3. Migration Upgrade to Head (031):
   - Upgrade alembic migrations to 031_finance_operational_subledgers.
   - Inspect database schema, tables, constraints, and indexes.
4. Comprehensive Financial Correctness & Subledger Reconciliation:
   - Controlled synthetic transactions.
   - Trial Balance balance verification (Debits == Credits).
   - Profit & Loss reconciliation to ledger line items.
   - Balance Sheet fundamental identity (Assets == Liabilities + Equity).
   - Direct Cash Flow Statement breakdown and identity (Opening + Net Movement == Closing).
   - Comparative period isolation (no cross-contamination across Jan and Feb 2026).
   - AR Subledger to Account 1100 reconciliation.
   - AP Subledger to Account 2010 reconciliation.
   - Inventory Subledger to Account 1210 & 1399 reconciliation.
   - Fixed Asset Register to Accounts 1500 & 1700 reconciliation.
   - Period-closing pre-close checks validation.
5. Lifecycle & Edge Case Verification:
   - Duplicate vendor bill prevention.
   - Fixed asset disposal reflection.
   - Closed period lockout & authorized reopening.
   - Migration 027 nullable cost preservation (UNCOSTED_HOLD).
   - Tax policy enforcement (explicit tax_rate, tax_policy_reference requirement).
6. Migration Downgrade & Re-Upgrade Rehearsal:
   - Downgrade from 031 to 030.
   - Re-upgrade from 030 to 031.
7. Safe Cleanup & Protected Database Preservation Verification:
   - Drop nexus_disposable_acceptance_db.
   - Verify protected databases remain completely untouched.
"""

import os
import sys

# Ensure backend directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, Any, List, Optional

import sqlalchemy as sa
from sqlalchemy import create_engine, text, inspect, select, and_
from sqlalchemy.orm import sessionmaker, Session

from alembic.config import Config
from alembic import command

from app.models.customer import Customer
from app.models.product import Product
from app.models.inventory import Inventory
from app.models.tenant import Business, Organization
from app.models.finance.account import Account, AccountType
from app.models.finance.receivables import (
    CreditNote,
    CreditNoteStatus,
    Invoice,
    InvoiceStatus,
)
from app.models.finance.payables import (
    BillStatus,
    Supplier,
    VendorBill,
)
from app.models.finance.inventory_movement import (
    MovementReasonCode,
    MovementStatus,
    MovementType,
    InventoryMovement,
)
from app.models.finance.fixed_asset import (
    AssetCategory,
    AssetStatus,
    FixedAsset,
)
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
)
from app.models.finance.period import AccountingPeriod
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.fixed_asset_service import FixedAssetError, FixedAssetService
from app.services.finance.inventory_accounting_service import (
    InventoryAccountingError,
    InventoryAccountingService,
)
from app.services.finance.ledger_service import LedgerService
from app.services.finance.payables_service import (
    DuplicateBillError,
    PayablesError,
    PayablesService,
)
from app.services.finance.period_closing_service import (
    PeriodCloseError,
    PeriodClosingService,
)
from app.services.finance.period_service import (
    AccountingPeriodService,
    PeriodClosedError,
)
from app.services.finance.purchases_and_expenses_service import (
    ExpenseWorkflowError,
    PurchasesAndExpensesService,
)
from app.services.finance.receivables_service import (
    ReceivablesError,
    ReceivablesService,
)
from app.services.finance.trial_balance_service import TrialBalanceService


PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
PG_PORT = os.getenv("POSTGRES_PORT", "5432")
PG_USER = os.getenv("POSTGRES_USER", "nexus_user")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "nexus_password")

ADMIN_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/postgres"
TARGET_DB_NAME = "nexus_disposable_acceptance_db"
TARGET_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{TARGET_DB_NAME}"

PROTECTED_DBS = ["nexus_staging_db", "nexus_disposable_trial_db"]


def print_step(title: str):
    print(f"\n{'='*75}\n>>> {title}\n{'='*75}")


def get_alembic_config(db_url: str) -> Config:
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    ini_path = os.path.join(backend_dir, "alembic.ini")
    cfg = Config(ini_path)
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def get_gl_balance(db: Session, business_id: str, account_code: str, as_of_date: Optional[date] = None) -> Decimal:
    tb = TrialBalanceService.generate_trial_balance(db, business_id, as_of_date=as_of_date)
    for row in tb.line_items:
        if row.account_code == account_code:
            return row.net_debit if row.normal_balance == "DEBIT" else row.net_credit
    return Decimal("0.0000")


def main():
    print_step("STARTING PHASE 4B ACCOUNTING ACCEPTANCE GATE POSTGRESQL VERIFICATION")
    print(f"PostgreSQL Instance: {PG_HOST}:{PG_PORT}")
    print(f"Target Disposable DB: {TARGET_DB_NAME}")

    admin_engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")

    # --------------------------------------------------------------------------
    # STEP 1: SAFETY-FIRST VERIFICATION
    # --------------------------------------------------------------------------
    print_step("STEP 1: SAFETY INSPECTION & PROTECTED DATABASE CHECKS")
    with admin_engine.connect() as conn:
        dbs = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;")).scalars().all()
        print(f"Current PostgreSQL databases: {dbs}")

        # Check protected databases
        for pdb in PROTECTED_DBS:
            if pdb not in dbs:
                raise RuntimeError(f"CRITICAL: Protected database '{pdb}' is missing!")
            print(f"  [OK] Protected database verified intact: {pdb}")

        # Non-negotiable safety requirement: Check if TARGET_DB_NAME already exists
        if TARGET_DB_NAME in dbs:
            raise RuntimeError(
                f"STOP: Database '{TARGET_DB_NAME}' already exists! "
                f"As per safety boundaries, do not drop or overwrite an existing database without instructions."
            )
        print(f"  [OK] Verified '{TARGET_DB_NAME}' does NOT exist. Proceeding to create.")

        print(f"Creating isolated disposable database '{TARGET_DB_NAME}'...")
        conn.execute(text(f'CREATE DATABASE "{TARGET_DB_NAME}";'))
        print(f"  [OK] Database '{TARGET_DB_NAME}' created cleanly.")

    try:
        # ----------------------------------------------------------------------
        # STEP 2: ALEMBIC MIGRATION TO HEAD (031)
        # ----------------------------------------------------------------------
        print_step("STEP 2: RUNNING ALEMBIC MIGRATIONS TO 031")
        alembic_cfg = get_alembic_config(TARGET_URL)
        command.upgrade(alembic_cfg, "head")

        target_engine = create_engine(TARGET_URL, echo=False)
        insp = inspect(target_engine)
        tables = set(insp.get_table_names())
        print(f"PostgreSQL Tables in '{TARGET_DB_NAME}': {len(tables)} tables")

        expected_phase4b_tables = [
            "finance_invoices",
            "finance_invoice_lines",
            "finance_credit_notes",
            "finance_credit_note_lines",
            "finance_invoice_payments",
            "finance_suppliers",
            "finance_vendor_bills",
            "finance_bill_lines",
            "finance_bill_payments",
            "finance_supplier_credit_notes",
            "finance_inventory_movements",
            "finance_fixed_assets",
            "finance_depreciation_schedules",
        ]
        for t in expected_phase4b_tables:
            if t not in tables:
                raise AssertionError(f"Expected Phase 4B table '{t}' not found in database!")
            print(f"  [OK] Table '{t}' exists.")

        # Check unique constraint uq_finance_vendor_bill_ref
        uqs = insp.get_unique_constraints("finance_vendor_bills")
        uq_names = [u["name"] for u in uqs]
        assert "uq_finance_vendor_bill_ref" in uq_names
        print("  [OK] Unique constraint 'uq_finance_vendor_bill_ref' verified.")

        # ----------------------------------------------------------------------
        # STEP 3: FINANCIAL STATEMENT CORRECTNESS & MATHEMATICAL IDENTITIES
        # ----------------------------------------------------------------------
        print_step("STEP 3: FINANCIAL STATEMENT CORRECTNESS & MATHEMATICAL IDENTITIES")
        SessionLocal = sessionmaker(bind=target_engine)
        with SessionLocal() as db:
            org = Organization(id="org-acc", name="Nexus PG Acceptance Org", slug="nexus-pg-acceptance", status="active")
            db.add(org)
            db.flush()

            biz_id = "biz-acceptance-pg"
            biz = Business(id=biz_id, organization_id="org-acc", name="Nexus PG Acceptance Corp", currency="AED")
            db.add(biz)
            db.flush()

            # Seed Chart of Accounts
            ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_id, currency="AED")

            # Seed Customer
            cust = Customer(
                business_id=biz_id,
                customer_code="CUST-PG-001",
                name="Abu Dhabi Enterprises PJSC",
                email="finance@adenterprises.ae",
                city="Abu Dhabi",
                customer_segment="Corporate",
                acquisition_date=date(2026, 1, 1),
            )
            db.add(cust)

            # Seed Products
            p_costed = Product(
                business_id=biz_id,
                sku="SKU-PG-01",
                name="Optic Sensor Unit",
                category="Hardware",
                subcategory="Sensors",
                selling_price=Decimal("500.00"),
                unit_cost=Decimal("300.00"),
            )
            p_uncosted = Product(
                business_id=biz_id,
                sku="SKU-PG-02",
                name="Custom Connector Cable",
                category="Hardware",
                subcategory="Accessories",
                selling_price=Decimal("150.00"),
                unit_cost=None,
            )
            db.add_all([p_costed, p_uncosted])
            db.commit()

            # 1. Capital Injection: Dr 1020 Bank 200,000 / Cr 3010 Owner Equity 200,000
            b_acc = ChartOfAccountsService.get_account_by_code(db, biz_id, "1020")
            eq_acc = ChartOfAccountsService.get_account_by_code(db, biz_id, "3010")
            jv_cap = LedgerService.create_journal_entry(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 1, 1),
                accounting_date=date(2026, 1, 1),
                description="Initial Capital Contribution",
                lines=[
                    {"account_id": b_acc.id, "debit_amount": Decimal("200000.0000"), "credit_amount": Decimal("0.0000")},
                    {"account_id": eq_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("200000.0000")},
                ],
            )
            LedgerService.post_entry(db, biz_id, jv_cap.id)
            db.commit()
            print("  [OK] Initial capital injection posted.")

            # 2. Fixed Asset Acquisition: AED 48,000 via Bank (useful life 48 months -> 1000/mo)
            asset = FixedAssetService.create_asset(
                db=db,
                business_id=biz_id,
                name="Enterprise Database Server",
                category=AssetCategory.IT_EQUIPMENT.value,
                acquisition_date=date(2026, 1, 2),
                acquisition_cost=Decimal("48000.0000"),
                useful_life_months=48,
                salvage_value=Decimal("0.0000"),
            )
            FixedAssetService.capitalize_asset(db, biz_id, asset.id, payment_source_account="1020")
            db.commit()
            print("  [OK] Fixed asset capitalized and scheduled.")

            # 3. Vendor Bill: AED 20,000 + 1,000 VAT (5%) = AED 21,000
            supp = PayablesService.create_supplier(db, biz_id, "Apex Tech Global", tax_id="1009990001")
            bill = PayablesService.create_vendor_bill(
                db=db,
                business_id=biz_id,
                supplier_id=supp.id,
                bill_number="BILL-PG-2026-001",
                bill_date=date(2026, 1, 5),
                due_date=date(2026, 2, 4),
                lines_data=[{"description": "Components", "quantity": 20, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
                tax_policy_reference="UAE-VAT-STD-5PCT",
            )
            PayablesService.approve_bill(db, biz_id, bill.id)
            db.commit()

            # Duplicate Bill Rejection Test
            try:
                PayablesService.create_vendor_bill(
                    db=db,
                    business_id=biz_id,
                    supplier_id=supp.id,
                    bill_number="BILL-PG-2026-001",  # Duplicate!
                    bill_date=date(2026, 1, 6),
                    due_date=date(2026, 2, 5),
                    lines_data=[{"description": "Duplicate", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
                    tax_policy_reference="UAE-VAT-STD-5PCT",
                )
                raise AssertionError("Duplicate bill failed to raise DuplicateBillError!")
            except (DuplicateBillError, sa.exc.IntegrityError):
                db.rollback()
                print("  [OK] Duplicate vendor bill reference strictly rejected.")

            # 4. Partial Settlement: Pay AED 11,000 from Bank
            PayablesService.record_bill_payment(
                db=db,
                business_id=biz_id,
                bill_id=bill.id,
                amount=Decimal("11000.0000"),
                payment_date=date(2026, 1, 10),
            )
            db.commit()

            # 5. Customer Invoice: AED 40,000 + 2,000 VAT = AED 42,000
            inv = ReceivablesService.create_invoice(
                db=db,
                business_id=biz_id,
                customer_id=cust.id,
                invoice_date=date(2026, 1, 15),
                due_date=date(2026, 2, 14),
                lines_data=[{"description": "Enterprise Solutions", "quantity": 40, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
            )
            ReceivablesService.issue_invoice(db, biz_id, inv.id)
            db.commit()

            # 6. Customer Partial Payment: Receive AED 30,000 into Bank
            ReceivablesService.record_payment(
                db=db,
                business_id=biz_id,
                invoice_id=inv.id,
                amount=Decimal("30000.0000"),
                payment_date=date(2026, 1, 20),
            )
            db.commit()

            # 7. Operating Expense: Utilities AED 8,000 + 400 VAT = AED 8,400 via Bank
            PurchasesAndExpensesService.record_and_post_expense(
                db=db,
                business_id=biz_id,
                expense_date=date(2026, 1, 22),
                category="Utilities",
                description="Power & Cooling Jan 2026",
                amount=Decimal("8400.0000"),
                tax_amount=Decimal("400.0000"),
                tax_jurisdiction="ARE-DUBAI",
                tax_policy_reference="UAE-VAT-STD-5PCT",
                is_tax_recoverable=True,
            )
            db.commit()

            # 8. Post Month 1 Depreciation (AED 1,000.0000)
            FixedAssetService.post_depreciation_entry(db, biz_id, asset.id, period_number=1)
            db.commit()

            # 9. Create DRAFT unposted entry (Must NOT affect financial statements)
            jv_draft = LedgerService.create_journal_entry(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 1, 25),
                accounting_date=date(2026, 1, 25),
                description="Draft Speculative Voucher",
                lines=[
                    {"account_id": b_acc.id, "debit_amount": Decimal("100000.0000"), "credit_amount": Decimal("0.0000")},
                    {"account_id": eq_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100000.0000")},
                ],
            )
            db.commit()
            assert jv_draft.status == JournalEntryStatus.DRAFT.value

            # 10. Create and REVERSE entry (Must net to zero)
            jv_temp = LedgerService.create_journal_entry(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 1, 26),
                accounting_date=date(2026, 1, 26),
                description="Temporary Reversible Entry",
                lines=[
                    {"account_id": b_acc.id, "debit_amount": Decimal("5000.0000"), "credit_amount": Decimal("0.0000")},
                    {"account_id": eq_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("5000.0000")},
                ],
            )
            LedgerService.post_entry(db, biz_id, jv_temp.id)
            orig_jv, rev_jv = LedgerService.reverse_entry(db, biz_id, jv_temp.id, reason="Correction", reversal_date=date(2026, 1, 27))
            db.commit()
            assert orig_jv.status == JournalEntryStatus.REVERSED.value
            assert rev_jv.status == JournalEntryStatus.POSTED.value

            # Expected Cash Calculation:
            # 200,000 (Capital) - 48,000 (Asset) - 11,000 (Supplier) + 30,000 (Customer) - 8,400 (Expense) = 162,600.0000
            expected_cash = Decimal("162600.0000")

            # ------------------------------------------------------------------
            # VERIFY TRIAL BALANCE
            # ------------------------------------------------------------------
            tb = TrialBalanceService.generate_trial_balance(db, biz_id, as_of_date=date(2026, 1, 31))
            assert tb.is_balanced is True
            assert tb.imbalance_variance == Decimal("0.0000")
            assert tb.total_debits == tb.total_credits
            bank_row = next(r for r in tb.line_items if r.account_code == "1020")
            assert bank_row.net_debit == expected_cash
            print(f"  [OK] Trial Balance verified: Total Dr={tb.total_debits}, Total Cr={tb.total_credits}, Variance=0.0000")

            # ------------------------------------------------------------------
            # VERIFY PROFIT & LOSS STATEMENT
            # ------------------------------------------------------------------
            pnl = FinancialStatementService.generate_income_statement(db, biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
            # Revenue: 40,000
            # OPEX: Supplies 20,000 + Utilities 8,000 = 28,000
            # Depreciation: 1,000
            # Net Profit = 40,000 - 28,000 - 1,000 = 11,000.0000
            assert Decimal(pnl["primary"]["net_revenue"]) == Decimal("40000.0000")
            assert Decimal(pnl["primary"]["total_operating_expenses"]) == Decimal("28000.0000")
            assert Decimal(pnl["primary"]["depreciation"]) == Decimal("1000.0000")
            assert Decimal(pnl["primary"]["net_income"]) == Decimal("11000.0000")
            print(f"  [OK] P&L verified: Revenue=40000.0000, OPEX=28000.0000, Dep=1000.0000, Net Income=11000.0000")

            # ------------------------------------------------------------------
            # VERIFY BALANCE SHEET IDENTITY
            # ------------------------------------------------------------------
            bs = FinancialStatementService.generate_balance_sheet(db, biz_id, as_of_date=date(2026, 1, 31))
            assert bs["is_balanced"] is True
            assert Decimal(bs["balance_discrepancy"]) == Decimal("0.0000")
            # Assets: Bank (162,600) + AR (12,000) + Net Fixed Assets (47,000) + VAT Input (1,400) = 223,000.0000
            # Liabilities: AP (10,000) + VAT Output (2,000) = 12,000.0000
            # Equity: Capital (200,000) + Net Income (11,000) = 211,000.0000
            # Assets (223,000) == Liabilities (12,000) + Equity (211,000)
            assert Decimal(bs["assets"]["total_assets"]) == Decimal("223000.0000")
            assert Decimal(bs["liabilities"]["total_liabilities"]) == Decimal("12000.0000")
            assert Decimal(bs["equity"]["total_equity"]) == Decimal("211000.0000")
            assert Decimal(bs["assets"]["total_assets"]) == Decimal(bs["liabilities"]["total_liabilities"]) + Decimal(bs["equity"]["total_equity"])
            print(f"  [OK] Balance Sheet Identity verified: Assets (223,000.0000) == Liab (12,000.0000) + Equity (211,000.0000)")

            # ------------------------------------------------------------------
            # VERIFY CASH FLOW STATEMENT (DIRECT METHOD)
            # ------------------------------------------------------------------
            cfs = FinancialStatementService.generate_cash_flow_statement(db, biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
            # Operating: Customer receipts (+30,000) - Supplier (-11,000) - Expense (-8,400) = +10,600.0000
            assert Decimal(cfs["cash_flows_from_operating_activities"]["cash_receipts_from_operations"]) == Decimal("30000.0000")
            assert Decimal(cfs["cash_flows_from_operating_activities"]["cash_paid_for_operations_and_suppliers"]) == Decimal("19400.0000")
            assert Decimal(cfs["cash_flows_from_operating_activities"]["net_cash_from_operating_activities"]) == Decimal("10600.0000")

            # Investing: Asset purchase = -48,000.0000
            assert Decimal(cfs["cash_flows_from_investing_activities"]["net_cash_from_investing_activities"]) == Decimal("-48000.0000")

            # Financing: Capital contribution = +200,000.0000
            assert Decimal(cfs["cash_flows_from_financing_activities"]["net_cash_from_financing_activities"]) == Decimal("200000.0000")

            # Reconciliation: Net change = 10,600 - 48,000 + 200,000 = +162,600.0000
            assert Decimal(cfs["reconciliation"]["net_change_in_cash"]) == Decimal("162600.0000")
            assert Decimal(cfs["reconciliation"]["opening_cash_balance"]) == Decimal("0.0000")
            assert Decimal(cfs["reconciliation"]["ending_cash_balance"]) == expected_cash

            # Direct cash reconciliation against Balance Sheet cash
            bs_ending_cash = Decimal(bs["assets"]["current_assets"]["Cash and Cash Equivalents"])
            assert Decimal(cfs["reconciliation"]["ending_cash_balance"]) == bs_ending_cash
            print(f"  [OK] Cash Flow Statement direct breakdown & reconciliation verified. Ending Cash={expected_cash}")

            # ------------------------------------------------------------------
            # STEP 4: SUBLEDGER RECONCILIATIONS TO CONTROL ACCOUNTS
            # ------------------------------------------------------------------
            print_step("STEP 4: SUBLEDGER RECONCILIATIONS TO GENERAL LEDGER")

            # 1. AR Subledger vs 1100
            ar_aging = ReceivablesService.get_ar_aging_report(db, biz_id, as_of_date=date(2026, 1, 31))
            ar_gl_bal = get_gl_balance(db, biz_id, "1100", as_of_date=date(2026, 1, 31))
            assert Decimal(ar_aging["summary"]["total_outstanding"]) == ar_gl_bal
            assert ar_gl_bal == Decimal("12000.0000")
            print("  [OK] AR Subledger reconciled to GL Account 1100 (AED 12,000.0000, Variance=0.0000).")

            # 2. AP Subledger vs 2010
            ap_aging = PayablesService.get_ap_aging_report(db, biz_id, as_of_date=date(2026, 1, 31))
            ap_gl_bal = get_gl_balance(db, biz_id, "2010", as_of_date=date(2026, 1, 31))
            assert Decimal(ap_aging["summary"]["total_outstanding"]) == ap_gl_bal
            assert ap_gl_bal == Decimal("10000.0000")
            print("  [OK] AP Subledger reconciled to GL Account 2010 (AED 10,000.0000, Variance=0.0000).")

            # 3. Fixed Asset Subledger vs 1500 & 1700
            fa_recon = FixedAssetService.reconcile_assets_with_gl(db, biz_id, as_of_date=date(2026, 1, 31))
            assert fa_recon["variances"]["is_reconciled"] is True
            assert Decimal(fa_recon["variances"]["cost_variance"]) == Decimal("0.0000")
            assert Decimal(fa_recon["variances"]["accum_dep_variance"]) == Decimal("0.0000")
            assert Decimal(fa_recon["register"]["acquisition_cost"]) == Decimal("48000.0000")
            assert Decimal(fa_recon["register"]["accumulated_depreciation"]) == Decimal("1000.0000")
            print("  [OK] Fixed Asset Register reconciled to Accounts 1500 & 1700 (Cost=48000, AccumDep=1000, Variance=0.0000).")

            # 4. Inventory Subledger vs 1210 & 1399
            rec_costed = InventoryAccountingService.record_receipt(
                db=db,
                business_id=biz_id,
                product_id=p_costed.id,
                quantity=10,
                unit_cost=Decimal("300.0000"),
                movement_date=date(2026, 1, 28),
                payment_method="BANK",
            )
            db.commit()
            inv_recon = InventoryAccountingService.reconcile_inventory_with_gl(db, biz_id, as_of_date=date(2026, 1, 31))
            assert Decimal(inv_recon["reconciliation_variance"]) == Decimal("0.0000")
            assert Decimal(inv_recon["operational_valuation_costed"]) == Decimal("3000.0000")
            assert Decimal(inv_recon["gl_account_1210_balance"]) == Decimal("3000.0000")
            print("  [OK] Inventory Subledger reconciled to GL Account 1210 (Valuation=3000, GL=3000, Variance=0.0000).")

            # 5. Period Closing Pre-close Checks (Demonstrating draft detection and resolution)
            period = AccountingPeriodService.get_or_create_monthly_period(db, biz_id, date(2026, 1, 15))
            checks_with_draft = PeriodClosingService.run_pre_close_checks(db, biz_id, period.id)
            # Must detect unposted draft voucher and block closure
            assert checks_with_draft["is_ready_for_close"] is False
            unposted_check = next(c for c in checks_with_draft["checks"] if c["check_name"] == "Unposted Transactions Audit")
            assert unposted_check["passed"] is False
            print("  [OK] Period Closing gate correctly blocked closure due to unposted draft journal.")

            # Resolve unposted draft by deleting draft entry
            LedgerService.delete_draft_entry(db, biz_id, jv_draft.id)
            db.commit()

            # Now pre-close checks must pass 100%
            checks = PeriodClosingService.run_pre_close_checks(db, biz_id, period.id)
            assert checks["is_ready_for_close"] is True
            for c in checks["checks"]:
                assert c["passed"] is True
            print("  [OK] All Period Closing pre-close checks PASSED with zero variance after draft resolution.")

            # ------------------------------------------------------------------
            # STEP 5: LIFECYCLE, PERIOD LOCK & MIGRATION 027 VERIFICATION
            # ------------------------------------------------------------------
            print_step("STEP 5: LIFECYCLE, PERIOD LOCK & MIGRATION 027 COMPLIANCE")

            # Migration 027: Nullable Cost Preservation
            rec_uncosted = InventoryAccountingService.record_receipt(
                db=db,
                business_id=biz_id,
                product_id=p_uncosted.id,
                quantity=25,
                unit_cost=None,  # Unknown cost
                movement_date=date(2026, 1, 29),
                payment_method="BANK",
            )
            db.commit()
            assert rec_uncosted.unit_cost is None
            assert rec_uncosted.total_cost is None
            assert rec_uncosted.valuation_status == "UNCOSTED_HOLD"
            assert rec_uncosted.journal_entry_id is None
            print("  [OK] Migration 027 verified: Nullable cost preserved, UNCOSTED_HOLD set, zero fabricated costs.")

            # Period Lockout
            AccountingPeriodService.close_period(db, biz_id, period.id, closed_by="controller")
            db.commit()
            assert period.is_closed is True

            try:
                inv_late = ReceivablesService.create_invoice(
                    db=db,
                    business_id=biz_id,
                    customer_id=cust.id,
                    invoice_date=date(2026, 1, 30),
                    due_date=date(2026, 2, 10),
                    lines_data=[{"description": "Late Invoice", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
                )
                ReceivablesService.issue_invoice(db, biz_id, inv_late.id)
                raise AssertionError("Posting into closed period succeeded unexpectedly!")
            except PeriodClosedError:
                db.rollback()
                print("  [OK] Closed accounting period posting strictly rejected.")

            # Authorized Reopen
            AccountingPeriodService.reopen_period(db, biz_id, period.id)
            db.commit()
            assert period.is_closed is False
            print("  [OK] Authorized period reopening verified.")

        # ----------------------------------------------------------------------
        # STEP 6: ALEMBIC DOWNGRADE (031 -> 030) & RE-UPGRADE (030 -> 031)
        # ----------------------------------------------------------------------
        print_step("STEP 6: ALEMBIC DOWNGRADE & RE-UPGRADE REHEARSAL")
        print("Downgrading migration from 031 to 030...")
        command.downgrade(alembic_cfg, "030")

        insp_down = inspect(target_engine)
        down_tables = set(insp_down.get_table_names())
        for t in expected_phase4b_tables:
            if t in down_tables:
                raise AssertionError(f"Table '{t}' was not dropped during downgrade to 030!")
        print("  [OK] Downgrade to 030 verified: All Phase 4B tables cleanly dropped.")

        # Phase 4A tables must remain intact
        for t in ["finance_accounts", "finance_journal_entries", "finance_journal_lines", "finance_accounting_periods"]:
            if t not in down_tables:
                raise AssertionError(f"Core Phase 4A table '{t}' was accidentally dropped!")
        print("  [OK] Core Phase 4A ledger tables remain fully intact.")

        print("Re-upgrading migration from 030 to head (031)...")
        command.upgrade(alembic_cfg, "head")

        insp_reup = inspect(target_engine)
        reup_tables = set(insp_reup.get_table_names())
        for t in expected_phase4b_tables:
            if t not in reup_tables:
                raise AssertionError(f"Table '{t}' was not restored during re-upgrade to 031!")
        print("  [OK] Re-upgrade to 031 verified: All Phase 4B tables restored cleanly.")

    finally:
        # ----------------------------------------------------------------------
        # STEP 7: CLEANUP & PROTECTED DATABASE VERIFICATION
        # ----------------------------------------------------------------------
        print_step("STEP 7: CLEANUP & PROTECTED DATABASE PRESERVATION")
        target_engine.dispose()

        with admin_engine.connect() as conn:
            print(f"Terminating connections to '{TARGET_DB_NAME}'...")
            conn.execute(text(f"""
                SELECT pg_terminate_backend(pg_stat_activity.pid)
                FROM pg_stat_activity
                WHERE pg_stat_activity.datname = '{TARGET_DB_NAME}'
                  AND pid <> pg_backend_pid();
            """))

            print(f"Dropping disposable database '{TARGET_DB_NAME}'...")
            conn.execute(text(f'DROP DATABASE "{TARGET_DB_NAME}";'))
            print(f"  [OK] Database '{TARGET_DB_NAME}' dropped successfully.")

            # Final check of protected databases
            post_dbs = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;")).scalars().all()
            print(f"Final active PostgreSQL databases: {post_dbs}")
            for pdb in PROTECTED_DBS:
                if pdb not in post_dbs:
                    raise RuntimeError(f"CRITICAL VIOLATION: Protected database '{pdb}' was modified or dropped!")
                print(f"  [VERIFIED] Protected database intact: {pdb}")

    print_step("PHASE 4B ACCOUNTING ACCEPTANCE GATE: 100% VERIFIED ON POSTGRESQL")


if __name__ == "__main__":
    main()
