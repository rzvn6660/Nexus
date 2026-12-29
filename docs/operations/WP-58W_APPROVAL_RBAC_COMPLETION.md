# WP-58W — Approval Module Granular RBAC Completion

**Date:** 2026-12-28
**Verdict:** **`PASS`** (`147/147` endpoints across 6 modules cut over; `0` coarse gates remaining in `approvals.py`; `finance.py:97` unchanged)
**Scope:** Local implementation only. No staging/prod deployment, no NEPO account/role changes, no commits/pushes/backups, no GL posting/payments/payroll disbursement.

---

## 1. Approval Module Endpoint Cutover (`approvals.py` — `10/10` Endpoints, `12/12` Refs Removed)

| Function | Prior Gate | New Granular Permission | Rationale |
| --- | --- | --- | --- |
| `create_workflow` | `require_finance_approver` | `iam.roles.manage` | Policy creation restricted to owner / explicit IAM admins |
| `add_workflow_version` | `require_finance_approver` | `iam.roles.manage` | Policy versioning restricted to owner / explicit IAM admins |
| `publish_workflow_version` | `require_finance_approver` | `iam.roles.manage` | Publishing active policies restricted to owner / explicit IAM admins |
| `toggle_workflow` | `require_finance_approver` | `iam.roles.manage` | Disabling/enabling policies restricted to owner / explicit IAM admins |
| `reassign_stage` | `require_finance_approver` | `approvals.approve` | Approver-scoped stage reassignment |
| `escalate_instance` | `require_finance_approver` | `approvals.approve` | Approver-scoped escalation |
| `record_material_change` | `require_finance_operator` | `approvals.approve` | Snapshot mutation gated to approver permission |
| `add_evidence` | `require_finance_operator` | `approvals.approve` | Evidence attachment gated to approver permission |
| `escalate_overdue` | `require_finance_approver` | `approvals.approve` | Manual overdue escalation sweep |
| `expire_overdue` | `require_finance_approver` | `approvals.approve` | Manual overdue expiry sweep |

- Remaining coarse references in `approvals.py`: **`0`**.
- `finance.py` coarse references: **`97` (intentionally unchanged)**.
- Procurement approvers receive **zero** `iam.roles.manage`, `finance.journals.post`, `finance.payments.manage`, or HR payroll permissions.

## 2. Verification Results

| Check | Result |
| --- | --- |
| `test_wp58t_endpoint_cutover.py` (now guarding **6 modules / `147` endpoints**) | **`2/2` PASS** |
| `test_wp58s_granular_rbac.py` | **`3/3` PASS** |
| `test_wp47_universal_approvals.py` | **`1/1` PASS** |
| `test_wp51_workflow_reliability.py` | **`3/3` PASS** (`9 passed in 7.26s` combined) |
| `finance.py` coarse gate count | **`97` (unchanged)** |
| `approvals.py` coarse gate count | **`0`** |
| Alembic head | `058_granular_rbac_permissions (head)` |

## 3. Files Changed (WP-58W)
- `backend/app/api/v1/endpoints/approvals.py`
- `backend/tests/test_wp58t_endpoint_cutover.py` (extended CI guard to `approvals.py`, `147` total)
- `docs/operations/WP-58V_RBAC_RELEASE_PREFLIGHT.md` (updated manifest & status)
- `docs/operations/WP-58W_APPROVAL_RBAC_COMPLETION.md` (new)
- `CHANGELOG.md`
