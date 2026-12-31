# WP-58AW — Goods Receiving RBAC & PO Date Validation Fix (Local)

**Date:** 2026-12-31  
**Baseline Commit:** `5ec69a35415400a3eb748a642ab5cadc04fc78d7` (local only — no commit, push, migration, backup, or staging deploy performed)  
**Verdict:** **`PASS`** (Local implementation and regression verification complete; zero migration or new permission needed because existing `inventory.stock.manage` matches the required receiving boundary cleanly).

---

## 1. Root Causes & Minimal Fixes

### Issue 1 — Goods Receiving RBAC (`inventory.stock.manage`)
- **Existing permission reused:** `inventory.stock.manage` already exists in `backend/app/services/rbac_service.py` (`"Manage warehouses, stock moves, transfers, and counts"`) and is assigned to `inventory_officer` (`inv-ops`), `owner`, and `admin`, while excluded from `procurement_officer` (`proc-maker`), `procurement_approver` (`proc-checker`), and `viewer`. **No migration or new permission required.**
- **Backend:** Switched `POST /api/v1/procurement/{business_id}/purchase-orders/{po_id}/goods-receipts` (`backend/app/api/v1/endpoints/procurement.py:716`) from `require_permission("procurement.orders.manage")` to **`require_permission("inventory.stock.manage")`**.
- **Frontend:** Added `canReceiveGoods` to `ProcurementCapabilities` in `frontend/src/services/procurement.ts` mapped strictly to `inventory.stock.manage` (fail-closed during loading/error and explicit `DENY`), included it in `isReadOnly`, and gated the `Receive Goods` GRN form in `frontend/src/pages/ProcurementPage.tsx` on **`canReceiveGoods`**.

### Issue 2 — Purchase Order Date Validation (`expected_date >= order_date`)
- **Root cause:** `ProcurementService.convert_pr_to_po` copied past `pr.required_by_date` (`2026-12-30`) onto a PO created on `2026-12-31` with no `expected_date >= order_date` check in backend schemas, `revise_po`, or frontend forms.
- **Backend:**
  - Added `@model_validator` in `PoCreateIn` and `PrConvertToPoIn` (`backend/app/schemas/procurement.py`) rejecting `expected_date < order_date` with `"expected_date must be on or after order_date."`.
  - Updated `ProcurementService.convert_pr_to_po` (`backend/app/services/procurement_service.py`) to default `expected_date` to `None` when omitted and `pr.required_by_date < resolved_order_date` (avoiding invalid reversed-date POs without silently fabricating a future date).
  - Added `expected_date < po.order_date` guard in `ProcurementService.revise_po`.
- **Frontend:**
  - Added `validatePoDates(orderDate, expectedDate)` in `frontend/src/services/procurement.ts` returning `"Expected delivery date cannot be earlier than order date."`.
  - Added optional `expected_date` inputs (`min={today}`) and pre-submit validation in both the `Create PO` form and the `Convert to PO` modal in `frontend/src/pages/ProcurementPage.tsx`.
- **Staging data untouched:** `PO-PR-58AS-01` (`order_date: 2026-12-31`, `expected_date: 2026-12-30`) was **not** modified.

---

## 2. Exact Changed Files

- Modified:
  - `backend/app/api/v1/endpoints/procurement.py`
  - `backend/app/schemas/procurement.py`
  - `backend/app/services/procurement_service.py`
  - `frontend/src/services/procurement.ts`
  - `frontend/src/pages/ProcurementPage.tsx`
  - `frontend/src/utils/wp58ao.test.ts` (updated exact-shape assertions for `canReceiveGoods` and added `inventory.stock.manage` to owner test set)
  - `CHANGELOG.md`
- New:
  - `backend/tests/test_wp58aw_receiving_rbac_and_po_dates.py`
  - `frontend/src/utils/wp58aw.test.ts`
  - `docs/operations/WP-58AW_RECEIVING_RBAC_AND_PO_DATE_FIX.md`

---

## 3. Validation Results

| Check | Result |
|---|---|
| `pytest test_wp58aw_receiving_rbac_and_po_dates.py` | **`3 passed`** (`8.22s`) — covers `inv-ops` allowed past RBAC (hits `DRAFT` `400`), `proc-maker`/`proc-checker`/`viewer`/explicit-`DENY` `403`, cross-tenant rejection, valid/equal/missing/reversed PO dates, past-`required_by_date` PR conversion, and `revise_po` guard |
| `pytest test_wp58t_endpoint_cutover.py test_wp58s_granular_rbac.py` | **`5 passed`** (`150/150` cut-over guard intact) |
| `ruff check` on changed backend Python files | **`0` errors in changed lines** (1 pre-existing `I001` import-order notice on untouched lines `19–20` of `procurement.py`) |
| `npm --prefix frontend run test -- --run` | **`25/25` files, `113/113` tests passed** (`16.53s`) |
| `npm --prefix frontend run build` (`tsc && vite build`) | **Exit `0`** (`31.26s`, `ProcurementPage-QggjZVPL.js`) |
| `git diff --check` | Clean on all modified WP-58AW files |

---

## 4. Remaining Blockers & Release Recommendation

- **Staging unchanged:** `PO-PR-58AS-01` still holds `order_date: 2026-12-31` / `expected_date: 2026-12-30` and remains `DRAFT`. Before issuing `PO-PR-58AS-01`, either recreate a fresh synthetic PO after deployment or explicitly approve a targeted update to its `expected_date`.
- **Recommendation:** Ready for selective commit/push and controlled staging redeployment (`backend` + `frontend`, **no migration required**) when separately authorized.
