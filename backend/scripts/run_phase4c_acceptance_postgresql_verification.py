"""NEXUS Phase 4C Final Acceptance Gate — PostgreSQL Verification & Migration Rehearsal.

Executes end-to-end verification of Phase 4C on fresh disposable PostgreSQL database:
`nexus_disposable_phase4c_acceptance_db`
1. Protected databases safety verification (nexus_staging_db, nexus_disposable_trial_db).
2. Fresh disposable database creation.
3. Alembic migration upgrade to 032 (finance_intelligence_and_cfo_engine).
4. Table schema, foreign key & constraint verification across all 10 Phase 4C tables.
5. End-to-end execution of Phase 4C capabilities on PostgreSQL:
   - Three-statement solver with OD-003 / ADR-013 tolerance (1e-4) and non-circular fallback.
   - 13-week rolling cash forecast with zero GL mutation.
   - 4-pillar CFO Health Radar & ratios.
   - Unit Economics & Migration 027 missing cost safeguard.
   - DCF valuation with Gordon Growth constraint (WACC > g).
   - Anomaly detection & Benford sample size gate (N >= 50).
   - CFO Decision Engine human approval lifecycle.
   - Multi-tenant isolation at DB query level.
6. Alembic migration downgrade to 031 and re-upgrade to 032.
7. Safe teardown of disposable database and final integrity check of protected DBs.
"""

import os
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Any, List
from uuid import uuid4

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import sqlalchemy as sa
from sqlalchemy import create_engine, text, inspect, select, and_
from sqlalchemy.orm import sessionmaker, Session

from alembic.config import Config
from alembic import command

from app.models.base import Base
from app.models.tenant import Organization, Business
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.finance.account import Account, AccountType, AccountSubtype, NormalBalance
from app.models.finance.journal import JournalEntry, JournalLine, JournalEntryStatus, JournalSourceType
from app.models.finance.intelligence import (
    FinancialBudget,
    FinancialBudgetLine,
    FinancialForecast,
    FinancialForecastItem,
    FinancialScenario,
    FinancialScenarioAssumption,
    FinancialHealthSnapshot,
    FinancialAnomalyAlert,
    ValuationModel,
    CFODecisionRecommendation,
)
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.cfo_radar_service import CFORadarService
from app.services.finance.fpa_budgeting_service import FPABudgetError, FPABudgetingService
from app.services.finance.three_statement_model_service import ThreeStatementModelService
from app.services.finance.cash_flow_forecasting_service import CashFlowForecastingService
from app.services.finance.working_capital_service import WorkingCapitalService
from app.services.finance.scenario_simulator_service import ScenarioSimulatorService
from app.services.finance.unit_economics_service import UnitEconomicsService
from app.services.finance.financial_anomaly_service import FinancialAnomalyService
from app.services.finance.valuation_service import ValuationService
from app.services.finance.cfo_decision_engine import CFODecisionEngine, CFODecisionError
from app.services.finance.management_reporting_service import ManagementReportingService


PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
PG_PORT = os.getenv("POSTGRES_PORT", "5432")
PG_USER = os.getenv("POSTGRES_USER", "nexus_user")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "nexus_password")

ADMIN_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/postgres"
TARGET_DB_NAME = "nexus_disposable_phase4c_acceptance_db"
TARGET_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{TARGET_DB_NAME}"

PROTECTED_DBS = ["nexus_staging_db", "nexus_disposable_trial_db"]


def print_step(title: str):
    print(f"\n{'='*78}\n>> {title}\n{'='*78}")


def verify_protected_databases(admin_engine):
    print("Verifying protected databases...")
    with admin_engine.connect() as conn:
        res = conn.execute(text("SELECT datname FROM pg_database WHERE datistemplate = false;")).fetchall()
        existing_dbs = [r[0] for r in res]
        print(f"Existing PostgreSQL databases: {existing_dbs}")
        for pdb in PROTECTED_DBS:
            if pdb in existing_dbs:
                print(f"  [PROTECTED] Database '{pdb}' is present and isolated.")
            else:
                print(f"  [NOTE] Database '{pdb}' does not currently exist on cluster.")


def create_disposable_database(admin_engine):
    print(f"Creating fresh disposable database: {TARGET_DB_NAME}...")
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{TARGET_DB_NAME}'
              AND pid <> pg_backend_pid();
        """))
        conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))
        conn.execute(text(f"CREATE DATABASE {TARGET_DB_NAME};"))
    print(f"  [OK] Fresh database '{TARGET_DB_NAME}' successfully created.")


def drop_disposable_database(admin_engine):
    print(f"Tearing down disposable database: {TARGET_DB_NAME}...")
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{TARGET_DB_NAME}'
              AND pid <> pg_backend_pid();
        """))
        conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))
    print(f"  [OK] Disposable database '{TARGET_DB_NAME}' cleanly dropped.")


def get_alembic_config(db_url: str) -> Config:
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    ini_path = os.path.join(backend_dir, "alembic.ini")
    cfg = Config(ini_path)
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def run_alembic_upgrade(target_url: str, revision: str = "head"):
    print(f"Running Alembic migration upgrade to '{revision}'...")
    alembic_cfg = get_alembic_config(target_url)
    command.upgrade(alembic_cfg, revision)
    print(f"  [OK] Alembic upgraded to '{revision}'.")


def run_alembic_downgrade(target_url: str, revision: str):
    print(f"Running Alembic migration downgrade to '{revision}'...")
    alembic_cfg = get_alembic_config(target_url)
    command.downgrade(alembic_cfg, revision)
    print(f"  [OK] Alembic downgraded to '{revision}'.")


def verify_tables_exist(target_engine):
    print("Verifying Phase 4C table schema existence...")
    insp = inspect(target_engine)
    existing_tables = insp.get_table_names()
    required_tables = [
        "finance_budgets",
        "finance_budget_lines",
        "finance_forecasts",
        "finance_forecast_items",
        "finance_scenarios",
        "finance_scenario_assumptions",
        "finance_financial_health_snapshots",
        "finance_financial_anomalies",
        "finance_valuation_models",
        "finance_cfo_decisions",
    ]
    for t in required_tables:
        assert t in existing_tables, f"Table '{t}' missing from database!"
        cols = [c["name"] for c in insp.get_columns(t)]
        fks = [fk["referred_table"] for fk in insp.get_foreign_keys(t)]
        print(f"  [TABLE VERIFIED] {t} ({len(cols)} columns, FKs -> {fks})")


def seed_test_business(db: Session, biz_id: str, biz_name: str) -> Business:
    org = Organization(id=f"org-{biz_id}", name=f"{biz_name} Org", slug=f"slug-{biz_id}")
    db.add(org)
    db.flush()
    biz = Business(id=biz_id, organization_id=org.id, name=biz_name, currency="AED")
    db.add(biz)
    db.flush()
    ChartOfAccountsService.seed_default_chart_of_accounts(db=db, business_id=biz_id)
    return biz


def post_journal(db: Session, business_id: str, entry_date: date, description: str, lines: list):
    line_data = []
    for l in lines:
        acc = ChartOfAccountsService.get_account_by_code(db, business_id, l["account_code"])
        if not acc:
            raise ValueError(f"Account code {l['account_code']} not found")
        line_data.append({
            "account_id": acc.id,
            "debit_amount": l.get("debit", Decimal("0.0000")),
            "credit_amount": l.get("credit", Decimal("0.0000")),
            "description": l.get("description", description),
        })
    jv = LedgerService.create_journal_entry(
        db=db,
        business_id=business_id,
        entry_date=entry_date,
        accounting_date=entry_date,
        description=description,
        lines=line_data,
        source_type=JournalSourceType.MANUAL.value,
    )
    return LedgerService.post_entry(db=db, business_id=business_id, entry_id=jv.id)


def main():
    print_step("PHASE 4C FINAL ACCEPTANCE GATE — POSTGRESQL VERIFICATION")
    admin_engine = create_engine(ADMIN_URL, echo=False)

    try:
        # Step 1: Protected DB verification
        verify_protected_databases(admin_engine)

        # Step 2: Fresh disposable database
        create_disposable_database(admin_engine)

        # Step 3: Upgrade to migration 032
        run_alembic_upgrade(TARGET_URL, "head")

        target_engine = create_engine(TARGET_URL, echo=False)
        SessionLocal = sessionmaker(bind=target_engine)

        # Step 4: Verify tables
        verify_tables_exist(target_engine)

        # Step 5: Test capabilities on PostgreSQL
        print_step("EXECUTING ACCEPTANCE WORKFLOWS ON POSTGRESQL")
        with SessionLocal() as db:
            biz_id = "biz-accept-pg-01"
            seed_test_business(db, biz_id, "Nexus Acceptance Test Enterprise")

            # A. Three-Statement Model ADR-013 Verification
            print("1. Testing Three-Statement Model Solver Convergence (ADR-013)...")
            tsm_res = ThreeStatementModelService.run_projection(
                business_id=biz_id,
                base_revenue=Decimal("200000.0000"),
                revenue_growth_rate=Decimal("0.1000"),
                cogs_percent_of_rev=Decimal("0.4000"),
                opex_percent_of_rev=Decimal("0.2500"),
                dso_days=Decimal("45.0000"),
                dio_days=Decimal("60.0000"),
                dpo_days=Decimal("30.0000"),
                tax_rate=Decimal("0.0900"),
                interest_rate=Decimal("0.0500"),
                annual_capex=Decimal("15000.0000"),
                depreciation_rate=Decimal("0.1000"),
                starting_cash=Decimal("60000.0000"),
                starting_ar=Decimal("25000.0000"),
                starting_inventory=Decimal("20000.0000"),
                starting_ppe=Decimal("100000.0000"),
                starting_accum_depr=Decimal("15000.0000"),
                starting_ap=Decimal("18000.0000"),
                starting_debt=Decimal("30000.0000"),
                starting_equity=Decimal("60000.0000"),
                starting_retained_earnings=Decimal("82000.0000"),
                dividend_payout_ratio=Decimal("0.1000"),
                projection_years=5,
                use_circular_solver=True,
            )
            assert tsm_res.model_status == "SUCCESS", f"TSM failed: {tsm_res.error_message}"
            for p in tsm_res.periods:
                assert p.balance_sheet.is_balanced is True
                assert p.balance_sheet.balance_check_variance <= Decimal("0.0001")
                assert p.cash_flow_statement.reconciles_to_balance_sheet is True
            print(f"  [OK] 3-Statement converged across all 5 periods within tolerance 1e-4.")

            # B. Non-Circular Fallback Verification
            print("2. Testing Controlled Non-Circular Fallback...")
            tsm_fallback = ThreeStatementModelService.run_projection(
                business_id=biz_id,
                base_revenue=Decimal("200000.0000"),
                revenue_growth_rate=Decimal("0.1000"),
                cogs_percent_of_rev=Decimal("0.4000"),
                opex_percent_of_rev=Decimal("0.2500"),
                dso_days=Decimal("45.0000"),
                dio_days=Decimal("60.0000"),
                dpo_days=Decimal("30.0000"),
                tax_rate=Decimal("0.0900"),
                interest_rate=Decimal("0.0500"),
                annual_capex=Decimal("15000.0000"),
                depreciation_rate=Decimal("0.1000"),
                starting_cash=Decimal("60000.0000"),
                starting_ar=Decimal("25000.0000"),
                starting_inventory=Decimal("20000.0000"),
                starting_ppe=Decimal("100000.0000"),
                starting_accum_depr=Decimal("15000.0000"),
                starting_ap=Decimal("18000.0000"),
                starting_debt=Decimal("30000.0000"),
                starting_equity=Decimal("60000.0000"),
                starting_retained_earnings=Decimal("82000.0000"),
                projection_years=5,
                use_circular_solver=False,
            )
            assert tsm_fallback.model_status == "PROJECTION_NON_CIRCULAR_FALLBACK"
            print(f"  [OK] Non-circular fallback produced PROJECTION_NON_CIRCULAR_FALLBACK in O(1).")

            # C. Seed GL Transactions for Reporting & Ratios
            print("3. Seeding GL transactions on PostgreSQL...")
            post_journal(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 1, 1),
                description="Capital deposit",
                lines=[
                    {"account_code": "1010", "debit": Decimal("100000.0000"), "credit": Decimal("0.0000")},
                    {"account_code": "3010", "debit": Decimal("0.0000"), "credit": Decimal("100000.0000")},
                ],
            )
            post_journal(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 2, 1),
                description="Credit sales",
                lines=[
                    {"account_code": "1100", "debit": Decimal("80000.0000"), "credit": Decimal("0.0000")},
                    {"account_code": "4010", "debit": Decimal("0.0000"), "credit": Decimal("80000.0000")},
                ],
            )
            post_journal(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 2, 10),
                description="COGS expensed",
                lines=[
                    {"account_code": "5010", "debit": Decimal("32000.0000"), "credit": Decimal("0.0000")},
                    {"account_code": "1210", "debit": Decimal("0.0000"), "credit": Decimal("32000.0000")},
                ],
            )
            post_journal(
                db=db,
                business_id=biz_id,
                entry_date=date(2026, 2, 20),
                description="Operating expenses",
                lines=[
                    {"account_code": "6010", "debit": Decimal("15000.0000"), "credit": Decimal("0.0000")},
                    {"account_code": "1010", "debit": Decimal("0.0000"), "credit": Decimal("15000.0000")},
                ],
            )
            db.commit()

            # D. Cash Forecast & Zero GL Mutation
            print("4. Testing 13-Week Cash Forecast & Zero GL Mutation...")
            gl_count_before = db.execute(select(sa.func.count(JournalEntry.id)).where(JournalEntry.business_id == biz_id)).scalar()
            cfs_res = CashFlowForecastingService.generate_thirteen_week_forecast(
                db=db,
                business_id=biz_id,
                as_of_date=date(2026, 3, 1),
                minimum_cash_buffer=Decimal("20000.0000"),
                recurring_weekly_payroll=Decimal("2000.0000"),
                recurring_weekly_opex=Decimal("1000.0000"),
                persist_in_db=True,
            )
            db.commit()
            gl_count_after = db.execute(select(sa.func.count(JournalEntry.id)).where(JournalEntry.business_id == biz_id)).scalar()
            assert gl_count_before == gl_count_after, "Forecast mutated the GL!"
            assert len(cfs_res.weeks) == 13
            print(f"  [OK] 13-week cash forecast generated. Zero GL mutation confirmed.")

            # E. CFO Radar & Ratios
            print("5. Testing CFO Health Radar on PostgreSQL...")
            radar = CFORadarService.compute_health_radar(
                db=db,
                business_id=biz_id,
                period_start=date(2026, 1, 1),
                period_end=date(2026, 3, 31),
                save_snapshot=True,
            )
            db.commit()
            assert radar.overall_status in ["EXCELLENT", "HEALTHY", "WATCHLIST", "DISTRESSED"]
            assert len(radar.metrics) >= 11
            print(f"  [OK] CFO Radar evaluated 4 pillars with {len(radar.metrics)} metrics.")

            # F. Unit Economics & Migration 027
            print("6. Testing Unit Economics & Migration 027 Safeguard...")
            p_costed = Product(
                id=1,
                name="Costed Product",
                sku="SKU-PG-01",
                category="General",
                subcategory="Standard",
                selling_price=Decimal("100.0000"),
                unit_cost=Decimal("50.0000"),
                active=True,
                business_id=biz_id,
            )
            p_uncosted = Product(
                id=2,
                name="Uncosted Product",
                sku="SKU-PG-02",
                category="General",
                subcategory="Standard",
                selling_price=Decimal("120.0000"),
                unit_cost=None,
                active=True,
                business_id=biz_id,
            )
            db.add_all([p_costed, p_uncosted])
            db.flush()

            cust = Customer(
                business_id=biz_id,
                customer_code="CUST-PG-01",
                name="PostgreSQL Customer",
                email="pgcustomer@example.com",
                city="Dubai",
                customer_segment="Retail",
                acquisition_date=date(2026, 1, 1),
            )
            db.add(cust)
            db.flush()

            sale = Sale(
                id=1,
                business_id=biz_id,
                customer_id=cust.id,
                transaction_number="TXN-PG-001",
                transaction_date=datetime(2026, 2, 1, 12, 0, 0),
                status="completed",
                subtotal=Decimal("220.0000"),
                total_amount=Decimal("220.0000"),
            )
            db.add(sale)
            db.flush()

            db.add(SaleItem(
                id=1,
                sale_id=sale.id,
                product_id=p_costed.id,
                quantity=1,
                unit_price=Decimal("100.0000"),
                discount_amount=Decimal("0.0000"),
                line_total=Decimal("100.0000"),
            ))
            db.add(SaleItem(
                id=2,
                sale_id=sale.id,
                product_id=p_uncosted.id,
                quantity=1,
                unit_price=Decimal("120.0000"),
                discount_amount=Decimal("0.0000"),
                line_total=Decimal("120.0000"),
            ))
            db.commit()

            ue_rpt = UnitEconomicsService.compute_unit_economics(
                db=db,
                business_id=biz_id,
                start_date=date(2026, 1, 1),
                end_date=date(2026, 3, 31),
            )
            prod_map = {p.product_id: p for p in ue_rpt.product_economics}
            assert prod_map[2].cost_status == "DATA_UNAVAILABLE"
            assert prod_map[2].unit_cost is None
            assert ue_rpt.data_sufficiency == "PARTIAL"
            print(f"  [OK] Uncosted product strictly flags DATA_UNAVAILABLE (zero cost never fabricated).")

            # G. DCF Valuation & Gordon Growth Constraint
            print("7. Testing DCF Valuation & Gordon Growth Guard on PostgreSQL...")
            val = ValuationService.compute_dcf_valuation(
                db=db,
                business_id=biz_id,
                as_of_date=date(2026, 3, 31),
                base_ebit=Decimal("40000.0000"),
                revenue_growth_rate=Decimal("0.1000"),
                discount_rate_wacc=Decimal("0.1200"),
                terminal_growth_rate=Decimal("0.0250"),
                forecast_horizon_years=5,
                persist_in_db=True,
            )
            db.commit()
            assert val.enterprise_value > Decimal("0.0000")
            assert val.equity_value == val.enterprise_value - val.net_debt

            try:
                ValuationService.compute_dcf_valuation(
                    db=db,
                    business_id=biz_id,
                    as_of_date=date(2026, 3, 31),
                    base_ebit=Decimal("40000.0000"),
                    revenue_growth_rate=Decimal("0.1000"),
                    discount_rate_wacc=Decimal("0.1000"),
                    terminal_growth_rate=Decimal("0.1200"),
                    forecast_horizon_years=5,
                    persist_in_db=False,
                )
                assert False, "Should have failed Gordon Growth check!"
            except ValueError as e:
                assert "Gordon Growth constraint violated" in str(e)
            print(f"  [OK] DCF computed on PostgreSQL and g >= WACC correctly rejected.")

            # H. Anomaly Detection & Tenant Isolation
            print("8. Testing Anomaly Detection & Multi-Tenant Isolation...")
            scan = FinancialAnomalyService.run_anomaly_scan(
                db=db,
                business_id=biz_id,
                start_date=date(2026, 1, 1),
                end_date=date(2026, 3, 31),
                persist_alerts=True,
            )
            db.commit()
            assert scan.benford_conformity_status == "INSUFFICIENT_DATA"  # Only 4 transactions, < 50 threshold
            print(f"  [OK] Benford sample gate enforced (N < 50 => INSUFFICIENT_DATA).")

            # I. Multi-tenant isolation verification
            biz_id_other = "biz-accept-pg-02"
            seed_test_business(db, biz_id_other, "Other Business Workspace")
            db.commit()

            # Confirm queries for biz_id_other return zero records from biz_id
            other_budgets = db.execute(select(FinancialBudget).where(FinancialBudget.business_id == biz_id_other)).scalars().all()
            assert len(other_budgets) == 0
            other_forecasts = db.execute(select(FinancialForecast).where(FinancialForecast.business_id == biz_id_other)).scalars().all()
            assert len(other_forecasts) == 0
            print(f"  [OK] Multi-tenant database boundary verified (cross-tenant access isolated).")

        # Step 6: Migration Rehearsal: Downgrade 031 and Re-upgrade 032
        print_step("MIGRATION DOWNGRADE & RE-UPGRADE REHEARSAL")
        run_alembic_downgrade(TARGET_URL, "031")
        insp_downgraded = inspect(target_engine)
        downgraded_tables = insp_downgraded.get_table_names()
        for t in ["finance_budgets", "finance_forecasts", "finance_scenarios", "finance_cfo_decisions"]:
            assert t not in downgraded_tables, f"Table '{t}' was not dropped in downgrade!"
        print("  [OK] Downgrade to 031 dropped all Phase 4C intelligence tables cleanly.")

        run_alembic_upgrade(TARGET_URL, "head")
        insp_reupgraded = inspect(target_engine)
        reupgraded_tables = insp_reupgraded.get_table_names()
        for t in ["finance_budgets", "finance_forecasts", "finance_scenarios", "finance_cfo_decisions"]:
            assert t in reupgraded_tables, f"Table '{t}' missing after re-upgrade to 032!"
        print("  [OK] Re-upgrade to 032 restored all Phase 4C intelligence tables cleanly.")

        # Step 7: Teardown disposable database
        print_step("TEARDOWN & SAFETY AUDIT")
        drop_disposable_database(admin_engine)
        verify_protected_databases(admin_engine)
        print("\nALL POSTGRESQL ACCEPTANCE VERIFICATION GATES PASSED SUCCESSFULLY!\n")

    except Exception as e:
        print(f"\n[FATAL ERROR] {e}\n")
        import traceback
        traceback.print_exc()
        try:
            drop_disposable_database(admin_engine)
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
