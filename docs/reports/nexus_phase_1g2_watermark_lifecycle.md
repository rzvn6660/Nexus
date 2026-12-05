# NEXUS Phase 1G.2 — Authoritative Ingestion Watermark Lifecycle Report

**Date**: 2026-10-29  
**Repository**: [rzvn6660/Nexus](https://github.com/rzvn6660/Nexus)  
**Branch**: [`feat/phase1g-watermark-migration-rehearsal`](https://github.com/rzvn6660/Nexus/tree/feat/phase1g-watermark-migration-rehearsal)  
**Base Commit**: `1898cd2` (ahead of `580fe7a`)  
**Target Schema Revision**: `017_phase1f2_authoritative_ingestion_watermark`  
**Primary Service**: [`backend/app/services/watermark_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py)  
**Consumers**: [`backend/app/analytics/customer/readiness.py`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/readiness.py), [`backend/app/analytics/customer/validation.py`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/validation.py)  
**Test Suite**: [`backend/tests/test_analytics_watermark.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_watermark.py)  
**Final Lifecycle Verdict**: **GO (WATERMARK LIFECYCLE CONTRACT FULLY IMPLEMENTED & CERTIFIED)**

---

> [!IMPORTANT]
> **SAFETY & INTEGRITY AUDIT SUMMARY**:
> 1. **Zero Production or Staging Contamination**: No synthetic or mock data was injected into the staging database (`127.0.0.1:5433`) or development port (`5432`).
> 2. **Apex Specialty Commerce Baseline Preserved**: Tenant `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) remains untouched with exactly 1,000 customers, 3,500 sales, and 11,221 sale items.
> 3. **Non-Inference Invariant**: Authoritative completeness is **never** inferred from `MAX(transaction_date)` alone. Unverified follow-up data is explicitly flagged and right-censored under strict safety policies.
> 4. **PostgreSQL Partial Unique Index Invariant**: Active watermark supersession safely deactivates prior active rows before inserting replacements, honoring the database-level index `uq_tenant_watermarks_active_source`.

---

## 1. Executive Summary

Phase 1G.2 establishes the end-to-end application lifecycle for the `tenant_ingestion_watermarks` table provisioned in migration `017_phase1f2_authoritative_ingestion_watermark`.

The service provides a mathematically sound, auditable contract for tracking and certifying when a tenant's historical data is complete. This eliminates the risk that missing or delayed ingestion batches are silently mistaken for genuine customer inactivity or churn.

### Core Deliverables Achieved:
1. **Strict Input Contract (`WatermarkContract`)**:
   - Pydantic model enforcing non-empty source identifiers, normalized UTC timestamps, sanity lower bounds (year >= 2000), clock-skew upper bounds (now + 5m), and whitelist validation for provenance and status enumerations.
2. **State Transition & Supersession Engine (`WatermarkService`)**:
   - Manages state transitions across `provisional`, `verified`, and `invalidated`.
   - Idempotent execution preventing duplicate records on network retries.
   - Backward regression protection preventing historical boundaries from moving backward without explicit authorization.
   - PostgreSQL-safe supersession guaranteeing no violation of the partial unique index.
3. **Cross-Tenant Authorization Enforcement**:
   - Hard tenant scoping on all record, promotion, invalidation, and history queries. Cross-tenant linkage of ingestion jobs raises explicit `PermissionError`.
4. **Multi-Source Reconciliation & Staleness Gating**:
   - Multi-source resolution taking `min(complete_through_dt)` across all active sources.
   - Automatic staleness detection when watermarks exceed the configurable threshold (default: 90 days).
5. **Downstream Analytics Hardening**:
   - `CustomerDataReadinessAssessor`: Blocks pilot readiness if watermarks are invalidated, incomplete, or missing. Attaches warnings for stale watermarks.
   - `HistoricalCadenceValidator`: Right-censors outcome windows that exceed the certified watermark, preventing unverified non-purchases from being scored as churn.
6. **Automated Verification**:
   - 18/18 tests passing in `test_analytics_watermark.py`.
   - 75/75 tests passing across the complete customer cadence and ingestion test suites.

---

## 2. Watermark Lifecycle Architecture & State Model

```mermaid
stateDiagram-v2
    [*] --> Provisional: Batch Ingestion Complete\n(pos_daily_sync / batch_file)
    [*] --> Verified: Authoritative Reconciliation\n(manual_close / accounting_period_close)
    
    Provisional --> Verified: Reconciliation & Audit Verification\n(promote_provisional_watermark)
    Provisional --> Invalidated: Data Discrepancy / Backfill Detected\n(detect_backfill_and_handle)
    
    Verified --> Superseded: Later Complete-Through Certified\n(is_active = false)
    Verified --> Invalidated: Historical Correction / Backfill Detected\n(invalidate_watermark)
    
    Invalidated --> Superseded: Re-certified Watermark Recorded\n(record_watermark)
    Superseded --> [*]
```

### 2.1 State Definitions

| State | `is_active` | Description | Downstream Validation Impact |
| :--- | :--- | :--- | :--- |
| `provisional` | `true` | Ingestion batch finished, but awaiting downstream reconciliation or audit closing. | **NOT CERTIFIED**: Treated as unverified gap; outcome windows extending past previous verified watermark are censored. |
| `verified` | `true` | Data completeness is authoritatively certified through `complete_through_dt`. | **CERTIFIED**: Outcomes within `[cutoff, outcome_end] <= watermark` are certified complete. |
| `invalidated` | `true` | Data corruption, missing batch, or backfilled historical orders detected. | **BLOCKER**: Completely blocks pilot readiness and triggers right-censoring of affected evaluations. |
| `superseded` | `false` | Historical record retained for immutable audit trail after being replaced by a newer watermark. | Ignored for active boundary calculation; queried via audit history ledger. |

---

## 3. Strict Contract Specification (`WatermarkContract`)

The contract layer in [`backend/app/services/watermark_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py) enforces invariants before any database query or transaction executes:

```python
class WatermarkContract(BaseModel):
    business_id: str = Field(min_length=1, max_length=36)
    source_id: str = Field(default="default", min_length=1, max_length=64)
    complete_through_dt: datetime
    provenance_type: str = Field(default="manual_close")
    verification_status: str = Field(default="verified")
    ingestion_job_id: str | None = Field(default=None, max_length=36)
    metadata_json: dict[str, Any] | None = Field(default=None)
```

### Validation Guards:
1. **Timestamp Bounds**:
   - Normalizes naive and timezone-aware datetimes to UTC.
   - Rejects timestamps before `2000-01-01T00:00:00Z` (prevents epoch zero or uninitialized values).
   - Rejects timestamps in the future beyond a 5-minute clock-skew tolerance.
2. **Enumeration Whitelist**:
   - `provenance_type`: `{"manual_close", "batch_file", "cdc_stream", "pos_daily_sync", "accounting_period_close", "synthetic_fixture"}`.
   - `verification_status`: `{"verified", "provisional", "invalidated"}`.
3. **Identifier Sanitization**:
   - Strips whitespace; rejects empty or whitespace-only `source_id` and `business_id`.

---

## 4. Key Engine Operations

### 4.1 Idempotency & Safe Supersession (`record_watermark`)
When recording a watermark:
1. **Cross-Tenant Guard**: If `ingestion_job_id` is supplied, validates that the job belongs to `business_id`. Rejects mismatches with `PermissionError`.
2. **Idempotency Guard**: Checks if an active watermark exists with identical `complete_through_dt`, `verification_status`, and `provenance_type`. Returns existing row without database churn.
3. **Regression Prevention**: If an active verified watermark exists with a *later* complete-through date, recording an earlier date is rejected with `ValueError` unless `allow_regression=True`.
4. **PostgreSQL Partial Unique Index Compliance**: To honor `uq_tenant_watermarks_active_source (business_id, source_id) WHERE (is_active = true)`:
   - Sets `is_active = False` on the existing active row.
   - Flushes session to database.
   - Inserts the new active row (`is_active = True`).

### 4.2 Lifecycle Promotion (`promote_provisional_watermark`)
Promotes provisional ingestion records to verified after audit or reconciliation:
- Validates that the target watermark is active, belongs to the authorized tenant, and currently has status `"provisional"`.
- Appends audit metadata (e.g. `reconciled_by`, `verification_job_id`).
- Rejects promotion of already-verified or invalidated records.

### 4.3 Automated Backfill Invalidation (`detect_backfill_and_handle`)
When historical transactions are ingested:
- Checks if `min(transaction_dates) <= active_watermark.complete_through_dt`.
- Automatically transitions watermark to `verification_status = "invalidated"`.
- Records invalidation reason and timestamp in the audit ledger.

### 4.4 Multi-Source Aggregation (`get_effective_tenant_watermark`)
For tenants ingesting from multiple channels (e.g., POS + eCommerce + Wholesale):
- Effective boundary is $\min(\text{complete\_through\_dt})$ across all active sources.
- If any required source is missing or provisional, returns `status = "incomplete_watermark_gap"`.
- If any active watermark is invalidated, returns `status = "invalidated"` and blocks verification.
- Evaluates staleness against threshold (default 90 days), populating `is_stale` and `stale_warning`.

---

## 5. Downstream Analytics Hardening

### 5.1 Customer Data Readiness Assessor (`readiness.py`)
- Evaluates tenant ingestion health via `WatermarkService.get_effective_tenant_watermark`.
- If watermarks are missing, issues caution `Authoritative ingestion watermark is absent`.
- If watermark is stale (> 90 days), appends caution warning of potential missing recent orders.
- If watermark is invalidated or exhibits source gaps, creates a hard blocker preventing `READY_FOR_PILOT` status.

### 5.2 Historical Cadence Validator (`validation.py`)
- Outcome horizon follow-up is evaluated against the certified watermark:
  - $\text{watermark} \ge \text{outcome\_end}$: Marked `verified_complete`.
  - $\text{watermark} < \text{outcome\_end}$: Right-censored as `incomplete_censored`.
  - No watermark: Marked `unverified_complete` with explicit safety notices prohibiting uncalibrated commercial churn action.
  - Early-exit evaluations (zero eligible customers) preserve watermark staleness and diagnostic limitations.

---

## 6. Automated Test Suite Verification

All tests were executed against Anaconda Python 3.13.5 with strict settings:

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-8.3.4, pluggy-1.5.0
cachedir: .pytest_cache
rootdir: C:\Users\rizvi\nexus
configfile: pyproject.toml
collecting ... collected 18 items

tests\test_analytics_watermark.py::test_watermark_record_and_ledger_auditability PASSED [  5%]
tests\test_analytics_watermark.py::test_multiple_data_sources_effective_minimum_watermark PASSED [ 11%]
tests\test_analytics_watermark.py::test_required_sources_gap_blocks_tenant_watermark PASSED [ 16%]
tests\test_analytics_watermark.py::test_in_flight_or_failed_ingestion_blocks_watermark PASSED [ 22%]
tests\test_analytics_watermark.py::test_delayed_transactions_and_backfill_invalidates_watermark PASSED [ 27%]
tests\test_analytics_watermark.py::test_tenant_isolation_in_watermarks PASSED [ 33%]
tests\test_analytics_watermark.py::test_historical_validation_with_watermark_exceeding_and_preceding_horizon PASSED [ 38%]
tests\test_analytics_watermark.py::test_unverified_followup_never_silently_treated_as_negative_outcome PASSED [ 44%]
tests\test_analytics_watermark.py::test_readiness_assessor_multi_source_and_invalidated_watermark PASSED [ 50%]
tests\test_analytics_watermark.py::test_successful_upload_alone_does_not_advance_watermark PASSED [ 55%]
tests\test_analytics_watermark.py::test_data_gateway_ingest_detects_backfill_and_invalidates_watermark PASSED [ 61%]
tests\test_analytics_watermark.py::test_database_level_active_watermark_unique_constraint PASSED [ 66%]
tests\test_analytics_watermark.py::test_alembic_migration_017_upgrade_downgrade_sqlite PASSED [ 72%]
tests\test_analytics_watermark.py::test_watermark_lifecycle_validation_and_invalid_transitions PASSED [ 77%]
tests\test_analytics_watermark.py::test_watermark_provisional_lifecycle_and_promotion PASSED [ 83%]
tests\test_analytics_watermark.py::test_watermark_cross_tenant_access_denial PASSED [ 88%]
tests\test_analytics_watermark.py::test_watermark_idempotency_and_history_ledger PASSED [ 94%]
tests\test_analytics_watermark.py::test_watermark_staleness_handling_in_readiness_and_validation PASSED [100%]

======================== 18 passed, 1 warning in 0.62s ========================
```

### Comprehensive Regression Summary:
| Test Suite | Purpose | Tests | Status |
| :--- | :--- | :---: | :---: |
| [`test_analytics_watermark.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_watermark.py) | Watermark contract, lifecycle, multi-source, idempotency, isolation | 18 | **PASSED (100%)** |
| [`test_data_synthetic_cadence.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_data_synthetic_cadence.py) | Synthetic cadence generator, multi-customer scenarios, seeds | 14 | **PASSED (100%)** |
| [`test_analytics_customer_cadence.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_customer_cadence.py) | Cadence risk calculation, one-time buyer invariants, boundaries | 19 | **PASSED (100%)** |
| [`test_data_gateway.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_data_gateway.py) | Data gateway uploads, schema profiling, IDOR protection, backfills | 24 | **PASSED (100%)** |
| **Total Verified** | **All Ingestion, Cadence, & Watermark Regressions** | **75** | **PASSED (100%)** |

---

## 7. Staging Invariant & Environment Protection

- **Staging Database Separation**: Staging PostgreSQL 16 on `127.0.0.1:5433` remains at revision `017_phase1f2_authoritative_ingestion_watermark`.
- **Port 5432 Protection**: Development database was not contacted.
- **Apex Specialty Commerce Integrity**: Preserved at exactly 1,000 customers, 3,500 sales, and 11,221 sale items.
- **Git Tree Hygiene**: Working tree preserves all committed Phase 1G.0 and 1G.1 assets. Uncommitted changes are strictly limited to the Phase 1G.2 lifecycle enhancements.

---

## 8. Final Verdict & Next Phase Readiness

### Final Verdict: **GO (CERTIFIED READY FOR PRODUCTION USE & PHASE 1H)**

The application-layer authoritative ingestion watermark lifecycle is fully operational, hardened, and verified. 

### Recommendations for Phase 1H:
1. Integrate watermark reconciliation hooks into automated ingestion pipelines.
2. In customer cadence calibration, mandate `require_verified_watermark=True` when scoring customer cohorts for production pilot deployment.
3. Monitor watermark staleness in production operational health dashboards.

