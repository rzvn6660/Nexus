# NEXUS — Pilot Owner Instruction & Evidence Availability Assessment

**Pilot Business:** `Apex Global Retail Pilot 2ea5c1ce` (`1650b100-913f-4670-a091-dfffa1a56d5a`)  
**Organization:** `Apex Retail Group 2ea5c1ce` (`1` active `owner`)  
**Currency:** `USD` | **Cutover Reference:** `PILOT-CUTOVER-1650b100-20261204`  
**Current Status:** `UNINITIALIZED_PRE_028_GL` | **Quality Gate:** `BLOCKED`

---

## 1. Evidence Availability Assessment (Read-Only)

Operational CSV datasets already exist in NEXUS (`customers.csv`, `inventory.csv`, `expenses.csv`, `sales.csv`, `products.csv`, `sale_items.csv` — `3,500` sales `2025-05-14..2026-09-24`, `106` expenses `2025-04-01..2026-09-23`). However, **no accounting GL records or accounting periods exist yet**.

| Required Accounting Source Document | Availability Status | Notes |
| --- | --- | --- |
| Trial Balance | **NOT YET CONFIRMED** | Owner must supply closing Trial Balance as of cutover date. |
| General Ledger Extract | **NOT YET CONFIRMED** | Owner must supply GL extract supporting Trial Balance lines. |
| Bank Statements | **NOT YET CONFIRMED** | Owner must supply closing bank statements (mask account numbers as `****1234`). |
| Cash Count | **NOT YET CONFIRMED** | Owner must supply signed cash-on-hand count (or mark `NOT APPLICABLE`). |
| Receivables & Payables Ageing | **NOT YET CONFIRMED** | Owner must supply customer AR and supplier AP ageing schedules. |
| Inventory Valuation | **NOT YET CONFIRMED** | Operational `inventory.csv` exists; owner must supply financial inventory valuation as of cutover date. |
| Fixed Asset Register | **NOT YET CONFIRMED** | Owner must supply fixed asset register & accumulated depreciation (or `NOT APPLICABLE`). |
| Tax Balances & Supporting Schedules | **NOT YET CONFIRMED** | Owner must supply VAT / corporate tax filings & payable/recoverable schedules. |
| Prior Period Financial Statements | **NOT YET CONFIRMED** | Owner must supply prior period P&L / Balance Sheet. |

---

## 2. Simple Step-by-Step Pilot Workflow (Evidence Collection Only)

> **Important:** No opening balance calculations or GL postings are authorized at this stage.

1. **Assign Two People:** Designate a **Preparer (Maker)** and a separate **Independent Reviewer (Checker)** in `02_apex_global_retail_pilot_evidence_collection.xlsx` (`A_Business_Identification!B10:B11`). Confirm the **Accounting Period**, **Cutover Date**, and **Reporting Basis** (`B6:B9`).
2. **Collect & Log Source Documents:** Gather the 9 documents above and record each one in `03_apex_supporting_document_register.xlsx` as `VERIFIED`, `PENDING`, `MISSING`, `DISPUTED`, or `NOT APPLICABLE`.
3. **Enter Only Verified Balances:** In `02_apex_global_retail_pilot_evidence_collection.xlsx`, enter verified numbers into `B_Opening_Trial_Balance`, `C_Bank_and_Cash` (masked account numbers only!), and `D_Other_Opening_Balances`. Leave missing items **blank** — never enter `0.00` unless a verified schedule proves zero.
4. **Log Gaps & Exceptions:** Record every missing document or unreconciled variance in `04_apex_exception_register.xlsx`.
5. **Independent Review:** Have the Checker review all schedules and complete `05_apex_maker_checker_approval_checklist.md`. Do **not** submit or post in NEXUS until separate owner authorization is granted.
