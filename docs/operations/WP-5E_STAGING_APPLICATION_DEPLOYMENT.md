# NEXUS WP-5E — Staging Application Deployment Report

**Date:** 2026-12-14  
**Environment:** `nexus-staging` only  
**Deployed Commit:** `c04b04d8f4cb647335e43087b4433a70a5b7df4f` (`c04b04d` on `main`)  
**Alembic Revision:** `042_commercial_and_purchasing_workflows` (`nexus_staging_db`)  
**Verdict:** **PASS**

---

## 1. Deployment Scope & Execution

Only `nexus_backend_staging` and `nexus_frontend_staging` were rebuilt and recreated from commit `c04b04d`:

- Build: `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml build backend frontend`
- Deploy: `docker compose --env-file infra/staging/staging.env -f infra/staging/docker-compose.staging.yml up -d --no-deps backend frontend`
- `nexus_postgres_staging`, `nexus_redis_staging`, `nexus_scheduler_staging`, and `nexus_mailpit_local` were NOT recreated; database and Redis volumes remained intact.
- No database migrations, synthetic data seeding, or production changes were performed.

---

## 2. Image IDs & Container Health

| Service | Container | Image ID / Config SHA256 | Status | Ports |
| :--- | :--- | :--- | :--- | :--- |
| `backend` | `nexus_backend_staging` | `sha256:55285a37b8e1bc2ae51312679d570854adc777b1405704a69b30d69148b6c0ca` | `healthy` | `127.0.0.1:8001->8000/tcp` |
| `frontend` | `nexus_frontend_staging` | `sha256:5108cf12a0490d71ac3e38d6bc82d8a0ea82d308dc480df4e669cb4d2d0cd354` | `healthy` | `127.0.0.1:3001->3000/tcp` |
| `scheduler` | `nexus_scheduler_staging` | Unchanged (up 37m) | `healthy` | `8000/tcp` |
| `postgres` | `nexus_postgres_staging` | Unchanged (up 37m) | `healthy` | `127.0.0.1:5433->5432/tcp` |
| `redis` | `nexus_redis_staging` | Unchanged (up 37m) | `healthy` | `127.0.0.1:6380->6379/tcp` |
| `mailpit` | `nexus_mailpit_local` | Unchanged (up 37m) | `healthy` | `127.0.0.1:1025,8025` |

---

## 3. Runtime Safety & Health Verification

- **Backend Readiness (`GET http://127.0.0.1:8001/api/v1/health/ready`):** `{"status":"ready","service":"nexus","database":{"status":"connected","latency_ms":1.12},"redis":{"status":"connected","shared_state_available":true,"mode":"redis","required":false}}`
- **Frontend (`GET http://127.0.0.1:3001`):** HTTP `200`
- **Database Identity & Revision:** `nexus_staging_db|042_commercial_and_purchasing_workflows`
- **`nexus_backend_staging` safety flags:**
  - `CONTINUOUS_SCHEDULER_ENABLED`: `None` (unset)
  - `CONTINUOUS_SCHEDULER_AUTOSTART`: `'false'`
  - `LLM_ALLOW_EXTERNAL_CALLS`: `'false'`
- **`nexus_scheduler_staging` safety flags:**
  - `CONTINUOUS_SCHEDULER_ENABLED`: `'false'`
  - `CONTINUOUS_SCHEDULER_AUTOSTART`: `'false'`
  - `LLM_ALLOW_EXTERNAL_CALLS`: `'false'`

---

## 4. Live OpenAPI Route Verification

Inspected `http://127.0.0.1:8001/openapi.json` (**291** total paths):

- **Commercial & Purchasing (`/api/v1/commercial/*`, 13 paths):**
  - `/api/v1/commercial/{business_id}/quotations`
  - `/api/v1/commercial/{business_id}/quotations/{quotation_id}/approve`
  - `/api/v1/commercial/{business_id}/quotations/{quotation_id}/accept`
  - `/api/v1/commercial/{business_id}/quotations/{quotation_id}/convert-to-sales-order`
  - `/api/v1/commercial/{business_id}/sales-orders`
  - `/api/v1/commercial/{business_id}/sales-orders/{sales_order_id}/approve`
  - `/api/v1/commercial/{business_id}/sales-orders/{sales_order_id}/convert-to-invoice`
  - `/api/v1/commercial/{business_id}/purchase-orders`
  - `/api/v1/commercial/{business_id}/purchase-orders/{purchase_order_id}/approve`
  - `/api/v1/commercial/{business_id}/goods-receipts`
  - `/api/v1/commercial/{business_id}/purchase-orders/{purchase_order_id}/goods-receipts`
  - `/api/v1/commercial/{business_id}/purchase-orders/{purchase_order_id}/convert-to-bill`
  - `/api/v1/commercial/{business_id}/three-way-match`
- **Customer & Product CRUD:**
  - `/api/v1/finance/{business_id}/customers` (`GET`, `POST`)
  - `/api/v1/finance/{business_id}/customers/{customer_id}` (`GET`, `PATCH`)
  - `/api/v1/finance/{business_id}/products` (`GET`, `POST`)
  - `/api/v1/finance/{business_id}/products/{product_id}` (`GET`, `PATCH`)
- **Payment Queues & Allocation (11 paths):**
  - `/api/v1/finance/{business_id}/invoice-payments` (`GET`), `allocate-draft` (`POST`), `{payment_id}/submit`, `verify`, `reject` (`POST`)
  - `/api/v1/finance/{business_id}/bill-payments` (`GET`), `allocate-draft` (`POST`), `{payment_id}` (`PATCH`), `{payment_id}/submit`, `authorize`, `reject` (`POST`)

---

## 5. Readiness for WP-5D

Staging is running commit `c04b04d` with migration `042_commercial_and_purchasing_workflows` applied and all safety controls preserved. WP-5D staging acceptance testing is unblocked.
