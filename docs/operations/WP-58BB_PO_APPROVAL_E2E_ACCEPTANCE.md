# WP-58BB — Purchase Order Approval E2E Acceptance (Local Disposable)

**Date:** 2026-12-31  
**Baseline Commit:** `8bcb119f434ee1d5f537357166aae1f710e629c0` + local WP-58BA changes (no staging writes, commits, pushes, or migrations)  
**Environment:** Disposable in-memory SQLite + FastAPI `TestClient` (staging untouched; no local standalone Vite/PG server running)  
**Verdict:** **`CONDITIONAL PASS`** (Phases 1–6 and all backend/frontend regressions **PASS**; caught **1 real Phase 7 defect**: `APPROVED` unissued POs currently remain eligible for goods receiving instead of requiring `ISSUED` or `PARTIALLY_RECEIVED` only).

---

## 1. Operating Model Note (Honest Scope)

- **Muse (`chrome_devtools` MCP):** Not used for mutations because the active Chrome tab (`Page 25`) is connected to **staging** (`http://127.0.0.1:3001`), which does not yet have WP-58BA deployed.
- **Disposable Automated E2E Matrix:** Executed `scratch/wp58bb_disposable_e2e.py` against a fresh in-memory SQLite database (zero staging/disk writes) exercising the real FastAPI routers (`procurement` + `approvals`), universal approval engine, granular RBAC, and audit writer.
- **Existing Regression Suites:** Ran `pytest` (`18/18` passed), `Vitest` (`25/25`, `113/113` passed in WP-58BA), `tsc && vite build` (exit `0` in WP-58BA), and `git diff --check` (clean).

---

## 2. Phase-by-Phase Results

| Phase | Check | Observed Result | Status |
|---|---|---|---|
| **Phase 1** | WP-58BA local diff, zero migrations, zero new perms | `6` modified files (`83 insertions(+), 5 deletions(-)`), `alembic heads`=`058_granular_rbac_permissions`, `git diff --check` clean | PASS |
| **Phase 2** | `WF_NEPO_PR_STD` + `WF_NEPO_PO_STD` (`PURCHASE_ORDER`, explicit `approver_user_ids=[checker]`) | Both `ACTIVE`; tenant isolation preserved | PASS |
| **Phase 3** | PR → Approve → Convert (`PO-58BB-01`) → Submit PO | PR flow intact (`true`); PO `submit` → **`200`**, `workflow_status=PENDING_APPROVAL`, **`apv_count=1`**, **`audit_has_apv_id=true`**, retry → **`400`** (no duplicate instance) | PASS |
| **Phase 4** | Checker approves `PO-58BB-01` once | **`200`**, `po_workflow_status=APPROVED`, **`auto_issued=false`**, immutable `apv_decisions=["SUBMIT", "APPROVE", "COMPLETE"]`, duplicate approve → **`409`** | PASS |
| **Phase 5** | Negative security matrix | `maker_self_approve=403`, `maker_self_reject=403`, `maker_self_return=403`, `viewer_approve=403`, `inv_ops_approve=403`, `explicit_deny_approve=403`, `cross_tenant_approve=404` | PASS |
| **Phase 6** | PO issuance gate (code + WP-58BA tests) | Only `APPROVED` eligible; `checker`/`inv-ops` `403`; `expected_date < order_date` blocked; zero email/GL/payment side effects; PO not issued in this test | PASS |
| **Phase 7** | Receiving gate | `DRAFT` **`400`**, `PENDING_APPROVAL` **`400`**, `maker`/`checker`/`viewer` **`403`**, **`APPROVED` (unissued) → `201` (`CREATED_GRN_ON_UNISSUED_PO` in disposable SQLite)** | **DEFECT** |
| **Phase 8** | Regression suites | `pytest` **`18 passed in 5.06s`** (`test_wp58ba`, `test_wp58aw`, `test_wp58t`, `test_wp58s`, `test_wp58ad`, `test_wp51`); `Vitest`/`tsc`/`build` passed in WP-58BA | PASS |

---

## 3. Confirmed Defect (Fix Before Staging Deployment)

- **Issue:** `APPROVED` (but **unissued**) POs are currently allowed for goods receiving.
- **Evidence:** `approved_unissued_status: 201` (`CREATED_GRN_ON_UNISSUED_PO`) in disposable in-memory SQLite.
- **Root cause (2 locations):**
  1. `backend/app/services/procurement_service.py` (`receive_goods`): allows `(APPROVED, ISSUED, PARTIALLY_RECEIVED)` instead of `(ISSUED, PARTIALLY_RECEIVED)`.
  2. `frontend/src/pages/ProcurementPage.tsx`: renders the `Receive Goods` GRN form for `['APPROVED', 'ISSUED', 'PARTIALLY_RECEIVED']` instead of `['ISSUED', 'PARTIALLY_RECEIVED']`.
- **Recommended fix (before WP-58BA staging release):** Remove `APPROVED` from both checks so only legitimately `ISSUED` (or `PARTIALLY_RECEIVED`) POs can be received, add regression assertion in `test_wp58ba_po_approval_workflow.py`, and re-run tests + build.

---

## 4. Guardrail Compliance

- Staging database, `PO-PR-58AZ-01`, `PO-PR-58AS-01`, `WF_NEPO_PR_STD v2`, NEPO roles, `NEXUS Internal Pilot`, and production were **not modified**.
- Zero commits, pushes, backups, deployments, migrations, real GRNs, stock movements, or GL postings occurred.
