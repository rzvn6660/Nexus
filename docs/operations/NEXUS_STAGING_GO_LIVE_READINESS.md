# NEXUS — Staging Go-Live Readiness Audit

**Date:** 2026-12-14
**Repository:** `rzvn6660/Nexus` (`C:\Users\rizvi\nexus`)
**Branch / HEAD:** `main` @ `296c0b5` (`docs: validate WP-3 off-site storage options`)
**Alembic Head:** `041_finance_ws1_fx_tax_accruals`
**Audit Mode:** Strictly read-only product & workflow inspection (no code changes, no cloud/DR work, no scheduler activation)

---

## Executive Answer

**Verdict:** **NOT READY FOR DAILY INTERNAL OPERATIONS** (Core GL, AR/AP subledgers, Maker/Checker controls, and BI backends are implemented and tested, **but critical daily operational UIs and commercial workflows are missing or unwired**).

### What exactly must we fix, in what order, to make NEXUS genuinely usable for internal business operations in staging?

1. **Step 1 — Wire GL-Backed Historical Financial Statements & Trial Balance in the UI (`P0` / `P1`)**:
   - Connect `GET /{business_id}/statements/income-statement`, `balance-sheet`, `cash-flow`, and `GET /{business_id}/trial-balance` (`backend/app/api/v1/endpoints/finance.py`) into `FinanceBrainPage.tsx` so operators can view actual GL-backed P&L, Balance Sheet, Cash Flow, and Trial Balance (currently `frontend/src/` has **0 references** to these 4 endpoints; only FP&A `three_statement` projections are exposed).
2. **Step 2 — Remove Hardcoded `'biz-pilot-001'` Fallbacks & Enforce Active Business Context (`P0`)**:
   - Audit and replace hardcoded `'biz-pilot-001'` defaults (e.g., `frontend/src/pages/OverviewPage.tsx` lines 78–81) with explicit active-business selection / empty-state routing so multi-business users never silently read pilot data.
3. **Step 3 — Complete Customer & Product Master CRUD (`P1`)**:
   - Add `POST/PATCH /{business_id}/customers` and `POST/PATCH /{business_id}/products` endpoints (currently missing in `backend/app/api/v1/endpoints/finance.py` and all other endpoint files) and wire creation/edit UI in `OperationalAccountingWorkspace.tsx` (currently only `SearchableSelect` lookups exist; users cannot create customers or products without CSV upload).
4. **Step 4 — Improve AR/AP Payment & Allocation Usability (`P1`)**:
   - Replace the manual `Staged Payment ID` text input (`OperationalAccountingWorkspace.tsx` lines 390, 497) with a selectable list of staged/submitted/verified payments, plus multi-invoice/multi-bill payment allocation visibility so Checker users can review and post payments across page reloads.
5. **Step 5 — Implement Reusable Commercial & Purchasing Workflow (`P1`)**:
   - Build Customer Quotations, Sales Orders, Purchase Orders, Goods Receipt Notes (GRN), and Three-Way Matching (currently **0 matching symbols** across `backend/app/**/*.py` and `frontend/src/`) with clean conversion to AR Invoices / Vendor Bills.
6. **Step 6 — Re-verify Staging Containers, E2E Suite, & Operational Smoke Test (`P0` Gate before internal use)**:
   - Bring staging containers back online (currently offline after the `2026-12-14` host restart), run migrations/health checks, execute Playwright E2E + PostgreSQL integration checks against staging, and verify role-based user flows end-to-end while keeping `CONTINUOUS_SCHEDULER_ENABLED=false` unless explicitly authorized.

---

## 1. Current Implementation & Staging Baseline

| Dimension | Verified State | Evidence |
| --- | --- | --- |
| **Git Baseline** | `main` @ `296c0b5`; clean tracked tree; 22 pre-existing untracked entries preserved | `git log -n 5 --oneline`, `git status --short` |
| **Recent Milestones** | WP-1 (`4c90415`), WP-2A (`8860ab0`), WP-2B (`af77f42`), WP-3/WP-3A (`855cab9`, `296c0b5`) | `git log -n 5 --oneline` |
| **Database Revision** | `041_finance_ws1_fx_tax_accruals` | Verified prior baseline |
| **CI Status** | GitHub Actions CI passed on WP-2A commit `8860ab0` (run `#48255594525`); subsequent commits `af77f42`, `855cab9`, `296c0b5` are docs-only | Commit history |
| **Staging Runtime** | Containers currently offline following `2026-12-14` host restart (`dockerDesktopLinuxEngine` pipe unavailable in prior check) | Host status |
| **Staging Safety Flags** | `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_INTERVAL_SECONDS=300`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false` | `infra/staging/staging.env` |

---

## 2. End-to-End Workflow Readiness Matrix (Frontend → Backend → DB)

| # | Workflow | Status | Evidence & File Paths | Business Impact | Recommended Fix |
| --- | --- | --- | --- | --- | --- |
| **1** | **Authentication & Role Permissions** | **Working** | Backend: `backend/app/api/v1/endpoints/auth.py` (`POST /signup`, `POST /login`, `POST /logout`, `GET /me`), `require_finance_read`, RBAC route coverage verified in CI (`test_r0_finance_authorization_and_identity.py`, 105 routes). Frontend: `LoginPage.tsx`, `SignupPage.tsx`. | Users can authenticate and endpoints enforce RBAC and `business_id` scoping. | Add UI role/permission visibility and negative RBAC E2E checks for non-admin users. |
| **2** | **Tenant / Company Onboarding & Configuration** | **Partially working** | Backend: `businesses.py` (`GET/POST/PATCH/DELETE`), `onboarding.py` (`GET /status`, `POST /business`, `/context`, `/data`, `/complete`). Frontend: `OnboardingPage.tsx`, `BusinessSettingsPage.tsx`, `OverviewPage.tsx` (lines 78–81 fallback to `'biz-pilot-001'`). | New companies can be created/onboarded, **but** UI pages that fall back to `'biz-pilot-001'` risk showing pilot data if active business context is unset. | Remove `'biz-pilot-001'` fallback across all frontend pages; require explicit business selection or redirect to onboarding. |
| **3** | **Customer & Supplier Management** | **Partially working** | Suppliers: `createSupplier` + `Add Supplier` UI in `OperationalAccountingWorkspace.tsx` (lines 406–415). Customers: **no `POST /{business_id}/customers` endpoint** in `backend/app/api/v1/endpoints/`; UI only has `SearchableSelect` lookup (`listCustomers`). | Operators can add suppliers in UI, **cannot create or edit customers in UI** (must rely on CSV data ingestion). | Implement `POST/PATCH /{business_id}/customers` with RBAC + `business_id` scoping, and add Customer CRUD modal/panel in `OperationalAccountingWorkspace.tsx`. |
| **4** | **Products & Services** | **Partially working** | Backend/Frontend only expose product lookup (`listProducts` for `SearchableSelect` in `OperationalAccountingWorkspace.tsx` lines 569–579). **No `POST /{business_id}/products` endpoint** exists in `backend/app/api/v1/endpoints/`. | Operators cannot create, price, or update products/services interactively in the UI. | Implement `POST/PATCH /{business_id}/products` (SKU, name, type, default price/cost, tax category) and add Product Catalog CRUD UI. |
| **5** | **Sales Quotations, Orders & Invoices** | **Partially working** (Invoices working; Quotations & Sales Orders **Missing**) | Backend/Frontend search for `quotation\|sales_order` across `backend/app/**/*.py` returned **0 matches**. AR Invoices work: create draft, `Issue & Post GL`, aging (`OperationalAccountingWorkspace.tsx` lines 340–368). | Direct AR invoicing works, **but** businesses cannot issue customer quotes, convert quotes to sales orders, or track order fulfillment before billing. | Build `quotations` and `sales_orders` models, endpoints, and UI with 1-click conversion to AR Invoice. |
| **6** | **Purchase Orders & Supplier Bills** | **Partially working** (Vendor Bills working; POs, GRNs & 3-Way Match **Missing**) | Search for `purchase_order\|goods_receipt\|three_way` across `backend/app/**/*.py` returned **0 matches**. Vendor Bills work: `Create Draft Bill`, `Approve & Post GL`, aging (`OperationalAccountingWorkspace.tsx` lines 417–475). | Direct vendor bill entry works, **but** purchasing controls (PO approval, receiving/GRN, and PO-GRN-Bill three-way matching) do not exist. | Build `purchase_orders`, `goods_receipt_notes`, and three-way matching before AP bill approval. |
| **7** | **Payments, Receipts & Allocations** | **Partially working** | Maker/Checker payment flows exist for AR (`draftInvoicePayment`, `submitInvoicePayment`, `verifyInvoicePayment`, `rejectInvoicePayment`) and AP (`draftBillPayment`, `submitBillPayment`, `authorizeBillPayment`, `rejectBillPayment`) in `financeIntelligence.ts` (lines 914–944) and `OperationalAccountingWorkspace.tsx` (lines 370–399, 477–505). However, `Staged Payment ID` is a raw text input (lines 390, 497) with no pending-payments queue table. | Maker/Checker separation works in one session, **but** if a Checker reloads or logs in separately, there is no UI list of staged/submitted payments to pick from, and no batch/split allocation UI. | Add `Pending Payments` queue tables for AR and AP with `SearchableSelect`/row-click selection, and add payment allocation across multiple invoices/bills. |
| **8** | **General Ledger & Journal Entries** | **Working** | `OperationalAccountingWorkspace.tsx` (`journals`, `periods`, `accruals`, `fixed_assets` tabs) + `R5AccountingWorkspace.tsx` (`opening_balances`, `bank_reconciliation` tabs) expose manual journal draft/post/reverse, pre-close checks, period close/reopen, accruals, fixed assets, opening balances, and bank reconciliation. | Core GL integrity, double-entry, period close locks, and audit events are operational. | Expand Playwright E2E assertions to cover multi-line journal balancing, period-lock rejection, and bank reconciliation matching end-to-end. |
| **9** | **Accounts Receivable & Payable** | **Working** (subledger & aging) | `OperationalAccountingWorkspace.tsx` (`receivables`, `payables` tabs) with `SearchableSelect` for Customer, Invoice, Supplier, Vendor Bill (`WP-1`), plus AR/AP aging totals (`arAging?.total_outstanding`, `apAging?.total_outstanding`). | AR/AP subledgers, aging, and GL posting work and are covered by WP-1 tests. | Add invoice/bill PDF/printable view and overdue reminder status visibility. |
| **10** | **Tax, Currencies & Exchange Rates** | **Working** (backend + R5 UI) | `R5AccountingWorkspace.tsx` (`tax_fx` tab: Tax Policies `AE-VAT-5`, tax calculation preview, FX rates, FX revaluation). Backend WS1 (`test_ws1_fx_tax_accruals.py`) verified against PostgreSQL 16 in CI. | Multi-currency FX, realized FX on settlement, and configurable tax policies work. | Add UI validation/guardrails for missing FX rates on invoice/bill dates and tax policy assignment per line item. |
| **11** | **Financial Statements & Reports** | **Broken / Unwired in UI** | Backend `finance.py` implements `GET /{business_id}/statements/income-statement`, `balance-sheet`, `cash-flow`, and `GET /{business_id}/trial-balance`. **Frontend (`frontend/src/`) has 0 references to any of these 4 endpoints.** `FinanceBrainPage.tsx` only shows FP&A `three_statement` projections. | Users **cannot view actual GL-backed Trial Balance, P&L, Balance Sheet, or Cash Flow** in the UI — a critical blocker for daily accounting operations. | Wire all 4 GL statement endpoints into a dedicated Financial Statements & Trial Balance view in `FinanceBrainPage.tsx` with period/date-range filters and CSV export. |
| **12** | **Dashboard, BI & Analytics** | **Partially working** | `OverviewPage.tsx` calls `UnifiedBIService.getExecutiveOverview` & `getPredictiveTrends` (`bi.py`) + classic `analytics.ts`; `AnalyticsPage.tsx` calls `getFinancialSummary`, `getProductRankings`, `getCustomerSegments`, time series. Other BI routes (`customer-performance`, `retention-bridge` in `bi.py`) exist. `OverviewPage.tsx` falls back to `'biz-pilot-001'`. | Executive and classic BI views exist, **but** multi-industry ground-truth validation (Retail, Wholesale, B2B Services, SaaS, Manufacturing) has not been executed, and fallback business ID is unsafe. | Remove `'biz-pilot-001'` fallback, verify all BI metrics against independent ground-truth datasets, and surface clear empty states when a new business has no transactions yet. |

---

## 3. Prioritized Blocker Backlog (`P0` / `P1` / `P2`)

### P0 — Prevents Safe Internal Use
1. **Unwired GL Financial Statements & Trial Balance (`frontend/src/`)**: Operators cannot inspect actual GL-backed Income Statement, Balance Sheet, Cash Flow, or Trial Balance in the UI (`finance.py` endpoints exist but have 0 frontend callers).
2. **Hardcoded `'biz-pilot-001'` UI Fallback (`OverviewPage.tsx` lines 78–81 & any siblings)**: Silent fallback to pilot business ID risks cross-business confusion or displaying wrong-tenant metrics when `localStorage` lacks `nexus_business_id`.
3. **Staging Runtime Offline**: Staging Docker containers are currently down after the `2026-12-14` host restart and must be brought up, migrated/checked, and smoke-tested before internal users access staging.

### P1 — Prevents Practical Daily Use
1. **Missing Customer & Product Master CRUD**: No `POST/PATCH` endpoints or UI forms for Customers and Products (`finance.py`, `OperationalAccountingWorkspace.tsx`).
2. **Staged Payment ID UX Gap (`OperationalAccountingWorkspace.tsx` lines 390, 497)**: Checkers need a clickable queue of `DRAFT` / `SUBMITTED` payments instead of pasting a raw UUID/ID, plus multi-invoice/bill allocation support.
3. **Missing Commercial & Purchasing Workflows**: Quotations, Sales Orders, Purchase Orders, Goods Receipt Notes (GRN), and Three-Way Matching are completely absent (`0` matches in `backend/app/`).
4. **Independent BI Ground-Truth Validation**: Validate BI calculations (`bi.py`, `analytics.py`) against independent reference datasets across non-pilot business models.

### P2 — Improvements (Post Internal Go-Live)
1. **Printable / PDF Invoices, Quotes, POs, and Statements**.
2. **Inventory Valuation & Multi-Warehouse Depth** (transfers, reservations, cycle counts beyond single receipt/adjustment movements).
3. **Expanded Playwright E2E Coverage** for opening balances, bank reconciliation, multi-line journals, and negative RBAC checks.
4. **Scheduler Activation & Off-site Backup Replication (WP-3)** when ready for automated background intelligence and durable cloud DR.

---

## 4. Existing Test Coverage & Verification Gaps

- **Backend Unit & Integration Tests:** Ordinary backend suite + PostgreSQL 16 integration tests (`REQUIRE_POSTGRES=true`, including `test_ws1_fx_tax_accruals.py`, `test_wp2_scheduler_resilience_pg.py`, and `test_r0_finance_authorization_and_identity.py` covering 105 routes) pass in CI (`8860ab0`).
- **Browser E2E (`backend/tests/e2e/test_wp1_browser_e2e.py`):** Covers Auth, AR, AP, Accruals, SearchableSelect, and basic navigation in CI.
- **Key Coverage Gaps:**
  - No frontend tests for GL Financial Statements (because the UI is not wired yet).
  - No tests for Customer/Product CRUD or Quotations/SO/PO/GRN/3-Way Match (not implemented yet).
  - No cross-session Checker payment queue E2E test.
  - No independent multi-industry BI calculation verification suite.

---

## 5. Dependency-Aware Implementation Sequence & Acceptance Criteria

| Phase | Scope | Dependencies | Acceptance Criteria |
| --- | --- | --- | --- |
| **Stage 1 (P0 Fix)** | Wire GL Financial Statements & Trial Balance UI + remove `'biz-pilot-001'` fallbacks | None | Users can open Income Statement, Balance Sheet, Cash Flow, and Trial Balance backed by live GL endpoints; no page falls back to `'biz-pilot-001'`. |
| **Stage 2 (P1 Master Data & Payments)** | Customer & Product CRUD endpoints + UI; AR/AP Pending Payments queue & allocation UX | Stage 1 | Users can create/edit Customers & Products in UI; Maker creates payment and Checker selects it from a pending list after page reload and posts to GL. |
| **Stage 3 (P1 Commercial & Purchasing)** | Quotations → Sales Orders → AR Invoices; Purchase Orders → GRN → 3-Way Match → Vendor Bills | Stage 2 (Customer/Product/Supplier masters) | Full quote-to-cash and procure-to-pay flows work end-to-end with tenant isolation, RBAC, and GL posting only at invoice/bill/GRN points. |
| **Stage 4 (Staging Verification & BI Check)** | Bring staging containers online; run PG16 + Playwright E2E; run independent BI ground-truth check | Stages 1–3 | Staging healthy (`CONTINUOUS_SCHEDULER_ENABLED=false`), E2E + PG16 green, BI metrics match ground-truth calculations within rounding tolerance. |
