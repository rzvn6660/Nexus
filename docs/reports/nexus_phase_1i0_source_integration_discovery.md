# NEXUS Phase 1I.0 — Source Integration Discovery and Pilot Readiness Plan

**Date:** 2026-10-29  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Staging Database:** `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Target Tenant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`)  
**Source Identification Status:** **`SOURCE_UNVERIFIED`**  
**Data Quality Readiness:** **`READY`**  
**Pilot Eligibility Decision:** **`NO-GO (BLOCKED_BY_WATERMARK)`**  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1I.0 conducted a comprehensive, read-only architectural and database audit to discover the upstream operational source for **Apex Specialty Commerce** (`ab044b1a-835a-4a38-bf45-62fe38624151`) and formulate a defensible, evidence-backed roadmap toward controlled pilot readiness.

### Key Discoveries & Strategic Verdicts:
1. **Upstream Source Verdict: `SOURCE_UNVERIFIED`:**
   Inspection of database metadata, upload jobs, storage keys, and code references confirms that the sales dataset in `nexus_staging_db` originated as an ad-hoc test fixture uploaded during automated business acceptance testing ([`backend/tests/test_e2e_business_acceptance_phase33.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_e2e_business_acceptance_phase33.py)). There is **no live external POS, ERP, Shopify, Square, or database connection** associated with this tenant.
2. **Rejection of Timestamp Proxies:**
   In compliance with NEXUS safety policies, observational metrics (`MAX(transaction_date)` = `2026-09-24`), upload timestamps (`2026-10-24 15:34:18 UTC`), and job completion timestamps (`2026-10-24 15:34:21 UTC`) were explicitly rejected as completeness boundaries.
3. **Data Quality Readiness vs. Pilot Eligibility:**
   - **Data Quality Readiness is `READY`:** Following the Phase 1H.5 customer foreign-key repair, database referential integrity is 100% sound ($3,500/3,500$ sales correctly joined to valid customers, zero orphan records, sequence drift = 0, $834$ eligible repeat buyers).
   - **Pilot Eligibility is `NO-GO`:** Downstream cadence risk tiers remain locked to `diagnostic_only` by [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py) due to `MISSING_WATERMARK`.
4. **Ranked Path Forward:**
   Among the three evaluated source integration architectures, **Option 1 (Signed Accounting Period-Close Attestation with Batch Manifest)** is identified as the most feasible, secure, and defensible path for onboarding authoritative completeness for Apex Specialty Commerce without introducing external network dependencies.

---

## 2. Workstream A — Source Discovery & Upstream Identity

### 2.1 Database & Ingestion Job Audit
An inspection of `nexus_staging_db` on `127.0.0.1:5433` revealed the exact provenance of the tenant and its data:

- **Tenant Record (`businesses`):**
  - `id`: `ab044b1a-835a-4a38-bf45-62fe38624151`
  - `name`: `Apex Specialty Commerce 64ea641d`
  - `organization_id`: `aec87a60-eaba-456c-9b65-fb1489c3b8fb`
  - `industry`: `Retail & Distribution`, `business_type`: `B2C`, `currency`: `USD`
  - `created_at`: `2026-10-24 15:34:18.417533+00:00`
- **Uploaded Datasets (`uploaded_datasets`):**
  Exactly 6 CSV datasets were uploaded in parallel via HTTP POST to `/api/v1/gateway/upload` on `2026-10-24 15:34:18 UTC`:
  1. `products.csv` (150 rows, SHA-256: `051065d4...`)
  2. `customers.csv` (1,000 rows, SHA-256: `91035986...`)
  3. `inventory.csv` (150 rows, SHA-256: `985a52d4...`)
  4. `expenses.csv` (106 rows, SHA-256: `ddeeee3f...`)
  5. `sales.csv` (3,500 rows, SHA-256: `e5ac67cf...`)
  6. `sale_items.csv` (11,221 rows, SHA-256: `0e3f4ae6...`)
- **Ingestion Jobs (`ingestion_jobs`):**
  6 jobs executed sequentially between `15:34:18` and `15:34:24` on `2026-10-24`. All completed with `status = COMPLETED` and zero recorded errors.

### 2.2 Transaction Key Structure & Codebase Attribution
Every transaction number in `sales` adheres to a distinct pattern:
$$\text{transaction\_number} = \texttt{"P33\_050CF5\_TXN-YYYYMM-NNNNNN"}$$
Tracing this pattern directly leads to [`backend/tests/test_e2e_business_acceptance_phase33.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_e2e_business_acceptance_phase33.py#L210-L325), where the automated acceptance test generated the prefix `P33_050CF5_` to isolate the benchmark dataset from [`data/sample/`](file:///C:/Users/rizvi/nexus/data/sample/) during end-to-end HTTP testing.

### 2.3 Supported Codebase Connectors
A code audit of `backend/app/data/connectors/` confirmed that NEXUS currently implements two native connector classes:
1. [`CSVConnector`](file:///C:/Users/rizvi/nexus/backend/app/data/connectors/csv_connector.py): Reads delimited tabular streams from files, memory, or S3-compatible storage.
2. [`SQLConnector`](file:///C:/Users/rizvi/nexus/backend/app/data/connectors/sql_connector.py): Connects to external relational databases (PostgreSQL, MySQL, SQLite) to stream query results via SQLAlchemy.

There are **no active external connectors configured** in `nexus_staging_db` for Apex Specialty Commerce.

### 2.4 Rejection of Timestamp Proxies
| Potential Proxy | Value in Staging | Authoritative? | Rejection Reason |
| :--- | :---: | :---: | :--- |
| **`MAX(transaction_date)`** | `2026-09-24` | **NO** | Merely the observational boundary of the current batch. Does not guarantee that earlier late-arriving sales will not emerge or that all registers settled. |
| **CSV Upload Timestamp** | `2026-10-24 15:34:18 UTC` | **NO** | Network transport artifact reflecting when the client initiated HTTP transfer. |
| **Ingestion Completion Time** | `2026-10-24 15:34:21 UTC` | **NO** | Worker execution timestamp reflecting database commit, not source completeness. |

**Verdict: `SOURCE_UNVERIFIED`** — The staging dataset represents an uncertified flat-file upload without an upstream operational system or cryptographic export manifest.

---

## 3. Workstream B — Integration Options Comparison

To establish an authoritative completeness boundary for customer cadence pilot eligibility, three technical architectures were evaluated:

```
+----------------------------------------------------------------------------------------------------+
|                                    NEXUS Ingestion Gateway                                        |
+----------------------------------------------------------------------------------------------------+
         |                                         |                                        |
   [Option 1: Rank 1]                       [Option 2: Rank 2]                       [Option 3: Rank 3]
Signed Period-Close Manifest               Relational SQL Connector                 Change Data Capture (CDC)
  - Provenance: accounting_period_close      - Provenance: pos_daily_sync              - Provenance: cdc_stream
  - Signed SHA-256 + Row/Sum Manifest        - Read Replica / Audit Log Table          - Kafka / Debezium / Webhook
  - Self-contained; High Feasibility         - Medium Infra; Polling Required          - High Complexity; Streaming Lag
```

### Detailed Comparative Analysis:

| Architecture Dimension | Option 1: Signed Accounting Period-Close Manifest (Rank 1) | Option 2: Relational SQL Connector via Read Replica (Rank 2) | Option 3: Change Data Capture (CDC) / Streaming API (Rank 3) |
| :--- | :--- | :--- | :--- |
| **Provenance Type** | `accounting_period_close` or `batch_file` | `pos_daily_sync` | `cdc_stream` |
| **Feasibility in Staging** | **HIGH (Native)** | **MEDIUM** | **LOW** |
| **Implementation Scope** | **Low:** Extends existing Data Gateway upload endpoint with manifest payload. | **Medium:** Requires periodic polling worker and external SQL query engine. | **High:** Requires message broker, consumer daemon, and dead-letter queues. |
| **Required Permissions** | Tenant Finance Administrator or Business Owner (`admin` / `owner` role). | Database credentials with `SELECT` privileges on transactional replica tables. | API Key / Webhook Secret with HMAC verification. |
| **Source Evidence** | Signed JSON manifest: `period_end`, SHA-256 hash, expected row count, expected total revenue sum, certifying user ID. | Source settlement ledger table (`store_settlements`, `register_closings`) showing all stores closed for date $D$. | Monotonic log sequence numbers (LSN) or Kafka partition offsets with zero consumer lag. |
| **Completeness Semantics** | Ingestion creates `provisional` watermark. Promoted to `verified` only after row count and total sum match manifest 100%. | Watermark advances to minimum settled register timestamp across all store locations. | Continuous watermark computed as $\min(\text{partition\_offsets})$. |
| **Backfill / Late-Arrival Handling** | Any new record where $\text{transaction\_date} \le \text{certified\_boundary}$ triggers [`detect_backfill_and_handle`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L653), invalidating active watermark. | Late-arriving historical corrections in the source table invalidate the active watermark on the next poll cycle. | Out-of-order stream events or backfilled Kafka messages trigger automatic invalidation. |
| **Operational Ownership** | Business Owner & Finance Operations. | Data Engineering & Database Administrators. | Platform Engineering & DevOps. |
| **External Dependencies** | **None:** Fully self-contained within NEXUS. | Source database replica connection, network egress, credential rotation. | Kafka/Redpanda cluster, Debezium, webhook ingress URL. |

### Strategic Recommendation:
**Option 1 (Signed Accounting Period-Close Manifest)** is recommended for Apex Specialty Commerce. It introduces zero external network surface, enforces strict financial reconciliation (row counts + total transaction value), and integrates directly into the existing [`WatermarkService`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py) without requiring mock streaming infrastructure.

---

## 4. Required Source-Completeness Contract

To satisfy NEXUS safety gates, any onboarding implementation must enforce the following cryptographic and operational schema:

### 4.1 Ingestion Manifest Specification
```json
{
  "$schema": "https://nexus.local/schemas/v1/source_completeness_manifest.json",
  "business_id": "ab044b1a-835a-4a38-bf45-62fe38624151",
  "batch_id": "APEX-CLOSE-2026Q2-001",
  "provenance_type": "accounting_period_close",
  "period_start": "2026-01-01T00:00:00Z",
  "complete_through_dt": "2026-06-30T23:59:59Z",
  "file_hash_sha256": "e5ac67cf036dede23769e57d1e1fb12a0d9027ec3f84d7b48ed420673b857f57",
  "reconciliation_assertions": {
    "expected_sales_row_count": 3500,
    "expected_gross_total_amount": 1428590.25,
    "eligible_status_allowlist": ["completed", "shipped"]
  },
  "certification": {
    "certified_by_user_id": "usr-finance-admin-001",
    "attestation_statement": "I hereby certify that all retail transactions through 2026-06-30T23:59:59Z have been posted and reconciled."
  }
}
```

### 4.2 Lifecycle Transition Contract
1. **Stage 1 (Provisional Ingestion):** Uploading dataset with manifest registers a `provisional` watermark.
2. **Stage 2 (Reconciliation Audit):** Ingestion worker validates:
   - File SHA-256 matches manifest hash.
   - Database inserted rows equal `expected_sales_row_count`.
   - Sum of `sales.total_amount` matches `expected_gross_total_amount`.
   - Customer and product foreign keys resolve with zero unlinked records.
3. **Stage 3 (Promotion to Verified):** Upon successful reconciliation, [`WatermarkService.promote_provisional_watermark`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L295-L356) transitions the record to `verified`.
4. **Stage 4 (Backfill Invalidation Guard):** If any subsequent sale record is ingested with `transaction_date <= complete_through_dt`, [`detect_backfill_and_handle`](file:///C:/Users/rizvi/nexus/backend/app/services/watermark_service.py#L653-L709) invalidates the watermark immediately.

---

## 5. Workstream C — Pilot Readiness Criteria & Go/No-Go Decision

NEXUS enforces a strict conceptual separation between **Data-Quality Readiness** and **Pilot Eligibility**:

### 5.1 Data-Quality Readiness Evaluation (FOUNDATION)
Assessed via [`CustomerDataReadinessAssessor`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/readiness.py):
- **Tenant Scoping:** Strictly isolated to `business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'`.
- **Customer Integrity:** 0 unlinked sales (`customer_id IS NOT NULL`), 0 orphan records.
- **Repeat Buyer Dynamics:** 834 eligible repeat buyers, 132 one-time buyers, 34 zero-purchase customers ($834 + 132 + 34 = 1,000$).
- **Sequence Drift:** 0 drift across all 18 PostgreSQL sequences.
- **Readiness Verdict:** **`READY`** (Structural prerequisite satisfied).

### 5.2 Pilot Eligibility Gates Evaluation (OPERATIONAL GATING)
Assessed via [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py):

| Gate # | Safety Gate Name | Mandatory Criterion | Current Apex State | Pass / Fail Status |
| :---: | :--- | :--- | :---: | :---: |
| **Gate 1** | **Verified Watermark** | Active, verified watermark in `tenant_ingestion_watermarks`. | None registered (0 active). | <span style="color:red">**FAIL (MISSING_WATERMARK)**</span> |
| **Gate 2** | **Watermark Freshness** | Watermark boundary age $\le 90$ days. | N/A (Missing). | <span style="color:red">**FAIL (Staleness Unverified)**</span> |
| **Gate 3** | **Cohort Adequacy** | Eligible repeat buyers $\ge 30$ at cutoff date. | 834 repeat buyers. | <span style="color:green">**PASS (834 $\ge$ 30)**</span> |
| **Gate 4** | **Temporal Boundary** | Analysis cutoff $as\_of \le complete\_through\_dt$. | Cannot evaluate without boundary. | <span style="color:red">**FAIL (Cutoff Unbounded)**</span> |
| **Gate 5** | **In-Flight Jobs** | 0 pending, processing, or failed ingestion jobs. | 0 active jobs. | <span style="color:green">**PASS (0 jobs)**</span> |
| **Gate 6** | **Seasonal Caution** | Mandatory retail seasonality disclosure active. | Active banner displayed. | <span style="color:green">**PASS (Banner Active)**</span> |
| **Gate 7** | **Human-Review Policy** | Consequential actions fail closed against automation. | Enforced by `CadenceActionGate`. | <span style="color:green">**PASS (Automation Prohibited)**</span> |

### 5.3 Formal Pilot Decision: **NO-GO**
**Reason Code:** `MISSING_WATERMARK`  
**Operational Status:** Apex Specialty Commerce remains restricted to **`diagnostic_only`**. No customer outreach, promotional incentives, or churn interventions may be authorized.

---

## 6. Proposed Implementation Roadmap

To graduate Apex Specialty Commerce from `diagnostic_only` to an authorized controlled pilot, the following execution phases are recommended:

```mermaid
flowchart TD
    P1I0["Phase 1I.0: Discovery & Planning\n(Completed: SOURCE_UNVERIFIED)"] --> P1I1["Phase 1I.1: Signed Period-Close Manifest Endpoint\n(Ingestion Schema + Reconciliation Engine)"]
    P1I1 --> P1I2["Phase 1I.2: Staging Period-Close Certification\n(Provisional -> Verified Promotion Rehearsal)"]
    P1I2 --> P1I3["Phase 1I.3: Controlled Pilot Authorization Gate\n(Human-Review Pilot for 834 Cohort)"]
```

1. **Phase 1I.1 — Signed Period-Close Manifest Engine:**
   Implement endpoint `/api/v1/gateway/upload-manifest` accepting structured period-close metadata and certifying administrative signatures.
2. **Phase 1I.2 — Staging Period-Close Certification Rehearsal:**
   Rehearse signing a period-close attestation for the staging dataset (e.g. certified complete through `2026-06-30T23:59:59Z`), executing automated reconciliation, and promoting to `verified`.
3. **Phase 1I.3 — Controlled Pilot Authorization:**
   Evaluate Gate 1–7 with the verified watermark. If all criteria pass, authorize a strictly human-reviewed cadence pilot for the 834 eligible repeat buyers, maintaining full prohibition on automated interventions.

---

## 7. Evidence Artifact Summary

All evidence artifacts generated during Phase 1I.0 have been saved without sensitive secrets:
- Complete discovery JSON: [`scratch/phase1i0_source_discovery_raw.json`](file:///C:/Users/rizvi/nexus/scratch/phase1i0_source_discovery_raw.json)
- Synthesized discovery & pilot criteria evidence: [`scratch/phase1i0_source_integration_evidence.json`](file:///C:/Users/rizvi/nexus/scratch/phase1i0_source_integration_evidence.json)
- Discovery execution scripts: [`scratch/phase1i0_discovery.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i0_discovery.py) and [`scratch/phase1i0_generate_evidence.py`](file:///C:/Users/rizvi/nexus/scratch/phase1i0_generate_evidence.py)

**Phase 1I.0 Status:** Discovery and planning complete. Zero watermarks registered; zero data modified; pilot authorization remains strictly denied.

