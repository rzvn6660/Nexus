# NEXUS Phase 1H.3 — Authoritative Source Onboarding and Pilot Eligibility Report

**Execution Date:** 2026-10-29  
**Repository:** `C:\Users\rizvi\nexus`  
**Git Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Target Environment:** Local Staging (`127.0.0.1:5433`, `nexus_staging_db`)  
**Engine:** PostgreSQL 16.15 with pgvector 0.8.6  
**Alembic Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Prior Reports:**
- [`docs/reports/nexus_phase_1h_cadence_recalibration.md`](file:///C:/Users/rizvi/nexus/docs/reports/nexus_phase_1h_cadence_recalibration.md)
- [`docs/reports/nexus_phase_1h1_sequence_integrity_repair.md`](file:///C:/Users/rizvi/nexus/docs/reports/nexus_phase_1h1_sequence_integrity_repair.md)
- [`docs/reports/nexus_phase_1h2_pilot_safety_gates.md`](file:///C:/Users/rizvi/nexus/docs/reports/nexus_phase_1h2_pilot_safety_gates.md)

---

## Executive Summary

Phase 1H.3 evaluated whether any existing real-data staging tenant in `nexus_staging_db` qualifies for a narrowly scoped, human-reviewed customer cadence pilot. The evaluation strictly followed the NEXUS Authoritative Ingestion Watermark Specification, the Cadence Safety Gates framework, and explicit governance constraints forbidding the manufacture of artificial watermarks, the relaxation of cohort thresholds, or the modification of tenant data.

### Governed Decision: **NO-GO**

A controlled customer cadence pilot **MUST NOT PROCEED** on the current staging environment. Two independent, fatal blockers prevent pilot authorization:
1. **Uncertified Source Completeness Boundary (Missing Watermark):** The only real-data staging tenant, **Apex Specialty Commerce** (`ab044b1a-835a-4a38-bf45-62fe38624151`), was ingested via unanchored static CSV files. No live API, CDC replication stream, or certified ledger close checkpoint exists to prove transaction completeness through a definitive point in time. In accordance with Phase B rules and NEXUS policy, `MAX(transaction_date)` was rejected as a completeness proxy, and **no watermark was registered**. The tenant remains in `DIAGNOSTIC_ONLY` status.
2. **Fatal Cohort Deficit (1 Repeat Buyer vs 30 Required):** Audit of the 3,500 sales records revealed that all 3,500 sales are mapped to a single customer ID (`id = 6`, `Davis & Sarah Solutions`). The remaining 999 customers in the tenant have zero recorded purchases. The eligible repeat buyer cohort is **1**, representing an absolute shortfall of **29 customers** against the mandatory minimum pilot threshold of **30 eligible repeat buyers**.

---

## 1. Preflight Evidence

### 1.1 Environment and Database Identity

Database identity, port, and Alembic schema revision were verified directly from PostgreSQL session metadata:

```sql
SELECT current_database(), current_user, inet_server_port(), version();
-- Database: nexus_staging_db
-- User: nexus_staging_user
-- Port: 5433 (mapped via Docker Compose)
-- Server Version: PostgreSQL 16.15 (Debian 16.15-1.pgdg120+1) on x86_64-pc-linux-gnu

SELECT version_num FROM alembic_version;
-- Current Revision: 017_phase1f2_authoritative_ingestion_watermark
```

### 1.2 Sequence Integrity Audit

All 17 sequences in the `public` schema were inspected. Sequences with associated primary-key tables exhibited **zero drift** (`drift = 0`), confirming that the sequence repair from Phase 1H.1 remains intact:

| Sequence Name | Last Value | Table Max ID | Drift | Status |
| :--- | :---: | :---: | :---: | :---: |
| `customers_id_seq` | 1,119 | 1,119 | 0 | **SYNCHRONIZED** |
| `sales_id_seq` | 4,662 | 4,662 | 0 | **SYNCHRONIZED** |
| `sale_items_id_seq` | 14,706 | 14,706 | 0 | **SYNCHRONIZED** |
| `products_id_seq` | 188 | 188 | 0 | **SYNCHRONIZED** |
| `tenant_ingestion_watermarks_id_seq` | 1 | 0 | 0 | **SYNCHRONIZED** |

### 1.3 Baseline Tenant Row Counts

Row counts for the production-like baseline tenant, **Apex Specialty Commerce 64ea641d**, were confirmed unchanged prior to audit execution:
- **Customers:** 1,000
- **Sales:** 3,500
- **Sale Items:** 11,221
- **Status:** **PERFECTLY PRESERVED** (zero mutation)

---

## 2. Candidate Tenant Inventory and Source Provenance

### 2.1 Complete Census of Staging Tenants

A complete census of all 28 businesses in `nexus_staging_db` was performed:

```
Total Businesses in Staging: 28
- Empty businesses (0 customers, 0 sales): 10 businesses
- Ephemeral test/regression tenants (1–2 customers, 1–10 sales): 16 businesses
- Synthetic validation fixture (biz-synth-val-phase1f, 100 customers, 1,125 sales): 1 business
- Candidate real-data business (ab044b1a-835a-4a38-bf45-62fe38624151): 1 business
```

**Key Governance Finding:**  
- `biz-synth-val-phase1f` is a synthetic validation fixture constructed during Phase 1F. Per Phase 1H.3 instructions (*"Do not substitute a synthetic fixture"*), it cannot be onboarded for a customer pilot.
- The only candidate non-synthetic business is **Apex Specialty Commerce 64ea641d** (`ab044b1a-835a-4a38-bf45-62fe38624151`).

### 2.2 Apex Specialty Commerce Source Provenance

Detailed inspection of the data gateway and tenant storage tables revealed:
- **Datasets in `uploaded_datasets`:** 6 files, all uploaded with status `READY`:
  1. `sales.csv` (3,500 rows, 574,821 bytes)
  2. `customers.csv` (1,000 rows, 134,801 bytes)
  3. `sale_items.csv` (11,221 rows, 762,398 bytes)
  4. `products.csv` (150 rows, 18,442 bytes)
  5. `inventory.csv` (150 rows, 12,890 bytes)
  6. `expenses.csv` (106 rows, 11,204 bytes)
- **Ingestion Jobs in `ingestion_jobs`:** 6 completed jobs (Job IDs: `2a44c578...`, `bc6b8b09...`, `cd09252e...`, `5c73d69b...`, `7cf885bd...`, `9c3629b1...`). Rows processed match dataset row counts exactly; 0 rejected rows logged.
- **Active Watermarks in `tenant_ingestion_watermarks`:** Exactly **0** records exist.

---

## 3. Source Completeness Contract and Known Limitations

To evaluate whether an authoritative watermark could be registered for Apex Specialty Commerce, the dataset was assessed against the five criteria of Phase B:

```mermaid
flowchart TD
    A["Source Ingestion Audit"] --> B{"Authoritative Connector?"}
    B -- "No: Static CSV Upload" --> C["Provenance Assessment"]
    C --> D{"Defensible Boundary Certification?"}
    D -- "No: Unanchored File Snapshot" --> E["WATERMARK BLOCKED"]
    E --> F["Reason: Missing Source Ledger Certification"]
    F --> G["Eligibility: DIAGNOSTIC_ONLY"]
```

### 3.1 Completeness Assessment Matrix

| Requirement | Audit Finding | Evaluation |
| :--- | :--- | :---: |
| **Authoritative Source Identity** | Static CSV files uploaded via frontend data gateway. No active webhook, CDC stream, or POS API connection. | **FAIL** |
| **Complete-Through Definition** | The source CSVs represent an unanchored export snapshot without a documented close-of-business boundary or cutoff timestamp. | **FAIL** |
| **Handling of Late-Arriving Sales** | No reconciliation mechanism. Late-arriving orders or post-upload edits cannot be detected or merged. | **FAIL** |
| **Refunds, Cancellations & Mutations** | Observed refund count is 0 and cancellation count is 0. Status changes after file generation are unobservable. | **FAIL** |
| **Ingestion Latency** | Average delay between transaction dates and upload creation dates is **187.1 days**, requiring an impractically large lag buffer. | **FAIL** |

### 3.2 Prohibition on Uncertified Watermarks

NEXUS Watermark Specification Rule 1 dictates:
> *"A successful file upload, the presence of transactions, or MAX(transaction_date) does NOT constitute proof of ingestion completeness."*

Because the source provides no cryptographic receipt, external batch checkpoint, or audit ledger certifying that all transactions up to date $T$ have been ingested, **certifying a watermark would constitute data fabrication**. In accordance with Phase B, the tenant completeness remains unverified.

---

## 4. Watermark Registration Evidence

In compliance with Phase C instructions:
> *"Register a watermark only when justified... If the evidence is insufficient, keep the tenant unverified and report what evidence is missing."*

- **Watermarks Registered:** **0**
- **Table Record Count (`tenant_ingestion_watermarks`):** **0**
- **Fresh Session Verification:** Confirmed that `session.query(TenantIngestionWatermark).filter_by(business_id=APEX_TENANT_ID).count() == 0`.
- **Reason for Non-Registration:** Lack of defensible provenance. Bypassing the watermark contract to force pilot eligibility was rejected.

---

## 5. Eligible Cohort Counts and Exclusion Reasons

A granular SQL and ORM audit of all 1,000 customers and 3,500 sales for Apex Specialty Commerce was executed to determine controlled-pilot feasibility:

```mermaid
flowchart LR
    A["Total Customers (1,000)"] --> B["Zero Purchases (999)"]
    A --> C["Purchasing Customers (1)"]
    C --> D["Customer ID 6: Davis & Sarah Solutions"]
    D --> E["3,500 Sales across 499 Days"]
    E --> F["Observed Repeat Buyers = 1"]
    F --> G["Required Minimum = 30"]
    G --> H["Deficit = -29 (NOT_ELIGIBLE)"]
```

### 5.1 Cohort Audit Breakdown

| Metric | Measured Value | Required Threshold | Status |
| :--- | :---: | :---: | :---: |
| **Total Registered Customers** | 1,000 | N/A | Recorded |
| **Total Sales Transactions** | 3,500 | N/A | Recorded |
| **Total Sale Items** | 11,221 | N/A | Recorded |
| **Transaction Date Range** | 2025-05-14 to 2026-09-24 | N/A | 499 Calendar Days |
| **Zero-Purchase Customers** | 999 | N/A | Partitioned |
| **One-Time Buyers** | 0 | N/A | Partitioned |
| **Multi-Purchase Same-Day Only** | 0 | N/A | Partitioned |
| **Eligible Repeat Buyers ($\ge 2$ dates)** | **1** | $\ge 30$ | **CRITICAL SHORTFALL** |
| **Cohort Shortfall** | **-29** | 0 | **FAIL** |

### 5.2 Root Cause of Cohort Deficit

Investigation into the foreign key mapping in `sales` revealed that all 3,500 sales records share the identical `customer_id`:
```sql
SELECT DISTINCT customer_id, COUNT(*) 
FROM sales 
WHERE business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151' 
GROUP BY customer_id;
-- Result: customer_id = 6, count = 3500
```
Customer `id = 6` corresponds to `Davis & Sarah Solutions` (customer code `P33_050CF5_1`). The remaining 999 customer records in `customers` table (`Margaret Johnson`, `Wilson & Paul Solutions`, etc.) have zero associated sales transactions.

### 5.3 Pilot Feasibility Impact

A single customer cannot constitute a pilot cohort:
- **No Variance:** Statistical standard errors, median inter-purchase intervals, and cohort survival curves cannot be computed with sample size $N=1$.
- **No Evaluation Holdout:** Holdout cross-validation requires at least two distinct customer groups to evaluate predictive accuracy.
- **Verdict:** **NOT_ELIGIBLE**.

---

## 6. Readiness and Safety-Gate Results

Both the `CustomerDataReadinessAssessor` and the centralized `CadenceSafetyGate` were executed against the live staging database session.

### 6.1 Readiness Assessor Output

```json
{
  "readiness_verdict": "NOT_READY",
  "blockers": [
    "Eligible repeat buyer population (1) is below minimum pilot threshold (30)."
  ],
  "cautions": [
    "Authoritative ingestion watermark is absent. Follow-up completeness is unverified and relies on database max timestamp.",
    "1 customer(s) have recorded acquisition dates occurring after their first observed transaction.",
    "High average ingestion latency (187.1 days); evaluation buffer must be enlarged accordingly."
  ]
}
```

### 6.2 Cadence Safety Gate Output

```json
{
  "eligibility_status": "diagnostic_only",
  "is_actionable": false,
  "reason_code": "MISSING_WATERMARK",
  "explanation": "No authoritative ingestion watermark is registered for business 'Apex Specialty Commerce 64ea641d'. Transaction completeness cannot be certified. MAX(transaction_date) will not be substituted as an authoritative completeness boundary.",
  "repeat_buyers_count": 1,
  "min_required_repeat_buyers": 30,
  "seasonal_context": "unknown_seasonal_context",
  "has_seasonal_caution": true,
  "non_actionable_notice": "NON-ACTIONABLE DIAGNOSTIC TELEMETRY: Ingestion completeness is uncertified for this tenant. Cadence metrics are exploratory diagnostics only and must NOT be used for customer outreach, churn alerting, or account intervention."
}
```

### 6.3 Action Gate Automation Enforcement

The `CadenceActionGate` was verified against potential automated intervention attempts:
- **Automated Customer Outreach:**
  - `is_allowed`: `false`
  - `status`: `blocked_automation_prohibited`
  - `reason`: *"Automated customer interventions (emails, notifications, discounts, or account termination) triggered by customer cadence risk tiers are strictly prohibited. Explicit human review is mandatory."*
- **Unapproved Discount Intervention:**
  - `is_allowed`: `false`
  - `status`: `blocked_unapproved`
  - `reason`: *"Consequential customer actions require an approved DecisionRecord. No decision_id was supplied."*

---

## 7. Test Commands and Actual Results

### 7.1 Backend Test Execution

The full customer analytics, safety gate, watermark, and synthetic test suites were executed against the codebase:

```bash
python -m pytest \
  backend/tests/test_analytics_cadence_safety_gates.py \
  backend/tests/test_analytics_watermark.py \
  backend/tests/test_analytics_cadence_recalibration.py \
  backend/tests/test_analytics_customer_readiness.py \
  backend/tests/test_analytics_customer_cadence.py \
  backend/tests/test_data_synthetic_cadence.py \
  backend/tests/test_tenant_readiness_mismatch.py
```

**Results:**
- **Suite 1 (Cadence & Safety Gates):** 66 passed in 7.11s
- **Suite 2 (Synthetic Data & Readiness Contract):** 16 passed in 5.27s
- **Total:** **82 passed, 0 failed, 1 warning** (LangGraph deprecation notice)

### 7.2 Frontend Typecheck and Build

The frontend application was compiled and validated:

```bash
cd frontend
npx tsc --noEmit
npm run build
```

**Results:**
- `tsc --noEmit`: 0 type errors.
- `vite v5.4.21 building for production...`:
  - `dist/index.html`: 1.61 kB
  - `dist/assets/index-BJFC9Zn9.css`: 80.16 kB
  - `dist/assets/index-ByifA-9f.js`: 518.62 kB
  - `dist/assets/charts-oQPpb_Hb.js`: 525.03 kB
  - `✓ built in 19.87s`

### 7.3 Data Preservation and Non-Regression Verification

Following all test executions and audit scripts, the staging database state was re-verified:
- **Alembic Revision:** `017_phase1f2_authoritative_ingestion_watermark`
- **Sequences:** `customers_id_seq` (1119/1119, drift 0), `sales_id_seq` (4662/4662, drift 0), `sale_items_id_seq` (14706/14706, drift 0), `products_id_seq` (188/188, drift 0).
- **Row Counts:** Apex baseline intact (1,000 customers, 3,500 sales, 11,221 sale items).
- **Ephemeral Records:** Zero leftover rows or test artifacts.

---

## 8. Governance Recommendation: NO-GO

### 8.1 Recommendation Summary

| Gate Criterion | Required Policy | Observed Reality | Gate Verdict |
| :--- | :--- | :--- | :---: |
| **Authoritative Watermark** | Mandatory certified boundary | Absent (0 active watermarks) | **BLOCKED** |
| **Minimum Repeat Buyers** | $\ge 30$ distinct repeat buyers | 1 repeat buyer | **BLOCKED** |
| **Seasonal Context** | Known or disclosed | `unknown_seasonal_context` (banner active) | **CONDITIONAL** |
| **Actionable Decisioning** | Prohibited unless certified | Fails closed to `diagnostic_only` | **PASSED (SAFETY)** |
| **Human-in-the-Loop** | Mandatory approval record | Automated actions hard-blocked | **PASSED (SAFETY)** |
| **Final Recommendation** | All criteria must pass | Two fatal blockers | **NO-GO** |

### 8.2 Technical Requirements for Future Pilot Reconsideration

Before any customer cadence pilot can be authorized in a future phase, the following two prerequisites must be delivered:
1. **Authoritative Connector Onboarding:**
   - Deploy an active e-commerce connector (e.g., Shopify, Stripe, or Square API) with verified webhook reception or CDC replication.
   - Establish an automated source reconciliation service that certifies batch boundaries with cryptographically verifiable complete-through timestamps.
2. **Multi-Customer Merchant Dataset:**
   - Ingest a merchant dataset possessing at least 30 active repeat buyers with verified multi-order histories distributed across distinct transaction dates.
   - Ensure transaction foreign keys are correctly distributed across the customer population rather than aggregated under a single customer record.

