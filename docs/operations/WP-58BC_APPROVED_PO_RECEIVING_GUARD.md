# WP-58BC — Approved-but-Unissued PO Receiving Guard (Local Fix)

**Date:** 2026-12-31  
**Baseline Commit:** `8bcb119f434ee1d5f537357166aae1f710e629c0` + local WP-58BA changes (no staging writes, commits, pushes, backups, migrations, or deployments)  
**Verdict:** **`PASS`** (WP-58BB Phase 7 defect closed locally; all WP-58BB phases pass in disposable local environment).

---

## 1. Root Cause

In WP-58BB Phase 7, receiving against an `APPROVED` but **unissued** PO returned **`201`** (`CREATED_GRN_ON_UNISSUED_PO` in disposable SQLite) because both backend and frontend included `APPROVED` in the eligible receiving statuses:
- `backend/app/services/procurement_service.py` (`receive_goods`) allowed `(APPROVED, ISSUED, PARTIALLY_RECEIVED)`.
- `frontend/src/pages/ProcurementPage.tsx` rendered the `Receive Goods` GRN form for `['APPROVED', 'ISSUED', 'PARTIALLY_RECEIVED']`.

---

## 2. Exact Minimal Fix

Only **`ISSUED`** and **`PARTIALLY_RECEIVED`** are now eligible for goods receiving:
1. **`backend/app/services/procurement_service.py`** (`receive_goods`, line 1149): removed `PoWorkflowStatus.APPROVED.value`.
2. **`frontend/src/pages/ProcurementPage.tsx`** (line 470): removed `'APPROVED'` from the `Receive Goods` form condition.
3. **`backend/tests/test_wp58ba_po_approval_workflow.py`**: added `test_receiving_requires_issued_or_partially_received_status` covering `DRAFT` (`400`), `PENDING_APPROVAL` (`400`), `APPROVED` unissued (`400`, zero `GoodsReceiptNote` & zero `InventoryMovement` rows), `ISSUED` & `PARTIALLY_RECEIVED` (pass status gate), `maker`/`checker` (`403`), and cross-tenant (`403`/`404`).

No workflow, permission, schema, or migration changes were introduced.

---

## 3. Validation Results

| Check | Result |
|---|---|
| `pytest test_wp58ba_po_approval_workflow.py` | **`4 passed in 2.49s`** |
| `pytest test_wp58aw test_wp58t test_wp58s test_wp58ad test_wp51` | **`15 passed`** (`19/19` total backend) |
| `wp58bb_disposable_e2e.py` (Phases 2–7 re-run) | **ALL PASS** — `draft_status: 400`, `pending_approval_status: 400`, **`approved_unissued_status: 400` (`"Cannot receive goods for PO in 'APPROVED' status."`)**, `maker/checker/viewer_grn: 403`; Phases 2–5 unchanged (`apv_count=1`, `audit_has_apv_id=true`, `auto_issued=false`, `["SUBMIT","APPROVE","COMPLETE"]`, `duplicate_status=409`, all 7 security probes `403`/`404`) |
| `ruff check` (`procurement_service.py`, `test_wp58ba_po_approval_workflow.py`) | **`All checks passed!`** |
| `npm --prefix frontend run test -- --run` | **`25/25` files, `113/113` tests passed (`1.85s`)** |
| `npm --prefix frontend run build` (`tsc && vite build`) | **Exit `0` (`5.81s`, `ProcurementPage-ChKmr09-.js`)** |
| `alembic heads` (from `backend/`) | **`058_granular_rbac_permissions (head)`** |
| `git diff --check` | Clean |

---

## 4. Remaining Limitations & Blockers

- **Local only:** Not yet committed, pushed, or deployed to staging (staging remains at `8bcb119`). Do not claim staging readiness based solely on local disposable tests — a release preflight and controlled `backend` + `frontend` staging deployment (zero migrations) are still required.
- All staging records (`PO-PR-58AZ-01`, `PO-PR-58AS-01`, `WF_NEPO_PR_STD v2`, NEPO roles) and `NEXUS Internal Pilot` remain untouched.
