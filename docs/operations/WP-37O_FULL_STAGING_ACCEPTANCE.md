# WP-37O — Full Staging Acceptance Test Report

Date: 2026-12-24
Deployed Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159`
Verdict: **`PASS` (Controlled Internal Staging Only)**

> **Scope & Readiness Separation:**
> - **Internal Staging Application (`http://127.0.0.1:3001`):** **`PASS` — ready for controlled internal staging use** with Mailpit-only email delivery and safety flags enforced.
> - **Real `NEXUS Internal Pilot` Accounting Activation:** Remains **`NO-GO`** pending external signed `WP24-01..03` source evidence.
> - **Production / Public SaaS Readiness:** **Separate decision — NOT claimed by staging acceptance.**

## 1. Baseline & Final State (Identical)

| Check | Baseline | Final (Post-Cleanup) | Status |
|---|---|---|---|
| `nexus_frontend_staging` | `eb9e1937...` / `sha256:3625ed0ac8fe575b5b64a8b7abc909b1e894fdbfabc9e7026501098f48533fc4` / `healthy` | Identical | PASS |
| `nexus_backend_staging` | `1c8ab29e...` / `sha256:764b6523b57e9669939172b5fbde01639717215c91ddadae086d11199b034920` / `healthy` | Identical | PASS |
| `nexus_scheduler_staging` | `e092d385...` / `sha256:9f081bf1...` / `healthy` | Identical | PASS |
| `nexus_postgres_staging` | `20471f9c...` / `sha256:ccc6e83d...` / `healthy` | Identical | PASS |
| `nexus_redis_staging` | `15f29914...` / `sha256:858f009f...` / `healthy` | Identical | PASS |
| `nexus_mailpit_local` | `3a51fc47...` / `sha256:9b3a463b...` / `healthy` | Identical | PASS |
| `alembic_version` | `044_account_recovery` | `044_account_recovery` | PASS |
| `users` / `organizations` / `businesses` | `96` / `111` / `113` | `96` / `111` / `113` | UNCHANGED |
| `finance_journal_entries` / `finance_journal_lines` | `36` / `87` | `36` / `87` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| `password_reset_tokens` | `0` | `0` | CLEAN |
| `users_nonzero_token_version` | `0` | `0` | CLEAN |
| Mailpit synthetic leftovers (`wp37o.*@nexus.test`) | `0` | `0` | CLEAN |
| Safety flags | `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` | Identical | PASS |
| Mailpit config (`SMTP_USER`/`SMTP_PASSWORD` unset) | `nexus_mailpit_local:1025`, `USE_MAILPIT=true`, `no-reply@nexus.internal`, `http://127.0.0.1:3001` | Identical | PASS |

## 2. Full Acceptance Test Matrix (All Live API Checks via Nginx Proxy `http://127.0.0.1:3001/api/v1`)

| Area | Check | Exact Result | Status |
|---|---|---|---|
| **Account Recovery** | Disposable synthetic orgs/users setup | `2` orgs, `2` businesses, `3` users (`Owner A`, `Viewer A`, `Owner B`) | PASS |
| **Account Recovery** | Two pre-reset sessions (`jwt_a1`, `jwt_a2`) | Both `POST /login` -> `200`, both `GET /auth/me` -> `200` | PASS |
| **Account Recovery** | Enumeration resistance (known vs unknown `.test`) | `known=202`, `unknown=202`, byte-for-byte identical body | PASS |
| **Account Recovery** | Mailpit capture & SHA-256 storage | `1` message delivered, `token_hash` == SHA-256, `raw_in_logs=False` | PASS |
| **Account Recovery** | Malformed token rejection | `POST /reset-password` -> `400` | PASS |
| **Account Recovery** | Valid password reset | `POST /reset-password` -> `200` | PASS |
| **Account Recovery** | Reset token replay rejection | `POST /reset-password` (reused) -> `400` | PASS |
| **Account Recovery** | Expired token rejection | `POST /reset-password` (expired) -> `400` | PASS |
| **Account Recovery** | Global session invalidation (both pre-reset JWTs) | `pre_a1=401`, `pre_a2=401`, `fresh_a=200` | PASS |
| **Account Recovery** | Cross-tenant recovery isolation | `user_b_me=200`, `user_b_tv=0` (unaffected by User A reset) | PASS |
| **Account Recovery** | Isolated SMTP/Mailpit failure simulation | Returned `DeliveryStatus.FAILED` cleanly without exception | PASS |
| **Tenant Isolation** | Owner A -> Biz B invoices | `403` | PASS |
| **Tenant Isolation** | Owner A -> Biz B opening balances | `403` | PASS |
| **Tenant Isolation** | Owner B -> Biz B invoices | `200` | PASS |
| **RBAC (Viewer)** | Viewer A read Biz A invoices | `200` | PASS |
| **RBAC (Viewer)** | Viewer A `POST` invoice | `403` | PASS |
| **RBAC (Viewer)** | Viewer A `POST` opening balance | `403` | PASS |
| **Auth Guards** | Unauthenticated finance route | `401` | PASS |
| **Auth Guards** | Malformed / invalid Bearer JWT | `401` | PASS |
| **Frontend Routes** | `/`, `/login`, `/forgot-password`, `/reset-password` | All `200` (desktop & mobile overflow/token-strip verified in WP-37N) | PASS |
| **Cleanup** | Remove synthetic Mailpit msg, tokens, memberships, biz, orgs, users | `CLEANUP_DISPOSABLE=PASS`, `MAILPIT_WP37O_LEFTOVER=0` | PASS |

- **Preserved audit trail (`auth_recovery_audit_events`):** `PASSWORD_RESET_COMPLETED=2`, `PASSWORD_RESET_REJECTED_EXPIRED=1`, `PASSWORD_RESET_REJECTED_INVALID=2`, `PASSWORD_RESET_REJECTED_REUSED=2`, `PASSWORD_RESET_REQUESTED=7` (cumulative across WP-37L/M/O; never deleted).

## 3. Tests Intentionally Not Re-Run Live on Staging (With Evidence Reference)

| Check | Why Not Executed Live in WP-37O | Prior Verification |
|---|---|---|
| Rate-limit `429` flood on `/forgot-password` | Avoid exhausting Redis rate-limit buckets for `127.0.0.1` | `test_wp37_account_recovery.py` (`26/26`, WP-37H) |
| Live Maker/Checker financial mutation & posting | Strict zero-posting / zero-activation rule on staging | `WP-28` PG16 hardening + `WP-16` + `WP-33C` read-only |
| Full `5`-suite `backend/tests/e2e` Playwright | Not required to re-seed staging; read-only/synthetic scope | `WP-30L` (`5/5` live disposable PG16) |
| `get_optional_current_user` `tv` rejection | Code verified live (`calls_in_auth=3` in WP-37L) | `WP-37E` live PG16 (`4/4` rejected `401`) |
| `a_to_b_accounts` route check | Returned `404` (route path mismatch; real protected finance routes `invoices` & `opening-balances` returned `403`) | Confirmed above |

## 4. Known Non-Blocking Observations & Exclusions

- Minor UX polish: `EmailNotificationAdapter._render_html_template` reuses the Pulse report template subject/button label (`NEXUS Pulse — Password Reset Request`, `Open Interactive Executive Report`).
- Minor local working-tree note: `infra/staging/docker-compose.staging.yml` holds the authorized uncommitted WP-37M Mailpit env block.
- **Exclusions honored:** Zero production access, zero financial postings, zero accounting activation, zero deployments/migrations, zero real emails/resets, zero scheduler/LLM activation, zero Git commit/push.
