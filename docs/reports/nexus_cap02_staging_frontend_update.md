# NEXUS — Owner-Authorized CAP-02 Staging Frontend Update

**Generated:** 2026-12-05  
**Repository:** `c:\Users\rizvi\nexus`  
**Branch / HEAD:** `feat/phase1g-watermark-migration-rehearsal` @ `bbb1baf`  
**Scope:** Owner-authorized update of `nexus_frontend_staging` only to deploy the CAP-02 read-only Legacy GL Cutover status/readiness interface (`Finance Brain → R5 Accounting Workspace`). Backend, PostgreSQL, Redis, Scheduler, volumes, and backups were left completely untouched.

---

## 1. Image Identifiers, Build & Deployment Actions

| Item | Identifier / Action |
|---|---|
| **Previous Frontend Image ID** | `sha256:b69880a97351be04289f7fcf5044df969b9609c98deb961cc54e6af26f05fc0b` (`nexus-staging-frontend:latest`, Created `2026-12-03T15:56:49Z`) |
| **Rollback Tag Created** | `nexus-staging-frontend:pre-cap02-rollback` (points to exact previous image ID above) |
| **Build Command** | `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml build frontend` |
| **Build Result** | `tsc && vite build` succeeded in `16.9s` (`2341` modules transformed; bundle `dist/assets/index-DsVN2p1h.js`) |
| **New Frontend Image ID** | `sha256:8bcd1f65b6581155c137386824c3c47d46d553d70404b262d692bbf20e92eeae` (config `sha256:0fa52388dc8041f562124954de335b4da2ee3f46f4e8258bb232645b4eb58314`) |
| **Deploy Command** | `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps frontend` |
| **Post-Deploy Container** | `nexus_frontend_staging` — `Status=running`, `Health=healthy` |

---

## 2. CAP-02 Implementation & Read-Only Safety Verification

- **Components & Dependencies:** `frontend/src/components/finance/R5AccountingWorkspace.tsx` (lines 255–274) fetches `getLegacyCutoverStatus` via `frontend/src/services/financeIntelligence.ts` (`GET /api/v1/finance/{business_id}/legacy-cutover/status`) and renders the read-only `Legacy GL Cutover Status` banner on the `opening_balances` tab (`cutover_status`, `reconciliation_status`, `quality_gate_status`, and `required_actions`).
- **Strictly Read-Only UI:** While `financeIntelligence.ts` exports `initializeLegacyCoa` as a typed service helper, `R5AccountingWorkspace.tsx` renders **no button or UI action** to invoke `initializeLegacyCoa`, clear Quality Gates, or trigger automatic journal posting.
- **Deployed Bundle Verification (`http://127.0.0.1:3001/`):** Serves `index-DsVN2p1h.js` (`Contains Legacy GL Cutover Status: True`, `Contains legacy-cutover/status: True`).

---

## 3. UI, Proxy & Four-Pillar Verification

| Check | Target | Result |
|---|---|---|
| **Frontend SPA Routes** | `http://127.0.0.1:3001/` (`/`, `/finance-brain`, `/retention`, `/pulse`) | **200 OK** |
| **Nginx -> Backend Health** | `GET http://127.0.0.1:3001/api/v1/health` | **200 OK** |
| **Nginx -> CAP-01 Unauth** | `GET http://127.0.0.1:3001/api/v1/analytics/retention/cohorts` | **401 Unauthorized** |
| **Nginx -> CAP-02 Unauth** | `GET http://127.0.0.1:3001/api/v1/finance/{biz}/legacy-cutover/status` | **401 Unauthorized** |
| **Blocked Readiness Payload** | Authorized `GET /api/v1/finance/{biz}/legacy-cutover/status` | `cutover_status: UNINITIALIZED_PRE_028_GL`, `quality_gate_status: BLOCKED`, `reconciliation_status: UNINITIALIZED_PRE_028_GL`, `historical_records_fabricated: False` |
| **All 5 Staging Containers** | `frontend`, `backend`, `scheduler`, `postgres`, `redis` | All **5 healthy** |

*(Four-pillar authenticated API checks — Finance Brain, Intelligence, Retention CAP-01, Pulse, and Cross-Tenant `403` denial — were verified `200`/`403` against the unchanged `nexus_backend_staging` container in the immediately preceding CAP-01 step.)*

---

## 4. Security & Financial Integrity Checks

- **Authentication & Cross-Tenant Isolation:** Unauthenticated requests via Nginx (`:3001/api/v1/...`) rejected with `401`; cross-tenant access returns `403`.
- **Database Counts (Unchanged):** `58` businesses, `16,148` sales, `318` expenses, `0` journal entries, `58/58` `UNINITIALIZED_PRE_028_GL`, Alembic head `040_finance_r5_essential_accounting`.
- **Backup Evidence (`nexus_pilot_20261203_153055`):** Intact.

---

## 5. Rollback Readiness & Remaining Commissioning Status

- **Rollback Readiness:** `nexus-staging-frontend:pre-cap02-rollback` (`sha256:b69880a97351...`) remains tagged locally; rollback was **not** needed as all build, health, bundle, proxy, and data-integrity checks passed.
- **Remaining Commissioning Items:**
  1. Both `nexus_backend_staging` (CAP-01) and `nexus_frontend_staging` (CAP-02) are now updated and healthy in staging; controlled staging is aligned with the verified local working tree.
  2. Git working tree remains uncommitted (`381` entries) awaiting owner authorization for staged group commits and any Phase 9 commissioning decision.

*Verification complete. Stopped and awaiting further owner authorization.*
