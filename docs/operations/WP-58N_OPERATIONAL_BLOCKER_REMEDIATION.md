# WP-58N — NEPO Operational Blocker Investigation and Remediation

**Date:** 2026-12-28
**Verdict:** `CONDITIONALLY READY`
**Baseline:** `7efa16fcbf506ccc2a81f030c5f60119ca1f7216` (staging running `7efa16f`, migration `056_tenant_rls_policies`, `6/6` healthy)
**Scope:** Local code remediation and regression testing only. No commits, pushes, backups, deployments, staging/prod DB writes, GL postings, payments, payroll disbursements, scheduler, or external LLM activations.

---

## 1. Blocker Matrix

### Blocker 1 — Procurement Approvals (`PR-NEPO-02` → `0` `apv_instances`) — HIGHEST PRIORITY
- **Root cause (two compounding causes):**
  1. **Code defect:** `ProcurementService.transition_pr(..., action="submit")` in `backend/app/services/procurement_service.py` only set `pr.status = SUBMITTED` and `pr.submitted_at = now`. It never called the universal approval engine (`submit_module_record`) to create a `PENDING` `apv_instances` record; `authorize_and_record_module_approval` was only invoked later on `approve`.
  2. **Configuration gap (staging DB):** Read-only `psql` confirmed `apv_workflows` has **`0` rows** for `NEPO Operations` (`3a9272d4-c78f-4da7-80a9-381511827dfa`) and **`0` rows globally**.
- **Files changed:**
  - `backend/app/services/procurement_service.py`
  - `backend/tests/test_wp51_workflow_reliability.py` (updated stale manual `POST /instances` calls after PR `submit` to assert auto-creation + `409 Conflict` on duplicate manual submit)
  - `backend/tests/test_wp58n_operational_blockers.py` (new)
- **Fix implemented:**
  - On `action="submit"`, checks for an existing `PENDING` `ApprovalInstance` for `(business_id, "PURCHASE_REQUEST", pr.id)` (never creates duplicates).
  - If none exists, calls `ApprovalEngineService.resolve_matching_workflow(...)` for `PROCUREMENT / PURCHASE_REQUEST`.
  - When an active workflow matches, atomically calls `submit_module_record(...)` to create exactly one `PENDING` `ApprovalInstance` in the same transaction (never auto-approves).
  - When no workflow matches, stays backward-compatible (`SUBMITTED` without error; Maker/Checker remains enforced on `/approve`).
  - Records `approval_instance_id` (or `null`) in the `PR_SUBMIT` audit event `change_summary`.
- **Tests & results:**
  - `test_wp58n_operational_blockers.py`: `test_blocker1_pr_submit_without_workflow_is_backward_compatible` & `test_blocker1_pr_submit_with_active_workflow_creates_single_pending_instance` — **PASS** (including cross-tenant isolation confirming Tenant B PR does not match Tenant A's workflow).
  - `test_wp51_workflow_reliability.py`: **3/3 PASS** (including `409 Conflict` proving duplicate approval instances cannot be created after `submit`).
- **Browser verification evidence:** Not re-run on live staging `http://127.0.0.1:3001` because deployment is unauthorized under WP-58N.
- **Remaining risks:** Even after deploying this code, `NEPO Operations` still requires an active `PROCUREMENT / PURCHASE_REQUEST` workflow to be published via `/approvals` UI before newly submitted PRs enter `/approvals`. Existing `PR-NEPO-02` was submitted prior to any workflow and was not mutated.

---

### Blocker 2 — Inventory Product Creation
- **Root cause:** `POST /api/v1/finance/{business_id}/products` already existed, and `frontend/src/services/financeIntelligence.ts` had a client helper, but `backend/app/api/v1/endpoints/inventory_ops.py` only exposed `GET /api/v1/inventory/{business_id}/products` (no `POST`), and `MultiWarehouseInventoryPage.tsx` had no product-creation form.
- **Files changed:**
  - `backend/app/api/v1/endpoints/inventory_ops.py`
  - `frontend/src/services/inventoryOps.ts`
  - `frontend/src/pages/MultiWarehouseInventoryPage.tsx`
  - `backend/tests/test_wp58n_operational_blockers.py` (new)
- **Fix implemented:**
  - Added tenant-scoped `POST /api/v1/inventory/{business_id}/products` (`201 Created`, `require_finance_operator`): validates `sku`, `name`, `category`, lengths, `cost_applicability` (`APPLICABLE` / `NOT_APPLICABLE`), non-negative `selling_price` and optional `unit_cost` (preserves `UNKNOWN_COST` when omitted), rejects duplicate SKUs with `409 Conflict`, records `PRODUCT_CREATED` audit event, creates **zero** stock movements.
  - Added `InventoryOpsApi.createProduct` and a compact `Add Product` form in `MultiWarehouseInventoryPage.tsx` (`balances` tab, gated by `canOperate`) with inline error/success feedback and automatic refresh of the product dropdown.
- **Tests & results:**
  - `test_blocker2_inventory_create_product_validation_rbac_and_zero_stock` — **PASS** (`403` Viewer, `403` cross-tenant, `400` validation, `201` `UNKNOWN_COST`, `409` duplicate SKU, `0` `InventoryMovement` rows, tenant-isolated listing).
  - Ruff on `inventory_ops.py`: **All checks passed!**
  - Frontend Vitest `96/96`, `tsc && vite build` exit `0` (`9.77s`).
- **Browser verification evidence:** Pending authorized staging deployment (code changes are local only).
- **Remaining risks:** `Product.sku` has a pre-existing global `unique=True` constraint (`backend/app/models/product.py:29`); not altered here (schema change requires permission). Duplicate SKU across tenants currently returns `409`.

---

### Blocker 3 — CRM Prospect Qualification (`PROSPECT -> ACTIVE`)
- **Root cause:** Backend `PATCH /api/v1/crm/{business_id}/customers/{customer_id}` (`CrmService.update_customer`) and frontend `CrmApi.updateCustomer` already existed with `for_update=True` tenant isolation and `CRM_CUSTOMER_UPDATED` audit logging. `CrmContractsPage.tsx` only rendered `Details` and `Archive` buttons in the Customers table.
- **Files changed:**
  - `frontend/src/pages/CrmContractsPage.tsx`
  - `backend/tests/test_wp58n_operational_blockers.py` (new)
- **Fix implemented:**
  - Added an `Activate` button on customer rows when `canOperate && !c.is_archived && c.lifecycle_status === 'PROSPECT'`, calling `CrmApi.updateCustomer(businessId, c.id, { lifecycle_status: 'ACTIVE' })` with `try/catch` error/notice feedback and `await loadAll()`.
- **Tests & results:**
  - `test_blocker3_crm_prospect_qualification_preserves_opportunity_and_isolates_tenant` — **PASS** (`403` cross-tenant, `200` `ACTIVE`, preserves existing `CrmOpportunity`, records `CRM_CUSTOMER_UPDATED` audit event).
  - Frontend Vitest `96/96`, `tsc && vite build` exit `0` (`9.77s`).
- **Browser verification evidence:** Pending authorized staging deployment (code changes are local only).
- **Remaining risks:** None identified for `PROSPECT -> ACTIVE`.

---

### Blocker 4 — Currency Consistency
- **Root cause:** Read-only `psql` confirmed the authoritative business row has `businesses.currency = 'USD'` for `NEPO Operations` (`3a9272d4-c78f-4da7-80a9-381511827dfa`), **and** `frontend/src/pages/SettingsPage.tsx` hardcoded `"USD ($) — US Dollar"` and `"UTC (Universal Time)"` instead of reading from the API. Meanwhile, operational forms (`CrmContractsPage.tsx`, `ProcurementPage.tsx`, `ProjectsPage.tsx`) default new record forms to `'AED'`.
- **Files changed:**
  - `frontend/src/pages/SettingsPage.tsx`
- **Fix implemented:**
  - Wired `SettingsPage.tsx` to fetch the active business via existing `getBusiness(activeBizId)` and display its actual `currency` and `timezone` (no hardcoded fake values).
  - Historical NEPO records (`PR-NEPO-01/02`, `NEPO-OPP-01`, `PRJ-NEPO-01/02`) and `businesses.currency` were **not** mutated.
- **Tests & results:**
  - Frontend Vitest `96/96`, `tsc && vite build` exit `0` (`9.77s`).
- **Browser verification evidence:** Pending authorized staging deployment (code changes are local only).
- **Remaining risks:** Operational creation forms still default to `'AED'` while `NEPO Operations` has `businesses.currency = 'USD'`. An authorized operator should confirm whether `NEPO`'s base currency should remain `USD` or be updated to `AED` via Business Settings.

---

## 2. Verification Summary

| Check | Result |
| --- | --- |
| Backend pytest (`test_wp58n_operational_blockers.py`, `test_wp51_workflow_reliability.py`) | **`7 passed, 1 warning in 2.66s`** |
| Ruff (`inventory_ops.py`, `test_wp58n_operational_blockers.py`) | **`All checks passed!`** (`procurement_service.py` has 1 pre-existing `DTZ011` at line `874`, untouched) |
| Frontend Vitest | **`20/20` files, `96/96` passed (`18.62s`)** |
| Frontend `tsc && vite build` | **Exit `0` (`9.77s`, `index-DgoJBxoE.js` `143.12 kB`)** |
| Staging DB read-only parity | `crm_customers=2`, `crm_opportunities=1`, `procurement_purchase_requests=2`, `products=0`, `apv_instances=0`, `finance_journal_entries_total=36` (unchanged) |

---

## 3. Verdict

**`CONDITIONALLY READY`**

All four root causes are identified and fixed locally with passing backend regression tests, Ruff checks, Vitest (`96/96`), and production build. This is **not** `PASS` yet because:
1. Changes are local only (not committed or deployed to staging `http://127.0.0.1:3001`), so live browser re-verification has not been performed yet.
2. `NEPO Operations` still has `0` active `apv_workflows` rows in staging; an authorized operator must publish a `PROCUREMENT / PURCHASE_REQUEST` workflow in `/approvals` for newly submitted PRs to enter the inbox.
3. `NEPO`'s authoritative `businesses.currency` (`USD`) vs operational records (`AED`) requires an explicit business-owner decision.
