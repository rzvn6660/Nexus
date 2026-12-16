# NEXUS WP-7 — Internal Pilot Readiness & Operational Handover

**Date:** 2026-12-15  
**Baseline Commit:** `e368c4712a3448de3c60a38f2fd61d82d08eab6e` (`e368c47` on `main`, aligned with `origin/main`)  
**CI Verification:** GitHub Actions `NEXUS CI` Run `49532073849` — **SUCCESS** (`8m10s`)  
**Environment:** `nexus-staging` (`nexus_staging_db` @ `042_commercial_and_purchasing_workflows`)  
**Pilot Decision:** **CONDITIONAL GO** (Internal / Private-Network Pilot Only) | **NO-GO** (Public SaaS)

---

## 1. Current Verification Summary

- **Git & CI:** `HEAD` and `origin/main` match at `e368c47`; `NEXUS CI` passed (`49532073849`).
- **Staging Stack:** All 6 containers (`nexus_frontend_staging`, `nexus_backend_staging`, `nexus_scheduler_staging`, `nexus_postgres_staging`, `nexus_redis_staging`, `nexus_mailpit_local`) are `healthy`.
- **Database & Safety Flags:** `nexus_staging_db` is at `042_commercial_and_purchasing_workflows`; `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`.
- **Read-Only Workflow Smoke Test (0 new records created):** **18/18 passed** against `69b16b77-dd5d-4965-a211-4d0b42376b05` (`/api/v1/health/ready`, `/coa`, `/customers`, `/products`, `/suppliers`, `/quotations`, `/sales-orders`, `/purchase-orders`, `/goods-receipts`, `/invoices`, `/vendor-bills`, `/invoice-payments`, `/bill-payments`, `/trial-balance`, `/statements/income-statement`, `/statements/balance-sheet`, `/statements/cash-flow`, and frontend `http://127.0.0.1:3001` HTTP `200`).

---

## 2. Provisioning an Authorized Second Checker Account (`STRICT_DUAL_CONTROL`)

NEXUS enforces `STRICT_DUAL_CONTROL` by default: the Maker (`created_by`) cannot approve, issue, verify, or authorize their own financial or commercial documents. Because no self-serve team-invitation UI/API exists yet, provision a second Checker as follows:

1. Have the Checker register via `POST /api/v1/auth/signup` (creates their `users` row with a valid bcrypt password hash).
2. Look up the target organization ID (`org_id`) and the Checker's `user_id` in `nexus_staging_db` (read-only `SELECT` on `organizations` and `users`).
3. Insert an active `admin` membership for the Checker in the target organization (never share passwords or disable `STRICT_DUAL_CONTROL`):
   ```sql
   INSERT INTO organization_memberships (organization_id, user_id, role, created_at, updated_at)
   VALUES ('<ORG_ID>', '<CHECKER_USER_ID>', 'admin', NOW(), NOW())
   ON CONFLICT (organization_id, user_id) DO UPDATE SET role = 'admin', updated_at = NOW();
   ```
4. Verify the Checker can log in via `http://127.0.0.1:3001/login`, select the target business, and approve documents created by the Maker while Maker self-approval returns HTTP `403`.

---

## 3. Backup Creation, Verification & Manual Recovery Limitations

- **Creating an Encrypted Backup (`scripts/backup_encrypted_pilot.py`):**
  Load `NEXUS_BACKUP_ENCRYPTION_KEY` in memory from `%LOCALAPPDATA%\NexusSecrets\staging_backup_key.dpapi` (never print or commit it), then run:
  ```powershell
  backend\.venv\Scripts\python.exe scripts\backup_encrypted_pilot.py backup --container nexus_postgres_staging --db nexus_staging_db --user nexus_app --output-dir backups\manual_staging
  ```
- **Verifying & Drill-Restoring (Disposable DB Only):**
  `verify-restore` refuses operational DB names (`nexus_staging_db`, `nexus_pilot_db`, `nexus_db`, etc.) and requires a target prefixed with `nexus_disposable_restore_`:
  ```powershell
  backend\.venv\Scripts\python.exe scripts\backup_encrypted_pilot.py verify-restore --archive <ARCHIVE_PATH>.dump.enc --container nexus_postgres_staging --user nexus_migrator --target-db nexus_disposable_restore_check
  ```
- **Manual Recovery Limitations:**
  - Automated off-site replication (WP-3) is **not yet deployed**; backups on local disk are vulnerable to host loss until manually copied off-host.
  - The DPAPI key (`%LOCALAPPDATA%\NexusSecrets\staging_backup_key.dpapi`) is bound to the current Windows user profile; cross-machine recovery requires the `age`-encrypted escrow (`%LOCALAPPDATA%\NexusSecrets\staging_backup_key.age` and Google Drive `NEXUS-Disaster-Recovery`) plus the operator's recovery passphrase.
  - Restoring into `nexus_staging_db` requires manual operator intervention (`age -d` -> `decrypt_backup_file` -> `pg_restore` into a clean DB) and is not automated.

---

## 4. Daily Operator Checks

Run these read-only checks daily while operating the internal pilot:

1. **Container, Backend & Frontend Health:**
   ```powershell
   docker ps --filter "name=nexus_" --format "table {{.Names}}\t{{.Status}}"
   Invoke-RestMethod http://127.0.0.1:8001/api/v1/health/ready
   (Invoke-WebRequest http://127.0.0.1:3001 -UseBasicParsing).StatusCode
   ```
   Expected: all 6 containers `healthy`, `"status":"ready"`, frontend HTTP `200`.
2. **Database Connectivity & Migration Revision:**
   ```powershell
   docker exec nexus_postgres_staging psql -U nexus_app -d nexus_staging_db -t -A -c "SELECT current_database() || '|' || version_num FROM alembic_version"
   ```
   Expected: `nexus_staging_db|042_commercial_and_purchasing_workflows`.
3. **Scheduler & External Integration Safety State:**
   ```powershell
   docker exec nexus_scheduler_staging python -c "import os; print(os.getenv('CONTINUOUS_SCHEDULER_ENABLED'), os.getenv('CONTINUOUS_SCHEDULER_AUTOSTART'), os.getenv('LLM_ALLOW_EXTERNAL_CALLS'))"
   ```
   Expected: `false false false`.
4. **Backup Status:**
   Confirm latest `.dump.enc` and `.manifest.json` exist (current verified baseline: `backups/staging_pre_7a8c398/nexus_pilot_20261208_124935.dump.enc`, `2,035,089` bytes) and an off-host copy is current.
5. **Failed Jobs & Financial Audit Events:**
   ```powershell
   docker exec nexus_postgres_staging psql -U nexus_app -d nexus_staging_db -c "SELECT status, count(*) FROM continuous_scan_runs GROUP BY status;"
   docker exec nexus_postgres_staging psql -U nexus_app -d nexus_staging_db -c "SELECT count(*) AS total_audit_events, max(event_timestamp) AS latest_audit_event FROM finance_audit_events;"
   ```
   Expected: no unexpected new `FAILED` scan runs (current historical soak baseline: `COMPLETED=66`, `PENDING=3`, `FAILED=1`); `finance_audit_events` monotonically increasing (`205` events at handover).

---

## 5. Internal Pilot Operational Checklist

- [ ] **Onboarding & Access:** Create organization/business via `/api/v1/auth/signup`, initialize Chart of Accounts (`/finance` Cutover / `initialize-coa`), and provision a separate `admin` Checker account (Section 2).
- [ ] **Customer, Product & Supplier Setup:** Create master records in **Finance -> Customers & Products** (`master_data`) and Suppliers; confirm active records appear in searchable selectors.
- [ ] **Quotations & Sales Orders:** Maker creates Quotation -> Checker approves -> Maker accepts -> converts to Sales Order -> Checker approves Sales Order.
- [ ] **Purchasing & GRNs:** Maker creates Purchase Order -> Checker approves PO -> record partial/full Goods Receipt Notes (over-receipt blocked unless explicitly allowed).
- [ ] **Invoicing, Vendor Bills & 3-Way Match:** Convert Sales Order to Draft Invoice -> Checker issues Invoice; convert PO to Draft Vendor Bill (with `tax_policy_reference` when claiming input VAT) -> run **Three-Way Match** -> Checker approves Bill.
- [ ] **Payments & Allocations:** Stage partial/full customer receipts (`Receivables`) and supplier payments (`Payables`) -> Maker submits -> Checker verifies/authorizes; confirm over-allocation is rejected.
- [ ] **Financial Reporting:** Open **Finance -> Financial Statements (GL)** and verify Trial Balance (`DR = CR`), Income Statement, Balance Sheet (`A = L + E`), and Cash Flow Statement reconcile.

---

## 6. Known Limitations & Public SaaS Prohibition

- **Public SaaS Prohibited (`NO-GO`):** NEXUS MUST NOT be exposed to the public internet or operated as a public multi-tenant SaaS. Missing prerequisites include automated off-site WORM backups (WP-3), self-serve team/role invitation UI, public ingress/WAF hardening, and production load/observability certification.
- **Internal Pilot Only (`CONDITIONAL GO`):** Approved strictly for controlled internal / private-network operation with manual off-host backup copying, DB-provisioned dual-control Checker accounts, and the background scheduler kept disabled (`CONTINUOUS_SCHEDULER_ENABLED=false`).
- **Rate Limiting:** Back-to-back `/api/v1/auth/signup` calls from the same IP trigger Redis `429` rate limits; stagger onboarding or use existing provisioned accounts.
