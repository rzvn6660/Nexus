# WP-21 — Maker/Checker Opening Balance Review

## 1. Isolated Workflow Verification
Executed `backend/tests/test_legacy_pre028_gl_cutover.py` and `backend/tests/test_synthetic_evidence_and_pilot_cutover.py` in an isolated in-memory test database (**6/6 passed**):
- Maker prepares opening-balance batch (`DRAFT` / `PENDING_APPROVAL`).
- Maker self-approval is rejected (`403 Forbidden`).
- Independent Checker approves and posts balanced double-entry opening journals (`total_debits == total_credits`).
- Every state transition records distinct Maker and Checker actors in `finance_audit_events`.

## 2. Staging Batch Status
- **Proposed Batch in Staging:** **NOT CREATED** (`finance_opening_balance_batches = 0`), because no verified source documents exist for `68cda3df-76e8-4f09-b7d2-d35a71543b1b` and WP-21 prohibits inventing figures or posting to staging.
- **Staging Limitation:** Opening-balance batch creation persists to `finance_opening_balance_batches`; therefore previewing with synthetic numbers was confined to the isolated test suite.
