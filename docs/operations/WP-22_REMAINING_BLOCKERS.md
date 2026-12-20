# WP-22 — Remaining Blockers Register

| ID | Severity | Blocker | Impact | Owner Action Required |
|---|---|---|---|---|
| WP22-01 | **P1** | Missing signed `2026-12-31` source documents (TB, bank statement, AR/AP aging, advances/prepayments, inventory, FA, VAT, equity) | Blocks opening-balance batch creation & posting | Supply verified source documents or written zero-balance confirmations |
| WP22-02 | **P1** | No `finance_bank_accounts` row for pilot `68cda3df-...` | Blocks bank statement import & opening cash reconciliation | Supply bank name, account name, last 4 digits, and authorize creation mapped to `1020` |
| WP22-03 | **P2** | No `finance_tax_policies` row for pilot `68cda3df-...` | Blocks live UAE VAT invoicing | Supply UAE TRN / effective date and authorize `0.050000` VAT policy (`2210`/`2220`) |

- **P0:** 0 | **P1:** 2 | **P2:** 1 | **P3:** 0
