# WP-58O — NEPO Configuration Completion and Cross-Tenant Safety

**Date:** 2026-12-28
**Verdict:** `CONDITIONALLY READY`
**Baseline:** `7efa16fcbf506ccc2a81f030c5f60119ca1f7216` (staging running `7efa16f`, migration `056_tenant_rls_policies`)
**Scope:** Local implementation and testing only. No commits, pushes, backups, deployments, staging/prod DB mutations, GL postings, payments, payroll disbursements, or external integrations.

---

## 1. Issue Resolutions

### 1.1 Approval Workflow (`PROCUREMENT / PURCHASE_REQUEST`)
- **UI & data model check:** `frontend/src/pages/ApprovalsPage.tsx` already supports creating and publishing workflows via `ApprovalsApi.createWorkflow` (defaulting `wfEntityType` to `PURCHASE_REQUEST`). Staging currently has `0` rows in `apv_workflows` globally and for `NEPO Operations` (`3a9272d4-c78f-4da7-80a9-381511827dfa`).
- **Minimum valid workflow configuration for NEPO (to execute in `/approvals` UI after authorized release):**
  - `code`: `WF_NEPO_PR_STD`
  - `name`: `NEPO Purchase Request Approval`
  - `module`: `PROCUREMENT`
  - `entity_type`: `PURCHASE_REQUEST`
  - `transaction_type`: `DEFAULT`
  - `version.currency`: `AED`, `version.min_amount`: `0`, `version.allow_cancellation`: `true`
  - Stage 1: `stage_order: 1`, `stage_key: "FIN_REVIEW"`, `name: "Finance Review"`, `mode: "SEQUENTIAL"`, `required_approvals: 1`, `approver_roles: ["owner", "admin"]`, `due_hours: 48`, `require_comment_on_reject: true`
- **Safety & behavior:**
  - `PR-NEPO-02` was **not** approved or modified.
  - No global or cross-tenant workflow was created.
  - Submitting a PR with an active matching workflow creates **exactly one** `PENDING` `ApprovalInstance`; duplicate manual `POST /api/v1/approvals/{biz}/instances` while `PENDING` returns **`409 Conflict`**.
  - Cross-tenant proof: Tenant B PR submission does **not** match Tenant A's active workflow.
- **Note:** Not claimed as live-operational yet because the workflow has not been published or verified through the staging UI (strict WP-58O local-only boundary).

### 1.2 Business Currency (`AED` & `Asia/Dubai`)
- **Supported path:** `BusinessSettingsPage.tsx` (`/business`) calls `updateBusiness()` (`PATCH /api/v1/businesses/{id}`).
- **Defect found:** `POPULAR_CURRENCIES` in `frontend/src/pages/BusinessSettingsPage.tsx` did **not** include `AED` (and `POPULAR_TIMEZONES` did not include `Asia/Dubai`), preventing operators from selecting `AED` through the supported UI.
- **Fix implemented:** Added `{ code: 'AED', label: 'AED — UAE Dirham (AED)' }` to `POPULAR_CURRENCIES` and `'Asia/Dubai'` to `POPULAR_TIMEZONES`. Combined with the WP-58N `SettingsPage.tsx` fix (reading real `currency`/`timezone` from `getBusiness()`), an authorized operator can now switch `NEPO Operations` **only** from `USD` to `AED` through `/business` after deploy.
- **Safety:** Zero historical transaction amounts, exchange rates, other tenants, or GL records were changed.

### 1.3 Product SKU Isolation (`057_tenant_scoped_product_sku`)
- **Schema inspection (`\d products` in PostgreSQL):**
  - Previous constraint: `products_sku_key` global `UNIQUE (sku)`.
  - Foreign key safety: **all 11** referencing foreign keys point to `products.id` (`INTEGER`), **not** `products.sku`:
    `finance_inventory_movements`, `finance_invoice_lines`, `inv_stock_balances`, `inv_stock_count_lines`, `inv_stock_reservations`, `inv_stock_transfer_lines`, `inv_valuation_layers`, `inventory`, `procurement_purchase_request_lines`, `procurement_quotation_lines`, `sale_items`.
- **Implementation:**
  - New non-destructive migration: `backend/alembic/versions/057_tenant_scoped_product_sku.py` (`down_revision = "056_tenant_rls_policies"`). Single Alembic head verified: `057_tenant_scoped_product_sku (head)`.
  - Drops global `products_sku_key` (if present) and creates `UniqueConstraint("business_id", "sku", name="uq_products_business_sku")`. On PostgreSQL, also creates partial unique index `uq_products_null_business_sku` on `(sku) WHERE business_id IS NULL` so legacy NULL-tenant rows remain protected.
  - Updated `backend/app/models/product.py` to match (`uq_products_business_sku`, removed global `unique=True`).
  - Scoped duplicate SKU checks by `business_id` in:
    - `backend/app/api/v1/endpoints/inventory_ops.py` (`POST /inventory/{business_id}/products`)
    - `backend/app/api/v1/endpoints/finance.py` (`POST /finance/{business_id}/products` and `PATCH /finance/{business_id}/products/{product_id}`)
- **Rollback considerations:** `downgrade()` drops `uq_products_null_business_sku` and `uq_products_business_sku` and restores `products_sku_key`. It intentionally fails loudly (no silent deletion or mutation) if two different businesses already share the same SKU.
- **Note (out of scope, reported per AGENTS.md rule 4):** `backend/app/analytics/prescriptive/engine.py` lines `69` and `636` query `Product.sku == sku` without checking whether a tenant filter is already applied.

### 1.4 Code Quality (`DTZ011` in `procurement_service.py`)
- Fixed `backend/app/services/procurement_service.py:874`: replaced `date.today()` with `datetime.now(UTC).date()` (behavior-preserving, timezone-explicit).
- Ruff check results:
  - `057_tenant_scoped_product_sku.py`, `procurement_service.py`, `inventory_ops.py`, `test_wp58n_operational_blockers.py`: **0 errors** (`DTZ011` resolved).
  - Pre-existing untouched style notices reported (not modified): `finance.py` (3: `FURB157` lines `720`, `1294`, `BLE001` line `2144`), `product.py` (5: `I001`/`UP035`/`UP045`/`UP006`), `test_wp51_workflow_reliability.py` (2: `RUF059` lines `117`, `118`).

---

## 2. Test & Verification Results

| Check | Result |
| --- | --- |
| Backend pytest (`test_wp58n_operational_blockers.py`, `test_wp51_workflow_reliability.py`, `test_wp41_crm_and_contracts.py`, `test_wp42_procurement.py`, `test_wp43_multi_warehouse_inventory.py`, `test_wp47_universal_approvals.py`) | **`11 passed, 1 warning in 6.03s`** |
| Alembic single head (`alembic heads`) | **`057_tenant_scoped_product_sku (head)`** |
| Ruff (`057_tenant_scoped_product_sku.py`, `procurement_service.py`, `inventory_ops.py`, `test_wp58n_operational_blockers.py`) | **0 errors** |
| Frontend Vitest | **`20/20` files, `96/96` passed (`19.77s`)** |
| Frontend `tsc && vite build` | **Exit `0` (`5.60s`, `index-72gXH_3Q.js` `143.12 kB`)** |
| `git diff --check` | Clean across all WP-58N/O files (1 pre-existing trailing space in untouched `WP-52_CONTROLLED_STAGING_RELEASE.md:7`) |

---

## 3. Exact Release-Candidate Files Changed (WP-58N + WP-58O)

**Modified tracked files:**
- `backend/app/api/v1/endpoints/finance.py`
- `backend/app/api/v1/endpoints/inventory_ops.py`
- `backend/app/models/product.py`
- `backend/app/services/procurement_service.py`
- `backend/tests/test_wp51_workflow_reliability.py`
- `frontend/src/pages/BusinessSettingsPage.tsx`
- `frontend/src/pages/CrmContractsPage.tsx`
- `frontend/src/pages/MultiWarehouseInventoryPage.tsx`
- `frontend/src/pages/SettingsPage.tsx`
- `frontend/src/services/inventoryOps.ts`
- `CHANGELOG.md`

**New files:**
- `backend/alembic/versions/057_tenant_scoped_product_sku.py`
- `backend/tests/test_wp58n_operational_blockers.py`
- `docs/operations/WP-58N_OPERATIONAL_BLOCKER_REMEDIATION.md`
- `docs/operations/WP-58O_CONFIGURATION_COMPLETION.md`

*(Unrelated pre-existing working-tree files, including `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` and untracked reports, were preserved untouched.)*

---

## 4. Remaining Deployment & Operational Risks

1. **Migration `057_tenant_scoped_product_sku` not yet applied to staging:** Requires an authorized release with pre-migration encrypted backup, `nexus_migrator` execution, and PostgreSQL verification of `uq_products_business_sku` and `uq_products_null_business_sku`.
2. **NEPO approval workflow not yet created on staging:** After deploying, publish `WF_NEPO_PR_STD` in `/approvals` UI and verify a newly submitted synthetic PR creates `1` `PENDING` row in `/approvals`.
3. **NEPO currency change not yet applied on staging:** After deploying, switch `NEPO Operations` only from `USD` to `AED` (and optionally `Asia/Dubai`) via `/business` UI.
4. **Live browser re-verification pending deploy:** All WP-58N/O fixes are verified locally by automated tests and build, not yet on `http://127.0.0.1:3001`.

---

## 5. Verdict

**`CONDITIONALLY READY`**
