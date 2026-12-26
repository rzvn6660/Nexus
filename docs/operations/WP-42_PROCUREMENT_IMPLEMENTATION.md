# WP-42 — Procurement & Purchase Requests Complete Implementation

**Date:** 2026-12-25  
**Baseline:** `18de4b541e94717f4bc0e2d5a63dcd40ffbf3af5` + uncommitted WP-40 (`046_loans_and_equity`) & WP-41 (`047_crm_and_contracts`) preserved intact  
**Migration:** `048_procurement_and_purchase_requests` (`down_revision = "047_crm_and_contracts"`) — **NOT applied to staging or production**  
**Status:** **IMPLEMENTATION COMPLETE (LOCAL + DISPOSABLE PG16 VERIFIED)** — Zero commit, push, staging/production migration, deployment, accounting activation, real payment, or GL posting performed.

---

## 1. Exact WP-42 File Inventory

### Modified Tracked Files (7)
- `backend/app/models/__init__.py` — exported 10 Procurement ORM models.
- `backend/app/api/v1/api.py` — mounted `procurement.router` under `/api/v1/procurement`.
- `backend/app/api/v1/endpoints/bi.py` — added `GET /api/v1/bi/{business_id}/procurement` (`require_finance_read`).
- `backend/tests/test_r0_finance_authorization_and_identity.py` — updated `bi.router` route count `5 -> 6` (`total_routes` `186 -> 187`).
- `frontend/src/App.tsx` — registered lazy-loaded `/procurement` route.
- `frontend/src/components/layout/Sidebar.tsx` — added `Procurement & PRs` sidebar item.
- `CHANGELOG.md` — recorded WP-42 entry.

### New Files (10)
- `backend/app/models/procurement.py`
- `backend/alembic/versions/048_procurement_and_purchase_requests.py`
- `backend/app/schemas/procurement.py`
- `backend/app/services/procurement_service.py`
- `backend/app/api/v1/endpoints/procurement.py`
- `backend/tests/test_wp42_procurement.py`
- `frontend/src/services/procurement.ts`
- `frontend/src/pages/ProcurementPage.tsx`
- `frontend/src/utils/wp42.test.ts`
- `docs/operations/WP-42_PROCUREMENT_IMPLEMENTATION.md`

---

## 2. Reused Architecture & Implemented Workflows

1. **Zero-Duplication Schema (`048_procurement_and_purchase_requests`, 10 new tables, zero DDL changes to existing finance tables)**:
   - Reuses `finance_suppliers` (extended by `procurement_supplier_profiles` + `procurement_supplier_contacts`). Raw bank account numbers / IBANs are **write-only** inputs masked immediately to `bank_account_last4` / `bank_iban_masked` and strictly omitted from audit logs.
   - Reuses `finance_purchase_orders` & `finance_purchase_order_lines` via `CommercialService.create_purchase_order`, extended by `procurement_po_links` + `procurement_po_versions`.
   - Reuses `finance_goods_receipt_notes` & `finance_goods_receipt_lines` via `CommercialService.create_goods_receipt`, extended by `procurement_receipt_meta`.
   - Reuses `inventory` & `finance_inventory_movements` (idempotent `reference="GRN:<grn_id>:<po_line_id>"`, `journal_entry_id=None` — **zero GL postings**!).
   - Reuses `finance_vendor_bills` & `CommercialService.evaluate_three_way_match` for PO ↔ GRN ↔ Vendor Bill matching.
   - Reuses `MakerCheckerService.assert_can_approve`, `record_financial_audit_event`, `settings.DATA_DIR` + `sanitize_filename`, and `gateway._sanitize_csv_cell`.
2. **Suppliers**: Create/list/search/filter/paginate/edit/archive, duplicate code & active legal name prevention (`409`), contacts with primary switch, masked banking references, CSV export (`PROCUREMENT_EXPORT` audit).
3. **Purchase Requests**: `DRAFT → SUBMITTED → UNDER_REVIEW → APPROVED | REJECTED | RETURNED → CONVERTED → CLOSED | CANCELLED`. Maker/Checker self-approval denied (`403`); edit blocked after approval; duplicate conversion blocked (`400`); rejected PR cannot create PO (`400`).
4. **Quotations & Comparison**: RFQ quotations linked to PRs, side-by-side comparison (`auto_selected=False`; lowest price computed only when single currency), human selection requires documented rationale (`min_length=5`).
5. **Purchase Orders & Versioning**: Create from `APPROVED` PR or manual draft; `DRAFT → REVIEW → PENDING_APPROVAL → APPROVED → ISSUED → PARTIALLY_RECEIVED → RECEIVED → CLOSED | CANCELLED`. Unapproved PO issuance blocked (`400`); `revise` creates `vN+1 DRAFT` while preserving approved version snapshot (`SUPERSEDED` upon approving `vN+1`).
6. **Goods Receipts & Inventory Linkage**: Partial receipts, over-receipt blocked (`400`), duplicate `grn_number` blocked (`400`), warehouse/inspection/damage tracking, transaction-safe idempotent stock sync (`Inventory.stock_quantity` locked with PG `FOR UPDATE`, `InventoryMovement.journal_entry_id = None`).
7. **Supplier Bill Linkage & 3-Way Match**: Links existing `VendorBill` (same business, supplier, currency) and evaluates 3-way match (`MATCHED`/`WARNING`/`EXCEPTION`, zero auto-payable posting or payments).
8. **BI & Reporting**: `GET /api/v1/procurement/{business_id}/bi/summary` and `GET /api/v1/bi/{business_id}/procurement` report `pr_by_status`, `po_by_status`, `avg_pr_approval_hours`, `overdue_po_count`, `partial_delivery_po_count`, `spend_by_supplier`, `spend_by_category`, and currency-separated `requested_draft_total`, `approved_pr_total`, `ordered_po_total`, `outstanding_po_total`, `received_grn_total`, `linked_invoiced_total`, `paid_total`. Draft PRs are never reported as committed spend.
9. **Frontend (`ProcurementPage.tsx`, `/procurement`)**: Lazy-loaded 5-tab workspace (`BI Dashboard`, `Suppliers`, `Purchase Requests`, `RFQ & Quotations`, `POs, GRN & Bills`), masked bank display, real API integration, inline reason modals, client-side over-receipt guard, formula-safe CSV exports, non-committed notice, and read-only gating.

---

## 3. Verification Results

| Check | Result |
|---|---|
| Alembic single head | **`048_procurement_and_purchase_requests (head)`** |
| Disposable PG16 migration (`047 → 048 → 047 → 048`, port `15450`) | **`PG16_WP42_MIGRATION=PASS`** (`10` tables, `56` indexes, `123` checks) |
| Backend Ruff (all 6 new WP-42 Python files) | **`0` remaining errors** (`3` auto-fixed) |
| Backend pytest (`WP-42` + `WP-41` + `WP-40` + `WP-38H` + `R0`) | **`23/23` passed** (`1/1` WP-42 E2E w/ `0` `JournalEntry` rows & zero raw bank leaks, `1/1` WP-41, `10/10` WP-40, `4/4` WP-38H, `7/7` R0) |
| OpenAPI validation (`app.openapi()`) | **`OPENAPI_VALIDATION=PASS total_paths=419`** |
| Frontend Vitest (`npm test`) | **`13/13` files, `71/71` tests passed** |
| Frontend `tsc && vite build` | **Passed** (`ProcurementPage`: `31.42 kB` / `6.27 kB` gzip; `CrmContractsPage`: `41.46 kB` / `7.92 kB` gzip; `LoansAndEquityWorkspace`: `45.46 kB` / `8.52 kB` gzip) |
| Staging untouched check | **`045_organization_invitations`**, **`6/6` containers healthy** |

---

## 4. Known Limitations & Rollback
- Pre-existing Ruff warnings remain on untouched lines of `backend/app/models/__init__.py`, `backend/app/api/v1/api.py`, and `backend/app/api/v1/endpoints/bi.py`.
- `Inventory.stock_quantity` is integer-typed in the existing schema, so product-linked GRN stock sync accepts integer unit quantities (non-product service lines still support `Numeric(18, 4)`).
- Tenant-configurable approval dollar thresholds are not hardcoded (per instructions); existing `MakerCheckerService` dual control governs all PR and PO approvals.
- Live browser E2E against a migrated staging environment requires separate authorization for commit, push, backup, migrations `046 → 047 → 048`, and deploy. Downgrade `048 → 047` cleanly drops all 10 new tables with zero impact on existing finance tables.
- Real `NEXUS Internal Pilot` accounting activation remains **`NO-GO`** pending external `WP24-01..03`.
