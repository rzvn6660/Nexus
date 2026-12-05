# NEXUS Finance Brain — Accounting Integrity & Ledger Control Specification

**Document Reference:** `NEXUS-FB-VAL-02`  
**Classification:** Canonical Accounting Controls & Integration Specification  
**Status:** Approved Architectural Blueprint & Verification Freeze  
**Author:** Chief Financial Systems Engineer & Principal Enterprise Systems Reviewer  

---

## 1. Accounting Integrity Beyond Balanced Journals

A core finding of the independent review is that **a balanced journal entry ($\sum \text{Debits} = \sum \text{Credits}$) is a necessary condition for accounting correctness, but it is not a sufficient condition**.

A journal entry can balance perfectly while being completely invalid:
- **Misclassification:** Debiting an operational expense instead of capitalizing a long-term asset (e.g. classifying store fit-out as repairs artificially reduces current-period EBITDA).
- **Temporal Distortion:** Posting a transaction into an incorrect period or fiscal year (violates the IFRS matching principle and distorts periodic earnings).
- **Duplicate Insertion:** Posting the same balanced invoice twice inflates both receivables and revenues without triggering a debit/credit error.
- **Omission of Obligations:** Failing to record an accrued liability (e.g. unbilled utility charges or earned employee bonuses) leaves the remaining books in balance while understating liabilities.

To establish authentic financial truth, Finance Brain enforces a **Ten-Point Accounting Integrity Control Framework**:

```mermaid
flowchart TD
    subgraph Control_Framework ["Ten-Point Accounting Integrity Control Framework"]
        C1["1. Account Classification & Normal Balance Check"]
        C2["2. Mathematical Balancing Check (Debits = Credits)"]
        C3["3. Period State Validation (Status = OPEN)"]
        C4["4. Source Transaction Linkage & Completeness"]
        C5["5. Idempotency & Duplicate Fingerprint Check"]
        C6["6. Currency & Official Rate Provenance Check"]
        C7["7. Posting Authorization Verification"]
        C8["8. Sub-Ledger Reconciliation (AR/AP/Inventory)"]
        C9["9. Bank Reconciliation Certification"]
        C10["10. Opening Balance Reconciled Audit Status"]
    end

    C1 & C2 & C3 & C4 & C5 & C6 & C7 & C8 & C9 & C10 --> AUTHORITATIVE["Authoritative Financial Statement Generation"]
```

---

## 2. Journal Entry Lifecycle & State Machine

Every journal entry in `finance_journal_entries` transitions through a strictly enforced state lifecycle:

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Entry Created (Bridge or Manual)
    DRAFT --> VALIDATED: Automated Pre-Flight Checks Passed
    DRAFT --> REJECTED: Integrity Validation Failed
    VALIDATED --> POSTED: Authorized Owner / Finance Lead Posting
    POSTED --> REVERSAL_STAGED: Owner Requests Correction
    REVERSAL_STAGED --> REVERSED: Compensating Reversal Entry Posted
    REVERSED --> [*]
```

### State Definitions & Mutation Rules
1. **`DRAFT` (Initial State):**
   - Vouchers can be modified or deleted.
   - Debits and credits may be unbalanced during active manual compilation.
   - Draft entries are strictly excluded from General Ledger balances, Trial Balances, and Financial Statements.
2. **`VALIDATED` (Pre-Flight Cleared):**
   - Automated controls verify that:
     - $\sum \text{Functional Debits} \equiv \sum \text{Functional Credits}$ (exact equality).
     - Every line references an active `finance_accounts` record belonging to the same `business_id`.
     - Target `period_id` has status `OPEN`.
     - Valid source transaction reference exists (for bridge-generated entries).
   - Validated entries cannot be edited without reverting to `DRAFT`.
3. **`POSTED` (Committed Financial Truth):**
   - Can **never** be edited, modified, or deleted by any user or application API.
   - PostgreSQL trigger `fn_verify_journal_entry_balance()` fires and locks the entry.
   - Contributes directly to Account Balances, Trial Balances, P&L, Balance Sheet, and Cash Flow Statements.
4. **`REVERSED` (Compensated State):**
   - When an error in a posted entry is corrected, the original entry's status transitions to `REVERSED`.
   - The original entry is **preserved intact**.
   - A new journal entry of type `REVERSAL` is automatically generated and posted, with functional debits and credits exactly swapped, referencing `reversal_of_entry_id`.

---

## 3. The Operational POS-to-Ledger Bridge

The operational sales engine in NEXUS operates on flat tables (`sales`, `sale_items`, `products`, `customers`). The POS-to-Ledger Bridge is an **auditable, idempotent, non-destructive bridge** that transforms commercial events into double-entry accounting records:

```mermaid
flowchart TD
    subgraph Operational_Layer ["Operational Sales Layer (Preserved)"]
        SALE["sales record\n(subtotal, tax, discount, total)"]
        ITEMS["sale_items records\n(quantity, unit_price, product_id)"]
        PROD["products record\n(unit_cost nullable via 027)"]
    end

    subgraph Bridge_Engine ["NEXUS POS-to-Ledger Bridge"]
        IDEMP{"Idempotency Gate\nHas pos_sale_{id} posted?"}
        RULES["Account Mapping Rules Engine"]
        COGS_CHECK{"Are all items costed?\n(unit_cost IS NOT NULL)"}
    end

    subgraph GL_Layer ["Canonical General Ledger"]
        JV_SALES["Sales Journal Voucher\n(Dr Cash, Dr Discount, Cr Revenue, Cr Tax)"]
        JV_COGS["COGS Journal Voucher\n(Dr COGS, Cr Inventory Asset)"]
        SUSPENSE["Uncosted Suspense Queue\n(Pending Vendor Cost Input)"]
    end

    SALE & ITEMS & PROD --> IDEMP
    IDEMP -->|Already Posted| SKIP["Log Duplicate Event & Return Existing JV"]
    IDEMP -->|New Event| RULES
    RULES --> JV_SALES
    RULES --> COGS_CHECK
    COGS_CHECK -->|100% Costed| JV_COGS
    COGS_CHECK -->|Missing Costs| SUSPENSE
```

### 3.1 Idempotency & Duplicate Prevention
- **Idempotency Key:** Every bridge-generated journal entry derives its `source_reference_id` deterministically:
  $$\text{source\_reference\_id} = \text{"pos\_sale\_"} + \text{sale.id}$$
- **Duplicate Check:** Prior to staging, the bridge queries `finance_journal_entries` for an existing matching `source_reference_id` within the business. If found, ingestion terminates without creating redundant entries.

### 3.2 Standard Commercial Posting Blueprint
For a completed commercial sale:
- **Debit:** Cash / Payment Gateway Clearing (`Account 1010`) for `sale.total_amount`.
- **Debit:** Customer Promotional Discounts Allowed (`Account 4110`) for `sale.discount_amount`.
- **Credit:** Gross Merchandise Sales (`Account 4010`) for `sale.subtotal`.
- **Credit:** Sales Tax / VAT Output Payable (`Account 2210`) for `sale.tax_amount`.
$$\text{total\_amount} + \text{discount\_amount} = \text{subtotal} + \text{tax\_amount} \quad \text{[EXACT BALANCE ENFORCED]}$$

### 3.3 Inventory & COGS Treatment (Preserving Migration 027)
1. **Fully Costed Sales:**
   If all products in `sale_items` have non-null `unit_cost`:
   $$\text{Total COGS} = \sum_{i} \left(\text{quantity}_i \times \text{unit\_cost}_i\right)$$
   - **Debit:** Cost of Goods Sold (`Account 5010`) for $\text{Total COGS}$.
   - **Credit:** Merchandise Inventory Asset (`Account 1210`) for $\text{Total COGS}$.
2. **Partially or Completely Uncosted Sales:**
   - If one or more items have `unit_cost IS NULL` (as established by Migration 027), **no zero-cost COGS journal is created**.
   - The sales revenue voucher posts normally.
   - The COGS voucher is diverted to the `UNCOSTED_INVENTORY_HOLD` queue.
   - The financial reporting engine reports Gross Profit and Gross Margin as `"Unavailable — cost data required"`.

### 3.4 Refunds and Cancellations
When a sale status changes to `refunded` or `cancelled`:
- If unposted, the draft journal is discarded.
- If already posted, the bridge creates a dedicated `REFUND` journal entry:
  - **Debit:** Sales Returns & Allowances (`Account 4120`) for returned subtotal.
  - **Debit:** Sales Tax / VAT Output Payable (`Account 2210`) for refunded tax.
  - **Credit:** Cash / Gateway Refund Clearing (`Account 1010`) for total cash returned.
  - If merchandise was returned to inventory in sellable condition:
    - **Debit:** Merchandise Inventory Asset (`Account 1210`) for original cost.
    - **Credit:** Cost of Goods Sold (`Account 5010`) for original cost.

---

## 4. Owner-Controlled Opening Balance Onboarding Procedure

A newly onboarded business cannot generate meaningful balance sheets without establishing an opening financial position. Finance Brain establishes an owner-controlled, auditable **Opening Balance Wizard**:

```mermaid
sequenceDiagram
    autonumber
    actor Owner as Business Owner
    participant Wizard as Opening Balance Wizard
    participant Validator as Trial Balance Validator
    participant Ledger as Canonical General Ledger
    participant Audit as Governance Audit Trail

    Owner->>Wizard: Enter Opening Balances as of Cutover Date (e.g. 2025-01-01)
    Note over Wizard: Cash, Bank, Inventory, AR, AP, Fixed Assets, Debt, Equity
    Wizard->>Validator: Verify Double-Entry Equality (Debits = Credits)
    alt Debits != Credits
        Validator-->>Wizard: Report Variance (Unbalanced by AED X)
        Wizard-->>Owner: Require Balancing Entry (e.g. Owner Capital or Retained Earnings)
    else Debits == Credits
        Validator-->>Wizard: Validation Passed
        Wizard-->>Owner: Request Documentary Evidence Upload (Bank Statement, Asset Register)
        Owner->>Wizard: Attach Source Verification Evidence & Confirm
        Wizard->>Ledger: Post Genesis Journal Voucher (JV-OPENING-0001)
        Wizard->>Audit: Record Immutable Opening Balance Certification Event
        Ledger-->>Owner: Opening Financial Position Established & Certified
    end
```

### Required Opening Balance Accounts & Evidence Documentation

| Balance Sheet Element | Opening Ledger Account | Normal Balance | Mandatory Documentary Evidence Required |
| :--- | :--- | :--- | :--- |
| **Operating Bank Balance** | `1000 Operating Bank Account` | Debit | Official bank statement as of cutover date showing ending balance. |
| **Petty Cash on Hand** | `1020 Petty Cash` | Debit | Physical cash count certificate signed by business owner. |
| **Accounts Receivable** | `1100 Trade Debtors` | Debit | Detailed customer aging list with individual outstanding invoice balances. |
| **Merchandise Inventory** | `1210 Finished Goods Inventory` | Debit | Physical stocktake valuation sheet with unit purchase costs. |
| **Fixed Assets (PP&E)** | `1500 Store Fixtures & Equipment` | Debit | Fixed asset register showing historical cost and acquisition dates. |
| **Accumulated Depreciation** | `1700 Accumulated Depreciation` | Credit | Historical depreciation schedule supporting net book value. |
| **Accounts Payable** | `2000 Trade Creditors` | Credit | Detailed vendor ledger with outstanding bill numbers and due dates. |
| **Bank Loans / Debt** | `2500 Bank Term Loan` | Credit | Bank sanction letter or debt agreement showing outstanding principal. |
| **Paid-in Share Capital** | `3000 Share Capital` | Credit | Trade license / Memorandum of Association showing legal capital. |
| **Retained Earnings (Historical)**| `3200 Historical Retained Earnings`| Credit / Debit | Prior year audited financial statements or tax returns (balancing plug). |

### Financial Statement Authoritative Gate
Until the Opening Balance procedure is executed and verified:
- Balance Sheet displays a prominent audit warning: `[UNBALANCED OPENING POSITION — EQUITY UNRECONCILED]`.
- Income Statement (P&L) can report operational sales and expenses, but Return on Equity (ROE) and Return on Assets (ROA) metrics are disabled.
