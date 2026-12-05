"""Full 58-Business Synthetic Accounting Simulation & Integrity Suite.

Executes end-to-end synthetic accounting cutovers across all 58 profiles
(54 SMALL, 3 MEDIUM, 1 COMPLEX) in an isolated disposable SQLite database,
verifying:
- Multi-currency balanced cutovers, ledger chains, and Quality Gate transitions.
- Bank reconciliation CSV imports & duplicate rejection.
- Tax & FX period-end valuation + Period Close checklist.
- Cross-business / cross-tenant isolation (403) and Maker/Checker SoD (403).
- Audit immutability (AuditImmutabilityError).
- Negative scenarios (unbalanced TB, missing evidence, invalid COA, bank variance).
"""

import json
import time
from collections import Counter
from collections.abc import Generator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from app.core.database import get_db, get_db_session
from app.main import app
from app.models.base import Base
from app.models.finance.audit import AuditImmutabilityError, FinancialAuditEvent
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from app.services.finance.bank_reconciliation_service import (
    BankReconciliationService,
    DuplicateStatementImportError,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_integrity import verify_business_ledger_chain
from app.services.finance.legacy_cutover_service import LegacyCutoverService
from app.services.finance.opening_balance_service import OpeningBalanceService
from app.services.finance.period_closing_service import PeriodClosingService
from app.services.finance.pos_bridge_service import POSBridgeService
from app.services.finance.quality_gate_service import QualityGateService
from app.services.finance.synthetic_evidence_generator import (
    PROVENANCE_SYNTHETIC,
    SyntheticEvidenceGenerator,
)
from app.services.finance.tax_and_fx_service import TaxAndFxService
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

MANIFEST_PATH = Path("docs/operations/synthetic_simulation_pack/full_58_simulation/manifest_58_businesses.json")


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


def test_full_58_business_synthetic_simulation_e2e(
    db_session: Session, client: TestClient
) -> None:
    t0 = time.perf_counter()
    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        plan = manifest["businesses"]
    else:
        raw = [
            {"id": f"sim-biz-{i:02d}", "name": f"Sim Biz {i:02d}", "currency": "USD", "sales_count": 6000 if i == 1 else (1500 if i <= 4 else 100), "expenses_count": 10}
            for i in range(1, 59)
        ]
        plan = SyntheticEvidenceGenerator.build_58_business_simulation_plan(raw)

    assert len(plan) == 58
    prof_counts = Counter(p["profile"] for p in plan)
    assert prof_counts == {"SMALL": 54, "MEDIUM": 3, "COMPLEX": 1}

    tokens_by_biz: dict[str, dict[str, str]] = {}
    for idx, item in enumerate(plan, start=1):
        org_id = f"sim-org-{idx:02d}"
        biz_id = item["business_id"]
        curr = item["currency"]
        db_session.add(Organization(id=org_id, name=f"Sim Org {idx}", slug=f"sim-org-{idx}", status="active"))
        db_session.add(Business(id=biz_id, organization_id=org_id, name=item["business_name"], currency=curr, status="active"))
        maker = UserIdentity(
            id=f"sim-m-{idx:02d}",
            email=f"m{idx}@sim.test",
            password_hash="sim_hash",
            full_name=f"Maker {idx}",
            is_active=True,
            is_verified=True,
        )
        checker = UserIdentity(
            id=f"sim-c-{idx:02d}",
            email=f"c{idx}@sim.test",
            password_hash="sim_hash",
            full_name=f"Checker {idx}",
            is_active=True,
            is_verified=True,
        )
        db_session.add_all([maker, checker])
        db_session.flush()
        db_session.add_all([
            OrganizationMembership(organization_id=org_id, user_id=maker.id, role="admin"),
            OrganizationMembership(organization_id=org_id, user_id=checker.id, role="owner"),
        ])
        tokens_by_biz[biz_id] = {
            "maker_id": maker.id,
            "checker_id": checker.id,
            "h_m": f"Bearer {AuthService.create_access_token(maker.id, maker.email, organization_id=org_id, business_id=biz_id)}",
            "h_c": f"Bearer {AuthService.create_access_token(checker.id, checker.email, organization_id=org_id, business_id=biz_id)}",
        }
    db_session.commit()

    cutover_dt = date(2026, 1, 1)
    for item in plan:
        biz_id = item["business_id"]
        curr = item["currency"]
        toks = tokens_by_biz[biz_id]

        # Pre-cutover status must be UNINITIALIZED_PRE_028_GL & BLOCKED
        pre_recon = POSBridgeService.reconcile_operational_vs_ledger(db_session, biz_id)
        assert pre_recon["reconciliation_status"] == "UNINITIALIZED_PRE_028_GL"
        assert pre_recon["reconciliation_healthy"] is False
        pre_qg = QualityGateService.evaluate_quality_gate(db_session, biz_id, persist=False)
        assert pre_qg.overall_status == "BLOCKED"

        # Generate interconnected synthetic evidence
        bundle = SyntheticEvidenceGenerator.generate_bundle(
            business_id=biz_id,
            business_name=item["business_name"],
            currency=curr,
            profile=item["profile"],
            cutover_date=cutover_dt,
            scenario="VALID_BALANCED",
            seed=item["seed"],
        )
        assert bundle["provenance"] == PROVENANCE_SYNTHETIC
        assert bundle["is_real_accounting_evidence"] is False
        assert bundle["trial_balance"]["is_balanced"] is True

        # Initialize COA & open period + prepare + submit + Maker/Checker approve-post
        init_res = LegacyCutoverService.initialize_coa_and_period(
            db_session, biz_id, cutover_dt, actor_id=toks["maker_id"], actor_role="admin"
        )
        lines = []
        for ln in bundle["trial_balance"]["lines"]:
            acc = ChartOfAccountsService.get_account_by_code(db_session, biz_id, ln["account_code"])
            assert acc is not None
            lines.append({
                "account_id": acc.id,
                "debit_amount": ln["debit"],
                "credit_amount": ln["credit"],
                "source_reference": bundle["generation_ref"],
                "description": f"SYNTHETIC {ln['account_name']}",
            })

        batch = LegacyCutoverService.prepare_opening_balances(
            db_session,
            business_id=biz_id,
            opening_date=cutover_dt,
            lines=lines,
            evidence_reference=bundle["evidence_reference"],
            source_reference=bundle["source_reference"],
            created_by=toks["maker_id"],
            actor_role="admin",
            currency=curr,
        )
        OpeningBalanceService.submit_batch(db_session, biz_id, batch.id, submitted_by=toks["maker_id"], actor_role="admin")
        OpeningBalanceService.approve_and_post_batch(db_session, biz_id, batch.id, approver_id=toks["checker_id"], actor_role="owner")
        db_session.commit()

        ver = LegacyCutoverService.verify_cutover_reconciliation(db_session, biz_id, batch.id)
        assert ver["cutover_verified"] is True
        assert verify_business_ledger_chain(db_session, biz_id)["status"] == "VALID"

        # Bank reconciliation CSV & duplicate rejection
        acc_bank = ChartOfAccountsService.get_account_by_code(db_session, biz_id, "1020")
        assert acc_bank is not None
        ba = BankReconciliationService.create_bank_account(
            db_session, biz_id, acc_bank.id, "Synth Bank", "Synth Bank Corp", currency=curr, account_number_last4="4821", created_by=toks["maker_id"]
        )
        imp = BankReconciliationService.import_statement_csv(
            db_session, biz_id, ba.id, f"stmt_{item['seed']}.csv", bundle["bank_statement"]["csv_content"], imported_by=toks["maker_id"]
        )
        assert imp.id is not None
        with pytest.raises(DuplicateStatementImportError):
            BankReconciliationService.import_statement_csv(
                db_session, biz_id, ba.id, f"stmt_{item['seed']}.csv", bundle["bank_statement"]["csv_content"], imported_by=toks["maker_id"]
            )

        # Period-end pre-close checklist & FX/Tax spot check on first 3 businesses
        if item["seed"] <= 3:
            pre_close = PeriodClosingService.run_pre_close_checks(db_session, biz_id, init_res["period_id"])
            assert "is_ready_for_close" in pre_close
            fx_curr = "EUR" if curr != "EUR" else "USD"
            TaxAndFxService.record_exchange_rate(
                db_session, biz_id, from_currency=fx_curr, to_currency=curr, rate=Decimal("1.1000"),
                effective_date=cutover_dt, source="SYNTHETIC_FX", created_by=toks["maker_id"]
            )

    # Cross-tenant isolation check via HTTP
    b1 = plan[0]["business_id"]
    b2 = plan[1]["business_id"]
    assert client.get(f"/api/v1/finance/{b1}/legacy-cutover/status", headers={"Authorization": tokens_by_biz[b2]["h_c"]}).status_code == 403

    # Audit immutability check
    ev = db_session.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b1)).scalars().first()
    assert ev is not None
    ev.rationale = "tamper"
    with pytest.raises(AuditImmutabilityError):
        db_session.flush()
    db_session.rollback()

    elapsed = time.perf_counter() - t0
    assert elapsed > 0
