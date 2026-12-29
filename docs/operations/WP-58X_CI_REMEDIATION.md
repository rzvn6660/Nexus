# WP-58X-CI — GitHub Actions Run #145 Remediation

**Date:** 2026-12-29
**Run:** `52315088355` (commit `dbf5d7b4974d36e0ba365c5041523cc124a8309e`)
**Verdict:** **`PASS`** (all `4/4` CI #145 backend failures reproduced and fixed locally; zero guards weakened)
**Scope:** Local test remediation only. No commits, pushes, backups, staging/prod deployments, NEPO business data changes, GL postings, or payments.

---

## 1. Failure Matrix & Root Causes

| # | Test | Root Cause | Fix Applied | Result |
| ---: | --- | --- | --- | --- |
| 1 | `backend/tests/test_config.py::test_alembic_full_migration_chain` | Hardcoded head allowlist stopped at `056_tenant_rls_policies` (did not recognize `057` or `058`). | Replaced stale allowlist with structural single-head, cycle-free full-chain walk (`len(visited) == len(chain)`). Never goes stale on future migrations. | **PASS** |
| 2 | `backend/tests/test_models.py::test_unique_constraints` | Test created two `Product` rows with `business_id=None`, expecting global SKU uniqueness; migration `057` replaced global uniqueness with `(business_id, sku)`. | Updated test to assert duplicate `(business_id, sku)` raises `IntegrityError` while same SKU across different businesses (`biz-uq-a` vs `biz-uq-b`) succeeds. | **PASS** |
| 3 | `backend/tests/test_wp50r_remediation_and_journeys.py::test_p1_1_bidirectional_approval_sync_and_rollback` | WP-58N made `PR /submit` auto-create the single `PENDING` `ApprovalInstance`; the test's subsequent manual `POST /approvals/{b}/instances` properly received **`409 Conflict`**. | Preserved the `409` duplicate-prevention guard intact; asserted `409` on duplicate submit and fetched the auto-created `PENDING` `ApprovalInstance` (including `snapshot_hash`). | **PASS** |
| 4 | `backend/tests/test_wp50r_remediation_and_journeys.py::test_wp50r_all_eight_complete_cross_module_journeys` | Same WP-58N root cause: manual `POST /approvals/{b}/instances` after `PR /submit` returned `409 {"detail": "..."}` causing `KeyError: 'id'`. | Asserted `409` on duplicate submit and fetched the auto-created `PENDING` `ApprovalInstance` from DB to continue the 2-stage approval journey. | **PASS** |

---

## 2. Verification Results

| Check | Result |
| --- | --- |
| All 4 CI #145 failing tests (local pytest) | **`4 passed, 1 warning in 19.43s`** |
| Ruff (`backend/tests/test_config.py`) | **`All checks passed!`** (pre-existing untouched notices in `test_models.py` & `test_wp50r_remediation_and_journeys.py` left untouched) |
| Duplicate-approval `409` guard | **Preserved & explicitly asserted** (all 3 PR submit sites in `test_wp50r`) |
| Alembic head | `058_granular_rbac_permissions (head)` (single linear head) |

*(Note: Frontend Vitest `21/21` / `100/100` and `tsc && vite build` passed in WP-58U with zero frontend changes in WP-58X-CI. Full repo-wide backend suite was not re-run in this turn; ready for authorized commit/push & CI re-run.)*

---

## 3. Files Changed (WP-58X-CI)
- `backend/tests/test_config.py`
- `backend/tests/test_models.py`
- `backend/tests/test_wp50r_remediation_and_journeys.py`
- `docs/operations/WP-58X_CI_REMEDIATION.md` (new)
- `CHANGELOG.md`
