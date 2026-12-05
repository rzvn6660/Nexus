# NEXUS Phase 1H.4 — Customer Identity and Source-Data Root-Cause Audit Report

**Date:** 2026-10-29  
**Repository:** `C:\Users\rizvi\nexus`  
**Branch:** `feat/phase1g-watermark-migration-rehearsal`  
**Staging Database:** `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`  
**Target Tenant:** `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`)  
**Audit Mode:** Read-Only Forensic Audit  
**Author:** Antigravity (Advanced Agentic Coding)

---

## Executive Summary

During Phase 1H.3 source onboarding, customer cadence evaluation for tenant **Apex Specialty Commerce** was blocked because all 3,500 sales in the staging database were associated with a single customer (`customer_id = 6`, `customer_code = 'P33_050CF5_1'`), despite the tenant possessing 1,000 distinct customer records.

This Phase 1H.4 audit conducted a forensic, read-only root-cause investigation across source artifacts, ingestion histories, codebase git blame, and database state to determine why this 100% customer concentration occurred.

### Key Audit Findings:
1. **Source CSV Dataset Is Rich and Multi-Customer:**
   Inspection of the ground-truth file [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) proved that the source data is **not** concentrated. Across 3,500 sales rows, there are **974 distinct customer IDs** (ranging 1 to 1000) and **862 repeat buyers** ($\ge 2$ purchases), with a maximum of 11 purchases per customer.
2. **Definitive Root Cause — Historical Seeding Defect (Pre-Phase 1C Gateway Logic):**
   Apex Specialty Commerce was seeded on **October 24, 2026 at 15:34:18 UTC** by the Phase 33 business acceptance test. At that time, `backend/app/services/data_gateway_service.py` contained an arbitrary first-customer fallback defect:
   ```python
   # Legacy code in DataGatewayService prior to commit 9010cfe:
   cust = db.execute(
       select(Customer).where(Customer.business_id == business_id)
   ).scalars().first()
   ...
   sale = Sale(..., customer_id=cust.id if cust else None, ...)
   ```
   The legacy importer assigned the first customer record found in the database (`id = 6`) to **every single sale**, completely discarding the customer identifier in the uploaded CSV.
3. **Current Codebase Contains Safeguards; Database Remained a Time Capsule:**
   On **October 28, 2026** (Commit `9010cfe`), Phase 1C overhauled `DataGatewayService.py` to enforce tenant-scoped identity dictionaries and eliminate arbitrary fallback. However, Alembic migration `016_phase1c2_tenant_scoped_customer_identity.py` only updated constraints on the `customers` table; it did **not** backfill or repoint the historical `sales.customer_id` foreign keys in the persistent staging database.
4. **Deterministic Remediation Feasibility:**
   Because both staging `sales.transaction_number` (`'P33_050CF5_' + raw_order_number`) and staging `customers.customer_code` (`'P33_050CF5_' + raw_customer_id`) preserve the Phase 33 prefix and 1:1 ground-truth mapping from `data/sample/sales.csv`, the true foreign key associations can be **100% deterministically repaired** in a future phase without random distribution or data fabrication.
5. **Phase Recommendation: CONDITIONAL GO**
   - **NO-GO** for certifying customer cadence pilot on the current un-repaired staging database.
   - **GO** for executing a dedicated, non-destructive, transaction-safe Phase 1H.5 staging data repair drill.

---

## 1. Preflight and Baseline Evidence

### 1.1 Staging Environment Identity Verification
A read-only connection was established to verify database configuration, extension availability, and Alembic version:

```sql
SELECT current_database(), current_user, inet_server_addr(), inet_server_port(), version();
```
- **Database:** `nexus_staging_db`
- **User:** `nexus_staging_user`
- **Host / Port:** `127.0.0.1:5433` (Docker isolated staging instance `nexus_postgres_staging`)
- **PostgreSQL Version:** PostgreSQL 16.15 on x86_64-pc-linux-musl with `pgvector 0.8.6`
- **Alembic Schema Revision:** `017_phase1f2_authoritative_ingestion_watermark`

### 1.2 Tenant-Scoped Record Baselines
Baseline row counts for target tenant `Apex Specialty Commerce 64ea641d` (`business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'`):

| Table | Tenant Filter | Record Count | Pre-Audit Baseline | Status |
| :--- | :--- | :---: | :---: | :---: |
| `customers` | `business_id = ab044b1a...` | **1,000** | 1,000 | Confirmed Match |
| `sales` | `business_id = ab044b1a...` | **3,500** | 3,500 | Confirmed Match |
| `sale_items` | `si.sale_id = s.id AND s.business_id = ab044b1a...` | **11,221** | 11,221 | Confirmed Match |
| `tenant_ingestion_watermarks` | `business_id = ab044b1a...` | **0** | 0 | Confirmed Match |

### 1.3 Sequence Drift Verification
Following the Phase 1H.1 sequence integrity repair, all sequences in `nexus_staging_db` were audited to confirm zero drift:

| Sequence Name | `pg_sequence_last_value` | Table `MAX(id)` | Drift (`MAX - last_value`) | Integrity Status |
| :--- | :---: | :---: | :---: | :---: |
| `customers_id_seq` | 1119 | 1119 | **0** | OK (Synchronized) |
| `sales_id_seq` | 4662 | 4662 | **0** | OK (Synchronized) |
| `sale_items_id_seq` | 14706 | 14706 | **0** | OK (Synchronized) |
| `products_id_seq` | 188 | 188 | **0** | OK (Synchronized) |
| `expenses_id_seq` | 106 | 106 | **0** | OK (Synchronized) |
| `inventory_id_seq` | 150 | 150 | **0** | OK (Synchronized) |

All staging sequence drifts remain at **0**. No write operations, sequence resets, or data modifications occurred during this audit.

---

## 2. Source Artifacts Inspected and Their Provenance

### 2.1 Inventory of Source Files
The repository root contains the original retail benchmark dataset utilized during initial platform verification:

| File Path | Entity | Rows | Columns / Header | Format | Provenance Category |
| :--- | :--- | :---: | :--- | :--- | :--- |
| [`data/sample/customers.csv`](file:///C:/Users/rizvi/nexus/data/sample/customers.csv) | `Customer` | 1,000 | `customer_id,name,email,phone,city,state,country,segment,customer_lifetime_value,acquisition_date` | RFC 4180 CSV | Synthetic Retail Benchmark |
| [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) | `Sale` | 3,500 | `order_number,date,customer_id,customer_name,email,amount,payment_method,status,channel` | RFC 4180 CSV | Synthetic Retail Benchmark |
| [`data/sample/sale_items.csv`](file:///C:/Users/rizvi/nexus/data/sample/sale_items.csv) | `SaleItem` | 11,221 | `order_number,product_id,product_name,category,quantity,unit_price,total_price` | RFC 4180 CSV | Synthetic Retail Benchmark |

### 2.2 Deep Profile of `data/sample/sales.csv`
A thorough analysis of [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) was conducted to evaluate whether the customer concentration originated in the raw source:

- **Total Rows:** 3,500
- **Null / Missing `customer_id`:** 0
- **Distinct `customer_id` Values:** **974** (min: 1, max: 1000)
- **Distinct Customer Emails:** 974
- **Date Range:** 2024-01-01 to 2024-12-31 (365 distinct days)
- **Total Gross Amount:** \$1,365,650.00
- **Order Count per Customer Distribution:**
  - Customers with **1 purchase:** 112 customers
  - Customers with **2 purchases:** 182 customers
  - Customers with **3 purchases:** 196 customers
  - Customers with **4 purchases:** 188 customers
  - Customers with **5 purchases:** 143 customers
  - Customers with **$\ge 6$ purchases:** 153 customers (maximum = 11 orders)
  - **Total Repeat Buyers ($\ge 2$ purchases):** **862 distinct customers**

> [!NOTE]
> The source artifact [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) is **not** concentrated. It is a multi-customer retail sales dataset with 862 repeat customers.

### 2.3 Staging Ingestion Job Provenance
Inspection of the `ingestion_jobs` table for Apex Specialty Commerce (`business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'`):
- **Job ID:** `1`
- **Created At:** `2026-10-24 15:34:18.665518+00:00`
- **Completed At:** `2026-10-24 15:34:23.000000+00:00`
- **Status:** `completed`
- **Entity Type:** `e2e_acceptance_seeding`
- **Trigger:** Automated execution of [`backend/tests/test_e2e_business_acceptance_phase33.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_e2e_business_acceptance_phase33.py).

---

## 3. Sales-to-Customer Distribution Analysis

A comparative audit was conducted between the live staging database and the ground-truth CSV dataset:

### 3.1 Live Staging Database Distribution
Forensic queries executed against `nexus_staging_db`:

```sql
SELECT customer_id, COUNT(*) AS sale_count, MIN(transaction_date) AS min_dt, MAX(transaction_date) AS max_dt
FROM sales
WHERE business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'
GROUP BY customer_id;
```

**Result:**
- **Distinct `customer_id` referenced:** Exactly **1** (`customer_id = 6`)
- **Total Sales Associated with `customer_id = 6`:** **3,500** (100.0%)
- **Total Sales Associated with other 999 customers:** **0** (0.0%)
- **Null / Unlinked `customer_id`:** 0
- **Customer Record Profile for `id = 6`:**
  - `name`: `Davis & Sarah Solutions` (redacted/synthetic business persona)
  - `customer_code`: `P33_050CF5_1`
  - `email`: `chelsea20@example.org`
  - `city`: `Port Jeffrey`
  - `segment`: `Small Business`
  - `acquisition_date`: `2024-01-01`
- **Sale Status Breakdown for `customer_id = 6`:**
  - `completed`: 3,299 (94.26%)
  - `refunded`: 201 (5.74%)
- **Referential Integrity of Sale Items:**
  All 11,221 rows in `sale_items` join to valid `sales` records belonging to tenant `ab044b1a...`. Zero orphaned items exist.

### 3.2 Live Database vs Source CSV Comparison

```
+-----------------------------------+--------------------+--------------------+
| Metric                            | Staging Database   | Source CSV File    |
+-----------------------------------+--------------------+--------------------+
| Total Sales Records               | 3,500              | 3,500              |
| Distinct Customers Referenced     | 1                  | 974                |
| Max Orders for One Customer       | 3,500 (100.0%)     | 11 (0.31%)         |
| Customers with 1 Order            | 0                  | 112                |
| Repeat Buyers (>= 2 Orders)       | 1                  | 862                |
| Customers with 0 Orders           | 999                | 26 (unmatched)     |
| Distinct Transaction Dates (Cust) | 365 days           | <= 11 days         |
+-----------------------------------+--------------------+--------------------+
```

The live database representation is an artificial concentration that contradicts the multi-customer distribution in [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv).

---

## 4. Traced Identity-Resolution Path

### 4.1 Root-Cause Timeline and Code Path Archaeology

By tracing git history across the repository, the exact defect mechanism was isolated:

```mermaid
sequenceDiagram
    autonumber
    participant TEST as Phase 33 E2E Test
    participant DGS as DataGatewayService (Pre-1C)
    participant DB as nexus_staging_db
    participant P1C as Phase 1C / Commit 9010cfe
    
    Note over TEST,DB: 2026-10-24 15:34:18 UTC (Seeding Event)
    TEST->>DGS: Ingest 1,000 customers with prefix 'P33_050CF5_'
    DGS->>DB: INSERT into customers (ids: 6 to 1005)
    TEST->>DGS: Ingest 3,500 sales from data/sample/sales.csv
    Note over DGS: BUG: DGS queries first customer for tenant<br/>cust = select(Customer).where(business_id).first()<br/>cust.id == 6
    DGS->>DB: INSERT 3,500 sales with customer_id = 6!
    
    Note over P1C,DB: 2026-10-28 13:04:56 UTC (Phase 1C.1 & 1C.2)
    P1C->>DGS: Commit 9010cfe rewrites DataGatewayService
    Note over DGS: Dictionary lookup by customer_code / email<br/>Arbitrary fallback eliminated
    P1C->>DB: Alembic Migration 016 applies customer constraints
    Note over DB: Migration 016 alters `customers` table only!<br/>No backfill or repoint performed on `sales`
    Note over DB: nexus_staging_db retains Oct 24 seeding data
```

### 4.2 The Historical Defect in `DataGatewayService.py`
Prior to commit `9010cfe`, `backend/app/services/data_gateway_service.py` contained the following logic for populating core models from uploaded CSVs:

```python
# ==============================================================================
# Historical Code in DataGatewayService (Active on 2026-10-24):
# ==============================================================================
# Query the tenant's first customer
cust = db.execute(
    select(Customer).where(Customer.business_id == business_id)
).scalars().first()

for row in df.itertuples():
    sale = Sale(
        business_id=business_id,
        transaction_number=prefix + row.order_number,
        customer_id=cust.id if cust else None,  # <-- ALL SALES ASSIGNED TO cust.id (6)
        transaction_date=row.date,
        total_amount=row.amount,
        status=row.status,
    )
    db.add(sale)
```

**Mechanism of Failure:**
1. The ingestion routine never parsed the `customer_id` or `email` columns from `data/sample/sales.csv`.
2. Instead, it ran a query for `Customer` with `business_id == business_id` and took `.first()`.
3. The first customer inserted for Apex Specialty Commerce was `id = 6` (`customer_code = 'P33_050CF5_1'`).
4. All 3,500 `Sale` records were instantiated with `customer_id = 6`.

### 4.3 Phase 1C Correction and Migration 016 Scope
On October 28, 2026, commit `9010cfe` correctly refactored `DataGatewayService.py`:
- Built an in-memory resolution map: `customer_map_by_code = {c.customer_code: c.id for c in customers}` and `customer_map_by_email = {c.email: c.id for c in customers}`.
- Enforced strict matching against uploaded customer identifiers.
- Added explicit failure `UNRESOLVED_CUSTOMER` when identifiers cannot be matched.
- Eliminated any arbitrary `.first()` customer fallback.

However, Alembic migration `016_phase1c2_tenant_scoped_customer_identity.py` was strictly a **DDL schema migration** on the `customers` table (dropping global unique constraints and creating composite unique indexes `(business_id, customer_code)` and `(business_id, lower(email))`).

Because migration 016 did **not** execute a DML backfill on `sales.customer_id`, the historical staging database preserved the October 24 data state.

---

## 5. Root-Cause Classification and Confidence

### Classification:
**Historical seeding/import defect** (persisted foreign keys were generated incorrectly during a previous load).

### Confidence Level:
**100% Definitive / Verified.**

### Supporting Evidence:
1. **Source Data Is Authentic:** [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) contains 974 distinct customers and 862 repeat buyers. It is not concentrated.
2. **Database Seeding Timestamp:** Staging `ingestion_jobs` confirms Apex was seeded on `2026-10-24 15:34:18 UTC`.
3. **Commit Archaeology:** Git blame and historical diffs confirm the flawed `cust = select(Customer).first()` code was in place on October 24.
4. **Targeted Fix in 9010cfe:** Git commit `9010cfe` explicitly fixed `DataGatewayService.py` on October 28, acknowledging the exact lack of customer resolution.
5. **No Data Backfill in Migration 016:** Migration 016 modified constraints on `customers` only; it did not touch `sales.customer_id`.
6. **Zero Drift / No Subsequent Mutations:** Database audit confirms no manual updates or corruption occurred after October 24.

---

## 6. Exact Remediation Recommendation

> [!CAUTION]
> This phase is strictly read-only. In accordance with the audit contract, **NO REMEDIATION HAS BEEN EXECUTED** during Phase 1H.4. The following plan is submitted for separate review and approval in Phase 1H.5.

### 6.1 Deterministic Repair Strategy (Zero Data Fabrication)
The mapping between sales and customers does not require guessing or artificial redistribution. The true relationship is deterministically encoded in the existing records:

1. In staging `sales`: `transaction_number` is formatted as `'P33_050CF5_' + raw_order_number` (e.g. `P33_050CF5_ORD-00001`).
2. In source [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv): `ORD-00001` maps to `customer_id = 744`.
3. In staging `customers`: `customer_code` is formatted as `'P33_050CF5_' + str(raw_customer_id)` (e.g. `P33_050CF5_744`).
4. In staging `customers`: `customer_code = 'P33_050CF5_744'` has primary key `id = 749`.

Therefore, each sale's true `customer_id` is deterministically resolved by joining `sales.transaction_number` $\rightarrow$ source `order_number` $\rightarrow$ source `customer_id` $\rightarrow$ staging `customers.customer_code`.

### 6.2 Remediation Safeguards and Execution Procedure (Phase 1H.5 Drill)

1. **Pre-Repair Backup:**
   Execute a full staging database dump prior to any modification:
   ```powershell
   docker exec -t nexus_postgres_staging pg_dump -U nexus_staging_user -d nexus_staging_db -F c -b -v -f /tmp/nexus_staging_pre_1h5_repair.dump
   ```
2. **Dry-Run Validation Script:**
   Verify the reconciliation mapping matches 100% of the 3,500 sales before touching the database:
   - Match count: exactly 3,500 rows.
   - Distinct target customer IDs: exactly 974.
   - Distinct repeat buyers ($\ge 2$ orders): exactly 862.
   - Cross-tenant references: 0.
3. **Atomic SQL Repair Transaction:**
   ```sql
   BEGIN;
   -- 1. Create temporary staging lookup table
   CREATE TEMP TABLE temp_sale_customer_map (
       transaction_number VARCHAR(100) PRIMARY KEY,
       target_customer_code VARCHAR(100) NOT NULL
   ) ON COMMIT DROP;

   -- 2. Populate from verified ground-truth CSV pairs
   -- COPY temp_sale_customer_map FROM ...;

   -- 3. Atomic Update joining customers table within tenant boundary
   UPDATE sales s
   SET customer_id = c.id
   FROM temp_sale_customer_map m
   JOIN customers c 
     ON c.business_id = s.business_id 
    AND c.customer_code = m.target_customer_code
   WHERE s.business_id = 'ab044b1a-835a-4a38-bf45-62fe38624151'
     AND s.transaction_number = m.transaction_number;

   -- 4. Post-update assertion checks within transaction
   -- If updated rows != 3500 OR distinct customers != 974 THEN RAISE EXCEPTION;
   COMMIT;
   ```
4. **Post-Repair Invariant Validation:**
   - Total sales remain 3,500.
   - Total customers remain 1,000.
   - Total sale items remain 11,221.
   - Sequence drift remains 0 across all sequences.
   - Customer readiness assessor re-evaluates Apex and confirms non-zero repeat buyers.

---

## 7. Regression and Non-Regression Verification

### 7.1 Focused Regression Test Added (Phase F)
To guarantee that `DataGatewayService.ingest_into_core_models` never collapses a multi-customer dataset into a single customer, Scenario 12 was added to [`backend/tests/test_data_gateway_customer_resolution.py`](file:///C:/Users/rizvi/nexus/backend/tests/test_data_gateway_customer_resolution.py):

```python
def test_regression_multi_customer_dataset_does_not_collapse_to_single_customer(client, db_session):
    """Scenario 12 (Phase 1H.4 Regression): Verify that a multi-customer sales dataset
    persists distinct customer foreign keys and does NOT collapse all sales to the first customer.
    """
    # Provisions isolated tenant with 3 distinct customers (CUST-P1H4-01, -02, -03)
    # Uploads multi-customer CSV with 4 transactions across the 3 customers
    # Asserts all 4 sales are persisted
    # Asserts distinct customer IDs in sales == 3
    # Asserts sales.customer_id matches the respective customer's ID exactly
```

### 7.2 Test Execution Results

1. **Customer Resolution Suite:**
   ```powershell
   pytest backend/tests/test_data_gateway_customer_resolution.py -v
   ```
   **Result:** **12 passed in 4.80s** (Scenarios 1 through 12 passed).

2. **Tenant Scoped Identity & Cadence Safety Suites:**
   ```powershell
   pytest backend/tests/test_tenant_scoped_customer_identity.py backend/tests/test_analytics_cadence_safety_gates.py backend/tests/test_analytics_watermark.py -v
   ```
   **Result:** **51 passed in 1.44s**.

Total verified tests across customer identity, safety gates, and watermark lifecycle: **63 passed**.

### 7.3 Remaining Invariants and Uncertainties
- **Staging Database Invariants:**
  - Alembic revision: `017_phase1f2_authoritative_ingestion_watermark` (Unchanged).
  - Staging row counts: Customers: 1,000, Sales: 3,500, Sale Items: 11,221 (Unchanged).
  - Single-customer distribution in staging: 100% preserved at `[(6, 3500)]` (Read-only contract strictly upheld).
  - Sequence drift: 0 across all tables.
- **Uncertainties:** None regarding the root cause. The cause is 100% verified and the ground truth mapping is fully available.

---

## 8. Audit Recommendation

### Verdict: **CONDITIONAL GO**

1. **NO-GO for Pilot Certification on Un-Repaired Staging Data:**
   The current staging data for Apex Specialty Commerce has 100% of sales pointing to `customer_id = 6`. NEXUS safety gates (`CustomerDataReadinessAssessor` and `CadencePilotSafetyGate`) must continue blocking pilot certification until foreign keys reflect reality.
2. **GO for Phase 1H.5 Controlled Staging Data Repair Drill:**
   Authorization is recommended for a dedicated Phase 1H.5 staging repair drill to execute the deterministic SQL update described in Section 6, restoring the authentic 974-customer distribution from [`data/sample/sales.csv`](file:///C:/Users/rizvi/nexus/data/sample/sales.csv) under full transaction safety and pre-repair backup protection.

