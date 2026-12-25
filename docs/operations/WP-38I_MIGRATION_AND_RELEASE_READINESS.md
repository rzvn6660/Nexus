# WP-38I — WP-38H Migration Validation & Release Readiness

Date: 2026-12-25
Baseline Remote / Staging Commit: `4ce2e5158c7b2dbea9a2d77302902236ad38e4f2` (`main` == `origin/main`)
Decision: **`PASS` (Migration `045_organization_invitations` & Release Package Ready — Zero Execution on Staging)**

> **Strict Restrictions Honored:** Zero commits, zero pushes, zero staging migrations, zero staging deployments, zero restarts, zero production changes, zero financial postings, and zero accounting activation.

## 1. Exact `10`-File Manifest & SHA-256 Hashes

| # | Path | Bytes | SHA-256 |
|---|---|---:|---|
| 1 | `CHANGELOG.md` | `54678` | `c4e62286fb169c36ace49fc8d40cb0e862f2f07f059d8de3f84726995d974edd` |
| 2 | `backend/alembic/versions/045_organization_invitations.py` | `2443` | `90271931a1f3ea80334e90888d53f5134823be19b64d41839afb387453889b` |
| 3 | `backend/app/api/v1/endpoints/gateway.py` | `19760` | `405cc5a4b761809042d1b4d03567b9ebfadc28355dc381801acd00b03636ac12` |
| 4 | `backend/app/api/v1/endpoints/organizations.py` | `20991` | `7f87cc68194e96268d3150c3f181226e9f3789e201b0306481bf85e1acbb202c` |
| 5 | `backend/app/models/tenant.py` | `17027` | `3a75b22b7410fc942a5b09800a9f5e314b5f326e5438fda123af361a584d584a` |
| 6 | `backend/tests/test_wp38h_invitations_and_export.py` | `9722` | `b93fb3db1454fe902886118962ce7ecc95cfd5b917611322144db2963bdce46e` |
| 7 | `docs/operations/WP-38F-A_EXECUTION_PREFLIGHT.md` | `7437` | `6960587f38555ea83b6062929243f743ae41a0f5ea55c14ccc84776839860933` |
| 8 | `docs/operations/WP-38F-B_CONTROLLED_RELEASE_EXECUTION.md` | `5937` | `cdcda07ef224d5960ed9e8910bc03c5ad221d7a9e269d54efc76338ccb19e0b4` |
| 9 | `docs/operations/WP-38G_INTERNAL_USER_ACCEPTANCE_TEST_REPORT.md` | `6178` | `595c854fdbc5340be53ea45ba7bf4ddad442c943afae2180d7626bdcbae68d3b` |
| 10 | `docs/operations/WP-38H_FINAL_INTERNAL_USE_READINESS.md` | `6871` | `445688600ad2964c6603591a25773059c97ea22e0ce1c2210a507b749b32c5dc` |

*(Plus this report `WP-38I_MIGRATION_AND_RELEASE_READINESS.md` when committing. `git diff --check`: exit `0`.)*

## 2. Disposable PostgreSQL 16 Migration Validation (`044 -> 045 -> 044 -> 045`)

- **Container:** `nexus_wp38i_mig_db` (`pgvector/pgvector:pg16`, `tmpfs=/var/lib/postgresql/data`, isolated port `15445`, removed afterward: `DISPOSABLE_CLEANED=True`).
- **Alembic chain:**
  - `001 -> 044_account_recovery` -> `UPGRADE_044_REV=044_account_recovery`
  - `044 -> 045_organization_invitations` -> **`UPGRADE_045_REV=045_organization_invitations`**
  - `045 -> 044_account_recovery` -> **`DOWNGRADE_044_TABLE_EXISTS=f`**
  - `044 -> 045_organization_invitations` -> **`REUPGRADE_045_REV=045_organization_invitations`**
- **Verified columns (`10`):** `id` (varchar PK), `organization_id` (varchar NOT NULL), `email` (varchar NOT NULL), `role` (varchar NOT NULL default `'viewer'`), `token_hash` (varchar NOT NULL), `invited_by_user_id` (varchar NULL), `expires_at` (timestamptz NOT NULL), `accepted_at` (timestamptz NULL), `revoked_at` (timestamptz NULL), `created_at` (timestamptz NOT NULL default `now()`).
- **Verified indexes (`5`):** `organization_invitations_pkey` (UNIQUE), **`ix_organization_invitations_token_hash` (UNIQUE)**, `ix_organization_invitations_organization_id`, `ix_organization_invitations_email`, `ix_organization_invitations_expires_at`.
- **Verified constraints (`3`):** PK `(id)`, FK `(organization_id) REFERENCES organizations(id) ON DELETE CASCADE`, FK `(invited_by_user_id) REFERENCES users(id) ON DELETE SET NULL`.
- **Finance tables:** Untouched (purely additive migration creating 1 new table).

## 3. Security & Regression Results

| Check | Result |
|---|---|
| `ruff check alembic/versions/045_organization_invitations.py tests/test_wp38h_invitations_and_export.py` | **`All checks passed!`** (`RUFF_NEW_EXIT=0`) |
| `alembic heads` | **`045_organization_invitations (head)`** (single head) |
| `pytest tests/test_wp38h_invitations_and_export.py tests/test_data_gateway.py tests/test_r0_finance_authorization_and_identity.py tests/test_wp37_account_recovery.py -q` | **`44 passed, 0 failed`** (`16.20s`, `PYTEST_EXIT=0`) |
| Invitation security tests | Hash-only DB storage, no raw token returned, no user enum, dup `409`, admin `owner`/`admin` `403`, cross-tenant/viewer `403`, revoke `200`, expired/revoked/replay `400`, wrong-email `403`, audits verified |
| CSV export security tests | Formula injection neutralized (`=`, `+`, `-`, `@`), column allowlist (`400` unknown), `max_rows` cap, cross-tenant `403`, viewer `200`, `DATASET_EXPORT` audit verified |

### Noted Scope Limitation (Not a Blocker for Migration)
- `create_organization_invitation` currently persists the hashed invitation row and audits `ORG_INVITATION_CREATED`; outbound email dispatch (Mailpit/SMTP link) and invitation frontend UI are follow-up tasks.

## 4. Exact Staging Release Sequence (Do NOT Execute Until Authorized)

1. **Selective Commit & Push** (exact `10` manifest files + `WP-38I` report; commit message: `feat(org,bi): add invitations schema and safe CSV export`).
2. **Fresh Encrypted Staging Backup** (`scripts/backup_encrypted_pilot.py backup --container nexus_postgres_staging --db nexus_staging_db --user nexus_app --output-dir backups/staging_pre_wp38i`).
3. **Tag Current Live Backend** (`docker tag sha256:c70152251b7e2f78485f4107e581c3dca971e891f49fcf5c97924bbc618b9262 nexus-staging-backend:pre-wp38i`).
4. **Apply Migration `045` as `nexus_migrator`** (exact WP-37K pattern — `alembic upgrade 044_account_recovery:045_organization_invitations --sql | docker exec -i nexus_postgres_staging psql -U nexus_migrator -d nexus_staging_db -v ON_ERROR_STOP=1`).
5. **Deploy Backend ONLY** (`docker compose --env-file infra/staging/staging.env -p nexus-staging -f infra/staging/docker-compose.staging.yml up -d --no-deps --build backend`).
6. **Verify:** `alembic=045_organization_invitations`, `nexus_app` DML `true` on `organization_invitations`, `/health/live=200`, `/metrics=403`, invitation & CSV export endpoints live, invariants unchanged (`users=96`, `orgs=111`, `journals=36`).
7. **Rollback (if needed):** Restore `nexus-staging-backend:pre-wp38i` (prefer code rollback over DB downgrade after real invite activity).

## 5. Final Staging Safety State (Untouched)

- `alembic_version=044_account_recovery`, `users=96`, `orgs=111`, `journals=36`.
- All **`6/6`** staging containers `healthy` (`scheduler=false`, `LLM=false`, `REDIS_FAIL_CLOSED=true`).
