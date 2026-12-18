# WP-16 — Controlled Staging Deployment Report

Date: 2026-12-18  
Deployed Commit: `e2992e3a7c66aefc8bcb35d30b167c9255ea1daa` (WP-16 implementation `5a26b8ee5a2671c318da577fe8b27b1649f88569` + BOM cleanup `e2992e3a7c66aefc8bcb35d30b167c9255ea1daa`)  
CI Verification: **NEXUS CI #114 (`50121055405`) — PASSED**  
Environment: **NEXUS Staging (`127.0.0.1:8001` / `127.0.0.1:3001` / `nexus_staging_db`)**  
Final Decision: **PASS**

---

## 1. Pre-Deployment & Backup Verification
- **Git & CI:** Branch `main`, `HEAD == origin/main == e2992e3a7c66aefc8bcb35d30b167c9255ea1daa`, tracked tree clean, CI #114 (`50121055405`) `completed / success`.
- **Existing Backup Verified:** `backups/staging_pre_7a8c398/nexus_pilot_20261208_124935.dump.enc` (`2,035,089` bytes, SHA-256 `98C21061D13EFB3FCC2583E9AF3D999CDEC81B2971EA1A45E55E9E59839B7AE3`) + DPAPI/Age escrow keys present.
- **Fresh Pre-WP16 Encrypted Backup Created:** `backups/staging_pre_wp16/nexus_pilot_20261218_062441.dump.enc` (`2,197,802` bytes, SHA-256 `F7B473C51BB5555F1B1099A0ABDAAB2D300F124D0A4C92CE2F07C4032C855D7B`) and `nexus_pilot_20261218_062441.manifest.json` (`761` bytes, SHA-256 `83ED55BB22A0E26BDBF28B9EE0B1F8B885D85741C1860B3669733509D65014B3`).

## 2. Migration `043_wp16_finance_operations`
- **Executed As:** `nexus_migrator` (transactional DDL via `alembic upgrade 042_commercial_and_purchasing_workflows:head --sql | psql -U nexus_migrator -d nexus_staging_db -v ON_ERROR_STOP=1`).
- **Before Revision:** `042_commercial_and_purchasing_workflows`
- **After Revision:** `043_wp16_finance_operations`
- **Tables Verified (owner `nexus_migrator`, `nexus_app` DML `SELECT/INSERT/UPDATE/DELETE = true`):**
  - `finance_credit_note_allocations`
  - `finance_customer_advances`
  - `finance_customer_advance_allocations`
  - `finance_vendor_prepayments`
  - `finance_vendor_prepayment_allocations`
  - `finance_bank_statement_matches`
  - `finance_bank_reconciliation_sessions`

## 3. Image Digests & Rollback References
| Service | Previous Image (Tagged `pre-wp16`) | Deployed Image (`e2992e3`) |
| --- | --- | --- |
| `nexus_backend_staging` | `sha256:d0b39d38cffd6f7084ea8ab071caa7e06daef284ea594e4bae24171b476ac650` (`nexus-staging-backend:pre-wp16`) | `sha256:9a15d5b5a276d98a1605171b1b5cf45bcc2c1f016d9854dc436489d817a2d3f4` |
| `nexus_frontend_staging` | `sha256:e98978f8eb41237ee4c3ee3627ea10e861fc83c1bfec84b52487abf57cff19e4` (`nexus-staging-frontend:pre-wp16`) | `sha256:32396d21b420c212b3f65af4dc69670a32ef7519ac9d301c887ded3a69601cac` |

**Rollback Commands (Application Images):**
```powershell
docker tag nexus-staging-backend:pre-wp16 nexus-staging-backend:latest
docker tag nexus-staging-frontend:pre-wp16 nexus-staging-frontend:latest
docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend frontend
```
*(Do not blindly downgrade migration 043 if WP-16 records exist; restore from `backups/staging_pre_wp16/nexus_pilot_20261218_062441.dump.enc` if schema rollback is ever required.)*

## 4. Functional & Security Acceptance (Staging)
- **Container & HTTP Health:** All 6 staging containers `healthy`; backend `/api/v1/health` = `200`; frontend `/` = `200`; OpenAPI exposes all `17` new WP-16 route paths.
- **Read & Tenant Isolation:** `credit-notes`, `customer-advances`, `vendor-prepayments`, `bank-accounts` return `200` for Maker (`pilot.admin@nexus.local`), Checker (`pilot.checker@nexus.local`), and Viewer (`wp13.viewer.519422@nexus.test`); cross-tenant access to `7314fafe-1bfe-4096-b425-e60733f4f0ec` returns `403`.
- **Credit Notes (Non-Posting):** Maker `DRAFT` create (`201`) -> `PATCH` edit (`200`) -> Maker self-issue blocked (`403`) -> Maker `cancel` (`200`). Full GL posting, multi-invoice apply, and reversal verified by `test_wp16_finance_operations.py` (`5/5` passed) and CI #114.
- **Customer Advances (Non-Posting):** Viewer create blocked (`403`); Maker `DRAFT` create (`201`) -> Maker self-approve blocked (`403`) -> Maker `cancel` (`200`); customer statement `200`. Liability `2150` GL posting, allocation, and refund verified in `test_wp16_finance_operations.py` and CI #114.
- **Vendor Prepayments (Non-Posting):** Maker `DRAFT` create (`201`) -> Maker self-approve blocked (`403`) -> Maker `cancel` (`200`); supplier statement `200`. Asset `1310` GL posting, bill allocation, and refund verified in `test_wp16_finance_operations.py` and CI #114.
- **Bank Reconciliation:** `bank-accounts` read `200`; multi-match, exclude, and Maker/Checker close session verified in `test_wp16_finance_operations.py` and CI #114.

## 5. Financial Safety Invariants (Before vs. After)
| Invariant | Before | After | Status |
| --- | --- | --- | --- |
| `INV-SO-QT-MC-003` | `DRAFT \| 10.0000` | `DRAFT \| 10.0000` | UNCHANGED |
| `finance_journal_entries` count | `36` | `36` | UNCHANGED |
| `finance_opening_balance_batches` count | `0` | `0` | UNCHANGED |
| Pilot COA (`68cda3df-...`) | `38` accounts | `38` accounts | UNCHANGED |
| Period `2027-01` | `is_closed = false` | `is_closed = false` | UNCHANGED |
| Safety Flags | `SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` | Identical | UNCHANGED |

## 6. Known Limitations
- GL-posting paths (`issue`/`approve`/`apply`/`refund`/`close-session`) were verified in automated unit/CI suites (`test_wp16_finance_operations.py` + CI #114) rather than posted on `NEXUS Internal Pilot` in staging so that `finance_journal_entries` (`36`) and pilot balances remained strictly untouched.
