# WP-58AI — Inactive Approver Security Fix & Disposable PG16 Acceptance

**Date:** 2026-12-29
**Recommendation:** **`NO-GO` (until `approvals.py:564,589,613` RBAC bypass is fixed)**
**Baseline:** `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` (unchanged)
**Scope:** Local Part A security fix + full local regression + disposable PG16 restore & mutating acceptance (live staging untouched).

---

## 1. Part A — Inactive Approver Security Fix (`PASS`)

- **`backend/app/services/approval_engine_service.py`:** Joined `UserIdentity` onto `OrganizationMembership` inside `_validate_version_payload` and added `UserIdentity.is_active.is_(True)`. Both `approver_user_ids` and `escalation_user_id` now fail closed with `ApprovalError` (HTTP `400`) for **inactive**, **unknown**, and **cross-tenant** identities across both `create_workflow` and `add_workflow_version`.
- **`backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py`:** Added inactive org member fixture (`is_active=False`) and assertions rejecting inactive `approver_user_ids`, inactive `escalation_user_id`, unknown user IDs, and cross-tenant user IDs on both `POST /workflows` and `POST /workflows/{id}/versions`.

---

## 2. Part B — Full Local Regression (`PASS`)

| Check | Result |
| --- | --- |
| Backend pytest (`test_wp58ad`, `test_wp47`, `test_wp50r`, `test_wp51`, `test_wp58s`, `test_wp58t`) | **`16 passed, 1 warning in 9.63s`** (exit `0`) |
| Frontend Vitest (`23` files incl. `wp58ad.test.ts` & `wp58af.test.ts`) | **`23 passed (23)` / `105 passed (105)`** (`2.02s`, exit `0`) |
| TypeScript & Vite build (`tsc && vite build`) | **Exit `0`** (`6.88s`, `ApprovalsPage-DcQnXOLQ.js` `58.83 kB`) |
| Ruff (`approval_engine_service.py`, `approvals.py`, `test_wp58ad_workflow_ui_and_approver_validation.py`) | **`0` errors on all new/changed lines** (`6` pre-existing `I001` notices in untouched lines `1315..1885`) |
| Alembic single head | **`058_granular_rbac_permissions (head)`** |
| `git diff --check` | **Clean** (exit `0`, LF→CRLF warnings only) |

---

## 3. Part C — Disposable PG16 Backup Restore & Mutating Acceptance

**Isolated environment:** Ephemeral `pgvector/pgvector:pg16` container `nexus_pg16_wp58ai_disposable` on `127.0.0.1:55439` (auto-removed in `finally:`; live staging `5433`/`8001`/`3001` never connected).

### 3.1 Backup Integrity & Restore Parity (`PASS`)
- Backup: `backups/wp58aa/nexus_staging_wp58aa_20261229_130623.dump.enc` (`NXBK1` + `AES-256-GCM`)
- Key fingerprint: `file-sha256-3fcab40c373b` (zero key bytes printed)
- Ciphertext SHA-256: `8eec26e8d5348c61b12751f2b1bfe9e2446967c6f647650e9c8146e038ae1b93`
- Plaintext SHA-256: `9c096ce7d68e7a7be0eaff9f1d840883b01f035b09505681550e789c42a0161f` (`PGDMP` header verified, `2,903,173` bytes)
- Wrong-key rejection: `true` | Bit-flip corruption rejection: `true`
- **Restore parity at `057`:** **EXACT MATCH** (`alembic=057_tenant_scoped_product_sku`, `rls_policies=19`, `orgs=112`, `biz=114`, `users=97`, `products=707`, `finance_journal_entries=36`)
- Disposable upgrade to `058_granular_rbac_permissions`: **PASS**
- `iam_permission_audit_events` append-only check as `nexus_app`: **`UPDATE` denied, `DELETE` denied** (**PASS**)

### 3.2 Mutating Acceptance Results (Against Disposable PG16 as RLS-Enforced `nexus_app`)

| Acceptance Test | Result | Evidence |
| --- | --- | --- |
| Inactive / escalation / unknown / cross-tenant approver IDs rejected | **PASS** | All `4` cases returned HTTP `400` |
| Unauthorized workflow admin (member checker w/o `iam.roles.manage`) | **PASS** | HTTP `403` |
| Add `v2` omits workflow-level fields → inherits `v1` config, `v1` stays `ACTIVE` | **PASS** | `v2_id=e30d7e1b`, `status=DRAFT`, `ccy=AED`, `sod=STRICT_DUAL_CONTROL`, `published_at=None` |
| Publish `v2` retires `v1`; `PR-NEPO-03` stays `PENDING` pinned to `v1` | **PASS** | `v1=RETIRED`, `v2=ACTIVE`, `PR-NEPO-03` `PENDING` on `v1` |
| Maker (owner) cannot self-approve `PR-58AI-V2` | **PASS** | HTTP `403` |
| Dedicated non-admin member checker approves `PR-58AI-V2` | **PASS** | HTTP `200`, `APPROVED` |
| **Explicit `DENY` override on `approvals.approve` blocks checker** | **FAIL — P0/P1 BLOCKER** | Returned HTTP **`200 APPROVED`** on `PR-58AI-DENY`! |

*(Harness note: `get_db_session(Depends(get_db))` shares one `Session` in production; overriding only `get_db` reproduced production RLS behavior accurately. Also verified `owner_user.token_version` JWT revocation works as designed.)*

---

## 4. Root Cause of Critical `DENY` Bypass Found

In `backend/app/api/v1/endpoints/approvals.py`:
- **Line `564`** (`POST /{business_id}/instances/{instance_id}/approve`): uses `Depends(require_finance_read)` instead of `Depends(require_permission("approvals.approve"))`.
- **Line `589`** (`POST /{business_id}/instances/{instance_id}/reject`): uses `Depends(require_finance_read)` instead of `Depends(require_permission("approvals.reject"))`.
- **Line `613`** (`POST /{business_id}/instances/{instance_id}/return`): uses `Depends(require_finance_read)` instead of `Depends(require_permission("approvals.reject"))`.

Because `require_finance_read` bypasses `RbacService.has_permission`, any user listed in `eligible_user_ids` (or matching role) can approve, reject, or return **even with an explicit `DENY` override** on `approvals.approve` / `approvals.reject`!

---

## 5. Exact Files Changed in WP-58AI
- `backend/app/services/approval_engine_service.py` (Part A `UserIdentity.is_active.is_(True)` join)
- `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py` (Part A regression tests)
- `docs/operations/WP-58AI_SECURITY_AND_DISPOSABLE_ACCEPTANCE.md` (this report)
- `CHANGELOG.md` (1-line entry)

*(All staging containers, NEPO data, Git commits, `origin/main`, and backups remain completely untouched. `nexus_pg16_wp58ai_disposable` removed.)*

---

## 6. Recommendation — **`NO-GO`**

Do **not** release yet. Approve patching `backend/app/api/v1/endpoints/approvals.py:564,589,613` from `require_finance_read` to `require_permission("approvals.approve")` / `require_permission("approvals.reject")`, updating any test if affected (note: WP-58T/W CI guard should also be checked to catch `require_finance_read` on mutating endpoints), and re-running the disposable PG16 `DENY` test before release.
