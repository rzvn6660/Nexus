# WP-22 — Opening Balance Reconciliation (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

**Cutover Date:** `2027-01-01` | **Currency:** `AED` | **Proposed Staging Totals:** `UNRESOLVED — NOT POSTED`

| Category | GL Account(s) | Subledger / Evidence Status | Proposed Dr (AED) | Proposed Cr (AED) |
|---|---|---|---|---|
| Bank & Cash | `1010`, `1020`, `1030` | `finance_bank_accounts = 0`; no bank statement | `UNRESOLVED` | `0.00` |
| Accounts Receivable | `1100` | 7 `DRAFT` / 3 `VOIDED` synthetic invoices only; real aging missing | `UNRESOLVED` | `0.00` |
| Vendor Prepayments | `1310` | `VPP-2027-0001` `VOIDED`; no real schedule | `UNRESOLVED` | `0.00` |
| Inventory | `1210` | `finance_inventory_movements = 0`; no stock valuation | `UNRESOLVED` | `0.00` |
| Fixed Assets & Depr. | `1500`, `1700` | `finance_fixed_assets = 0`; no FA register | `UNRESOLVED` | `UNRESOLVED` |
| Accounts Payable | `2010` | 5 `DRAFT` synthetic bills only; real aging missing | `0.00` | `UNRESOLVED` |
| Customer Advances | `2150` | `ADV-2027-0001` `VOIDED`; no real schedule | `0.00` | `UNRESOLVED` |
| UAE VAT | `2210`, `2220` | `finance_tax_policies = 0`; no FTA return | `UNRESOLVED` | `UNRESOLVED` |
| Loans & Equity | `2500`, `3010`, `3200` | No loan statement or signed prior-year TB | `0.00` | `UNRESOLVED` |

- **Maker:** `pilot.admin@nexus.local` (`owner`) | **Checker:** `pilot.checker@nexus.local` (`admin`).
- **Approval Invalidation:** Any modification after approval invalidates prior approval; closed periods block posting.
