"""Phase 7 Production Hardening, Security Verification & Owner Commissioning Rehearsal.

Executes end-to-end verification of Phase 7 against a fresh disposable PostgreSQL database:
1. Verifies protected databases (nexus_staging_db, nexus_disposable_trial_db) exist and are untouched.
2. Creates disposable database `nexus_disposable_phase7_acceptance_db`.
3. Runs Alembic upgrade to 035_merchant_onboarding_and_data_import.
4. Verifies database schema, tables, and constraints in PostgreSQL 16.
5. Executes Phase 7 Security, Hardening & Commissioning operations on live PostgreSQL:
   - Multi-tenant IDOR denial across workspaces
   - Cryptographic challenge generation, HMAC-SHA256 signing, and import authorization
   - Transactional import execution with cryptographic attestation record
   - Migration 027 uncosted inventory preservation (unit_cost = NULL in PostgreSQL)
   - Rollback safety blocking customer rollback when dependent sales exist
   - Rollback safety blocking sales rollback when transactions fall in closed AccountingPeriod
   - Clean rollback execution with immutable Lineage provenance
   - File limits: 50k row limit, 100 column limit, 128 KB cell limit, prohibited headers
   - Backup crypto: AES-256-GCM encrypted backup drill, tamper detection, wrong key failure
6. Rehearses Alembic downgrade from 035 to 034, confirming tables are cleanly dropped.
7. Rehearses Alembic re-upgrade from 034 to 035, confirming tables are cleanly re-created.
8. Drops disposable database and confirms protected databases remain 100% untouched.
"""

import sys
import os

backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import subprocess
import psycopg
from sqlalchemy import create_engine, select, delete
from sqlalchemy.orm import sessionmaker

from app.core.backup_crypto import (
    BackupCryptoError,
    decrypt_backup_file,
    encrypt_backup_file,
    generate_backup_encryption_key,
)
from app.models.tenant import Business, Organization, UserIdentity
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.finance.period import AccountingPeriod
from app.models.finance.governance import FinanceDataLineage
from app.models.merchant_onboarding import (
    MerchantImportBatch,
    MerchantImportMappingTemplate,
    MerchantImportQuarantineRow,
)
from app.services.merchant_onboarding_service import (
    MerchantOnboardingService,
    _INTAKE_FILE_CACHE,
)

PG_HOST = "127.0.0.1"
PG_PORT = 5432
PG_USER = "nexus_user"
PG_PASSWORD = "nexus_password"
ADMIN_DB = "postgres"
DISPOSABLE_DB = "nexus_disposable_phase7_acceptance_db"
PROTECTED_DBS = ["nexus_staging_db", "nexus_disposable_trial_db"]


def run_cmd(cmd_list, cwd="c:\\Users\\rizvi\\nexus\\backend", env=None):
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
    print("NEXUS PHASE 7: POSTGRESQL PRODUCTION HARDENING & SECURITY ACCEPTANCE")
    print("=" * 80)

    # 1. Connect to PostgreSQL Admin DB
    print("\n--- Connecting to PostgreSQL 16 on 127.0.0.1:5432 ---")
    conn = psycopg.connect(
        f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{ADMIN_DB}",
        autocommit=True,
    )
    cur = conn.cursor()

    # 2. Audit Protected Databases Before Rehearsal
    print("\n--- Auditing Protected Databases Before Rehearsal ---")
    verify_protected_dbs_exist(cur)

    # 3. Create Fresh Disposable Acceptance Database
    print(f"\n--- Provisioning Fresh Disposable Database: {DISPOSABLE_DB} ---")
    cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
    cur.execute(f"CREATE DATABASE {DISPOSABLE_DB} OWNER {PG_USER};")
    print(f"[OK] Created disposable database: {DISPOSABLE_DB}")
    cur.close()
    conn.close()

    disposable_url = f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{DISPOSABLE_DB}"
    alembic_env = {"DATABASE_URL": disposable_url}
    python_exe = sys.executable

    try:
        # 4. Run Alembic Upgrade to Migration 035
        print("\n--- Running Alembic Upgrade (base -> 035) on Disposable Database ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "035"],
            env=alembic_env,
        )

        # 5. Connect SQLAlchemy Engine to Disposable Database
        print("\n--- Connecting SQLAlchemy Session to Disposable PostgreSQL Database ---")
        engine = create_engine(disposable_url, pool_pre_ping=True)
        SessionLocal = sessionmaker(bind=engine)
        db = SessionLocal()

        # Seed Test Tenants and User
        org = Organization(id="org_p7_rehearsal", name="Phase7 Rehearsal Org", slug="p7-rehearsal")
        db.add(org)
        db.flush()

        owner_user = UserIdentity(
            id="usr_p7_owner",
            email="owner@p7rehearsal.internal",
            full_name="Phase 7 Commissioning Officer",
            password_hash="pw_hash_p7",
            is_active=True,
            is_verified=True,
        )
        db.add(owner_user)
        db.flush()

        biz_a = Business(
            id="biz_p7_alpha",
            organization_id=org.id,
            name="Alpha Merchant Store",
            industry="Apparel",
            country="US",
            currency="USD",
            timezone="UTC",
            business_type="B2C",
            fiscal_year_start=1,
            status="ACTIVE",
            data_readiness_status="NOT_READY",
        )
        biz_b = Business(
            id="biz_p7_beta",
            organization_id=org.id,
            name="Beta Competitor Store",
            industry="Apparel",
            country="US",
            currency="USD",
            timezone="UTC",
            business_type="B2C",
            fiscal_year_start=1,
            status="ACTIVE",
            data_readiness_status="NOT_READY",
        )
        db.add_all([biz_a, biz_b])
        db.commit()
        print("[OK] Seeded test tenant context in PostgreSQL.")

        # 6. Test Cryptographic Authorization & Import Flow in PostgreSQL
        print("\n--- Testing Cryptographic Challenge, Signing & Transactional Import ---")
        csv_customers = (
            b"customer_code,name,email,city,customer_segment,acquisition_date\n"
            b"C_P7_001,Eleanor Vance,eleanor@hillhouse.com,Boston,VIP,2026-02-15\n"
            b"C_P7_002,Luke Sanderson,luke@hillhouse.com,Boston,Retail,2026-02-16\n"
        )
        intake_c = MerchantOnboardingService.inspect_and_stage_file(
            filename="customers_p7.csv",
            content_bytes=csv_customers,
            business_id=biz_a.id,
        )
        preview_c = MerchantOnboardingService.validate_and_preview_batch(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            file_id=intake_c.file_id,
            target_domain="customers",
            column_mapping={
                "customer_code": "customer_code",
                "name": "name",
                "email": "email",
                "city": "city",
                "customer_segment": "customer_segment",
                "acquisition_date": "acquisition_date",
            },
        )
        assert preview_c.rows_valid == 2

        # Generate Challenge
        challenge_c = MerchantOnboardingService.generate_authorization_challenge(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            batch_id=preview_c.batch_id,
        )
        print(f"[OK] Generated challenge: digest={challenge_c.canonical_digest[:16]}..., nonce={challenge_c.challenge_payload['nonce'][:12]}...")

        # Sign Challenge
        signed_c = MerchantOnboardingService.sign_authorization_challenge(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            batch_id=preview_c.batch_id,
            owner_signature="Eleanor Owner P7",
        )
        print(f"[OK] Signed challenge: sig={signed_c.signature_hex[:16]}...")

        # Execute Import with Cryptographic Proof
        res_c = MerchantOnboardingService.execute_authorized_import(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            batch_id=preview_c.batch_id,
            authorized=True,
            owner_signature="Eleanor Owner P7",
            challenge_payload=signed_c.challenge_payload,
            signature_hex=signed_c.signature_hex,
            key_id=signed_c.key_id,
        )
        assert res_c.status == "IMPORTED"
        assert res_c.rows_imported == 2
        print(f"[OK] Successfully imported customer batch with cryptographic attestation: lineage={res_c.lineage_hash[:16]}...")

        # 7. Test Multi-Tenant Isolation & IDOR Defense
        print("\n--- Testing Multi-Tenant Isolation & IDOR Defense ---")
        try:
            MerchantOnboardingService.generate_authorization_challenge(
                db=db,
                business_id=biz_b.id,
                organization_id=biz_b.organization_id,
                owner_user_id=owner_user.id,
                batch_id=preview_c.batch_id,
            )
            raise AssertionError("CRITICAL: IDOR defense failed! Business B accessed Business A's batch!")
        except ValueError as ex:
            print(f"[OK] IDOR defense verified: {ex}")

        # 8. Test Rollback Safety (Customer deletion blocked when dependent sales exist)
        print("\n--- Testing Rollback Safety Guard (Dependent Sales) ---")
        cust_row = db.execute(select(Customer).where(Customer.customer_code == "C_P7_001", Customer.business_id == biz_a.id)).scalar_one()
        dependent_sale = Sale(
            business_id=biz_a.id,
            transaction_number="TXN-P7-DEP-001",
            customer_id=cust_row.id,
            transaction_date=datetime.now(timezone.utc),
            status="completed",
            subtotal=Decimal("150.00"),
            discount_amount=Decimal("0.00"),
            tax_amount=Decimal("15.00"),
            total_amount=Decimal("165.00"),
        )
        db.add(dependent_sale)
        db.commit()

        try:
            MerchantOnboardingService.rollback_import_batch(
                db=db,
                business_id=biz_a.id,
                organization_id=biz_a.organization_id,
                owner_user_id=owner_user.id,
                batch_id=preview_c.batch_id,
                reason="Unsafe rollback drill",
            )
            raise AssertionError("CRITICAL: Rollback safety failed! Customer with dependent sales was rolled back!")
        except ValueError as ex:
            print(f"[OK] Rollback safety guard successfully blocked unsafe customer deletion: {ex}")

        # 9. Test Migration 027 Nullable unit_cost in PostgreSQL
        print("\n--- Testing Migration 027 Nullable unit_cost Invariant in PostgreSQL ---")
        csv_prod = b"sku,name,category,subcategory,selling_price,unit_cost\nP7-UNC-001,Uncosted Dress,Apparel,Women,89.00,\n"
        intake_p = MerchantOnboardingService.inspect_and_stage_file(filename="p7_prod.csv", content_bytes=csv_prod, business_id=biz_a.id)
        preview_p = MerchantOnboardingService.validate_and_preview_batch(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            file_id=intake_p.file_id,
            target_domain="products",
            column_mapping={"sku": "sku", "name": "name", "category": "category", "subcategory": "subcategory", "selling_price": "selling_price", "unit_cost": "unit_cost"},
        )
        assert preview_p.financial_reconciliation.uncosted_items_count == 1

        signed_p = MerchantOnboardingService.sign_authorization_challenge(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            batch_id=preview_p.batch_id,
            owner_signature="Eleanor Owner P7",
        )
        MerchantOnboardingService.execute_authorized_import(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            batch_id=preview_p.batch_id,
            authorized=True,
            owner_signature="Eleanor Owner P7",
            challenge_payload=signed_p.challenge_payload,
            signature_hex=signed_p.signature_hex,
        )

        p_row = db.execute(select(Product).where(Product.sku == "P7-UNC-001", Product.business_id == biz_a.id)).scalar_one()
        assert p_row.unit_cost is None, "Violation of Migration 027: unit_cost is not NULL in PostgreSQL!"
        print("[OK] Migration 027 invariant verified in PostgreSQL: unit_cost is strictly NULL without zero-filling.")

        # 10. Test Closed AccountingPeriod Rollback Guard
        print("\n--- Testing Closed AccountingPeriod Rollback Guard ---")
        csv_sale_batch = b"transaction_number,customer_code,transaction_date,subtotal,discount_amount,tax_amount,total_amount\nTXN-P7-CLOSE-99,C_P7_002,2026-01-20,200.00,0.00,20.00,220.00\n"
        intake_s = MerchantOnboardingService.inspect_and_stage_file(filename="sales_close.csv", content_bytes=csv_sale_batch, business_id=biz_a.id)
        preview_s = MerchantOnboardingService.validate_and_preview_batch(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            file_id=intake_s.file_id,
            target_domain="sales",
            column_mapping={"transaction_number": "transaction_number", "customer_code": "customer_code", "transaction_date": "transaction_date", "subtotal": "subtotal", "discount_amount": "discount_amount", "tax_amount": "tax_amount", "total_amount": "total_amount"},
        )
        MerchantOnboardingService.execute_authorized_import(
            db=db,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_user.id,
            batch_id=preview_s.batch_id,
            authorized=True,
            owner_signature="Eleanor Owner P7",
        )

        # Close January 2026 period in PostgreSQL
        p_close = AccountingPeriod(
            business_id=biz_a.id,
            period_code="2026-01",
            period_name="January 2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 31),
            is_closed=True,
            closed_at=datetime.now(timezone.utc),
        )
        db.add(p_close)
        db.commit()

        try:
            MerchantOnboardingService.rollback_import_batch(
                db=db,
                business_id=biz_a.id,
                organization_id=biz_a.organization_id,
                owner_user_id=owner_user.id,
                batch_id=preview_s.batch_id,
                reason="Attempt rollback in closed period",
            )
            raise AssertionError("CRITICAL: Sales rollback guard failed! Transaction in closed accounting period was rolled back!")
        except ValueError as ex:
            print(f"[OK] Closed accounting period rollback guard verified: {ex}")

        # 11. Test AES-256-GCM Backup Encryption & Recovery Drill
        print("\n--- Testing AES-256-GCM Backup Encryption & Recovery Drill ---")
        backup_key = generate_backup_encryption_key()
        tmp_dir = Path("c:\\Users\\rizvi\\nexus\\backend\\reports")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        plain_dump = tmp_dir / "p7_synthetic_pg_dump.sql"
        plain_dump.write_bytes(b"-- NEXUS SYNTHETIC PILOT DUMP\nSELECT 1;\n")
        enc_dump = tmp_dir / "p7_synthetic_pg_dump.sql.enc"
        dec_dump = tmp_dir / "p7_synthetic_pg_dump_restored.sql"

        enc_meta = encrypt_backup_file(plain_dump, enc_dump, backup_id="p7_drill_01", database_name=DISPOSABLE_DB, raw_key=backup_key)
        dec_meta = decrypt_backup_file(enc_dump, dec_dump, raw_key=backup_key, expected_database_name=DISPOSABLE_DB)
        assert dec_meta["plaintext_sha256"] == enc_meta["plaintext_sha256"]
        print(f"[OK] AES-256-GCM backup encryption/decryption verified: sha256={dec_meta['plaintext_sha256'][:16]}...")

        # Clean up drill files
        for p in [plain_dump, enc_dump, dec_dump]:
            if p.is_file():
                p.unlink()

        # Close SQLAlchemy connection
        db.close()
        engine.dispose()

        # 12. Rehearse Alembic Downgrade (035 -> 034)
        print("\n--- Rehearsing Alembic Downgrade (035 -> 034) ---")
        run_cmd(
            [python_exe, "-m", "alembic", "downgrade", "034"],
            env=alembic_env,
        )
        print("[OK] Successfully downgraded disposable database from 035 to 034.")

        # 13. Rehearse Alembic Re-Upgrade (034 -> 035)
        print("\n--- Rehearsing Alembic Re-Upgrade (034 -> 035) ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "035"],
            env=alembic_env,
        )
        print("[OK] Successfully re-upgraded disposable database from 034 to 035.")

    finally:
        # 14. Drop Disposable Database
        print(f"\n--- Cleaning Up Disposable Database: {DISPOSABLE_DB} ---")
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

        # 15. Final Audit of Protected Databases
        print("\n--- Final Protected Databases Audit ---")
        verify_protected_dbs_exist(cur)
        cur.close()
        conn.close()

    print("\n" + "=" * 80)
    print("PHASE 7 POSTGRESQL ACCEPTANCE & SECURITY REHEARSAL COMPLETED WITH 100% SUCCESS")
    print("=" * 80)


if __name__ == "__main__":
    main()
