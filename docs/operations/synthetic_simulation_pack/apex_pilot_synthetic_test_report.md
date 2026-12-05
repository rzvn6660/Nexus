# NEXUS — Apex Global Retail Pilot Synthetic Test Report

**Business:** `Apex Global Retail Pilot 2ea5c1ce` (`1650b100-913f-4670-a091-dfffa1a56d5a`)  
**Provenance:** `SYNTHETIC` (`is_real_accounting_evidence = False`, `environment = ISOLATED_SYNTHETIC_SIMULATION`)  
**Database Target:** Disposable SQLite in-memory database (`nexus_postgres_staging_r7_data` untouched, `finance_journal_entries = 0`)

---

## 1. Summary of Executed Checks

| Test Case | Scenario / Scope | Result | Verified Controls |
| --- | --- | --- | --- |
| `test_apex_pilot_synthetic_e2e_cutover_and_bank_recon` | `MEDIUM` profile (`USD`, `2026-01-01`) | **PASS** | COA initialized (`200`), balanced OB prepared (`201`), Maker submitted (`200`), self-approval blocked (`403`), independent Checker approved & posted (`200`), `cutover_verified=True`, bank CSV imported & duplicate SHA-256 rejected (`DuplicateStatementImportError`). |
| `test_negative_synthetic_scenarios_rejected` | `UNBALANCED_TB`, `MISSING_EVIDENCE`, `INVALID_COA_MAPPING`, `BANK_VARIANCE` | **PASS** | Unbalanced submit rejected (`400`), missing `evidence_reference` rejected (`400`), invalid COA mapping `9999` rejected (`400`), bank variance detected (`!= 0.00`). |
| `test_58_business_multi_profile_synthetic_scaling` | `SMALL`, `MEDIUM`, `COMPLEX` across `AED`, `USD`, `EUR`, `GBP` | **PASS** | `58/58` balanced Trial Balances (`Dr == Cr`), `AR == 1100`, `AP == 2010`, `Inventory == 1210`, `provenance == SYNTHETIC`. |

## 2. Safeguards Confirmed
- No real historical records were fabricated or modified.
- Real Quality Gate `BLOCKED` statuses on the 58 staging businesses remain untouched (`58/58` `UNINITIALIZED_PRE_028_GL`).
- Watermarked synthetic workbook exported to `docs/operations/synthetic_simulation_pack/apex_pilot_SYNTHETIC_evidence.xlsx`.
