# WP-37I — Staging Backup & Pre-Change Image Capture

Date: 2026-12-23
Branch / Source Commit: `main` == `origin/main` == `618b61236edd58d1b64bdcad57e40ef4f5365159`
Decision: **`PASS` (Backup & Immutable Pre-Change Image Tags Captured)**

> **Scope Notice:** This work package created an encrypted backup of `nexus_staging_db` and immutable `pre-wp37` rollback tags for the running staging backend and frontend images. **Migration `044_account_recovery` was NOT applied, and NO backend/frontend build, deployment, container restart, config edit, password reset, email, commit, or push was performed.**

## 1. Preflight Verification

| Check | Expected | Actual | Result |
|---|---|---|---|
| Branch | `main` | `main` | PASS |
| `HEAD` == `origin/main` | `618b61236edd58d1b64bdcad57e40ef4f5365159` | `618b61236edd58d1b64bdcad57e40ef4f5365159` | PASS |
| Disk free (`C:`) | Sufficient | `141.36 GB` free (`811.34 GB` used) | PASS |
| Backup script inspected | `scripts/backup_encrypted_pilot.py` | Targets `pg_dump -F c`, AES-256-GCM via `app.core.backup_crypto`, overwrites/deletes plaintext temp dump | PASS |
| Backup key file present | `~/.nexus/staging_pr2_backup.key` | Present (`True`; contents never printed) | PASS |
| Target DB / user | `nexus_staging_db` / `nexus_app` | Confirmed via `nexus_postgres_staging` env | PASS |
| `backups/staging_pre_wp37` | Does not exist | Absent prior to run (existing backups untouched) | PASS |
| `nexus-staging-backend:pre-wp37` | Absent | Absent prior to tagging | PASS |
| `nexus-staging-frontend:pre-wp37` | Absent | Absent prior to tagging | PASS |
| Alembic revision (pre) | `043_wp16_finance_operations` | `043_wp16_finance_operations` | PASS |
| Backend digest (pre) | `sha256:0c3a8634...` | `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932` | PASS |
| Frontend digest (pre) | `sha256:8bcd166b...` | `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` | PASS |

## 2. Encrypted Staging Backup

- **Command:** `backend\.venv\Scripts\python.exe scripts/backup_encrypted_pilot.py backup --container nexus_postgres_staging --db nexus_staging_db --user nexus_app --output-dir backups/staging_pre_wp37`
- **Key handling:** Loaded from `~/.nexus/staging_pr2_backup.key` into process env `NEXUS_BACKUP_ENCRYPTION_KEY` for the backup/check commands only, then cleared; never printed or logged.
- **Output directory:** `backups/staging_pre_wp37/` (new directory; no existing backup overwritten or deleted).

| Field | Value |
|---|---|
| Backup ID | `nexus_pilot_20261223_094210` |
| Created (UTC) | `2026-12-23T09:42:12.949506+00:00` |
| Database | `nexus_staging_db` |
| Encryption algorithm | `AES-256-GCM` |
| Encrypted archive | `backups/staging_pre_wp37/nexus_pilot_20261223_094210.dump.enc` |
| Encrypted size | `2,261,434` bytes |
| Ciphertext SHA-256 (manifest & independent `Get-FileHash`) | `054c7cb447f8794031ec0535f0316a29ea644626864c648fd86ba1de96502070` |
| Plaintext size (authenticated decrypt) | `2,261,125` bytes |
| Plaintext SHA-256 (manifest & independent decrypt) | `f1dd58013537a9fef6afe582aa4beceff469339612e03c13a00277d4355b9cc1` |
| Manifest file | `backups/staging_pre_wp37/nexus_pilot_20261223_094210.manifest.json` (`761` bytes) |
| Signed audit checkpoints | `0` (optional `AUDIT_CHECKPOINT_SIGNING_SECRET` / `DATABASE_URL` not supplied) |
| Offsite WORM status | `LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION` |

### Integrity & Restore Verification
- **AES-256-GCM authenticated decryption check:** **`PASS`** — `decrypt_backup_file(..., expected_database_name='nexus_staging_db')` decrypted cleanly to a temporary directory (`2,261,125` bytes, `plaintext_sha256` matched manifest exactly) and immediately removed the temp directory. Zero plaintext DB contents printed or persisted.
- **Full `pg_restore` drill:** **`NOT EXECUTED` (Unverified)** — `scripts/backup_encrypted_pilot.py verify-restore` creates and drops a disposable DB inside the target container (`nexus_postgres_staging`). Skipped here to keep `nexus_postgres_staging` strictly untouched during WP-37I. Recommend running a `pg_restore` drill against a separate disposable PG16 container if full restore rehearsal is required before migration `044`.

## 3. Immutable Pre-Change Image Tags

Tagged directly from the verified running container image digests (not `:latest`):

| Tag | Target Image Digest | Match Running Container |
|---|---|---|
| `nexus-staging-backend:pre-wp37` | `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932` | `True` |
| `nexus-staging-frontend:pre-wp37` | `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` | `True` |

## 4. Post-Check Verification (Before vs After Unchanged)

| Container | Container ID | Image Digest | `StartedAt` | Status / Health | Changed? |
|---|---|---|---|---|---|
| `nexus_frontend_staging` | `75a122cbeece8ab982c7048e2e570242e1348a47dbb8a9299bfd8a6b377797c7` | `sha256:8bcd166ba792ec5fcd40df2ad84b7d763f57e9ea91c13319afca8cfa7bdcb1cd` | `2026-12-23T06:56:50.801470089Z` | `running / healthy` | No |
| `nexus_backend_staging` | `e8d4c7ebaece0aeca4036491e31332e12959c69863e3b2fe64d7af7a9c8214b9` | `sha256:0c3a8634eec4687f2aa8b20216c69cd02b4c0aa0930471d894d008a49151d932` | `2026-12-21T14:16:32.686870662Z` | `running / healthy` | No |
| `nexus_scheduler_staging` | `e092d38578ee02dd5a78816088ad7b666da8663ea4e13a543aededdc0d6f5e27` | `sha256:9f081bf16211b9229176fea0cf635a1df98ecd8b53fa0ead7ddf4e32127b9d36` | `2026-12-21T08:23:29.894557437Z` | `running / healthy` | No |
| `nexus_postgres_staging` | `20471f9cf6d662aac05c284d3203b2ac6de1518da02b9ad7e8d2941b249db201` | `sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b` | `2026-12-21T08:23:29.907128395Z` | `running / healthy` | No |
| `nexus_redis_staging` | `15f29914c3a5f21623ae2b1b8d51a244e134e911a21ac5c95b00d25bad7fc73c` | `sha256:858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499` | `2026-12-21T08:23:29.889106411Z` | `running / healthy` | No |
| `nexus_mailpit_local` | `3a51fc477bfeb975145d6be61c9c70830d06cfa8fbb04d523fef978d1610209d` | `sha256:9b3a463be15354c0f0eba91697d80e3e0d8a5623ef0e627cacc836bc17fd5231` | `2026-12-21T08:23:29.890723958Z` | `running / healthy` | No |

- **Safety flags (backend & scheduler):** `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- **Alembic revision (post):** **`043_wp16_finance_operations`** (migration `044_account_recovery` NOT applied).

## 5. Risks & Exclusions

- Backup is local-only (`LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION`); no offsite copy created.
- Full `pg_restore` drill was not run (integrity verified via AES-256-GCM authenticated decryption + matching ciphertext/plaintext SHA-256).
- **Not executed (require separate authorization):** migration `044_account_recovery`, backend/frontend rebuild or deployment, Mailpit config change, password resets, emails, Git commit/push, or production access.
