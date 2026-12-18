# WP-17 — Security and RBAC Report

## 1. Role Verification (Maker / Checker / Viewer)
- **Maker (`owner`):** Can create/edit/cancel `DRAFT` documents, submit payments/reconciliations, and manage org memberships; **blocked (`403`)** from self-approving quotations, invoices, credit notes, advances, prepayments, and bank reconciliation close sessions.
- **Checker (`admin`):** Can independently approve/issue/reverse Maker's transactions; **blocked (`403`)** from escalating a member to `owner`.
- **Viewer (`viewer`):** Can read statements, aging, trial balance, credit notes, advances, prepayments, and bank transactions (`200`); **blocked (`403`)** from all mutations server-side.

## 2. Tenant Isolation, Governance & Audit Controls
- **Cross-Tenant Isolation:** Foreign organization requests to `/credit-notes`, `/customer-advances`, `/vendor-prepayments` return `403`.
- **Membership Revocation:** Deleting an organization member immediately revokes finance read access (`200` -> `403`).
- **Last-Owner Protection:** Deleting the sole `owner` membership is rejected (`403`/`400`).
- **Closed-Period Protection:** Posting/approving transactions dated in closed period `2026-12` is rejected (`400`).
- **Audit Trail:** `FinancialAuditEvent` records actor ID, role, category, target entity, and rationale atomically in the same transaction.
- **Route Inventory:** `test_r0_finance_authorization_and_identity.py` verified all `149` routes on `finance.router` (`179` total) enforce explicit RBAC dependencies.
