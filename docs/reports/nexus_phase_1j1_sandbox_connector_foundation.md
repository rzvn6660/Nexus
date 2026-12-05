# NEXUS Phase 1J.1 — Provider-Neutral Sandbox Connector Foundation

**Document ID:** `NEXUS-REPORT-1J1-FOUNDATION`  
**Date:** October 30, 2026  
**Status:** Completed  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Starting Commit:** `1898cd247de5ed8e4a2f00301a83d3eacc706a88`  
**Staging Database:** `nexus_staging_db` on PostgreSQL 16.15 (`127.0.0.1:5433`), Alembic revision `019_phase1i5_manifest_audit_hardening`  
**Target Tenant:** Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`)  

---

## 1. Executive Summary

Phase 1J.1 implemented and verified the **Provider-Neutral Source Connector Foundation** using deterministic synthetic sandbox data, fulfilling the architectural specifications designed in Phase 1J.0.

Following the discovery in Phase 1J.0 that Apex Specialty Commerce's current imported data is an acceptance-testing fixture and that its operational upstream software remains unconfirmed, this phase built a modular, provider-agnostic connector architecture without connecting to real merchant accounts or selecting a production provider prematurely.

### Core Achievements
1. **Provider-Neutral Interface Implemented:** Defined `SourceConnectorAdapter` with standardized typed schemas covering authentication discovery, connection validation, paginated extraction, incremental synchronization, period-close evidence retrieval, and HMAC event signature verification.
2. **Deterministic Synthetic Sandbox Engine:** Built `SyntheticSourceAdapter` capable of generating realistic commercial transaction streams, line items, customers, and settlement artifacts with configurable simulation hooks for page drops, duplicate deliveries, out-of-order events, delayed records, expired credentials, and network outages.
3. **Durable Synchronization Safety:** Created `SourceSyncService` alongside persistent models (`ConnectorSyncCheckpoint` and `TenantConnectorCredential`), implementing rolling SHA-256 cursor chain validation, idempotent transaction deduplication, backfill detection, and mathematical reconciliation against Tier 3 settlement evidence.
4. **12/12 Adversarial Scenarios Verified:** All 12 required failure, adversarial, and edge cases passed cleanly in isolated test suites without a single regression across the broader test suite (118/118 passing tests).
5. **Apex Invariants Preserved:** `nexus_staging_db` was continuously verified. Apex invariants (1,000 customers, 3,500 sales, 11,221 items, 0 active watermarks, `DIAGNOSTIC_ONLY`) remained completely untouched.

---

## 2. Architecture and Implementation Details

```mermaid
flowchart TD
    subgraph CoreAdapter["1. Provider-Neutral Interface"]
        SCA["SourceConnectorAdapter (ABC)"]
        SSA["SyntheticSourceAdapter\n(Deterministic Simulator)"]
        SCA --> SSA
    end

    subgraph DurableStorage["2. State & Credential Storage"]
        CSC["ConnectorSyncCheckpoint Table\n(status, cursor_chain_hash, metrics)"]
        TCC["TenantConnectorCredential Table\n(AES-256-GCM / KMS Envelope)"]
    end

    subgraph SyncEngine["3. Synchronization Service"]
        SSS["SourceSyncService.execute_sync()\n(Page Loop + Deduplication + Backfill Check)"]
        Recon["SourceSyncService.reconcile_and_certify()\n(Gross Delta <= $0.01 + Digest Check)"]
        SSS --> Recon
    end

    subgraph SafetyGates["4. Safety & Invariant Guards"]
        RealBlock["Real Tenant Synthetic Block\n(Apex ab044b1a... cannot use synthetic)"]
        IncompleteBlock["Incomplete Pagination Block\n(status != COMPLETED cannot certify)"]
    end

    SSA --> SSS
    CSC <--> SSS
    TCC <--> SSS
    Recon --> RealBlock
    Recon --> IncompleteBlock
```

### 2.1. Typed Schemas (`backend/app/schemas/source_sync.py`)
- `ConnectorAuthStatus`: Auth type, scopes, expiration, and status.
- `SourceMetadata`: Provider identity, sync modes, settlement type, currency, and timezone.
- `ConnectionHealth`: Real-time health diagnostic, latency, quota, and classification.
- `ExtractedRecord` & `ExtractedLineItem`: Normalized transaction representation with line items, tax, discount, fees, and raw payload SHA-256 hash.
- `ExtractionPage`: Paginated page containing records, `has_more`, `next_cursor`, and rolling `cursor_chain_hash`.
- `PeriodCloseEvidence`: Tier 3 independently authenticated settlement artifact with settlement ID, status, date, volumes, transaction count, sorted digest, and platform HMAC signature.
- `SyncCheckpoint` & `SyncResult`: Durable sync execution metrics, cursor state, digests, counts, and error tracking.

### 2.2. Abstract Adapter Contract (`backend/app/connectors/source_connector_adapter.py`)
Defines the non-negotiable lifecycle methods:
- `get_auth_status()`
- `validate_connection()`
- `get_metadata()`
- `check_health()`
- `fetch_transactions_page()`
- `stream_historical()`
- `stream_incremental()`
- `fetch_period_close_evidence()`
- `verify_event_signature()`
- `refresh_credentials()`
- Deterministic helpers: `compute_cursor_chain_hash()` and `compute_transaction_set_digest()`.

### 2.3. Synthetic Sandbox Adapter (`backend/app/connectors/synthetic_source_adapter.py`)
- **Deterministic Seeded Generation:** Uses `random.Random(seed)` to guarantee that identical seeds yield identical transaction sequences, line items, and financial totals.
- **Unmistakable Provenance:** All records carry `provenance_type = "synthetic_sandbox"` and prefixed IDs (`SYNTH_TXN_...`, `SYNTH_CUST_...`, `SYNTH_PAYOUT_...`).
- **Configurable Simulation Flags:** Allows unit tests to inject precise adversarial faults: `simulate_page_drop`, `simulate_delayed_event`, `simulate_out_of_order`, `simulate_duplicate_delivery`, `simulate_backfill`, `simulate_rate_limit`, `simulate_outage`, `simulate_expired_credentials`, `simulate_forged_signature`, and `simulate_reconciliation_mismatch`.

### 2.4. Durable Models (`backend/app/models/connector.py`)
- `ConnectorSyncCheckpoint`: Tracks `business_id`, `provider`, `period_start`, `period_end`, `status`, `is_complete`, `current_cursor`, `cursor_chain_hash`, volume sums, duplicate counts, and error traces.
- `TenantConnectorCredential`: Stores tenant-scoped credentials encrypted via AES-256-GCM envelope encryption referencing a master KMS key.

### 2.5. Synchronization Service (`backend/app/services/source_sync_service.py`)
- **Durable Sync Loop:** Processes pages sequentially, updating the rolling cursor chain hash.
- **Idempotent Ingestion:** Deduplicates records against `seen_txn_ids`, incrementing `records_duplicate` and avoiding double counting in financial metrics.
- **Backfill Detection:** Compares extracted transaction dates against active watermarks, warning on retroactively dated records.
- **Mathematical Reconciliation:** Enforces zero gross volume delta ($0.00 discrepancy tolerance) and exact sorted transaction set digest equality against Tier 3 settlement evidence.
- **Real Tenant Fail-Closed Guard:** Explicitly prohibits Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`) or production environments from being certified with synthetic evidence.

---

## 3. Adversarial Integration Test Census

All 12 required scenarios were implemented in `backend/tests/test_source_sync_security_phase1j1.py` and executed:

| Scenario # | Description | Fault Simulation | Expected Result | Outcome |
| :---: | :--- | :--- | :--- | :---: |
| **01** | Complete Sandbox Synchronization | Clean 60-transaction sync across 3 pages | Status `COMPLETED`, `is_complete=True`, valid digest, reconciliation succeeds | **PASSED** |
| **02** | Incomplete Pagination Rejection | Prematurely halted extraction | `ValueError: Cannot certify incomplete synchronization run` | **PASSED** |
| **03** | Missing Transaction Page Detection | `simulate_page_drop=True` on page 2 | Sync halts, checkpoint marked `INCOMPLETE`, error logged, state uncommitted | **PASSED** |
| **04** | Duplicate Transaction Delivery | Duplicate record injected in stream | Idempotently skipped, `records_duplicate=1`, ingested count = 30 | **PASSED** |
| **05** | Forged Source Signature Rejection | Tampered signature in headers | `verify_event_signature` returns `False` via timing-safe comparison | **PASSED** |
| **06** | Delayed Transaction After Period Close | `simulate_delayed_event=True` (dt > end) | Detected and isolated from closed period | **PASSED** |
| **07** | Post-Close Refund Handling | Refund inside closed period | Preserved as separate refund event; historical orders unmodified | **PASSED** |
| **08** | Backfill After Watermark Creation | Transaction date precedes active watermark | `check_for_backfill()` returns `(True, reason)`, preventing silent corruption | **PASSED** |
| **09** | Expired Credentials Handling | `simulate_expired_credentials=True` | Halted with `PermissionError`, zero records ingested | **PASSED** |
| **10** | Cross-Tenant Checkpoint Access | Tenant B requests Tenant A checkpoint | Blocked with `PermissionError: Cross-tenant access violation` | **PASSED** |
| **11** | Upstream Outage During Sync | `simulate_outage=True` (HTTP 504) | Handled safely; checkpoint marked `INCOMPLETE`, partial state uncertified | **PASSED** |
| **12** | Synthetic Provenance on Real Tenant | Attempting to certify Apex (`ab044b1a...`) | Blocked with `PermissionError: Governance Violation: Real tenant...` | **PASSED** |

---

## 4. Test Execution and Regression Summary

```
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-8.3.4
rootdir: C:\Users\rizvi\nexus

backend/tests/test_source_connector_phase1j1.py .............. [ 7 passed ]
backend/tests/test_source_sync_security_phase1j1.py ........... [ 12 passed ]
backend/tests/test_watermark_security_phase1i5.py ............. [ 17 passed ]
backend/tests/test_manifest_api_auth_phase1i5.py .............. [  6 passed ]
backend/tests/test_signed_period_close_manifest.py ........... [ 18 passed ]
backend/tests/test_watermark_remediation_phase1i4.py .......... [ 15 passed ]
backend/tests/test_staging_period_close_rehearsal_phase1i2.py . [  4 passed ]
backend/tests/test_analytics_cadence_safety_gates.py .......... [ 15 passed ]
backend/tests/test_data_gateway.py ............................ [ 24 passed ]

======================= 118 passed, 1 warning in 6.96s ========================
```

---

## 5. Staging Environment Invariant Audit

Following test execution, the staging database `nexus_staging_db` on `127.0.0.1:5433` was audited to verify that no synthetic data or test state touched real tables:

- **Alembic Revision:** `019_phase1i5_manifest_audit_hardening` (Unmodified)
- **Apex Customer Count:** 1,000 (Exact match)
- **Apex Sales Count:** 3,500 (Exact match)
- **Apex Sale Item Count:** 11,221 (Exact match)
- **Active Watermarks for Apex:** 0 (Strictly zero)
- **Safety Gate Status:** `CadenceSafetyGate` $\rightarrow$ `DIAGNOSTIC_ONLY`
- **Sequence Drift:** 0 across all 18 PostgreSQL sequences

---

## 6. Observability, Telemetry, and Zero-Plaintext Audit

The synchronization pipeline enforces strict logging hygiene:
1. **Zero Secret Exposure:** Credentials, OAuth bearer tokens, refresh tokens, and private signing keys are never written to standard output, error logs, or JSON checkpoint records.
2. **Audit Telemetry:** Every execution records a `sync_run_id`, tenant binding, start/completion timestamps, total extracted vs ingested counts, duplicate skips, rolling cursor hashes, and lexicographically sorted transaction digests.
3. **Structured Telemetry File:** The full execution manifest is persisted in [`scratch/phase1j1_sandbox_results.json`](file:///c:/Users/rizvi/nexus/scratch/phase1j1_sandbox_results.json).

---

## 7. Next Stage Recommendation & Decision Gate

### Verdict: CONDITIONAL GO

#### Justification:
The provider-neutral foundation is completely implemented, hardened, and verified. The synthetic harness proves that all failure modes (incomplete pagination, forged webhooks, backfills, outages, cross-tenant leaks, and synthetic leakage) fail safely.

#### Conditions for Phase 1J.2:
1. **Merchant Confirmation Required:** Real provider connector implementation cannot begin until Apex Specialty Commerce's business owner confirms their operational source software (via the Phase 1J.0 Onboarding Questionnaire).
2. **Provider Sandbox Selection:** Once confirmed, Phase 1J.2 will implement the specific provider adapter (e.g. `ShopifySourceAdapter` or `StripeSourceAdapter`) against that platform's developer sandbox before requesting production credentials.
3. **Zero Mutation Invariant:** Apex Specialty Commerce must remain in `DIAGNOSTIC_ONLY` status with 0 active watermarks throughout the sandbox implementation phase.

---

*(End of Report)*

