# WP-20 — Internal Pilot Business Usage & Operational Validation Report

Date: 2026-12-20
Baseline Commit: `e9fcf9794fbdf06672517820d3cd99308cc4a1cc` (CI `50511536581` PASSED)
Environment: **NEXUS Staging (`127.0.0.1:8001` / `127.0.0.1:3001` / `nexus_staging_db`, Alembic `043_wp16_finance_operations`)**
Decision: **GO — CONTROLLED INTERNAL PILOT ONLY** (Prohibited for external customers or public SaaS)

---

## 1. Executive Summary
WP-20 validated NEXUS end-to-end operational readiness across master data (`WP-20A`), sales (`WP-20B`), purchasing & 3-way matching (`WP-20C`), receivables/payables (`WP-20D`), bank reconciliation (`WP-20E`), GL-grounded financial statements & Management BI (`WP-20F`), RBAC & tenant isolation (`WP-20G`), and multi-role/responsive Playwright usability (`WP-20H`).

All synthetic staging records used distinct `WP20` prefixes (`170622`), stopped at `DRAFT` invoice/bill status with **zero GL postings**, and preserved every pre-existing financial invariant.

---

## 2. Baseline & Post-Validation Invariants (`nexus_staging_db`)
| Invariant | Before WP-20 | After WP-20 | Status |
| --- | --- | --- | --- |
| `alembic_version` | `043_wp16_finance_operations` | `043_wp16_finance_operations` | UNCHANGED |
| `finance_journal_entries` | `36` | `36` | UNCHANGED (0 posted) |
| `finance_opening_balance_batches` | `0` | `0` | UNCHANGED |
| Pilot COA (`68cda3df-...`) | `40` (`1310`, `2150` mapped) | `40` | UNCHANGED |
| `INV-SO-QT-MC-003` | `DRAFT \| 10.0000` | `DRAFT \| 10.0000` | UNCHANGED |
| Pilot Invoices / Bills Posted | `0` | `0` (`DRAFT`/`VOIDED` only) | UNCHANGED |
| `finance_audit_events` | `249` | `319` | Append-only audit (+70 synthetic WP20 events) |

- **Containers & Safety Flags:** All 6 staging containers `healthy`; `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`; encrypted backup `backups/staging_pre_wp19/nexus_pilot_20261219_155549.dump.enc` (`C93F29F3...`) verified.

---

## 3. Readiness Decision
- **GO — Controlled Internal Pilot Only:** Core accounting, Maker/Checker controls, Management BI, data-quality checks, and Viewer read-only hardening operate reliably on staging.
- **Public SaaS / External Customer Use:** **PROHIBITED** until opening balances are loaded, live posting runs are completed under operator supervision, and dedicated external SaaS hardening is separately authorized.
