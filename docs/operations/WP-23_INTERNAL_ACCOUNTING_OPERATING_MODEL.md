# WP-23 — Internal Accounting Operating Model

**Organization:** `NEXUS Internal Pilot` (`7d1e2964-4ed3-42fc-bcb7-b1031c52596b`)
**Business:** `NEXUS Internal Pilot` (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`, `UAE`, `AED`, `Asia/Dubai`, Jan-Dec FY)
**Environment:** NEXUS Staging / Private Internal Network (`127.0.0.1:3001` / `127.0.0.1:8001` / `nexus_staging_db`)

---

## 1. Operating Principles
- **Segregation of Duties (Maker/Checker):** No user may approve, issue, or close their own financial transaction, batch, or reconciliation session (`STRICT_DUAL_CONTROL`).
- **GL-Grounded Truthfulness:** Financial statements, Management BI, and KPIs read directly from posted GL journals (`finance_journal_lines`) and subledgers. Draft/voided documents never post to GL, and zero-denominator ratios display `Unavailable` rather than synthetic fallbacks.
- **Tenant Isolation:** Every API route enforces `require_finance_read`, `require_finance_operator`, `require_finance_approver`, or `require_finance_owner` scoped to the active organization and business.
- **Safety Boundaries:** Scheduler (`CONTINUOUS_SCHEDULER_AUTOSTART=false`) and external LLM calls (`LLM_ALLOW_EXTERNAL_CALLS=false`) remain disabled; `REDIS_FAIL_CLOSED=true`. Public SaaS or external customer use is prohibited.
