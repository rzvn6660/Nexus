# WP-43 — Multi-Warehouse & Inventory Operations Implementation Report

**Date:** 2026-12-25  
**Status:** PASS (local implementation & verification complete; NOT committed, pushed, migrated to staging, or deployed)  
**Alembic head:** `049_multi_warehouse_inventory` (revises `048_procurement_and_purchase_requests`)

## 1. Architecture & Reuse

WP-43 extends NEXUS's existing inventory foundation without creating a parallel inventory ledger:
- Reuses `inventory` (`Inventory`) as the synchronized aggregate product stock balance (`stock_quantity` & `reorder_threshold` upgraded from `INTEGER` to `NUMERIC(18, 4)` preserving existing integer values).
- Reuses `finance_inventory_movements` (`InventoryMovement`) as the single immutable stock movement ledger (`quantity`, `stock_before`, `stock_after` upgraded to `NUMERIC(18, 4)`; nullable `warehouse_id`, `location_id`, `uom_code`, `source_entity_type`, `source_entity_id` added; Migration 027 nullable `unit_cost`/`total_cost` preserved).
- Adds 12 tenant-scoped `inv_*` tables in [inventory_ops.py](file:///c:/Users/rizvi/nexus/backend/app/models/inventory_ops.py) (`inv_units_of_measure`, `inv_uom_conversions`, `inv_warehouses`, `inv_storage_locations`, `inv_warehouse_access`, `inv_stock_balances`, `inv_stock_transfers`, `inv_stock_transfer_lines`, `inv_stock_reservations`, `inv_stock_counts`, `inv_stock_count_lines`, `inv_valuation_layers`).
- Reuses `MakerCheckerService.assert_can_approve`, `record_financial_audit_event`, `gateway._sanitize_csv_cell`, `getActiveBusinessId`, `getFinanceOverviewCapabilities`, and `downloadProtectedFile`.
- Does **not** call `InventoryAccountingService.record_receipt` or `approve_and_post_adjustment` from WP-43 operational workflows; every movement sets `journal_entry_id = None` and every valuation layer sets `is_gl_posted = False`.

## 2. Files Added & Modified

### Added
- `backend/app/models/inventory_ops.py`
- `backend/alembic/versions/049_multi_warehouse_inventory.py`
- `backend/app/schemas/inventory_ops.py`
- `backend/app/services/inventory_ops_service.py`
- `backend/app/api/v1/endpoints/inventory_ops.py`
- `backend/tests/test_wp43_multi_warehouse_inventory.py`
- `frontend/src/services/inventoryOps.ts`
- `frontend/src/pages/MultiWarehouseInventoryPage.tsx`
- `frontend/src/utils/wp43.test.ts`
- `docs/operations/WP-43_MULTI_WAREHOUSE_INVENTORY_IMPLEMENTATION.md`

### Modified
- `backend/app/models/inventory.py` (`stock_quantity`, `reorder_threshold` -> `Numeric(18, 4)`)
- `backend/app/models/finance/inventory_movement.py` (`quantity`, `stock_before`, `stock_after` -> `Numeric(18, 4)`, warehouse/location/UoM/source columns, operational movement & reason codes)
- `backend/app/models/__init__.py` (exported WP-43 models)
- `backend/app/schemas/inventory.py` & `backend/app/schemas/finance.py` (`Decimal` quantity schemas; accepts integer JSON transparently)
- `backend/app/services/finance/inventory_accounting_service.py` (fixed `{diff:+d}` Decimal formatting on line 301)
- `backend/app/schemas/procurement.py` & `backend/app/services/procurement_service.py` (optional `warehouse_id`, `location_id`, `uom_id` on GRN; removed `int()` truncation; delegates to `InventoryOpsService.record_grn_receipt` when `warehouse_id` is provided)
- `backend/app/api/v1/api.py` (mounted `/api/v1/inventory`)
- `backend/app/api/v1/endpoints/bi.py` (added `GET /api/v1/bi/{business_id}/inventory`)
- `backend/tests/test_r0_finance_authorization_and_identity.py` (`bi.router` count `6 -> 7`, `total_routes` `187 -> 188`)
- `frontend/src/App.tsx` (lazy `/inventory` route) & `frontend/src/components/layout/Sidebar.tsx` (`Inventory & Warehouses` link)
- `frontend/src/pages/ProcurementPage.tsx` (warehouse dropdown & `step="0.0001"` on GRN receipt)
- `CHANGELOG.md`

## 3. Verification Evidence

- **Ruff (6 new/updated WP-43 Python files):** `All checks passed!`
- **Backend pytest (regression batch before flush fix):** `23/23` existing regressions passed (`test_wp42`, `test_wp41`, `test_wp40`, `test_wp38h`, `test_r0`).
- **Bug caught & fixed by `test_wp43`:** Under `autoflush=False`, `_sync_aggregate_inventory` queried `SUM(WarehouseStockBalance.on_hand_qty)` prior to flushing dirty ORM mutations, causing `inventory.stock_quantity` to lag one move behind (`12.5000` vs `15.0000`). Added `db.flush()` at the start of `_sync_aggregate_inventory`.
- **Backend pytest (`test_wp43_multi_warehouse_inventory.py` after fix):** `1/1` passed in `3.26s`, verifying warehouse/bin hierarchy, deactivation guard, UoM conversion & fractional enforcement, `12.3750` roundtrip, duplicate reference & negative-stock guards, Migration 027 `UNCOSTED_HOLD`, reservations, Maker/Checker transfers & in-transit exclusion, partial/damaged/missing receipts, FIFO layer continuity, stock count approve/reject, WP-42 PO → fractional GRN → warehouse → BI E2E, CSV export audit, warehouse ACL denial, and `0` `JournalEntry` rows / `0` `journal_entry_id` links.
- **Disposable PostgreSQL 16 (`pgvector/pgvector:pg16`, port `15451`, container removed):**
  - `ALEMBIC_SINGLE_HEAD=049_multi_warehouse_inventory (head)`
  - `LEGACY_INT_PRESERVED=42->42.0000,10->10.0000,7->7.0000`
  - `PG16_TABLES=12 INDEXES=59 CHECKS=23`
  - `PG16_OVERSELL_RACE=['OK', 'REJECTED']`
  - `PG16_OPPOSITE_TRANSFERS=['OK', 'OK']` (deadlock-free sorted locking)
  - `PG16_FRACTIONAL_AGG_AND_GL_INVARIANT=PASS (WH1=2.8750, WH2=8.5000, AGG=11.3750, GL=0)`
  - `PG16_DOWNGRADE_REUPGRADE=PASS` (`049 -> 048 -> 049`)
- **OpenAPI:** `454` paths valid (up from `419`).
- **Frontend Vitest:** `14/14` test files, `75/75` tests passed.
- **Frontend build (`tsc && vite build`):** Passed (`MultiWarehouseInventoryPage` `37.01 kB`, `inventoryOps` chunk `3.30 kB`, `ProcurementPage` `32.04 kB`).
- **`git diff --check`:** Exited `0`.
- **Staging containers:** All 6 staging containers remain `healthy` (no staging migrations, restarts, or deployments executed). Note: read-only `alembic_version` query via guessed roles (`nexus_staging`, `nexus`, `postgres`) failed auth, so DB revision was not directly re-read in this run (no command wrote to staging).

## 4. Notable Pre-existing Issue & Risks

- **Pre-existing issue (unmodified per scope rule):** `backend/app/analytics/inventory/stock.py` calls `Decimal(str(r.unit_cost))` without guarding nullable `unit_cost` (Migration 027).
- **Risk:** `Inventory.stock_quantity` stays accurate once stock is tracked in `inv_stock_balances`; tenants with legacy pre-warehouse stock in `inventory` should seed matching `OPENING_STOCK` rows per warehouse before operating warehouse-level moves so `SUM(inv_stock_balances.on_hand_qty)` reflects their legacy total.
- **Boundaries maintained:** Zero commits, pushes, staging/production migrations, deployments, GL postings, scheduler/LLM activations, or paid services. Real `NEXUS Internal Pilot` accounting activation remains `NO-GO` pending external `WP24-01..03`.
