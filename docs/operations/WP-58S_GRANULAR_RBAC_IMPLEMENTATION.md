# WP-58S — NEXUS Granular RBAC & Separation of Duties Implementation

**Date:** 2026-12-28
**Verdict:** **`CONDITIONALLY READY`**
**Scope:** Local implementation and tests only. Universal platform capability (zero hardcoded NEPO/Shuruq logic). No staging/prod deployment, no NEPO user creation/permission changes, no GL posting/payments/payroll disbursement, no commits/pushes/backups.

---

## 1. Architecture Delivered

### 1.1 Existing Authorization Problem
- Only 5 coarse organization roles existed: `owner`, `admin`, `member`, `viewer`, `compliance_officer`.
- `114` operational write endpoints across `crm.py`, `procurement.py`, `inventory_ops.py`, `projects.py`, and `hr.py` were gated by `require_finance_operator` (`("owner", "admin")`).

### 1.2 New Tenant-Scoped Granular RBAC Model (`backend/app/models/rbac.py` + `058_granular_rbac_permissions.py`)
Single Alembic head verified: **`058_granular_rbac_permissions (head)`** (`down_revision = "057_tenant_scoped_product_sku"`).
**Zero silent permission grants:** all 4 tables are created empty and fully reversible via `downgrade()`.
- `iam_role_templates` — tenant-scoped custom role templates (`organization_id`, unique `(organization_id, code)`, `permissions_json`).
- `iam_user_role_assignments` — assigns active role templates to organization members.
- `iam_user_permission_overrides` — explicit per-user `ALLOW` / `DENY` overrides (`chk_iam_override_effect`). **Explicit `DENY` always wins.**
- `iam_permission_audit_events` — append-only IAM audit log (`ROLE_TEMPLATE_CREATED`, `ROLE_TEMPLATE_UPDATED`, `ROLE_TEMPLATE_ASSIGNED`, `ROLE_TEMPLATE_REVOKED`, `PERMISSION_OVERRIDE_SET`, `PERMISSION_DENIED`).

### 1.3 Canonical Permission Taxonomy (`backend/app/services/rbac_service.py`)
37 canonical permissions across 8 domains (`standard` / `sensitive` / `critical`):
- **CRM:** `crm.customers.read`, `crm.customers.create`, `crm.customers.update`, `crm.opportunities.read`, `crm.opportunities.manage`
- **Procurement:** `procurement.suppliers.read`, `procurement.requests.read`, `procurement.requests.create`, `procurement.requests.submit`, `procurement.orders.manage`
- **Approvals:** `approvals.read`, `approvals.approve`, `approvals.reject`
- **Inventory:** `inventory.products.read`, `inventory.products.create`, `inventory.products.update`, `inventory.stock.read`, `inventory.stock.manage`
- **Projects:** `projects.read`, `projects.manage`, `projects.timesheets.read`, `projects.timesheets.submit`, `projects.timesheets.approve`
- **HR:** `hr.employees.read`, `hr.employees.manage`, `hr.payroll.calculate`, `hr.payroll.approve`, `hr.payroll.disburse`
- **Finance:** `finance.reports.read`, `finance.journals.read`, `finance.journals.post`, `finance.payments.manage`
- **Settings & IAM:** `settings.business.read`, `settings.business.manage`, `iam.members.read`, `iam.members.manage`, `iam.roles.manage`

### 1.4 Separation-of-Duties & Escalation Invariants
- `owner` retains full control; explicit `DENY` overrides still apply if set.
- `admin` does **not** implicitly receive `finance.journals.post`, `finance.payments.manage`, `hr.payroll.disburse`, or `iam.roles.manage`.
- `member` defaults to read-only basics (**zero** sensitive write permissions).
- `approvals.approve` never implies `finance.journals.post` or `finance.payments.manage`.
- `hr.payroll.calculate` and `hr.payroll.disburse` are strictly separate permissions.
- Self-assignment of roles and self-modification of overrides are blocked (`403`).
- Actors cannot grant permissions they do not hold (`RbacForbiddenError` / `403`).
- Centralized dependencies added in `backend/app/core/auth.py`: `require_permission(permission_code)` and `require_org_permission(permission_code)` (fail closed + emit redacted `PERMISSION_DENIED` audit event).

### 1.5 REST API & Frontend UI
- **API (`backend/app/api/v1/endpoints/rbac.py`, mounted at `/api/v1/rbac`):** `GET /catalog`, `GET/POST /{org_id}/roles`, `PATCH /{org_id}/roles/{role_id}`, `POST /{org_id}/members/{user_id}/roles`, `DELETE /{org_id}/members/{user_id}/roles/{role_id}`, `PUT /{org_id}/members/{user_id}/overrides`, `GET /{org_id}/members/{user_id}/effective`, `GET /{org_id}/audit`.
- **Frontend:** `frontend/src/services/rbac.ts`, `frontend/src/components/settings/RbacPermissionsPanel.tsx`, rendered inside `TeamMembersPanel.tsx` with blueprint quick-fill buttons, effective-permissions preview, explicit `ALLOW`/`DENY` override controls, `role="alert"`/`role="status"` feedback, and `aria-label` accessibility.

---

## 2. Universal Role Blueprints (Prepared, NOT Created in NEPO)

| Role Blueprint | Effective Permissions | Excluded Sensitive Rights |
| --- | --- | --- |
| `sales_representative` | `crm.customers.{read,create,update}`, `crm.opportunities.{read,manage}` | HR, payroll, procurement, finance posting |
| `procurement_officer` | `procurement.suppliers.read`, `procurement.requests.{read,create,submit}`, `procurement.orders.manage` | `approvals.approve`, `finance.journals.post` |
| `procurement_approver` | `procurement.requests.read`, `approvals.{read,approve,reject}` | Self-approval (Maker/Checker), `finance.journals.post` |
| `inventory_officer` | `inventory.products.{read,create,update}`, `inventory.stock.{read,manage}` | Procurement, HR, finance posting |
| `project_manager` | `projects.{read,manage}`, `projects.timesheets.{read,submit,approve}` | HR payroll, finance posting |
| `hr_officer` | `hr.employees.{read,manage}`, `hr.payroll.calculate` | `hr.payroll.approve`, `hr.payroll.disburse` |
| `finance_viewer` | `finance.reports.read`, `finance.journals.read`, `settings.business.read` | All writes, postings, payments |

---

## 3. Verification Results

| Check | Result |
| --- | --- |
| `test_wp58s_granular_rbac.py` | **`3 passed in 2.36s`** (blueprints/SoD, custom role + explicit `DENY` + `PERMISSION_DENIED` audit, escalation & cross-tenant isolation) |
| Combined security/regression batch (`test_wp58n`, `test_wp51`, `test_wp52a`, `test_wp53`) | **`20 passed`** (`23/23` total with WP-58S after fixing `ctx.user.id` / `ctx.organization_id`) |
| Alembic head | **`058_granular_rbac_permissions (head)`** (single head) |
| Ruff (`models/rbac.py`, `058_granular_rbac_permissions.py`, `services/rbac_service.py`, `endpoints/rbac.py`, `test_wp58s_granular_rbac.py`) | **`All checks passed!`** |
| Frontend Vitest | **`20/20` files, `96/96` passed (`32.34s`)** |
| Frontend `tsc && vite build` | **Exit `0` (`16.80s`, `index-BLhwRVmX.js` `143.12 kB`)** |

---

## 4. Exact Files Changed (WP-58S)

**New files:**
- `backend/app/models/rbac.py`
- `backend/alembic/versions/058_granular_rbac_permissions.py`
- `backend/app/services/rbac_service.py`
- `backend/app/api/v1/endpoints/rbac.py`
- `backend/tests/test_wp58s_granular_rbac.py`
- `frontend/src/services/rbac.ts`
- `frontend/src/components/settings/RbacPermissionsPanel.tsx`
- `docs/operations/WP-58S_GRANULAR_RBAC_IMPLEMENTATION.md`

**Modified files:**
- `backend/app/core/auth.py` (added `require_permission`, `require_org_permission`)
- `backend/app/api/v1/api.py` (mounted `/api/v1/rbac`)
- `frontend/src/components/settings/TeamMembersPanel.tsx` (embedded `RbacPermissionsPanel`)
- `CHANGELOG.md`

---

## 5. Remaining Gaps (Why `CONDITIONALLY READY` Instead of `PASS`)

1. **114 existing operational endpoints** in `crm.py`, `procurement.py`, `inventory_ops.py`, `projects.py`, and `hr.py` still use `require_finance_operator` and must be migrated incrementally to `require_permission("...")` in the follow-up cutover package before multi-role NEPO users (`WP-58R` re-run) can operate with strictly scoped endpoints.
2. **Migration `058`** has not yet been applied to staging or rehearsed on disposable PG16 (local-only scope).
3. **Frontend button gating** on individual operational pages (`CRM`, `Procurement`, `Inventory`, `Projects`, `HR`) should switch from `canOperateFinance` to effective-permission checks once the 114 endpoints are cut over.
