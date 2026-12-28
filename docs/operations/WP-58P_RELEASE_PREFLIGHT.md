# WP-58P — NEPO Release Preflight and Tenant Isolation Audit

**Date:** 2026-12-28
**Verdict:** **`READY FOR RELEASE AUTHORIZATION`**
**Baseline HEAD:** `7efa16fcbf506ccc2a81f030c5f60119ca1f7216` (staging running `7efa16f`, migration `056_tenant_rls_policies`)
**Target Migration Head:** `057_tenant_scoped_product_sku` (single head verified)
**Mode:** Read-only staging inspection, disposable PostgreSQL 16 migration drill, and local verification only. Zero staging/prod writes, commits, pushes, backups, deployments, GL postings, or payments.

---

## 1. Product SKU Lookup Audit (`prescriptive/engine.py`)

- **Inspected locations:**
  - `backend/app/analytics/prescriptive/engine.py:69` (`evaluate_inventory_replenishment`):
    ```python
    prod_stmt = select(Product).where(Product.sku == sku)
    if self.business_id:
        prod_stmt = prod_stmt.where(Product.business_id == self.business_id)
    ```
  - `backend/app/analytics/prescriptive/engine.py:636` (`evaluate_pricing_markdown`): identical conditional `if self.business_id:` filter.
- **Traced callers:**
  - `backend/app/agents/tools/registry.py:850` (`_exec_recommend_inventory_action`) → passes `business_id=args.get("business_id")`.
  - `backend/app/agents/tools/registry.py:892` (`_exec_recommend_pricing_action`) → passes `business_id=args.get("business_id")`.
- **Audit finding (follow-up hardening, non-blocking for UI/REST release):**
  - When `business_id` is provided, both lookups are strictly tenant-scoped.
  - Because `if self.business_id:` is conditional, a caller passing `None` or `""` would skip the tenant filter and risk cross-tenant lookup or `MultipleResultsFound` once two tenants share a SKU.
  - **Recommendation (follow-up, not edited in read-only WP-58P):** Require non-empty `self.business_id` (fail closed) in `PrescriptiveEngine` and enforce `business_id` presence in `registry.py` tool handlers.

---

## 2. Migration 057 Safety & Disposable PG16 Drill

- **Staging read-only pre-check (`nexus_postgres_staging`):**
  - `total_products`: `706`
  - `null_biz_products`: `0`
  - Duplicate `(business_id, sku)` groups: **`0`**
  - All `11` foreign keys reference `products.id` (`INTEGER`), **not** `products.sku`.
- **Disposable PostgreSQL 16 drill (`postgres:16-alpine`, isolated container `nexus_wp58p_pg16`, removed after run):**

| Test Case | Expected | Actual Result |
| --- | --- | --- |
| `upgrade()`: drop `products_sku_key`, add `uq_products_business_sku`, add `uq_products_null_business_sku` | Succeeds without altering rows | **PASS** |
| Same SKU in two separate businesses (`biz-a` & `biz-b`, `SKU-1`) | Allowed (`INSERT 0 1`) | **PASS** |
| Existing FK reference (`product_id -> products.id`) | Remains intact | **PASS** (`id=1, biz-a, SKU-1, child_id=1`) |
| Duplicate SKU within same business (`biz-a`, `SKU-1`) | Rejected | **PASS** (`duplicate key value violates unique constraint "uq_products_business_sku"`) |
| Duplicate SKU with `business_id IS NULL` (`LEGACY-1`) | Rejected | **PASS** (`duplicate key value violates unique constraint "uq_products_null_business_sku"`) |
| `downgrade()` while cross-tenant duplicate exists | Fails loudly (no silent deletion) | **PASS** (`ERROR: could not create unique index "products_sku_key" — Key (sku)=(SKU-1) is duplicated`) |
| `downgrade()` after cross-tenant duplicate removed | Restores `products_sku_key` | **PASS** (`PG16_057_DRILL_PASSED`) |

- Note: Run `057` inside PostgreSQL's transactional Alembic execution as `nexus_migrator` so any `downgrade()` failure rolls back cleanly as a single transaction.

---

## 3. Exact NEPO Staging Configuration Procedures (Do NOT Execute Until Authorized)

All actions below are strictly scoped to `NEPO Operations` (`business_id = 3a9272d4-c78f-4da7-80a9-381511827dfa`), signed in as `ceo@nepo-sim.test` (`Owner`). No other tenant is affected.

### 3.1 Set NEPO Currency (`AED`) and Timezone (`Asia/Dubai`)
1. Open `http://127.0.0.1:3001/business` with `NEPO Operations` active.
2. Under **Reporting Currency**, select **`AED — UAE Dirham (AED)`**.
3. Under **Operational Timezone**, select **`Asia/Dubai`**.
4. Click **Save**. Verify `PATCH /api/v1/businesses/3a9272d4-c78f-4da7-80a9-381511827dfa` returns `200`.
5. Navigate to `/settings` → **Business** tab and verify **Operating Currency** displays `AED` and **Primary Timezone** displays `Asia/Dubai`.
6. Confirm historical records (`PR-NEPO-01/02`, `NEPO-OPP-01`, `PRJ-NEPO-01/02`) and `finance_journal_entries` (`36`) are unchanged.

### 3.2 Publish `WF_NEPO_PR_STD` Approval Workflow
1. Open `http://127.0.0.1:3001/approvals` with `NEPO Operations` active.
2. Open the **Workflows** tab → **Create Workflow**.
3. Enter:
   - **Code:** `WF_NEPO_PR_STD`
   - **Name:** `NEPO Purchase Request Approval`
   - **Module:** `PROCUREMENT`
   - **Entity Type:** `PURCHASE_REQUEST`
   - **Transaction Type:** `DEFAULT`
   - **Currency:** `AED` | **Min Amount:** `0` | **Allow Cancellation:** `true`
   - **Stage 1:** `stage_order=1`, `stage_key=FIN_REVIEW`, `name=Finance Review`, `mode=SEQUENTIAL`, `required_approvals=1`, `approver_roles=["owner", "admin"]`, `due_hours=48`, `require_comment_on_reject=true`
4. Click **Create**, then click **Publish** on version 1.
5. Verify `apv_workflows` shows `1` row scoped to `business_id = 3a9272d4-c78f-4da7-80a9-381511827dfa` (`0` rows for other businesses).
6. Do **not** auto-approve `PR-NEPO-02`.

---

## 4. Selective Release Manifest (WP-58N + WP-58O + WP-58P)

### Include (15 files — exact selective staging list):
**Modified tracked (10):**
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

**New files (5):**
- `backend/alembic/versions/057_tenant_scoped_product_sku.py`
- `backend/tests/test_wp58n_operational_blockers.py`
- `docs/operations/WP-58N_OPERATIONAL_BLOCKER_REMEDIATION.md`
- `docs/operations/WP-58O_CONFIGURATION_COMPLETION.md`
- `docs/operations/WP-58P_RELEASE_PREFLIGHT.md`

*(Note: `CHANGELOG.md` includes prior WP-58H/58I/58J/58M entries as well — review/stage deliberately if committing.)*

### Explicitly EXCLUDE (unrelated):
- `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` (pre-existing edit, 1 trailing space on line 7)
- All pre-existing untracked files under `.agents/`, `backend/reports/`, `docs/operations/WP-11*..WP-58M*`, `docs/reports/`, `docs/strategy/`, `phase4c_user_prompt*.txt`, `skills/`, `subagents/`

---

## 5. Verification Summary (Latest Runs)

| Check | Result |
| --- | --- |
| Alembic head | `057_tenant_scoped_product_sku (head)` (single head) |
| Backend pytest (`test_wp58n`, `test_wp51`, `test_wp41`, `test_wp42`, `test_wp43`, `test_wp47`) | **`11 passed, 1 warning in 6.03s`** |
| Disposable PG16 migration 057 drill | **`PG16_057_DRILL_PASSED`** (upgrade, cross-tenant same SKU, same-tenant reject, NULL-biz reject, FK intact, downgrade loud-fail & clean restore) |
| Ruff (`057`, `procurement_service.py`, `inventory_ops.py`, `test_wp58n`) | **0 errors** (`DTZ011` resolved; pre-existing notices in untouched lines of `finance.py`, `product.py`, `test_wp51`) |
| Frontend Vitest | **`20/20` files, `96/96` passed (`19.77s`)** |
| Frontend `tsc && vite build` | **Exit `0` (`5.60s`, `index-72gXH_3Q.js` `143.12 kB`)** |
| `git diff --check` | Clean across all WP-58N/O/P files |

---

## 6. Post-Release Staging Acceptance Plan

1. **Encrypted pre-release backup + disposable restore verification** before touching staging.
2. **Apply migration `057`** as `nexus_migrator`; verify `\d products` shows `uq_products_business_sku` and `uq_products_null_business_sku`, `products_sku_key` removed, `706` rows intact, `11` FKs intact. (Rollback procedure: stop writes, run `alembic downgrade 056_tenant_rls_policies` as `nexus_migrator` before creating cross-tenant duplicate SKUs, or restore from pre-release backup.)
3. **Cross-tenant SKU isolation check:** Create synthetic SKU `NEPO-SKU-001` in `NEPO Operations` (`201`) and in a separate synthetic test tenant (`201`); verify duplicate within `NEPO Operations` returns `409`.
4. **NEPO currency & timezone check:** Execute Section 3.1; verify `/settings` displays `AED` and `Asia/Dubai`.
5. **Approval workflow check:** Execute Section 3.2; submit a **new** synthetic draft PR (do not mutate `PR-NEPO-02`); verify exactly `1` `PENDING` `apv_instances` row appears in `/approvals` (`Submitted by Me`), and duplicate manual `POST /approvals/{biz}/instances` returns `409`.
6. **Product creation UI check:** On `/inventory`, use **Add Product** to create `NEPO-SKU-001` (omitted `unit_cost` → `UNKNOWN_COST`, zero stock movements) and confirm it appears in `Product...` dropdown.
7. **CRM prospect activation UI check:** On `/crm`, click **Activate** on `CUST-NEPO-01` (`PROSPECT -> ACTIVE`) and verify `NEPO-OPP-01` remains linked and intact.
8. **Zero unintended GL postings:** Confirm `SELECT COUNT(*) FROM finance_journal_entries;` remains exactly **`36`**.

---

## 7. Verdict

**`READY FOR RELEASE AUTHORIZATION`**

All local code, cross-tenant tests, disposable PG16 migration/rollback rehearsal, Ruff checks on changed code, frontend Vitest (`96/96`), TypeScript/production build, and staging read-only pre-checks pass. Only the non-blocking `PrescriptiveEngine` fail-closed hardening remains as a recommended follow-up item.
