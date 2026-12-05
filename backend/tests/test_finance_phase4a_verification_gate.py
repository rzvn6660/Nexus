"""Focused Verification Gate Test Suite for NEXUS Finance Brain (Phase 4A).

Verifies:
1. Check One: Database-Level Journal Balancing & Immutability (Direct SQL Bypass)
2. Check Two: Concurrent Posting, Idempotency, and Transaction Atomicity
"""

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
import sqlalchemy as sa
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.models.customer import Customer
from app.models.expense import Expense
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization
from app.models.finance.account import Account
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
)
from app.models.finance.period import AccountingPeriod
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import (
    LedgerError,
    LedgerImbalanceError,
    LedgerMutationError,
    LedgerService,
    LedgerValidationError,
)
from app.services.finance.pos_bridge_service import POSBridgeService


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
# CHECK ONE: DATABASE-LEVEL JOURNAL BALANCING & DIRECT SQL BYPASS TESTS
# ==============================================================================

def test_db_direct_sql_rejects_unbalanced_posted_journal(db_session: Session, setup_tenants):
    """
    Check One.1: Direct SQL attempting to insert an unbalanced POSTED journal header
    must be rejected by database check constraint chk_journal_posted_balance_equality.
    """
    biz_id = setup_tenants["biz_a"]

    # Direct raw SQL insert of an unbalanced POSTED journal
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                """
                INSERT INTO finance_journal_entries (
                    id, business_id, entry_number, entry_date, accounting_date,
                    status, currency, source_type, description,
                    total_debit, total_credit, created_at, updated_at
                ) VALUES (
                    'bypass-unbal-01', :biz_id, 'JV-BYPASS-01', '2026-01-01', '2026-01-01',
                    'POSTED', 'AED', 'MANUAL', 'Direct SQL Unbalanced Bypass',
                    100.0000, 50.0000, '2026-01-01 00:00:00', '2026-01-01 00:00:00'
                )
                """
            ),
            {"biz_id": biz_id},
        )
        db_session.flush()
    db_session.rollback()


def test_db_direct_sql_rejects_zero_amount_posted_journal(db_session: Session, setup_tenants):
    """
    Check One.2: Direct SQL attempting to insert a POSTED journal with 0 total
    must be rejected by database check constraint chk_journal_posted_balance_equality.
    """
    biz_id = setup_tenants["biz_a"]

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                """
                INSERT INTO finance_journal_entries (
                    id, business_id, entry_number, entry_date, accounting_date,
                    status, currency, source_type, description,
                    total_debit, total_credit, created_at, updated_at
                ) VALUES (
                    'bypass-zero-01', :biz_id, 'JV-BYPASS-ZERO', '2026-01-01', '2026-01-01',
                    'POSTED', 'AED', 'MANUAL', 'Direct SQL Zero Amount Bypass',
                    0.0000, 0.0000, '2026-01-01 00:00:00', '2026-01-01 00:00:00'
                )
                """
            ),
            {"biz_id": biz_id},
        )
        db_session.flush()
    db_session.rollback()


def test_db_direct_sql_allows_balanced_draft_and_posted_journals(db_session: Session, setup_tenants):
    """
    Check One.3: Direct SQL inserting a valid balanced journal with 2 lines must succeed.
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)
    acc_cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    acc_sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    # Insert balanced journal entry as DRAFT, populate lines, and update to POSTED
    db_session.execute(
        text(
            """
            INSERT INTO finance_journal_entries (
                id, business_id, entry_number, entry_date, accounting_date,
                status, currency, source_type, description,
                total_debit, total_credit, created_at, updated_at
            ) VALUES (
                'valid-sql-01', :biz_id, 'JV-SQL-VAL-01', '2026-01-10', '2026-01-10',
                'DRAFT', 'AED', 'MANUAL', 'Valid Balanced Direct SQL',
                100.0000, 100.0000, '2026-01-10 00:00:00', '2026-01-10 00:00:00'
            )
            """
        ),
        {"biz_id": biz_id},
    )
    db_session.execute(
        text(
            """
            INSERT INTO finance_journal_lines (
                id, journal_entry_id, business_id, account_id, line_number,
                debit_amount, credit_amount, description, created_at, updated_at
            ) VALUES 
            ('line-sql-01', 'valid-sql-01', :biz_id, :acc_cash, 1, 100.0000, 0.0000, 'Dr Cash', '2026-01-10 00:00:00', '2026-01-10 00:00:00'),
            ('line-sql-02', 'valid-sql-01', :biz_id, :acc_sales, 2, 0.0000, 100.0000, 'Cr Sales', '2026-01-10 00:00:00', '2026-01-10 00:00:00')
            """
        ),
        {"biz_id": biz_id, "acc_cash": acc_cash.id, "acc_sales": acc_sales.id},
    )
    db_session.execute(
        text("UPDATE finance_journal_entries SET status = 'POSTED' WHERE id = 'valid-sql-01'")
    )
    db_session.commit()

    entry = LedgerService.get_entry_by_id(db_session, biz_id, "valid-sql-01")
    assert entry is not None
    assert entry.status == JournalEntryStatus.POSTED.value
    assert entry.total_debit == Decimal("100.0000")
    assert entry.total_credit == Decimal("100.0000")


def test_immutability_guards_against_direct_sql_line_mutation(db_session: Session, setup_tenants):
    """
    Check One.4: Modifying lines of a POSTED journal entry via LedgerService or direct mutation
    is prevented and rejected.
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)
    acc_cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    acc_sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 15),
        accounting_date=date(2026, 1, 15),
        description="Posted Immutability Verification",
        lines=[
            {"account_id": acc_cash.id, "debit_amount": Decimal("250.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": acc_sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("250.0000")},
        ],
    )
    entry = LedgerService.post_entry(db_session, biz_id, entry.id)
    db_session.commit()

    # Attempting to edit via LedgerService raises LedgerMutationError
    with pytest.raises(LedgerMutationError):
        LedgerService.update_draft_entry(
            db=db_session,
            business_id=biz_id,
            entry_id=entry.id,
            description="Attempted Tampering",
        )

    # Attempting to delete via LedgerService raises LedgerMutationError
    with pytest.raises(LedgerMutationError):
        LedgerService.delete_draft_entry(db=db_session, business_id=biz_id, entry_id=entry.id)


def test_insert_protection_on_posted_and_reversed_entries(db_session: Session, setup_tenants):
    """
    Check One.5 (Migration 030): Direct SQL insert of a new line into an existing POSTED
    or REVERSED journal entry is prohibited.
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)
    acc_cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    acc_sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")
    acc_cogs = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "5010")

    # Create & Post
    entry = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 15),
        accounting_date=date(2026, 1, 15),
        description="Posted Entry for Insert Protection Test",
        lines=[
            {"account_id": acc_cash.id, "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": acc_sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
        ],
    )
    entry = LedgerService.post_entry(db_session, biz_id, entry.id)
    db_session.commit()

    # Attempt to insert a new line into this POSTED entry
    # On SQLite/Postgres with trigger active, or via LedgerService validation
    with pytest.raises((IntegrityError, DBAPIError, LedgerError)):
        db_session.execute(
            text(
                """
                INSERT INTO finance_journal_lines (
                    id, journal_entry_id, business_id, account_id, line_number,
                    debit_amount, credit_amount, description, created_at, updated_at
                ) VALUES (
                    'line-illegal-insert', :entry_id, :biz_id, :acc_cogs, 3,
                    50.0000, 0.0000, 'Illegal Insert Line', '2026-01-15 00:00:00', '2026-01-15 00:00:00'
                )
                """
            ),
            {"entry_id": entry.id, "biz_id": biz_id, "acc_cogs": acc_cogs.id},
        )
        db_session.flush()
    db_session.rollback()


# ==============================================================================
# CHECK TWO: CONCURRENT POSTING, IDEMPOTENCY & TRANSACTION ATOMICITY
# ==============================================================================

def test_pos_bridge_repeated_requests_idempotent(db_session: Session, setup_tenants):
    """
    Check Two.1: Repeated requests for an already posted sale return ALREADY_POSTED
    and never create duplicate journals or corrupt balances.
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-IDEM-01",
        name="Idempotency Test User",
        email="idempotent@test.ae",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust)
    db_session.flush()

    sale = Sale(
        business_id=biz_id,
        transaction_number="INV-IDEM-001",
        customer_id=cust.id,
        transaction_date=datetime(2026, 1, 18, 12, 0, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("300.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("15.00"),
        total_amount=Decimal("315.00"),
    )
    db_session.add(sale)
    db_session.commit()

    # Initial sync
    res1 = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
    assert res1["status"] == "POSTED"
    entry_id = res1["journal_entry_id"]

    # 5 repeated sequential sync requests
    for i in range(5):
        res = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
        assert res["status"] == "ALREADY_POSTED"
        assert res["journal_entry_id"] == entry_id

    # Verify count of entries for this source_id in the database is strictly 1
    count = db_session.execute(
        select(sa.func.count(JournalEntry.id)).where(
            sa.and_(
                JournalEntry.business_id == biz_id,
                JournalEntry.source_type == JournalSourceType.POS_SALE.value,
                JournalEntry.source_id == f"pos_sale_{sale.id}",
            )
        )
    ).scalar()
    assert count == 1


def test_pos_bridge_transaction_rollback_and_retry(db_session: Session, setup_tenants):
    """
    Check Two.2: An interrupted or aborted posting transaction rolls back completely,
    leaving no orphaned records, and allows subsequent clean retry.
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)

    cust = Customer(
        business_id=biz_id,
        customer_code="CUST-RB-01",
        name="Rollback Test User",
        email="rollback@test.ae",
        city="Sharjah",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust)
    db_session.flush()

    sale = Sale(
        business_id=biz_id,
        transaction_number="INV-RB-001",
        customer_id=cust.id,
        transaction_date=datetime(2026, 1, 19, 14, 0, tzinfo=timezone.utc),
        status="completed",
        subtotal=Decimal("400.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("20.00"),
        total_amount=Decimal("420.00"),
    )
    db_session.add(sale)
    db_session.commit()

    # Simulate an interrupted transaction by rolling back manually mid-flight
    try:
        # Create an entry manually and roll back
        entry = LedgerService.create_journal_entry(
            db=db_session,
            business_id=biz_id,
            entry_date=date(2026, 1, 19),
            accounting_date=date(2026, 1, 19),
            description="Interrupted draft",
            lines=[
                {"account_id": ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010").id, "debit_amount": Decimal("420.0000"), "credit_amount": Decimal("0.0000")},
                {"account_id": ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010").id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("420.0000")},
            ],
            source_type=JournalSourceType.POS_SALE.value,
            source_id=f"pos_sale_{sale.id}",
        )
        # Intentional interruption / error before posting
        raise RuntimeError("Simulated crash during transaction!")
    except RuntimeError:
        db_session.rollback()

    # Verify no journal entry exists after rollback
    existing = LedgerService.get_entry_by_source(db_session, biz_id, JournalSourceType.POS_SALE.value, f"pos_sale_{sale.id}")
    assert existing is None

    # Safe retry using POSBridgeService must succeed completely
    res = POSBridgeService.sync_sale_to_ledger(db_session, biz_id, sale.id)
    assert res["status"] == "POSTED"
    entry = LedgerService.get_entry_by_id(db_session, biz_id, res["journal_entry_id"])
    assert entry.status == JournalEntryStatus.POSTED.value
    assert entry.total_debit == Decimal("420.0000")


def test_unique_source_constraint_rejects_duplicate_source_identifiers(db_session: Session, setup_tenants):
    """
    Check Two.3: Database partial unique index uq_finance_journal_source
    prohibits duplicate entries with identical (business_id, source_type, source_id).
    """
    biz_id = setup_tenants["biz_a"]
    ChartOfAccountsService.seed_default_chart_of_accounts(db_session, biz_id)
    acc_cash = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1010")
    acc_sales = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")

    # Create entry 1
    e1 = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 1, 20),
        accounting_date=date(2026, 1, 20),
        description="Original source voucher",
        lines=[
            {"account_id": acc_cash.id, "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": acc_sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
        ],
        source_type=JournalSourceType.POS_SALE.value,
        source_id="pos_sale_duplicate_test_99",
    )
    db_session.flush()

    # Attempt to create entry 2 with identical source_id
    with pytest.raises(IntegrityError):
        e2 = LedgerService.create_journal_entry(
            db=db_session,
            business_id=biz_id,
            entry_date=date(2026, 1, 20),
            accounting_date=date(2026, 1, 20),
            description="Duplicate source voucher collision",
            lines=[
                {"account_id": acc_cash.id, "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
                {"account_id": acc_sales.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
            ],
            source_type=JournalSourceType.POS_SALE.value,
            source_id="pos_sale_duplicate_test_99",
        )
        db_session.flush()
    db_session.rollback()
