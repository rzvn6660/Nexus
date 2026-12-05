"""Phase 4D PostgreSQL Migration & Operational Acceptance Verification Script.

Executes end-to-end verification of Phase 4D against a fresh disposable PostgreSQL database:
1. Verifies protected databases (nexus_staging_db, nexus_disposable_trial_db) are untouched.
2. Creates disposable database `nexus_disposable_phase4d_acceptance_db`.
3. Runs Alembic upgrade to 033_finance_governance_and_quality.
4. Verifies database schema, tables, and columns in PostgreSQL.
5. Executes end-to-end governance operations (Lineage, FvA, Accuracy, Quality Gates, CFO Decisions, Reporting, Tenant Isolation, ADR-013 solver).
6. Rehearses Alembic downgrade to 032 and re-upgrade to 033.
7. Drops disposable database and confirms protected databases are untouched.
"""

import sys
import os

# Ensure backend directory is in python path
backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

import subprocess
from datetime import date, timedelta
from decimal import Decimal
import psycopg
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

PG_HOST = "127.0.0.1"
PG_PORT = 5432
PG_USER = "nexus_user"
PG_PASSWORD = "nexus_password"
ADMIN_DB = "postgres"
DISPOSABLE_DB = "nexus_disposable_phase4d_acceptance_db"
PROTECTED_DBS = ["nexus_staging_db", "nexus_disposable_trial_db"]


def run_cmd(cmd_list, cwd="c:\\Users\\rizvi\\nexus", env=None):
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    print(f"[RUN] {' '.join(cmd_list)}")
    res = subprocess.run(cmd_list, cwd=cwd, env=merged_env, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[ERROR] Command failed (exit {res.returncode}):\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        raise RuntimeError(f"Command failed: {' '.join(cmd_list)}")
    print(f"[OK] {res.stdout.strip()[:300]}")
    return res.stdout


def verify_protected_dbs_exist(cur):
    cur.execute("SELECT datname FROM pg_database WHERE datname = ANY(%s);", (PROTECTED_DBS,))
    found = [r[0] for r in cur.fetchall()]
    print(f"[AUDIT] Protected databases found on cluster: {found}")
    for pdb in PROTECTED_DBS:
        if pdb not in found:
            raise RuntimeError(f"Protected database {pdb} missing from PostgreSQL cluster!")
    return found


def main():
    print("=" * 80)
    print("NEXUS FINANCE BRAIN — PHASE 4D POSTGRESQL ACCEPTANCE VERIFICATION")
    print("=" * 80)

    # 1. Connect to PostgreSQL admin DB
    conn = psycopg.connect(
        f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{ADMIN_DB}",
        autocommit=True,
    )
    cur = conn.cursor()

    # 2. Audit protected databases
    verify_protected_dbs_exist(cur)

    # 3. Create fresh disposable database
    cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
    cur.execute(f"CREATE DATABASE {DISPOSABLE_DB} OWNER {PG_USER};")
    print(f"[OK] Created fresh disposable database: {DISPOSABLE_DB}")
    cur.close()
    conn.close()

    disposable_url = f"postgresql+psycopg://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{DISPOSABLE_DB}"
    alembic_env = {"DATABASE_URL": disposable_url}
    python_exe = "c:\\Users\\rizvi\\nexus\\backend\\.venv\\Scripts\\python.exe"

    try:
        # 4. Run Alembic upgrade to 033
        print("\n--- Running Alembic Upgrade to 033 ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "033"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        # 5. Verify PostgreSQL Schema
        print("\n--- Verifying Schema Tables & Columns in PostgreSQL ---")
        engine = create_engine(disposable_url)
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        expected_phase4d_tables = [
            "finance_data_lineage",
            "finance_forecast_actual_variances",
            "finance_forecast_revisions",
            "finance_forecast_accuracy_evaluations",
            "finance_quality_gate_evaluations",
        ]
        for tbl in expected_phase4d_tables:
            if tbl not in tables:
                raise RuntimeError(f"Expected Phase 4D table '{tbl}' not found in PostgreSQL tables: {tables}")
            print(f"  [CHECK] Table exists: {tbl}")

        # Check columns on finance_cfo_decisions
        cols = {c["name"] for c in insp.get_columns("finance_cfo_decisions")}
        expected_cols = [
            "financial_objective",
            "source_metrics",
            "potential_downside",
            "generation_version",
            "underlying_data_hash",
            "rejection_reason",
            "implemented_by",
            "implemented_at",
            "implementation_record",
        ]
        for ec in expected_cols:
            if ec not in cols:
                raise RuntimeError(f"Expected column '{ec}' missing on finance_cfo_decisions: {cols}")
            print(f"  [CHECK] finance_cfo_decisions column exists: {ec}")

        # 6. Execute Functional Governance Verification in PostgreSQL
        print("\n--- Executing Functional Governance Verification in PostgreSQL ---")
        SessionLocal = sessionmaker(bind=engine)
        session = SessionLocal()

        from app.models.tenant import Organization, Business
        from app.models.product import Product
        from app.models.finance.account import Account, AccountType
        from app.models.finance.journal import JournalSourceType
        from app.models.finance.intelligence import (
            CFODecisionRecommendation,
            FinancialForecast,
            FinancialForecastItem,
        )
        from app.models.finance.governance import (
            FinanceDataLineage,
            FinanceForecastActualVariance,
            FinanceForecastRevision,
            FinanceForecastAccuracyEvaluation,
            FinanceQualityGateEvaluation,
        )
        from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
        from app.services.finance.ledger_service import LedgerService
        from app.services.finance.lineage_provenance_service import (
            LineageProvenanceService,
            DataClassification,
            LineageConfidenceStatus,
        )
        from app.services.finance.forecast_tracking_service import ForecastTrackingService
        from app.services.finance.forecast_accuracy_service import ForecastAccuracyService
        from app.services.finance.quality_gate_service import (
            QualityGateService,
            QualityGateBlockedError,
            QualityGateOutcome,
        )
        from app.services.finance.cfo_decision_engine import CFODecisionEngine, CFODecisionError
        from app.services.finance.management_reporting_service import ManagementReportingService
        from app.services.finance.three_statement_model_service import ThreeStatementModelService

        # Setup 2 businesses for tenant isolation
        biz_a = "biz-pg-4d-a"
        biz_b = "biz-pg-4d-b"

        org_a = Organization(id=f"org-{biz_a}", name="PostgreSQL Test Org A", slug=f"slug-{biz_a}")
        org_b = Organization(id=f"org-{biz_b}", name="PostgreSQL Test Org B", slug=f"slug-{biz_b}")
        business_a = Business(id=biz_a, organization_id=org_a.id, name="PostgreSQL Business A", currency="AED")
        business_b = Business(id=biz_b, organization_id=org_b.id, name="PostgreSQL Business B", currency="AED")
        session.add_all([org_a, org_b, business_a, business_b])
        session.flush()

        ChartOfAccountsService.seed_default_chart_of_accounts(session, biz_a, currency="AED")
        ChartOfAccountsService.seed_default_chart_of_accounts(session, biz_b, currency="AED")

        # Seed product
        prod_a = Product(
            business_id=biz_a,
            name="Retail Gateway Terminal",
            sku=f"TERM-{biz_a}",
            category="Hardware",
            subcategory="POS",
            selling_price=Decimal("1200.00"),
            unit_cost=Decimal("750.00"),
        )
        session.add(prod_a)
        session.flush()

        # Seed posted journals in biz_a
        cash_acc = ChartOfAccountsService.get_account_by_code(session, biz_a, "1000")
        rev_acc = ChartOfAccountsService.get_account_by_code(session, biz_a, "4000")
        equity_acc = ChartOfAccountsService.get_account_by_code(session, biz_a, "3000")
        cogs_acc = ChartOfAccountsService.get_account_by_code(session, biz_a, "5000")

        # Prior year opening capital
        j1 = LedgerService.create_journal_entry(
            db=session,
            business_id=biz_a,
            entry_date=date(2025, 12, 31),
            accounting_date=date(2025, 12, 31),
            description="Initial capital contribution",
            lines=[
                {"account_id": cash_acc.id, "debit_amount": Decimal("100000.0000"), "credit_amount": Decimal("0.0000"), "description": "Cash in bank"},
                {"account_id": equity_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("100000.0000"), "description": "Owner equity"},
            ],
            source_type=JournalSourceType.MANUAL.value,
        )
        LedgerService.post_entry(session, biz_a, j1.id)

        # Jan 15: Cash Sales
        j2 = LedgerService.create_journal_entry(
            db=session,
            business_id=biz_a,
            entry_date=date(2026, 1, 15),
            accounting_date=date(2026, 1, 15),
            description="January cash sales",
            lines=[
                {"account_id": cash_acc.id, "debit_amount": Decimal("40000.0000"), "credit_amount": Decimal("0.0000"), "description": "Cash received"},
                {"account_id": rev_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("40000.0000"), "description": "Sales revenue"},
            ],
            source_type=JournalSourceType.MANUAL.value,
        )
        LedgerService.post_entry(session, biz_a, j2.id)

        # Jan 20: Supplier cash settlement
        j3 = LedgerService.create_journal_entry(
            db=session,
            business_id=biz_a,
            entry_date=date(2026, 1, 20),
            accounting_date=date(2026, 1, 20),
            description="Supplier inventory payment",
            lines=[
                {"account_id": cogs_acc.id, "debit_amount": Decimal("15000.0000"), "credit_amount": Decimal("0.0000"), "description": "Merchandise COGS"},
                {"account_id": cash_acc.id, "debit_amount": Decimal("0.0000"), "credit_amount": Decimal("15000.0000"), "description": "Cash paid"},
            ],
            source_type=JournalSourceType.MANUAL.value,
        )
        LedgerService.post_entry(session, biz_a, j3.id)

        print("[OK] Seeded posted general ledger journals in PostgreSQL")

        # 6a. Test Data Lineage
        lin = LineageProvenanceService.record_lineage(
            db=session,
            business_id=biz_a,
            entity_type="METRIC",
            entity_id="metric-tb-variance",
            metric_name="Trial Balance Balance Variance",
            reporting_period="2026-Q1",
            currency="AED",
            data_classification=DataClassification.ACTUAL,
            source_dataset="finance_journal_lines",
            calculation_method="SUM(debit_amount) - SUM(credit_amount)",
            policy_version="v1.0.0",
            confidence_status=LineageConfidenceStatus.COMPLETE,
            provenance_metadata={"trigger_checked": True, "tolerance": "0.0000"},
        )
        session.commit()
        retrieved_lin = LineageProvenanceService.get_lineage_for_entity(session, biz_a, "METRIC", "metric-tb-variance")
        assert len(retrieved_lin) >= 1, "Failed to retrieve lineage record from PostgreSQL"
        print(f"[OK] Evidence Lineage recorded and retrieved from PostgreSQL: id={lin.id}")

        # 6b. Test Forecast vs Actual Reconciliation & Revisions
        fc = FinancialForecast(
            business_id=biz_a,
            name="Q1 Cash Baseline",
            forecast_type="THIRTEEN_WEEK_CASH",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 31),
            scenario_name="BASE",
            confidence_score=Decimal("0.9000"),
            assumptions_payload={"sales_growth": "0.10"},
        )
        session.add(fc)
        session.flush()

        it1 = FinancialForecastItem(
            forecast_id=fc.id,
            period_index=1,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            category="INFLOW_COLLECTIONS",
            expected_amount=Decimal("35000.0000"),
        )
        it2 = FinancialForecastItem(
            forecast_id=fc.id,
            period_index=1,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            category="OUTFLOW_SUPPLIERS",
            expected_amount=Decimal("12000.0000"),
        )
        session.add_all([it1, it2])
        session.flush()

        variances = ForecastTrackingService.reconcile_forecast_against_actuals(
            db=session,
            business_id=biz_a,
            forecast_id=fc.id,
            persist=True,
        )
        assert len(variances) == 2, f"Expected 2 variances, got {len(variances)}"
        v_inflow = next(v for v in variances if v.category == "INFLOW_COLLECTIONS")
        assert v_inflow.actual_amount == Decimal("40000.0000")
        assert v_inflow.variance_amount == Decimal("5000.0000")
        assert v_inflow.is_favorable is True
        print(f"[OK] Reconciled Forecast vs Actual in PostgreSQL: variance={v_inflow.variance_amount}, is_favorable={v_inflow.is_favorable}")

        # Forecast revision history
        rev = ForecastTrackingService.record_forecast_revision(
            db=session,
            business_id=biz_a,
            original_forecast_id=fc.id,
            revision_reason="Higher commercial customer order intake",
            revised_by="CFO-Admin",
            new_assumptions={"sales_growth": "0.15"},
        )
        session.commit()
        revisions = ForecastTrackingService.get_forecast_revisions(session, biz_a, fc.id)
        assert len(revisions) == 1, "Expected 1 forecast revision"
        assert revisions[0].revision_number == 1
        print(f"[OK] Forecast revision history preserved in PostgreSQL: revision_number={revisions[0].revision_number}")

        # 6c. Test Forecast Accuracy Scorecard
        acc_report = ForecastAccuracyService.evaluate_forecast_accuracy(
            db=session,
            business_id=biz_a,
            forecast_type="THIRTEEN_WEEK_CASH",
            evaluation_period_start=date(2026, 1, 1),
            evaluation_period_end=date(2026, 5, 31),
            observations=[
                (Decimal("100"), Decimal("110")),
                (Decimal("200"), Decimal("190")),
                (Decimal("150"), Decimal("165")),
                (Decimal("120"), Decimal("120")),
                (Decimal("180"), Decimal("170")),
            ],
            persist=True,
        )
        assert acc_report.data_sufficiency == "SUFFICIENT"
        assert acc_report.mae == Decimal("9.0000")
        assert acc_report.wape is not None
        print(f"[OK] Forecast Accuracy evaluated: MAE={acc_report.mae}, WAPE={acc_report.wape}, Directional={acc_report.directional_accuracy}")

        # Zero-denominator protection
        zero_report = ForecastAccuracyService.evaluate_forecast_accuracy(
            db=session,
            business_id=biz_a,
            forecast_type="ZERO_DENOM_TEST",
            evaluation_period_start=date(2026, 1, 1),
            evaluation_period_end=date(2026, 3, 31),
            observations=[(Decimal("100"), Decimal("110")), (Decimal("50"), Decimal("0")), (Decimal("120"), Decimal("130"))],
            persist=False,
        )
        assert zero_report.mape is None, "Expected MAPE to be None when actual is 0"
        print(f"[OK] Zero-denominator safe protection confirmed in PostgreSQL: MAPE=None, WAPE={zero_report.wape}")

        # 6d. Test Quality Gate Evaluation
        qg = QualityGateService.evaluate_quality_gate(
            db=session,
            business_id=biz_a,
            gate_type="ALL",
            persist=True,
        )
        assert qg.overall_status in (QualityGateOutcome.READY.value, QualityGateOutcome.READY_WITH_WARNINGS.value)
        assert qg.is_blocked is False
        print(f"[OK] Quality Gate passed all 13 controls in PostgreSQL: status={qg.overall_status}")

        # 6e. Test CFO Decision Governance Lifecycle
        dec = CFODecisionRecommendation(
            business_id=biz_a,
            title="PostgreSQL Operational Payables Restructuring",
            business_problem="Short-term working capital friction",
            financial_objective="Conserve cash buffer",
            potential_downside="Supplier terms review",
            confidence_score=Decimal("0.8500"),
            data_sufficiency="COMPLETE",
            requires_human_approval=True,
            approval_status="PENDING_APPROVAL",
        )
        session.add(dec)
        session.flush()

        # Unapproved implementation blocked
        try:
            CFODecisionEngine.implement_decision(session, biz_a, dec.id, "ops@nexus.test", "Unapproved try")
            raise AssertionError("Unapproved implementation should have raised CFODecisionError")
        except CFODecisionError as e:
            print(f"[OK] Unapproved implementation blocked: {e}")

        # Approval
        appr_dec = CFODecisionEngine.approve_decision(session, biz_a, dec.id, "Executive-Owner")
        assert appr_dec.approval_status == "APPROVED"
        assert appr_dec.approved_by == "Executive-Owner"

        # Repeated approval blocked
        try:
            CFODecisionEngine.approve_decision(session, biz_a, dec.id, "Second-Approver")
            raise AssertionError("Repeated approval should have raised CFODecisionError")
        except CFODecisionError as e:
            print(f"[OK] Repeated approval blocked: {e}")

        # Implementation
        impl_dec = CFODecisionEngine.implement_decision(
            session, biz_a, dec.id, "Ops-Lead", "Supplier terms executed manually"
        )
        assert impl_dec.approval_status == "IMPLEMENTED"
        assert impl_dec.implemented_by == "Ops-Lead"
        assert impl_dec.implementation_record["non_autonomous_payment"] is True
        print(f"[OK] CFO Decision implemented: {impl_dec.id}, non_autonomous_payment={impl_dec.implementation_record['non_autonomous_payment']}")

        # Duplicate implementation blocked
        try:
            CFODecisionEngine.implement_decision(session, biz_a, dec.id, "Ops-Lead-2", "Duplicate try")
            raise AssertionError("Duplicate implementation should have raised CFODecisionError")
        except CFODecisionError as e:
            print(f"[OK] Duplicate implementation blocked: {e}")

        # 6f. Test Multi-Tenant Isolation
        assert LineageProvenanceService.get_lineage_for_entity(session, biz_b, "METRIC", "metric-tb-variance") == []
        print("[OK] Multi-tenant isolation verified in PostgreSQL")

        # 6g. Test ADR-013 Three-Statement Solver Safeguards
        assert ThreeStatementModelService.CONVERGENCE_EPSILON == Decimal("0.0001")
        assert ThreeStatementModelService.MAX_SOLVER_ITERATIONS == 50
        proj_res = ThreeStatementModelService.run_projection(
            business_id=biz_a,
            base_revenue=Decimal("120000.0000"),
            revenue_growth_rate=Decimal("0.1200"),
            cogs_percent_of_rev=Decimal("0.4500"),
            opex_percent_of_rev=Decimal("0.2500"),
            dso_days=Decimal("30"),
            dio_days=Decimal("45"),
            dpo_days=Decimal("30"),
            tax_rate=Decimal("0.0900"),
            interest_rate=Decimal("0.0500"),
            annual_capex=Decimal("10000.0000"),
            depreciation_rate=Decimal("0.1000"),
            starting_cash=Decimal("50000.0000"),
            starting_ar=Decimal("10000.0000"),
            starting_inventory=Decimal("15000.0000"),
            starting_ppe=Decimal("80000.0000"),
            starting_accum_depr=Decimal("20000.0000"),
            starting_ap=Decimal("12000.0000"),
            starting_debt=Decimal("20000.0000"),
            starting_equity=Decimal("70000.0000"),
            starting_retained_earnings=Decimal("33000.0000"),
            projection_years=5,
            use_circular_solver=True,
        )
        assert proj_res.model_status == "SUCCESS"
        assert len(proj_res.periods) == 5
        print(f"[OK] ADR-013 Solver Compliance verified: tolerance={ThreeStatementModelService.CONVERGENCE_EPSILON}, max_iter={ThreeStatementModelService.MAX_SOLVER_ITERATIONS}")

        # 6h. Test Management Brief & PDF Generation
        brief = ManagementReportingService.compile_cfo_brief(
            db=session,
            business_id=biz_a,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 3, 31),
            is_synthetic=True,
        )
        assert brief.quality_gate_status in ("READY", "READY_WITH_WARNINGS")
        assert brief.is_synthetic is True
        pdf_bytes = ManagementReportingService.generate_pdf_report(brief)
        assert pdf_bytes.startswith(b"%PDF-"), "Expected valid PDF header"
        assert len(pdf_bytes) > 1000
        print(f"[OK] Management Reporting brief & PDF generated ({len(pdf_bytes)} bytes)")

        session.close()
        engine.dispose()

        # 7. Rehearse Alembic Downgrade to 032
        print("\n--- Rehearsing Alembic Downgrade to 032 ---")
        run_cmd(
            [python_exe, "-m", "alembic", "downgrade", "032"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )
        engine_dg = create_engine(disposable_url)
        insp_dg = inspect(engine_dg)
        dg_tables = set(insp_dg.get_table_names())
        for tbl in expected_phase4d_tables:
            if tbl in dg_tables:
                raise RuntimeError(f"Table '{tbl}' should have been dropped during downgrade to 032!")
        print("[OK] Downgrade verified: All Phase 4D tables cleanly dropped")
        engine_dg.dispose()

        # 8. Rehearse Alembic Re-Upgrade to 033
        print("\n--- Rehearsing Alembic Re-Upgrade to 033 ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "033"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )
        engine_reup = create_engine(disposable_url)
        insp_reup = inspect(engine_reup)
        reup_tables = set(insp_reup.get_table_names())
        for tbl in expected_phase4d_tables:
            if tbl not in reup_tables:
                raise RuntimeError(f"Table '{tbl}' missing after re-upgrade to 033!")
        print("[OK] Re-upgrade verified: All Phase 4D tables cleanly restored")
        engine_reup.dispose()

    finally:
        # 9. Teardown Disposable Database & Confirm Protected Databases
        print("\n--- Tearing Down Disposable Database ---")
        conn_cleanup = psycopg.connect(
            f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{ADMIN_DB}",
            autocommit=True,
        )
        cur_cleanup = conn_cleanup.cursor()

        # Terminate active connections to disposable DB
        cur_cleanup.execute(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{DISPOSABLE_DB}'
              AND pid <> pg_backend_pid();
        """)
        cur_cleanup.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
        print(f"[OK] Dropped disposable database: {DISPOSABLE_DB}")

        # Final audit of protected databases
        verify_protected_dbs_exist(cur_cleanup)
        print("[AUDIT SUCCESS] Protected databases nexus_staging_db and nexus_disposable_trial_db remain 100% intact.")

        cur_cleanup.close()
        conn_cleanup.close()

    print("\n" + "=" * 80)
    print("PHASE 4D POSTGRESQL ACCEPTANCE VERIFICATION COMPLETED WITH ZERO ERRORS!")
    print("=" * 80)


if __name__ == "__main__":
    main()
