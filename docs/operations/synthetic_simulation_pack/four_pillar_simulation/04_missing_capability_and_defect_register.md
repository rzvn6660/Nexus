# NEXUS — Missing Capability & Defect Register

| ID | Area | Finding / Gap | Severity |
| --- | --- | --- | --- |
| **GAP-01** | **Retention Routing** | `/api/v1/analytics/retention/cohorts` returned `404`; retention endpoints are `/overview`, `/customers`, `/alerts` (frontend/docs must target documented paths). | Low |
| **GAP-02** | **58 Real Businesses** | All `58` recovered staging businesses remain `UNINITIALIZED_PRE_028_GL` / `BLOCKED` pending real owner-supplied Trial Balances & source docs. | Release Blocker (Data) |
| **GAP-03** | **Agentic NLP Benchmark** | Historical `evaluation/reports/phase9_report.md` (`2026-11-17`) recorded `49.1%` pass rate on natural-language intent/tool selection (not yet remediated/re-run). | Post-Release Enhancement |
| **GAP-04** | **Live UI E2E (Playwright)** | Live browser E2E walkthrough of `FinanceBrainPage.tsx` + `R5AccountingWorkspace.tsx` on `http://127.0.0.1:3001` is pending. | Pre-Commissioning |
| **GAP-05** | **Phase 9 Commissioning** | Original Phase 9 Owner Commissioning prompt is missing and must be supplied by the owner. | Hold / Governance |
| **GAP-06** | **Production Infra & Backups** | `240`+ uncommitted working-tree files, production TLS/secrets rotation, and automated off-site encrypted backup cadence remain pending. | Pre-Production |
