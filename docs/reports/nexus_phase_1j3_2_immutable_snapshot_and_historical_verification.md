# NEXUS Phase 1J.3.2 — Immutable Evidence Snapshots and Historical Verification

**Date:** 2026-11-02  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Database Staging Target:** `nexus_staging_db` on PostgreSQL 16.15 (`127.0.0.1:5433`)  
**Alembic Migration Revision:** `021_phase1j2_webhook_inbox` (strictly preserved)  
**Verdict:** **GO** (for continued isolated synthetic multi-source period-close development only)

---

## Executive Summary

Phase 1J.3.2 independently verifies, hardens, and proves the evidence snapshot, cryptographic signing, and historical verification architecture introduced in Phase 1J.3.1. 

The core requirement of this phase has been satisfied:
> **A signed period-close package permanently identifies the exact persisted evidence that was validated and signed. Later source mutations invalidate current certification without destroying the ability to verify the historical signed package.**

To achieve this, NEXUS decoupled **historical cryptographic authenticity** from **current operational certification completeness**, implemented **PostgreSQL transaction-level advisory locks** (`pg_advisory_xact_lock` / `pg_advisory_xact_lock_shared`) for unbypassable writer coordination, established an **exact multi-currency canonicalization policy** supporting ISO-4217 zero-, two-, and three-decimal currencies without binary float drift, and enforced durable **immutable audit ledger persistence** with explicit forward and backward supersession lineage.

All 24 Phase 1J.3.2 integration tests passed against live PostgreSQL 16.15 staging. The full Phase 1 regression census of 35 test suites (341 passed, 17 skipped, 0 failed in 24.73s) confirmed zero regressions. Protected tenant Apex Specialty Commerce remained completely untouched in `DIAGNOSTIC_ONLY` status with zero watermarks.

---

## 1. Snapshot Architecture & Explicit Writer Coordination (Workstream 1)

### 1.1 The Vulnerability of Checkpoint Row Locking Alone
In Phase 1J.3.1, `validate_and_certify_package` acquired row locks on `ConnectorSyncCheckpoint` records. However, source record ingestion writers (such as background webhook handlers, ad-hoc sync workers, or manual backfills) write directly to underlying record tables and do not inherently lock checkpoint rows while writing. 

Furthermore, if a writer commits mutations between the instant a snapshot digest is computed ($T_1$) and the instant it is cryptographically signed ($T_2$), row locks on checkpoints cannot prevent a signature from being affixed to an inconsistent or mixed dataset.

### 1.2 Ingestion Writer Coordinator Architecture
We designed and implemented [`IngestionWriterCoordinator`](file:///C:/Users/rizvi/nexus/backend/app/services/ingestion_writer_coordinator.py) using PostgreSQL transaction-scoped advisory locks:

```
+-----------------------------------------------------------------------------------+
|                        PostgreSQL 16.15 Staging Database                          |
+-----------------------------------------------------------------------------------+
                                        |
                   Deterministic 64-bit Advisory Lock Key
       hash64("nexus:period_close:" + tenant_id + ":" + period_start + ":" + period_end)
                                        |
               +------------------------+------------------------+
               |                                                 |
    Shared Transaction Lock                           Exclusive Transaction Lock
(pg_advisory_xact_lock_shared)                         (pg_advisory_xact_lock)
               |                                                 |
+------------------------------+             +--------------------------------------+
| Ingestion & Backfill Writers |             | Period-Close Snapshot & Certification|
| - Shopify GraphQL Sync       |             | 1. Acquire exclusive lock            |
| - Stripe Event Webhooks      |             | 2. Expire cache & lock checkpoints   |
| - Historical Backfill Tasks  |             | 3. Pre-signing digest verification   |
| (Concurrent across streams)  |             | 4. Sign canonical bytes              |
+------------------------------+             | 5. Record immutable snapshot         |
                                             +--------------------------------------+
```

1. **Shared Advisory Lock (`pg_advisory_xact_lock_shared`):** Acquired by all ingestion writers and backfill workers. Multiple ingestion workers can process streams concurrently, but are blocked or rejected whenever an exclusive period close is active.
2. **Exclusive Advisory Lock (`pg_advisory_xact_lock`):** Acquired by `MultiSourcePeriodCloseService` during snapshot generation, reconciliation, signing, and certification. Excludes all concurrent writers for that tenant and period.
3. **Pre-Signing & Post-Signing Digest Re-Verification:** Immediately prior to signing, `IngestionWriterCoordinator.verify_snapshot_integrity` recalculates the dataset identity digest. If any record mutated during evidence generation, signing aborts with `SNAPSHOT_CONCURRENCY_MUTATION_DETECTED`.

### 1.3 Snapshot Consistency Test Vectors

| Test Vector | Scenario | Observed Outcome | Status |
| :--- | :--- | :--- | :--- |
| **Vector 1** | Source mutation before snapshot creation | Snapshot reflects committed records; certified with consistent digest | **PASSED** |
| **Vector 2** | Mutation during snapshot creation | Exclusive advisory lock blocks/rejects concurrent writer | **PASSED** |
| **Vector 3** | Mutation between digest and signing | Caught by pre-signing verification; aborted with `SNAPSHOT_CONCURRENCY_MUTATION_DETECTED` | **PASSED** |
| **Vector 4** | Mutation immediately after signing | Post-signing continuous verification detects divergence; flips status to `INVALIDATED` | **PASSED** |
| **Vector 5** | Concurrent ingestion by another worker | Advisory lock enforces mutual exclusion across independent sessions | **PASSED** |
| **Vector 6** | Backfill during evidence generation | Backfill blocked during generation; triggers invalidation post-close | **PASSED** |
| **Vector 7** | Concurrent manifest generation (same period) | Exclusive advisory lock prevents split-brain duplicate generation | **PASSED** |

---

## 2. Exact Monetary Canonicalization (Workstream 2)

### 2.1 ISO-4217 Currency Exponent Policy
We enhanced [`CanonicalDatasetDigestService`](file:///C:/Users/rizvi/nexus/backend/app/services/canonical_dataset_digest_service.py) with authoritative ISO-4217 currency exponent handling across 34 currencies:

- **0-Decimal Currencies (Exponent 0):** `JPY`, `KRW`, `CLP`, `VND`, `HUF`, `PYG`, `UGX`, `BIF`, `DJF`, `RWF`.
  - Canonical format: Integer strings without decimal points (e.g. `"15000"`, `"0"`).
  - Minor units multiplier: $10^0 = 1$.
  - Rejection: Any fractional amount (e.g. `"15000.5"`) raises `ValueError`.
- **2-Decimal Currencies (Exponent 2):** `USD`, `EUR`, `GBP`, `CAD`, `AUD`, `CHF`, `SGD`, `HKD`, `NZD`, `SEK`, `NOK`, `DKK`, `INR`, `BRL`, `MXN`, `PLN`, `ZAR`.
  - Canonical format: Exactly 2 decimal places (e.g. `"150.50"`, `"0.00"`, `"-25.00"`).
  - Minor units multiplier: $10^2 = 100$.
  - Rejection: Any value with 3+ decimal places (e.g. `"150.555"`) raises `ValueError`.
- **3-Decimal Currencies (Exponent 3):** `BHD`, `KWD`, `OMR`, `JOD`, `TND`, `IQD`, `LYD`.
  - Canonical format: Exactly 3 decimal places (e.g. `"15.250"`, `"0.000"`, `"-5.125"`).
  - Minor units multiplier: $10^3 = 1000$.
  - Rejection: Any value with 4+ decimal places (e.g. `"15.2505"`) raises `ValueError`.

### 2.2 Numerical Integrity & Binary Float Prohibition
- **Binary Floating-Point Prohibition:** Passing Python `float` values directly raises `TypeError("Binary floating-point value is prohibited in financial canonicalization. Pass Decimal, int (minor units), or exact str.")`.
- **No Silent Truncation or Rounding:** Quantization asserts that `dec == dec.quantize(target_quant, rounding=ROUND_HALF_EVEN)`. Values exceeding allowable precision raise `ValueError`.
- **Explicit Currency in Every Field:** Every monetary node in canonical representations is serialized as a structured object:
  ```json
  {"amount": "150.50", "currency": "USD"}
  ```
- **Sensitivity:** Any 1-cent difference (e.g. `$150.00` vs `$150.01`) produces a completely different 64-character SHA-256 digest.

---

## 3. Immutable Historical Package & Ledger Design (Workstream 3)

### 3.1 Durable Ledger Persistence in PostgreSQL
Signed evidence packages are durably recorded in the existing PostgreSQL `manifest_submissions` table (preserving Alembic revision `021_phase1j2_webhook_inbox` without requiring schema migrations):

- **Immutability Enforcement:** Attempting to record a package with an existing `package_id` raises `IMMUTABLE_PACKAGE_OVERWRITE_PROHIBITED`.
- **Ledger Fields Retained:**
  - `manifest_id`: UUIDv4 uniquely identifying the package.
  - `business_id`: Tenant UUID.
  - `period_start` and `period_end`: Accounting period boundaries.
  - `file_sha256`: SHA-256 digest of canonical package payload.
  - `signature_algorithm` and `signature_key_id`: Cryptographic signing details.
  - `attested_by_user_id` and `attester_role`: Authenticated attestation metadata.
  - `source_close_evidence_json`: Complete content-addressed snapshot, including raw canonical bytes hex, version number, supersession references, checkpoint digests, and full reconciliation totals.

### 3.2 Explicit Supersession Lineage
When a new package is generated for a period that was previously closed:
1. The new package is assigned an auto-incremented `version_number` (e.g. $V_1 \rightarrow V_2$).
2. The new package records `supersedes_package_id = prior_package.package_id`.
3. The historical package in the ledger is updated with `superseded_by_package_id = new_package.package_id` and `superseded_at = now()`.
4. The historical package record itself is **never deleted or overwritten**; its canonical bytes and cryptographic signature remain permanently verifiable.

---

## 4. Independent Historical Signature Verification (Workstream 4)

### 4.1 Decoupling Cryptographic Authenticity from Operational Status
[`HistoricalEvidencePackageService.verify_historical_package`](file:///C:/Users/rizvi/nexus/backend/app/services/historical_evidence_package_service.py) separates cryptographic proof from current operational status:

```
                                  [ Historical Package Verification ]
                                                  |
                         +------------------------+------------------------+
                         |                                                 |
         [ Cryptographic Authenticity ]                           [ Operational Integrity ]
                         |                                                 |
         1. Canonical bytes match digest?                         1. Package superseded?
         2. Signature matches Ed25519 key?                        2. Underlying records mutated?
         3. Key was valid AT SIGNING TIME?                        3. Backfill inserted inside period?
                         |                                                 |
             +-----------+-----------+                         +-----------+-----------+
             |                       |                         |                       |
           Valid                  Invalid                   Unmutated               Diverged
             |                       |                         |                       |
     Proceed to Status       HISTORICALLY_INVALID       HISTORICALLY_VALID    HISTORICALLY_VALID_
         Evaluation                                                           DATASET_DIVERGED
                                                                             (Current: INVALIDATED)
```

### 4.2 Lifecycle & Adversarial Verification Results

| Scenario | Historical Signature | Key Status at Signing | Current Lifecycle Status | Verification Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **After Application Restart** | **VALID** | `active` | `VERIFIED_COMPLETE` | `HISTORICALLY_VALID` |
| **After Key Rotation** | **VALID** | `active` | `VERIFIED_COMPLETE` | `HISTORICALLY_VALID` |
| **After Key Revocation** | **VALID** | `active` | `VERIFIED_COMPLETE` | `HISTORICALLY_VALID` |
| **Key Revoked at Signing Time** | **INVALID** | `revoked_or_expired` | `PROVISIONAL` | `KEY_INVALID_AT_SIGNING` |
| **Missing / Deleted Key** | **INVALID** | `not_found` | `PROVISIONAL` | `KEY_NOT_FOUND` |
| **After Source Record Mutation** | **VALID** | `active` | `INVALIDATED` | `HISTORICALLY_VALID_DATASET_DIVERGED` |
| **After Historical Backfill** | **VALID** | `active` | `INVALIDATED` | `HISTORICALLY_VALID_DATASET_DIVERGED` |
| **Superseded Package** | **VALID** | `active` | `SUPERSEDED` | `HISTORICALLY_VALID_SUPERSEDED` |
| **Invalidated Package** | **VALID** | `active` | `INVALIDATED` | `HISTORICALLY_VALID` |

---

## 5. State Transition & Supersession Governance (Workstream 5)

1. **No Package Overwriting:** Historical packages are immutable append-only records in PostgreSQL.
2. **Invalidated Package Reuse Blocked:** Attempting to call `validate_and_certify_package` with an `INVALIDATED` package raises `INVALIDATED_PACKAGE_REUSE_BLOCKED`. A new package must be assembled, signed, and certified.
3. **Role-Based Attestation Enforcement:** Attestations require valid authenticated user matching and roles restricted to `owner`, `admin`, or `finance_controller`.
4. **Quarantine of Real Tenants:** Synthetic evidence is strictly prohibited from certifying real operational tenants. Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`) is permanently quarantined in `DIAGNOSTIC_ONLY`.

---

## 6. PostgreSQL Integration Proof (Workstream 6)

Live PostgreSQL 16.15 staging verification details:
- **Database Server:** PostgreSQL 16.15 (Debian 16.8-1.pgdg120+1) on `127.0.0.1:5433`
- **Database Dialect:** `postgresql` via `psycopg` driver
- **Transaction Isolation Level:** `READ COMMITTED` augmented by transaction advisory locks (`pg_advisory_xact_lock`)
- **Independent Sessions:** Multi-session tests utilized up to 3 concurrent physical sessions (`session_writer_1`, `session_writer_2`, `session_closer`) to prove mutual exclusion between shared ingestion locks and exclusive close locks.

---

## 7. Full Regression Census & Protected Tenant Audit (Workstream 7)

### 7.1 Regression Test Census
Full Phase 1 regression suite was executed via [`scratch/run_phase1_regression.py`](file:///C:/Users/rizvi/nexus/scratch/run_phase1_regression.py):
- **Test Suites Executed:** 35
- **Tests Passed:** 341
- **Tests Skipped:** 17 (pre-existing baseline unit markers)
- **Tests Failed:** 0
- **Total Execution Time:** 24.73s

### 7.2 Static Code Quality
`ruff check` executed across all modified and newly created Phase 1J.3.2 files:
- **Violations:** 0 errors, 0 warnings.

### 7.3 Protected Tenant Invariants (Apex Specialty Commerce)
Verified against live PostgreSQL staging using [`scratch/check_alembic_and_apex.py`](file:///C:/Users/rizvi/nexus/scratch/check_alembic_and_apex.py):

| Invariant Metric | Expected | Observed | Status |
| :--- | :--- | :--- | :--- |
| **Alembic Revision** | `021_phase1j2_webhook_inbox` | `021_phase1j2_webhook_inbox` | **MATCH** |
| **Tenant ID** | `ab044b1a-835a-4a38-bf45-62fe38624151` | `ab044b1a-835a-4a38-bf45-62fe38624151` | **MATCH** |
| **Customers Count** | 1,000 | 1,000 | **UNTOUCHED** |
| **Sales Count** | 3,500 | 3,500 | **UNTOUCHED** |
| **Sale Items Count** | 11,221 | 11,221 | **UNTOUCHED** |
| **Total Watermarks** | 0 | 0 | **ZERO** |
| **Active Watermarks** | 0 | 0 | **ZERO** |
| **Webhook Inbox Rows** | 0 | 0 | **ZERO** |
| **Certification Status** | `DIAGNOSTIC_ONLY` | `DIAGNOSTIC_ONLY` | **QUARANTINED** |

---

## 8. Remaining Risks & Architectural Boundaries

1. **Advisory Lock Key Hash Collisions:** While 64-bit integers offer $1.8 \times 10^{19}$ discrete values making collision probability negligible across active transactions, multi-tenant scaling should partition advisory lock domains or use composite 32-bit keys `(tenant_hash, period_hash)`.
2. **KMS Provider Availability in Production:** Staging uses local KMS vault and persistent Ed25519 keys. In AWS/GCP production deployment, KMS master key availability and asymmetric signing latency should be monitored during period-close peaks.
3. **Authoritative Source Clarification for Apex:** Apex Specialty Commerce remains an acceptance fixture with synthetic data. No live merchant credentials or production source connections should be attempted until authoritative source system discovery is completed.

---

## 9. Formal Verdict

### **GO (for continued isolated synthetic development)**

**Conditions and Prohibitions:**
1. **STRICT PROHIBITION:** Do NOT authorize production merchant onboarding.
2. **STRICT PROHIBITION:** Do NOT connect live Apex accounts or promote real-tenant watermarks.
3. **STRICT PROHIBITION:** Do NOT add new database migrations beyond revision `021_phase1j2_webhook_inbox`.

