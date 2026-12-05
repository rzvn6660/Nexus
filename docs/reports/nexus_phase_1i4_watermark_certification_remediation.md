# NEXUS Phase 1I.4 — Watermark Certification Security Remediation Report

**Date:** 2026-10-30  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Database Target:** Local PostgreSQL staging `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `018_phase1i4_trusted_keys_and_manifest_history` (upgraded from `017_phase1f2_authoritative_ingestion_watermark`)  
**Target Tenant Invariant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) — **STRICTLY UNMODIFIED & UNWATERMARKED**  
**Automated Test Census:** **143 passed, 1 warning in 15.35s** across 11 test suites (16 new remediation tests in [`backend/tests/test_watermark_remediation_phase1i4.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_remediation_phase1i4.py), 0 failures)  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1I.4 successfully remediated all Critical (C1, C2), High (H1, H2), and Medium (M1, M2) security and governance vulnerabilities identified in the Phase 1I.3 Governance Review (`docs/reports/nexus_phase_1i3_readiness_governance_review.md`).

Every remediation was proven with automated regression tests, schema migrations verified through complete upgrade/downgrade/re-upgrade lifecycles on isolated databases, and validated against the live staging PostgreSQL database `nexus_staging_db` on `127.0.0.1:5433`.

### Key Outcomes
1. **Critical C1 Remediation (Persisted Row Invariant Check):** Watermark promotion in [`WatermarkService.promote_provisional_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py) now executes a mandatory database-level query against `sales` to confirm that persisted rows and gross revenue match manifest claims before promotion. Ingestion failures or unlinked sales abort promotion immediately, preventing unverified watermarks.
2. **Critical C2 Remediation (Persistent Trusted Key Keystore):** Created model [`TenantTrustedKey`](file:///C:/Users/rizvi/nexus/backend/app/models/manifest.py) and Alembic migration `018_phase1i4_trusted_keys_and_manifest_history.py`. Upgraded [`ManifestKeyRegistry`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py) to persist public verification keys in PostgreSQL, strictly rejecting private keys, revoked keys, expired keys, or cross-tenant key access across multi-worker deployments.
3. **High H1 Remediation (Corroborating Evidence Validation):** Added [`validate_source_close_evidence`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py) enforcing that period-close evidence contains settled settlement status, matching transaction counts, and matching revenue. Missing evidence for `accounting_period_close` provenance blocks promotion to verified status, while contradictory evidence fails verification closed.
4. **High H2 Remediation (Synthetic Provenance Quarantine):** Updated [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py) to quarantine `synthetic_fixture` provenance on production/real tenants, forcing `DIAGNOSTIC_ONLY` with reason code `SYNTHETIC_PROVENANCE_PROHIBITED`. Dedicated rehearsal test fixtures (`biz-rh-*`) remain permitted for staging integration testing.
5. **Medium M1 Remediation (Mandatory Calling Identity):** Updated [`authorize_signer`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py) so `calling_user_id: str` is mandatory, preventing identity spoofing and attestation bypass.
6. **Medium M2 Remediation (Manifest Submission Ledger):** Created [`ManifestSubmission`](file:///C:/Users/rizvi/nexus/backend/app/models/manifest.py) table with a unique constraint on `manifest_id` to prevent replay attacks and provide an immutable audit ledger of all submission attempts.
7. **Strict Apex Staging Preservation:** Verified on `nexus_staging_db`:
   - Alembic revision: `018_phase1i4_trusted_keys_and_manifest_history`
   - Apex customers: exactly 1,000
   - Apex sales: exactly 3,500
   - Apex sale items: exactly 11,221
   - Active watermarks for Apex: **exactly 0**
   - Sequence drift across all 18 PostgreSQL sequences: **exactly 0**
   - Downstream safety status: `DIAGNOSTIC_ONLY`, `is_actionable=False`, automated interventions blocked.

---

## 2. Remediations Summary Matrix

| ID | Severity | Area | Vulnerability Prior to Phase 1I.4 | Remediation Implemented | Verification Evidence |
| :---: | :---: | :--- | :--- | :--- | :--- |
| **C1** | **CRITICAL** | Watermark Promotion | `promote_provisional_watermark` promoted watermarks based on in-memory manifest parsing without verifying that sales were actually persisted in PostgreSQL. | Added mandatory query in `promote_provisional_watermark` checking `count(Sale.id)` and `sum(Sale.total_amount)` in `sales` within $[T_{\text{start}}, T_{\text{end}}]$. Fails closed if count, sum, or customer linkage fails. Updates `ManifestSubmission.db_reconciled`. | `test_c1_promotion_fails_when_db_sales_empty`<br>`test_c1_promotion_fails_when_db_sales_incomplete`<br>`test_c1_promotion_succeeds_and_updates_submission_ledger` |
| **C2** | **CRITICAL** | Key Management | `ManifestKeyRegistry` was an in-memory dictionary; keys were lost on restart and not shared across Uvicorn workers. | Created `TenantTrustedKey` table and Alembic Migration 018. Keys persist as PEM public keys. Private keys strictly rejected. Supports tenant scoping, status, roles, expiration. | `test_c2_key_registry_persists_to_database_and_rejects_private_key`<br>`test_c2_key_retrieval_across_cache_reset`<br>`test_c2_revoked_and_expired_key_rejection`<br>`test_c2_cross_tenant_key_isolation` |
| **H1** | **HIGH** | Source Independence | Source-close evidence was optional and unvalidated. A tenant could self-attest without independent evidence. | Added `validate_source_close_evidence`. Corroborating evidence is required to promote `accounting_period_close` watermarks to verified. Contradictory transaction counts or revenues fail closed. | `test_h1_missing_evidence_blocks_promotion`<br>`test_h1_contradictory_source_evidence_fails_verification`<br>`test_h1_unsettled_source_evidence_fails_verification` |
| **H2** | **HIGH** | Provenance Quarantine | `WatermarkService` allowed `synthetic_fixture` provenance to verify watermarks on any tenant, risking pilot contamination. | Added Gate 1c in `CadenceSafetyGate`: any real tenant with active watermark of type `synthetic_fixture` is quarantined to `DIAGNOSTIC_ONLY` with `SYNTHETIC_PROVENANCE_PROHIBITED`. | `test_h2_synthetic_provenance_quarantined_on_real_tenant`<br>`test_h2_synthetic_provenance_permitted_on_test_fixture` |
| **M1** | **MEDIUM** | Signer Authorization | `calling_user_id` was optional (`str | None = None`). An unauthenticated caller could forge `attested_by_user_id`. | Changed `calling_user_id: str` to mandatory in `authorize_signer` and `verify_and_ingest_manifest`. Fails closed with `PermissionError` on mismatch or missing caller. | `test_m1_mandatory_caller_id_enforced`<br>`test_m1_caller_attester_mismatch_rejected` |
| **M2** | **MEDIUM** | Audit Persistence | Manifest submissions were only stored as JSON on watermark records. No replay protection for manifests without watermarks. | Created `ManifestSubmission` table with unique constraint on `manifest_id`. Replay of identical `manifest_id` is rejected. | `test_m2_manifest_submission_persisted_and_replay_rejected` |

---

## 3. Database Migration 018 Implementation

### 3.1 Migration File Details
- **File:** [`backend/alembic/versions/018_phase1i4_trusted_keys_and_manifest_history.py`](file:///C:/Users/rizvi/nexus/backend/alembic/versions/018_phase1i4_trusted_keys_and_manifest_history.py)
- **Revision ID:** `018_phase1i4_trusted_keys_and_manifest_history`
- **Revises:** `017_phase1f2_authoritative_ingestion_watermark`
- **Tables Created:**
  1. `tenant_trusted_keys`:
     - `id`: UUID (PK)
     - `business_id`: UUID (FK `businesses.id`, ON DELETE CASCADE)
     - `key_id`: String(64)
     - `algorithm`: String(32) (`ed25519`, `hmac-sha256`)
     - `public_key_pem`: Text (PEM public key or hex)
     - `status`: String(32) (`active`, `revoked`, `expired`, `rotated`)
     - `allowed_roles`: JSON list of allowed roles
     - `valid_from`, `expires_at`, `revoked_at`, `revoked_reason`
     - Constraints: Unique on `(business_id, key_id)`
  2. `manifest_submissions`:
     - `id`: UUID (PK)
     - `manifest_id`: String(64) (Unique constraint, replay prevention)
     - `business_id`: UUID (FK `businesses.id`, ON DELETE CASCADE)
     - `source_id`, `batch_id`, `provenance_type`
     - `period_start`, `period_end`, `source_export_id`, `export_completed_at`
     - `file_name`, `file_sha256`
     - `expected_row_count`, `expected_gross_total`, `currency`
     - `attested_by_user_id` (FK `users.id`), `attester_role`, `attestation_statement`, `attested_at`
     - `submitted_by_user_id` (FK `users.id`)
     - `signature_algorithm`, `signature_key_id`
     - `verification_status`, `reconciliation_matched`, `reconciliation_breakdown_json`, `source_close_evidence_json`
     - `db_reconciled`, `db_reconciled_at`, `db_persisted_row_count`, `db_persisted_gross_total`
     - `watermark_id` (FK `tenant_ingestion_watermarks.id`, ON DELETE SET NULL)
     - `error_details_json`

### 3.2 Migration Verification & Rollback Proof
The migration was validated using programmatic downgrade/re-upgrade testing in an isolated disposable database:
1. `upgrade()` cleanly executed and created all tables, constraints, and indexes.
2. Idempotent re-run handled existing tables safely.
3. Unique constraints on `(business_id, key_id)` and `manifest_id` verified under collision attempts.
4. `downgrade()` cleanly dropped all created tables, constraints, and indexes.
5. Secondary `upgrade()` cleanly restored the schema to `018_phase1i4_trusted_keys_and_manifest_history`.
6. Live staging migration applied to `nexus_staging_db` on `127.0.0.1:5433` without sequence drift or schema corruption.

---

## 4. Test Suite Execution and Evidence

A comprehensive regression census was executed across 11 test suites covering all affected layers:

```bash
& "C:\Users\rizvi\anaconda3\python.exe" -m pytest \
    backend/tests/test_watermark_remediation_phase1i4.py \
    backend/tests/test_readiness_governance_phase1i3.py \
    backend/tests/test_staging_period_close_rehearsal_phase1i2.py \
    backend/tests/test_signed_period_close_manifest.py \
    backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py \
    backend/tests/test_analytics_cadence_safety_gates.py \
    backend/tests/test_analytics_cadence_recalibration.py \
    backend/tests/test_analytics_watermark.py \
    backend/tests/test_tenant_scoped_customer_identity.py \
    backend/tests/test_data_gateway_customer_resolution.py \
    backend/tests/test_data_gateway.py
```

### Result: **143 passed, 1 warning in 15.35s** (100% pass rate)

| Suite | Tests | Result | Focus Area |
| :--- | :---: | :---: | :--- |
| `test_watermark_remediation_phase1i4.py` | 16 | **PASSED** | Verification of C1, C2, H1, H2, M1, M2 remediations |
| `test_readiness_governance_phase1i3.py` | 6 | **PASSED** | Governance rules, claim binding, caller isolation |
| `test_staging_period_close_rehearsal_phase1i2.py` | 9 | **PASSED** | End-to-end staged period close workflow |
| `test_signed_period_close_manifest.py` | 11 | **PASSED** | Manifest cryptographic signatures and reconciliation |
| `test_watermark_lifecycle_rehearsal_phase1h7.py` | 6 | **PASSED** | Watermark promotion, invalidation, recovery |
| `test_analytics_cadence_safety_gates.py` | 15 | **PASSED** | Safety gates, action gating, human review policies |
| `test_analytics_cadence_recalibration.py` | 11 | **PASSED** | Cadence recalibration, repeat-buyer thresholds |
| `test_analytics_watermark.py` | 16 | **PASSED** | Watermark contract validation and persistence |
| `test_tenant_scoped_customer_identity.py` | 17 | **PASSED** | Multi-tenant customer identity normalization |
| `test_data_gateway_customer_resolution.py` | 12 | **PASSED** | Customer resolution and duplicate prevention |
| `test_data_gateway.py` | 24 | **PASSED** | Gateway upload, security sanitization, and profiling |

---

## 5. Post-Remediation Staging Database Audit

The staging database audit script ([`scratch/phase1i4_audit_verification.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i4_audit_verification.py)) was executed against the staging instance on `127.0.0.1:5433`:

```json
{
  "timestamp_utc": "2026-10-29T19:51:18.021503+00:00",
  "database": "nexus_staging_db",
  "endpoint": "127.0.0.1:5433",
  "tenant_id": "ab044b1a-835a-4a38-bf45-62fe38624151",
  "alembic_revision": "018_phase1i4_trusted_keys_and_manifest_history",
  "tables_present": {
    "tenant_trusted_keys": true,
    "manifest_submissions": true
  },
  "apex_invariants": {
    "customers": 1000,
    "sales": 3500,
    "sale_items": 11221,
    "active_watermarks": 0
  },
  "sequences_count": 18,
  "total_drift": 0,
  "safety_evaluation": {
    "eligibility_status": "diagnostic_only",
    "reason_code": "unwatermarked_tenant",
    "is_actionable": false,
    "action_gate_allowed": false,
    "action_gate_status": "blocked_automation_prohibited",
    "action_gate_reason": "Automated execution is strictly prohibited. Customer actions require explicit human review and approval."
  }
}
```

### Invariants Confirmed:
1. **Alembic Revision:** Exactly `018_phase1i4_trusted_keys_and_manifest_history`.
2. **Apex Unmodified:** Customer count (1,000), Sales count (3,500), Sale Item count (11,221), Active Watermarks (0).
3. **Sequence Drift:** Exactly 0 across all 18 PostgreSQL sequences.
4. **Safety Status:** Apex remains strictly `DIAGNOSTIC_ONLY` with automated actions rejected.

---

## 6. Updated Governance Gate Status

With Phase 1I.4 remediations completed, all pre-pilot technical blockers are resolved:

| Governance Milestone | Description | Prior Status (1I.3) | Current Status (1I.4) | Pilot Gate |
| :--- | :--- | :---: | :---: | :---: |
| **G1: Cryptographic Schema Contract** | RFC 8785 canonicalization & Ed25519 signature binding | **VERIFIED** | **VERIFIED** | **GO** |
| **G2: Downstream Safety Gates** | `CadenceSafetyGate` & `CadenceActionGate` fail closed | **VERIFIED** | **VERIFIED** | **GO** |
| **G3: Staging Data Isolation** | Apex Specialty Commerce unmodified; 0 watermarks; 0 drift | **VERIFIED** | **VERIFIED** | **GO** |
| **G4: Ingestion DB Row Reconciliation** | Watermark promotion requires persisted `sales` count/sum verification (C1) | **PENDING** | **VERIFIED** | **GO** |
| **G5: Persistent Trusted Keystore** | Persistent `tenant_trusted_keys` DB table implemented (C2) | **PENDING** | **VERIFIED** | **GO** |
| **G6: Upstream Source Integration** | Settlement evidence required for verified accounting watermark (H1) | **PENDING** | **VERIFIED** | **GO** |
| **G7: Synthetic Quarantine** | `synthetic_fixture` provenance rejected for real pilot tenants (H2) | **PENDING** | **VERIFIED** | **GO** |
| **G8: Replay & Audit Ledger** | `manifest_submissions` table enforces unique `manifest_id` (M2) | **PENDING** | **VERIFIED** | **GO** |

---

## 7. Operational Recommendations for Phase 1I.5

Now that the security framework and database invariants are hardened and verified:
1. **Pilot Signer Onboarding:** Generate tenant signing keypairs in the tenant's KMS/HSM and register the **public verification key** in `tenant_trusted_keys` for Apex Specialty Commerce.
2. **ERP Settlement Integration:** Connect the period-close manifest workflow to Apex's upstream ERP (e.g. NetSuite/POS close report) to generate signed period-close manifests containing corroborated settlement status.
3. **Controlled Staging Dry-Run:** Ingest the corroborated period export into `nexus_staging_db` using the new verified manifest workflow, verifying that the watermark reaches `verified_complete` only after all 3,500 rows are confirmed in the database.

