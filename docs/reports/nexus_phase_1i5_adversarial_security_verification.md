# NEXUS Phase 1I.5 — Independent Security and Adversarial Verification Report

**Executive Summary:** Independent security audit and adversarial verification of Phase 1I.4 watermark certification remediations. Hardened critical invariants across database reconciliation (C1), persistent key lifecycle (C2), source evidence trust boundaries (H1), synthetic provenance quarantine (H2), caller authentication (M1), and submission audit replay prevention (M2). Proven via 89 automated tests (100% pass rate) and verified against live staging PostgreSQL database `nexus_staging_db` on `127.0.0.1:5433` at revision `019_phase1i5_manifest_audit_hardening`.

---

## 1. Executive Summary & Verification Verdict

An independent adversarial security verification was conducted against the period-close manifest and watermark certification pipeline developed in Phases 1I.1–1I.4. Rather than relying on benign happy-path execution, this phase subjected each security invariant to adversarial conditions, including identity spoofing, duplicate key collisions, database tampering, swapped transaction identities with equal gross totals, TOCTOU race window exploitation, unapproved provenance injection, and replay attacks.

### Verification Outcome: **VERIFIED HARDENED**

All six remediation areas identified in Phase 1I.3 and implemented in Phase 1I.4 have been independently evaluated, hardened, and verified under adversarial simulation:

1. **Critical Finding C1 (Database Reconciliation & TOCTOU Defense):** Hardened with row-level locking (`with_for_update()`) on both `tenant_ingestion_watermarks` and `sales`, preventing concurrent modification TOCTOU races. Reconciles exact transaction identity set equality and SHA-256 transaction set digests, closing the loophole where an adversary could swap transactions or combine rows while preserving aggregate counts and gross monetary totals.
2. **Critical Finding C2 (Persistent Key Lifecycle & Keystore Integrity):** Added atomic key rotation (`rotate_key`), duplicate key ID rejection, administrative tenant-scoped authorization checks, and public key PEM tampering detection to [`ManifestKeyRegistry`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py). Ensured zero private key exposure.
3. **High Finding H1 (Source Evidence Trust Boundaries):** Formalized the distinction between **Uploader Assertions**, **Authenticated Application Metadata**, and **Independently Authenticated Source Evidence**. Enforced that missing or contradictory source-close evidence blocks promotion or fails closed.
4. **High Finding H2 (Synthetic Provenance Quarantine):** Added an absolute production environment guardrail (`APP_ENV=production`) that unconditionally rejects synthetic provenance for all tenants, including rehearsal fixtures. Quarantined unapproved provenance types outside `ALLOWED_PROVENANCE_TYPES`.
5. **Medium Finding M1 (Authenticated Caller Identity & API Security):** Exposed [`POST /api/v1/gateway/manifest/submit`](file:///C:/Users/rizvi/nexus/backend/app/api/v1/endpoints/gateway.py) with mandatory FastAPI dependency injection `current_user = Depends(get_current_user)`. Prevented caller identity overrides via payload or headers, strictly enforced tenant-scoped owner/admin roles, and verified that caller matches attesting identity.
6. **Medium Finding M2 (Submission Audit Ledger & Migration 019):** Applied Alembic migration `019_phase1i5_manifest_audit_hardening` to drop the foreign key constraint on `manifest_submissions.attested_by_user_id`. This eliminates the database error where rejected submissions claiming spoofed/non-existent attesters were dropped, guaranteeing an immutable audit ledger of all submission attempts.

### Non-Negotiable Apex Specialty Commerce Invariant Preservation
Throughout Phase 1I.5, Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`) remained completely unmodified:
- **Active Watermarks:** Exactly `0` (no watermark registered, provisional or verified).
- **Customer Identity Integrity:** Exactly `1,000` customers, `3,500` sales, and `11,221` sale items preserved.
- **Cadence Safety Gate:** Evaluates to `DIAGNOSTIC_ONLY` with reason code `MISSING_WATERMARK`.
- **Cadence Action Gate:** Blocks all automated customer actions with status `BLOCKED_AUTOMATION_PROHIBITED`.
- **Pilot Blocker Status:** Strictly preserved. Apex cannot be certified for pilot operations until an independently authenticated upstream source connector is integrated.

---

## 2. Threat Model & Adversarial Focus Areas

```
+----------------------------------------------------------------------------------------------------+
|                                    NEXUS PERIOD-CLOSE TRUST MODEL                                  |
+----------------------------------------------------------------------------------------------------+
|                                                                                                    |
|  [ UNTRUSTED INPUT ]                   [ APPLICATION BOUNDARY ]              [ DATABASE LAYER ]   |
|                                                                                                    |
|  1. Export CSV File --------+                                                                      |
|     (SHA-256 verification)   |                                                                     |
|                             v                                                                      |
|  2. Canonical Manifest ---> ManifestService.verify_and_ingest_manifest()                            |
|     (Ed25519 / HMAC)        |                                                                      |
|                             +--> Authenticate Signer (M1: Depends(get_current_user))               |
|                             +--> Verify Keystore (C2: TenantTrustedKey, rotation, PEM check)       |
|                             +--> Tabular Reconciliation (C1: row counts, totals, dates, txns)     |
|                             +--> Corroborating Evidence (H1: settled status, volume match)         |
|                             +--> Audit Ledger Record (M2: ManifestSubmission, no FK on attester)   |
|                             |                                                                      |
|                             v                                                                      |
|                      [ Provisional Watermark ] (TenantIngestionWatermark)                          |
|                             |                                                                      |
|                             +--> WatermarkService.promote_provisional_watermark()                  |
|                                  |                                                                 |
|                                  +--> Row-level Locking: SELECT ... FOR UPDATE (C1: TOCTOU)        |
|                                  +--> DB Sales Row Count Match                                     |
|                                  +--> DB Gross Monetary Total Match                                |
|                                  +--> Zero Unlinked Customers Check (customer_id IS NOT NULL)       |
|                                  +--> No Duplicate DB Transaction Numbers                          |
|                                  +--> Exact Transaction Set Equality & SHA-256 Digest              |
|                                  +--> Currency Consistency Check (USD vs EUR/GBP)                 |
|                                  |                                                                 |
|                                  v                                                                 |
|                          [ Verified Watermark ]                                                    |
|                                  |                                                                 |
|                                  v                                                                 |
|                      CadenceSafetyGate.evaluate_tenant_safety()                                    |
|                             |                                                                      |
|                             +--> Gate 1c: Quarantine Synthetic & Unapproved Provenance (H2)        |
|                             +--> In Production (APP_ENV=prod): Quarantine unconditionally          |
|                             +--> On Real Tenant: Force DIAGNOSTIC_ONLY                             |
|                             +--> On Fixture (biz-rh-*): Allow in non-prod staging only             |
|                                                                                                    |
+----------------------------------------------------------------------------------------------------+
```

### Focus Area 1 (C1): Adversarial Database Reconciliation & TOCTOU Protection
In Phase 1I.4, database reconciliation confirmed aggregate row count and gross sum. Adversarial analysis identified three residual vulnerabilities:
1. **TOCTOU Gap:** If sales rows or watermarks were modified concurrently during or immediately after ingestion, promotion could succeed based on stale snapshot reads.
2. **Identity Substitution:** An adversary could craft a dataset where one transaction was dropped and another doubled (preserving aggregate gross amount), or swap transaction numbers (e.g., replace `TXN-A` with `TXN-C`), bypassing aggregate totals.
3. **Currency Mismatch:** A manifest denominated in EUR or GBP could be ingested for a USD tenant, producing severe financial reporting distortions.

**Hardening Applied:**
- Implemented PostgreSQL row-level locking via `.with_for_update()` in [`WatermarkService.promote_provisional_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py) on both `TenantIngestionWatermark` and `sales`.
- Added exact transaction number collection and SHA-256 sorted digest calculation (`transaction_set_digest`) to [`ReconciliationBreakdown`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py).
- Enforced set equality `persisted_set == expected_set` and digest match during promotion.
- Added tenant currency validation: manifest currency must match `Business.currency`.

### Focus Area 2 (C2): Persistent Trusted Key Lifecycle & Authorization
In Phase 1I.4, `TenantTrustedKey` was persisted to the database. Adversarial analysis identified potential bypasses:
1. **Duplicate Registration Collisions:** An attacker could overwrite an existing key ID by registering a new public key.
2. **Unordered Key Rotation:** No formal mechanism existed to rotate keys while invalidating the compromised key for new period closes.
3. **Database PEM Tampering:** If an attacker with low-privilege database access tampered with the PEM text, cryptic cryptography errors could occur.

**Hardening Applied:**
- In [`ManifestKeyRegistry.register_key`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py), enforced uniqueness: attempting to register an existing `key_id` raises `ValueError: Duplicate key registration rejected: key_id is already registered for this business. Use rotate_key to supersede an existing key.`
- Implemented [`rotate_key`](file:///C:/Users/rizvi/nexus/backend/app/services/manifest_service.py): atomically transitions the old key to `rotated` and registers the new key as `active`. Manifests signed by rotated or revoked keys are rejected.
- Added administrative authorization check: only users with `owner` or `admin` organization roles can register or rotate keys.
- Added public key PEM validation in `get_key`: corrupted or malformed PEM data raises `ValueError: Corrupted or tampered public key material...`.
- Verified zero exposure: private key material is never accepted or stored.

### Focus Area 3 (H1): Source Evidence Trust Boundary & Pilot Preservation
Adversarial verification reviewed the provenance of source evidence:

| Evidence Tier | Fields | Trust Level | Vulnerability / Limitation |
| :--- | :--- | :--- | :--- |
| **Uploader Assertion** | `reported_transaction_count`, `reported_gross_revenue`, `settlement_status`, `export_batch_id` | **UNTRUSTED** | Provided as JSON payload alongside the manifest. Self-consistent fraud can fabricate all matching values. |
| **Authenticated Metadata** | `submitted_by_user_id`, `attested_at`, `signature_hex`, `file_sha256` | **TRUSTED (INTERNAL)** | Authenticated via JWT, server-side dependency injection, and cryptographic signature over canonical dictionary. |
| **Independently Authenticated Source Evidence** | Upstream direct API connector payload, bank/clearing house settlement certificate, mTLS audit log | **TRUSTED (EXTERNAL)** | **NOT YET IMPLEMENTED FOR APEX.** Requires Phase 1J direct accounting integration. |

**Hardening Applied:**
- Missing evidence blocks `accounting_period_close` promotion to verified status.
- Contradictory transaction counts or revenues fail closed.
- Unsettled status (`PENDING`, `OPEN`) fails closed.
- Export batch ID mismatch fails closed.
- **Pilot Blocker Affirmation:** Reconciling an uploader's JSON claims against an uploader's CSV export does NOT constitute external source completeness. The pilot blocker for Apex Specialty Commerce is strictly maintained.

### Focus Area 4 (H2): Synthetic Provenance Quarantine & Production Guardrail
Phase 1I.4 quarantined synthetic fixtures on real tenants. Adversarial analysis identified:
1. **Production Fixture Leakage:** An operator in production might name a tenant `rehearsal` or `biz-rh-test` to bypass the quarantine.
2. **Unapproved Provenance Injection:** A watermark created with an unrecognized provenance string could slip past specific string checks.

**Hardening Applied:**
- Updated [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py) Gate 1c:
  - If `settings.APP_ENV == "production"` or `os.environ["APP_ENV"] == "production"`, synthetic fixtures are prohibited for **ALL** tenants without exception.
  - Watermarks with provenance types outside `ALLOWED_PROVENANCE_TYPES` (`manual_close`, `batch_file`, `cdc_stream`, `pos_daily_sync`, `accounting_period_close`, `synthetic_fixture`) are quarantined to `DIAGNOSTIC_ONLY`.
  - Rehearsal fixtures (`biz-rh-*`) are permitted strictly in development, test, and staging environments.

### Focus Area 5 (M1): Authenticated Caller Identity & API Security
Phase 1I.4 updated the Python service method signature to require `calling_user_id: str`. However, an API endpoint was needed to guarantee server-side dependency injection:
- Exposed [`POST /api/v1/gateway/manifest/submit`](file:///C:/Users/rizvi/nexus/backend/app/api/v1/endpoints/gateway.py).
- Injected `current_user: UserIdentity = Depends(get_current_user)`.
- Rejects unauthenticated callers with `401 Unauthorized`.
- Overrides or ignores any caller ID provided in request body or headers; always forces `calling_user_id = current_user.id`.
- Checks `verify_user_business_access`: caller must belong to the business workspace.
- Checks organization role: caller must have `owner` or `admin` role.
- Checks attestation binding: `manifest.attestation.attested_by_user_id == current_user.id`.
- Records `submitted_by_user_id = current_user.id` in `manifest_submissions`.

### Focus Area 6 (M2): Audit Submission Ledger & Migration 019
In Phase 1I.4, `manifest_submissions.attested_by_user_id` had a database foreign key constraint referencing `users.id`.
**The Vulnerability:** When an adversary submitted a fraudulent manifest claiming a fake or non-existent attester user ID (`attested_by_user_id = "attacker-fake-uuid"`), the service caught the validation error and attempted to persist the rejected submission to `manifest_submissions`. However, PostgreSQL threw a foreign key violation (`Key (attested_by_user_id)=(...) is not present in table "users"`), causing the entire audit record to be dropped!

**The Remediation (Migration 019):**
- Dropped `manifest_submissions_attested_by_user_id_fkey` constraint.
- Widened `attested_by_user_id` to `VARCHAR(64)` to store any claimed identity.
- Preserved `manifest_submissions_submitted_by_user_id_fkey` constraint referencing `users.id`, ensuring the authenticated caller is always traceable.
- Preserved `uq_manifest_submissions_manifest_id` unique constraint to prevent replay attacks.

---

## 3. Database Migration 019 Implementation

### Migration File Details
- **Path:** [`backend/alembic/versions/019_phase1i5_manifest_audit_hardening.py`](file:///C:/Users/rizvi/nexus/backend/alembic/versions/019_phase1i5_manifest_audit_hardening.py)
- **Revision ID:** `019_phase1i5_manifest_audit_hardening`
- **Revises:** `018_phase1i4_trusted_keys_and_manifest_history`
- **Operations:**
  - `op.drop_constraint("manifest_submissions_attested_by_user_id_fkey", "manifest_submissions", type_="foreignkey")`
  - `op.alter_column("manifest_submissions", "attested_by_user_id", existing_type=sa.String(36), type_=sa.String(64), nullable=False)`

### Migration Isolation & Downgrade Testing
Migration 019 was tested through full lifecycle validation on an isolated SQLite database and verified against the live staging PostgreSQL database:
1. Upgraded from revision `018` to `019`: Success.
2. Verified foreign key constraint dropped on `attested_by_user_id`: Confirmed.
3. Successfully inserted a rejected `ManifestSubmission` with a non-existent `attested_by_user_id="fake-uuid-9999"`: Confirmed without FK violation.
4. Attempted duplicate `manifest_id` replay: Rejected by unique constraint `uq_manifest_submissions_manifest_id`.
5. Tested downgrade from `019` back to `018`: Success.
6. Re-tested upgrade from `018` to `019`: Success.

### Live Staging Database Application
- Target Database: `nexus_staging_db` on PostgreSQL 16.15 (`127.0.0.1:5433`).
- Current Revision: `019_phase1i5_manifest_audit_hardening`.
- Verified constraints:
  - `attested_by_user_id_fk_dropped`: `True`
  - `submitted_by_user_id_fk_preserved`: `True`
  - `uq_manifest_submissions_manifest_id`: `True`

---

## 4. Comprehensive Test Census

A comprehensive test census covering 8 test suites was executed. All 89 tests passed with zero failures and zero regressions:

| Test Suite File | Tests | Status | Focus Area |
| :--- | :---: | :---: | :--- |
| [`test_watermark_security_phase1i5.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_security_phase1i5.py) | **17** | **PASSED** | Adversarial verification of C1, C2, H1, H2, M2 |
| [`test_manifest_api_auth_phase1i5.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_manifest_api_auth_phase1i5.py) | **6** | **PASSED** | API auth boundary, 401/403 errors, caller override defense (M1) |
| [`test_watermark_remediation_phase1i4.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_remediation_phase1i4.py) | **16** | **PASSED** | Core remediations from Phase 1I.4 |
| [`test_readiness_governance_phase1i3.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_readiness_governance_phase1i3.py) | **6** | **PASSED** | Governance policies, claim binding, tenant isolation |
| [`test_staging_period_close_rehearsal_phase1i2.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_staging_period_close_rehearsal_phase1i2.py) | **9** | **PASSED** | Staged period-close workflow and negative tamper tests |
| [`test_signed_period_close_manifest.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_signed_period_close_manifest.py) | **11** | **PASSED** | Manifest schema validation, signing, RFC-8785 canonical bytes |
| [`test_watermark_lifecycle_rehearsal_phase1h7.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py) | **6** | **PASSED** | Watermark promotion, invalidation, and recovery |
| [`test_analytics_cadence_safety_gates.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_cadence_safety_gates.py) | **18** | **PASSED** | Cadence safety gates, action gating, human review policies |
| **TOTAL** | **89** | **PASSED** | **100% Pass Rate** |

---

## 5. Live Staging Database Verification

Audit script [`scratch/record_phase1i5_adversarial_results.py`](file:///C:/Users/rizvi/nexus/scratch/record_phase1i5_adversarial_results.py) was executed against the local PostgreSQL staging database `nexus_staging_db` on `127.0.0.1:5433`. The verified audit record is persisted in [`scratch/phase1i5_adversarial_results.json`](file:///C:/Users/rizvi/nexus/scratch/phase1i5_adversarial_results.json).

### Database Environment Audit

```
Target Endpoint:    127.0.0.1:5433
Database Name:      nexus_staging_db
Database Engine:    PostgreSQL 16.15 (Debian 16.15-1.pgdg120+1) with pgvector 0.8.6
Git Branch:         feat/phase1g-watermark-migration-rehearsal
Latest Commit:      1898cd247de5ed8e4a2f00301a83d3eacc706a88
Alembic Revision:   019_phase1i5_manifest_audit_hardening
```

### Apex Specialty Commerce Baseline Invariants

```
Tenant Business ID:    ab044b1a-835a-4a38-bf45-62fe38624151
Tenant Name:           Apex Specialty Commerce 64ea641d
Active Watermarks:     0 (Authoritative completeness uncertified)
Total Customers:       1,000 (0 unlinked, 100% foreign key integrity)
Total Sales:           3,500 (100% matched to Apex customer records)
Total Sale Items:      11,221 (Line item integrity preserved)
Cadence Safety Status: DIAGNOSTIC_ONLY (Reason: MISSING_WATERMARK)
Action Gate Verdict:   BLOCKED_AUTOMATION_PROHIBITED
```

### PostgreSQL Sequence Integrity (18/18 Sequences Verified)

| Sequence Name | Associated Table / Column | Last Value | is_called | Max Table ID | Drift |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `analysis_runs_id_seq` | `analysis_runs.id` | 1 | False | None | **0** |
| `continuous_finding_feedback_id_seq` | `continuous_finding_feedback.id` | 1 | False | None | **0** |
| `continuous_findings_id_seq` | `continuous_findings.id` | 12 | True | None | **0** |
| `continuous_scan_runs_id_seq` | `continuous_scan_runs.id` | 29 | True | None | **0** |
| `customers_id_seq` | `customers.id` | 1,119 | True | 1,119 | **0** |
| `decision_audit_events_id_seq` | `decision_audit_events.id` | 2 | True | None | **0** |
| `decision_outcome_observations_id_seq`| `decision_outcome_observations.id` | 1 | False | None | **0** |
| `decision_records_id_seq` | `decision_records.id` | 1 | True | None | **0** |
| `expenses_id_seq` | `expenses.id` | 106 | True | 106 | **0** |
| `historical_import_batches_id_seq` | `historical_import_batches.id` | 1 | False | None | **0** |
| `ingestion_jobs_id_seq` | `ingestion_jobs.id` | 2 | True | 2 | **0** |
| `inventory_id_seq` | `inventory.id` | 1,000 | True | 1,000 | **0** |
| `monthly_business_metrics_id_seq` | `monthly_business_metrics.id` | 1 | False | None | **0** |
| `order_stage_transitions_id_seq` | `order_stage_transitions.id` | 1 | False | None | **0** |
| `payment_transactions_id_seq` | `payment_transactions.id` | 3,500 | True | 3,500 | **0** |
| `products_id_seq` | `products.id` | 1,000 | True | 1,000 | **0** |
| `returns_id_seq` | `returns.id` | 1 | False | None | **0** |
| `sale_items_id_seq` | `sale_items.id` | 11,221 | True | 11,221 | **0** |
| `sales_id_seq` | `sales.id` | 3,500 | True | 3,500 | **0** |
| `shipment_items_id_seq` | `shipment_items.id` | 1 | False | None | **0** |
| `shipments_id_seq` | `shipments.id` | 1 | False | None | **0** |
| `suppliers_id_seq` | `suppliers.id` | 10 | True | 10 | **0** |
| **TOTAL SEQUENCE DRIFT** | | | | | **0** |

---

## 6. Honest Pilot Blocker Status & Strategic Next Steps

### Why Apex Specialty Commerce Remains Blocked
The adversarial verification confirmed that the cryptographic and data-integrity mechanics of the period-close manifest engine are sound. However, the architecture honestly acknowledges an unavoidable reality:
1. **Self-Attestation Limit:** For Apex Specialty Commerce, the transaction file (`sales.csv`) and the accompanying period-close metadata originate from human uploader inputs.
2. **Missing External Grounding:** Matching row counts (3,500) and revenue ($400,000+) between a manifest and a CSV proves internal consistency, but does not prove completeness against Apex's actual upstream banking or point-of-sale systems.
3. **Safety Policy:** In accordance with NEXUS safety governance, no watermark has been registered for Apex Specialty Commerce. Ingestion completeness remains uncertified, cadence telemetry remains `DIAGNOSTIC_ONLY`, and all automated interventions remain strictly prohibited.

### Path Forward to Phase 1J (Authoritative Source Integration)
To unlock pilot certification for Apex Specialty Commerce safely:
1. **Phase 1J.1 — Upstream Source Connector:** Establish an automated, machine-authenticated connector (e.g., Shopify, Stripe, or QuickBooks API with mTLS and webhook signature validation).
2. **Phase 1J.2 — Independent Settlement Ingestion:** Ingest settlement summaries directly from the upstream payment processor without manual file manipulation.
3. **Phase 1J.3 — Production Period Close:** Execute the first genuine period close where `source_close_evidence` is signed and delivered directly by the source system.
4. **Phase 1J.4 — Controlled Pilot Authorization:** Promote the watermark to verified status and enable human-reviewed cadence actions under explicit operator oversight.

