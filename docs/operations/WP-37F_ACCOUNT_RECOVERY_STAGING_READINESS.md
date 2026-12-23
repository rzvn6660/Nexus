# WP-37F — Account Recovery Staging Migration Readiness Review

Date: 2026-12-23
Baseline: `main` at `b458ed3f5fc975b127c2f0f8e5f5ebe642f35754` + uncommitted WP-37B/D working tree
Scope: **100% READ-ONLY ASSESSMENT** — zero DB connections, zero migrations applied, zero deployments, zero commits/pushes, zero password resets, zero real emails.

## 1. Executive Decision

**Decision: `CONDITIONAL PASS` — Ready to Be Considered for a Separately Authorized Staging Change**

> **Clear Separation:** This document assesses technical readiness **only**. It is **NOT** authorization to commit, push, apply migration `044_account_recovery`, or deploy to staging or production.

## 2. Migration `044_account_recovery` Safety

- **Chain:** Single Alembic head `044_account_recovery` (revises `043_wp16_finance_operations`).
- **Strictly additive upgrade (no destructive or irreversible operations on existing data):**
  - `users.token_version INTEGER NOT NULL DEFAULT '0'` (verified in WP-37E: existing user `pre044@nexus.test` safely received `0`).
  - Creates `password_reset_tokens` (`UNIQUE ix_password_reset_tokens_token_hash`, `ix_password_reset_tokens_user_id`, `ix_password_reset_tokens_expires_at`, FK `ON DELETE CASCADE`).
  - Creates `auth_recovery_audit_events` (`ix_auth_recovery_audit_events_user_id`, `ix_auth_recovery_audit_events_event_type`, FK `ON DELETE SET NULL`).
- **Downgrade caveat:** `downgrade()` drops `auth_recovery_audit_events`, `password_reset_tokens`, and `users.token_version` (verified cleanly on empty disposable PG16 in WP-37E). **After real password resets occur, downgrading discards reset audit history and `token_version` revocation state** — prefer rolling back application code while leaving the additive schema in place.

## 3. Deployment Compatibility & Required Order

1. **Migration `044` MUST precede backend deployment.** The new backend ORM (`UserIdentity.token_version`) queries `users.token_version`, which fails until `044` is applied. The existing `b3629aa` backend safely ignores the new nullable/defaulted column & tables.
2. **Backend deployment MUST precede frontend deployment.** New `/forgot-password` and `/reset-password` pages depend on `POST /api/v1/auth/forgot-password` and `POST /api/v1/auth/reset-password`.
3. **Existing sessions / legacy JWTs:** Tokens issued before `044` lack the `tv` claim and default to `0` (`_verify_token_version`), remaining valid for users with `token_version == 0` until a password reset occurs — **zero forced logout on deploy**.

## 4. Staging Email Configuration (`WP37F-01` — Unverified / Optional Addition)

- Inspection of `infra/staging/docker-compose.staging.yml` confirmed **`SMTP_HOST`, `SMTP_PORT`, `USE_MAILPIT`, `RECOVERY_FROM_EMAIL`, and `APP_PUBLIC_URL` are NOT yet configured** on `nexus_backend_staging`.
- **Safe default:** Without SMTP env vars, `EmailNotificationAdapter` runs in **mock/sandbox mode** — production SMTP cannot be accidentally activated.
- **To capture staging reset links in `nexus_mailpit_local`**, add these non-secret keys to `backend.environment` in `infra/staging/docker-compose.staging.yml` during the authorized staging deploy:
  - `SMTP_HOST=nexus_mailpit_local` (or Mailpit network alias)
  - `SMTP_PORT=1025`
  - `USE_MAILPIT=true`
  - `RECOVERY_FROM_EMAIL=no-reply@nexus.internal`
  - `APP_PUBLIC_URL=http://127.0.0.1:3001`

## 5. Security, Operations & Rollback Plan

- **Controls verified (WP-37D/37E):** 256-bit CSPRNG token, SHA-256 hash-at-rest, `30-min` TTL, atomic `UPDATE ... WHERE used_at IS NULL` + PG16 `FOR UPDATE` (`['OK', 'REJECTED']`), global `tv` invalidation on both `get_current_user` and `get_optional_current_user`, dual IP + email-hash rate limits, Redis fail-closed, trusted `APP_PUBLIC_URL`, `RAW_TOKEN_LEAK=False`, `202` preserved on delivery errors.
- **Recommended exact staging execution sequence (when separately authorized):**
  1. Selective commit & push of WP-37B/D/E/F files (separate authorization).
  2. Fresh encrypted backup of `nexus_staging_db` + verify SHA-256 & manifest.
  3. Tag current `nexus-staging-backend:pre-wp37` & `nexus-staging-frontend:pre-wp37`.
  4. Apply `alembic upgrade 044_account_recovery` as `nexus_migrator`.
  5. Rebuild & deploy `nexus_backend_staging` (keeping `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`).
  6. Rebuild & deploy `nexus_frontend_staging`.
  7. Verify `/api/v1/health/live`, OpenAPI routes, all 8 baseline financial invariants unchanged, and optional synthetic Mailpit round-trip.
- **Rollback plan:** Restore `pre-wp37` backend/frontend image tags and restart containers (**code rollback**). Keep additive migration `044` in place unless a schema defect requires restoring the pre-WP-37 encrypted backup.

## 6. Change Scope & Unverified Dependencies

- **Tracked modified files (`10`):** `CHANGELOG.md`, `backend/app/api/v1/endpoints/auth.py`, `backend/app/core/auth.py`, `backend/app/models/tenant.py`, `backend/app/services/auth_service.py`, `backend/tests/test_config.py`, `backend/tests/test_postgres_integration_phase30.py`, `frontend/src/App.tsx`, `frontend/src/pages/LoginPage.tsx`, `frontend/src/services/auth.ts`. Zero unintended changes appeared during WP-37E.
- **Unverified dependency:** Actual Mailpit DNS alias/network attachment inside `nexus-staging-network` should be confirmed at deploy time (not accessed in this read-only review).
- **Safety confirmed:** Migration `044` remains **unapplied** to staging and production; `scheduler=false` & `LLM=false` preserved; zero commits, pushes, deploys, resets, or emails.
