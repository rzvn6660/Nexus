# NEXUS WP-15 — Staging Deployment & Acceptance Report

- **Date:** 2026-12-17
- **Deployed Commit:** `40941c8b2de27805879ae31dc8bc5790d162efb2` (`main`, includes WP-15 `e0821a2` and CI #111 route inventory fix `40941c8`)
- **CI Run:** `50100617386` — ALL THREE JOBS PASSED
- **Environment:** NEXUS Staging (`http://127.0.0.1:3001`, `nexus_staging_db`, Alembic `042_commercial_and_purchasing_workflows`)

---

## 1. Image Digests & Rollback Tags

| Service | Previous Image Digest (`pre-wp15` Rollback Tag) | Deployed Image Digest |
|---|---|---|
| `nexus_backend_staging` | `sha256:31cc54ff2117141435619d3fcef0190d9d3bcc7dcc4f0303aecf6202713c690d` (`nexus-staging-backend:pre-wp15`) | `sha256:d0b39d38cffd6f7084ea8ab071caa7e06daef284ea594e4bae24171b476ac650` |
| `nexus_frontend_staging` | `sha256:258622e770dfdf41bbe4d882aeff553c4c75c9a094ac858cb9ded8cbd85820f0` (`nexus-staging-frontend:pre-wp15`) | `sha256:e98978f8eb41237ee4c3ee3627ea10e861fc83c1bfec84b52487abf57cff19e4` |

- **Untouched Containers (`Up 6 hours (healthy)`):** `nexus_postgres_staging`, `nexus_redis_staging`, `nexus_scheduler_staging`, `nexus_mailpit_local`.
- **Backup & Escrow Pre-Check:** `nexus_pilot_20261208_124935.dump.enc` (`2,035,089` bytes), `staging_backup_key.dpapi` (`262` bytes), and `staging_backup_key.age` (`226` bytes) verified present.
- **Rollback Status:** `pre-wp15` tags retained locally; rollback unnecessary.

---

## 2. Container Health, Operational Flags & OpenAPI Routes

- **Container Health:** All `6/6` staging containers `healthy`.
- **Operational Flags:** `CONTINUOUS_SCHEDULER_ENABLED=false`, `CONTINUOUS_SCHEDULER_AUTOSTART=false`, `LLM_ALLOW_EXTERNAL_CALLS=false`, `REDIS_FAIL_CLOSED=true`.
- **Health & Readiness:** `/api/v1/health/ready` -> `status=ready` (`database: connected 0.82ms`, `redis: connected`); Frontend HTTP `200`.
- **OpenAPI Routes Verified:**
  - `/api/v1/finance/{business_id}/invoices`: `['get', 'post']`
  - `/api/v1/finance/{business_id}/invoices/{invoice_id}`: `['get', 'patch']`
  - `/api/v1/finance/{business_id}/invoices/{invoice_id}/cancel`: `['post']`
  - `/api/v1/finance/{business_id}/invoices/{invoice_id}/reverse`: `['post']`
  - `/api/v1/finance/{business_id}/invoices/{invoice_id}/issue`: `['post']`
  - `/api/v1/finance/{business_id}/invoice-payments/allocate-draft`: `['post']`
  - `/api/v1/finance/{business_id}/customers/{customer_id}/statement`: `['get']`

---

## 3. WP-15 Functional Acceptance, Maker/Checker & Tenant Isolation

Tested against `68cda3df-76e8-4f09-b7d2-d35a71543b1b` using synthetic draft invoice `WP15-DEP-526520` (`93bb0db5-ac23-490d-979f-458c638c3bf8`) with **zero financial postings**:

- **UI (`/finance?tab=invoices`):** `invoice-workspace` loaded cleanly in both Maker and Viewer sessions (`0` UI console errors, `0` HTTP `5xx`).
- **Draft Create, Detail & Edit:** Created `WP15-DEP-526520` (`105.0000 AED`), fetched detail (`200`), updated `DRAFT` via `PATCH` (`200`, recalculated to `315.0000 AED`).
- **Search, Filter, Sort & Pagination:** `GET /invoices?search=WP15-DEP-526520&status=DRAFT&sort_by=total_amount&sort_dir=desc&offset=0&limit=10` returned `200` (`count=1`).
- **Draft Cancellation:** `POST .../cancel` transitioned `WP15-DEP-526520` to `VOIDED` (`200`, zero GL impact).
- **Authorization & Validation (No Posting):**
  - Maker self-issue (`POST .../issue`) -> **`403`**
  - Checker reverse on `DRAFT` (`POST .../reverse`) -> **`400`** (no GL reversal created)
  - Payment `allocate-draft` over-allocation validation -> **`400`** (Viewer -> **`403`**)
  - Viewer mutations (`create`, `edit`, `cancel`, `reverse`, `issue`) -> all **`403`**
  - Cross-tenant detail (`78ad619c-2602-4793-8cdb-d9ce20263004`) -> **`403`**
  - Customer statement (`GET /customers/5615/statement`) -> **`200`**

---

## 4. Financial & Operational Invariants (Before & After)

- `INV-SO-QT-MC-003` (`f7f5be4e-c516-4400-b7dc-8fa7d86a7549`): **`DRAFT`**, **`10.0000 AED`** (unchanged)
- `finance_journal_entries`: **`0 -> 0`**
- `finance_opening_balance_batches`: **`0 -> 0`**
- Database revision: **`042_commercial_and_purchasing_workflows`** (unchanged)
- Scheduler & external LLM calls: **disabled** (`false`)
