# WP-58AO — Procurement Approval UI RBAC Correction & CI Guard Path Fix

**Date:** 2026-12-30
**Verdict:** **`PASS`** (local code & tests only)
**Baseline:** Commit `ac60ebb3dd91545213f2c60c87340ce8e957acc1`, migration `058_granular_rbac_permissions`
**Boundaries Respected:** Local edits and tests only. Zero staging deployment, zero workflow `v2` publication, zero `PR-NEPO-03` edits, zero migrations, commits, pushes, or backups.

---

## 1. Root Causes Fixed

1. **`ProcurementPage.tsx` coarse button gating:** Previously gated PR `Approve`, `Return`, `Reject`, PO `Approve`, PR create/submit, and order/supplier/quote mutations on one coarse `canOperate` flag (`procurement.requests.create | procurement.requests.submit | procurement.orders.manage`). As a result, `proc-maker` (who has explicit `DENY approvals.approve`) saw `Approve` / `Return` / `Reject` buttons on submitted PR rows (backend already returned `403`).
2. **Backend permission mapping confirmed (`backend/app/api/v1/endpoints/procurement.py`):**
   - `approve_pr` (`line 434`) & `approve_po` (`line 651`) → **`approvals.approve`**
   - `reject_pr` (`line 451`), **`return_pr` (`line 462`)**, & `reject_po` (`line 668`) → **`approvals.reject`**
   - `create_pr` → `procurement.requests.create` | `submit_pr` → `procurement.requests.submit`
   - Supplier, quotation, PO create/submit/issue/GRN/bill-link, convert PR→PO → `procurement.orders.manage`
3. **CI guard working-directory assumption (`backend/tests/test_wp58t_endpoint_cutover.py`):** `CUTOVER_FILES` and `approvals.py` used repo-root-relative `pathlib.Path("backend/app/api/v1/endpoints/...")`. GitHub Actions CI runs `pytest tests/...` with `working-directory: backend`, causing path mismatch (`backend/backend/app/...`). Anchored `ENDPOINTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "app" / "api" / "v1" / "endpoints"` with zero weakened assertions (all `6` modules, exact `150` endpoint count, and explicit `approve_instance`/`reject_instance`/`return_instance` checks intact).

---

## 2. Exact Files Changed

| File | Change Summary |
| --- | --- |
| `frontend/src/services/procurement.ts` | Added `ProcurementCapabilities` interface and pure fail-closed `getProcurementCapabilities(effective, options)` helper reusing `evaluateEffectivePermission`. |
| `frontend/src/pages/ProcurementPage.tsx` | Replaced coarse `canOperate` with explicit `canCreatePr`, `canSubmitPr`, `canManageOrders`, `canApprove`, `canReject`, `isReadOnly`; PR `Approve` & PO `Approve` require `approvals.approve`; PR `Return` & `Reject` require `approvals.reject`; guarded `handleReasonSubmit` fail-closed; showed error alert when `permsError` occurs; updated read-only banner (`!permsLoading && !permsError && isReadOnly`). |
| `frontend/src/utils/wp58ao.test.ts` | Added `5` Vitest unit tests covering `proc-maker` (no approval actions), `proc-checker` (approval actions only when authorized; `DENY` respected), `viewer` (zero mutations, read-only), `owner` (all actions), and fail-closed `loading`/`error`/`null`/`undefined`. |
| `backend/tests/test_wp58t_endpoint_cutover.py` | Replaced hardcoded `backend/app/...` paths with `ENDPOINTS_DIR` anchored to `__file__`; all assertions preserved verbatim. |
| `docs/operations/WP-58AO_PROCUREMENT_UI_RBAC_FIX.md` | This report. |
| `CHANGELOG.md` | 1-line summary entry. |

---

## 3. Verification Results (`PASS`)

| Check | Working Directory | Result |
| --- | --- | --- |
| Backend pytest (`test_wp58t`, `test_wp58ad`, `test_wp58s`, `test_wp51`, `test_wp50r`, `test_wp47`) | `backend/` *(exact CI cwd)* | **`17 passed, 1 warning in 30.77s`** (exit `0`) |
| Ruff (`test_wp58t_endpoint_cutover.py`) | repo root | **`All checks passed!`** (exit `0`) |
| Frontend Vitest (`24` files incl. `wp58ao.test.ts`) | `frontend/` | **`24 passed (24)` / `110 passed (110)`** (`2.05s`, exit `0`) |
| TypeScript & Vite build (`tsc && vite build`) | `frontend/` | **Exit `0`** (`29.50s`, `ProcurementPage-CeJ6kiHB.js` `36.26 kB`) |
| `git diff --check` | repo root | **Clean** (exit `0`, LF→CRLF warnings only) |

*(Note: Backend authorization was NOT modified or weakened. `useEffectivePermissions` continues failing closed on missing org, loading, or fetch error.)*

---

## 4. Verdict — **`PASS`**
All WP-58AO objectives, frontend tests, backend regression tests from CI's working directory (`backend/`), Ruff, TypeScript, production build, and diff hygiene checks passed. Ready for controlled staging release authorization alongside existing WP-58AM/AN documentation if desired.
