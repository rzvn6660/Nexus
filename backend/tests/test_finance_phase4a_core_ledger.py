"""Comprehensive Test Suite for NEXUS Finance Brain Phase 4A.
Core Double-Entry Ledger, Chart of Accounts, Period Controls, POS Bridge, and Trial Balance.

Verifies the 10-Point Accounting Integrity Framework, exact decimal precision,
Migration 027 preservation, idempotency, and business isolation.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.expense import Expense
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization
from app.models.finance import (
    Account,
    AccountSubtype,
    AccountType,
    AccountingPeriod,
    FinancialAuditEvent,
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
    NormalBalance,
)
from app.services.finance import (
    AccountValidationError,
    AccountingPeriodService,
    BridgeError,
    ChartOfAccountsService,
    LedgerError,
    LedgerImbalanceError,
    LedgerMutationError,
    LedgerService,
    LedgerValidationError,
    POSBridgeService,
    PeriodClosedError,
    PeriodError,
    TrialBalanceService,
)


@pytest.fixture
def setup_tenants(db_session: Session):
    """Fixture providing two isolated tenant businesses."""
    org_a = Organization(id="org-fin-a", name="Finance Corp A", slug="fin-corp-a")
    biz_a = Business(id="biz-fin-a", organization_id="org-fin-a", name="Retail Boutique A", currency="AED")

    org_b = Organization(id="org-fin-b", name="Finance Corp B", slug="fin-corp-b")
    biz_b = Business(id="biz-fin-b", organization_id="org-fin-b", name="Retail Store B", currency="AED")

    db_session.add_all([org_a, biz_a, org_b, biz_b])
    db_session.commit()
    return {"biz_a": biz_a.id, "biz_b": biz_b.id}


# ==============================================================================
# 1. CHART OF ACCOUNTS TESTS
# ==============================================================================

def test_coa_create_account_and_normal_balance(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]

    # Asset defaults to DEBIT
    cash = ChartOfAccountsService.create_account(
        db=db_session,
        business_id=biz_id,
        account_code="1010",
        account_name="Cash on Hand",
        account_type=AccountType.ASSET.value,
        account_subtype=AccountSubtype.CASH_AND_EQUIVALENTS.value,
        is_monetary=True,
    )
    assert cash.account_code == "1010"
    assert cash.normal_balance == NormalBalance.DEBIT.value
    assert cash.is_monetary is True

    # Liability defaults to CREDIT
    vat = ChartOfAccountsService.create_account(
        db=db_session,
        business_id=biz_id,
        account_code="2210",
        account_name="VAT Output Payable",
        account_type=AccountType.LIABILITY.value,
        account_subtype=AccountSubtype.SALES_TAX_PAYABLE.value,
    )
    assert vat.normal_balance == NormalBalance.CREDIT.value


def test_coa_unique_code_per_business(db_session: Session, setup_tenants):
    biz_a = setup_tenants["biz_a"]
    biz_b = setup_tenants["biz_b"]

    ChartOfAccountsService.create_account(
        db=db_session,
        business_id=biz_a,
        account_code="1010",
        account_name="Cash A",
        account_type=AccountType.ASSET.value,
    )

    # Duplicate code in same business must fail
    with pytest.raises(AccountValidationError, match="already exists"):
        ChartOfAccountsService.create_account(
            db=db_session,
            business_id=biz_a,
            account_code="1010",
            account_name="Duplicate Cash",
            account_type=AccountType.ASSET.value,
        )

    # Same code in different business is permitted
    acc_b = ChartOfAccountsService.create_account(
        db=db_session,
        business_id=biz_b,
        account_code="1010",
        account_name="Cash B",
        account_type=AccountType.ASSET.value,
    )
    assert acc_b.business_id == biz_b


def test_coa_hierarchy_and_cycle_prevention(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]

    parent = ChartOfAccountsService.create_account(
        db=db_session,
        business_id=biz_id,
        account_code="1000",
        account_name="Current Assets",
        account_type=AccountType.ASSET.value,
    )
    child = ChartOfAccountsService.create_account(
        db=db_session,
        business_id=biz_id,
        account_code="1010",
        account_name="Cash",
        account_type=AccountType.ASSET.value,
        parent_account_id=parent.id,
    )
    assert child.parent_account_id == parent.id

    # Self-parenting prohibited
    with pytest.raises(AccountValidationError, match="cannot be its own parent"):
        ChartOfAccountsService.update_account(
            db=db_session,
            business_id=biz_id,
            account_id=child.id,
            parent_account_id=child.id,
        )

    # Cyclic hierarchy prohibited (parent -> child, then parent's parent -> child)
    with pytest.raises(AccountValidationError, match="Cyclic hierarchy detected"):
        ChartOfAccountsService.update_account(
            db=db_session,
            business_id=biz_id,
            account_id=parent.id,
            parent_account_id=child.id,
        )


def test_coa_seed_default_chart_of_accounts(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    accounts = ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id, currency="AED")

    assert len(accounts) >= 25
    codes = {acc.account_code for acc in accounts}
    assert "1010" in codes  # Cash
    assert "1100" in codes  # AR
    assert "1210" in codes  # Inventory
    assert "1399" in codes  # Suspense Uncosted Holds
    assert "2010" in codes  # AP
    assert "2210" in codes  # VAT Output
    assert "4010" in codes  # Gross Sales
    assert "5010" in codes  # COGS
    assert "6010" in codes  # Rent
    assert "8100" in codes  # Unrealized FX


# ==============================================================================
# 2. ACCOUNTING PERIOD CONTROLS TESTS
# ==============================================================================

def test_accounting_period_lifecycle_and_locks(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]

    period = AccountingPeriodService.create_period(
        db=db_session,
        business_id=biz_id,
        period_code="2026-01",
        period_name="January 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )
    assert period.is_closed is False

    # Validating date in open period succeeds
    p = AccountingPeriodService.validate_posting_date(db_session, biz_id, date(2026, 1, 15))
    assert p.id == period.id

    # Close period
    AccountingPeriodService.close_period(db_session, biz_id, period.id, closed_by="owner-1")
    assert period.is_closed is True
    assert period.closed_at is not None

    # Validating date in closed period raises PeriodClosedError
    with pytest.raises(PeriodClosedError, match="is CLOSED"):
        AccountingPeriodService.validate_posting_date(db_session, biz_id, date(2026, 1, 15))

    # Reopen period restores posting capability
    AccountingPeriodService.reopen_period(db_session, biz_id, period.id)
    assert period.is_closed is False
    p_reopened = AccountingPeriodService.validate_posting_date(db_session, biz_id, date(2026, 1, 15))
    assert p_reopened.id == period.id


# ==============================================================================
# 3. GENERAL LEDGER JOURNAL LIFECYCLE & BALANCING TESTS
# ==============================================================================

def test_journal_balanced_lifecycle_draft_to_posted(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    # 1. Create DRAFT entry
    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 10),
        accounting_date=date(2026, 1, 10),
        description="Cash merchandise sale",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("500.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("500.0000")},
        ],
    )
    assert entry.status == JournalEntryStatus.DRAFT.value
    assert entry.total_debit == Decimal("500.0000")
    assert entry.total_credit == Decimal("500.0000")
    assert entry.is_balanced is True

    # 2. Validate entry
    validated = LedgerService.validate_entry(db_session, biz_id, entry.id)
    assert validated.status == JournalEntryStatus.VALIDATED.value

    # 3. Post entry
    posted = LedgerService.post_entry(db_session, biz_id, entry.id, posted_by="user-owner")
    assert posted.status == JournalEntryStatus.POSTED.value
    assert posted.posted_at is not None
    assert posted.posted_by == "user-owner"
    assert posted.entry_hash is not None
    assert posted.prev_hash == "GENESIS"

    # Audit event created
    audit = db_session.query(FinancialAuditEvent).filter(
        FinancialAuditEvent.target_id == posted.id
    ).one()
    assert audit.event_category == "JOURNAL_POST"


def test_journal_unbalanced_rejected(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    # Unbalanced: 500 Dr vs 400 Cr
    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 10),
        accounting_date=date(2026, 1, 10),
        description="Unbalanced entry test",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("500.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("400.0000")},
        ],
    )

    with pytest.raises(LedgerImbalanceError, match="is unbalanced"):
        LedgerService.validate_entry(db_session, biz_id, entry.id)

    with pytest.raises(LedgerImbalanceError):
        LedgerService.post_entry(db_session, biz_id, entry.id)


def test_journal_posted_immutability(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 10),
        accounting_date=date(2026, 1, 10),
        description="Immutable entry",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("300.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("300.0000")},
        ],
        auto_validate=True,
    )
    posted = LedgerService.post_entry(db_session, biz_id, entry.id)

    # Attempting to edit posted entry must fail
    with pytest.raises(LedgerMutationError, match="immutable"):
        LedgerService.update_draft_entry(db_session, biz_id, posted.id, description="Attempted modification")

    # Attempting to delete posted entry must fail
    with pytest.raises(LedgerMutationError, match="cannot be deleted"):
        LedgerService.delete_draft_entry(db_session, biz_id, posted.id)


def test_journal_reversal_integrity(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 10),
        accounting_date=date(2026, 1, 10),
        description="Entry to reverse",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("1000.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("1000.0000")},
        ],
        auto_validate=True,
    )
    posted = LedgerService.post_entry(db_session, biz_id, entry.id)

    # Execute reversal
    orig, rev = LedgerService.reverse_entry(
        db=db_session,
        business_id=biz_id,
        entry_id=posted.id,
        reason="Customer returned merchandise",
        reversed_by="owner-user",
    )

    assert orig.status == JournalEntryStatus.REVERSED.value
    assert orig.reversed_by_id == rev.id
    assert rev.status == JournalEntryStatus.POSTED.value
    assert rev.reversal_of_id == orig.id

    # Verify debits and credits were exactly inverted
    rev_cash_line = [l for l in rev.lines if l.account_id == cash.id][0]
    rev_sales_line = [l for l in rev.lines if l.account_id == sales.id][0]
    assert rev_cash_line.credit_amount == Decimal("1000.0000")
    assert rev_cash_line.debit_amount == Decimal("0.0000")
    assert rev_sales_line.debit_amount == Decimal("1000.0000")
    assert rev_sales_line.credit_amount == Decimal("0.0000")


def test_tamper_evident_hash_chain(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    e1 = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 1),
        accounting_date=date(2026, 1, 1),
        description="Entry 1",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
        ],
        auto_validate=True,
    )
    p1 = LedgerService.post_entry(db_session, biz_id, e1.id)
    assert p1.prev_hash == "GENESIS"
    assert p1.entry_hash is not None

    e2 = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 2),
        accounting_date=date(2026, 1, 2),
        description="Entry 2",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("200.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("200.0000")},
        ],
        auto_validate=True,
    )
    p2 = LedgerService.post_entry(db_session, biz_id, e2.id)
    assert p2.prev_hash == p1.entry_hash
    assert p2.entry_hash is not None
    assert p2.entry_hash != p1.entry_hash


# ==============================================================================
# 4. POS-TO-LEDGER BRIDGE & MIGRATION 027 PRESERVATION TESTS
# ==============================================================================

def test_pos_bridge_sale_posting_and_idempotency(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    # Create customer and sale
    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-001",
        name="Fatima Al Mansoor",
        email="fatima@test.ae",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust)
    db_session.flush()

    sale = Sale(
        business_id=biz_id,
        transaction_number="INV-2026-001",
        customer_id=cust.id,
        transaction_date=datetime(2026, 1, 15, 14, 30, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("1000.00"),
        discount_amount=Decimal("50.00"),
        tax_amount=Decimal("47.50"),
        total_amount=Decimal("997.50"),  # 1000 - 50 + 47.50 = 997.50
    )
    db_session.add(sale)
    db_session.commit()

    # First sync: posts successfully
    res1 = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
    assert res1["status"] == "POSTED"
    entry1_id = res1["journal_entry_id"]

    # Verify journal lines
    entry1 = LedgerService.get_entry_by_id(db_session, biz_id, entry1_id)
    assert entry1.status == JournalEntryStatus.POSTED.value
    assert entry1.total_debit == entry1.total_credit
    assert entry1.total_debit == Decimal("1047.5000")  # Dr Cash (997.50) + Dr Discount (50.00) = 1047.50

    # Second sync: idempotent, skips duplicate creation
    res2 = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
    assert res2["status"] == "ALREADY_POSTED"
    assert res2["journal_entry_id"] == entry1_id


def test_pos_bridge_preserves_migration_027_missing_cost(db_session: Session, setup_tenants):
    """
    Migration 027 allows Product.unit_cost to be NULL.
    The POS Bridge must NOT fabricate zero cost; it posts revenue and flags uncosted hold.
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-002",
        name="Tariq Hassan",
        email="tariq@test.ae",
        city="Sharjah",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
    )
    prod_null_cost = Product(
        sku="SKU-UNCOSTED-01",
        name="Uncosted Imported Item",
        category="Perfume",
        subcategory="Fragrance",
        selling_price=Decimal("200.00"),
        unit_cost=None,  # Migration 027: missing cost!
        business_id=biz_id,
    )
    db_session.add_all([cust, prod_null_cost])
    db_session.flush()

    sale = Sale(
        business_id=biz_id,
        transaction_number="INV-2026-UNCOSTED",
        customer_id=cust.id,
        transaction_date=datetime(2026, 1, 20, 10, 0, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("200.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("10.00"),
        total_amount=Decimal("210.00"),
    )
    db_session.add(sale)
    db_session.flush()

    item = SaleItem(
        sale_id=sale.id,
        product_id=prod_null_cost.id,
        quantity=1,
        unit_price=Decimal("200.00"),
        discount_amount=Decimal("0.00"),
        line_total=Decimal("200.00"),
    )
    db_session.add(item)
    db_session.commit()

    res = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
    assert res["status"] == "POSTED"
    assert res["uncosted_hold"] is True
    assert res["total_cogs_recognized"] == "UNAVAILABLE"

    # Verify no COGS account lines were created with 0.00
    entry = LedgerService.get_entry_by_id(db_session, biz_id, res["journal_entry_id"])
    cogs_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "5010")
    cogs_lines = [l for l in entry.lines if l.account_id == cogs_acc.id]
    assert len(cogs_lines) == 0  # Zero-cost COGS was NOT fabricated!


def test_pos_bridge_fully_costed_sales_recognizes_cogs(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-003",
        name="Zaid Omar",
        email="zaid@test.ae",
        city="Abu Dhabi",
        customer_segment="VIP",
        acquisition_date=date(2025, 1, 1),
    )
    prod = Product(
        sku="SKU-COSTED-01",
        name="Fully Costed Watch",
        category="Accessories",
        subcategory="Watches",
        selling_price=Decimal("500.00"),
        unit_cost=Decimal("200.00"),  # Verified cost!
        business_id=biz_id,
    )
    db_session.add_all([cust, prod])
    db_session.flush()

    sale = Sale(
        business_id=biz_id,
        transaction_number="INV-2026-COSTED",
        customer_id=cust.id,
        transaction_date=datetime(2026, 1, 22, 12, 0, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("500.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("25.00"),
        total_amount=Decimal("525.00"),
    )
    db_session.add(sale)
    db_session.flush()

    item = SaleItem(
        sale_id=sale.id,
        product_id=prod.id,
        quantity=2,
        unit_price=Decimal("500.00"),
        discount_amount=Decimal("0.00"),
        line_total=Decimal("1000.00"),
    )
    db_session.add(item)
    db_session.commit()

    res = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
    assert res["status"] == "POSTED"
    assert res["uncosted_hold"] is False
    assert res["total_cogs_recognized"] == "400.0000"  # 2 units * 200.00 = 400.00

    entry = LedgerService.get_entry_by_id(db_session, biz_id, res["journal_entry_id"])
    cogs_acc = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "5010")
    cogs_line = [l for l in entry.lines if l.account_id == cogs_acc.id][0]
    assert cogs_line.debit_amount == Decimal("400.0000")


def test_pos_bridge_expense_sync_and_idempotency(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    exp = Expense(
        business_id=biz_id,
        expense_date=date(2026, 1, 5),
        category="Rent",
        description="Showroom January Lease",
        amount=Decimal("15000.00"),
        recurring=True,
    )
    db_session.add(exp)
    db_session.commit()

    # First sync
    res1 = POSBridgeService.sync_expense_to_ledger(db_session, biz_id, exp.id)
    assert res1["status"] == "POSTED"

    entry1 = LedgerService.get_entry_by_id(db_session, biz_id, res1["journal_entry_id"])
    assert entry1.total_debit == Decimal("15000.0000")
    assert entry1.total_credit == Decimal("15000.0000")

    # Second sync: idempotent
    res2 = POSBridgeService.sync_expense_to_ledger(db_session, biz_id, exp.id)
    assert res2["status"] == "ALREADY_POSTED"
    assert res2["journal_entry_id"] == entry1.id


# ==============================================================================
# 5. TRIAL BALANCE TESTS
# ==============================================================================

def test_trial_balance_deterministic_aggregation(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")
    rent = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "6010")

    # Entry 1: Sale of AED 2,000
    e1 = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 10),
        accounting_date=date(2026, 1, 10),
        description="Sale",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("2000.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("2000.0000")},
        ],
        auto_validate=True,
    )
    LedgerService.post_entry(db_session, biz_id, e1.id)

    # Entry 2: Rent expense of AED 800
    e2 = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 12),
        accounting_date=date(2026, 1, 12),
        description="Rent",
        lines=[
            {"account_id": rent.id, "debit_amount": Decimal("800.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": cash.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("800.0000")},
        ],
        auto_validate=True,
    )
    LedgerService.post_entry(db_session, biz_id, e2.id)

    # Entry 3: Unposted DRAFT entry (AED 50,000) - MUST BE EXCLUDED!
    e3 = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 15),
        accounting_date=date(2026, 1, 15),
        description="Unposted draft",
        lines=[
            {"account_id": cash.id, "debit_amount": Decimal("50000.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("50000.0000")},
        ],
    )

    tb = TrialBalanceService.generate_trial_balance(db_session, biz_id, as_of_date=date(2026, 1, 31))

    assert tb.is_balanced is True
    assert tb.total_debits == Decimal("2800.0000")   # 2000 cash Dr + 800 rent Dr
    assert tb.total_credits == Decimal("2800.0000")  # 2000 sales Cr + 800 cash Cr
    assert tb.imbalance_variance == Decimal("0.0000")

    # Verify Cash Net Debit = 2000 - 800 = 1200
    cash_tb = [row for row in tb.line_items if row.account_code == "1010"][0]
    assert cash_tb.debit_total == Decimal("2000.0000")
    assert cash_tb.credit_total == Decimal("800.0000")
    assert cash_tb.net_debit == Decimal("1200.0000")
    assert cash_tb.net_credit == Decimal("0.0000")


# ==============================================================================
# 6. BUSINESS ISOLATION & DECIMAL PRECISION TESTS
# ==============================================================================

def test_business_isolation_access_denial(db_session: Session, setup_tenants):
    biz_a = setup_tenants["biz_a"]
    biz_b = setup_tenants["biz_b"]

    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_a)
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_b)

    cash_b = ChartOfAccountsService.get_account_by_code(db_session, biz_b, "1010")

    # Attempting to post in Biz A using Biz B's account must fail
    with pytest.raises(LedgerValidationError, match="does not exist in business"):
        LedgerService.create_journal_entry(
            db=db_session,
            business_id=biz_a,
            entry_date=date(2026, 1, 10),
            accounting_date=date(2026, 1, 10),
            description="Cross-tenant breach attempt",
            lines=[
                {"account_id": cash_b.id, "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
                {"account_id": cash_b.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
            ],
            auto_validate=True,
        )


def test_exact_decimal_precision_no_float_drift(db_session: Session, setup_tenants):
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    # High-precision values prone to IEEE 754 binary floating point errors (0.1 + 0.2 != 0.3)
    val_a = Decimal("0.1001")
    val_b = Decimal("0.2002")
    val_sum = Decimal("0.3003")

    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 10),
        accounting_date=date(2026, 1, 10),
        description="Exact Decimal arithmetic test",
        lines=[
            {"account_id": cash.id, "debit_amount": val_a, "credit_amount": Decimal("0.0000")},
            {"account_id": cash.id, "debit_amount": val_b, "credit_amount": Decimal("0.0000")},
            {"account_id": sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": val_sum},
        ],
        auto_validate=True,
    )
    posted = LedgerService.post_entry(db_session, biz_id, entry.id)

    assert posted.total_debit == val_sum
    assert posted.total_credit == val_sum
    assert posted.total_debit == posted.total_credit
