# WP-5D — Staging End-to-End Business Acceptance Report

**Date:** 2026-12-14
**Target Environment:** `nexus-staging` (`http://127.0.0.1:8001` / `http://127.0.0.1:3001`)
**Database Revision:** `042_commercial_and_purchasing_workflows` (migrated in WP-5C.2)
**Verdict:** **FAIL (Blocked — Staging Application Containers Still Running Pre-WP-4 Image)**

---

## 1. Pre-Acceptance Live Environment Check

Probed `http://127.0.0.1:8001/openapi.json` (read-only) before seeding any synthetic business:

| Check | Expected (WP-4A–WP-4E) | Observed on `nexus_backend_staging` |
| --- | --- | --- |
| **Total OpenAPI Routes** | Includes WP-4C, WP-4D, WP-4E routes | `271` |
| **Commercial & Purchasing (`/api/v1/commercial/*`)** | Present (Quotations, SO, PO, GRN, 3-Way Match) | `0` routes |
| **Pending Payment Queue (`GET /api/v1/finance/{business_id}/invoice-payments`)** | Present | `0` routes |
| **Customer CRUD (`/api/v1/finance/{business_id}/customers`)** | `get, post` | `get` only |

---

## 2. Root Cause

- `nexus_staging_db` was migrated to `042_commercial_and_purchasing_workflows` in WP-5C.2.
- However, `nexus_backend_staging` and `nexus_frontend_staging` have not yet been rebuilt/redeployed from `main` (prior WP-5B/5C tasks prohibited application image deployment, and WP-5D does not authorize deployment).
- Consequently, none of the WP-4C/4D/4E backend endpoints or WP-4A–4E frontend builds are active in the running staging containers.
- Per WP-5D rules (*"Stop and document any failure rather than bypassing it"*), acceptance execution stopped cleanly without creating synthetic data or modifying staging.

---

## 3. Remaining Blockers Before WP-5D Can Pass

1. **P0 — Deploy Updated Staging Application Images:** Rebuild and recreate `nexus_backend_staging` and `nexus_frontend_staging` from `main` (keeping `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`).
2. **P0 — Re-run WP-5D Acceptance Suite:** Execute all 8 end-to-end API + Playwright UI workflows against a dedicated synthetic staging business once the updated images are live.
