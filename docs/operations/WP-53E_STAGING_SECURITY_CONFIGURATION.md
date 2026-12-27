# WP-53E: Staging Security Configuration Closure

**Date:** 2026-12-27  
**Branch / Local HEAD:** `main` @ `7a50e88ebb2b1a7d909a735ef83bdec059981db9` (no commits or pushes)  
**Live Staging State:** **Untouched & not restarted** (`7a50e88` @ `055`, `6/6` healthy)  
**Release Gate Verdict:** **`STOP — CONDITIONAL`** *(3 of 5 WP-53D items closed; paused pending explicit operator release authorization + confirmation of `nexus_migrator` credential source and synthetic smoke-test authorization)*

---

## 1. Trusted Staging Hostnames & Origins (Zero Invented Values)

Derived strictly from repository config and verified staging release records (`infra/staging/docker-compose.staging.yml`, `infra/staging/staging.env.example`, `infra/docker/nginx.conf`, `WP-50U`, `WP-52`, `WP-52D`):

| Surface | Trusted Source Evidence | Host / Origin |
|---|---|---|
| **Frontend (Nginx)** | `nginx.conf` (`listen 3000; server_name localhost;`), Compose port `127.0.0.1:3001:3000`, `WP-52`/`WP-52D` Playwright (`http://127.0.0.1:3001`), `staging.env.example` (`http://localhost:3001`) | `http://localhost:3001`, `http://127.0.0.1:3001` |
| **Backend (FastAPI)** | `nginx.conf` `proxy_set_header Host $host;` forwarding `localhost:3001` / `127.0.0.1:3001`, Docker healthcheck `http://localhost:8000/api/health/ready`, Compose port `127.0.0.1:8001:8000`, upstream `backend:8000` | `localhost`, `127.0.0.1`, `backend` |

No external public staging domain exists anywhere in trusted project configuration. If an external domain is ever placed in front of staging, it must be added explicitly by the operator.

---

## 2. Configuration Closure Matrix

| Prerequisite | Status After WP-53E | Exact Value / Evidence (Zero Secrets Printed) |
|---|---|---|
| **`ALLOWED_HOSTS`** | **CLOSED (prepared locally)** | Set default `ALLOWED_HOSTS=${ALLOWED_HOSTS:-localhost,127.0.0.1,backend}` in `infra/staging/docker-compose.staging.yml` and `infra/staging/staging.env.example`. Verified with Starlette `TrustedHostMiddleware`: `localhost:3001`, `127.0.0.1:3001`, `127.0.0.1:8001`, `localhost:8000`, `backend:8000` → **`200`**; `evil.attacker.invalid` → **`400`**. *(Takes effect on staging only upon authorized redeploy.)* |
| **`BACKEND_CORS_ORIGINS`** | **CLOSED (prepared locally)** | Updated default to `http://localhost:3001,http://127.0.0.1:3001` (zero wildcard `*`) in `docker-compose.staging.yml` and `staging.env.example`, matching both `staging.env.example` and live WP-52/WP-52D Playwright URLs. |
| **`API_DOCS_ENABLED`** | **CLOSED** | Explicitly pinned `API_DOCS_ENABLED=${API_DOCS_ENABLED:-false}` in `docker-compose.staging.yml` and `API_DOCS_ENABLED=false` in `staging.env.example`. Verified `/docs`, `/redoc`, `/openapi.json` → **`404`** and `/` → `"docs": null`. *(Note: `infra/docker/nginx.conf` proxies `/docs` and `/openapi.json` to `backend_api`, which returns `404` when disabled.)* |
| **Backup encryption key** | **CLOSED (availability verified)** | Verified external keyfile `~/.nexus_wp50u_staging_backup.key` **exists** (`46` bytes, SHA-256 fingerprint **`file-sha256-3fcab40c373b`**, matching `backups/wp52d/nexus_staging_wp52d_20261227_072740.manifest.json` `"key_id"` exactly). Zero key bytes printed or copied into Git. *(Alternative `~/.nexus/staging_pr2_backup.key` also exists.)* |
| **`nexus_migrator` credentials** | **`NEEDS OPERATOR INPUT`** | Role verified present on live staging (`(false,false,false,false,true)`, owns `19/19` RLS tables). `MIGRATOR_PASSWORD`/`NEXUS_MIGRATOR_PASSWORD` are absent from container/host env and `staging.env` key names; `staging.env` has `POSTGRES_USER`/`POSTGRES_PASSWORD` (values intentionally NOT read). Operator must confirm/supply the `nexus_migrator` credential source out-of-band before running `pg_dump` or `alembic upgrade head`. |
| **Synthetic smoke-test accounts** | **`NEEDS OPERATOR INPUT`** | Per `WP-50U`/`WP-52`/`WP-52D`, no static smoke account passwords are stored in Git or env; prior releases created ephemeral `wp50u_smoke_*` / `wp52_acc_*` / `wp52d_*` accounts and cleaned up mutable rows afterward. Operator must authorize ephemeral synthetic account creation/cleanup (or supply existing synthetic staging accounts) at release time. |
| **Scheduler disabled** | **VERIFIED** | Both live staging containers and `docker-compose.staging.yml` enforce `CONTINUOUS_SCHEDULER_ENABLED=false` and `CONTINUOUS_SCHEDULER_AUTOSTART=false`. |
| **External LLM disabled** | **VERIFIED** | Both live staging containers and `docker-compose.staging.yml` enforce `LLM_ALLOW_EXTERNAL_CALLS=false`. |
| **Accounting / GL disabled** | **VERIFIED** | Unchanged (`36` baseline `JournalEntry` rows, zero activation). |

---

## 3. Changes Made in WP-53E (Local Only — Staging Untouched)

1. **`infra/staging/docker-compose.staging.yml`** — added `ALLOWED_HOSTS=${ALLOWED_HOSTS:-localhost,127.0.0.1,backend}`, widened `BACKEND_CORS_ORIGINS` default to `${BACKEND_CORS_ORIGINS:-http://localhost:3001,http://127.0.0.1:3001}` (no `*`), and pinned `API_DOCS_ENABLED=${API_DOCS_ENABLED:-false}` on the `backend` service. Existing `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, and `LLM_ALLOW_EXTERNAL_CALLS=false` preserved.
2. **`infra/staging/staging.env.example`** — documented `ALLOWED_HOSTS`, `BACKEND_CORS_ORIGINS`, `API_DOCS_ENABLED=false`, external backup keyfile note, and `nexus_migrator`/`nexus_app` separation note. *(Live gitignored `infra/staging/staging.env` was NOT modified.)*
3. **`backend/tests/test_wp53_enterprise_security.py`** — added `test_53e_staging_allowed_hosts_cors_and_compose_defaults` validating all 5 trusted `Host[:port]` variants, forged `Host` rejection (`400`), `404` on `/docs`/`/redoc`/`/openapi.json`, zero wildcard CORS, and required Compose security flags.
4. **`docs/operations/WP-53E_STAGING_SECURITY_CONFIGURATION.md`** and **`CHANGELOG.md`**.

*(Updated selective Git release manifest delta vs WP-53D: add `infra/staging/docker-compose.staging.yml`, `infra/staging/staging.env.example`, and `docs/operations/WP-53E_STAGING_SECURITY_CONFIGURATION.md` → **`30` files total**; still exclude WP-52D docs and `107` unrelated untracked files unless separately approved.)*

---

## 4. Verification Evidence

- Command: `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_wp53_enterprise_security.py backend\tests\test_config.py -v`
  Result: **`21 passed, 1 warning in 17.35s`** (including `test_53e_staging_allowed_hosts_cors_and_compose_defaults` and `test_alembic_full_migration_chain`).
- Ruff (`--select F,W293` on `backend/tests/test_wp53_enterprise_security.py`): **`All checks passed!`**.
- Compose validation: `docker compose --env-file infra/staging/staging.env.example -f infra/staging/docker-compose.staging.yml config --quiet` → **`COMPOSE_CONFIG_EXIT=0`**.
- External keyfile metadata check: `KEYFILE_EXISTS=True`, `KEYFILE_LENGTH=46`, `FINGERPRINT=file-sha256-3fcab40c373b` (matches `backups/wp52d` manifest; zero key contents printed).

---

## 5. Exact Remaining Operator Inputs & Release Gate Verdict

**Remaining Operator Inputs (`2` + release authorization):**
1. **`nexus_migrator` credential source** (out-of-band confirmation/injection into `$env:MIGRATOR_PASSWORD` for pre-migration `pg_dump` and `alembic upgrade head`).
2. **Synthetic smoke-test accounts** (authorize ephemeral synthetic Owner/Admin/Viewer/Member/Compliance account creation & cleanup during smoke test, or supply existing synthetic staging accounts).
3. **Explicit authorization** to execute WP-53D Gates 1–4 (selective 30-file commit/push, note WP-52D line inside `CHANGELOG.md`, encrypted staging backup + restore verification, migration `056`, and staging rebuild/deploy with `backend`, `scheduler`, `frontend`).

**Release Gate Verdict: `STOP — CONDITIONAL`** *(zero configuration-template or software defects remain; staging remains untouched at `7a50e88` @ `055`, ready to proceed once the operator provides the 2 inputs and explicit release authorization).*

**Strict boundaries honored:** No staging restart, no staging deployment, no DB migration, no staging backup, no commit/push, no production changes, no accounting/GL/scheduler/LLM activation, no fake credentials or keys, WP-54 not started.
