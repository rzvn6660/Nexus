# WP-38F — Controlled Internal UAT Release Readiness Package

Date: 2026-12-24
Baseline Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`)
Release-Preparation Decision: **`PASS` (Ready for Separately Authorized Commit + Backend-Only Staging Release)**

> **Authorization Boundary Notice:** This package is **preparation and review ONLY**. It does **NOT** authorize or perform a Git commit, push, deployment, container restart, migration, or UAT approval. Each gate in §8 requires its own explicit authorization.

## 1. Readiness Separation Summary

| Gate | Status | Notes |
|---|---|---|
| **Code Readiness** | **`PASS`** | Diff reviewed (`+163 / -6`), `0` secrets, `git diff --check` exit `0` |
| **Git Readiness** | **`PASS`** | Exact `20`-file selective manifest defined; unrelated untracked files excluded |
| **Staging Deployment Readiness** | **`PASS` (Backend Only)** | `nexus_backend_staging` only; frontend already mounts `infra/docker/nginx.conf`; zero DB migration |
| **Live UAT Readiness** | **`PENDING DEPLOY`** | Deploy backend fixes (`email.py`, `metrics.py`), verify live, then execute `UAT-01..08` |
| **Internal-Use Approval** | **`NOT YET GRANTED`** | Requires completed facilitated `UAT-01..08` sign-off |
| **Real Pilot Accounting Activation** | **`NO-GO`** | Blocked externally on signed `WP24-01..03` evidence |
| **Production / Public SaaS** | **Separate Decision** | Out of scope for staging UAT release |

## 2. Exact Git File Manifest (`20` Files — Never `git add -A`)

### Modified Tracked Files (`7`)
| File | Purpose | Test Evidence | Required for Next Backend Deploy? |
|---|---|---|---|
| `backend/app/analytics/pulse/notifications/email.py` | WP-38B dedicated NEXUS HTML + plain-text password-reset email (`html.escape`) | `test_wp37_account_recovery.py` (`10/10`), `test_pulse_management_intelligence.py` (`12/12`), Ruff `0` | **Yes** |
| `backend/app/api/v1/endpoints/metrics.py` | WP-38E fail closed `403` in `staging` when `METRICS_AUTH_TOKEN` is blank | `test_observability_phase32a.py` (`32/32` effective pass) | **Yes** |
| `backend/tests/test_wp37_account_recovery.py` | Unit test for dedicated password-reset email template | `10/10`, Ruff `0` | No (test) |
| `backend/tests/test_observability_phase32a.py` | Unit test for staging `/api/v1/metrics` fail-closed `403` | `2/2` fail-closed re-run (`32/32` effective) | No (test) |
| `frontend/nginx.conf` | Sync `Permissions-Policy` & `Content-Security-Policy-Report-Only` with `infra/docker/nginx.conf` | Live CSP check `0` violations (WP-38B) | No (frontend parity only) |
| `infra/staging/docker-compose.staging.yml` | WP-37M non-secret Mailpit env vars (`nexus_mailpit_local:1025`) | Verified live in WP-37M/37O | Config already live |
| `CHANGELOG.md` | WP-38B & WP-38E changelog entries | Reviewed | No (docs) |

### New Operational Reports (`13`)
- WP-37I–O: `WP-37I_STAGING_BACKUP_IMAGE_CAPTURE.md`, `WP-37J_BACKUP_RESTORE_DRILL.md`, `WP-37K_STAGING_MIGRATION_VERIFICATION.md`, `WP-37L_STAGING_BACKEND_DEPLOYMENT.md`, `WP-37M_STAGING_MAILPIT_VERIFICATION.md`, `WP-37N_STAGING_FRONTEND_DEPLOYMENT.md`, `WP-37O_FULL_STAGING_ACCEPTANCE.md`
- WP-38A–F: `WP-38A_COMPREHENSIVE_REGRESSION_AND_QA.md`, `WP-38B_BI_DASHBOARDS_REPORTING_USABILITY.md`, `WP-38C_ORGANIZATION_ONBOARDING_USER_ADMINISTRATION.md`, `WP-38D_UNIVERSAL_BI_INGESTION_AND_REPORTING.md`, `WP-38E_INTERNAL_UAT_PREPARATION.md`, `WP-38F_CONTROLLED_INTERNAL_UAT_RELEASE_READINESS.md`

*(Unrelated untracked files and pre-existing `WP-38A_PRE_PUSH_REVIEW.md`, `WP-38B_SELECTIVE_COMMIT_PUSH.md`, `WP-38C_POST_PUSH_SECURITY_CI_VERIFICATION.md` are excluded and preserved.)*

## 3. Code Review Findings

- **Password-reset email (`email.py`):** Clean branch on `metadata.purpose == "password_reset"`, `MIMEMultipart("alternative")` with UTF-8 plain-text + HTML, `html.escape(..., quote=True)` prevents HTML injection, zero raw tokens logged, existing Pulse template untouched.
- **Metrics fail-closed (`metrics.py`):** Preserves exact production error string and adds identical `403` fail-closed guard for `APP_ENV=staging` when `METRICS_AUTH_TOKEN` is unset. Constant-time `hmac.compare_digest` unchanged.
- **Nginx parity (`frontend/nginx.conf`):** Matches `infra/docker/nginx.conf` headers and `proxy_hide_header` lines exactly; HSTS remains off on HTTP staging.
- **Secret scan:** `0` hits across `git diff` for passwords, secrets, Stripe keys, private keys, or `SMTP_PASSWORD=`.
- **Pre-existing minor note:** Ruff reported pre-existing unused imports / nested `with` in `metrics.py` (`secrets`) and `test_observability_phase32a.py` (`MagicMock`); intentionally left untouched.

## 4. Regression Evidence Summary (Prior Verified Runs, Unchanged Source)

| Suite | Result |
|---|---|
| `test_wp37_account_recovery.py` | **`10/10`**, Ruff `0` (WP-38B) |
| `test_pulse_management_intelligence.py` | **`12/12`** (WP-38B) |
| `test_observability_phase32a.py` | **`32/32` effective pass** (`31` initial + `2/2` fail-closed re-run, WP-38E) |
| WP-38A backend suite (10 files) | **`72/72`** (WP-38A) |
| WP-38D BI/ingestion suite (11 files) | **`115/115`** (WP-38D) |
| Frontend Vitest / `tsc` / `build` / `npm audit` | **`60/60`**, `0` errors, `0` vulnerabilities (WP-38A) |
| Live CSP Report-Only check | **`0` violations, `0` page errors, `0` 5xx** (WP-38B) |
| `git diff --check` | Exit **`0`** (WP-38F) |

## 5. Staging Deployment & Rollback Plan (Do NOT Execute Yet)

- **Services to deploy:** **`nexus_backend_staging` ONLY** (`nexus_frontend_staging` does **NOT** need redeployment because `infra/docker/nginx.conf` is bind-mounted into staging and already serves the synced headers; **zero DB migration** needed).
- **Pre-deploy tag (after authorization):**
  ```powershell
  docker tag sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920 nexus-staging-backend:pre-wp38f
  ```
- **Deploy command (after authorization):**
  ```powershell
  docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build backend
  ```
- **Immediate post-deploy checks:**
  1. `GET http://127.0.0.1:3001/api/v1/health/live` -> `200`.
  2. `GET http://127.0.0.1:3001/api/v1/metrics` -> **`403`** (was `200`).
  3. One synthetic forgot-password request -> Mailpit email has subject `"Reset your NEXUS password"`, button `"Reset Password"`, zero `"NEXUS Pulse"` text; clean up synthetic user/token/message.
  4. Verify all 6 containers healthy, `alembic=044_account_recovery`, `users=96`, `journals=36`, `lines=87`, `ob=0`, `scheduler=false`, `LLM=false`, `REDIS_FAIL_CLOSED=true`.
- **Rollback command (preserves both `pre-wp38f` and `pre-wp37` tags):**
  ```powershell
  docker tag nexus-staging-backend:pre-wp38f nexus-staging-backend:latest
  docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --no-build backend
  ```

## 6. UAT-01 Through UAT-08 Execution Matrix (NOT Yet Executed)

| ID | Role | Preconditions | Expected Outcome | Pass Criteria |
|---|---|---|---|---|
| `UAT-01` | All | Staging up, synthetic account | Login, org switch, refresh, logout | Correct workspace + short org ID; token revoked on logout |
| `UAT-02` | All | Mailpit active, WP-38B backend deployed | Forgot -> Mailpit -> Reset -> replay | Generic `202`, NEXUS-branded email, old JWT `401`, replay `400` |
| `UAT-03` | Owner / Admin | 2 synthetic users in Org 1 | Add, role update, self/last-owner guard | `201/200`, self/last-owner `403/400`, audit rows logged |
| `UAT-04` | Viewer / Compliance | Member of Org 1 | Attempt member & finance writes | Reads `200`, mutations `403` |
| `UAT-05` | Maker / Checker | Synthetic CSV + `.exe` | Valid dry-run, `.exe`, `persist=true` | Valid `200`, `.exe` & `persist=true` `400` |
| `UAT-06` | All | Logged in | Overview, Analytics, BI, Finance Brain | KPIs render; readiness banner shows `WP24-01..03` blocked |
| `UAT-07` | Owner A vs Org B | 2 synthetic orgs | Cross-tenant members/data/BI/finance | All return `403` |
| `UAT-08` | Desktop & Mobile | `1440×900` & `390×844` | All core routes | No overflow, `0` page errors, `0` 5xx |

## 7. Outstanding Blockers & Required Authorization Gates

- **Open blockers (non-staging):** `WP38A-01` (P1, external `WP24-01..03` for real pilot accounting activation); `WP38C-01` (P2, email-based invitations require migration); `WP38D-01` (P2, generic gateway CSV export design-only); `WP38A-03` (P2, offsite backups before prod).
- **Next explicit authorizations needed (in order):**
  1. **Git Gate:** Selective commit & push of the exact `20` files in §2.
  2. **Staging Deploy Gate:** Backend-only rebuild/deploy (`nexus_backend_staging`) + live `/api/v1/metrics` `403` & Mailpit template check.
  3. **UAT Gate:** Facilitated `UAT-01..08` execution with synthetic data and sign-off.
