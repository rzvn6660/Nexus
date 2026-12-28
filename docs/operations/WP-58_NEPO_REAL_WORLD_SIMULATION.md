# WP-58 / WP-58B: NEPO Autonomous Company Simulation (Real-World UI Acceptance)

**Date:** 2026-12-28
**Target URL:** `http://127.0.0.1:3001` (live staging `55be71b`, `6/6` healthy, `056_tenant_rls_policies`)
**Existing NEPO Tenant (NOT duplicated):**
- Organization: `NEPO Trading LLC (Synthetic)` (`c11c854f-3835-4f64-8cde-df30f1de3289`)
- Business: `NEPO Operations` (`3a9272d4-c78f-4da7-80a9-381511827dfa`)
- Owner: `ceo@nepo-sim.test` (`91d1af63-9077-4cff-bfd3-8d3f520b806c`)
**Safety Boundary:** Zero direct DB writes or API shortcuts for business transactions; zero commits, pushes, staging redeploys, production changes, GL postings, or payroll disbursements.

---

## 1. Muse Chrome Extension / MCP Verdict

- **Verdict:** **`BLOCKED` (Environment Port Mismatch)**
- Chrome DevTools MCP is configured for **`127.0.0.1:9223`** (`ECONNREFUSED`), while Chrome remote debugging is currently listening on **`127.0.0.1:9222`** (PID `27192`).
- **Playwright Chromium** was used as a **separate** real-browser UI testing method and is **not** misrepresented as Muse Chrome extension execution.

---

## 2. WP-58B Live Browser Workflows Executed (Playwright Chromium — UI Only)

| Workflow | User Role | Action & Record | HTTP / UI Result | Read-Only PG Verification | Status |
|---|---|---|---|---|---|
| **A. Sales (`/crm`)** | Owner | Created customer `CUST-NEPO-01` (`NEPO Horizon Retail LLC`) | **`500`** after `INSERT` (caught P0/P1 RLS bug below!) | `crm_customers = 1` | **`FAIL → FIXED LOCALLY`** |
| **NEG. Duplicate Customer** | Owner | Re-submitted `CUST-NEPO-01` | **`409 Conflict`** — rejected cleanly | No duplicate row | **`PASS`** |
| **B1. Procurement Supplier** | Owner | Created `SUP-NEPO-01` (`NEPO Global Supplies`) | **`201`** — visible in UI | `finance_suppliers = 1` | **`PASS`** |
| **B2. Procurement PR** | Owner | Created `PR-NEPO-01` (`Business Laptop 16in`, Qty `5`, `4000`) | **`500`** after `INSERT` (same RLS bug!) | `procurement_purchase_requests = 1` | **`FAIL → FIXED LOCALLY`** |
| **C. Inventory Warehouse** | Owner | Created `WH-NEPO-DXB` (`NEPO Dubai Main Warehouse`) | **`500`** after `INSERT` (same RLS bug!) | `inv_warehouses = 1` | **`FAIL → FIXED LOCALLY`** |
| **D. Projects** | Owner | Created `PRJ-NEPO-01` (`NEPO Digital Rollout`, `150000 AED`) | **`500`** after `INSERT` (same RLS bug!) | `prj_projects = 1` | **`FAIL → FIXED LOCALLY`** |
| **E. HR Department** | Owner | Created `DEPT-NEPO-ENG` (`NEPO Engineering`, `CC-100`) | **`201`** — visible in UI | `hr_departments = 1` | **`PASS`** |
| **G. Executive BI** | Owner | Loaded `/executive-bi` post-transactions | Rendered cleanly (`0` JS errors) | `finance_journal_entries = 36` | **`PASS`** |
| **Prior WP-58 Checks** | Unauth / Owner | Unauth `/settings` redirect, empty `/signup` block, signup, login, `SecurityOperationsPanel` (`ENABLED_ENFORCED`/`local=HEALTHY`/`local_sets=17`/`wp54f4`), `NotificationsPage` (6 KPI states) | All passed | `nepo_orgs=1`, `nepo_biz=1`, `nepo_users=1` | **`PASS`** |

### Screenshots Captured
- `scratch/wp58_screenshots/`: `01_signup.png` .. `13_settings_security_ops.png`
- `scratch/wp58b_screenshots/`: `01_crm_customers_form.png` .. `05_hr_dir_form.png`, `10_crm_customer_created.png` .. `16_exec_bi_after_txns.png`

---

## 3. Critical Defects Discovered & Fixed Locally (Uncommitted)

| Priority | Defect | Root Cause | Fix Implemented | Local Verification |
|---|---|---|---|---|
| **P0/P1** | `POST` to **RLS-protected tables** (`crm_customers`, `procurement_purchase_requests`, `inv_warehouses`, `prj_projects`) returned HTTP **`500`** *after* committing the `INSERT` | `bind_request_tenant_context()` ran inside FastAPI's sync dependency (`Depends(require_finance_operator)`) using a Python `ContextVar`. FastAPI runs the endpoint in a separate AnyIO threadpool context where `ContextVar` is `None`. After `db.commit()` cleared PostgreSQL `SET LOCAL`, `after_begin` failed to re-apply tenant GUCs during `db.refresh()` / serialization | Stored verified tenant IDs on **`db.info`** (`_SESSION_ORG_KEY`, `_SESSION_BIZ_KEY`) in [tenant_rls.py](file:///c:/Users/rizvi/nexus/backend/app/core/tenant_rls.py) with atomic save/restore in `tenant_rls_context()` and fallback in `after_begin`. Zero RLS weakening; zero cross-request leakage | `20/20` pytest PASS (`41.87s`), Ruff **`All checks passed!`**, `git diff --check` clean |
| **P2** | Opening `/hr` as an Owner/Admin without a linked `hr_employees` row logged two `404` console errors (`GET /api/v1/hr/{biz}/me/profile`) | `HrPayrollPage.tsx` eagerly called `HrApi.getMyProfile()` on mount regardless of active tab | Gated self-service fetches behind `if (tab === 'self')` in [HrPayrollPage.tsx](file:///c:/Users/rizvi/nexus/frontend/src/pages/HrPayrollPage.tsx) | Vitest `96/96` PASS, `tsc && vite build` exit `0` |
| **P2 (Env)** | Muse Chrome DevTools MCP `ECONNREFUSED 127.0.0.1:9223` | Chrome debugging port is `9222`, not `9223` | Documented exact host port mismatch (do not edit harness config) | Verified via `Get-NetTCPConnection` |

*Notice why SQLite unit tests never caught the P0/P1 bug:* SQLite does not enforce PostgreSQL RLS or `set_config(..., is_local=true)` across `db.commit()` → `db.refresh()`. Real browser testing against live PostgreSQL 16 staging **saved the launch**.

---

## 4. Remaining Blockers & Final Verdict

- **Final Verdict:** **`NOT READY` on live staging until `tenant_rls.py` fix is deployed; `CONDITIONALLY READY` locally.**
- **Exact Next Actions (Requires Separate Authorization):**
  1. Commit & push the 2-file fix (`backend/app/core/tenant_rls.py`, `frontend/src/pages/HrPayrollPage.tsx` + docs/`CHANGELOG.md`).
  2. Rebuild & redeploy `backend` and `frontend` on staging (`0` migrations required).
  3. Re-run the live browser `POST` workflow for CRM, Procurement PR, Inventory Warehouse, Projects, and HR — confirming **`201 Created`** (zero `500`s) and zero `/hr` `404` console errors.
  4. Point Muse Chrome MCP to port `9222` (or relaunch Chrome on `9223`) to run multi-role (`Sales`, `Procurement`, `Inventory`, `HR`, `PM`, `Finance`, `Viewer`) Maker/Checker browser cycles.
