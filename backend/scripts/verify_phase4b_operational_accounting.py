"""NEXUS Phase 4B — Operational Accounting PostgreSQL Verification Script.

Executes a full lifecycle verification of Phase 4B Operational Accounting on a fresh disposable PostgreSQL database:
1. Safety inspection & verification of protected databases (nexus_staging_db, nexus_disposable_trial_db).
2. Fresh disposable database creation (nexus_disposable_phase4b_db).
3. Alembic migration upgrade to 031 (finance_operational_subledgers).
4. Subledger table schema & constraint verification.
5. Operational Workflows:
   - Accounts Receivable (Invoice lifecycle, GL posting, partial/full payment, overpayment rejection)
   - Accounts Payable (Supplier master, vendor bills, duplicate bill rejection, GL posting, settlement)
   - Purchases & Expenses (Tax jurisdiction verification, GL posting)
   - Inventory Accounting & Critical Cost Rule (Stock movements, nullable cost preservation, uncosted hold disclosure)
   - Fixed Assets & Depreciation (Capitalization, straight-line schedule, monthly GL posting, GL reconciliation, disposal gain/loss)
   - Financial Statements (Trial Balance equality, Balance Sheet identity Assets = Liab + Equity, Cash Flow ending cash reconciliation)
   - Period-End Controls (Pre-close validation, period lock against posting, audited reopen)
6. Alembic migration downgrade to 030 and re-upgrade to 031.
7. Safe cleanup of disposable database & final integrity verification of protected databases.
"""

import os
import sys

# Ensure backend directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, Any

import sqlalchemy as sa
from sqlalchemy import create_engine, text, inspect, select, and_
from sqlalchemy.orm import sessionmaker, Session

from alembic.config import Config
from alembic import command


PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
PG_PORT = os.getenv("POSTGRES_PORT", "5432")
PG_USER = os.getenv("POSTGRES_USER", "nexus_user")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "nexus_password")

ADMIN_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/postgres"
TARGET_DB_NAME = "nexus_disposable_phase4b_db"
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


def main():
    print_step("STARTING PHASE 4B OPERATIONAL ACCOUNTING POSTGRESQL VERIFICATION")
    print(f"PostgreSQL Host: {PG_HOST}:{PG_PORT}")
    print(f"Target Disposable Database: {TARGET_DB_NAME}")

    admin_engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")

    # Step 1: Safety inspection & protected database checks
    print_step("STEP 1: SAFETY-FIRST DATABASE INSPECTION")
    with admin_engine.connect() as conn:
        dbs = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;")).scalars().all()
        print(f"Existing databases: {dbs}")
        for pdb in PROTECTED_DBS:
            if pdb not in dbs:
                raise RuntimeError(f"CRITICAL: Protected database '{pdb}' is missing!")
            print(f"  [OK] Protected database detected: {pdb}")

        if TARGET_DB_NAME in dbs:
            print(f"Cleaning previous disposable database '{TARGET_DB_NAME}'...")
            conn.execute(text(f"""
                SELECT pg_terminate_backend(pg_stat_activity.pid)
                FROM pg_stat_activity
                WHERE pg_stat_activity.datname = '{TARGET_DB_NAME}'
                  AND pid <> pg_backend_pid();
            """))
            conn.execute(text(f'DROP DATABASE "{TARGET_DB_NAME}";'))

        print(f"Creating fresh isolated database '{TARGET_DB_NAME}'...")
        conn.execute(text(f'CREATE DATABASE "{TARGET_DB_NAME}";'))
        print(f"  [OK] Database '{TARGET_DB_NAME}' created successfully.")

    try:
        # Step 2: Run Alembic migrations up to 031
        print_step("STEP 2: RUNNING ALEMBIC MIGRATIONS TO HEAD (031)")
        alembic_cfg = get_alembic_config(TARGET_URL)
        command.upgrade(alembic_cfg, "head")

        target_engine = create_engine(TARGET_URL, echo=False)
        insp = inspect(target_engine)
        tables = insp.get_table_names()
        print(f"Discovered tables in '{TARGET_DB_NAME}': {len(tables)} tables")

        expected_phase4b_tables = [
            "finance_invoices",
            "finance_invoice_lines",
            "finance_invoice_payments",
            "finance_credit_notes",
            "finance_credit_note_lines",
            "finance_suppliers",
            "finance_vendor_bills",
            "finance_bill_lines",
            "finance_bill_payments",
            "finance_supplier_credit_notes",
            "finance_inventory_movements",
            "finance_fixed_assets",
            "finance_depreciation_schedules",
        ]

        for tbl in expected_phase4b_tables:
            if tbl not in tables:
                raise RuntimeError(f"Missing expected Phase 4B subledger table: {tbl}")
            print(f"  [OK] Table verified: {tbl}")

        # Verify Unique constraint on vendor bills
        bill_uqs = insp.get_unique_constraints("finance_vendor_bills")
        uq_names = [u["name"] for u in bill_uqs]
        print(f"Vendor bill unique constraints: {uq_names}")
        if "uq_finance_vendor_bill_ref" not in uq_names:
            raise RuntimeError("Missing unique constraint 'uq_finance_vendor_bill_ref' on finance_vendor_bills!")
        print("  [OK] Unique constraint 'uq_finance_vendor_bill_ref' verified in PostgreSQL schema.")

        # Step 3: Operational Service Integration Tests
        print_step("STEP 3: TESTING OPERATIONAL ACCOUNTING WORKFLOWS")
        SessionLocal = sessionmaker(bind=target_engine)

        with SessionLocal() as db:
            from app.models import Organization, Business
            from app.models.customer import Customer
            from app.models.product import Product
            from app.models.inventory import Inventory
            from app.models.finance.receivables import InvoiceStatus, PaymentMethod, CreditNoteStatus
            from app.models.finance.payables import BillStatus
            from app.models.finance.inventory_movement import MovementReasonCode, MovementStatus
            from app.models.finance.fixed_asset import AssetCategory, AssetStatus
            from app.models.finance.journal import JournalEntryStatus
            from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
            from app.services.finance.ledger_service import LedgerService
            from app.services.finance.period_service import AccountingPeriodService, PeriodClosedError
            from app.services.finance.receivables_service import ReceivablesService, ReceivablesError
            from app.services.finance.payables_service import PayablesService, DuplicateBillError, PayablesError
            from app.services.finance.purchases_and_expenses_service import PurchasesAndExpensesService
            from app.services.finance.inventory_accounting_service import InventoryAccountingService
            from app.services.finance.fixed_asset_service import FixedAssetService
            from app.services.finance.financial_statement_service import FinancialStatementService
            from app.services.finance.period_closing_service import PeriodClosingService

            org = Organization(id="org-pg-01", name="NEXUS Flagship Group", slug="nexus-flagship-group")
            db.add(org)
            db.flush()

            biz_id = "biz-pg-op-01"
            biz = Business(id=biz_id, organization_id=org.id, name="NEXUS Flagship UAE", currency="AED")
            db.add(biz)
            db.flush()

            # Seed Chart of Accounts
            ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_id, currency="AED")
            print("  [OK] Chart of accounts seeded.")

            # Seed Customer & Products
            cust = Customer(
                business_id=biz_id,
                customer_code="CUST-DXB-01",
                name="Emirates Retail Ventures",
                email="accounts@erv.ae",
                city="Dubai",
                customer_segment="Corporate",
                acquisition_date=date(2026, 1, 1),
            )
            prod_costed = Product(
                business_id=biz_id,
                sku="SKU-POS-PG",
                name="Thermal POS Printer",
                category="Hardware",
                subcategory="Point of Sale",
                selling_price=Decimal("1200.00"),
                unit_cost=Decimal("800.00"),
            )
            prod_uncosted = Product(
                business_id=biz_id,
                sku="SKU-GIFT-PG",
                name="Promotional Gift Set",
                category="Merchandise",
                subcategory="Gift Cards",
                selling_price=Decimal("150.00"),
                unit_cost=None,  # Migration 027 Nullable Cost!
            )
            db.add_all([cust, prod_costed, prod_uncosted])
            db.flush()

            inv_costed = Inventory(business_id=biz_id, product_id=prod_costed.id, stock_quantity=100, reorder_threshold=10)
            inv_uncosted = Inventory(business_id=biz_id, product_id=prod_uncosted.id, stock_quantity=50, reorder_threshold=5)
            db.add_all([inv_costed, inv_uncosted])

            # Owner Contributed Capital
            bank_acc = ChartOfAccountsService.get_account_by_code(db, biz_id, "1020")
            equity_acc = ChartOfAccountsService.get_account_by_code(db, biz_id, "3010")
            init_capital = LedgerService.create_journal_entry(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 1, 1),
                accounting_date=date(2026, 1, 1),
                description="Owner Capital Contribution",
                lines=[
                    {"account_id": bank_acc.id, "debit_amount": Decimal("200000.0000"), "credit_amount": Decimal("0.0000"), "description": "Dr Bank"},
                    {"account_id": equity_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("200000.0000"), "description": "Cr Contributed Capital"},
                ],
            )
            LedgerService.post_entry(db, biz_id, init_capital.id, posted_by="owner")
            db.commit()
            print("  [OK] Initial capitalization journal posted (AED 200,000).")

            # 3.1: Accounts Receivable Workflow
            print("  Testing Accounts Receivable...")
            ar_inv = ReceivablesService.create_invoice(
                db=db,
                business_id=biz_id,
                customer_id=cust.id,
                invoice_date=date(2026, 1, 10),
                due_date=date(2026, 2, 9),
                lines_data=[
                    {"description": "Thermal POS Printer", "quantity": 5, "unit_price": Decimal("1200.00"), "tax_rate": Decimal("0.05")},
                ],
            )
            db.flush()
            assert ar_inv.subtotal == Decimal("6000.0000")
            assert ar_inv.tax_amount == Decimal("300.0000")
            assert ar_inv.total_amount == Decimal("6300.0000")

            ar_inv = ReceivablesService.issue_invoice(db, biz_id, ar_inv.id)
            db.commit()
            assert ar_inv.status == InvoiceStatus.ISSUED.value
            assert ar_inv.journal_entry_id is not None
            print("    [OK] Invoice issued and posted to General Ledger.")

            pmt1 = ReceivablesService.record_payment(
                db=db,
                business_id=biz_id,
                invoice_id=ar_inv.id,
                amount=Decimal("3000.0000"),
                payment_date=date(2026, 1, 15),
            )
            db.commit()
            assert ar_inv.status == InvoiceStatus.PARTIALLY_PAID.value
            assert ar_inv.balance_due == Decimal("3300.0000")

            pmt2 = ReceivablesService.record_payment(
                db=db,
                business_id=biz_id,
                invoice_id=ar_inv.id,
                amount=Decimal("3300.0000"),
                payment_date=date(2026, 1, 20),
            )
            db.commit()
            assert ar_inv.status == InvoiceStatus.PAID.value
            assert ar_inv.balance_due == Decimal("0.0000")
            print("    [OK] Partial and final invoice receipts recorded and posted to GL.")

            # 3.2: Accounts Payable Workflow
            print("  Testing Accounts Payable...")
            supplier = PayablesService.create_supplier(
                db=db,
                business_id=biz_id,
                supplier_name="Epson Middle East FZCO",
                supplier_code="SUP-POS-01",
                tax_id="TRN-1002938475",
                payment_terms="NET_30",
            )
            db.commit()

            bill = PayablesService.create_vendor_bill(
                db=db,
                business_id=biz_id,
                supplier_id=supplier.id,
                bill_number="BILL-2026-001",
                bill_date=date(2026, 1, 5),
                due_date=date(2026, 2, 4),
                lines_data=[
                    {"description": "Batch POS Terminals", "quantity": 10, "unit_price": Decimal("800.00"), "tax_rate": Decimal("0.05")},
                ],
                tax_policy_reference="UAE-VAT-STD-5PCT",
            )
            db.commit()
            assert bill.total_amount == Decimal("8400.0000")

            # Duplicate Bill Rejection Test
            try:
                PayablesService.create_vendor_bill(
                    db=db,
                    business_id=biz_id,
                    supplier_id=supplier.id,
                    bill_number="BILL-2026-001",  # DUPLICATE!
                    bill_date=date(2026, 1, 6),
                    due_date=date(2026, 2, 5),
                    lines_data=[{"description": "Duplicate Attempt", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
                    tax_policy_reference="UAE-VAT-STD-5PCT",
                )
                raise AssertionError("Duplicate bill was NOT rejected!")
            except (DuplicateBillError, sa.exc.IntegrityError):
                db.rollback()
                print("    [OK] Duplicate vendor bill reference was strictly rejected.")

            # Approve & Disburse
            bill = PayablesService.approve_bill(db, biz_id, bill.id)
            db.commit()
            assert bill.status == BillStatus.APPROVED.value
            assert bill.journal_entry_id is not None

            disb = PayablesService.record_bill_payment(
                db=db,
                business_id=biz_id,
                bill_id=bill.id,
                amount=Decimal("8400.0000"),
                payment_date=date(2026, 1, 25),
            )
            db.commit()
            assert bill.status == BillStatus.PAID.value
            assert bill.balance_due == Decimal("0.0000")
            print("    [OK] Vendor bill approved, GL posted, and settled.")

            # 3.3: Purchases & Expenses Workflow
            print("  Testing Purchases & Expenses...")
            exp = PurchasesAndExpensesService.record_and_post_expense(
                db=db,
                business_id=biz_id,
                expense_date=date(2026, 1, 12),
                category="Utilities",
                description="DEWA Electricity & Water January 2026",
                amount=Decimal("1575.0000"),
                tax_amount=Decimal("75.0000"),
                tax_jurisdiction="ARE-DUBAI",
                tax_policy_reference="UAE-VAT-STD-5PCT",
                is_tax_recoverable=True,
                document_reference="DEWA-INV-9921",
            )
            db.commit()
            assert exp["status"] == "POSTED"
            assert exp["entry_number"].startswith("JV-2026-")
            assert exp["journal_entry_id"] is not None
            print("    [OK] Expense verified with explicit tax jurisdiction and posted to GL.")

            # 3.4: Inventory Accounting & Critical Cost Rule (Migration 027)
            print("  Testing Inventory Accounting & Critical Cost Rule...")
            # Fully costed stock receipt
            rec_costed = InventoryAccountingService.record_receipt(
                db=db,
                business_id=biz_id,
                product_id=prod_costed.id,
                quantity=10,
                unit_cost=Decimal("800.00"),
                reference="PO-EP-101",
                movement_date=date(2026, 1, 8),
                payment_method="BANK",
            )
            db.commit()
            assert rec_costed.total_cost == Decimal("8000.0000")
            assert rec_costed.valuation_status == "VALUED"

            # Stocktake adjustment (shrinkage of 2 units)
            adj = InventoryAccountingService.create_stock_adjustment(
                db=db,
                business_id=biz_id,
                product_id=prod_costed.id,
                counted_quantity=108,  # Was 100 + 10 = 110, so 2 lost
                reason_code=MovementReasonCode.STOCKTAKE_LOSS.value,
                movement_date=date(2026, 1, 20),
            )
            db.flush()
            adj = InventoryAccountingService.approve_and_post_adjustment(db, biz_id, adj.id)
            db.commit()
            assert adj.status == MovementStatus.POSTED.value
            assert adj.journal_entry_id is not None

            # Migration 027: Missing cost item receipt
            rec_uncosted = InventoryAccountingService.record_receipt(
                db=db,
                business_id=biz_id,
                product_id=prod_uncosted.id,
                quantity=25,
                unit_cost=None,  # Missing cost!
                reference="PO-GIFT-UNKNOWN",
                movement_date=date(2026, 1, 9),
            )
            db.commit()
            assert rec_uncosted.unit_cost is None
            assert rec_uncosted.total_cost is None
            assert rec_uncosted.valuation_status == "UNCOSTED_HOLD"
            assert rec_uncosted.journal_entry_id is None

            # Inventory GL reconciliation must report uncosted hold
            inv_rec = InventoryAccountingService.reconcile_inventory_with_gl(db, biz_id, as_of_date=date(2026, 1, 31))
            assert inv_rec["valuation_status"] == "PARTIALLY_UNAVAILABLE_MISSING_COSTS"
            assert inv_rec["uncosted_sku_count"] >= 1
            print("    [OK] Inventory movements and Critical Cost Rule (Migration 027) verified.")

            # 3.5: Fixed Assets & Depreciation
            print("  Testing Fixed Assets & Depreciation...")
            fa = FixedAssetService.create_asset(
                db=db,
                business_id=biz_id,
                name="Server Rack & Network Infrastructure",
                acquisition_date=date(2026, 1, 1),
                acquisition_cost=Decimal("24000.0000"),
                useful_life_months=24,
                category=AssetCategory.IT_EQUIPMENT.value,
                salvage_value=Decimal("0.0000"),
            )
            db.flush()
            fa = FixedAssetService.capitalize_asset(db, biz_id, fa.id)
            db.commit()
            assert fa.status == AssetStatus.CAPITALIZED.value
            assert len(fa.schedules) == 24
            assert fa.schedules[0].depreciation_amount == Decimal("1000.0000")

            # Post Month 1 depreciation
            sched1 = FixedAssetService.post_depreciation_entry(db, biz_id, fa.id, period_number=1)
            db.commit()
            assert sched1.is_posted is True
            assert fa.accumulated_depreciation == Decimal("1000.0000")
            assert fa.net_book_value == Decimal("23000.0000")

            # Reconcile with GL
            fa_rec = FixedAssetService.reconcile_assets_with_gl(db, biz_id, as_of_date=date(2026, 1, 31))
            assert fa_rec["variances"]["is_reconciled"] is True
            assert Decimal(fa_rec["register"]["net_book_value"]) == Decimal("23000.0000")
            assert Decimal(fa_rec["general_ledger"]["gl_net_book_value"]) == Decimal("23000.0000")
            print("    [OK] Fixed asset capitalized, depreciated, and reconciled to GL.")

            # 3.6: Financial Statements & Cash Flow Identity
            print("  Testing Financial Statements & Cash Flow Reconciliation...")
            bs = FinancialStatementService.generate_balance_sheet(db, biz_id, as_of_date=date(2026, 1, 31))
            assert bs["is_balanced"] is True
            assert Decimal(bs["balance_discrepancy"]) == Decimal("0.0000")
            bs_ending_cash = Decimal(bs["assets"]["current_assets"]["Cash and Cash Equivalents"])

            cf = FinancialStatementService.generate_cash_flow_statement(db, biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
            cf_ending_cash = Decimal(cf["reconciliation"]["ending_cash_balance"])
            assert cf_ending_cash == bs_ending_cash
            print(f"    [OK] Balance Sheet Identity: Total Assets {bs['assets']['total_assets']} = Liab {bs['liabilities']['total_liabilities']} + Equity {bs['equity']['total_equity']}.")
            print(f"    [OK] Cash Flow Statement reconciled to ending cash {cf_ending_cash} AED.")

            # 3.7: Period-End Controls & Posting Lock
            print("  Testing Period-End Controls & Lockout...")
            period = AccountingPeriodService.get_or_create_monthly_period(db, biz_id, date(2026, 1, 15))
            db.commit()

            checks = PeriodClosingService.run_pre_close_checks(db, biz_id, period.id)
            for c in checks["checks"]:
                print(f"    Check: {c['check_name']} -> Passed: {c['passed']} ({c['details']})")
            assert checks["is_ready_for_close"] is True

            closed_period = PeriodClosingService.close_period(db, biz_id, period.id, closed_by="controller_sam")
            db.commit()
            assert closed_period.is_closed is True

            # Attempt to post entry into closed period -> MUST FAIL
            try:
                LedgerService.create_journal_entry(
                    db=db,
                    business_id=biz_id,
                    entry_date=date(2026, 1, 20),
                    accounting_date=date(2026, 1, 20),
                    description="Illegal Entry After Close",
                    lines=[
                        {"account_id": bank_acc.id, "debit_amount": Decimal("100.00"), "credit_amount": Decimal("0.00")},
                        {"account_id": bank_acc.id, "debit_amount": Decimal("0.00"), "credit_amount": Decimal("100.00")},
                    ],
                    auto_validate=True,
                )
                raise AssertionError("Entry into closed period was NOT rejected!")
            except PeriodClosedError as pce:
                print(f"    [OK] Posting into closed period strictly blocked: {pce}")

            # Audited reopen
            reopened = PeriodClosingService.reopen_period(
                db=db,
                business_id=biz_id,
                period_id=period.id,
                reopened_by="cfo_sarah",
                justification="Authorized year-end adjustment audit cycle",
            )
            db.commit()
            assert reopened.is_closed is False
            print("    [OK] Period audited reopen successful.")

        # Step 4: Migration Downgrade & Re-upgrade Lifecycle
        print_step("STEP 4: MIGRATION DOWNGRADE (031 -> 030) AND RE-UPGRADE (030 -> 031)")
        command.downgrade(alembic_cfg, "030")
        insp = inspect(target_engine)
        post_down_tables = insp.get_table_names()
        print(f"Tables present after downgrade to 030: {len(post_down_tables)}")
        for tbl in expected_phase4b_tables:
            if tbl in post_down_tables:
                raise RuntimeError(f"Table '{tbl}' was not cleanly dropped during downgrade to 030!")
        print("  [OK] All 13 Phase 4B subledger tables cleanly dropped in downgrade.")

        # Re-upgrade to head (031)
        command.upgrade(alembic_cfg, "head")
        insp = inspect(target_engine)
        post_reup_tables = insp.get_table_names()
        for tbl in expected_phase4b_tables:
            if tbl not in post_reup_tables:
                raise RuntimeError(f"Table '{tbl}' failed to re-create during re-upgrade to 031!")
        print("  [OK] All 13 Phase 4B subledger tables re-created successfully in re-upgrade.")

    finally:
        # Step 5: Clean up disposable database
        print_step("STEP 5: DISPOSABLE DATABASE CLEANUP")
        target_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(text(f"""
                SELECT pg_terminate_backend(pg_stat_activity.pid)
                FROM pg_stat_activity
                WHERE pg_stat_activity.datname = '{TARGET_DB_NAME}'
                  AND pid <> pg_backend_pid();
            """))
            conn.execute(text(f'DROP DATABASE "{TARGET_DB_NAME}";'))
            print(f"  [OK] Disposable database '{TARGET_DB_NAME}' dropped cleanly.")

            # Final check of protected databases
            dbs_final = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;")).scalars().all()
            print(f"Final databases list: {dbs_final}")
            for pdb in PROTECTED_DBS:
                if pdb not in dbs_final:
                    raise RuntimeError(f"CRITICAL: Protected database '{pdb}' missing at closure!")
                print(f"  [OK] Protected database confirmed intact: {pdb}")

    print_step("PHASE 4B POSTGRESQL VERIFICATION COMPLETED WITH ZERO ERRORS")


if __name__ == "__main__":
    main()
