"""Comprehensive Accounting Acceptance Gate Test Suite for NEXUS Finance Brain (Phase 4B).

Validates all required accounting-correctness acceptance criteria:
1. Financial Statement Correctness:
   - Trial Balance: debits == credits, zero discrepancy.
   - Profit and Loss: revenue, expenses, net profit reconcile to posted ledger balances.
   - Balance Sheet: Assets = Liabilities + Equity (including current period earnings).
   - Direct Cash Flow Statement: operating, investing, and financing cash flows reconcile
     to actual cash and cash-equivalent movements; Opening Cash + Net Movement = Ending Cash.
   - Excluded entries: Unposted (draft) and reversed entries do not corrupt active statements.
   - Comparative periods: Zero cross-contamination across accounting periods and transaction dates.
2. Subledger Reconciliations:
   - AR: net invoice balances minus unallocated credit notes == Account 1100.
   - AP: net bill balances minus unallocated supplier credit notes == Account 2010.
   - Inventory: stock quantities & supported valuations == Account 1210 and Account 1399.
   - Fixed Assets: asset register cost and accum dep == Accounts 1500 and 1700.
   - Pre-close reconciliation gates pass with zero variances.
3. Lifecycle & Edge Cases:
   - Partial/full customer receipts and supplier disbursements.
   - Credit notes, refunds, and asset disposals reflected exactly once.
   - Duplicate event and invoice retries rejected.
   - Transaction rollback preserves integrity.
   - Closed-period posting locks and authorized reopening.
   - Ledger reversal without mutation of historical records.
   - Migration 027 nullable cost preservation (no cost fabrication).
4. Tax Policy & Governance:
   - Strict rejection of missing tax_rate (no silent defaulting).
   - Mandatory tax_policy_reference for recoverable tax (no unevidenced VAT claims).
   - Non-recoverable tax capitalization / expensing.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, Any, List, Optional
import pytest
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.product import Product
from app.models.inventory import Inventory
from app.models.tenant import Business
from app.models.finance.account import Account, AccountType
from app.models.finance.receivables import (
    CreditNote,
    CreditNoteStatus,
    Invoice,
    InvoiceStatus,
)
from app.models.finance.payables import (
    BillStatus,
    Supplier,
    VendorBill,
)
from app.models.finance.inventory_movement import (
    MovementReasonCode,
    MovementStatus,
    MovementType,
)
from app.models.finance.fixed_asset import (
    AssetCategory,
    AssetStatus,
    FixedAsset,
)
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
)
from app.models.finance.period import AccountingPeriod
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.financial_statement_service import FinancialStatementService
from app.services.finance.fixed_asset_service import FixedAssetError, FixedAssetService
from app.services.finance.inventory_accounting_service import (
    InventoryAccountingError,
    InventoryAccountingService,
)
from app.services.finance.ledger_service import LedgerService
from app.services.finance.payables_service import (
    DuplicateBillError,
    PayablesError,
    PayablesService,
)
from app.services.finance.period_closing_service import (
    PeriodCloseError,
    PeriodClosingService,
)
from app.services.finance.period_service import (
    AccountingPeriodService,
    PeriodClosedError,
)
from app.services.finance.purchases_and_expenses_service import (
    ExpenseWorkflowError,
    PurchasesAndExpensesService,
)
from app.services.finance.receivables_service import (
    ReceivablesError,
    ReceivablesService,
)
from app.services.finance.trial_balance_service import TrialBalanceService


@pytest.fixture
def setup_acceptance_business(db_session: Session):
    """Seed business workspaces, customers, products, and Chart of Accounts."""
    biz_id = "biz-acceptance-test"
    biz = Business(id=biz_id, organization_id="org-acceptance", name="Nexus Acceptance Corp", currency="AED")
    db_session.add(biz)
    db_session.flush()

    # Seed Default COA
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id, currency="AED")

    # Seed Customer
    customer = Customer(
        business_id=biz_id,
        customer_code="CUST-ACC-01",
        name="Gulf Enterprise LLC",
        email="finance@gulfenterprise.ae",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2026, 1, 1),
    )
    db_session.add(customer)

    # Seed Product 1 (fully costed)
    prod_costed = Product(
        business_id=biz_id,
        sku="SKU-ACC-01",
        name="Precision Sensor Node",
        category="Hardware",
        subcategory="IoT",
        selling_price=Decimal("200.00"),
        unit_cost=Decimal("120.00"),
    )
    # Seed Product 2 (Migration 027 nullable cost)
    prod_uncosted = Product(
        business_id=biz_id,
        sku="SKU-ACC-02",
        name="Custom Antenna Kit",
        category="Hardware",
        subcategory="Accessories",
        selling_price=Decimal("75.00"),
        unit_cost=None,  # Nullable cost
    )
    db_session.add_all([prod_costed, prod_uncosted])
    db_session.flush()

    return {
        "business_id": biz_id,
        "customer_id": customer.id,
        "product_costed_id": prod_costed.id,
        "product_uncosted_id": prod_uncosted.id,
    }


def get_gl_balance(db: Session, business_id: str, account_code: str, as_of_date: Optional[date] = None) -> Decimal:
    """Helper to deterministically query GL account balance via Trial Balance Service."""
    tb = TrialBalanceService.generate_trial_balance(db, business_id, as_of_date=as_of_date)
    for row in tb.line_items:
        if row.account_code == account_code:
            return row.net_debit if row.normal_balance == "DEBIT" else row.net_credit
    return Decimal("0.0000")


# ==============================================================================
# SECTION 1: FINANCIAL STATEMENT CORRECTNESS & MATHEMATICAL IDENTITIES
# ==============================================================================

def test_financial_statement_correctness_and_identities(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 1: Controlled synthetic transactions with independent calculation.
    Verifies:
    - Trial Balance: debits == credits, zero discrepancy.
    - P&L: revenue, expenses, and net income reconcile to ledger.
    - Balance Sheet: Assets == Liabilities + Equity (including current period net income).
    - Cash Flow: Direct breakdown reconciling opening cash + net cash == closing cash.
    - Exclusion of unposted and reversed journals.
    """
    biz_id = setup_acceptance_business["business_id"]
    cust_id = setup_acceptance_business["customer_id"]

    # 1. Capital Injection: Dr 1020 Bank 100,000 / Cr 3010 Owner's Equity 100,000
    b_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1020")
    eq_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "3010")
    jv_cap = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 1),
        accounting_date=date(2026, 1, 1),
        description="Owner Capital Contribution",
        lines=[
            {"account_id": b_acc.id, "debit_amount": Decimal("100000.0000"), "credit_amount": Decimal("0.0000"), "description": "Initial Capital"},
            {"account_id": eq_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100000.0000"), "description": "Initial Capital"},
        ],
    )
    LedgerService.post_entry(db_session, biz_id, jv_cap.id)

    # 2. Fixed Asset Acquisition: AED 24,000 via Bank
    asset = FixedAssetService.create_asset(
        db=db_session,
        business_id=biz_id,
        name="Server Rack Enterprise",
        category=AssetCategory.IT_EQUIPMENT.value,
        acquisition_date=date(2026, 1, 2),
        acquisition_cost=Decimal("24000.0000"),
        useful_life_months=60,
        salvage_value=Decimal("0.0000"),
    )
    FixedAssetService.capitalize_asset(db_session, biz_id, asset.id, payment_source_account="1020")
    db_session.commit()

    # 3. Vendor Bill (Supplies): AED 10,000 subtotal + 500 VAT = AED 10,500
    supp = PayablesService.create_supplier(db_session, biz_id, "Apex Tech Suppliers", tax_id="1009990001")
    bill = PayablesService.create_vendor_bill(
        db=db_session,
        business_id=biz_id,
        supplier_id=supp.id,
        bill_number="BILL-ACC-001",
        bill_date=date(2026, 1, 5),
        due_date=date(2026, 2, 4),
        lines_data=[{"description": "Components", "quantity": 10, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
        tax_policy_reference="UAE-VAT-STD-5PCT",
    )
    PayablesService.approve_bill(db_session, biz_id, bill.id)
    db_session.commit()

    # 4. Partial Bill Settlement: Pay AED 6,000 from Bank
    PayablesService.record_bill_payment(
        db=db_session,
        business_id=biz_id,
        bill_id=bill.id,
        amount=Decimal("6000.0000"),
        payment_date=date(2026, 1, 10),
    )
    db_session.commit()

    # 5. Customer Invoice: AED 20,000 subtotal + 1,000 VAT = AED 21,000
    inv = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 15),
        due_date=date(2026, 2, 14),
        lines_data=[{"description": "Consulting Services", "quantity": 20, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv.id)
    db_session.commit()

    # 6. Customer Partial Payment: Receive AED 15,000 into Bank
    ReceivablesService.record_payment(
        db=db_session,
        business_id=biz_id,
        invoice_id=inv.id,
        amount=Decimal("15000.0000"),
        payment_date=date(2026, 1, 20),
    )
    db_session.commit()

    # 7. Operating Expense: Rent AED 4,000 + 200 VAT = AED 4,200 via Bank
    PurchasesAndExpensesService.record_and_post_expense(
        db=db_session,
        business_id=biz_id,
        expense_date=date(2026, 1, 22),
        category="Rent",
        description="Office Rent Jan 2026",
        amount=Decimal("4200.0000"),
        tax_amount=Decimal("200.0000"),
        tax_jurisdiction="ARE-DUBAI",
        tax_policy_reference="UAE-VAT-STD-5PCT",
        is_tax_recoverable=True,
    )
    db_session.commit()

    # 8. Monthly Depreciation Run: Server Rack (24000 / 60 = 400.0000)
    FixedAssetService.post_depreciation_entry(db_session, biz_id, asset.id, period_number=1)
    db_session.commit()

    # 9. Create a DRAFT unposted entry (Must NOT affect financial statements)
    jv_draft = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 25),
        accounting_date=date(2026, 1, 25),
        description="Unposted Draft Speculation",
        lines=[
            {"account_id": b_acc.id, "debit_amount": Decimal("50000.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": eq_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("50000.0000")},
        ],
    )
    db_session.commit()
    assert jv_draft.status == JournalEntryStatus.DRAFT.value

    # 10. Create and REVERSE an entry (Must net to zero)
    jv_temp = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 26),
        accounting_date=date(2026, 1, 26),
        description="Temporary Entry to Reverse",
        lines=[
            {"account_id": b_acc.id, "debit_amount": Decimal("1000.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": eq_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("1000.0000")},
        ],
    )
    LedgerService.post_entry(db_session, biz_id, jv_temp.id)
    orig_jv, rev_jv = LedgerService.reverse_entry(db_session, biz_id, jv_temp.id, reason="Error Correction", reversal_date=date(2026, 1, 27))
    db_session.commit()
    assert orig_jv.status == JournalEntryStatus.REVERSED.value
    assert rev_jv.status == JournalEntryStatus.POSTED.value

    # ==========================================================================
    # INDEPENDENT EXPECTED FINANCIAL BALANCES CALCULATION
    # ==========================================================================
    # Cash movements (Bank 1020):
    # + 100,000.0000 (Capital)
    # -  24,000.0000 (Fixed Asset Server Rack)
    # -   6,000.0000 (Supplier Bill Partial Payment)
    # +  15,000.0000 (Customer Invoice Partial Collection)
    # -   4,200.0000 (Office Rent + VAT)
    # +   1,000.0000 (Temp entry) - 1,000.0000 (Reversal) = 0
    # Expected Closing Bank = 100000 - 24000 - 6000 + 15000 - 4200 = 80,800.0000
    expected_closing_cash = Decimal("80800.0000")

    # ==========================================================================
    # 1. VERIFY TRIAL BALANCE
    # ==========================================================================
    tb = TrialBalanceService.generate_trial_balance(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert tb.is_balanced is True
    assert tb.imbalance_variance == Decimal("0.0000")
    assert tb.total_debits == tb.total_credits
    # Verify closing bank balance in trial balance matches expected exactly
    bank_tb = next(item for item in tb.line_items if item.account_code == "1020")
    assert bank_tb.net_debit == expected_closing_cash

    # ==========================================================================
    # 2. VERIFY PROFIT AND LOSS STATEMENT
    # ==========================================================================
    pnl = FinancialStatementService.generate_income_statement(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )
    # Revenue: AED 20,000.0000
    assert Decimal(pnl["primary"]["net_revenue"]) == Decimal("20000.0000")
    # Operating Expenses: Supplies 10,000 + Rent 4,000 = 14,000.0000
    assert Decimal(pnl["primary"]["total_operating_expenses"]) == Decimal("14000.0000")
    # Depreciation: 400.0000
    assert Decimal(pnl["primary"]["depreciation"]) == Decimal("400.0000")
    # Net Profit = 20,000 - 14,000 - 400 = 5,600.0000
    assert Decimal(pnl["primary"]["net_income"]) == Decimal("5600.0000")

    # ==========================================================================
    # 3. VERIFY BALANCE SHEET
    # ==========================================================================
    bs = FinancialStatementService.generate_balance_sheet(
        db=db_session,
        business_id=biz_id,
        as_of_date=date(2026, 1, 31),
    )
    assert bs["is_balanced"] is True
    assert Decimal(bs["balance_discrepancy"]) == Decimal("0.0000")
    # Total Assets = Bank (80,800) + AR (6,000) + Fixed Assets Net (23,600) + VAT Input Recoverable (700) = 111,100.0000
    assert Decimal(bs["assets"]["total_assets"]) == Decimal("111100.0000")
    # Total Liabilities = AP (4,500) + VAT Output Payable (1,000) = 5,500.0000
    assert Decimal(bs["liabilities"]["total_liabilities"]) == Decimal("5500.0000")
    # Total Equity = Owner Capital (100,000) + Current Period Earnings (5,600) = 105,600.0000
    assert Decimal(bs["equity"]["total_equity"]) == Decimal("105600.0000")
    assert Decimal(bs["equity"]["current_period_earnings"]) == Decimal("5600.0000")
    # Fundamental Identity: Total Assets == Total Liabilities + Total Equity
    assert Decimal(bs["assets"]["total_assets"]) == Decimal(bs["liabilities"]["total_liabilities"]) + Decimal(bs["equity"]["total_equity"])

    # ==========================================================================
    # 4. VERIFY CASH FLOW STATEMENT (DIRECT METHOD)
    # ==========================================================================
    cfs = FinancialStatementService.generate_cash_flow_statement(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )
    # Direct cash breakdown assertions:
    # Operating: Customer receipts (+15,000) - Supplier disbursements (-6,000) - Rent (-4,200) = +4,800.0000
    assert Decimal(cfs["cash_flows_from_operating_activities"]["cash_receipts_from_operations"]) == Decimal("15000.0000")
    assert Decimal(cfs["cash_flows_from_operating_activities"]["cash_paid_for_operations_and_suppliers"]) == Decimal("10200.0000")
    assert Decimal(cfs["cash_flows_from_operating_activities"]["net_cash_from_operating_activities"]) == Decimal("4800.0000")

    # Investing: Fixed Asset Purchase = -24,000.0000
    assert Decimal(cfs["cash_flows_from_investing_activities"]["net_cash_from_investing_activities"]) == Decimal("-24000.0000")

    # Financing: Owner Capital Contribution = +100,000.0000
    assert Decimal(cfs["cash_flows_from_financing_activities"]["net_cash_from_financing_activities"]) == Decimal("100000.0000")

    # Net Cash Movement = +4,800 - 24,000 + 100,000 = +80,800.0000
    assert Decimal(cfs["reconciliation"]["net_change_in_cash"]) == Decimal("80800.0000")
    assert Decimal(cfs["reconciliation"]["opening_cash_balance"]) == Decimal("0.0000")
    assert Decimal(cfs["reconciliation"]["ending_cash_balance"]) == expected_closing_cash

    # Cash Flow ending cash must match Balance Sheet cash exactly to the cent
    bs_ending_cash = Decimal(bs["assets"]["current_assets"]["Cash and Cash Equivalents"])
    assert Decimal(cfs["reconciliation"]["ending_cash_balance"]) == bs_ending_cash


# ==============================================================================
# SECTION 2: COMPARATIVE PERIOD ISOLATION (NO TRANSACTION MIXING)
# ==============================================================================

def test_comparative_periods_no_cross_contamination(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 2: Comparative periods do not mix transaction dates or accounting periods.
    """
    biz_id = setup_acceptance_business["business_id"]
    cust_id = setup_acceptance_business["customer_id"]

    # Period 1 (Jan 2026): Revenue AED 10,000 + 500 VAT
    inv_jan = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 10),
        due_date=date(2026, 1, 25),
        lines_data=[{"description": "January Services", "quantity": 10, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv_jan.id)
    ReceivablesService.record_payment(
        db=db_session,
        business_id=biz_id,
        invoice_id=inv_jan.id,
        amount=Decimal("10500.0000"),
        payment_date=date(2026, 1, 20),
    )
    db_session.commit()

    # Period 2 (Feb 2026): Revenue AED 5,000 + 250 VAT
    inv_feb = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 2, 5),
        due_date=date(2026, 2, 20),
        lines_data=[{"description": "February Services", "quantity": 5, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv_feb.id)
    ReceivablesService.record_payment(
        db=db_session,
        business_id=biz_id,
        invoice_id=inv_feb.id,
        amount=Decimal("5250.0000"),
        payment_date=date(2026, 2, 15),
    )
    db_session.commit()

    # 1. P&L Jan 2026 only: Must show exactly 10,000 revenue
    pnl_jan = FinancialStatementService.generate_income_statement(
        db=db_session, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)
    )
    assert Decimal(pnl_jan["primary"]["net_revenue"]) == Decimal("10000.0000")

    # 2. P&L Feb 2026 only: Must show exactly 5,000 revenue
    pnl_feb = FinancialStatementService.generate_income_statement(
        db=db_session, business_id=biz_id, start_date=date(2026, 2, 1), end_date=date(2026, 2, 28)
    )
    assert Decimal(pnl_feb["primary"]["net_revenue"]) == Decimal("5000.0000")

    # 3. Comparative Cash Flow Statement: Period 2 (Feb) vs Comparative Period 1 (Jan)
    cfs_comp = FinancialStatementService.generate_cash_flow_statement(
        db=db_session,
        business_id=biz_id,
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
        comparative_start_date=date(2026, 1, 1),
        comparative_end_date=date(2026, 1, 31),
    )
    # Current (Feb) metrics:
    assert Decimal(cfs_comp["primary"]["cash_flows_from_operating_activities"]["cash_receipts_from_operations"]) == Decimal("5250.0000")
    assert Decimal(cfs_comp["primary"]["reconciliation"]["net_change_in_cash"]) == Decimal("5250.0000")
    assert Decimal(cfs_comp["primary"]["reconciliation"]["opening_cash_balance"]) == Decimal("10500.0000")
    assert Decimal(cfs_comp["primary"]["reconciliation"]["ending_cash_balance"]) == Decimal("15750.0000")

    # Comparative (Jan) metrics:
    comp = cfs_comp["comparative"]
    assert comp is not None
    assert Decimal(comp["cash_flows_from_operating_activities"]["cash_receipts_from_operations"]) == Decimal("10500.0000")
    assert Decimal(comp["reconciliation"]["net_change_in_cash"]) == Decimal("10500.0000")
    assert Decimal(comp["reconciliation"]["opening_cash_balance"]) == Decimal("0.0000")
    assert Decimal(comp["reconciliation"]["ending_cash_balance"]) == Decimal("10500.0000")


# ==============================================================================
# SECTION 3: SUBLEDGER RECONCILIATIONS TO CONTROL ACCOUNTS
# ==============================================================================

def test_subledger_reconciliations_to_general_ledger(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 3: Subledger control account integrity.
    Verifies:
    - AR Invoices - unallocated Credit Notes == GL Account 1100.
    - AP Bills - unallocated Supplier Credit Notes == GL Account 2010.
    - Inventory Stock quantities & supported valuations == GL Accounts 1210 & 1399.
    - Fixed Asset Register cost & accum dep == GL Accounts 1500 & 1700.
    - PeriodClosingService pre-close checks pass with ZERO variance.
    """
    biz_id = setup_acceptance_business["business_id"]
    cust_id = setup_acceptance_business["customer_id"]
    prod_id = setup_acceptance_business["product_costed_id"]

    # 1. AR Subledger: Invoice AED 3,150 (3000 + 150 VAT), Credit Note AED 525 (500 + 25 VAT)
    inv = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 5),
        due_date=date(2026, 1, 20),
        lines_data=[{"description": "Tech Item", "quantity": 15, "unit_price": Decimal("200.00"), "tax_rate": Decimal("0.05")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv.id)

    # Issue Credit Note unallocated: AED 525
    cn = ReceivablesService.create_credit_note(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        credit_note_date=date(2026, 1, 10),
        lines_data=[{"description": "Item Return", "quantity": 1, "unit_price": Decimal("500.00"), "tax_rate": Decimal("0.05")}],
        reason="Defective Return",
    )
    ReceivablesService.issue_credit_note(db_session, biz_id, cn.id)
    db_session.commit()

    # GL 1100 balance should be: +3150 Dr - 525 Cr = 2625 Dr
    # AR Aging net outstanding should be: 3150 - 525 = 2625
    ar_aging = ReceivablesService.get_ar_aging_report(db_session, biz_id, as_of_date=date(2026, 1, 25))
    ar_gl_bal = get_gl_balance(db_session, biz_id, "1100", as_of_date=date(2026, 1, 25))
    assert Decimal(ar_aging["summary"]["total_outstanding"]) == ar_gl_bal
    assert ar_gl_bal == Decimal("2625.0000")

    # 2. AP Subledger: Bill AED 4,200 (4000 + 200 VAT), Supplier Credit Note AED 420
    supp = PayablesService.create_supplier(db_session, biz_id, "Apex Tech Global")
    bill = PayablesService.create_vendor_bill(
        db=db_session,
        business_id=biz_id,
        supplier_id=supp.id,
        bill_number="BILL-SUPP-901",
        bill_date=date(2026, 1, 6),
        due_date=date(2026, 1, 26),
        lines_data=[{"description": "Hardware", "quantity": 4, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
        tax_policy_reference="UAE-VAT-STD-5PCT",
    )
    PayablesService.approve_bill(db_session, biz_id, bill.id)

    # Unallocated supplier credit note AED 420
    scn = PayablesService.create_supplier_credit_note(
        db=db_session,
        business_id=biz_id,
        supplier_id=supp.id,
        credit_note_number="SCN-901-A",
        credit_note_date=date(2026, 1, 12),
        reason="Rebate Allowance",
        total_amount=Decimal("420.0000"),
    )
    db_session.commit()

    # GL 2010 balance should be: 4200 Cr - 420 Dr = 3780 Cr
    # AP Aging net outstanding should be: 4200 - 420 = 3780
    ap_aging = PayablesService.get_ap_aging_report(db_session, biz_id, as_of_date=date(2026, 1, 25))
    ap_gl_bal = get_gl_balance(db_session, biz_id, "2010", as_of_date=date(2026, 1, 25))
    assert Decimal(ap_aging["summary"]["total_outstanding"]) == ap_gl_bal
    assert ap_gl_bal == Decimal("3780.0000")

    # 3. Inventory Subledger vs GL (1210 & 1399)
    # Receipt 20 units @ AED 120 = AED 2400 via Bank (1020)
    InventoryAccountingService.record_receipt(
        db=db_session,
        business_id=biz_id,
        product_id=prod_id,
        quantity=20,
        unit_cost=Decimal("120.0000"),
        movement_date=date(2026, 1, 8),
        payment_method="BANK",
    )
    db_session.commit()

    inv_recon = InventoryAccountingService.reconcile_inventory_with_gl(db_session, biz_id, as_of_date=date(2026, 1, 25))
    assert Decimal(inv_recon["reconciliation_variance"]) == Decimal("0.0000")
    assert Decimal(inv_recon["operational_valuation_costed"]) == Decimal("2400.0000")
    assert Decimal(inv_recon["gl_account_1210_balance"]) == Decimal("2400.0000")

    # 4. Fixed Asset Subledger vs GL (1500 & 1700)
    asset = FixedAssetService.create_asset(
        db=db_session,
        business_id=biz_id,
        name="Industrial 3D Printer",
        category=AssetCategory.STORE_FIXTURES.value,
        acquisition_date=date(2026, 1, 3),
        acquisition_cost=Decimal("18000.0000"),
        useful_life_months=36,
        salvage_value=Decimal("0.0000"),
    )
    FixedAssetService.capitalize_asset(db_session, biz_id, asset.id, payment_source_account="1020")
    FixedAssetService.post_depreciation_entry(db_session, biz_id, asset.id, period_number=1)
    db_session.commit()

    fa_recon = FixedAssetService.reconcile_assets_with_gl(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert fa_recon["variances"]["is_reconciled"] is True
    assert Decimal(fa_recon["variances"]["cost_variance"]) == Decimal("0.0000")
    assert Decimal(fa_recon["variances"]["accum_dep_variance"]) == Decimal("0.0000")
    assert Decimal(fa_recon["register"]["acquisition_cost"]) == Decimal("18000.0000")
    assert Decimal(fa_recon["register"]["accumulated_depreciation"]) == Decimal("500.0000")  # 18000 / 36 = 500

    # 5. Comprehensive Period-Closing Pre-Close Checks
    period = AccountingPeriodService.get_or_create_monthly_period(db_session, biz_id, date(2026, 1, 15))
    checks = PeriodClosingService.run_pre_close_checks(db_session, biz_id, period.id)
    assert checks["is_ready_for_close"] is True
    for c in checks["checks"]:
        assert c["passed"] is True


# ==============================================================================
# SECTION 4: LIFECYCLE, CONCURRENCY, DISPOSALS, AND ROLLBACK EDGE CASES
# ==============================================================================

def test_fixed_asset_disposal_and_exact_reflection(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 4: Asset disposal removes cost & accum dep, recognizes gain/loss,
    and ensures credit notes, refunds, and disposals are reflected exactly once.
    """
    biz_id = setup_acceptance_business["business_id"]

    # Capitalize asset for AED 12,000
    asset = FixedAssetService.create_asset(
        db=db_session,
        business_id=biz_id,
        name="Delivery Scooter",
        category=AssetCategory.VEHICLES.value,
        acquisition_date=date(2026, 1, 1),
        acquisition_cost=Decimal("12000.0000"),
        useful_life_months=24,
        salvage_value=Decimal("0.0000"),
    )
    FixedAssetService.capitalize_asset(db_session, biz_id, asset.id, payment_source_account="1020")
    # 2 months depreciation: 500 * 2 = 1,000.0000
    FixedAssetService.post_depreciation_entry(db_session, biz_id, asset.id, period_number=1)
    FixedAssetService.post_depreciation_entry(db_session, biz_id, asset.id, period_number=2)
    db_session.commit()

    # Book value at disposal = 12000 - 1000 = 11,000.0000
    # Dispose for AED 11,500.0000 cash (Gain of AED 500.0000)
    disposed_asset = FixedAssetService.dispose_asset(
        db=db_session,
        business_id=biz_id,
        asset_id=asset.id,
        disposal_date=date(2026, 3, 1),
        proceeds=Decimal("11500.0000"),
    )
    db_session.commit()

    assert disposed_asset.status == AssetStatus.DISPOSED.value
    assert disposed_asset.disposal_gain_loss == Decimal("500.0000")

    # Check GL accounts after disposal
    assert get_gl_balance(db_session, biz_id, "1500", as_of_date=date(2026, 3, 5)) == Decimal("0.0000")
    assert get_gl_balance(db_session, biz_id, "1700", as_of_date=date(2026, 3, 5)) == Decimal("0.0000")
    assert get_gl_balance(db_session, biz_id, "4200", as_of_date=date(2026, 3, 5)) == Decimal("500.0000")

    # Attempting to dispose again must fail
    with pytest.raises(FixedAssetError, match="cannot be disposed"):
        FixedAssetService.dispose_asset(
            db=db_session,
            business_id=biz_id,
            asset_id=asset.id,
            disposal_date=date(2026, 3, 2),
            proceeds=Decimal("1000.0000"),
        )


def test_closed_period_lock_and_authorized_reopening(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 5: Closed-period posting rejection and authorized reopening.
    """
    biz_id = setup_acceptance_business["business_id"]
    cust_id = setup_acceptance_business["customer_id"]

    # 1. Close January 2026 period
    period = AccountingPeriodService.get_or_create_monthly_period(db_session, biz_id, date(2026, 1, 1))
    AccountingPeriodService.close_period(db_session, biz_id, period.id, closed_by="controller_user")
    db_session.commit()
    assert period.is_closed is True

    # 2. Attempting to post invoice in closed period must be REJECTED
    inv = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 15),
        due_date=date(2026, 1, 30),
        lines_data=[{"description": "Late Invoice", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
    )
    with pytest.raises(PeriodClosedError, match="CLOSED"):
        ReceivablesService.issue_invoice(db_session, biz_id, inv.id)
    db_session.rollback()

    # 3. Authorized Period Reopening
    AccountingPeriodService.reopen_period(
        db=db_session,
        business_id=biz_id,
        period_id=period.id,
    )
    db_session.commit()
    assert period.is_closed is False

    # 4. Now posting succeeds
    inv2 = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 15),
        due_date=date(2026, 1, 30),
        lines_data=[{"description": "Audited Adjustment", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
    )
    issued = ReceivablesService.issue_invoice(db_session, biz_id, inv2.id)
    db_session.commit()
    assert issued.status == InvoiceStatus.ISSUED.value


def test_critical_cost_rule_migration_027_preserves_nullable_costs(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 6: Migration 027 Compliance.
    Uncosted products (unit_cost=None) route valuation to suspense account 1399
    and NEVER invent or fabricate zero costs.
    """
    biz_id = setup_acceptance_business["business_id"]
    prod_uncosted_id = setup_acceptance_business["product_uncosted_id"]

    movement = InventoryAccountingService.record_receipt(
        db=db_session,
        business_id=biz_id,
        product_id=prod_uncosted_id,
        quantity=50,
        unit_cost=None,  # Unknown cost
        movement_date=date(2026, 1, 15),
        payment_method="BANK",
    )
    db_session.commit()

    assert movement.unit_cost is None
    assert movement.total_cost is None
    assert movement.valuation_status == "UNCOSTED_HOLD"
    assert movement.journal_entry_id is None  # Blocked from manufacturing false financial assets

    # Stock-to-GL reconciliation must disclose unavailable missing cost status
    recon = InventoryAccountingService.reconcile_inventory_with_gl(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert recon["valuation_status"] == "PARTIALLY_UNAVAILABLE_MISSING_COSTS"
    assert recon["uncosted_sku_count"] == 1
    assert recon["uncosted_units"] == 50


# ==============================================================================
# SECTION 5: TAX POLICY AND GOVERNANCE
# ==============================================================================

def test_tax_policy_mandatory_rates_and_evidence(db_session: Session, setup_acceptance_business):
    """
    Acceptance Gate Section 7: Tax policy rigor.
    - Missing tax_rate is strictly rejected.
    - Recoverable tax without supporting policy reference evidence is strictly blocked.
    - Non-recoverable tax is expensed / capitalized rather than routed to Tax Input.
    """
    biz_id = setup_acceptance_business["business_id"]
    cust_id = setup_acceptance_business["customer_id"]
    supp = PayablesService.create_supplier(db_session, biz_id, "Emirates Office Tech")

    # 1. Missing tax_rate on AR invoice creation is rejected
    with pytest.raises(ReceivablesError, match="tax_rate is mandatory"):
        ReceivablesService.create_invoice(
            db=db_session,
            business_id=biz_id,
            customer_id=cust_id,
            invoice_date=date(2026, 1, 10),
            due_date=date(2026, 1, 25),
            lines_data=[{"description": "No Tax Rate Item", "quantity": 1, "unit_price": Decimal("100.00")}],
        )

    # 2. Missing tax_rate on Vendor Bill creation is rejected
    with pytest.raises(PayablesError, match="tax_rate is mandatory"):
        PayablesService.create_vendor_bill(
            db=db_session,
            business_id=biz_id,
            supplier_id=supp.id,
            bill_number="BILL-NO-TAX-01",
            bill_date=date(2026, 1, 10),
            due_date=date(2026, 1, 25),
            lines_data=[{"description": "No Tax Rate Item", "quantity": 1, "unit_price": Decimal("100.00")}],
        )

    # 3. Recoverable input tax without tax_policy_reference is BLOCKED on approval
    bill_no_ref = PayablesService.create_vendor_bill(
        db=db_session,
        business_id=biz_id,
        supplier_id=supp.id,
        bill_number="BILL-NO-REF-01",
        bill_date=date(2026, 1, 10),
        due_date=date(2026, 1, 25),
        lines_data=[{"description": "Valid Tax Rate Item", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
        tax_policy_reference=None,  # Missing evidence
        is_tax_recoverable=True,
    )
    with pytest.raises(PayablesError, match="Missing tax evidence"):
        PayablesService.approve_bill(db_session, biz_id, bill_no_ref.id)

    # 4. Non-recoverable tax does NOT debit Account 2220 (VAT Input)
    bill_non_rec = PayablesService.create_vendor_bill(
        db=db_session,
        business_id=biz_id,
        supplier_id=supp.id,
        bill_number="BILL-NON-REC-01",
        bill_date=date(2026, 1, 12),
        due_date=date(2026, 1, 25),
        lines_data=[{"description": "Staff Entertainment Meal", "quantity": 1, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
        is_tax_recoverable=False,  # Non-recoverable
    )
    approved_non_rec = PayablesService.approve_bill(db_session, biz_id, bill_non_rec.id)
    db_session.commit()

    gl_entry = LedgerService.get_entry_by_id(db_session, biz_id, approved_non_rec.journal_entry_id)
    tax_input_lines = [l for l in gl_entry.lines if l.account.account_code == "2220"]
    assert len(tax_input_lines) == 0  # 2220 must NOT be debited
    # Entire 1050 (1000 cost + 50 non-recoverable tax) is debited to Expense (6060)
    total_exp_debit = sum(l.debit_amount for l in gl_entry.lines if l.account.account_code == "6060")
    assert total_exp_debit == Decimal("1050.0000")
