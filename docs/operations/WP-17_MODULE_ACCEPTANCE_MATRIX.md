# WP-17 — Module Acceptance Matrix

| # | Module | Classification | Evidence / Notes |
| --- | --- | --- | --- |
| 1 | Dashboard and Analytics | Functional and accepted | `/` rendered (`len=3804`), `0` console/5xx errors, truthful unavailable states. |
| 2 | Finance Brain | Functional and accepted | `/finance?tab=overview` rendered (`len=2654`), no hardcoded fallbacks (`105,600` / `82.50` absent). |
| 3 | Chart of Accounts and General Ledger | Functional and accepted | 38-account AED COA + auto-provisioned `2150`/`1310`; balanced GL verified. |
| 4 | Trial Balance | Functional and accepted | `GET /{biz}/trial-balance` balanced (`total_debits == total_credits`). |
| 5 | Income Statement | Functional and accepted | `GET /{biz}/statements/income-statement` reflects revenue & credit notes. |
| 6 | Balance Sheet | Functional and accepted | `GET /{biz}/statements/balance-sheet` reflects AR, AP, cash, advances, prepayments. |
| 7 | Cash Flow | Functional and accepted | `GET /{biz}/statements/cash-flow` returns `200` and reflects cash movements. |
| 8 | Customers and Receivables | Functional and accepted | Customer CRUD + statement (`DRAFT` excluded in WP-17) + AR aging verified. |
| 9 | Suppliers and Payables | Functional and accepted | Supplier CRUD + statement (`DRAFT` excluded in WP-17) + AP aging verified. |
| 10 | Invoices and Credit Notes | Functional and accepted | Full lifecycle (`DRAFT` edit/cancel, Maker/Checker issue, apply, reverse) verified. |
| 11 | Customer Advances | Functional and accepted | Liability `2150`, Maker/Checker approve, same-day partial/full apply (fixed in WP-17), refund. |
| 12 | Vendor Prepayments | Functional and accepted | Asset `1310`, Maker/Checker approve, same-day partial/full apply (fixed in WP-17), refund. |
| 13 | Payments and Allocations | Functional and accepted | Payment queues, multi-invoice allocation, duplicate/over-allocation blocks verified. |
| 14 | Quotations and Sales Orders | Functional and accepted | Quotation approve -> accept -> convert to SO -> approve -> convert to invoice verified. |
| 15 | Purchase Orders and Goods Receipts | Functional and accepted | PO approve -> partial & final GRN verified. |
| 16 | Vendor Bills and Three-Way Matching | Functional and accepted | `GET /three-way-match` detects `EXCEPTION` on price mismatch and `MATCHED` on valid bill. |
| 17 | Bank Reconciliation | Functional and accepted | CSV import, 1-to-1 & multi-match, exclude, Maker/Checker close session, period lock. |
| 18 | Tax and Foreign Exchange | Functional with limitations | Explicit `tax_rate` & FX tables verified; UI rendered (`0` errors); no live FX feed (manual). |
| 19 | Fixed Assets | Functional with limitations | UI rendered (`0` errors), RBAC enforced; full depreciation schedule soak not re-run in WP-17. |
| 20 | Organization and Team Management | Functional and accepted | Member add, immediate revocation, role escalation block, last-owner protection verified. |
| 21 | Audit Trail | Functional and accepted | Atomic `FinancialAuditEvent` records verified with actor, role, entity, and rationale. |
| 22 | Settings and Business Configuration | Functional and accepted | `/settings` rendered (`0` errors); AED/UAE/Asia-Dubai configuration preserved. |
