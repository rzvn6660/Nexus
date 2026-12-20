# WP-23 — Monitoring and Support Runbook

## 1. Daily Operator Checks (Zero-Cost / No Scheduler)
1. **Containers:** `docker ps` — verify all 6 staging containers (`backend`, `frontend`, `postgres`, `redis`, `mailpit`, `scheduler`) report `healthy`.
2. **HTTP Health:** `GET http://127.0.0.1:8001/api/v1/health` = `200`; `GET http://127.0.0.1:3001/` = `200`.
3. **Safety Flags:** Confirm `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
4. **Data Quality & Audit:** Review `GET /api/v1/finance/intelligence/{business_id}/data-quality` (`PASS`) and recent `finance_audit_events` for unexpected failures or RBAC denials.
5. **Encrypted Backup:** Run `scripts/backup_encrypted_pilot.py backup --container nexus_postgres_staging --db nexus_staging_db --user nexus_app --output-dir backups/<dir>` before any authorized change and verify SHA-256 checksum.

## 2. Incident Severity & Escalation
- **P0 (Critical):** Cross-tenant leak, unbalanced GL journal, unauthorized posting, or auth/Redis fail-open -> **Stop immediately**, preserve logs/DB state, roll back container if needed (`pre-wp19` tags).
- **P1 (High):** Container down, 5xx on core finance/BI routes, or backup failure -> Inspect `docker logs`, restore from encrypted backup (`scripts/backup_encrypted_pilot.py verify-restore` on disposable DB first).
- **P2/P3 (Medium/Low):** UI/usability/validation issue -> Log in issue register, fix on `main` with regression tests and CI before authorized redeployment.
