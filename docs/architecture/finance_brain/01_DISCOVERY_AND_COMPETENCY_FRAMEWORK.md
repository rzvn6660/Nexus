# NEXUS Finance Brain — Discovery & Competency Architecture

**Document Reference:** `NEXUS-FB-ARCH-01`  
**Classification:** Core System Architecture Specification  
**Status:** Approved Architectural Blueprint  
**Author:** Principal Financial Systems Architect & Chief Enterprise Architect  

---

## 1. Real Repository Discovery & Baseline Classification

In accordance with Section 3 of the Master Architecture Commission, a rigorous inspection of the active NEXUS repository (`C:\Users\rizvi\nexus`) was conducted across backend ORM models, analytics engines, forecasting pipelines, database migration chains, API endpoints, authentication/authorization layers, and frontend architecture.

Every existing capability has been audited against source code and classified into one of the five mandatory architectural states:

| Capability / Module | Source File(s) Inspected | Classification | Source Evidence, Architectural Findings & Reuse Opportunities |
| :--- | :--- | :--- | :--- |
| **1. Financial Metrics Calculator** | `backend/app/analytics/metrics/financial.py` | **Partially Implemented** | Implements deterministic calculation of gross sales, discounts, tax, net sales, basic COGS, operating expenses, gross profit, and net profit from single flat tables (`sales`, `sale_items`, `expenses`). Strictly lacks double-entry accounting, general ledger linkage, balance sheet equity/liability reconciliation, and cash flow segmentation. |
| **2. Nullable Product Cost & Missing-Cost Gate** | `backend/app/models/product.py`<br>`backend/app/schemas/product.py`<br>`backend/alembic/versions/027_product_unit_cost_nullable.py` | **Implemented & Verified in Source** | Product `unit_cost` is explicitly nullable (`Numeric(12, 2), nullable=True, default=None`). Migration 027 represents the active Alembic head. Financial and Pulse engines enforce that missing cost evaluates to `None` and displays `"Unavailable — cost data required"`, strictly forbidding 100% margin fabrication. |
| **3. Operational Expenses Model** | `backend/app/models/expense.py` | **Partially Implemented** | Flat expense record with `id`, `business_id`, `expense_date`, `category`, `description`, `amount`, and `recurring`. Lacks chart-of-accounts linkage, vendor ID, AP invoice linkage, VAT/tax breakdowns, currency code, accrual status, prepayment amortization, and approval workflows. |
| **4. Inventory & Stock Tracking** | `backend/app/models/inventory.py` | **Partially Implemented** | Tracks `stock_quantity`, `reorder_threshold`, and `warehouse_location` per product SKU. Completely lacks valuation methodologies (FIFO, Weighted Average Cost, Specific Identification), inventory lot tracking, stock movement journals, shrinkage/damage reserves, and asset balance-sheet linkage. |
| **5. Commercial Sales & Line Items** | `backend/app/models/sale.py`<br>`backend/app/models/sale_item.py` | **Implemented & Verified in Source** | Full fixed-point `Decimal` storage with check constraints enforcing arithmetic reconciliation (`subtotal - discount + tax = total_amount`, line totals $\ge 0$, quantity $> 0$). Lacks accounts receivable linkage, payment method ledger, customer credit limits, and deferred revenue recognition. |
| **6. Univariate Time-Series Forecasting** | `backend/app/predictive/...`<br>`backend/app/predictive/models/` | **Implemented & Verified in Source** | Implements 8 statistical forecasting models (ARIMA, Holt-Winters, Croston intermittent demand, Exponential Smoothing, Moving Average, Naive, Seasonal Naive, Ridge Lagged) with backtesting and error metrics (MAPE, RMSE, MASE). Provides solid time-series foundation, but lacks driver-based 3-statement integrated financial planning. |
| **7. Customer Cadence & Retention Intelligence** | `backend/app/analytics/customer/...` | **Implemented & Verified in Source** | Implements Pillars 1 and 2: customer inter-purchase interval calculations, individual cadence tracking, non-causal churn risk classification (critical, high, medium, low), and revenue-at-risk exposure. Directly reusable for Customer Lifetime Value (CLV) and Accounts Receivable default risk estimation. |
| **8. Management Reporting & PDF Engine (Pulse)** | `backend/app/analytics/pulse/...`<br>`pdf_generator.py` | **Implemented & Verified in Source** | Generates 11-section executive business report cards via ReportLab with SHA-256 cryptographic checksums, watermark approval seals, and immutable DB storage (`pulse_generated_reports`). Reusable as the presentation and PDF export engine for Finance Brain statements and decision memos. |
| **9. Owner-Controlled WhatsApp Workflow** | `backend/app/analytics/pulse/service.py` | **Implemented & Verified in Source** | Generates client-side deep links (`whatsapp://` and `web.whatsapp.com`) without background network transmission; transitions state to `OPENED_FOR_SHARING` and strictly requires manual owner action to mark as `DELIVERED`. Serves as the operational template for zero-cost external communications. |
| **10. Immutable Audit Trail & Decision Ledger** | `backend/app/models/history.py` | **Implemented & Verified in Source** | Implements `AnalysisRun` with SQLAlchemy before-update/delete immutability event listeners, `DecisionRecord` with HITL status lifecycles (`PENDING`, `APPROVED`, `REJECTED`, `MODIFIED`), and `DecisionAuditEvent` with append-only SHA-256 RFC 8785 canonical JSON hash chaining (`prev_event_hash` $\to$ `event_hash`). Directly reusable for Finance Brain journal and decision audits. |
| **11. Multi-Tenant Organization & Business Workspace** | `backend/app/models/tenant.py`<br>`backend/app/core/auth.py` | **Implemented & Verified in Source** | Complete multi-tenant hierarchy: `UserIdentity` $\to$ `Organization` $\to$ `OrganizationMembership` $\to$ `Business`. All queries enforce business workspace scoping, RBAC, and JWT validation. Reusable without modification to isolate financial ledgers per business. |
| **12. Authoritative Watermarks & Period Close Manifests** | `backend/app/models/watermark.py`<br>`backend/app/models/manifest.py` | **Implemented & Verified in Source** | `TenantIngestionWatermark` certifies complete-through event horizons. `TenantTrustedKey` and `ManifestSubmission` provide Ed25519 cryptographic signatures and tamper-evident period close audit ledgers. Critical foundation for accounting period close locking. |
| **13. Analyst Studio & Skill Orchestrator** | `backend/app/analytics/analyst/...` | **Partially Implemented** | Provides an execution planner, skill registry, and basic `ConflictRecord` model. Prototype conflict detection exists, but lacks formal evidentiary deliberation, methodological challenge, and multi-specialist debate required for the Financial Contradiction Tribunal. |
| **14. Chart of Accounts & Double-Entry General Ledger** | *None* | **Not Implemented** | No double-entry accounting structures exist in the repository. There are no debit/credit journals, ledger accounts, trial balances, or period-closing entry mechanisms. |
| **15. Accounts Receivable (AR) & Accounts Payable (AP)** | *None* | **Not Implemented** | No vendor sub-ledger, bill payment scheduling, customer credit terms, AR aging buckets (Current, 1-30, 31-60, 61-90, 90+), or bad debt provision tracking exist. |
| **16. Balance Sheet & Cash Flow Statement Generators** | *None* | **Not Implemented** | Existing reporting only calculates P&L metrics (Revenue, COGS, OpEx). Full balance sheet (Assets, Liabilities, Equity) and 3-statement cash flow (Operating, Investing, Financing) do not exist. |
| **17. Fixed Assets & Depreciation Engine** | *None* | **Not Implemented** | No fixed asset register, capitalization threshold policies, useful life tracking, depreciation schedules (Straight-Line, Declining Balance), or accumulated depreciation accounts exist. |

---

## 2. Professional Competency Matrix

The architecture of NEXUS Finance Brain reproduces the analytical rigor, workflows, accounting standards, and governance principles of 12 established financial disciplines:

```mermaid
flowchart TD
    subgraph Professional_Disciplines ["NEXUS Finance Brain — Professional Competency Matrix"]
        CA["Chartered Accountancy (CA / ACCA / IFRS)\nDouble-entry truth, period close, accruals, statutory statements"]
        CMA["Management Accounting (CMA)\nCost classification, CVP analysis, variance, activity-based costing"]
        CFA["Investment & Valuation (CFA)\nDCF, multiples, WACC, capital allocation, sensitivity analysis"]
        CFO["Executive FP&A (CFO)\nIntegrated 3-statement models, rolling forecasts, board memoranda"]
        TREAS["Corporate Treasury\nCash conversion cycle, working capital, 13-week cash runway, liquidity"]
        AUDIT["Internal Audit & Forensic Finance\nJournal testing, Benford's law, segregation of duties, anomaly radar"]
        TAX["Tax & Regulatory Intelligence\nUAE Corporate Tax, VAT, India GST, TDS, filing readiness"]
        QUANT["Quantitative Finance & Engineering\nVaR, Monte Carlo, scenario simulation, sensitivity matrices"]
        BANK["Banking & Debt Advisory\nDebt service coverage, covenant compliance, credit scoring"]
        MA["M&A & Corporate Development\nDue diligence, synergy valuation, purchase price allocation"]
        RISK["Enterprise Risk Management (ERM / COSO)\nRisk registers, stress testing, counterparty exposure"]
        GOV["Governance & Financial Ethics\nZero autonomous actions, non-causal disclosures, owner approval"]
    end
```

### Competency Breakdown & Scope Boundaries

| Discipline | Standard-Setting Body / Framework | Primary Responsibilities in Finance Brain | Deterministic Methods / Calculations | Forbidden Actions / Boundaries |
| :--- | :--- | :--- | :--- | :--- |
| **Financial Accounting (CA / ACCA)** | IFRS Foundation, IASB, ICAI | Establish financial truth; maintain Chart of Accounts; enforce balanced journal postings; generate Balance Sheet, P&L, Cash Flow. | Double-entry journal verification ($\sum \text{Dr} = \sum \text{Cr}$), Trial Balance, Depreciation schedules, Accrual/Prepayment adjustments. | Never post unbalanced journals; never silently overwrite closed periods; never confuse cash with revenue. |
| **Management Accounting (CMA)** | Institute of Management Accountants (IMA) | Product, category, and customer profitability; fixed vs. variable cost decomposition; contribution margin; break-even analysis. | Contribution Margin ($CM = P - VC$), Break-Even Point ($BEP = FC / CM\%$), Standard vs. Actual cost variance ($P \times Q$). | Never allocate costs arbitrarily without explicit driver basis; never treat fixed costs as variable. |
| **Corporate Finance & FP&A (CFO)** | FP&A Board, Corporate Treasury | Integrated 3-statement financial planning; annual budgets; rolling forecasts; driver-based operational simulations. | 3-statement dynamic linkage, working capital balance-sheet plug, Retained Earnings rollover, Debt schedule amortization. | Never extrapolate top-line growth without balance-sheet working capital support; never break balance sheet equation. |
| **Investment & Valuation (CFA)** | CFA Institute | Business valuation; capital project appraisal; cost of capital calculation; capital rationing. | Discounted Cash Flow ($FCFF / (1+WACC)^t$), Terminal Value (Gordon Growth & Exit Multiple), NPV, IRR, Payback period. | Never present point-estimate valuation without sensitivity range; never hide terminal value growth assumptions. |
| **Treasury & Working Capital** | Association of Corporate Treasurers (ACT) | Liquidity management; cash runway tracking; receivables/payables optimization; working capital efficiency. | Cash Conversion Cycle ($CCC = DSO + DIO - DPO$), 13-week rolling direct cash forecast, Quick Ratio, Current Ratio. | Never execute bank transfers or automated payments; advisory and cash scheduling only. |
| **Forensic Audit & Internal Controls** | COSO, IIA, ACFE | Transaction reconciliation; journal entry fraud testing; segregation of duties; data provenance certification. | Benford's Law first/second digit distribution, duplicate invoice identification, round-sum transaction filters, weekend posting flags. | Never accuse individuals of fraud; flag factual anomalies and evidentiary variances only. |
| **Taxation & Compliance** | FTA (UAE), CBDT/CBIC (India) | Tax obligation estimation; taxable income adjustments; VAT/GST liability computation; tax calendar tracking. | UAE 9% Corporate Tax above AED 375,000 threshold, 5% UAE VAT input/output tax reconciliation, Indian GST ITC matching. | Never file tax returns autonomously; never provide unlicensed legal advice; generate preparation evidence only. |
| **Quantitative Finance** | Quant Finance / Risk Standards | Statistical scenario analysis; volatility estimation; probabilistic outcome distributions; Value-at-Risk. | Monte Carlo simulation (Latin Hypercube sampling), Parametric & Historical VaR, correlation matrices, sensitivity tables. | Never run statistical models on insufficient data ($<250$ transactions); enforce data sufficiency gates. |

---

## 3. Twenty Specialist Department Responsibility Matrix

Finance Brain coordinates 20 specialist offices operating on shared financial facts, verified calculation engines, and an evidence graph:

```mermaid
graph LR
    subgraph Central_Core ["Executive Core & Financial Truth"]
        TRUTH[("Canonical Financial Truth\nGeneral Ledger & DB")]
        CFO_OFFICE["11. CFO & Financial Planning Office\n(Chief Orchestrator)"]
        TRIBUNAL{"Financial Contradiction Tribunal\n(Deliberation & Challenge)"}
    end

    subgraph Accounting_Control ["Financial Accounting & Control"]
        D1["1. Financial Accounting & Reporting"]
        D2["2. Management Accounting & Cost Intelligence"]
        D9["9. Audit, Assurance & Forensic Intelligence"]
        D10["10. Tax & Regulatory Intelligence"]
        D19["19. Financial Governance & Ethics"]
    end

    subgraph Corporate_Strategy ["Corporate Finance & Strategy"]
        D3["3. Corporate Finance & Capital Structure"]
        D4["4. Financial Modelling & Valuation"]
        D5["5. Investment & Capital Allocation"]
        D6["6. M&A & Due Diligence"]
        D15["15. Project Finance & CapEx"]
        D18["18. Strategic Finance & Advisory"]
    end

    subgraph Treasury_Risk ["Treasury, Markets & Risk"]
        D7["7. Treasury & Working Capital"]
        D8["8. Banking, Credit & Debt"]
        D12["12. Quantitative Finance & Engineering"]
        D13["13. Enterprise Financial Risk"]
        D14["14. Insurance & Risk Financing"]
        D16["16. International Finance & FX"]
    end

    subgraph Commercial_Operations ["Commercial & Sustainable Value"]
        D17["17. Commercial & Operational Finance"]
        D20["20. Sustainability & Climate Risk"]
    end

    TRUTH --> D1 & D2 & D7 & D9 & D10
    D1 & D2 & D3 & D4 & D5 & D6 & D7 & D8 & D9 & D10 & D12 & D13 & D14 & D15 & D16 & D17 & D18 & D19 & D20 --> CFO_OFFICE
    CFO_OFFICE --> TRIBUNAL
    TRIBUNAL --> TRUTH
```

### Departmental Specification Table (Offices 1 to 20)

| Dept ID & Office Name | Mission & Operational Scope | Required Evidence & Inputs | Deterministic Calculation Services | AI Reasoning Scope | Authority Boundary & Approval Requirements |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Financial Accounting & Reporting Office** | Establish double-entry truth; maintain Chart of Accounts; generate Balance Sheet, P&L, Cash Flow, Trial Balance. | Verified journal lines, bank statements, sales receipts, vendor bills, period metadata. | `JournalValidator`, `TrialBalanceEngine`, `FinancialStatementGenerator`, `DepreciationService`. | Interprets IFRS/local standard treatment for novel contracts; structures period-close notes. | **Advisory & Preparatory.** Owner authorization required to execute period close or post adjusting entries. |
| **2. Management Accounting & Cost Intelligence Office** | Measure true margins; classify fixed vs. variable costs; analyze product/category contribution; compute break-even. | Product catalog, unit costs, bill of materials, operational expenses, sales volume. | `CostClassificationEngine`, `ContributionCalculator`, `BreakEvenEngine`, `VarianceAnalyzer`. | Formulates cost optimization recommendations; explains margin leakage mechanisms. | **Advisory.** Recommends pricing thresholds and supplier renegotiations; zero direct ledger modification. |
| **3. Corporate Finance & Capital Structure Office** | Optimize capital structure; evaluate debt vs. equity funding; compute WACC; evaluate financing capacity. | Balance sheet liabilities, debt contracts, interest rates, equity base, cash flow forecasts. | `WACCCalculator`, `LeverageRatioEngine`, `DebtCapacitySimulator`, `CoverageMetricsService`. | Synthesizes financing options; evaluates equity dilution vs. debt burden trade-offs. | **Advisory.** Formulates financing strategy memos for owner review; zero loan execution authority. |
| **4. Financial Modelling & Valuation Office** | Construct integrated 3-statement models; compute enterprise and equity valuation via DCF and market multiples. | 3 years historical financials (or available run), growth drivers, discount rates, peer multiples. | `IntegratedThreeStatementModel`, `DCFValuationEngine`, `TradingMultiplesEngine`, `SensitivityEngine`. | Justifies terminal value multiples; evaluates qualitative business moats and market positioning. | **Advisory.** Produces valuation ranges with explicit confidence bounds; zero autonomous valuation sign-off. |
| **5. Investment & Capital Allocation Office** | Appraise capital investments; prioritize competing projects; calculate NPV, IRR, and payback periods. | CapEx cash outflows, projected incremental revenues, hurdle rate, asset economic life. | `NPVCalculator`, `IRRCalculator`, `PaybackEngine`, `CapitalRationingOptimizer`. | Identifies strategic fit, execution risks, and alternative uses of capital. | **Advisory.** All capital allocation recommendations require owner approval. |
| **6. M&A & Due Diligence Office** | Evaluate acquisition targets; conduct quality-of-earnings analysis; assess synergies and integration risks. | Target company financial statements, transaction terms, customer concentration data. | `QualityOfEarningsEngine`, `SynergyValuationModel`, `WorkingCapitalPegCalculator`. | Identifies off-balance-sheet liabilities, customer churn risks, and integration friction. | **Advisory.** M&A due diligence memoranda require explicit owner sign-off. |
| **7. Treasury & Working Capital Office** | Maximize liquidity; track cash conversion cycle (DSO, DIO, DPO); forecast 13-week direct cash flows. | Daily cash balances, AR invoices, AP bills, inventory levels, payment schedules. | `CashConversionCycleEngine`, `ThirteenWeekCashForecaster`, `WorkingCapitalOptimizer`. | Suggests optimal collection strategies, vendor payment timing, and cash buffer sizes. | **Advisory.** Generates payment schedules; zero autonomous bank transfer capability. |
| **8. Banking, Credit & Debt Intelligence Office** | Monitor banking relationships, debt covenants, interest expenses, and creditworthiness. | Debt agreements, amortization schedules, bank fee statements, covenant thresholds. | `DebtAmortizationEngine`, `CovenantComplianceChecker`, `CreditScorecardEngine`. | Advises on debt refinancing timing and covenant headroom preservation. | **Advisory.** Generates bank compliance certificates for owner signature. |
| **9. Audit, Assurance & Forensic Intelligence Office** | Guarantee accounting integrity; audit journal entries; detect anomalies, duplicates, and fraud indicators. | All journal lines, source invoices, user session IDs, approval logs, bank statements. | `BenfordLawAnalyzer`, `DuplicateDetector`, `JournalAnomalyScanner`, `SequenceIntegrityChecker`. | Formulates professional skepticism queries; frames investigation hypotheses without accusations. | **Supervisory & Investigative.** Can flag transactions as `UNDER_INVESTIGATION`; cannot delete records. |
| **10. Tax & Regulatory Intelligence Office** | Calculate tax provisions; track VAT/GST obligations; maintain jurisdiction compliance calendars. | Revenue ledgers, expense categories, tax codes, jurisdiction registration status. | `UAECorporateTaxEngine`, `UAEVATEngine`, `IndiaGSTEngine`, `TaxReconciliationService`. | Identifies tax exposure risks and allowable business deductions under local laws. | **Advisory & Preparatory.** Generates tax computation workpapers; zero autonomous tax filing. |
| **11. CFO & Financial Planning Office** | Orchestrate financial planning; assemble rolling forecasts; synthesize specialist findings into executive memos. | Outputs from all 19 specialist offices, corporate strategic goals, owner risk appetite. | `RollingForecastEngine`, `VarianceExplainer`, `FinancialExecutiveBriefingBuilder`. | Synthesizes multi-department findings into executive decision memoranda for owner. | **Chief Orchestrator.** Coordinates specialist workflows; prepares final recommendations for owner. |
| **12. Quantitative Finance & Financial Engineering Office** | Model complex financial risks; run Monte Carlo simulations; calculate Value-at-Risk and stress distributions. | High-frequency or daily revenue/expense series, market volatility parameters. | `MonteCarloSimulator`, `ParametricVaREngine`, `HistoricalVaREngine`, `StressTestingEngine`. | Evaluates tail-risk probabilities; explains statistical model limitations and assumptions. | **Analytical.** Locked when data $< 250$ observations; purely analytical; zero trading execution. |
| **13. Enterprise Financial Risk Office** | Maintain enterprise risk register; aggregate operational, credit, liquidity, and market risks. | Risk assessments from all departments, balance sheet exposures, customer concentrations. | `EnterpriseRiskScorecard`, `ConcentrationIndexCalculator` (HHI), `StressLossAggregator`. | Identifies risk correlations, compound failure modes, and mitigation strategies. | **Advisory & Oversight.** Escalates high-risk conditions directly to the owner. |
| **14. Insurance & Risk Financing Office** | Evaluate financial loss exposures; analyze self-insurance vs. commercial insurance; assess policy limits. | Fixed asset register, revenue by facility, inventory values, historical casualty losses. | `LossExposureEstimator`, `InsuranceCoverageAdequacyModel`, `PremiumDeductibleOptimizer`. | Assesses business interruption exposure and liability coverage gaps. | **Advisory.** Prepares coverage adequacy reviews; zero autonomous insurance procurement. |
| **15. Project Finance & CapEx Office** | Model major infrastructure/equipment investments; structure project-level financing and returns. | Engineering CapEx estimates, phased drawdowns, operational ramp-up curves, debt terms. | `ProjectFinanceCashFlowModel`, `DebtServiceCoverageEngine` (DSCR), `LLCRCalculator`. | Identifies project delivery bottlenecks, cost overrun risks, and milestone gating. | **Advisory.** Gated project milestones require owner authorization. |
| **16. International Finance & FX Office** | Quantify foreign exchange exposure (transaction, translation, economic); evaluate hedging alternatives. | Invoices/bills in foreign currencies, exchange rate history, multi-currency balances. | `FXExposureCalculator`, `ForwardRatePricer`, `CurrencyGainLossEngine`. | Evaluates natural hedging opportunities (matching foreign revenues with foreign costs). | **Advisory.** Zero trade execution; evaluates FX risk and hedging strategies only. |
| **17. Commercial & Operational Finance Office** | Partner with operational business units; analyze customer unit economics, store-level P&L, sales incentives. | POS transactions, customer cohorts, sales representative commissions, store rent/utilities. | `UnitEconomicsCalculator`, `LocationProfitabilityEngine`, `CustomerLifetimeValueModel`. | Explains drivers of commercial performance; recommends sales commission alignments. | **Advisory.** Delivers operational recommendations to commercial decision-makers. |
| **18. Strategic Finance & Business Advisory Office** | Guide corporate transitions, new market entries, business model pivots, and divestitures. | Comprehensive financial baseline, competitive landscape data, market growth projections. | `StrategicScenarioComparator`, `BreakEvenHorizonModel`, `CapitalRequirementEstimator`. | Evaluates strategic alignment, competitive response risks, and long-term shareholder value. | **Advisory.** Produces strategic decision memoranda for owner review. |
| **19. Financial Governance & Ethics Office** | Enforce accounting integrity policies, ethical boundaries, anti-corruption safeguards, and transparency. | System audit logs, user permissions, manual journal adjustment records, conflict disclosures. | `PolicyComplianceChecker`, `SegregationOfDutiesAuditor`, `EthicsRulebookValidator`. | Challenges questionable accounting adjustments; ensures full disclosure of uncertainties. | **Governance Authority.** Can block non-compliant proposed recommendations from reaching owner. |
| **20. Sustainability & Long-Term Financial Risk Office** | Evaluate resource efficiency, carbon regulatory exposure, energy cost volatility, and long-term resilience. | Energy/utility bills, supply chain geographic data, regulatory carbon policy timelines. | `EnergyCostSensitivityModel`, `ResourceEfficiencyTracker`, `CarbonCostEstimator`. | Assesses long-term regulatory compliance costs and sustainable operating efficiencies. | **Advisory.** Evaluates long-term operational resilience and risk mitigation. |

---

## 4. Key Architectural Invariants Established

1. **One Authoritative Financial Source of Truth:** All 20 offices query and validate against the same canonical double-entry general ledger in PostgreSQL. No specialist maintains private or disconnected accounting books.
2. **Deterministic Computation Precedence:** 100% of arithmetic, journal balancing, financial statement compilation, DCF mathematics, and tax calculations run in deterministic Python/C libraries. Large Language Models (LLMs) are restricted to qualitative interpretation, narrative synthesis, and framing.
3. **Evidence-Grounded Reasoning:** Every assertion made by any office must reference a primary key in `finance_journal_entries`, `finance_invoices`, `sales`, `audit_events`, or a registered primary knowledge source.
4. **Data Sufficiency Gating:** When underlying transaction history is inadequate, advanced analytical models refuse execution and return explicit data requirement notices rather than fabricating estimates.
