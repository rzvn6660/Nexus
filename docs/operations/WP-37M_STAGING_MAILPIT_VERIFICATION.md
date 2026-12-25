# WP-37M — Staging-Only Mailpit Configuration & Recovery Verification

Date: 2026-12-24
Source Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`backend` image unchanged)
Verdict: **`PASS`**

> **Safety Notice:** Staging-only Mailpit configuration applied to `infra/staging/docker-compose.staging.yml` (`backend.environment` only) and verified with a disposable synthetic account (`wp37m.synth.9bc918eb@nexus.test`). **NO real emails sent, NO existing/pilot passwords reset, NO frontend deployment, NO migration, NO scheduler/LLM activation, NO production access, and NO commit or push occurred.**

## 1. Verified Mailpit Network & Minimal Non-Secret Configuration

- **DNS / TCP probe from `nexus_backend_staging`:**
  - `mailpit` -> `FAIL` (`Name or service not known`) — NOT used.
  - **`nexus_mailpit_local`** -> **`OK`** (`172.19.0.7:1025` on isolated `nexus-staging-network`).
- **Added to `infra/staging/docker-compose.staging.yml` (`backend.environment` only):**

| Key | Value |
|---|---|
| `SMTP_HOST` | `nexus_mailpit_local` |
| `SMTP_PORT` | `1025` |
| `USE_MAILPIT` | `true` |
| `RECOVERY_FROM_EMAIL` | `no-reply@nexus.internal` |
| `APP_PUBLIC_URL` | `http://127.0.0.1:3001` |

- **Production SMTP fallback check:** `SMTP_USER` and `SMTP_PASSWORD` are unset on `nexus_backend_staging`; `EmailNotificationAdapter.is_mailpit` evaluates `True`, routing strictly to local Mailpit.

## 2. Backend Restart Only (Image Preserved)

```powershell
docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --no-build backend
```

| Container | Pre ID / Digest | Post ID / Digest | Health | Changed? |
|---|---|---|---|---|
| `nexus_backend_staging` | `bf5928ae...` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` | `1c8ab29ea0b4a21ab6ee4f2eb22644ed20060b1de7e22bbdb0738c8de6dda2ee` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` | `healthy` (poll 3) | **Yes (env recreate, same image)** |
| `nexus_frontend_staging` | `75a122cb...` / `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` | Identical | `healthy` | **No** |
| `nexus_scheduler_staging` | `e092d385...` / `sha256:9f081bf1...` | Identical | `healthy` | No |
| `nexus_postgres_staging` | `20471f9c...` / `sha256:ccc6e83d...` | Identical | `healthy` | No |
| `nexus_redis_staging` | `15f29914...` / `sha256:858f009f...` | Identical | `healthy` | No |
| `nexus_mailpit_local` | `3a51fc47...` / `sha256:9b3a463b...` | Identical | `healthy` | No |

## 3. Synthetic Password-Recovery Round-Trip Results

Disposable account: `wp37m.synth.9bc918eb@nexus.test` (created via `UserIdentity` with random in-memory password; no org membership; no raw token/password/JWT logged or printed).

| Check | Result |
|---|---|
| Pre-reset login & `/api/v1/auth/me` | `200` / `200` |
| `POST /forgot-password` (known synthetic vs unknown `.test`) | `202` / `202`, **byte-for-byte identical body** |
| Mailpit delivery | **`1` message**, `From: no-reply@nexus.internal`, staging URL `http://127.0.0.1:3001/reset-password?token=...` present |
| DB token storage | `token_hash` equals SHA-256 of extracted token (`DB_STORES_SHA256_ONLY=True`) |
| Backend log leak scan (`--tail 300` stdout + stderr) | `RAW_TOKEN_IN_LOGS=False` |
| `POST /reset-password` | **`200`** |
| Token replay (`POST /reset-password` same token) | **`400`** |
| Pre-reset JWT (`GET /api/v1/auth/me`) | **`401`** (invalidated via `token_version=1`) |
| Fresh login with new password & `/api/v1/auth/me` | **`200`** / **`200`** |
| Isolated SMTP/Mailpit failure simulation (no config change) | Returned `DeliveryStatus.FAILED` cleanly without exception |
| Cleanup (Mailpit message + synthetic user + token row) | `MAILPIT_SYNTH_LEFTOVER_COUNT=0`, `DELETE 1` token, `DELETE 1` user (audit history preserved) |

## 4. Post-Check Invariants & Safety Flags

| Metric | Value | Status |
|---|---|---|
| `alembic_version` | `044_account_recovery` | UNCHANGED |
| `users` | `96` (`users_nonzero_token_version=0`) | UNCHANGED |
| `organizations` | `111` | UNCHANGED |
| `finance_journal_entries` / `finance_journal_lines` | `36` / `87` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | UNCHANGED |
| `password_reset_tokens` | `0` | CLEAN |
| `auth_recovery_audit_events` | `PASSWORD_RESET_COMPLETED=1`, `PASSWORD_RESET_REJECTED_REUSED=1`, `PASSWORD_RESET_REQUESTED=4` | PRESERVED |
| Safety flags | `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` | UNCHANGED |

## 5. Minor Non-Blocking Note & Exclusions

- **Minor UX observation (not modified per scope):** `EmailNotificationAdapter._render_html_template` reuses the Pulse report template, so the recovery email subject reads `NEXUS Pulse — Password Reset Request (Expires in 30 minutes)` and the CTA button reads `Open Interactive Executive Report`.
- **Exclusions honored:** Zero real emails, zero real-user password resets, frontend untouched (`sha256:8bcd166b...`), production untouched, no migration, no commit or push.
- **Note on local working tree:** `infra/staging/docker-compose.staging.yml` has the minimal 5-line Mailpit env addition (uncommitted).
