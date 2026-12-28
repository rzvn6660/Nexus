# WP-58F: NEPO Blocker Resolution (Preflight Only)

**Date:** 2026-12-28
**Baseline:** `main == origin/main == a895cb1d9b3691f7661b01a7d06e5f1d012bf748` (`6/6` healthy, `056_tenant_rls_policies`, `19` RLS policies)
**Authorization Limit:** Preflight only — zero commits, pushes, backups, restarts, deployments, or production changes performed.

---

## 1. Final Verdict

**`READY FOR RELEASE AUTHORIZATION`** *(for the `projects.py` timesheets `404` backend fix; Muse Chrome MCP remains a 1-line local host-config edit by the user).*

---

## 2. Timesheets Fix Verification (`backend/app/api/v1/endpoints/projects.py`)

- **Diff:** Surgical `+14/-14` move placing `@router.get("/{business_id}/timesheets")` (`list_timesheets`) directly above `@router.get("/{business_id}/{project_id}")` (`get_project_detail`). Zero unrelated modifications.
- **Regression Suite:** `pytest test_wp45_projects_timesheets.py test_wp53_enterprise_security.py test_wp50_release_blocker_closure.py -q --tb=short` → **`17/17 PASSED` (`18.51s`, `0` failed, `1` LangChain warning)**.
- **Route Order Check:** `[('/{business_id}/timesheets', 'list_timesheets'), ('/{business_id}/{project_id}', 'get_project_detail')]` → **`ROUTE_ORDER_OK`**.
- **Ruff & Whitespace:** `All checks passed!`; `git diff --check` clean.
- **Database Migration Required:** **None**.

---

## 3. Exact Muse Chrome MCP Port `9223` Source & Fix Instructions

Found verbatim in **both** host MCP configuration files (lines `13` and `24` in each; both files contain two `"chrome_devtools"` entries at lines `9` and `20`):
- `C:\Users\rizvi\.gemini\antigravity\mcp_config.json`
- `C:\Users\rizvi\.gemini\config\mcp_config.json`

```json
"--browserUrl=http://127.0.0.1:9223"
```

Meanwhile, Chrome remote debugging is actively listening on **`127.0.0.1:9222`** (PID `27192`).

### Safe User Action to Resolve Muse Connection (Choose One)
1. **Option A (Recommended):** Change `"--browserUrl=http://127.0.0.1:9223"` to `"--browserUrl=http://127.0.0.1:9222"` in both files above (and keep only loopback `127.0.0.1`), then reload the MCP server / Antigravity window.
2. **Option B:** Keep the MCP configs as-is and launch Chrome with `--remote-debugging-port=9223` bound to `127.0.0.1`.

*Host MCP config was NOT modified automatically.*

---

## 4. Selective Timesheets Release Plan (DO NOT EXECUTE WITHOUT AUTHORIZATION)

### Exact 3-File Commit Manifest
1. `backend/app/api/v1/endpoints/projects.py`
2. `docs/operations/WP-58E_NEPO_FULL_OPERATIONS.md` (optional/history) + `docs/operations/WP-58F_BLOCKER_RESOLUTION.md`
3. `CHANGELOG.md`

### Proposed Commands (Backend-Only Redeploy; `0` Migrations)
```powershell
# 1) Selective commit & push
git add -- backend/app/api/v1/endpoints/projects.py docs/operations/WP-58F_BLOCKER_RESOLUTION.md CHANGELOG.md
git commit -m "fix(projects): register /timesheets route before /{project_id}"
git push origin main

# 2) Tag rollback image, rebuild & recreate backend only (frontend/scheduler/db/redis/mailpit untouched)
docker tag nexus-staging-backend:latest nexus-staging-backend:pre-wp58f
docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml build backend
docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend

# 3) Live acceptance: verify GET /api/v1/projects/{biz}/timesheets?project_id=... returns 200 [] (no 404!)
# Rollback: docker tag nexus-staging-backend:pre-wp58f nexus-staging-backend:latest && docker compose ... up -d --no-deps backend
```
