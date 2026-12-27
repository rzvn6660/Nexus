# WP-53B: Security Release Candidate Finalization

**Date:** 2026-12-27  
**Branch / Base Commit:** `main` @ `7a50e88ebb2b1a7d909a735ef83bdec059981db9` (WP-52D live staging commit; no commits or pushes)  
**Local Alembic Head:** `056_tenant_rls_policies (head)` (single head; **NOT applied to staging or production**)  
**Scope:** Local software-level blocker closure, non-superuser role SQL validation on disposable PG16, migration `056` repeatability audit, and staging promotion checklist.

---

## 1. Resolution of the 4 Backend Test Failures (Zero Production Weakening)

All 4 failures remaining after WP-53A were independently inspected against the production implementation and confirmed **stale pre-WP-48 / pre-WP-50S test expectations** — zero real production regressions.

| Test Case | Root Cause (Verified) | Disposition (Test Only) | Result |
|---|---|---|---|
| `test_tenant_semantic.py::test_03_kpi_availability_grounding` | Seeded cataloged SKU with `unit_cost=Decimal("0.00")` expecting `REQUIRES_COST_DATA` (pre-WP-50S `unit_cost > 0` behavior). Under WP-50S 4-state cost semantics, `EXPLICIT_ZERO_COST` on a cataloged SKU is valid (`AVAILABLE`), while `unit_cost=None` (`UNKNOWN_COST`) returns `REQUIRES_COST_DATA`. | Updated test to assert `unit_cost=None` → `REQUIRES_COST_DATA`, `unit_cost=Decimal("0.00")` → `AVAILABLE`, and `unit_cost=Decimal("40.00")` → `AVAILABLE`. | **PASS (`24/24`)** |
| `test_wp14b_org_memberships.py::test_viewer_cross_tenant_and_last_owner_protection` | Prior test removed `unassigned_2`, and this test demoted `owner_a` to `admin`; WP-48 intentionally rotates `user.token_version` on role change and last-membership removal, invalidating old JWTs (`401`). Test reused revoked pre-change JWTs. | Added `_fresh_hdr(...)` helper reading live `UserIdentity.token_version`; explicitly asserted old `owner_a` JWT returns **`401`** after demotion before re-authenticating. | **PASS (`4/4`)** |
| `test_wp14b_org_memberships.py::test_last_owner_demotion_and_removal_blocked_by_admin_or_co_owner` | Re-added `unassigned_1` (whose `token_version` had rotated in an earlier module test) and reused the stale fixture JWT; also expected legacy `403` instead of WP-48's stronger global `401` revocation after removal. | Minted fresh JWTs at current `token_version` for `owner_a` and `unassigned_1`; verified `200` while active and **`401`** immediately after removal. | **PASS (`4/4`)** |
| `test_wp17_e2e_finance_acceptance.py::test_wp17_full_end_to_end_finance_and_gl_reconciliation` | Line 581 expected `403` after removing the user's sole org membership. WP-48 rotates `token_version` on last-membership removal, returning **`401 Unauthorized`** globally. | Updated assertion to `== 401` with WP-48 revocation rationale comment. | **PASS (`1/1`)** |

---

## 2. Migration `056_tenant_rls_policies` Independent Verification

Verified on disposable PostgreSQL 16 (`nexus_wp53b_pg16`, port `15467`) executed **as non-superuser `nexus_migrator`** (with `vector` extension pre-enabled by bootstrap admin):

- **Full chain & repeatability:** `alembic upgrade head` (`001 → 056`) → `downgrade 055_inventory_cost_semantics_and_indexes` → `upgrade head` (`056`) → idempotent re-application of all 19 `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` / `DROP POLICY IF EXISTS` / `CREATE POLICY` statements succeeded with zero errors.
- **All 19 policies & ownership:** `nexus_migrator` owns **`19/19`** protected tables; `nexus_app` owns **`0/19`** protected tables.
- **`FORCE ROW LEVEL SECURITY`:** Intentionally omitted (`relforcerowsecurity=false` on all 19 tables) so non-superuser owner `nexus_migrator` retains migration and `pg_dump` visibility (verified in WP-53A against `nexus_non_super_owner`), while non-owner `nexus_app` is strictly enforced by RLS.
- **Missing context, cross-tenant CRUD & concurrency (as `nexus_app`):**
  - Missing tenant context → `0` rows on `crm_customers` (and all 19 tables in WP-53A).
  - Tenant A context → sees only `cust_a`; cross-tenant `UPDATE` and `DELETE` on `cust_b` affect `0` rows; cross-tenant `INSERT` for `(org_53b_b, biz_53b_b)` blocked with PostgreSQL SQLSTATE **`42501`**.
  - After `commit()` / pool reuse without context → `0` rows.
  - `8` threads / `32` interleaved concurrent reads returned 100% isolated rows.
- **PG16 prerequisite discovered:** Migration `002_phase5_knowledge_schema.py` runs `CREATE EXTENSION IF NOT EXISTS vector;`, which fails with `InsufficientPrivilege` under a non-superuser `nexus_migrator` unless the bootstrap admin pre-creates the extension (included in Section 3 SQL below).

---

## 3. Verified Database Role Preparation SQL (DO NOT Run Unapproved on Staging/Prod)

### 3.1 Greenfield PostgreSQL 16 Bootstrap (Verified End-to-End in `wp53b_pg16_repeatability_and_roles.py`)

Run once as cluster admin (`postgres` / RDS master) on the target database:

```sql
-- 1. Pre-provision pgvector extension required by migration 002 (requires admin/superuser)
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Create strictly non-superuser, non-bypass roles (replace placeholders from secret manager)
CREATE ROLE nexus_migrator LOGIN PASSWORD '<MIGRATOR_STRONG_PASSWORD>'
    NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;

CREATE ROLE nexus_app LOGIN PASSWORD '<APP_STRONG_PASSWORD>'
    NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;

-- 3. Grant minimal database/schema rights
GRANT CONNECT ON DATABASE <DB_NAME> TO nexus_migrator, nexus_app;
GRANT USAGE, CREATE ON SCHEMA public TO nexus_migrator;
GRANT USAGE ON SCHEMA public TO nexus_app;

-- 4. Default DML-only privileges for future tables/sequences created by nexus_migrator
ALTER DEFAULT PRIVILEGES FOR ROLE nexus_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nexus_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nexus_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO nexus_app;
```

### 3.2 Existing Staging Database Transition (Review Before Authorized Rollout — NOT Executed)

When transitioning an existing DB currently owned by `nexus_staging_user` at migration `055`:

```sql
-- Transfer existing tables & sequences from legacy owner to nexus_migrator (do NOT give ownership to nexus_app!)
REASSIGN OWNED BY nexus_staging_user TO nexus_migrator;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO nexus_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO nexus_app;
REVOKE CREATE ON SCHEMA public FROM nexus_app;
```

*(Note: verify `REASSIGN OWNED` does not affect built-in/extension objects owned by `postgres`; test on a restored copy of the staging dump first.)*

### 3.3 Post-Provision Verification Queries

```sql
SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole
FROM pg_roles
WHERE rolname IN ('nexus_migrator', 'nexus_app')
ORDER BY rolname;
-- Expect: BOTH rows (false, false, false, false)

SELECT count(*) AS app_owned_rls_tables
FROM pg_tables
WHERE schemaname = 'public'
  AND tableowner = 'nexus_app'
  AND tablename IN (
    'hr_employees','hr_employment_contracts','hr_payroll_periods','hr_payroll_runs','hr_payslips',
    'apv_workflows','apv_instances','apv_decisions','ntf_outbox','ntf_inbox',
    'procurement_purchase_requests','crm_customers','crm_contracts','prj_projects',
    'inv_warehouses','bi_saved_reports','finance_loan_facilities','finance_equity_stakeholders',
    'finance_journal_entries'
  );
-- Expect: 0
```

---

## 4. Concrete Staging Promotion Checklist (Requires Separate Authorization)

- [ ] **`ALLOWED_HOSTS`:** Set explicit non-wildcard host list on staging `backend` (e.g., `ALLOWED_HOSTS=localhost,127.0.0.1,backend,<staging-hostname>`). Note: `create_application()` fails closed in production if empty/wildcarded.
- [ ] **`CORS`:** Confirm `BACKEND_CORS_ORIGINS` contains only explicit staging origin(s) (no `*`; wildcard is also stripped automatically in staging & production).
- [ ] **`API_DOCS_ENABLED`:** Leave unset or `false` on staging; confirm `/docs`, `/redoc`, and `/openapi.json` return `404` and `/` returns `"docs": null`.
- [ ] **Database roles & credentials:** Provision `nexus_migrator` (migration/backup) and `nexus_app` (`NOSUPERUSER NOBYPASSRLS` runtime); store secrets outside Git; test Section 3.2 ownership transfer on a disposable restore copy **first**; point `backend` and `scheduler` `DATABASE_URL` to `nexus_app`.
- [ ] **Encryption keys:** Verify `NEXUS_BACKUP_ENCRYPTION_KEY` is stored outside the repo; confirm `field_encryption.external_kms_verified` remains honestly `false` until a managed KMS (`AWS`/`GCP`/`Vault`) is provisioned.
- [ ] **Pre-migration encrypted backup:** Take coordinated DB (`pg_dump -F c` as `nexus_migrator`) + persistent volume backup, encrypt with AES-256-GCM, record SHA-256 manifest, and restore-test into a disposable PG16 DB before migrating.
- [ ] **Migration `056` execution:** Confirm staging revision `055`, run `alembic upgrade head` **as `nexus_migrator`**, verify single head `056_tenant_rls_policies`.
- [ ] **Post-deploy health & safety checks:** Verify `/api/health/operations` reports:
  - `migration.revision = "056_tenant_rls_policies"`
  - `rls_policy_layer.app_role_non_bypass = true`
  - `rls_policy_layer.enforcement_verified_runtime = true`
  - `api_docs.exposed = false`
  - `allowed_hosts.restricted = true`
  - `scheduler.enabled = false`, `external_llm.configured = false`
  - `backup_destination.offsite_verified = false`, `worm_verified = false` (truthful until provisioned)
- [ ] **Rollback:**
  1. Restore prior verified application containers (`7a50e88`).
  2. As `nexus_migrator`: `alembic downgrade 055_inventory_cost_semantics_and_indexes` (drops all 19 policies & disables RLS without touching rows).
  3. Restore from pre-migration encrypted backup set only if unexpected DB state occurred.

---

## 5. Final Verification & Test Evidence

- **Backend 18-file security & regression batch (post-edit):**
  Command: `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_tenant_semantic.py backend\tests\test_wp14b_org_memberships.py backend\tests\test_wp17_e2e_finance_acceptance.py backend\tests\test_wp53_enterprise_security.py backend\tests\test_wp52a_hr_payroll_privacy.py backend\tests\test_wp51_workflow_reliability.py backend\tests\test_wp50_release_blocker_closure.py backend\tests\test_wp50r_remediation_and_journeys.py backend\tests\test_wp50s_cost_integrity_and_closure.py backend\tests\test_wp50t_release_prep.py backend\tests\test_wp48_security_saas_dr.py backend\tests\test_auth_security.py backend\tests\test_config.py backend\tests\test_sec01_finance_bi_auth.py backend\tests\test_sec02_tenant_context_isolation.py backend\tests\test_security_abuse_phase23_6.py backend\tests\test_security_observability_phase32.py backend\tests\test_continuous_scheduler_phase29.py -q --no-header --tb=short`
  Result: **`166 passed, 0 failed, 96 warnings in 89.01s`**.
- **Reconciled full `228/228` backend repository suite (`2,365` unique cases, combining WP-53A JUnit XMLs + WP-53B re-run of the 4 flipped failures):**
  **`2,177 passed, 0 failed, 188 skipped, 0 errors, 0 timeouts`** (`188` skipped require live PG / Playwright / cloud KMS env vars).
- **Disposable PG16 Role SQL & Repeatability Drill (`wp53b_pg16_repeatability_and_roles.py`):**
  Result: **`WP53B_PG16_NON_SUPERUSER_MIGRATOR_APP_AND_REPEATABILITY_VERIFIED`** (exit `0`, `33s`).
- **Frontend:** Vitest **`20/20` files / `96/96` tests passed** (`24.97s`), `tsc --noEmit` exit `0`, `vite build` **`✓ built in 18.40s`** (`dist/assets/index-DjzcCGZ3.js` `143.05 kB`).
- **Ruff (`--select F,W293`):** Zero errors on WP-53B edited lines (`test_wp14b_org_memberships.py` and `test_wp17_e2e_finance_acceptance.py` checked cleanly below; `test_tenant_semantic.py` has 9 pre-existing `F401`/`F841` unused imports/vars outside lines 234–260, left untouched).

---

## 6. Final Verdict

| Scope | Verdict | Rationale |
|---|---|---|
| **Security Release Candidate (Software Level)** | **GO** | Zero software-level test failures remaining across `228/228` backend files (`2,177 passed, 0 failed, 188 infra-skipped`), PG16 non-superuser `nexus_migrator`/`nexus_app` + `056` repeatability verified, `96/96` Vitest + `tsc` + `vite build` green, single head `056_tenant_rls_policies`. |
| **Controlled Staging Promotion** | **CONDITIONAL (GO once prerequisites met)** | Requires separate authorization to execute the Section 4 checklist (`nexus_migrator`/`nexus_app` role split + ownership transfer rehearsal, explicit `ALLOWED_HOSTS`, encrypted backup + restore test, migration `056`, and `/api/health/operations` attestation). |
| **Accounting / GL Activation** | **NO-GO** | Intentionally disabled; zero GL postings created. |
| **Production** | **NO-GO** | External cloud KMS (`external_kms_verified=false`), offsite immutable WORM backup (`offsite_verified=false`, `worm_verified=false`), central SIEM forwarding/alerting, WAF/edge rate limiting, and staging soak at `056` are pending. |
| **Public SaaS** | **NO-GO** | All Production blockers plus verified PII encryption backfill, tenant-isolated key custody, and independent external penetration/compliance audit. |

**Strict boundaries honored:** Local work & disposable PG16 only; zero staging/production modifications, zero commits/pushes, `HEAD` unchanged at `7a50e88`, all prior WP-52D/WP-53/WP-53A files and `107` unrelated untracked files preserved, accounting/GL/scheduler/LLM disabled, WP-54 not started.
