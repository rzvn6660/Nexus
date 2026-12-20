# WP-20 — Financial Reconciliation Report

## 1. Staging SQL vs API Reconciliation (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)
- **GL Journal Totals (`POSTED`/`REVERSED`):** SQL `SUM(debit) = 0`, `SUM(credit) = 0`.
- **Management Summary (`2027-01-01` to `2027-01-31`):**
  - `revenue = 0.0000`, `cost_of_sales = 0.0000`, `gross_profit = 0.0000`, `operating_expenses = 0.0000`, `net_profit = 0.0000`.
  - `cash_and_bank = 0.0000`, `accounts_receivable = 0.0000`, `accounts_payable = 0.0000`, `customer_advances_2150 = 0.0000`, `vendor_prepayments_1310 = 0.0000`, `working_capital = 0.0000`.
  - Zero-denominator ratios (`gross_margin_pct`, `operating_margin_pct`, `net_margin_pct`, `current_ratio`, `quick_ratio`): `null` (`Unavailable` in UI, never `0` or hardcoded fallbacks).
- **Draft Exclusion:** All 7 `DRAFT` / 3 `VOIDED` invoices and 5 `DRAFT` bills are excluded from GL revenue, AR/AP control balances, and customer/supplier statements (`total_outstanding = 0.0000`).
- **Data Quality (`GET /data-quality`):** `overall_status = "PASS"` (`COA_CONTROL_MAPPINGS`, `BALANCED_POSTED_JOURNALS`, `SUBLEDGER_GL_RECONCILIATION`, `BANK_UNRECONCILED_LINES` all `PASS`).

## 2. Metrics Requiring Posted Transactions / Opening Balances
Because the pilot business intentionally holds `0` opening balances and `0` posted journals during WP-20, positive non-zero margin %, DSO, DPO, and bank-reconciliation close journals were validated in the isolated `test_wp16`, `test_wp17`, and `test_wp18` test suites rather than on live staging balances.
