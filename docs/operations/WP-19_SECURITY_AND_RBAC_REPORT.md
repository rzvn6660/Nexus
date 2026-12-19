# WP-19 — Security & RBAC Report

## 1. Backend Authorization
- `POST /api/v1/finance/{business_id}/coa/ensure-control-accounts` enforces `require_finance_operator` (`owner` or `admin` within the business's organization).
- `viewer`, `member`, `compliance_officer`, and cross-tenant users receive HTTP `403 Forbidden` (verified in `test_wp19_coa_and_viewer_hardening.py`).
- `test_r0_finance_authorization_and_identity.py` route inventory updated (`finance.router == 150`, `total_routes == 184`) and all 7 RBAC/IDOR tests pass.

## 2. Frontend Role-Aware Hardening
- `getFinanceOverviewCapabilities` (`frontend/src/utils/financePermissions.ts`) mirrors backend `FINANCE_OPERATION_ROLES` (`owner`, `admin`) and `FINANCE_READ_ROLES` (`owner`, `admin`, `member`, `viewer`, `compliance_officer`), failing closed on missing/unknown roles.
- Organization switches in `App.tsx` pass `currentOrg?.role` directly to `FinanceBrainPage`, ensuring stale operator privileges never persist when switching to an organization where the user is a `viewer`.
- Backend RBAC remains the authoritative enforcement boundary.
