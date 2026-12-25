# WP-37L — Authorized Staging Backend Deployment Report

Date: 2026-12-24
Source Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`, `0` tracked working-tree changes)
Verdict: **`CONDITIONAL PASS`** *(Backend deployed cleanly & healthy; live staging Mailpit email delivery round-trip `BLOCKED` because staging SMTP/Mailpit env vars are not configured — not modified per exclusions)*

> **Scope Notice:** **Backend ONLY** (`nexus_backend_staging`) was rebuilt and deployed from `618b61236edd58d1b64bdcad57e40ef4f5365159`. **NO frontend deployment, NO database migration or schema change, NO Mailpit/SMTP/config change, NO real password reset, NO real email delivery, NO scheduler/LLM activation, NO production access, and NO commit or push occurred.**

## 1. Pre-Deployment Verification

| Check | Expected | Actual | Result |
|---|---|---|---|
| Branch / `HEAD` == `origin/main` | `618b61236edd58d1b64bdcad57e40ef4f5365159` | `618b61236edd58d1b64bdcad57e40ef4f5365159` | PASS |
| Tracked working-tree changes | None | None | PASS |
| Staging Alembic revision | `044_account_recovery` | `044_account_recovery` | PASS |
| WP-37I encrypted backup & manifest | Present, SHA-256 `054c7cb4...` | Verified (`match=True`) | PASS |
| `nexus-staging-backend:pre-wp37` | `sha256:0c3a8634...` | Verified (`match=True`) | PASS |
| `nexus-staging-frontend:pre-wp37` | `sha256:8bcd166b...` | Verified (`match=True`) | PASS |
| All 6 staging containers | `running / healthy` | All 6 `running / healthy` | PASS |
| Safety flags | `scheduler=false`, `LLM=false`, `REDIS_FAIL_CLOSED=true` | Confirmed on backend & scheduler | PASS |
| Pre-deploy `SMTP_HOST` / `USE_MAILPIT` | Inspect only | Not set on `nexus_backend_staging` | NOTED |

## 2. Deployment Execution

```powershell
docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build backend
```

- **Exit code:** **`0`** (`COMPOSE_DEPLOY_EXIT=0`).
- **Build highlights:** Built from `618b61236edd58d1b64bdcad57e40ef4f5365159` (`Dockerfile.backend`), installed **`pypdf-7.4.2`** (WP-35 security fix now live in backend image).
- **New backend image manifest list digest:** `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` (config `sha256:b09a0ed205ced6a47b28a92ba9aed7ee90bb7b034a949818008498b166744457`).
- **Health polling:** `healthy` on poll `4` (`BACKEND_DEPLOYED_AND_HEALTHY=True`).
- **Rollback tag preserved:** `nexus-staging-backend:pre-wp37` -> `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932` (not needed; no rollback executed).

## 3. Container Comparison (Pre vs Post)

| Container | Pre ID / Digest | Post ID / Digest | `StartedAt` (Post) | Health | Changed? |
|---|---|---|---|---|---|
| `nexus_backend_staging` | `e8d4c7eb...` / `sha256:0c3a8634...` | `bf5928ae084e318c89d6628a82c9f7592afa92e27d8d6faf965582127b48af0a` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` | `2026-12-24T11:25:48.120355695Z` | `healthy` | **Yes (deployed)** |
| `nexus_frontend_staging` | `75a122cb...` / `sha256:8bcd166b...` | `75a122cbeece8ab982c7048e2e570242e1348a47dbb8a9299bfd8a6b377797c7` / `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` | `2026-12-23T06:56:50.801470089Z` | `healthy` | **No** |
| `nexus_scheduler_staging` | `e092d385...` / `sha256:9f081bf1...` | Identical | `2026-12-21T08:23:29.894557437Z` | `healthy` | No |
| `nexus_postgres_staging` | `20471f9c...` / `sha256:ccc6e83d...` | Identical | `2026-12-21T08:23:29.907128395Z` | `healthy` | No |
| `nexus_redis_staging` | `15f29914...` / `sha256:858f009f...` | Identical | `2026-12-21T08:23:29.889106411Z` | `healthy` | No |
| `nexus_mailpit_local` | `3a51fc47...` / `sha256:9b3a463b...` | Identical | `2026-12-21T08:23:29.890723958Z` | `healthy` | No |

## 4. Database Invariants

| Metric | Pre-Deploy | Post-Deploy (Before Probe) | Post-Probe |
|---|---|---|---|
| `alembic_version` | `044_account_recovery` | `044_account_recovery` | `044_account_recovery` |
| `users` | `96` | `96` | `96` |
| `finance_journal_entries` | `36` | `36` | `36` |
| `finance_journal_lines` | `87` | `87` | `87` |
| `finance_opening_balance_batches` | `0` | `0` | `0` |
| `password_reset_tokens` | `0` | `0` | `0` |
| `auth_recovery_audit_events` | `0` | `0` | `2` (`PASSWORD_RESET_REQUESTED\|2` from the two nonexistent-email probes) |

## 5. Health, Authentication & Account Recovery Verification

| Check | Result |
|---|---|
| `GET /api/v1/health/live` | **`200`** |
| OpenAPI exposes `/api/v1/auth/forgot-password` & `/api/v1/auth/reset-password` | **`True` / `True`** |
| `GET /api/v1/auth/me` (no credentials) | **`401`** |
| `GET /api/v1/auth/me` (invalid Bearer JWT) | **`401`** |
| `GET /api/v1/finance/00000000-0000-0000-0000-000000000000/invoices` (no credentials) | **`401`** |
| Deployed `app.core.auth` contains `_verify_token_version` (definition + both `get_current_user` & `get_optional_current_user`) | **`has_verify_tv=True`, `calls_in_auth=3`** |
| Deployed `pypdf` version | **`7.4.2`** |
| `POST /api/v1/auth/forgot-password` (`wp37l-nonexistent-check@example.test`) | **`202`** generic message: `"If an active account matches that email, a password reset link has been sent."` (`0` reset tokens created) |
| Live staging Mailpit email delivery & full reset/replay/session-invalidation round-trip | **`BLOCKED`** — `SMTP_HOST`, `SMTP_PORT`, `USE_MAILPIT`, `RECOVERY_FROM_EMAIL`, `APP_PUBLIC_URL` are not configured on `nexus_backend_staging` (config untouched per scope). Prior full round-trip passed on disposable PG16 + Mailpit in WP-37E. |

## 6. Safety Flags & Exclusions

- **Backend & Scheduler safety flags:** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- **Exclusions honored:** No frontend deployment (`sha256:8bcd166b...` unchanged), no migration/downgrade, no SMTP/Mailpit config edit, no real password resets, no real emails, no production access, no commit/push.
- **Note on probe:** Two `POST /api/v1/auth/forgot-password` probes with nonexistent `wp37l-nonexistent-check@example.test` (from a transient script typo rerun) wrote `2` `PASSWORD_RESET_REQUESTED` rows to `auth_recovery_audit_events` and `0` rows to `password_reset_tokens`. Zero existing user records or financial records were touched.
