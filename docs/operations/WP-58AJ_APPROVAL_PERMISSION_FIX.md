# WP-58AJ — P0/P1 Approval Permission Enforcement Fix

**Date:** 2026-12-29
**Verdict:** **`GO`** (local code + disposable PG16 acceptance complete; ready for final release preflight/authorization)
**Git Baseline:** `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` (unchanged)
**Scope:** Local security fix on `approvals.py` (`approve`, `reject`, `return`), regression tests, full verification, and disposable PG16 restore retest. Live staging untouched.

---

## 1. Root Cause & Backend Fix (`PASS`)

In `backend/app/api/v1/endpoints/approvals.py`, three mutating decision endpoints still used `Depends(require_finance_read)` instead of granular RBAC checks, bypassing `RbacService.has_permission` and explicit `DENY` overrides:

| Endpoint | Before | After | Catalog Basis (`rbac_service.py:75-76`) |
| --- | --- | --- | --- |
| `POST /{biz}/instances/{id}/approve` (`line 564`) | `require_finance_read` | **`require_permission("approvals.approve")`** | `"Approve assigned requests (Maker/Checker enforced)"` |
| `POST /{biz}/instances/{id}/reject` (`line 589`) | `require_finance_read` | **`require_permission("approvals.reject")`** | `"Reject or return assigned requests"` |
| `POST /{biz}/instances/{id}/return` (`line 613`) | `require_finance_read` | **`require_permission("approvals.reject")`** | `"Reject or return assigned requests"` |

Backward compatibility preserved: `owner` and `admin` retain both permissions in `COARSE_ROLE_DEFAULTS`; explicit `DENY` overrides base role, blueprint grants, and `ALLOW` overrides.

---

## 2. Approvals Endpoint Permission Matrix (`approvals.py`)

- **`iam.roles.manage` (`4` endpoints):** `create_workflow`, `add_workflow_version`, `publish_workflow_version`, `toggle_workflow`
- **`approvals.approve` (`7` endpoints):** `approve_instance` *(fixed)*, `reassign_stage`, `escalate_instance`, `record_material_change`, `add_evidence`, `escalate_overdue`, `expire_overdue`
- **`approvals.reject` (`2` endpoints):** `reject_instance` *(fixed)*, `return_instance` *(fixed)*
- **`require_finance_read` (`11` read + `6` requester/self-service endpoints):** `catalog`, `bi/summary`, `list_workflows`, `get_workflow`, `preview_workflow`, `inbox`, `get_instance_detail`, `get_evidence`, `list_delegations`, `list_notifications`; requester/self-service: `submit_instance`, `resubmit_instance`, `withdraw_instance`, `cancel_instance`, `create_delegation`, `revoke_delegation` *(out of WP-58AJ scope; noted transparently)*

Total cut-over granular endpoints across the 6 modules (`crm`, `procurement`, `inventory_ops`, `projects`, `hr`, `approvals`): **`147` → `150`** (`test_wp58t_endpoint_cutover.py` updated + explicit AST/regex guard locking `approve_instance`, `reject_instance`, and `return_instance`).

---

## 3. Verification Results (`PASS`)

| Check | Result |
| --- | --- |
| Backend pytest (`test_wp58ad`, `test_wp58t`, `test_wp58s`, `test_wp47`, `test_wp50r`, `test_wp51`, `test_wp49`) | **`18 passed, 1 warning in 12.74s`** (exit `0`) |
| Ruff (`approvals.py`, `test_wp58ad`, `test_wp58t`) | **`All checks passed!`** (`0` errors; `approval_engine_service.py` retains `6` pre-existing `I001` notices in untouched lines `1315..1885`) |
| Frontend Vitest (`23` files incl. `wp58ad`, `wp58af`) | **`23 passed (23)` / `105 passed (105)`** (`2.50s`, exit `0`) |
| TypeScript & Vite build (`tsc && vite build`) | **Exit `0`** (`10.45s`, `ApprovalsPage-DcQnXOLQ.js` `58.83 kB`) |
| Alembic single head | **`058_granular_rbac_permissions (head)`** |
| `git diff --check` | **Clean** (exit `0`, LF→CRLF warnings only) |

Regression test `test_explicit_deny_and_role_permissions_on_approve_reject_return` verified:
- Role-based `admin` approval (no blueprint) → `200 APPROVED`
- Unauthorized `member` on `/approve`, `/reject`, `/return` → `403`
- Maker self-approval (`owner`) → `403`
- Blueprint-assigned `member` checker approval → `200`
- Explicit `DENY approvals.approve` on both `checker` and `admin` → `403`
- Explicit `DENY approvals.reject` on `checker` for both `/reject` and `/return` → `403`
- Denied instance stays `PENDING`; redacted `PERMISSION_DENIED` audit rows recorded (zero comment text leaked)

---

## 4. Disposable PG16 Acceptance Retest (`PASS`)

Restored verified WP-58AA backup (`backups/wp58aa/nexus_staging_wp58aa_20261229_130623.dump.enc`, key fingerprint `file-sha256-3fcab40c373b`) into ephemeral `pgvector/pgvector:pg16` container `nexus_pg16_wp58ai_disposable` (`127.0.0.1:55439`, auto-removed in `finally:`; live staging `5433`/`8001`/`3001` untouched):

| Check | Result |
| --- | --- |
| Ciphertext/plaintext SHA-256 + `PGDMP` + wrong-key & corruption rejection | **PASS** (`wrong_key=true`, `corruption=true`) |
| Restore parity at `057` | **EXACT MATCH** (`rls_policies=19`, `orgs=112`, `biz=114`, `users=97`, `products=707`, `finance_journal_entries=36`) |
| Disposable migration `058_granular_rbac_permissions` upgrade | **PASS** |
| `iam_permission_audit_events` append-only (`nexus_app`) | **PASS** (`UPDATE` denied, `DELETE` denied) |
| Inactive / escalation / unknown / cross-tenant approver IDs | **PASS** (all HTTP `400`) |
| Unauthorized workflow admin (checker w/o `iam.roles.manage`) | **PASS** (HTTP `403`) |
| Add `v2` inherits `v1` config (`AED`, `STRICT_DUAL_CONTROL`), `v1` stays `ACTIVE` | **PASS** (`v2_id=f9d62483`) |
| Publish `v2` retires `v1`; `PR-NEPO-03` stays `PENDING` pinned to `v1` | **PASS** |
| Maker self-approve `403` & dedicated member checker `200 APPROVED` | **PASS** |
| Explicit `DENY` on `/approve`, `/reject`, `/return` | **PASS** (all HTTP `403`, `PR-58AJ-DENY` stays `PENDING`, `count=4` `PERMISSION_DENIED` audits) |
| Cross-tenant user attempt (`SEC_CROSS_TENANT_ATTEMPT`) | **PASS** (`DENIED`, HTTP `403`) |
| Journal entry count unchanged | **PASS** (`36`) |

---

## 5. Exact Files Changed in WP-58AJ
- `backend/app/api/v1/endpoints/approvals.py` (`3` lines changed: lines `564`, `589`, `613`)
- `backend/tests/test_wp58t_endpoint_cutover.py` (`147` → `150` + explicit guard on `approve_instance`, `reject_instance`, `return_instance`)
- `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py` (added `test_explicit_deny_and_role_permissions_on_approve_reject_return`)
- `docs/operations/WP-58AJ_APPROVAL_PERMISSION_FIX.md` (this report)
- `CHANGELOG.md` (1-line entry)

---

## 6. Combined Cumulative Release Candidate (WP-58AD + AF + AI + AJ)
Ready for final selective-commit staging release authorization:
- Modified tracked (`5`): `backend/app/api/v1/endpoints/approvals.py`, `backend/app/services/approval_engine_service.py`, `backend/tests/test_wp58t_endpoint_cutover.py`, `frontend/src/services/approvals.ts`, `frontend/src/pages/ApprovalsPage.tsx`
- New untracked (`10`): `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py`, `frontend/src/utils/wp58ad.test.ts`, `frontend/src/utils/wp58af.test.ts`, `docs/operations/WP-58AD_WORKFLOW_UI_ENHANCEMENT.md`, `docs/operations/WP-58AE_RELEASE_PREFLIGHT.md`, `docs/operations/WP-58AF_VERSION_CONFIG_FIX.md`, `docs/operations/WP-58AG_FINAL_RELEASE_PREFLIGHT.md`, `docs/operations/WP-58AH_STAGING_RELEASE_ACCEPTANCE.md`, `docs/operations/WP-58AI_SECURITY_AND_DISPOSABLE_ACCEPTANCE.md`, `docs/operations/WP-58AJ_APPROVAL_PERMISSION_FIX.md` (**`15` total**, zero DB migrations).

## 7. Verdict — **`GO`**
All local tests, Ruff on changed files, frontend build, single Alembic head, and disposable PG16 restore/security acceptance checks **PASSED**. Live staging, Git commits, `origin/main`, and backups remain completely untouched.
