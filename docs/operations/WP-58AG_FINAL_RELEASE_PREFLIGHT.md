# WP-58AG — Final WP-58AD/AF Release Preflight (Read-Only)

**Date:** 2026-12-29
**Recommendation:** **`GO`** (zero database migrations; selective `backend` + `frontend` staging release only)
**Git Baseline:** `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` (WP-58AA release)
**Alembic Head (Repo & Staging):** `058_granular_rbac_permissions (head)` (**`0` migrations required**)
**Mode:** Strictly read-only inspection. Zero source/doc edits (other than this report), zero commits, pushes, backups, deployments, migrations, accounts, workflow publication, or business data changes.

---

## 1. Exact Approved Release-Candidate Manifest (`11` files)

### Modified Tracked (`4` files — `700 insertions(+), 33 deletions(-)`):
1. `backend/app/api/v1/endpoints/approvals.py` (`+2 / -0`)
2. `backend/app/services/approval_engine_service.py` (`+83` diff lines)
3. `frontend/src/services/approvals.ts` (`+165 / -0`)
4. `frontend/src/pages/ApprovalsPage.tsx` (`+483` diff lines)

### New Untracked Approved Files (`7` files):
5. `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py`
6. `frontend/src/utils/wp58ad.test.ts`
7. `frontend/src/utils/wp58af.test.ts`
8. `docs/operations/WP-58AD_WORKFLOW_UI_ENHANCEMENT.md`
9. `docs/operations/WP-58AE_RELEASE_PREFLIGHT.md`
10. `docs/operations/WP-58AF_VERSION_CONFIG_FIX.md`
11. `docs/operations/WP-58AG_FINAL_RELEASE_PREFLIGHT.md`

### Explicitly Excluded (do NOT stage):
- **Modified tracked (unrelated / mixed):**
  - `CHANGELOG.md` (multi-WP history; exclude unless selectively cherry-picked)
  - `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` (1-line pre-existing link edit referencing WP-52D)
- **Pre-existing untracked (unrelated):**
  - `.agents/`, `backend/reports/`, `docs/operations/WP-11_*` through `WP-58R_*`, `docs/reports/*`, `docs/strategy/`, `phase4c_user_prompt.txt`, `phase4c_user_prompt_full.txt`, `skills/`, `subagents/`

---

## 2. Hygiene, Secrets & Unintended-Change Audit

| Check | Result |
| --- | --- |
| `git diff --check` (4 modified source files) | **PASS** (exit `0`, LF→CRLF warnings only) |
| Secret scan on diff & 6 new test/report files | **PASS** (`0` real secrets; only synthetic `password_hash="x"` test fixtures in `test_wp58ad_workflow_ui_and_approver_validation.py:65-69`) |
| `approvals.py` permission / route diff | **PASS** (`+2` lines only: `trigger_conditions_json` in `_ser_version` and `provided_fields=set(payload.model_fields_set)` in `add_workflow_version`; `require_permission("iam.roles.manage")` untouched) |
| `approval_engine_service.py` auth / tenant diff | **PASS** (only tightens `approver_user_ids`/`escalation_user_id` check against active `OrganizationMembership` for `organization_id`, and inherits omitted workflow-level config from highest `version_number` without copying immutable metadata) |
| Staging env / unauth health check | **PASS** (`CONTINUOUS_SCHEDULER_ENABLED=false`; unauth `GET /api/health/operations` returns `{"detail":"Authentication credentials were not provided..."}`) |

---

## 3. Live Staging Baseline Verification (Read-Only)

| Check | Live Value | Status |
| --- | --- | --- |
| Staging containers (`docker ps`) | `6/6` healthy (`nexus_backend_staging` created `2026-12-29T13:13:18Z`, `nexus_frontend_staging` created `2026-12-29T13:13:24Z`, matching WP-58AA release) | **PASS** |
| `alembic_version` | `058_granular_rbac_permissions` (matches repo single head) | **PASS** |
| `WF_NEPO_PR_STD` | `wf_status = ACTIVE`, `v1 ver_status = ACTIVE` | **PASS** |
| `PR-NEPO-03` | `PENDING`, pinned to `v1` | **PASS** |
| `finance_journal_entries` | `36` | **PASS** |
| NEPO `organization_memberships` | `1` | **PASS** |

---

## 4. Regression & Compatibility Evidence (from WP-58AF; zero source edits since)

- **Backend pytest** (`test_wp58ad`, `test_wp47`, `test_wp50r`, `test_wp51`, `test_wp58s`, `test_wp58t`): **`16 passed, 1 warning in 8.35s`** (exit `0`).
- **Frontend Vitest** (`23` files incl. `wp58ad.test.ts` & `wp58af.test.ts`): **`23 passed (23)` / `105 passed (105)`** (`1.82s`, exit `0`).
- **TypeScript & Vite build** (`tsc && vite build`): **Exit `0`** (`9.37s`, `ApprovalsPage-DcQnXOLQ.js` `58.83 kB`).
- **Ruff:** **`0` errors on all new/changed lines** (`6` pre-existing `I001` import-wrap notices in untouched lines `1311..1881` of `approval_engine_service.py`).
- **Alembic:** **`058_granular_rbac_permissions (head)`** (single head, zero schema changes).

---

## 5. Scope Covered by Combined Release

- **WP-58AD:** Backend `approver_user_ids` + `escalation_user_id` active `OrganizationMembership` validation (`400` cross-tenant/non-member); frontend `addWorkflowVersion`/`publishWorkflowVersion`/`hasStageApprover`; org-member multi-select; version history & explicit Publish confirmation modal; `iam.roles.manage` UI permission gating.
- **WP-58AF:** Fixed DESC-ordered latest-version selection (`max(version_number)`), isolated **Add Version** draft state from create-workflow builder defaults, exposed `trigger_conditions_json`, inherited omitted workflow-level fields on `POST .../versions` via `provided_fields` (honoring explicit `null`/overrides, never copying immutable metadata), and preserved all workflow/stage settings unless explicitly changed.

---

## 6. Deployment & Rollback Plan (Requires Separate Authorization)

1. Selectively stage & commit ONLY the `11`-file manifest (never `git add -A`) and push `main` to `origin`.
2. Create encrypted pre-release staging backup (verified key fingerprint `file-sha256-3fcab40c373b`).
3. Tag current staging images `:pre-wp58ag`; rebuild & recreate **`backend` + `frontend` only** (`0` migrations; leave Postgres, Redis, Scheduler, Mailpit untouched).
4. Run live read-only + UI smoke check (`6/6` healthy, `alembic=058`, `WF_NEPO_PR_STD` `v1` `ACTIVE`, `PR-NEPO-03` `PENDING` pinned to `v1`, `JE=36`, verify **Add Version** pre-fills `AED`/`STRICT_DUAL_CONTROL`/workflow settings cleanly without publishing).
5. **Rollback:** Instant image revert to `:pre-wp58ag` (`0` DB rollback needed).

---

## 7. Known Non-Blocking Notes

- `6` pre-existing `I001` Ruff notices in untouched lines `1311..1881` of `backend/app/services/approval_engine_service.py`.
- In the **Add Version** dialog, per-stage constraints (`mode`, `required_approvals`, `due_hours`, `escalation_role`, `escalation_user_id`) are displayed and preserved verbatim; inline editing of those stage fields remains in the builder/API.
- Staging container env explicitly sets `CONTINUOUS_SCHEDULER_ENABLED=false`; `AUTOSTART`/docs/LLM flags were not set in container env (defaulting to disabled in app config).

---

## 8. Final Verdict

**`GO`** — All 10 preflight checks passed. Ready for explicit user authorization to execute the controlled `11`-file WP-58AD/AF staging release.
