# WP-58AH — Controlled Staging Release Acceptance (Stopped at Gate 1)

**Date:** 2026-12-29
**Verdict:** **`NO-GO` (STOPPED BEFORE COMMIT, PUSH, BACKUP, OR DEPLOY)**
**Git Baseline:** `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` (unchanged)
**Staging Baseline:** `alembic_version = 058_granular_rbac_permissions`, `WF_NEPO_PR_STD` `ACTIVE` (`v1` `ACTIVE`), `PR-NEPO-03` `PENDING` pinned to `v1`, `finance_journal_entries = 36` (all unchanged)

---

## 1. Pre-Release Gates Executed (Read-Only)

| Gate | Result | Evidence |
| --- | --- | --- |
| Re-read `WP-58AG_FINAL_RELEASE_PREFLIGHT.md` | **PASS** | `11`-file manifest confirmed |
| `main == origin/main == 0a99fbafbe699ddd4c10ba073a0f4be18c181ad1` | **PASS** | Verified via `git rev-parse` |
| Staging `alembic_version` | **PASS** | `058_granular_rbac_permissions` |
| `WF_NEPO_PR_STD` state | **PASS** | `ACTIVE:v1:ACTIVE` |
| `PR-NEPO-03` state | **PASS** | `PENDING:v1` |
| `finance_journal_entries` | **PASS** | `36` |
| **WP-58AH §3 code gate: inactive approver ID rejection** | **FAIL — BLOCKER** | See §2 below |

---

## 2. Blocker Found — Inactive User Validation Missing

In `backend/app/services/approval_engine_service.py:290-303` (`_validate_version_payload`):
- Checks `OrganizationMembership.organization_id == organization_id`, `OrganizationMembership.user_id.in_(ids_to_check)`, and `OrganizationMembership.role.in_(...)`.
- **Does NOT join `UserIdentity` or check `UserIdentity.is_active.is_(True)`.**
- `OrganizationMembership` (`backend/app/models/tenant.py:138-159`) has no `is_active` column — active status lives exclusively on `users.is_active` (`UserIdentity.is_active`).
- **Impact:** Deactivated users (`users.is_active = false`) who still hold an `organization_memberships` row are **currently accepted** in `approver_user_ids` and `escalation_user_id`.
- **Why stopped here:** Releasing the exact WP-58AG `11`-file diff would fail WP-58AH §3 (*"Unknown, inactive and cross-tenant approver IDs rejected"*), while silently editing `approval_engine_service.py` would violate the WP-58AH §1 stop rule (*"Verify exact 11-file manifest... Stop if any baseline or manifest differs"*).

---

## 3. Additional Clarification Needed Before Live Acceptance

WP-58AH §3 requests live verification of:
- *Publishing v2 retires v1 safely*
- *Member-specific checker authorization works*
- *Explicit DENY overrides grants*
- *Maker cannot approve their own submission*

while Strict Boundaries prohibit:
- *No account creation or invitations*
- *No alteration of existing `PR-NEPO-03` / `WF_NEPO_PR_STD` v1*

**Recommended safe test strategy:** Run all mutating `v1 -> v2` publish, member-checker, `DENY`, self-approval, and RBAC/RLS tests against the **disposable restored PostgreSQL 16 staging copy** (zero staging accounts created, `WF_NEPO_PR_STD` `v1` and `PR-NEPO-03` untouched), and run non-mutating UI/API checks (`Add Version` opens pre-filled & Cancel, unauth/RBAC probes, `6/6` healthy, `alembic=058`, `JE=36`) on live staging.

---

## 4. State Preserved (Zero Side Effects)

- **Git commits created:** `0` | **Pushes:** `0` | **Staged files:** `0`
- **Encrypted backups created:** `0` (prior `wp58aa` backup untouched)
- **Containers rebuilt / restarted / deployed:** `0`
- **Migrations / DB writes / accounts / workflows / GL:** `0`

---

## 5. Required Authorization to Resume

1. Approve fixing `_validate_version_payload` in `backend/app/services/approval_engine_service.py` to join `UserIdentity` with `UserIdentity.is_active.is_(True)` + adding an inactive-user regression test in `backend/tests/test_wp58ad_workflow_ui_and_approver_validation.py` (re-running tests before commit).
2. Confirm running mutating §3 acceptance checks (`publish v2`, member checker, `DENY`, self-approval) on the **disposable PG16 staging restore** while keeping live `WF_NEPO_PR_STD` `v1` `ACTIVE`, `PR-NEPO-03` `PENDING` on `v1`, and NEPO `organization_memberships = 1`.
