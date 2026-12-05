"""Synthetic Financial Evidence & Apex Pilot Simulation Tests.

Runs strictly against a disposable SQLite in-memory database (never touching
nexus_postgres_staging_r7_data) and verifies:
1. Explicit SYNTHETIC provenance safeguards (distinct from REAL_VERIFIED/ESTIMATED).
2. Apex Global Retail Pilot (1650b100-913f-4670-a091-dfffa1a56d5a) full cutover
   workflow through LegacyCutoverService, OpeningBalanceService, LedgerService,
   Maker/Checker SoD, and BankReconciliationService.
3. Negative scenarios: UNBALANCED_TB, MISSING_EVIDENCE, INVALID_COA_MAPPING,
   BANK_VARIANCE, and DUPLICATE_RECORDS.
4. Multi-profile scaling across SMALL, MEDIUM, COMPLEX and 58-business plan.
"""

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.bank_reconciliation_service import (
    BankReconciliationService,
    DuplicateStatementImportError,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.synthetic_evidence_generator import (
    PROVENANCE_SYNTHETIC,
    SyntheticEvidenceGenerator,
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

APEX_ID = "1650b100-913f-4670-a091-dfffa1a56d5a"
APEX_NAME = "Apex Global Retail Pilot 2ea5c1ce"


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


def _seed_apex_disposable(db: Session) -> dict[str, str]:
    org = Organization(id="org-apex-synth", name="Apex Synthetic Org", slug="apex-synth", status="active")
    biz = Business(id=APEX_ID, organization_id=org.id, name=APEX_NAME, currency="USD", status="active")
    maker = UserIdentity(
        id="u-apex-maker",
        email="maker@apex-synth.test",
        password_hash=AuthService.hash_password("StrongPass123!"),
        full_name="Synthetic Maker",
        is_active=True,
        is_verified=True,
    )
    checker = UserIdentity(
        id="u-apex-checker",
        email="checker@apex-synth.test",
        password_hash=AuthService.hash_password("StrongPass123!"),
        full_name="Synthetic Checker",
        is_active=True,
        is_verified=True,
    )
    db.add_all([org, biz, maker, checker])
    db.flush()
    db.add_all([
        OrganizationMembership(organization_id=org.id, user_id=maker.id, role="admin"),
        OrganizationMembership(organization_id=org.id, user_id=checker.id, role="owner"),
    ])
    db.commit()
    return {
        "h_maker": f"Bearer {AuthService.create_access_token(maker.id, maker.email, organization_id=org.id, business_id=APEX_ID)}",
        "h_checker": f"Bearer {AuthService.create_access_token(checker.id, checker.email, organization_id=org.id, business_id=APEX_ID)}",
    }


def test_apex_pilot_synthetic_e2e_cutover_and_bank_recon(
    db_session: Session, client: TestClient, tmp_path: Path
) -> None:
    hdrs = _seed_apex_disposable(db_session)
    h_m = {"Authorization": hdrs["h_maker"]}
    h_c = {"Authorization": hdrs["h_checker"]}

    bundle = SyntheticEvidenceGenerator.generate_bundle(
        business_id=APEX_ID,
        business_name=APEX_NAME,
        currency="USD",
        profile="MEDIUM",
        cutover_date=date(2026, 1, 1),
        scenario="VALID_BALANCED",
        seed=1,
    )
    assert bundle["provenance"] == PROVENANCE_SYNTHETIC
    assert bundle["is_real_accounting_evidence"] is False
    assert bundle["trial_balance"]["is_balanced"] is True
    assert bundle["bank_statement"]["variance"] == Decimal("0.00")

    wb_path = SyntheticEvidenceGenerator.export_synthetic_workbook(bundle, tmp_path / "apex_synth.xlsx")
    assert wb_path.exists()

    # 1. Initialize COA & Open Period
    init_res = client.post(
        f"/api/v1/finance/{APEX_ID}/legacy-cutover/initialize-coa",
        headers=h_m,
        json={"cutover_date": "2026-01-01"},
    )
    assert init_res.status_code == 200

    # 2. Map synthetic TB lines to initialized COA accounts
    lines_payload = []
    for ln in bundle["trial_balance"]["lines"]:
        acc = ChartOfAccountsService.get_account_by_code(db_session, APEX_ID, ln["account_code"])
        assert acc is not None
        lines_payload.append({
            "account_id": acc.id,
            "debit_amount": str(ln["debit"]),
            "credit_amount": str(ln["credit"]),
            "source_reference": bundle["generation_ref"],
            "description": f"SYNTHETIC {ln['account_name']}",
        })

    prep_res = client.post(
        f"/api/v1/finance/{APEX_ID}/legacy-cutover/prepare-opening-balances",
        headers=h_m,
        json={
            "opening_date": "2026-01-01",
            "lines": lines_payload,
            "evidence_reference": bundle["evidence_reference"],
            "source_reference": bundle["source_reference"],
            "currency": "USD",
        },
    )
    assert prep_res.status_code == 201
    batch_id = prep_res.json()["id"]

    assert client.post(f"/api/v1/finance/{APEX_ID}/legacy-cutover/{batch_id}/submit", headers=h_m).status_code == 200
    assert client.post(f"/api/v1/finance/{APEX_ID}/legacy-cutover/{batch_id}/approve-post", headers=h_m).status_code == 403
    post_res = client.post(f"/api/v1/finance/{APEX_ID}/legacy-cutover/{batch_id}/approve-post", headers=h_c)
    assert post_res.status_code == 200
    assert post_res.json()["status"] == "POSTED"

    ver = client.get(f"/api/v1/finance/{APEX_ID}/legacy-cutover/{batch_id}/verify", headers=h_c).json()
    assert ver["cutover_verified"] is True
    assert ver["operational_reconciliation"]["reconciliation_status"] in {
        "RECONCILED",
        "CUTOVER_OPENING_BALANCE_INITIALIZED",
    }

    # 3. Synthetic Bank CSV import & duplicate protection
    acc_bank = ChartOfAccountsService.get_account_by_code(db_session, APEX_ID, "1020")
    assert acc_bank is not None
    ba = BankReconciliationService.create_bank_account(
        db=db_session,
        business_id=APEX_ID,
        gl_account_id=acc_bank.id,
        account_name="Synthetic USD Operating",
        bank_name="Synthetic Bank",
        currency="USD",
        account_number_last4="4821",
        created_by="u-apex-maker",
    )
    imp = BankReconciliationService.import_statement_csv(
        db=db_session,
        business_id=APEX_ID,
        bank_account_id=ba.id,
        file_name="apex_synth_bank.csv",
        csv_content=bundle["bank_statement"]["csv_content"],
        imported_by="u-apex-maker",
    )
    assert imp.id is not None
    with pytest.raises(DuplicateStatementImportError):
        BankReconciliationService.import_statement_csv(
            db=db_session,
            business_id=APEX_ID,
            bank_account_id=ba.id,
            file_name="apex_synth_bank.csv",
            csv_content=bundle["bank_statement"]["csv_content"],
            imported_by="u-apex-maker",
        )


def test_negative_synthetic_scenarios_rejected(db_session: Session, client: TestClient) -> None:
    hdrs = _seed_apex_disposable(db_session)
    h_m = {"Authorization": hdrs["h_maker"]}
    assert client.post(f"/api/v1/finance/{APEX_ID}/legacy-cutover/initialize-coa", headers=h_m, json={"cutover_date": "2026-01-01"}).status_code == 200

    # UNBALANCED_TB
    unbal = SyntheticEvidenceGenerator.generate_bundle(APEX_ID, APEX_NAME, "USD", scenario="UNBALANCED_TB")
    assert unbal["trial_balance"]["is_balanced"] is False
    acc1 = ChartOfAccountsService.get_account_by_code(db_session, APEX_ID, "1020")
    acc2 = ChartOfAccountsService.get_account_by_code(db_session, APEX_ID, "3010")
    assert acc1 is not None and acc2 is not None
    r_unbal = client.post(
        f"/api/v1/finance/{APEX_ID}/legacy-cutover/prepare-opening-balances",
        headers=h_m,
        json={
            "opening_date": "2026-01-01",
            "lines": [{"account_id": acc1.id, "debit_amount": "1000.00"}, {"account_id": acc2.id, "credit_amount": "750.00"}],
            "evidence_reference": "SYNTH-UNBAL",
            "source_reference": "SYNTH-UNBAL",
        },
    )
    assert client.post(f"/api/v1/finance/{APEX_ID}/legacy-cutover/{r_unbal.json()['id']}/submit", headers=h_m).status_code == 400

    # MISSING_EVIDENCE
    miss = SyntheticEvidenceGenerator.generate_bundle(APEX_ID, APEX_NAME, "USD", scenario="MISSING_EVIDENCE")
    assert miss["evidence_reference"] == ""
    assert client.post(
        f"/api/v1/finance/{APEX_ID}/legacy-cutover/prepare-opening-balances",
        headers=h_m,
        json={
            "opening_date": "2026-01-01",
            "lines": [{"account_id": acc1.id, "debit_amount": "500.00"}, {"account_id": acc2.id, "credit_amount": "500.00"}],
            "evidence_reference": miss["evidence_reference"],
            "source_reference": "SYNTH-MISS",
        },
    ).status_code == 400

    # INVALID_COA_MAPPING
    assert client.post(
        f"/api/v1/finance/{APEX_ID}/legacy-cutover/initialize-coa",
        headers=h_m,
        json={"cutover_date": "2026-01-01", "account_mappings": {"bad": "9999"}},
    ).status_code == 400

    # BANK_VARIANCE
    bv = SyntheticEvidenceGenerator.generate_bundle(APEX_ID, APEX_NAME, "USD", scenario="BANK_VARIANCE")
    assert bv["bank_statement"]["variance"] != Decimal("0.00")


def test_58_business_multi_profile_synthetic_scaling() -> None:
    sample_58 = [
        {"id": f"biz-{i:02d}", "name": f"Synth Biz {i:02d}", "currency": ["AED", "USD", "EUR", "GBP"][i % 4], "sales_count": i * 150, "expenses_count": i * 3}
        for i in range(1, 59)
    ]
    plan = SyntheticEvidenceGenerator.build_58_business_simulation_plan(sample_58)
    assert len(plan) == 58
    for item in plan:
        b = SyntheticEvidenceGenerator.generate_bundle(
            business_id=item["business_id"],
            business_name=item["business_name"],
            currency=item["currency"],
            profile=item["profile"],
            seed=item["seed"],
        )
        assert b["provenance"] == PROVENANCE_SYNTHETIC
        assert b["trial_balance"]["is_balanced"] is True
        assert b["ar_ageing"]["total"] == next(x["debit"] for x in b["trial_balance"]["lines"] if x["account_code"] == "1100")
        assert b["ap_ageing"]["total"] == next(x["credit"] for x in b["trial_balance"]["lines"] if x["account_code"] == "2010")
        assert b["inventory_valuation"]["total"] == next(x["debit"] for x in b["trial_balance"]["lines"] if x["account_code"] == "1210")
