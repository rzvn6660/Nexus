# NEXUS Phase 1H.7 — Isolated Watermark Lifecycle Integration Rehearsal Report

**Date:** 2026-10-29  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Staging Database:** `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Target Tenant Invariant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) — **STRICTLY UNMODIFIED & UNWATERMARKED**  
**Rehearsal Fixture:** Isolated Synthetic Fixture (`biz-rh-live-1e701055` / `_create_isolated_rehearsal_tenant`)  
**Safety Verdict for Apex:** **DIAGNOSTIC-ONLY (MISSING_WATERMARK)**  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1H.7 validated the end-to-end authoritative ingestion watermark lifecycle and downstream cadence safety gating through an **isolated integration rehearsal**, without asserting that Apex Specialty Commerce's CSV data is complete and without registering any watermark for Apex.

### Rehearsal Commitments & Guardrails Maintained:
1. **Zero Mutation on Apex Specialty Commerce:** No watermark was registered, inferred, or modified for Apex (`ab044b1a-835a-4a38-bf45-62fe38624151`). Apex remains strictly `diagnostic_only` with `reason_code = "MISSING_WATERMARK"`.
2. **Dedicated Synthetic Fixtures Only:** All watermark lifecycle transitions (registration, supersession, backfill invalidation, multi-source evaluation, and action gating) were rehearsed using isolated synthetic tenant fixtures.
3. **No Compromise on Safety Semantics:** `synthetic_fixture` provenance was explicitly marked with non-production test telemetry (`is_real_source_attestation: false`) and was never used to represent a real source attestation.
4. **Dual-Layer Verification:**
   - **PostgreSQL Live Staging Harness:** [`scratch/phase1h7_live_staging_rehearsal.py`](file:///C:/Users/rizvi/nexus/scratch/phase1h7_live_staging_rehearsal.py) executed transactional integration testing against `nexus_staging_db` on `127.0.0.1:5433`, testing PostgreSQL partial unique indexes (`uq_tenant_watermarks_active_source`), sequence drift, and transaction rollback.
   - **Automated Regression Suite:** [`backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py) added 8 permanent test cases.
   - **Full Regression Census:** **79 passed in 8.27s** across all 6 core customer analytics and watermark suites.

---

## 2. Rehearsal Scenario Results

### Scenario 1: Valid Synthetic Watermark Registration & Diagnostic State
- **Action:** Registered a valid synthetic watermark contract for synthetic tenant `biz-rh-live-1e701055` (`provenance_type="synthetic_fixture"`, `verification_status="verified"`, `complete_through_dt="2026-06-30T23:59:59Z"`).
- **Result:**
  - Watermark inserted with `is_active = True`.
  - [`WatermarkService.get_effective_tenant_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L451-L500) computed `is_verified = True`, `status = "verified_complete"`, and `effective_complete_through_dt = 2026-06-30T23:59:59+00:00`.
  - Metadata confirmed non-production diagnostic status (`rehearsal_phase: "1H.7"`, `is_real_source_attestation: false`).

### Scenario 2: Rejection of Invalid Provenance, Statuses, and Timestamps
- **Action:** Attempted registration with invalid inputs against Pydantic model [`WatermarkContract`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L45-L100).
- **Result:** All invalid invocations failed closed:
  - `provenance_type = "guessed_timestamp"`: Rejected (`Invalid provenance_type 'guessed_timestamp'`).
  - `provenance_type = "csv_upload"`: Rejected (`Invalid provenance_type 'csv_upload'`).
  - `complete_through_dt = "1995-01-01"`: Rejected (`complete_through_dt cannot be before year 2000`).
  - `complete_through_dt = now() + 10 days`: Rejected (`complete_through_dt cannot be in the future`).
  - `source_id = "   "`: Rejected (`source_id cannot be empty or whitespace only`).

### Scenario 3: Idempotent Registration & Supersession Behavior
- **Action:**
  1. Re-registered the exact same contract for synthetic fixture `biz-rh-live-1e701055`.
  2. Advanced the certified boundary from `2026-06-30` to `2026-07-31`.
- **Result:**
  - **Idempotency:** Re-recording returned the existing active watermark ID (`7f107049... == 7f107049...`) without inserting a duplicate or violating PostgreSQL partial unique index `uq_tenant_watermarks_active_source`.
  - **Supersession:** When advanced to `2026-07-31`, the previous active watermark was deactivated (`is_active = False`), and the new watermark became the sole active record (`is_active = True`).
  - **Audit Ledger:** [`WatermarkService.get_watermark_history`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L406-L428) returned both historical records in descending chronological order.

### Scenario 4: Completeness Regression Protection & Backfill Invalidation
- **Action:**
  1. Attempted to advance verified watermark backward in time from `2026-07-31` to `2026-07-15` with `allow_regression=False`.
  2. Simulated incoming sales transactions with transaction dates earlier than certified watermark (`2026-07-20 < 2026-07-31`).
- **Result:**
  - **Regression Protection:** Blocked with `ValueError: Cannot advance verified watermark backward in time. Active verified watermark already exists through 2026-07-31T23:59:59+00:00...`
  - **Backfill Invalidation:** [`WatermarkService.detect_backfill_and_handle`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L653-L709) immediately set `verification_status = "invalidated"` and populated `invalidation_reason`: `"Backfill detected: incoming transaction dated 2026-07-20T10:00:00+00:00 is at or before certified watermark 2026-07-31T23:59:59+00:00 (job: job-live-bf-01)"`.
  - Downstream effective status transitioned from `verified_complete` to `invalidated`.

### Scenario 5: Stale, Provisional, and Missing Watermarks
- **Action:** Evaluated downstream safety gates against missing, stale, and provisional states:
  - **Missing Watermark:** Evaluated tenant with zero registered watermarks.
  - **Stale Watermark:** Evaluated tenant with certified watermark at `now() - 120 days` (exceeding default 90-day threshold).
  - **Provisional Watermark:** Evaluated tenant with unpromoted watermark (`verification_status = "provisional"`).
- **Result:** All three states correctly failed closed to `DIAGNOSTIC_ONLY`:
  - Missing: `reason_code = "MISSING_WATERMARK"`, `is_actionable = False`.
  - Stale: `reason_code = "STALE_WATERMARK"`, `is_actionable = False`.
  - Provisional: `reason_code = "PROVISIONAL_WATERMARK"`, `is_actionable = False`.

### Scenario 6: Multi-Source Conservative Minimum Boundary
- **Action:** Registered two data sources for a multi-source synthetic tenant:
  - Source `pos`: complete through `2026-06-30T23:59:59Z`.
  - Source `ecommerce`: complete through `2026-05-31T23:59:59Z`.
- **Result:**
  - When `required_sources = ["pos", "ecommerce"]`, effective watermark boundary correctly took the conservative minimum: `2026-05-31T23:59:59+00:00`, with `earliest_source_id = "ecommerce"`.
  - When an unverified source was requested (`required_sources = ["pos", "ecommerce", "wholesale"]`), effective watermark returned `status = "incomplete_watermark_gap"` with `unverified_sources = ["wholesale"]`.

### Scenario 7: Downstream Safety Result & Action Gating
- **Action:** Seeded synthetic fixture with 35 repeat buyers ($\ge 30$) and 10 one-time buyers, certified complete through `2026-06-30T23:59:59Z`:
  - Evaluated with cutoff `as_of = 2026-06-15` (within boundary).
  - Evaluated with cutoff `as_of = 2026-07-15` (exceeds boundary).
  - Evaluated consequential customer action authorization via [`CadenceActionGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py#L655-L700).
- **Result:**
  - **Within Boundary:** `eligibility_status = "actionable"`, `is_actionable = True`, `reason_code = "VERIFIED_ACTIONABLE"`.
  - **Exceeding Boundary:** `eligibility_status = "diagnostic_only"`, `is_actionable = False`, `reason_code = "CUTOFF_EXCEEDS_WATERMARK"`.
  - **Action Gating:** Automated caller attempt rejected unconditionally with `status = "blocked_automation_prohibited"`, `is_allowed = False`: `"Automated customer interventions (emails, notifications, discounts, or account termination) triggered by customer cadence risk tiers are strictly prohibited. Explicit human review is mandatory."`

---

## 3. Scenario 8 — Apex Specialty Commerce Invariant Audit

Before and immediately after the live rehearsal, target tenant **Apex Specialty Commerce** (`ab044b1a-835a-4a38-bf45-62fe38624151`) was audited in `nexus_staging_db`:

| Metric / Safety Gate | Pre-Rehearsal State | Post-Rehearsal State | Invariant Verified? |
| :--- | :---: | :---: | :---: |
| **Registered Customers** | 1,000 | 1,000 | **YES (Unchanged)** |
| **Total Sales Records** | 3,500 | 3,500 | **YES (Unchanged)** |
| **Total Sale Items** | 11,221 | 11,221 | **YES (Unchanged)** |
| **Active Watermarks** | 0 | 0 | **YES (Zero Watermarks)** |
| **Historical Watermarks** | 0 | 0 | **YES (Zero Watermarks)** |
| **Cadence Eligibility Status** | `diagnostic_only` | `diagnostic_only` | **YES (Fail Closed)** |
| **Is Actionable** | `False` | `False` | **YES (Protected)** |
| **Safety Reason Code** | `MISSING_WATERMARK` | `MISSING_WATERMARK` | **YES (Identical)** |
| **Public Sequences Audited** | 18 sequences | 18 sequences | **YES (18/18 Clean)** |
| **Sequence Drift** | 0 drift | 0 drift | **YES (Zero Drift)** |

---

## 4. Full Regression Test Suite Census

The complete test suite spanning data gateway customer resolution, tenant isolation, watermark lifecycles, customer readiness, cadence safety gates, and the new Phase 1H.7 rehearsal suite was executed:

```powershell
$env:DEBUG = 'false'; pytest backend/tests/test_data_gateway_customer_resolution.py \
                             backend/tests/test_tenant_scoped_customer_identity.py \
                             backend/tests/test_analytics_cadence_safety_gates.py \
                             backend/tests/test_analytics_watermark.py \
                             backend/tests/test_analytics_customer_readiness.py \
                             backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py -v
```

### Results Breakdown:
- [`test_data_gateway_customer_resolution.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_data_gateway_customer_resolution.py): **12 passed**
- [`test_tenant_scoped_customer_identity.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_tenant_scoped_customer_identity.py): **17 passed**
- [`test_analytics_cadence_safety_gates.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_cadence_safety_gates.py): **16 passed**
- [`test_analytics_watermark.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_watermark.py): **18 passed**
- [`test_analytics_customer_readiness.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_customer_readiness.py): **8 passed**
- [`test_watermark_lifecycle_rehearsal_phase1h7.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py): **8 passed**
- **Total:** **79 passed in 8.27s** (Zero failures).

---

## 5. Artifact & Machine-Readable Evidence

All evidence artifacts have been generated without sensitive credentials:
- Rehearsal Scenarios Evidence: [`scratch/phase1h7_rehearsal_scenarios_evidence.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h7_rehearsal_scenarios_evidence.json)
- Apex Invariants & Sequence Audit: [`scratch/phase1h7_apex_invariants.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h7_apex_invariants.json)
- Rehearsal Harness Script: [`scratch/phase1h7_live_staging_rehearsal.py`](file:///C:/Users/rizvi/nexus/scratch/phase1h7_live_staging_rehearsal.py)
- Rehearsal Test Suite: [`backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_watermark_lifecycle_rehearsal_phase1h7.py)

---

## 6. Phase 1H.7 Conclusion & Pilot Status

The isolated watermark lifecycle integration rehearsal is complete. All 8 required scenarios demonstrated that:
1. NEXUS authoritative watermarks properly certify completeness when legitimate boundaries are established.
2. Malformed timestamps, invalid provenance, backward regression, and backfilled transactions are strictly trapped and invalidated.
3. Downstream cadence safety gates dynamically enforce `actionable` vs `diagnostic_only` boundaries based on watermark coverage and cutoff timestamps.
4. Consequential actions fail closed against automation, requiring auditable human review.
5. Target tenant **Apex Specialty Commerce** remains completely untouched, has no registered watermark, and is strictly restricted to diagnostic telemetry (`diagnostic_only`, `MISSING_WATERMARK`). No pilot is authorized.

