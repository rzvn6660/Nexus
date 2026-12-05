# NEXUS — Evidence & Provenance Verification Report

**Date:** 2026-12-04

## 1. Provenance Separation Confirmed
- **`SYNTHETIC`:** All simulation bundles carry `provenance = "SYNTHETIC"`, `is_real_accounting_evidence = False`, and `environment = "ISOLATED_SYNTHETIC_SIMULATION"`.
- **`REAL_VERIFIED`:** Reserved strictly for owner-supplied, Checker-approved evidence (none posted for the 58 staging businesses; `finance_journal_entries = 0`).
- **`ESTIMATED` / `UNAVAILABLE`:** Missing `Product.unit_cost` triggers `QualityGate` `WARNING` and excludes fabricated margin; uninitialized pre-028 GL returns `UNINITIALIZED_PRE_028_GL` + `BLOCKED`.
- **No Autonomous Actions:** All ledger postings, CFO decisions, and bank adjustments require explicit Maker/Checker authorization; zero autonomous payments/transfers exist.
