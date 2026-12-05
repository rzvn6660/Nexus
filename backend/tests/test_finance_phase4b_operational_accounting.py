"""Comprehensive Verification Test Suite for NEXUS Finance Brain (Phase 4B).

Validates all Phase 4B Operational Accounting workflows:
- Accounts Receivable: Invoicing, Receipts, Credit Notes, Statements, Aging
- Accounts Payable: Suppliers, Bills, Duplicate Detection, Settlements, Credit Notes, Aging
- Purchases & Expenses: Approval Workflows, Tax Policy, Duplicate Checks, Audit Logs
- Inventory Accounting: Stock Movements, CRITICAL COST RULE (Migration 027 Nullable Cost),
  Stocktake Adjustments, Stock-to-GL Reconciliation
- Fixed Assets: Capitalization, Straight-Line Depreciation, Disposal Gain/Loss, Reconciliation
- Financial Statements: Trial Balance, Income Statement, Balance Sheet Identity, Cash Flow Reconciliation
- Period Closing: Pre-close Gates, Lockout Invariant, Audited Reopening
- Tenant Isolation: Scoped access denial across business workspaces
"""

from datetime import date, timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select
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
    InventoryMovement,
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
def setup_operational_business(db_session: Session):
    """Seed business workspaces, customers, products, and Chart of Accounts."""
    biz_a = Business(id="biz-op-a", organization_id="org-op-a", name="Operational Retail A", currency="AED")
    biz_b = Business(id="biz-op-b", organization_id="org-op-b", name="Operational Retail B", currency="AED")
    db_session.add_all([biz_a, biz_b])
    db_session.flush()

    # Seed Default COA
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a.id, currency="AED")
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_b.id, currency="AED")

    # Seed Customer
    cust_a = Customer(
        business_id=biz_a.id,
        customer_code="CUST-001",
        name="Al Hilal Trading LLC",
        email="finance@alhilal.ae",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2026, 1, 1),
    )
    db_session.add(cust_a)

    # Seed Product 1 (fully costed)
    prod_costed = Product(
        business_id=biz_a.id,
        sku="SKU-PHONE-01",
        name="Smart Phone X1",
        category="Electronics",
        subcategory="Mobile",
        selling_price=Decimal("1000.00"),
        unit_cost=Decimal("700.00"),  # Known cost
    )
    # Seed Product 2 (Migration 027 nullable cost)
    prod_uncosted = Product(
        business_id=biz_a.id,
        sku="SKU-GIFT-CARD",
        name="Promotional Card",
        category="Merchandise",
        subcategory="Vouchers",
        selling_price=Decimal("50.00"),
        unit_cost=None,  # Nullable cost!
    )
    db_session.add_all([prod_costed, prod_uncosted])
    db_session.flush()

    # Seed Inventory records
    inv_costed = Inventory(business_id=biz_a.id, product_id=prod_costed.id, stock_quantity=50, reorder_threshold=5)
    inv_uncosted = Inventory(business_id=biz_a.id, product_id=prod_uncosted.id, stock_quantity=100, reorder_threshold=10)
    db_session.add_all([inv_costed, inv_uncosted])

    # Capitalize Initial Contributed Capital (AED 100,000 in Bank)
    bank_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_a.id, "1020")
    equity_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_a.id, "3010")
    init_entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_a.id,
        entry_date=date(2026, 1, 1),
        accounting_date=date(2026, 1, 1),
        description="Initial Owner Contributed Capital",
        lines=[
            {"account_id": bank_acc.id, "debit_amount": Decimal("100000.0000"), "credit_amount": Decimal("0.0000"), "description": "Dr Bank"},
            {"account_id": equity_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100000.0000"), "description": "Cr Contributed Capital"},
        ],
    )
    LedgerService.post_entry(db_session, biz_a.id, init_entry.id, posted_by="owner")
    db_session.commit()

    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "customer_id": cust_a.id,
        "product_costed_id": prod_costed.id,
        "product_uncosted_id": prod_uncosted.id,
    }


# ==============================================================================
# 1. ACCOUNTS RECEIVABLE TESTS
# ==============================================================================

def test_ar_invoice_lifecycle_and_general_ledger_posting(db_session: Session, setup_operational_business):
    """
    AR Test 1: Invoicing lifecycle (Draft -> Issued -> GL Posting -> Payment -> Paid).
    """
    biz_id = setup_operational_business["biz_a"]
    cust_id = setup_operational_business["customer_id"]

    # 1. Create Draft Invoice: 2 items @ 1000 = 2000 subtotal, 5% VAT = 100, Total = 2100
    inv = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 10),
        due_date=date(2026, 2, 9),
        lines_data=[
            {"description": "Smart Phone X1", "quantity": 2, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")},
        ],
        notes="Commercial credit sale",
    )
    db_session.flush()

    assert inv.status == InvoiceStatus.DRAFT.value
    assert inv.subtotal == Decimal("2000.0000")
    assert inv.tax_amount == Decimal("100.0000")
    assert inv.total_amount == Decimal("2100.0000")
    assert inv.balance_due == Decimal("2100.0000")
    assert inv.journal_entry_id is None

    # 2. Issue Invoice & Post to GL
    inv = ReceivablesService.issue_invoice(db_session, biz_id, inv.id)
    db_session.commit()

    assert inv.status == InvoiceStatus.ISSUED.value
    assert inv.journal_entry_id is not None

    # Verify GL Entry
    gl_entry = LedgerService.get_entry_by_id(db_session, biz_id, inv.journal_entry_id)
    assert gl_entry.status == JournalEntryStatus.POSTED.value
    assert gl_entry.total_debit == Decimal("2100.0000")
    assert gl_entry.total_credit == Decimal("2100.0000")

    # 3. Partial Payment: AED 1000
    pmt1 = ReceivablesService.record_payment(
        db=db_session,
        business_id=biz_id,
        invoice_id=inv.id,
        amount=Decimal("1000.0000"),
        payment_date=date(2026, 1, 15),
        reference="Wire-001",
    )
    db_session.commit()

    assert inv.status == InvoiceStatus.PARTIALLY_PAID.value
    assert inv.amount_paid == Decimal("1000.0000")
    assert inv.balance_due == Decimal("1100.0000")
    assert pmt1.journal_entry_id is not None

    # 4. Final Settlement Payment: AED 1100
    pmt2 = ReceivablesService.record_payment(
        db=db_session,
        business_id=biz_id,
        invoice_id=inv.id,
        amount=Decimal("1100.0000"),
        payment_date=date(2026, 1, 20),
        reference="Wire-002",
    )
    db_session.commit()

    assert inv.status == InvoiceStatus.PAID.value
    assert inv.amount_paid == Decimal("2100.0000")
    assert inv.balance_due == Decimal("0.0000")

    # 5. Overpayment rejection
    with pytest.raises(ReceivablesError, match="cannot receive payments"):
        ReceivablesService.record_payment(db_session, biz_id, inv.id, Decimal("50.00"), date(2026, 1, 21))


def test_ar_credit_note_and_customer_statement(db_session: Session, setup_operational_business):
    """
    AR Test 2: Credit note issuance, invoice offset, and customer statement.
    """
    biz_id = setup_operational_business["biz_a"]
    cust_id = setup_operational_business["customer_id"]

    # Create & Issue Invoice for AED 525 (500 subtotal + 25 VAT)
    inv = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 5),
        due_date=date(2026, 2, 4),
        lines_data=[{"description": "Consulting Fee", "quantity": 1, "unit_price": Decimal("500.00"), "tax_rate": Decimal("0.05")}],
    )
    inv = ReceivablesService.issue_invoice(db_session, biz_id, inv.id)
    db_session.commit()

    # Create & Issue Credit Note for AED 105 (100 subtotal + 5 VAT)
    cn = ReceivablesService.create_credit_note(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        credit_note_date=date(2026, 1, 10),
        reason="Dispute adjustment allowance",
        lines_data=[{"description": "Fee reduction", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
        invoice_id=inv.id,
    )
    cn = ReceivablesService.issue_credit_note(db_session, biz_id, cn.id)
    db_session.commit()

    assert cn.status == CreditNoteStatus.APPLIED.value
    assert cn.allocated_amount == Decimal("105.0000")
    # Invoice balance reduced from 525 to 420
    assert inv.balance_due == Decimal("420.0000")

    # Verify statement
    stmt = ReceivablesService.get_customer_statement(db_session, biz_id, cust_id, as_of_date=date(2026, 1, 31))
    assert stmt["customer_name"] == "Al Hilal Trading LLC"
    assert Decimal(stmt["total_invoiced"]) == Decimal("525.0000")
    assert Decimal(stmt["total_outstanding"]) == Decimal("420.0000")


def test_ar_aging_buckets(db_session: Session, setup_operational_business):
    """
    AR Test 3: Aging schedule buckets (Current, 31-60, 61-90, 91+).
    """
    biz_id = setup_operational_business["biz_a"]
    cust_id = setup_operational_business["customer_id"]

    # Invoice 1: Due on 2026-01-20 (Current as of 2026-01-25 -> 5 days overdue)
    inv1 = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 1),
        due_date=date(2026, 1, 20),
        lines_data=[{"description": "Item A", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.00")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv1.id)

    # Invoice 2: Due on 2025-11-20 (66 days overdue as of 2026-01-25 -> 61-90 bucket)
    inv2 = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2025, 11, 1),
        due_date=date(2025, 11, 20),
        lines_data=[{"description": "Item B", "quantity": 1, "unit_price": Decimal("200.00"), "tax_rate": Decimal("0.00")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv2.id)
    db_session.commit()

    aging = ReceivablesService.get_ar_aging_report(db_session, biz_id, as_of_date=date(2026, 1, 25))
    assert Decimal(aging["summary"]["current"]) == Decimal("100.0000")
    assert Decimal(aging["summary"]["days_61_90"]) == Decimal("200.0000")
    assert Decimal(aging["summary"]["total_outstanding"]) == Decimal("300.0000")


# ==============================================================================
# 2. ACCOUNTS PAYABLE TESTS
# ==============================================================================

def test_ap_supplier_bill_duplicate_detection_and_settlement(db_session: Session, setup_operational_business):
    """
    AP Test 1: Supplier creation, bill approval, duplicate reference detection, and settlement.
    """
    biz_id = setup_operational_business["biz_a"]

    # 1. Register Supplier
    supplier = PayablesService.create_supplier(
        db=db_session,
        business_id=biz_id,
        supplier_name="Emirates Logistics Corp",
        tax_id="100234567800003",
        payment_terms="NET_30",
    )
    db_session.flush()
    assert supplier.supplier_code.startswith("SUP-")

    # 2. Create Vendor Bill: AED 1050 (1000 subtotal + 50 VAT)
    bill = PayablesService.create_vendor_bill(
        db=db_session,
        business_id=biz_id,
        supplier_id=supplier.id,
        bill_number="BILL-LOG-2026-01",
        bill_date=date(2026, 1, 12),
        due_date=date(2026, 2, 11),
        lines_data=[
            {"description": "Inbound Freight Logistics", "quantity": 1, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")},
        ],
        expense_category="Logistics",
        tax_policy_reference="UAE-VAT-STD-5PCT",
    )
    db_session.flush()
    assert bill.status == BillStatus.DRAFT.value
    assert bill.total_amount == Decimal("1050.0000")

    # 3. Duplicate Bill Check: Same supplier and same bill_number must fail
    with pytest.raises(DuplicateBillError, match="Duplicate vendor bill detected"):
        PayablesService.create_vendor_bill(
            db=db_session,
            business_id=biz_id,
            supplier_id=supplier.id,
            bill_number="BILL-LOG-2026-01",
            bill_date=date(2026, 1, 12),
            due_date=date(2026, 2, 11),
            lines_data=[{"description": "Duplicated Entry", "quantity": 1, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.05")}],
            tax_policy_reference="UAE-VAT-STD-5PCT",
        )

    # 4. Approve Bill & Post to GL
    bill = PayablesService.approve_bill(db_session, biz_id, bill.id)
    db_session.commit()
    assert bill.status == BillStatus.APPROVED.value
    assert bill.journal_entry_id is not None

    gl_entry = LedgerService.get_entry_by_id(db_session, biz_id, bill.journal_entry_id)
    assert gl_entry.status == JournalEntryStatus.POSTED.value
    assert gl_entry.total_debit == Decimal("1050.0000")

    # 5. Settle Bill in Full (Dr 2010 AP, Cr 1020 Bank)
    pmt = PayablesService.record_bill_payment(
        db=db_session,
        business_id=biz_id,
        bill_id=bill.id,
        amount=Decimal("1050.0000"),
        payment_date=date(2026, 1, 20),
    )
    db_session.commit()

    assert bill.status == BillStatus.PAID.value
    assert bill.balance_due == Decimal("0.0000")
    assert pmt.journal_entry_id is not None


def test_ap_supplier_credit_note_and_aging(db_session: Session, setup_operational_business):
    """
    AP Test 2: Supplier credit note reduction and AP aging schedule.
    """
    biz_id = setup_operational_business["biz_a"]
    supplier = PayablesService.create_supplier(db_session, biz_id, "Apex Office Supplies")
    db_session.flush()

    bill = PayablesService.create_vendor_bill(
        db=db_session,
        business_id=biz_id,
        supplier_id=supplier.id,
        bill_number="APEX-998",
        bill_date=date(2025, 12, 1),
        due_date=date(2025, 12, 31),
        lines_data=[{"description": "Office Desks", "quantity": 1, "unit_price": Decimal("800.00"), "tax_rate": Decimal("0.05")}],
        tax_policy_reference="UAE-VAT-STD-5PCT",
    )
    PayablesService.approve_bill(db_session, biz_id, bill.id)
    db_session.commit()

    # Credit Note for AED 200
    cn = PayablesService.create_supplier_credit_note(
        db=db_session,
        business_id=biz_id,
        supplier_id=supplier.id,
        credit_note_number="APEX-CN-01",
        credit_note_date=date(2026, 1, 5),
        reason="Damaged item credit",
        total_amount=Decimal("200.0000"),
        bill_id=bill.id,
    )
    db_session.commit()

    assert bill.balance_due == Decimal("640.0000")  # 840 total - 200 cn
    assert cn.allocated_amount == Decimal("200.0000")

    # Aging as of 2026-01-25 (Due on 2025-12-31 -> 25 days overdue -> Current 0-30 bucket)
    aging = PayablesService.get_ap_aging_report(db_session, biz_id, as_of_date=date(2026, 1, 25))
    assert Decimal(aging["summary"]["current"]) == Decimal("640.0000")
    assert Decimal(aging["summary"]["total_outstanding"]) == Decimal("640.0000")


# ==============================================================================
# 3. PURCHASES AND EXPENSES TESTS
# ==============================================================================

def test_expense_workflow_duplicate_detection_and_tax_recovery(db_session: Session, setup_operational_business):
    """
    Purchases & Expenses Test: Explicit tax jurisdiction, duplicate prevention, and GL posting.
    """
    biz_id = setup_operational_business["biz_a"]

    # 1. Record Valid Expense
    res = PurchasesAndExpensesService.record_and_post_expense(
        db=db_session,
        business_id=biz_id,
        expense_date=date(2026, 1, 14),
        category="Utilities",
        description="Electricity Bill Jan 2026",
        amount=Decimal("525.0000"),
        tax_amount=Decimal("25.0000"),
        tax_jurisdiction="AE",
        tax_policy_reference="UAE-VAT-STD-5PCT",
        is_tax_recoverable=True,
    )
    db_session.commit()
    assert res["status"] == "POSTED"
    assert res["entry_number"].startswith("JV-2026-")

    # 2. Duplicate Check
    with pytest.raises(ExpenseWorkflowError, match="Potential duplicate expense detected"):
        PurchasesAndExpensesService.record_and_post_expense(
            db=db_session,
            business_id=biz_id,
            expense_date=date(2026, 1, 14),
            category="Utilities",
            description="Electricity Bill Jan 2026",
            amount=Decimal("525.0000"),
        )


# ==============================================================================
# 4. INVENTORY ACCOUNTING & CRITICAL COST RULE TESTS
# ==============================================================================

def test_inventory_receipt_and_stocktake_adjustment(db_session: Session, setup_operational_business):
    """
    Inventory Test 1: Stock receipt with known cost, and stocktake adjustment with reason code.
    """
    biz_id = setup_operational_business["biz_a"]
    prod_id = setup_operational_business["product_costed_id"]

    # 1. Inbound stock receipt: 10 units @ 700 = 7000 valuation
    rec = InventoryAccountingService.record_receipt(
        db=db_session,
        business_id=biz_id,
        product_id=prod_id,
        quantity=10,
        unit_cost=Decimal("700.0000"),
        reference="PO-2026-001",
        movement_date=date(2026, 1, 8),
    )
    db_session.commit()

    assert rec.status == MovementStatus.POSTED.value
    assert rec.total_cost == Decimal("7000.0000")
    assert rec.valuation_status == "VALUED"
    assert rec.stock_before == 50
    assert rec.stock_after == 60

    # 2. Physical Stocktake Adjustment: Counted 58 (Loss of 2 units)
    adj = InventoryAccountingService.create_stock_adjustment(
        db=db_session,
        business_id=biz_id,
        product_id=prod_id,
        counted_quantity=58,
        reason_code=MovementReasonCode.STOCKTAKE_LOSS.value,
        movement_date=date(2026, 1, 20),
    )
    db_session.flush()
    assert adj.status == MovementStatus.DRAFT.value
    assert adj.quantity == 2

    # Approve Adjustment
    adj = InventoryAccountingService.approve_and_post_adjustment(db_session, biz_id, adj.id)
    db_session.commit()
    assert adj.status == MovementStatus.POSTED.value
    assert adj.journal_entry_id is not None

    inv = db_session.execute(select(Inventory).where(Inventory.product_id == prod_id)).scalar_one()
    assert inv.stock_quantity == 58


def test_critical_cost_rule_preserves_nullable_costs_without_fabrication(db_session: Session, setup_operational_business):
    """
    Inventory Test 2 (CRITICAL COST RULE):
    Product.unit_cost is NULL. Missing cost must remain unavailable, never silently become zero.
    Inventory valuation must disclose unavailable status and never manufacture gross profit.
    """
    biz_id = setup_operational_business["biz_a"]
    uncosted_prod_id = setup_operational_business["product_uncosted_id"]

    # Inbound receipt of uncosted items
    rec = InventoryAccountingService.record_receipt(
        db=db_session,
        business_id=biz_id,
        product_id=uncosted_prod_id,
        quantity=20,
        unit_cost=None,  # Unknown cost!
        reference="PO-UNKNOWN-COST",
        movement_date=date(2026, 1, 9),
    )
    db_session.commit()

    # Invariants: unit_cost is None, total_cost is None, valuation_status is UNCOSTED_HOLD
    assert rec.unit_cost is None
    assert rec.total_cost is None
    assert rec.valuation_status == "UNCOSTED_HOLD"
    assert rec.journal_entry_id is None  # Blocked from manufacturing false financial assets

    # Stock quantity incremented accurately
    inv = db_session.execute(select(Inventory).where(Inventory.product_id == uncosted_prod_id)).scalar_one()
    assert inv.stock_quantity == 120

    # Stock-to-GL reconciliation must disclose uncosted SKUs
    rec_report = InventoryAccountingService.reconcile_inventory_with_gl(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert rec_report["valuation_status"] == "PARTIALLY_UNAVAILABLE_MISSING_COSTS"
    assert rec_report["uncosted_sku_count"] >= 1
    assert rec_report["uncosted_units"] >= 120


# ==============================================================================
# 5. FIXED ASSETS & DEPRECIATION TESTS
# ==============================================================================

def test_fixed_asset_acquisition_depreciation_and_disposal(db_session: Session, setup_operational_business):
    """
    Fixed Asset Test: Capitalization, straight-line schedule, monthly posting, and disposal gain/loss.
    """
    biz_id = setup_operational_business["biz_a"]

    # 1. Register Fixed Asset: Cost = 12000, Salvage = 0, Useful life = 12 months -> 1000/month
    asset = FixedAssetService.create_asset(
        db=db_session,
        business_id=biz_id,
        name="High Capacity POS Terminal & Server",
        acquisition_date=date(2026, 1, 1),
        acquisition_cost=Decimal("12000.0000"),
        useful_life_months=12,
        category=AssetCategory.IT_EQUIPMENT.value,
        salvage_value=Decimal("0.0000"),
    )
    db_session.flush()
    assert asset.status == AssetStatus.DRAFT.value

    # 2. Capitalize Asset
    asset = FixedAssetService.capitalize_asset(db_session, biz_id, asset.id)
    db_session.commit()

    assert asset.status == AssetStatus.CAPITALIZED.value
    assert asset.acquisition_journal_entry_id is not None
    assert len(asset.schedules) == 12
    assert asset.schedules[0].depreciation_amount == Decimal("1000.0000")

    # 3. Post Month 1 Depreciation Run
    sched1 = FixedAssetService.post_depreciation_entry(db_session, biz_id, asset.id, period_number=1)
    db_session.commit()

    assert sched1.is_posted is True
    assert asset.accumulated_depreciation == Decimal("1000.0000")
    assert asset.net_book_value == Decimal("11000.0000")

    # 4. Reconcile with GL
    rec = FixedAssetService.reconcile_assets_with_gl(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert rec["variances"]["is_reconciled"] is True
    assert Decimal(rec["register"]["net_book_value"]) == Decimal("11000.0000")
    assert Decimal(rec["general_ledger"]["gl_net_book_value"]) == Decimal("11000.0000")

    # 5. Asset Disposal at Month 2 with AED 11500 proceeds (Net Book: 11000 -> Gain: 500)
    asset = FixedAssetService.dispose_asset(
        db=db_session,
        business_id=biz_id,
        asset_id=asset.id,
        disposal_date=date(2026, 2, 1),
        proceeds=Decimal("11500.0000"),
    )
    db_session.commit()

    assert asset.status == AssetStatus.DISPOSED.value
    assert asset.disposal_gain_loss == Decimal("500.0000")
    assert asset.disposal_journal_entry_id is not None


# ==============================================================================
# 6. FINANCIAL STATEMENTS & CASH FLOW TESTS
# ==============================================================================

def test_financial_statements_balance_sheet_identity_and_cash_reconciliation(db_session: Session, setup_operational_business):
    """
    Financial Statements Test:
    - Trial Balance: Debits == Credits
    - Balance Sheet: Assets == Liabilities + Equity
    - Cash Flow Statement: Ending cash exactly equals Balance Sheet cash!
    """
    biz_id = setup_operational_business["biz_a"]
    cust_id = setup_operational_business["customer_id"]

    # Commercial Activity:
    # 1. Customer Sale & Receipt: AED 2000 Cash Sale
    inv = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_id,
        customer_id=cust_id,
        invoice_date=date(2026, 1, 10),
        due_date=date(2026, 1, 10),
        lines_data=[{"description": "Sales Item", "quantity": 2, "unit_price": Decimal("1000.00"), "tax_rate": Decimal("0.00")}],
    )
    ReceivablesService.issue_invoice(db_session, biz_id, inv.id)
    ReceivablesService.record_payment(db_session, biz_id, inv.id, Decimal("2000.00"), date(2026, 1, 10))

    # 2. Operational Expense: AED 500 Rent
    PurchasesAndExpensesService.record_and_post_expense(
        db=db_session,
        business_id=biz_id,
        expense_date=date(2026, 1, 15),
        category="Rent",
        description="Shop Rent",
        amount=Decimal("500.0000"),
    )
    db_session.commit()

    # 3. Trial Balance Verification
    tb = TrialBalanceService.generate_trial_balance(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert tb.is_balanced is True
    assert tb.imbalance_variance == Decimal("0.0000")

    # 4. Income Statement Verification
    pnl = FinancialStatementService.generate_income_statement(
        db_session, biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)
    )
    assert Decimal(pnl["primary"]["net_revenue"]) == Decimal("2000.0000")
    assert Decimal(pnl["primary"]["total_operating_expenses"]) == Decimal("500.0000")
    assert Decimal(pnl["primary"]["net_income"]) == Decimal("1500.0000")

    # 5. Balance Sheet Identity Verification (Assets = Liabilities + Equity)
    bs = FinancialStatementService.generate_balance_sheet(db_session, biz_id, as_of_date=date(2026, 1, 31))
    assert bs["is_balanced"] is True
    assert Decimal(bs["balance_discrepancy"]) == Decimal("0.0000")
    bs_ending_cash = Decimal(bs["assets"]["current_assets"]["Cash and Cash Equivalents"])

    # 6. Cash Flow Statement Verification
    cf = FinancialStatementService.generate_cash_flow_statement(
        db_session, biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31)
    )
    cf_ending_cash = Decimal(cf["reconciliation"]["ending_cash_balance"])

    # Fundamental Invariant: Cash Flow Ending Cash must match Balance Sheet Cash to the cent!
    assert cf_ending_cash == bs_ending_cash
    assert cf_ending_cash == Decimal("101500.0000")  # 100,000 init + 2000 sale - 500 rent


# ==============================================================================
# 7. PERIOD CLOSING & CONTROLS TESTS
# ==============================================================================

def test_period_closing_reconciliation_gates_and_posting_lock(db_session: Session, setup_operational_business):
    """
    Period Controls Test: Pre-close validation, period closure, posting lock rejection, and audited reopening.
    """
    biz_id = setup_operational_business["biz_a"]

    period = AccountingPeriodService.get_or_create_monthly_period(db_session, biz_id, date(2026, 1, 15))
    db_session.commit()

    # Pre-close checks: Initially passes because ledger is balanced
    checks = PeriodClosingService.run_pre_close_checks(db_session, biz_id, period.id)
    assert checks["is_ready_for_close"] is True

    # Close Period
    closed_period = PeriodClosingService.close_period(db_session, biz_id, period.id, closed_by="controller_mike")
    db_session.commit()
    assert closed_period.is_closed is True

    # Posting into closed period is strictly rejected
    bank_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1020")
    with pytest.raises(PeriodClosedError, match=r"(?i)is closed"):
        LedgerService.create_journal_entry(
            db=db_session,
            business_id=biz_id,
            entry_date=date(2026, 1, 20),
            accounting_date=date(2026, 1, 20),
            description="Unauthorized entry into closed period",
            lines=[
                {"account_id": bank_acc.id, "debit_amount": Decimal("100.00"), "credit_amount": Decimal("0.00")},
                {"account_id": bank_acc.id, "debit_amount": Decimal("0.00"), "credit_amount": Decimal("100.00")},
            ],
            auto_validate=True,
        )

    # Audited Reopening
    reopened = PeriodClosingService.reopen_period(
        db=db_session,
        business_id=biz_id,
        period_id=period.id,
        reopened_by="owner_ceo",
        justification="Authorized audit remediation of vendor rebate accrual",
    )
    db_session.commit()
    assert reopened.is_closed is False


# ==============================================================================
# 8. TENANT ISOLATION TESTS
# ==============================================================================

def test_tenant_isolation_denies_cross_business_access(db_session: Session, setup_operational_business):
    """
    Tenant Isolation Test: Cross-business access to invoices and bills is denied.
    """
    biz_a = setup_operational_business["biz_a"]
    biz_b = setup_operational_business["biz_b"]
    cust_a = setup_operational_business["customer_id"]

    inv_a = ReceivablesService.create_invoice(
        db=db_session,
        business_id=biz_a,
        customer_id=cust_a,
        invoice_date=date(2026, 1, 10),
        due_date=date(2026, 2, 9),
        lines_data=[{"description": "Item", "quantity": 1, "unit_price": Decimal("100.00"), "tax_rate": Decimal("0.05")}],
    )
    db_session.commit()

    # Attempting to issue invoice_a using biz_b credentials must be rejected
    with pytest.raises(ReceivablesError, match="not found"):
        ReceivablesService.issue_invoice(db_session, business_id=biz_b, invoice_id=inv_a.id)
