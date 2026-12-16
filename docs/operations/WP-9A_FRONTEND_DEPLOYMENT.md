# NEXUS WP-9A — Frontend-Only Staging Deployment Report

**Date:** 2026-12-16  
**Environment:** `nexus-staging` only (`http://127.0.0.1:3001`)  
**Deployed Commit:** `7bf008a0eb30c43bfeaeed710a1c1bb1fc9b7ec3` (`7bf008a` on `main`)  
**Verdict:** **PASS**

---

## 1. Deployment Scope & Image Digest

- **Changed Files Committed (`7bf008a`):**
  - `frontend/src/components/finance/R5AccountingWorkspace.tsx`
  - `CHANGELOG.md`
  - All 22 pre-existing unrelated untracked entries preserved.
- **Pre-Deploy Checks:** `npm run type-check` (`tsc --noEmit`) and `npm run build` (`tsc && vite build`, `14.54s`) passed.
- **Container Recreated (Frontend Only):**
  - `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml build frontend`
  - `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps frontend`
  - `nexus_frontend_staging`: **healthy** (`sha256:06d6aefb80ee1ab0575a07eccc4a2074457ccca13dad46a37c8e14f584cce67b`, config `cf923870c57d12ab39452f67eadfddaa2d79cbcc4362512db78742cfceaf87de`).
  - `nexus_backend_staging`, `nexus_postgres_staging`, `nexus_redis_staging`, `nexus_mailpit_local`, and `nexus_scheduler_staging` were **not** restarted or rebuilt (`Up 47 hours (healthy)`).

---

## 2. Verification Results

| Check | Result | Details |
| :--- | :---: | :--- |
| **Frontend HTTP 200** | **PASS** | `GET http://127.0.0.1:3001` returned HTTP `200` |
| **Owner UI & Default Cutover Date** | **PASS** | Playwright verified Owner login -> `/finance?tab=opening_balances` renders `init-coa-panel`, `coa-cutover-date-input` defaults to `2027-01-01`, `init-coa-btn` is enabled |
| **Confirmation Dialog** | **PASS** | Clicking `init-coa-btn` opens `init-coa-confirm-dialog` displaying business name, currency, and `2027-01-01`; Cancel closes cleanly without calling `/initialize-coa` |
| **Non-Owner RBAC** | **PASS** | Non-owner (`admin`) session sees `"Owner role required to initialize the Chart of Accounts."` and `init-coa-btn` is disabled |
| **Console & HTTP 5xx** | **PASS** | `0` browser console errors, `0` HTTP 5xx responses, `0` `/initialize-coa` requests executed |
| **Safety Flags** | **PASS** | `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false` |
| **Pilot DB State (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)** | **PASS** | `finance_accounts=0`, `finance_accounting_periods=0`, `finance_journal_entries=0`, `finance_opening_balance_batches=0` |

---

## 3. Next Step

The **Initialize Chart of Accounts** button is live on `http://127.0.0.1:3001/finance?tab=opening_balances` for the authorized Owner (`pilot.admin@nexus.local`) to review and execute when ready.
