# WP-38F-B — Authorized Controlled Release Execution Report

Date: 2026-12-25
Source / Deployed Commit: **`4ce2e5158c7b2dbea9a2d77302902236ad38e4f2`** (`main` == `origin/main`)
Final Decision: **`PASS`** *(Release execution & live staging verification complete; **facilitated human UAT `UAT-01..08` is NOT yet completed**.)*

> **Exclusions Honored:** Zero frontend deployment, zero database migration, zero production access, zero financial postings, zero accounting activation, zero scheduler/LLM activation, zero paid services.

## 1. Selective Commit & Push Verification

- **Baseline:** `main == origin/main == 618b61236edd58d1b64bdcad57e40ef4f5365159`
- **Hash verification:** All `20/20` SHA-256 hashes matched `WP-38F-A_EXECUTION_PREFLIGHT.md` (`ALL_20_HASHES_MATCH=True`).
- **Commit:** **`4ce2e5158c7b2dbea9a2d77302902236ad38e4f2`** — `feat(staging): finalize WP-37 recovery and WP-38 readiness fixes` (`20 files changed, 1320 insertions(+), 6 deletions(-)`).
- **Push:** `618b612..4ce2e51  main -> main` (`git fetch origin` confirmed `LOCAL == REMOTE`, `ALIGNED=True`; first push attempt hit a transient GitHub port 443 connect timeout and succeeded immediately on retry).

### Exact `20` Committed Files
1. `CHANGELOG.md`
2. `backend/app/analytics/pulse/notifications/email.py`
3. `backend/app/api/v1/endpoints/metrics.py`
4. `backend/tests/test_observability_phase32a.py`
5. `backend/tests/test_wp37_account_recovery.py`
6. `frontend/nginx.conf`
7. `infra/staging/docker-compose.staging.yml`
8. `docs/operations/WP-37I_STAGING_BACKUP_IMAGE_CAPTURE.md`
9. `docs/operations/WP-37J_BACKUP_RESTORE_DRILL.md`
10. `docs/operations/WP-37K_STAGING_MIGRATION_VERIFICATION.md`
11. `docs/operations/WP-37L_STAGING_BACKEND_DEPLOYMENT.md`
12. `docs/operations/WP-37M_STAGING_MAILPIT_VERIFICATION.md`
13. `docs/operations/WP-37N_STAGING_FRONTEND_DEPLOYMENT.md`
14. `docs/operations/WP-37O_FULL_STAGING_ACCEPTANCE.md`
15. `docs/operations/WP-38A_COMPREHENSIVE_REGRESSION_AND_QA.md`
16. `docs/operations/WP-38B_BI_DASHBOARDS_REPORTING_USABILITY.md`
17. `docs/operations/WP-38C_ORGANIZATION_ONBOARDING_USER_ADMINISTRATION.md`
18. `docs/operations/WP-38D_UNIVERSAL_BI_INGESTION_AND_REPORTING.md`
19. `docs/operations/WP-38E_INTERNAL_UAT_PREPARATION.md`
20. `docs/operations/WP-38F_CONTROLLED_INTERNAL_UAT_RELEASE_READINESS.md`

## 2. Backend-Only Staging Deployment & Rollback Tags

- **Command:** `docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build backend`
- **New backend container:** `6e55c4a0d595d3437345f7eb36001df03604e72005dbc6715a1bb74d10987d33`
- **New backend image digest:** **`sha256:c70152251b7e2f78485f4107e581c3dca971e891f49fcf5c97924bbc618b9262`** (config `sha256:e1530228...`, `healthy` on poll `5`).
- **Rollback status:** None needed. Preserved tags:
  - `nexus-staging-backend:pre-wp38f` -> `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920`
  - `nexus-staging-backend:pre-wp37` -> `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932`
  - `nexus-staging-frontend:pre-wp37` -> `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd`

## 3. Live Post-Deployment Verification (via `http://127.0.0.1:3001/api/v1`)

| Check | Exact Result | Status |
|---|---|---|
| `GET /api/v1/health/live` | **`200`** | PASS |
| `GET /api/v1/metrics` (unauth, `METRICS_AUTH_TOKEN` unset) | **`403`** (`"Metrics access is forbidden in staging when METRICS_AUTH_TOKEN is unconfigured."`) | PASS |
| `GET /api/v1/auth/me` (no creds / bad JWT) | **`401` / `401`** | PASS |
| `GET /api/v1/finance/00000000-0000-0000-0000-000000000000/invoices` | **`401`** | PASS |
| Mailpit dedicated NEXUS password-reset email | **`1` message**, `Subject: "Reset your NEXUS password"`, `From: no-reply@nexus.internal`, `NO_PULSE=True`, `HASH_ONLY=True`, `RAW_IN_LOGS=False` | PASS |
| Full recovery round-trip (`wp38fb.synth.*@nexus.test`) | `reset=200`, `old_jwt=401`, `replay=400`, `fresh_login=200` | PASS |
| Synthetic cleanup | `CLEANUP_SYNTH=PASS` (user, token & Mailpit msg removed; audit history preserved) | PASS |

## 4. Final Container, Flag & Database Invariants

| Container | ID | Image Digest | `StartedAt` | Health | Changed? |
|---|---|---|---|---|---|
| `nexus_backend_staging` | `6e55c4a0...` | `sha256:c7015225...` | `2026-12-25T05:45:26.489171728Z` | `healthy` | **Yes (deployed)** |
| `nexus_frontend_staging` | `eb9e1937...` | `sha256:3625ed0a...` | `2026-12-24T12:21:01.24932134Z` | `healthy` | **No** |
| `nexus_scheduler_staging` | `e092d385...` | `sha256:9f081bf1...` | `2026-12-21T08:23:29.894557437Z` | `healthy` | No |
| `nexus_postgres_staging` | `20471f9c...` | `sha256:ccc6e83d...` | `2026-12-21T08:23:29.907128395Z` | `healthy` | No |
| `nexus_redis_staging` | `15f29914...` | `sha256:858f009f...` | `2026-12-21T08:23:29.889106411Z` | `healthy` | No |
| `nexus_mailpit_local` | `3a51fc47...` | `sha256:9b3a463b...` | `2026-12-21T08:23:29.890723958Z` | `healthy` | No |

- **Database invariants:** `alembic=044_account_recovery`, `users=96`, `orgs=111`, `businesses=113`, `journals=36`, `lines=87`, `ob=0`, `tokens=0`, `nonzero_tv=0`.
- **Safety & Mailpit flags:** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`, `SMTP_HOST=nexus_mailpit_local`, `SMTP_PORT=1025`, `USE_MAILPIT=true`, `RECOVERY_FROM_EMAIL=no-reply@nexus.internal`, `APP_PUBLIC_URL=http://127.0.0.1:3001`.
- **Regression evidence:** Prior WP-38F-A preflight on exact committed source passed **`54/54` pytest** & Ruff (`0` issues).

## 5. Status Separation

- **Release Execution (`4ce2e51` + backend deploy):** **`PASS`**.
- **Facilitated Internal UAT (`UAT-01..08`):** Ready to begin — **NOT yet completed**.
- **Real `NEXUS Internal Pilot` accounting activation:** **`NO-GO`** (external `WP24-01..03`).
- **Production / public SaaS:** Separate decision.
