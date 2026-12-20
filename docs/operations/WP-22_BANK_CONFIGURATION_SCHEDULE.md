# WP-22 — Bank Configuration Schedule (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

**Target Table:** `finance_bank_accounts` | **Current Pilot Rows:** `0`

| Field | Proposed Value / Constraint | Verification / Source |
|---|---|---|
| `business_id` | `68cda3df-76e8-4f09-b7d2-d35a71543b1b` | Verified UAE pilot business |
| `gl_account_id` | FK to `1020` (`Operating Bank Account`, `ASSET`, `AED`) | Verified in `finance_accounts` |
| `account_name` | `UNRESOLVED` (awaiting bank confirmation) | Do not invent |
| `bank_name` | `UNRESOLVED` (awaiting bank confirmation) | Do not invent |
| `account_number_last4` | `UNRESOLVED` (awaiting bank statement) | Do not invent |
| `currency` | `AED` | Business base currency |
| Opening Balance Date | `2026-12-31` / `2027-01-01` cutover | Open period `2027-01` |
| Reconciliation RBAC | Maker (`owner`) imports/matches; Checker (`admin`) closes session | Verified in `test_wp16_finance_operations.py` |
