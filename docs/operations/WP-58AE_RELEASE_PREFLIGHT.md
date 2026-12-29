# WP-58AE — WP-58AD Release Preflight (Read-Only)

**Date:** 2026-12-29
**Recommendation:** **`GO`** (zero database migrations required; backend + frontend selective release only)
**Git Baseline:** `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` (WP-58AA release)
**Staging Baseline:** `058_granular_rbac_permissions` (single Alembic head; no new migration in WP-58AD)
**Mode:** Strictly read-only inspection. Zero edits (other than this report), commits, pushes, backups, deploys, migrations, accounts, workflow publication, or NEPO changes.

---

## 1. Exact Release-Candidate File Manifest (`7` files)

### Modified Tracked (`3` files — `315 insertions(+), 26 deletions(-)`):
1. `backend/app/services/approval_engine_service.py` (`+38 / -3`)
2. `frontend/src/services/approvals.ts` (`+28`)
3. `frontend/src/pages/ApprovalsPage.tsx` (`+249 / -23`)

### New Files (`4` files):
1. `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py`
2. `frontend/src/utils/wp58ad.test.ts`
3. `docs/operations/WP-58AD_WORKFLOW_UI_ENHANCEMENT.md`
4. `docs/operations/WP-58AE_RELEASE_PREFLIGHT.md`

### Explicitly Excluded (unrelated / mixed):
- `CHANGELOG.md`, `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md`, and all pre-existing untracked files.
- `git diff --check` across the 3 modified source files: **clean**.

---

## 2. Live Staging Read-Only Compatibility Check (`nexus_postgres_staging`)

| Check | Live Value | Status |
| --- | --- | --- |
| `alembic_version` | `058_granular_rbac_permissions` | **PASS** (matches repo single head; **0 migrations needed**) |
| `WF_NEPO_PR_STD` | `wf_status = ACTIVE`, `v1 ver_status = ACTIVE` | **PASS** (unchanged) |
| `PR-NEPO-03` | `PENDING`, pinned to `v1` (`ACTIVE`) | **PASS** (immutable version pin preserved) |
| `organization_memberships` (NEPO) | `1` (`ceo@nepo-sim.test` `owner`) | **PASS** (unchanged) |
| `finance_journal_entries` (total) | `36` | **PASS** (unchanged) |

---

## 3. Security & Correctness Audit

1. **Org-membership guard (`approval_engine_service.py`):** `_validate_version_payload` validates every `approver_user_id` and `escalation_user_id` against active `OrganizationMembership` rows for `organization_id` (cross-tenant/non-member IDs rejected with HTTP `400`). Threaded through both `create_workflow` and `add_workflow_version`.
2. **Versioning & pin safety:** `add_workflow_version` saves `DRAFT` without touching active `v1`. `publish_workflow_version` marks `v1` `RETIRED` without mutating/deleting it; pending `PR-NEPO-03` stays pinned to `v1`.
3. **Effective `iam.roles.manage` gating:** Both backend (`approvals.py`) and frontend (`ApprovalsPage.tsx` via `useEffectivePermissions`) gate workflow policy management on `iam.roles.manage`; explicit `DENY` respected.
4. **Maker/Checker & SoD:** Self-approval returns `403`; dedicated `member`-based checker with `procurement_approver` blueprint approves `v2`-routed PRs without `admin`.

---

## 4. Test Evidence (from WP-58AD; no source edits since)
- Backend pytest (`test_wp58ad`, `test_wp47`, `test_wp50r`, `test_wp51`, `test_wp58s`, `test_wp58t`): **`15 passed, 1 warning in 12.66s`**.
- Frontend Vitest (`22` files incl. `wp58ad.test.ts`): **`102 passed (102)`** (`2.00s`).
- TypeScript & Vite build: **Exit `0`** (`9.59s`, `ApprovalsPage-D1zZ-Pzo.js` `50.78 kB`).
- Ruff: **`0` errors on all new WP-58AD code** (`6` pre-existing `I001` notices in untouched lines of `approval_engine_service.py`).
- Single Alembic head: **`058_granular_rbac_permissions (head)`**.

---

## 5. Risks & Non-Blocking Notes
- Zero schema migrations required → very low deployment risk; rollback is instant image revert (`:pre-wp58ad`).
- Minor UI note: in the **Add Version** dialog, `wfCurrency` and `wfSod` initialize from page state rather than the target workflow's latest version — operators should double-check currency/SoD if editing a multi-currency workflow.
- Existing `6` pre-existing `I001` line-wrap notices in untouched lines of `approval_engine_service.py` remain out of scope.

---

## 6. Recommendation

**`GO`** — Ready for explicit authorization to commit/push the `7`-file manifest, take a pre-deploy encrypted backup, rebuild/recreate `backend` + `frontend` only (`0` migrations), and run live browser acceptance before proceeding to `WP-58AC` multi-role provisioning.
