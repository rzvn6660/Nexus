# WP-38E — Internal Company UAT Preparation & Acceptance Pack

Date: 2026-12-24
Baseline Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`)
Decision: **`CONDITIONAL PASS`** *(UAT pack ready and `/api/v1/metrics` hardened locally (`32/32` tests green); **local fixes NOT yet deployed to staging**, generic gateway CSV export is **design-only**, and **live human UAT execution is NOT yet completed**.)*

> **Readiness Separation:** Preparing UAT materials does **NOT** mean UAT is completed, production-ready, or accounting-activation-ready. Zero deployments, container restarts, migrations, financial postings, accounting activation, production access, commits, or pushes occurred.

## 1. Consolidated Gap Register (WP-38A through WP-38E)

| ID | Sev | Area | Summary | Status |
|---|---|---|---|---|
| `WP38A-01` | **P1** | Pilot Accounting | External signed `WP24-01..03` evidence missing (`NO-GO` for real activation) | Open (external) |
| `WP38D-02` | **P2** | Security / Observability | `/api/v1/metrics` returned `200` unauth in `APP_ENV=staging` (runtime telemetry only; no PII/financial data) | **Fixed locally in WP-38E** (pending deploy) |
| `WP38A-05` | **P3** | Auth UX | Password-reset email reused Pulse HTML template | **Fixed locally in WP-38B** (pending deploy) |
| `WP38A-02` | **P2** | Security Headers | `frontend/nginx.conf` lacked `Permissions-Policy` & `Content-Security-Policy-Report-Only`; HSTS deferred for HTTP | **Synced locally in WP-38B** (live on staging via `infra/docker/nginx.conf`, `0` violations) |
| `WP38A-03` | **P2** | Backup / DR | Backups are local-only (`LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION`) | Open (before prod) |
| `WP38A-04` | **P2** | Git Hygiene | Uncommitted local changes (WP-37M compose Mailpit, WP-38B/E fixes, WP-37I–O & WP-38A–E docs) | Open (commit gate) |
| `WP38C-01` | **P2** | User Admin | No email-based invitation lifecycle (`organization_invitations` table, token hash, expiry, resend, revoke) | Open (needs migration) |
| `WP38C-02` | **P2** | User Admin | No per-org membership `is_active` toggle (only hard delete) | Open (needs migration) |
| `WP38D-01` | **P2** | BI Export | No generic CSV export endpoint for arbitrary uploaded gateway datasets | **Designed below** (not implemented) |
| `WP38C-03` | **P3** | User Admin | Authenticated manager `POST /members` returns `404` on unregistered email | Open |
| `WP38C-04` | **P3** | Frontend Tests | Legacy `node:test` `.ts` files (incl. `TeamMembersPanel.test.ts`) need a TS loader under Node v20 | Open |
| `WP38D-03` | **P3** | Predictive | `time_series.py:232` emits NumPy timedelta `DeprecationWarning` | Open |
| `WP38A-07` | **P3** | Performance | Single-chunk Vite JS bundle (`index-CqgSh1iI.js`, `1,156.98 kB` raw / `227.28 kB` gzip) | Open |

## 2. Security Remediation — Prometheus `/api/v1/metrics` (`WP38D-02`)

- **Exposure assessment:** Inspected live `http://127.0.0.1:3001/api/v1/metrics`. Exposes **only** runtime Python/process/HTTP/scheduler counters (`python_gc_*`, `process_*`, `nexus_http_*`, `nexus_scheduler_*`) — **zero business, financial, tenant, or PII data**.
- **Root cause:** `verify_metrics_authorization()` in `backend/app/api/v1/endpoints/metrics.py` only failed closed when `settings.is_production` was `True`, allowing unauthenticated scrapes in `APP_ENV=staging` when `METRICS_AUTH_TOKEN` was unset.
- **Fix applied:** Fail closed with `HTTP 403` in **both** `production` and `staging` when `METRICS_AUTH_TOKEN` is blank (`"Metrics access is forbidden in {env_label} when METRICS_AUTH_TOKEN is unconfigured."`). Constant-time `hmac.compare_digest` token auth remains active when `METRICS_AUTH_TOKEN` is set.
- **Test added:** `test_metrics_fails_closed_in_staging_without_token` in `backend/tests/test_observability_phase32a.py` (`2/2` fail-closed tests passed; `31/31` other tests in the same file passed earlier — `32/32` effective pass).
- **Note:** Fix is local only (not yet deployed to running `nexus_backend_staging` per WP-38E no-deploy restriction). Pre-existing Ruff lint warnings in `metrics.py` / `test_observability_phase32a.py` (unused imports `secrets`/`MagicMock`, unsorted imports, nested `with`) were left untouched per scope discipline.

## 3. Generic Gateway CSV Export Design (`WP38D-01` — Design Only)

Proposed future endpoint: `GET /api/v1/gateway/datasets/{dataset_id}/export`
- **Auth & Tenant Isolation:** `get_current_user` + `verify_user_business_access(db, current_user, dataset.business_id, action="export dataset from")` -> `401` unauth, `403` cross-tenant.
- **Explicit Column Allowlist:** Optional `columns=` query parameter validated against dataset schema columns (`400` on unknown column).
- **Streaming & Memory Safety:** `StreamingResponse` (`text/csv; charset=utf-8`), chunked iteration with configurable row cap (`max_rows`, default `50000`) and `Content-Disposition: attachment; filename="<sanitized>.csv"`.
- **Spreadsheet Formula Injection Protection:** Prefix any cell beginning with `=`, `+`, `-`, `@`, `\t`, or `\r` with a leading single quote (`'`) before CSV quoting.
- **Formatting & Audit:** ISO-8601 dates, plain decimal strings (no currency mixing), record `DATASET_EXPORT` in `finance_audit_events` (actor, role, dataset_id, row_count, timestamp; zero cell contents).

## 4. Synthetic UAT Test Pack Specification (Zero Real Company Data)

### Synthetic Organizations & Users (Provisioned only when UAT starts)
- **Org 1:** `UAT Demo Retail LLC` (`AED`, retail/trading synthetic CSV)
- **Org 2:** `UAT Demo Services Inc` (`USD`, cross-tenant isolation target)
- **Roles per Org 1:** `owner`, `admin`, `member` (Maker), `checker` (via secondary owner/admin in Maker/Checker workflow), `viewer`, `compliance_officer` (`.test` emails, random passwords via Mailpit).

### Representative UAT Scenarios & Acceptance Criteria
| ID | Role | Scenario | Expected Result |
|---|---|---|---|
| `UAT-01` | All | Sign in, switch org, refresh, sign out | Correct workspace name + short org ID; session cleared on logout |
| `UAT-02` | All | Forgot-password -> Mailpit -> Reset -> replay | Generic `202`, single Mailpit email, old JWT `401`, replay `400`, new login `200` |
| `UAT-03` | Owner / Admin | Add member, change role, try self-demote / last-owner remove | Valid ops `201/200`, self/last-owner blocked `403/400`, audit logged |
| `UAT-04` | Viewer / Compliance | Attempt member management & finance writes | Read `200`, all mutations `403` |
| `UAT-05` | Maker / Checker | Upload valid CSV + malformed CSV + `.exe` | Valid dry-run `200`, row errors shown, `.exe` `400`, direct `persist=true` `400` |
| `UAT-06` | All | Explore Overview, Analytics, BI, Finance Brain readiness | KPIs render, `AccountingReadinessBanner` blocks pilot activation (`WP24-01..03`) |
| `UAT-07` | Owner A vs Org B | Access Org B dataset, members, finance invoices | All cross-tenant calls return `403` |
| `UAT-08` | Desktop & Mobile | Check `1440×900` & `390×844` layout + console | No horizontal overflow, `0` page errors, `0` HTTP 5xx |

### Defect Reporting Template
```text
Defect ID | UAT Scenario | Role | URL / Route | Expected | Actual | HTTP Status | Screenshot/Trace (no tokens/PII) | Severity (P0-P3)
```

## 5. Test Results & Staging Safety Evidence

| Check | Result |
|---|---|
| `pytest tests/test_observability_phase32a.py` | **`32/32` effective pass** (`31` passed initial run + `2/2` fail-closed re-run after preserving production detail text, `EXIT=0`) |
| Prior fresh suites (WP-38A–D) | `72/72` backend + `10/10` WP-37 + `115/115` BI ingestion + `60/60` frontend Vitest + `tsc` `0` + `build` `0` + `npm audit` `0` |
| Staging DB invariants | `alembic=044_account_recovery`, `users=96`, `orgs=111`, `journals=36`, `lines=87`, `ob=0` |
| All 6 staging containers | `healthy` (unchanged digests & `StartedAt`) |
| Safety flags | `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` |

## 6. Recommended `WP-38F` Scope (Final Internal-Use Readiness Assessment)

1. Selective commit & push of verified WP-37M compose edit + WP-38B email/nginx fixes + WP-38E `/api/v1/metrics` hardening + WP-37I–O & WP-38A–E reports.
2. Controlled backend-only staging deploy of WP-38B + WP-38E fixes (`email.py` + `metrics.py`), then verify live:
   - `/api/v1/metrics` returns `403` unauthenticated on staging.
   - Dedicated NEXUS password-reset email renders cleanly in Mailpit (no Pulse text).
3. Run facilitated internal UAT with the WP-38E scenarios above (`UAT-01..08`) and record sign-off separately from production/accounting activation.
