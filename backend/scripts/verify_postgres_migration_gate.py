"""NEXUS Phase 4A — Real PostgreSQL Verification Gate Script.

Executes the three targeted verification gates against a live PostgreSQL 16 container:
1. Check One: Database-Level Journal Balancing & Immutability (Direct SQL Bypass)
2. Check Two: Concurrent Posting, Idempotency, and Transaction Atomicity
3. Check Three: Real PostgreSQL Migration Testing (027 -> 028 -> Downgrade -> Re-upgrade -> 029)
"""

import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Any

import sqlalchemy as sa
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import IntegrityError, DBAPIError

from alembic.config import Config
from alembic import command


PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
PG_PORT = os.getenv("POSTGRES_PORT", "5432")
PG_USER = os.getenv("POSTGRES_USER", "nexus_user")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "nexus_password")

ADMIN_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/postgres"
TARGET_DB_NAME = "nexus_disposable_finance_gate_db"
TARGET_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{TARGET_DB_NAME}"

# Existing databases that must be strictly preserved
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
    print_step("STARTING PHASE 4A POSTGRESQL VERIFICATION GATE")
    print(f"PostgreSQL Endpoint: {PG_HOST}:{PG_PORT}")
    print(f"Target Disposable DB: {TARGET_DB_NAME}")

    admin_engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")

    # 1. Inspect existing databases and verify preservation boundaries
    with admin_engine.connect() as conn:
        res = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;"))
        existing_dbs = [row[0] for row in res.fetchall()]
        print(f"Existing Databases in PostgreSQL: {existing_dbs}")

        for p_db in PROTECTED_DBS:
            if p_db in existing_dbs:
                print(f"  [PRESERVED] Found protected database: '{p_db}'")
            else:
                print(f"  [NOTE] Protected database '{p_db}' not present on this host.")

        # Clean disposable database if it exists
        if TARGET_DB_NAME in existing_dbs:
            print(f"  Dropping previous disposable database '{TARGET_DB_NAME}'...")
            conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))

        print(f"  Creating fresh disposable database '{TARGET_DB_NAME}'...")
        conn.execute(text(f"CREATE DATABASE {TARGET_DB_NAME} OWNER {PG_USER};"))

    alembic_cfg = get_alembic_config(TARGET_URL)
    target_engine = create_engine(TARGET_URL)

    try:
        # ======================================================================
        # CHECK THREE: REAL POSTGRESQL MIGRATION TESTING
        # ======================================================================
        print_step("CHECK THREE: MIGRATION 027 TO 028 UPGRADE, DOWNGRADE & RE-UPGRADE")

        # Step 3.1: Upgrade up to 027_product_unit_cost_nullable
        print("\n1. Applying Alembic migrations up to revision 027_product_unit_cost_nullable...")
        command.upgrade(alembic_cfg, "027_product_unit_cost_nullable")
        print("   ✓ Migration 027 applied successfully.")

        # Verify product unit_cost nullability in migration 027
        with target_engine.connect() as conn:
            res = conn.execute(
                text(
                    """
                    SELECT is_nullable 
                    FROM information_schema.columns 
                    WHERE table_name = 'products' AND column_name = 'unit_cost';
                    """
                )
            ).scalar_one_or_none()
            assert res == "YES", f"Expected products.unit_cost is_nullable == 'YES', got '{res}'"
            print("   ✓ Migration 027 Verified: 'products.unit_cost' is strictly NULLABLE.")

        # Step 3.2: Upgrade to 028_finance_core_ledger
        print("\n2. Applying Alembic migration 028_finance_core_ledger...")
        command.upgrade(alembic_cfg, "028_finance_core_ledger")
        print("   ✓ Migration 028 upgraded successfully.")

        # Verify all five finance tables exist
        inspector = inspect(target_engine)
        tables = inspector.get_table_names()
        expected_finance_tables = [
            "finance_accounts",
            "finance_accounting_periods",
            "finance_journal_entries",
            "finance_journal_lines",
            "finance_audit_events",
        ]
        for t in expected_finance_tables:
            assert t in tables, f"Expected table '{t}' was not created by migration 028!"
            print(f"   ✓ Verified Table Exists: {t}")

        # Verify constraints on 028 tables
        for t in expected_finance_tables:
            pk = inspector.get_pk_constraint(t)
            uqs = inspector.get_unique_constraints(t)
            fks = inspector.get_foreign_keys(t)
            print(f"     - {t}: PK={pk['constrained_columns']}, Unique={[u['name'] for u in uqs]}, FKs={[fk['referred_table'] for fk in fks]}")

        # Step 3.3: Downgrade from 028 back to 027
        print("\n3. Testing migration downgrade from 028 back to 027_product_unit_cost_nullable...")
        command.downgrade(alembic_cfg, "027_product_unit_cost_nullable")
        print("   ✓ Downgrade to 027 executed successfully.")

        inspector = inspect(target_engine)
        post_down_tables = inspector.get_table_names()
        for t in expected_finance_tables:
            assert t not in post_down_tables, f"Table '{t}' was not dropped during downgrade!"
        print("   ✓ All 5 finance tables dropped cleanly in reverse dependency order.")

        # Confirm unit_cost remains nullable after downgrade
        with target_engine.connect() as conn:
            res = conn.execute(
                text("SELECT is_nullable FROM information_schema.columns WHERE table_name = 'products' AND column_name = 'unit_cost';")
            ).scalar_one_or_none()
            assert res == "YES"
            print("   ✓ Post-downgrade check: 'products.unit_cost' remains NULLABLE.")

        # Step 3.4: Re-upgrade to 028_finance_core_ledger
        print("\n4. Testing re-upgrade to 028_finance_core_ledger...")
        command.upgrade(alembic_cfg, "028_finance_core_ledger")
        print("   ✓ Re-upgrade to 028 completed successfully.")

        inspector = inspect(target_engine)
        reup_tables = inspector.get_table_names()
        for t in expected_finance_tables:
            assert t in reup_tables, f"Table '{t}' missing after re-upgrade!"
        print("   ✓ All 5 finance tables verified after re-upgrade.")

        # Step 3.5: Upgrade to 029_finance_ledger_db_integrity_triggers
        print("\n5. Applying migration 029_finance_ledger_db_integrity_triggers...")
        command.upgrade(alembic_cfg, "029_finance_ledger_db_integrity_triggers")
        print("   ✓ Migration 029 upgraded successfully.")

        # Verify triggers and functions in PostgreSQL catalogs
        with target_engine.connect() as conn:
            # Check constraint
            chk = conn.execute(
                text("SELECT conname FROM pg_constraint WHERE conname = 'chk_journal_posted_balance_equality';")
            ).scalar_one_or_none()
            assert chk == "chk_journal_posted_balance_equality", "Constraint 'chk_journal_posted_balance_equality' not found!"
            print(f"   ✓ Verified Constraint: {chk}")

            # Unique index
            idx = conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE indexname = 'uq_finance_journal_source';")
            ).scalar_one_or_none()
            assert idx == "uq_finance_journal_source", "Index 'uq_finance_journal_source' not found!"
            print(f"   ✓ Verified Partial Unique Index: {idx}")

            # Triggers
            trgs = conn.execute(
                text("SELECT tgname FROM pg_trigger WHERE tgname IN ('trg_verify_journal_posted_balance', 'trg_prevent_posted_line_mutation', 'trg_prevent_posted_entry_tampering') ORDER BY tgname;")
            ).scalars().all()
            print(f"   ✓ Verified Database Triggers: {trgs}")
            assert len(trgs) == 3, f"Expected 3 triggers, found {len(trgs)}"

        # ======================================================================
        # CHECK ONE: DATABASE-LEVEL JOURNAL BALANCING & DIRECT SQL BYPASS
        # ======================================================================
        print_step("CHECK ONE: DATABASE-LEVEL DIRECT SQL BYPASS ATTEMPTS")

        SessionLocal = sessionmaker(bind=target_engine)
        biz_id = "biz-pg-test-01"

        # Seed minimal COA and Period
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
                        ('acc-4010', :b, '4010', 'Sales Revenue', 'REVENUE', 'OPERATING_REVENUE', 'CREDIT', true, true, true, 'AED', now(), now());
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

        # 1. Direct SQL Bypass: Unbalanced Header
        print("\n1. Testing Direct SQL: Insert unbalanced POSTED journal header...")
        try:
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
                                'jv-unbal-header', :b, 'JV-TEST-UNBAL', '2026-01-15', '2026-01-15',
                                'POSTED', 'AED', 'MANUAL', 'Direct SQL Unbalanced Header',
                                100.0000, 50.0000, now(), now()
                            );
                            """
                        ),
                        {"b": biz_id},
                    )
            raise AssertionError("FAILED: PostgreSQL allowed unbalanced POSTED header!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED by PostgreSQL Check Constraint: {e.orig}")

        # 2. Direct SQL Bypass: POSTED journal with 0 lines
        print("\n2. Testing Direct SQL: Insert POSTED journal with ZERO lines...")
        try:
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
                                'jv-zero-lines', :b, 'JV-TEST-ZERO-LINES', '2026-01-15', '2026-01-15',
                                'POSTED', 'AED', 'MANUAL', 'Direct SQL Zero Lines',
                                100.0000, 100.0000, now(), now()
                            );
                            """
                        ),
                        {"b": biz_id},
                    )
            raise AssertionError("FAILED: PostgreSQL allowed POSTED entry with zero lines!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED at COMMIT by Deferred Constraint Trigger: {e.orig}")

        # 3. Direct SQL Bypass: POSTED journal with UNBALANCED lines
        print("\n3. Testing Direct SQL: Insert POSTED journal with unbalanced lines (Dr=100, Cr=80)...")
        try:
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
                                'jv-unbal-lines', :b, 'JV-TEST-UNBAL-LINES', '2026-01-15', '2026-01-15',
                                'POSTED', 'AED', 'MANUAL', 'Direct SQL Unbalanced Lines',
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
                            ('l-unbal-1', 'jv-unbal-lines', :b, 'acc-1010', 1, 100.0000, 0.0000, 'Dr Cash', now(), now()),
                            ('l-unbal-2', 'jv-unbal-lines', :b, 'acc-4010', 2, 0.0000, 80.0000, 'Cr Revenue', now(), now())
                            """
                        ),
                        {"b": biz_id},
                    )
            raise AssertionError("FAILED: PostgreSQL allowed POSTED entry with unbalanced lines!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED at COMMIT by Deferred Constraint Trigger: {e.orig}")

        # 4. Direct SQL: Insert VALID BALANCED multi-line journal
        print("\n4. Testing Direct SQL: Insert valid balanced multi-line POSTED journal...")
        with target_engine.connect() as conn:
            with conn.begin():
                conn.execute(
                    text(
                        """
                        INSERT INTO finance_journal_entries (
                            id, business_id, entry_number, entry_date, accounting_date,
                            status, currency, source_type, source_id, description,
                            total_debit, total_credit, created_at, updated_at
                        ) VALUES (
                            'jv-valid-01', :b, 'JV-TEST-VALID-01', '2026-01-15', '2026-01-15',
                            'POSTED', 'AED', 'MANUAL', 'manual_001', 'Direct SQL Valid Journal',
                            150.0000, 150.0000, now(), now()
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
                        ('l-val-1', 'jv-valid-01', :b, 'acc-1010', 1, 150.0000, 0.0000, 'Dr Cash', now(), now()),
                        ('l-val-2', 'jv-valid-01', :b, 'acc-4010', 2, 0.0000, 150.0000, 'Cr Revenue', now(), now())
                        """
                    ),
                    {"b": biz_id},
                )
        print("   ✓ Valid balanced multi-line POSTED journal accepted and committed.")

        # 5. Direct SQL Bypass: Modify lines of a POSTED journal
        print("\n5. Testing Direct SQL: Modify lines of a POSTED journal entry...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("UPDATE finance_journal_lines SET debit_amount = 999.0000 WHERE id = 'l-val-1';")
                    )
            raise AssertionError("FAILED: PostgreSQL allowed modifying lines of a POSTED journal!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED by PostgreSQL Trigger trg_prevent_posted_line_mutation: {e.orig}")

        # 6. Direct SQL Bypass: Delete lines of a POSTED journal
        print("\n6. Testing Direct SQL: Delete lines of a POSTED journal entry...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("DELETE FROM finance_journal_lines WHERE id = 'l-val-2';")
                    )
            raise AssertionError("FAILED: PostgreSQL allowed deleting lines of a POSTED journal!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED by PostgreSQL Trigger trg_prevent_posted_line_mutation: {e.orig}")

        # 7. Direct SQL Bypass: Revert status from POSTED to DRAFT
        print("\n7. Testing Direct SQL: Revert status of POSTED entry back to DRAFT...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("UPDATE finance_journal_entries SET status = 'DRAFT' WHERE id = 'jv-valid-01';")
                    )
            raise AssertionError("FAILED: PostgreSQL allowed reverting status of POSTED journal to DRAFT!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED by PostgreSQL Trigger trg_prevent_posted_entry_tampering: {e.orig}")

        # 8. Direct SQL Bypass: Delete a POSTED journal entry
        print("\n8. Testing Direct SQL: Delete a POSTED journal entry...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text("DELETE FROM finance_journal_entries WHERE id = 'jv-valid-01';")
                    )
            raise AssertionError("FAILED: PostgreSQL allowed deleting a POSTED journal entry!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED by PostgreSQL Trigger trg_prevent_posted_entry_tampering: {e.orig}")

        # ======================================================================
        # CHECK TWO: CONCURRENT POSTING, IDEMPOTENCY & TRANSACTION ATOMICITY
        # ======================================================================
        print_step("CHECK TWO: CONCURRENT POSTING, IDEMPOTENCY & TRANSACTION ATOMICITY")

        # 1. Uniqueness Constraint on Source ID
        print("\n1. Testing duplicate source_id rejection via uq_finance_journal_source...")
        try:
            with target_engine.connect() as conn:
                with conn.begin():
                    conn.execute(
                        text(
                            """
                            INSERT INTO finance_journal_entries (
                                id, business_id, entry_number, entry_date, accounting_date,
                                status, currency, source_type, source_id, description,
                                total_debit, total_credit, created_at, updated_at
                            ) VALUES (
                                'jv-dup-source', :b, 'JV-DUP-SOURCE-02', '2026-01-15', '2026-01-15',
                                'DRAFT', 'AED', 'MANUAL', 'manual_001', 'Duplicate Source Collision',
                                0.0000, 0.0000, now(), now()
                            );
                            """
                        ),
                        {"b": biz_id},
                    )
            raise AssertionError("FAILED: PostgreSQL allowed duplicate source_id for same business & source_type!")
        except (IntegrityError, DBAPIError) as e:
            print(f"   ✓ REJECTED by Partial Unique Index uq_finance_journal_source: {e.orig}")

        # 2. Multi-threaded Concurrent Posting
        print("\n2. Executing 10 simultaneous concurrent posting requests for the same source transaction...")
        sale_source_id = "pos_sale_concurrent_999"
        num_threads = 10
        results = []

        def worker_post_task(thread_idx: int) -> Dict[str, Any]:
            worker_engine = create_engine(TARGET_URL)
            try:
                with worker_engine.connect() as conn:
                    # Check if already posted
                    existing = conn.execute(
                        text("SELECT id, status, entry_number FROM finance_journal_entries WHERE business_id = :b AND source_id = :s;"),
                        {"b": biz_id, "s": sale_source_id},
                    ).mappings().first()
                    conn.rollback()

                    if existing and existing["status"] == "POSTED":
                        return {"thread": thread_idx, "status": "ALREADY_POSTED", "id": existing["id"]}

                    # Attempt to post
                    try:
                        with conn.begin():
                            entry_id = f"jv-conc-{thread_idx}"
                            entry_num = f"JV-CONC-{thread_idx:03d}"
                            conn.execute(
                                text(
                                    """
                                    INSERT INTO finance_journal_entries (
                                        id, business_id, entry_number, entry_date, accounting_date,
                                        status, currency, source_type, source_id, description,
                                        total_debit, total_credit, created_at, updated_at
                                    ) VALUES (
                                        :id, :b, :num, '2026-01-20', '2026-01-20',
                                        'POSTED', 'AED', 'POS_SALE', :s, 'Concurrent Sale Posting',
                                        300.0000, 300.0000, now(), now()
                                    )
                                    """
                                ),
                                {
                                    "id": entry_id,
                                    "b": biz_id,
                                    "num": entry_num,
                                    "s": sale_source_id,
                                },
                            )
                            conn.execute(
                                text(
                                    """
                                    INSERT INTO finance_journal_lines (
                                        id, journal_entry_id, business_id, account_id, line_number,
                                        debit_amount, credit_amount, description, created_at, updated_at
                                    ) VALUES
                                    (:l1, :id, :b, 'acc-1010', 1, 300.0000, 0.0000, 'Dr Cash', now(), now()),
                                    (:l2, :id, :b, 'acc-4010', 2, 0.0000, 300.0000, 'Cr Sales', now(), now())
                                    """
                                ),
                                {
                                    "id": entry_id,
                                    "b": biz_id,
                                    "l1": f"line-conc-1-{thread_idx}",
                                    "l2": f"line-conc-2-{thread_idx}",
                                },
                            )
                        return {"thread": thread_idx, "status": "POSTED", "id": entry_id}
                    except (IntegrityError, DBAPIError):
                        conn.rollback()
                        # Caught unique constraint collision on uq_finance_journal_source
                        existing = conn.execute(
                            text("SELECT id, status, entry_number FROM finance_journal_entries WHERE business_id = :b AND source_id = :s;"),
                            {"b": biz_id, "s": sale_source_id},
                        ).mappings().first()
                        conn.rollback()
                        return {"thread": thread_idx, "status": "ALREADY_POSTED", "id": existing["id"] if existing else None}
            finally:
                worker_engine.dispose()

        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(worker_post_task, i) for i in range(num_threads)]
            for fut in as_completed(futures):
                results.append(fut.result())

        posted_count = sum(1 for r in results if r["status"] == "POSTED")
        already_posted_count = sum(1 for r in results if r["status"] == "ALREADY_POSTED")
        print(f"   Worker Results: {posted_count} POSTED, {already_posted_count} ALREADY_POSTED out of {num_threads} concurrent threads.")
        assert posted_count == 1, f"Expected strictly 1 thread to post, but {posted_count} posted!"
        assert already_posted_count == num_threads - 1

        # Check total entries in PostgreSQL for sale_source_id
        with target_engine.connect() as conn:
            actual_count = conn.execute(
                text("SELECT count(*) FROM finance_journal_entries WHERE business_id = :b AND source_id = :s;"),
                {"b": biz_id, "s": sale_source_id},
            ).scalar()
            assert actual_count == 1, f"Expected strictly 1 database record, found {actual_count}!"
            print("   ✓ Exactly ONE posted journal entry created. Zero duplicates.")

            # Check ledger debit and credit totals
            totals = conn.execute(
                text(
                    """
                    SELECT sum(debit_amount) as total_dr, sum(credit_amount) as total_cr 
                    FROM finance_journal_lines WHERE business_id = :b;
                    """
                ),
                {"b": biz_id},
            ).mappings().one()
            assert totals["total_dr"] == totals["total_cr"], "Ledger balances corrupted by concurrent workers!"
            print(f"   ✓ Ledger Integrity Preserved: Total Dr ({totals['total_dr']}) == Total Cr ({totals['total_cr']})")

        # ======================================================================
        # CLEANUP & BOUNDARY CONFIRMATION
        # ======================================================================
        print_step("DOWNGRADE CYCLE & PROTECTED DATABASE VERIFICATION")

        print("Testing downgrade 029 -> 028 -> 027...")
        command.downgrade(alembic_cfg, "028_finance_core_ledger")
        print("  ✓ Downgrade 029 -> 028 successful.")
        command.downgrade(alembic_cfg, "027_product_unit_cost_nullable")
        print("  ✓ Downgrade 028 -> 027 successful.")

        # Re-upgrade to 029 to leave target DB in clean current state
        command.upgrade(alembic_cfg, "head")
        print("  ✓ Re-upgrade to head (029) completed cleanly.")

    finally:
        target_engine.dispose()
        # Drop disposable database
        with admin_engine.connect() as conn:
            print(f"\nDropping disposable database '{TARGET_DB_NAME}'...")
            conn.execute(
                text(
                    f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{TARGET_DB_NAME}' AND pid <> pg_backend_pid();"
                )
            )
            conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))
            print(f"✓ Disposable database '{TARGET_DB_NAME}' dropped.")

            # Confirm protected databases remain intact
            res = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;"))
            current_dbs = [row[0] for row in res.fetchall()]
            for p_db in PROTECTED_DBS:
                if p_db in existing_dbs:
                    assert p_db in current_dbs, f"CRITICAL: Protected database '{p_db}' was dropped!"
                    print(f"✓ Confirmed protected database preserved: '{p_db}'")

        admin_engine.dispose()

    print_step("PHASE 4A POSTGRESQL VERIFICATION GATE: ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
