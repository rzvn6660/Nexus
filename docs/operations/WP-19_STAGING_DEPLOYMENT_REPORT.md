# WP-19 — Staging Deployment & Final Acceptance Report

Date: 2026-12-19
Deployed Commit: `00e47c23fefdb2747f4ef93acd5a9664e49d2bdd`
CI Verification: **NEXUS CI (`50506425019`) — PASSED**
Environment: **NEXUS Staging (`127.0.0.1:8001` / `127.0.0.1:3001` / `nexus_staging_db`)**
Final Decision: **WP-19 STAGING PASS (GO — INTERNAL PILOT)**

---

## 1. Pre-Deployment & Backup Verification
- **Git & CI:** Branch `main`, `HEAD == origin/main == 00e47c23fefdb2747f4ef93acd5a9664e49d2bdd`, clean tracked tree, CI run `50506425019` `completed / success`.
- **Previous Backup Verified:** `backups/staging_pre_wp18/nexus_pilot_20261219_075610.dump.enc` (SHA-256 `299C1DC928ED5A3FDFFECA49951F756992B30256C20B333DF14A10F4A202BC1B`).
- **Fresh Pre-WP-19 Encrypted Backup Created:**
  - Archive: `backups/staging_pre_wp19/nexus_pilot_20261219_155549.dump.enc` (`2,245,661` bytes, SHA-256 `C93F29F3C6BE41487C29EFF33052142B5531337AADAB2E4BB6297AAC8279683E`)
  - Manifest: `backups/staging_pre_wp19/nexus_pilot_20261219_155549.manifest.json` (`761` bytes, SHA-256 `6AC9580CCC96C5664525711F1DDA704FC5343BABC913C9E7C373598D02DC9001`)

---

## 2. Deployment & Image Digests
- **Migration:** None required (`alembic_version` remains `043_wp16_finance_operations`).
- **Deployed Services:** Backend & Frontend only (`docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend frontend`). PostgreSQL, Redis, Mailpit, and Scheduler were not restarted.

| Service | Rollback Image (`pre-wp19`) | Deployed Image (`00e47c2`) |
| --- | --- | --- |
| `nexus_backend_staging` | `sha256:0cfa8bbb29a5228d7511227655c8010f38d6fe8d7c46810d13cf9e9f1a839f4b` (`nexus-staging-backend:pre-wp19`) | `sha256:d56a1f04caf440ac744c7db9dd90ba19c2ac17537f7ce5167771d293e8aa5788` |
| `nexus_frontend_staging` | `sha256:446d652a0e2b1e4407c3491159721c3084156b41e55b7df6798d27f828370240` (`nexus-staging-frontend:pre-wp19`) | `sha256:4fd09b034394d350b356a973e7430550348f693e944fb7864d9e3d1e1145caf8` |

---

## 3. Runtime Controls & Health
- **All 6 Staging Containers Healthy:** `nexus_backend_staging`, `nexus_frontend_staging`, `nexus_scheduler_staging`, `nexus_postgres_staging`, `nexus_mailpit_local`, `nexus_redis_staging`.
- **HTTP Health:** Backend `/api/v1/health` = `200`; Frontend `/` = `200`.
- **Safety Flags:** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.

---

## 4. One-Time Pilot COA Control-Account Setup (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)
- **Pre-checks:** Viewer (`403`) and cross-tenant (`403`) calls to `POST /coa/ensure-control-accounts` rejected.
- **Single Authorized Owner Invocation (`POST /api/v1/finance/68cda3df-76e8-4f09-b7d2-d35a71543b1b/coa/ensure-control-accounts`):**
  - `created_codes`: `["1310", "2150"]`, `existing_codes`: `[]`.
  - `1310` (`da7d9560-143e-47f7-8322-4a3ab48b8a5e`): `Vendor Prepayments / Advances`, `ASSET`, `PREPAID_EXPENSES`, `DEBIT`, `AED`, `is_system=true`, `is_active=true`.
  - `2150` (`aa9e10da-b68c-4558-b5db-1b7e0c16283d`): `Customer Advances / Deposits`, `LIABILITY`, `OTHER_LIABILITIES`, `CREDIT`, `AED`, `is_system=true`, `is_active=true`.
- **Data Quality Cleared:** `GET /data-quality?as_of_date=2027-01-31` returned `overall_status = "PASS"` with `COA_CONTROL_MAPPINGS = PASS` (`missing_codes: []`), `BALANCED_POSTED_JOURNALS = PASS`, `SUBLEDGER_GL_RECONCILIATION = PASS`, `BANK_UNRECONCILED_LINES = PASS`.
- **Service Resolution:** `GET /customer-advances` (`200`) and `GET /vendor-prepayments` (`200`) succeeded.

---

## 5. Viewer & Owner/Admin Playwright Acceptance
- **`owner` (1440x900) & `admin` (1440x900):** `0` console errors, `0` page errors, `0` HTTP 5xx, `0` HTTP 403; `POST /health-radar` executed normally; `Management BI` and `Data Quality & Controls` (`PASS`) verified.
- **`viewer` (1440x900) & `viewer_mobile` (390x844):** `0` console errors, `0` page errors, `0` HTTP 5xx, `0` HTTP 403, `0` calls to `POST /health-radar`; `finance-viewer-notice` displayed cleanly; `Management BI`, `Unavailable` ratios, `AED` formatting, and `Data Quality & Controls` (`PASS`) verified.
- **RBAC & Tenant Isolation:** Viewer `POST /health-radar` (`403`), cross-tenant `GET /management-summary` (`403`).

---

## 6. Before / After Financial Safety Invariants (`nexus_staging_db`)
| Invariant | Before | After | Status |
| --- | --- | --- | --- |
| `alembic_version` | `043_wp16_finance_operations` | `043_wp16_finance_operations` | UNCHANGED |
| `INV-SO-QT-MC-003` | `DRAFT \| 10.0000` | `DRAFT \| 10.0000` | UNCHANGED |
| `finance_journal_entries` | `36` | `36` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| Pilot COA (`68cda3df-...`) | `38` accounts | `40` accounts | +2 (`1310`, `2150` only) |
| Other Businesses COA | `646` accounts | `646` accounts | UNCHANGED |
| `finance_audit_events` | `248` | `249` | +1 (`ACCOUNT_CHANGE`: `ENSURE_CONTROL_ACCOUNTS`) |

---

## 7. Residual Limitations
- None blocking internal pilot operations; `1310` and `2150` are now mapped for the pilot business and Viewer `/finance` mount is error-free.
