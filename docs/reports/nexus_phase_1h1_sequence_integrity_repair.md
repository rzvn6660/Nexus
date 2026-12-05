# NEXUS Phase 1H.1 — PostgreSQL Sequence Integrity Repair Report

**Date**: 2026-10-29  
**Repository**: `C:\Users\rizvi\nexus`  
**Target Environment**: Isolated Staging Database (`nexus_staging_db` on `127.0.0.1:5433`)  
**Alembic Revision**: `017_phase1f2_authoritative_ingestion_watermark`  
**Execution Status**: **COMPLETED (100% PASS)**  
**Recommendation**: **GO FOR NORMAL STAGING WRITES**

---

## 1. Executive Summary

During the Phase 1H cadence recalibration and readiness audit, an operational risk was discovered in the isolated NEXUS staging database: multiple PostgreSQL sequences were lagging significantly behind the `MAX(id)` values of their respective tables. This sequence drift was caused by prior synthetic seed and validation scripts inserting records with explicit integer primary keys without invoking `setval()` to advance the underlying sequences.

Consequently, any subsequent application write relying on PostgreSQL sequence-generated primary keys (`SERIAL` / `nextval()`) would collide with existing primary keys, resulting in `duplicate key value violates unique constraint` errors.

Under Phase 1H.1, a rigorous, four-stage repair and verification procedure was executed:
1. **Read-Only Preflight**: Audited all 17 public sequences and confirmed database identity, role, and Alembic revision (`017`). Confirmed that exactly 4 sequences lagged behind table `MAX(id)`: `customers_id_seq` (+86 drift), `sales_id_seq` (+1,119 drift), `sale_items_id_seq` (+3,478 drift), and `products_id_seq` (+10 drift).
2. **Establish Recoverability**: Created a verified binary backup (`nexus_staging_pre_sequence_repair_20261029_194655.dump`, 632,816 bytes, SHA-256 verified) and validated readability via `pg_restore -l` (340 TOC entries) prior to modifying sequence state.
3. **Targeted Scoped Repair**: Executed atomic `SELECT setval(seq, (SELECT MAX(id) FROM table), true)` repairs on exactly the 4 affected sequences without altering any of the 13 unaffected sequences or modifying table rows.
4. **Disposable Tenant Insert Verification**: Performed end-to-end generated-ID inserts (`Product`, `Customer`, `Sale`, `SaleItem`) inside a disposable test tenant (`63ff6900-c930-41d1-80c3-fd60e761463c`). Verified 100% collision-free primary key generation matching exact predicted sequential IDs (189, 1120, 4663, 14707). Cleaned up 100% of test records, verified zero data leakage, and verified that Apex Specialty Commerce baseline data remained perfectly intact.

**Operational Recommendation**: **GO**. The isolated NEXUS staging database is fully repaired and verified for normal application writes using auto-generated primary keys.

---

## 2. Environment & Database Identity Verification

Preflight queries verified the target database directly from PostgreSQL to eliminate any risk of accidental execution against development or production databases:

| Parameter | Confirmed Value | Status |
| :--- | :--- | :--- |
| **Database Name** | `nexus_staging_db` | Verified Staging |
| **Database User** | `nexus_staging_user` | Authorized Owner |
| **Container Port** | `5432` (`172.19.0.6`) | Staging Network |
| **Host Endpoint** | `127.0.0.1:5433` | Verified Staging Port |
| **Server Version** | `PostgreSQL 16.15 (Debian 16.15-1.pgdg12+2) on x86_64-pc-linux-gnu` | Verified PG16 |
| **Alembic Revision** | `017_phase1f2_authoritative_ingestion_watermark` | Target Revision Active |
| **Apex Baseline** | Customers: 1,000 \| Sales: 3,500 \| Sale Items: 11,221 | Verified Intact |

---

## 3. Sequence Audit & Root Cause Analysis

### 3.1 Complete 17-Sequence Inventory (Pre-Repair)

An exhaustive audit of all 17 public sequences was performed using `pg_sequences` joined against `pg_depend` and `pg_class`:

| Sequence Name | Owned Table | Owned Column | Type | `last_value` | Table Rows | `MAX(id)` | Drift | State | Action Required |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| `analysis_runs_id_seq` | `analysis_runs` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `continuous_finding_feedback_id_seq` | `continuous_finding_feedback` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `continuous_findings_id_seq` | `continuous_findings` | `id` | `integer` | 12 | 12 | 12 | 0 | Synchronized | None |
| `continuous_scan_runs_id_seq` | `continuous_scan_runs` | `id` | `integer` | 29 | 29 | 29 | 0 | Synchronized | None |
| `customers_id_seq` | `customers` | `id` | `integer` | **1,033** | 1,118 | **1,119** | **+86** | **CRITICAL LAG** | **REPAIR** |
| `decision_audit_events_id_seq` | `decision_audit_events` | `id` | `integer` | 2 | 2 | 2 | 0 | Synchronized | None |
| `decision_outcome_observations_id_seq` | `decision_outcome_observations` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `decision_records_id_seq` | `decision_records` | `id` | `integer` | 1 | 1 | 1 | 0 | Synchronized | None |
| `expenses_id_seq` | `expenses` | `id` | `integer` | 106 | 106 | 106 | 0 | Synchronized | None |
| `inventory_id_seq` | `inventory` | `id` | `integer` | 150 | 150 | 150 | 0 | Synchronized | None |
| `knowledge_chunks_id_seq` | `knowledge_chunks` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `knowledge_documents_id_seq` | `knowledge_documents` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `okf_bundles_id_seq` | `okf_bundles` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `okf_items_id_seq` | `okf_items` | `id` | `integer` | `null` | 0 | 0 | 0 | Uncalled (Empty table) | None |
| `organization_memberships_id_seq` | `organization_memberships` | `id` | `integer` | 13 | 13 | 13 | 0 | Synchronized | None |
| `products_id_seq` | `products` | `id` | `integer` | **178** | 188 | **188** | **+10** | **CRITICAL LAG** | **REPAIR** |
| `sale_items_id_seq` | `sale_items` | `id` | `integer` | **11,228** | 14,706 | **14,706** | **+3,478** | **CRITICAL LAG** | **REPAIR** |
| `sales_id_seq` | `sales` | `id` | `integer` | **3,543** | 4,662 | **4,662** | **+1,119** | **CRITICAL LAG** | **REPAIR** |

### 3.2 Root Cause Analysis
The 4 drifting sequences (`customers_id_seq`, `sales_id_seq`, `sale_items_id_seq`, `products_id_seq`) coincided exactly with synthetic data generation batches executed in prior test phases. Synthetic seed scripts imported pre-computed data rows with explicit integer values for `id` (e.g. `id=1119` for customers, `id=4662` for sales). 

In PostgreSQL, explicit ID assignment in `INSERT` statements bypasses sequence progression entirely (`nextval()` is not called). Unless an explicit `setval()` is executed post-ingestion, the sequence remains frozen at whatever value was generated before the bulk load. Without repair, any default insert in staging would attempt to allocate already-consumed primary key IDs ($1,034 \le 1,119$ for customers; $3,544 \le 4,662$ for sales), immediately failing on unique primary key constraints.

---

## 4. Recoverability Verification Prior to Repair

Before issuing sequence modifications, a full binary dump was created and verified:

- **Host Path**: `C:\Users\rizvi\nexus_staging_backups\nexus_staging_pre_sequence_repair_20261029_194655.dump`
- **Format**: PostgreSQL Custom Archive (`pg_dump -Fc -v -b`)
- **File Size**: `632,816 bytes` ($> 600\text{ KB}$)
- **SHA-256 Checksum**: `8BC007CD47481A5FEF85197F74A250AD34AFFDC390AC400500DAA5D61B628611`
- **TOC Verification**: `pg_restore -l` verified 340 valid archive entries with exit code 0.
- **Recoverability Status**: **CONFIRMED RECOVERABLE**.

---

## 5. Sequence Repair Execution

A targeted, minimal SQL script was executed against `nexus_staging_db` on `127.0.0.1:5433`:

```sql
SELECT setval('customers_id_seq', (SELECT MAX(id) FROM customers), true);
SELECT setval('sales_id_seq', (SELECT MAX(id) FROM sales), true);
SELECT setval('sale_items_id_seq', (SELECT MAX(id) FROM sale_items), true);
SELECT setval('products_id_seq', (SELECT MAX(id) FROM products), true);
```

### 5.1 Execution Output

| Sequence | SQL Command Executed | Returned Value | Timestamp (UTC) |
| :--- | :--- | :---: | :--- |
| `customers_id_seq` | `SELECT setval('customers_id_seq', (SELECT MAX(id) FROM customers), true)` | **1,119** | 2026-10-29T14:20:35.694Z |
| `sales_id_seq` | `SELECT setval('sales_id_seq', (SELECT MAX(id) FROM sales), true)` | **4,662** | 2026-10-29T14:20:35.695Z |
| `sale_items_id_seq` | `SELECT setval('sale_items_id_seq', (SELECT MAX(id) FROM sale_items), true)` | **14,706** | 2026-10-29T14:20:35.696Z |
| `products_id_seq` | `SELECT setval('products_id_seq', (SELECT MAX(id) FROM products), true)` | **188** | 2026-10-29T14:20:35.697Z |

---

## 6. Verification via Real Generated-ID Inserts

To guarantee that auto-generated primary key inserts function correctly in production-like workflows, an isolated test tenant was created on staging and tested with sequence-driven inserts (omitting `id` fields).

### 6.1 Disposable Tenant Details
- **Organization ID**: `63ff6900-c930-41d1-80c3-fd60e761463c`
- **Business ID**: `74bfbd40-2ff7-4165-ade9-c313a7375ae7`
- **Test Run ID**: `254ea052`

### 6.2 Insertion Rehearsal Results

| Entity | Target Table | Associated Sequence | Expected Generated ID | Actual Generated ID | Collision Status | Result |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **Product** | `products` | `products_id_seq` | **189** | **189** | Zero Collision | **PASS** |
| **Customer** | `customers` | `customers_id_seq` | **1,120** | **1,120** | Zero Collision | **PASS** |
| **Sale** | `sales` | `sales_id_seq` | **4,663** | **4,663** | Zero Collision | **PASS** |
| **SaleItem** | `sale_items` | `sale_items_id_seq` | **14,707** | **14,707** | Zero Collision | **PASS** |

### 6.3 Cleanup & Zero-Leakage Verification
Following verification, all disposable test entities were systematically deleted in foreign-key dependency order:
- `DELETE FROM sale_items WHERE id = 14707`
- `DELETE FROM sales WHERE id = 4663`
- `DELETE FROM customers WHERE id = 1120`
- `DELETE FROM products WHERE id = 189`
- `DELETE FROM businesses WHERE id = '74bfbd40-2ff7-4165-ade9-c313a7375ae7'`
- `DELETE FROM organizations WHERE id = '63ff6900-c930-41d1-80c3-fd60e761463c'`

After deletion, sequences were re-synchronized to the exact baseline `MAX(id)` values, and leakage audits were executed:
- **Business Leaks**: `0`
- **Customer Leaks**: `0`
- **Sale Leaks**: `0`
- **Cleanup Status**: **100% CLEAN (Zero Data Leakage)**

---

## 7. Post-Repair Staging Sequence Health

A complete re-audit of all 17 sequences confirms zero drift across all populated staging tables:

| Sequence Name | Owned Table | `last_value` | `is_called` | `MAX(id)` | Drift | Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `analysis_runs_id_seq` | `analysis_runs` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `continuous_finding_feedback_id_seq` | `continuous_finding_feedback` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `continuous_findings_id_seq` | `continuous_findings` | 12 | `true` | 12 | 0 | Synchronized |
| `continuous_scan_runs_id_seq` | `continuous_scan_runs` | 29 | `true` | 29 | 0 | Synchronized |
| `customers_id_seq` | `customers` | **1,119** | `true` | **1,119** | **0** | **Synchronized** |
| `decision_audit_events_id_seq` | `decision_audit_events` | 2 | `true` | 2 | 0 | Synchronized |
| `decision_outcome_observations_id_seq` | `decision_outcome_observations` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `decision_records_id_seq` | `decision_records` | 1 | `true` | 1 | 0 | Synchronized |
| `expenses_id_seq` | `expenses` | 106 | `true` | 106 | 0 | Synchronized |
| `inventory_id_seq` | `inventory` | 150 | `true` | 150 | 0 | Synchronized |
| `knowledge_chunks_id_seq` | `knowledge_chunks` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `knowledge_documents_id_seq` | `knowledge_documents` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `okf_bundles_id_seq` | `okf_bundles` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `okf_items_id_seq` | `okf_items` | `null` | `false` | 0 | 0 | Consistent (Empty) |
| `organization_memberships_id_seq` | `organization_memberships` | 13 | `true` | 13 | 0 | Synchronized |
| `products_id_seq` | `products` | **188** | `true` | **188** | **0** | **Synchronized** |
| `sale_items_id_seq` | `sale_items` | **14,706** | `true` | **14,706** | **0** | **Synchronized** |
| `sales_id_seq` | `sales` | **4,662** | `true` | **4,662** | **0** | **Synchronized** |

---

## 8. Non-Regression & Baseline Invariant Verification

Verification queries confirmed that all existing baseline tenant data and schema revisions remain intact:

1. **Apex Specialty Commerce Baseline**:
   - `customers`: Exactly **1,000** rows (Verified intact).
   - `sales`: Exactly **3,500** rows (Verified intact).
   - `sale_items`: Exactly **11,221** rows (Verified intact).
2. **Schema & Migration Status**:
   - `alembic_version`: `017_phase1f2_authoritative_ingestion_watermark` (Verified intact).
3. **Data Mutation Check**:
   - Zero modifications, updates, or deletes were performed on existing customer, sale, product, or inventory records.

---

## 9. Operational Guardrails for Future Data Seeders

To prevent recurring sequence drift in future ingestion, synthetic seeding, or bulk migration workflows, all NEXUS data loading routines must enforce the following guardrail:

```python
def sync_table_sequences(connection, tables: list[str]):
    """
    Ensures PostgreSQL sequences track MAX(id) after bulk inserts with explicit IDs.
    """
    for table in tables:
        connection.execute(f"""
            SELECT setval(
                pg_get_serial_sequence('{table}', 'id'),
                COALESCE((SELECT MAX(id) FROM {table}), 1),
                (SELECT MAX(id) FROM {table}) IS NOT NULL
            );
        """)
```

---

## 10. Conclusion & Final Sign-Off

The sequence integrity repair for NEXUS Staging Database (`nexus_staging_db`) was executed without error, zero data leakage, and zero downtime. All 17 public sequences are fully synchronized or cleanly uncalled on empty tables. Live generated-ID insert rehearsal confirmed deterministic, collision-free primary key generation across all four core transactional entities (`Product`, `Customer`, `Sale`, `SaleItem`).

**Final Sign-Off**: **GO FOR NORMAL STAGING WRITES**.

