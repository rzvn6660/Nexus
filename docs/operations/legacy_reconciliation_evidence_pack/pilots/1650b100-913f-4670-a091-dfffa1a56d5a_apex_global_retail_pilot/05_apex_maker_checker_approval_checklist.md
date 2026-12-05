# NEXUS — Maker/Checker Approval Checklist (Pilot: Apex Global Retail Pilot 2ea5c1ce)

**Purpose:** Mandatory control gate before opening balances for this pilot business may be submitted or posted into NEXUS.  
**Rule:** Missing evidence is **never** treated as zero (`0.00`). No opening balances are authorized or posted at this stage.

---

## Business & Batch Identification

- **Business ID:** `1650b100-913f-4670-a091-dfffa1a56d5a`
- **Legal / Business Name:** `Apex Global Retail Pilot 2ea5c1ce` (`Apex Retail Group 2ea5c1ce`)
- **Cutover Reference:** `PILOT-CUTOVER-1650b100-20261204`
- **Cutover Date / Period:** `NOT YET CONFIRMED (Owner to confirm)`
- **Functional Currency:** `USD`
- **Maker (Preparer) Name & Role:** `______________________________`
- **Checker (Independent Approver) Name & Role:** `______________________________`
- **Owner Authorization / Source Reference (`source_reference`):** `______________________________`
- **Primary Evidence Pack Reference (`evidence_reference`):** `______________________________`

---

## Mandatory Reconciliation Controls (All 9 Must Pass)

| # | Control | Verification Criteria | Status (`PASS` / `FAIL`) | Reviewer Initials & Date |
| --- | --- | --- | --- | --- |
| 1 | **Double-Entry Balance** | Total Opening Debits equal Total Opening Credits (`Dr == Cr`, `Dr > 0`) in `B_Opening_Trial_Balance`. | `[ ] PASS  [ ] FAIL` | |
| 2 | **Trial Balance vs. Schedules** | Every material Trial Balance line agrees with its underlying supporting schedule (`D_Other_Opening_Balances`). | `[ ] PASS  [ ] FAIL` | |
| 3 | **Bank & Cash Reconciliation** | Bank balances agree with closing bank statements after reconciling items; cash-on-hand agrees with signed cash count (`C_Bank_and_Cash`). Account numbers masked (`****1234`). | `[ ] PASS  [ ] FAIL` | |
| 4 | **AR & AP Ageing Agreement** | Accounts Receivable (`1100`) and Accounts Payable (`2010`) match signed customer/supplier ageing schedules. | `[ ] PASS  [ ] FAIL` | |
| 5 | **Inventory Valuation Support** | Inventory (`1210`) agrees with supported stock count / valuation schedule (or `NOT APPLICABLE`). | `[ ] PASS  [ ] FAIL` | |
| 6 | **Approved COA Mappings** | All legacy accounts map to active, approved NEXUS COA codes (`NEXUS_COA_Reference`), with owner sign-off. | `[ ] PASS  [ ] FAIL` | |
| 7 | **Exceptions Documented & Resolved** | All differences or missing documents are logged in `04_apex_exception_register.xlsx` and resolved or explicitly disclosed and owner-approved. | `[ ] PASS  [ ] FAIL` | |
| 8 | **Maker / Checker Separation** | Preparer (Maker) and Approver (Checker) are **two different individuals** (`Maker != Checker`). | `[ ] PASS  [ ] FAIL` | |
| 9 | **Evidence Reference & Audit Trail** | Both `evidence_reference` and `source_reference` recorded; supporting docs `VERIFIED` or `NOT APPLICABLE` in `03_apex_supporting_document_register.xlsx`. | `[ ] PASS  [ ] FAIL` | |

---

## Sign-Off

- **Maker Submission Declaration:** Signature / Date: `________________________________________`
- **Independent Checker Approval Declaration:** Signature / Date: `________________________________________`
