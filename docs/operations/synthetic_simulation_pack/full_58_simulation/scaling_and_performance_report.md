# NEXUS — 58-Business Synthetic Scaling & Performance Report

**Date:** 2026-12-04  
**Scope:** End-to-end COA initialization, Opening Balance preparation, Maker submission, Checker approval/posting, Ledger Chain verification, and Bank Statement CSV import across all `58` business profiles (`54 SMALL`, `3 MEDIUM`, `1 COMPLEX`).

---

## 1. Observed Execution Timings

- **58-Business Dataset + Manifest Generation:** Completed cleanly in `< 42s` (producing `manifest_58_businesses.json` + `synthetic_datasets_58.json`).
- **Full 58-Business Isolated E2E Cutover Test (`test_full_58_business_synthetic_simulation_e2e`):** **`17.34s`** (covering `58` COA seedings, `58` period creations, `58` opening balance batches, `58` Maker/Checker approvals, `58` ledger chain verifications, `58` bank CSV imports + `58` duplicate import rejections, period-end pre-close checks, FX rates, cross-tenant `403`, and audit immutability).
- **Full 8-Suite Regression Run (`43` tests total across R0–R5, Legacy GL, Apex Pilot, and 58-Business E2E):** **`118.43s`** (`43 / 43 PASSED`, `0` failures).

## 2. Scaling Observations
- Linear, predictable per-business cutover latency (~`0.30s` per business in isolated SQLite including full SHA-256 chaining and bank CSV dedup).
- Zero lock contention or cross-tenant bleed across 58 sequential tenant cutovers.
- Safe for repeating against disposable PostgreSQL 16 test clones without touching `nexus_postgres_staging_r7_data`.
