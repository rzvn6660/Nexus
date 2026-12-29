# WP-58AD — Approval Workflow UI Enhancement & Member-Scoped Approver Validation

**Date:** 2026-12-29
**Verdict:** **`PASS`** (local implementation & verification complete — `15/15` backend pytest, `102/102` frontend Vitest, `tsc && vite build` exit `0`, single head `058_granular_rbac_permissions`)
**Scope:** Local implementation and tests only. No commits, pushes, backups, staging/prod deployments, migrations, accounts, or business record changes.

---

## 1. Changes Implemented

### 1.1 Backend Org-Membership Guard (`backend/app/services/approval_engine_service.py`)
- Updated `_validate_version_payload(..., db=db, organization_id=organization_id)` to validate every ID in `approver_user_ids` (and `escalation_user_id` when set) against active `OrganizationMembership` rows in `organization_id`.
- Rejects cross-tenant, non-member, or non-existent user IDs with `ApprovalError` (HTTP `400`).
- Threaded `db` and `organization_id` from both `create_workflow` and `add_workflow_version`.

### 1.2 Frontend API Client (`frontend/src/services/approvals.ts`)
- Added `addWorkflowVersion(bizId, workflowId, payload)` (`POST .../workflows/{id}/versions`).
- Added `publishWorkflowVersion(bizId, workflowId, versionId)` (`POST .../workflows/{id}/versions/{vid}/publish`).
- Added `hasStageApprover(stage)` helper (`approver_roles.length > 0 || approver_user_ids.length > 0`).
- Added optional `due_hours?: number | null` to `ApprovalStage`.

### 1.3 Frontend Workflow Builder UI (`frontend/src/pages/ApprovalsPage.tsx`)
- Replaced coarse `canAdminWorkflows(activeRole)` gating with effective granular permission **`useEffectivePermissions(activeOrgId).hasPermission('iam.roles.manage')`** (explicit `DENY` respected; coarse `admin` without `iam.roles.manage` no longer sees buttons that `403`).
- Added `approver_user_ids: string[]` to `DraftStage`, validation (`hasStageApprover`), creation payload, and `+ Add Stage` defaults.
- Loaded organization members via `OrganizationService.listMembers(activeOrgId)` when `isAdmin` and `tab === 'workflows'`.
- Added per-stage **Specific Approver Members** checkboxes in both the Workflow Builder and the new **Add Version** dialog.
- Added **Version History** display on workflow cards (`v1`, `v2`, status badge, stage roles & assigned member emails), **`Add Version`** button (saves `DRAFT` without touching active `v1` or pending instances), and **`Publish vN`** button opening an explicit confirmation dialog (`role="dialog"`).

---

## 2. Preserved Invariants
- Active `WF_NEPO_PR_STD` v1 and pending `PR-NEPO-03` v1 remain completely untouched (staging unmodified).
- Explicit `DENY` precedence, Maker/Checker self-approval prevention (`403`), existing RBAC blueprints, and `finance.py` (`97` coarse refs) preserved unchanged.
- No `admin` grant required for dedicated `member`-based procurement checker.

---

## 3. Verification Results

| Check | Result |
| --- | --- |
| Backend pytest (`test_wp58ad`, `test_wp47`, `test_wp50r`, `test_wp51`, `test_wp58s`, `test_wp58t`) | **`15 passed, 1 warning in 12.66s`** (`0` failed) |
| Ruff (`test_wp58ad`, `approval_engine_service.py`) | **`0` errors on all new WP-58AD code** (`6` pre-existing auto-fixable `I001` line-wrap notices in untouched lines `1283..1853`) |
| Frontend Vitest (`22` files incl. `wp58ad.test.ts`) | **`102 passed (102)`** (`2.00s`) |
| TypeScript & Vite production build | **Exit `0`** (`9.59s`, `ApprovalsPage-D1zZ-Pzo.js` `50.78 kB`, `index-CwjEhgMx.js` `143.19 kB`) |
| Alembic head | **`058_granular_rbac_permissions (head)`** (single head) |
| `git diff --check` (3 modified source files) | **Clean** |

---

## 4. Actual Changed Files (WP-58AD)
- **Modified:**
  - `backend/app/services/approval_engine_service.py`
  - `frontend/src/services/approvals.ts`
  - `frontend/src/pages/ApprovalsPage.tsx`
  - `CHANGELOG.md`
- **New:**
  - `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py`
  - `frontend/src/utils/wp58ad.test.ts`
  - `docs/operations/WP-58AD_WORKFLOW_UI_ENHANCEMENT.md`
