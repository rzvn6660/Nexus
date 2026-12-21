# WP-26 — Synthetic Finance Gap Remediation & Regression Validation

Date: 2026-12-21
Baseline Commit: `72b77cd` (`main`, uncommitted local changes only)
Environment: **Disposable In-Memory SQLite (`sqlite:///:memory:` + `StaticPool`)**
Synthetic Tenant: **`NEXUS Demo Trading LLC`** (fictional data only; zero real/pilot/staging/prod DB access)

---

## Decision: **PASS (Synthetic Remediation Scope)**

All three gaps identified in WP-25 (`WP25-GAP-01`, `WP25-GAP-02`, `WP25-GAP-03`) are remediated locally with zero schema migrations, zero breaking changes to existing consumers, and full regression verification.

*(Real `NEXUS Internal Pilot` remains **`NO-GO`** pending WP-24 opening-balance source evidence.)*

---

## 1. Gap Remediation Summary (Before → After)

| ID | Severity | Root Cause | Before | After |
|---|---|---|---|---|
| **WP25-GAP-01** | **P1** | `convert_po_to_vendor_bill` passed `tax_policy_reference` without validating against `TaxPolicy`, and no draft-bill update endpoint existed to attach evidence post-conversion. | PO-converted VAT bills lacking evidence were permanently unapprovable via API; cross-tenant/inactive policy codes were not checked. | Added `PayablesService.validate_tax_policy_reference(...)` (rejects cross-tenant, inactive, and unknown codes when tenant policies exist; preserves legacy free-text when none exist), enforced on `convert_po_to_vendor_bill` and new `PATCH /api/v1/finance/{business_id}/vendor-bills/{bill_id}` (`DRAFT` only, operator RBAC, audit event `VENDOR_BILL_UPDATED`). Tax evidence guard on `approve_bill` remains strictly enforced. |
| **WP25-GAP-02** | **P2** | Copy-paste bug in `finance.py` `record_bill_payment` SoD handler referenced `target_entity="SupplierCreditNote"` and `payload.credit_note_number` (missing on `BillPaymentCreate`). | Direct bill-payment `MakerCheckerViolationError` would raise `AttributeError` (HTTP 500). | Fixed to `target_entity="BillPayment"`, `target_id=payload.payment_number or bill_id`, with `change_summary` containing `error`, `bill_id`, and `payment_number`. Returns HTTP `403` cleanly with zero GL postings. (`create_supplier_credit_note` audit handler left intact.) |
| **WP25-GAP-03** | **P3** | `CustomerAdvance.bank_account_id` and `VendorPrepayment.bank_account_id` have `ForeignKey("finance_accounts.id")`, so `_resolve_bank_gl_account` rejected `FinanceBankAccount.id`. | Callers passing a real `FinanceBankAccount.id` received `400 Specified bank/cash GL account not found for business.` | `_resolve_bank_gl_account` now checks `FinanceBankAccount` first (enforcing same-tenant, `is_active=True`, and linked `ASSET` GL account), then falls back to `Account` (`finance_accounts.id`) for backwards compatibility. Always persists the resolved `finance_accounts.id` (zero migration). Field descriptions updated in `schemas/finance.py`. |

---

## 2. Files Changed

- [schemas/finance.py](file:///c:/Users/rizvi/nexus/backend/app/schemas/finance.py) — added `VendorBillUpdate`, `tax_policy_reference` on `VendorBillResponse`, and documented `bank_account_id` contract on `CustomerAdvanceCreate` / `VendorPrepaymentCreate`.
- [payables_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/payables_service.py) — added `validate_tax_policy_reference` and `update_draft_vendor_bill`.
- [commercial_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/commercial_service.py) — validated `tax_policy_reference` on `convert_po_to_vendor_bill` and returned it in the response/audit summary.
- [advances_prepayments_service.py](file:///c:/Users/rizvi/nexus/backend/app/services/finance/advances_prepayments_service.py) — resolved `FinanceBankAccount.id` (with active/tenant/ASSET checks) and retained legacy `Account.id` fallback.
- [finance.py](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/finance.py) — added `PATCH /{business_id}/vendor-bills/{bill_id}` and fixed `record_bill_payment` SoD audit block.
- [test_wp25_synthetic_accounting_simulation.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp25_synthetic_accounting_simulation.py) — switched `vendor-prepayments` and `customer-advances` to pass real `FinanceBankAccount.id`.
- [test_wp26_gap_remediation.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp26_gap_remediation.py) — new WP-26 regression suite (3 tests covering GAP-01, GAP-02, GAP-03).
- [test_r0_finance_authorization_and_identity.py](file:///c:/Users/rizvi/nexus/backend/tests/test_r0_finance_authorization_and_identity.py) — updated route count inventory `150 → 151` (`184 → 185` total) for `PATCH /{business_id}/vendor-bills/{bill_id}`.

---

## 3. Verification & Accounting Reconciliation

- **WP-26 (`test_wp26_gap_remediation.py`):** `3 passed` (GAP-01 balanced `2,100.0000` AED; GAP-02 HTTP `403` + `BillPayment` audit payload + zero GL postings on rejection; GAP-03 balanced `550.0000` AED with inactive/cross-tenant/invalid rejections + legacy GL ID compatibility).
- **WP-25 (`test_wp25_synthetic_accounting_simulation.py`):** `1 passed` (dynamic `SUM(debit_amount) == SUM(credit_amount)` across all `POSTED` entries; bank recon `153,650.0000` with `unreconciled_difference = 0.0000`; `INV-01 balance_due = 1,650.0000`; BI net revenue `8,000.0000`).
- **Finance Regression Suites:**
  - `test_wp16_finance_operations.py`: `5 passed`
  - `test_wp17_e2e_finance_acceptance.py`: `1 passed`
  - `test_wp18_management_intelligence.py`: `2 passed`
  - `test_wp19_coa_and_viewer_hardening.py`: `1 passed`
  - `test_legacy_pre028_gl_cutover.py`: `3 passed`
  - `test_wp15_invoice_lifecycle.py`: `2 passed`
  - `test_finance_phase4b_acceptance_gate.py`: `7 passed`
  - `test_finance_phase4b_operational_accounting.py`: `12 passed`
  - `test_r0_finance_authorization_and_identity.py`: `7 passed` (after route inventory update `150 → 151` / `184 → 185`).
- **Total:** **`44 passed, 0 failed`**.
- **Ruff:** `All checks passed!` on `test_wp25`, `test_wp26`, `test_r0`, `commercial_service.py`, `advances_prepayments_service.py`. Zero `F821`/syntax errors across all 5 backend files (3 pre-existing unused imports in `schemas/finance.py` left untouched).
- **Alembic:** Single head `043_wp16_finance_operations (head)` (no migrations added or applied).
- **Frontend Build / TypeScript:** N/A (no frontend files modified).

---

## 4. Remaining Limitations & Safety Confirmation

- `record_isolated_security_audit` intentionally skips DB persistence on `:memory:` SQLite URLs; WP-26 verified the exact audit kwargs via interception and confirmed the `403` path with zero GL entries.
- Pre-existing Ruff style items in `finance.py`, `schemas/finance.py`, and `payables_service.py` were left untouched (out of scope).
- Remaining untested WP-25 items (`WP25-UNT-01`..`07`: advance/prepayment refund/cancel, asset disposal, live UI, PostgreSQL concurrency) stay documented in [WP-25_OUTSTANDING_GAP_REGISTER.md](file:///c:/Users/rizvi/nexus/docs/operations/WP-25_OUTSTANDING_GAP_REGISTER.md).
- Zero pilot/staging/production DB access, migrations, scheduler/LLM changes, paid services, commits, pushes, or deployments performed; all pre-existing untracked files preserved.
