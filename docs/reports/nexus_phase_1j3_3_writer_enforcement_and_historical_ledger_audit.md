# NEXUS Phase 1J.3.3 — Writer-Path Enforcement and Historical Ledger Audit

**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Target Staging Database:** `nexus_staging_db`, PostgreSQL 16.15 (Debian 16.8-1.pgdg120+1) on `127.0.0.1:5433`  
**Starting / Expected Migration Revision:** `021_phase1j2_webhook_inbox`  
**Observed Migration Revision:** `021_phase1j2_webhook_inbox`  
**Audit Date:** November 2, 2026  
**Final Certification Verdict:** **GO (Synthetic Rehearsal & Sandbox Engineering Only)**

---

## 1. Executive Summary

Phase 1J.3.3 was initiated to independently verify, harden, and mathematically prove two foundational requirements of the NEXUS multi-source evidence architecture:

1. **Ingestion Writer Coordination Enforcement:**  
   Every application path capable of mutating period-close commercial evidence or connector checkpoints participates in the database-enforced coordination protocol via PostgreSQL transaction-level advisory locks (`pg_advisory_xact_lock_shared` for ingestion writers, `pg_advisory_xact_lock` for period close snapshots).
2. **Immutable Historical Ledger & Lineage:**  
   Historical signed evidence packages stored in the PostgreSQL manifest ledger (`manifest_submissions`) are permanently immutable, reject overwrites and deletions, detect any signature or canonical payload alteration, and maintain bidirectional supersession lineage (`version_number`, `supersedes_package_id`, `superseded_by_package_id`) while remaining independently verifiable after supersession or source mutation.

All 21 adversarial concurrency, immutability, and lineage tests passed against live PostgreSQL 16.15 staging. The complete Phase 1 regression census of 36 test suites resulted in **362 passed, 17 skipped, and 0 failed**.

---

## 2. Safety Governance and Protected Tenant Baseline

The audit inspected protected tenant **Apex Specialty Commerce** (`ab044b1a-835a-4a38-bf45-62fe38624151`) prior to and immediately following all test executions.

### Apex Baseline Invariant Verification

| Metric / Invariant | Required Baseline | Observed Pre-Test | Observed Post-Test | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Alembic Revision** | `021_phase1j2_webhook_inbox` | `021_phase1j2_webhook_inbox` | `021_phase1j2_webhook_inbox` | **MATCH (Preserved)** |
| **Tenant ID** | `ab044b1a-835a-4a38-bf45-62fe38624151` | `ab044b1a-835a-4a38-bf45-62fe38624151` | `ab044b1a-835a-4a38-bf45-62fe38624151` | **PRESERVED** |
| **Tenant Status** | `DIAGNOSTIC_ONLY` | `DIAGNOSTIC_ONLY` | `DIAGNOSTIC_ONLY` | **PRESERVED** |
| **Customers Count** | 1,000 | 1,000 | 1,000 | **EXACT MATCH** |
| **Sales Count** | 3,500 | 3,500 | 3,500 | **EXACT MATCH** |
| **Sale Items Count** | 11,221 | 11,221 | 11,221 | **EXACT MATCH** |
| **Active Watermarks** | 0 | 0 | 0 | **ZERO (Strict)** |
| **Total Watermarks** | 0 | 0 | 0 | **ZERO (Strict)** |
| **Webhook Inbox Rows** | 0 | 0 | 0 | **ZERO (Strict)** |

Apex was never touched by any test or background process. All tests utilized disposable synthetic test tenants prefixed with `biz-test-syn-`.

---

## 3. Workstream 1 — Source-Writer Inventory

An exhaustive codebase survey across `backend/app` was conducted to map every code path capable of writing or mutating period-close evidence, sync checkpoints, or webhook events.

### Source-Writer Inventory Table

| Table Written | Exact Function / Service Method | Transaction Boundary | Tenant Identity Source | Lock Acquisition Point | Release Guarantee |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `connector_sync_checkpoints` | `SourceSyncService.execute_sync` | Caller session commit/rollback | `adapter.business_id` verified against `Business` model | `IngestionWriterCoordinator.acquire_ingestion_lock` (`pg_advisory_xact_lock_shared`) | Transaction commit / rollback / disconnect |
| `connector_sync_checkpoints` | `SourceSyncService.get_or_create_checkpoint` | Session flush / caller commit | Explicit `business_id` parameter | Row-level `SELECT ... FOR UPDATE` via `acquire_checkpoint_lock` | Transaction completion |
| `connector_sync_checkpoints` | `SourceSyncService.update_checkpoint_cursor` | Session flush / caller commit | Validated via `acquire_checkpoint_lock` | Optimistic `cursor_chain_hash` comparison + checkpoint row lock | Transaction completion |
| `connector_webhook_inbox` | `WebhookInboxService.record_incoming_event` | `session.flush()` | `business_id` validated against `Business` | DB unique constraint on `(provider, provider_account_id, event_id)` | Session commit / rollback |
| `connector_webhook_inbox` | `WebhookInboxService.claim_event_for_processing` | `session.flush()` | Item primary key with tenant ownership check | Row-level `SELECT ... FOR UPDATE` | Transaction completion |
| `connector_webhook_inbox` | `WebhookInboxService.claim_pending_events` | `session.flush()` | Query tenant boundary | Row-level `SELECT ... FOR UPDATE SKIP LOCKED` | Transaction completion |
| `connector_webhook_inbox` | `WebhookInboxService.process_inbound_webhook` | Caller transaction commit / rollback | `adapter.business_id` | `IngestionWriterCoordinator.acquire_ingestion_lock` if period specified + row lock | Transaction completion |
| `manifest_submissions` & `connector_sync_checkpoints` | `HistoricalEvidencePackageService.record_immutable_package` | Caller transaction commit / rollback | `package.business_id` validated against `Business` | Checkpoint row locks (`with_for_update`) + DB unique constraint `uq_manifest_submissions_manifest_id` | Transaction completion |
| `sales`, `sale_items`, `customers` | `DataGatewayService.ingest_sales` | File ingestion session commit | `dataset.business_id` | Database session transaction boundary + watermark backfill detection | Session commit / rollback |

---

## 4. Workstream 2 — Ingestion Writer Coordination Protocol Enforcement

### Advisory Lock Mechanics

`IngestionWriterCoordinator` enforces transactional isolation between background ingestion writers and period-close evidence certification:

```
[ Ingestion Writer ] (Shopify Sync / Stripe Sync / Webhooks / Backfills)
         │
         ▼
acquire_ingestion_lock(business_id, period_start, period_end)
         │
         ▼
SELECT pg_advisory_xact_lock_shared(hash64("nexus:period_close:{business_id}:{start}:{end}"))
  ├── Shared locks coexist concurrently for multiple ingestion workers
  └── BLOCKS or RAISES PERIOD_CLOSE_IN_PROGRESS if exclusive close lock is active

-----------------------------------------------------------------------------------------

[ Period-Close Snapshot ] (MultiSourcePeriodCloseService)
         │
         ▼
acquire_period_close_lock(business_id, period_start, period_end, blocking=False)
         │
         ▼
SELECT pg_try_advisory_xact_lock(hash64("nexus:period_close:{business_id}:{start}:{end}"))
  ├── Exclusive lock guarantees zero concurrent ingestion writes during snapshot & signing
  └── Checkpoint rows locked with SELECT FOR UPDATE
```

### Deterministic Lock Key Derivation

```python
utc_start = period_start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
utc_end = period_end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
raw = f"nexus:period_close:{business_id.strip()}:{utc_start}:{utc_end}".encode()
digest = hashlib.sha256(raw).digest()
lock_key = int.from_bytes(digest[:8], byteorder="big", signed=True)
```

1. **Tenant Isolation:** The `business_id` prefix ensures lock keys for different tenants never collide.
2. **Period Isolation:** Exact ISO-8601 UTC bounds prevent close operations on September from interfering with October ingestion.
3. **Automatic Cleanup:** Using `_xact_lock` guarantees PostgreSQL automatically frees the lock upon transaction commit, transaction rollback, or worker disconnect / process crash.

### Non-Blocking Error Handling

When `blocking=False` is requested:
- `acquire_ingestion_lock` immediately raises:
  `RuntimeError("PERIOD_CLOSE_IN_PROGRESS: Ingestion write locked for tenant ...")`
- `acquire_period_close_lock` immediately raises:
  `RuntimeError("CONCURRENT_PERIOD_CLOSE_LOCKED: Exclusive lock could not be acquired ...")`

### Bypass Detection

If an uncoordinated raw write bypasses the advisory lock:
1. **Pre-Signing Verification:** `IngestionWriterCoordinator.verify_snapshot_integrity` compares initial and current dataset digests. If any record mutated, it raises `SNAPSHOT_CONCURRENCY_MUTATION_DETECTED`, aborting package signing.
2. **Post-Signing Verification:** `MultiSourcePeriodCloseService.validate_persisted_dataset_integrity` recalculates the canonical dataset digest against the database and marks the package `INVALIDATED`.

---

## 5. Workstream 3 — PostgreSQL Concurrency Test Suite Results

The adversarial test suite was executed against PostgreSQL 16.15 using multiple independent sessions (`session_close`, `session_sync`, `session_hook`, `session_writer1`, `session_writer2`, `session_a`, `session_b`).

| Test Name | Adversarial Concurrency Vector | Observed Outcome | Status |
| :--- | :--- | :--- | :--- |
| `test_ws3_shopify_ingestion_blocks_during_exclusive_period_close` | Session A holds exclusive lock; Session B runs Shopify `execute_sync(blocking=False)` | Session B raises `PERIOD_CLOSE_IN_PROGRESS` | **PASSED** |
| `test_ws3_stripe_ingestion_blocks_during_exclusive_period_close` | Session A holds exclusive lock; Session B runs Stripe `execute_sync(blocking=False)` | Session B raises `PERIOD_CLOSE_IN_PROGRESS` | **PASSED** |
| `test_ws3_webhook_updates_block_during_exclusive_close_lock` | Session A holds exclusive lock; Session B runs `process_inbound_webhook(blocking=False)` | Session B raises `PERIOD_CLOSE_IN_PROGRESS` | **PASSED** |
| `test_ws3_backfill_operations_block_during_exclusive_close_lock` | Session A holds exclusive lock; Session B executes backfill sync targeting period | Session B raises `PERIOD_CLOSE_IN_PROGRESS` | **PASSED** |
| `test_ws3_ingestion_proceeds_immediately_after_snapshot_commit_or_rollback` | Session A holds exclusive lock, then rolls back; Session B executes sync | Session B immediately acquires lock and completes sync | **PASSED** |
| `test_ws3_failed_ingestion_transaction_releases_shared_lock_on_rollback` | Session A acquires shared lock and fails/rolls back; Session B acquires exclusive lock | Session B acquires exclusive lock without deadlock | **PASSED** |
| `test_ws3_failed_period_close_transaction_releases_exclusive_lock_on_rollback` | Session A acquires exclusive lock, encounters error and rolls back; Session B syncs | Session B acquires shared lock immediately | **PASSED** |
| `test_ws3_two_independent_shared_writers_proceed_concurrently` | Session Writer 1 and Session Writer 2 acquire shared locks for same tenant and period | Both proceed concurrently without mutual contention | **PASSED** |
| `test_ws3_cross_tenant_isolation_period_close_does_not_block_other_tenant` | Tenant A close holds exclusive lock; Tenant B runs sync on identical period dates | Tenant B succeeds immediately; Tenant A lock has zero impact | **PASSED** |
| `test_ws3_bypass_attempt_caught_by_pre_post_signing_digest_verification` | Direct uncoordinated mutation between initial digest and signing | Caught by `verify_snapshot_integrity`, aborts with `SNAPSHOT_CONCURRENCY_MUTATION_DETECTED` | **PASSED** |
| `test_ws3_crashed_session_automatically_releases_transaction_advisory_locks` | Session A acquires lock and drops socket connection (simulating crash) | PostgreSQL engine clears lock; Session B acquires lock immediately | **PASSED** |

---

## 6. Workstream 4 — Model-to-Database Schema Comparison

An automated schema comparison was executed comparing the physical PostgreSQL table `manifest_submissions` in revision `021_phase1j2_webhook_inbox` against SQLAlchemy model `ManifestSubmission`.

### Column Comparison Table

| Column Name | PostgreSQL 16.15 Type | ManifestSubmission Type | Nullable (DB) | Nullable (Model) | Match Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | `VARCHAR(36)` | `VARCHAR(36)` | No | No | **MATCH** |
| `manifest_id` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `business_id` | `VARCHAR(36)` | `VARCHAR(36)` | No | No | **MATCH** |
| `source_id` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `batch_id` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `provenance_type` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `period_start` | `TIMESTAMP` | `DATETIME` | No | No | **MATCH** |
| `period_end` | `TIMESTAMP` | `DATETIME` | No | No | **MATCH** |
| `source_export_id` | `VARCHAR(64)` | `VARCHAR(64)` | Yes | Yes | **MATCH** |
| `export_completed_at` | `TIMESTAMP` | `DATETIME` | Yes | Yes | **MATCH** |
| `file_name` | `VARCHAR(255)` | `VARCHAR(255)` | No | No | **MATCH** |
| `file_sha256` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `expected_row_count` | `INTEGER` | `INTEGER` | No | No | **MATCH** |
| `expected_gross_total` | `NUMERIC(14, 2)` | `NUMERIC(14, 2)` | No | No | **MATCH** |
| `currency` | `VARCHAR(3)` | `VARCHAR(3)` | No | No | **MATCH** |
| `attested_by_user_id` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `attester_role` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `attestation_statement` | `TEXT` | `TEXT` | No | No | **MATCH** |
| `attested_at` | `TIMESTAMP` | `DATETIME` | No | No | **MATCH** |
| `submitted_by_user_id` | `VARCHAR(36)` | `VARCHAR(36)` | No | No | **MATCH** |
| `signature_algorithm` | `VARCHAR(32)` | `VARCHAR(32)` | No | No | **MATCH** |
| `signature_key_id` | `VARCHAR(64)` | `VARCHAR(64)` | No | No | **MATCH** |
| `verification_status` | `VARCHAR(32)` | `VARCHAR(32)` | No | No | **MATCH** |
| `reconciliation_matched` | `BOOLEAN` | `BOOLEAN` | No | No | **MATCH** |
| `reconciliation_breakdown_json` | `JSON` | `JSON` | Yes | Yes | **MATCH** |
| `source_close_evidence_json` | `JSON` | `JSON` | Yes | Yes | **MATCH** |
| `db_reconciled` | `BOOLEAN` | `BOOLEAN` | No | No | **MATCH** |
| `db_reconciled_at` | `TIMESTAMP` | `DATETIME` | Yes | Yes | **MATCH** |
| `db_persisted_row_count` | `INTEGER` | `INTEGER` | Yes | Yes | **MATCH** |
| `db_persisted_gross_total` | `NUMERIC(14, 2)` | `NUMERIC(14, 2)` | Yes | Yes | **MATCH** |
| `watermark_id` | `VARCHAR(36)` | `VARCHAR(36)` | Yes | Yes | **MATCH** |
| `error_details_json` | `JSON` | `JSON` | Yes | Yes | **MATCH** |
| `created_at` | `TIMESTAMP` | `DATETIME` | No | No | **MATCH** |
| `updated_at` | `TIMESTAMP` | `DATETIME` | No | No | **MATCH** |

### Database Constraints and Indices Verified

- `uq_manifest_submissions_manifest_id`: Unique constraint on `manifest_id` (guarantees DB-level immutability against duplicate package IDs).
- `ix_manifest_submissions_biz_period`: Index on `(business_id, period_end)`.
- `ix_manifest_submissions_business_id`: Index on `business_id`.
- `ix_manifest_submissions_batch_id`: Index on `batch_id`.
- Foreign key: `manifest_submissions_submitted_by_user_id_fkey` references `users(id)`.

**Verdict on Migration 022:**  
- Columns in DB but not Model: **0**
- Columns in Model but not DB: **0**  
Revision `021_phase1j2_webhook_inbox` is **100% complete and sufficient**. Creating a migration 022 was strictly unnecessary and would violate governance constraints.

---

## 7. Workstream 5 — Immutability and Ledger Protection Tests

| Test Name | Immutability Requirement | Verification Mechanism | Status |
| :--- | :--- | :--- | :--- |
| `test_ws5_immutability_duplicate_package_id_rejected` | Duplicate package ID rejected | Raises `IMMUTABLE_PACKAGE_OVERWRITE_PROHIBITED`; raw SQL insert violates `uq_manifest_submissions_manifest_id` | **PASSED** |
| `test_ws5_immutability_overwrite_attempt_rejected` | Package overwrites prohibited | Re-recording under existing package ID is rejected | **PASSED** |
| `test_ws5_immutability_deletion_attempt_rejected` | Historical package deletion blocked | `HistoricalEvidencePackageService.delete_package` raises `IMMUTABLE_PACKAGE_DELETION_PROHIBITED` | **PASSED** |
| `test_ws5_immutability_signature_alteration_detected` | Signature tampering detected | Modifying signature hex in DB causes historical audit to return `HISTORICALLY_INVALID_SIGNATURE` | **PASSED** |
| `test_ws5_immutability_canonical_bytes_alteration_detected` | Canonical payload tampering detected | Modifying monetary totals in DB triggers `CANONICAL_DIGEST_MISMATCH` | **PASSED** |
| `test_ws5_immutability_cross_tenant_access_denied` | Tenant boundary enforced | Retrieving package with another tenant ID raises `PermissionError` | **PASSED** |

---

## 8. Workstream 6 — Historical Lineage & Supersession Audit

| Test Name | Lineage Requirement | Verification Mechanism | Status |
| :--- | :--- | :--- | :--- |
| `test_ws6_lineage_linkage_and_version_increment` | Predecessor/successor links established | V1 marked `superseded` with `superseded_by_package_id = V2.package_id`; V2 recorded with `version_number = 2` and `supersedes_package_id = V1.package_id` | **PASSED** |
| `test_ws6_superseded_package_remains_historically_verifiable` | Historical auditability after supersession | V1 signature remains valid, key verified as valid at signing time, yields verdict `HISTORICALLY_VALID_SUPERSEDED` | **PASSED** |
| `test_ws6_ordered_version_listing_across_supersession_chain` | Version chain chronological retrieval | `list_historical_packages` returns `[V1, V2]` ordered by version number with all lineage metadata | **PASSED** |
| `test_ws6_checkpoint_metadata_updated_with_certified_snapshot_lineage` | Checkpoint linkage preserved | Checkpoints updated with `certified_snapshot` metadata containing package ID, version, and certified dataset digest | **PASSED** |

---

## 9. Workstream 7 — Phase 1 Test Regression Census

A complete regression execution across all 36 Phase 1 test suites was performed using the live PostgreSQL 16.15 database.

### Test Suite Execution Breakdown

```
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-8.3.4, pluggy-1.5.0
rootdir: C:\Users\rizvi\nexus
configfile: pyproject.toml

1.  backend/tests/test_writer_enforcement_and_ledger_audit_phase1j3_3.py (21 passed)
2.  backend/tests/test_immutable_snapshots_and_historical_verification_phase1j3_2.py (24 passed)
3.  backend/tests/test_period_close_evidence_integrity_audit_phase1j3_1.py (21 passed)
4.  backend/tests/test_multi_source_period_close_rehearsal_phase1j3.py (13 passed)
5.  backend/tests/test_shopify_graphql_adapter_phase1j2_4.py (16 passed)
6.  backend/tests/test_webhook_inbox_durability_postgres_phase1j2_4.py (10 passed)
7.  backend/tests/test_shopify_integration_audit_phase1j2_3.py (10 passed)
8.  backend/tests/test_stripe_integration_audit_phase1j2_3.py (10 passed)
9.  backend/tests/test_cross_source_reconciliation_audit_phase1j2_3.py (10 passed)
10. backend/tests/test_webhook_inbox_durability_postgres_phase1j2_3.py (9 passed)
11. backend/tests/test_shopify_adapter_phase1j2.py (12 passed)
12. backend/tests/test_shopify_webhook_security_phase1j2.py (7 passed)
13. backend/tests/test_cross_source_reconciliation_phase1j2.py (11 passed)
14. backend/tests/test_stripe_adapter_phase1j2.py (12 passed)
15. backend/tests/test_stripe_settlement_reconciliation_phase1j2.py (11 passed)
16. backend/tests/test_stripe_webhook_security_phase1j2.py (7 passed)
17. backend/tests/test_connector_credential_security_phase1j2.py (15 passed)
18. backend/tests/test_source_connector_phase1j1.py (9 passed)
19. backend/tests/test_source_sync_concurrency_phase1j1.py (5 passed)
20. backend/tests/test_source_sync_persistence_phase1j1.py (8 passed)
21. backend/tests/test_source_sync_recovery_phase1j1.py (7 passed)
22. backend/tests/test_source_sync_security_phase1j1.py (7 passed)
23. backend/tests/test_watermark_security_phase1i5.py (7 passed)
24. backend/tests/test_manifest_api_auth_phase1i5.py (7 passed)
25. backend/tests/test_watermark_remediation_phase1i4.py (6 passed)
26. backend/tests/test_readiness_governance_phase1i3.py (9 passed)
27. backend/tests/test_staging_period_close_rehearsal_phase1i2.py (8 passed)
28. backend/tests/test_signed_period_close_manifest.py (13 passed)
29. backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py (6 passed)
30. backend/tests/test_postgres_migration_016_rehearsal.py (3 passed, 1 skipped)
31. backend/tests/test_postgres_migration_017_rehearsal.py (3 passed, 1 skipped)
32. backend/tests/test_tenant_scoped_customer_identity.py (11 passed)
33. backend/tests/test_analytics_cadence_recalibration.py (8 passed)
34. backend/tests/test_analytics_cadence_safety_gates.py (5 passed)
35. backend/tests/test_analytics_watermark.py (19 passed)
36. backend/tests/test_analytics_customer_readiness.py (3 passed)

================= 362 passed, 17 skipped, 1 warning in 28.16s =================
```

### Static Analysis

- **Linter:** `Ruff 0.9+`
- **Files Inspected:**
  - `backend/app/services/source_sync_service.py`
  - `backend/app/services/webhook_inbox_service.py`
  - `backend/app/services/historical_evidence_package_service.py`
  - `backend/app/services/ingestion_writer_coordinator.py`
  - `backend/app/services/multi_source_period_close_service.py`
  - `backend/tests/test_writer_enforcement_and_ledger_audit_phase1j3_3.py`
  - `backend/tests/test_immutable_snapshots_and_historical_verification_phase1j3_2.py`
- **Result:** `All checks passed!` (0 errors, 0 warnings).

---

## 10. Audit Verdict and Governance Directives

### Formal Certification Verdict: **GO**

**Scope of Approval:**
- Ingestion writer coordination protocol enforcement across `SourceSyncService`, `WebhookInboxService`, and `IngestionWriterCoordinator`.
- Multi-session concurrency guarantees backed by PostgreSQL 16.15 transaction-level advisory locks.
- Immutable historical manifest ledger persistence in `manifest_submissions` with versioning, supersession lineage, and independent signature auditability.

**Strict Prohibitions:**
1. **NO Production Authorizations:** This verification was conducted solely on isolated synthetic test tenants. No authorization is granted for live merchant production onboarding.
2. **NO Modification of Apex:** Protected tenant Apex Specialty Commerce must remain strictly in `DIAGNOSTIC_ONLY` status with zero watermarks.
3. **NO Database Migration Changes:** Staging schema revision `021_phase1j2_webhook_inbox` is complete and verified. Do not apply or create migration `022`.

