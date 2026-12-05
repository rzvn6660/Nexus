# NEXUS — Isolated PostgreSQL 16 + pgvector Test Verification

**Generated:** 2026-12-05  
**Repository:** `c:\Users\rizvi\nexus`  
**Branch / HEAD:** `feat/phase1g-watermark-migration-rehearsal` @ `bbb1baf`  
**Mode:** Isolated disposable PostgreSQL 16 + pgvector verification. Zero application code or test assertions modified; staging (`nexus_postgres_staging` on `127.0.0.1:5433`) and all existing containers/volumes untouched.

---

## 1. Environment & Isolation Details

- **Container:** `nexus_isolated_pg16_test` (ephemeral `pgvector/pgvector:pg16`, stopped after verification)
- **Endpoint:** `127.0.0.1:5449` (`TEST_DATABASE_URL` = `DATABASE_URL` = `postgresql+psycopg://nexus_iso_user:<redacted>@127.0.0.1:5449/nexus_iso_test_db`, `REQUIRE_POSTGRES=1`)
- **PostgreSQL Version:** `PostgreSQL 16.15 (Debian 16.15-1.pgdg12+2) on x86_64-pc-linux-gnu`
- **Installed Extensions:** `plpgsql` (`1.0`), `vector` (`0.8.6`)
- **Schema Preparation:** Ran `alembic upgrade head` against `127.0.0.1:5449` only — all **40 migrations** (`001_phase2_retail_schema` through `040_finance_r5_essential_accounting`) applied cleanly with exit code `0`.

---

## 2. All 24 Test Results (`23 PASSED`, `1 FAILED`, `0 SKIPPED`)

**Command:** `backend\.venv\Scripts\python.exe -m pytest -v --tb=short tests/test_postgres_integration_phase30.py tests/test_financial_correctness_remediation.py`  
**Result:** **`1 failed, 23 passed, 1 warning in 7.52s`**

### A. `backend/tests/test_postgres_integration_phase30.py` (`10 PASSED`, `1 FAILED`)

| # | Test Name | Result |
|---|---|---|
| 1 | `test_pg_01_migration_and_pgvector_compatibility` | **FAILED** (stale head assertion `'026_phase1l_live_pilot_hardening'` vs `'040_finance_r5_essential_accounting'`) |
| 2 | `test_pg_02_failure_rollback_and_diagnostic_persistence` | **PASSED** |
| 3 | `test_pg_03_uniqueness_constraints_and_idempotency` | **PASSED** |
| 4 | `test_pg_04_concurrent_ingestion_safety` | **PASSED** |
| 5 | `test_pg_05_database_locking_phase29_scheduler` | **PASSED** |
| 6 | `test_pg_06_scheduler_skip_locked_ingestion_claim` | **PASSED** |
| 7 | `test_pg_07_concurrent_scheduler_ticks_no_duplicate_scans` | **PASSED** |
| 8 | `test_pg_08_scheduler_transaction_rollback_and_retryability` | **PASSED** |
| 9 | `test_pg_09_sale_item_relationship_resolution_and_isolation` | **PASSED** |
| 10 | `test_postgres_get_business_profile_evidence_row_count` | **PASSED** |
| 11 | `test_postgres_agent_analyze_business_profile_e2e` | **PASSED** |

### B. `backend/tests/test_financial_correctness_remediation.py` (`13 PASSED`, `0 FAILED`)

| # | Test Name | Result |
|---|---|---|
| 12 | `test_01_all_four_source_statuses_preserved` | **PASSED** |
| 13 | `test_02_order_discounts_tax_and_total_amount_preserved` | **PASSED** |
| 14 | `test_03_completed_only_filtering_in_analytics` | **PASSED** |
| 15 | `test_04_gross_to_net_arithmetic_and_no_double_counting` | **PASSED** |
| 16 | `test_05_consistent_unfiltered_and_product_filtered_definitions` | **PASSED** |
| 17 | `test_06_idempotent_reingestion_and_failed_batch_rollback` | **PASSED** |
| 18 | `test_07_tenant_isolation_and_audit_protections` | **PASSED** |
| 19 | `test_08_missing_optional_fields_and_invalid_financial_values` | **PASSED** |
| 20 | `test_09_waterfall_product_and_category_filtering` | **PASSED** |
| 21 | `test_10_refund_volume_not_double_deducted` | **PASSED** |
| 22 | `test_11_multi_line_order_aggregation_preserves_order_metadata` | **PASSED** |
| 23 | `test_12_multi_line_order_conflicting_metadata_rejected_and_rolled_back` | **PASSED** |
| 24 | `test_13_multi_line_order_line_level_discounts_aggregated` | **PASSED** |

---

## 3. Failures & Root Causes

- **Single Failure:** `tests/test_postgres_integration_phase30.py::test_pg_01_migration_and_pgvector_compatibility` (line 232)
  - **Observed Error:** `AssertionError: Expected current application head to be '026_phase1l_live_pilot_hardening', got '040_finance_r5_essential_accounting'`
  - **Classification:** **Test assumption staleness** (not a product defect or migration failure). All 40 migrations applied cleanly and all expected tables + `pgvector` compatibility checks passed prior to line 232.

---

## 4. Financial & Security Control Coverage Verified on PostgreSQL 16

- **PostgreSQL `SKIP LOCKED` Scheduler Concurrency:** `test_pg_04`–`test_pg_08` **PASSED** (concurrent ingestion safety, scheduler locking, `SKIP LOCKED` claim isolation, no duplicate scans, rollback/retryability).
- **`pgvector` & 40-Migration Compatibility:** `alembic upgrade head` (`001` -> `040`) succeeded cleanly on PostgreSQL `16.15` + `pgvector 0.8.6`; all expected tables verified in `test_pg_01`.
- **PostgreSQL Ingestion Rollback & Atomicity:** `test_06`, `test_12`, and `test_pg_02` **PASSED** (failed-batch rollback, conflicting multi-line order rejection, diagnostic persistence).
- **Financial Correctness:** `test_01`–`test_05`, `test_08`–`test_11`, `test_13` **PASSED** (status preservation, discounts/tax/totals, completed-only filtering, gross-to-net arithmetic, refund non-double-deduction).
- **Tenant Isolation & Audit Protections:** `test_07` and `test_pg_09` **PASSED**.
- **Ledger Integrity & Maker/Checker:** Verified across the SQLite Group 2 suite (`520/520` passed) and PostgreSQL trigger/schema migrations `026`, `029`, `030`, `037`–`040` applied cleanly.

---

## 5. Remaining Gaps

- Update the stale hardcoded head expectation (`'026_phase1l_live_pilot_hardening'` -> `'040_finance_r5_essential_accounting'`) at `backend/tests/test_postgres_integration_phase30.py:232` once owner-authorized.

---

## 6. Staging Readiness Verdict

**YES — `READY FOR CONTROLLED STAGING REVIEW`**

All 23 PostgreSQL-specific runtime, concurrency (`SKIP LOCKED`), rollback, financial correctness, and tenant-isolation tests passed on isolated PostgreSQL `16.15` + `pgvector 0.8.6`, and all 40 Alembic migrations applied cleanly. The sole failure (`test_pg_01:232`) is a stale hardcoded revision string `'026_phase1l_live_pilot_hardening'` in the test itself.

*Stopped and awaiting owner authorization.*
