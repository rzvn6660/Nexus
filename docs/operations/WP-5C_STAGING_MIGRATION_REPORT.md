# WP-5C — Staging Migration 042 Report (STOPPED — Insufficient Privilege on `nexus_app`)

**Date:** 2026-12-14
**Target Environment:** `nexus-staging` (`nexus_staging_db`)
**Outcome:** **STOPPED — MIGRATION NOT APPLIED** (clean transactional rollback; `nexus_staging_db` remains safely at `041_finance_ws1_fx_tax_accruals`).

---

## 1. Pre-Migration Verification (Passed)

- **Encrypted Backup SHA256:** `backups/staging_pre_7a8c398/nexus_pilot_20261208_124935.dump.enc` -> `98C21061D13EFB3FCC2583E9AF3D999CDEC81B2971EA1A45E55E9E59839B7AE3` (exact match).
- **Recovery Key Availability:** `%LOCALAPPDATA%\NexusSecrets\staging_backup_key.dpapi` (`262` bytes) and `staging_backup_key.age` (`226` bytes) present & readable (no secrets exposed).
- **Database Identity & Baseline:** `nexus_staging_db`, `alembic_version = 041_finance_ws1_fx_tax_accruals`.
- **Pre-Migration Row Counts:** `organizations=68`, `businesses=70`, `finance_accounts=38`, `finance_journal_entries=17`, `finance_invoices=6`, `finance_vendor_bills=3`.

---

## 2. Migration Execution & Stop Condition

Executed `alembic upgrade head` against `127.0.0.1:5433/nexus_staging_db` using `POSTGRES_USER=nexus_app` from `infra/staging/staging.env`:

```text
INFO  [alembic.runtime.migration] Running upgrade 041_finance_ws1_fx_tax_accruals -> 042_commercial_and_purchasing_workflows, WP-4E: Commercial & Purchasing Workflows (Quotations, Sales Orders, POs, GRNs).
psycopg.errors.InsufficientPrivilege: permission denied for schema public
LINE 2: CREATE TABLE finance_customer_quotations (
```

- **Root Cause:** `nexus_app` is the least-privilege runtime application role (no `CREATE` privilege on `schema public`), whereas DDL migrations require the staging database owner / migration role (`nexus_staging_user`).
- **Per WP-5C Stop Rule:** Stopped immediately without improvising or modifying database privileges.

---

## 3. Post-Stop Verification

- **Alembic Version:** `nexus_staging_db` cleanly rolled back via PostgreSQL transactional DDL and remains at `041_finance_ws1_fx_tax_accruals`.
- **Backend Readiness:** `http://127.0.0.1:8001/api/v1/health/ready` -> `{"status":"ready","database":{"status":"connected","latency_ms":1.57},"redis":{"status":"connected"}}`.
- **Scheduler & Production:** Scheduler remains disabled (`CONTINUOUS_SCHEDULER_ENABLED=false`); no production systems touched.

---

## 4. Required Next Action

Re-run `alembic upgrade head` against `nexus_staging_db` using the authorized staging DDL/owner role (`nexus_staging_user` / `MIGRATION_DATABASE_URL`), then grant runtime `SELECT, INSERT, UPDATE, DELETE` privileges on the 8 new `finance_*` tables to `nexus_app` if default privileges do not already cover them.
