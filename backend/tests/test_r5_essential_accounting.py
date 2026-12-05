"""R5 Essential Accounting Completion & Integration Test Suite.

Validates:
1. Opening Balances (creation, unknown creator preservation, balance validation,
   Maker/Checker 403 SoD, single-post idempotency, Trial Balance reconciliation).
2. Bank Reconciliation (multi-currency segregation, CSV validation & SHA-256 +
   fingerprint deduplication, non-mutating match suggestions, manual match/unmatch
   audit history, BANK_CHARGE & BANK_INTEREST Maker/Checker adjustment workflows).
3. Tax Policy Engine (explicit versioning by jurisdiction & effective date,
   exclusive/inclusive/exempt math, UNAVAILABLE on missing policy, no hardcoded fallback).
4. FX Rates & Period-End Revaluation (explicit rate provenance, missing-rate guard,
   Maker/Checker 403 SoD, unrealized gain/loss posting).
5. End-to-End Integration with Period Close pre-close checks, Quality Gate,
   Unified BI Overview, Pulse Dashboard telemetry/alerts, Ledger Integrity, and
   cross-tenant RBAC isolation (401/403).
"""

from collections.abc import Generator
from datetime import date
from decimal import Decimal

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.bank_reconciliation import BankReconciliationAudit
from app.models.finance.period import AccountingPeriod
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_db_session] = _override_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def _mk_user(
    db: Session, uid: str, email: str, org_id: str, role: str
) -> tuple[UserIdentity, dict[str, str]]:
    u = UserIdentity(
        id=uid,
        email=email,
        full_name=uid,
        password_hash="r5_test_hash",
        is_active=True,
        is_verified=True,
    )
    db.add(u)
    db.flush()
    db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
    db.flush()
    token = AuthService.create_access_token(
        user_id=u.id, email=u.email, organization_id=org_id
    )
    return u, {"Authorization": f"Bearer {token}"}


def _seed_r5_env(db: Session, suffix: str = "a") -> dict[str, str]:
    org = Organization(
        id=f"org_r5_{suffix}",
        name=f"R5 Org {suffix}",
        slug=f"r5-org-{suffix}",
        status="active",
    )
    biz = Business(
        id=f"biz_r5_{suffix}",
        organization_id=org.id,
        name=f"R5 Biz {suffix}",
        currency="AED",
        status="active",
    )
    db.add_all([org, biz])
    db.flush()
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz.id, currency="AED")
    period = AccountingPeriod(
        id=f"per_r5_{suffix}",
        business_id=biz.id,
        period_code="2026-12",
        period_name="Dec 2026",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        is_closed=False,
    )
    db.add(period)
    db.commit()
    return {"org_id": org.id, "biz_id": biz.id, "period_id": period.id}


# ---------------------------------------------------------------------------
# 1. Opening Balances
# ---------------------------------------------------------------------------


def test_opening_balances_lifecycle_sod_unknown_creator_and_tb_reconcile(
    db_session: Session, client: TestClient
) -> None:
    env = _seed_r5_env(db_session, "ob")
    biz_id = env["biz_id"]
    period_id = env["period_id"]
    _, h_maker = _mk_user(db_session, "u_ob_maker", "maker@ob.test", env["org_id"], "admin")
    _, h_checker = _mk_user(db_session, "u_ob_checker", "checker@ob.test", env["org_id"], "owner")
    db_session.commit()

    bank_gl = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1020")
    eq_gl = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "3200")
    assert bank_gl and eq_gl

    # Unbalanced batch cannot be submitted or posted
    r_bad = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances",
        headers=h_maker,
        json={
            "opening_date": "2026-12-01",
            "period_id": period_id,
            "currency": "AED",
            "lines": [
                {"account_id": bank_gl.id, "debit_amount": "50000.00"},
                {"account_id": eq_gl.id, "credit_amount": "45000.00"},
            ],
        },
    )
    assert r_bad.status_code == 201
    r_bad_sub = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances/{r_bad.json()['id']}/submit",
        headers=h_maker,
    )
    assert r_bad_sub.status_code == 400
    assert "balanced" in r_bad_sub.json()["detail"].lower()

    # Historical unknown creator batch preserves created_by=None
    r_hist = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances",
        headers=h_maker,
        json={
            "opening_date": "2026-12-01",
            "period_id": period_id,
            "currency": "AED",
            "source_reference": "LEGACY-MIGRATION-2026",
            "preserve_unknown_creator": True,
            "lines": [
                {"account_id": bank_gl.id, "debit_amount": "1000.00"},
                {"account_id": eq_gl.id, "credit_amount": "1000.00"},
            ],
        },
    )
    assert r_hist.status_code == 201
    assert r_hist.json()["created_by"] is None

    # Normal draft -> submit -> Maker/Checker 403 block -> independent checker post
    r_ob = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances",
        headers=h_maker,
        json={
            "opening_date": "2026-12-01",
            "period_id": period_id,
            "currency": "AED",
            "source_reference": "TB-CUTOVER-DEC",
            "evidence_reference": "signed-tb-2026-12.pdf",
            "lines": [
                {"account_id": bank_gl.id, "debit_amount": "75000.00"},
                {"account_id": eq_gl.id, "credit_amount": "75000.00"},
            ],
        },
    )
    assert r_ob.status_code == 201
    batch_id = r_ob.json()["id"]
    assert r_ob.json()["created_by"] == "u_ob_maker"
    assert r_ob.json()["status"] == "DRAFT"

    r_sub = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances/{batch_id}/submit",
        headers=h_maker,
    )
    assert r_sub.status_code == 200
    assert r_sub.json()["status"] == "SUBMITTED"

    # Self-approval blocked (403)
    r_self = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances/{batch_id}/approve-post",
        headers=h_maker,
    )
    assert r_self.status_code == 403

    # Independent approver approves & posts
    r_ok = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances/{batch_id}/approve-post",
        headers=h_checker,
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["status"] == "POSTED"
    assert body["is_self_approved"] is False
    assert body["approved_by"] == "u_ob_checker"
    assert body["journal_entry_id"] is not None

    # Single-posting guard prevents duplicate posting
    r_repost = client.post(
        f"/api/v1/finance/{biz_id}/opening-balances/{batch_id}/approve-post",
        headers=h_checker,
    )
    assert r_repost.status_code == 400

    # Reconcile batch to Trial Balance
    r_rec = client.get(
        f"/api/v1/finance/{biz_id}/opening-balances/{batch_id}/reconcile",
        headers=h_checker,
    )
    assert r_rec.status_code == 200
    rec = r_rec.json()
    assert rec["is_reconciled"] is True
    assert rec["trial_balance_balanced"] is True
    assert Decimal(rec["batch_total_debits"]) == Decimal("75000.0000")


# ---------------------------------------------------------------------------
# 2. Bank Accounts, CSV Imports, Matching, and Controlled Adjustments
# ---------------------------------------------------------------------------


def test_bank_reconciliation_imports_suggestions_audit_and_adjustments(
    db_session: Session, client: TestClient
) -> None:
    env = _seed_r5_env(db_session, "bk")
    biz_id = env["biz_id"]
    _, h_maker = _mk_user(db_session, "u_bk_maker", "maker@bk.test", env["org_id"], "admin")
    _, h_checker = _mk_user(db_session, "u_bk_checker", "checker@bk.test", env["org_id"], "owner")

    bank_gl = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1020")
    rev_gl = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "4010")
    assert bank_gl and rev_gl

    # Post a matching GL receipt entry for AED 2,500
    je = LedgerService.create_journal_entry(
        db=db_session,
        business_id=biz_id,
        entry_date=date(2026, 12, 5),
        accounting_date=date(2026, 12, 5),
        description="Customer wire deposit INV-1001",
        created_by="u_bk_maker",
        lines=[
            {"account_id": bank_gl.id, "debit_amount": Decimal("2500.00"), "credit_amount": Decimal(0)},
            {"account_id": rev_gl.id, "debit_amount": Decimal(0), "credit_amount": Decimal("2500.00")},
        ],
    )
    je = LedgerService.post_entry(db_session, biz_id, je.id, posted_by="u_bk_checker", actor_role="owner")
    db_session.commit()
    bank_je_line = next(ln for ln in je.lines if ln.account_id == bank_gl.id)

    # Reject mismatched GL currency on bank account creation
    r_curr_err = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts",
        headers=h_maker,
        json={
            "gl_account_id": bank_gl.id,
            "account_name": "USD Operating",
            "bank_name": "ENBD",
            "currency": "USD",
        },
    )
    assert r_curr_err.status_code == 400

    # Create AED Operating bank account
    r_ba = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts",
        headers=h_maker,
        json={
            "gl_account_id": bank_gl.id,
            "account_name": "Operating AED Account",
            "bank_name": "Emirates NBD",
            "currency": "AED",
            "account_number_last4": "4821",
        },
    )
    assert r_ba.status_code == 201
    bank_id = r_ba.json()["id"]

    # Reject malformed CSV (missing columns)
    r_bad_csv = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank_id}/import-csv",
        headers=h_maker,
        json={"file_name": "bad.csv", "csv_content": "date,memo\n2026-12-05,x\n"},
    )
    assert r_bad_csv.status_code == 400

    # Import valid CSV containing:
    # 1) Customer deposit +2500.00 (matches posted GL line)
    # 2) Monthly fee -45.00 (BANK_CHARGE adjustment)
    # 3) Credit interest +120.00 (BANK_INTEREST adjustment)
    csv_1 = (
        "transaction_date,value_date,reference,description,amount,currency,running_balance\n"
        "2026-12-05,2026-12-05,WIRE-1001,Customer wire INV-1001,2500.00,AED,52500.00\n"
        "2026-12-06,2026-12-06,FEE-DEC,Monthly bank maintenance fee,-45.00,AED,52455.00\n"
        "2026-12-07,2026-12-07,INT-DEC,Savings credit interest,120.00,AED,52575.00\n"
    )
    r_imp1 = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank_id}/import-csv",
        headers=h_maker,
        json={"file_name": "dec_week1.csv", "csv_content": csv_1},
    )
    assert r_imp1.status_code == 201
    assert r_imp1.json()["imported_count"] == 3

    # Exact duplicate CSV file rejected with 409 Conflict
    r_dup_file = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank_id}/import-csv",
        headers=h_maker,
        json={"file_name": "dec_week1_copy.csv", "csv_content": csv_1},
    )
    assert r_dup_file.status_code == 409

    # Overlapping CSV skips duplicate transaction fingerprint & imports only net-new row
    csv_2 = (
        "transaction_date,value_date,reference,description,amount,currency,running_balance\n"
        "2026-12-07,2026-12-07,INT-DEC,Savings credit interest,120.00,AED,52575.00\n"
        "2026-12-08,2026-12-08,POS-BATCH,POS Settlement Dec 8,800.00,AED,53375.00\n"
    )
    r_imp2 = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank_id}/import-csv",
        headers=h_maker,
        json={"file_name": "dec_week2.csv", "csv_content": csv_2},
    )
    assert r_imp2.status_code == 201
    assert r_imp2.json()["duplicate_skipped_count"] == 1
    assert r_imp2.json()["imported_count"] == 1

    txns = client.get(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank_id}/transactions",
        headers=h_maker,
    ).json()
    assert len(txns) == 4
    txn_wire = next(t for t in txns if t["reference"] == "WIRE-1001")
    txn_fee = next(t for t in txns if t["reference"] == "FEE-DEC")
    txn_int = next(t for t in txns if t["reference"] == "INT-DEC")

    # Suggestions are strictly evidence-only (status stays UNMATCHED)
    sugg = client.get(
        f"/api/v1/finance/{biz_id}/bank-accounts/{bank_id}/suggestions",
        headers=h_maker,
    ).json()
    wire_sugg = next(s for s in sugg if s["bank_transaction_id"] == txn_wire["id"])
    assert any(c["journal_line_id"] == bank_je_line.id for c in wire_sugg["candidates"])

    # Manual match + unmatch + re-match leaves BankReconciliationAudit trail
    r_m1 = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_wire['id']}/match",
        headers=h_maker,
        json={"journal_entry_id": je.id, "journal_line_id": bank_je_line.id},
    )
    assert r_m1.status_code == 200
    assert r_m1.json()["reconciliation_status"] == "MATCHED"

    r_unm = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_wire['id']}/unmatch",
        headers=h_maker,
        json={"reason": "Verify reference number first"},
    )
    assert r_unm.status_code == 200
    assert r_unm.json()["reconciliation_status"] == "UNMATCHED"

    r_m2 = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_wire['id']}/match",
        headers=h_maker,
        json={"journal_entry_id": je.id, "journal_line_id": bank_je_line.id},
    )
    assert r_m2.status_code == 200

    audits = db_session.execute(
        select(BankReconciliationAudit).where(
            BankReconciliationAudit.bank_transaction_id == txn_wire["id"]
        )
    ).scalars().all()
    assert [a.action for a in audits] == ["MATCHED", "UNMATCHED", "MATCHED"]

    # Bank Charge Adjustment Draft -> Maker/Checker 403 -> Independent Approve & Post
    r_fee_draft = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_fee['id']}/adjustment-draft",
        headers=h_maker,
        json={"adjustment_type": "BANK_CHARGE", "counterpart_account_code": "6060"},
    )
    assert r_fee_draft.status_code == 200
    assert r_fee_draft.json()["adjustment_journal_entry_id"] is not None

    r_fee_self = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_fee['id']}/adjustment-approve",
        headers=h_maker,
    )
    assert r_fee_self.status_code == 403

    r_fee_post = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_fee['id']}/adjustment-approve",
        headers=h_checker,
    )
    assert r_fee_post.status_code == 200
    assert r_fee_post.json()["reconciliation_status"] == "ADJUSTMENT_POSTED"

    # Bank Interest Adjustment Draft -> Independent Approve & Post
    r_int_draft = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_int['id']}/adjustment-draft",
        headers=h_maker,
        json={"adjustment_type": "BANK_INTEREST", "counterpart_account_code": "4200"},
    )
    assert r_int_draft.status_code == 200
    r_int_post = client.post(
        f"/api/v1/finance/{biz_id}/bank-transactions/{txn_int['id']}/adjustment-approve",
        headers=h_checker,
    )
    assert r_int_post.status_code == 200
    assert r_int_post.json()["reconciliation_status"] == "ADJUSTMENT_POSTED"


# ---------------------------------------------------------------------------
# 3. Tax Policy Engine & 4. FX Rates / Period-End Revaluation
# ---------------------------------------------------------------------------


def test_tax_policy_versioning_unavailable_guard_and_fx_revaluation_sod(
    db_session: Session, client: TestClient
) -> None:
    env = _seed_r5_env(db_session, "txfx")
    biz_id = env["biz_id"]
    period_id = env["period_id"]
    _, h_maker = _mk_user(db_session, "u_tf_maker", "maker@tf.test", env["org_id"], "admin")
    _, h_checker = _mk_user(db_session, "u_tf_checker", "checker@tf.test", env["org_id"], "owner")

    # Foreign USD GL + Bank Account (non-mixing currency separation)
    usd_gl = Account(
        business_id=biz_id,
        account_code="1025",
        account_name="USD Operating Bank",
        account_type=AccountType.ASSET.value,
        account_subtype=AccountSubtype.CASH_AND_EQUIVALENTS.value,
        normal_balance=NormalBalance.DEBIT.value,
        currency="USD",
        is_active=True,
    )
    db_session.add(usd_gl)
    db_session.commit()

    # Tax calculation with NO policy must return UNAVAILABLE (never hardcoded rate)
    r_no_tax = client.post(
        f"/api/v1/finance/{biz_id}/tax-policies/calculate",
        headers=h_maker,
        json={
            "amount": "1000.00",
            "jurisdiction": "AE",
            "tax_type": "VAT",
            "as_of_date": "2026-12-10",
            "direction": "OUTPUT",
        },
    )
    assert r_no_tax.status_code == 200
    assert r_no_tax.json()["status"] == "UNAVAILABLE"
    assert r_no_tax.json()["tax_amount"] is None

    # Create versioned UAE VAT 5% exclusive policy v1 and inclusive v2 (future date)
    r_pol1 = client.post(
        f"/api/v1/finance/{biz_id}/tax-policies",
        headers=h_maker,
        json={
            "policy_code": "AE-VAT-STD",
            "jurisdiction": "AE",
            "tax_type": "VAT",
            "name": "UAE Standard VAT 5%",
            "rate": "0.05",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "is_inclusive": False,
            "evidence_reference": "FTA-UAE-2026",
        },
    )
    assert r_pol1.status_code == 201
    assert r_pol1.json()["version"] == 1

    r_pol2 = client.post(
        f"/api/v1/finance/{biz_id}/tax-policies",
        headers=h_maker,
        json={
            "policy_code": "AE-VAT-STD",
            "jurisdiction": "AE",
            "tax_type": "VAT",
            "name": "UAE Inclusive VAT 5%",
            "rate": "0.05",
            "effective_from": "2027-01-01",
            "is_inclusive": True,
            "evidence_reference": "FTA-UAE-2027",
        },
    )
    assert r_pol2.status_code == 201
    assert r_pol2.json()["version"] == 2

    # Exclusive calculation on Dec 15, 2026 picks v1
    r_calc1 = client.post(
        f"/api/v1/finance/{biz_id}/tax-policies/calculate",
        headers=h_maker,
        json={
            "amount": "1000.00",
            "jurisdiction": "AE",
            "tax_type": "VAT",
            "as_of_date": "2026-12-15",
        },
    )
    assert r_calc1.status_code == 200
    assert r_calc1.json()["version"] == 1
    assert Decimal(r_calc1.json()["tax_amount"]) == Decimal("50.0000")
    assert Decimal(r_calc1.json()["total_amount"]) == Decimal("1050.0000")

    # Inclusive calculation in 2027 picks v2
    r_calc2 = client.post(
        f"/api/v1/finance/{biz_id}/tax-policies/calculate",
        headers=h_maker,
        json={
            "amount": "1050.00",
            "jurisdiction": "AE",
            "tax_type": "VAT",
            "as_of_date": "2027-01-15",
        },
    )
    assert r_calc2.status_code == 200
    assert r_calc2.json()["version"] == 2
    assert Decimal(r_calc2.json()["subtotal"]) == Decimal("1000.0000")
    assert Decimal(r_calc2.json()["tax_amount"]) == Decimal("50.0000")

    # FX: create USD bank account and import USD statement transaction (+10,000 USD)
    r_usd_ba = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts",
        headers=h_maker,
        json={
            "gl_account_id": usd_gl.id,
            "account_name": "USD Reserve",
            "bank_name": "Citi",
            "currency": "USD",
        },
    )
    assert r_usd_ba.status_code == 201
    usd_ba_id = r_usd_ba.json()["id"]

    r_usd_imp = client.post(
        f"/api/v1/finance/{biz_id}/bank-accounts/{usd_ba_id}/import-csv",
        headers=h_maker,
        json={
            "file_name": "usd_dec.csv",
            "csv_content": (
                "transaction_date,reference,description,amount,currency\n"
                "2026-12-10,USD-WIRE-1,USD client funding,10000.00,USD\n"
            ),
        },
    )
    assert r_usd_imp.status_code == 201

    # Revaluation without explicit FX rates must fail cleanly (400)
    r_fx_missing = client.post(
        f"/api/v1/finance/{biz_id}/fx-revaluations/draft",
        headers=h_maker,
        json={"period_id": period_id, "revaluation_date": "2026-12-31"},
    )
    assert r_fx_missing.status_code == 400

    # Zero/negative FX rate rejected (400)
    r_fx_bad = client.post(
        f"/api/v1/finance/{biz_id}/fx-rates",
        headers=h_maker,
        json={
            "from_currency": "USD",
            "to_currency": "AED",
            "rate": "0",
            "effective_date": "2026-12-10",
            "source": "MANUAL_CBUAE",
        },
    )
    assert r_fx_bad.status_code == 400

    # Record historical (3.6700) and closing (3.6750) USD->AED rates -> gain = +50.00 AED
    assert (
        client.post(
            f"/api/v1/finance/{biz_id}/fx-rates",
            headers=h_maker,
            json={
                "from_currency": "USD",
                "to_currency": "AED",
                "rate": "3.6700",
                "effective_date": "2026-12-10",
                "source": "MANUAL_CBUAE",
                "source_reference": "CBUAE-2026-12-10",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/finance/{biz_id}/fx-rates",
            headers=h_maker,
            json={
                "from_currency": "USD",
                "to_currency": "AED",
                "rate": "3.6750",
                "effective_date": "2026-12-31",
                "source": "MANUAL_CBUAE",
                "source_reference": "CBUAE-2026-12-31",
            },
        ).status_code
        == 201
    )

    r_reval = client.post(
        f"/api/v1/finance/{biz_id}/fx-revaluations/draft",
        headers=h_maker,
        json={"period_id": period_id, "revaluation_date": "2026-12-31"},
    )
    assert r_reval.status_code == 201
    run_id = r_reval.json()["id"]
    assert Decimal(r_reval.json()["unrealized_gain_loss"]) == Decimal("50.0000")

    # Maker/Checker blocks self-approval (403)
    r_reval_self = client.post(
        f"/api/v1/finance/{biz_id}/fx-revaluations/{run_id}/approve-post",
        headers=h_maker,
    )
    assert r_reval_self.status_code == 403

    # Independent approver posts FX revaluation
    r_reval_ok = client.post(
        f"/api/v1/finance/{biz_id}/fx-revaluations/{run_id}/approve-post",
        headers=h_checker,
    )
    assert r_reval_ok.status_code == 200
    assert r_reval_ok.json()["status"] == "POSTED"
    assert r_reval_ok.json()["journal_entry_id"] is not None


# ---------------------------------------------------------------------------
# 5. Cross-Pillar Integration (Period Close, Quality Gate, BI, Pulse, RBAC)
# ---------------------------------------------------------------------------


def test_r5_cross_pillar_period_close_quality_gate_bi_pulse_and_security(
    db_session: Session, client: TestClient
) -> None:
    env_a = _seed_r5_env(db_session, "int_a")
    env_b = _seed_r5_env(db_session, "int_b")
    biz_a = env_a["biz_id"]
    biz_b = env_b["biz_id"]
    period_a = env_a["period_id"]

    _, h_a_maker = _mk_user(db_session, "u_ia_maker", "maker@ia.test", env_a["org_id"], "admin")
    _, h_a_owner = _mk_user(db_session, "u_ia_owner", "owner@ia.test", env_a["org_id"], "owner")
    _, h_b_owner = _mk_user(db_session, "u_ib_owner", "owner@ib.test", env_b["org_id"], "owner")
    db_session.commit()

    bank_gl = ChartOfAccountsService.get_account_by_code(db_session, biz_a, "1020")
    eq_gl = ChartOfAccountsService.get_account_by_code(db_session, biz_a, "3200")
    assert bank_gl and eq_gl

    # 1. Create DRAFT opening balance + unmatched bank txn -> blocks Period Close & raises Pulse alert
    r_ob = client.post(
        f"/api/v1/finance/{biz_a}/opening-balances",
        headers=h_a_maker,
        json={
            "opening_date": "2026-12-01",
            "period_id": period_a,
            "currency": "AED",
            "lines": [
                {"account_id": bank_gl.id, "debit_amount": "20000.00"},
                {"account_id": eq_gl.id, "credit_amount": "20000.00"},
            ],
        },
    )
    assert r_ob.status_code == 201
    ob_id = r_ob.json()["id"]

    r_ba = client.post(
        f"/api/v1/finance/{biz_a}/bank-accounts",
        headers=h_a_maker,
        json={
            "gl_account_id": bank_gl.id,
            "account_name": "Main AED",
            "bank_name": "ADCB",
            "currency": "AED",
        },
    )
    assert r_ba.status_code == 201
    ba_id = r_ba.json()["id"]

    r_imp = client.post(
        f"/api/v1/finance/{biz_a}/bank-accounts/{ba_id}/import-csv",
        headers=h_a_maker,
        json={
            "file_name": "int_stmt.csv",
            "csv_content": (
                "transaction_date,reference,description,amount,currency\n"
                "2026-12-02,BANK-FEE-01,Account service fee,-25.00,AED\n"
            ),
        },
    )
    assert r_imp.status_code == 201
    txn_id = client.get(
        f"/api/v1/finance/{biz_a}/bank-accounts/{ba_id}/transactions",
        headers=h_a_maker,
    ).json()[0]["id"]

    # Pre-close checks report blocker for draft opening balance
    pre_blocked = client.get(
        f"/api/v1/finance/{biz_a}/periods/{period_a}/pre-close-checks",
        headers=h_a_owner,
    )
    assert pre_blocked.status_code == 200
    assert pre_blocked.json()["is_ready_for_close"] is False

    # Pulse alerts surface unmatched bank txn + pending opening balance with deep links
    pulse_warn = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_a_owner, "X-Business-ID": biz_a},
    ).json()
    assert pulse_warn["ingestion_health"]["unmatched_bank_transactions"] == 1
    assert pulse_warn["ingestion_health"]["pending_opening_balances"] == 1
    alert_ids = {a["id"] for a in pulse_warn["cross_pillar_alerts"]}
    assert "bank-reconciliation-pending" in alert_ids
    assert "opening-balances-pending" in alert_ids

    # Resolve both blockers via Maker/Checker
    client.post(f"/api/v1/finance/{biz_a}/opening-balances/{ob_id}/submit", headers=h_a_maker)
    assert (
        client.post(
            f"/api/v1/finance/{biz_a}/opening-balances/{ob_id}/approve-post",
            headers=h_a_owner,
        ).status_code
        == 200
    )
    client.post(
        f"/api/v1/finance/{biz_a}/bank-transactions/{txn_id}/adjustment-draft",
        headers=h_a_maker,
        json={"adjustment_type": "BANK_CHARGE", "counterpart_account_code": "6060"},
    )
    assert (
        client.post(
            f"/api/v1/finance/{biz_a}/bank-transactions/{txn_id}/adjustment-approve",
            headers=h_a_owner,
        ).status_code
        == 200
    )

    # Pre-close checks clear once opening balance is posted & bank transaction reconciled
    pre_clear = client.get(
        f"/api/v1/finance/{biz_a}/periods/{period_a}/pre-close-checks",
        headers=h_a_owner,
    ).json()
    assert pre_clear["is_ready_for_close"] is True

    # Quality Gate reflects active bank reconciliation and no R5 pending blockers
    qg = client.post(
        f"/api/v1/finance/intelligence/{biz_a}/quality-gate/evaluate",
        headers=h_a_owner,
        json={"gate_type": "INTELLIGENCE_PREFLIGHT", "model_inputs": {}},
    )
    assert qg.status_code == 200
    qg_body = qg.json()
    assert qg_body["checks_summary"]["MISSING_APPROVAL_EVIDENCE"]["status"] == "PASS"
    assert qg_body["checks_summary"]["MISSING_EXCHANGE_RATES"]["status"] == "PASS"
    assert not any("opening balance" in w.lower() for w in qg_body["warnings"])
    assert not any("bank statement" in w.lower() for w in qg_body["warnings"])

    # BI Executive Overview runs cleanly with AED cash position reflected
    bi = client.get(f"/api/v1/bi/{biz_a}/overview?persist=false", headers=h_a_owner)
    assert bi.status_code == 200
    assert bi.json()["currency"] == "AED"

    # Pulse Dashboard clears R5 alerts & maintains VALID ledger integrity
    pulse_ok = client.get(
        "/api/v1/pulse/dashboard",
        headers={**h_a_owner, "X-Business-ID": biz_a},
    ).json()
    assert pulse_ok["ingestion_health"]["unmatched_bank_transactions"] == 0
    assert pulse_ok["ingestion_health"]["pending_opening_balances"] == 0
    assert pulse_ok["ledger_integrity_status"] == "VALID"

    # Ledger verification passes
    verify = client.get(f"/api/v1/finance/{biz_a}/ledger/verify", headers=h_a_owner)
    assert verify.status_code == 200
    assert verify.json()["status"] == "VALID"

    # Tenant isolation & authentication enforcement on R5 endpoints
    assert client.get(f"/api/v1/finance/{biz_a}/opening-balances").status_code == 401
    assert (
        client.get(
            f"/api/v1/finance/{biz_a}/bank-accounts",
            headers=h_b_owner,
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/finance/{biz_b}/bank-accounts/{ba_id}/transactions",
            headers=h_b_owner,
        ).json()
        == []
    )
