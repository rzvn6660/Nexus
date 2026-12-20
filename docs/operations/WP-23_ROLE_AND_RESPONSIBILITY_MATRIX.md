# WP-23 — Role and Responsibility Matrix

| Capability / Control | Organization Owner (`pilot.admin@nexus.local`) | Finance Maker (`owner`) | Finance Checker (`admin` — `pilot.checker@nexus.local`) | Viewer (`wp13.viewer.519422@nexus.test`) | System Admin |
|---|---|---|---|---|---|
| Manage org membership & roles | **Allowed** (cannot demote/remove last owner) | Allowed (if owner) | Allowed (non-owner roles only) | Denied (`403`) | Infrastructure only |
| Create/edit customers, suppliers, products | Allowed | **Allowed** | Allowed | Denied (`403`) | N/A |
| Prepare quotations, SOs, POs, GRNs, draft bills/invoices | Allowed | **Allowed** | Allowed (cannot self-approve own) | Denied (`403`) | N/A |
| Approve quotations, SOs, POs, advances, prepayments, OB batches | Denied on own items (`403`) | Denied on own items (`403`) | **Allowed** (independent checker) | Denied (`403`) | N/A |
| Issue invoices & approve/post vendor bills | Denied on own items (`403`) | Denied on own items (`403`) | **Allowed** (independent checker) | Denied (`403`) | N/A |
| Record & allocate receipts / payments | Allowed (Maker) | **Allowed** (Maker) | **Allowed** (Checker approval) | Denied (`403`) | N/A |
| Import/match bank statements & close recon sessions | Allowed (Maker) | **Allowed** (Maker) | **Allowed** (Checker close) | Denied (`403`) | N/A |
| Reopen closed accounting periods / CFO sign-off | **Allowed** (`require_finance_owner`) | Allowed (if owner) | Denied (`403`) | Denied (`403`) | N/A |
| Read statements, Management BI, KPIs, audit & data quality | Allowed | Allowed | Allowed | **Allowed** (`200`, 0 `POST /health-radar`) | Read-only logs |
| Staging backups, container health, rollback | N/A | N/A | N/A | N/A | **Allowed** |
