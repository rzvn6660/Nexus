# WP-58AF — Workflow Version Configuration Preservation

**Date:** 2026-12-29
**Status:** **PASS** (local changes & tests only)
**Baseline:** `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` (WP-58AA release, migration `058_granular_rbac_permissions`)
**Boundaries Respected:** Local edits and tests only. Zero commits, pushes, backups, deployments, migrations, workflow publication, account creation, or NEPO data changes.

---

## 1. Root Causes Identified

1. **Wrong "latest" version selected (`ApprovalsPage.tsx`):** `ApprovalWorkflow.versions` is ordered descending by `version_number` (`order_by="ApprovalWorkflowVersion.version_number.desc()"` in `backend/app/models/approvals.py:142`). The old **Add Version** handler indexed `wf.versions[wf.versions.length - 1]`, selecting the **oldest** version (`v1`) instead of the latest (`max(version_number)`).
2. **Page-level state leakage (`ApprovalsPage.tsx`):** Opening **Add Version** overwrote the create-workflow builder's `wfStages` state, and saving submitted unrelated page-level `wfSod` and `wfCurrency` values.
3. **Dropped workflow & stage settings (`ApprovalsPage.tsx`, `services/approvals.ts`, `endpoints/approvals.py`):**
   - Frontend dropped `effective_from`, `effective_to`, `min_amount`, `max_amount`, `department_scope`, `trigger_conditions_json`, `require_evidence`, `allow_self_approval_sole_prop`, `allow_withdrawal`, `allow_return_for_correction`, `allow_cancellation`, `escalation_hours`, and stage-level `min_amount`, `max_amount`, `escalation_role`, `escalation_user_id`, `require_comment_on_reject` (and defaulted `null` `due_hours` to `'24'`).
   - Backend `_ser_version` omitted `trigger_conditions_json`, so clients could not read or preserve it.
   - Backend `add_workflow_version` applied Pydantic defaults for omitted workflow-level fields instead of inheriting from the latest existing version.

---

## 2. Changes Made

| File | Summary |
| --- | --- |
| `backend/app/api/v1/endpoints/approvals.py` | Exposed `trigger_conditions_json` in `_ser_version`; forwarded `provided_fields=set(payload.model_fields_set)` to `ApprovalEngineService.add_workflow_version`. |
| `backend/app/services/approval_engine_service.py` | In `add_workflow_version`, queried the highest `version_number` row and inherited any workflow-level config field omitted from `provided_fields` (honoring explicit overrides including `null`). Never copies `id`, `version_number`, `status`, timestamps, `created_by`, `published_by`, or `published_at`. |
| `frontend/src/services/approvals.ts` | Added `trigger_conditions_json` and stage-level fields (`min_amount`, `max_amount`, `escalation_role`, `escalation_user_id`, `require_comment_on_reject`) to TypeScript types; added pure helpers `getLatestWorkflowVersion`, `buildVersionDraftFromLatest` (deep clone, no immutable metadata), and `buildVersionPayload`. |
| `frontend/src/pages/ApprovalsPage.tsx` | Isolated **Add Version** in its own `versionDraft` / `versionSourceNumber` state (zero coupling to `wfStages`/`wfCurrency`/`wfSod`); displayed and enabled editing of workflow-level settings (`sod_policy`, `currency`, `department_scope`, `min_amount`, `max_amount`, `escalation_hours`, `effective_from`, `effective_to`, evidence/withdrawal/return/cancellation/sole-prop flags) plus preserved `trigger_conditions_json` and stage constraint summaries; validated ranges before saving. |
| `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py` | Added `test_add_version_preserves_latest_config_and_does_not_copy_metadata` covering `v1 -> v2` full inheritance, `v2 -> v3` inheritance with explicit `null` & numeric overrides, immutable metadata exclusion, `v1` immutability + pinned PR preservation, and cross-tenant `escalation_user_id` `400` rejection. |
| `frontend/src/utils/wp58af.test.ts` | Added 3 Vitest tests covering ordering-independent `getLatestWorkflowVersion`, complete workflow/stage field preservation with zero immutable metadata leakage, and deep-clone isolation on explicit edits/clears. |

---

## 3. Verification Results

- **Backend pytest** (`test_wp58ad_workflow_ui_and_approver_validation.py`, `test_wp47_universal_approvals.py`, `test_wp50r_remediation_and_journeys.py`, `test_wp51_workflow_reliability.py`, `test_wp58s_granular_rbac.py`, `test_wp58t_endpoint_cutover.py`): **`16 passed, 1 warning in 8.35s`** (exit `0`).
- **Frontend Vitest** (`23` test files incl. `wp58af.test.ts`): **`23 passed (23)` / `105 passed (105)`** (`1.82s`, exit `0`).
- **TypeScript & Vite build** (`tsc && vite build`): **Exit `0`** (`9.37s`, `ApprovalsPage-DcQnXOLQ.js` `58.83 kB`).
- **Ruff** (`approval_engine_service.py`, `approvals.py`, `test_wp58ad_workflow_ui_and_approver_validation.py`): **`0` errors on all new/changed lines** (`6` pre-existing `I001` notices in untouched lines `1311..1881` of `approval_engine_service.py`).
- **`git diff --check`:** **Clean** (exit `0`, LF->CRLF warnings only).

---

## 4. Invariants Confirmed

- **Automated tests:** Existing `v1` remains unchanged; pending PRs (`PR-58AD-V1`, `PR-58AF-V1`) remain pinned to `v1`; new versions get fresh IDs, incremented `version_number`, `status=DRAFT`, and `published_by/at=None`; `approver_user_ids`/`escalation_user_id` org-membership validation (`400`) and `iam.roles.manage` RBAC (`403`) remain strictly enforced.
- **Staging / NEPO:** Not touched in WP-58AF (last verified read-only in WP-58AE: `WF_NEPO_PR_STD` `v1` `ACTIVE`, `PR-NEPO-03` `PENDING` pinned to `v1`, `058_granular_rbac_permissions`, `JE=36`).

---

## 5. Notes & Release Impact

- **No schema migration required** (remains single head `058_granular_rbac_permissions`).
- Out-of-scope pre-existing notices: `6` `I001` Ruff import-wrap notices in untouched lines `1311..1881` of `backend/app/services/approval_engine_service.py`.
- Minor follow-up note: the **Add Version** dialog shows stage-level constraints (`mode`, `required_approvals`, `due_hours`, `escalation_role`, `escalation_user_id`) and preserves them verbatim in the payload; editing those per-stage fields remains available in the builder/API if needed.
