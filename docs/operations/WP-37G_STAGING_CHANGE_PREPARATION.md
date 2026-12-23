# WP-37G — Controlled Staging Change Package (WP-37 Account Recovery)

Date: 2026-12-23
Branch / Baseline: `main` == `origin/main` == **`b458ed3`** (`b458ed3f5fc975b127c2f0f8e5f5ebe642f35754`)
Decision: **`PASS` (Package Prepared & Reviewable — Execution Is NOT Authorized)**

> **Authorization Notice:** Approval of this preparation package does **NOT** authorize any commit, push, backup, image tag, migration, config edit, or deployment. Each gate in §6 requires its own explicit authorization.

## 1. Git Changeset (Selective — Never `git add -A`)

### Exact WP-37A–G Files (`22` files)
**Modified tracked files (`10`):**
1. `CHANGELOG.md`
2. `backend/app/api/v1/endpoints/auth.py`
3. `backend/app/core/auth.py`
4. `backend/app/models/tenant.py`
5. `backend/app/services/auth_service.py`
6. `backend/tests/test_config.py`
7. `backend/tests/test_postgres_integration_phase30.py`
8. `frontend/src/App.tsx`
9. `frontend/src/pages/LoginPage.tsx`
10. `frontend/src/services/auth.ts`

**New WP-37 source, migration & test files (`5`):**
11. `backend/alembic/versions/044_account_recovery.py`
12. `backend/tests/test_wp37_account_recovery.py`
13. `frontend/src/pages/ForgotPasswordPage.tsx`
14. `frontend/src/pages/ResetPasswordPage.tsx`
15. `frontend/src/utils/wp37.test.ts`

**New WP-37 documentation files (`7`):**
16. `docs/operations/WP-37A_ACCOUNT_RECOVERY_DESIGN.md`
17. `docs/operations/WP-37B_ACCOUNT_RECOVERY_IMPLEMENTATION.md`
18. `docs/operations/WP-37C_ACCOUNT_RECOVERY_SECURITY_REVIEW.md`
19. `docs/operations/WP-37D_ACCOUNT_RECOVERY_SECURITY_FIXES.md`
20. `docs/operations/WP-37E_ACCOUNT_RECOVERY_INTEGRATION_VERIFICATION.md`
21. `docs/operations/WP-37F_ACCOUNT_RECOVERY_STAGING_READINESS.md`
22. `docs/operations/WP-37G_STAGING_CHANGE_PREPARATION.md`

### Proposed Commit Command (Do NOT Run Without Authorization)
```powershell
git add -- CHANGELOG.md backend/app/api/v1/endpoints/auth.py backend/app/core/auth.py backend/app/models/tenant.py backend/app/services/auth_service.py backend/tests/test_config.py backend/tests/test_postgres_integration_phase30.py frontend/src/App.tsx frontend/src/pages/LoginPage.tsx frontend/src/services/auth.ts backend/alembic/versions/044_account_recovery.py backend/tests/test_wp37_account_recovery.py frontend/src/pages/ForgotPasswordPage.tsx frontend/src/pages/ResetPasswordPage.tsx frontend/src/utils/wp37.test.ts docs/operations/WP-37A_ACCOUNT_RECOVERY_DESIGN.md docs/operations/WP-37B_ACCOUNT_RECOVERY_IMPLEMENTATION.md docs/operations/WP-37C_ACCOUNT_RECOVERY_SECURITY_REVIEW.md docs/operations/WP-37D_ACCOUNT_RECOVERY_SECURITY_FIXES.md docs/operations/WP-37E_ACCOUNT_RECOVERY_INTEGRATION_VERIFICATION.md docs/operations/WP-37F_ACCOUNT_RECOVERY_STAGING_READINESS.md docs/operations/WP-37G_STAGING_CHANGE_PREPARATION.md
git diff --cached --check
git commit -m "feat(auth): add secure password reset and global session invalidation"
git push origin main
```
*(All unrelated pre-existing untracked files — `.agents/`, `backend/reports/`, `skills/`, `subagents/`, `phase4c_*.txt`, `docs/reports/nexus_*.md`, `WP-11..WP-34A`, `WP-38*` — excluded and preserved.)*

## 2. Staging Backup Plan (Do NOT Execute Yet)

- **Target container / DB:** `nexus_postgres_staging` / `nexus_staging_db` (`127.0.0.1:5433`).
- **Approved mechanism:** Existing `scripts/backup_encrypted_pilot.py` (AES-256-GCM encryption via key file `~/.nexus/staging_pr2_backup.key`; never print key or password).
- **Exact command (after explicit Backup Authorization):**
  ```powershell
  backend\.venv\Scripts\python.exe scripts/backup_encrypted_pilot.py --output-dir backups/staging_pre_wp37
  ```
- **Verification criteria:** Confirm non-zero `.dump.enc` file, manifest generated, SHA-256 checksum recorded, and AES-GCM decryption check succeeds against a disposable target before proceeding. **STOP if backup fails or cannot be verified.**

## 3. Image & Rollback Plan (Do NOT Execute Yet)

*(Digests recorded from last live staging inspection in WP-34; re-confirm immediately before tagging.)*

| Service | Current Image Digest | Proposed Pre-Change Tag |
|---|---|---|
| `nexus_backend_staging` | `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932` (`b3629aa`) | `nexus-staging-backend:pre-wp37` |
| `nexus_frontend_staging` | `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` (`f25eda7`) | `nexus-staging-frontend:pre-wp37` |

- **Tag commands (after Image-Tag Authorization):**
  ```powershell
  docker tag nexus-staging-backend:latest nexus-staging-backend:pre-wp37
  docker tag nexus-staging-frontend:latest nexus-staging-frontend:pre-wp37
  ```
- **Code rollback commands (preferred over DB downgrade after any real recovery activity):**
  ```powershell
  docker tag nexus-staging-backend:pre-wp37 nexus-staging-backend:latest
  docker tag nexus-staging-frontend:pre-wp37 nexus-staging-frontend:latest
  docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --no-build backend frontend
  ```
- **Database downgrade caveat:** `044 → 043` drops `users.token_version`, `password_reset_tokens`, and `auth_recovery_audit_events`. Do **not** run downgrade after real reset activity; prefer code rollback while retaining the additive schema.

## 4. Migration Plan (`043_wp16_finance_operations` → `044_account_recovery`)

- **Order rule:** Run **strictly BEFORE** deploying the new backend image.
- **Exact command (after Migration Authorization — uses `nexus_migrator` inside staging network; password loaded via env file, never printed):**
  ```powershell
  docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml run --rm --no-deps backend alembic upgrade 044_account_recovery
  ```
- **Post-migration checks:** `alembic current` == `044_account_recovery`; existing users have `token_version = 0`; `password_reset_tokens` & `auth_recovery_audit_events` exist with expected unique/FK constraints; all 8 baseline financial invariants unchanged.

## 5. Deployment Order & Optional Mailpit Diff (Do NOT Apply Yet)

1. **Backend first** (`--no-deps --build backend`):
   ```powershell
   docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build backend
   ```
   Verify `GET /api/v1/health/live` (`200`), OpenAPI includes `/api/v1/auth/forgot-password` & `/api/v1/auth/reset-password`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
2. **Frontend second** (`--no-deps --build frontend`):
   ```powershell
   docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build frontend
   ```
   Verify `/nginx-health` (`200 healthy`), `Content-Type` includes `charset=utf-8` (from WP-36), `/forgot-password` & `/reset-password` render cleanly, `0` HTTP 5xx, all 8 DB invariants unchanged (`36` journals, `0` OB, `319` audits, `40` pilot COA, `0` pilot bank/tax, `INV-SO-QT-MC-003=DRAFT|10.0000`).
3. **Optional non-secret Mailpit config diff (not applied; without this, adapter safely runs in mock mode):**
   ```diff
   # infra/staging/docker-compose.staging.yml (backend.environment)
         - CONTINUOUS_SCHEDULER_AUTOSTART=false
   +     - SMTP_HOST=nexus_mailpit_local
   +     - SMTP_PORT=1025
   +     - USE_MAILPIT=true
   +     - RECOVERY_FROM_EMAIL=no-reply@nexus.internal
   +     - APP_PUBLIC_URL=http://127.0.0.1:3001
   ```
   *(Unresolved dependency: confirm `nexus_mailpit_local` DNS alias is attached to `nexus-staging-network` before enabling Mailpit.)*

## 6. Stop-Conditioned Execution Checklist (Each Gate Requires Separate Authorization)

- [ ] **Gate 1 — Git Authorization:** Selective commit & push of the exact `22` WP-37A–G files. *Stop if `HEAD != origin/main` or unexpected files staged.*
- [ ] **Gate 2 — Backup Authorization:** Run `scripts/backup_encrypted_pilot.py` to `backups/staging_pre_wp37`.
- [ ] **Gate 3 — Backup Verification:** Confirm SHA-256, manifest, and encrypted payload integrity. *Stop if verification fails.*
- [ ] **Gate 4 — Image-Tag Authorization:** Tag `nexus-staging-backend:pre-wp37` & `nexus-staging-frontend:pre-wp37` and verify digests.
- [ ] **Gate 5 — Migration Authorization:** Apply `alembic upgrade 044_account_recovery` and verify `token_version=0` + tables/indexes. *Stop on any SQL/Alembic error.*
- [ ] **Gate 6 — Backend Deployment Authorization:** Deploy `backend` only; confirm health, OpenAPI routes, safety flags, and `401` gates. *Stop & roll back backend tag if failed.*
- [ ] **Gate 7 — Frontend Deployment Authorization:** Deploy `frontend` only; confirm `/nginx-health`, `charset=utf-8`, WP-36/WP-37 routes, and `0` 5xx. *Stop & roll back frontend tag if failed.*
- [ ] **Gate 8 — Post-Deployment Verification:** Confirm all 8 DB invariants unchanged and optionally run synthetic Mailpit round-trip.

## 7. Safety Confirmation

- Zero staging/production DB access, zero migrations, zero backups, zero image tags, zero deployments, zero config edits, zero commits, zero pushes, zero password resets, and zero emails executed in WP-37G.
