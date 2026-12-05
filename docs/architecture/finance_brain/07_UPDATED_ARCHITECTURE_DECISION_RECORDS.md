# NEXUS Finance Brain — Updated Architecture Decision Records (ADRs 001–013)
**Document Ref:** `FB-ARCH-SPEC-007`  
**Classification:** Authoritative Technical Decision Records  
**Status:** **ARCHITECTURE FROZEN — OWNER DECISIONS RECORDED — READY FOR FUTURE IMPLEMENTATION PLANNING**  
*(Approved design baseline. Not implemented, not validated with live business records, not certified for production).*  
**Supersedes:** Preliminary Architecture Commission ADRs  
**Date of Record:** 20 November 2026

---

## Architecture Decision Index

| Record ID | Title | Status | Approval Date |
| :--- | :--- | :--- | :--- |
| **ADR-001** | Double-Entry Ledger Engine with 10-Point Accounting Integrity Controls | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-002** | Deterministic-First Analytical Architecture & Tiered Ephemeral AI | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-003** | Local-First Hardware Budget & Performance Envelopes | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-004** | Multi-Jurisdiction Chart of Accounts (COA) Architecture | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-005** | Cryptographic Tamper-Evident Ledger Architecture | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-006** | Financial Model Validation, Circular Solvers & Sensitivity Matrices | ACCEPTED & FROZEN (Harmonized with OD-003) | 20 Nov 2026 |
| **ADR-007** | Financial Data Governance & Strict Privacy Boundaries | ACCEPTED & FROZEN (Harmonized with OD-001/002) | 20 Nov 2026 |
| **ADR-008** | Financial Contradiction Tribunal & Anti-Averaging Protocol | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-009** | POS-to-Ledger Integration & Migration 027 Quarantining | ACCEPTED & FROZEN | 20 Nov 2026 |
| **ADR-010** | Professional Disclaimers & Regulatory Non-Certification | ACCEPTED & FROZEN | 20 Nov 2026 |
| **OD-001 / ADR-011** | Tax Rule Update Delivery via Signed, Versioned JSON Policy Packages | **APPROVED — OWNER DECISION** | 20 Nov 2026 |
| **OD-002 / ADR-012** | Foreign-Exchange Revaluation: Period-End Default with On-Demand Analysis | **APPROVED — OWNER DECISION** | 20 Nov 2026 |
| **OD-003 / ADR-013** | Three-Statement Model Convergence Safeguards & Solver Failure Governance | **APPROVED — OWNER DECISION** | 20 Nov 2026 |

---

## ADR-001: Double-Entry Ledger Engine with 10-Point Accounting Integrity Controls

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
NEXUS requires an enterprise-grade financial accounting foundation. Early designs relied on the naïve assumption that enforcing $\sum \text{Debits} = \sum \text{Credits}$ guarantees ledger correctness. However, balanced journals can still be misclassified, posted to wrong fiscal periods, duplicated, or omitted. Furthermore, the operational database incorporates `Migration 027`, where `Product.unit_cost` is nullable (`NUMERIC(10, 2), nullable=True`), which breaks standard real-time COGS accounting.

### Decision
1. Implement a canonical **Double-Entry General Ledger Engine** enforcing exact fixed-point decimal arithmetic (`NUMERIC(18, 4)` in database, Python `Decimal`).
2. Enforce a **10-Point Accounting Integrity Framework**: (1) Arithmetic balance, (2) Closed-period posting locks, (3) Account polarity validation, (4) Dual-entry minimum constraint, (5) Currency homogeneity per journal, (6) Strict temporal monotonicity, (7) Tamper-evident hash chaining, (8) Real-time subledger reconciliation, (9) Dual-key reversal protocol, and (10) Idempotency tracking.
3. Manage the Journal Entry Lifecycle through explicit states: `DRAFT` $\to$ `VALIDATED` $\to$ `POSTED` $\to$ `REVERSED`.
4. Address `Migration 027` via an **Uncosted Inventory Quarantining Pipeline**: POS sales with missing unit cost post revenue and cash immediately, but route inventory/COGS recognition to `Suspense / Uncosted Inventory Holds` (Account 1399) until the owner provides verified cost data.

### Consequences & Trade-Offs
- **Positive:** Mathematically impervious to silent balance drift, uncalibrated inventory hallucinations, or duplicate POS synchronization.
- **Negative:** Increased transaction insertion overhead (~1.5 ms per journal batch due to validation rules and cryptographic hash generation).

---

## ADR-002: Deterministic-First Analytical Architecture & Tiered Ephemeral AI

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
Earlier architecture proposals envisioned heavy 8B LLM agent networks running continuously on the host laptop. On a 16 GB machine running Windows 11, WSL2, Docker, PostgreSQL, Redis, and IDEs, available uncommitted memory is only 1.4–3.25 GB. Running a persistent 8B LLM causes fatal memory swapping and crashes. Furthermore, LLMs are probabilistic text generators and must never perform financial math.

### Decision
1. Mandate **Deterministic-First Autonomy**: 95% of financial intelligence (GL operations, trial balances, 3-statement models, DCF valuations, Monte Carlo simulations, tax brackets, and anomaly detection) runs in pure Python and SQL (<80 MB RAM, 0 ms LLM overhead).
2. The AI layer is restricted to **Executive Narrative Synthesis** only, translating verified numeric JSON fact sheets into human-readable briefs.
3. Implement a **Tiered Model Architecture**:
   - Tier 1 (7B/8B): Prohibited in default runtime.
   - Tier 2 (3B/4B Q4_K_M, ~2.5 GB): Supported in ephemeral on-demand mode (`keep_alive = 0`).
   - Tier 3 (1B/1.5B Q4_K_M, ~1.3 GB): Always viable lightweight tier.
4. If available host RAM $< 2,000$ MB, the system bypasses neural inference entirely and renders pre-compiled Jinja2 markdown templates.

### Consequences & Trade-Offs
- **Positive:** Zero risk of OOM crashes; zero mathematical hallucinations; deterministic calculation speed; ₹0 cloud cost.
- **Negative:** Natural language briefs are generated only on demand, requiring 2–4 seconds of initial model spin-up.

---

## ADR-003: Local-First Hardware Budget & Performance Envelopes

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
The owner operates NEXUS locally on a Windows 11 laptop (Intel Core i7-13620H, 16 GB RAM). No cloud infrastructure, paid SaaS, or hosted APIs may be utilized.

### Decision
1. Enforce a strict **Host Resource Budget**:
   - Total Finance Brain core background memory: $\le 120$ MB RAM.
   - Database and caching allocations: PostgreSQL shared buffers capped at 256 MB, Redis maxmemory capped at 128 MB.
   - Peak analytical memory (Monte Carlo 10,000 iterations): $\le 25$ MB via batched generators.
   - Peak ephemeral LLM memory: $\le 2.75$ GB (when active).
2. Establish strict **Performance Envelopes**:
   - General Ledger Journal Posting: $< 5.0$ ms.
   - Balance Sheet & Trial Balance Query: $< 15.0$ ms.
   - Three-Statement Circular Solver: $< 50.0$ ms.
   - Monte Carlo 10k Risk Simulation: $< 2,500.0$ ms.
   - Executive Briefing Generation (Ephemeral LLM): $< 4,000.0$ ms.

### Consequences & Trade-Offs
- **Positive:** Completely stable local operation alongside active developer workflows; predictable zero-cost execution.
- **Negative:** Batch sizes for statistical simulations must be managed manually in memory.

---

## ADR-004: Multi-Jurisdiction Chart of Accounts (COA) Architecture

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
NEXUS serves multi-entity businesses requiring standardized reporting while complying with local statutory formats (e.g., UAE Corporate Tax & VAT, US GAAP, Indian Accounting Standards).

### Decision
1. Implement a hierarchical **5-Tier Numeric Account Architecture**:
   - 1000–1999: Assets (Current, Non-Current, Suspense).
   - 2000–2999: Liabilities (Current, Long-Term, Tax Reserves).
   - 3000–3999: Equity (Owner Capital, Retained Earnings, Current Year P&L).
   - 4000–4999: Revenue (Direct Sales, Service Income, Finance Income).
   - 5000–5999: Cost of Goods Sold (Materials, Direct Labor, Inbound Freight).
   - 6000–7999: Operating Expenses (SG&A, Utilities, Depreciation).
   - 8000–8999: Non-Operating & Tax Provisions.
2. Provide immutable **Pre-Seeded Jurisdiction Templates**:
   - `COA_TEMPLATE_UAE_RETAIL_SME` (Compliant with UAE Corporate Tax Law & 5% VAT).
   - `COA_TEMPLATE_GENERIC_GAAP`.
3. Account modifications require an explicit audit entry, and parent accounts with posted child transactions cannot be deleted.

### Consequences & Trade-Offs
- **Positive:** Out-of-the-box statutory readiness; seamless roll-up to standardized financial statements.
- **Negative:** Strict schema enforces disciplined account setup before transactions can be entered.

---

## ADR-005: Cryptographic Tamper-Evident Ledger Architecture

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
Previous drafts claimed "absolute immutability" for local PostgreSQL tables. This was technically false: any user with local root, Windows administrator, or PostgreSQL superuser credentials can modify table rows directly via SQL.

### Decision
1. Reclassify the security model honestly as **Tamper-Evident Auditing**, not absolute immutability.
2. Enforce cryptographic tamper-evidence at the application and schema layers:
   - Each posted journal entry calculates a canonical SHA-256 hash using **RFC 8785 JSON Canonicalization** across its tenant ID, sequential sequence number, timestamp, prior entry hash, and sorted ledger lines.
   - Store the resulting cryptographic hash chain (`entry_hash`, `prev_hash`).
   - Sign journal headers using a local HMAC master key stored in separate user key custody (`$USERPROFILE\.nexus_keys\nexus_ledger_hmac.key`).
3. Provide an automated integrity verification tool (`nexus ledger verify`) that traverses the hash chain, detects modified rows, and alerts on missing sequence numbers.

### Consequences & Trade-Offs
- **Positive:** Cryptographically unforgeable proof of data integrity; immediate detection of unauthorized database alterations.
- **Negative:** Honest acknowledgment that local superusers can truncate tables if key custody is compromised.

---

## ADR-006: Financial Model Validation, Circular Solvers & Sensitivity Matrices

### Status: ACCEPTED & FROZEN (Harmonized with OD-003)
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
Early architecture iterations applied a blanket "250-day" data rule across all models and lacked concrete mathematical specifications for circular financial linkages and DCF sensitivity.

### Decision
1. Replace blanket rules with **Model-Specific Data Sufficiency Standards**:
   - 3-Statement & Debt schedules: 1 verified opening Balance Sheet + operational drivers.
   - Working Capital (CCC): 30 days continuous activity.
   - Parametric VaR: $\ge 60$ daily returns.
   - Historical VaR: $\ge 250$ daily returns.
2. Mandate formal **Convergence Safeguards** for iterative three-statement models (governed fully under OD-003 / ADR-013).
3. Require mandatory **$5 \times 5$ Sensitivity Matrices** for all DCF valuations (WACC vs. Terminal Growth) and prominent regulatory disclaimers stating that outputs do not constitute certified statutory appraisals.

### Consequences & Trade-Offs
- **Positive:** Mathematical rigor and complete transparency; models gracefully disable themselves when data is insufficient.
- **Negative:** Additional diagnostic logging and verification steps required during iterative solver execution.

---

## ADR-007: Financial Data Governance & Strict Privacy Boundaries

### Status: ACCEPTED & FROZEN (Harmonized with OD-001 & OD-002)
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
Business financial records are confidential. Connecting local financial software to cloud APIs risks data leakage and violates tenant privacy.

### Decision
1. Establish **Air-Gapped Offline Mode** as the permanent default (zero external network connections, zero telemetry, localhost socket bindings only).
2. Authorize an **Optional Connected Mode** restricted strictly to outbound HTTP GET requests to official public central bank feeds (e.g., CBUAE, ECB) for foreign exchange reference rates. Transmission of business or financial data outbound is strictly prohibited.
3. Classify all financial data into a **12-State Lifecycle** (`DRAFT`, `ENTERED`, `VALIDATED`, `POSTED`, `REVERSED`, `RECONCILED`, `UNRECONCILED`, `DISPUTED`, `ARCHIVED`, `PROJECTION`, `ESTIMATE`, `MISSING`).
4. Adopt signed, versioned JSON policy files for tax rule updates (governed under OD-001 / ADR-011) and period-end default for foreign exchange revaluations (governed under OD-002 / ADR-012).
5. Enforce a **5-Tier Knowledge Hierarchy** where statutory tax and accounting standards strictly override company-specific policies or analytical estimates.

### Consequences & Trade-Offs
- **Positive:** Ironclad data privacy and compliance with international data residency expectations; zero API subscription costs.
- **Negative:** External references must be ingested via signed packages or isolated GET polling.

---

## ADR-008: Financial Contradiction Tribunal & Anti-Averaging Protocol

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
Different financial offices (Tax, Treasury, Controller, FP&A) produce valid but contradictory recommendations. Typical AI systems attempt to average these perspectives, producing meaningless compromises.

### Decision
1. Implement the **Financial Contradiction Tribunal** operating on a Shared Ground Truth (canonical GL facts).
2. Enforce the **Strict Anti-Averaging Mandate**: Conflicting numbers must never be blended or averaged. The trade-off between opposing goals (e.g., tax deferral vs. cash liquidity) must be modeled explicitly.
3. Require structured **Tribunal Verdicts** presenting quantitative matrices for each option, an evidence-based recommendation, and an interactive owner decision prompt.
4. Mandate the **"Insufficient Evidence" Verdict** when data confidence is below $80\%$, preventing artificial certainty.

### Consequences & Trade-Offs
- **Positive:** Empowers the business owner with true executive trade-off visibility; prevents dangerous autonomous actions.
- **Negative:** Requires owner engagement to resolve strategic tensions.

---

## ADR-009: POS-to-Ledger Integration & Migration 027 Quarantining

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
NEXUS POS records retail sales transactions. These transactions must synchronize to the financial ledger without creating duplicate entries or failing when product unit cost data is unpopulated (`Migration 027`).

### Decision
1. Implement an **Idempotent POS-to-Ledger Bridge**:
   - Every POS sale creates a ledger journal entry using deterministic idempotency keys (`POS_SALE_{sale_id}_{currency}`).
   - Re-running the bridge never creates duplicate ledger postings.
2. Implement **Migration 027 Cost Quarantining**:
   - When a sale contains items with `unit_cost IS NULL`, the bridge posts Cash and Revenue immediately.
   - Inventory relief and COGS recognition are quarantined in `Suspense / Uncosted Inventory Holds` (Account 1399).
   - An asynchronous notification alerts the owner to supply unit costs, which automatically generates a back-dated adjusting entry.

### Consequences & Trade-Offs
- **Positive:** POS operations are never blocked by missing accounting setup; financial ledger remains balanced.
- **Negative:** Gross margins are temporarily incomplete until uncosted inventory items are resolved.

---

## ADR-010: Professional Disclaimers & Regulatory Non-Certification

### Status: ACCEPTED & FROZEN
- **Date Recorded:** 20 November 2026

### Context & Problem Statement
Software simulating financial controller, treasury, and tax advisory roles must not claim to possess professional legal licenses or provide certified opinions.

### Decision
1. Explicitly document that all analytical methods (CA, CMA, ACCA, CFA, Treasury) are implemented as **Software Disciplines and Decision-Support Algorithms**, not licensed professional advisory services.
2. Require **Mandatory Disclaimers** on all UI dashboards, PDF exports, tax calculation summaries, and valuation reports stating that outputs are analytical calculations and do not replace certified accountants or registered tax agents.
3. Prohibit autonomous tax filing submissions or external regulatory filings.

### Consequences & Trade-Offs
- **Positive:** Eliminates legal liability and ensures owner maintains appropriate professional oversight.
- **Negative:** Owner must review and submit formal tax returns through official statutory portals.

---

## OD-001 / ADR-011: Tax Rule Update Delivery via Signed, Versioned JSON Policy Packages

### Decision Identifier
`OD-001 / ADR-011`

### Decision Statement
Tax and regulatory rule updates must be delivered and applied using digitally signed, versioned JSON policy packages rather than requiring database migrations for ordinary changes to tax rules. Database migrations remain strictly reserved for structural database schema changes.

### Owner Approval Status
**APPROVED — FINAL OWNER DECISION** (Recorded: 20 November 2026)

### Rationale
Tax rules, brackets, VAT rates, and filing deadlines change regularly due to statutory updates (e.g., ministerial decrees, threshold revisions). Requiring code-level Alembic database migrations for routine tax parameter updates introduces deployment friction, risks schema corruption, and violates the separation between data structures and statutory policy logic. Moreover, tax changes must not silently alter historical accounting results; versioned JSON policy packages allow calculations to be permanently tagged with the exact rule version used at the time of calculation.

### Technical Implications
1. **Schema & Packaging:** Define a canonical JSON Schema (`nexus_tax_policy_v1.schema.json`) specifying:
   - Unique version identifier (SemVer).
   - Jurisdiction code (ISO 3166-1 alpha-2 / ISO 3166-2).
   - Official authority name, statutory decree title, and official publication reference.
   - Publication date and statutory effective date.
   - Superseded version tracking (`supersedes_version`).
   - Detailed applicability rules (corporate entity types, turnover thresholds, taxable/exempt/zero-rated goods).
   - Exact tax rate formulas and bracket definitions.
2. **Digital Signature Verification:** Policy files must be signed cryptographically (Ed25519) by an authorized administrative key. The import pipeline must verify signature integrity prior to ingestion. Untrusted or modified files must be rejected immediately.
3. **Owner Approval Workflow:** Ingestion is staged as `PENDING_APPROVAL`. The system requires explicit owner authorization before the policy package becomes `ACTIVE`.
4. **Historical Immutability & Version Tagging:** Historical tax calculations, journal entries, and period closes preserve the policy package version identifier under which they were generated. Activating a new tax policy version applies strictly prospectively and cannot silently alter past returns.
5. **Rollback & Audit Trail:** The system preserves full audit history in `tax_policy_audit_log` and supports immediate one-click rollback to any previously approved policy version.

### Validation Requirements
- Schema validation against `nexus_tax_policy_v1.schema.json`.
- Cryptographic signature check must fail if any byte of the JSON payload is altered.
- System must reject import if `supersedes_version` does not match the active version or if jurisdiction is undefined.
- Historical calculation test: Re-calculating past periods must retrieve historical policy version, confirming zero drift.

### Dependencies
- Crypto verification utility (`app.core.crypto`).
- JSON Schema validator (`jsonschema`).
- `tax_policy_package` and `tax_policy_audit_log` tables (created in Phase 4A).

### Rejected or Superseded Alternatives
- *Rejected Alternative A:* Alembic database migrations for every tax change. (Rejected: Risks schema instability; blurs boundary between schema and statutory parameters).
- *Rejected Alternative B:* Hardcoded Python tax constants in backend codebase. (Rejected: Requires application redeployment and Git commit for routine legal adjustments).
- *Rejected Alternative C:* Dynamic cloud sync from third-party tax API. (Rejected: Violates ₹0 budget and strict air-gapped privacy boundary).

---

## OD-002 / ADR-012: Foreign-Exchange Revaluation: Period-End Default with On-Demand Analysis

### Decision Identifier
`OD-002 / ADR-012`

### Decision Statement
The standard accounting workflow for applicable foreign-currency monetary balances must use period-end revaluation by default. On-demand revaluation may be executed for management analysis when explicitly requested by the owner. Unnecessary daily unrealized revaluation journals must not be generated.

### Owner Approval Status
**APPROVED — FINAL OWNER DECISION** (Recorded: 20 November 2026)

### Rationale
Under international accounting standards (IAS 21 / ASC 830), foreign currency monetary items are revalued using the closing spot rate at the end of each reporting period. Generating daily unrealized foreign exchange revaluation journal entries clutters the general ledger with thousands of temporary accruals and reversals, introduces noise into operational dashboards, and consumes compute/storage resources without statutory accounting necessity. Standard spot rates on transaction dates remain standard for initial recognition, while formal balance revaluation is conducted at period-end.

### Technical Implications
1. **Asset & Liability Classification:** Implement strict classification of balance sheet accounts:
   - *Monetary items* (Cash, Bank Accounts, Trade Receivables, Trade Payables, Short/Long-Term Debt): Subject to period-end revaluation.
   - *Non-monetary items* (Inventory, Fixed Assets, Prepayments, Equity): Measured at historical transaction spot rates; not revalued at period-end.
2. **Revaluation Workflow & Accounting:**
   - At period-end (or upon explicit on-demand management request), the system queries the verified closing spot rate from the local rate repository.
   - Computes difference between functional currency carrying balance and revalued balance: $\Delta \text{FX} = \text{Balance}_{\text{orig}} \times S_{\text{close}} - \text{Balance}_{\text{carrying}}$.
   - Posts a formal journal entry to `Unrealized FX Gain/Loss` (P&L Account 8100) with offsetting entry to the monetary account.
   - In accordance with standard accounting protocol, this entry is automatically flagged for auto-reversal on the first calendar day of the subsequent accounting period.
3. **Rate Verification & Disclosure:** If an official closing rate is unavailable, unverified, or exceeds freshness thresholds ($> 24$ hours for closing date), the system must disclose the missing rate, alert the owner, and prevent unsupported revaluation execution.
4. **Audit Provenance:** Every revaluation journal stores rate source, rate type (closing spot), timestamp, and conversion methodology in `revaluation_run_manifest`.

### Validation Requirements
- Non-monetary accounts (Inventory, Equipment) must never have revaluation journals posted to them.
- Revaluation journals must balance to exact decimal precision ($0.0000$).
- Automatic reversing journal must be created with effective date $T+1$ of the next fiscal period.
- Missing exchange rate must abort revaluation with informative diagnostic error rather than falling back to unverified guesses.

### Dependencies
- Chart of Accounts with monetary/non-monetary metadata attributes (`account.is_monetary`).
- General Ledger posting service (Phase 4A).
- FX Rate Repository and CBUAE/Central Bank reference ingestion feed (Phase 4A/4C).

### Rejected or Superseded Alternatives
- *Rejected Alternative A:* Daily automatic unrealized FX revaluation journal postings. (Rejected by Owner: Creates severe ledger clutter, produces artificial volatility, and has no statutory requirement).
- *Rejected Alternative B:* Complete exclusion of FX revaluation (reporting in transaction currency only). (Rejected: Violates IAS 21 / GAAP multi-currency reporting requirements).

---

## OD-003 / ADR-013: Three-Statement Model Convergence Safeguards & Solver Failure Governance

### Decision Identifier
`OD-003 / ADR-013`

### Decision Statement
All integrated three-statement financial models utilizing iterative or circular calculations must enforce mandatory numerical convergence safeguards. A model run that does not converge must never be presented as a valid completed forecast; it must be marked as failed/unresolved, explain the non-convergence cause, preserve diagnostic execution history, prevent unsupported outputs from being treated as approved results, and offer a controlled non-circular calculation alternative.

### Owner Approval Status
**APPROVED — FINAL OWNER DECISION** (Recorded: 20 November 2026)

### Rationale
In corporate financial modeling, circular linkages (e.g., debt interest affecting net income, net income affecting cash flow, and ending cash determining interest income or debt drawdowns) require iterative numerical solvers. If financial assumptions involve high interest rates, aggressive debt amortization, or volatile working capital swings, iterative solvers can oscillate wildly, diverge to infinity, or fail to converge within reasonable bounds. Presenting non-converged mathematical results to an owner-operator as a "forecast" presents severe risks of flawed business decisions. Strict mathematical safeguards and graceful non-circular fallbacks are non-negotiable.

### Technical Implications
1. **Mandatory Convergence Parameters:**
   - *Configurable Tolerance:* $\epsilon$ defaults to $10^{-4}$ (e.g., AED 0.0001) in base currency.
   - *Iteration Cap:* $N_{\max} = 50$ iterations.
   - *Relaxation Factor:* $\omega = 0.8$ (Successive Over-Relaxation damping).
2. **Numerical Stability & Divergence Checks:**
   - Track iteration residual norm: $r_k = \max(|\Delta \text{Cash}_k|, |\Delta \text{Interest}_k|)$.
   - *Divergence Detection:* If $r_k > 2.0 \times r_{k-1}$ for 3 consecutive iterations, solver aborts immediately with `DIVERGENCE_DETECTED`.
   - *Oscillation Detection:* If residual values oscillate across cyclical bounds ($r_k \approx r_{k-2}$) without reduction, solver aborts with `OSCILLATION_DETECTED`.
3. **Solver Justification & Structural Validation:**
   - The Gauss-Seidel solver is retained as an approved iterative candidate, but its invocation is conditioned on structural validation: verifying that the model's Jacobian matrix satisfies diagonal dominance or has a spectral radius $\rho < 1$.
   - The system must not assume Gauss-Seidel is universally applicable to all future non-linear circular models.
4. **Failure State Protocol:**
   - If iteration reaches $N_{\max}$ or triggers divergence, the run state is set to `FAILED_NON_CONVERGENCE`.
   - Complete iteration history (residuals, trial values) is persisted to `model_run_diagnostics`.
   - UI and reporting layers physically block display of final statements as "forecasts" and display an informative error panel explaining the mathematical blockage.
5. **Controlled Non-Circular Alternative:**
   - When circular solver fails, the system offers the owner an explicit choice to compute the forecast using a **Controlled Non-Circular Calculation Method**:
     * Method: Interest income/expense is computed on *beginning-of-period* cash/debt balances rather than *average* balances.
     * Effect: Fully eliminates mathematical circularity, solves deterministically in a single pass ($O(1)$), and outputs a labeled `PROJECTION_NON_CIRCULAR_FALLBACK` forecast with documented variance bounds.

### Validation Requirements
- Unit test suite must test: (a) standard converging loop, (b) synthetic explosive divergence, (c) periodic oscillating loop, and (d) non-circular fallback activation.
- Non-converged runs must return HTTP 422 with structured diagnostics and zero corrupted statement outputs.
- Output validation test: Sum of Balance Sheet assets must equal liabilities plus equity within $10^{-4}$.

### Dependencies
- Three-Statement Model Engine (Phase 4C).
- Mathematical solver library (`app.services.finance.solvers`).

### Rejected or Superseded Alternatives
- *Rejected Alternative A:* Unchecked iterative loops running until generic timeout. (Rejected: Risks infinite loops and silent numerical instability).
- *Rejected Alternative B:* Returning the final iteration output regardless of convergence with a minor warning banner. (Rejected by Owner: Untrusted, unverified calculations must never be presented as completed forecasts).
- *Rejected Alternative C:* Universal reliance on Gauss-Seidel without structural matrix checks. (Rejected by Owner: Solver must be mathematically justified against model structure).

---
**Verification Sign-Off:**  
*Principal Enterprise Architect & Chief Financial Systems Engineer*  
*NEXUS Architecture Review Board*  
*Date Recorded: 20 November 2026*
