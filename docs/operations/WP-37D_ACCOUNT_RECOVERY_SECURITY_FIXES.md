# WP-37D — Account Recovery Security Defect Fixes

Date: 2026-12-23
Baseline: `main` at `b458ed3f5fc975b127c2f0f8e5f5ebe642f35754` + uncommitted WP-37B working tree
Decision: **`PASS` — Both `P1` Defects & Both `P2` Test Gaps Fixed and Covered by Passing Tests**

> **Explicit Statements:**
> - **Migration `044_account_recovery` has NOT been applied to any database.**
> - **Staging deployment is NOT authorized in this work package.**

## 1. WP-37C Findings Resolution

| ID | Sev | Status | Fix & Evidence |
|---|---|---|---|
| **WP37C-01** | **P1** | **CLOSED** | Updated `AuthService._send_recovery_email` (`backend/app/services/auth_service.py`) to construct the real `NotificationPayload` contract (`report_id`, `business_id`, `business_name`, `report_title`, `period_label`, `messaging_summary`, `executive_summary`, `report_url`, `recipient_name`, `recipient_destination`, `is_test`, `metadata`) for `EmailNotificationAdapter.send_notification(...)`. Wrapped dispatch in `try/except`, logging only `type(exc).__name__` (never token/URL), so delivery failure always returns indistinguishable `202 Accepted`. |
| **WP37C-02** | **P1** | **CLOSED** | Extracted shared `_verify_token_version(payload, user)` in `backend/app/core/auth.py` (rejects stale, non-integer, and `bool` `tv` claims with `401`) and called it in **both** `get_current_user` and **`get_optional_current_user`**. Anonymous access (`bearer_creds=None`) preserved. All 3 `create_access_token` callers pass `token_version`. |
| **WP37C-03** | **P2** | **CLOSED** | Fixed `backend/tests/test_wp37_account_recovery.py` fixture to clear `auth_rate_limiter._local_records` under `auth_rate_limiter._local_lock` on setup and teardown (not nonexistent `_buckets`). |
| **WP37C-04** | **P2** | **CLOSED (SQLite)** | Added 5 new regression tests covering: (1) configured `EmailNotificationAdapter` payload contract, (2) email exception preserving indistinguishable `202`, (3) `get_optional_current_user` enforcing `tv` + legacy JWT + malformed/bool `tv` + anonymous `None`, (4) weak/whitespace passwords rejected (`422`/`400`), (5) concurrent reset token reuse (`[200, 400]`) using per-request sessions. Also hardened `confirm_password_reset` with an atomic conditional `UPDATE ... WHERE id = ? AND used_at IS NULL` claim check. |

## 2. Files Changed (WP-37D)

- `backend/app/services/auth_service.py` (real `NotificationPayload` contract + `try/except` + atomic conditional `UPDATE` claim)
- `backend/app/core/auth.py` (shared `_verify_token_version` called by `get_current_user` & `get_optional_current_user`)
- `backend/tests/test_wp37_account_recovery.py` (`_local_records` fixture fix + per-request `SessionLocal` + 5 new security regression tests)
- `docs/operations/WP-37D_ACCOUNT_RECOVERY_SECURITY_FIXES.md` (new)
- `CHANGELOG.md`

## 3. Verification Results

| Check | Result | Exit Code |
|---|---|---:|
| `ruff check backend/tests/test_wp37_account_recovery.py backend/alembic/versions/044_account_recovery.py` | **`All checks passed!`** | `0` |
| `alembic heads` (no migration applied) | Single head: **`044_account_recovery (head)`** | `0` |
| `pytest backend/tests/test_wp37_account_recovery.py -v` | **`9 passed, 1 warning`** (`3.06s`) | `0` |
| `pytest test_config.py test_r0_finance_authorization_and_identity.py -v` | **`17 passed`** (from immediately prior run; untouched) | `0` |
| `npm test` (`vitest v4.1.12`) | **`10/10` files, `60/60` tests passed** (`4.37s`) | `0` |
| `npm run type-check` (`tsc --noEmit`) | **PASS** | `0` |
| `npm run build` (`vite v6.4.6`) | **PASS** (`2179` modules, `4.88s`) | `0` |
| `git diff --check` | **PASS** | `0` |

## 4. Unverified Behavior & Remaining Risks

- **PostgreSQL 16 concurrency test:** `test_concurrent_reset_token_reuse_only_one_succeeds` verified `[200, 400]` on SQLite `StaticPool` with separate per-request sessions; true multi-connection PostgreSQL `FOR UPDATE` contention should be run once on a disposable PG16 container prior to production release.
- **Live Mailpit SMTP round-trip:** Configured adapter payload shape is unit-tested via mock; live Mailpit delivery can be tested in a disposable/staging environment after separate authorization.
- **Safety confirmed:** Zero pilot passwords reset, zero real emails sent, zero staging/production DB access, migration `044` **not** applied, staging deployment **not** authorized, zero commits or pushes.
