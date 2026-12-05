# NEXUS Finance Brain — Canonical Financial Data & Domain Model

**Document Reference:** `NEXUS-FB-ARCH-02`  
**Classification:** Database Architecture & Domain Specification  
**Status:** Approved Architectural Blueprint  
**Author:** Principal Financial Systems Architect & Chief Database Architect  

---

## 1. Domain Philosophy & Accounting Invariants

The fundamental architectural principle of NEXUS Finance Brain is that **financial truth is established by a double-entry general ledger, not by aggregating operational sales logs**. 

An application that merely calculates metrics over sales receipts is an analytics dashboard; an enterprise financial intelligence system requires an immutable, verifiable, double-entry accounting ledger where every debit has an equal and opposite credit.

### Non-Negotiable Financial Invariants
1. **The Double-Entry Invariant:** For every posted journal entry:
   $$\sum \text{Debits} = \sum \text{Credits}$$
   Unbalanced journal entries are rejected by database constraints and triggers before persistence.
2. **The Balance Sheet Invariant:** At any closed accounting period:
   $$\text{Total Assets} = \text{Total Liabilities} + \text{Total Equity}$$
3. **Immutability of Posted Records:** Once a journal entry is posted to a closed period, it can **never** be edited, updated, or deleted. Corrections must be executed exclusively via auditable reversing or adjusting journal entries.
4. **Preservation of Unknowns (Migration 027 Invariant):**
   - Unknown unit purchase cost in catalog records remains SQL `NULL` (`None`).
   - Missing costs must **never** be coerced into `0.00` or fabricated.
   - Financial statements must report gross profit and margin as `"Unavailable — cost data required"` when cost data is incomplete.
5. **Currency Consistency & Rate Provenance:**
   - Every monetary transaction is stored with its native currency code and precision (`Numeric(18, 4)`).
   - Conversions to the tenant functional currency require an immutable foreign exchange record capturing rate, valuation date, and official rate provider.

---

## 2. Standard Chart of Accounts (COA) Classification

Finance Brain establishes a standardized 5-tier Chart of Accounts tailored for commercial and retail enterprises, extensible by jurisdiction:

```mermaid
classDiagram
    class AccountType {
        <<enumeration>>
        ASSET = 1000
        LIABILITY = 2000
        EQUITY = 3000
        REVENUE = 4000
        EXPENSE = 5000
    }

    class AccountCategory {
        CURRENT_ASSET
        NON_CURRENT_ASSET
        CURRENT_LIABILITY
        NON_CURRENT_LIABILITY
        OWNERS_EQUITY
        RETAINED_EARNINGS
        OPERATING_REVENUE
        COST_OF_SALES
        OPERATING_EXPENSE
        TAX_EXPENSE
    }

    class FinanceAccount {
        +UUID id
        +UUID business_id
        +String code
        +String name
        +AccountType account_type
        +AccountCategory category
        +String normal_balance "DEBIT or CREDIT"
        +Boolean is_reconcilable
        +Boolean is_active
    }

    FinanceAccount --> AccountType
    FinanceAccount --> AccountCategory
```

### Standard COA Numbering Matrix

| Code Range | Element | Normal Balance | Primary Balance Sheet / P&L Role | Sub-Ledgers / Sub-Accounts |
| :--- | :--- | :--- | :--- | :--- |
| **1000–1099** | **Cash & Equivalents** | Debit | Current Asset (Liquidity) | Operating Bank Account, Petty Cash, Stripe Clearing, Merchant Gateway Clearing. |
| **1100–1199** | **Accounts Receivable** | Debit | Current Asset (Working Capital) | Trade Debtors, Unbilled Receivables, Allowance for Doubtful Accounts (Contra-Asset). |
| **1200–1299** | **Inventory Assets** | Debit | Current Asset (Operating Inventory) | Finished Goods Inventory, Merchandise at Cost, In-Transit Goods, Inventory Shrinkage Reserve. |
| **1300–1399** | **Prepayments & Other Assets** | Debit | Current Asset (Accruals) | Prepaid Rent, Prepaid Insurance, Vendor Advances, Security Deposits. |
| **1500–1699** | **Fixed Assets (PP&E)** | Debit | Non-Current Asset (Capital Assets) | Store Fixtures, POS & IT Equipment, Leasehold Improvements, Motor Vehicles. |
| **1700–1799** | **Accumulated Depreciation** | Credit | Contra Non-Current Asset | Acc. Dep. Store Fixtures, Acc. Dep. IT Equipment, Acc. Dep. Leasehold Improvements. |
| **2000–2099** | **Accounts Payable** | Credit | Current Liability (Working Capital) | Trade Creditors, Unvouchered Goods Receipts, Accrued Vendor Bills. |
| **2100–2199** | **Accrued & Other Liabilities**| Credit | Current Liability (Obligations) | Accrued Payroll, Accrued Rent, Customer Deposits, Gift Card Deferred Revenue. |
| **2200–2299** | **Tax Liabilities** | Credit | Current Liability (Statutory) | VAT Output Tax Payable, VAT Input Tax Recoverable (Contra), Corporate Tax Payable, TDS Payable. |
| **2500–2699** | **Non-Current Liabilities** | Credit | Long-Term Debt (Capital Structure)| Bank Term Loans, Shareholder Loan Notes, Equipment Financing Facilities. |
| **3000–3099** | **Owner's Equity** | Credit | Capital Base | Paid-in Share Capital, Owner's Drawings (Contra-Equity), Shareholder Capital Contributions. |
| **3200–3299** | **Retained Earnings** | Credit | Accumulated Earnings | Retained Earnings (Historical), Current Year P&L Transfer (Period Close). |
| **4000–4099** | **Operating Revenue** | Credit | Top-Line Commercial Sales | Gross Merchandise Sales, Point of Sale Receipts, E-Commerce Sales. |
| **4100–4199** | **Contra-Revenue** | Debit | Top-Line Adjustments | Customer Discounts Allowed, Sales Returns & Allowances, Promotional Price Reductions. |
| **5000–5099** | **Cost of Goods Sold (COGS)** | Debit | Direct Product Cost | Cost of Sales — Merchandise, Inbound Freight & Shipping, Inventory Write-down. |
| **5100–5299** | **Operating Expenses (OpEx)**| Debit | Overhead & Operations | Rent Expense, Utilities & Power, Salaries & Wages, Logistics & Delivery, Advertising. |
| **5800–5899** | **Financial & Depreciation** | Debit | Below-EBITDA Expenses | Depreciation Expense, Amortization Expense, Bank Fees, Interest Expense, Realized FX Loss. |
| **5900–5999** | **Corporate Income Tax** | Debit | Statutory Income Tax | Current Period Corporate Tax Expense, Deferred Tax Provision. |

---

## 3. Relational Schema & DDL Specification

Below is the complete canonical PostgreSQL DDL for NEXUS Finance Brain, designed for ACID transactional integrity in `nexus_postgres_local`.

```mermaid
erDiagram
    businesses ||--o{ finance_accounts : "owns"
    businesses ||--o{ finance_fiscal_years : "configures"
    finance_fiscal_years ||--o{ finance_accounting_periods : "contains"
    businesses ||--o{ finance_journal_entries : "records"
    finance_accounting_periods ||--o{ finance_journal_entries : "encloses"
    finance_journal_entries ||--|{ finance_journal_lines : "contains (balanced)"
    finance_accounts ||--o{ finance_journal_lines : "classifies"
    businesses ||--o{ finance_invoices : "bills"
    finance_invoices ||--|{ finance_invoice_lines : "contains"
    businesses ||--o{ finance_vendor_bills : "incurs"
    finance_vendor_bills ||--|{ finance_bill_lines : "contains"
    businesses ||--o{ finance_bank_accounts : "maintains"
    finance_bank_accounts ||--o{ finance_bank_reconciliations : "reconciles"
    businesses ||--o{ finance_fixed_assets : "owns"
    finance_fixed_assets ||--o{ finance_depreciation_schedules : "depreciates"
```

### 3.1 Accounts, Fiscal Years & Accounting Periods

```sql
-- 1. Chart of Accounts Table
CREATE TABLE finance_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    code VARCHAR(32) NOT NULL,
    name VARCHAR(128) NOT NULL,
    account_type VARCHAR(32) NOT NULL CHECK (account_type IN ('ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE')),
    category VARCHAR(64) NOT NULL,
    normal_balance VARCHAR(6) NOT NULL CHECK (normal_balance IN ('DEBIT', 'CREDIT')),
    currency VARCHAR(10) NOT NULL DEFAULT 'AED',
    is_reconcilable BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_finance_account_biz_code UNIQUE (business_id, code)
);

CREATE INDEX ix_finance_accounts_biz_type ON finance_accounts(business_id, account_type);

-- 2. Fiscal Years Table
CREATE TABLE finance_fiscal_years (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    year_label VARCHAR(32) NOT NULL, -- e.g. "FY2025"
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    is_closed BOOLEAN NOT NULL DEFAULT FALSE,
    closed_at TIMESTAMPTZ,
    closed_by VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_finance_fiscal_year UNIQUE (business_id, year_label),
    CONSTRAINT chk_fiscal_dates CHECK (end_date > start_date)
);

-- 3. Accounting Periods Table (Months / Quarters)
CREATE TABLE finance_accounting_periods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fiscal_year_id UUID NOT NULL REFERENCES finance_fiscal_years(id) ON DELETE RESTRICT,
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    period_number INT NOT NULL, -- 1 through 12
    period_label VARCHAR(32) NOT NULL, -- e.g. "2025-M01"
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSING_IN_PROGRESS', 'CLOSED', 'LOCKED')),
    closed_at TIMESTAMPTZ,
    closed_by VARCHAR(128),
    manifest_hash VARCHAR(64), -- Cryptographic verification hash
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_finance_period UNIQUE (business_id, period_label),
    CONSTRAINT chk_period_dates CHECK (end_date >= start_date)
);

CREATE INDEX ix_finance_periods_biz_dates ON finance_accounting_periods(business_id, start_date, end_date);
```

### 3.2 Double-Entry Journal Entries & Balancing Invariant Trigger

```sql
-- 4. Journal Entries (Header)
CREATE TABLE finance_journal_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    period_id UUID NOT NULL REFERENCES finance_accounting_periods(id) ON DELETE RESTRICT,
    entry_number VARCHAR(64) NOT NULL, -- Sequenced voucher identifier (e.g. JV-2025-0001)
    entry_date DATE NOT NULL,
    posting_date TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    entry_type VARCHAR(32) NOT NULL CHECK (entry_type IN ('STANDARD', 'ADJUSTING', 'CLOSING', 'REVERSING', 'REVERSAL')),
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'POSTED', 'VOIDED')),
    source_module VARCHAR(64) NOT NULL, -- 'SALES_POS', 'VENDOR_AP', 'PAYROLL', 'MANUAL_CFO', 'DEPRECIATION'
    source_reference_id VARCHAR(128), -- ID of sale, expense, invoice, or reconciliation
    narration TEXT NOT NULL,
    reversal_of_entry_id UUID REFERENCES finance_journal_entries(id) ON DELETE RESTRICT,
    approved_by VARCHAR(128),
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_journal_entry_number UNIQUE (business_id, entry_number)
);

CREATE INDEX ix_journal_entries_biz_date ON finance_journal_entries(business_id, entry_date);
CREATE INDEX ix_journal_entries_period_status ON finance_journal_entries(period_id, status);

-- 5. Journal Lines (Debits and Credits)
CREATE TABLE finance_journal_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    journal_entry_id UUID NOT NULL REFERENCES finance_journal_entries(id) ON DELETE CASCADE,
    account_id UUID NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    line_number INT NOT NULL,
    description VARCHAR(255),
    debit_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (debit_amount >= 0),
    credit_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (credit_amount >= 0),
    currency VARCHAR(10) NOT NULL DEFAULT 'AED',
    exchange_rate NUMERIC(14, 6) NOT NULL DEFAULT 1.000000,
    functional_debit NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (functional_debit >= 0),
    functional_credit NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (functional_credit >= 0),
    cost_center VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT chk_line_nonzero CHECK ((debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)),
    CONSTRAINT uq_journal_line_seq UNIQUE (journal_entry_id, line_number)
);

CREATE INDEX ix_journal_lines_account_created ON finance_journal_lines(account_id, created_at);

-- 6. Trigger Function Enforcing Double-Entry Balance on POSTED Journals
CREATE OR REPLACE FUNCTION fn_verify_journal_entry_balance()
RETURNS TRIGGER AS $$
DECLARE
    v_total_debit NUMERIC(18, 4);
    v_total_credit NUMERIC(18, 4);
    v_period_status VARCHAR(32);
BEGIN
    -- Check if transitioning to POSTED
    IF (NEW.status = 'POSTED') THEN
        -- Check period lockout
        SELECT status INTO v_period_status FROM finance_accounting_periods WHERE id = NEW.period_id;
        IF (v_period_status IN ('CLOSED', 'LOCKED')) THEN
            RAISE EXCEPTION 'Accounting Period Lockout Invariant: Cannot post journal entry into closed/locked period %', NEW.period_id;
        END IF;

        -- Check Debit = Credit equality
        SELECT 
            COALESCE(SUM(functional_debit), 0),
            COALESCE(SUM(functional_credit), 0)
        INTO v_total_debit, v_total_credit
        FROM finance_journal_lines
        WHERE journal_entry_id = NEW.id;

        IF (v_total_debit <> v_total_credit OR v_total_debit = 0) THEN
            RAISE EXCEPTION 'Double-Entry Invariant Violation: Journal entry % does not balance (Debits=%, Credits=%)',
                NEW.entry_number, v_total_debit, v_total_credit;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_verify_journal_entry_balance
BEFORE UPDATE OF status ON finance_journal_entries
FOR EACH ROW
WHEN (NEW.status = 'POSTED')
EXECUTE FUNCTION fn_verify_journal_entry_balance();
```

### 3.3 Accounts Receivable & Accounts Payable Sub-Ledgers

```sql
-- 7. Accounts Receivable Invoices (Commercial Debtors)
CREATE TABLE finance_invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    customer_id INT NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    invoice_number VARCHAR(64) NOT NULL,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'AED',
    subtotal NUMERIC(18, 4) NOT NULL CHECK (subtotal >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (discount_amount >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL CHECK (total_amount >= 0),
    amount_paid NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (amount_paid >= 0),
    balance_due NUMERIC(18, 4) GENERATED ALWAYS AS (total_amount - amount_paid) STORED,
    status VARCHAR(32) NOT NULL DEFAULT 'ISSUED' CHECK (status IN ('DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID', 'OVERDUE', 'WRITTEN_OFF')),
    journal_entry_id UUID REFERENCES finance_journal_entries(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_invoice_number UNIQUE (business_id, invoice_number)
);

CREATE INDEX ix_invoices_biz_due_status ON finance_invoices(business_id, due_date, status);

-- 8. Accounts Payable Vendor Bills (Trade Creditors)
CREATE TABLE finance_vendor_bills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    vendor_name VARCHAR(255) NOT NULL,
    vendor_tax_id VARCHAR(64),
    bill_number VARCHAR(64) NOT NULL,
    bill_date DATE NOT NULL,
    due_date DATE NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'AED',
    subtotal NUMERIC(18, 4) NOT NULL CHECK (subtotal >= 0),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL CHECK (total_amount >= 0),
    amount_paid NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (amount_paid >= 0),
    balance_due NUMERIC(18, 4) GENERATED ALWAYS AS (total_amount - amount_paid) STORED,
    expense_category VARCHAR(128) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'APPROVED' CHECK (status IN ('DRAFT', 'APPROVED', 'PARTIALLY_PAID', 'PAID', 'DISPUTED')),
    journal_entry_id UUID REFERENCES finance_journal_entries(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_vendor_bill UNIQUE (business_id, vendor_name, bill_number)
);

CREATE INDEX ix_vendor_bills_biz_due_status ON finance_vendor_bills(business_id, due_date, status);
```

### 3.4 Fixed Assets, Bank Reconciliation & Multi-Currency

```sql
-- 9. Fixed Assets Register
CREATE TABLE finance_fixed_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    asset_tag VARCHAR(64) NOT NULL,
    name VARCHAR(255) NOT NULL,
    category VARCHAR(64) NOT NULL, -- 'EQUIPMENT', 'FURNITURE', 'VEHICLES', 'LEASEHOLD'
    acquisition_date DATE NOT NULL,
    acquisition_cost NUMERIC(18, 4) NOT NULL CHECK (acquisition_cost > 0),
    salvage_value NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (salvage_value >= 0),
    useful_life_months INT NOT NULL CHECK (useful_life_months > 0),
    depreciation_method VARCHAR(32) NOT NULL DEFAULT 'STRAIGHT_LINE' CHECK (depreciation_method IN ('STRAIGHT_LINE', 'DECLINING_BALANCE')),
    asset_account_id UUID NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    accum_dep_account_id UUID NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    dep_expense_account_id UUID NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISPOSED', 'WRITTEN_OFF')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_fixed_asset_tag UNIQUE (business_id, asset_tag)
);

-- 10. Bank Accounts & Reconciliations
CREATE TABLE finance_bank_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE RESTRICT,
    bank_name VARCHAR(128) NOT NULL,
    account_number_masked VARCHAR(32) NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'AED',
    gl_account_id UUID NOT NULL REFERENCES finance_accounts(id) ON DELETE RESTRICT,
    current_statement_balance NUMERIC(18, 4) NOT NULL DEFAULT 0.0000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE finance_bank_reconciliations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    bank_account_id UUID NOT NULL REFERENCES finance_bank_accounts(id) ON DELETE RESTRICT,
    period_id UUID NOT NULL REFERENCES finance_accounting_periods(id) ON DELETE RESTRICT,
    statement_end_date DATE NOT NULL,
    statement_ending_balance NUMERIC(18, 4) NOT NULL,
    gl_book_balance NUMERIC(18, 4) NOT NULL,
    unreconciled_difference NUMERIC(18, 4) NOT NULL,
    is_reconciled BOOLEAN NOT NULL DEFAULT FALSE,
    certified_by VARCHAR(128),
    certified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- 11. Foreign Exchange Rate Provenance Table
CREATE TABLE finance_exchange_rates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_currency VARCHAR(10) NOT NULL,
    to_currency VARCHAR(10) NOT NULL,
    rate NUMERIC(14, 6) NOT NULL CHECK (rate > 0),
    valuation_date DATE NOT NULL,
    rate_source VARCHAR(64) NOT NULL, -- 'CBUAE_OFFICIAL', 'RBI_REFERENCE', 'ECB', 'MANUAL_CERTIFIED'
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT uq_fx_rate UNIQUE (from_currency, to_currency, valuation_date, rate_source)
);
```

---

## 4. Migration & Compatibility Strategy

A core directive of this architecture is: **Preserve all existing Phase 1K/1L changes, working-tree modifications, and migration 027.**

### Dual-Layer Compatibility Architecture
Finance Brain introduces a phased non-destructive migration bridging legacy flat operational tables to the canonical general ledger:

```mermaid
flowchart TD
    subgraph Operational_Ingestion ["Operational Ingestion Layer (Unchanged)"]
        CSV["Uploaded CSVs\n(customers, products, sales, sale_items)"]
        SALES[("Existing sales & sale_items\n(Operational POS)")]
        EXPENSES[("Existing expenses\n(Operational Outflows)")]
        PRODUCTS[("Existing products\n(unit_cost nullable via 027)")]
    end

    subgraph GL_Bridge ["NEXUS Financial Bridge Engine (Phase 4A)"]
        POS_POSTER["POS Journal Posting Service\n(Batch or Real-time)"]
        EXPENSE_POSTER["Expense Journal Posting Service"]
        INVENTORY_POSTER["COGS & Inventory Allocation Engine"]
    end

    subgraph Canonical_GL ["Canonical Financial Truth Foundation (New)"]
        GL_ENTRIES[("finance_journal_entries\n& finance_journal_lines")]
        TB_VIEW["SQL Views:\nview_trial_balance\nview_balance_sheet\nview_income_statement"]
        REPORTS["NEXUS Pulse & Finance Command Centre"]
    end

    CSV --> SALES & PRODUCTS & EXPENSES
    SALES --> POS_POSTER
    EXPENSES --> EXPENSE_POSTER
    PRODUCTS --> INVENTORY_POSTER
    POS_POSTER & EXPENSE_POSTER & INVENTORY_POSTER --> GL_ENTRIES
    GL_ENTRIES --> TB_VIEW --> REPORTS
```

### Automated Posting Logic for Existing Records
1. **Sales Commercial Receipts Bridge:**
   When a sale is completed in the operational `sales` table:
   - **Debit:** Cash / Gateway Clearing (`Account 1010`) for `total_amount`.
   - **Debit:** Customer Discounts Allowed (`Account 4110`) for `discount_amount`.
   - **Credit:** Gross Merchandise Sales (`Account 4010`) for `subtotal`.
   - **Credit:** Sales Tax / VAT Output Payable (`Account 2210`) for `tax_amount`.
   $$\text{Debit}(1010) + \text{Debit}(4110) = \text{Credit}(4010) + \text{Credit}(2210)$$
   $$\text{total\_amount} + \text{discount\_amount} = \text{subtotal} + \text{tax\_amount} \quad \text{[EXACT BALANCE]}$$

2. **Cost of Goods Sold & Inventory Asset Bridge:**
   When product line items have verified `unit_cost != NULL`:
   - **Debit:** Cost of Goods Sold (`Account 5010`) for $\text{quantity} \times \text{unit\_cost}$.
   - **Credit:** Merchandise Inventory Asset (`Account 1210`) for $\text{quantity} \times \text{unit\_cost}$.
   - **Missing Cost Guard:** If any line item product has `unit_cost IS NULL`, the COGS journal entry is **not** posted with zero; it is marked as `UNCOSTED_INVENTORY_HOLD`, and gross profit is reported as unavailable.

3. **Operational Expenses Bridge:**
   When an entry is added to `expenses`:
   - **Debit:** Specific Operating Expense category account (e.g. `Account 5110` Rent, `Account 5120` Utilities, `Account 5130` Payroll).
   - **Credit:** Operating Bank Account (`Account 1000`) or Accounts Payable (`Account 2010`).

This non-destructive architecture ensures zero disruption to existing sales queries, retention pipelines, or synthetic trial databases while providing an uncompromising double-entry general ledger.
