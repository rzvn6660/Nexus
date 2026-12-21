# WP-25 — Outstanding Gap Register

Date: 2026-12-20
Source: WP-25 Synthetic Accounting Simulation ([test_wp25_synthetic_accounting_simulation.py](file:///c:/Users/rizvi/nexus/backend/tests/test_wp25_synthetic_accounting_simulation.py))

## 1. Confirmed Application Gaps / Defects (Remediated in WP-26)

| ID | Severity | Area | Finding | Impact / WP-26 Resolution |
|---|---|---|---|---|
| WP25-GAP-01 | **P1** | Commercial → Payables | `POST /commercial/{id}/purchase-orders/{po_id}/convert-to-bill` did not validate `tax_policy_reference`, and no `PATCH /vendor-bills/{bill_id}` endpoint existed. | **CLOSED (WP-26):** Added `PayablesService.validate_tax_policy_reference`, enforced on `convert-to-bill`, and added `PATCH /api/v1/finance/{business_id}/vendor-bills/{bill_id}` (`DRAFT` only, operator RBAC, audited). |
| WP25-GAP-02 | **P2** | Payables Error Handling | In [finance.py](file:///c:/Users/rizvi/nexus/backend/app/api/v1/endpoints/finance.py) (`record_bill_payment`), the `MakerCheckerViolationError` audit block referenced `payload.credit_note_number`. | **CLOSED (WP-26):** Replaced with `target_entity="BillPayment"`, `target_id=payload.payment_number or bill_id`, and `bill_id`/`payment_number` context. |
| WP25-GAP-03 | **P3** | API Field Naming Consistency | `customer-advances` and `vendor-prepayments` accepted `bank_account_id` but rejected `FinanceBankAccount.id`. | **CLOSED (WP-26):** `_resolve_bank_gl_account` now resolves active same-tenant `FinanceBankAccount.id` to its linked `ASSET` GL account (with legacy `Account.id` fallback). |

## 2. Unsupported / Not Exposed in Current Scope

| ID | Area | Status |
|---|---|---|
| WP25-UNS-01 | Resubmitting a `REJECTED` Opening Balance batch | Not supported by design (`submit_batch` accepts `DRAFT` only; caller must prepare a fresh batch). |
| WP25-UNS-02 | Editing a PO-converted `VendorBill` before approval | **Resolved in WP-26:** `PATCH /api/v1/finance/{business_id}/vendor-bills/{bill_id}` added (`DRAFT` only, operator RBAC, audited). |

## 3. Untested in WP-25 Simulation (Follow-Up Candidates)

| ID | Area | Reason |
|---|---|---|
| WP25-UNT-01 | Customer advance / vendor prepayment refund & cancel paths | Lifecycle focused on create → approve → apply. |
| WP25-UNT-02 | Credit-note reversal & draft cancel/edit | Covered in WP-16/WP-17 regression suite; omitted from WP-25 script. |
| WP25-UNT-03 | Bank multi-match, transaction exclude, and manual bank adjustment draft/approve | Covered in WP-16 regression suite; WP-25 tested 1:1 CSV import/match/close. |
| WP25-UNT-04 | Fixed-asset disposal & gain/loss posting | Only capitalization and period-1 depreciation exercised. |
| WP25-UNT-05 | Closed-period posting rejection & owner reopen justification | **Resolved in WP-28 (live PG16):** Verified `force=False` block (`400`), `force=True` close (`200`), late-bill rejection (`400`), checker reopen (`403`), and owner reopen (`200`). |
| WP25-UNT-06 | Live UI (Playwright) & frontend TypeScript build | No frontend files changed in WP-25. |
| WP25-UNT-07 | PostgreSQL-specific constraints & concurrency | **Resolved in WP-28 / WP-28.1 (live PG16):** Verified migrations (`043`), `record_isolated_security_audit` persistence, `PERIOD_CLOSE`/`PERIOD_REOPEN` audit rows, and all 4 concurrency races returning clean `[200, 400]` (zero `500`s, zero duplicates, zero over-allocation). |
