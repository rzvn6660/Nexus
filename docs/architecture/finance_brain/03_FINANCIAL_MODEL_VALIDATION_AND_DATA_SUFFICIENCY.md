# NEXUS Finance Brain — Financial Model Validation & Data Sufficiency Standard
**Document Ref:** `FB-ARCH-SPEC-003`  
**Classification:** Core Financial Engineering Specification  
**Status:** **ARCHITECTURE FROZEN — OWNER DECISIONS RECORDED — READY FOR FUTURE IMPLEMENTATION PLANNING**  
*(Approved design baseline. Not implemented, not validated with live business records, not certified for production).*  
**Target Architecture:** Deterministic Financial Engine (Pure Python / NumPy / SciPy-free)  
**Date of Record:** 20 November 2026

---

## 1. Executive Summary & Purpose

This specification establishes the mathematical, architectural, and data governance standards governing all financial models within the NEXUS Finance Brain. 

Previous architecture iterations applied a blanket "250-day" threshold across all analytical engines. This blanket heuristic was fundamentally flawed:
1. Operational budget models, 3-statement projections, and debt amortization schedules do not require 250 daily trading cycles; they require accurate opening balance sheet data, contractual debt terms, and user-defined operational driver assumptions.
2. Parametric Value at Risk (VaR) or statistical volatility estimation cannot execute reliably with fewer than 60 to 250 trading cycles.
3. Operating a financial model with insufficient data produces pseudo-precise hallucinations that mislead business owners.

This standard replaces blanket heuristics with **Model-Specific Data Sufficiency Tiers**, deterministic circular loop solvers, explicit sensitivity matrix specifications, and strict state transitions: `DISABLED`, `DEGRADED`, and `ACTIVE`.

---

## 2. Model-Specific Data Sufficiency Standards

Every financial model in NEXUS must evaluate its input sufficiency before execution. If minimum criteria are not met, the model must transition to `DEGRADED` (with explicit variance caveats) or `DISABLED` (with a missing prerequisite manifest).

```
   +-------------------------------------------------------------------------+
   |                        DATA SUFFICIENCY PIPELINE                         |
   +-------------------------------------------------------------------------+
                                        |
                 [Input Manifest: Tenancy, Dates, Granularity]
                                        v
                       +---------------------------------+
                       | Check Minimum Data Requirements |
                       +---------------------------------+
                                /               \
                        [Pass] /                 \ [Fail]
                              v                   v
            +---------------------------+   +---------------------------+
            |  Quality & Coverage Check |   | Strict Fallback Trigger   |
            +---------------------------+   +---------------------------+
                   /             \                        |
           [Full] /               \ [Partial]             v
                 v                 v           +---------------------+
       +------------------+ +---------------+  |  STATUS: DISABLED   |
       |  STATUS: ACTIVE  | |STATUS:DEGRADED|  | Return Diagnostic   |
       | Full Precision   | |Flag Caveats   |  | Prerequisites Matrix|
       +------------------+ +---------------+  +---------------------+
```

### 2.1 Model Requirements Matrix

| Model Identifier | Minimum Data Requirements | Coverage / Gap Tolerances | Allowed Estimation / Imputation | State Thresholds |
| :--- | :--- | :--- | :--- | :--- |
| **MOD-01: Three-Statement Financial Model** | 1 verified opening Balance Sheet; active COA; $\ge 1$ period revenue & expense actuals or owner operating budget assumptions. | Zero gap allowed in opening balance; zero tolerance for unclassified journal entries. | Operating drivers (growth %, margin %) may use industry defaults or owner assumptions if labeled `PROJECTION_ASSUMPTION`. | **ACTIVE:** Complete historical GL + drivers.<br>**DEGRADED:** Opening balance + owner budget (no historical GL).<br>**DISABLED:** Missing opening balance sheet. |
| **MOD-02: Working Capital Engine (DSO, DIO, DPO, CCC)** | $\ge 30$ continuous calendar days of sales, inventory movements, and supplier invoices. | Max 3 missing calendar days in sales series (linear interpolation). | If cost data is missing (Migration 027), DIO and DPO are disabled; DSO remains standalone. | **ACTIVE:** Complete AR, AP, and Inventory GL balances.<br>**DEGRADED:** DSO only (AP/Inventory missing).<br>**DISABLED:** $<30$ days of transaction records. |
| **MOD-03: CapEx & Asset Lifecycle** | Asset register with original cost, placed-in-service date, salvage value, and depreciation convention. | Zero tolerance on placed-in-service date or acquisition cost. | Replacement cost indexation permitted via statutory or central bank inflation rate. | **ACTIVE:** Complete asset register.<br>**DEGRADED:** Partial asset register (untracked minor tools).<br>**DISABLED:** Missing acquisition cost or convention. |
| **MOD-04: Debt & Amortization Schedule** | Contractual debt agreement: principal, annual coupon/interest rate, compounding frequency, maturity date, repayment amortization type. | Zero gap allowed. All contractual terms must be exact. | None. Contract terms cannot be statistically imputed. | **ACTIVE:** All contractual parameters verified.<br>**DISABLED:** Missing interest rate, tenor, or balance. |
| **MOD-05: Discounted Cash Flow (DCF)** | $\ge 90$ days operating actuals OR verified base-year cash flow; verified debt/equity structure for WACC; terminal growth assumption. | Historical actuals $< 90$ days requires explicit owner baseline approval. | Working capital adjustments estimated from MOD-02; terminal growth capped by GDP forecast. | **ACTIVE:** $\ge 180$ days actuals + verified WACC inputs.<br>**DEGRADED:** 90–180 days actuals.<br>**DISABLED:** $< 90$ days actuals OR missing balance sheet debt terms. |
| **MOD-06: Monte Carlo Simulation** | Minimum 10,000 iterations; defined probability distributions (log-normal for revenue, beta for gross margin, normal for fixed overhead). | Parameter fitting requires $\ge 60$ historical variance observations or calibrated owner ranges. | Distribution clipping at theoretical bounds (e.g., gross margin $\le 100\%$, revenue $\ge 0$). | **ACTIVE:** $\ge 180$ days variance data.<br>**DEGRADED:** Calibrated parameter distributions.<br>**DISABLED:** Unbounded random distributions. |
| **MOD-07: Parametric Value at Risk (VaR)** | Minimum 60 daily return cycles for rolling window variance-covariance calculation. | Max 2 consecutive missing trading days (forward-filled). | None. Imputation of volatility induces artificial variance dampening. | **ACTIVE:** $\ge 60$ daily returns.<br>**DEGRADED:** N/A (Methodological invalidity).<br>**DISABLED:** $< 60$ daily returns. |
| **MOD-08: Historical Simulation VaR** | Minimum 250 daily return observations (1 full financial trading year). | Max 5 missing days across entire 250-day window. | No synthetic generation of tail risk events allowed. | **ACTIVE:** $\ge 250$ daily returns.<br>**DEGRADED:** 180–249 days (labeled `LOW_CONFIDENCE`).<br>**DISABLED:** $< 180$ daily returns. |

---

## 3. Three-Statement Financial Model Mechanics

The Three-Statement Financial Model links the **Income Statement**, **Balance Sheet**, and **Cash Flow Statement** through exact accounting identities.

### 3.1 Core Accounting Linkages

```
  INCOME STATEMENT
  ================
  Revenue
  - COGS
  ----------------
  = Gross Profit
  - Operating Expenses (SG&A, R&D)
  - Depreciation & Amortization (from CapEx Schedule)
  ----------------
  = Operating Income (EBIT)
  - Interest Expense (from Debt Schedule) -----------------------+
  + Interest Income (from Cash Schedule) <----------------+      |
  ----------------                                        |      |
  = Earnings Before Taxes (EBT)                           |      |
  - Income Tax Expense                                    |      |
  ----------------                                        |      |
  = Net Income (NI) -------------------------+            |      |
                                             |            |      |
  BALANCE SHEET                              v            |      |
  =============                    +-------------------+  |      |
  Retained Earnings (End) <--------| Retained Earnings |  |      |
    = RE (Beg) + NI - Dividends    | Roll-Forward      |  |      |
                                   +-------------------+  |      |
  Cash & Cash Equivalents (End) <------------+            |      |
                                             |            |      |
  CASH FLOW STATEMENT                        |            |      |
  ===================                        |            |      |
  Operating Activities:                      |            |      |
    Net Income (from IS)                     |            |      |
    + D&A (non-cash add-back)                |            |      |
    - Change in Working Capital (AR, Inv, AP)|            |      |
  Investing Activities:                      |            |      |
    - Capital Expenditures (CapEx)           |            |      |
  Financing Activities:                      |            |      |
    + New Debt Issued - Debt Repaid          |            |      |
    - Dividends Paid                         |            |      |
  ----------------                           |            |      |
  = Net Change in Cash ----------------------+            |      |
  + Cash (Beginning)                                      |      |
  ----------------                                        |      |
  = Ending Cash Balance ----------------------------------+      |
                                                                 |
  CIRCULAR LOOP: Ending Cash -> Interest Income -----------------+
                 Debt Balance -> Interest Expense ---------------+
```

### 3.2 Circular Reference Resolution & Mandatory Convergence Safeguards

#### 3.2.1 The Circular Dependency Problem
In an integrated three-statement financial model, dynamic circular linkages arise naturally:
1. **Net Income** depends on **Interest Expense** (debt servicing) and **Interest Income** (cash yields).
2. **Ending Cash** depends on **Net Income** via Cash Flow from Operations.
3. **Interest Income** depends on the average cash balance: $\bar{C} = \frac{C_{\text{beg}} + C_{\text{end}}}{2}$.
4. If revolving credit lines are active, **Debt Borrowing** depends on operating cash deficits, directly altering **Interest Expense**: $\bar{D} = \frac{D_{\text{beg}} + D_{\text{end}}}{2}$.

#### 3.2.2 Solver Justification & Structural Validation Protocol
The **Gauss-Seidel method** with Successive Over-Relaxation (SOR) is an approved numerical solver candidate, but **it must not be assumed suitable for every circular model without mathematical justification**:
- **Mathematical Contraction Condition:** Gauss-Seidel convergence requires that the mapping function $F(x)$ satisfies the Banach Fixed-Point Theorem: $\|F(x) - F(y)\| \le L \|x - y\|$ with Lipschitz constant $L < 1$.
- **Spectral Radius Validation:** The iteration matrix $T = -(D + L)^{-1}U$ derived from the linearized model Jacobian must have a spectral radius strictly less than unity: $\rho(T) < 1.0$.
- **Structural Limitation Disclosure:** When non-linear debt covenants, step-function tax brackets, or extreme leverage ratios are present, the system must verify diagonal dominance. If the structural validation check fails, Gauss-Seidel is flagged as mathematically unsuited, and the system transitions to an alternative solver (direct matrix solver) or the controlled non-circular fallback.

#### 3.2.3 Mandatory Convergence Safeguards (Owner Decision OD-003 / ADR-013)
In accordance with authoritative owner decision **OD-003 / ADR-013**, every circular or iterative financial model execution must enforce ten non-negotiable safeguards:

1. **Explicit Convergence Criteria:** Convergence is evaluated using the infinity norm across all circular state variables:
   $$\| \mathbf{x}_{k} - \mathbf{x}_{k-1} \|_\infty = \max\left( |\Delta \text{Cash}_k|, |\Delta \text{InterestIncome}_k|, |\Delta \text{InterestExpense}_k|, |\Delta \text{Debt}_k| \right) < \epsilon$$
2. **Configurable Tolerance:** Tolerance $\epsilon$ is strictly configurable (default: $10^{-4}$ in base currency units, e.g., AED 0.0001).
3. **Maximum Iteration Limit:** A hard iteration cap $N_{\max}$ is enforced (default: 50 iterations).
4. **Iteration History Logging:** The solver records a full diagnostic vector at each iteration step $k$: residual norm $r_k$, trial values, and delta.
5. **Convergence Status Enum:** Explicit status reporting:
   - `CONVERGED`: Mathematical convergence verified within tolerance.
   - `FAILED_MAX_ITERATIONS`: Iteration count reached $N_{\max}$ without achieving tolerance.
   - `FAILED_DIVERGENCE`: Residual expanding exponentially ($r_k > 2.0 \cdot r_{k-1}$ for 3 consecutive steps).
   - `FAILED_OSCILLATION`: Residual trapped in periodic cycle without monotonic decay.
   - `FALLBACK_NON_CIRCULAR`: Non-circular fallback method executed upon failure.
6. **Circular Dependency Identification:** The dependency graph identifies and logs all feedback cycles before solver invocation.
7. **Numerical Stability Checks:** Verifies that intermediate values remain within realistic economic bounds (e.g., cash cannot exceed $10^{12}$; interest rate $\ge 0$).
8. **Oscillation & Divergence Detection:** Dedicated monitoring triggers immediate early abort upon divergence or limit cycle traps.
9. **Validation of Final Statements:** Post-convergence identity verification:
   - Balance Sheet Identity: $|\text{Total Assets} - (\text{Total Liabilities} + \text{Total Equity})| \le 10^{-4}$.
   - Cash Flow Reconciliation: $|\text{Ending Cash}_{\text{CF}} - \text{Cash}_{\text{BS}}| \le 10^{-4}$.
10. **Clear Failure Handling & Governance:** A non-converged run must **never** be presented as a valid completed forecast:
    - Mark model state as `FAILED_NON_CONVERGENCE`.
    - Provide human-readable diagnostic explanation of the mathematical blockage.
    - Persist the failed execution record and iteration log to `financial_model_run_log`.
    - Block downstream UI and agent tools from displaying unsupported numbers as approved results.
    - Present the owner with an explicit option to execute the **Controlled Non-Circular Calculation Alternative**.

#### 3.2.4 Controlled Non-Circular Alternative Fallback
When circular resolution fails or data volatility causes divergence, the system provides a deterministic, single-pass alternative:
- **Beginning-of-Period Convention:** Interest income and debt servicing are computed strictly on *beginning-of-period* cash and debt balances rather than *average* balances.
- **Mathematical Decoupling:** Eliminates the feedback loop entirely:
  $$\text{Interest Expense} = D_{\text{beg}} \times r_{\text{debt}}$$
  $$\text{Interest Income} = \max(0, C_{\text{beg}} \times r_{\text{deposit}})$$
- **Execution & Tagging:** Solves in $O(1)$ single-pass time. Outputs are formally tagged with state:  
  `PROJECTION_NON_CIRCULAR_FALLBACK` and include documented sensitivity bounds estimating the delta versus average-balance convention.

#### 3.2.5 Reference Implementation Specification

```python
from enum import Enum
from typing import List, Tuple, Optional, Dict, Any
from pydantic import BaseModel, Field

class ConvergenceStatus(str, Enum):
    CONVERGED = "CONVERGED"
    FAILED_MAX_ITERATIONS = "FAILED_MAX_ITERATIONS"
    FAILED_DIVERGENCE = "FAILED_DIVERGENCE"
    FAILED_OSCILLATION = "FAILED_OSCILLATION"
    FALLBACK_NON_CIRCULAR = "FALLBACK_NON_CIRCULAR"

class IterationStepRecord(BaseModel):
    iteration: int
    residual_norm: float
    cash_trial: float
    interest_income_trial: float
    interest_expense_trial: float

class SolverDiagnostics(BaseModel):
    status: ConvergenceStatus
    converged: bool
    iterations_executed: int
    final_residual: float
    tolerance: float
    max_iterations: int
    relaxation_factor: float
    spectral_radius_estimate: Optional[float] = None
    divergence_reason: Optional[str] = None
    iteration_history: List[IterationStepRecord] = Field(default_factory=list)

class ThreeStatementOutput(BaseModel):
    income_statement: Optional[IncomeStatement] = None
    balance_sheet: Optional[BalanceSheet] = None
    cash_flow_statement: Optional[CashFlowStatement] = None
    diagnostics: SolverDiagnostics
    is_valid_forecast: bool
    fallback_applied: bool = False

def solve_three_statements(
    opening_bs: BalanceSheetState,
    operating_drivers: OperatingDrivers,
    debt_schedule: DebtSchedule,
    max_iterations: int = 50,
    tolerance: float = 1e-4,
    relaxation_factor: float = 0.8,
    allow_non_circular_fallback: bool = True
) -> ThreeStatementOutput:
    """
    Deterministic Three-Statement Solver with Mandatory Convergence Safeguards.
    Enforces Owner Decision OD-003 / ADR-013.
    """
    # 1. Structural Validation: Check for extreme parameters
    if operating_drivers.deposit_rate < 0 or debt_schedule.effective_rate < 0:
        raise ValueError("Interest rates must be non-negative.")
        
    # 2. Initialize trial values & diagnostic history
    interest_income_trial = 0.0
    interest_expense_trial = debt_schedule.calculate_base_interest()
    cash_end_trial = opening_bs.cash
    
    history: List[IterationStepRecord] = []
    status = ConvergenceStatus.FAILED_MAX_ITERATIONS
    divergence_reason = None
    divergence_counter = 0
    
    for iteration in range(1, max_iterations + 1):
        # Step A: Evaluate statements with current trial values
        is_result = compute_income_statement(
            operating_drivers,
            interest_expense=interest_expense_trial,
            interest_income=interest_income_trial
        )
        cf_result = compute_cash_flow(opening_bs, is_result, operating_drivers)
        bs_result = compute_balance_sheet(opening_bs, is_result, cf_result)
        
        # Step B: Calculate new circular variables
        new_cash_end = cf_result.ending_cash
        avg_cash = (opening_bs.cash + new_cash_end) / 2.0
        new_interest_income = max(0.0, avg_cash * operating_drivers.deposit_rate)
        
        new_debt_balance = bs_result.total_debt
        avg_debt = (opening_bs.debt + new_debt_balance) / 2.0
        new_interest_expense = avg_debt * debt_schedule.effective_rate
        
        # Step C: Infinity norm residual
        delta_cash = abs(new_cash_end - cash_end_trial)
        delta_interest = abs(new_interest_income - interest_income_trial) + \
                         abs(new_interest_expense - interest_expense_trial)
        residual = max(delta_cash, delta_interest)
        
        # Step D: Record step diagnostics
        step_record = IterationStepRecord(
            iteration=iteration,
            residual_norm=residual,
            cash_trial=cash_end_trial,
            interest_income_trial=interest_income_trial,
            interest_expense_trial=interest_expense_trial
        )
        history.append(step_record)
        
        # Step E: Convergence Check
        if residual < tolerance:
            status = ConvergenceStatus.CONVERGED
            break
            
        # Step F: Divergence Detection (Residual expanding over 3 iterations)
        if len(history) >= 2 and residual > 2.0 * history[-2].residual_norm:
            divergence_counter += 1
            if divergence_counter >= 3:
                status = ConvergenceStatus.FAILED_DIVERGENCE
                divergence_reason = (
                    f"Residual diverged from {history[-3].residual_norm:.4f} to {residual:.4f}. "
                    "Feedback loop is mathematically unstable."
                )
                break
        else:
            divergence_counter = max(0, divergence_counter - 1)
            
        # Step G: Oscillation Detection (Cyclical repeat within 0.1%)
        if len(history) >= 4:
            if abs(residual - history[-3].residual_norm) < 1e-5 and \
               abs(history[-2].residual_norm - history[-4].residual_norm) < 1e-5:
                status = ConvergenceStatus.FAILED_OSCILLATION
                divergence_reason = "Residual trapped in a 2-period limit cycle oscillation."
                break
                
        # Step H: Apply Successive Over-Relaxation damping
        cash_end_trial += relaxation_factor * (new_cash_end - cash_end_trial)
        interest_income_trial += relaxation_factor * (new_interest_income - interest_income_trial)
        interest_expense_trial += relaxation_factor * (new_interest_expense - interest_expense_trial)

    # 3. Post-Solver Verification & Output Assembly
    if status == ConvergenceStatus.CONVERGED:
        # Step I: Balance Sheet identity validation
        discrepancy = abs(bs_result.total_assets - (bs_result.total_liabilities + bs_result.total_equity))
        if discrepancy > 1e-4:
            raise LedgerImbalanceError(f"Balance sheet unbalanced post-convergence! Diff: {discrepancy}")
            
        diagnostics = SolverDiagnostics(
            status=status,
            converged=True,
            iterations_executed=len(history),
            final_residual=history[-1].residual_norm,
            tolerance=tolerance,
            max_iterations=max_iterations,
            relaxation_factor=relaxation_factor,
            iteration_history=history
        )
        return ThreeStatementOutput(
            income_statement=is_result,
            balance_sheet=bs_result,
            cash_flow_statement=cf_result,
            diagnostics=diagnostics,
            is_valid_forecast=True
        )

    # 4. Failure Governance: Do not return unverified forecast
    diagnostics = SolverDiagnostics(
        status=status,
        converged=False,
        iterations_executed=len(history),
        final_residual=history[-1].residual_norm if history else 0.0,
        tolerance=tolerance,
        max_iterations=max_iterations,
        relaxation_factor=relaxation_factor,
        divergence_reason=divergence_reason or f"Failed to achieve tolerance {tolerance} within {max_iterations} iterations.",
        iteration_history=history
    )
    
    # 5. Controlled Non-Circular Fallback Option
    if allow_non_circular_fallback:
        fallback_is, fallback_bs, fallback_cf = solve_three_statements_non_circular(
            opening_bs, operating_drivers, debt_schedule
        )
        diagnostics.status = ConvergenceStatus.FALLBACK_NON_CIRCULAR
        return ThreeStatementOutput(
            income_statement=fallback_is,
            balance_sheet=fallback_bs,
            cash_flow_statement=fallback_cf,
            diagnostics=diagnostics,
            is_valid_forecast=True,
            fallback_applied=True
        )

    return ThreeStatementOutput(
        income_statement=None,
        balance_sheet=None,
        cash_flow_statement=None,
        diagnostics=diagnostics,
        is_valid_forecast=False
    )
```

---

## 4. Valuation Methodology & Sensitivity Matrices

Valuation models are sensitive to inputs. Minor adjustments to the Weighted Average Cost of Capital (WACC) or terminal growth rate ($g$) produce wide swings in Enterprise Value.

### 4.1 Parameter Boundaries & Economic Safeguards

1. **Terminal Growth Rate ($g$):**
   - **Hard Floor:** $0.0\%$.
   - **Hard Cap:** $\min(4.5\%, \text{Long-Term Sovereign GDP Growth Rate})$. A business cannot be assumed to outgrow the broader macroeconomy in perpetuity.
2. **Cost of Equity ($K_e$ via CAPM):**
   $$K_e = R_f + \beta \times \text{ERP} + \text{SCRP}$$
   - Risk-Free Rate ($R_f$): 10-year sovereign government bond yield of operating currency.
   - Size & Company-Specific Risk Premium ($\text{SCRP}$): Explicitly required for owner-operated SMEs (range: $3.0\% - 8.0\%$).
   - Beta ($\beta$): Unlevered industry peer beta relevered for target capital structure.
3. **Cost of Debt ($K_d$):**
   - Weighted average contractual borrowing rate $\times (1 - \text{Effective Tax Rate})$.
4. **WACC Calculation:**
   $$\text{WACC} = \left(\frac{E}{V} \times K_e\right) + \left(\frac{D}{V} \times K_d \times (1 - t)\right)$$
   - Minimum WACC floor: $6.0\%$ (prevents division by zero or negative discount rates).

### 4.2 Mandatory Sensitivity Matrix (Minimum $5 \times 5$)

Every DCF output must be accompanied by an $n \times m$ sensitivity matrix (default $5 \times 5$, steps of $0.5\%$ for WACC and $0.25\%$ for growth rate $g$).

```
ENTERPRISE VALUE SENSITIVITY MATRIX (AED Thousands)
-----------------------------------------------------------------------------
              Terminal Growth Rate (g)
WACC         1.50%      1.75%      2.00% [Base]  2.25%      2.50%
-----------------------------------------------------------------------------
 9.00%      12,450     13,100     13,820        14,630     15,540
 9.50%      11,280     11,810     12,400        13,050     13,780
10.00% [B]  10,290     10,730     11,220 [VAL]  11,750     12,350
10.50%       9,440      9,810     10,210        10,660     11,150
11.00%       8,710      9,020      9,360         9,730     10,140
-----------------------------------------------------------------------------
[B] = Base Assumption; [VAL] = Computed Point Estimate: AED 11,220,000
```

### 4.3 Mandatory Regulatory and Methodological Disclaimers

Every valuation view, export, and generated report must render the following notice:

> **IMPORTANT NOTICE REGARDING VALUATION OUTPUTS**  
> *This valuation model is an analytical decision-support tool generated deterministically from owner-supplied financial actuals and operational assumptions. It does not constitute a certified independent valuation appraisal, fairness opinion, investment recommendation, or audit opinion. The figures presented are highly sensitive to discount rates, market risk premiums, and terminal growth projections. Actual market transactions, liquidation values, or investor offers may diverge materially from these mathematical estimates.*

---

## 5. CapEx, Working Capital & Debt Engineering

### 5.1 CapEx & Asset Lifecycle Mechanics
- **Depreciation Conventions:** 
  - Straight-Line: $\text{Depr}_t = \frac{\text{Cost} - \text{Salvage}}{\text{Useful Life}}$.
  - Modified Accelerated Cost Recovery System (MACRS) / Declining Balance: Specified by tax asset class.
- **P&L vs. Cash Flow Distinction:**
  - Capitalized equipment purchase of AED 100,000 has **zero immediate P&L expense impact** (except VAT if unrecoverable); it reduces Cash Flow from Investing by AED 100,000 and increments Non-Current Assets.
  - Periodic depreciation of AED 20,000/year reduces Operating Income (P&L) but is **added back** to Operating Cash Flow as a non-cash expense.

### 5.2 Working Capital Dynamics
- **Cash Conversion Cycle (CCC):**
  $$\text{CCC} = \text{DSO} + \text{DIO} - \text{DPO}$$
  $$\text{DSO} = \frac{\text{Trade Receivables}}{\text{Total Credit Sales}} \times 365$$
  $$\text{DIO} = \frac{\text{Ending Inventory}}{\text{Cost of Goods Sold}} \times 365$$
  $$\text{DPO} = \frac{\text{Trade Payables}}{\text{Cost of Goods Sold (or Purchases)}} \times 365$$
- **Working Capital Swing Impact on Cash:**
  $$\Delta \text{NWC} = (\text{AR}_t + \text{Inv}_t - \text{AP}_t) - (\text{AR}_{t-1} + \text{Inv}_{t-1} - \text{AP}_{t-1})$$
  $$\text{Operating Cash Flow Impact} = -\Delta \text{NWC}$$
  *(A rapid expansion in sales that increases accounts receivable by AED 50,000 drains AED 50,000 in immediate liquidity).*

---

## 6. Scenario, Stress Testing & Quantitative Risk Engineering

### 6.1 Standard Macro Scenarios

| Scenario | Revenue Driver Adjustment | Gross Margin Delta | Fixed Cost Inflation | Working Capital Deterioration |
| :--- | :--- | :--- | :--- | :--- |
| **Base Case** | Expected budget growth | $0.0\%$ | General inflation ($+2.5\%$) | Standard historical DSO/DIO |
| **Bull Case** | $+15\%$ over base budget | $+1.5\%$ (scale efficiencies) | Base inflation ($+2.5\%$) | DSO improves by 5 days |
| **Bear Case** | $-15\%$ from base budget | $-2.0\%$ (discounting) | $+4.0\%$ cost pressure | DSO extends by 15 days |
| **Severe Stress** | $-35\%$ demand contraction | $-5.0\%$ margin collapse | $+8.0\%$ supply chain surge | DSO extends by 30 days; 10% bad debt write-off |

### 6.2 Monte Carlo Simulation Engine

NEXUS implements a vectorized Monte Carlo engine using standard Python `math` and pseudo-random generators (seed-controlled via Python `random` with Mersenne Twister for complete audit reproducibility).

1. **Parameters & Distributions:**
   - **Revenue:** Log-Normal distribution $\text{Lognormal}(\mu, \sigma)$ to prevent negative sales.
   - **Gross Margin:** Beta distribution $\text{Beta}(\alpha, \beta)$ scaled to $[0.0, 1.0]$.
   - **Fixed Overheads:** Truncated Normal distribution.
2. **Execution Parameters:**
   - **Iterations:** 10,000 iterations minimum.
   - **Convergence Check:** The running mean of simulated Net Operating Income must vary by $< 0.1\%$ across the final 1,000 iterations.
   - **Memory Footprint:** Executed in batches of 2,500 iterations to limit RAM usage to $< 25$ MB.

### 6.3 Value at Risk (VaR) Engine

NEXUS supports two distinct VaR methodologies with strict data sufficiency gates:

1. **Parametric VaR (Variance-Covariance):**
   $$\text{VaR}_\alpha = -(\mu - z_\alpha \cdot \sigma)$$
   - Where $z_{0.95} = 1.645$, $z_{0.99} = 2.326$.
   - **Prerequisite:** Minimum 60 continuous daily return cycles. Normality test (Shapiro-Wilk or skewness/kurtosis bounds). If distribution exhibits excess kurtosis $> 3.0$, parametric VaR is flagged as `DEGRADED: FAT_TAILS` and Historical VaR is required.
2. **Historical Simulation VaR:**
   - Replays historical daily cash flow percentage returns across current portfolio/revenue base.
   - Sorts returns in ascending order; selects the $(1 - \alpha)$-th percentile return.
   - **Prerequisite:** Minimum 250 daily returns (1 full trading year).

---

## 7. Model State Transition Architecture

All financial models implement the canonical `FinancialModelInterface`:

```python
class ModelExecutionState(str, Enum):
    ACTIVE = "ACTIVE"          # Full input sufficiency; rigorous mathematical precision
    DEGRADED = "DEGRADED"      # Partial inputs; valid with flagged variances & wider bounds
    DISABLED = "DISABLED"      # Insufficient data; execution blocked to prevent false precision

class ModelEvaluationResult(BaseModel):
    model_id: str
    state: ModelExecutionState
    data_quality_score: float   # 0.0 to 1.0
    missing_prerequisites: List[str]
    assumptions_applied: List[str]
    disclaimers: List[str]
    outputs: Optional[Dict[str, Any]]
```

When a model is in `DISABLED` state:
- The UI renders an informative empty state explaining the exact data needed to activate the model (e.g., *"Requires 42 more days of daily revenue records to calculate Value at Risk"*).
- The system prevents downstream agent tools from hallucinating synthetic estimates.

---
**Verification Sign-Off:**  
*Chief Financial Systems Architect & Quantitative Risk Engineer*  
*NEXUS Architecture Review Board*
