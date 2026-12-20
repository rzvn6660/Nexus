# WP-21 — Issue & Unresolved Items Register

| ID | Severity | Area | Finding | Required Action |
|---|---|---|---|---|
| WP21-01 | **P1** (Go-Live Blocker) | Opening Balance Evidence | Zero real opening-balance source documents exist (bank statement, AR/AP aging, inventory, FA, equity/TB). | Provide signed `2026-12-31` source schedules before creating/posting opening-balance batch. |
| WP21-02 | **P1** (Go-Live Blocker) | Bank Account Setup | `finance_bank_accounts = 0` for pilot business `68cda3df-...`. | Register pilot operating bank account linked to `1020` before live cash/bank operations. |
| WP21-03 | **P2** | Tax Policy Config | `finance_tax_policies = 0` for pilot business `68cda3df-...`. | Configure & activate UAE 5% VAT policy (`2210`/`2220`) before issuing live taxed invoices. |
| WP21-04 | **P3** | Non-Persisting Preview | Opening-balance API creates persistent `DRAFT` batch rows (`finance_opening_balance_batches`); dry-run preview requires isolated DB or draft batch. | Documented; use Maker/Checker draft batch once source documents are available. |

- **P0:** 0 | **P1:** 2 (source documents & bank account setup) | **P2:** 1 (tax policy) | **P3:** 1
