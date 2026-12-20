# WP-21 — Reconciliation & Accounting Configuration Report

## 1. Accounting Configuration Verification (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)
- **Entity & Currency:** `NEXUS Internal Pilot`, Country `UAE`, Base Currency `AED`, Timezone `Asia/Dubai`, Fiscal Year Start `1` (January), Status `active`.
- **Opening Period:** `2027-01` (`2027-01-01` to `2027-01-31`, `is_closed = false`). Closed-period posting guards enforced in `LedgerService`.
- **Control Accounts Verified (`finance_accounts`):**
  - `1020` (`Operating Bank Account`, `ASSET` / `CASH_AND_EQUIVALENTS`, `DEBIT`, `AED`)
  - `1100` (`Trade Accounts Receivable (Debtors)`, `ASSET` / `ACCOUNTS_RECEIVABLE`, `DEBIT`, `AED`)
  - `1310` (`Vendor Prepayments / Advances`, `ASSET` / `PREPAID_EXPENSES`, `DEBIT`, `AED`)
  - `2010` (`Trade Accounts Payable (Creditors)`, `LIABILITY` / `ACCOUNTS_PAYABLE`, `CREDIT`, `AED`)
  - `2150` (`Customer Advances / Deposits`, `LIABILITY` / `OTHER_LIABILITIES`, `CREDIT`, `AED`)
  - `2210` (`Sales Tax / VAT Output Payable`), `2220` (`Sales Tax / VAT Input Recoverable`), `3010` (`Owner Capital`), `3200` (`Retained Earnings (Historical)`).
- **Tax Configuration:** `finance_tax_policies = 0` for the pilot business (must be configured before issuing live VAT invoices).
- **Bank Accounts:** `finance_bank_accounts = 0` for the pilot business (must be registered before bank reconciliation or opening bank balance import).

## 2. Subledger-to-GL Reconciliation
- Posted GL journals for pilot = `0` (`dr = 0`, `cr = 0`).
- Open AR, AP, Customer Advances, and Vendor Prepayments subledgers = `0.0000` (all synthetic `DRAFT`/`VOIDED` documents excluded).
- `GET /data-quality` = `PASS`.
