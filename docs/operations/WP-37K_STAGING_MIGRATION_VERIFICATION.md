# WP-37K — Staging Migration `044_account_recovery` Verification

Date: 2026-12-23
Source Commit: `618b61236edd58d1b64bdcad57e40ef4f5365159` (`main` == `origin/main`)
Verdict: **`PASS`**

> **Scope Notice:** Only Alembic migration **`044_account_recovery`** was applied to **`nexus_staging_db`**, followed by read-only verification. **NO backend/frontend deployment, container restart, config change, password reset, session invalidation, real email, scheduler/LLM activation, production access, commit, or push was performed.**

## 1. Preflight Verification

| Check | Expected | Actual | Result |
|---|---|---|---|
| Branch / `HEAD` == `origin/main` | `618b61236edd58d1b64bdcad57e40ef4f5365159` | `618b61236edd58d1b64bdcad57e40ef4f5365159` | PASS |
| Target DB | `nexus_staging_db` (`nexus_postgres_staging`) | Confirmed (`current_database() = nexus_staging_db`) | PASS |
| Pre-migration revision | `043_wp16_finance_operations` | `043_wp16_finance_operations` | PASS |
| Migration `044` parent | `down_revision = "043_wp16_finance_operations"` | Confirmed in `044_account_recovery.py` | PASS |
| WP-37I backup & manifest | Present, SHA-256 `054c7cb4...` | Verified (`match=True`) | PASS |
| `pre-wp37` image tags | Backend `0c3a8634...`, Frontend `8bcd166b...` | Verified (`match=True`) | PASS |
| Disk free (`C:`) | Sufficient | `140.97 GB` | PASS |
| Safety flags (pre) | `scheduler=false`, `LLM=false`, `REDIS_FAIL_CLOSED=true` | Confirmed on backend & scheduler | PASS |

## 2. Migration Execution

### Initial Attempt (App Role — Cleanly Rolled Back)
- Running Alembic directly as `nexus_app` failed cleanly inside a transaction: `psycopg.errors.InsufficientPrivilege: must be owner of table users`.
- Verified immediate rollback: `alembic_version=043_wp16_finance_operations`, `has_token_version=false`.
- Confirmed `users` and `alembic_version` are owned by `nexus_migrator` (least-privilege app role `nexus_app` cannot run DDL and is not a member of `nexus_migrator`).

### Executed Migration (Approved `nexus_migrator` Pattern per WP-16)
```powershell
alembic upgrade 043_wp16_finance_operations:044_account_recovery --sql `
  | docker exec -i nexus_postgres_staging psql -U nexus_migrator -d nexus_staging_db -v ON_ERROR_STOP=1
```
- **SQL generation exit code:** `0` (inspected prior to execution — contained only `043 -> 044` additive DDL + `UPDATE alembic_version` inside `BEGIN; ... COMMIT;`).
- **`psql` execution exit code:** **`0`** (`PSQL_MIGRATION_EXIT_CODE=0`).
- **Statements applied:** `BEGIN`, `ALTER TABLE`, `CREATE TABLE`, `CREATE INDEX` (x3), `CREATE TABLE`, `CREATE INDEX` (x2), `UPDATE 1`, `COMMIT`.
- **Credentials exposed:** None (local container socket as `nexus_migrator`, zero passwords printed or modified).

## 3. Post-Migration Schema, Constraint, Index & Privilege Verification

| Check | Result |
|---|---|
| `alembic_version` (post) | **`044_account_recovery`** |
| `users.token_version` | `integer \| nullable=NO \| default=0` |
| Existing users with `token_version <> 0` | `0` (all `96` users preserved at `0`) |
| `password_reset_tokens` owner & `nexus_app` DML | `owner=nexus_migrator \| sel=true \| ins=true \| upd=true \| del=true` |
| `password_reset_tokens` constraints | `PK (id)`, `FK (user_id) REFERENCES users(id) ON DELETE CASCADE` |
| `password_reset_tokens` indexes | `password_reset_tokens_pkey` (UNIQUE), `ix_password_reset_tokens_token_hash` (UNIQUE), `ix_password_reset_tokens_user_id`, `ix_password_reset_tokens_expires_at` |
| `auth_recovery_audit_events` owner & `nexus_app` DML | `owner=nexus_migrator \| sel=true \| ins=true \| upd=true \| del=true` |
| `auth_recovery_audit_events` constraints | `PK (id)`, `FK (user_id) REFERENCES users(id) ON DELETE SET NULL` |
| `auth_recovery_audit_events` indexes | `auth_recovery_audit_events_pkey` (UNIQUE), `ix_auth_recovery_audit_events_user_id`, `ix_auth_recovery_audit_events_event_type` |
| Side-effect rows created | `password_reset_tokens=0`, `auth_recovery_audit_events=0` |

## 4. Existing Data & Structural Invariants (Before vs After)

| Metric | Pre-Migration | Post-Migration | Status |
|---|---|---|---|
| `alembic_version` | `043_wp16_finance_operations` | `044_account_recovery` | EXPECTED |
| `public` base tables | `103` | `105` (+2) | EXPECTED |
| `public` indexes | `532` | `539` (+7) | EXPECTED |
| `users` | `96` | `96` | UNCHANGED |
| `organizations` | `111` | `111` | UNCHANGED |
| `finance_accounts` | `686` | `686` | UNCHANGED |
| `finance_journal_entries` | `36` | `36` | UNCHANGED |
| `finance_journal_lines` | `87` | `87` | UNCHANGED |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |

## 5. Containers, Safety Flags & API Health (Unchanged)

| Container | Container ID | Image Digest | `StartedAt` | Status / Health | Changed? |
|---|---|---|---|---|---|
| `nexus_frontend_staging` | `75a122cbeece8ab982c7048e2e570242e1348a47dbb8a9299bfd8a6b377797c7` | `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` | `2026-12-23T06:56:50.801470089Z` | `running / healthy` | No |
| `nexus_backend_staging` | `e8d4c7ebaece0aeca4036491e31332e12959c69863e3b2fe64d7af7a9c8214b9` | `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932` | `2026-12-21T14:16:32.686870662Z` | `running / healthy` | No |
| `nexus_scheduler_staging` | `e092d38578ee02dd5a78816088ad7b666da8663ea4e13a543aededdc0d6f5e27` | `sha256:9f081bf16211b9229176fea0cf635a1df98ecd8b53fa0ead7ddf4e32127b9d36` | `2026-12-21T08:23:29.894557437Z` | `running / healthy` | No |
| `nexus_postgres_staging` | `20471f9cf6d662aac05c284d3203b2ac6de1518da02b9ad7e8d2941b249db201` | `sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b` | `2026-12-21T08:23:29.907128395Z` | `running / healthy` | No |
| `nexus_redis_staging` | `15f29914c3a5f21623ae2b1b8d51a244e134e911a21ac5c95b00d25bad7fc73c` | `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` | `2026-12-21T08:23:29.889106411Z` | `running / healthy` | No |
| `nexus_mailpit_local` | `3a51fc477bfeb975145d6be61c9c70830d06cfa8fbb04d523fef978d1610209d` | `sha256:9b3a463be15354c0f0eba91697d80e3e0d8a5623ef0e627cacc836bc17fd5231` | `2026-12-21T08:23:29.890723958Z` | `running / healthy` | No |

- **Safety flags (backend & scheduler):** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- **API checks:** `GET http://127.0.0.1:8001/api/v1/health/live` -> **`200`**; `GET http://127.0.0.1:8001/api/v1/auth/me` (unauthenticated) -> **`401`**.

## 6. Explicit Exclusions / Next Gate

- **NOT executed:** backend rebuild/deployment, frontend rebuild/deployment, container restarts, Mailpit/config changes, password resets, emails, Git commit/push, or production access.
- Stopped as instructed, awaiting explicit authorization for the next gate (backend deployment).
