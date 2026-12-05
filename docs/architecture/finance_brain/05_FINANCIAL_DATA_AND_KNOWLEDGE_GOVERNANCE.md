# NEXUS Finance Brain — Financial Data & Knowledge Governance Framework
**Document Ref:** `FB-ARCH-SPEC-005`  
**Classification:** Financial Data Governance & Regulatory Hierarchy  
**Status:** **ARCHITECTURE FROZEN — OWNER DECISIONS RECORDED — READY FOR FUTURE IMPLEMENTATION PLANNING**  
*(Approved design baseline. Not implemented, not validated with live business records, not certified for production).*  
**Target Architecture:** Privacy-Preserving, Zero-Telemetry, Multi-Jurisdiction Financial Operating System  
**Date of Record:** 20 November 2026

---

## 1. Network Architecture: Air-Gapped Offline Mode vs. Optional Connected Mode

To protect owner privacy, commercial confidentiality, and data sovereignty, the NEXUS Finance Brain enforces an uncompromising network security boundary.

```
+-----------------------------------------------------------------------------------+
|                           NEXUS FINANCIAL SECURITY BOUNDARY                       |
+-----------------------------------------------------------------------------------+
|                                                                                   |
|  [ AIR-GAPPED OFFLINE MODE (DEFAULT - STRICT ZERO-EGRESS) ]                       |
|  +-----------------------------------------------------------------------------+  |
|  | - Complete financial operations, posting, models, reports, and dashboards.  |  |
|  | - ZERO external network calls (DNS, HTTP/S, telemetry, ping blocked).       |  |
|  | - Currency FX rates & tax thresholds entered manually or seeded locally.    |  |
|  | - Stale data tracking: Alarms raised if FX rates exceed max freshness age.  |  |
|  +-----------------------------------------------------------------------------+  |
|                                                                                   |
|  [ OPTIONAL CONNECTED MODE (USER-ENABLED REFERENCE FEEDS ONLY) ]                  |
|  +-----------------------------------------------------------------------------+  |
|  | - Restricted to outbound HTTP GET to pre-approved public endpoints:        |  |
|  |     * Central Bank FX Reference Feeds (e.g., CBUAE, ECB, Fed, RBI)          |  |
|  |     * Official Tax Authority Calendar/Rate Feeds                            |  |
|  | - STRICT EGRESS FILTER: ZERO business, financial, or tenant data in URI,   |  |
|  |   headers, or body. Headers are sanitized (generic User-Agent).             |  |
|  | - SHA-256 Provenance logging: All fetched reference data signed & hashed.  |  |
|  +-----------------------------------------------------------------------------+  |
|                                                                                   |
+-----------------------------------------------------------------------------------+
```

### 1.1 Air-Gapped Mode Specifications (Default)
- **Zero Socket Access:** The application binds solely to `127.0.0.1`. Outbound socket creation to external IPs is disabled by default.
- **Manual Reference Entry:** The system provides an intuitive UI and CLI command (`python -m app.cli.finance seed-rates`) for inputting official exchange rates and statutory tax calendars.
- **Freshness SLA & Stale Alarms:**
  - Foreign Exchange (FX) Rates: Valid for 24 hours (operational) / 30 days (reporting). If rate age $> 30$ days, financial translations are flagged as `STALE_FX_WARNING`.
  - Tax Thresholds: Valid until the statutory effective expiry date.

### 1.2 Optional Connected Mode (Strict One-Way Reference Ingestion)
- **Explicit Authorization:** Enabled only when the owner toggles `NEXUS_ALLOW_EXTERNAL_REFERENCE_FEEDS=true` in `.env.local`.
- **Egress Firewall:** The backend uses an isolated client (`SafeReferenceFeedClient`) that permits **outbound GET requests only** to whitelisted central bank URLs.
- **Zero Tenant Data Transmission:** No query parameters containing business identifiers, dates, or amounts are permitted. Only canonical reference paths (e.g., `/rates/daily/eur_aed.xml`) are called.
- **Provenance Manifest:** Every fetched exchange rate is stored with:
  - Source URL.
  - Ingestion timestamp (UTC).
  - Raw payload SHA-256 hash.
  - Ingestion certificate ID.

### 1.3 Foreign-Exchange Revaluation Architecture (Owner Decision OD-002 / ADR-012)
In accordance with authoritative owner decision **OD-002 / ADR-012**, NEXUS enforces strict accounting governance over multi-currency operations:

#### 1.3.1 Period-End Revaluation by Default
- **Standard Accounting Cadence:** Routine foreign exchange balance revaluation occurs strictly at **Period-End** (typically calendar month-end or fiscal quarter-end) across applicable foreign-currency monetary balances.
- **Strict Prohibition on Daily Unrealized Journals:** The system will **never** generate automated daily unrealized FX revaluation journal entries by default. This eliminates ledger clutter and spurious volatility while fully conforming to international statutory standards (IAS 21 *The Effects of Changes in Foreign Exchange Rates* and US GAAP ASC 830).
- **On-Demand Management Revaluation:** For ad-hoc treasury or managerial analysis, the owner may explicitly trigger an on-demand revaluation calculation. On-demand results are presented as analytical simulations (`PROJECTION` state) and do not post formal general ledger journals unless the owner explicitly elects to execute a formal interim period close.
- **Initial Transaction Recognition:** Daily exchange rates remain active and standard for initial transaction recognition (e.g., recording an invoice or sale at its transaction-date spot rate). The period-end revaluation default governs balance sheet balance re-measurement and does not alter transaction-date spot conversion.

#### 1.3.2 Balance Sheet Item Classification (Monetary vs. Non-Monetary)
Every Chart of Accounts account carries an immutable statutory flag `is_monetary: bool`:
- **Monetary Items (Subject to Period-End Revaluation):**
  - Cash and Foreign Currency Bank Accounts (Accounts 1010–1030).
  - Trade Accounts Receivable (Accounts 1100–1199).
  - Trade Accounts Payable (Accounts 2000–2099).
  - Short-Term and Long-Term Borrowings (Accounts 2100–2299).
  *Treatment:* Revalued at period closing spot rate $S_{\text{close}}$. The delta is recognized immediately in profit or loss as an **Unrealized FX Gain/Loss**.
- **Non-Monetary Items (Prohibited from Revaluation):**
  - Inventory (Accounts 1300–1399): Measured at historical cost (or lower of cost and net realizable value).
  - Property, Plant & Equipment / Intangibles (Accounts 1500–1799): Maintained at historical transaction spot rate.
  - Prepaid Expenses and Customer Advances: Non-monetary contract liabilities.
  - Share Capital & Equity Reserves: Translated at historical transaction dates.

#### 1.3.3 Conversion Methodology & Realized vs. Unrealized Mechanics
1. **Unrealized FX Delta Formula:**
   $$\Delta \text{FX}_{\text{unrealized}} = \left(\text{Carrying Balance}_{\text{foreign}} \times S_{\text{close}}\right) - \text{Carrying Balance}_{\text{functional}}$$
2. **Journal Posting & Auto-Reversal Control:**
   - The period-end closing wizard generates a formal journal entry:
     * *If Gain:* Debit Monetary Account, Credit Account 8100 (`Unrealized FX Gain`).
     * *If Loss:* Debit Account 8101 (`Unrealized FX Loss`), Credit Monetary Account.
   - **Mandatory Reversal Rule:** To preserve accounting subledger integrity for future cash settlements, every period-end unrealized revaluation journal entry is automatically flagged and scheduled for **automatic reversing entry** on day $T+1$ of the subsequent accounting period.
3. **Realized FX Settlement:**
   - When a foreign currency invoice or receivable is settled, the actual cash conversion difference between invoice transaction spot rate $S_{\text{invoice}}$ and settlement spot rate $S_{\text{settle}}$ is posted permanently to Account 8110 (`Realized FX Gain/Loss`). This entry is permanent and is never reversed.

#### 1.3.4 Missing Rate Safeguard & Audit Provenance
- **Missing or Unverified Rate Handling:** If an official closing exchange rate for a foreign monetary balance is missing, unverified, or exceeds freshness thresholds ($> 24$ hours from period-close date), the system **aborts the revaluation process**, marks the run as blocked, and presents a clear disclosure alerting the owner. The system **never** interpolates, assumes parity ($1:1$), or fabricates unverified currency values.
- **Audit Manifest:** Every revaluation batch records: (1) accounting period ID, (2) effective date, (3) original currency, (4) functional currency, (5) verified rate source URL / certificate, (6) rate type (closing spot), and (7) actor authorization hash.

---

## 2. Canonical Financial Data Classification Scheme (12 States)

Financial numbers possess different degrees of certainty. NEXUS governs all financial data points through a strict **12-State Financial Data Lifecycle**.

```
                [Creation / Import]
                        |
                        v
                    +-------+
                    | DRAFT |
                    +-------+
                        |
                        v
                   +---------+
                   | ENTERED |
                   +---------+
                        |
                        v
                   +-----------+           [Validation Fails]
                   | VALIDATED | ---------------------------------> [DISPUTED]
                   +-----------+                                         |
                        |                                                |
                        v [Post Transaction]                             |
                    +--------+                                           |
                    | POSTED | <-----------------------------------------+ (Correction)
                    +--------+
                     /      \
       [Period Close]        \ [Reversal]
             /                v
            v            +----------+
     +------------+      | REVERSED |
     | RECONCILED |      +----------+
     +------------+
            |
            v
     +--------------+
     | UNRECONCILED | (If bank statement rejects/flags delta)
     +--------------+
            |
            v
      +----------+
      | ARCHIVED | (Past statutory retention period)
      +----------+

  [ANALYTICAL STATES - NON-LEDGER DATA]
  +------------+   +----------+   +---------+
  | PROJECTION |   | ESTIMATE |   | MISSING |
  +------------+   +----------+   +---------+
```

### 2.1 State Definitions

| State | Definition | Ledger Impact | Auditable | Allowed In Statutory P&L |
| :--- | :--- | :--- | :--- | :--- |
| `DRAFT` | Temporary transaction workspace; unbalanced lines allowed. | None | No | No |
| `ENTERED` | Captured from POS, invoice, or CSV; awaiting balance & integrity checks. | Staging | Yes | No |
| `VALIDATED` | Checked against COA rules, zero balance, open period, currency precision. | Pending | Yes | No |
| `POSTED` | Permanently written to GL journal; immutable except via reversal entry. | General Ledger | Yes (Chained) | **Yes** |
| `REVERSED` | Neutralized by an equal and opposite offsetting journal entry. | General Ledger | Yes (Chained) | **Yes (as offset)** |
| `RECONCILED` | Matched and verified against verified bank statement line items. | General Ledger | Yes | **Yes** |
| `UNRECONCILED`| Posted to ledger but pending bank reconciliation or flagged for mismatch. | General Ledger | Yes | **Conditional** |
| `DISPUTED` | Flagged by auditor, owner, or vendor as contested or mathematically flawed. | Quarantined | Yes | No |
| `ARCHIVED` | Historical records locked post-statutory retention (e.g., 5–7 years). | Cold Archive | Yes | Read-Only |
| `PROJECTION`| Forward-looking simulation output (e.g., 3-Statement or Monte Carlo). | Pro-Forma | Yes (Tagged) | **STRICTLY PROHIBITED** |
| `ESTIMATE` | Imputed operational assumption (e.g., unbilled utilities accrual). | Accrual Only | Yes (Tagged) | Disclosed as estimate |
| `MISSING` | Required data field unpopulated (e.g., uncosted SKU under Migration 027). | None | Yes | **PROHIBITED** |

### 2.2 Model Eligibility Matrix by Data State

To prevent financial hallucinations, models may consume data only according to strict state permissions:

| Financial Engine / Model | Allowed Input States | Explicitly Prohibited States | Action On Violation |
| :--- | :--- | :--- | :--- |
| **Statutory Balance Sheet & P&L** | `POSTED`, `RECONCILED`, `ARCHIVED` | `DRAFT`, `ENTERED`, `VALIDATED`, `DISPUTED`, `PROJECTION`, `ESTIMATE`, `MISSING` | Immediate abort; raises `LedgerIntegrityViolation`. |
| **Tax Return Engine (VAT / Corp Tax)**| `POSTED`, `RECONCILED` | All unposted, disputed, or projected states. | Hard stop; tax returns must reflect locked journal entries. |
| **Working Capital (CCC, DSO, DIO)** | `POSTED`, `RECONCILED`, `UNRECONCILED` | `DRAFT`, `DISPUTED`, `PROJECTION`, `MISSING` | Degrades to single metric if one element is missing. |
| **Valuation Engine (DCF)** | Historical: `POSTED`, `RECONCILED`. Forecast: `PROJECTION`, `ESTIMATE`. | `DISPUTED`, `MISSING`, `DRAFT` | Blocks valuation if historical base year contains `UNRECONCILED` balances $> 5\%$. |
| **Monte Carlo Risk Engine** | `POSTED`, `RECONCILED`, `PROJECTION` | `DISPUTED`, `MISSING` | Blocks distribution fitting if historical actuals are disputed. |

---

## 3. Knowledge Authority Hierarchy & Conflict Resolution

When generating financial logic, tax accruals, or accounting schedules, NEXUS enforces a strict **5-Tier Legal and Conceptual Authority Hierarchy**.

```
  +-------------------------------------------------------------------------+
  |              LEVEL 1: BINDING STATUTORY STANDARDS & LAW                 |
  |     (IFRS, GAAP, National Tax Statutes, Federal Decree Laws)            |
  +-------------------------------------------------------------------------+
                                      | Overrules
                                      v
  +-------------------------------------------------------------------------+
  |        LEVEL 2: REGULATORY GUIDANCE & OFFICIAL MINISTERIAL CIRCULARS    |
  |     (FTA Public Clarifications, ZATCA Decisions, IRS Bulletins)         |
  +-------------------------------------------------------------------------+
                                      | Overrules
                                      v
  +-------------------------------------------------------------------------+
  |             LEVEL 3: PROFESSIONAL ACCREDITATION METHODOLOGIES           |
  |     (CFA Institute Standards, AICPA Guides, CIMA Frameworks)            |
  +-------------------------------------------------------------------------+
                                      | Overrules
                                      v
  +-------------------------------------------------------------------------+
  |             LEVEL 4: COMPANY-SPECIFIC ACCOUNTING POLICIES               |
  |     (Tenant Depr. Schedule, Revenue Recognition Thresholds)             |
  +-------------------------------------------------------------------------+
                                      | Overrules
                                      v
  +-------------------------------------------------------------------------+
  |             LEVEL 5: ANALYTICAL ASSUMPTIONS & ESTIMATES                 |
  |     (Management Budgets, Working Capital Days Targets)                  |
  +-------------------------------------------------------------------------+
```

### 3.1 Conflict Resolution Protocol

When rules from different levels or domains clash, the conflict is resolved by deterministic precedence:

1. **Tax Law vs. Financial Accounting (Level 1 Clash):**
   - *Statutory Principle:* Tax accounting rules diverge from financial accounting rules (e.g., standard straight-line book depreciation vs. accelerated tax depreciation / initial allowances; entertaining expenses deductible for GAAP but disallowed for Corporate Tax).
   - *Resolution:* NEXUS maintains a **Dual-Book Schedule**. The General Ledger records transactions under GAAP/IFRS. The Tax Engine applies statutory book-to-tax reconciliation adjustments (M-1 schedule) to produce taxable net profit. GAAP never overrides tax statutes for tax filings, and tax statutes never alter GAAP book net income.

2. **Statutory Standards (Level 1) vs. Company Policy (Level 4):**
   - *Statutory Principle:* An owner policy cannot violate mandatory accounting law (e.g., an owner cannot decide to recognize cash sales without VAT if the business exceeds the mandatory registration threshold).
   - *Resolution:* Level 1 overrides Level 4 unconditionally. The system logs a `PolicyComplianceViolation` and forces statutory treatment in formal reporting.

3. **Professional Methodology (Level 3) vs. Analytical Assumption (Level 5):**
   - *Methodological Principle:* A user cannot set a negative terminal growth rate or a WACC lower than the risk-free rate to artificially inflate DCF valuation.
   - *Resolution:* Level 3 constraints (economic boundaries) override Level 5 assumptions. The engine clamps the variable to statutory/methodological bounds and notifies the owner.

### 3.2 Tax & Regulatory Rule Update Delivery via Signed JSON Policy Packages (Owner Decision OD-001 / ADR-011)
In accordance with authoritative owner decision **OD-001 / ADR-011**, NEXUS adopts a decoupled policy management architecture for tax and statutory updates:

#### 3.2.1 Separation of Schema Migrations from Regulatory Policy Logic
- **Database Migrations Scope:** Alembic database migrations remain strictly reserved for structural database schema changes (e.g., adding tables, indexes, constraints, or columns). Routine changes to statutory tax rates, VAT categories, corporate tax exemption thresholds, and filing schedules **must never require database migrations**.
- **Delivery Mechanism:** Tax and regulatory rule updates are delivered as **Signed, Versioned JSON Policy Packages** (`.nexus-policy.json`).

#### 3.2.2 Policy Package Specification & Canonical Schema
Every tax policy package must conform to the authoritative schema `nexus_tax_policy_v1.schema.json` and contain the following mandatory fields:
1. `policy_id`: Globally unique package identifier (e.g., `AE-CT-2026-V2`).
2. `jurisdiction`: ISO jurisdiction code (e.g., `AE` for United Arab Emirates, `US-DE` for Delaware).
3. `source_authority`: Official issuing body (e.g., *Federal Tax Authority (FTA)*, *Zakat, Tax and Customs Authority (ZATCA)*).
4. `official_reference`: Statutory legal instrument (e.g., *Cabinet Decision No. 116 of 2026 on Corporate Tax Thresholds*).
5. `publication_date`: Official gazette publication date (ISO 8601).
6. `effective_date`: Legally binding statutory commencement date (ISO 8601).
7. `version`: SemVer policy release version (e.g., `2.1.0`).
8. `supersedes_version`: Explicit version identifier of the prior policy being superseded (e.g., `2.0.4`).
9. `applicability_conditions`: Machine-executable rule expressions defining applicability (e.g., turnover thresholds, corporate legal forms, exempted commercial categories).
10. `tax_computation_rules`: Exact formulas, rates, bracket bands, and deductible expense limitations.
11. `digital_signature`: Cryptographic signature string generated using the issuing administrative authority's private key.

#### 3.2.3 Ingestion, Cryptographic Verification & Owner Approval Workflow
```
  [JSON Policy Package Uploaded via Admin UI / CLI]
                         |
                         v
  +---------------------------------------------+
  | Step 1: JSON Schema Structural Validation   | ---> [FAIL: Malformed Structure] -> REJECT
  +---------------------------------------------+
                         | [PASS]
                         v
  +---------------------------------------------+
  | Step 2: Ed25519 Digital Signature Check     | ---> [FAIL: Untrusted / Corrupted] -> REJECT & ALARM
  +---------------------------------------------+
                         | [PASS]
                         v
  +---------------------------------------------+
  | Step 3: Superseded-Version Lineage Check    | ---> [FAIL: Broken Version Chain] -> REJECT
  +---------------------------------------------+
                         | [PASS]
                         v
  +---------------------------------------------+
  | Step 4: Staged as PENDING_OWNER_APPROVAL    |
  | UI Displays Diff vs. Current Active Rules   |
  +---------------------------------------------+
                         |
                [Owner Clicks APPROVE]
                         v
  +---------------------------------------------+
  | Step 5: Activated & Logged in Audit Trail   |
  +---------------------------------------------+
```

1. **Digital Signature Verification:** Before ingestion, the backend verifies the payload signature against trusted public keys configured in key custody. Any package with an invalid signature, missing signature, or corrupted byte payload is **immediately rejected**, logged as a security alert, and barred from activation.
2. **Mandatory Owner Approval:** No policy package is automatically activated upon import. Ingested packages enter a `PENDING_OWNER_APPROVAL` state. The owner must review the policy differences (e.g., "Corporate tax threshold adjusted from AED 375,000 to AED 400,000 effective 2027-01-01") and explicitly authorize activation.
3. **Rollback Capability:** The system maintains full historical packages in the `tax_policy_package` registry. The owner can execute an immediate, single-click rollback to a previously approved version at any time.

#### 3.2.4 Preservation of Historical Accounting Immutability
- **Zero Silent Retrospective Modification:** Activating a new tax policy package **must never silently alter historical accounting results, past tax returns, or closed periods**.
- **Version Pinning per Assessment:** Every tax calculation, journal provision, and formal tax return stores the exact `policy_id` and `version` under which it was calculated. Historical audit recalculations always reload the pinned version that was active during the transaction's accounting period.

---

---

## 4. Financial Audit Logging & Change Custody

Every change to a financial parameter, chart of accounts definition, tax configuration, or manual journal adjustment is recorded in an immutable audit table: `financial_audit_event`.

```sql
CREATE TABLE IF NOT EXISTS financial_audit_event (
    event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id VARCHAR(64) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    actor_role VARCHAR(32) NOT NULL,
    event_timestamp TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    event_category VARCHAR(32) NOT NULL, -- 'POSTING', 'REVERSAL', 'CONFIG_CHANGE', 'RATE_INGEST'
    target_entity VARCHAR(64) NOT NULL,
    target_id VARCHAR(64) NOT NULL,
    prior_state_hash CHAR(64),
    new_state_hash CHAR(64) NOT NULL,
    change_summary_json JSONB NOT NULL,
    rationale TEXT NOT NULL
);
```

Any modification to financial parameters requires:
- Explicit actor attribution.
- Justification text string (mandatory if modifying tax rates or manual opening balances).
- Pre-change and post-change cryptographic state hashes.

---
**Verification Sign-Off:**  
*Chief Financial Governance Officer & Regulatory Architecture Lead*  
*NEXUS Architecture Review Board*
