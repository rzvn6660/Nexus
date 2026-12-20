# WP-23 — Finance Operating Standard Operating Procedures (SOPs)

> **Activation Notice:** Procedures marked **[BLOCKED PENDING ACTIVATION]** must NOT be executed with live postings until WP-21/WP-22 P1 blockers (signed opening-balance evidence, bank account setup, UAE VAT policy approval, and explicit activation sign-off) are completed.

1. **Customer & Supplier Onboarding (`READY` — Master Data):** Maker creates customer/supplier with legal name, `AED` currency, and UAE TRN (`15` digits); verify no duplicate code (`422` guard).
2. **Quotation & Sales Order Processing (`READY` — Non-Posting):** Maker creates `DRAFT` quotation (use decimal VAT rate `0.05` for 5%), edits if needed (`PATCH`), submits; independent Checker approves; Maker marks Accepted and converts to SO; Checker approves SO.
3. **Purchasing & Goods Receipt (`READY` — Non-Posting):** Maker creates PO; Checker approves PO; Maker records partial/full GRNs; Maker converts to `DRAFT` vendor bill and verifies 3-way match (`MATCHED`).
4. **Invoice & Bill Processing (`[BLOCKED PENDING ACTIVATION]` for live posting):** Maker prepares `DRAFT` invoice/bill; independent Checker issues/approves (`Dr 1100 AR / Cr Revenue + 2210 VAT` or `Dr Expense/Asset + 2220 VAT / Cr 2010 AP`).
5. **Customer Receipts & Supplier Payments (`[BLOCKED PENDING ACTIVATION]`):** Maker records receipt/payment in payment queue; Checker approves; allocate up to `balance_due` (over-allocation blocked).
6. **Customer Advances & Vendor Prepayments (`[BLOCKED PENDING ACTIVATION]`):** Maker records advance/prepayment; Checker approves (`2150` Liability / `1310` Asset); apply against issued invoices/bills or refund unapplied balance.
7. **Bank Reconciliation (`[BLOCKED PENDING ACTIVATION]` — `finance_bank_accounts = 0`):** Maker imports statement, matches/multi-matches or excludes lines (duplicate imports rejected); independent Checker closes reconciliation session.
8. **Credit Notes & Reversals (`[BLOCKED PENDING ACTIVATION]`):** Maker creates credit note linked to issued invoice (within eligible balance); Checker approves & issues; reverse only via controlled reversal workflow (never delete posted journals).
9. **Period-End Close (`[BLOCKED PENDING ACTIVATION]`):** Verify `GET /data-quality` = `PASS`, bank recon closed, trial balance `debits == credits`; Checker closes period (`is_closed = true`). Only Owner may reopen (`require_finance_owner`).
10. **Financial Statement & Management BI Review (`READY`):** Viewer/Maker/Checker reviews Trial Balance, Income Statement, Balance Sheet, Cash Flow, and `Management BI` (`Executive & Attention`, `Trends`, `KPI Catalogue`, `Data Quality`).
11. **Audit & Exception Investigation (`READY`):** Inspect `finance_audit_events` for Maker/Checker actor attribution and `GET /data-quality` for subledger-to-GL discrepancies.
