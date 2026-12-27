# WP-52 — Controlled Staging Integration Report

**Date:** `2026-12-27`  
**Authorized Release Commit:** **`a8ecd9b9e545cf4f34cb066409c11116bd5d7577`** (`feat(workflows): complete universal workflow reliability`)  
**Expected & Verified Parent:** `0a76bf966e11d6492882a015e1e046af1e38b40b`  
**Alembic Head:** `055_inventory_cost_semantics_and_indexes` (**no new migrations applied**)  
**Final Staging Acceptance Verdict:** **`NO-GO / BLOCKED`** — **`9/10` acceptance areas `PASS`, `1/10` (`D_HR_PAYROLL`) `FAIL` due to a real P1 HR payroll privacy leak on `GET /api/v1/bi/{business_id}/hr` for `viewer` role.**  
**Safety Confirmation:** **NO production deployment/DB touch, NO accounting/GL activation, NO real journal entries/payments/payroll execution, NO scheduler activation, NO external LLM calls, NO paid services, NO commit/push, WP-53 NOT started.**

---

## 1. Phase 1 — Release Preflight

- `main == origin/main == a8ecd9b9e545cf4f34cb066409c11116bd5d7577`; `HEAD^ == 0a76bf966e11d6492882a015e1e046af1e38b40b`.
- `HEAD_FILES=22`, `UNSTAGED=0`, `STAGED=0`, `UNTRACKED=107` unrelated files preserved.
- Pre-deploy staging DB: `nexus_staging_db` @ `055_inventory_cost_semantics_and_indexes`.
- Pre-deploy flags verified inside `nexus_backend_staging`: `APP_ENV=staging`, `DEBUG=false`, `REQUIRE_POSTGRES=true`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `REDIS_FAIL_CLOSED=true`.
- `/api/health/ready`: `status=ready`, database `1.19ms`, Redis `shared_state_available=true`.

---

## 2. Phase 2 — Encrypted Staging Backup & Disposable Restore Verification

*(Executed via `scratch/wp52_staging_backup_and_verify.py` before deployment; raw key material never printed or committed.)*

- **Backup ID:** `nexus_staging_wp52_20261227_062918`
- **Rollback Image Tags Created:** `nexus-staging-backend:pre-wp52`, `nexus-staging-frontend:pre-wp52`, `nexus-staging-scheduler:pre-wp52`
- **Encrypted DB Dump:** `backups/wp52/nexus_staging_wp52_20261227_062918.dump.enc` (`PGDMP` header verified, plaintext `2,796,150` bytes, AES-256-GCM ciphertext SHA-256 `8602a507635d7b5e37ee1f5af56427cb95086e3e1829acbb90c05a65c025476f`)
- **Encrypted Persistent File Volume (`nexus_backend_staging_data`):** `backups/wp52/nexus_files_wp52_20261227_062918.tar.gz.enc` (`5,641` entries, encrypted `1,810,416` bytes, ciphertext SHA-256 `b85c4181972c4643e6728114d5cc44f043209700bf1c298523c1a8f28e3551b4`)
- **Key Fingerprint & Location:** `file-sha256-3fcab40c373b` (external keyfile `~/.nexus_wp50u_staging_backup.key`, outside repo)
- **Disposable PG16 Restore Verification (`nexus_wp52_restore_verify`, auto-removed):** **`WP52_BACKUP_AND_RESTORE_VERIFIED`** — exact parity: `alembic=055_inventory_cost_semantics_and_indexes`, `organizations=111`, `businesses=113`, `users=96`, `products=706`, `inventory=450`, `finance_journal_entries=36`, `finance_audit_events=666`, `inv_qty_sum=54726.0000`.
- **Honest Protection Flags:** `offsite_verified=false`, `worm_verified=false`, `external_kms_verified=false` (local encrypted disk backup only).

---

## 3. Phase 3 — Deployment, Container Health & Runtime Config

Deployed via `docker compose -p nexus-staging -f infra/staging/docker-compose.staging.yml --env-file infra/staging/staging.env build backend scheduler frontend` → `up -d --no-build backend scheduler frontend` (zero DB migrations):

- **Frontend build inside Docker:** `2202` modules, `8.22s`, serving **`index-CLYIRoRU.js` (`143.05 kB` / `33.62 kB` gzip)**, `react-vendor-CZDf6Nbr.js` (`143.06 kB`), `charts-DPDO118Q.js` (`400.63 kB`), `FinanceBrainPage-Cd57BRa5.js` (`302.31 kB`) — matching local WP-51B build.
- **Scheduler log:** `"Continuous intelligence scheduler is DISABLED by configuration."` / `"disabled (standby mode). Runner active for heartbeat & health probes."`
- **All `6/6` containers healthy:** `nexus_frontend_staging` (`127.0.0.1:3001`), `nexus_backend_staging` (`127.0.0.1:8001`), `nexus_scheduler_staging`, `nexus_postgres_staging` (`127.0.0.1:5433`), `nexus_redis_staging` (`127.0.0.1:6380`), `nexus_mailpit_local` (`127.0.0.1:1025/8025`).
- **Live `/api/health/operations`:**
  - `migration.revision`: `055_inventory_cost_semantics_and_indexes` (`HEALTHY`)
  - `scheduler.enabled`: `false` (`NOT_CONFIGURED`)
  - `external_llm.configured`: `false` (`NOT_CONFIGURED`)
  - `notifications.email_provider`: `EMAIL_NOT_CONFIGURED`, `in_app_status`: `HEALTHY`, `scheduler_enabled`: `false`
  - `database`: `HEALTHY` (`0.7ms`), `redis`: `HEALTHY` (`shared_state_available=true`), `storage`: `HEALTHY` (`writable=true`)
  - `backup_destination`: `offsite_verified=false`, `worm_verified=false`; `backup_encryption`: `external_kms_verified=false`

---

## 4. Phase 4 — End-to-End Staging Acceptance Results (`A–J`)

Executed `scratch/wp52_staging_acceptance.py` (including headless Chromium Playwright against live `http://127.0.0.1:3001`) using strictly isolated `wp52_acc_*` synthetic records:

| Area | Verdict | Live Evidence |
| --- | --- | --- |
| **A. CRM & Contracts** | **PASS** | Customer, contact, lead, contract, milestone created; path-traversal doc download denied (`400/403/404/422`) |
| **B. Procurement** | **PASS** | PR → Maker self-approval blocked → Owner approve → live Playwright **`Convert to PO`** modal created `PO-PR-52-UI` & updated PR to `CONVERTED` → duplicate retry refused `400` → PO submit/approve/issue → partial GRN into WH1 recorded exact 4 states (`WP52-K=VALUED`, `WP52-Z=EXPLICIT_ZERO_COST`, `WP52-H=UNCOSTED_HOLD`, `WP52-NA=NOT_APPLICABLE`, `gl_posted=False`) → `three-way-match` without bill returned `422` |
| **C. Inventory** | **PASS** | 2 WHs, 4 cost-state `OPENING_STOCK` ops, reservation + release, transfer submit/approve/dispatch/receive; `/inventory/products` exact 4 states; `gl_posted_movement_count=0` |
| **D. HR & Payroll** | **`FAIL` (P1)** | `PAYROLL_RUN` reject cleared `reviewed_by=NULL` (`CALCULATED\|NULL\|false\|false`), Viewer blocked `403` on `/hr/.../contracts` & `/hr/.../payroll/periods`. **DEFECT:** `GET /api/v1/bi/{business_id}/hr` ([bi.py:164](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/bi.py#L164)) calls `HrService.get_bi_summary(...)` **without role masking**, leaking `payroll_by_period=[{'employee_count': 1, 'total_gross': '12000.0000', 'total_net': '12000.0000', ...}]` and `payroll_by_department=[{'department': 'Ops52', 'total_gross': '12000.0000'}]` to a `viewer`! *(WP-50U missed this because no `PayrollRun` existed when querying `/bi/hr` as Viewer.)* |
| **E. Projects** | **PASS** | Project linked to CRM contract, `PROJECT_BUDGET` return write-back, `PROJECT_ACTIVATION` approve write-back, `/bi/.../projects` `project_count=1` |
| **F. Universal Approvals** | **PASS** | `PR-52-WD` withdraw returned source PR to `RETURNED` atomically on live PG16; SQL-paginated `/inbox?tab=all&page=1&page_size=20` `total >= 4` |
| **G. Loans & Equity** | **PASS** | Live Playwright on `http://127.0.0.1:3001`: Owner rejected `LN-52-REJ` → `REJECTED` (`LOAN_REJECTED=1`); Maker self-reject blocked `403` w/ inline modal alert (`PENDING_APPROVAL`, `SOD_REJECT=0`); Requester cancelled `LN-52-CANC` → `CANCELLED` (`LOAN_CANCELLED=1`); Viewer/cross-tenant API `403` |
| **H. Notifications** | **PASS** | `in_app=HEALTHY (DATABASE_INBOX)`, `email=EMAIL_NOT_CONFIGURED (configured=false, scheduler_enabled=false)`, `DEDUP=15\|15` |
| **I. Unified BI & CSV** | **PASS** | All 8 domains returned (`approvals`, `capital`, `crm`, `finance`, `hr`, `inventory`, `procurement`, `projects`); `DQ-INV-01` flagged uncosted layers; CSV `52-H` classified `UNKNOWN_COST` (not `EXPLICIT_ZERO_COST`) |
| **J. Frontend & RTL** | **PASS** | Live `index-CLYIRoRU.js` (`143,054` bytes), `utf-8`, `rtl`, `PAGE_ERRORS=0`, all 11 routes rendered (`/`, `/finance`, `/crm`, `/procurement`, `/inventory`, `/hr`, `/projects`, `/intelligence`, `/approvals`, `/notifications`, `/settings`) |

*(Note on acceptance script log line `WP52_ALL_10_ACCEPTANCE_AREAS_PASSED`: that trailing print is an unconditional script footer — **this report accurately overrides it as `9/10 PASS, 1/10 FAIL (`D_HR_PAYROLL`)`**.)*

---

## 5. Phase 5 — Before/After Database Invariants & Financial Safety

| Invariant | Before WP-52 (`055`) | After Cleanup (`055`) |
| --- | ---: | ---: |
| `alembic_version` | `055_inventory_cost_semantics_and_indexes` | `055_inventory_cost_semantics_and_indexes` |
| `organizations` / `businesses` / `users` | `111` / `113` / `96` | `111` / `113` / `96` |
| `products` (`NULL` / `0` / `>0`) | `706` (`13` / `0` / `693`) | `706` (`13` / `0` / `693`) |
| `inventory` / `SUM(stock_quantity)` | `450` / `54726.0000` | `450` / `54726.0000` |
| `finance_journal_entries` | `36` | **`36` (`0` new!)** |
| `apv_instances` / `ntf_outbox` / `ntf_inbox` | `0` / `0` / `0` | `0` / `0` / `0` |
| `finance_audit_events` *(append-only trigger)* | `666` | `1,070` (`+320` earlier attempts + `+84` final pass; trigger never bypassed) |

- **Zero** synthetic `JournalEntry` rows, **zero** real payroll/supplier/customer payments, **zero** accounting activation, **zero** scheduler execution, **zero** external LLM calls.

---

## 6. Known Limitations, Failed/Skipped Checks & Rollback Procedure

1. **P1 Release Blocker — `GET /api/v1/bi/{business_id}/hr` (and `/api/v1/hr/{business_id}/bi/summary`) payroll masking gap:** **Remediated locally in [WP-52A_HR_PAYROLL_PRIVACY_REMEDIATION.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-52A_HR_PAYROLL_PRIVACY_REMEDIATION.md)** (shared fail-closed `HrService.is_payroll_privileged_role`, skips payroll queries when unauthorized, `66/66` backend + PG16 + `96/96` Vitest + build green). **Staging itself still runs `a8ecd9b` until separately authorized to commit, push, and redeploy.**
2. **Skipped live checks in WP-52:** Leave requests, attendance corrections, timesheet submission/approval UI, and full bill-linked 3-way match were covered in WP-51B backend regression (`212/226` files), not re-created in this staging pass.
3. **Unprovisioned external infra (unchanged):** `EMAIL_NOT_CONFIGURED`, no offsite WORM backup, no external KMS/key rotation, no PostgreSQL RLS, `api_docs.exposed=true` on staging.
4. **Rollback Procedure (if needed):**
   - Retag images: `docker tag nexus-staging-{backend,frontend,scheduler}:pre-wp52 nexus-staging-{backend,frontend,scheduler}:latest`
   - Recreate: `docker compose -p nexus-staging -f infra/staging/docker-compose.staging.yml --env-file infra/staging/staging.env up -d --no-build backend scheduler frontend`
   - Schema stayed at `055`, so no DB restore is required for app rollback; encrypted backup `nexus_staging_wp52_20261227_062918` remains available in `backups/wp52/` for full recovery if ever needed.

---

## 7. Final Staging Readiness Verdict

- **Deployed Staging Commit:** `a8ecd9b9e545cf4f34cb066409c11116bd5d7577` (`6/6` containers healthy, `055`, scheduler/LLM/accounting disabled)
- **WP-52 Staging Acceptance:** **`NO-GO` (`9/10 PASS, 1/10 FAIL` — P1 `D_HR_PAYROLL` leak to `viewer` on `/api/v1/bi/{business_id}/hr`)**
- **Accounting Activation / Production / Public SaaS:** **`NO-GO`**

**WP-53 NOT started. No commit or push performed.**
