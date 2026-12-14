# NEXUS WP-5A — Integration & Migration Readiness Audit

**Date:** 2026-12-14
**Branch / HEAD:** `main` @ `aed2047` (`feat: implement commercial and purchasing workflows`)
**Audit Mode:** Strictly read-only (no staging/production changes, no migrations applied, no container restarts, scheduler dormant)

---

## Overall Decision: **NO-GO FOR STAGING DEPLOYMENT (Conditional on 2 P0 CI Fixes)**

All WP-4A through WP-4E functional workflows, accounting integrity controls, RBAC/tenant isolation, and frontend builds pass. However, **staging deployment is blocked (NO-GO)** until two hardcoded Alembic revision assertions (`041_finance_ws1_fx_tax_accruals` -> `042_commercial_and_purchasing_workflows`) are updated so `NEXUS CI` returns green on `main`, and staging Docker containers are brought back online to execute `alembic upgrade head`.

---

## 1. Git, CI & Baseline Verification

| Check | Result | Evidence |
| --- | --- | --- |
| **HEAD & Alignment** | `aed2047` on `main`; 22 pre-existing untracked entries preserved | `git log -n 8 --oneline`, `git status --short` |
| **WP-4A (`20ef00e`) CI** | **SUCCESS** (Run `49255913807`) | `gh run list --limit 5` |
| **WP-4B (`f5446d5`) CI** | **SUCCESS** (Run `49259318953`) | `gh run list --limit 5` |
| **WP-4C (`664372f`) CI** | **SUCCESS** (Run `49273332378`) | `gh run list --limit 5` |
| **WP-4D (`a640062`) CI** | **SUCCESS** (Run `49282387825`) | `gh run list --limit 5` |
| **WP-4E (`aed2047`) CI** | **FAILURE** (Run `49289563305`) — failed on `test_pg_01` & `test_alembic_full_migration_chain` | `gh run view 49289563305 --log-failed` |

---

## 2. Migration Readiness (`041` → `042`)

- **Alembic Head & Chain:** `041_finance_ws1_fx_tax_accruals -> 042_commercial_and_purchasing_workflows (head)` verified cleanly via `alembic heads` and `alembic history -r 040_finance_r5_essential_accounting:head`.
- **Model Registration:** `backend/app/models/finance/commercial.py` is exported in `backend/app/models/finance/__init__.py` and registered on `Base.metadata` (loaded by `backend/alembic/env.py`).
- **Non-Destructive DDL:** `042_commercial_and_purchasing_workflows.py` creates 8 new `finance_*` tables with PostgreSQL `SET LOCAL lock_timeout = '3000ms'` and clean `downgrade()` dropping only those 8 tables.
- **P0 Migration Test Blockers:**
  1. `backend/tests/test_config.py::test_alembic_full_migration_chain` rejects `042_commercial_and_purchasing_workflows` because its expected revision tuple stops at `041_finance_ws1_fx_tax_accruals`.
  2. `backend/tests/test_postgres_integration_phase30.py::test_pg_01_migration_and_pgvector_compatibility` asserts `head == '041_finance_ws1_fx_tax_accruals'`.

---

## 3. API, RBAC & Frontend Integration Verification

| Workflow Area | Backend Router & RBAC | Frontend Integration & Business Selection |
| --- | --- | --- |
| **GL Financial Statements & Trial Balance (WP-4A)** | `finance.router` (`116` routes, all RBAC-enforced) | `FinanceBrainPage.tsx` (`?tab=financial_statements`) + `GLFinancialStatementsWorkspace.tsx`; explicit `!businessId` guard |
| **Business Selection Hardening (WP-4B)** | Backend `business_id` / `require_finance_*` authoritative | `activeBusiness.ts` centralized; `biz-pilot-001`, `APEX_TENANT_ID`, `biz_default`, `biz_demo_b1ee8ed1` removed |
| **Customers, Products & Suppliers (WP-4C)** | `finance.router` CRUD (`GET/POST/PATCH` + duplicate `409` checks) | `MasterDataWorkspace.tsx` (`?tab=master_data`) + `SearchableSelect` integration |
| **Payment Queues & Allocations (WP-4D)** | `GET /invoice-payments`, `GET /bill-payments`, `POST /*/allocate-draft` | `PaymentQueueAndAllocationPanel.tsx` replaces manual `Staged Payment ID` inputs |
| **Commercial & Purchasing + 3-Way Match (WP-4E)** | `commercial.router` mounted at `/api/v1/commercial` (`require_finance_read` router dependency) | `CommercialPurchasingWorkspace.tsx` (`?tab=commercial`) with Sales, Purchasing, and 3-Way Match tabs |

---

## 4. Test Results & Unexecuted Coverage

- **Local Full Backend Suite** (`pytest --ignore=tests/e2e -q`): **2,084 passed, 1 failed, 179 skipped** (`test_config.py::test_alembic_full_migration_chain` failed; 179 PostgreSQL-required tests skipped locally).
- **CI Run `49289563305` (`aed2047`)**:
  - Ordinary backend suite: **2,196 passed, 1 failed, 4 skipped** (`test_alembic_full_migration_chain`).
  - PostgreSQL 16 integration: **62 passed, 1 failed** (`test_pg_01_migration_and_pgvector_compatibility`).
- **Frontend Unit Tests** (`node --test`): **13 passed, 0 failed** (`wp4a` 4/4, `wp4b` 3/3, `wp4c` 2/2, `wp4d` 2/2, `wp4e` 2/2).
- **Frontend TypeScript & Build:** `npm run type-check` and `npm run build` **passed** (`0` errors).
- **Unexecuted Locally (Playwright E2E):** `backend/tests/e2e/test_wp1_browser_e2e.py`, `test_wp4a_financial_statements_e2e.py`, `test_wp4c_master_data_e2e.py`, `test_wp4d_payment_queues_e2e.py`, and `test_wp4e_commercial_e2e.py` remain unexecuted locally because live E2E frontend/backend servers (`127.0.0.1:4173` / `127.0.0.1:8101`) are offline.

---

## 5. Accounting Integrity & Security Findings

- **No Duplicate GL Postings:** Quotation → Sales Order → Invoice and PO → GRN → Vendor Bill conversions create `DRAFT` subledger documents only and block duplicate conversions (`converted_sales_order_id`, `converted_invoice_id`, `converted_bill_id`).
- **Over-Allocation & Mismatch Safeguards:** Multi-document payment allocation enforces `sum <= total_amount`, `amount <= balance_due`, and single currency; Three-Way Match returns `EXCEPTION` / `WARNING` with `auto_approved=False`.
- **Tenant Isolation & Maker/Checker SoD:** Verified `401` unauthenticated, `403` cross-tenant, `403` Viewer writes, and `403` Maker self-approval across WP-4A–WP-4E tests.

---

## 6. Staging Deployment Configuration & Prerequisites

- **Staging Config (`infra/staging/docker-compose.staging.yml` & `infra/staging/staging.env`):** PostgreSQL 16 (`nexus_postgres_staging_r7_data`), `REQUIRE_POSTGRES=true`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_INTERVAL_SECONDS=300`.
- **Exact Deployment Prerequisites:**
  1. **P0:** Update `tests/test_config.py` and `tests/test_postgres_integration_phase30.py` to include `042_commercial_and_purchasing_workflows` as head and achieve green `NEXUS CI`.
  2. **P0:** Start staging Docker stack (currently offline post host restart), take pre-migration encrypted backup, and run `alembic upgrade head` (`041` → `042`) on `nexus_staging_db`.
  3. **P1:** Run Playwright E2E suite against live staging/E2E servers and keep `CONTINUOUS_SCHEDULER_ENABLED=false` until explicitly authorized.
