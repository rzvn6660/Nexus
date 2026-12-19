# WP-18 — Staging Deployment & Management BI Acceptance Report

Date: 2026-12-19
Deployed Commit: `9b90393c973930f44317669dd68838002e0e4c19`
CI Verification: **NEXUS CI #118 (`50460569082`) — PASSED**
Environment: **NEXUS Staging (`127.0.0.1:8001` / `127.0.0.1:3001` / `nexus_staging_db`)**
Final Decision: **GO — INTERNAL PILOT** (controlled internal/private-network pilot with documented operational procedures)

---

## 1. Pre-Deployment & Backup Verification
- **Git & CI:** Branch `main`, `HEAD == origin/main == 9b90393c973930f44317669dd68838002e0e4c19`, clean tracked working tree, CI #118 (`50460569082`) `completed / success`.
- **Previous Backup Verified:** `backups/staging_pre_wp17/nexus_pilot_20261218_132208.dump.enc` (SHA-256 `A04E4025C64F6119DC5AC93402EA95EFA2A7C5822B78B3A3C85221D06269EC01`).
- **Fresh Pre-WP-18 Encrypted Backup Created:**
  - Archive: `backups/staging_pre_wp18/nexus_pilot_20261219_075610.dump.enc` (`2,243,350` bytes, SHA-256 `299C1DC928ED5A3FDFFECA49951F756992B30256C20B333DF14A10F4A202BC1B`)
  - Manifest: `backups/staging_pre_wp18/nexus_pilot_20261219_075610.manifest.json` (`761` bytes, SHA-256 `1ADA6E66DCD769E85EF221E120E17201AEBED3C405D9D70F7ACECF7CB9D96D3C`)

---

## 2. Deployment & Image Digests
- **Migration:** None required (`alembic_version` remains `043_wp16_finance_operations`).
- **Deployed Services:** Backend & Frontend only (`docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend frontend`). PostgreSQL, Redis, Mailpit, and Scheduler were not restarted.

| Service | Rollback Image (`pre-wp18`) | Deployed Image (`9b90393`) |
| --- | --- | --- |
| `nexus_backend_staging` | `sha256:8ed9a339637d54ece8d91f06cbcf3e5410141114a3c6424a0b7c8bab41639d14` (`nexus-staging-backend:pre-wp18`) | `sha256:0cfa8bbb29a5228d7511227655c8010f38d6fe8d7c46810d13cf9e9f1a839f4b` |
| `nexus_frontend_staging` | `sha256:32396d21b420c212b3f65af4dc69670a32ef7519ac9d301c887ded3a69601cac` (`nexus-staging-frontend:pre-wp18`) | `sha256:446d652a0e2b1e4407c3491159721c3084156b41e55b7df6798d27f828370240` |

**Rollback Commands:**
```powershell
docker tag nexus-staging-backend:pre-wp18 nexus-staging-backend:latest
docker tag nexus-staging-frontend:pre-wp18 nexus-staging-frontend:latest
docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend frontend
```

---

## 3. Runtime Controls & Health
- **All 6 Staging Containers Healthy:** `nexus_backend_staging`, `nexus_frontend_staging`, `nexus_scheduler_staging`, `nexus_postgres_staging`, `nexus_mailpit_local`, `nexus_redis_staging`.
- **HTTP Health:** Backend `/api/v1/health` = `200`; Frontend `/` = `200`.
- **Safety Flags:** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.

---

## 4. Independent SQL/GL Validation & Data Quality (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)
Read-only SQL queries against `nexus_staging_db` matched live `GET /api/v1/finance/intelligence/{id}/management-summary?start_date=2027-01-01&end_date=2027-01-31`, `/data-quality`, `/kpi-catalogue`, and `/budgets`:
- **GL Totals:** `total_dr = 0`, `total_cr = 0` (pilot business has 0 posted journals awaiting opening balance); `revenue`, `cost_of_sales`, `gross_profit`, `operating_expenses`, `operating_profit`, `net_profit`, `cash_and_bank`, `accounts_receivable`, `accounts_payable`, `customer_advances_2150`, `vendor_prepayments_1310`, `working_capital` all return `"0.0000"`.
- **Zero-Denominator Ratios:** `gross_margin_pct`, `operating_margin_pct`, `net_margin_pct`, `current_ratio`, `quick_ratio` all return `null` (`Unavailable` in UI), never synthetic fallbacks.
- **Draft Exclusion:** 2 `DRAFT` invoices (`325.00` AED total) and 2 `DRAFT` bills are excluded from `invoiced_sales_count` (`0`), `invoiced_sales_total` (`0.0000`), and `accounts_receivable` (`0.0000`). Open `sales_pipeline_total = 315.0000`.
- **KPI Catalogue:** 10 KPIs returned with formulas, sources, and limitations.
- **Data Quality (`overall_status: WARN`):**
  - `COA_CONTROL_MAPPINGS` (`WARN`): `Missing control accounts: 2150, 1310` (pilot COA was initialized in WP-9 prior to WP-16 adding `2150`/`1310`).
  - `BALANCED_POSTED_JOURNALS` (`PASS`), `SUBLEDGER_GL_RECONCILIATION` (`PASS`), `BANK_UNRECONCILED_LINES` (`PASS`), `DRAFT_DOCUMENTS_EXCLUDED` (`INFO`).

---

## 5. Tenant Isolation, RBAC & Playwright UI Acceptance
- **RBAC & Tenant Isolation:**
  - `owner`, `admin`, `viewer` all read `management-summary`, `data-quality`, `kpi-catalogue`, `budgets` (`200`).
  - `viewer` mutation (`POST /budgets`) rejected with `403`.
  - Cross-tenant read (`GET /management-summary` on foreign `business_id`) rejected with `403`.
  - Invalid date range (`end_date < start_date`) rejected with `400`.
- **Playwright UI (`/finance` -> `Management BI`, 4 subviews, `AED` formatting, `Unavailable` rendering, date filter refresh, 0 fallback literals):**
  - `owner` (1440x900): `0` console errors, `0` page errors, `0` HTTP 5xx, `0` HTTP 403.
  - `admin` (1440x900): `0` console errors, `0` page errors, `0` HTTP 5xx, `0` HTTP 403.
  - `viewer` (1440x900) & `viewer_mobile` (390x844): `0` page errors, `0` HTTP 5xx; Management BI subviews all pass (`403` logged only on pre-existing `POST /health-radar` on initial `FinanceBrainPage` overview mount, which requires operator permissions).

---

## 6. Before / After Financial Safety Invariants (`nexus_staging_db`)
| Invariant | Before | After | Status |
| --- | --- | --- | --- |
| `alembic_version` | `043_wp16_finance_operations` | `043_wp16_finance_operations` | UNCHANGED |
| `INV-SO-QT-MC-003` | `DRAFT \| 10.0000` | `DRAFT \| 10.0000` | UNCHANGED |
| `finance_journal_entries` | `36` | `36` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| Pilot COA (`68cda3df-...`) | `38` accounts | `38` accounts | UNCHANGED |
| `finance_audit_events` | `248` | `248` | UNCHANGED |
| `2027-01` Period | Open (`is_closed = f`) | Open (`is_closed = f`) | UNCHANGED |
| Pilot Memberships (`owner`/`admin`/`viewer`) | 3 unchanged | 3 unchanged | UNCHANGED |

---

## 7. Known Limitations
- Pilot business COA (`68cda3df-...`) lacks `2150` and `1310` control accounts (surfaced as `WARN` by `COA_CONTROL_MAPPINGS`); add them before recording customer advances or vendor prepayments in the pilot business.
- Pre-existing `FinanceBrainPage` overview tab fires `POST /health-radar` on initial mount, causing a `403` console log for `viewer` users before navigating to `Management BI`.
