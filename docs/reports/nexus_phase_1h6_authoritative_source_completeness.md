# NEXUS Phase 1H.6 — Authoritative Source Completeness Onboarding Report

**Date:** 2026-10-29  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Staging Database:** `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Target Tenant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`)  
**Source Completeness Verdict:** **SOURCE_UNVERIFIED**  
**Safety Gate Status:** **DIAGNOSTIC-ONLY (PILOT CERTIFICATION BLOCKED)**  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1H.6 investigated the remaining blocker preventing **Apex Specialty Commerce** (`ab044b1a-835a-4a38-bf45-62fe38624151`) from entering a controlled customer cadence pilot: **establishing authoritative source ingestion completeness**. Additionally, this phase conducted a mathematical reconciliation of the cohort count differences observed between the Phase 1H.5 raw source mapping and the Phase 1H.5 post-repair readiness assessment.

### Key Findings & Verdicts:
1. **Mathematical Cohort Reconciliation Complete:**
   The apparent discrepancy between raw order counts (**862 repeat buyers**, **112 one-time buyers**, **26 zero-order customers**) and readiness metrics (**834 eligible repeat buyers**, **132 one-time buyers**, **34 zero-purchase customers**) is 100% reconciled:
   - `CustomerDataReadinessAssessor` strictly filters for commercial purchase eligibility (`status in ('completed', 'shipped')`), excluding **201 non-eligible sales** (33 cancelled, 77 pending, 91 refunded).
   - Exactly **25 raw repeat buyers** had non-eligible transactions that reduced their completed purchase count to 1, shifting them to one-time buyers.
   - Exactly **3 raw repeat buyers** had 100% of their transactions in non-eligible statuses, shifting them to zero-purchase customers.
   - Exactly **5 raw one-time buyers** had their single transaction in a non-eligible status, shifting them to zero-purchase customers.
   - Accounting is exact: $834 + 132 + 34 = 1,000$ registered customers.
2. **Source Identity & Provenance Audited:**
   The sales dataset in `nexus_staging_db` was uploaded as an ad-hoc CSV file (`sales.csv`, 3,500 rows) during Phase 33 automated business acceptance testing from local benchmark fixture [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv). There is **no external connector, live POS stream, ERP webhook, or accounting platform** registered for this staging tenant.
3. **Completeness Verdict: `SOURCE_UNVERIFIED`:**
   Ad-hoc CSV uploads convey no cryptographic export manifest, period-close attestation, or CDC offset. In strict adherence to NEXUS safety guardrails, **no watermark was fabricated, inferred, or backfilled**. Heuristic timestamps like `MAX(transaction_date)` (`2026-09-24`) or the file upload timestamp (`2026-10-24 15:34:18 UTC`) were explicitly rejected as completeness boundaries.
4. **Safety Pipeline Status:**
   - [`CustomerDataReadinessAssessor`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/readiness.py): `READY_WITH_CAUTIONS` (Data quality blockers: 0; unlinked customer sales: 0).
   - [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py): `eligibility_status = "diagnostic_only"`, `is_actionable = false`, `reason_code = "MISSING_WATERMARK"`.
   - Automated outreach, interventions, and pilot certifications remain **unconditionally blocked**.

---

## 2. Workstream A — Cohort-Count Reconciliation

### 2.1 The Two Distinct Accounting Lenses
In Phase 1H.5, two different metrics were reported:
- **Raw Transaction Mapping:** Evaluated all 3,500 rows in `sales` grouped by customer ID, reporting 862 repeat buyers, 112 one-time buyers, and 26 customers with zero sales.
- **Readiness Assessor Pipeline:** Evaluated customer purchasing dynamics via [`CustomerDataReadinessAssessor`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/readiness.py), reporting 834 eligible repeat buyers, 132 one-time buyers, and 34 zero-purchase customers.

### 2.2 Exact Commercial Eligibility Predicates
In [`backend/app/analytics/customer/readiness.py`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/readiness.py), the assessor enforces three strict filters:
1. **Sale Status Filter:** Only sales where `lower(status) in ('completed', 'shipped')` are considered `eligible_sales`. All other statuses (`cancelled`, `pending`, `refunded`) are excluded from purchase dynamic evaluation.
2. **Distinct Calendar Timestamps:** Repeat purchasing requires $\ge 2$ eligible orders on distinct dates/timestamps. Simultaneous orders sharing the exact same timestamp are flagged as `simultaneous_orders_only` and do not qualify as repeat purchases.
3. **Tenant Boundary:** Evaluated strictly within `business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'`.

### 2.3 Sales Status Census for Apex Specialty Commerce
Audited directly against `nexus_staging_db`:
- Total Sales Records: **3,500**
- `completed`: **3,299** (94.26%) — **Eligible Purchases**
- `refunded`: **91** (2.60%) — **Excluded**
- `pending`: **77** (2.20%) — **Excluded**
- `cancelled`: **33** (0.94%) — **Excluded**
- **Total Excluded Sales:** **201** (5.74%)

### 2.4 Mathematical Customer Transition Matrix
Tracking every single customer ID across both pipelines confirms the exact transition:

```
+---------------------------+-----------------------------------+---------------+
| Starting Raw Cohort       | Eligible Readiness Cohort         | Customer Count|
+---------------------------+-----------------------------------+---------------+
| Raw Repeat (862 total)    | Remained Eligible Repeat Buyer    | 834           |
| Raw Repeat                | Shifted to Eligible One-Time Buyer| 25            |
| Raw Repeat                | Shifted to Zero-Purchase Customer | 3             |
+---------------------------+-----------------------------------+---------------+
| Raw One-Time (112 total)  | Remained Eligible One-Time Buyer  | 107           |
| Raw One-Time              | Shifted to Zero-Purchase Customer | 5             |
+---------------------------+-----------------------------------+---------------+
| Raw Zero-Order (26 total) | Remained Zero-Purchase Customer   | 26            |
+---------------------------+-----------------------------------+---------------+
```

### 2.5 Reconciled Mathematical Invariants
- **Eligible Repeat Buyers:** $834$ (customers with $\ge 2$ completed sales on distinct dates).
- **One-Time Buyers:** $107 + 25 = 132$ (customers with exactly 1 completed sale).
- **Zero-Purchase Customers:** $26 + 3 + 5 = 34$ (customers with 0 completed sales).
- **Active Customers with Purchases:** $834 + 132 = 966$ ($974 - 8 = 966$, where 8 customers had 100% of their transactions in non-eligible statuses).
- **Sum Across All Cohorts:** $834 + 132 + 34 = \mathbf{1,000}$ registered customers.

### 2.6 Added Regression Test
To permanently safeguard this reconciliation, a dedicated regression test was added to [`backend/tests/test_analytics_customer_readiness.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_customer_readiness.py):
- `test_readiness_cohort_reconciliation_status_filtering`: Seeds 6 customers with varying combinations of completed, cancelled, refunded, and pending orders, and asserts that the transition matrix and population percentages match this exact mathematical specification.
- Test execution: **8 passed in 2.31s**.

---

## 3. Workstream B — Source Identity & Completeness Semantics

### 3.1 Upstream System Identification
Inspection of database metadata in `nexus_staging_db`:
- **Uploaded Dataset Record:**
  - `id`: `958d4e15-656a-4cfd-b0e9-ec4bd807828c`
  - `filename`: `sales.csv`
  - `file_type`: `csv`
  - `file_size_bytes`: `555,747 bytes`
  - `row_count`: `3,500`
  - `content_hash`: `e5ac67cf036dede23769e57d1e1fb12a0d9027ec3f84d7b48ed420673b857f57`
  - `created_at`: `2026-10-24 15:34:18.795010+00:00`
- **Ingestion Job Record:**
  - `id`: `7cf885bd-75ec-40ed-999d-e0e92b94c099`
  - `status`: `COMPLETED`
  - `rows_processed`: `3,500`
  - `completed_at`: `2026-10-24 15:34:21.625403+00:00`
- **Connector Audit:**
  - Zero connectors or automated ETL pipelines exist for tenant Apex Specialty Commerce.
  - The dataset was uploaded via HTTP POST to `/api/v1/gateway/upload` during automated execution of [`backend/tests/test_e2e_business_acceptance_phase33.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_e2e_business_acceptance_phase33.py).

### 3.2 Evaluation of Completeness Signals
An authoritative ingestion completeness watermark certifies that all transactional events up to a specific date/time have been ingested, reconciled, and will not receive subsequent un-flagged historical insertions.

| Potential Signal | Actual Value | Authoritative? | Rejection Reason |
| :--- | :---: | :---: | :--- |
| **Max Transaction Date** | `2026-09-24` | **NO** | Merely the timestamp of the last record in the CSV. Does not prove that all transactions across all stores/registers on or before that date were captured. |
| **File Upload Timestamp** | `2026-10-24 15:34:18 UTC` | **NO** | Network transport artifact. Reflects when the client uploaded the file, not the completeness of the business records. |
| **Ingestion Completion Time** | `2026-10-24 15:34:21 UTC` | **NO** | Worker execution metric. Proves database insertion finished, but carries no semantic guarantee about the source dataset. |
| **Manual / Inferred Date** | *None* | **NO** | Unverified guessing violates NEXUS auditability and cadence safety rules. |
| **Source Export Manifest** | *None* | **NOT PROVIDED** | The uploaded CSV included no signed manifest or checksum file. |
| **Accounting Period Close** | *None* | **NOT PROVIDED** | No formal financial period close statement was submitted. |

### 3.3 Source Verification Verdict
**Verdict: `SOURCE_UNVERIFIED`**

Because the uploaded CSV flat file lacks an accompanying source export manifest, accounting close sign-off, or CDC checkpoint, transaction completeness cannot be certified.

---

## 4. Workstream C — Proposed Authoritative Onboarding Plan

### 4.1 Watermark Lifecycle Contract
NEXUS establishes authoritative boundaries through [`WatermarkService`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py) and table `tenant_ingestion_watermarks`:
- **Allowed Provenance Types:** `manual_close`, `batch_file`, `cdc_stream`, `pos_daily_sync`, `accounting_period_close`, `synthetic_fixture`.
- **Allowed Verification Statuses:** `provisional`, `verified`, `invalidated`.

```mermaid
stateDiagram-v2
    [*] --> Provisional: File Ingestion with Source Manifest (provenance=batch_file)
    [*] --> Verified: Formal Accounting Close (provenance=accounting_period_close)
    
    Provisional --> Verified: Administrative Validation & Approval
    Provisional --> Invalidated: Validation Error or Early Inconsistency
    
    Verified --> Invalidated: detect_backfill_and_handle() (Sale Date < Watermark)
    Verified --> Verified: Monotonic Advance (New Boundary > Current Boundary)
    
    Invalidated --> [*]: Block Pilot / Revert to Diagnostic-Only
```

### 4.2 Handling Complex Operational Scenarios
1. **Initial Synchronization:** An ingestion batch creates an initial watermark in `provisional` status. The tenant remains `diagnostic_only` until the provisional watermark is audited and promoted to `verified`.
2. **Late-Arriving Records & Backfills:** If subsequent data ingestion writes a sale record where `transaction_date < complete_through_dt`, `WatermarkService.detect_backfill_and_handle` automatically transitions the active watermark to `invalidated` with reason `backfill_detected`, immediately revoking actionable status.
3. **Multiple Data Sources:** For tenants ingesting from multiple feeds (e.g. `ecommerce`, `pos`, `wholesale`), `WatermarkService.get_effective_tenant_watermark` calculates the conservative minimum:
   $$\text{effective\_complete\_through\_dt} = \min_{s \in \text{Sources}}(\text{complete\_through\_dt}_s)$$
4. **Stale Checkpoints:** If $\text{now}() - \text{complete\_through\_dt} > 90\text{ days}$, `CadenceSafetyGate` marks the watermark as stale and blocks pilot certification.

### 4.3 Concrete Options for Onboarding Apex Specialty Commerce
To graduate Apex Specialty Commerce from `diagnostic_only` to pilot-eligible in a subsequent phase, one of the following two approved procedures must be executed:

- **Option 1 — Documented Financial Period Close (Production-Like Governance):**
  A designated tenant business owner signs off on an explicit closed period (e.g., Q2 2026 Accounting Close, certified through `2026-06-30T23:59:59Z`). A human administrator records this via `WatermarkService.record_watermark` with `provenance_type = "accounting_period_close"`.
- **Option 2 — Synthetic Rehearsal Fixture Watermark (Staging Integration Testing):**
  If approved by engineering governance for staging verification only, a dedicated rehearsal watermark with `provenance_type = "synthetic_fixture"`, `verification_status = "verified"`, and `complete_through_dt = "2026-09-24T23:59:59Z"` may be recorded, accompanied by metadata indicating synthetic test harness provenance.

### 4.4 Mandatory Human Approval Gate
In strict compliance with NEXUS safety policies:
- Watermark registration must require authenticated human approval (`recorded_by_user_id` logged in audit metadata).
- No watermark registration was executed during Phase 1H.6.

---

## 5. Current Readiness and Safety Gate Status

Following completion of the Workstream A reconciliation and Workstream B source audit, the live safety pipeline was executed against `nexus_staging_db`:

### 5.1 CustomerDataReadinessAssessor Evaluation
- **Tenant:** Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`)
- **Readiness Verdict:** `READY_WITH_CAUTIONS`
- **Data Quality Blockers:** `0` (Zero unlinked customer sales, zero ambiguous orders, zero orphaned sale items).
- **Cohort Recognized:**
  - Registered Customers: 1,000
  - Customers with Purchases: 966
  - Eligible Repeat Buyers: **834**
  - One-Time Buyers: **132**
  - Zero-Purchase Customers: **34**
- **Cautions:**
  1. *"Authoritative ingestion watermark is absent. Follow-up completeness is unverified and relies on database max timestamp."*
  2. *"High average ingestion latency (187.1 days); evaluation buffer must be enlarged accordingly."*

### 5.2 CadenceSafetyGate Evaluation
- **Eligibility Status:** `diagnostic_only`
- **Is Actionable:** `False`
- **Reason Code:** `MISSING_WATERMARK`
- **Explanation:** *"No authoritative ingestion watermark is registered for business 'Apex Specialty Commerce 64ea641d'. Transaction completeness cannot be certified. MAX(transaction_date) will not be substituted as an authoritative completeness boundary."*
- **Repeat Buyers at Cutoff:** `834` (Threshold $\ge 30$ satisfied).
- **Automated Actions Permitted:** `False` (Blocked).
- **Outreach & Churn Alerting:** **UNCONDITIONALLY BLOCKED**.

---

## 6. Regression Test Suite Census

Full regression validation of the customer analytics and watermark subsystems:

```powershell
$env:DEBUG = 'false'; pytest backend/tests/test_data_gateway_customer_resolution.py \
                             backend/tests/test_tenant_scoped_customer_identity.py \
                             backend/tests/test_analytics_cadence_safety_gates.py \
                             backend/tests/test_analytics_watermark.py \
                             backend/tests/test_analytics_customer_readiness.py -v
```

**Results:**
- `test_data_gateway_customer_resolution.py`: **12 passed**
- `test_tenant_scoped_customer_identity.py`: **17 passed**
- `test_analytics_cadence_safety_gates.py`: **16 passed**
- `test_analytics_watermark.py`: **18 passed**
- `test_analytics_customer_readiness.py`: **8 passed** (including new Phase 1H.6 cohort reconciliation test)
- **Total:** **71 passed in 8.18s** (Zero failures).

---

## 7. Deliverable Summary & Machine-Readable Evidence

All machine-readable evidence files have been serialized to `scratch/`:
- Cohort reconciliation breakdown: [`scratch/phase1h6_cohort_reconciliation.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h6_cohort_reconciliation.json)
- Source verification & watermark mapping: [`scratch/phase1h6_source_completeness_evidence.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h6_source_completeness_evidence.json)
- Pre-repair and post-repair dry-run archives from Phase 1H.5 remain preserved and untouched.

**Phase Conclusion:**
Phase 1H.6 has fully resolved the customer cohort discrepancy with mathematical precision and established the source status as `SOURCE_UNVERIFIED`. Staging database `nexus_staging_db` remains completely unmodified, sequence integrity is at 0 drift, and all safety gates are actively enforcing `diagnostic_only` protection.

