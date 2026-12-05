# NEXUS Finance Brain — System Architecture & Deliberation Orchestration

**Document Reference:** `NEXUS-FB-ARCH-03`  
**Classification:** System Architecture & AI Orchestration Specification  
**Status:** Approved Architectural Blueprint  
**Author:** Advanced Financial Intelligence Architect & Principal Software Engineer  

---

## 1. End-to-End System Architecture

NEXUS Finance Brain is architected around a strict four-layer tier where **deterministic accounting computation forms the bedrock, and AI reasoning operates purely as an analytical and interpretative lens over verified financial facts**:

```mermaid
flowchart TB
    subgraph Layer4 ["Layer 4: Owner Experience & Decision Gateway"]
        FCC["Finance Command Centre (React SPA)"]
        DEC_GATE["Owner Approval Gateway (Human-in-the-Loop)"]
        PDF_OUT["ReportLab Financial Statement & Memo Generator"]
        WA_OUT["Owner-Controlled WhatsApp / Client-Side Sharing"]
    end

    subgraph Layer3 ["Layer 3: Multi-Specialist Deliberation & Contradiction Tribunal"]
        ORCH["Central Financial Reasoning Orchestrator"]
        ROUTER["Specialist Router & Intent Classifier"]
        SPEC_POOL["20 Specialist Department Engines\n(CA, CMA, CFA, CFO, Quant, Tax, Audit, Treasury)"]
        TRIBUNAL{"Financial Contradiction Tribunal\n(Evidence Challenge & Synthesis)"}
        KNOWLEDGE[("Professional Knowledge Registry\n(IFRS, COSO, UAE Tax, India Companies Act)")]
    end

    subgraph Layer2 ["Layer 2: Deterministic Calculation & Financial Modelling Services"]
        GL_CALC["Double-Entry Ledger & Trial Balance Engine"]
        STMT_GEN["3-Statement Model Engine (P&L, Balance Sheet, Cash Flow)"]
        COST_ENG["Cost Accounting & CVP Engine (Break-Even, Margins)"]
        VAL_ENG["Corporate Valuation Engine (DCF, Multiples, CapEx)"]
        RISK_ENG["Risk & Stress Testing Engine (Monte Carlo, VaR, CCC)"]
        ANOMALY["Forensic Anomaly Scanner (Benford's Law, Duplicates)"]
    end

    subgraph Layer1 ["Layer 1: Canonical Financial Truth Foundation"]
        PG[("PostgreSQL 16 (nexus_postgres_local)\n- Double-Entry General Ledger (finance_journal_entries)\n- Sub-Ledgers (Invoices, Bills, Fixed Assets, Bank Rec)\n- Balance Balancing Trigger Functions\n- Multi-Tenant Business Isolation")]
        AUDIT_LEDGER[("Append-Only Cryptographic Audit Ledger\n- RFC 8785 Canonical JSON Hash Chaining\n- Decision Records & Audit Events")]
    end

    FCC --> DEC_GATE
    DEC_GATE --> ORCH
    ORCH --> ROUTER --> SPEC_POOL
    SPEC_POOL --> GL_CALC & STMT_GEN & COST_ENG & VAL_ENG & RISK_ENG & ANOMALY
    GL_CALC & STMT_GEN & COST_ENG & VAL_ENG & RISK_ENG & ANOMALY --> PG
    SPEC_POOL --> TRIBUNAL
    KNOWLEDGE --> TRIBUNAL
    TRIBUNAL --> ORCH
    ORCH --> AUDIT_LEDGER
    ORCH --> PDF_OUT & WA_OUT
    PDF_OUT & WA_OUT --> FCC
```

---

## 2. The Four-Tier Architectural Stack

### Tier 1: Canonical Financial Truth Foundation
- **Role:** Pure ACID transactional storage. Enforces the double-entry balancing invariant ($\sum \text{Dr} = \sum \text{Cr}$) at the database engine level via PostgreSQL constraints and PL/pgSQL triggers.
- **Components:** `finance_accounts`, `finance_journal_entries`, `finance_journal_lines`, `finance_accounting_periods`, sub-ledgers for AR, AP, Cash, and Fixed Assets.
- **Audit Immutability:** Uses pre-existing `DecisionAuditEvent` architecture with RFC 8785 canonical JSON bytes and SHA-256 hash chaining (`prev_event_hash` $\to$ `event_hash`).

### Tier 2: Deterministic Calculation & Financial Modelling Services
- **Role:** 100% of arithmetic, financial ratio calculations, DCF valuations, depreciation amortization, and tax provisions run in deterministic Python/NumPy/SciPy code.
- **Zero-LLM Math Invariant:** Large Language Models are strictly prohibited from performing addition, subtraction, multiplication, compounding, discounting, or margin division. All numbers presented in the system originate from verified calculation services.

### Tier 3: Multi-Specialist Deliberation & Contradiction Tribunal
- **Role:** Orchestrates the 20 specialist offices. Gathers facts, detects conflicting interpretations, conducts formal evidentiary hearings, challenges unsupported assumptions, and produces a defensible synthesis.
- **Knowledge Registry:** Grounds all deliberation in versioned primary standards (IFRS Foundation, IMA, CFA Institute, COSO, UAE Corporate Tax Law, Indian Companies Act).

### Tier 4: Owner Experience & Decision Gateway
- **Role:** The high-density Finance Command Centre in the React frontend, ReportLab PDF generators, and client-side sharing interfaces.
- **Zero Autonomous Action Rule:** The system produces recommendations, memos, and pre-filled payment or journal vouchers, but **never executes consequential actions without explicit owner sign-off**.

---

## 3. Financial Reasoning & Orchestration Pipeline

When a financial query, periodic close, or strategic decision is evaluated, the orchestrator executes an 8-stage pipeline:

```mermaid
sequenceDiagram
    autonumber
    actor Owner as Business Owner
    participant Orchestrator as Central Orchestrator
    participant Classifier as Intent & Context Classifier
    participant Ledger as Canonical Ledger (DB)
    participant Calc as Deterministic Services
    participant Specialists as Specialist Offices
    participant Tribunal as Contradiction Tribunal
    participant Gateway as Owner Approval Gateway

    Owner->>Orchestrator: Submit Strategic Query / Trigger Review
    Orchestrator->>Classifier: Parse Intent, Scope, Fiscal Period & Currency
    Classifier-->>Orchestrator: Analysis Context (Period: 2025-Q4, Currency: AED)
    Orchestrator->>Ledger: Query Ledger & Validate Watermark Horizon
    Ledger-->>Orchestrator: Verified Transactional Facts & Trial Balance
    Orchestrator->>Calc: Dispatch Deterministic Metrics & Models
    Calc-->>Orchestrator: Exact Numbers (Revenue, COGS, Cash, Ratios)
    Orchestrator->>Specialists: Route Context & Exact Numbers to Selected Offices
    Note over Specialists: Independent analysis (no peer visibility)
    Specialists-->>Orchestrator: Department Findings & Recommendations
    Orchestrator->>Tribunal: Detect Contradictions & Submit to Tribunal
    Note over Tribunal: Deliberate, Challenge, Reconcile, Synthesize
    Tribunal-->>Orchestrator: Defensible Decision Memo with Evidence Graph
    Orchestrator->>Gateway: Stage Decision Memo (Pending Owner Approval)
    Gateway-->>Owner: Present Findings, Uncertainties & Action Options
```

### Pipeline Execution Details

1. **Question Classification & Intent Parsing:**
   - Detects whether the query relates to: Financial Statement Review, Working Capital & Cash Runway, Capital Investment / CapEx, Pricing Strategy, Debt Refinancing, M&A / Competitor Acquisition, Tax Compliance, or Audit Anomaly.
2. **Context & Boundary Resolution:**
   - Resolves tenant business ID, functional currency (e.g. `AED`), target accounting period (e.g. `2025-M12`), and jurisdiction ruleset (e.g. `UAE_FEDERAL`).
3. **Evidentiary Retrieval & Completeness Gate:**
   - Queries `finance_accounting_periods` and `tenant_ingestion_watermarks`. If unposted journal lines exist or source sync is incomplete, flags the data as `UNRECONCILED` and warns the owner.
4. **Deterministic Calculation Dispatch:**
   - Runs pre-compiled Python services for requested models (e.g. `IntegratedThreeStatementModel`, `WACCCalculator`, `BreakEvenEngine`).
5. **Specialist Routing & Independent Review:**
   - Routes verified numbers to relevant departments (e.g. an equipment purchase routes to Financial Accounting, Management Accounting, Corporate Finance, Tax, and Treasury).
   - Specialists evaluate the decision **independently** without seeing peer responses to prevent algorithmic conformity and groupthink.
6. **Contradiction Detection & Tribunal Hearing:**
   - If specialists disagree (e.g. Treasury warns of a cash crunch while Management Accounting recommends the purchase for gross margin efficiency), the issue is submitted to the Financial Contradiction Tribunal.
7. **Synthesis & Evidence Lineage Construction:**
   - Combines findings into an executive briefing document linking every recommendation to its source journal lines and primary literature.
8. **Owner Approval Staging:**
   - Creates an append-only `DecisionRecord` in state `PENDING`. Waits for owner review.

---

## 4. Financial Contradiction Tribunal Design

In financial management, conflicting recommendations between departments are common and healthy:
- **Treasury** seeks to preserve cash and delay vendor payments.
- **Management Accounting** seeks early payment discounts to reduce COGS.
- **Corporate Finance** advocates leveraging debt to maximize return on equity.
- **Enterprise Risk** warns of covenant breach risks under downside scenarios.

Traditional AI systems fail here by either hallucinating an arbitrary compromise or averaging incompatible figures. The **Financial Contradiction Tribunal** is an architectural innovation designed to conduct structured evidentiary cross-examination:

```mermaid
flowchart TD
    subgraph Tribunal_Process ["Financial Contradiction Tribunal Deliberation Protocol"]
        STAGE1["Stage 1: Discrepancy Framing\nExtract specific numerical or policy divergence"]
        STAGE2["Stage 2: Evidentiary Audit\nExamine underlying assumptions and datasets of each specialist"]
        STAGE3["Stage 3: Methodological Comparison\nCompare accounting treatments (e.g. Cash vs. Accrual, DCF vs. Multiples)"]
        STAGE4["Stage 4: Circumstantial Demarcation\nDetermine if conclusions apply under different conditions (Base vs. Stress)"]
        STAGE5["Stage 5: Defensible Synthesis\nFrame unified recommendation with explicit trade-offs"]
        STAGE6["Stage 6: Owner Escalation\nIf divergence is unresolvable, present structured decision tree to Owner"]
    end

    STAGE1 --> STAGE2 --> STAGE3 --> STAGE4 --> STAGE5
    STAGE4 -.->|Irreconcilable Conflict| STAGE6
```

### Contradiction Resolution Protocol Rules

1. **The Anti-Averaging Mandate:** The Tribunal is strictly prohibited from averaging contradictory numbers. If Valuation Office calculates DCF value at AED 1,200,000 and M&A Office calculates liquidation value at AED 700,000, the system must **never** report AED 950,000. It must explain the distinct methodologies and present the range.
2. **Fact vs. Assumption Disentanglement:**
   - **Established Financial Fact:** Traceable directly to posted general ledger entries or verified bank receipts.
   - **Supported Interpretation:** Standardized ratio or metric derived deterministically from facts.
   - **Assumption / Estimate:** Forward-looking parameter (e.g. 5% perpetual growth rate, 60-day collection cycle).
3. **Evidentiary Challenge Tests:**
   - *Test A (Data Integrity):* Did either specialist use unverified or missing data?
   - *Test B (Horizon Mismatch):* Is one specialist evaluating 30-day liquidity while the other evaluates 5-year enterprise value?
   - *Test C (Risk Tolerance Conflict):* Does the divergence reflect differing risk appetites rather than calculation errors?
4. **Synthesis Output Structure:**
   Every Tribunal resolution produces an immutable `TribunalResolutionMemo`:
   - Summary of Disagreement.
   - Evidence Presented by Department A vs. Department B.
   - Methodological Root Cause of Divergence.
   - Recommended Course of Action and Owner Trade-off Matrix.
   - Residual Uncertainty Disclosures.
