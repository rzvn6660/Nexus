# WP-37B — Secure Password Reset Implementation Report

Date: 2026-12-23
Baseline: `main` at `b458ed3f5fc975b127c2f0f8e5f5ebe642f35754`
Status: **`PASS` — Implemented & Verified Locally (Awaiting Review Before Commit/Push/Staging Deploy)**

## 1. Summary of Implementation

Follows `docs/operations/WP-37A_ACCOUNT_RECOVERY_DESIGN.md`:

- **Database (`backend/alembic/versions/044_account_recovery.py`, `backend/app/models/tenant.py`):**
  - Additive `users.token_version` (`INTEGER NOT NULL DEFAULT 0`) for O(1) global session invalidation.
  - `password_reset_tokens` table storing unique SHA-256 `token_hash` only, `expires_at` (`30 min`), `used_at`, `requested_ip`, indexed on `user_id`, `token_hash`, `expires_at`.
  - `auth_recovery_audit_events` append-only log (never stores raw tokens, hashes, or passwords).
- **Backend (`backend/app/services/auth_service.py`, `backend/app/core/auth.py`, `backend/app/api/v1/endpoints/auth.py`):**
  - `POST /api/v1/auth/forgot-password` → always `202 Accepted` (identical body for known/unknown/inactive emails, dummy SHA-256 timing equalization), IP (`5/15m`) + email-hash (`3/15m`) rate limits.
  - `POST /api/v1/auth/reset-password` → atomic `with_for_update()` on PostgreSQL, enforces `30-min` expiry and single-use `used_at`, validates password policy (`8..128` chars, non-whitespace), increments `token_version += 1`, marks all remaining unused tokens for user as used, returns generic `400` on invalid/expired/reused token, IP rate limit (`10/15m`).
  - `create_access_token` embeds `"tv": int(token_version)`; `get_current_user` rejects mismatched `tv` with `401 Unauthorized` (globally invalidating all pre-reset sessions).
  - Existing `logout` and Redis JTI revocation preserved untouched.
- **Email (`AuthService._send_recovery_email`):**
  - Reuses existing `EmailNotificationAdapter` (Mailpit in dev/staging, standard SMTP+TLS in prod, injectable in-memory `_recovery_email_sink` in tests). Zero paid services; zero real emails sent.
- **Frontend:**
  - `frontend/src/services/auth.ts`: added `forgotPassword` and `resetPassword`.
  - `frontend/src/pages/ForgotPasswordPage.tsx` (new, mobile-friendly, generic confirmation).
  - `frontend/src/pages/ResetPasswordPage.tsx` (new, mobile-friendly, strips `?token=` from browser URL/history via `window.history.replaceState`).
  - `frontend/src/pages/LoginPage.tsx`: added `"Forgot password?"` link (`login-forgot-password-link`).
  - `frontend/src/App.tsx`: wired `/forgot-password` and `/reset-password` routes.

## 2. Files Changed

**New files (6):**
- `backend/alembic/versions/044_account_recovery.py`
- `backend/tests/test_wp37_account_recovery.py`
- `frontend/src/pages/ForgotPasswordPage.tsx`
- `frontend/src/pages/ResetPasswordPage.tsx`
- `frontend/src/utils/wp37.test.ts`
- `docs/operations/WP-37B_ACCOUNT_RECOVERY_IMPLEMENTATION.md`

**Modified files (9):**
- `backend/app/models/tenant.py`
- `backend/app/services/auth_service.py`
- `backend/app/core/auth.py`
- `backend/app/api/v1/endpoints/auth.py`
- `backend/tests/test_config.py` (expected head → `044_account_recovery`)
- `backend/tests/test_postgres_integration_phase30.py` (expected head → `044_account_recovery`)
- `frontend/src/services/auth.ts`
- `frontend/src/pages/LoginPage.tsx`
- `frontend/src/App.tsx`
- `CHANGELOG.md`

## 3. Verification Results

| Check | Result | Exit Code |
|---|---|---:|
| `alembic heads` | Single head: **`044_account_recovery (head)`** | `0` |
| `ruff check` on new WP-37B Python files (`044_account_recovery.py`, `test_wp37_account_recovery.py`) | **`All checks passed!`** | `0` |
| `pytest test_wp37_account_recovery.py test_config.py test_r0_finance_authorization_and_identity.py -v` | **`21 passed, 1 warning`** (`5.73s`; `test_alembic_full_migration_chain` passed) | `0` |
| `npm test` (`vitest v4.1.12`) | **`10/10` files, `60/60` tests passed** (`1.13s`) | `0` |
| `npm run type-check` (`tsc --noEmit`) | **PASS** | `0` |
| `npm run build` (`vite v6.4.6`) | **PASS** (`2179` modules, `5.08s`, `index-CqgSh1iI.js`) | `0` |
| `git diff --check` | **PASS** | `0` |

## 4. Security Verification & Remaining Risks

- **Zero raw tokens logged or stored** (SHA-256 hash only; `?token=` stripped from browser URL bar/history).
- **Pre-existing Ruff warnings** in untouched lines of `auth.py`, `auth_service.py`, and `tenant.py` were not modified to keep scope minimal.
- **Staging migration note:** Staging (`nexus_staging_db`) remains at `043_wp16_finance_operations`; applying `044_account_recovery` to staging requires separate explicit authorization and backup.
- **Safety confirmed:** Zero pilot passwords reset, zero real emails sent, zero deploys, zero commits or pushes, scheduler/LLM unchanged.
