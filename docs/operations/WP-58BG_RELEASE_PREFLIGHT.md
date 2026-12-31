# WP-58BG — Frontend Release Preflight

**Date:** 2026-12-31  
**Baseline Commit:** `cea06cad6483436a05ecb5b8ae30e5cf8c0f6b53` (`main == origin/main`)  
**Scope:** **Frontend-only** (`0` backend edits, `0` migrations, `0` new permissions)  
**Verdict:** **`GO`**

---

## 1. Exact Frontend Manifest (`CHANGELOG.md` Excluded)

| # | File | SHA-256 (first 16) |
|---|---|---|
| 1 | `frontend/src/services/procurement.ts` | `2fbeb12bb2ccde25` |
| 2 | `frontend/src/pages/ProcurementPage.tsx` | `892b3ecfb4a51d0f` |
| 3 | `frontend/src/utils/wp58bg.test.ts` | `4332107c338d5e3e` |
| 4 | `docs/operations/WP-58BG_RELEASE_PREFLIGHT.md` | (this file) |

Backend verification confirmed `PrLineIn.product_id`, `PoLineIn.product_id`, and `ProcurementService.create_po` already persist and propagate `product_id` from PR/quotation lines to PO lines (`backend/app/schemas/procurement.py:72,157`, `backend/app/services/procurement_service.py:788,799`).

---

## 2. Local Test Evidence (`PASS`)

- `npm --prefix frontend run test -- --run`: **`26/26` files, `118/118` tests passed (`4.59s`)** (including `wp58bg.test.ts` `5/5`).
- `npm --prefix frontend run build` (`tsc && vite build`): **Exit `0` (`10.31s`, `ProcurementPage-CXAb_CUz.js` `40.28 kB`)**.
- `git diff --check`: clean (CRLF notices only).

---

## 3. Staging Baseline & Workflow Provisioning (`PASS`)

- `WF_NEPO_PO_STD` (`b9c8ef45-6b3c-4d58-87fc-c803a7b38572`, `PURCHASE_ORDER`, `v1 ACTIVE` = `72ff5095-70e7-45e3-a654-062f5798cd5e`, stage `d22d9968-9661-4884-948d-7344ffa0baa6`): `approver_roles=["admin","owner"]`, `approver_user_ids=["0e964a9f-56a4-44e8-bf86-182fbcd9b622"]` (`proc-checker@nepo-sim.test`). Published via Muse Owner UI on tab `55` after `GET /api/v1/auth/me` returned `200`.
- `WF_NEPO_PR_STD` untouched: `v2 ACTIVE`, `v1 RETIRED`.
- DB invariants: `alembic=058_granular_rbac_permissions`, `rls=19`, `owned_by_app=0`, `nepo_members=8`, `nepo_grn=0`, `inv_moves=0`, `je=36`.
- Rollback image ready: `nexus-staging-frontend:latest` (`f237d4c69264`, tag `:pre-wp58bg` before rebuild).
