# WP-58Z — Read-Only Granular RBAC Release Preflight

**Date:** 2026-12-29
**Recommendation:** **`GO`** (for authorized selective commit, push, encrypted backup, migration `058`, staging deployment, and live multi-role acceptance)
**Git Baseline:** `main == origin/main == dbf5d7b4974d36e0ba365c5041523cc124a8309e`
**Current Staging Revision:** `057_tenant_scoped_product_sku`
**Target Release Revision:** `058_granular_rbac_permissions` (exact child of `057`, single Alembic head)
**Mode:** Strictly read-only inspection. Zero files edited (other than this report), zero commits/pushes/backups/deploys/migrations, zero NEPO/GL/payment/scheduler/LLM changes.

---

## 1. Exact Release-Candidate File Manifest (`35` files)

### Modified Tracked (`17` files):
1. `backend/app/api/v1/api.py`
2. `backend/app/api/v1/endpoints/approvals.py`
3. `backend/app/api/v1/endpoints/crm.py`
4. `backend/app/api/v1/endpoints/hr.py`
5. `backend/app/api/v1/endpoints/inventory_ops.py`
6. `backend/app/api/v1/endpoints/procurement.py`
7. `backend/app/api/v1/endpoints/projects.py`
8. `backend/app/core/auth.py`
9. `backend/tests/test_config.py`
10. `backend/tests/test_models.py`
11. `backend/tests/test_wp50r_remediation_and_journeys.py`
12. `frontend/src/components/settings/TeamMembersPanel.tsx`
13. `frontend/src/pages/CrmContractsPage.tsx`
14. `frontend/src/pages/HrPayrollPage.tsx`
15. `frontend/src/pages/MultiWarehouseInventoryPage.tsx`
16. `frontend/src/pages/ProcurementPage.tsx`
17. `frontend/src/pages/ProjectsPage.tsx`

### New Files (`18` files):
1. `backend/alembic/versions/058_granular_rbac_permissions.py`
2. `backend/app/api/v1/endpoints/rbac.py`
3. `backend/app/models/rbac.py`
4. `backend/app/services/rbac_service.py`
5. `backend/tests/test_wp58s_granular_rbac.py`
6. `backend/tests/test_wp58t_endpoint_cutover.py`
7. `frontend/src/components/settings/RbacPermissionsPanel.tsx`
8. `frontend/src/hooks/useEffectivePermissions.test.ts`
9. `frontend/src/hooks/useEffectivePermissions.ts`
10. `frontend/src/services/rbac.ts`
11. `docs/operations/WP-58S_GRANULAR_RBAC_IMPLEMENTATION.md`
12. `docs/operations/WP-58T_RBAC_ENDPOINT_CUTOVER.md`
13. `docs/operations/WP-58U_RBAC_FRONTEND_INTEGRATION.md`
14. `docs/operations/WP-58V_RBAC_RELEASE_PREFLIGHT.md`
15. `docs/operations/WP-58W_APPROVAL_RBAC_COMPLETION.md`
16. `docs/operations/WP-58X_CI_REMEDIATION.md`
17. `docs/operations/WP-58Y_FULL_CI_VERIFICATION.md`
18. `docs/operations/WP-58Z_RELEASE_PREFLIGHT.md`

### Explicitly EXCLUDED (unrelated / mixed):
- `CHANGELOG.md` (contains earlier WP-58H/I/J/M entries; stage deliberately only if desired)
- `docs/operations/WP-52_CONTROLLED_STAGING_RELEASE.md` (pre-existing edit, 1 trailing space line 7)
- All pre-existing untracked files under `.agents/`, `backend/reports/`, `docs/operations/WP-11*..WP-58M*`, `docs/reports/`, `docs/strategy/`, `phase4c_user_prompt*.txt`, `skills/`, `subagents/`

---

## 2. Live Staging Read-Only Baseline (`nexus_postgres_staging`)

| Check | Live Value |
| --- | --- |
| `alembic_version` | `057_tenant_scoped_product_sku` |
| `rls_policies` (`public`) | `19` |
| `nexus_app` `(rolsuper, rolbypassrls)` | `(f, f)` |
| `nexus_migrator` `(rolsuper, rolbypassrls)` | `(f, f)` |
| `crm_customers` (NEPO) | `2` |
| `crm_opportunities` (NEPO) | `1` |
| `products` (NEPO) | `1` |
| `procurement_purchase_requests` (NEPO) | `3` |
| `apv_workflows` (NEPO) | `1` |
| `apv_instances` (NEPO) | `1` |
| `organization_memberships` (NEPO) | `1` |
| `finance_journal_entries` (total) | **`36`** |

---

## 3. Migration `058`, RBAC & Security Verification

- **Single Alembic head:** `058_granular_rbac_permissions (head)`, `down_revision = "057_tenant_scoped_product_sku"` (exact staging-to-release match).
- **Zero silent grants:** All 4 IAM tables created empty; reversible via `downgrade()` in reverse FK order. Verified on disposable PG16 (`PG16_058_DRILL_PASSED`).
- **Endpoint cutover (`147/147` = `100%`):** `crm.py` (`26`), `procurement.py` (`25`), `inventory_ops.py` (`27`), `projects.py` (`25`), `hr.py` (`34`), `approvals.py` (`10`) have **`0` remaining coarse gates**; `finance.py` (`97`) remains intentionally locked to `owner`/`admin`.
- **Duplicate approval `409` guard:** Intact and explicitly asserted across WP-50R, WP-51, and WP-58N.
- **RLS & tenant isolation:** Independent of RBAC; both enforced simultaneously.
- **Secrets / company-data hygiene:** Zero hardcoded secrets, credentials, or NEPO/Shuruq logic in runtime code.

---

## 4. Test Evidence (WP-58Y)

| Suite | Result |
| --- | --- |
| Complete backend pytest (`backend/tests`) | **`2,191 passed, 0 failed, 188 skipped, 608 warnings`** (`25m25s`) |
| Frontend Vitest (`21` files) | **`100/100` passed** (`13.90s`) |
| TypeScript & Vite production build | **Exit `0`** (`21.00s`, `index-DSAeWnxQ.js` `143.18 kB`) |
| CI #145 regression tests (`4/4`) | **All 4 PASSED** |
| PG16 migration `058` drill | **`PG16_058_DRILL_PASSED`** |

---

## 5. Non-Blocking Risks / Notes
- `8` pre-existing auto-fixable Ruff style notices in untouched lines of `test_models.py` (`6`) and `test_wp50r_remediation_and_journeys.py` (`2`).
- External KMS, offsite backup copy, and WORM storage remain unconfigured (`false`).
- `finance.py` (`97` coarse refs) intentionally remains `owner`/`admin`-only while GL posting is `NO-GO`.

---

## 6. Explicit Recommendation

**`GO`** — Ready for explicit authorization to execute selective commit/push of the `35`-file manifest, encrypted AES-256-GCM pre-release backup + disposable restore verification, migration `058_granular_rbac_permissions`, staging `backend`/`frontend` deployment, and live multi-role acceptance.
