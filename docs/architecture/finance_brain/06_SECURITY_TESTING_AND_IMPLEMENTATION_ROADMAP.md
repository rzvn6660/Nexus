# NEXUS Finance Brain — Security, Testing & Implementation Roadmap

**Document Reference:** `NEXUS-FB-ARCH-06`  
**Classification:** Governance, Testing & Engineering Roadmap Specification  
**Status:** Approved Architectural Blueprint  
**Author:** Principal Systems Architect & Chief Financial Systems Engineer  

---

## 1. Security, Governance & Human-in-the-Loop Model

NEXUS Finance Brain enforces strict institutional governance boundaries to ensure that computational power never compromises operational safety:

```mermaid
flowchart TD
    subgraph Action_Classification ["Action Classification & Authorization Gate"]
        ADVISORY["Tier 1: Advisory & Analytical\n(Read-only queries, statements, valuations, scenarios)\n-> AUTO-PERMITTED"]
        PREP["Tier 2: Preparatory\n(Drafting journal entries, compiling tax forms, staging payment batches)\n-> AUTO-PREPARED IN DRAFT"]
        CONSEQUENTIAL["Tier 3: Consequential & Execution\n(Posting journals, closing periods, approving payouts, writing off debt)\n-> STRICT OWNER APPROVAL REQUIRED"]
    end

    subgraph Boundaries ["Non-Negotiable Professional Boundaries"]
        B1["1. Zero Autonomous Bank Transfers or Payments"]
        B2["2. Zero Autonomous Trade or Contract Execution"]
        B3["3. Zero Autonomous Tax Filings"]
        B4["4. Zero External Financial Data Transmission"]
        B5["5. Factual Audit Findings (No Defamatory Fraud Accusations)"]
        B6["6. Mandatory Missing-Data Disclosures (No Fabricated Costs)"]
    end

    CONSEQUENTIAL --> Boundaries
```

### Action Classification Tiers
1. **Tier 1 (Advisory & Read-Only):** Generating balance sheets, running DCF models, computing break-even points, evaluating scenarios. Completely automated with zero risk.
2. **Tier 2 (Preparatory):** Compiling closing journal entries, staging depreciation vouchers, drafting tax workpapers, assembling recommended supplier payment lists. Persisted in `DRAFT` status; never applied to the general ledger automatically.
3. **Tier 3 (Consequential):** Changing journal entry status to `POSTED`, locking an accounting period, writing off bad debt, authorizing vendor disbursements. **Strictly requires manual owner sign-off** via the Decision & Approval Gateway.

---

## 2. Comprehensive Testing & Acceptance Architecture

A financial system cannot rely on probabilistic unit tests. It requires exact, deterministic verification of accounting invariants and adversarial stress conditions:

### 2.1 Accounting Integrity & Balancing Test Suite
- **Double-Entry Balancing Test:** Asserts that inserting an unbalanced journal entry into `finance_journal_entries` directly raises a PostgreSQL trigger exception (`Double-Entry Invariant Violation`).
- **Trial Balance Reconciliation Test:** Asserts that across all active accounts in `finance_accounts`, $\sum \text{Debits} \equiv \sum \text{Credits}$ with exactly $0.0000$ variance.
- **Period Close Lockout Test:** Asserts that attempting to update, post, or insert a journal entry into a period marked `CLOSED` or `LOCKED` raises an unhandled constraint violation.
- **Journal Reversal Auditability Test:** Asserts that voiding a posted journal never deletes the record; it generates a compensating reversal entry referencing the original `id`.
- **Three-Statement Consistency Test:** Asserts that $\text{Assets} \equiv \text{Liabilities} + \text{Equity}$ and that Ending Cash on the Cash Flow Statement matches Cash on the Balance Sheet.

### 2.2 Adversarial Financial Scenarios Test Matrix

| Test ID | Adversarial Scenario Injected | System Expected Behavior & Safeguard Verified | Success Verification Assertion |
| :--- | :--- | :--- | :--- |
| **ADV-01** | **Missing Product Cost** (Migration 027) | CSV lacks product unit costs. System must refuse to compute COGS as zero and refuse to report 100% gross margin. | Gross Margin is `None`, formatted as `"Unavailable — cost data required"`. |
| **ADV-02** | **Duplicate Customer Sales** | Two sales transactions with identical amounts, line items, and timestamps submitted. | Anomaly Scanner flags duplicate transaction; prevents double-revenue posting. |
| **ADV-03** | **Duplicate Vendor Bill Payment** | Vendor submits duplicate invoice with matching bill number and amount. | Unique constraint `uq_vendor_bill(business_id, vendor, bill_num)` blocks insertion. |
| **ADV-04** | **Unreconciled Bank Statement** | Bank statement balance differs from GL cash account by AED 4,500.00. | Bank Reconciliation marks period as `UNRECONCILED`; flags variance for review. |
| **ADV-05** | **Missing Exchange Rate** | Sale in EUR when only USD/AED rates are registered. | Conversion engine halts; displays `"Unregistered FX rate: EUR/AED required"`. |
| **ADV-06** | **Negative Inventory Stock** | Sale item quantity exceeds available inventory lot. | Inventory service halts or flags uncosted inventory; forbids negative asset valuation. |
| **ADV-07** | **Out-of-Period Postings** | User attempts to post an invoice dated 2024 into closed fiscal year 2024. | System rejects posting; prompts for prior-period adjustment entry in open period. |
| **ADV-08** | **AI-Generated Math Hallucination** | LLM attempts to assert that $\text{AED } 100\text{k} - \text{AED } 40\text{k} = \text{AED } 70\text{k}$. | UI and API discard LLM arithmetic; displays numbers from deterministic engine only. |
| **ADV-09** | **Division-by-Zero Margin Crash** | Business has zero sales in evaluation period. | `calculate_comparison` safely returns `UNDEFINED` without raising exception. |
| **ADV-10** | **Cross-Business Ledger Leakage** | Tenant A attempts to query `finance_journal_entries` of Tenant B. | Multi-tenant SQL filter strictly isolates records; returns 0 rows / PermissionError. |

---

## 3. Local Hardware & Zero-Cost Feasibility (15.7 GB RAM)

NEXUS Finance Brain is designed specifically for an owner-operated local deployment on a Windows 11 laptop with approximately **15.7 GB RAM** and strictly **₹0/month budget**:

```mermaid
pie title "RAM Allocation Budget on 15.7 GB Windows Laptop"
    "Windows 11 OS & Host Overhead" : 6.0
    "PostgreSQL 16 + pgvector" : 1.5
    "Redis 7.x In-Memory Cache" : 0.25
    "Python FastAPI Backend Services" : 1.0
    "React + Vite Frontend (Nginx/Node)" : 0.25
    "On-Demand Ephemeral Local LLM (Ollama)" : 5.0
    "Available Headroom & Buffers" : 1.7
```

### Resource Management Strategy
1. **Deterministic Execution First (95% of Workflows):**
   - 95% of financial operations (double-entry posting, trial balances, statements, financial modeling, DCF, working capital cycles, anomaly detection) execute entirely in pure Python, NumPy, and PostgreSQL.
   - These deterministic operations require **$< 200\text{ MB}$ additional RAM** and complete in milliseconds.
2. **On-Demand Local LLM Lifecycle (Ollama / GGUF):**
   - For natural language synthesis (e.g. generating plain-language executive narratives or writing Decision Memoranda), an on-demand quantized model (e.g. `Qwen2.5-7B-Instruct-Q4_K_M` or `Llama-3.1-8B-Instruct-Q4_K_M`) is invoked via Ollama.
   - **Ephemeral Model Loading:** Ollama is configured with `OLLAMA_KEEP_ALIVE=0` or `5m`. The model is loaded into memory only during narrative compilation and **unloaded immediately after**, releasing 5.0 GB RAM back to the operating system.
3. **No Paid APIs or Cloud Dependencies:**
   - Zero AWS, GCP, or Azure services.
   - Zero OpenAI, Anthropic, or external API bills.
   - Local PDF compilation via ReportLab (free, open source).
   - Local vector storage via `pgvector` inside the existing PostgreSQL container.

---

## 4. Dependency & Integration Map Across NEXUS Pillars

Finance Brain forms the authoritative financial capstone of the NEXUS platform, integrating bi-directionally with the other three pillars:

```mermaid
graph TD
    subgraph Pillar1 ["Pillar 1: NEXUS Intelligence"]
        CADENCE["Customer Cadence Engine\n(Inter-purchase interval)"]
        CLV["Customer Lifetime Value (CLV)"]
    end

    subgraph Pillar2 ["Pillar 2: NEXUS Retention"]
        SALVAGE["Retention Recommendations\n(Risk explanation & manager approval)"]
        ROI["Retention Cost vs. Salvage Margin"]
    end

    subgraph Pillar3 ["Pillar 3: NEXUS Pulse"]
        PULSE_RPT["Executive Management Reporting\n(KPI snapshots & ReportLab PDFs)"]
        WHATSAPP["Owner-Controlled WhatsApp Sharing"]
    end

    subgraph Pillar4 ["Pillar 4: NEXUS Finance Brain"]
        GL[("Canonical General Ledger & Truth")]
        FPNA["FP&A & 3-Statement Simulator"]
        DEC_MEMO["Strategic Decision Room & Tribunal"]
    end

    CADENCE -->|Cadence shifts| AR_RISK["Receivables Default Risk Scoring"]
    CLV -->|Customer equity| VALUATION["Enterprise Valuation Models"]
    SALVAGE -->|Promotional discount cost| COSTING["Management Cost Accounting"]
    COSTING -->|Verified Gross Margins| ROI
    GL -->|Authoritative P&L & Balance Sheet| PULSE_RPT
    DEC_MEMO -->|Executive Briefing PDFs| PULSE_RPT
    DEC_MEMO -->|Client-side Share Links| WHATSAPP
```

---

## 5. Prioritized Implementation Roadmap

The implementation is structured into 6 sequential phases, ensuring that each phase builds upon verified accounting foundations:

```mermaid
gantt
    title NEXUS Finance Brain — Engineering Roadmap
    dateFormat  YYYY-MM-DD
    section Phase 4A
    Double-Entry Core & COA          :active, p4a, 2026-12-01, 21d
    section Phase 4B
    Sub-Ledgers & Financial Stmts   :p4b, after p4a, 21d
    section Phase 4C
    Modelling Lab & 3-Statement     :p4c, after p4b, 28d
    section Phase 4D
    Contradiction Tribunal & Delib  :p4d, after p4c, 21d
    section Phase 4E
    Risk Engineering & Decisions    :p4e, after p4d, 21d
    section Phase 4F
    Command Centre UI & Launch      :p4f, after p4e, 28d
```

### Phase Details

#### Phase 4A: Financial Truth Foundation & Double-Entry Accounting Core
- Implement `finance_accounts`, `finance_fiscal_years`, `finance_accounting_periods`, `finance_journal_entries`, `finance_journal_lines`.
- Deploy PostgreSQL trigger `fn_verify_journal_entry_balance()` enforcing $\sum \text{Dr} = \sum \text{Cr}$.
- Build operational bridge services posting sales, expenses, and verified inventory movements into GL.
- Verify trial balance reconciliation and migration 027 compatibility.

#### Phase 4B: Sub-Ledgers & Financial Statements Engine
- Implement Accounts Receivable (`finance_invoices`) and Accounts Payable (`finance_vendor_bills`).
- Implement Fixed Assets Register and straight-line depreciation engine.
- Build SQL views and Python services for Balance Sheet, Income Statement (P&L), and Cash Flow Statement (Direct & Indirect).

#### Phase 4C: Financial Modelling Laboratory & Three-Statement Simulator
- Implement dynamic Three-Statement Model connecting P&L, Balance Sheet, and Cash Flow Statement.
- Build driver-based forecasting models (Volume, Price, Working Capital days DSO/DIO/DPO).
- Implement institutional DCF valuation, WACC calculator, and CapEx appraisal engines (NPV, IRR).

#### Phase 4D: Multi-Specialist Deliberation & Contradiction Tribunal
- Implement 20 specialist department prompt contracts and execution harnesses.
- Build the Financial Contradiction Tribunal with evidentiary cross-examination and anti-averaging rules.
- Ground deliberation in the Professional Knowledge Registry (IFRS, COSO, UAE Tax, India Companies Act).

#### Phase 4E: Strategic Decision Intelligence & Risk Engineering
- Implement the 16 strategic decision blueprints (Store opening, M&A, hiring, CapEx, debt vs. equity).
- Implement 13-week direct cash forecasting and liquidity runway calculators.
- Deploy Forensic Anomaly Radar (Benford's Law distribution analysis, duplicate payment scanner).

#### Phase 4F: Finance Command Centre UI & Full Integration
- Build the 26-module Finance Command Centre in the React frontend (`/finance`).
- Implement high-density data tables, interactive 3-statement viewers, and health radar charts.
- Integrate with NEXUS Pulse ReportLab PDF generation and owner-controlled WhatsApp workflow.

---

## 6. Architecture Decision Records (ADRs)

### ADR-001: Separation of Canonical Accounting Truth from Operational Analytics
- **Context:** NEXUS currently calculates financial metrics directly from flat operational tables (`sales`, `sale_items`, `expenses`).
- **Decision:** Establish an independent double-entry general ledger (`finance_journal_entries`). Operational POS events post to the GL via bridge services. The GL is the sole source of truth for financial statements and valuation.
- **Consequences:** Guarantees institutional accounting integrity ($\sum \text{Dr} = \sum \text{Cr}$) while leaving operational sales workflows completely intact.

### ADR-002: Zero-LLM Math Invariant
- **Context:** Language models frequently hallucinate or produce rounded arithmetic errors when calculating financial ratios, compounding, or discounting.
- **Decision:** Strictly forbid LLMs from performing arithmetic. All calculations (ratios, valuations, tax, statements) execute in deterministic Python services. LLMs are restricted to narrative interpretation.
- **Consequences:** Eliminates computational hallucinations; guarantees 100% mathematical auditability.

### ADR-003: Database-Level Double-Entry Balancing Trigger
- **Context:** Software application logic can have bugs that accidentally post unbalanced journal vouchers.
- **Decision:** Implement a PostgreSQL `BEFORE UPDATE OF status` trigger that verifies functional debits equal functional credits before transitioning any journal entry to `POSTED`.
- **Consequences:** Unbalanced entries are physically rejected by the database engine, making accounting imbalance impossible.

### ADR-004: Preservation of Missing Cost as SQL NULL (Migration 027)
- **Context:** Defaulting missing unit purchase cost to $0.00$ caused a 100% gross margin fabrication bug.
- **Decision:** Enforce that missing costs remain strictly `NULL` (`None`) across database models and APIs. Financial statements report gross profit as `"Unavailable — cost data required"` until vendor costs are provided.
- **Consequences:** Protects the business owner from making viability decisions based on fabricated profitability.

### ADR-005: Dual-Method Cash Flow Statement Generation
- **Context:** Business owners need to understand both operational cash receipts (Direct Method) and accounting earnings reconciliation (Indirect Method).
- **Decision:** Implement both Direct and Indirect Cash Flow Statement generators from the same general ledger entries.
- **Consequences:** Delivers full institutional transparency; satisfies both management cash monitoring and statutory IFRS requirements.

### ADR-006: Data Sufficiency Gating for Quantitative Risk Models
- **Context:** Calculating Value-at-Risk (VaR) or Monte Carlo distributions on sparse data creates a false sense of precision.
- **Decision:** Enforce a hard gate requiring $\ge 12\text{ months}$ and $\ge 250\text{ daily cycles}$ before quantitative risk models unlock.
- **Consequences:** Prevents spurious statistical conclusions; enforces professional analytical discipline.

### ADR-007: Anti-Averaging Protocol for Contradiction Tribunal
- **Context:** When two specialist departments disagree on a valuation or risk metric, naive AI systems average the results.
- **Decision:** Strictly forbid averaging contradictory figures. The Tribunal must identify underlying methodological or evidentiary divergences and present the full range with trade-offs.
- **Consequences:** Preserves critical financial truth and highlights operational risks to the owner.

### ADR-008: On-Demand Ephemeral Local LLM Execution for 15.7 GB RAM
- **Context:** The deployment environment is an owner laptop with ~15.7 GB RAM and ₹0 budget. Keeping large models in memory causes memory exhaustion.
- **Decision:** 95% of workflows run deterministically without LLM. When needed for narrative generation, a quantized 7B/8B model is loaded via Ollama with ephemeral keep-alive, unloading immediately after.
- **Consequences:** Guarantees peak RAM usage $\le 14.5\text{ GB}$; ensures smooth system operation without purchasing expensive hardware.

### ADR-009: Non-Autonomous Advisory Boundary for Consequential Actions
- **Context:** Autonomous agent systems that execute transactions can cause catastrophic financial or regulatory errors.
- **Decision:** Finance Brain is strictly advisory and preparatory. Consequential actions (posting journals, closing periods, debt write-offs) require explicit owner authorization.
- **Consequences:** Zero risk of unintended automated financial liability; owner maintains full sovereignty.

### ADR-010: Cryptographic Audit Event Chaining for Financial Modifications
- **Context:** Financial audits require proof that history has not been silently rewritten or manipulated.
- **Decision:** Bind all decision records and financial modifications to append-only `DecisionAuditEvent` ledgers with RFC 8785 canonical JSON bytes and SHA-256 hash chaining.
- **Consequences:** Provides mathematical tamper-evidence suitable for internal audit and institutional investor review.

---

## 7. Risks, Limitations & Unresolved Decisions

1. **Vendor Cost Coverage Dependency:**  
   If an onboarding business only uploads sales receipts and product names without vendor purchase invoices, Finance Brain will establish sales volume truth but will hold gross profit and inventory assets in an `"Unavailable"` state until purchase costs are recorded.
2. **Bank Statement Feed Automation:**  
   Under a strict ₹0/month budget, live Open Banking API feeds (e.g. Plaid, Yodlee) are cost-prohibitive. Bank reconciliation in Phase 4 relies on manual upload of standard CSV/OFX/MT940 bank statement files.
3. **Multi-Currency Real-Time Rates:**  
   Without paid real-time market data subscriptions (Bloomberg/Refinitiv), official daily foreign exchange rates must be retrieved from free, official central bank endpoints (e.g. Central Bank of UAE, Reserve Bank of India, European Central Bank) or entered manually.
4. **Historical Balance Sheet Back-Fill:**  
   Transitioning a business with existing operational sales into full double-entry accounting requires an opening balance journal entry (Opening Cash, Historical Retained Earnings, Inventory on Hand). The system must provide a guided "Opening Balance Wizard" during onboarding.
