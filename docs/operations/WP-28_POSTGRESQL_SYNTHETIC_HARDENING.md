# WP-28 — PostgreSQL & End-to-End Synthetic Finance Hardening Report

Date: 2026-12-21
Baseline Commit: `a2732b8` (`main` == `origin/main`, uncommitted local WP-28 changes)
Database Engine: **Disposable `pgvector/pgvector:pg16` container `nexus_wp28_synth_db`** (`127.0.0.1:5448`, `--tmpfs /var/lib/postgresql/data`, default `bridge` network)
Isolation Proof: Completely isolated from `nexus_postgres_staging` (`127.0.0.1:5433` on `nexus-staging-network`), `nexus_staging_db`, real `NEXUS Internal Pilot`, and production. Fictional `NEXUS Demo Trading LLC` data and `.test` identities only.

---

## Decision: **PASS (with 2 P2 Concurrency Response-Code Notes)**

All **3 live PostgreSQL hardening tests** (`test_wp28_postgresql_hardening.py`) and all **43 Alembic migrations** (`001` → `043_wp16_finance_operations (head)`) passed on disposable PostgreSQL 16. **Four real P1 PostgreSQL defects** that SQLite concealed were caught and fixed at root cause:

| # | Severity | File | Defect Discovered on Live PostgreSQL | Root-Cause Fix |
|---|---|---|---|---|
| 1 | **P1** | [maker_checker_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/maker_checker_service.py) | `record_financial_audit_event` lacked `db.flush()` and per-business `FOR UPDATE` lock → `UniqueViolation: uq_finance_audit_sequence` when two audit events fired in the same transaction or concurrently. | Added PostgreSQL `SELECT ... FOR UPDATE` on `Business` and `db.flush()` after `db.add(audit)`. |
| 2 | **P1** | [advances_prepayments_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/advances_prepayments_service.py) | `create_customer_advance` / `create_vendor_prepayment` discarded the resolved `Account` and persisted raw `FinanceBankAccount.id` into a column with `ForeignKey("finance_accounts.id")` → `ForeignKeyViolation` on PostgreSQL (SQLite had FK checks off). | Persisted `resolved_bank_gl_id = cls._resolve_bank_gl_account(...).id`. |
| 3 | **P1** | [ledger_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/ledger_service.py) | `generate_next_entry_number` computed `COUNT(*)+1` without row locking → concurrent postings collided on `UniqueViolation: uq_finance_journal_entry_number`. | Added PostgreSQL `SELECT ... FOR UPDATE` on `Business` before counting `JV-YYYY-*`. |
| 4 | **P0/P1** | [receivables_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/receivables_service.py) & [bank_reconciliation_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/bank_reconciliation_service.py) | Concurrent `InvoicePayment.verify` allowed `[200, 200]` **over-allocation** (`1,400` on `1,050` invoice); concurrent `BankReconciliationSession.approve` allowed `[200, 200]` double approval. | Added PostgreSQL `SELECT ... FOR UPDATE` (`populate_existing=True` on `Invoice`) before status/balance validation. |

---

## 1. Test Results on Live PostgreSQL 16 (`nexus_wp28_synth_db`)

- **Alembic Migrations:** `001_phase2_retail_schema` → **`043_wp16_finance_operations (head)`** (`18s`, exit `0`; triggers, `pgvector`, and FTS GIN indexes verified).
- **`test_wp28_pg_full_lifecycle_statements_vat_and_period_close`:** **PASS**
  - Full synthetic lifecycle (OB → Sales → Receipt → CN → PO/GRN/Bill w/ VAT policy → BP → VP → CA → Bank CSV/match/recon close → FA4 capitalize/depreciate idempotent → Statements → VAT `2210`/`2220` → Period close `force=False` blocked `400` → `force=True` closed → late bill rejected `400` → checker reopen `403` → owner reopen `200`).
- **`test_wp28_pg_bill_payment_sod_audit_persists_after_rollback`:** **PASS**
  - Real `record_isolated_security_audit` (unmocked) persisted `SOD_VIOLATION_BLOCKED` (`target_entity="BillPayment"`, `target_id=payment_number`, `actor_id=checker_id`, `bill_id` in `change_summary`) visible in a **brand-new independent PostgreSQL session** after parent rollback. `BillPayment` rows = `0`; `JournalEntry` rows = `1` (approval only).
- **`test_wp28_pg_concurrency_and_duplicate_protection`:** **PASS**
  - `WP28_RACE_CODES: ob=[200, 500], bp=[200, 500], inv_overalloc=[200, 400], bank_recon=[200, 400], total_dr=288300.0000`
  - Exactly 1 winner per race, **0 duplicate GL postings**, **0 over-allocations** (`amount_paid=700.0000`, `balance_due=350.0000`, `POSTED` receipts = `1`), `BankReconciliationSession.status == "APPROVED"`.
  - **P2 polish note:** Concurrent losers on `OpeningBalanceBatch.approve_and_post_batch` and `BillPayment.authorize_bill_payment` returned HTTP `500` (DB uniqueness blocked double-post safely, no data corruption); add `FOR UPDATE` row locks there in a follow-up to return clean `400` like `inv_overalloc` and `bank_recon`.

---

## 2. WP-27 Gap Resolution Status

| Gap | Status After WP-28 |
|---|---|
| `WP25-UNT-07` (PostgreSQL constraints, concurrency & `record_isolated_security_audit` persistence) | **RESOLVED (verified on live PG16)** |
| `WP25-UNT-05` (Period close, post-close rejection & owner reopen end-to-end) | **RESOLVED (verified on live PG16)** |
| `WP25-UNT-06` (WP-26 live browser/UI acceptance) | **Still Open → WP-29** |
| `WP24-01..03` (Real `NEXUS Internal Pilot` signed source evidence) | **Still Open → Real Pilot remains `NO-GO`** |

---

## 3. Safety Confirmation

- Disposable `nexus_wp28_synth_db` container was created with `--tmpfs` on isolated port `5448` and never connected to `nexus_postgres_staging` (`5433`), pilot, or production.
- Zero commits, pushes, deployments, scheduler changes, or external LLM calls performed.
- All WP-27 docs and unrelated untracked files preserved.
