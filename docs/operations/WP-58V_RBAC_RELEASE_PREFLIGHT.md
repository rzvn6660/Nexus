# WP-58V — Granular RBAC Controlled Release Preflight

**Date:** 2026-12-28
**Verdict:** **`READY FOR RELEASE AUTHORIZATION`**
**Git Baseline:** `main == origin/main == dbf5d7b4974d36e0ba365c5041523cc124a8309e`
**Target Migration Head:** `058_granular_rbac_permissions` (single head verified)
**Mode:** Read-only inspection and local verification only. Zero staging/prod writes, commits, pushes, backups, deployments, NEPO account/role changes, GL postings, or payments.

---

## 1. Exact Combined Release Manifest (WP-58S + WP-58T + WP-58U + WP-58V = `27` files)

**Modified tracked (`13`):**
- `backend/app/api/v1/api.py`
- `backend/app/api/v1/endpoints/crm.py`
- `backend/app/api/v1/endpoints/hr.py`
- `backend/app/api/v1/endpoints/inventory_ops.py`
- `backend/app/api/v1/endpoints/procurement.py`
- `backend/app/api/v1/endpoints/projects.py`
- `backend/app/core/auth.py`
- `frontend/src/components/settings/TeamMembersPanel.tsx`
- `frontend/src/pages/CrmContractsPage.tsx`
- `frontend/src/pages/HrPayrollPage.tsx`
- `frontend/src/pages/MultiWarehouseInventoryPage.tsx`
- `frontend/src/pages/ProcurementPage.tsx`
- `frontend/src/pages/ProjectsPage.tsx`

**New files (`14`):**
- `backend/app/models/rbac.py`
- `backend/alembic/versions/058_granular_rbac_permissions.py`
- `backend/app/services/rbac_service.py`
- `backend/app/api/v1/endpoints/rbac.py`
- `backend/tests/test_wp58s_granular_rbac.py`
- `backend/tests/test_wp58t_endpoint_cutover.py`
- `frontend/src/services/rbac.ts`
- `frontend/src/hooks/useEffectivePermissions.ts`
- `frontend/src/hooks/useEffectivePermissions.test.ts`
- `frontend/src/components/settings/RbacPermissionsPanel.tsx`
- `docs/operations/WP-58S_GRANULAR_RBAC_IMPLEMENTATION.md`
- `docs/operations/WP-58T_RBAC_ENDPOINT_CUTOVER.md`
- `docs/operations/WP-58U_RBAC_FRONTEND_INTEGRATION.md`
- `docs/operations/WP-58V_RBAC_RELEASE_PREFLIGHT.md`

**Excluded (unrelated / mixed):**
- `CHANGELOG.md`, `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` (pre-existing trailing space line 7), and all pre-existing untracked files.

---

## 2. Migration `058` & Rollback Assessment
- **Revision:** `058_granular_rbac_permissions` (`down_revision = "057_tenant_scoped_product_sku"`), single Alembic head verified.
- **Safety:** Creates 4 empty tenant-scoped tables (`iam_role_templates`, `iam_user_role_assignments`, `iam_user_permission_overrides`, `iam_permission_audit_events`). **`0` silent permission grants.**
- **PG16 Drill Evidence (WP-58T):** **`PG16_058_DRILL_PASSED`** (`zero_silent_grants=0`, `CHECK (effect IN ('ALLOW','DENY'))` enforced, FKs cascade cleanly, `downgrade()` drops all 4 tables in reverse FK order).
- **RLS Independence:** RBAC runs in FastAPI dependency layer (`require_permission`) **in addition to** PostgreSQL RLS (`19` policies from migration `056`, untouched). Neither can bypass the other.

---

## 3. Endpoint Coverage & Remaining Coarse-Gate Audit

- **Operational & Approval modules (`147/147` = `100%` cut over, `0` coarse gates remaining):**
  `crm.py` (`26`), `procurement.py` (`25`), `inventory_ops.py` (`27`), `projects.py` (`25`), `hr.py` (`34`), `approvals.py` (`10`, completed in WP-58W).
- **Remaining coarse `require_finance_operator`/`approver` references (fail-closed to `owner`/`admin` — zero privilege-escalation risk):**
  - `finance.py` (`97`) — intentionally restricted to `owner`/`admin` while GL posting remains `NO-GO`.
  - `commercial.py` (`14`), `finance_intelligence.py` (`15`), `loans_and_equity.py` (`14`), `notifications.py` (`6`), `bi.py` (`3`).

---

## 4. Verification Evidence

| Check | Result |
| --- | --- |
| Alembic head (`alembic heads`) | **`058_granular_rbac_permissions (head)`** |
| Backend pytest (WP-58T/58S/58N/51/41–45/47/52A/53) | **`32/32` passed** (in WP-58T) |
| PG16 migration `058` drill | **`PG16_058_DRILL_PASSED`** |
| Ruff (`models/rbac.py`, `058`, `rbac_service.py`, `endpoints/rbac.py`, `test_wp58s`, `test_wp58t`) | **`All checks passed!`** |
| Frontend Vitest (`21` files incl. `useEffectivePermissions.test.ts`) | **`100/100` passed** (in WP-58U) |
| Frontend `tsc && vite build` | **Exit `0` (`13.05s`, `index-DSAeWnxQ.js`)** |
| `git diff --check` | Clean across all WP-58S/T/U files |

---

## 5. Live Staging Acceptance Plan (After Authorized Release)
1. **Encrypted pre-release backup + disposable PG16 restore parity** (`file-sha256-3fcab40c373b`).
2. **Apply migration `058`** as `nexus_migrator`; verify `4` new empty tables (`0` silent grants) and `alembic_version = 058_granular_rbac_permissions`.
3. **Owner & Admin effective permissions:** Verify `owner` holds all `37` codes and `admin` excludes `finance.journals.post`, `finance.payments.manage`, `hr.payroll.disburse`, `iam.roles.manage`.
4. **Module-scoped role checks** (using separate synthetic accounts — never modify existing `owner`):
   - `sales_representative`: CRM allowed; HR/Procurement/Inventory `403`.
   - `procurement_officer`: PR create/submit allowed; approve & finance post `403`.
   - `inventory_officer`: product/stock allowed; CRM/HR `403`.
   - `project_manager`: project/timesheet allowed; HR payroll `403`.
   - `hr_officer`: employee/payroll-calc allowed; disburse `403`.
   - `finance_viewer`: read-only BI/reports; all writes `403`.
5. **Explicit `DENY` override:** Deny `crm.customers.create` on `sales_representative` → immediate `403` + `PERMISSION_DENIED` audit event.
6. **Cross-tenant rejection:** Confirm Tenant B receives `403` on Tenant A `/api/v1/rbac/{org_a}/...` and operational endpoints.
7. **Zero unintended GL entries:** Verify `finance_journal_entries` remains `36`.

---

## 6. Verdict

**`READY FOR RELEASE AUTHORIZATION`**
*(Note: Cut over the `12` remaining coarse references in `approvals.py` before running a non-`admin` `procurement_approver` through `/approvals` UI in WP-58R.)*
