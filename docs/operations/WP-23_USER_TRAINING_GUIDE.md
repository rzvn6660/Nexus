# WP-23 — User Training Guide (Non-Posting Synthetic Exercises)

> Use `TRAIN-` prefixed synthetic records only. Stop at `DRAFT` invoice/bill status; do **not** issue invoices, approve bills, or post journals.

- **Owner (`pilot.admin@nexus.local`):**
  - *Exercise:* Settings -> Team & Members -> verify Maker/Checker/Viewer roles; verify organization switcher in TopBar.
- **Finance Maker (`pilot.admin@nexus.local`):**
  - *Exercise 1:* Create synthetic customer `TRAIN-CUST-01` (`AED`), supplier `TRAIN-SUPP-01` (`AED`), and product `TRAIN-PROD-01`.
  - *Exercise 2:* Create quotation `TRAIN-QT-01` (VAT `0.05`), edit via `PATCH`, submit, and confirm self-approval is blocked (`403`).
- **Finance Checker (`pilot.checker@nexus.local`):**
  - *Exercise:* Sign in with separate browser profile -> approve `TRAIN-QT-01` -> verify `finance_audit_events` shows distinct Maker and Checker IDs.
- **Viewer (`wp13.viewer.519422@nexus.test`):**
  - *Exercise:* Open `/finance` (confirm read-only banner, zero `POST /health-radar` errors) -> navigate to `Management BI` (`Executive & Attention`, `KPI Catalogue`, `Data Quality & Controls`) -> confirm `Unavailable` displays for zero-denominator ratios and mutations return `403`.
