# WP-38F-A — Selective Commit/Push & Backend Deployment Preflight

Date: 2026-12-24
Branch / Baseline: `main` == `origin/main` == `618b61236edd58d1b64bdcad57e40ef4f5365159`
Verdict: **`PASS` (Preflight Complete — Zero Execution Performed)**

> **Restriction Confirmation:** Zero commits, zero pushes, zero deployments, zero container restarts, zero migrations, zero production access, zero accounting activation, and zero financial postings were performed.

## 1. Phase 1 — Exact `20`-File Manifest & SHA-256 Hashes

| # | Path | Bytes | SHA-256 |
|---|---|---:|---|
| 1 | `CHANGELOG.md` | `53984` | `51904ea10bc37a06d172be6c744e488295d08b60afb42796095fa4e26e6ebacf` |
| 2 | `backend/app/analytics/pulse/notifications/email.py` | `14405` | `e6ea2386e291efb4b18b19ac1c6909a4c91c6eba89919c83972f51352826cf0c` |
| 3 | `backend/app/api/v1/endpoints/metrics.py` | `3513` | `aec28c2d939ee31c9e83b91eb35d74f2b997dab1f2ea1019ed62edbf2f02a144` |
| 4 | `backend/tests/test_observability_phase32a.py` | `26021` | `7f161e53a44b1b42bd1853019c80ba525377535cf9071d24fa4a0f95c29326b8` |
| 5 | `backend/tests/test_wp37_account_recovery.py` | `15248` | `92d2a107f7bd58698f9be83624b86d4e7f18a77cdcc194bd9de62952e548b2b9` |
| 6 | `frontend/nginx.conf` | `5095` | `df3fa0f62882381d178fbdc425c32e3c0437816a317601a9939e0c225c187efa` |
| 7 | `infra/staging/docker-compose.staging.yml` | `9318` | `19b63dbd017c07a8382ab526a1fbadaf3d9b44fbd5a70226f23b7517a475860d` |
| 8 | `docs/operations/WP-37I_STAGING_BACKUP_IMAGE_CAPTURE.md` | `6991` | `495e2953a0ab5686562dbaf76685c7aaddf7a31161a28fa046a8d9bae87d64b2` |
| 9 | `docs/operations/WP-37J_BACKUP_RESTORE_DRILL.md` | `6435` | `2a60c4df55c795feb9cc1944b82c3d6697a4b9f53c9c82e04e557004afba0929` |
| 10 | `docs/operations/WP-37K_STAGING_MIGRATION_VERIFICATION.md` | `6841` | `39a94038e82d3b46929598c8755b91c2947d30c7650c2275cc2674bf3a6fff2a` |
| 11 | `docs/operations/WP-37L_STAGING_BACKEND_DEPLOYMENT.md` | `6388` | `825d96f3dce2e0215e7f2c155580ac2e0bd5fefd1bbd11975869778d81bbc154` |
| 12 | `docs/operations/WP-37M_STAGING_MAILPIT_VERIFICATION.md` | `5237` | `4d1eacee782f6adea9c407f741e130da6ed55bc41fa3843703f5b76951ce0f2d` |
| 13 | `docs/operations/WP-37N_STAGING_FRONTEND_DEPLOYMENT.md` | `5753` | `4ca0b5d9ceafaf55f55513a1af3e833741aa600f478a2e1feef4a8521b4a82a3` |
| 14 | `docs/operations/WP-37O_FULL_STAGING_ACCEPTANCE.md` | `6467` | `fda085287e1f43ead04ed2bdcc33b8445ae7d3b6a994fc5762c63102d2108cb2` |
| 15 | `docs/operations/WP-38A_COMPREHENSIVE_REGRESSION_AND_QA.md` | `10590` | `023cfddc514b966712da6c8cb6e2f8700a1e101746d83d4a97ecc25871b13237` |
| 16 | `docs/operations/WP-38B_BI_DASHBOARDS_REPORTING_USABILITY.md` | `8474` | `074a406e635a9c95365c43c881cce58510f32cc2567532116be8bcbe1f11e9fe` |
| 17 | `docs/operations/WP-38C_ORGANIZATION_ONBOARDING_USER_ADMINISTRATION.md` | `9487` | `85b58cf34fb7411fa7766f68b6ad06006f43ae7654767c593a3ac4f0a9d9ac5d` |
| 18 | `docs/operations/WP-38D_UNIVERSAL_BI_INGESTION_AND_REPORTING.md` | `6830` | `bfb176f5b78874ff35a2a61556d22f3ecfb48e452c6a93c69b8ad47651eb4e67` |
| 19 | `docs/operations/WP-38E_INTERNAL_UAT_PREPARATION.md` | `8624` | `b2c3273fcf19d1cc9737b7f955382683ac85c05c8a946351640836eb88501ccf` |
| 20 | `docs/operations/WP-38F_CONTROLLED_INTERNAL_UAT_RELEASE_READINESS.md` | `8900` | `d159992543a24041ccad19efeb27c35ed300708ee4999469cbf60da47e25fcde` |

- `git diff --check`: **Exit `0`** (no whitespace/conflict errors).
- Secret scan: **`0`** hits (verified in WP-38F).
- Exact match to WP-38F manifest; zero unrelated files included.

## 2. Phase 2 — Test & Lint Preflight

| Check | Result |
|---|---|
| `ruff check app/analytics/pulse/notifications/email.py tests/test_wp37_account_recovery.py` | **`All checks passed!`** (`RUFF_WP38B_EXIT=0`) |
| `pytest tests/test_wp37_account_recovery.py tests/test_observability_phase32a.py tests/test_pulse_management_intelligence.py -q` | **`54 passed, 0 failed`** (`98.90s`, `PYTEST_EXIT=0`) |
| `git diff --check` | **Exit `0`** |

*(Pre-existing Ruff warnings in `metrics.py` & `test_observability_phase32a.py` documented in WP-38E/F, intentionally not refactored.)*

## 3. Phase 3 — Staging Preflight

- **Containers (6/6 `running / healthy`):**
  - `nexus_frontend_staging`: `eb9e1937...` / `sha256:3625ed0ac8fe575b5b64a8b7abc909b1e894fdbfabc9e7026501098f48533fc4`
  - `nexus_backend_staging`: `1c8ab29e...` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920`
  - `nexus_scheduler_staging`, `nexus_postgres_staging`, `nexus_redis_staging`, `nexus_mailpit_local`: all `healthy`
- **Rollback tags:** `nexus-staging-backend:pre-wp37` (`sha256:0c3a8634...`), `nexus-staging-frontend:pre-wp37` (`sha256:8bcd166b...`).
- **Mailpit TCP:** **`MAILPIT_TCP_OK 172.19.0.7 1025`** (`SMTP_HOST=nexus_mailpit_local`, `USE_MAILPIT=true`, no `SMTP_USER`/`SMTP_PASSWORD`).
- **Safety flags:** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- **DB invariants:** `alembic=044_account_recovery`, `users=96`, `orgs=111`, `businesses=113`, `journals=36`, `lines=87`, `ob=0`, `tokens=0`.

## 4. Phase 4 — Authorized Execution Sequence (Do NOT Run Until Authorized)

```powershell
# 1. Selective staging (exact 20 files — never git add -A)
git add -- CHANGELOG.md backend/app/analytics/pulse/notifications/email.py backend/app/api/v1/endpoints/metrics.py backend/tests/test_observability_phase32a.py backend/tests/test_wp37_account_recovery.py frontend/nginx.conf infra/staging/docker-compose.staging.yml docs/operations/WP-37I_STAGING_BACKUP_IMAGE_CAPTURE.md docs/operations/WP-37J_BACKUP_RESTORE_DRILL.md docs/operations/WP-37K_STAGING_MIGRATION_VERIFICATION.md docs/operations/WP-37L_STAGING_BACKEND_DEPLOYMENT.md docs/operations/WP-37M_STAGING_MAILPIT_VERIFICATION.md docs/operations/WP-37N_STAGING_FRONTEND_DEPLOYMENT.md docs/operations/WP-37O_FULL_STAGING_ACCEPTANCE.md docs/operations/WP-38A_COMPREHENSIVE_REGRESSION_AND_QA.md docs/operations/WP-38B_BI_DASHBOARDS_REPORTING_USABILITY.md docs/operations/WP-38C_ORGANIZATION_ONBOARDING_USER_ADMINISTRATION.md docs/operations/WP-38D_UNIVERSAL_BI_INGESTION_AND_REPORTING.md docs/operations/WP-38E_INTERNAL_UAT_PREPARATION.md docs/operations/WP-38F_CONTROLLED_INTERNAL_UAT_RELEASE_READINESS.md

# 2. Verify staged diff & file count == 20
git diff --cached --name-only
git diff --cached --check

# 3. Commit
git commit -m "fix(security,auth): harden staging metrics and password reset email"

# 4. Push to origin/main
git push origin main

# 5. Tag current live backend for rollback, then deploy backend ONLY
docker tag sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920 nexus-staging-backend:pre-wp38f
docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build backend

# 6. Post-deployment checks
# - GET http://127.0.0.1:3001/api/v1/health/live -> 200
# - GET http://127.0.0.1:3001/api/v1/metrics -> 403 (fail-closed)
# - Synthetic forgot-password -> Mailpit subject "Reset your NEXUS password", zero "NEXUS Pulse"
# - Confirm 6/6 healthy, frontend sha256:3625ed0a... unchanged, DB 044_account_recovery & invariants unchanged

# 7. Rollback (only if needed)
docker tag nexus-staging-backend:pre-wp38f nexus-staging-backend:latest
docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --no-build backend
```
