# WP-45 — Projects, Tasks, Timesheets & Project Cost Management Implementation Report

**Date:** 2026-12-25 (verified 2026-12-26)  
**Status:** PASS (local implementation & verification complete; NOT committed, pushed, migrated to staging, or deployed)  
**Alembic head:** `051_projects_and_timesheets` (revises `050_hr_and_payroll`)

## 1. Architecture & Reuse

No prior project, task, or timesheet ORM models existed in NEXUS. WP-45 adds 11 normalized `prj_*` tables integrating directly with earlier modules without duplicating systems:
- **WP-41 CRM & Contracts:** FKs to `crm_customers` & `crm_contracts`; `POST /api/v1/projects/{business_id}/from-contract/{contract_id}` requires `APPROVED`/`ACTIVE` contract and performs **zero automatic revenue recognition**.
- **WP-42 Procurement:** Idempotent cost sync reads `PurchaseRequest` (`project_ref == project_code`), linked `PurchaseOrder` (`COMMITTED`), `GoodsReceiptNote` (`ACTUAL`), and `VendorBill` (`invoiced_amount_separate` / `paid_amount_separate` — never double-counted into actual operational costs).
- **WP-43 Inventory:** `POST /costs/link-inventory` links existing `finance_inventory_movements` rows (`UNCOSTED_HOLD` rejected per Migration 027; duplicate link rejected `409`).
- **WP-44 HR:** FKs to `hr_employees`, `hr_departments`, `hr_teams`, and optional `hr_attendance_records` linkage without double-counting hours or exposing salaries/PII.
- **Shared controls:** `MakerCheckerService.assert_can_approve`, `record_financial_audit_event`, `settings.DATA_DIR` + `sanitize_filename`, `gateway._sanitize_csv_cell`, `downloadProtectedFile`, `getActiveBusinessId`, `getFinanceOverviewCapabilities`.

## 2. Files Added & Modified

### Added
- `backend/app/models/projects.py` (11 tenant-scoped `prj_*` tables)
- `backend/alembic/versions/051_projects_and_timesheets.py`
- `backend/app/schemas/projects.py`
- `backend/app/services/projects_service.py`
- `backend/app/api/v1/endpoints/projects.py`
- `backend/tests/test_wp45_projects_timesheets.py`
- `frontend/src/services/projects.ts`
- `frontend/src/pages/ProjectsPage.tsx`
- `frontend/src/utils/wp45.test.ts`
- `docs/operations/WP-45_PROJECTS_TIMESHEETS_IMPLEMENTATION.md`

### Modified
- `backend/app/models/__init__.py` (exported 11 WP-45 models)
- `backend/app/api/v1/api.py` (mounted `/api/v1/projects`)
- `backend/app/api/v1/endpoints/bi.py` (added `GET /api/v1/bi/{business_id}/projects`)
- `backend/tests/test_r0_finance_authorization_and_identity.py` (`bi.router` count `8 -> 9`, `total_routes` `189 -> 190`)
- `frontend/src/App.tsx` (lazy `/projects` route) & `frontend/src/components/layout/Sidebar.tsx` (`Projects & Costs` link)
- `CHANGELOG.md`

## 3. Core Rules, Cost Ledger & Phase 17 Design Quality

- **Honest progress formula:** Estimated-hours weighted mean across non-cancelled tasks (`SUM(estimated_hours * progress_pct) / SUM(estimated_hours)`), else simple mean; returns `0.00` when tasks are merely created (`TODO`).
- **Circular dependency guard:** DFS reachability check blocks cycles (`A -> B -> A` returns HTTP `400`).
- **Resource allocation conflict detection:** Overlapping active employee allocations summing `> 100%` return `conflict_warning=true` with exact `total_overlapping_pct`.
- **Timesheet safety:** Blocks duplicate active entries, blocks self-approval via `MakerCheckerService` (`403`), preserves original rows on amendments (`amendment_of_id`), hides `hourly_cost_rate` from standard responses.
- **Deduplicated operational cost ledger:** `UniqueConstraint("business_id", "project_id", "source_type", "source_id", "cost_stage")`. Reports Budget, Committed (`PO`), Actual Operational (`LABOR + GRN + INVENTORY`), Invoiced (sep.), Paid (sep.), and Accounting-Posted (`0.0000`) distinctly. `gl_posted=False` always.
- **Phase 17 Anti-AI-Slop UI (`ProjectsPage.tsx`):** Restrained enterprise surfaces, sharp `rounded-lg` borders, `tabular-nums` financial columns, zero decorative gradients/glows/emojis/fake metrics, honest governance strip explicitly marking AI agents as disabled / human-controlled.

## 4. Verification Evidence

- **Ruff (6 new WP-45 Python files):** `All checks passed!`
- **Backend pytest:** `26/26` passed in `24.26s` (`test_wp45` + `test_wp44`, `test_wp43`, `test_wp42`, `test_wp41`, `test_wp40`, `test_wp38h`, `test_r0`).
  - Verified end-to-end journey: Approved CRM Contract → Project → Budget Revision → Tasks/Milestones → Cycle rejection → Honest `75.00%` progress → Allocation conflict `120.00%` → Timesheet self-approval `403` / reject excluded / approve `500.0000` labor → WP-42 PR/PO/GRN sync deduplication (`500.0000`) → WP-43 inventory movement link (`1000.0000`, duplicate `409`) → Total actual `2000.0000`, budget `60000.0000`, variance `58000.0000` → BI & CSV → `0` `JournalEntry` rows.
- **Disposable PostgreSQL 16 (`pgvector/pgvector:pg16`, port `15453`, container removed):**
  - `ALEMBIC_SINGLE_HEAD=051_projects_and_timesheets (head)`
  - `PG16_PRJ_TABLES=11 INDEXES=50 CHECKS=15`
  - `PG16_NEGATIVE_BUDGET_CHECK=PASS`
  - `PG16_DOWNGRADE_REUPGRADE=PASS` (`050 -> 051 -> 050 -> 051`)
- **OpenAPI:** `532` paths valid (up from `497`).
- **Frontend Vitest:** `16/16` test files, `81/81` tests passed.
- **Frontend build (`tsc && vite build`):** Passed (`ProjectsPage` `28.48 kB`).
- **`git diff --check`:** Exited `0`.

## 5. Known Limitations & Boundaries

- Budget revisions, task dependency editing, task comments, document upload/download, inventory movement linking, and timesheet locking/amendments are live via REST APIs with compact forms reserved for future UI polish.
- Zero live AI execution, background agents, commits, pushes, staging/production migrations, deployments, payments, or real GL postings occurred. Pilot accounting activation remains `NO-GO` pending external `WP24-01..03`.
