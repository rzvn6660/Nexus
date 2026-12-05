"""NEXUS Phase 4A — Posted Journal INSERT Protection Verification Script.

Tests the five critical immutability conditions against a fresh disposable PostgreSQL database:
1. Insert a new line into an existing POSTED journal entry -> REJECTED
2. Insert a new line into an existing REVERSED journal entry -> REJECTED
3. Insert lines into a DRAFT journal entry, then validate and post normally -> SUCCEEDS
4. Legitimate multi-line journal creation within one transaction -> SUCCEEDS
5. Failed insert leaves no partial changes (transaction atomicity) -> VERIFIED
6. Parent journal reference reassignment (moving line into a posted entry) -> REJECTED
7. Header provenance tampering (dates, currency, source) on posted entry -> REJECTED
"""

import os
import sys
from decimal import Decimal
from typing import Dict, Any

import sqlalchemy as sa
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import IntegrityError, DBAPIError

from alembic.config import Config
from alembic import command


PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
PG_PORT = os.getenv("POSTGRES_PORT", "5432")
PG_USER = os.getenv("POSTGRES_USER", "nexus_user")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "nexus_password")

ADMIN_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/postgres"
TARGET_DB_NAME = "nexus_disposable_immutability_gate_db"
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
    print_step("STARTING PHASE 4A POSTED JOURNAL IMMUTABILITY VERIFICATION")
    print(f"PostgreSQL Endpoint: {PG_HOST}:{PG_PORT}")
    print(f"Target Disposable DB: {TARGET_DB_NAME}")

    admin_engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")

    # 1. Clean disposable DB and confirm protected databases
    with admin_engine.connect() as conn:
        res = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;"))
        existing_dbs = [row[0] for row in res.fetchall()]
        print(f"Existing Databases: {existing_dbs}")

        for p_db in PROTECTED_DBS:
            if p_db in existing_dbs:
                print(f"  [PRESERVED] Protected database '{p_db}' confirmed safe.")

        if TARGET_DB_NAME in existing_dbs:
            conn.execute(text(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{TARGET_DB_NAME}' AND pid <> pg_backend_pid();"))
            conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))

        conn.execute(text(f"CREATE DATABASE {TARGET_DB_NAME} OWNER {PG_USER};"))
        print(f"  Created fresh disposable database: '{TARGET_DB_NAME}'")

    alembic_cfg = get_alembic_config(TARGET_URL)
    target_engine = create_engine(TARGET_URL)
    biz_id = "biz-immutability-test"

    try:
        # 2. Run Alembic upgrade up to revision 030
        print_step("APPLYING ALEMBIC MIGRATION CHAIN UP TO 030")
        command.upgrade(alembic_cfg, "030_finance_posted_journal_insert_protection")
        print("✓ All migrations up to 030 applied successfully.")

        # Seed minimal Chart of Accounts & Period
        with target_engine.connect() as conn:
            with conn.begin():
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_accounts (
                            id, business_id, account_code, account_name, account_type, account_subtype,
                            normal_balance, is_active, is_system, is_monetary, currency, created_at, updated_at
                        ) VALUES 
                        ('acc-1010', :b, '1010', 'Cash on Hand', 'ASSET', 'CURRENT_ASSET', 'DEBIT', true, true, true, 'AED', now(), now()),
                        ('acc-4010', :b, '4010', 'Sales Revenue', 'REVENUE', 'OPERATING_REVENUE', 'CREDIT', true, true, true, 'AED', now(), now()),
                        ('acc-5010', :b, '5010', 'Cost of Goods Sold', 'EXPENSE', 'COST_OF_SALES', 'DEBIT', true, true, true, 'AED', now(), now());
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_accounting_periods (
                            id, business_id, period_code, period_name, start_date, end_date, is_closed, created_at, updated_at
                        ) VALUES
                        ('period-2026-01', :b, '2026-01', 'Jan 2026', '2026-01-01', '2026-01-31', false, now(), now());
                        """
                    ),
                    {"b": biz_id},
                )
        print("✓ Minimal Chart of Accounts and Fiscal Period seeded.")

        # ======================================================================
        # TEST 1: INSERT A NEW LINE INTO AN EXISTING POSTED JOURNAL ENTRY
        # ======================================================================
        print_step("TEST 1: INSERT NEW LINE INTO EXISTING POSTED ENTRY")
        
        # Create a valid POSTED entry with 2 lines first
        with target_engine.connect() as conn:
            with conn.begin():
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_entries (
                            id, business_id, entry_number, entry_date, accounting_date,
                            status, currency, source_type, description,
                            total_debit, total_credit, created_at, updated_at
                        ) VALUES (
                            'jv-posted-01', :b, 'JV-POSTED-001', '2026-01-10', '2026-01-10',
                            'DRAFT', 'AED', 'MANUAL', 'Valid Entry for Posted Insert Test',
                            100.0000, 100.0000, now(), now()
                        )
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_lines (
                            id, journal_entry_id, business_id, account_id, line_number,
                            debit_amount, credit_amount, description, created_at, updated_at
                        ) VALUES 
                        ('l-post-1', 'jv-posted-01', :b, 'acc-1010', 1, 100.0000, 0.0000, 'Dr Cash', now(), now()),
                        ('l-post-2', 'jv-posted-01', :b, 'acc-4010', 2, 0.0000, 100.0000, 'Cr Revenue', now(), now())
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(text("UPDATE finance_journal_entries SET status = 'POSTED' WHERE id = 'jv-posted-01';"))
        print("✓ Baseline POSTED journal entry 'JV-POSTED-001' created.")

        # Attempt direct SQL INSERT into this POSTED entry
        print("Attempting direct SQL INSERT into POSTED entry 'jv-posted-01'...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text(
                            """
                            INSERT INTO finance_journal_lines (
                                id, journal_entry_id, business_id, account_id, line_number,
                                debit_amount, credit_amount, description, created_at, updated_at
                            ) VALUES (
                                'l-illegal-insert', 'jv-posted-01', :b, 'acc-5010', 3,
                                50.0000, 0.0000, 'Illegal Insert Line', now(), now()
                            );
                            """
                        ),
                        {"b": biz_id},
                    )
            raise AssertionError("CRITICAL FAILURE: PostgreSQL permitted inserting line into POSTED journal entry!")
        except (IntegrityError, DBAPIError) as e:
            print(f"✓ REJECTED by PostgreSQL Trigger: {e.orig}")
            assert "Cannot insert line into a POSTED journal entry" in str(e.orig)

        # ======================================================================
        # TEST 2: INSERT A NEW LINE INTO AN EXISTING REVERSED JOURNAL ENTRY
        # ======================================================================
        print_step("TEST 2: INSERT NEW LINE INTO EXISTING REVERSED ENTRY")

        # Create a REVERSED entry
        with target_engine.connect() as conn:
            with conn.begin():
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_entries (
                            id, business_id, entry_number, entry_date, accounting_date,
                            status, currency, source_type, description,
                            total_debit, total_credit, created_at, updated_at
                        ) VALUES (
                            'jv-reversed-01', :b, 'JV-REVERSED-001', '2026-01-11', '2026-01-11',
                            'DRAFT', 'AED', 'REVERSAL', 'Reversed Journal Voucher',
                            200.0000, 200.0000, now(), now()
                        )
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_lines (
                            id, journal_entry_id, business_id, account_id, line_number,
                            debit_amount, credit_amount, description, created_at, updated_at
                        ) VALUES 
                        ('l-rev-1', 'jv-reversed-01', :b, 'acc-4010', 1, 200.0000, 0.0000, 'Dr Revenue', now(), now()),
                        ('l-rev-2', 'jv-reversed-01', :b, 'acc-1010', 2, 0.0000, 200.0000, 'Cr Cash', now(), now())
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(text("UPDATE finance_journal_entries SET status = 'REVERSED' WHERE id = 'jv-reversed-01';"))
        print("✓ Baseline REVERSED journal entry 'JV-REVERSED-001' created.")

        # Attempt direct SQL INSERT into this REVERSED entry
        print("Attempting direct SQL INSERT into REVERSED entry 'jv-reversed-01'...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text(
                            """
                            INSERT INTO finance_journal_lines (
                                id, journal_entry_id, business_id, account_id, line_number,
                                debit_amount, credit_amount, description, created_at, updated_at
                            ) VALUES (
                                'l-rev-illegal', 'jv-reversed-01', :b, 'acc-5010', 3,
                                50.0000, 0.0000, 'Illegal Insert Line into Reversed', now(), now()
                            );
                            """
                        ),
                        {"b": biz_id},
                    )
            raise AssertionError("CRITICAL FAILURE: PostgreSQL permitted inserting line into REVERSED journal entry!")
        except (IntegrityError, DBAPIError) as e:
            print(f"✓ REJECTED by PostgreSQL Trigger: {e.orig}")
            assert "Cannot insert line into a REVERSED journal entry" in str(e.orig)

        # ======================================================================
        # TEST 3: INSERT LINES INTO DRAFT ENTRY, THEN VALIDATE AND POST
        # ======================================================================
        print_step("TEST 3: INSERT INTO DRAFT ENTRY, THEN POST NORMALLY")

        with target_engine.connect() as conn:
            with conn.begin():
                # Step 1: Create Draft
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_entries (
                            id, business_id, entry_number, entry_date, accounting_date,
                            status, currency, source_type, description,
                            total_debit, total_credit, created_at, updated_at
                        ) VALUES (
                            'jv-draft-lifecycle', :b, 'JV-DRAFT-001', '2026-01-12', '2026-01-12',
                            'DRAFT', 'AED', 'MANUAL', 'Lifecycle Draft Voucher',
                            0.0000, 0.0000, now(), now()
                        );
                        """
                    ),
                    {"b": biz_id},
                )
                # Step 2: Insert Lines while in DRAFT
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_lines (
                            id, journal_entry_id, business_id, account_id, line_number,
                            debit_amount, credit_amount, description, created_at, updated_at
                        ) VALUES 
                        ('l-drf-1', 'jv-draft-lifecycle', :b, 'acc-1010', 1, 350.0000, 0.0000, 'Dr Cash', now(), now()),
                        ('l-drf-2', 'jv-draft-lifecycle', :b, 'acc-4010', 2, 0.0000, 350.0000, 'Cr Sales', now(), now());
                        """
                    ),
                    {"b": biz_id},
                )
                # Step 3: Transition to POSTED
                conn.execute(
                    text(
                        """
                        UPDATE finance_journal_entries 
                        SET status = 'POSTED', total_debit = 350.0000, total_credit = 350.0000 
                        WHERE id = 'jv-draft-lifecycle';
                        """
                    )
                )
        print("✓ Draft lifecycle workflow SUCCEEDED: lines inserted in DRAFT, then posted cleanly.")

        # ======================================================================
        # TEST 4: LEGITIMATE MULTI-LINE JOURNAL CREATION WITHIN ONE TRANSACTION
        # ======================================================================
        print_step("TEST 4: MULTI-LINE JOURNAL CREATION WITHIN ONE TRANSACTION")

        with target_engine.connect() as conn:
            with conn.begin():
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_entries (
                            id, business_id, entry_number, entry_date, accounting_date,
                            status, currency, source_type, description,
                            total_debit, total_credit, created_at, updated_at
                        ) VALUES (
                            'jv-multiline-tx', :b, 'JV-TX-001', '2026-01-15', '2026-01-15',
                            'DRAFT', 'AED', 'MANUAL', 'Single Transaction Multi-line',
                            0.0000, 0.0000, now(), now()
                        );
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_lines (
                            id, journal_entry_id, business_id, account_id, line_number,
                            debit_amount, credit_amount, description, created_at, updated_at
                        ) VALUES 
                        ('l-tx-1', 'jv-multiline-tx', :b, 'acc-1010', 1, 500.0000, 0.0000, 'Dr Cash', now(), now()),
                        ('l-tx-2', 'jv-multiline-tx', :b, 'acc-5010', 2, 100.0000, 0.0000, 'Dr COGS', now(), now()),
                        ('l-tx-3', 'jv-multiline-tx', :b, 'acc-4010', 3, 0.0000, 600.0000, 'Cr Revenue', now(), now());
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(
                    text(
                        """
                        UPDATE finance_journal_entries 
                        SET status = 'POSTED', total_debit = 600.0000, total_credit = 600.0000 
                        WHERE id = 'jv-multiline-tx';
                        """
                    )
                )
        print("✓ Single-transaction 3-line balanced journal creation SUCCEEDED and committed.")

        # ======================================================================
        # TEST 5: FAILED INSERT LEAVES NO PARTIAL CHANGES (ATOMICITY)
        # ======================================================================
        print_step("TEST 5: FAILED INSERT LEAVES NO PARTIAL CHANGES (ATOMICITY)")

        # Record count of lines before failed transaction
        with target_engine.connect() as conn:
            pre_count = conn.execute(
                text("SELECT count(*) FROM finance_journal_lines WHERE journal_entry_id = 'jv-posted-01';")
            ).scalar()
            assert pre_count == 2

        # Execute transaction attempting valid line on draft + illegal line on posted
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    # Line into draft (valid)
                    conn.execute(
                        text(
                            """
                            INSERT INTO finance_journal_entries (
                                id, business_id, entry_number, entry_date, accounting_date,
                                status, currency, source_type, description, total_debit, total_credit, created_at, updated_at
                            ) VALUES ('jv-temp-draft', :b, 'JV-TEMP', '2026-01-20', '2026-01-20', 'DRAFT', 'AED', 'MANUAL', 'Temp', 0, 0, now(), now())
                            """
                        ),
                        {"b": biz_id},
                    )
                    conn.execute(
                        text(
                            """
                            INSERT INTO finance_journal_lines (
                                id, journal_entry_id, business_id, account_id, line_number,
                                debit_amount, credit_amount, description, created_at, updated_at
                            ) VALUES ('l-tmp-1', 'jv-temp-draft', :b, 'acc-1010', 1, 50, 0, 'Dr', now(), now())
                            """
                        ),
                        {"b": biz_id},
                    )
                    # Line into posted (illegal -> triggers exception)
                    conn.execute(
                        text(
                            """
                            INSERT INTO finance_journal_lines (
                                id, journal_entry_id, business_id, account_id, line_number,
                                debit_amount, credit_amount, description, created_at, updated_at
                            ) VALUES ('l-fail-insert', 'jv-posted-01', :b, 'acc-5010', 3, 50, 0, 'Fail', now(), now());
                            """
                        ),
                        {"b": biz_id},
                    )
        except (IntegrityError, DBAPIError):
            pass

        # Verify post-condition: transaction rolled back atomically
        with target_engine.connect() as conn:
            post_count = conn.execute(
                text("SELECT count(*) FROM finance_journal_lines WHERE journal_entry_id = 'jv-posted-01';")
            ).scalar()
            assert post_count == pre_count == 2
            temp_exists = conn.execute(
                text("SELECT count(*) FROM finance_journal_entries WHERE id = 'jv-temp-draft';")
            ).scalar()
            assert temp_exists == 0
        print("✓ Atomicity VERIFIED: Failed insert rolled back entire transaction; zero orphaned records.")

        # ======================================================================
        # TEST 6: LINE PARENT REFERENCE TAMPERING REJECTION
        # ======================================================================
        print_step("TEST 6: LINE PARENT REFERENCE TAMPERING REJECTION")

        # Attempt to move line from DRAFT into POSTED entry
        with target_engine.connect() as conn:
            with conn.begin():
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_entries (
                            id, business_id, entry_number, entry_date, accounting_date,
                            status, currency, source_type, description, total_debit, total_credit, created_at, updated_at
                        ) VALUES ('jv-reassign-draft', :b, 'JV-REASSIGN', '2026-01-22', '2026-01-22', 'DRAFT', 'AED', 'MANUAL', 'Reassign Test', 0, 0, now(), now())
                        """
                    ),
                    {"b": biz_id},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_lines (
                            id, journal_entry_id, business_id, account_id, line_number,
                            debit_amount, credit_amount, description, created_at, updated_at
                        ) VALUES ('l-reassign-target', 'jv-reassign-draft', :b, 'acc-1010', 1, 99.0000, 0.0000, 'Draft Line', now(), now())
                        """
                    ),
                    {"b": biz_id},
                )

        print("Attempting to reassign draft line parent into POSTED entry 'jv-posted-01'...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("UPDATE finance_journal_lines SET journal_entry_id = 'jv-posted-01' WHERE id = 'l-reassign-target';")
                    )
            raise AssertionError("CRITICAL FAILURE: PostgreSQL allowed transferring line into POSTED entry!")
        except (IntegrityError, DBAPIError) as e:
            print(f"✓ REJECTED by PostgreSQL Trigger: {e.orig}")
            assert "Cannot transfer line into a POSTED journal entry" in str(e.orig)

        # ======================================================================
        # TEST 7: HEADER PROVENANCE TAMPERING REJECTION
        # ======================================================================
        print_step("TEST 7: HEADER PROVENANCE TAMPERING REJECTION")

        print("Attempting to modify accounting_date of POSTED entry...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("UPDATE finance_journal_entries SET accounting_date = '2025-01-01' WHERE id = 'jv-posted-01';")
                    )
            raise AssertionError("CRITICAL FAILURE: PostgreSQL allowed modifying accounting_date of POSTED entry!")
        except (IntegrityError, DBAPIError) as e:
            print(f"✓ REJECTED by PostgreSQL Trigger: {e.orig}")
            assert "Cannot alter dates or currency" in str(e.orig)

        print("Attempting to modify source_id provenance of POSTED entry...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("UPDATE finance_journal_entries SET source_id = 'tampered_source' WHERE id = 'jv-posted-01';")
                    )
            raise AssertionError("CRITICAL FAILURE: PostgreSQL allowed modifying source_id of POSTED entry!")
        except (IntegrityError, DBAPIError) as e:
            print(f"✓ REJECTED by PostgreSQL Trigger: {e.orig}")
            assert "Cannot alter source provenance" in str(e.orig)

        # ======================================================================
        # TEST 8: DOWNGRADE SAFETY
        # ======================================================================
        print_step("TEST 8: DOWNGRADE SAFETY TO 029")
        command.downgrade(alembic_cfg, "029_finance_ledger_db_integrity_triggers")
        print("✓ Downgrade 030 -> 029 succeeded cleanly.")
        command.upgrade(alembic_cfg, "030_finance_posted_journal_insert_protection")
        print("✓ Re-upgrade 029 -> 030 succeeded cleanly.")

    finally:
        target_engine.dispose()
        # Drop disposable DB
        with admin_engine.connect() as conn:
            print(f"\nDropping disposable database '{TARGET_DB_NAME}'...")
            conn.execute(text(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{TARGET_DB_NAME}' AND pid <> pg_backend_pid();"))
            conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))
            print(f"✓ Disposable database '{TARGET_DB_NAME}' dropped.")

            # Re-verify protected databases
            res = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;"))
            final_dbs = [row[0] for row in res.fetchall()]
            for p_db in PROTECTED_DBS:
                if p_db in existing_dbs:
                    assert p_db in final_dbs, f"Protected database '{p_db}' missing!"
                    print(f"✓ Confirmed protected database preserved: '{p_db}'")

        admin_engine.dispose()

    print_step("POSTED JOURNAL IMMUTABILITY CLOSURE: ALL CHECKS PASSED (CLEARED)")


if __name__ == "__main__":
    main()
