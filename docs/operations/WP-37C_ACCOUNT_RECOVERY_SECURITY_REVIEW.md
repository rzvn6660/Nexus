# WP-37C — Account Recovery Security & Implementation Review

Date: 2026-12-23
Reviewed baseline: `main` at `b458ed3f5fc975b127c2f0f8e5f5ebe642f35754` + uncommitted WP-37B changes
Scope: **100% READ-ONLY REVIEW** — zero application code edits, zero DB migrations executed, zero staging/production DB access, zero password resets, zero real emails, zero deploys, zero commits/pushes.

## 1. Executive Decision

**Decision: `FAIL` (Hold Staging Migration/Deployment Until 2 `P1` Defects Are Fixed)**

WP-37B has strong cryptographic foundations (CSPRNG 256-bit token, SHA-256 hash-at-rest, `30-min` TTL, atomic `with_for_update()` consumption, `history.replaceState` URL cleanup, and `users.token_version`), **however** independent code review discovered **2 real `P1` defects** — one of which breaks real email dispatch AND defeats account-enumeration protection outside tests — plus **2 `P2` test-quality gaps**:

- **`P1` (`WP37C-01`) — Broken `NotificationPayload` call & `500` enumeration leak in `_send_recovery_email`**
- **`P1` (`WP37C-02`) — `get_optional_user` bypasses `token_version` (`tv`) session invalidation**
- **`P2` (`WP37C-03`) — Test fixture references nonexistent `auth_rate_limiter._buckets`**
- **`P2` (`WP37C-04`) — Missing tests for live email adapter, delivery failure resilience, concurrent PG16 reuse, legacy JWT without `tv`, and weak passwords**

**Code-review approval vs migration permission:** Neither code approval nor migration permission for `044_account_recovery` is granted yet. Fix `WP37C-01..04` in a small **WP-37D** patch and re-verify before authorizing staging migration `044`.

## 2. Findings Register (P0–P3)

| ID | Sev | Location | Finding & Impact | Required Fix (WP-37D) |
|---|---|---|---|---|
| **WP37C-01** | **P1** | `backend/app/services/auth_service.py:514-525` vs `backend/app/analytics/pulse/notifications/email.py:91` | `_send_recovery_email` passes `subject`/`body_text`/`body_html` to `NotificationPayload`, which expects Pulse fields (`report_title`, `period_label`, `executive_summary`, `report_url`). When `_recovery_email_sink` is `None` (staging/prod), calling `POST /forgot-password` for a **known active account** raises an unhandled exception (`HTTP 500`), whereas an **unknown account** returns `HTTP 202` — **breaking email delivery AND defeating account-enumeration protection**. | Add a minimal `send_raw_email(to, subject, body_text, body_html)` helper on `EmailNotificationAdapter` (reusing its SMTP/Mailpit/mock logic). Wrap dispatch in `try/except`, logging only `type(exc).__name__` (never token/URL), so delivery failure always returns `202`. |
| **WP37C-02** | **P1** | `backend/app/core/auth.py:300-338` (`get_optional_user`) | `get_optional_user` calls `AuthService.decode_access_token` and fetches `user`, **but does not validate `payload.get("tv", 0)` against `user.token_version`**. Pre-reset JWTs remain accepted on any route using `get_optional_user`. | Extract a tiny shared `_verify_token_version(payload, user)` helper and invoke it in both `get_current_user` (`auth.py:173`) and `get_optional_user` (`auth.py:336`). |
| **WP37C-03** | **P2** | `backend/tests/test_wp37_account_recovery.py:50` | Fixture checks `hasattr(auth_rate_limiter, "_buckets")`; actual attribute in `RateLimiter` (`rate_limit.py:50`) is **`_local_records`**, so limiter state is not cleared between tests. | Clear `auth_rate_limiter._local_records` under `_local_lock` in fixture setup/teardown. |
| **WP37C-04** | **P2** | `backend/tests/test_wp37_account_recovery.py` | Missing coverage for: (a) `_send_recovery_email` with `_recovery_email_sink=None` (would have caught `WP37C-01` immediately), (b) email delivery exception still returning `202`, (c) concurrent PG16 token reuse race (`FOR UPDATE`), (d) legacy JWT without `tv` claim, (e) `get_optional_user` rejecting stale `tv`, (f) weak/whitespace passwords on `reset-password`. | Add targeted tests covering (a)–(f) in WP-37D. |

## 3. Section-by-Section Checklist Evidence

1. **Global Session Invalidation — `PARTIAL` (`WP37C-02`):**
   - All **3** `create_access_token` callers (`auth.py:69`, `auth.py:131`, `auth_service.py:456`) pass `token_version`.
   - `get_current_user` (`auth.py:173-184`) properly validates `int(payload.get("tv", 0)) == int(user.token_version or 0)` (rejects malformed/stale with `401`; legacy tokens without `tv` default to `0`).
   - **Defect:** `get_optional_user` (`auth.py:300-338`) skips the `tv` check.
2. **Reset Token Security — `PASS`:**
   - `secrets.token_urlsafe(32)` (256-bit entropy) at `auth_service.py:567`.
   - SHA-256 hex digest stored exclusively (`hash_reset_token`); unique index on `token_hash`.
   - `RESET_TOKEN_TTL_MINUTES = 30`.
   - Atomic single-use via `with_for_update()` on PostgreSQL (`auth_service.py:617`) + `used_at` check + clearing all unused sibling tokens.
   - Zero raw tokens logged or stored in `AuthRecoveryAuditEvent`.
   - `ResetPasswordPage.tsx:24` strips `?token=` immediately via `window.history.replaceState({}, '', '/reset-password')`.
3. **Account Enumeration — `FAIL` (`WP37C-01`):**
   - Dummy SHA-256 work runs for unknown/inactive users (`auth_service.py:546`) and HTTP body/status match (`202`), **but** `WP37C-01` causes an unhandled exception for known active users when `_recovery_email_sink` is `None`.
4. **Rate Limiting — `PASS`:**
   - `forgot-password`: IP (`5/900s`) + hashed normalized email (`3/900s`).
   - `reset-password`: IP (`10/900s`).
   - Redis fail-closed (`HTTP 503`) enforced by `RateLimiter` (`rate_limit.py:66-100`).
5. **Email Delivery — `FAIL` (`WP37C-01`):**
   - Trusted base URL from `APP_PUBLIC_URL` (default `http://127.0.0.1:3001`), never from `Host` header.
   - Tests used in-memory `_recovery_email_sink`; **zero** real emails sent.
   - `NotificationPayload` mismatch breaks real Mailpit/SMTP path (`WP37C-01`).
6. **Database Migration `044_account_recovery` — `PASS` (Code Inspection Only; Not Executed):**
   - Single head `044_account_recovery` (revises `043_wp16_finance_operations`).
   - `users.token_version INTEGER NOT NULL DEFAULT '0'` safely backfills existing users.
   - `password_reset_tokens` & `auth_recovery_audit_events` FKs, indexes, unique `token_hash`, and `downgrade()` are symmetric and clean.
   - **Safe to consider for staging ONLY after `WP37C-01` & `WP37C-02` are fixed and re-verified.**
7. **Frontend — `PASS`:**
   - Routes `/forgot-password` & `/reset-password` registered in `App.tsx`; link in `LoginPage.tsx`.
   - No tokens/passwords stored in `localStorage`/`sessionStorage`; reset forces explicit fresh login.
8. **Test Quality — `PARTIAL` (`WP37C-03`, `WP37C-04`):**
   - Existing WP-37B unit tests cover happy path, enumeration with mock sink, expired/invalid/reused tokens, rate limiting, and logout.
   - Missed live adapter path (`WP37C-01`) and `get_optional_user` (`WP37C-02`).
9. **Regression & Scope — `PASS`:**
   - `git diff --check` exited `0`; `10` modified tracked files + `6` new WP-37B files. Zero secrets or production config changes.

## 4. Tests Referenced (No New DB Runs Required in Review)

*(WP-37B runs executed immediately prior with identical working tree — `0` edits since):*
- `pytest test_wp37_account_recovery.py test_config.py test_r0_finance_authorization_and_identity.py -v` → `21 passed` (`5.73s`, exit `0`).
- `alembic heads` → `044_account_recovery (head)` (exit `0`).
- `npm test` → `10/10` files, `60/60` tests (exit `0`).
- `npm run type-check` & `npm run build` (`vite 6.4.6`, `2179` modules) → exit `0`.
- `git diff --check` → exit `0`.

## 5. Safety Boundaries Confirmed

- **Zero** application code modified (only this review report created).
- **Zero** database migrations executed, **zero** staging/production DB access, **zero** deployments, **zero** commits/pushes, **zero** password resets, **zero** real emails sent.
