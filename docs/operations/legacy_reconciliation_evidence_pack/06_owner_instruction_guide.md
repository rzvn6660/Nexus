# NEXUS — Owner Instruction Guide: Legacy Reconciliation Evidence Pack

**Who this guide is for:** Business owners, finance managers, and bookkeepers preparing opening balances for the 58 businesses currently marked `UNINITIALIZED_PRE_028_GL` in NEXUS.  
**Important:** Do **not** guess balances, invent missing documents, or post anything into NEXUS until all evidence is collected and independently reviewed.

---

## What Is in This Pack?

1. **`01_master_reconciliation_register_58_businesses.xlsx`** — Master tracker for all 58 businesses.
2. **`02_per_business_evidence_collection_template.xlsx`** — Copy this workbook once per business (`<business_id>_evidence.xlsx`) to enter identification, opening trial balance, bank/cash, other balances, and document status.
3. **`03_supporting_document_validation_checklist.xlsx`** — Log every submitted file and its verification status.
4. **`04_exception_and_discrepancy_register.xlsx`** — Track missing documents, variances, or disputed items.
5. **`05_maker_checker_approval_checklist.md`** — Control sign-off before posting.
6. **`07_final_reconciliation_completion_checklist.md`** — Final go-live sign-off for each business.

---

## Step-by-Step Instructions

### Step 1: Pick a Business & Assign Two People
- Locate your business in `01_master_reconciliation_register_58_businesses.xlsx` (note its exact `Business ID` and `Currency`).
- Assign a **Preparer (Maker)** to gather the numbers and a **separate Independent Reviewer (Checker)** to verify them. One person cannot both prepare and approve—Excel enforces this rule on `Master_Register_58!K2:L59` and `A_Business_Identification!B10:B11` and flags conflicts (`ERROR: MAKER = CHECKER`).

### Step 2: Gather Supporting Documents (Never Guess Missing Data)
Collect the following for your chosen **Cutover Date** (for example, `2026-01-01` or `2026-12-01`):
- Closing **Trial Balance** and **General Ledger Extracts**
- **Bank Statements** and **Cash Count Sheets**
- **Receivables (Customer) & Payables (Supplier) Ageing**
- **Inventory Valuation** and **Fixed Asset Register** (if applicable)
- **Tax Records** (VAT / Corporate Tax filings) and **Prior Period Financial Statements**

> **Golden Rule:** If a document is unavailable, leave numeric input cells **blank** and mark Status **`MISSING`** or **`PENDING`** in `E_Supporting_Documents` and log it in `04_exception_and_discrepancy_register.xlsx`. Only enter `0.00` when a verified schedule proves the true balance is zero. Formulas return **`INCOMPLETE`** until all required inputs and `VERIFIED` status are supplied. Worksheet protection locks formula cells against accidental edits (it is not an access-security boundary).

### Step 3: Protect Sensitive Information
- **Mask bank account numbers** (example: write `****1234`, never the full account number or IBAN).
- **Never** include passwords, PINs, API keys, or login credentials in any spreadsheet or attachment.
- Keep all financial documents in your secure local/owner storage; do **not** upload them to public or external links.

### Step 4: Complete the Per-Business Template
Make a copy of `02_per_business_evidence_collection_template.xlsx` for your business and fill in:
1. **`A_Business_Identification`**: Business ID, legal name, period, cutover date, currency, basis, Maker, Checker, and owner authorization reference.
2. **`B_Opening_Trial_Balance`**: Enter each account's Debit or Credit balance, source document reference, and map it to an active NEXUS code from the **`NEXUS_COA_Reference`** tab. Confirm **`DIFFERENCE (Dr - Cr)` = `0.00`** and status shows **`BALANCED`**.
3. **`C_Bank_and_Cash`**: Enter masked bank accounts, statement closing balances, cash counts, and outstanding deposits/payments. Confirm **`Unreconciled Difference` = `0.00`** (or log any difference in the Exception Register).
4. **`D_Other_Opening_Balances`**: Compare AR, AP, Inventory, Fixed Assets, Loans, Equity, and Tax balances against supporting schedules.
5. **`E_Supporting_Documents`**: Mark every document as `VERIFIED`, `PENDING`, `MISSING`, `DISPUTED`, or `NOT APPLICABLE`.

### Step 5: Independent Review & Cutover Submission
1. Log every document in `03_supporting_document_validation_checklist.xlsx`.
2. Resolve or formally disclose/approve every item in `04_exception_and_discrepancy_register.xlsx`.
3. Complete `05_maker_checker_approval_checklist.md` with separate Maker and Checker signatures.
4. Only after owner authorization is granted, submit and approve the cutover in NEXUS via the controlled `/legacy-cutover/*` workflow, then complete `07_final_reconciliation_completion_checklist.md`.
