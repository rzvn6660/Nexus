# NEXUS — WP-2B Stage 2: Four-Hour Staging Scheduler Soak Report

**Verdict: PASS** *(Staging scheduler resilience evidence for WP-2A; this does NOT constitute public SaaS production-readiness certification.)*

---

## 1. Objective and Authorized Scope

- **Objective:** Validate WP-2A (`8860ab0a0bc6a39158af176b2d50c482d3d4c44d`) continuous intelligence scheduler resilience on `nexus-staging` over a minimum 4-hour active window with synthetic tenant workload and four controlled fault drills.
- **Target Environment:** `nexus-staging` (`nexus_scheduler_staging`, `nexus_postgres_staging` / `nexus_staging_db`, `nexus_redis_staging`).
- **Exclusions Enforced:** Zero production access or mutations; zero code deployments or schema migrations (`041_finance_ws1_fx_tax_accruals`); `LLM_ALLOW_EXTERNAL_CALLS=false`; zero external notifications; existing demo schedule (`id=1`, `biz_demo_b1ee8ed1`) and legacy businesses untouched.

---

## 2. Soak Window and Duration

- **Pre-Soak Baseline Captured:** `2026-12-10T07:24:22.999579+00:00`
- **Scheduler Activated (`CONTINUOUS_SCHEDULER_ENABLED=true`, interval `60s`):** `2026-12-10T07:28:16.3784676Z`
- **Dormant Standby Restored (`CONTINUOUS_SCHEDULER_ENABLED=false`, interval `300s`):** `2026-12-10T12:25:15.047030Z`
- **Actual Active Duration:** `4 hours 56 minutes 58 seconds` (~4h57m; exceeded 4h minimum with `0` abort triggers).

---

## 3. Synthetic Tenant and Workload Identifiers

- **Organization:** `org_wp2b_soak_01` (`WP2B Soak Org`, slug `wp2b-soak-01`)
- **Businesses:** `biz_wp2b_soak_a` (`WP2B Soak Business A`), `biz_wp2b_soak_b` (`WP2B Soak Business B`)
- **Synthetic Datasets & Ingestion Jobs:**
  - `ds_wp2b_soak_a1` / `job_wp2b_soak_a1` (`biz_wp2b_soak_a`, paired with 20m-old stale `RUNNING` scan `id=66` for Drill 1)
  - `ds_wp2b_soak_b1` / `job_wp2b_soak_b1` (`biz_wp2b_soak_b`)
  - `ds_wp2b_soak_d2` / `job_wp2b_soak_d2` (`biz_wp2b_soak_a`, Drill 2)
  - `ds_wp2b_soak_d4_<tag>` / `job_wp2b_soak_d4_<tag>` (`biz_wp2b_soak_b`, Drill 4)
- **Synthetic Pulse Schedules:** `WP2B Soak Synthetic Schedule` and `WP2B Soak Drill4 <tag>` on `biz_wp2b_soak_b`, both configured with `channel_types=[]` and `recipients_json=[]`.

---

## 4. Fault Drills, Execution Evidence, and Outcomes

| Drill | Trigger & Timing | Observed Outcome & Recovery Evidence |
|---|---|---|
| **Drill 1 — Stale `RUNNING` Scan Recovery** | Seeded 20m-old `FindingScanRun(id=66, status='RUNNING')` on `biz_wp2b_soak_a` pre-activation | At `07:35:32Z` checkpoint: `id=66` transitioned to `FAILED` (`"Recovered stale RUNNING scan (abandoned after 1430s >= 900s)"`, `recovery_reason="stale_running_timeout"`, `stale_age_seconds=1430.22`) and `id=68` (`COMPLETED`) succeeded. |
| **Drill 2 — Worker `SIGKILL` & Recovery** | `09:34Z`: seeded `job_wp2b_soak_d2`, ran `docker kill -s SIGKILL nexus_scheduler_staging`, recreated via `up -d --no-deps scheduler` | Container recovered cleanly (`HEALTHCHECK OK: Scheduler healthy: uptime=10s, ticks=1, last_tick_age=10.7s, db=connected, redis=connected`), `d2_runs=["COMPLETED"]`, `deadlocks=0`, `dup_scans=0`. |
| **Drill 3 — Redis Restart & Recovery** | `11:59Z`: verified zero unrelated staging activity (`ACTIVE_PG_QUERIES=0`, only `GET /api/health/ready -> 200`), ran `docker restart nexus_redis_staging` | `redis-cli PING -> PONG`; `nexus_scheduler_staging` remained `HEALTHCHECK OK` (`uptime=8727s, ticks=124, db=connected, redis=connected`), `SCHED_RESTART_COUNT=0`. |
| **Drill 4 — Concurrent `SKIP LOCKED` Contention** | `11:59Z`: launched 2 concurrent `threading.Barrier(2)` workers on `biz_wp2b_soak_b` (`PulseScheduler.process_due_schedules` + `reconcile_pending_ingestion_scans`) | `DRILL4_WORKER_RESULTS= (0, 1) (1, 0)`, `DRILL4_PASS=True` (`1` Pulse report + `1` reconciled scan total, `0` duplicates). |

---

## 5. Monitoring Timeline and Resource Observations

| Timestamp (UTC) | Scheduler Health / Ticks | CPU / Memory (`1 GiB` limit) | Restarts / OOM | PG Conns / Deadlocks | Redis |
|---|---|---|---|---|---|
| `07:35:32Z` | `HEALTHCHECK OK` (`uptime=441s`, `ticks=8`, `last_tick_age=14.37s`) | `0.00%` / `182.7 MiB` | `0` / `false` | `4` / `0` | `PONG` |
| `07:55:51Z` | `HEALTHCHECK OK` (`uptime=1652s`, `ticks=28`, `last_tick_age=31.03s`) | `0.19%` / `183.0 MiB` | `0` / `false` | `4` / `0` | `PONG` |
| `08:05:39Z` | `HEALTHCHECK OK` (`uptime=2243s`, `ticks=38`, `last_tick_age=17.79s`) | `0.00%` / `184.1 MiB` | `0` / `false` | `4` / `0` | `PONG` |
| `08:20:46Z` | `HEALTHCHECK OK` (`uptime=3154s`, `ticks=53`, `last_tick_age=21.64s`) | `0.00%` / `182.9 MiB` | `0` / `false` | `4` / `0` | `PONG` |
| `08:36:21Z` | `HEALTHCHECK OK` (`uptime=4085s`, `ticks=68`, `last_tick_age=54.65s`) | `0.00%` / `183.2 MiB` | `0` / `false` | `5` / `0` | `PONG` |
| `09:08:41Z` | `HEALTHCHECK OK` (`uptime=6028s`, `ticks=101`, `last_tick_age=10.53s`) | `0.00%` / `182.5 MiB` | `0` / `false` | `5` / `0` | `PONG` |
| `09:34:08Z` *(post-Drill 2)* | `HEALTHCHECK OK` (`uptime=10s`, `ticks=1`, `last_tick_age=10.7s`) | `0.00%` / `174.9 MiB` | `0` / `false` | `4` / `0` | `PONG` |
| `11:10:02Z` | `HEALTHCHECK OK` (`uptime=5765s`, `ticks=91`, `last_tick_age=17.04s`) | `0.00%` / `174.1 MiB` | `0` / `false` | `5` / `0` | `PONG` |
| `11:59:32Z` *(post-Drill 3)* | `HEALTHCHECK OK` (`uptime=8727s`, `ticks=124`, `last_tick_age=66.07s`) | — | `0` / `false` | — | `PONG` |
| `12:25:15Z` *(post-shutdown)* | `HEALTHCHECK OK: Scheduler dormant (standby)` (`ticks=0`) | — | `0` / `false` | `4` / `0` | `PONG` |

Memory remained bounded between `174.1 MiB` and `184.1 MiB` (well below the `920 MiB` abort threshold), with zero unexpected restarts and zero OOM events.

---

## 6. Before / After Non-Soak Baseline Counts (`nexus_staging_db`)

| Table | Pre-Soak (`07:24:22Z`) | Post-Soak Non-Soak (`12:25:15Z`) | Non-Soak Delta | Synthetic Soak Totals |
|---|---|---|---|---|
| `organizations` | `67` | `67` | `0` | `1` (`org_wp2b_soak_01`) |
| `businesses` | `68` | `68` | `0` | `2` (`biz_wp2b_soak_a/b`) |
| `ingestion_jobs` | `98` | `98` | `0` | `—` |
| `continuous_scan_runs` | `65` | `65` | `0` | `5` |
| `pulse_report_schedules` | `1` | `1` | `0` | `—` |
| `pulse_generated_reports` | `11` | `11` | `0` | `2` |
| `pulse_delivery_logs` | `7` | `7` | `0` | `0` |

---

## 7. Duplicate, Tenant-Isolation, and Notification-Delivery Checks

- **Duplicate Ingestion Scans (`dup_scans`):** `0` across all checkpoints and post-soak.
- **Duplicate Scheduled Pulse Reports (`dup_sched_pulse`, `WHERE schedule_id IS NOT NULL`):** `0` across all checkpoints and post-soak. *(Note: 2 pre-existing historical `schedule_id IS NULL` on-demand report groups from 2025-10-31 and 2026-09-30 were verified untouched.)*
- **Tenant Isolation:** Non-soak delta across all 7 tracked tables was `0`; demo schedule `id=1` (`biz_demo_b1ee8ed1`, `next_run_at=2027-01-01 09:00:00+00:00`) did not execute.
- **Notification Delivery:** `soak_deliveries=0`; `LLM_ALLOW_EXTERNAL_CALLS=false`; email and WhatsApp adapters remained fail-closed.

---

## 8. Final Scheduler Dormant-State and Backend Ownership Proof

- **Post-Soak Verification (`2026-12-10T12:25:15Z`):**
  - `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_INTERVAL_SECONDS=300`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`.
  - `docker exec nexus_scheduler_staging python -m app.scheduler_health`: `HEALTHCHECK OK: Scheduler dormant (standby): uptime=0s, ticks=0 (disabled), db=connected, redis=connected`.
  - `nexus_backend_staging`: `BACKEND_SCHED_RUNNING=False`.
  - Monitoring cron (`task-10018`) terminated.
- **Closeout Check (`2026-12-14T05:43:32Z`–`05:49:50Z`):**
  - `infra/staging/staging.env` on disk confirmed `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_INTERVAL_SECONDS=300`, `APP_ENV=staging`, `LLM_ALLOW_EXTERNAL_CALLS=false`.
  - Active background tasks: none (`No background tasks are currently running`).
  - Live `docker exec` re-probe on `2026-12-14`: **unverified in this session** because the Docker Desktop daemon (`npipe:////./pipe/dockerDesktopLinuxEngine`) was not running following host restart.

---

## 9. Backup and Escrow Integrity Evidence

Verified intact on `2026-12-14`:
- **Encrypted Backup:** `backups/staging_pre_7a8c398/nexus_pilot_20261208_124935.dump.enc` — SHA256 `98c21061d13efb3fcc2583e9af3d999cdec81b2971ea1a45e55e9e59839b7ae3` (`2,035,089` bytes, `AES-256-GCM`).
- **Original DPAPI Key:** `%LOCALAPPDATA%\NexusSecrets\staging_backup_key.dpapi` — `262` bytes (unchanged).
- **Encrypted `age` Escrow:** `%LOCALAPPDATA%\NexusSecrets\staging_backup_key.age` — SHA256 `32CF5E976A26BA6B8E5CF8C47AC8DB3FB4BF7694ECD1165AA43C930A792D38EF` (`226` bytes), uploaded to restricted Google Drive `NEXUS-Disaster-Recovery` and verified via independent `RECOVERY_MATCH`.

---

## 10. Limitations and Remaining Risks

1. **Local-Only Database Backup:** While the backup *encryption key* is escrowed off-machine, `nexus_pilot_20261208_124935.dump.enc` remains stored locally (`offsite_worm_status: LOCAL_ONLY_REQUIRES_EXTERNAL_REPLICATION`).
2. **Staging-Only Scope:** This soak validates WP-2A scheduler resilience under synthetic staging load (`1` scheduler replica, `interval=60s`) and does **not** certify public SaaS multi-region production readiness, cloud secrets management, or offsite WORM backup replication.
3. **Host Restart Verification Gap:** Live container health could not be re-queried on `2026-12-14` because Docker Desktop was stopped; `staging.env` confirms dormant configuration on disk.

---

## 11. Supporting Evidence

- [soak_checkpoints_summary.json](evidence/wp2b-stage-2/soak_checkpoints_summary.json)
- [evidence README](evidence/wp2b-stage-2/README.md)
