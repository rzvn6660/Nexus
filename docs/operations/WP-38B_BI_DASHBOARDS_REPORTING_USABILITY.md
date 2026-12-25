# WP-38B — BI, Dashboards, Reporting & Everyday Usability

Date: 2026-12-24
Baseline Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`)
Decision: **`CONDITIONAL PASS`** *(Requested local improvements implemented & verified; **not yet deployed to staging** per WP-38B no-deploy/no-restart restriction, and real accounting activation / production readiness remain separate decisions.)*

> **Safety & Git Restrictions Honored:** Zero deployments, zero staging container restarts, zero database migrations, zero financial postings, zero accounting activation, zero real emails/resets, zero production access, zero commits or pushes. Pre-existing uncommitted WP-37M `infra/staging/docker-compose.staging.yml` preserved untouched.

## 1. Initial Capability Inventory

| Area | Status | Notes |
|---|---|---|
| Overview / Executive Dashboards (`OverviewPage.tsx`) | Implemented | Dual view (`unified_executive` + `classic_telemetry`), KPI statements, revenue/category/inventory charts, `EvidencePanel`, demo-mode banner |
| Analytics & Diagnostics (`AnalyticsPage`, `ForecastsPage`, `InvestigationsPage`) | Implemented | Revenue, profit, expenses, cohorts, RFM, cadence, variance, decomposition, waterfall, correlation/hypothesis tests |
| BI APIs (`/api/v1/bi/{business_id}/*`) | Implemented | `overview`, `customer-performance`, `predictive-trends`, `retention-bridge` (auth `401` enforced) |
| Finance Brain (`FinanceBrainPage.tsx`) | Implemented | 4 grouped categories / 33 tabs, RBAC gating, fail-closed `AccountingReadinessBanner` |
| Data & Ingestion (`ConnectorsPage`, `DataPage`, CSV & PG onboard) | Implemented | `/api/v1/data/ingest/csv`, `/api/v1/analyst/onboard/postgres/ingest` |
| Executive Reporting (`PulsePage`, `EmailNotificationAdapter`) | Implemented | HTML + PDF reporting; external LLM & scheduler remain disabled on staging |
| Password-reset email template | **Defect fixed in WP-38B** | Previously reused `NEXUS PULSE` subject & `Open Interactive Executive Report` button |
| Nginx CSP Report-Only header | **Already live in `infra/docker/nginx.conf`; `frontend/nginx.conf` drifted** | Synced `frontend/nginx.conf` in WP-38B |
| Route-level JS code splitting | Future work | Single `index-CqgSh1iI.js` chunk (`1,156.98 kB` raw / `227.28 kB` gzip) |

## 2. Implemented Improvements (Minimal, Non-Duplicative)

1. **Dedicated NEXUS Password-Reset Email Template (`WP38A-05`)**
   - File: `backend/app/analytics/pulse/notifications/email.py`
   - When `payload.metadata.get("purpose") == "password_reset"`:
     - Subject: `"Reset your NEXUS password"` (replaces `NEXUS Pulse — ...`).
     - Multipart format: `MIMEMultipart("alternative")` with both plain-text and clean NEXUS Account Security HTML.
     - Includes explicit 30-minute expiry notice, safe `"Reset Password"` CTA button, plain-text fallback URL, HTML-escaped link (`html.escape(..., quote=True)`), and ignore-if-unrequested notice.
     - Reuses existing `EmailNotificationAdapter` SMTP/Mailpit transport (zero new dependencies, zero token logging, zero account-existence disclosure).
     - Existing Pulse report emails remain completely unchanged.
   - Regression test added: `test_password_reset_email_uses_dedicated_nexus_template` in `backend/tests/test_wp37_account_recovery.py`.
2. **Nginx Security Header Parity (`WP38A-02`)**
   - File: `frontend/nginx.conf`
   - Synced with `infra/docker/nginx.conf` to include `Permissions-Policy`, `Content-Security-Policy-Report-Only`, and matching `proxy_hide_header` directives on `/api/`, `/docs`, and `/openapi.json`.
   - Enforcing `Content-Security-Policy` and `Strict-Transport-Security` intentionally **NOT** enabled on HTTP-only staging.

## 3. Screens & Workflows Reviewed / Changed

- **Reviewed (unchanged — already complete & tested in WP-30–WP-37):** `App.tsx`, `Sidebar.tsx`, `OverviewPage.tsx`, `FinanceBrainPage.tsx`, `LoginPage.tsx`, `ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx`.
- **Changed:** `backend/app/analytics/pulse/notifications/email.py`, `backend/tests/test_wp37_account_recovery.py`, `frontend/nginx.conf`, `CHANGELOG.md`.

## 4. BI & Reporting Capability Matrix

| Capability | Status | Evidence |
|---|---|---|
| Executive KPI overview & predictive trends | Implemented | `test_phase5_unified_bi.py` (`11/11`, WP-38A) |
| Financial truth & BI reconciliation | Implemented | `test_r2_financial_truth_and_bi.py` (`10/10`, WP-38A) |
| Auth / tenant boundaries on BI & analytics routes | Implemented | `test_sec01_finance_bi_auth.py` (`4/4`) + live `401` probes (WP-38A) |
| CSV & Postgres dataset ingestion | Implemented | `/api/v1/data/ingest/csv`, `/api/v1/analyst/onboard/postgres/ingest` |
| Pulse HTML/PDF reports & notifications | Implemented | `test_pulse_management_intelligence.py` (`12/12`, WP-38B) |
| Continuous scheduled delivery | Staging-gated | `CONTINUOUS_SCHEDULER_AUTOSTART=false` |
| LLM narrative synthesis | Staging-gated | `LLM_ALLOW_EXTERNAL_CALLS=false` |
| Real pilot accounting dashboards | Blocked (external) | Pending signed `WP24-01..03` evidence |

## 5. Security Headers & Live CSP Report-Only Observations

- **Live staging header verified (`http://127.0.0.1:3001/` and `/api/v1/health/live`):**
  ```
  Content-Security-Policy-Report-Only: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; connect-src 'self' ws: wss:; object-src 'none'; frame-ancestors 'self'; base-uri 'self'; form-action 'self';
  ```
- **Headless Playwright CSP audit (`/`, `/login`, `/forgot-password`, `/reset-password` at `1440×900`):**
  - **`CSP_VIOLATION_COUNT=0`**
  - **`PAGE_ERRORS=0`**
  - **`SERVER_5XX=0`**
- **HSTS:** Intentionally NOT enabled on HTTP-only staging (`http://127.0.0.1:3001`); enable only after HTTPS/TLS termination is verified.

## 6. Password-Reset Email Verification

- Unit test (`test_password_reset_email_uses_dedicated_nexus_template`): **`PASS`** (verified `"NEXUS Account Security"`, `"Reset Password"`, expiry text, HTML escaping `&amp;x=&quot;1&quot;`, plain-text fallback, zero `"NEXUS Pulse"` / `"Executive Report"` text, and existing Pulse template preserved).
- **Live staging Mailpit re-test with new template:** **`PENDING DEPLOY`** (not deployed per WP-38B no-deploy/no-restart restriction; prior live Mailpit delivery & reset round-trip verified in WP-37M/WP-37O).

## 7. Test Results

| Check | Result |
|---|---|
| Ruff (`email.py`, `test_wp37_account_recovery.py`) | **`All checks passed!`** (`RUFF_EXIT=0`) |
| `pytest tests/test_wp37_account_recovery.py` | **`10/10` passed** (`3.40s`, `PYTEST_EXIT=0`) |
| `pytest tests/test_pulse_management_intelligence.py` | **`12/12` passed** (prior run in WP-38B) |
| Live Playwright CSP Report-Only check | **`0` violations, `0` page errors, `0` 5xx** |
| `git diff --check` | Clean (LF/CRLF info warnings only) |
| Frontend Vitest / `tsc` / `build` / `npm audit` | Unchanged JS/TS source since WP-38A (`60/60`, `0` errors, `0` vulns) |

## 8. Remaining Gaps & Priorities

- **P1 (external):** `WP24-01..03` signed source documents for real `NEXUS Internal Pilot` accounting activation.
- **P2:** Authenticated CSP violation audit across all internal dashboards/charts before promoting CSP from `Report-Only` to enforcing.
- **P2:** Offsite encrypted backup replication & production TLS/HSTS before any production cutover.
- **P2:** Uncommitted local changes (`infra/staging/docker-compose.staging.yml` from WP-37M + WP-38B files + WP-37I–O / WP-38A–B docs) pending selective commit authorization.
- **P3:** Route-level `React.lazy` code splitting for `index-CqgSh1iI.js` (`1,156.98 kB` raw).

## 9. Final Staging Health & Safety State

- All **6/6** staging containers `healthy` (unchanged digests & `StartedAt`).
- `alembic_version=044_account_recovery`, `users=96`, `finance_journal_entries=36`.
- `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.

## 10. Recommended `WP-38C` Scope

1. Selective commit & push of WP-37M Mailpit compose change + WP-38B template/nginx fixes + WP-37I–O & WP-38A–B reports.
2. Controlled backend-only staging deploy of the WP-38B password-reset email template + live Mailpit visual verification with one synthetic account.
3. Authenticated CSP Report-Only check inside logged-in Overview, Analytics, and Finance Brain screens before planning enforcing CSP.
