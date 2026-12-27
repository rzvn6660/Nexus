# WP-53D: Controlled Staging Release Preflight

**Date:** 2026-12-27  
**Branch / Local HEAD:** `main` @ `7a50e88ebb2b1a7d909a735ef83bdec059981db9`  
**Remote `origin/main`:** `7a50e88ebb2b1a7d909a735ef83bdec059981db9` (read-only verified via `git ls-remote origin refs/heads/main`)  
**Local Alembic Head:** `056_tenant_rls_policies (head)` (single head)  
**Live Staging State (read-only):** `7a50e88` @ `055_inventory_cost_semantics_and_indexes` (`6/6` healthy containers)  
**Release Gate Verdict:** **`STOP — BLOCKED ON OPERATOR INPUTS & SEPARATE AUTHORIZATION`** *(all technical & DB role preflight checks PASSED; zero staging/production mutations executed)*

> **Preflight Only:** This report authorizes NO commit, push, backup, migration, restart, or deployment. No secrets, tokens, passwords, or key material were read or printed.

---

## 1. Phase 1 — Final Git Preflight & Selective Release Manifest

- **Branch:** `main`
- **Local `HEAD`:** `7a50e88ebb2b1a7d909a735ef83bdec059981db9`
- **Remote `origin/main`:** `7a50e88ebb2b1a7d909a735ef83bdec059981db9` (exact match; zero staged files)
- **Alembic single head:** `056_tenant_rls_policies (head)`
- **Total untracked before this report:** `117` (`107` previously unrelated + `1` WP-52D + `9` WP-53/53A/53B/53C); `118` after creating this report.

### 1.1 Proposed Selective Release Manifest (`27` files — NEVER use `git add -A`)

**New untracked files (`10`):**
1. `backend/alembic/versions/056_tenant_rls_policies.py`
2. `backend/app/core/field_encryption.py`
3. `backend/app/core/security_events.py`
4. `backend/app/core/tenant_rls.py`
5. `backend/tests/test_wp53_enterprise_security.py`
6. `docs/operations/WP-53_ENTERPRISE_SECURITY_HARDENING.md`
7. `docs/operations/WP-53A_SECURITY_RELEASE_READINESS.md`
8. `docs/operations/WP-53B_SECURITY_RELEASE_CANDIDATE.md`
9. `docs/operations/WP-53C_CONTROLLED_STAGING_RELEASE_PREPARATION.md`
10. `docs/operations/WP-53D_STAGING_RELEASE_PREFLIGHT.md`

**Modified tracked files (`17`):**
1. `backend/app/agents/nodes/execution.py`
2. `backend/app/analytics/continuous/scheduler.py`
3. `backend/app/analytics/pulse/scheduler.py`
4. `backend/app/api/v1/endpoints/health.py`
5. `backend/app/core/auth.py`
6. `backend/app/core/backup_destination.py`
7. `backend/app/core/config.py`
8. `backend/app/core/database.py`
9. `backend/app/core/kms.py`
10. `backend/app/core/middleware.py`
11. `backend/app/main.py`
12. `backend/tests/conftest.py`
13. `backend/tests/test_config.py`
14. `backend/tests/test_tenant_semantic.py`
15. `backend/tests/test_wp14b_org_memberships.py`
16. `backend/tests/test_wp17_e2e_finance_acceptance.py`
17. `CHANGELOG.md` *(note: also carries the prior uncommitted WP-52D entry — confirm inclusion before staging)*

### 1.2 Excluded & Preserved Files (Untouched)
- `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` (modified WP-52D doc — excluded from WP-53 commit unless separately authorized)
- `docs/operations/WP-52D_HR_PRIVACY_STAGING_VERIFICATION.md` (untracked WP-52D report — excluded)
- All `107` previously unrelated untracked files (`.agents/`, `backend/reports/`, prior `docs/operations/WP-11..38K*`, `docs/reports/*`, `docs/strategy/`, `phase4c_user_prompt*.txt`, `skills/`, `subagents/`).

**Proposed Commit Message:**
```text
feat(security): harden API defaults, worker context, and tenant RLS (056)
```

---

## 2. Phase 2 — Operator Input Verification (Non-Secret Inspection Only)

Inspected `nexus_backend_staging` env (non-secret values + presence booleans only), current host env booleans, and **key names only** of gitignored `infra/staging/staging.env` (zero secret values read or printed).

| Input / Setting | Observed Source State | Status | Action Needed |
|---|---|---|---|
| `ALLOWED_HOSTS` | `None` in `nexus_backend_staging`, `False` in host env, key absent in `staging.env` | **`MISSING`** | Operator supplies explicit non-wildcard staging hostname list (never invent) and sets it in `infra/staging/staging.env` + `docker-compose.staging.yml`. |
| `BACKEND_CORS_ORIGINS` | `http://localhost:3001` in `nexus_backend_staging`; key present in `staging.env` (no `*` wildcard) | **`NEEDS OPERATOR CONFIRMATION`** | Confirm `http://localhost:3001` alone is intended (or add `http://127.0.0.1:3001` / staging origin if used). |
| `NEXUS_BACKUP_ENCRYPTION_KEY` | `MISSING` in `nexus_backend_staging`, `False` in host env, key absent in `staging.env` (prior backup folders `backups/wp50u`, `backups/wp52`, `backups/wp52d` exist) | **`MISSING`** | Operator confirms external key custody path / sets `$env:NEXUS_BACKUP_ENCRYPTION_KEY` out-of-band before creating pre-migration backup. |
| `nexus_migrator` credential | Role exists on DB (`(false, false, false, false, true)`), `MIGRATOR_PASSWORD`/`NEXUS_MIGRATOR_PASSWORD` `MISSING` from container, host env, and `staging.env` key list (`POSTGRES_USER`/`POSTGRES_PASSWORD` keys exist; values NOT read) | **`NEEDS OPERATOR CONFIRMATION`** | Confirm whether `POSTGRES_USER`/`POSTGRES_PASSWORD` holds `nexus_migrator` or supply dedicated `nexus_migrator` password out-of-band for `pg_dump` & `alembic upgrade head`. |
| Synthetic smoke-test credentials | Not stored in repo or env (never fabricated) | **`NEEDS OPERATOR CONFIRMATION`** | Operator provides or authorizes temporary synthetic Owner/Admin/Viewer/Member/Compliance accounts (cleaned up post-smoke). |
| `APP_ENV` / `DEBUG` | `staging` / `false` | **`VERIFIED`** | Keep unchanged. |
| `API_DOCS_ENABLED` | `None` (WP-53 auto-disables in staging) | **`VERIFIED`** | Leave unset or `false`. |
| `CONTINUOUS_SCHEDULER_ENABLED` / `AUTOSTART` | `false` / `false` | **`VERIFIED`** | Keep disabled. |
| `LLM_ALLOW_EXTERNAL_CALLS` | `false` | **`VERIFIED`** | Keep disabled. |

---

## 3. Phase 3 — Live Staging Database Role Preflight (Read-Only)

- **Containers (`docker ps`):** **`6/6` healthy** (`nexus_frontend_staging`, `nexus_backend_staging`, `nexus_scheduler_staging`, `nexus_postgres_staging`, `nexus_mailpit_local`, `nexus_redis_staging`).
- **`alembic_version` (staging):** **`055_inventory_cost_semantics_and_indexes`** (zero unexpected heads locally: `056_tenant_rls_policies (head)`).
- **`nexus_migrator`:** `(rolsuper=False, rolbypassrls=False, rolcreatedb=False, rolcreaterole=False, rolcanlogin=True)` — **`VERIFIED`**.
- **`nexus_app`:** `(rolsuper=False, rolbypassrls=False, rolcreatedb=False, rolcreaterole=False, rolcanlogin=True)` — **`VERIFIED`**.
- **Protected RLS table ownership (19 tables):** `nexus_migrator` owns **`19/19`**; `nexus_app` owns **`0/19`** (`0` tables total in `public`) — **`VERIFIED`**.
- **`vector` extension:** **`('vector', '0.8.6')`** — **`VERIFIED`**.
- **Current RLS state at `055`:** `RLS_ON = 0`, `POLICIES = 0` — **`VERIFIED`**.
- **Financial safety baseline:** `finance_journal_entries = 36` — **`VERIFIED`**.

No ownership, privilege, schema, or data changes were made.

---

## 4. Phase 4 — Final Release Execution Plan (DO NOT Execute Until Authorized)

> **Consequential / Irreversible Steps Marked `[GATE]`:**
> 1. **`[GATE 1]` Selective `git commit` & `git push`** — publishes WP-53/53A/53B/53C/53D to `origin/main`.
> 2. **`[GATE 2]` Staging backup creation** — writes new encrypted archive under `backups/wp53/` (never overwrite prior `wp50u`/`wp52`/`wp52d` backups).
> 3. **`[GATE 3]` Migration `056_tenant_rls_policies`** — enables RLS & 19 fail-closed policies on live staging DB (reversible via `downgrade 055`, but active immediately for `nexus_app`!).
> 4. **`[GATE 4]` Container rebuild & recreate** (`backend`, `scheduler`, `frontend`) — replaces running `7a50e88` containers (rollback images tagged `:pre-wp53` first).

### 4.1 Selective Git Commit & Push (`[GATE 1]`)
```powershell
git add -- `
  backend/alembic/versions/056_tenant_rls_policies.py `
  backend/app/core/field_encryption.py `
  backend/app/core/security_events.py `
  backend/app/core/tenant_rls.py `
  backend/tests/test_wp53_enterprise_security.py `
  docs/operations/WP-53_ENTERPRISE_SECURITY_HARDENING.md `
  docs/operations/WP-53A_SECURITY_RELEASE_READINESS.md `
  docs/operations/WP-53B_SECURITY_RELEASE_CANDIDATE.md `
  docs/operations/WP-53C_CONTROLLED_STAGING_RELEASE_PREPARATION.md `
  docs/operations/WP-53D_STAGING_RELEASE_PREFLIGHT.md `
  backend/app/agents/nodes/execution.py `
  backend/app/analytics/continuous/scheduler.py `
  backend/app/analytics/pulse/scheduler.py `
  backend/app/api/v1/endpoints/health.py `
  backend/app/core/auth.py `
  backend/app/core/backup_destination.py `
  backend/app/core/config.py `
  backend/app/core/database.py `
  backend/app/core/kms.py `
  backend/app/core/middleware.py `
  backend/app/main.py `
  backend/tests/conftest.py `
  backend/tests/test_config.py `
  backend/tests/test_tenant_semantic.py `
  backend/tests/test_wp14b_org_memberships.py `
  backend/tests/test_wp17_e2e_finance_acceptance.py `
  CHANGELOG.md

git diff --cached --stat
git commit -m "feat(security): harden API defaults, worker context, and tenant RLS (056)"
git push origin main
```

### 4.2 Pre-Migration Encrypted Backup & Restore Verification (`[GATE 2]`)
```powershell
docker tag nexus-staging-backend nexus-staging-backend:pre-wp53
docker tag nexus-staging-frontend nexus-staging-frontend:pre-wp53
# Create timestamped backups/wp53/nexus_staging_wp53_<ts> (never overwrite prior backups)
# Dump DB with pg_dump -U nexus_migrator -d nexus_staging_db -F c (password via operator env $env:MIGRATOR_PASSWORD)
# Archive volume nexus_backend_staging_data -> nexus_files.tar.gz
# Encrypt via app.core.backup_crypto using operator $env:NEXUS_BACKUP_ENCRYPTION_KEY (kept outside Git)
# Write SHA-256 sidecars, decrypt & restore into a DISPOSABLE PG16 DB, confirm alembic_version=055 and row parity before proceeding!
```

### 4.3 Ownership Note (Verified — Per-Object Only, NEVER `REASSIGN OWNED`)
Current live staging **already** has `nexus_migrator` owning `19/19` protected tables and `nexus_app` owning `0/19`, so **no ownership transfer is needed on current staging**. If a future legacy DB ever requires ownership transfer, use ONLY the safe per-object loop (never `REASSIGN OWNED`, which failed with SQLSTATE `2BP01` in WP-53C):
```sql
DO $$
DECLARE obj record;
BEGIN
  FOR obj IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = '<LEGACY_OWNER>' LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO nexus_migrator', obj.tablename);
  END LOOP;
  FOR obj IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' AND sequenceowner = '<LEGACY_OWNER>' LOOP
    EXECUTE format('ALTER SEQUENCE public.%I OWNER TO nexus_migrator', obj.sequencename);
  END LOOP;
END $$;
```

### 4.4 Migration `056` (`[GATE 3]`) & Deployment (`[GATE 4]`)
```powershell
# Confirm staging DB is at 055 first; run upgrade as nexus_migrator (NOT nexus_app)
$env:DATABASE_URL = "postgresql+psycopg://nexus_migrator:$env:MIGRATOR_PASSWORD@127.0.0.1:5433/nexus_staging_db"
backend\.venv\Scripts\python.exe -m alembic upgrade head
backend\.venv\Scripts\python.exe -m alembic current  # Expect: 056_tenant_rls_policies (head)

# Rebuild/recreate ONLY backend, scheduler, frontend with ALLOWED_HOSTS explicitly set (no postgres/redis recreate)
docker compose -f infra/staging/docker-compose.staging.yml --env-file infra/staging/staging.env up -d --build --no-deps backend scheduler frontend
```

### 4.5 Smoke-Test Acceptance Criteria (Post-Deploy)
1. `docker ps` → `6/6` healthy; `GET /api/health/ready` → `ready`.
2. Authenticated `GET /api/v1/health/operations` → `migration.revision="056_tenant_rls_policies"`, `rls_policy_layer.app_role_non_bypass=true`, `enforcement_verified_runtime=true`, `api_docs.exposed=false`, `allowed_hosts.restricted=true`, `scheduler.enabled=false`, `external_llm.configured=false`, `field_encryption.external_kms_verified=false`, `backup_destination.offsite_verified=false`, `worm_verified=false`.
3. `/docs`, `/redoc`, `/openapi.json` → `404`; `/` → `"docs": null`; forged `Host` header → `400`; security headers present; rogue CORS origin omitted.
4. `nexus_app` missing-context `SELECT` → `0` rows on all 19 RLS tables; cross-tenant `UPDATE`/`DELETE` → `0`; cross-tenant `INSERT` → SQLSTATE `42501`.
5. HR payroll privacy matrix (`/api/v1/bi/{b}/hr`, `/api/v1/hr/{b}/bi/summary`) → Owner/Admin `200`, Viewer/Member/Compliance `200` masked (`0` payroll values), cross-tenant `403`, unauth `401`.
6. Financial safety → `SELECT count(*) FROM finance_journal_entries;` remains **`36`** (`0` new rows, zero real payments).

### 4.6 Rollback Commands
```powershell
# 1. Restore prior verified containers
docker tag nexus-staging-backend:pre-wp53 nexus-staging-backend
docker tag nexus-staging-frontend:pre-wp53 nexus-staging-frontend
docker compose -f infra/staging/docker-compose.staging.yml --env-file infra/staging/staging.env up -d --no-deps --no-build backend frontend
# 2. Reverse migration 056 -> 055 explicitly as nexus_migrator (code rollback does NOT reverse DB changes!)
$env:DATABASE_URL = "postgresql+psycopg://nexus_migrator:$env:MIGRATOR_PASSWORD@127.0.0.1:5433/nexus_staging_db"
backend\.venv\Scripts\python.exe -m alembic downgrade 055_inventory_cost_semantics_and_indexes
# 3. Verify RLS_ON=0, POLICIES=0, migrator still owns 19/19 RLS tables, app owns 0/19, baseline counts unchanged.
# 4. Last resort only: restore from verified Step 4.2 encrypted backup set.
```

---

## 5. Phase 5 — Release Gate Decision

**RELEASE GATE: `STOP` — NOT YET AUTHORIZED TO DEPLOY**

All technical Git, Alembic, container-health, and live DB role preflight checks **PASSED**. Execution is paused solely at the operator input & authorization gate:

1. **`MISSING`:** Explicit `ALLOWED_HOSTS` staging hostnames.
2. **`MISSING`:** Host/operator `NEXUS_BACKUP_ENCRYPTION_KEY` custody confirmation (external to Git/container).
3. **`NEEDS OPERATOR CONFIRMATION`:** `BACKEND_CORS_ORIGINS` (`http://localhost:3001` vs additional origin).
4. **`NEEDS OPERATOR CONFIRMATION`:** Out-of-band `nexus_migrator` password source (confirm whether `staging.env` `POSTGRES_USER`/`POSTGRES_PASSWORD` maps to `nexus_migrator` or supply separately).
5. **`NEEDS OPERATOR CONFIRMATION`:** Synthetic smoke-test credentials & whether to include the prior WP-52D line inside `CHANGELOG.md`.
6. **Explicit operator authorization** for Gates 1–4 (`commit`/`push`, backup, migration `056`, and staging rebuild/deploy).

**Strict boundaries honored:** Zero commits/pushes, zero staging/production mutations, zero backups created/overwritten, zero secrets printed, accounting/GL/scheduler/LLM disabled, all WP-52D/WP-53/53A/53B/53C files and `107` unrelated untracked files preserved, WP-54 not started.
