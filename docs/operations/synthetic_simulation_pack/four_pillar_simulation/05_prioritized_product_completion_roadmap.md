# NEXUS — Prioritized Product-Completion Roadmap

1. **Git Hygiene & CI Lock-In (Immediate):** Review, stage, and commit verified code/test changes on a clean release branch (excluding `.env`, `staging.env`, keys) and pass full CI.
2. **Live Staging UI E2E Verification (Pre-Commissioning):** Run browser E2E checks against `http://127.0.0.1:3001` & `8001` across Finance Brain, Intelligence, Retention, Pulse, and `.xlsx`/`.csv` upload.
3. **Owner Commissioning (Phase 9):** Obtain the original Phase 9 prompt from the owner and onboard the first real pilot (`Apex Global Retail Pilot 2ea5c1ce`) using owner-signed Trial Balance & supporting schedules.
4. **Production Hardening (Pre-Production):** Provision TLS, secrets manager rotation, `requirements.lock`, Prometheus/alerting, and automated encrypted off-site backups.
5. **Post-Release Enhancement:** Remediate Agentic BI intent/tool selection (`evaluation/reports/phase9_report.md`).
