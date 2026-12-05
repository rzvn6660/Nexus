# NEXUS Merchant Demonstration Runbook
**Platform:** NEXUS Unified Retail Intelligence  
**Environment:** Local Synthetic Demonstration (Harbor & Thread Pilot)  
**Release Commit:** `98ccc90acec54d8f056cff3e2c05067b8db7849e`  
**Target Duration:** 25 – 30 Minutes  
**Audience:** Prospective Retail Merchant Leadership (Founder, CMO, Head of E-Commerce, COO)

---

## 1. Executive Summary & Objective

This runbook provides the complete operational blueprint for conducting a live, interactive demonstration of the NEXUS platform to retail merchants. The demonstration leverages the **Harbor & Thread** synthetic pilot environment—a deterministic, 24-month multi-channel luxury apparel boutique dataset (AED 12.15M gross volume, 7,808 orders, 1,200 customers, 180 SKUs across two Dubai retail boutiques and an online storefront).

The demonstration proves four core platform tenets:
1. **Mathematical Honesty & Integrity:** Zero metric hallucination. Single-purchase buyers are categorized as `INSUFFICIENT_HISTORY` rather than fabricated churn risks. Missing cost data yields `UNAVAILABLE` rather than fictitious gross margins.
2. **Human-In-The-Loop (HITL) Guardrails:** NEXUS never auto-executes price reductions, automated customer messaging, or unauthorized couponing. All retention actions require merchant review, approval, and cryptographic audit recording.
3. **Multi-Domain Intelligence:** Deep domain decomposition spanning cohort churn, return anomalies, customer lifetime value, and executive digest delivery.
4. **Zero-Trust Multi-Tenant Architecture:** Strict cryptographic isolation, KMS envelope encryption, immutable audit trails, and zero PII leakage to third-party logs or Sentry.

---

## 2. Demonstration Prerequisites & Environment Architecture

### 2.1 Host Infrastructure Requirements
| Component | Requirement | Role in Demonstration |
| :--- | :--- | :--- |
| **Operating System** | Windows 11 / WSL2 | Host execution environment |
| **Docker Desktop** | Active / Running | Local PostgreSQL (`nexus-postgres`) and Redis (`nexus-redis`) |
| **Python** | 3.12+ (in `backend/.venv`) | FastAPI REST backend, analytical engines, ReportLab PDF generator |
| **Node.js / pnpm** | Node v20+, pnpm 9+ | Vite frontend development server, React 18, TailwindCSS |
| **Mailpit** | Local binary or container | Local zero-cost SMTP mail capture server (`localhost:1025`, web UI `localhost:8025`) |

### 2.2 Network & Port Allocations
| Service | Internal Port | Host Port | Protocol | Purpose / Health Endpoint |
| :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL** | 5432 | 5432 | TCP | Primary database & pgvector store (`localhost:5432/nexus`) |
| **Redis** | 6379 | 6379 | TCP | Asynchronous job broker & cache store (`localhost:6379/0`) |
| **NEXUS Backend** | 8000 | 8000 | HTTP | REST API (`http://localhost:8000/api/health`) |
| **NEXUS Frontend** | 5173 | 5173 | HTTP | Merchant Dashboard (`http://localhost:5173/`) |
| **Mailpit SMTP** | 1025 | 1025 | SMTP | Zero-cost local email delivery dispatch |
| **Mailpit UI** | 8025 | 8025 | HTTP | Local inbox preview for Pulse PDF digests (`http://localhost:8025/`) |

### 2.3 Demonstration Credentials
- **Demonstration URL:** `http://localhost:5173/login`
- **Tenant ID:** `harbor-thread-dubai`
- **Merchant Account:** `daniel.morgan@harbor-thread.local`
- **Password:** `[REDACTED_DEMO_PASSWORD — see .env.local]`
- **Role:** `owner` / `merchant_admin`
- **Currency:** AED (United Arab Emirates Dirham), 5.0% UAE VAT

---

## 3. Pre-Flight Preparation & Health Verification (5 Minutes Prior)

Execute the following verification sequence prior to welcoming the merchant into the room or video call.

### Step 3.1: Start Local Container Services
Ensure Docker Desktop is running on the host system:
```powershell
# Verify Docker engine status
docker info

# Start containers if stopped (preserves existing volumes and data)
docker start nexus-postgres nexus-redis
```
> [!IMPORTANT]
> Never execute `docker compose down -v` or delete existing volumes. All demo seeds and tenant data are preserved in the persistent Docker volume.

### Step 3.2: Verify Backend Acceptance Test Suite
Execute the deterministic Harbor & Thread synthetic pilot acceptance suite to verify end-to-end data integrity:
```powershell
cmd.exe /c "backend\.venv\Scripts\pytest.exe backend/tests/test_harbor_thread_synthetic_pilot_acceptance.py -v"
```
**Expected Outcome:** 10 passed tests in ~13 seconds:
- `test_01_pilot_tenant_provisioning_and_metadata` -> PASSED
- `test_02_onboarding_consent_and_read_only_preview` -> PASSED
- `test_03_quarantine_and_atomic_rollback_on_malformed_data` -> PASSED
- `test_04_core_domain_model_ingestion` -> PASSED
- `test_05_source_to_database_reconciliation_and_invariants` -> PASSED
- `test_06_customer_churn_intelligence` -> PASSED
- `test_07_retention_intelligence_and_hitl_decisions` -> PASSED
- `test_08_pulse_executive_report_and_pdf` -> PASSED
- `test_09_analyst_studio_eight_domains` -> PASSED
- `test_10_mailpit_dispatch_and_tenant_isolation` -> PASSED

### Step 3.3: Launch Local Mailpit
If using Mailpit for live email capture, launch Mailpit in a separate terminal:
```powershell
mailpit
```
Verify web UI access at `http://localhost:8025`.

### Step 3.4: Launch Backend API Server
In a separate terminal:
```powershell
cd c:\Users\rizvi\nexus\backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
```
Verify health:
```powershell
curl http://localhost:8000/api/health
# Returns: {"status":"healthy","database":"connected","redis":"connected"}
```

### Step 3.5: Launch Frontend Application
In a separate terminal:
```powershell
cd c:\Users\rizvi\nexus\frontend
pnpm run dev
```
Open `http://localhost:5173` in Google Chrome or Microsoft Edge. Verify that the login screen renders cleanly in Dark Theme.

---

## 4. Step-by-Step Demonstration Walkthrough (25 Minutes)

### Part A: Business Overview & Platform Foundations (5 Minutes)
**Route:** `/login` -> `/overview`

1. **Sign In:**
   - Navigate to `http://localhost:5173/login`.
   - Enter `daniel.morgan@harbor-thread.local` and the demonstration password configured in `.env.local`.
   - Explain: *"Notice that authentication is tenant-isolated. Each merchant operates within an encrypted tenant perimeter."*

2. **Executive Overview Dashboard (`/overview`):**
   - **Gross Revenue KPI:** AED 12,150,000 across the trailing 24 months.
   - **Order Volume:** 7,808 reconciled orders with 0 accounting variance.
   - **Active Customer Base:** 1,200 validated luxury apparel patrons.
   - **Catalog Size:** 180 active SKUs.
   - **Channel Breakdown:**
     - Boutique 1: The Dubai Mall (Flagship POS)
     - Boutique 2: Mall of the Emirates (Boutique POS)
     - E-Commerce: Harbor & Thread Online (Shopify Custom Headless)
   - **Core Financial Invariants:**
     - Point to the reconciliation indicator: Every single order satisfies the 4-part financial invariant (`line_total_sum == subtotal`, `tax == 5% UAE VAT`, `total == subtotal + tax - discounts`).
     - Key Merchant Takeaway: *"NEXUS rejects fuzzy math. Ingestion validates balance-sheet level precision before records touch analytical tables."*

---

### Part B: Customer Churn Intelligence & Cadence Honesty (6 Minutes)
**Route:** `/analytics`

1. **Inter-Purchase Interval (IPI) Distribution:**
   - Navigate to Customer Analytics (`/analytics`).
   - Observe the repurchase cadence curve. Luxury retail repurchase cycles average 45–90 days, with seasonal compression during Dubai Shopping Festival (Dec–Jan) and Eid al-Fitr / Eid al-Adha.

2. **The "Mathematical Honesty" Moment (Crucial Selling Point):**
   - Filter customer segments to examine the One-Time Buyer cohort.
   - Show the classification badge: `INSUFFICIENT_HISTORY`.
   - Presenter Explanation:
     > *"Most retail CRM tools claim to predict churn on a customer who bought once 60 days ago. That is statistical fiction. If a shopper has only purchased once, there is no mathematical baseline for their cadence. NEXUS refuses to invent artificial churn scores. We explicitly classify single-order customers as 'Insufficient History' until repeat behaviour establishes a true cadence baseline."*
   - Show the Repeat Buyer Cohort:
     - Multi-order customers (2+ orders) exhibit an empirical mean cadence (\(\mu\)) and variance (\(\sigma\)).
     - Churn risk is triggered when elapsed days since the last purchase exceed \(\mu + 1.5\sigma\), adjusted for UAE retail seasonality.

---

### Part C: Retention Intelligence & Human-In-The-Loop Governance (6 Minutes)
**Route:** `/retention`

1. **At-Risk VIP Cohort:**
   - Navigate to Retention Opportunities (`/retention`).
   - Highlight the High-Value At-Risk table: VIP customers whose repurchase window has lapsed past their individual normal cadence.
   - Point out contextual tags: e.g., *"Prefers Linen Tailoring, Shopping Mall Boutique, High Basket Value (AED 2,400+)"*.

2. **Action Recommendation Cards:**
   - Open a customer recommendation card (e.g., *Re-engagement Concierge Preview*).
   - Show suggested action: Personal styling consultation invite, exclusive collection preview, or private boutique booking.

3. **The Governance Gate (Zero Automated Blast Rule):**
   - Point out the **Approve**, **Dismiss**, and **Customize** buttons.
   - Presenter Explanation:
     > *"Notice that NEXUS will never automatically blast discounts, send unsolicited emails, or erode your luxury brand equity. We enforce Human-In-The-Loop (HITL) governance. An AI recommendation remains in draft until a qualified brand manager explicitly approves it."*

4. **Append-Only Decision Audit:**
   - Click **Approve** on one recommendation.
   - Observe the immediate audit ledger entry: Records timestamp, operator ID (`daniel.morgan`), action code, and cryptographic hash of the decision context.
   - Demonstrate the Outcome Attribution card:
     > *"When this customer returns next month, NEXUS attributes the recovery conservatively. We report observed return vs. organic return baselines, without making fraudulent claims that our software generated 100% of the revenue."*

---

### Part D: Analyst Studio & Multi-Domain Autonomous Skills (7 Minutes)
**Route:** `/analyst-studio`

1. **The 8 Analytical Domains:**
   - Navigate to Analyst Studio (`/analyst-studio`).
   - Review the domain selector:
     1. Revenue & Sales Velocity
     2. Customer LTV & Cohort Retention
     3. Catalog & Product Merchandising
     4. Channel & Store Performance
     5. Marketing & Acquisition Efficiency
     6. Return Anomaly & Refund Analysis
     7. Inventory & Restock Velocity
     8. Executive Profitability & Contribution Margin

2. **Execute an Autonomous Analysis Run:**
   - Select the query: *"Decompose Q3 Revenue Variance and Catalog Velocity by Store Channel"*.
   - Run the analytical execution.
   - Observe multi-skill execution: Shows data retrieval, statistical breakdown, trend identification, and synthesized executive narrative.

3. **Evidence Attribution & Missing Cost Disclosure:**
   - Inspect the generated revenue decomposition card.
   - Show the Evidence Attribution drawer: Every chart and number cites exact database line items and transaction IDs.
   - Highlight the Gross Margin badge: Shows `cost_classification="UNAVAILABLE"`.
   - Presenter Explanation:
     > *"If you have not ingested wholesale COGS data from your ERP, NEXUS will never hallucinate a 60% gross margin out of thin air. It marks margin as 'UNAVAILABLE' and guides you to provide cost data. You can always trust that a number in NEXUS represents genuine accounting data, not generative fiction."*

---

### Part E: Executive Pulse Digests & Local Dispatch (5 Minutes)
**Route:** `/pulse` -> Local Mailpit (`http://localhost:8025`)

1. **Pulse Executive Summary (`/pulse`):**
   - Navigate to Executive Pulse (`/pulse`).
   - Review weekly automated executive digest: Weekly sales performance, top category shifts, retention alerts, and inventory risks.
   - Review the dark theme layout designed specifically for retail executives on mobile and desktop.

2. **Pixel-Perfect PDF Generation:**
   - Click **Generate Executive Report (PDF)**.
   - Download and open the generated ReportLab PDF.
   - Demonstrate visual fidelity: Dark theme palette matching the web application (`#0b0f19` canvas, `#1e293b` card cards, `#38bdf8` accent branding, vectorized typography, zero image distortion).
   - Highlight table integrity: Complete transaction summaries, financial invariants, and executive sign-off footer.

3. **Zero-Cost Email Delivery via Mailpit:**
   - Click **Dispatch to Leadership Distribution List**.
   - Switch to browser tab `http://localhost:8025` (Mailpit).
   - Show the received message in Daniel Morgan's inbox:
     - Subject: `[NEXUS Pulse] Harbor & Thread Executive Performance Report`
     - Attached Report: Complete `Harbor_Thread_Pulse_Weekly.pdf`.
     - Message Body: Clean HTML summary with direct deep-links to `/overview` and `/retention`.
   - Presenter Explanation:
     > *"This demonstrates fully functional automated executive distribution. In a production pilot, this connects to your corporate SMTP or SendGrid. In this rehearsal, it runs completely on-premises at zero marginal cost."*

---

## 5. Demonstration Recovery & Troubleshooting Playbook

| Symptom | Root Cause | Immediate Remediation |
| :--- | :--- | :--- |
| **Backend returns 500 or Connection Refused** | PostgreSQL container is stopped or sleeping | Run `docker start nexus-postgres` in PowerShell; wait 3 seconds; verify with `curl http://localhost:8000/api/health`. |
| **Frontend shows "Network Error" on login** | Backend Uvicorn process terminated | Restart backend: `cd backend; .\.venv\Scripts\uvicorn.exe app.main:app --port 8000`. |
| **Vite port collision (`port 5173 in use`)** | Ghost Node process from previous session | Run `Get-Process node | Stop-Process` in PowerShell; restart `pnpm run dev`. |
| **PDF download button shows spinning loader** | ReportLab missing Cairo/font library or cache lock | Backend regenerates dynamically. Check backend console logs. Fallback pre-generated PDF exists at `backend/app/reports/output/`. |
| **Mailpit inbox empty after dispatch** | Mailpit process not running on port 1025 | Launch `mailpit` in a separate terminal. Verify `Test-NetConnection -Port 1025 -ComputerName localhost`. |

---

## 6. Demonstration Close & Transition to Pilot Agreement

1. **Confirm Merchant Goals:**
   - Did the cadence-based retention model resonate with your customer repeat cycle?
   - Do you agree that human approval (HITL) protects your brand from automated discounting errors?
   - Would having verified accounting reconciliation prevent reporting discrepancies between Shopify and your finance team?
2. **Next Steps:**
   - Hand the merchant the **NEXUS Merchant Data & Security Disclosure** document.
   - Review the **NEXUS Merchant FAQ** regarding read-only API connectors.
   - Schedule the **Phase 1 Read-Only Synthetic Preview** (2 weeks, zero risk, zero write-access).

