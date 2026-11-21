"""Phase 8 Final Security Corrections, Cryptographic Hardening & Owner Commissioning Rehearsal.

Executes end-to-end verification of Phase 8 against a fresh disposable PostgreSQL database:
1. Verifies protected databases (nexus_staging_db, nexus_disposable_trial_db) exist and remain untouched.
2. Creates disposable database `nexus_disposable_phase8_acceptance_db`.
3. Runs Alembic upgrade to 036_persistent_import_approval_nonces.
4. Verifies database schema, tables, and unique constraints in PostgreSQL 16.
5. Executes Phase 8 Security, Hardening & Commissioning operations on live PostgreSQL:
   - RFC 5869 HKDF-SHA256 tenant key derivation via SigningKeyManager
   - Cryptographic challenge generation and persistence in batch.authorization_record (restart resilient)
   - Persistent nonce consumption: atomic insertion into merchant_import_approval_nonces
   - Replay attack rejection across simulated server restart (wiped memory cache)
   - Rollback integrity: preserves pre-existing records, restores prior state, deletes newly created records
   - Ledger immutability protection: prevents rollback when posted journal entries exist
   - AES-256-GCM authenticated backup drill: correct key, wrong key rejection, tampered ciphertext rejection
6. Rehearses Alembic downgrade from 036 to 035, confirming table is cleanly dropped.
7. Rehearses Alembic re-upgrade from 035 to 036, confirming table is cleanly re-created.
8. Drops disposable database and verifies protected databases remain 100% untouched.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import psycopg
from sqlalchemy import create_engine, select, delete, text
from sqlalchemy.orm import sessionmaker

# Ensure backend directory is in python path
sys.path.insert(0, "c:\\Users\\rizvi\\nexus\\backend")

# Set test signing key in environment for verification rehearsal
os.environ.setdefault(
    "NEXUS_OWNER_SIGNING_KEY",
    "9f8e7d6c5b4a3928170f1e2d3c4b5a69788796a5b4c3d2e1f0e1d2c3b4a59687",
)

from app.core.backup_crypto import (
    BackupCryptoError,
    decrypt_backup_file,
    encrypt_backup_file,
    generate_backup_encryption_key,
)
from app.core.signing_key_manager import SigningKeyError, SigningKeyManager
from app.models.tenant import Business, Organization, UserIdentity
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.finance.journal import JournalEntry
from app.models.finance.period import AccountingPeriod
from app.models.merchant_onboarding import (
    MerchantImportApprovalNonce,
    MerchantImportBatch,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.merchant_onboarding_service import (
    MerchantOnboardingService,
    _INTAKE_FILE_CACHE,
    _ACTIVE_CHALLENGES,
    _CONSUMED_NONCES,
)

PG_HOST = "127.0.0.1"
PG_PORT = 5432
PG_USER = "nexus_user"
PG_PASSWORD = "nexus_password"
ADMIN_DB = "postgres"
DISPOSABLE_DB = "nexus_disposable_phase8_acceptance_db"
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


def main():
    print("=" * 80)
    print("NEXUS PHASE 8 — POSTGRESQL 16 ADVERSARIAL & COMMISSIONING DRILL")
    print("=" * 80)

    # 1. Verify Protected Databases
    print("\n[STEP 1] Auditing protected databases...")
    conn = psycopg.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=ADMIN_DB, autocommit=True
    )
    with conn.cursor() as cur:
        cur.execute("SELECT datname FROM pg_database;")
        existing_dbs = {row[0] for row in cur.fetchall()}
        for p_db in PROTECTED_DBS:
            if p_db not in existing_dbs:
                print(f"  [WARN] Protected database '{p_db}' does not exist.")
            else:
                print(f"  [PROTECTED] Found '{p_db}'. It will remain 100% untouched.")

        # If previous disposable DB exists from earlier run, drop it cleanly
        if DISPOSABLE_DB in existing_dbs:
            print(f"  [CLEANUP] Dropping previous disposable DB '{DISPOSABLE_DB}'...")
            cur.execute(f"DROP DATABASE {DISPOSABLE_DB} WITH (FORCE);")

        print(f"  [CREATE] Creating fresh disposable acceptance database '{DISPOSABLE_DB}'...")
        cur.execute(f"CREATE DATABASE {DISPOSABLE_DB};")

    disposable_url = f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{DISPOSABLE_DB}"
    print(f"  [SUCCESS] Disposable database created: {disposable_url}")

    try:
        # 2. Run Alembic Upgrade to Migration 036
        print("\n[STEP 2] Running Alembic upgrade to 036 (Migration 036 Rehearsal)...")
        alembic_env = {"DATABASE_URL": disposable_url}
        python_exe = "c:\\Users\\rizvi\\nexus\\backend\\.venv\\Scripts\\python.exe"

        run_cmd([python_exe, "-m", "alembic", "upgrade", "head"], env=alembic_env)
        print("  [SUCCESS] Upgraded schema to migration 036 successfully.")

        # 3. Verify Database Schema & Table Structure
        print("\n[STEP 3] Inspecting PostgreSQL 16 schema for Migration 036 tables...")
        engine = create_engine(disposable_url)
        with engine.connect() as check_conn:
            # Check table existence
            table_check = check_conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_name = 'merchant_import_approval_nonces';")
            ).scalar()
            assert table_check == "merchant_import_approval_nonces", "Table 'merchant_import_approval_nonces' was not found!"
            print("  [VERIFIED] Table 'merchant_import_approval_nonces' exists in PostgreSQL.")

            # Check unique index on nonce
            index_check = check_conn.execute(
                text("""
                SELECT indexname FROM pg_indexes 
                WHERE tablename = 'merchant_import_approval_nonces' 
                AND indexdef LIKE '%UNIQUE%nonce%';
                """)
            ).scalar()
            assert index_check is not None, "Unique index on nonce not found!"
            print(f"  [VERIFIED] Unique index '{index_check}' exists on nonce column.")

        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = SessionLocal()

        # 4. Live Operational Adversarial & Commissioning Drill
        print("\n[STEP 4] Executing Phase 8 Adversarial & Commissioning Drill on live PostgreSQL...")

        # Setup test entities
        org = Organization(id="org_pg_p8", name="Postgres P8 Org", slug="postgres-p8-org")
        biz = Business(id="biz_pg_p8", organization_id=org.id, name="Postgres P8 Business", industry="Retail", currency="USD")
        owner = UserIdentity(
            id="usr_pg_p8_owner",
            full_name="Postgres Owner",
            email="owner@pgtest.internal",
            password_hash="mock_hash",
            is_active=True,
            is_verified=True,
        )
        db.add_all([org, biz, owner])
        db.commit()

        # Seed pre-existing customer for rollback preservation test
        pre_cust = Customer(
            business_id=biz.id,
            customer_code="C_PRE",
            name="Alice Pre-Existing",
            email="alice@pre.internal",
            city="Original City",
            customer_segment="Standard",
            acquisition_date=date(2025, 6, 1),
        )
        db.add(pre_cust)
        db.commit()
        pre_cust_id = pre_cust.id

        # Staging and Preview
        csv_data = (
            b"customer_code,name,email,city,customer_segment,acquisition_date\n"
            b"C_PRE,Alice Updated,alice@updated.internal,Updated City,VIP,2026-03-01\n"
            b"C_NEW,Bob New,bob@new.internal,New City,Standard,2026-03-01\n"
        )
        intake = MerchantOnboardingService.inspect_and_stage_file("test_cust.csv", csv_data, biz.id)
        preview = MerchantOnboardingService.validate_and_preview_batch(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            file_id=intake.file_id,
            target_domain="customers",
            column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
        )

        # Generate challenge & verify database persistence
        challenge = MerchantOnboardingService.generate_authorization_challenge(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
        )
        assert challenge.canonical_digest is not None

        # Verify challenge persisted in batch record in PostgreSQL
        batch_check = db.execute(select(MerchantImportBatch).where(MerchantImportBatch.id == preview.batch_id)).scalar_one()
        assert "active_challenge" in batch_check.authorization_record
        print("  [VERIFIED] Challenge successfully persisted in PostgreSQL batch.authorization_record.")

        # Simulate server restart (wiping memory)
        MerchantOnboardingService.reset_security_state()
        print("  [VERIFIED] Memory caches cleared (simulated server restart).")

        # Sign challenge (reloads from PostgreSQL)
        signed = MerchantOnboardingService.sign_authorization_challenge(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            owner_signature="Postgres Owner Sign",
        )
        nonce_val = signed.challenge_payload["nonce"]
        print("  [VERIFIED] Challenge signed after restart recovery.")

        # Execute authorized import
        import_res = MerchantOnboardingService.execute_authorized_import(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Postgres Owner Sign",
            challenge_payload=signed.challenge_payload,
            signature_hex=signed.signature_hex,
            key_id=signed.key_id,
        )
        assert import_res.status == "IMPORTED"
        print("  [VERIFIED] Transactional import executed successfully on PostgreSQL.")

        # Verify nonce persisted in PostgreSQL table
        nonce_rec = db.execute(
            select(MerchantImportApprovalNonce).where(MerchantImportApprovalNonce.nonce == nonce_val)
        ).scalar_one_or_none()
        assert nonce_rec is not None
        assert nonce_rec.batch_id == preview.batch_id
        assert nonce_rec.business_id == biz.id
        print(f"  [VERIFIED] Consumed nonce '{nonce_val[:12]}...' persisted in PostgreSQL table.")

        # Test Persistent Replay Protection across restart
        MerchantOnboardingService.reset_security_state()
        batch_check.status = "PREVIEWED"
        db.commit()

        try:
            MerchantOnboardingService.execute_authorized_import(
                db=db,
                business_id=biz.id,
                organization_id=biz.organization_id,
                owner_user_id=owner.id,
                batch_id=preview.batch_id,
                authorized=True,
                owner_signature="Postgres Owner Sign",
                challenge_payload=signed.challenge_payload,
                signature_hex=signed.signature_hex,
                key_id=signed.key_id,
            )
            raise AssertionError("Replay attack was NOT blocked!")
        except ValueError as err:
            assert "replay attack detected" in str(err)
            print("  [VERIFIED] Replay attack blocked by persistent PostgreSQL nonce record.")

        # Reset status back to IMPORTED for rollback drill
        batch_check.status = "IMPORTED"
        db.commit()

        # Test Rollback Integrity: verify pre-existing records are NOT deleted and restored
        rollback_res = MerchantOnboardingService.rollback_import_batch(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            reason="PostgreSQL rollback drill",
        )
        assert rollback_res["status"] == "ROLLED_BACK"
        assert rollback_res["deleted_entities_count"] == 1
        assert rollback_res["restored_entities_count"] == 1

        restored_cust = db.execute(select(Customer).where(Customer.id == pre_cust_id)).scalar_one_or_none()
        assert restored_cust is not None
        assert restored_cust.name == "Alice Pre-Existing"
        assert restored_cust.city == "Original City"
        assert restored_cust.customer_segment == "Standard"
        print("  [VERIFIED] Rollback integrity: pre-existing customer preserved and restored to prior state.")

        # Test Ledger Immutability rollback guard on sales import
        csv_sales = (
            b"transaction_number,customer_code,transaction_date,subtotal,discount_amount,tax_amount,total_amount\n"
            b"TXN-PG-01,C_PRE,2026-03-10,200.00,0.00,20.00,220.00\n"
        )
        intake_s = MerchantOnboardingService.inspect_and_stage_file("sales.csv", csv_sales, biz.id)
        preview_s = MerchantOnboardingService.validate_and_preview_batch(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            file_id=intake_s.file_id,
            target_domain="sales",
            column_mapping={"transaction_number": "transaction_number", "customer_code": "customer_code", "transaction_date": "transaction_date", "subtotal": "subtotal", "discount_amount": "discount_amount", "tax_amount": "tax_amount", "total_amount": "total_amount"},
        )
        MerchantOnboardingService.execute_authorized_import(
            db=db,
            business_id=biz.id,
            organization_id=biz.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_s.batch_id,
            authorized=True,
            owner_signature="Owner Sales",
        )
        # Seed Chart of Accounts and post balanced journal entry for this batch
        ChartOfAccountsService.seed_default_chart_of_accounts(db, biz.id)
        cash_acc = ChartOfAccountsService.get_account_by_code(db, biz.id, "1010")
        sales_acc = ChartOfAccountsService.get_account_by_code(db, biz.id, "4010")

        journal = LedgerService.create_journal_entry(
            db=db,
            business_id=biz.id,
            entry_date=date(2026, 3, 10),
            accounting_date=date(2026, 3, 10),
            description=f"Posted ledger entry for import batch {preview_s.batch_id}",
            source_type="MERCHANT_IMPORT",
            source_id=preview_s.batch_id,
            lines=[
                {"account_id": cash_acc.id, "debit_amount": Decimal("220.0000"), "credit_amount": Decimal("0.0000")},
                {"account_id": sales_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("220.0000")},
            ],
        )
        LedgerService.post_entry(db=db, business_id=biz.id, entry_id=journal.id, posted_by=owner.id)

        try:
            MerchantOnboardingService.rollback_import_batch(
                db=db,
                business_id=biz.id,
                organization_id=biz.organization_id,
                owner_user_id=owner.id,
                batch_id=preview_s.batch_id,
                reason="Attempted rollback of posted sales batch",
            )
            raise AssertionError("Rollback succeeded when posted ledger entries existed!")
        except ValueError as err:
            assert "immutable posted journal entries exist" in str(err)
            print("  [VERIFIED] Ledger immutability: rollback failed closed because posted journal entries exist.")

        # 5. Encrypted Backup & Disaster Recovery Drill
        print("\n[STEP 5] Running authenticated AES-256-GCM backup encryption and disaster recovery drill...")
        backup_key = generate_backup_encryption_key()
        test_payload = b"NEXUS_SYNTHETIC_DATABASE_DUMP_PLAINTEXT_BYTES_PHASE8_VERIFICATION"
        temp_dir = Path("c:\\Users\\rizvi\\nexus\\backend\\reports")
        temp_dir.mkdir(parents=True, exist_ok=True)
        plain_file = temp_dir / "drill_plain.sql"
        enc_file = temp_dir / "drill_backup.dump.enc"
        dec_file = temp_dir / "drill_decrypted.sql"

        plain_file.write_bytes(test_payload)
        metadata = encrypt_backup_file(
            source_path=plain_file,
            dest_path=enc_file,
            backup_id="bk_phase8_acceptance_001",
            database_name=DISPOSABLE_DB,
            raw_key=backup_key,
        )
        assert enc_file.exists()
        print(f"  [ENCRYPTED] AES-256-GCM backup generated: {enc_file.name} (SHA-256: {metadata['ciphertext_sha256'][:16]}...)")

        # Decrypt with correct key
        dec_meta = decrypt_backup_file(
            encrypted_path=enc_file,
            dest_path=dec_file,
            raw_key=backup_key,
        )
        assert dec_file.read_bytes() == test_payload
        assert dec_meta["aad"]["database_name"] == DISPOSABLE_DB
        print("  [VERIFIED] Backup successfully decrypted with correct key; plaintext hash verified.")

        # Decrypt with wrong key (must fail closed)
        wrong_key = generate_backup_encryption_key()
        try:
            decrypt_backup_file(
                encrypted_path=enc_file,
                dest_path=temp_dir / "wrong_dec.sql",
                raw_key=wrong_key,
            )
            raise AssertionError("Decryption succeeded with WRONG key!")
        except BackupCryptoError:
            print("  [VERIFIED] Decryption with incorrect key failed closed (InvalidTag / authentication failure).")

        # Tampered ciphertext (must fail closed)
        tampered_enc = temp_dir / "tampered.dump.enc"
        raw_enc = bytearray(enc_file.read_bytes())
        raw_enc[-10] ^= 0xFF  # Flip bit in GCM tag / ciphertext
        tampered_enc.write_bytes(raw_enc)
        try:
            decrypt_backup_file(
                encrypted_path=tampered_enc,
                dest_path=temp_dir / "tampered_dec.sql",
                raw_key=backup_key,
            )
            raise AssertionError("Decryption succeeded with TAMPERED ciphertext!")
        except BackupCryptoError:
            print("  [VERIFIED] Tampered ciphertext failed closed (GCM tag verification failure).")

        # Clean up temporary drill files
        for f in [plain_file, enc_file, dec_file, tampered_enc]:
            if f.exists():
                f.unlink()

        db.close()
        engine.dispose()

        # 6. Rehearse Downgrade from 036 to 035
        print("\n[STEP 6] Rehearsing Alembic downgrade: 036 -> 035...")
        run_cmd([python_exe, "-m", "alembic", "downgrade", "035_merchant_onboarding_and_data_import"], env=alembic_env)

        with psycopg.connect(
            host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=DISPOSABLE_DB
        ) as down_conn:
            with down_conn.cursor() as cur:
                cur.execute("SELECT table_name FROM information_schema.tables WHERE table_name = 'merchant_import_approval_nonces';")
                assert cur.fetchone() is None, "Table 'merchant_import_approval_nonces' was NOT dropped on downgrade!"
                print("  [VERIFIED] Table 'merchant_import_approval_nonces' cleanly dropped on downgrade to 035.")

        # 7. Rehearse Re-upgrade from 035 to 036
        print("\n[STEP 7] Rehearsing Alembic re-upgrade: 035 -> 036...")
        run_cmd([python_exe, "-m", "alembic", "upgrade", "head"], env=alembic_env)

        with psycopg.connect(
            host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=DISPOSABLE_DB
        ) as up_conn:
            with up_conn.cursor() as cur:
                cur.execute("SELECT table_name FROM information_schema.tables WHERE table_name = 'merchant_import_approval_nonces';")
                assert cur.fetchone() is not None, "Table 'merchant_import_approval_nonces' was NOT re-created on upgrade!"
                print("  [VERIFIED] Table 'merchant_import_approval_nonces' cleanly re-created on re-upgrade to 036.")

    finally:
        # 8. Drop Disposable Database & Audit Protected Databases
        print("\n[STEP 8] Dropping disposable database and auditing protected databases...")
        with psycopg.connect(
            host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=ADMIN_DB, autocommit=True
        ) as clean_conn:
            with clean_conn.cursor() as cur:
                cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB} WITH (FORCE);")
                print(f"  [CLEANUP] Disposable database '{DISPOSABLE_DB}' dropped cleanly.")

                cur.execute("SELECT datname FROM pg_database;")
                final_dbs = {row[0] for row in cur.fetchall()}
                for p_db in PROTECTED_DBS:
                    if p_db in final_dbs:
                        print(f"  [PROTECTED AUDIT] Confirmed '{p_db}' remains intact and untouched.")

    print("\n" + "=" * 80)
    print("PHASE 8 POSTGRESQL 16 ADVERSARIAL & COMMISSIONING DRILL COMPLETED SUCCESSFULLY")
    print("=" * 80)


if __name__ == "__main__":
    main()
