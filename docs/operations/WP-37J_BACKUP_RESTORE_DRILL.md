# WP-37J — Disposable Staging Backup Restore Drill

Date: 2026-12-23
Verdict: **`PASS`** *(Disposable restore test ONLY — staging and production untouched)*

> **Safety Notice:** This was an isolated, disposable local PostgreSQL 16 restore drill only. **No restore was performed over staging or production, migration `044_account_recovery` was NOT applied anywhere, and no staging deployment, container restart, config edit, password reset, email, commit, or push was performed.**

## 1. Backup Source & Checksum Verification

| Check | Expected | Actual | Result |
|---|---|---|---|
| Encrypted archive | `backups/staging_pre_wp37/nexus_pilot_20261223_094210.dump.enc` | Exists (`2,261,434` bytes) | PASS |
| Manifest | `backups/staging_pre_wp37/nexus_pilot_20261223_094210.manifest.json` | Exists (`761` bytes) | PASS |
| Encrypted SHA-256 (pre & post) | `054c7cb447f8794031ec0535f0316a29ea644626864c648fd86ba1de96502070` | `054c7cb447f8794031ec0535f0316a29ea644626864c648fd86ba1de96502070` | PASS |
| Encryption algorithm | `AES-256-GCM` | `AES-256-GCM` (key loaded in-memory from `~/.nexus/staging_pr2_backup.key`, never printed) | PASS |
| Decrypted plaintext SHA-256 | `f1dd58013537a9fef6afe582aa4beceff469339612e03c13a00277d4355b9cc1` | `f1dd58013537a9fef6afe582aa4beceff469339612e03c13a00277d4355b9cc1` | PASS |
| Decrypted size | `2,261,125` bytes | `2,261,125` bytes | PASS |
| Audit checkpoints in manifest | `0` (per WP-37I) | `0` | N/A |
| Disk free (`C:`) | Sufficient | `140.96 GB` | PASS |

## 2. Disposable PostgreSQL 16 Environment & Isolation

| Property | Value |
|---|---|
| Container name | `nexus_wp37j_restore_drill_db` (confirmed absent pre-run) |
| Container ID (ephemeral) | `7df0d9de5f7a0732a29b80ae7f2fa57de55203cb8ed05ccc0fc97ec2f30b23bd` |
| Image | `pgvector/pgvector:pg16` (`sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b`) |
| PostgreSQL version | `PostgreSQL 16.15 (Debian 16.15-1.pgdg12+2)` |
| Network isolation | Default `bridge` (NOT attached to `nexus-staging-network`), host port `127.0.0.1:15437` (confirmed free pre-run) |
| Storage isolation | `tmpfs=/var/lib/postgresql/data` (no persistent Docker volume created) |
| Ephemeral DB credentials | Random 24-byte in-memory password (never printed or persisted) |
| Target database name | `nexus_disposable_restore_wp37j` (enforced by script's `nexus_disposable_restore_` guardrail) |

## 3. Exact Restore Command & Outcome

```powershell
backend\.venv\Scripts\python.exe scripts/backup_encrypted_pilot.py verify-restore `
  --archive backups/staging_pre_wp37/nexus_pilot_20261223_094210.dump.enc `
  --container nexus_wp37j_restore_drill_db `
  --user wp37j_restore_user `
  --expected-db nexus_staging_db `
  --target-db nexus_disposable_restore_wp37j `
  --keep-disposable
```

- **Exit code:** **`0`** (`VERIFY_RESTORE_EXIT_CODE=0`)
- **Output:**
  - `[OK] AES-256-GCM authenticated decryption verified (SHA-256: f1dd58013537a9fef6afe582aa4beceff469339612e03c13a00277d4355b9cc1)`
  - `[OK] Disposable pg_restore completed into 'nexus_disposable_restore_wp37j'`
- **Restore errors:** `0`

## 4. Structural Validation Results (Zero Table Contents / Zero PII)

| Check | Result |
|---|---|
| `alembic_version` | **`043_wp16_finance_operations`** |
| Schemas | `public` |
| Extensions | `plpgsql:1.0`, `vector:0.8.6` |
| `public` base tables | `103` |
| `public` indexes | `532` |
| `users.token_version` exists? | `false` (migration `044` NOT in backup) |
| `password_reset_tokens` exists? | `false` |
| `auth_recovery_audit_events` exists? | `false` |
| Aggregate row counts (`count(*)`) | `finance_accounts=686`, `users=96`, `organizations=111`, `governance_audit_events=0` |

### Warnings / Limitations (Validation SQL Typos Only)
- Three ad-hoc post-restore validation SQL snippets hit query typos (not restore errors):
  1. `pg_constraint` grouping needed `contype::text` (`operator is not unique: unknown || "char"`).
  2. `journal_entries` and `opening_balance_batches` did not match the actual schema table names (no rows/data affected).
- Backup manifest carries `audit_checkpoints: []` (local-only backup, no offsite copy).

## 5. Cleanup & Unchanged Staging Verification

| Check | Result |
|---|---|
| Disposable container removed (`docker rm -v -f nexus_wp37j_restore_drill_db`) | `DISPOSABLE_CONTAINER_REMOVED=True` / `DISPOSABLE_ABSENT=True` |
| Disposable storage | `tmpfs` destroyed automatically with container |
| Temp plaintext dump | Removed by `verify-restore` `TemporaryDirectory` + `docker exec rm -f` |
| Port `15437` free | `PORT_15437_FREE=True` |
| Original encrypted backup & manifest preserved | `enc_size=2261434`, `enc_sha256=054c7cb4...` unchanged; `man_size=761` unchanged |
| Staging containers (6/6) | All `running / healthy` with unchanged IDs, image digests, and `StartedAt` |
| Staging safety flags (backend & scheduler) | `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true` |
| Staging `alembic_version` | **`043_wp16_finance_operations`** (migration `044` NOT applied) |

### Staging Container Post-Drill Snapshot
- `nexus_frontend_staging`: `75a122cbeece8ab982c7048e2e570242e1348a47dbb8a9299bfd8a6b377797c7` | `sha256:8bcd166b...` | `2026-12-23T06:56:50.801470089Z` | `running/healthy`
- `nexus_backend_staging`: `e8d4c7ebaece0aeca4036491e31332e12959c69863e3b2fe64d7af7a9c8214b9` | `sha256:0c3a8634...` | `2026-12-21T14:16:32.686870662Z` | `running/healthy`
- `nexus_scheduler_staging`: `e092d38578ee02dd5a78816088ad7b666da8663ea4e13a543aededdc0d6f5e27` | `sha256:9f081bf1...` | `2026-12-21T08:23:29.894557437Z` | `running/healthy`
- `nexus_postgres_staging`: `20471f9cf6d662aac05c284d3203b2ac6de1518da02b9ad7e8d2941b249db201` | `sha256:ccc6e83d...` | `2026-12-21T08:23:29.907128395Z` | `running/healthy`
- `nexus_redis_staging`: `15f29914c3a5f21623ae2b1b8d51a244e134e911a21ac5c95b00d25bad7fc73c` | `sha256:858f009f...` | `2026-12-21T08:23:29.889106411Z` | `running/healthy`
- `nexus_mailpit_local`: `3a51fc477bfeb975145d6be61c9c70830d06cfa8fbb04d523fef978d1610209d` | `sha256:9b3a463b...` | `2026-12-21T08:23:29.890723958Z` | `running/healthy`

## 6. Explicit Confirmation

- **Staging database & containers:** Untouched (read-only post-check only).
- **Production:** Untouched (never accessed).
- **Not executed:** migration `044_account_recovery`, deployment, config changes, password resets, emails, Git commit, or push.
