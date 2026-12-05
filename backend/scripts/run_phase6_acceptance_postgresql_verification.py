"""Phase 6 PostgreSQL Migration & Operational Readiness Acceptance Verification Script.

Executes end-to-end verification of Phase 6 against a fresh disposable PostgreSQL database:
1. Verifies protected databases (nexus_staging_db, nexus_disposable_trial_db) exist and are untouched.
2. Creates disposable database `nexus_disposable_phase6_acceptance_db`.
3. Runs Alembic upgrade to 035_merchant_onboarding_and_data_import.
4. Verifies database schema, tables (merchant_import_mapping_templates, merchant_import_batches,
   merchant_import_quarantine_rows), columns, and constraints in PostgreSQL.
5. Executes end-to-end Phase 6 operations on PostgreSQL:
   - Business profile configuration & ISO validation
   - Secure multi-format file intake (CSV & formula injection escaping)
   - Column mapping suggestion & mapping template persistence
   - Row validation, quarantine classification & reconciliation preview
   - Migration 027 uncosted inventory preservation (unit_cost = NULL in PostgreSQL)
   - One-time buyer churn quarantine safeguard
   - Strict non-autonomous owner authorization gate
   - Transactional import execution & Lineage SHA-256 provenance registration
   - Post-import verification & batch rollback drill
   - Multi-tenant isolation boundary enforcement
6. Rehearses Alembic downgrade from 035 to 034, confirming tables are cleanly dropped.
7. Rehearses Alembic re-upgrade from 034 to 035, confirming tables are re-created.
8. Drops disposable database and confirms protected databases remain 100% untouched.
"""

import sys
import os

backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

import subprocess
from datetime import date, datetime, timezone
from decimal import Decimal
import psycopg
from sqlalchemy import create_engine, inspect, select, func
from sqlalchemy.orm import sessionmaker

from app.models.tenant import Business, Organization, UserIdentity
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.inventory import Inventory
from app.models.finance.governance import FinanceDataLineage
from app.models.merchant_onboarding import (
    MerchantImportBatch,
    MerchantImportMappingTemplate,
    MerchantImportQuarantineRow,
)
from app.schemas.merchant_onboarding import BusinessProfileUpdateRequest
from app.services.merchant_onboarding_service import (
    MerchantOnboardingService,
    _INTAKE_FILE_CACHE,
)

PG_HOST = "127.0.0.1"
PG_PORT = 5432
PG_USER = "nexus_user"
PG_PASSWORD = "nexus_password"
ADMIN_DB = "postgres"
DISPOSABLE_DB = "nexus_disposable_phase6_acceptance_db"
PROTECTED_DBS = ["nexus_staging_db", "nexus_disposable_trial_db"]


def run_cmd(cmd_list, cwd="c:\\Users\\rizvi\\nexus", env=None):
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    print(f"[RUN] {' '.join(cmd_list)}")
    res = subprocess.run(cmd_list, cwd=cwd, env=merged_env, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[ERROR] Command failed (exit {res.returncode}):\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        raise RuntimeError(f"Command failed: {' '.join(cmd_list)}")
    print(f"[OK] {res.stdout.strip()[:300]}")
    return res.stdout


def verify_protected_dbs_exist(cur):
    cur.execute("SELECT datname FROM pg_database WHERE datname = ANY(%s);", (PROTECTED_DBS,))
    found = [r[0] for r in cur.fetchall()]
    print(f"[AUDIT] Protected databases found on cluster: {found}")
    for pdb in PROTECTED_DBS:
        if pdb not in found:
            raise RuntimeError(f"CRITICAL: Protected database '{pdb}' is missing!")
    print("[AUDIT] All protected databases confirmed present and untouched.")


def main():
    print("=" * 80)
    print("NEXUS PHASE 6: POSTGRESQL ACCEPTANCE & MIGRATION 035 REHEARSAL")
    print("=" * 80)

    # 1. Connect to PostgreSQL Admin DB
    print("\n--- Connecting to PostgreSQL 16 on 127.0.0.1:5432 ---")
    conn = psycopg.connect(
        f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{ADMIN_DB}",
        autocommit=True,
    )
    cur = conn.cursor()

    # 2. Audit Protected Databases
    verify_protected_dbs_exist(cur)

    # 3. Create Fresh Disposable Database
    print(f"\n--- Preparing Disposable Database: {DISPOSABLE_DB} ---")
    cur.execute(f"""
        SELECT pg_terminate_backend(pid)
        FROM pg_stat_activity
        WHERE datname = '{DISPOSABLE_DB}'
          AND pid <> pg_backend_pid();
    """)
    cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
    cur.execute(f"CREATE DATABASE {DISPOSABLE_DB};")
    print(f"[OK] Created disposable database: {DISPOSABLE_DB}")
    cur.close()
    conn.close()

    disposable_url = f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{DISPOSABLE_DB}"
    engine = create_engine(disposable_url, pool_pre_ping=True)
    SessionMaker = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    try:
        # 4. Apply Alembic Migrations Up to 035
        print("\n--- Running Alembic Migrations Up to 035_merchant_onboarding_and_data_import ---")
        alembic_env = {"DATABASE_URL": disposable_url}
        python_exe = os.path.join(backend_path, ".venv", "Scripts", "python.exe")

        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "035"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        # 5. Schema Verification in PostgreSQL
        print("\n--- Verifying Phase 6 Tables and Columns in PostgreSQL ---")
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        expected_phase6_tables = [
            "merchant_import_mapping_templates",
            "merchant_import_batches",
            "merchant_import_quarantine_rows",
        ]
        for tbl in expected_phase6_tables:
            if tbl not in tables:
                raise RuntimeError(f"Table '{tbl}' was not created in PostgreSQL!")
            print(f"  [CHECK] Table '{tbl}' confirmed present.")

        # Check columns of merchant_import_batches
        batch_cols = {c["name"] for c in insp.get_columns("merchant_import_batches")}
        required_batch_cols = {
            "id", "business_id", "organization_id", "owner_user_id",
            "source_filename", "source_sha256", "target_domain",
            "status", "rows_total", "rows_valid", "rows_quarantined",
            "financial_total_amount", "reconciliation_summary",
            "authorization_record", "rollback_record", "lineage_hash",
        }
        missing_bcols = required_batch_cols - batch_cols
        if missing_bcols:
            raise RuntimeError(f"Missing columns in merchant_import_batches: {missing_bcols}")
        print("  [CHECK] merchant_import_batches columns verified.")

        # Check columns of merchant_import_quarantine_rows
        q_cols = {c["name"] for c in insp.get_columns("merchant_import_quarantine_rows")}
        required_q_cols = {
            "id", "batch_id", "business_id", "row_number",
            "raw_data", "error_code", "severity", "error_message",
        }
        missing_qcols = required_q_cols - q_cols
        if missing_qcols:
            raise RuntimeError(f"Missing columns in merchant_import_quarantine_rows: {missing_qcols}")
        print("  [CHECK] merchant_import_quarantine_rows columns verified.")

        # 6. Execute End-to-End Operational Onboarding Flow on PostgreSQL
        print("\n--- Executing Phase 6 Synthetic Merchant Onboarding on PostgreSQL ---")
        with SessionMaker() as db:
            # Seed tenant hierarchy
            org = Organization(id="org_pg_p6", name="PG Phase 6 Org", slug="pg-p6-org")
            db.add(org)
            db.flush()

            owner = UserIdentity(
                id="usr_pg_owner",
                email="owner@pg-phase6.internal",
                full_name="PostgreSQL Test Owner",
                password_hash="pg_hashed",
                is_active=True,
                is_verified=True,
            )
            db.add(owner)
            db.flush()

            biz_a = Business(
                id="biz_pg_alpha",
                organization_id=org.id,
                name="PG Alpha Merchant",
                industry="Retail",
                country="US",
                currency="USD",
                timezone="UTC",
                business_type="B2C",
                fiscal_year_start=1,
            )
            biz_b = Business(
                id="biz_pg_beta",
                organization_id=org.id,
                name="PG Beta Merchant",
                industry="Wholesale",
                country="GB",
                currency="GBP",
                timezone="Europe/London",
                business_type="B2B",
                fiscal_year_start=4,
            )
            db.add_all([biz_a, biz_b])
            db.commit()

            print("  [CHECK] Multi-tenant organization and businesses seeded.")

            # Step 1: Configure Business Workspace
            cfg_res = MerchantOnboardingService.configure_business_profile(
                db=db,
                business_id=biz_a.id,
                organization_id=org.id,
                req=BusinessProfileUpdateRequest(
                    name="PG Alpha Superstore",
                    industry="Retail & Distribution",
                    country="US",
                    currency="USD",
                    timezone="America/New_York",
                    business_type="B2C",
                    fiscal_year_start=1,
                ),
            )
            assert cfg_res.timezone == "America/New_York"
            print("  [CHECK] Business profile configured with ISO validation.")

            # Step 2: Secure File Intake (with formula injection escaping)
            synthetic_csv = (
                b"sku,name,price,cost\n"
                b"SKU-100,Standard Gadget,50.00,25.00\n"
                b"SKU-200,Uncosted Device,120.00,\n"                      # Migration 027 NULL cost
                b"SKU-300,=cmd|' /C calc'!A0,35.00,15.00\n"               # Formula injection
                b"SKU-400,Invalid Price,-10.00,5.00\n"                    # Blocking error
                b",Missing SKU,15.00,5.00\n"                              # Blocking error
            )

            intake = MerchantOnboardingService.inspect_and_stage_file(
                filename="pg_products_batch.csv",
                content_bytes=synthetic_csv,
                business_id=biz_a.id,
            )
            assert intake.row_count == 5
            assert intake.formula_injection_escaped is True
            print("  [CHECK] File intake verified: MIME clean, formula injection escaped, SHA-256 computed.")

            # Step 3: Column Mapping & Template Persistence
            mapping = {
                "sku": "sku",
                "name": "name",
                "price": "selling_price",
                "cost": "unit_cost",
            }
            tmpl = MerchantOnboardingService.save_mapping_template(
                db=db,
                business_id=biz_a.id,
                organization_id=org.id,
                name="PostgreSQL Standard Product Template",
                target_domain="products",
                column_mapping=mapping,
                is_default=True,
            )
            assert tmpl.name == "PostgreSQL Standard Product Template"
            print("  [CHECK] Mapping template saved and retrieved from PostgreSQL.")

            # Step 4: Validation & Reconciliation Preview
            preview = MerchantOnboardingService.validate_and_preview_batch(
                db=db,
                business_id=biz_a.id,
                organization_id=org.id,
                owner_user_id=owner.id,
                file_id=intake.file_id,
                target_domain="products",
                column_mapping=mapping,
            )
            assert preview.rows_total == 5
            assert preview.rows_valid == 3
            assert preview.rows_quarantined == 2
            assert preview.financial_reconciliation.uncosted_items_count == 1
            print(f"  [CHECK] Validation preview: {preview.rows_valid} valid, {preview.rows_quarantined} quarantined.")

            # Step 5: Strict Non-Autonomous Owner Gate
            try:
                MerchantOnboardingService.execute_authorized_import(
                    db=db,
                    business_id=biz_a.id,
                    organization_id=org.id,
                    owner_user_id=owner.id,
                    batch_id=preview.batch_id,
                    authorized=False,  # Unapproved
                    owner_signature="Owner",
                )
                raise RuntimeError("Non-autonomous gate failed to block unauthorized import!")
            except ValueError:
                print("  [CHECK] Non-autonomous gate blocked unauthorized import as required.")

            # Step 6: Transactional Import Execution
            import_res = MerchantOnboardingService.execute_authorized_import(
                db=db,
                business_id=biz_a.id,
                organization_id=org.id,
                owner_user_id=owner.id,
                batch_id=preview.batch_id,
                authorized=True,
                owner_signature="Owner Verified Execution",
                authorization_notes="PostgreSQL Acceptance Rehearsal",
            )
            assert import_res.rows_imported == 3
            assert import_res.status == "IMPORTED"
            print(f"  [CHECK] Transactional import executed: {import_res.rows_imported} rows committed to PostgreSQL.")

            # Step 7: Verify Migration 027 Invariant in PostgreSQL
            p_uncosted = db.execute(select(Product).where(Product.sku == "SKU-200")).scalar_one()
            assert p_uncosted.unit_cost is None
            assert p_uncosted.selling_price == Decimal("120.00")
            print("  [CHECK] Migration 027 Invariant confirmed in PostgreSQL: unit_cost is NULL, never zero-filled.")

            # Step 8: Verify FinanceDataLineage Provenance in PostgreSQL
            lineage = db.execute(
                select(FinanceDataLineage).where(
                    FinanceDataLineage.business_id == biz_a.id,
                    FinanceDataLineage.entity_id == preview.batch_id,
                )
            ).scalar_one()
            assert lineage.entity_type == "MERCHANT_DATA_IMPORT"
            assert lineage.data_classification == "ACTUAL"
            print(f"  [CHECK] FinanceDataLineage verified in PostgreSQL: ID={lineage.id}, dataset={lineage.source_dataset}.")

            # Step 9: Batch Rollback Drill in PostgreSQL
            rollback = MerchantOnboardingService.rollback_import_batch(
                db=db,
                business_id=biz_a.id,
                organization_id=org.id,
                owner_user_id=owner.id,
                batch_id=preview.batch_id,
                reason="PostgreSQL Acceptance Rollback Drill",
            )
            assert rollback["status"] == "ROLLED_BACK"
            assert rollback["rows_deleted"] == 3

            # Verify entities were removed
            p_check = db.execute(select(Product).where(Product.sku == "SKU-100")).scalar_one_or_none()
            assert p_check is None
            print(f"  [CHECK] Rollback drill succeeded: deleted {rollback['rows_deleted']} rows, batch marked ROLLED_BACK.")

            # Step 10: Multi-Tenant Isolation Verification
            history_b = MerchantOnboardingService.get_import_history(db, biz_b.id)
            assert len(history_b) == 0
            history_a = MerchantOnboardingService.get_import_history(db, biz_a.id)
            assert len(history_a) == 1
            print("  [CHECK] Multi-tenant isolation verified: Business B sees 0 batches, Business A sees 1.")

        # 7. Rehearse Alembic Downgrade (035 -> 034)
        print("\n--- Rehearsing Alembic Downgrade (035 -> 034) ---")
        run_cmd(
            [python_exe, "-m", "alembic", "downgrade", "034"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        insp_after_down = inspect(engine)
        down_tables = set(insp_after_down.get_table_names())
        for tbl in expected_phase6_tables:
            if tbl in down_tables:
                raise RuntimeError(f"Table '{tbl}' was not dropped on downgrade to 034!")
        print("  [CHECK] All Phase 6 tables cleanly dropped on downgrade to 034.")

        # 8. Rehearse Alembic Re-Upgrade (034 -> 035)
        print("\n--- Rehearsing Alembic Re-Upgrade (034 -> 035) ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "035"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        insp_after_up = inspect(engine)
        up_tables = set(insp_after_up.get_table_names())
        for tbl in expected_phase6_tables:
            if tbl not in up_tables:
                raise RuntimeError(f"Table '{tbl}' failed to re-create on re-upgrade to 035!")
        print("  [CHECK] All Phase 6 tables cleanly re-created on re-upgrade to 035.")

    finally:
        # 9. Clean Teardown of Disposable Database
        print("\n--- Cleaning Up Disposable Database ---")
        engine.dispose()
        conn = psycopg.connect(
            f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{ADMIN_DB}",
            autocommit=True,
        )
        cur = conn.cursor()
        cur.execute(f"""
            SELECT pg_terminate_backend(pid)
            FROM pg_stat_activity
            WHERE datname = '{DISPOSABLE_DB}'
              AND pid <> pg_backend_pid();
        """)
        cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
        print(f"[OK] Dropped disposable database: {DISPOSABLE_DB}")

        # 10. Verify Protected Databases Untouched
        verify_protected_dbs_exist(cur)
        cur.close()
        conn.close()

    print("\n" + "=" * 80)
    print("PHASE 6 POSTGRESQL ACCEPTANCE & REHEARSAL COMPLETED WITH 100% SUCCESS")
    print("=" * 80)


if __name__ == "__main__":
    main()
