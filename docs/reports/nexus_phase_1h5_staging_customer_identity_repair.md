# NEXUS Phase 1H.5 — Controlled Staging Customer Identity Repair Report

**Date:** 2026-10-29  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Staging Database:** `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Target Tenant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`)  
**Execution Status:** **COMPLETED (100% SUCCESS — TRANSACTION COMMITTED)**  
**Safety Verdict:** **DIAGNOSTIC-ONLY (SAFETY GATES ENFORCED — PILOT CERTIFICATION BLOCKED)**  
**Author:** Antigravity (Advanced Agentic Coding)

---

## 1. Executive Summary

Phase 1H.5 successfully executed a controlled, authorized repair drill to restore the authentic, multi-customer foreign-key mapping for **Apex Specialty Commerce** (`ab044b1a-835a-4a38-bf45-62fe38624151`) in `nexus_staging_db`.

In Phase 1H.4, an identity-resolution audit confirmed that all 3,500 staging sales were associated with a single customer (`customer_id = 6`, `customer_code = 'P33_050CF5_1'`) due to a legacy defect in [`backend/app/services/data_gateway_service.py`](file:///C:/Users/rizvi/nexus/backend/app/services/data_gateway_service.py) during initial staging seeding on October 24, 2026 (`cust = select(Customer).first()`).

Following formal Stage 3 human authorization, Stage 4 (atomic transactional mutation) and Stage 5 (independent post-repair verification) were executed.

### Key Outcomes:
1. **Atomic Scoped Repair Committed:** Exactly **3,495** sales records had `customer_id` updated to their verified ground-truth customer; the **5** sales legitimately owned by customer 6 were preserved unchanged.
2. **Authentic Multi-Customer Distribution Restored:** The tenant sales now reference **974 distinct customers**, with **862 repeat buyers** ($\ge 2$ orders on distinct dates), exactly matching ground-truth dataset [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv).
3. **Referential & Baseline Invariants Preserved:** Total sales (3,500), total customers (1,000), total sale items (11,221), and Alembic schema revision (`017`) remain 100% intact. Zero cross-tenant customer leaks occurred. Sequence drift across all 17 public sequences remains at **0**.
4. **Safety Gates Enforced (No Automated Outreach or Premature Certification):**
   - [`CustomerDataReadinessAssessor`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/readiness.py) upgraded tenant status to `READY_WITH_CAUTIONS` (data quality blockers: 0; unlinked customer sales: 0).
   - [`CadenceSafetyGate`](file:///C:/Users/rizvi/nexus/backend/app/analytics/customer/safety.py) evaluated the tenant as `eligibility_status = "diagnostic_only"` and `is_actionable = false` due to `reason_code = "MISSING_WATERMARK"`.
   - **Zero authoritative watermarks were registered, invented, or manufactured in this phase.**

---

## 2. Root Cause and Verified Mapping Methodology

### 2.1 The Historical Seeding Defect
During Phase 33 business acceptance seeding on October 24, 2026 at 15:34:18 UTC, `DataGatewayService.py` did not resolve incoming CSV customer identifiers to database IDs. Instead, it executed:
```python
cust = db.execute(select(Customer).where(Customer.business_id == business_id)).scalars().first()
sale = Sale(..., customer_id=cust.id if cust else None, ...)
```
Because `cust.id == 6` was the first customer record inserted for Apex, all 3,500 sales were persisted with `customer_id = 6`. While commit `9010cfe` (Phase 1C) fixed the code on October 28, Alembic migration 016 only altered constraints on the `customers` table and never backfilled the `sales` table.

### 2.2 Deterministic Join Key Alignment
The ground-truth file [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) and staging database contain an immutable 1:1 join path:
1. In staging `sales`: `transaction_number` is formatted as `'P33_050CF5_' + raw_order_number` (e.g., `P33_050CF5_TXN-202604-000001`).
2. In [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv): `TXN-202604-000001` maps to `customer_id = 407`.
3. In staging `customers`: `customer_code` is formatted as `'P33_050CF5_' + str(raw_customer_id)` (e.g., `P33_050CF5_407`).
4. Staging `customers` table contains all 1,000 customer codes (`P33_050CF5_1` to `P33_050CF5_1000`).

Reconciliation of all 3,500 sales achieved **100.0% coverage** with zero missing keys, zero duplicate orders, zero amount mismatches, and zero status mismatches.

---

## 3. Pre-Repair Backup and Independent Recovery Drill

### 3.1 Pre-Repair Backup Manifest (Stage 2)
- **Host Backup File:** `C:\Users\rizvi\nexus_staging_backups\nexus_staging_pre_1h5_customer_repair_20261029_173345.dump`
- **Format:** PostgreSQL Custom Format (`pg_dump -Fc -b -v`)
- **File Size:** `632,816 bytes`
- **SHA-256 Checksum:** `D7F2838897C907FC39ECF852E14C13472E0D7AF6663D54A769526F33193F3C8E`
- **TOC Verification:** `pg_restore -l` verified 325 database objects in archive.

### 3.2 Disposable Database Restore Drill
1. Created empty disposable database `nexus_restore_verify_1h5_test_db` on staging instance `127.0.0.1:5433`.
2. Restored backup archive into disposable database via `pg_restore -U nexus_staging_user -d nexus_restore_verify_1h5_test_db`.
3. Verified restored contents:
   - Alembic Revision: `017_phase1f2_authoritative_ingestion_watermark`
   - Customers: Exactly 1,000
   - Sales: Exactly 3,500 (100% mapped to customer 6)
   - Sale Items: Exactly 11,221
4. Cleanly dropped disposable database `nexus_restore_verify_1h5_test_db`.
5. Cleanly removed container temporary file `/tmp/nexus_staging_pre_1h5_customer_repair_20261029_173345.dump`.
6. **Recovery Status:** **CERTIFIED 100% RECOVERABLE**.

### 3.3 Mandatory Pre-Mutation Hash Revalidation (Stage 4)
Immediately prior to starting the Stage 4 transaction, the backup file on disk was re-read and its SHA-256 recomputed:
- Recomputed SHA-256: `D7F2838897C907FC39ECF852E14C13472E0D7AF6663D54A769526F33193F3C8E`
- Status: **VERIFIED IDENTICAL**.

---

## 4. Stage 4 — Atomic Transactional Repair Execution

### 4.1 Transaction Strategy
The repair was executed inside a single atomic database transaction using a temporary staging table:

```sql
BEGIN;

-- 1. Create temporary staging table
CREATE TEMP TABLE temp_sales_repair_map (
    sale_id BIGINT PRIMARY KEY,
    target_customer_id INTEGER NOT NULL
) ON COMMIT DROP;

-- 2. Populate 3,495 rows where current customer_id != target_customer_id
-- (Loaded via parameterized executemany batch)

-- 3. Scoped Atomic Update
UPDATE sales s
SET customer_id = m.target_customer_id
FROM temp_sales_repair_map m
WHERE s.id = m.sale_id
  AND s.business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'
  AND s.customer_id != m.target_customer_id;

-- 4. Evaluate Intra-Transaction Assertions before commit
-- (If any assertion fails, ROLLBACK; otherwise COMMIT)
COMMIT;
```

### 4.2 Intra-Transaction Assertion Audit Results

| Assertion | Evaluated Condition | Observed Value | Verdict |
| :--- | :--- | :---: | :---: |
| **Row Count Changed** | Exactly 3,495 rows updated | **3,495** | PASS |
| **Apex Sales Invariant** | Total sales for tenant == 3,500 | **3,500** | PASS |
| **Preserved 5 Rows** | 5 already-correct rows remain customer_id = 6 | **5 rows (id=6)** | PASS |
| **Tenant Isolation** | Foreign customer links or unlinked sales | **0** | PASS |
| **Distinct Target Customers** | `COUNT(DISTINCT customer_id)` in sales | **974** | PASS |
| **Sale Items Invariant** | Total items for tenant == 11,221 | **11,221** | PASS |
| **Other Tenants Protected** | Sales count for all other tenants (pre vs post) | **1,162 vs 1,162** | PASS |
| **Sequence Drift** | Drift across all sequences (`MAX(id) - last_value`) | **0** | PASS |

All 8 assertions passed. The transaction committed cleanly at 2026-10-29 17:37:25 UTC.

---

## 5. Stage 5 — Independent Post-Repair Verification

### 5.1 Before vs After Database State

```
+------------------------------------+--------------------+--------------------+
| Distribution Metric                | Pre-Repair Staging | Post-Repair Staging|
+------------------------------------+--------------------+--------------------+
| Total Apex Sales Records           | 3,500              | 3,500              |
| Total Apex Customer Records        | 1,000              | 1,000              |
| Distinct Customers Referenced      | 1 (customer_id 6)  | 974                |
| Repeat Buyers (>= 2 Orders)        | 1 (customer_id 6)  | 862                |
| Repeat Buyers on Distinct Dates    | 1 (customer_id 6)  | 862                |
| One-Time Buyers (1 Order)          | 0                  | 112                |
| Customers with 0 Orders            | 999                | 26                 |
| Maximum Orders for One Customer    | 3,500 (100.0%)     | 11 (0.31%)         |
| Minimum Orders for Active Customer | 3,500              | 1                  |
| Cross-Tenant Customer References   | 0                  | 0                  |
| Total Sale Items (Referential)     | 11,221             | 11,221             |
| Orphaned Sale Items                | 0                  | 0                  |
+------------------------------------+--------------------+--------------------+
```

### 5.2 Order Frequency Distribution (Persisted Staging Verification)
Audited directly against `sales` table in `nexus_staging_db`:
- Customers with **1 order:** 112 customers
- Customers with **2 orders:** 182 customers
- Customers with **3 orders:** 209 customers
- Customers with **4 orders:** 196 customers
- Customers with **5 orders:** 140 customers
- Customers with **6 orders:** 73 customers
- Customers with **7 orders:** 39 customers
- Customers with **8 orders:** 13 customers
- Customers with **9 orders:** 3 customers
- Customers with **10 orders:** 6 customers
- Customers with **11 orders:** 1 customer
- **Total Active Buyers:** **974 distinct customers**

### 5.3 Sequence Integrity Verification Post-Repair
Audited all 17 public sequences in `nexus_staging_db`:

| Sequence Name | `last_value` | Table `MAX(id)` | Drift | Status |
| :--- | :---: | :---: | :---: | :---: |
| `customers_id_seq` | 1,119 | 1,119 | **0** | Synchronized |
| `sales_id_seq` | 4,662 | 4,662 | **0** | Synchronized |
| `sale_items_id_seq` | 14,706 | 14,706 | **0** | Synchronized |
| `products_id_seq` | 188 | 188 | **0** | Synchronized |
| `expenses_id_seq` | 106 | 106 | **0** | Synchronized |
| `inventory_id_seq` | 150 | 150 | **0** | Synchronized |

Zero sequence drift detected.

---

## 6. Regression Test Suite Verification

Four core test suites were executed against the updated codebase and database contracts:

```powershell
$env:DEBUG = 'false'; pytest backend/tests/test_data_gateway_customer_resolution.py \
                             backend/tests/test_tenant_scoped_customer_identity.py \
                             backend/tests/test_analytics_cadence_safety_gates.py \
                             backend/tests/test_analytics_watermark.py -v
```

### Results Summary:
- [`backend/tests/test_data_gateway_customer_resolution.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_data_gateway_customer_resolution.py): **12 passed** (including Phase 1H.4 Scenario 12 anti-collapse regression test).
- [`backend/tests/test_tenant_scoped_customer_identity.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_tenant_scoped_customer_identity.py): **17 passed**.
- [`backend/tests/test_analytics_cadence_safety_gates.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_cadence_safety_gates.py): **16 passed**.
- [`backend/tests/test_analytics_watermark.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_analytics_watermark.py): **18 passed**.
- **Total:** **63 passed in 6.20s** (Zero failures).

---

## 7. Customer Readiness and Safety-Gate Re-Assessment

Following the database repair, the official NEXUS analytics safety pipeline was evaluated against tenant Apex Specialty Commerce (`ab044b1a-835a-4a38-bf45-62fe38624151`) on `nexus_staging_db`:

### 7.1 CustomerDataReadinessAssessor Outcome
- **Readiness Verdict:** `READY_WITH_CAUTIONS` (Upgraded from `NOT_READY`).
- **Data Quality Blockers:** **0**
  - Unresolvable customer sales: **0**
  - Ambiguous order groupings: **0**
  - Missing customer IDs: **0**
  - Orphaned sale items: **0**
- **Customer Population Recognized:**
  - Registered Customers: 1,000
  - Customers with Eligible Purchases: 966
  - Eligible Repeat Buyers: **834**
  - One-Time Buyers: 132
  - Zero-Purchase Customers: 34
- **Cautions Reported:**
  1. *"Authoritative ingestion watermark is absent. Follow-up completeness is unverified and relies on database max timestamp."*
  2. *"High average ingestion latency (187.1 days); evaluation buffer must be enlarged accordingly."*

### 7.2 CadenceSafetyGate Outcome
- **Eligibility Status:** `diagnostic_only`
- **Is Actionable:** `False`
- **Reason Code:** `MISSING_WATERMARK`
- **Explanation:** *"No authoritative ingestion watermark is registered for business 'Apex Specialty Commerce 64ea641d'. Transaction completeness cannot be certified. MAX(transaction_date) will not be substituted as an authoritative completeness boundary."*
- **Non-Actionable Notice:** *"NON-ACTIONABLE DIAGNOSTIC TELEMETRY: Ingestion completeness is uncertified for this tenant. Cadence metrics are exploratory diagnostics only and must NOT be used for customer outreach, churn alerting, or account intervention."*
- **Observed Repeat Buyers at Cutoff:** **834** (Threshold $\ge 30$ satisfied).
- **Seasonal Disclosure:** Retail Seasonality Advisory attached (`has_seasonal_caution = True`).
- **Automated Actions Allowed:** `False` (Blocked).

---

## 8. Deviations and Unresolved Issues

- **Deviations:** None. All mandatory preflight checks, backup revalidations, intra-transaction assertions, and post-repair evaluations executed without error.
- **Watermark Invariant:** In strict accordance with the audit contract, **no authoritative watermark was manufactured, registered, or backfilled** during this repair drill.
- **Machine-Readable Artifacts:**
  - Dry-run mapping: [`scratch/phase1h5_dryrun_mapping.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h5_dryrun_mapping.json)
  - Dry-run summary: [`scratch/phase1h5_dryrun_summary.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h5_dryrun_summary.json)
  - Backup manifest: [`scratch/phase1h5_stage2_backup_manifest.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h5_stage2_backup_manifest.json)
  - Post-repair results: [`scratch/phase1h5_post_repair_results.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h5_post_repair_results.json)
  - Readiness & safety assessment: [`scratch/phase1h5_readiness_assessment.json`](file:///C:/Users/rizvi/nexus/scratch/phase1h5_readiness_assessment.json)
  *(All scratch artifacts contain zero credentials, passwords, or secrets).*

---

## 9. Conclusion and Final Verdict

**Verdict: STAGING REPAIR COMPLETE & CERTIFIED**

The staging customer foreign-key mapping for **Apex Specialty Commerce** has been successfully repaired and verified against ground truth. The historical defect that collapsed 3,500 sales to a single customer is permanently eliminated.

Tenant Apex Specialty Commerce now possesses an authentic, multi-customer cohort of **974 buyers** and **862 repeat buyers**. Per NEXUS safety gates, the tenant remains correctly restricted to **diagnostic-only telemetry** until an authoritative source completeness watermark is formally established in a future phase.
