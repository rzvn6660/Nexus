# WP-17 — Staging Deployment & Post-Deployment Acceptance Report

Date: 2026-12-18  
Deployed Commit: `1140e73d921fde8af82308c42649181262258b9d`  
CI Verification: **NEXUS CI #116 (`50295009922`) — PASSED** (Frontend Build & Typecheck, Backend Test Suite & Smoke Verification + PostgreSQL integration, Playwright Browser E2E)  
Environment: **NEXUS Staging (`127.0.0.1:8001` / `127.0.0.1:3001` / `nexus_staging_db`)**  
Final Decision: **GO — INTERNAL PILOT** (controlled internal/private-network pilot with documented operational procedures)

---

## 1. Pre-Deployment & Backup Verification
- **Git & CI:** Branch `main`, `HEAD == origin/main == 1140e73d921fde8af82308c42649181262258b9d`, clean tracked tree, CI #116 (`50295009922`) `completed / success`.
- **Previous Backup Verified:** `backups/staging_pre_wp16/nexus_pilot_20261218_062441.dump.enc` (SHA-256 `F7B473C51BB5555F1B1099A0ABDAAB2D300F124D0A4C92CE2F07C4032C855D7B`).
- **Fresh Pre-WP-17 Encrypted Backup Created:**
  - Archive: `backups/staging_pre_wp17/nexus_pilot_20261218_132208.dump.enc` (`2,241,300` bytes, SHA-256 `A04E4025C64F6119DC5AC93402EA95EFA2A7C5822B78B3A3C85221D06269EC01`)
  - Manifest: `backups/staging_pre_wp17/nexus_pilot_20261218_132208.manifest.json` (`761` bytes, SHA-256 `D16D26E7BDC78B3656358C383EFC88AB20463A90D5C5C1E0FBAF631FC4DFFBE5`)

## 2. Deployment & Image Digests
- **Migration:** None required (`alembic_version` remains `043_wp16_finance_operations`).
- **Deployed Service:** Backend only (`docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend`). Frontend, PostgreSQL, Redis, Mailpit, and Scheduler were not restarted.

| Service | Previous Image (Tagged `pre-wp17`) | Deployed Image (`1140e73`) |
| --- | --- | --- |
| `nexus_backend_staging` | `sha256:9a15d5b5a276d98a1605171b1b5cf45bcc2c1f016d9854dc436489d817a2d3f4` (`nexus-staging-backend:pre-wp17`) | `sha256:8ed9a339637d54ece8d91f06cbcf3e5410141114a3c6424a0b7c8bab41639d14` |
| `nexus_frontend_staging` | `sha256:32396d21b420c212b3f65af4dc69670a32ef7519ac9d301c887ded3a69601cac` | Unchanged (`sha256:32396d21b420c212b3f65af4dc69670a32ef7519ac9d301c887ded3a69601cac`) |

**Rollback Command (Backend):**
```powershell
docker tag nexus-staging-backend:pre-wp17 nexus-staging-backend:latest
docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend
```

## 3. Post-Deployment Acceptance & Runtime Verification
- **Container & HTTP Health:** All 6 staging containers `healthy`; backend `/api/v1/health` = `200`; frontend `/` = `200`.
- **Safety Flags:** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- **Live Staging Statement & RBAC Check:**
  - `GET /api/v1/finance/68cda3df-76e8-4f09-b7d2-d35a71543b1b/customers/{id}/statement` returned `200` with `total_outstanding = 0.0000` (confirming `DRAFT` invoice `INV-SO-QT-MC-003` is excluded after WP-17 fix).
  - Viewer mutation (`POST /customer-advances`) returned `403`.
  - Cross-tenant read (`GET /credit-notes` on foreign business) returned `403`.
- **Post-Deployment Playwright UI Check (19 routes on `http://127.0.0.1:3001`):** `0` console errors, `0` page errors, `0` HTTP 5xx, `0` fallback literals.
- **Same-Day Partial Allocations, E2E Accounting & Security:** Verified at commit `1140e73` by CI #116 (`50295009922`) and `test_wp17_e2e_finance_acceptance.py` (including same-day partial advance/prepayment allocations, Credit Notes, 3-way matching, Bank Reconciliation close, `1100 AR`, `2010 AP`, `2150`, `1310`, `1020`, and Trial Balance reconciliation).

## 4. Before / After Financial Safety Invariants (`nexus_staging_db`)
| Invariant | Before | After | Status |
| --- | --- | --- | --- |
| `alembic_version` | `043_wp16_finance_operations` | `043_wp16_finance_operations` | UNCHANGED |
| `INV-SO-QT-MC-003` | `DRAFT \| 10.0000` | `DRAFT \| 10.0000` | UNCHANGED |
| `finance_journal_entries` | `36` | `36` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| Pilot COA (`68cda3df-...`) | `38` accounts | `38` accounts | UNCHANGED |
| `finance_audit_events` | `248` | `248` | UNCHANGED |
