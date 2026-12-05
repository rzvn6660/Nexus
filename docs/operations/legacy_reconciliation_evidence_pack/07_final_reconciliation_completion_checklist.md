# NEXUS — Final Reconciliation Completion Checklist (Per Business)

Complete this checklist only **after** all evidence has been collected, independently reviewed, and owner-authorized for cutover.

---

## 1. Pre-Posting Evidence Gate
- [ ] Business identified accurately in `01_master_reconciliation_register_58_businesses.xlsx` (`Business ID`, `Name`, `Currency`).
- [ ] Per-business workbook (`02_per_business_evidence_collection_template.xlsx` copy) completed with no placeholder or fabricated balances.
- [ ] All required documents logged in `03_supporting_document_validation_checklist.xlsx` as `VERIFIED` or `NOT APPLICABLE` (zero unresolved `MISSING` or `DISPUTED` blockers).
- [ ] All exceptions in `04_exception_and_discrepancy_register.xlsx` marked `RESOLVED` or `DISCLOSED_APPROVED` by the Checker.
- [ ] All 9 controls in `05_maker_checker_approval_checklist.md` marked `PASS` and signed by separate Maker and Checker.
- [ ] Sensitive bank account numbers masked (`****1234`); zero credentials or unmasked secrets in files.

## 2. Controlled NEXUS Cutover Execution Gate
- [ ] **Initialize COA & Open Period:** `POST /api/v1/finance/{business_id}/legacy-cutover/initialize-coa` succeeded with approved `account_mappings`.
- [ ] **Prepare Opening Balances (Maker):** `POST /api/v1/finance/{business_id}/legacy-cutover/prepare-opening-balances` succeeded with `evidence_reference`, `source_reference`, and `Dr == Cr > 0`.
- [ ] **Submit Batch (Maker):** `POST /api/v1/finance/{business_id}/legacy-cutover/{batch_id}/submit` moved batch to `SUBMITTED`.
- [ ] **Independent Approval & Posting (Checker != Maker):** `POST /api/v1/finance/{business_id}/legacy-cutover/{batch_id}/approve-post` moved batch to `POSTED` and generated a chained `journal_entry_id`.

## 3. Post-Posting Verification Gate
- [ ] `GET /api/v1/finance/{business_id}/legacy-cutover/{batch_id}/verify` returned `cutover_verified: true`.
- [ ] `ledger_chain_verification.status` == `VALID`.
- [ ] `operational_reconciliation.reconciliation_status` == `CUTOVER_OPENING_BALANCE_INITIALIZED` and `reconciliation_healthy` == `true`.
- [ ] `01_master_reconciliation_register_58_businesses.xlsx` updated to `CUTOVER_POSTED_VERIFIED` with final `Approval Status = APPROVED` and `Evidence Pack Ref`.

---

**Final Sign-Off:**
- **Owner / Checker Final Sign-Off:** `______________________________`  **Date:** `______________`
