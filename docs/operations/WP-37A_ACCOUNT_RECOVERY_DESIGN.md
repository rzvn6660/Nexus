# WP-37A — Account Recovery & Password Reset Security Design

Date: 2026-12-23
Baseline: `main` at `b458ed3f5fc975b127c2f0f8e5f5ebe642f35754`
Scope: **DESIGN & INSPECTION ONLY** — zero code edits, DB writes, migrations, password resets, deployments, commits, or pushes.

## 1. Existing Authentication Architecture & Key Gap

| Component | Current Implementation | Reuse / Gap for WP-37 |
|---|---|---|
| `backend/app/api/v1/endpoints/auth.py` | `POST /signup`, `POST /login`, `POST /logout`, `GET /me`; uses `auth_rate_limiter` + `get_client_ip` | Add `POST /forgot-password` and `POST /reset-password` |
| `backend/app/services/auth_service.py` | Salted PBKDF2-HMAC-SHA256 (`100_000` iterations, `hmac.compare_digest`), PyJWT access tokens, JTI revocation in Redis (`jwt:revoked:<jti>`) | **Gap:** Per-JTI revocation cannot revoke *all* prior sessions across devices on password reset. Add `token_version` (`tv` claim) on `UserIdentity` for O(1) global invalidation. |
| `backend/app/models/tenant.py` | `UserIdentity` (`id`, `email`, `password_hash`, `full_name`, `is_active`, `is_verified`) | Add `token_version: int` (default `0`, nullable=False) + new `PasswordResetToken` model |
| `backend/app/analytics/pulse/notifications/email.py` | `EmailNotificationAdapter` (standard SMTP, Mailpit on `1025`, mock mode) | Reuse directly (or extract shared `send_transactional_email` helper) — zero paid services needed in dev/staging/tests |

## 2. Database Design (Migration `044_account_recovery`)

### A. `users` table (additive, backward-compatible)
- `token_version INTEGER NOT NULL DEFAULT 0` — incremented atomically on every successful password reset (and optional future "Sign out all devices"). Existing JWTs without `tv` treated as `0`, so active sessions stay valid until reset.

### B. `password_reset_tokens` table
| Column | Type | Constraint / Purpose |
|---|---|---|
| `id` | `UUID` / `String(36)` | Primary key |
| `user_id` | `String(36)` FK → `users.id` (`ON DELETE CASCADE`) | Indexed |
| `token_hash` | `String(64)` | **Unique index** — hex SHA-256 of raw CSPRNG token (raw token is **never** stored or logged) |
| `expires_at` | `TIMESTAMPTZ` | `created_at + 30 minutes`, indexed |
| `used_at` | `TIMESTAMPTZ NULL` | Set atomically on first successful use (`WHERE used_at IS NULL`) |
| `requested_ip` | `String(64) NULL` | Audit metadata only |
| `created_at` | `TIMESTAMPTZ` | Default `now()` |

### C. `auth_recovery_audit_events` (or reuse existing security audit table)
Record append-only rows for: `PASSWORD_RESET_REQUESTED`, `PASSWORD_RESET_COMPLETED`, `PASSWORD_RESET_REJECTED_INVALID`, `PASSWORD_RESET_REJECTED_EXPIRED`, `PASSWORD_RESET_REJECTED_REUSED`, `PASSWORD_RESET_RATE_LIMITED` — store `user_id` (nullable when unknown), `event_type`, `ip_address`, `created_at`, `reason` (**never** raw token, token hash, or password).

## 3. API Contracts

### `POST /api/v1/auth/forgot-password`
- **Request:** `{ "email": "user@example.com" }` (validated via `EMAIL_REGEX`)
- **Rate limit:** `auth_rate_limiter` — `5` requests / `15 min` per IP **and** `3` requests / `15 min` per normalized email hash (returns `429` with `Retry-After`).
- **Response (`202 Accepted` ALWAYS — prevents account enumeration):**
  `{ "message": "If an active account matches that email, a password reset link has been sent." }`
- **Behavior:**
  - Normalize `email = req.email.strip().lower()`.
  - If user exists and `is_active`: invalidate prior unused tokens for that user (`used_at = now()` or delete expired), generate `raw = secrets.token_urlsafe(32)` (256-bit entropy), store `SHA-256(raw)` with `expires_at = now() + 30 min`, dispatch email link `${APP_PUBLIC_URL}/reset-password?token=${raw}` (in background or adapter call).
  - If user does not exist or is inactive: perform identical dummy SHA-256 work to minimize timing delta and return identical `202` body.

### `POST /api/v1/auth/reset-password`
- **Request:** `{ "token": "<raw>", "new_password": "<8..128 chars>" }`
- **Rate limit:** `10` attempts / `15 min` per IP (`429`).
- **Validation:** Same password policy as `signup` (`8..128` chars, not whitespace-only, reject common weak literals optionally).
- **Atomic execution (single DB transaction with `FOR UPDATE` on PostgreSQL):**
  1. Hash incoming `token` with SHA-256.
  2. Look up `password_reset_tokens` by `token_hash` (`WITH FOR UPDATE`).
  3. Reject with generic `400 Bad Request` (`"Invalid or expired password reset link."`) if missing, `used_at IS NOT NULL`, or `expires_at < now()` (write specific internal audit reason).
  4. Update `users.password_hash = AuthService.hash_password(new_password)`, increment `users.token_version += 1`, set `used_at = now()` on this token and any other unused tokens for `user_id`, emit `PASSWORD_RESET_COMPLETED` audit event, and commit.
- **Response (`200 OK`):** `{ "message": "Password updated successfully. Please sign in with your new password." }` (does **not** auto-mint a JWT; forces explicit fresh login).

## 4. Security Controls Checklist

- **CSPRNG token:** `secrets.token_urlsafe(32)` (256 bits).
- **Hash-at-rest:** SHA-256 hex digest only; constant-time comparison not bypassed (unique DB lookup by hash).
- **Single-use & time-limited:** `30 min` TTL, atomic `FOR UPDATE` + `used_at` guard prevents concurrent token reuse races.
- **Zero enumeration:** Identical `202` response body & status for known/unknown/inactive emails; generic `400` on invalid/expired/reused token.
- **Global session invalidation:** JWT `tv` claim checked in `get_current_user` against `user.token_version`; mismatch → `401 Unauthorized`.
- **No secret leakage:** Raw token never logged, never stored in DB, never returned in API responses (sent solely via email adapter).
- **Cross-tenant safety:** Tokens are scoped to `user_id` only; reset never modifies `organization_memberships`, roles, or tenant bindings.

## 5. Email Delivery Integration (Provider-Independent)

Reuse `EmailNotificationAdapter` (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `RECOVERY_FROM_EMAIL`):
- **Tests:** Forced mock/in-memory sink (`test_outbox`) — **zero** real emails sent.
- **Local Dev / Staging:** Existing `nexus_mailpit_local` (`SMTP_HOST=mailpit`, `SMTP_PORT=1025`, UI `127.0.0.1:8025`) — **zero cost**.
- **Production:** Standard SMTP+TLS (`STARTTLS`/`SMTPS`) configured via environment secrets only (SendGrid / SES / Postmark / Mailgun pluggable without code change).

## 6. Frontend UX Flow

1. **`/login`:** Add subtle `"Forgot password?"` link pointing to `/forgot-password`.
2. **`/forgot-password` (`ForgotPasswordPage.tsx`):** Single email input + submit button, mobile-friendly card, always displays generic non-enumerating confirmation with link back to `/login`, handles `429` cleanly.
3. **`/reset-password?token=...` (`ResetPasswordPage.tsx`):** Reads token from query string (strips it from URL history via `history.replaceState` after reading to avoid Referer leakage), new password + confirm password fields with inline strength/match validation, clear success message linking to `/login`, clear generic error + `"Request a new link"` CTA on `400`/`429`.

## 7. Test Plan (Synthetic Accounts Only)

- Request for known active user → `202`, single hashed row stored (raw != stored), email captured in test sink.
- Request for unknown or inactive user → identical `202`, `0` rows stored, `0` emails sent.
- Valid reset → `200`, password updated, old password rejected (`401`), new password accepted (`200`), pre-reset JWT rejected (`401` via `token_version`).
- Expired token (`>30 min`) → `400`, password & `token_version` unchanged, audit recorded.
- Reused token (sequential & concurrent PG16 `FOR UPDATE`) → exactly one `200`, second `400`.
- Invalid/tampered token → `400`, audit recorded.
- Weak password (`<8`, whitespace, `>128`) → `422`/`400`.
- Rate limiting on both endpoints → `429` after threshold.
- Cross-tenant safety → reset never changes memberships, roles, or org access.
- Frontend Vitest + Playwright E2E (Mailpit capture in staging/disposable env).

## 8. Implementation Sequence (WP-37B)

1. Additive migration `044_account_recovery` (`users.token_version` + `password_reset_tokens`).
2. `AuthService` (`tv` claim check in `get_current_user`, `request_password_reset`, `confirm_password_reset`).
3. Provider-independent transactional email helper reusing `EmailNotificationAdapter`.
4. `auth.py` endpoints + rate limiting + audit events.
5. Frontend `/forgot-password` & `/reset-password` pages + `/login` link.
6. Backend (SQLite + disposable PG16), frontend Vitest, and Mailpit E2E tests.
7. Separate staging deployment authorization (never auto-deployed).

## 9. Safety Boundaries Confirmed

- **Design & inspection only.** Zero code edits, migrations, DB writes, password resets, email sends, deployments, commits, or pushes.
