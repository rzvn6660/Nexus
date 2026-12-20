# WP-20 — Security & RBAC Report

## 1. Role Verification on Staging
- **Owner (`pilot.admin@nexus.local`):** Full master-data creation/editing, draft creation/editing, `POST /health-radar` (`200`), blocked from self-approving own quotations, sales orders, and purchase orders (`403`).
- **Admin / Checker (`pilot.checker@nexus.local`):** Independently approved WP20 quotations, sales orders, and purchase orders (`200`) with distinct actor attribution in `finance_audit_events`.
- **Viewer (`wp13.viewer.519422@nexus.test`):**
  - Read-only access (`200`) to customers, suppliers, products, invoices, statements, financial statements, Management BI, KPI catalogue, and data quality.
  - Blocked (`403`) on customer/supplier/product creation and `POST /health-radar`.
  - Browser `/finance` load fires `0` `POST /health-radar` calls and `0` `403` responses.
- **Cross-Tenant Isolation:** `GET /api/v1/finance/intelligence/{foreign_biz}/management-summary` as pilot Owner returned `403 Forbidden`.
