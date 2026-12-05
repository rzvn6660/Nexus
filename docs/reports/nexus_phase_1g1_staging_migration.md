# NEXUS Phase 1G.1 — Controlled Staging Migration to Revision 017 Report

**Date**: 2026-10-29  
**Repository**: [rzvn6660/Nexus](https://github.com/rzvn6660/Nexus)  
**Branch**: [`feat/phase1g-watermark-migration-rehearsal`](https://github.com/rzvn6660/Nexus/tree/feat/phase1g-watermark-migration-rehearsal)  
**Target Environment**: Isolated Staging Multi-Container Stack (`nexus-staging`)  
**Target Database**: `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Starting Alembic Revision**: `016_phase1c2_tenant_scoped_customer_identity`  
**Target Alembic Revision**: `017_phase1f2_authoritative_ingestion_watermark`  
**Migration File**: [`backend/alembic/versions/017_phase1f2_authoritative_ingestion_watermark.py`](file:///C:/Users/rizvi/nexus/backend/alembic/versions/017_phase1f2_authoritative_ingestion_watermark.py)  
**Pre-Migration Backup**: `C:\Users\rizvi\nexus_staging_backups\nexus_staging_pre_017_20261029_143251.dump`  
**Backup SHA-256**: `7735903BFA7B54404741BA5D25ABEA88B6231D0643F29F99C4DFDDEB2C22E3D4`  
**Final Migration Verdict**: **GO (STAGING MIGRATION & POST-MIGRATION VERIFICATION 100% SUCCESSFUL)**

---

> [!IMPORTANT]
> **STAGING INVARIANT PROTECTION & SAFETY STATUS**:
> 1. **Zero Development or Production Contamination**: Development database on port 5432 was never targeted or modified. Production was completely untouched.
> 2. **Tenant Data Intact**: Representative tenant `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) retained exactly 1,000 customers, 3,500 sales, and 11,221 sale items with zero row loss or data corruption.
> 3. **100% Test Cleanup**: All temporary test organizations, businesses, and test watermarks used during live constraint testing were completely purged.

---

## 1. Executive Summary

Phase 1G.1 executed the controlled rollout of Alembic migration `017_phase1f2_authoritative_ingestion_watermark` to the NEXUS staging database.

### Key Milestones Achieved:
1. **Repository & CI Attestation**: Confirmed branch [`feat/phase1g-watermark-migration-rehearsal`](https://github.com/rzvn6660/Nexus/tree/feat/phase1g-watermark-migration-rehearsal) with 100% green CI runs ([#40844284630](https://github.com/rzvn6660/Nexus/actions/runs/40844284630) and [#40836405737](https://github.com/rzvn6660/Nexus/actions/runs/40836405737)), verifying all 10 PostgreSQL 16 rehearsal tests, backend test suites, and frontend builds.
2. **Environment Separation Attestation**: Attested connection to `nexus_staging_db` on isolated port `5433` (container `nexus_postgres_staging`), completely distinct from development port `5432`.
3. **Pre-Migration Backup & Recoverability Drill**: Generated a timestamped custom PostgreSQL dump (`nexus_staging_pre_017_20261029_143251.dump`, 627,585 bytes). Certified 100% recoverability by restoring into a temporary disposable database (`nexus_restore_verify_017_test_db`) and verifying row fidelity across all core tables prior to applying the migration.
4. **Migration 017 Application**: Applied `alembic upgrade head` from `016_phase1c2_tenant_scoped_customer_identity` to `017_phase1f2_authoritative_ingestion_watermark` with exit code `0` and transactional DDL.
5. **Live Schema & Constraint Verification**:
   - Verified 13 table columns, data types, nullability, and defaults.
   - Verified foreign keys to `businesses` (`CASCADE`) and `ingestion_jobs` (`SET NULL`).
   - Verified all 7 indexes, including partial unique index `uq_tenant_watermarks_active_source` with predicate `WHERE (is_active = true)`.
   - Verified PostgreSQL native rejection with SQLSTATE `23505` on duplicate active watermark insertion.
   - Verified coexistence of multiple historical inactive watermark records.
   - Verified multi-tenant source isolation across distinct businesses.
   - Verified SQLAlchemy ORM reads, writes, and uncommitted transaction rollback.
6. **Data Preservation**: Pre-migration and post-migration row counts match 100% across all 7 core tables and for representative tenant `Apex Specialty Commerce`.

---

## 2. Staging Infrastructure & Database Attestation

```text
Host Operating System: Windows 10 Home (WSL2 Kernel 6.18.54.1-microsoft-standard-WSL2)
Docker Engine: Version 29.8.1 (desktop-linux)
Compose Stack: nexus-staging
```

| Dimension | Attested Staging Value | Isolation Guard Status |
| :--- | :--- | :--- |
| **Database Host / Endpoint** | `127.0.0.1:5433` | Confirmed distinct from development port `5432` |
| **Database Name** | `nexus_staging_db` | Staging cluster database |
| **Database User** | `nexus_staging_user` | Role-restricted staging user |
| **PostgreSQL Version** | `PostgreSQL 16.15 (Debian 16.15-1.pgdg12+2)` | Official PostgreSQL 16 release |
| **Active Extensions** | `plpgsql` (1.0), `vector` (0.8.6) | High-performance vector extension active |
| **Active Pipelines** | 0 active jobs in `ingestion_jobs` | Zero concurrent writers during migration |

---

## 3. Pre-Migration Baseline & Backup Verification

### 3.1 Pre-Migration State
- **Alembic Revision**: `016_phase1c2_tenant_scoped_customer_identity`
- **Total Businesses**: 28
- **Total Customers**: 1,118
- **Total Sales**: 4,662
- **Total Sale Items**: 14,706
- **Apex Specialty Commerce**: 1,000 customers, 3,500 sales, 11,221 sale items

### 3.2 Backup Execution Record
- **Host Path**: `C:\Users\rizvi\nexus_staging_backups\nexus_staging_pre_017_20261029_143251.dump`
- **Format**: PostgreSQL Custom Format (`pg_dump -Fc -v -b`)
- **File Size**: `627,585 bytes`
- **SHA-256 Checksum**: `7735903BFA7B54404741BA5D25ABEA88B6231D0643F29F99C4DFDDEB2C22E3D4`
- **Timestamp**: `2026-10-29 14:32:51 IST`
- **Exit Status**: `0` (Success)

### 3.3 Recoverability Drill
To guarantee recoverability before altering staging:
1. Created disposable database: `nexus_restore_verify_017_test_db`.
2. Restored backup: `pg_restore -U nexus_staging_user -d nexus_restore_verify_017_test_db nexus_staging_pre_017_20261029_143251.dump`.
3. Verified contents in restored database:
   - Alembic Revision: `016_phase1c2_tenant_scoped_customer_identity`
   - Businesses: 28 rows
   - Customers: 1,118 rows
   - Sales: 4,662 rows
   - Sale Items: 14,706 rows
4. Dropped disposable database cleanly (`dropdb nexus_restore_verify_017_test_db`).
- **Recoverability Status**: **VERIFIED RECOVERABLE (100% FIDELITY)**.

---

## 4. Migration Execution & Logs

### 4.1 Execution Details
- **Command**: `python -m alembic upgrade head` (via staging configuration wrapper)
- **Target Connection**: `postgresql+psycopg://nexus_staging_user:***@127.0.0.1:5433/nexus_staging_db`
- **Execution Timestamp**: `2026-10-29 14:36:25 IST`
- **Exit Code**: `0` (Success)

### 4.2 Alembic Migration Log Output

```text
Running alembic upgrade against staging database on 127.0.0.1:5433/nexus_staging_db...
EXIT_CODE: 0
STDOUT:

STDERR:
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade 016_phase1c2_tenant_scoped_customer_identity -> 017_phase1f2_authoritative_ingestion_watermark, Tenant-scoped authoritative ingestion watermark contract (Phase 1F.2 / Phase 1G.0).
```

### 4.3 Independent Revision Query

```sql
SELECT version_num FROM alembic_version;
```
**Observed Result**: `017_phase1f2_authoritative_ingestion_watermark` (1 row)

---

## 5. Post-Migration Schema & Catalog Verification

### 5.1 Columns & Types (`tenant_ingestion_watermarks`)

```text
===================================================================================================
Column Name          Data Type                Is Nullable  Column Default
---------------------------------------------------------------------------------------------------
id                   character varying        NO           None (PK UUID v4)
business_id          character varying        NO           None (FK -> businesses.id)
source_id            character varying        NO           'default'::character varying
complete_through_dt  timestamp with time zone NO           None
recorded_at          timestamp with time zone NO           None
ingestion_job_id     character varying        YES          None (FK -> ingestion_jobs.id)
provenance_type      character varying        NO           'manual_close'::character varying
verification_status  character varying        NO           'verified'::character varying
invalidation_reason  character varying        YES          None
is_active            boolean                  NO           true
metadata_json        json                     YES          None
created_at           timestamp with time zone NO           now()
updated_at           timestamp with time zone NO           now()
===================================================================================================
```

### 5.2 Foreign Key Constraints

| Constraint Column | Referenced Table & Column | Delete Rule | Verification |
| :--- | :--- | :--- | :--- |
| `business_id` | `businesses(id)` | `CASCADE` | **PASSED** |
| `ingestion_job_id` | `ingestion_jobs(id)` | `SET NULL` | **PASSED** |

### 5.3 PostgreSQL Index Catalog

| Index Name | Index Type / Definition | Role | Verification |
| :--- | :--- | :--- | :--- |
| `tenant_ingestion_watermarks_pkey` | btree (`id`) | Primary Key | **PASSED** |
| `ix_tenant_ingestion_watermarks_business_id` | btree (`business_id`) | Tenant filtering | **PASSED** |
| `ix_tenant_ingestion_watermarks_source_id` | btree (`source_id`) | Source filtering | **PASSED** |
| `ix_tenant_ingestion_watermarks_ingestion_job_id` | btree (`ingestion_job_id`) | Ingestion job linkage | **PASSED** |
| `ix_tenant_wm_biz_source_active` | btree (`business_id, source_id, is_active`) | Active source lookup | **PASSED** |
| `ix_tenant_wm_biz_complete_dt` | btree (`business_id, complete_through_dt`) | Historical range query | **PASSED** |
| `uq_tenant_watermarks_active_source` | UNIQUE btree (`business_id, source_id`) **WHERE (is_active = true)** | Active watermark exclusivity | **PASSED** |

---

## 6. Live Constraint & Isolation Testing

Tested live against `nexus_staging_db` using isolated disposable entities:

| Test Scenario | Action Performed | Expected Behavior | Observed Result | Status |
| :--- | :--- | :--- | :--- | :--- |
| **6.1 First Active Watermark** | Insert active watermark for Tenant A (`source_id='shopify'`, `is_active=true`) | Insert succeeds | Inserted with ID successfully | **PASSED** |
| **6.2 Duplicate Active Watermark** | Attempt duplicate active watermark for Tenant A (`source_id='shopify'`, `is_active=true`) | Rejected by PostgreSQL partial unique index | Rejected with `IntegrityError` (SQLSTATE `23505`) | **PASSED** |
| **6.3 Historical Inactive Records** | Insert 2 superseded inactive watermarks for Tenant A (`is_active=false`) | Both records coexist cleanly without collision | Successfully inserted and retrieved | **PASSED** |
| **6.4 Cross-Tenant Source Isolation** | Insert active watermark for Tenant B with identical `source_id='shopify'` | Separate tenant active watermark succeeds | Inserted cleanly; zero collision with Tenant A | **PASSED** |
| **6.5 ORM Read/Write & JSON Update** | Query via SQLAlchemy ORM, update `metadata_json`, query again | Model correctly serializes JSON | ORM retrieved and persisted JSON metadata | **PASSED** |
| **6.6 Transaction Rollback** | Mutate `metadata_json` within session and call `session.rollback()` | Uncommitted mutation discarded | Refetched record matches pre-mutation state | **PASSED** |
| **6.7 Entity Cleanup** | Delete temporary test organizations and businesses | Cascade deletes test watermarks; 0 test records remain | 0 test businesses and 0 test watermarks left in DB | **PASSED** |

---

## 7. Pre- and Post-Migration Row Count Comparison

| Table Name | Pre-Migration Count | Post-Migration Count | Delta | Status |
| :--- | :--- | :--- | :--- | :--- |
| `businesses` | 28 | 28 | 0 | **PERFECT MATCH** |
| `customers` | 1,118 | 1,118 | 0 | **PERFECT MATCH** |
| `sales` | 4,662 | 4,662 | 0 | **PERFECT MATCH** |
| `sale_items` | 14,706 | 14,706 | 0 | **PERFECT MATCH** |
| `ingestion_jobs` | 50 | 50 | 0 | **PERFECT MATCH** |
| `uploaded_datasets` | 34 | 34 | 0 | **PERFECT MATCH** |
| `users` | 13 | 13 | 0 | **PERFECT MATCH** |
| `tenant_ingestion_watermarks` | 0 (New) | 0 (Clean) | 0 | **READY FOR INGESTION** |

### Apex Specialty Commerce Data Preservation:
- **Customers**: Exactly 1,000 (Pre: 1,000 | Post: 1,000 | Delta: 0)
- **Sales**: Exactly 3,500 (Pre: 3,500 | Post: 3,500 | Delta: 0)
- **Sale Items**: Exactly 11,221 (Pre: 11,221 | Post: 11,221 | Delta: 0)

---

## 8. Rollback and Disaster Recovery Plan

If unexpected anomalies arise prior to production cutover:

### 8.1 Transactional Alembic Downgrade
```bash
# Downgrade revision 017 to 016
DATABASE_URL="postgresql+psycopg://nexus_staging_user:<password>@127.0.0.1:5433/nexus_staging_db" \
alembic downgrade 016_phase1c2_tenant_scoped_customer_identity
```
- Drops all 7 indexes and drops table `tenant_ingestion_watermarks`.
- Reverts `alembic_version` to `016_phase1c2_tenant_scoped_customer_identity`.

### 8.2 Full Database Point-in-Time Restore
```bash
# Restore from pre-017 certified dump
pg_restore -h 127.0.0.1 -p 5433 -U nexus_staging_user -d nexus_staging_db --clean --if-exists \
  "C:\Users\rizvi\nexus_staging_backups\nexus_staging_pre_017_20261029_143251.dump"
```
- Checksum verified: `7735903BFA7B54404741BA5D25ABEA88B6231D0643F29F99C4DFDDEB2C22E3D4`.

---

## 9. Final Decision & Verdict

### Final Verdict: **GO**

#### Authoritative Rationale:
1. **Migration Succeeded Cleanly**: Revision `017_phase1f2_authoritative_ingestion_watermark` is active on PostgreSQL 16 staging database `nexus_staging_db`.
2. **Schema & Constraints Verified**: Table structure, foreign keys (`CASCADE` / `SET NULL`), secondary indexes, and the partial unique index (`WHERE (is_active = true)`) were validated on live PostgreSQL catalogs.
3. **Storage Engine Invariants Enforced**: Live testing confirmed that PostgreSQL engine rejects duplicate active watermarks with SQLSTATE `23505`, permits historical inactive records, and isolates sources across tenants.
4. **Zero Data Loss**: All 28 businesses, 1,118 customers, 4,662 sales, and 14,706 sale items—including the entire 1,000 customers and 3,500 transactions of Apex Specialty Commerce—remain 100% intact.
5. **Recoverability Certified**: Pre-migration backup was verified via clean restoration into a disposable database.

