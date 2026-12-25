# WP-38A — Consolidated End-to-End Regression & Quality Assurance Report

Date: 2026-12-24
Deployed Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`; only local tracked diff is authorized WP-37M Mailpit env in `infra/staging/docker-compose.staging.yml`)
Overall Decision: **`CONDITIONAL PASS`** *(Zero P0 defects, `132/132` fresh automated tests passed across backend + frontend, `0` npm vulnerabilities; conditional on external `WP24-01..03` evidence for real accounting activation and deferred production-hardening items below.)*

> **Readiness Separation:**
> - **Internal Staging Application (`http://127.0.0.1:3001`):** Healthy, safe, and verified for controlled internal staging use.
> - **Real `NEXUS Internal Pilot` Accounting Activation:** **`NO-GO`** (blocked on external signed `WP24-01..03` documents).
> - **Production / Public SaaS Readiness:** **Separate decision — NOT claimed by this staging QA report.**

## 1. Phase 1 — Baseline & Environment Verification

| Check | Result | Status |
|---|---|---|
| Branch / `HEAD` == `origin/main` | `main` == `618b61236edd58d1b64bdcad57e40ef4f5365159` | PASS |
| `nexus_frontend_staging` | `eb9e1937...` / `sha256:3625ed0ac8fe575b5b64a8b7abc909b1e894fdbfabc9e7026501098f48533fc4` / `healthy` | PASS |
| `nexus_backend_staging` | `1c8ab29e...` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` / `healthy` | PASS |
| `nexus_scheduler_staging` | `e092d385...` / `sha256:9f081bf1...` / `healthy` | PASS |
| `nexus_postgres_staging` | `20471f9c...` / `sha256:ccc6e83d...` / `healthy` | PASS |
| `nexus_redis_staging` | `15f29914...` / `sha256:858f009f...` / `healthy` (`redis-cli ping` -> `PONG`) | PASS |
| `nexus_mailpit_local` | `3a51fc47...` / `sha256:9b3a463b...` / `healthy` (`172.19.0.7:1025`, isolated) | PASS |
| Safety flags | `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` | PASS |
| Mailpit config (`SMTP_USER`/`SMTP_PASSWORD` unset) | `nexus_mailpit_local:1025`, `USE_MAILPIT=true`, `no-reply@nexus.internal`, `http://127.0.0.1:3001` | PASS |
| `alembic_version` | `044_account_recovery` | PASS |
| DB invariants (unchanged vs WP-37O) | `users=96`, `orgs=111`, `businesses=113`, `journals=36`, `lines=87`, `OB=0`, `tokens=0`, `nonzero_tv=0` | PASS |
| `git diff --check` | Clean (no whitespace/conflict markers) | PASS |

## 2. Phase 2, 4, 5 & 6 — Backend, RBAC, Finance & BI Regression

### Fresh Pytest Runs (`72/72` Passed, `0` Failed)
| Suite | Tests | Result | Area Covered |
|---|---|---|---|
| `tests/test_wp37_account_recovery.py` | `9` | PASS | Forgot/reset, single-use, expiry, rate limit, `token_version`, concurrency |
| `tests/test_r0_finance_authorization_and_identity.py` | `7` | PASS | Auth, tenant isolation, RBAC, Maker/Checker, Viewer denials |
| `tests/test_wp25_synthetic_accounting_simulation.py` | `1` | PASS | Full synthetic GL, AR/AP, VAT, bank, assets, period close |
| `tests/test_wp26_gap_remediation.py` | `3` | PASS | Vendor bill VAT evidence, bank account resolution, Maker/Checker 403 |
| `tests/test_config.py` | `10` | PASS | Environment, safety gates, fail-closed defaults |
| `tests/test_sec01_finance_bi_auth.py` | `4` | PASS | Finance & BI authentication / authorization boundaries |
| `tests/test_phase5_unified_bi.py` | `11` | PASS | Unified BI overview, customer performance, retention bridge, predictive trends |
| `tests/test_r2_financial_truth_and_bi.py` | `10` | PASS | Financial truth invariants & BI metric reconciliation |
| `tests/test_wp16_finance_operations.py` | `5` | PASS | Credit notes, customer advances, vendor prepayments, bank recon |
| `tests/test_pulse_management_intelligence.py` | `12` | PASS | Pulse executive reporting, notifications, governance |
| **Total Backend (fresh in WP-38A)** | **`72`** | **PASS (`0` failed)** | `EXIT=0` (`20.97s` + `17.72s`) |

### BI & Reporting Capability Classification (`328` OpenAPI Routes)
- **Implemented & Tested:** `/api/v1/bi/{business_id}/{overview,customer-performance,predictive-trends,retention-bridge}`, `/api/v1/analytics/{summary,revenue,sales,profit,expenses,inventory,products,customers,cohorts,rfm,cadence,decomposition,variance,timeseries,categories,repeat-purchase,waterfall/gross-to-net,statistics/correlation,statistics/hypothesis}`, retention action lifecycle (`/api/v1/analytics/retention/*`), CSV ingestion (`/api/v1/data/ingest/csv`), Postgres onboarding ingest (`/api/v1/analyst/onboard/postgres/ingest`), Pulse management intelligence & PDF/email reporting.
- **Partially Implemented / Staging-Gated:** External LLM narrative features (`LLM_ALLOW_EXTERNAL_CALLS=false`); continuous scheduled Pulse runs (`CONTINUOUS_SCHEDULER_AUTOSTART=false`).
- **Absent / Not Implemented:** Dedicated `Compliance Officer` RBAC role (current roles: `owner`, `admin`, `maker`, `checker`, `viewer`).

### Live Staging Auth & BI Boundary Probes
| Probe (via Nginx proxy `http://127.0.0.1:3001`) | Status |
|---|---|
| `GET /api/v1/bi/00000000-0000-0000-0000-000000000000/overview` (unauth) | **`401`** |
| `GET /api/v1/analytics/summary` (unauth) | **`401`** |
| `GET /api/v1/analytics/revenue` (unauth) | **`401`** |
| `GET /api/v1/finance/00000000-0000-0000-0000-000000000000/invoices` (unauth) | **`401`** |

## 3. Phase 3 — Frontend Regression

| Check | Exact Result | Status |
|---|---|---|
| `npm test` (Vitest `4.1.12`) | **`10/10` files, `60/60` tests passed** (`4.84s`) | PASS |
| `npx tsc --noEmit` | **`0` errors** (`TSC_EXIT=0`) | PASS |
| `npm run build` (`vite v6.4.6`) | **PASS** (`index-CqgSh1iI.js`, `BUILD_EXIT=0`, `16.68s`) | PASS |
| Live desktop/mobile routes & token strip | Verified in WP-37N (`1440×900` & `390×844`, `0` page errors, `0` 5xx) | PASS (WP-37N) |
| Full `5`-suite `backend/tests/e2e` Playwright | Not re-run in WP-38A (last live disposable PG16 run `5/5` in WP-30L) | SKIPPED (prior PASS) |

## 4. Phase 7 — Security & Dependency Regression

| Check | Result |
|---|---|
| `npm audit --omit=dev` | **`found 0 vulnerabilities`** |
| `npm audit` (all deps incl. dev) | **`found 0 vulnerabilities`** |
| Backend `pypdf` version (live container, WP-37L) | `7.4.2` |
| Python `pip-audit` | Not run in WP-38A (GitHub Dependabot last verified `0` open alerts in WP-38C) |
| Frontend headers (`http://127.0.0.1:3001/`) | `Content-Type: text/html; charset=utf-8`, `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()` |
| API headers (`http://127.0.0.1:3001/api/v1/health/live`) | `Content-Type: application/json; charset=utf-8`, `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` |
| Missing headers (expected on HTTP staging) | `Content-Security-Policy` (empty), `Strict-Transport-Security` (empty; required behind TLS in production) |
| Rate-limit `429` flood test | Skipped on live staging to preserve Redis buckets; covered by `test_wp37_account_recovery.py` |

## 5. Phase 8 — Performance & Reliability (Staging, Modest Load)

| Metric | Result |
|---|---|
| `GET /api/v1/health/live` (5 sequential) | `26, 36, 26, 26, 55 ms` |
| `GET /api/v1/health/live` (8 concurrent) | `8/8` HTTP **`200`**, `MIN=60.2 ms`, `MAX=460.5 ms`, `AVG=291.9 ms` (single uvicorn worker) |
| PostgreSQL `psql` query latency | `3.5 ms` – `36.8 ms` (`alembic_version` `36.8 ms`, `finance_journal_lines` `4.3 ms`) |
| `GET /openapi.json` (`328` routes) | `3,583 ms` |

## 6. Phase 10 — Prioritized Gap & Issue Register

| ID | Sev | Finding / Gap | Affected Component | Business Impact | Recommended Fix | Complexity | Blocks Internal Staging? |
|---|---|---|---|---|---|---|---|
| `WP38A-01` | **P1** | External signed `WP24-01..03` opening balance, bank/GL 1020, and UAE VAT/FTA evidence missing | Real `NEXUS Internal Pilot` | Blocks accounting activation (`NO-GO`) | Business owner supplies signed documents; run controlled Maker/Checker onboarding | External | No (blocks pilot accounting activation only) |
| `WP38A-02` | **P2** | `Content-Security-Policy` and `Strict-Transport-Security` headers absent | `infra/docker/nginx.conf`, `frontend/nginx.conf` | Weaker XSS / downgrade defense for public deployment | Add tested CSP header and enable HSTS at TLS termination | Low–Medium | No (required before public/prod) |
| `WP38A-03` | **P2** | Backups are local-only (`LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION`) | Backup / DR | Single-host disk failure risks staging/pilot backups | Add encrypted offsite replication (S3/R2/GCS WORM) before production | Medium | No (required before prod) |
| `WP38A-04` | **P2** | `infra/staging/docker-compose.staging.yml` holds uncommitted WP-37M Mailpit env edit | Git / Infra config | Repo/staging drift until committed | Review & selectively commit WP-37M config + WP-37I–O docs in dedicated commit gate | Low | No |
| `WP38A-05` | **P3** | Password reset email reuses Pulse HTML template (`NEXUS Pulse — Password Reset Request`, `Open Interactive Executive Report`) | `EmailNotificationAdapter` / `auth_service.py` | Minor user confusion on recovery email wording | Add dedicated password-reset HTML/text template | Low | No |
| `WP38A-06` | **P3** | Dedicated `Compliance Officer` RBAC role not implemented | Auth / RBAC | Only 5 roles exist (`owner`, `admin`, `maker`, `checker`, `viewer`) | Add only if governance requires read-only compliance role | Medium | No |
| `WP38A-07` | **P3** | Single-chunk frontend JS bundle (`index-CqgSh1iI.js`, `1,156.98 kB` raw / `227.28 kB` gzip) | Vite build config | Mild first-load cost | Route-level `React.lazy` code splitting | Low | No |

## 7. Recommended `WP-38B` Scope

1. **Dedicated password-reset email template** (`WP38A-05`) — quick UX win before wider internal testing.
2. **Baseline CSP header** (`WP38A-02`) tested in staging report-only mode first.
3. **Selective commit of WP-37M Mailpit compose change + WP-37I–O / WP-38A operational docs** (`WP38A-04`) once approved.
4. *(Separate track)* Offsite encrypted backup replication (`WP38A-03`) & production TLS/HSTS checklist before any production cutover.

## 8. Safety Confirmation

- Zero staging mutations (no synthetic users created/left over), zero deployments, zero migrations, zero container restarts, zero financial postings, zero accounting activation, zero real emails/resets, zero production access, and zero Git commit/push.
- All 6 staging containers remain healthy at unchanged digests and safety flags.
