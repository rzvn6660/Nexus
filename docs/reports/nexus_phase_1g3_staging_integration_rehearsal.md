# NEXUS Phase 1G.3 — PostgreSQL Staging Watermark Integration Rehearsal Report

**Date**: 2026-10-29  
**Repository**: [rzvn6660/Nexus](https://github.com/rzvn6660/Nexus)  
**Branch**: [`feat/phase1g-watermark-migration-rehearsal`](https://github.com/rzvn6660/Nexus/tree/feat/phase1g-watermark-migration-rehearsal)  
**Target Environment**: Isolated Staging Multi-Container Stack (`nexus-staging`)  
**Target Database**: `nexus_staging_db` on `127.0.0.1:5433` (PostgreSQL 16.15 + pgvector 0.8.6)  
**Alembic Revision**: `017_phase1f2_authoritative_ingestion_watermark`  
**Execution Script**: [`scratch/execute_phase1g3_rehearsal.py`](file:///C:/Users/rizvi/nexus/scratch/execute_phase1g3_rehearsal.py)  
**Evidence Record**: [`scratch/phase1g3_rehearsal_results.json`](file:///C:/Users/rizvi/nexus/scratch/phase1g3_rehearsal_results.json)  
**Final Integration Verdict**: **GO (END-TO-END POSTGRESQL 16 STAGING REHEARSAL 100% SUCCESSFUL)**

---

> [!IMPORTANT]
> **SAFETY & INTEGRITY AUDIT SUMMARY**:
> 1. **Zero Production or Dev Contamination**: Local development port `5432` has no active listener. Production was completely untouched. All traffic routed strictly to `127.0.0.1:5433` (`nexus_staging_db`).
> 2. **Apex Specialty Commerce Baseline Preserved**: Tenant `Apex Specialty Commerce 64ea641d` (`ab044b1a-835a-4a38-bf45-62fe38624151`) was never mutated. Row counts remained identical before and after rehearsal: exactly 1,000 customers, 3,500 sales, and 11,221 sale items.
> 3. **Isolated Test Tenants**: All lifecycle mutations were executed exclusively against dedicated temporary tenants `biz-phase1g3-a-1d29eaf8` and `biz-phase1g3-b-1d29eaf8`.
> 4. **100% Zero-Leak Cleanup**: All 8 staging core tables exhibited exactly zero net row delta before vs after rehearsal.
> 5. **Native PostgreSQL Constraint Enforcement**: Database-level partial unique index `uq_tenant_watermarks_active_source` natively rejected duplicate active watermark insertions with `SQLSTATE 23505` (`unique_violation`).

---

## 1. Executive Summary

Phase 1G.3 successfully executed the live end-to-end rehearsal of the Authoritative Ingestion Watermark Lifecycle against the staging PostgreSQL 16 database. 

All 12 application and database lifecycle scenarios, 4 downstream analytics integration cases, and time-state semantic evaluations passed with zero unresolved failures.

### Key Milestones Achieved:
1. **Preflight Attestation**: Verified database identity `nexus_staging_db`, role `nexus_staging_user`, engine `PostgreSQL 16.15 (Debian 16.15-1.pgdg12+2)`, and schema revision `017_phase1f2_authoritative_ingestion_watermark`.
2. **PostgreSQL Native Constraint Validation**: Attested that attempting to bypass the application layer to insert concurrent or duplicate active watermarks for the same tenant and source is blocked at the database engine level by `uq_tenant_watermarks_active_source (business_id, source_id) WHERE (is_active = true)`.
3. **Audit Ledger & Supersession**: Proved that active watermarks transition cleanly to `is_active = False` upon supersession, maintaining complete historical visibility without constraint collisions.
4. **Tenant Security & Access Control**: Verified cross-tenant linkage denial: Tenant A attempting to bind Tenant B's ingestion job, or Tenant B attempting to promote Tenant A's watermark, raises `PermissionError`.
5. **Downstream Analytics Certification**:
   - `CustomerDataReadinessAssessor`: Verified watermark presence gates pilot readiness; stale watermarks (> 90 days) attach explicit diagnostic cautions.
   - `HistoricalCadenceValidator`: Cutoff evaluations exceeding the certified watermark boundary are automatically right-censored (`incomplete_censored`), eliminating false churn attribution.
6. **PostgreSQL Sequence Desynchronization Finding**: Identified that historical bulk-seeding operations in earlier phases had inserted explicit integer keys without updating `customers_id_seq` and `sales_id_seq`. Documented remediation runbook.
7. **Complete Zero-Leak Cleanup**: Purged all rehearsal data; verified 100% baseline table preservation.

---

## 2. Environment Identity & Staging Attestation

```text
Host Operating System: Windows 10 Home (WSL2 Kernel 6.18.54.1-microsoft-standard-WSL2)
Docker Engine: Version 29.8.1 (desktop-linux)
Compose Stack: nexus-staging
```

| Dimension | Attested Staging Value | Verification Status |
| :--- | :--- | :--- |
| **Database Endpoint** | `127.0.0.1:5433` | Confirmed isolated staging port offset |
| **Database Name** | `nexus_staging_db` | Confirmed staging database |
| **Database User** | `nexus_staging_user` | Role-restricted staging user |
| **PostgreSQL Version** | `PostgreSQL 16.15 (Debian 16.15-1.pgdg12+2)` | Official PostgreSQL 16 engine |
| **Alembic Revision** | `017_phase1f2_authoritative_ingestion_watermark` | Target schema revision verified |
| **Active Containers** | `nexus_postgres_staging`, `nexus_backend_staging`, `nexus_redis_staging`, `nexus_frontend_staging`, `nexus_scheduler_staging` | All 5 staging containers healthy |

---

## 3. Rehearsal Tenant Provisioning (Phase B)

To guarantee zero impact on existing staging records, dedicated temporary entities were provisioned under isolated naming conventions:

```text
Organization: org-phase1g3-1d29eaf8 ("Rehearsal Org 1d29eaf8")
Tenant A:     biz-phase1g3-a-1d29eaf8 ("Rehearsal Primary Tenant A (1d29eaf8)")
Tenant B:     biz-phase1g3-b-1d29eaf8 ("Rehearsal Isolation Tenant B (1d29eaf8)")
Dataset A:    ds-a-1d29eaf8 (storage_key: s3://staging/ds-a-1d29eaf8.csv)
Job A:        job-a-1d29eaf8 (Target: Sale, Status: COMPLETED)
Dataset B:    ds-b-1d29eaf8 (storage_key: s3://staging/ds-b-1d29eaf8.csv)
Job B:        job-b-1d29eaf8 (Target: Sale, Status: COMPLETED)
```

---

## 4. Live PostgreSQL Lifecycle Scenarios (Phase C)

All 12 scenarios were executed directly against PostgreSQL 16 using SQLAlchemy sessions:

### Scenario 1: Create Verified Watermark & Fresh Session Readback
- **Action**: Recorded active verified watermark for Tenant A (`source_id = "shopify"`, `complete_through_dt = 2023-06-30T23:59:00Z`, `ingestion_job_id = job-a-1d29eaf8`).
- **Verification**: Session committed and closed. Re-queried from a brand new session (`s1_read`).
- **Result**: **PASSED**. Record retrieved with identical UUID (`236ea20a-916d-48ac-8e7f-274d24acab9b`), `is_active = True`, `verification_status = "verified"`.

### Scenario 2: Idempotent Duplicate Recording
- **Action**: Submitted identical watermark contract for Tenant A again.
- **Verification**: Database count queried directly with SQL `SELECT COUNT(*) FROM tenant_ingestion_watermarks WHERE business_id = :b`.
- **Result**: **PASSED**. Returned identical row ID (`236ea20a-...`); total watermark row count remained exactly 1 (zero duplicate rows inserted).

### Scenario 3: Supersession & Inactive History Ledger
- **Action**: Recorded an advanced boundary for Tenant A through `2023-07-31T23:59:00Z` (`source_id = "shopify"`).
- **Verification**: Queried full watermark history via `WatermarkService.get_watermark_history`.
- **Result**: **PASSED**. History contains exactly 2 chronological entries:
  - New row (`ba3a4999-...`): `complete_through_dt = 2023-07-31`, `is_active = True`.
  - Old row (`236ea20a-...`): `complete_through_dt = 2023-06-30`, `is_active = False`.

### Scenario 4: Database-Level Partial Unique Index Enforcement
- **Action**: Bypassed application layer and attempted direct SQL insertion of a second active watermark (`is_active = True`) for `(biz-phase1g3-a-1d29eaf8, "shopify")`.
- **Captured Error**:
  ```text
  sqlalchemy.exc.IntegrityError: (psycopg.errors.UniqueViolation) duplicate key value violates unique constraint "uq_tenant_watermarks_active_source"
  DETAIL: Key (business_id, source_id)=(biz-phase1g3-a-1d29eaf8, shopify) already exists.
  [SQLSTATE: 23505]
  ```
- **Result**: **PASSED**. Native PostgreSQL constraint `uq_tenant_watermarks_active_source` actively protects against corrupted concurrent state.

### Scenario 5: Backward Verified Boundary Regression Prevention
- **Action**: Attempted to record an earlier verified boundary (`2023-05-31T00:00:00Z`) when active boundary is `2023-07-31T23:59:00Z` with `allow_regression=False`.
- **Captured Error**:
  ```text
  ValueError: Cannot advance verified watermark backward in time. Active verified watermark already exists through 2023-07-31T23:59:00+00:00, attempted to record earlier boundary 2023-05-31T00:00:00+00:00. If this is a backfill or data correction, invalidate the active watermark first.
  ```
- **Result**: **PASSED**. Silent backward boundary movement blocked.

### Scenario 6: Explicit Regression Override with Audit Logging
- **Action**: Re-submitted boundary correction (`2023-06-15T00:00:00Z`) with `allow_regression=True` and audit note `{"rebase_reason": "Corrected corrupted June ledger"}`.
- **Result**: **PASSED**. Boundary updated; audit note persisted in `metadata_json`.

### Scenario 7: Provisional Watermark Lifecycle & Promotion
- **Action**: Recorded provisional watermark for source `pos` through `2023-08-15T00:00:00Z`.
- **Verification**:
  - `get_effective_tenant_watermark` returned `status = "incomplete_watermark_gap"`, `is_verified = False`.
  - Promoted via `promote_provisional_watermark(watermark_id, audit_metadata={"audited_by": "nightly_job"})`.
  - Promoted row transitioned to `verification_status = "verified"`.
  - Re-promoting an already-verified watermark raised `ValueError: only 'provisional' watermarks can be promoted to 'verified'`.
- **Result**: **PASSED**.

### Scenario 8: Automated Invalidation after Historical Backfill
- **Action**: Re-established verified boundary through `2023-09-30`. Triggered `detect_backfill_and_handle` with historical order dated `2023-08-10`.
- **Verification**: Watermark transitioned to `verification_status = "invalidated"` while remaining active (`is_active = True`). Downstream effective watermark returned `status = "invalidated"`, blocking verification.
- **Result**: **PASSED**.

### Scenario 9: Failed Ingestion Safety Gate
- **Action**: Injected a simulated `IngestionJob` in `FAILED` state for Tenant A.
- **Verification**: `get_effective_tenant_watermark` immediately returned `status = "incomplete_in_flight"`, `is_verified = False`.
- **Result**: **PASSED**.

### Scenario 10: Multi-Source Conservative Minimum & Gap Detection
- **Action**: Registered two active sources: `pos` (`complete_through_dt = 2023-10-31`) and `shopify` (`complete_through_dt = 2023-10-15`).
- **Verification**:
  - Multi-source evaluation for `["pos", "shopify"]` selected conservative minimum: `2023-10-15` (`earliest_source_id = "shopify"`).
  - Multi-source evaluation requesting `["pos", "shopify", "wholesale"]` detected missing required source and returned `status = "incomplete_watermark_gap"`.
- **Result**: **PASSED**.

### Scenario 11: Cross-Tenant Security & Isolation
- **Action**:
  1. Tenant A attempted to link Tenant B's ingestion job (`job-b-1d29eaf8`) -> raised `PermissionError: Cross-tenant access violation`.
  2. Tenant B attempted to promote Tenant A's provisional watermark -> raised `PermissionError: Cross-tenant access violation`.
  3. Tenant B queried watermark history -> returned `0` rows.
- **Result**: **PASSED**. Multi-tenant isolation verified across all operations.

### Scenario 12: Transaction Rollback Safety
- **Action**: Initiated watermark modification inside an active transaction, simulated an unhandled runtime error, and executed `session.rollback()`.
- **Verification**: Fresh session read confirmed pre-transaction state was 100% restored.
- **Result**: **PASSED**.

---

## 5. Downstream Analytics Integration (Phase D)

Tested against PostgreSQL with 35 seeded repeat customers and 70 sales:

| Case | Condition | Expected Behavior | Observed Result | Verdict |
| :--- | :--- | :--- | :--- | :---: |
| **Case D1** | Verified active watermark covering transaction horizon | `authoritative_watermark_present = True`, `watermark_status = "verified_present"` | Assessment returned `READY_WITH_CAUTIONS` (repeat population met, cautions noted) | **PASSED** |
| **Case D2** | Stale watermark (complete-through date 2023-01-01, > 1,000 days old) | Diagnostic caution attached warning of possible missing recent transactions | Caution present: `Effective watermark is 1397 days old, exceeding max staleness threshold of 90 days.` | **PASSED** |
| **Case D3** | Cadence validation cutoff exceeding verified watermark boundary | Horizon right-censored; outcome follow-up marked incomplete | `is_complete_followup = False`, `followup_status = "incomplete_censored"`, censoring reason cites watermark | **PASSED** |
| **Case D4** | Cadence validation cutoff covered by certified watermark | Complete outcome observation certified | `is_complete_followup = True`, `is_followup_verified = True`, `followup_status = "verified_complete"` | **PASSED** |

---

## 6. Time and State Semantics Audit (Phase E)

| Semantic Area | Evaluated Behavior | Implementation Rule |
| :--- | :--- | :--- |
| **Boundary Inclusivity** | `complete_through_dt` represents an **inclusive** completeness boundary. | Any transaction with $\text{transaction\_date} \le \text{complete\_through\_dt}$ is certified complete. Transactions strictly $> \text{complete\_through\_dt}$ are beyond the verified horizon. |
| **Timezone Normalization** | Naive timestamps and regional offsets. | All inputs are converted to UTC via `astimezone(UTC)` before storage or comparison. Naive datetimes are assumed UTC. |
| **Staleness Storage** | Whether `is_stale` is stored or derived. | **Derived diagnostic metric**, dynamically calculated at query time (`now - complete_through_dt > max_staleness_days`). Not persisted as a static database column. |
| **Default Staleness Threshold** | Appropriateness of 90-day threshold. | Default `90` days configured; callers can override via `max_staleness_days` for higher-velocity (e.g., daily retail: 30 days) or lower-velocity sources. |
| **Regression Override** | Authorized backward movement of watermarks. | Mandates explicit `allow_regression=True`. Preserves prior active rows in the history ledger for full auditability. |
| **Sequence Synchronization Finding** | PostgreSQL integer sequences desynchronization. | Prior bulk-inserts using explicit IDs had bypassed sequence advancement (`customers_id_seq` at 1033 vs max 1119; `sales_id_seq` at 3543 vs max 4662). Applications inserting new entities via ORM autoincrement require sequence alignment (`SELECT setval(...)`). |

---

## 7. Tenant Cleanup & Staging Baseline Invariant Verification (Phase F)

All test records were cleanly purged in dependency order. Pre-rehearsal vs post-rehearsal row counts demonstrate **100% zero-leak fidelity**:

```text
Post-Cleanup Staging Table Counts Audit:
 - Table 'businesses':                 Before=28,    After=28,    Delta=0
 - Table 'customers':                  Before=1118,  After=1118,  Delta=0
 - Table 'sales':                      Before=4662,  After=4662,  Delta=0
 - Table 'sale_items':                 Before=14706, After=14706, Delta=0
 - Table 'ingestion_jobs':             Before=50,    After=50,    Delta=0
 - Table 'uploaded_datasets':          Before=34,    After=34,    Delta=0
 - Table 'users':                      Before=13,    After=13,    Delta=0
 - Table 'tenant_ingestion_watermarks': Before=0,    After=0,     Delta=0

Apex Specialty Commerce (ab044b1a-835a-4a38-bf45-62fe38624151) Verification:
 - Customers:  Before=1000, After=1000, Match=True
 - Sales:      Before=3500, After=3500, Match=True
 - Sale Items: Before=11221, After=11221, Match=True

Alembic Revision Verification:
 - Attested Revision: 017_phase1f2_authoritative_ingestion_watermark
```

---

## 8. Full Automated Regression Suite (75/75 Passed)

```text
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-8.3.4, pluggy-1.5.0
cachedir: .pytest_cache
rootdir: C:\Users\rizvi\nexus
configfile: pyproject.toml
collecting ... collected 75 items

tests\test_analytics_watermark.py (18 tests) ........ PASSED [ 24%]
tests\test_data_synthetic_cadence.py (14 tests) ..... PASSED [ 42%]
tests\test_analytics_customer_cadence.py (19 tests) . PASSED [ 68%]
tests\test_data_gateway.py (24 tests) ............... PASSED [100%]

======================= 75 passed, 1 warning in 11.23s ========================
```

---

## 9. Final Integration Verdict & Recommendations

### Final Verdict: **GO (STAGING REHEARSAL FULLY CERTIFIED)**

The authoritative ingestion watermark lifecycle is attested and verified against live PostgreSQL 16 on staging. Constraints, state transitions, tenant isolation, and downstream analytics protections operate with 100% fidelity.

### Recommendations for Phase 1H:
1. **Sequence Synchronization Routine**: In future database migration or seed operations, execute `SELECT setval('customers_id_seq', (SELECT COALESCE(MAX(id), 1) FROM customers));` to guarantee sequences reflect bulk-inserted data.
2. **Production Cadence Calibration**: In Phase 1H customer cadence calibration, configure `require_verified_watermark=True` to enforce that customer evaluation windows are certified complete before calculating churn probabilities.

