# NEXUS — Maker/Checker Approval Checklist (Legacy Pre-028 GL Cutover)

**Purpose:** Mandatory control gate before any legacy business (`UNINITIALIZED_PRE_028_GL`) may have opening balances submitted or posted into the NEXUS General Ledger.  
**Rule:** Missing evidence is **never** treated as zero (`0.00`). Every approval requires a documented `evidence_reference` and an immutable audit trail.

---

## Business & Batch Identification

- **Business ID:** `______________________________`
- **Legal / Business Name:** `______________________________`
- **Cutover Date / Period:** `______________________________`
- **Functional Currency:** `______________________________`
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
| 3 | **Bank & Cash Reconciliation** | Bank balances agree with closing bank statements after documented outstanding deposits/payments; cash-on-hand agrees with signed cash count (`C_Bank_and_Cash`). Account numbers are masked (`****1234`). | `[ ] PASS  [ ] FAIL` | |
| 4 | **AR & AP Ageing Agreement** | Accounts Receivable (`1100`) and Accounts Payable (`2010`) match signed customer/supplier ageing schedules. | `[ ] PASS  [ ] FAIL` | |
| 5 | **Inventory Valuation Support** | Inventory (`1210`) agrees with supported stock count / valuation schedule (or marked `NOT APPLICABLE` if service-only). | `[ ] PASS  [ ] FAIL` | |
| 6 | **Approved COA Mappings** | All legacy accounts map to active, approved NEXUS COA codes (`NEXUS_COA_Reference`), with owner sign-off. | `[ ] PASS  [ ] FAIL` | |
| 7 | **Exceptions Documented & Resolved** | All differences or missing documents are logged in `04_exception_and_discrepancy_register.xlsx` and either resolved or explicitly disclosed and owner-approved. | `[ ] PASS  [ ] FAIL` | |
| 8 | **Maker / Checker Separation** | Preparer (Maker) and Approver (Checker) are **two different individuals** (`Maker != Checker`). Self-approval is prohibited and enforced by NEXUS (`HTTP 403` / DB `CHECK` constraint). | `[ ] PASS  [ ] FAIL` | |
| 9 | **Evidence Reference & Audit Trail** | Both `evidence_reference` and `source_reference` are recorded; all supporting documents are marked `VERIFIED` or `NOT APPLICABLE` in `03_supporting_document_validation_checklist.xlsx`. | `[ ] PASS  [ ] FAIL` | |

---

## Sign-Off

- **Maker Submission Declaration:** *I confirm the opening balances and supporting schedules are complete, accurate, and supported by the referenced documents, and no missing evidence was assumed to be zero.*  
  Signature / Date: `________________________________________`
- **Independent Checker Approval Declaration:** *I have independently reviewed the Trial Balance, supporting schedules, COA mappings, and exception register, and approve submission/posting into NEXUS.*  
  Signature / Date: `________________________________________`
