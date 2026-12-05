# NEXUS — Phase 1K.5 Release Candidate Integrity Audit

**Audit Date:** 2026-11-17  
**Repository:** `c:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**HEAD / Remote Sync:** `ec17d1dd44cb5395717dc146f135920c238efef8` (synchronized with `origin/feat/phase1g-watermark-migration-rehearsal`)  
**Scope:** Final independent engineering verification of Phase 1K.1–1K.4 changes plus narrowly scoped Phase 1K.5 defect repairs  
**Cost Baseline:** ₹0/month (strictly local PostgreSQL 16 + Redis 7 Docker stack; zero paid services or cloud provisioning)  
**Data Policy:** Synthetic-only (`Solaria Goods Co.`). **Zero real merchant data, credentials, or fabricated legal authorizations.**

> [!IMPORTANT]
> **Final Verdict: `ACCEPT WITH CONDITIONS` (Controlled Synthetic Release Candidate Only)**
>
> The Phase 1K.1–1K.5 security, authorization, compliance-retention, audit-chain, PostgreSQL, Redis, and disaster-recovery controls are architecturally sound and verified after **6 narrowly scoped defect repairs** applied during this audit.
>
> However, the current working tree **cannot be committed and pushed to GitHub Actions CI as-is** until **4 explicit pre-commit conditions** are closed—most notably **19 empirically verified CI test failures** caused by (1) a hardcoded Alembic head assertion (`023` vs `025`) in `test_postgres_integration_phase30.py` and (2) 18 pre-Phase-1K.1 test fixtures that omit customer identifiers and now trigger Phase 1K.1's mandatory default strict customer quarantine. Real merchant onboarding remains **STRICTLY PROHIBITED**.

---

## 1. Complete Git Change Inventory

### 1.1 Repository Synchronization State
- **Branch:** `feat/phase1g-watermark-migration-rehearsal`
- **Local HEAD:** `ec17d1dd44cb5395717dc146f135920c238efef8`
- **Upstream (`origin/feat/phase1g-watermark-migration-rehearsal`):** `ec17d1dd44cb5395717dc146f135920c238efef8` (0 ahead / 0 behind)
- **Staged changes (`git diff --cached --stat`):** **None (0 files staged)**
- **Frontend impact (`git status --short frontend/`):** **None (0 modified or untracked files)**

### 1.2 Modified Tracked Files (15 files: +505 / -56 lines)

| File | Phase Origin | Diff Summary |
|---|---|---|
| `backend/alembic/env.py` | 1K.1 / 1K.4 | Registers `MerchantAuthorizationRecord` and `GovernanceAuditEvent` in Alembic `target_metadata` |
| `backend/app/analytics/continuous/scheduler.py` | **1K.5 repair** | Excludes `Business.deleted_at.is_not(None)` and `Business.status == "archived"` from `run_single_tick` |
| `backend/app/analytics/customer/cadence.py` | 1K.1 | Excludes `ANON_%` customer codes from customer cadence & retention scoring |
| `backend/app/analytics/onboarding/postgres_service.py` | **1K.5 repair** | Adds archived/soft-deleted business guard, pre-commit authorization re-verification, and rollback-preserving `PermissionError` propagation |
| `backend/app/analytics/pulse/scheduler.py` | **1K.5 repair** | Joins `Business` in `process_due_schedules` to exclude soft-deleted and archived workspaces |
| `backend/app/api/v1/endpoints/gateway.py` | 1K.2 | Passes authenticated `actor_user=ctx.user` into `DataGatewayService.ingest_into_core_models` |
| `backend/app/core/auth.py` | **1K.5 repair** | Rejects archived/soft-deleted businesses with HTTP 403 on explicit `get_auth_context` selection and excludes them from default/fallback resolution |
| `backend/app/main.py` | 1K.1 | Enforces startup fail-closed (`RuntimeError`) when `REDIS_REQUIRED=True` or `(is_production and REDIS_FAIL_CLOSED)` and Redis is unreachable |
| `backend/app/models/__init__.py` | 1K.1 / 1K.4 | Exports `MerchantAuthorizationRecord` and `GovernanceAuditEvent` |
| `backend/app/models/history.py` | 1K.4 + **1K.5 repair** | Defines append-only `GovernanceAuditEvent` ORM model and SQLAlchemy `before_update`/`before_delete` immutability listeners; Phase 1K.5 aligned index definitions 1-to-1 with Migration 025 |
| `backend/app/models/tenant.py` | 1K.4 | Adds nullable TZ-aware `Business.deleted_at` column, `Business.is_deleted` property, and `Business.soft_delete()` helper |
| `backend/app/scheduler_runner.py` | **1K.5 repair** | Aligns worker startup fail-closed policy with `main.py` so `REDIS_REQUIRED=True` aborts startup in non-production/staging environments too |
| `backend/app/services/data_gateway_service.py` | 1K.1 / 1K.2 + **1K.5 repair** | Enforces strict default unresolved-customer quarantine, compliance-role-verified anonymous policy, pre-commit authorization re-verification, and (1K.5) HTTP 403 block on archived/soft-deleted businesses |
| `backend/app/services/tenant_certification_policy.py` | 1K.1 / 1K.2 | Persisted `MerchantAuthorizationRecord` verification (status `ACTIVE`, tenant binding, scope check, expiry, non-placeholder DPA ref, non-placeholder verifier) |
| `backend/tests/test_merchant_onboarding_governance_finalization.py` | 1K.1 / 1K.2 | Updated governance finalization tests to use persisted compliance-verified authorizations |

### 1.3 New Phase 1K Untracked Files (In-Scope Candidates)
- `backend/alembic/versions/024_phase1k_merchant_authorizations.py`
- `backend/alembic/versions/025_phase1k4_compliance_retention_and_audit.py`
- `backend/app/models/authorization.py`
- `backend/app/services/authorization_service.py`
- `backend/app/services/governance_audit_service.py` *(includes Phase 1K.5 `pg_advisory_xact_lock` repair)*
- `backend/tests/test_phase1k_merchant_ingestion_readiness.py`
- `backend/tests/test_phase1k2_adversarial_verification.py`
- `backend/tests/test_phase1k4_compliance_retention_and_audit.py` *(includes 4 new Phase 1K.5 regression tests)*
- `backend/scripts/run_phase1k3_synthetic_merchant_rehearsal.py`
- `backend/scripts/run_phase1k4_postgresql_rehearsal.py`
- Rehearsal outputs:
  - `backend/reports/nexus_phase1k3_rehearsal_result.json`
  - `backend/reports/nexus_phase1k4_rehearsal_result.json`
  - `reports/nexus_phase1k4_postgresql_operational_rehearsal_report.md`

### 1.4 Unrelated Untracked & Ignored Files (Must Remain Excluded From Any Phase 1K Commit)
- **Unrelated untracked files present in working tree:** `.env.local.example`, `.env.production.template`, `backend/scripts/run_real_merchant_rehearsal.py`, `docs/demo/`, `docs/reports/*` (57 legacy report markdown/json files), `infra/aws/`.
- **Ignored local artifacts (`git status --ignored`):** `.env`, `.env.local`, `infra/staging/staging.env`, `backups/` (`backups/local/*.dump` from 2026-11-03), `data/tenants/`, `backend/data/`, `backend/nexus.db`, `backend/nexus_test.db`, `scratch/`, ignored security reports/runbooks, caches, and `frontend/node_modules/` / `frontend/dist/`.

---

## 2. Migration Integrity & Schema Parity

| Check | Target | Result | Evidence |
|---|---|---|---|
| Single Alembic head | Repo migrations | **PASS** | `alembic heads` reports single head: `025_phase1k4_compliance_retention_and_audit (head)` |
| Clean DB upgrade (`base → 025`) | Disposable PostgreSQL 16 (`nexus_phase1k5_disposable_mig_check`) | **PASS** | Executed all 25 revisions (`001` through `025`) cleanly |
| Live staging DB upgrade (`023 → 025`) | `nexus_staging_db` (`127.0.0.1:5433`) | **PASS** | Upgraded from `023_analyst_engine_user_id` (35 tables) → `025_phase1k4_compliance_retention_and_audit` (37 tables) |
| Foreign key `RESTRICT` constraint | Both disposable & staging DBs | **PASS** | `pg_constraint` confirms `fk_merchant_authorizations_business_id_businesses` has `confdeltype = 'r'` (`ON DELETE RESTRICT`) |
| `businesses.deleted_at` column | Both disposable & staging DBs | **PASS** | `timestamp with time zone`, `is_nullable = 'YES'`, indexed (`ix_businesses_deleted_at`) |
| Zero fabricated authorizations | `nexus_staging_db` | **PASS** | `SELECT COUNT(*) FROM merchant_authorization_records` = `0` after migration |
| Downgrade & re-upgrade round-trip (`025 → 023 → 025`) | Disposable PostgreSQL 16 | **PASS** | Cleanly dropped `governance_audit_events`, `merchant_authorization_records`, and `businesses.deleted_at` on downgrade to `023`, then cleanly re-upgraded to `025` |
| ORM vs Migration metadata parity (Phase 1K tables) | Disposable PostgreSQL 16 (`alembic.autogenerate.compare_metadata`) | **PASS (0 diffs)** | After Phase 1K.5 alignment of `GovernanceAuditEvent` indexes in `backend/app/models/history.py`, `compare_metadata` reported **0 diffs** across `merchant_authorization_records`, `governance_audit_events`, and `businesses` |

### Key Migration Findings & Caveats
1. **Phase 1K.5 Repair Applied (`models/history.py` index drift):** Reconciled ORM `__table_args__` to match Migration 025 exactly (**0 Phase 1K diffs**; 78 pre-existing metadata diffs remain in older unrelated tables).
2. **Mandatory Expand-Before-Code Deployment Ordering:** Because `Business.deleted_at` is mapped in `backend/app/models/tenant.py`, running Phase 1K.4+ application code against any database still on revision `<= 024` fails immediately with `psycopg.errors.UndefinedColumn: column "deleted_at" of relation "businesses" does not exist`. Migration `025` **must** run before rolling out new application binaries.
3. **Downgrade Risk & SQLite Caveat:** Downgrading `025 → 024` reverts the PostgreSQL FK back to `ON DELETE CASCADE` (no SQLite downgrade branch in 025) and drops `governance_audit_events`; downgrading `024 → 023` drops `merchant_authorization_records`.

---

## 3. Security & Authorization Findings

### 3.1 Ingestion Entry Point Coverage
Audited all `Sale(` persistence writers across `backend/app/`:
1. **`backend/app/services/data_gateway_service.py` (`ingest_into_core_models`):** Enforces archived/soft-deleted business rejection (`HTTP 403`, repaired in Phase 1K.5), pre-flight persisted authorization check, strict default unresolved-customer quarantine, compliance-role-verified anonymous policy, and pre-commit authorization re-verification (lines 2587–2609) to abort mid-flight revocations with atomic rollback.
2. **`backend/app/analytics/onboarding/postgres_service.py` (`ingest_table_to_nexus`):** Repaired in Phase 1K.5 to reject archived/soft-deleted businesses at entry, re-verify authorization immediately before `db.commit()`, and roll back while preserving `PermissionError`.
3. `cadence_generator.py`: Synthetic demo data generator only.

### 3.2 Authorization Lifecycle & RBAC
- `MerchantAuthorizationService` enforces server-side RBAC (`verify_actor_compliance_role`) and tenant membership checks on creation, verification, revocation, business soft-deletion, and historical evidence retrieval.
- Rejects missing, `PENDING_VERIFICATION`, `EXPIRED`, `REVOKED`, cross-tenant, scope-mismatched, placeholder DPA, and placeholder verifier records.

### 3.3 Archived / Soft-Deleted Workspace Isolation (Phase 1K.5 Repair)
- Patched `get_auth_context` (`backend/app/core/auth.py`), `DataGatewayService`, `PostgresOnboardingService`, `ContinuousIntelligenceScheduler`, and `PulseScheduler` to reject/exclude archived and soft-deleted businesses. Verified by 3 new Phase 1K.5 regression tests.

---

## 4. Audit Integrity Findings

### 4.1 Critical Concurrency Defect Caught & Repaired (`GovernanceAuditService`)
- **Defect Found in Live PostgreSQL Rehearsal:** Under concurrent `revoke_authorization` threads in Stage 12.1, PostgreSQL `READ COMMITTED` caused both threads' `SELECT ... ORDER BY revision DESC LIMIT 1 FOR UPDATE` to observe revision `6` and attempt to insert revision `7`, raising `UniqueViolation` on `uq_gov_audit_biz_rev` — which `authorization_service.py` caught with a warning, silently dropping an `AUTH_REVOKED` audit event (`9` events instead of `10`).
- **Phase 1K.5 Repair:** Added transaction-scoped per-business PostgreSQL advisory locking (`SELECT pg_advisory_xact_lock(hashtext(:lock_key))` keyed on `gov_audit:{business_id}`) in `backend/app/services/governance_audit_service.py`.
- **Post-Repair Verification:** Re-ran the full 16-stage PostgreSQL rehearsal; `UniqueViolation` warnings dropped to **0**, and Stage 13.1 verified **10/10** chained governance events (`latest_revision = 9`, `is_valid = True`).

### 4.2 Honest Threat-Model Limitations
1. `_compute_event_hash` hashes `prev_hash`, `business_id`, `revision`, `event_type`, `actor_id`, `timestamp_iso`, and `canonical_payload` — not `entity_type`, `entity_id`, `organization_id`, or `actor_role` directly.
2. `authorization_service.py` commits the authorization change before writing `GovernanceAuditEvent` in a separate `try/except` block.
3. ORM listeners do not defend against a privileged PostgreSQL superuser rewriting rows via direct SQL; requires PostgreSQL immutability triggers, least-privilege DB roles, and external WORM/RFC-3161 checkpoint anchoring before commercial production.

---

## 5. PostgreSQL & Redis Operational Findings

- **Redis Fail-Closed Alignment (Phase 1K.5 Repair):** Patched `backend/app/scheduler_runner.py` to match `backend/app/main.py` so `REDIS_REQUIRED=True` fails closed at startup even in staging/non-production environments. Verified via `test_phase1k5_scheduler_runner_fails_closed_when_redis_required`, live Redis 7 (`127.0.0.1:6380`) fail-closed Stage 11 (`HTTP 503`), and 59/59 Redis tests.
- **PostgreSQL Operational Behavior:** Verified atomic rollback on malformed CSV batches and concurrent revocation aborts, 3-thread concurrent duplicate CSV idempotency, watermark provisional-to-certified transitions, HITL approval ledger, and archived-business scheduler exclusion.

---

## 6. Backup & Restore Findings

- Native `pg_dump -F c` / `pg_restore` executed inside PostgreSQL 16 container strictly against disposable targets (`nexus_disposable_rehearsal_phase1k4` → `nexus_disposable_restore_phase1k4`), refusing protected DB names and dropping disposable targets in Stage 16.
- Archive SHA-256 attested: `08ad7f6fee5744266fafb20e9f72acd1319617aa79f06077fe095c86fe5f980a`.
- Restored parity verified: `8/8` orders, `$510.00` GMV, `REVOKED` auth record preserved, `10/10` governance audit chain valid (`PERFECT_PARITY`).
- **Honest Encryption & Retention Reality:** `pg_dump` archives and local Docker PostgreSQL volumes are **NOT encrypted at rest** (no AES-256 envelope encryption, KMS, or TDE), and automated retention/off-site WORM storage do not exist under the ₹0/month baseline.

---

## 7. Test & Verification Results

### 7.1 Executed Locally in Phase 1K.5 (Final Working Tree — Passed)
- **Core Phase 1K + 1K.2 + 1K.4/1K.5 + Governance Finalization:** **61 passed, 0 failed, 0 skipped** (re-run after final `pg_advisory_xact_lock` repair).
- **Disposable PostgreSQL Migration Round-Trip (`base → 025 → 023 → 025` + metadata parity):** **PASSED** (0 diffs on Phase 1K tables).
- **Phase 1K.3 Synthetic Rehearsal (SQLite):** **17/17 stages & 11/11 negative scenarios PASSED**.
- **Phase 1K.4 PostgreSQL 16 & Redis 7 Operational Rehearsal:** **16/16 stages PASSED** (10/10 governance audit events, 0 `UniqueViolation` warnings).
- **Targeted Subsystem Regression Suites (19 passing files across auth, schedulers, pulse, Redis, backup/restore, customer resolution, data gateway P30, SaaS multi-tenancy, retention, cadence gates, watermark, governance 1I.3, onboarding rehearsals):** **325 passed, 0 failed, 2 skipped**.

### 7.2 Confirmed CI-Blocking Regressions (19 Failures)
- **Simulated CI PostgreSQL Job (`alembic upgrade head` on disposable PG 16 + `REQUIRE_POSTGRES=true`):**
  - `test_e2e_business_acceptance_phase33.py`: **13 passed, 0 failed**
  - `test_postgres_migration_016_rehearsal.py`: **8 passed, 0 failed**
  - `test_postgres_migration_017_rehearsal.py`: **10 passed, 0 failed**
  - `test_postgres_integration_phase30.py`: **7 passed, 4 failed** (`test_pg_01` hardcoded `023_analyst_engine_user_id`; `test_pg_02, 03, 04` legacy CSVs without customer columns hit HTTP 400 quarantine)
  - `test_financial_correctness_remediation.py`: **3 passed, 10 failed** (10 legacy CSV fixtures without customer columns hit `data_gateway_service.py:1322` HTTP 400 quarantine)
- **Local SQLite / TestClient Regressions:**
  - `test_data_gateway.py`: **20 passed, 4 failed** (`test_08, 10, 12, 22` legacy CSVs without customer columns hit HTTP 400 quarantine)
  - `test_saas_lifecycle_phase20.py`: **4 passed, 1 failed** (`test_01` `apex_q1_sales.csv` without customer column hits HTTP 400 quarantine)

### 7.3 Previously Executed & Unrun Scope
- **Remote GitHub Actions CI:** Run `43612147949` passed on remote HEAD `ec17d1dd44cb5395717dc146f135920c238efef8` (pre-Phase-1K only). Zero CI runs exist for Phase 1K.1–1K.5 changes.
- **Unrun in Phase 1K.5:** Remaining ~107 backend test files, `python -m evaluation.runner --all --compare-baseline`, `python scripts/smoke_test.py --require-healthy`, and `frontend` typecheck/build (0 frontend files modified).

---

## 8. Known Limitations

1. **19 Confirmed CI Test Regressions in Pre-Phase-1K.1 Fixtures** (plus unrun remainder of `backend/tests/`).
2. **Audit Chain DBA Resistance & Hash Preimage** (no PG immutability triggers, no least-privilege DB role, no external WORM/TSA anchoring, `entity_type`/`entity_id`/`organization_id`/`actor_role` excluded from hash preimage).
3. **Unencrypted Local Backups & Volumes** (no KMS/envelope encryption or TDE).
4. **Non-Transactional Audit Logging** in `authorization_service.py`.
5. **Working Tree Hygiene** (57+ unrelated untracked files present in workspace).
6. **Expand-Before-Code Deployment Ordering** required for `businesses.deleted_at` (Migration 025).

---

## 9. Remaining Commercial Onboarding Blockers

Real merchant onboarding remains **STRICTLY PROHIBITED** until:
1. Executed MSA, DPA, and independently verified written merchant authorization exist in `merchant_authorization_records`.
2. KMS-backed encryption at rest covers PostgreSQL volumes, Redis persistence, tenant file storage, and backups, with off-site WORM retention.
3. PostgreSQL immutability triggers, least-privilege DB roles, and external tamper-evident checkpoint anchoring protect `governance_audit_events`.
4. Full GitHub Actions CI (`ci.yml` + `backup-restore-drill.yml`), TLS, secret management, alerting, and incident runbooks pass end-to-end.

---

## 10. Final Recommendation

### Recommendation: **`ACCEPT WITH CONDITIONS`** *(Controlled Synthetic Release Candidate Only)*

Mandatory pre-commit conditions before any Git staging, committing, or pushing:
1. Update `backend/tests/test_postgres_integration_phase30.py:219` expected Alembic head from `023_analyst_engine_user_id` to `025_phase1k4_compliance_retention_and_audit`.
2. Update the 18 failing legacy CSV fixtures (`test_financial_correctness_remediation.py`, `test_postgres_integration_phase30.py`, `test_data_gateway.py`, `test_saas_lifecycle_phase20.py`) to comply with Phase 1K.1's strict customer-resolution policy without weakening the fail-closed default.
3. Run the complete `backend/tests/` suite, `evaluation.runner --all --compare-baseline`, and `scripts/smoke_test.py --require-healthy` against a 025-migrated disposable PostgreSQL DB with 0 unexpected failures.
4. Stage strictly Phase 1K files and exclude all unrelated untracked workspace directories/files.

**Stopped for explicit user authorization. Zero Git staging, committing, pushing, merging, resetting, or discarding was performed.**
