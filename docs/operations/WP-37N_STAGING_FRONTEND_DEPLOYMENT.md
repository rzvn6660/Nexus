# WP-37N — Authorized Staging Frontend Deployment Report

Date: 2026-12-24
Source Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`; only tracked diff is WP-37M Mailpit env in `infra/staging/docker-compose.staging.yml`)
Verdict: **`PASS`**

> **Scope Notice:** **Frontend ONLY** (`nexus_frontend_staging`) was rebuilt and deployed from `618b61236edd58d1b64bdcad57e40ef4f5365159`. **NO backend deployment, NO database migration, NO real-user password reset, NO real email, NO scheduler/LLM activation, NO production access, and NO commit or push occurred.**

## 1. Deployment & Image Digests

```powershell
docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build frontend
```

- **Exit code:** `0` (`FRONTEND_COMPOSE_EXIT=0`, `healthy` on poll `3`).
- **`npm ci` inside Docker build:** `added 200 packages, found 0 vulnerabilities` (Vite `6.4.6` / Vitest `4.1.12`).
- **Served bundle:** `assets/index-CqgSh1iI.js` (`Content-Type: text/html; charset=utf-8` verified).
- **Previous frontend digest (preserved rollback tag `nexus-staging-frontend:pre-wp37`):** `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd`
- **New frontend digest:** `sha256:3625ed0ac8fe575b5b64a8b7abc909b1e894fdbfabc9e7026501098f48533fc4` (manifest `sha256:ffb3eb74...`, config `sha256:13189626...`).
- **Rollback executed:** None (not needed).

## 2. Container Comparison (Pre vs Post)

| Container | Pre ID / Digest | Post ID / Digest | `StartedAt` (Post) | Health | Changed? |
|---|---|---|---|---|---|
| `nexus_frontend_staging` | `75a122cb...` / `sha256:8bcd166b...` | `eb9e19379d4d64f1b22a4e72df46c60a6d4b8dfdc93bd5ccbcd4a58d0b09938b` / `sha256:3625ed0ac8fe575b5b64a8b7abc909b1e894fdbfabc9e7026501098f48533fc4` | `2026-12-24T12:21:01.24932134Z` | `healthy` | **Yes (deployed)** |
| `nexus_backend_staging` | `1c8ab29e...` / `sha256:764b6523...` | `1c8ab29ea0b4a21ab6ee4f2eb22644ed20060b1de7e22bbdb0738c8de6dda2ee` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` | `2026-12-24T12:11:18.29744826Z` | `healthy` | **No** |
| `nexus_scheduler_staging` | `e092d385...` / `sha256:9f081bf1...` | Identical | `2026-12-21T08:23:29.894557437Z` | `healthy` | No |
| `nexus_postgres_staging` | `20471f9c...` / `sha256:ccc6e83d...` | Identical | `2026-12-21T08:23:29.907128395Z` | `healthy` | No |
| `nexus_redis_staging` | `15f29914...` / `sha256:858f009f...` | Identical | `2026-12-21T08:23:29.889106411Z` | `healthy` | No |
| `nexus_mailpit_local` | `3a51fc47...` / `sha256:9b3a463b...` | Identical | `2026-12-21T08:23:29.890723958Z` | `healthy` | No |

## 3. Route, Proxy, Desktop & Mobile Verification

### Nginx & API Proxy (`http://127.0.0.1:3001`)
| Check | Result |
|---|---|
| `GET /nginx-health` | `200 \| healthy` |
| `GET /` | `200 \| Content-Type: text/html; charset=utf-8` |
| Served JS bundle | `assets/index-CqgSh1iI.js` |
| `GET /api/v1/health/live` (via Nginx proxy) | `200` |
| `GET /api/v1/auth/me` (no creds, via proxy) | `401` |
| `GET /api/v1/finance/00000000-0000-0000-0000-000000000000/invoices` (no creds, via proxy) | `401` |

### Headless Playwright Live Checks (`http://127.0.0.1:3001`)
| Viewport | No Overflow (`/login`, `/forgot-password`, `/reset-password`) | Forgot Control & Direct Reload | Token Stripped from URL (`replaceState`) | Accessible Label & Password Inputs | API Integration |
|---|---|---|---|---|---|
| Desktop (`1440×900`) | `True` / `True` / `True` | PASS | **`True`** | `HAS_LABEL=True`, `PW_INPUTS=2` | `/forgot-password` -> **`202`** generic confirmation; `/reset-password` (invalid token) -> **`400`** error visible |
| Mobile (`390×844`) | `True` / `True` / `True` | PASS | **`True`** | `HAS_LABEL=True`, `PW_INPUTS=2` | Skipped duplicate submit to minimize audit rows |

- **Page errors:** `0`
- **HTTP 5xx:** `0`
- **Console errors:** `1` (expected `400 Bad Request` from the intentional invalid-token test on `/reset-password`).
- **Real Mailpit round-trip note:** Full valid-token Mailpit delivery, reset, replay `400`, and pre-reset JWT `401` round-trip was verified against this exact backend in WP-37M.

## 4. Regression Suite Results

| Check | Result |
|---|---|
| Frontend Vitest (`npm test`, Vitest `4.1.12`) | **`10/10` files, `60/60` tests passed** (incl. `wp37.test.ts` 3/3, `wp36.test.ts` 3/3) |
| TypeScript (`npx tsc --noEmit`) | **`0` errors** (`TSC_EXIT=0`) |
| Production build (`npm run build`) | **PASS** (`vite v6.4.6`, `index-CqgSh1iI.js`, `BUILD_EXIT=0`) |
| Existing 5-suite `backend/tests/e2e` Playwright | Not re-run in WP-37N (last live run `5/5` passed in WP-30L) |

## 5. Post-Deployment Database & Safety Invariants

| Metric | Pre-Deploy | Post-Deploy | Status |
|---|---|---|---|
| `alembic_version` | `044_account_recovery` | `044_account_recovery` | UNCHANGED |
| `users` | `96` (`users_nonzero_token_version=0`) | `96` (`users_nonzero_token_version=0`) | UNCHANGED |
| `finance_journal_entries` / `finance_journal_lines` | `36` / `87` | `36` / `87` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| `password_reset_tokens` | `0` | `0` | UNCHANGED |
| Safety flags | `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` | Identical | UNCHANGED |
| Mailpit config | `SMTP_HOST=nexus_mailpit_local`, `SMTP_PORT=1025`, `USE_MAILPIT=true`, `RECOVERY_FROM_EMAIL=no-reply@nexus.internal`, `APP_PUBLIC_URL=http://127.0.0.1:3001` | Identical | UNCHANGED |

## 6. Explicit Exclusions

- Zero backend deployment, zero database migration, zero real-user password resets, zero real emails, zero production access, zero scheduler/LLM activation, and zero Git commit or push.
