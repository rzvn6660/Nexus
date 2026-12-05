# NEXUS — Owner-Authorized CAP-01 Staging Backend Update

**Generated:** 2026-12-05  
**Repository:** `c:\Users\rizvi\nexus`  
**Branch / HEAD:** `feat/phase1g-watermark-migration-rehearsal` @ `bbb1baf`  
**Scope:** Owner-authorized update of `nexus_backend_staging` only to deploy the locally implemented CAP-01 Retention cohort alias (`/api/v1/analytics/retention/cohorts`). PostgreSQL, Redis, Scheduler, Frontend, database volumes, and backups were left completely untouched.

---

## 1. Image Identifiers & Deployment Actions

| Item | Identifier / Action |
|---|---|
| **Previous Image ID** | `sha256:46985dd0ca00db3c5a7ab38d1ee0f604a156f0dccc531e9af9b92c90f1a172a5` (`nexus-staging-backend:latest`, Created `2026-12-04T10:14:03Z`) |
| **Rollback Tag Created** | `nexus-staging-backend:pre-cap01-rollback` (points to exact previous image ID above) |
| **New Image ID** | `sha256:607144c81ce46bce21a5142081d06dcdaf365c0d0bcbc4b19adf0dbb5d5912dc` (config `sha256:ef0bf8fb5de8becaa59fe50d88d009dd1100702fb7490ad156ff6bac644b6402`) |
| **Build Command** | `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml build backend` |
| **Deploy Command** | `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend` |
| **Post-Deploy Container** | `nexus_backend_staging` — `Status=running`, `Health=healthy` |

---

## 2. CAP-01 Endpoint & Authentication Verification

- **OpenAPI Registration:** `GET http://127.0.0.1:8001/openapi.json` -> `200 OK` (`258` paths; `/api/v1/analytics/retention/cohorts` is **`PRESENT`**).
- **Unauthenticated Rejection:** `GET http://127.0.0.1:8001/api/v1/analytics/retention/cohorts` -> **`401 Unauthorized`** (`"Authentication credentials were not provided. Include 'Authorization: Bearer <token>'."`).
- **Authenticated Authorized Request:** `GET /api/v1/analytics/retention/cohorts` (using in-memory JWT for an existing active staging user/business, zero DB writes) -> **`200 OK`**, keys: `['success', 'data', 'evidence']`.
- **Cross-Tenant Isolation:** `GET /api/v1/finance/{other_biz_id}/legacy-cutover/status` -> **`403 Forbidden`** (`"Access denied: You do not have permission to access this business workspace."`).

---

## 3. Four-Pillar Health & Operational Verification

| Pillar / Check | Endpoint | Status | Verified Response Keys / Payload |
|---|---|---|---|
| **Health** | `GET /health`, `GET /api/v1/health` | **200 OK** | `"status":"healthy"`, `"environment":"staging"`, `"dependency_status":"optimal"`, DB `0.78–0.85ms`, Redis connected |
| **Finance Brain** | `GET /api/v1/finance/{biz_id}/legacy-cutover/status` | **200 OK** | `['business_id', 'business_name', 'currency', 'cutover_status', 'ledger_chain_status', 'reconciliation_status', 'quality_gate_status', ...]` |
| **Intelligence** | `GET /api/v1/analytics/profit`, `GET /api/v1/bi/{biz_id}/overview` | **200 OK** | Profit: `['success', 'data', 'evidence']`; Unified BI: `q1_performance`..`q8_evidence_reliability` |
| **Retention (CAP-01)** | `GET /api/v1/analytics/retention/cohorts` | **200 OK** | `['success', 'data', 'evidence']` |
| **Pulse** | `GET /api/v1/pulse/dashboard` | **200 OK** | `['as_of_date', ..., 'kpi_payload', 'insights', ..., 'quality_gate_status', 'ledger_integrity_status', 'security_and_backup_status', 'cross_pillar_alerts']` |
| **Frontend SPA** | `http://127.0.0.1:3001/` (`/`, `/finance-brain`, `/retention`, `/pulse`) | **200 OK** | Served cleanly |

---

## 4. Before / After Data & Backup Comparison

| Metric | Before Update | After Update | Match |
|---|---:|---:|---|
| Businesses | `58` | **`58`** | **Unchanged** |
| Sales | `16,148` | **`16,148`** | **Unchanged** |
| Expenses | `318` | **`318`** | **Unchanged** |
| Journal Entries | `0` | **`0`** | **Unchanged** |
| `UNINITIALIZED_PRE_028_GL` | `58` | **`58`** | **Unchanged** |
| Alembic Migration Head | `040_finance_r5_essential_accounting` | **`040_finance_r5_essential_accounting`** | **Unchanged** |
| Backup Evidence (`nexus_pilot_20261203_153055`) | Verified | **Intact** | **Unchanged** |

---

## 5. Rollback Readiness & Remaining Commissioning Status

- **Rollback Readiness:** `nexus-staging-backend:pre-cap01-rollback` (`sha256:46985dd0ca00...`) remains tagged locally; rollback was **not** needed as all health, security, data-integrity, and four-pillar checks passed.
- **Remaining Pre-Commissioning Items:**
  1. `nexus_frontend_staging` (Up 24h) has not yet been rebuilt with the local CAP-02 UI changes if those are also required in staging.
  2. Git working tree remains uncommitted (`380` entries) awaiting owner authorization for staged group commits.

*Verification complete. Stopped and awaiting owner authorization.*
