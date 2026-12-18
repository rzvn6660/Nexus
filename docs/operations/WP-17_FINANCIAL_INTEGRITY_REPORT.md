# WP-17 — Financial Integrity Report

Executed via [test_wp17_e2e_finance_acceptance.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp17_e2e_finance_acceptance.py) on an isolated synthetic business (`biz_wp17_a`, AED, open period `2027-01`).

## 1. End-to-End Accounting Walkthrough & Balances
1. **Sales & Receivables (`1100 AR`):**
   - `INV-WP17-001` (converted from `QT-WP17-001` -> `SO-WP17-001`, edited in `DRAFT` to 3 x AED 100 + 5% VAT): **AED 315.00**
   - Standalone Invoice 2: **AED 200.00** (Total Invoiced = **AED 515.00**)
   - Credit Note (`50.00 + 5% VAT`): **AED 52.50** applied to `INV-WP17-001`
   - Customer Advance (`2150 Liability`): **AED 150.00** received (`Dr 1020 / Cr 2150`), partially allocated **AED 100.00** (`INV-WP17-001`) + **AED 50.00** (Invoice 2) on same day (`2027-01-11`) -> `2150` balance = **AED 0.00**
   - Multi-Invoice Payment: **AED 100.00** (`62.50` to `INV-WP17-001` + `37.50` to Invoice 2) -> **1100 AR Control Account = AED 212.50** == Customer Statement `net_receivable_balance` (**AED 212.50**).
2. **Purchasing & Payables (`2010 AP`):**
   - `PO-WP17-001` (4 x AED 50.00 = AED 200.00), partial GRN (2) + final GRN (2).
   - Mismatch Bill (`BILL-WP17-BAD`, 4 x 60.00): `GET /three-way-match` returned `EXCEPTION`; left in `DRAFT` (not posted to GL, excluded from Supplier Statement after WP17-P1-02 fix).
   - Valid Bill (`BILL-WP17-OK`, 4 x 50.00 = AED 200.00): `MATCHED`, approved by Checker.
   - Vendor Prepayment (`1310 Asset`): **AED 120.00** (`Dr 1310 / Cr 1020`), partially allocated **AED 70.00** + **AED 50.00** (`2027-01-10`) -> `1310` balance = **AED 0.00**; **2010 AP Control Account = AED 80.00** == Supplier Statement `net_payable_balance` (**AED 80.00**).
3. **Bank Reconciliation (`1020 Operating Bank`):**
   - Bank cash movements: `+150.00` (advance) `+100.00` (multi-match batch receipt) `-120.00` (vendor prepayment) = **AED 130.00** == **1020 GL Balance (AED 130.00)**; `unreconciled_difference = 0.0000`.
4. **Trial Balance & Duplicate Protection:**
   - `total_debits == total_credits > 0`; duplicate invoice allocations, over-allocations, and duplicate bank matches all rejected.
