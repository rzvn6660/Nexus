"""R1 Acceptance Test Suite: Cryptographic Ledger Integrity, Audit Immutability & Maker/Checker SoD."""

import sqlite3
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.audit import AuditImmutabilityError, FinancialAuditEvent
from app.models.finance.journal import JournalEntry, JournalEntryStatus, JournalSourceType
from app.models.finance.payables import Supplier
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.finance.ledger_integrity import compute_journal_hash_v1, write_ledger_checkpoint
from app.services.finance.ledger_service import LedgerService
from app.services.finance.maker_checker_service import (
    POLICY_SOLE_PROPRIETOR_DISCLOSURE,
    MakerCheckerService,
    MakerCheckerViolationError,
    PostApprovalMutationError,
)
from app.services.finance.payables_service import PayablesError, PayablesService
from app.services.finance.purchases_and_expenses_service import (
    ExpenseWorkflowError,
    PurchasesAndExpensesService,
)
from app.services.finance.receivables_service import ReceivablesService
from scripts.verify_ledger_chain import verify_ledger_chain
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def r1_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    db_url = f"sqlite:///{path}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    org = Organization(id="org_r1", name="R1 Test Org", slug="r1-test-org")
    session.add(org)
    user_maker = UserIdentity(id="user_maker", email="maker@nexus.test", full_name="Maker User", password_hash="x", is_active=True)
    user_checker = UserIdentity(id="user_checker", email="checker@nexus.test", full_name="Checker User", password_hash="x", is_active=True)
    user_owner = UserIdentity(id="user_owner", email="owner@nexus.test", full_name="Owner User", password_hash="x", is_active=True)
    session.add_all([user_maker, user_checker, user_owner])
    session.flush()

    session.add_all([
        OrganizationMembership(organization_id="org_r1", user_id="user_maker", role="admin"),
        OrganizationMembership(organization_id="org_r1", user_id="user_checker", role="admin"),
        OrganizationMembership(organization_id="org_r1", user_id="user_owner", role="owner"),
    ])
    biz = Business(id="biz_r1", organization_id="org_r1", name="R1 Biz", currency="AED")
    session.add(biz)

    acc_cash = Account(
        id="acc_cash", business_id="biz_r1", account_code="1010", account_name="Cash",
        account_type=AccountType.ASSET.value, account_subtype=AccountSubtype.CASH_AND_EQUIVALENTS.value,
        normal_balance=NormalBalance.DEBIT.value,
    )
    acc_rev = Account(
        id="acc_rev", business_id="biz_r1", account_code="4010", account_name="Sales",
        account_type=AccountType.REVENUE.value, account_subtype=AccountSubtype.OPERATING_REVENUE.value,
        normal_balance=NormalBalance.CREDIT.value,
    )
    acc_exp = Account(
        id="acc_exp", business_id="biz_r1", account_code="6060", account_name="Supplies",
        account_type=AccountType.EXPENSE.value, account_subtype=AccountSubtype.OPERATING_EXPENSE.value,
        normal_balance=NormalBalance.DEBIT.value,
    )
    acc_ap = Account(
        id="acc_ap", business_id="biz_r1", account_code="2010", account_name="AP",
        account_type=AccountType.LIABILITY.value, account_subtype=AccountSubtype.ACCOUNTS_PAYABLE.value,
        normal_balance=NormalBalance.CREDIT.value,
    )
    acc_vat_in = Account(
        id="acc_vat_in", business_id="biz_r1", account_code="2220", account_name="VAT Input",
        account_type=AccountType.ASSET.value, account_subtype=AccountSubtype.OTHER_ASSETS.value,
        normal_balance=NormalBalance.DEBIT.value,
    )
    period = AccountingPeriod(
        id="per_2026_12", business_id="biz_r1", period_code="2026-12",
        period_name="Dec 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
    )
    session.add_all([acc_cash, acc_rev, acc_exp, acc_ap, acc_vat_in, period])
    session.commit()

    yield session, db_url, path

    session.close()
    engine.dispose()
    Path(path).unlink(missing_ok=True)


def _post_sample_journal(session, idx: int, maker: str = "user_maker", checker: str = "user_checker") -> JournalEntry:
    entry = LedgerService.create_journal_entry(
        db=session,
        business_id="biz_r1",
        entry_date=date(2026, 12, 1),
        accounting_date=date(2026, 12, 1),
        description=f"Sample entry {idx}",
        lines=[
            {"account_id": "acc_cash", "debit_amount": Decimal("100.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": "acc_rev", "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100.0000")},
        ],
        created_by=maker,
    )
    posted = LedgerService.post_entry(
        db=session, business_id="biz_r1", entry_id=entry.id, posted_by=checker, actor_role="admin"
    )
    session.commit()
    return posted


def test_r1_01_orm_audit_immutability_blocks_update_and_delete(r1_db):
    session, _, _ = r1_db
    _post_sample_journal(session, 1)
    audit = session.query(FinancialAuditEvent).first()
    assert audit is not None
    assert audit.audit_sequence == 1
    assert audit.event_hash is not None

    audit.actor_id = "tampered"
    with pytest.raises(AuditImmutabilityError):
        session.flush()
    session.rollback()

    audit = session.query(FinancialAuditEvent).first()
    session.delete(audit)
    with pytest.raises(AuditImmutabilityError):
        session.flush()
    session.rollback()


def test_r1_02_v2_rfc8785_chain_and_clean_room_verifier_valid(r1_db):
    session, db_url, _ = r1_db
    e1 = _post_sample_journal(session, 1)
    e2 = _post_sample_journal(session, 2)
    e3 = _post_sample_journal(session, 3)

    assert e1.hash_version == 2 and e1.chain_sequence == 1 and e1.prev_hash == "GENESIS"
    assert e2.chain_sequence == 2 and e2.prev_hash == e1.entry_hash
    assert e3.chain_sequence == 3 and e3.prev_hash == e2.entry_hash
    assert e3.signature_algorithm == "hmac-sha256" and e3.signature_hex

    report = verify_ledger_chain(db_url, "biz_r1")
    assert report["chain_status"] == "VALID"
    assert report["total_posted_entries"] == 3
    assert report["anomalies_detected"] == 0


def test_r1_03_tamper_drills_content_gap_signature_and_truncation(r1_db, tmp_path):
    session, db_url, db_path = r1_db
    e1 = _post_sample_journal(session, 1)
    e2 = _post_sample_journal(session, 2)
    e3 = _post_sample_journal(session, 3)

    cp_file = tmp_path / "checkpoints.jsonl"
    write_ledger_checkpoint(session, "biz_r1", e3.chain_sequence, e3.entry_hash, checkpoint_path=cp_file)
    assert verify_ledger_chain(db_url, "biz_r1", str(cp_file))["chain_status"] == "VALID"

    # Drill A: Tail truncation (delete entry 3 via raw SQL)
    conn = sqlite3.connect(db_path)
    conn.execute("DELETE FROM finance_journal_lines WHERE journal_entry_id = ?", (e3.id,))
    conn.execute("DELETE FROM finance_journal_entries WHERE id = ?", (e3.id,))
    conn.commit()
    rep_trunc = verify_ledger_chain(db_url, "biz_r1", str(cp_file))
    assert rep_trunc["chain_status"] == "COMPROMISED"
    assert any(a["code"] == "LEDGER_TRUNCATION_DETECTED" for a in rep_trunc["anomalies"])

    # Drill B: Content alteration on e1 (flip is_self_approved)
    conn.execute("UPDATE finance_journal_entries SET is_self_approved = 1 WHERE id = ?", (e1.id,))
    conn.commit()
    rep_content = verify_ledger_chain(db_url, "biz_r1")
    assert any(a["code"] == "LEDGER_CONTENT_CORRUPTED" for a in rep_content["anomalies"])

    # Drill C: Signature forgery on e2
    conn.execute("UPDATE finance_journal_entries SET signature_hex = 'deadbeef' WHERE id = ?", (e2.id,))
    conn.commit()
    conn.close()
    rep_sig = verify_ledger_chain(db_url, "biz_r1")
    assert any(a["code"] == "LEDGER_SIGNATURE_INVALID" for a in rep_sig["anomalies"])


def test_r1_04_maker_checker_dual_control_and_self_approval_rejection(r1_db):
    session, _, _ = r1_db
    sup = Supplier(id="sup_1", business_id="biz_r1", supplier_code="SUP-1", supplier_name="Acme")
    session.add(sup)
    session.flush()

    bill = PayablesService.create_vendor_bill(
        db=session,
        business_id="biz_r1",
        supplier_id="sup_1",
        bill_number="BILL-001",
        bill_date=date(2026, 12, 1),
        due_date=date(2026, 12, 15),
        lines_data=[{"description": "Paper", "quantity": 1, "unit_price": 100, "tax_rate": Decimal("0.00")}],
        created_by="user_maker",
    )
    session.commit()

    with pytest.raises(MakerCheckerViolationError):
        PayablesService.approve_bill(session, "biz_r1", bill.id, posted_by="user_maker", actor_role="admin")

    approved = PayablesService.approve_bill(session, "biz_r1", bill.id, posted_by="user_checker", actor_role="admin")
    assert approved.status == "APPROVED"
    assert approved.created_by == "user_maker"
    assert approved.approved_by == "user_checker"
    assert approved.is_self_approved is False


def test_r1_05_sole_proprietor_and_emergency_override_disclosed(r1_db):
    session, _, _ = r1_db
    # Emergency break-glass by owner
    entry = LedgerService.create_journal_entry(
        db=session, business_id="biz_r1", entry_date=date(2026, 12, 1), accounting_date=date(2026, 12, 1),
        description="Emergency payroll",
        lines=[
            {"account_id": "acc_exp", "debit_amount": Decimal("50.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": "acc_cash", "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("50.0000")},
        ],
        created_by="user_owner",
    )
    with pytest.raises(MakerCheckerViolationError):
        LedgerService.post_entry(
            session, "biz_r1", entry.id, posted_by="user_owner", actor_role="owner",
            allow_emergency_override=True, emergency_reason="too short",
        )
    posted = LedgerService.post_entry(
        session, "biz_r1", entry.id, posted_by="user_owner", actor_role="owner",
        allow_emergency_override=True,
        emergency_reason="Approver hospitalized during urgent supplier settlement cutoff.",
    )
    assert posted.is_self_approved is True

    # Sole-proprietor disclosure mode
    org_solo = Organization(id="org_solo", name="Solo Org", slug="solo-org")
    solo_user = UserIdentity(id="solo_owner", email="solo@nexus.test", full_name="Solo", password_hash="x", is_active=True)
    session.add_all([org_solo, solo_user])
    session.flush()
    session.add(OrganizationMembership(organization_id="org_solo", user_id="solo_owner", role="owner"))
    session.add(Business(id="biz_solo", organization_id="org_solo", name="Solo Biz", maker_checker_policy=POLICY_SOLE_PROPRIETOR_DISCLOSURE))
    session.commit()

    assert MakerCheckerService.assert_can_approve(
        session, business_id="biz_solo", actor_id="solo_owner", actor_role="owner",
        record_created_by="solo_owner", record_description="Solo Invoice",
    ) is True


def test_r1_06_pos_bridge_system_origin_and_post_approval_edit_lock(r1_db):
    session, _, _ = r1_db
    pos_entry = LedgerService.create_journal_entry(
        db=session, business_id="biz_r1", entry_date=date(2026, 12, 1), accounting_date=date(2026, 12, 1),
        description="POS Sale Sync", source_type=JournalSourceType.POS_SALE.value, source_id="sale_1",
        lines=[
            {"account_id": "acc_cash", "debit_amount": Decimal("25.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": "acc_rev", "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("25.0000")},
        ],
        created_by="system_pos_bridge",
    )
    posted = LedgerService.post_entry(session, "biz_r1", pos_entry.id, posted_by="system_pos_bridge", actor_role="system")
    assert posted.status == JournalEntryStatus.POSTED.value
    assert posted.is_self_approved is True

    with pytest.raises(PostApprovalMutationError):
        MakerCheckerService.assert_editable_draft("APPROVED", "VendorBill")


def test_r1_07_legacy_v1_historical_entries_verified(r1_db):
    session, db_url, _ = r1_db
    legacy = LedgerService.create_journal_entry(
        db=session, business_id="biz_r1", entry_date=date(2026, 12, 1), accounting_date=date(2026, 12, 1),
        description="Legacy V1 entry",
        lines=[
            {"account_id": "acc_cash", "debit_amount": Decimal("10.0000"), "credit_amount": Decimal("0.0000")},
            {"account_id": "acc_rev", "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("10.0000")},
        ],
        created_by=None,
    )
    legacy.status = JournalEntryStatus.POSTED.value
    legacy.chain_sequence = 1
    legacy.hash_version = 1
    legacy.prev_hash = "GENESIS"
    legacy.posted_at = datetime.now(UTC)
    legacy.entry_hash = compute_journal_hash_v1(legacy, "GENESIS")
    session.commit()

    report = verify_ledger_chain(db_url, "biz_r1")
    assert report["chain_status"] == "VALID"


def test_r1_08_bill_payment_draft_submit_edit_lock_reject_and_authorize(r1_db):
    session, _, _ = r1_db
    sup = Supplier(id="sup_pmt", business_id="biz_r1", supplier_code="SUP-PMT", supplier_name="Payee Ltd")
    session.add(sup)
    session.flush()
    bill = PayablesService.create_vendor_bill(
        db=session, business_id="biz_r1", supplier_id="sup_pmt", bill_number="BILL-PMT-1",
        bill_date=date(2026, 12, 1), due_date=date(2026, 12, 15),
        lines_data=[{"description": "Hosting", "quantity": 1, "unit_price": 500, "tax_rate": Decimal("0.00")}],
        created_by="user_maker",
    )
    PayablesService.approve_bill(session, "biz_r1", bill.id, posted_by="user_checker", actor_role="admin")
    session.commit()

    draft = PayablesService.create_bill_payment_draft(
        db=session, business_id="biz_r1", bill_id=bill.id, amount=Decimal("200.00"),
        payment_date=date(2026, 12, 2), payment_number="PAY-R1-001", created_by="user_maker", actor_role="admin",
    )
    assert draft.status == "DRAFT"
    assert bill.balance_due == Decimal("500.0000")

    with pytest.raises(PayablesError):
        PayablesService.create_bill_payment_draft(
            db=session, business_id="biz_r1", bill_id=bill.id, amount=Decimal("100.00"),
            payment_date=date(2026, 12, 2), payment_number="PAY-R1-001", created_by="user_maker", actor_role="admin",
        )

    PayablesService.update_bill_payment_draft(
        session, "biz_r1", draft.id, amount=Decimal("250.00"), actor_id="user_maker", actor_role="admin"
    )
    PayablesService.submit_bill_payment(session, "biz_r1", draft.id, submitted_by="user_maker", actor_role="admin")
    assert draft.status == "PENDING_APPROVAL"

    with pytest.raises(PostApprovalMutationError):
        PayablesService.update_bill_payment_draft(
            session, "biz_r1", draft.id, amount=Decimal("300.00"), actor_id="user_maker", actor_role="admin"
        )

    with pytest.raises(MakerCheckerViolationError):
        PayablesService.authorize_bill_payment(
            session, "biz_r1", draft.id, authorized_by="user_maker", actor_role="admin"
        )

    posted = PayablesService.authorize_bill_payment(
        session, "biz_r1", draft.id, authorized_by="user_checker", actor_role="admin"
    )
    assert posted.status == "POSTED"
    assert posted.authorized_by == "user_checker"
    assert posted.journal_entry_id is not None
    assert bill.balance_due == Decimal("250.0000")

    draft2 = PayablesService.create_bill_payment_draft(
        db=session, business_id="biz_r1", bill_id=bill.id, amount=Decimal("100.00"),
        payment_date=date(2026, 12, 3), payment_number="PAY-R1-002", created_by="user_maker", actor_role="admin",
    )
    rej = PayablesService.reject_bill_payment(
        session, "biz_r1", draft2.id, rejected_by="user_checker", actor_role="admin", rejection_reason="Incorrect bank ref"
    )
    assert rej.status == "REJECTED"


def test_r1_09_invoice_payment_draft_submit_verify_and_reject(r1_db):
    session, _, _ = r1_db
    cust = Customer(
        business_id="biz_r1", customer_code="CUST-R1", name="Cust R1", email="c@r1.test",
        city="Dubai", customer_segment="Retail", acquisition_date=date(2026, 12, 1),
    )
    session.add(cust)
    session.flush()
    inv = ReceivablesService.create_invoice(
        db=session, business_id="biz_r1", customer_id=cust.id,
        invoice_date=date(2026, 12, 1), due_date=date(2026, 12, 15),
        lines_data=[{"description": "Item", "quantity": 1, "unit_price": 300, "tax_rate": Decimal("0.00")}],
        created_by="user_maker",
    )
    ReceivablesService.issue_invoice(session, "biz_r1", inv.id, posted_by="user_checker", actor_role="admin")
    session.commit()

    draft = ReceivablesService.create_payment_draft(
        db=session, business_id="biz_r1", invoice_id=inv.id, amount=Decimal("150.00"),
        payment_date=date(2026, 12, 2), payment_number="RCP-R1-001", created_by="user_maker", actor_role="admin",
    )
    ReceivablesService.submit_payment(session, "biz_r1", draft.id, submitted_by="user_maker", actor_role="admin")

    with pytest.raises(MakerCheckerViolationError):
        ReceivablesService.verify_payment(session, "biz_r1", draft.id, verified_by="user_maker", actor_role="admin")

    verified = ReceivablesService.verify_payment(
        session, "biz_r1", draft.id, verified_by="user_checker", actor_role="admin"
    )
    assert verified.status == "POSTED"
    assert verified.verified_by == "user_checker"
    assert inv.balance_due == Decimal("150.0000")


def test_r1_10_expense_draft_submit_edit_lock_reject_and_approve(r1_db):
    session, _, _ = r1_db
    exp = PurchasesAndExpensesService.create_expense_draft(
        db=session, business_id="biz_r1", expense_date=date(2026, 12, 1), category="Supplies",
        description="Office Paper", amount=Decimal("100.00"), tax_amount=Decimal("0.00"),
        created_by="user_maker", actor_role="admin",
    )
    assert exp.status == "DRAFT"

    with pytest.raises(ExpenseWorkflowError):
        PurchasesAndExpensesService.create_expense_draft(
            db=session, business_id="biz_r1", expense_date=date(2026, 12, 1), category="Supplies",
            description="Office Paper", amount=Decimal("100.00"), tax_amount=Decimal("0.00"),
            created_by="user_maker", actor_role="admin",
        )

    PurchasesAndExpensesService.update_expense_draft(
        session, "biz_r1", exp.id, amount=Decimal("120.00"), actor_id="user_maker", actor_role="admin"
    )
    PurchasesAndExpensesService.submit_expense(session, "biz_r1", exp.id, submitted_by="user_maker", actor_role="admin")

    with pytest.raises(PostApprovalMutationError):
        PurchasesAndExpensesService.update_expense_draft(
            session, "biz_r1", exp.id, amount=Decimal("150.00"), actor_id="user_maker", actor_role="admin"
        )

    with pytest.raises(MakerCheckerViolationError):
        PurchasesAndExpensesService.approve_expense(
            session, "biz_r1", exp.id, approved_by="user_maker", actor_role="admin"
        )

    res = PurchasesAndExpensesService.approve_expense(
        session, "biz_r1", exp.id, approved_by="user_checker", actor_role="admin"
    )
    assert res["status"] == "POSTED"
    assert res["amount"] == "120.0000"

    exp2 = PurchasesAndExpensesService.create_expense_draft(
        db=session, business_id="biz_r1", expense_date=date(2026, 12, 2), category="Supplies",
        description="Unapproved Item", amount=Decimal("50.00"), tax_amount=Decimal("0.00"),
        created_by="user_maker", actor_role="admin",
    )
    rej = PurchasesAndExpensesService.reject_expense(
        session, "biz_r1", exp2.id, rejected_by="user_checker", actor_role="admin", rejection_reason="Missing receipt"
    )
    assert rej.status == "REJECTED"
    assert rej.rejected_by == "user_checker"
