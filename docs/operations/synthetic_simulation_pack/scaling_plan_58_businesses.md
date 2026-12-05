# NEXUS — 58-Business Synthetic Scaling Plan

**Purpose:** Enable isolated, repeatable end-to-end accounting simulation across all 58 business profiles (`SMALL`, `MEDIUM`, `COMPLEX`, multi-currency) without waiting for real historical documents or polluting `nexus_postgres_staging_r7_data`.

---

## 1. Profile Assignment Rules (`SyntheticEvidenceGenerator.build_58_business_simulation_plan`)
- **`COMPLEX`:** `sales_count >= 5000` (multi-bucket AR/AP, higher fixed assets, loans, VAT, inventory).
- **`MEDIUM`:** `sales_count >= 1000` or (`sales_count >= 500` and `expenses_count > 0`) (includes `Apex Global Retail Pilot 2ea5c1ce`).
- **`SMALL`:** Remaining businesses (`0` to `< 1000` sales, minimal liabilities, no debt).

## 2. Provenance & Isolation Rules
1. Every generated bundle carries `provenance = "SYNTHETIC"` (distinct from `REAL_VERIFIED` and `ESTIMATED`) and `is_real_accounting_evidence = False`.
2. Execution is strictly restricted to disposable SQLite in-memory databases or isolated disposable PostgreSQL test containers.
3. Synthetic data must **never** be posted into `nexus_postgres_staging_r7_data` or used to clear real Quality Gate `BLOCKED` states.
4. Negative scenarios (`UNBALANCED_TB`, `MISSING_EVIDENCE`, `INVALID_COA_MAPPING`, `BANK_VARIANCE`, `DUPLICATE_RECORDS`) must run alongside positive cutovers in every scaling batch.
