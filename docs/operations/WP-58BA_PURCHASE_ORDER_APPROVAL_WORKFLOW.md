# WP-58BA — Purchase Order Approval Workflow (Local Implementation)

**Date:** 2026-12-31  
**Baseline Commit:** `8bcb119f434ee1d5f537357166aae1f710e629c0` (local only — no commit, push, migration, backup, or staging deploy performed)  
**Verdict:** **`PASS`** (Minimal extension reusing the existing universal approval engine and granular RBAC; zero migrations, zero new permissions, zero parallel workflow systems).

---

## 1. Architecture & Minimal Design

Phase 1 audit confirmed that **`PURCHASE_ORDER`** was already registered in `backend/app/services/approval_module_bridge.py` (`ENTITY_CATALOG`, `extract_source_record`, and `apply_decision_writeback`), and `ApprovalsPage.tsx` loads that catalog dynamically for creating/versioning/publishing workflows with explicit `approver_user_ids`.

**Only missing wiring (implemented minimally):**
1. `ProcurementService.po_action("submit")` now mirrors `transition_pr("submit")`: checks for an existing `PENDING` `ApprovalInstance` (`entity_type="PURCHASE_ORDER"`), resolves the active matching `PURCHASE_ORDER` workflow via `ApprovalEngineService.resolve_matching_workflow(...)`, and atomically creates a single `PENDING` `ApprovalInstance` via `submit_module_record(...)` with `approval_instance_id` recorded in `PO_SUBMIT` audit summary.
2. Added `ProcurementService.po_action("return")` + `POST /api/v1/procurement/{business_id}/purchase-orders/{po_id}/return` (`require_permission("approvals.reject")`) + `apply_decision_writeback` dispatch for `return` so returned POs move cleanly back to `DRAFT` with immutable `apv_decisions` history and `PO_RETURN` audit event.
3. Added `expected_date >= order_date` guard in `po_action("issue")` (blocks issuing `PO-PR-58AS-01` or any historical reversed-date PO without silently rewriting dates).
4. `po_action("approve")` never auto-issues POs (`issued_at` remains `null` until authorized `issue`).
5. Frontend `ProcurementPage.tsx` + `services/procurement.ts`: added `Return` and `Reject` buttons gated on `canReject` alongside `Approve` (`canApprove`) when `po.workflow_status === 'PENDING_APPROVAL'`, keeping `Issue` gated on `canManageOrders && workflow_status === 'APPROVED'` and `Receive Goods` gated on `canReceiveGoods && ['APPROVED', 'ISSUED', 'PARTIALLY_RECEIVED']`.

### Lifecycle
```text
DRAFT / REVIEW
  → (submit, procurement.orders.manage) → PENDING_APPROVAL [+ auto ApprovalInstance if active PURCHASE_ORDER workflow matches]
  → (approve, approvals.approve + stage eligibility + Maker≠Checker) → APPROVED [never auto-issued]
  → (return / reject, approvals.reject) → DRAFT [with reason + immutable decision history]
  → (issue, procurement.orders.manage + expected_date >= order_date) → ISSUED
  → (receive_goods, inventory.stock.manage) → PARTIALLY_RECEIVED → RECEIVED
```

---

## 2. Role-to-Permission Matrix (Zero New Permissions / Zero Migrations)

| Action | Canonical Permission | `proc-maker` | `proc-checker` | `inv-ops` | `viewer` | `owner` |
|---|---|:---:|:---:|:---:|:---:|:---:|
| Create / revise / submit PO | `procurement.orders.manage` | ✅ | ❌ | ❌ | ❌ | ✅ |
| Approve PO | `approvals.approve` | ❌ | ✅ (when stage-assigned) | ❌ | ❌ | ✅ |
| Reject / Return PO | `approvals.reject` | ❌ | ✅ (when stage-assigned) | ❌ | ❌ | ✅ |
| Issue PO (after `APPROVED`) | `procurement.orders.manage` | ✅ | ❌ | ❌ | ❌ | ✅ |
| Receive Goods (GRN) | `inventory.stock.manage` | ❌ | ❌ | ✅ | ❌ | ✅ |

---

## 3. Exact Changed-File Manifest

- Modified:
  - `backend/app/api/v1/endpoints/procurement.py`
  - `backend/app/services/procurement_service.py`
  - `backend/app/services/approval_module_bridge.py`
  - `backend/tests/test_wp58t_endpoint_cutover.py` (CI guard updated `150 -> 151`)
  - `frontend/src/services/procurement.ts`
  - `frontend/src/pages/ProcurementPage.tsx`
  - `CHANGELOG.md` (tracked separately from release manifest)
- New:
  - `backend/tests/test_wp58ba_po_approval_workflow.py`
  - `docs/operations/WP-58BA_PURCHASE_ORDER_APPROVAL_WORKFLOW.md`

---

## 4. Migration Requirements

**None.** Alembic remains at single head **`058_granular_rbac_permissions`**. All `PURCHASE_ORDER` workflow rows reuse existing `apv_workflows`, `apv_workflow_versions`, `apv_workflow_stages`, `apv_instances`, and `apv_decisions` tables.

---

## 5. Local Validation Results

| Check | Result |
|---|---|
| `pytest test_wp58ba_po_approval_workflow.py` | **`3 passed in 2.44s`** (covers inactive/cross-tenant approver rejection, auto-create single `PENDING` `ApprovalInstance`, early issue/GRN `400`, maker self-approve/explicit-`DENY`/`inv-ops` `403`, authorized checker approve w/o auto-issue, immutable `SUBMIT`/`APPROVE`/`COMPLETE` history, duplicate decision guard, `checker`/`inv-ops` issue `403`, authorized issue `200`, `return` to `DRAFT`, reversed-date issue block) |
| `pytest test_wp58aw test_wp58t test_wp58s test_wp58ad` | **`12 passed`** (`15/15` total backend; `151/151` endpoint cut-over guard) |
| `ruff check` on changed Python files | **`0` errors in changed lines** (2 pre-existing `I001` import-order notices in untouched `procurement.py:19-20` and `approval_module_bridge.py:9`) |
| `npm --prefix frontend run test -- --run` | **`25/25` files, `113/113` tests passed (`2.58s`)** |
| `npm --prefix frontend run build` (`tsc && vite build`) | **Exit `0` (`5.79s`, `ProcurementPage-B9g_nhZz.js`)** |
| `alembic heads` (from `backend/`) | **`058_granular_rbac_permissions (head)`** |
| `git diff --check` | Clean |

---

## 6. Remaining Blockers & Release Recommendation

- **Staging untouched:** No staging workflows, NEPO users, roles, `PO-PR-58AZ-01`, `PO-PR-58AS-01`, GRNs, stock movements, or GL entries were modified.
- **Recommendation:** Ready for a controlled `backend` + `frontend` staging release (no migration), followed by Owner creation/publication of `WF_NEPO_PO_STD` (`PURCHASE_ORDER`, explicit `approver_user_ids` assigning `proc-checker` without `admin`), approving/issuing `PO-PR-58AZ-01`, and running live `inv-ops` goods receiving into `WH-NEPO-DXB`.
