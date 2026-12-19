# WP-19 — Pilot COA Control Mapping & Viewer Experience Hardening: Implementation Report

**Date:** 2026-12-19
**Branch:** `main`
**Scope:** Universal NEXUS core COA control-account mapping (`1310`, `2150`) and role-aware Finance Brain overview hardening
**Status:** **IMPLEMENTATION PASS** (Staging deployment & live staging COA execution **PENDING** CI verification and explicit deployment authorization)

---

## 1. Root Causes & Solutions

### WP-19A — Pilot COA Control Mappings (`1310`, `2150`)
- **Finding:** NEXUS resolves control accounts (`1100` AR, `2010` AP, `1310` Vendor Prepayments, `2150` Customer Advances) by `account_code` on `finance_accounts` scoped to `business_id` (no separate mapping table). The pilot business (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`) was initialized in WP-9 with 38 accounts before WP-16 added `1310` and `2150`.
- **Implementation:**
  - Added `ChartOfAccountsService.ensure_control_accounts(db, business_id, currency)` in `backend/app/services/finance/chart_of_accounts_service.py`: idempotently ensures `1310` (`ASSET` / `PREPAID_EXPENSES`, `DEBIT`, parent `1000`) and `2150` (`LIABILITY` / `OTHER_LIABILITIES`, `CREDIT`, parent `2000`) exist with `is_system=True`, `is_monetary=True`, and valid account types (raising `AccountValidationError` on type mismatch).
  - Added `POST /api/v1/finance/{business_id}/coa/ensure-control-accounts` in `backend/app/api/v1/endpoints/finance.py` protected by `require_finance_operator`, recording a `FinancialAuditEvent` (`event_category="ACCOUNT_CHANGE"`) only when accounts are newly created.

### WP-19B — Finance Brain Viewer Hardening
- **Finding:** `FinanceBrainPage.tsx` unconditionally called `POST /health-radar`, `POST /cash-forecast`, and `POST /quality-gate/evaluate` on mount. All three require `require_finance_operator` (`owner` or `admin`), causing HTTP `403` console errors for `viewer` users on initial load.
- **Implementation:**
  - Added `frontend/src/utils/financePermissions.ts` (`getFinanceOverviewCapabilities`, `resolveActiveTenantRole`) matching backend `FINANCE_READ_ROLES` and `FINANCE_OPERATION_ROLES`.
  - Updated `frontend/src/services/auth.ts` and `frontend/src/utils/tenantSelection.ts` to include `'viewer' | 'compliance_officer'` in `role` types.
  - Updated `frontend/src/App.tsx` to pass `activeRole={currentOrg?.role}` to `FinanceBrainPage` so organization switches propagate role changes immediately.
  - Updated `frontend/src/pages/FinanceBrainPage.tsx` to skip operator-only `POST` endpoints when `!canOperateFinance`, instead loading read-permitted `getWorkingCapital`, `listDecisions`, and `getLatestQualityGate`, and rendering a calm read-only notice (`data-testid="finance-viewer-notice"`).

---

## 2. Database Migration & Deployment Plan
- **Database Migration Needed:** **No** (`alembic_version` remains `043_wp16_finance_operations`).
- **Staging Changes Pending Authorization:**
  - Rebuild & deploy `nexus_backend_staging` and `nexus_frontend_staging` with `--no-deps`.
  - Execute `POST /api/v1/finance/68cda3df-76e8-4f09-b7d2-d35a71543b1b/coa/ensure-control-accounts` once as `owner` (adds `1310` and `2150` in `AED`, increasing pilot COA from 38 to 40 accounts with 0 GL postings).
  - **Rollback:** Retag `nexus-staging-backend:pre-wp19` / `nexus-staging-frontend:pre-wp19` to `:latest` and run `docker compose up -d --no-deps backend frontend`.
