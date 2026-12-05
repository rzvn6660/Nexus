# NEXUS — Consolidated Product Capability-Gap Closure Plan

**Date:** 2026-12-05  
**Basis:** `docs/operations/synthetic_simulation_pack/four_pillar_simulation/` (`01`–`05`) + repository inspection.

---

## 1. Prioritized Implementation Backlog

### A. Required for a Usable Owner-Operated Release (Self-Contained — Implement Now)
1. **CAP-01 (`GAP-01` Retention Cohorts Route Alignment):**
   - **Pillar:** Retention (`backend/app/api/v1/endpoints/analytics.py`).
   - **User-Facing Capability:** Consistent `/api/v1/analytics/retention/cohorts` access alongside `/overview` and `/customers`.
   - **Backend/API Work:** Expose `@router.get("/retention/cohorts", response_model=CohortResponse)` delegating directly to `get_cohorts` with tenant isolation (`get_analytics_business_id`).
   - **Dependencies / Tests:** Zero schema changes; add HTTP `200` + cross-tenant `403` assertion in `test_four_pillar_58_business_simulation.py`.
2. **CAP-02 (Owner-Operated Legacy GL Boundary Visibility in UI):**
   - **Pillar:** Finance Brain (`frontend/src/services/financeIntelligence.ts`, `frontend/src/components/finance/R5AccountingWorkspace.tsx`).
   - **User-Facing Capability:** Non-technical business owners see explicit `UNINITIALIZED_PRE_028_GL` / `QualityGate = BLOCKED` status, missing COA control codes, and required documentary evidence in the Opening Balances workspace instead of an empty list.
   - **Frontend Work:** Add `getLegacyCutoverStatus(businessId)` and `initializeLegacyCoa(businessId, payload)` client methods and render a read-safe Legacy Cutover Status & Readiness banner in `R5AccountingWorkspace.tsx` (preserving all Quality Gate blocks and never auto-posting).
   - **Dependencies / Tests:** Node 20 `tsc && vite build`.

### B. Important but Deferrable Enhancements
- **CAP-03 (`GAP-03` Agentic NLP Intent & Tool Selection Remediation):** Improve `evaluation/reports/phase9_report.md` benchmark (`49.1%` -> `>= 95%`) post-release.
- **CAP-04 (`GAP-04` Live Browser E2E Walkthrough & `GAP-06` Pre-Production Infra):** Playwright walkthrough on `http://127.0.0.1:3001`, Git release commit, `requirements.lock`, TLS, secrets rotation, and automated off-site backups before public launch.

### C. Blocked by Missing Owner Evidence or Missing Original Phase 9 Prompt
- **BLK-01 (`GAP-02` Real Legacy Opening Balances for 58 Businesses):** Blocked until owner supplies signed Trial Balances and supporting schedules.
- **BLK-02 (`GAP-05` Phase 9 Owner Commissioning):** **NOT STARTED / BLOCKED** — original Phase 9 commissioning prompt is missing and must be provided verbatim by the owner.
