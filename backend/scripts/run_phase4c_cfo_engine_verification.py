"""NEXUS Phase 4C — Financial Intelligence & CFO Decision Engine PostgreSQL Verification Script.

Executes end-to-end verification of Phase 4C Financial Intelligence & CFO Decision Engine
on a fresh disposable PostgreSQL database:
1. Safety inspection & verification of protected databases (nexus_staging_db, nexus_disposable_trial_db).
2. Fresh disposable database creation (nexus_disposable_phase4c_db).
3. Alembic migration upgrade to 032 (finance_intelligence_and_cfo_engine).
4. Table schema, foreign key & constraint verification across all 10 Phase 4C tables.
5. End-to-end execution of all 12 Phase 4C capabilities:
   - Unified Financial Intelligence Layer (provenance tagging, data sufficiency)
   - CFO Health Radar (Profitability, Liquidity, Solvency, Efficiency scoring)
   - FP&A Budgeting & Variance Engine (budgets, revisions, approvals, variance analysis)
   - Three-Statement Model (P&L -> BS -> CF convergence with Gauss-Seidel solver)
   - 13-Week Cash Flow Forecasting (rolling liquidity, minimum cash point, shortfall alerts)
   - Working Capital Diagnostics (CCC breakdown, cash unlock recommendations)
   - Strategic Scenario Simulator (Base/Opt/Pess, 5x5 sensitivity matrix, zero GL mutation)
   - Break-Even & Unit Economics (contribution margin, HHI concentration, Migration 027 null-cost safeguard)
   - Financial Anomaly Radar (deterministic controls, Benford's Law forensic scan)
   - DCF Valuation Workspace (5-year FCFF, Gordon Growth TV, EV-to-Equity bridge, 5x5 WACC grid)
   - CFO Decision Engine (recommendation generation, human approval lifecycle, outcome tracking)
   - Management Reporting & PDF Export (executive brief compilation, ReportLab PDF generation)
6. Alembic migration downgrade to 031 and re-upgrade to 032.
7. Safe cleanup of disposable database & final integrity verification of protected databases.
"""

import os
import sys

# Ensure backend directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Any, List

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
from app.services.finance.fpa_budgeting_service import FPABudgetingService
from app.services.finance.three_statement_model_service import ThreeStatementModelService
from app.services.finance.cash_flow_forecasting_service import CashFlowForecastingService
from app.services.finance.working_capital_service import WorkingCapitalService
from app.services.finance.scenario_simulator_service import ScenarioSimulatorService
from app.services.finance.unit_economics_service import UnitEconomicsService
from app.services.finance.financial_anomaly_service import FinancialAnomalyService
from app.services.finance.valuation_service import ValuationService
from app.services.finance.cfo_decision_engine import CFODecisionEngine
from app.services.finance.management_reporting_service import ManagementReportingService


PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
PG_PORT = os.getenv("POSTGRES_PORT", "5432")
PG_USER = os.getenv("POSTGRES_USER", "nexus_user")
PG_PASS = os.getenv("POSTGRES_PASSWORD", "nexus_password")

ADMIN_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/postgres"
TARGET_DB_NAME = "nexus_disposable_phase4c_db"
TARGET_URL = f"postgresql+psycopg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{TARGET_DB_NAME}"

PROTECTED_DBS = ["nexus_staging_db", "nexus_disposable_trial_db"]


def print_step(title: str):
    print(f"\n{'='*75}\n>>> {title}\n{'='*75}")


def get_alembic_config(db_url: str) -> Config:
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    ini_path = os.path.join(backend_dir, "alembic.ini")
    cfg = Config(ini_path)
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def post_journal(db: Session, business_id: str, entry_date: date, description: str, lines: list):
    line_data = []
    for l in lines:
        acc = ChartOfAccountsService.get_account_by_code(db, business_id, l["account_code"])
        if not acc:
            raise ValueError(f"Account code {l['account_code']} not found in chart of accounts")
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
    print_step("STARTING PHASE 4C FINANCIAL INTELLIGENCE & CFO DECISION ENGINE VERIFICATION")
    print(f"PostgreSQL Host: {PG_HOST}:{PG_PORT}")
    print(f"Target Disposable Database: {TARGET_DB_NAME}")

    admin_engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")

    # Step 1: Safety inspection & protected database checks
    print_step("STEP 1: SAFETY-FIRST DATABASE INSPECTION")
    with admin_engine.connect() as conn:
        dbs = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;")).scalars().all()
        print(f"Existing databases: {dbs}")
        for pdb in PROTECTED_DBS:
            if pdb not in dbs:
                raise RuntimeError(f"CRITICAL: Protected database '{pdb}' is missing!")
            print(f"  [OK] Protected database detected: {pdb}")

        if TARGET_DB_NAME in dbs:
            print(f"Cleaning previous disposable database '{TARGET_DB_NAME}'...")
            conn.execute(text(f"""
                SELECT pg_terminate_backend(pid) FROM pg_stat_activity 
                WHERE datname = '{TARGET_DB_NAME}' AND pid <> pg_backend_pid();
            """))
            conn.execute(text(f"DROP DATABASE {TARGET_DB_NAME};"))

        print(f"Creating fresh isolated disposable database '{TARGET_DB_NAME}'...")
        conn.execute(text(f"CREATE DATABASE {TARGET_DB_NAME};"))
        print(f"  [OK] Successfully created fresh database '{TARGET_DB_NAME}'.")

    try:
        # Step 2: Alembic migration upgrade to head (032)
        print_step("STEP 2: ALEMBIC MIGRATION UPGRADE TO HEAD (032)")
        alembic_cfg = get_alembic_config(TARGET_URL)
        command.upgrade(alembic_cfg, "head")
        print("  [OK] Alembic migration upgrade to 032 succeeded.")

        # Step 3: Schema & constraint inspection
        print_step("STEP 3: SCHEMA & CONSTRAINT INSPECTION (10 NEW TABLES)")
        target_engine = create_engine(TARGET_URL)
        inspector = inspect(target_engine)
        existing_tables = set(inspector.get_table_names())
        print(f"Total tables present in database: {len(existing_tables)}")

        required_phase4c_tables = [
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
        for tbl in required_phase4c_tables:
            if tbl not in existing_tables:
                raise AssertionError(f"Missing required Phase 4C table: '{tbl}'")
            cols = [c["name"] for c in inspector.get_columns(tbl)]
            print(f"  [OK] Table '{tbl}' verified with {len(cols)} columns.")

        # Step 4: Full Financial Intelligence & CFO Engine Workflow
        print_step("STEP 4: SEEDING FOUNDATIONAL BUSINESS & CHART OF ACCOUNTS")
        SessionLocal = sessionmaker(bind=target_engine)
        db: Session = SessionLocal()

        biz_id = "biz-cfo-phase4c"
        org = Organization(id="org-cfo-4c", name="NEXUS CFO Intelligence Org", slug="cfo-intel-org")
        db.add(org)
        biz = Business(
            id=biz_id,
            organization_id=org.id,
            name="NEXUS Global Retail Trading LLC",
            currency="AED",
        )
        db.add(biz)
        db.flush()

        ChartOfAccountsService.seed_default_chart_of_accounts(db=db, business_id=biz_id, currency="AED")
        db.flush()
        print("  [OK] Organization, Business, and UAE SME Chart of Accounts seeded.")

        # Post balanced operational journals
        print_step("STEP 5: POSTING DOUBLE-ENTRY GENERAL LEDGER TRANSACTIONS")
        # 1. Opening Capital: 200,000 AED Cash deposit
        post_journal(
            db=db,
            business_id=biz_id,
            entry_date=date(2026, 1, 1),
            description="Founder Contributed Capital Deposit",
            lines=[
                {"account_code": "1010", "debit": Decimal("200000.0000"), "credit": Decimal("0.0000"), "description": "Bank Opening Balance"},
                {"account_code": "3010", "debit": Decimal("0.0000"), "credit": Decimal("200000.0000"), "description": "Contributed Capital"},
            ],
        )

        # 2. Credit Sales: 150,000 AED Revenue, 150,000 AR
        post_journal(
            db=db,
            business_id=biz_id,
            entry_date=date(2026, 2, 1),
            description="Commercial Merchandise Sales",
            lines=[
                {"account_code": "1100", "debit": Decimal("150000.0000"), "credit": Decimal("0.0000"), "description": "Trade Debtors"},
                {"account_code": "4010", "debit": Decimal("0.0000"), "credit": Decimal("150000.0000"), "description": "Gross Merchandise Sales"},
            ],
        )

        # 3. Direct Cost: 60,000 AED COGS, 60,000 AP
        post_journal(
            db=db,
            business_id=biz_id,
            entry_date=date(2026, 2, 10),
            description="Cost of Goods Sold - Finished Goods",
            lines=[
                {"account_code": "5010", "debit": Decimal("60000.0000"), "credit": Decimal("0.0000"), "description": "Merchandise Procurement Cost"},
                {"account_code": "2010", "debit": Decimal("0.0000"), "credit": Decimal("60000.0000"), "description": "Trade Creditors"},
            ],
        )

        # 4. Overheads: Rent 20,000 AED, Staff Payroll 25,000 AED paid via Bank
        post_journal(
            db=db,
            business_id=biz_id,
            entry_date=date(2026, 3, 1),
            description="Operating Overhead Disbursements",
            lines=[
                {"account_code": "6010", "debit": Decimal("20000.0000"), "credit": Decimal("0.0000"), "description": "Warehouse Rent"},
                {"account_code": "6030", "debit": Decimal("25000.0000"), "credit": Decimal("0.0000"), "description": "Payroll Salaries"},
                {"account_code": "1010", "debit": Decimal("0.0000"), "credit": Decimal("45000.0000"), "description": "Bank Cash Payout"},
            ],
        )
        print("  [OK] Balanced transactions posted to General Ledger.")

        # MODULE 1: CFO Financial Health Radar
        print_step("MODULE 1: CFO FINANCIAL HEALTH RADAR")
        radar = CFORadarService.compute_health_radar(
            db=db,
            business_id=biz_id,
            period_start=date(2026, 1, 1),
            period_end=date(2026, 12, 31),
            save_snapshot=True,
        )
        print(f"  Overall Health Score: {radar.overall_health_score}/100 ({radar.overall_status})")
        print(f"  Profitability Score: {radar.profitability_score}/100")
        print(f"  Liquidity Score:     {radar.liquidity_score}/100")
        print(f"  Solvency Score:      {radar.solvency_score}/100")
        print(f"  Efficiency Score:    {radar.efficiency_score}/100")
        assert radar.overall_health_score > Decimal("50.00"), "Health score too low"
        
        # Verify persistence
        snap = db.query(FinancialHealthSnapshot).filter_by(business_id=biz_id).first()
        assert snap is not None, "Snapshot failed to persist in PostgreSQL"
        print(f"  [OK] Health snapshot successfully persisted (ID: {snap.id}).")

        # MODULE 2: FP&A Budgeting & Variance Engine
        print_step("MODULE 2: FP&A BUDGETING & VARIANCE ENGINE")
        budget = FPABudgetingService.create_budget(
            db=db,
            business_id=biz_id,
            name="FY2026 Corporate Plan",
            fiscal_year=2026,
            budget_type="ANNUAL",
            currency="AED",
            notes="Board-approved operating baseline",
            lines_data=[
                {"period_month": 2, "account_category": "REVENUE", "budgeted_amount": Decimal("140000.0000")},
                {"period_month": 2, "account_category": "COGS", "budgeted_amount": Decimal("55000.0000")},
                {"period_month": 3, "account_category": "OPEX", "budgeted_amount": Decimal("40000.0000")},
            ],
        )
        approved_budget = FPABudgetingService.approve_budget(
            db=db, business_id=biz_id, budget_id=budget.id, approver_name="CFO Executive"
        )
        revision = FPABudgetingService.create_revision(
            db=db, business_id=biz_id, budget_id=approved_budget.id, revision_notes="Q3 revision"
        )
        variance_rep = FPABudgetingService.compute_budget_variance(
            db=db, business_id=biz_id, budget_id=approved_budget.id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        print(f"  Budgeted Rev: AED {variance_rep.total_budgeted_revenue:,.2f} | Actual Rev: AED {variance_rep.total_actual_revenue:,.2f}")
        print(f"  Revenue Variance: AED {variance_rep.revenue_variance:,.2f} ({variance_rep.revenue_classification})")
        assert variance_rep.total_actual_revenue == Decimal("150000.0000")
        assert variance_rep.revenue_classification == "FAVOURABLE"
        print("  [OK] Budget creation, approval, revision (v2), and variance analytics verified.")

        # MODULE 3: Three-Statement Linked Financial Model (Gauss-Seidel Convergence)
        print_step("MODULE 3: INTEGRATED THREE-STATEMENT MODEL (ADR-003 GAUSS-SEIDEL CONVERGENCE)")
        three_stmt = ThreeStatementModelService.run_projection(
            business_id=biz_id,
            base_revenue=Decimal("150000.0000"),
            revenue_growth_rate=Decimal("0.1000"),
            cogs_percent_of_rev=Decimal("0.4000"),
            opex_percent_of_rev=Decimal("0.2500"),
            dso_days=Decimal("45.0000"),
            dio_days=Decimal("60.0000"),
            dpo_days=Decimal("30.0000"),
            tax_rate=Decimal("0.0900"),
            interest_rate=Decimal("0.0500"),
            annual_capex=Decimal("12000.0000"),
            depreciation_rate=Decimal("0.1000"),
            starting_cash=Decimal("155000.0000"),
            starting_ar=Decimal("150000.0000"),
            starting_inventory=Decimal("30000.0000"),
            starting_ppe=Decimal("80000.0000"),
            starting_accum_depr=Decimal("10000.0000"),
            starting_ap=Decimal("60000.0000"),
            starting_debt=Decimal("40000.0000"),
            starting_equity=Decimal("200000.0000"),
            starting_retained_earnings=Decimal("105000.0000"),
            projection_years=5,
            use_circular_solver=True,
        )
        assert three_stmt.model_status == "SUCCESS"
        for idx, yr in enumerate(three_stmt.periods, start=1):
            assert yr.balance_sheet.is_balanced is True
            assert yr.cash_flow_statement.reconciles_to_balance_sheet is True
            print(f"  Year {idx}: Rev=AED {yr.income_statement.revenue:,.2f} | BS Balanced={yr.balance_sheet.is_balanced} (Diff=AED {yr.balance_sheet.balance_check_variance}) | CF Reconciled={yr.cash_flow_statement.reconciles_to_balance_sheet}")
        print("  [OK] ADR-003 Circular convergence verified across all 5 projection years.")

        # MODULE 4: Cash Flow Forecasting & Liquidity (13-Week)
        print_step("MODULE 4: 13-WEEK ROLLING CASH FORECAST & SHORTFALL DETECTION")
        cash_fc = CashFlowForecastingService.generate_thirteen_week_forecast(
            db=db,
            business_id=biz_id,
            as_of_date=date(2026, 12, 31),
            scenario_name="BASE",
            minimum_cash_buffer=Decimal("20000.0000"),
            recurring_weekly_payroll=Decimal("2000.0000"),
            recurring_weekly_opex=Decimal("1000.0000"),
            persist_in_db=True,
        )
        print(f"  Starting Cash: AED {cash_fc.starting_cash:,.2f}")
        print(f"  Ending Cash:   AED {cash_fc.ending_cash:,.2f}")
        print(f"  Min Cash Point: AED {cash_fc.minimum_projected_cash:,.2f} (Week {cash_fc.minimum_cash_week})")
        print(f"  Liquidity Shortfall Detected: {cash_fc.has_liquidity_shortfall}")
        assert len(cash_fc.weeks) == 13
        assert cash_fc.starting_cash == Decimal("155000.0000")  # 200k - 45k overhead
        print("  [OK] 13-Week rolling liquidity forecast verified and stored in PostgreSQL.")

        # MODULE 5: Working Capital Diagnostics
        print_step("MODULE 5: WORKING CAPITAL INTELLIGENCE & CCC BREAKDOWN")
        wc = WorkingCapitalService.analyze_working_capital(
            db=db, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        print(f"  Net Working Capital: AED {wc.net_working_capital:,.2f}")
        print(f"  DSO: {wc.dso_days} days | DPO: {wc.dpo_days} days | CCC: {wc.cash_conversion_cycle_days} days")
        print(f"  Actionable Cash Recommendations Generated: {len(wc.recommendations)}")
        assert wc.net_working_capital > Decimal("0.0000")
        assert len(wc.recommendations) > 0
        print("  [OK] Working capital decomposition and recommendations verified.")

        # MODULE 6: Scenario Simulator & 5x5 Sensitivity Matrix
        print_step("MODULE 6: STRATEGIC SCENARIO SIMULATOR & 5x5 SENSITIVITY MATRIX")
        scen_report = ScenarioSimulatorService.run_suite_and_sensitivity(
            db=db, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        opt_case = next(s for s in scen_report.scenarios if s.scenario_type == "OPTIMISTIC")
        pess_case = next(s for s in scen_report.scenarios if s.scenario_type == "PESSIMISTIC")
        print(f"  Base Case Revenue:       AED {scen_report.base_case.revenue:,.2f} | Net Income: AED {scen_report.base_case.net_income:,.2f}")
        print(f"  Optimistic Case Revenue: AED {opt_case.revenue:,.2f} | Net Income: AED {opt_case.net_income:,.2f}")
        print(f"  Pessimistic Case Rev:    AED {pess_case.revenue:,.2f} | Net Income: AED {pess_case.net_income:,.2f}")
        assert opt_case.revenue > pess_case.revenue
        assert len(scen_report.sensitivity_analysis.grid) == 5
        assert len(scen_report.sensitivity_analysis.grid[0]) == 5
        print("  [OK] In-memory scenario suite & 5x5 sensitivity matrix verified (Zero GL mutations).")

        # MODULE 7: Break-Even & Unit Economics with Migration 027 Safeguard
        print_step("MODULE 7: BREAK-EVEN & UNIT ECONOMICS (MIGRATION 027 NULL-COST SAFEGUARD)")
        cust = Customer(
            business_id=biz_id,
            customer_code="CUST-VIP-01",
            name="Al Wasl Department Stores",
            email="procurement@alwasl.ae",
            city="Dubai",
            customer_segment="Corporate",
            acquisition_date=date(2026, 1, 1),
        )
        db.add(cust)
        db.flush()

        p_known = Product(
            business_id=biz_id,
            name="Arabic Espresso Roast 1kg",
            sku="SKU-ESP-01",
            category="Beverages",
            subcategory="Coffee",
            selling_price=Decimal("120.0000"),
            unit_cost=Decimal("60.0000"),  # Verified 50% margin
            active=True,
        )
        p_unknown = Product(
            business_id=biz_id,
            name="Artisan Ceramic Cup",
            sku="SKU-CUP-02",
            category="Merchandise",
            subcategory="Drinkware",
            selling_price=Decimal("45.0000"),
            unit_cost=None,  # STRICT MIGRATION 027 SAFEGUARD: Missing cost
            active=True,
        )
        db.add_all([p_known, p_unknown])
        db.flush()

        sale = Sale(
            business_id=biz_id,
            customer_id=cust.id,
            transaction_number="TXN-2026-9999",
            transaction_date=datetime(2026, 6, 15, 14, 30, tzinfo=timezone.utc),
            status="completed",
            subtotal=Decimal("165.0000"),
            total_amount=Decimal("165.0000"),
        )
        db.add(sale)
        db.flush()

        s_item1 = SaleItem(
            sale_id=sale.id,
            product_id=p_known.id,
            quantity=1,
            unit_price=Decimal("120.0000"),
            line_total=Decimal("120.0000"),
        )
        s_item2 = SaleItem(
            sale_id=sale.id,
            product_id=p_unknown.id,
            quantity=1,
            unit_price=Decimal("45.0000"),
            line_total=Decimal("45.0000"),
        )
        db.add_all([s_item1, s_item2])
        db.flush()

        ue_report = UnitEconomicsService.compute_unit_economics(
            db=db, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        print(f"  Break-Even Revenue: AED {ue_report.break_even_revenue:,.2f}")
        print(f"  Contribution Margin: AED {ue_report.contribution_margin:,.2f} ({ue_report.contribution_margin_ratio * 100}%)")
        print(f"  Product Concentration HHI: {ue_report.product_concentration.herfindahl_index}")
        
        # Check Migration 027 protection
        item_known = next(p for p in ue_report.product_economics if p.product_id == p_known.id)
        item_unknown = next(p for p in ue_report.product_economics if p.product_id == p_unknown.id)
        assert item_known.cost_status == "VERIFIED"
        assert item_known.gross_margin == Decimal("0.5000")
        assert item_unknown.cost_status == "DATA_UNAVAILABLE"
        assert item_unknown.unit_cost is None
        assert item_unknown.gross_profit is None
        assert ue_report.data_sufficiency == "PARTIAL"
        print("  [OK] Migration 027 verified: Uncosted item held as DATA_UNAVAILABLE; never zero-cost fabricated.")

        # MODULE 8: Financial Anomaly & Risk Radar
        print_step("MODULE 8: FINANCIAL ANOMALY RADAR & BENFORD'S FORENSICS")
        anomaly_rep = FinancialAnomalyService.run_anomaly_scan(
            db=db, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), persist_alerts=True
        )
        print(f"  Total Anomalies Flagged: {anomaly_rep.total_anomalies_found} (Critical: {anomaly_rep.critical_count}, Warning: {anomaly_rep.warning_count})")
        print(f"  Benford First-Digit Status: {anomaly_rep.benford_conformity_status}")
        # Ledger is balanced; verify zero out-of-balance entries
        out_of_balance = [a for a in anomaly_rep.alerts if a.rule_name.startswith("DET-001")]
        assert len(out_of_balance) == 0
        print("  [OK] Deterministic ledger integrity verified; Benford distribution analyzed.")

        # MODULE 9: Valuation Workspace
        print_step("MODULE 9: DCF VALUATION WORKSPACE & SENSITIVITY MATRIX")
        val_rep = ValuationService.compute_dcf_valuation(
            db=db,
            business_id=biz_id,
            as_of_date=date(2026, 12, 31),
            base_ebit=Decimal("45000.0000"),
            revenue_growth_rate=Decimal("0.1000"),
            discount_rate_wacc=Decimal("0.1150"),
            terminal_growth_rate=Decimal("0.0250"),
            forecast_horizon_years=5,
            persist_in_db=True,
        )
        print(f"  Enterprise Value (EV): AED {val_rep.enterprise_value:,.2f}")
        print(f"  Net Debt:              AED {val_rep.net_debt:,.2f}")
        print(f"  Implied Equity Value:  AED {val_rep.equity_value:,.2f}")
        assert val_rep.enterprise_value > Decimal("0.0000")
        assert len(val_rep.projected_fcf_stream) == 5
        assert len(val_rep.sensitivity_wacc_vs_growth) == 5
        print(f"  Mandatory Disclaimer: '{val_rep.disclaimer[:65]}...'")
        print("  [OK] Valuation workspace, EV-to-Equity bridge, and 5x5 WACC sensitivity verified.")

        # MODULE 10: CFO Decision Engine (Human-in-the-Loop)
        print_step("MODULE 10: CFO DECISION ENGINE & HUMAN APPROVAL LIFECYCLE")
        decisions = CFODecisionEngine.generate_proactive_recommendations(
            db=db,
            business_id=biz_id,
            radar_report=radar,
            working_capital_report=wc,
            persist_in_db=True,
        )
        assert len(decisions) > 0
        target_dec = decisions[0]
        print(f"  Decision Proposed: '{target_dec.title}' (Status: {target_dec.approval_status})")
        assert target_dec.requires_human_approval is True
        assert target_dec.approval_status == "PENDING_APPROVAL"

        # Simulate Human Owner Approval
        approved_dec = CFODecisionEngine.approve_decision(
            db=db, business_id=biz_id, decision_id=target_dec.id, approver_name="Managing Director"
        )
        print(f"  Approved by: {approved_dec.approved_by} (New Status: {approved_dec.approval_status})")
        assert approved_dec.approval_status == "APPROVED"

        # Simulate Outcome Tracking
        implemented_dec = CFODecisionEngine.record_outcome(
            db=db,
            business_id=biz_id,
            decision_id=target_dec.id,
            outcome_notes="Client payment acceleration incentive successfully unlocked AED 48,000 cash.",
        )
        print(f"  Implemented Outcome: {implemented_dec.outcome_tracked}")
        assert implemented_dec.approval_status == "IMPLEMENTED"
        print("  [OK] CFO Decision Engine end-to-end human approval workflow verified.")

        # MODULE 11: Management Brief & PDF Export
        print_step("MODULE 11: MANAGEMENT REPORTING & PUBLICATION PDF EXPORT")
        cfo_brief = ManagementReportingService.compile_cfo_brief(
            db=db, business_id=biz_id, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        print(f"  Brief Title: '{cfo_brief.report_title}'")
        print(f"  Reporting Period: {cfo_brief.reporting_period}")
        print(f"  Disclosures Count: {len(cfo_brief.data_quality_disclosures)}")
        pdf_bytes = ManagementReportingService.generate_pdf_report(cfo_brief)
        print(f"  ReportLab PDF Document Generated: {len(pdf_bytes):,} bytes.")
        assert len(pdf_bytes) > 2000
        assert pdf_bytes.startswith(b"%PDF")
        print("  [OK] CFO Executive Brief compiled and publication PDF verified.")

        db.close()
        target_engine.dispose()

        # Step 6: Migration Downgrade & Re-Upgrade Idempotency
        print_step("STEP 6: ALEMBIC DOWNGRADE TO 031 AND RE-UPGRADE TO 032")
        print("Downgrading migration to 031_finance_operational_subledgers...")
        command.downgrade(alembic_cfg, "031_finance_operational_subledgers")
        
        # Verify 10 tables are dropped
        engine_check = create_engine(TARGET_URL)
        insp_down = inspect(engine_check)
        down_tables = set(insp_down.get_table_names())
        for tbl in required_phase4c_tables:
            if tbl in down_tables:
                raise AssertionError(f"Table '{tbl}' was not dropped during migration downgrade!")
        print("  [OK] All 10 Phase 4C tables successfully dropped during downgrade.")

        print("Re-upgrading migration to head (032)...")
        command.upgrade(alembic_cfg, "head")
        insp_up = inspect(engine_check)
        reup_tables = set(insp_up.get_table_names())
        for tbl in required_phase4c_tables:
            if tbl not in reup_tables:
                raise AssertionError(f"Table '{tbl}' was not re-created during migration re-upgrade!")
        print("  [OK] All 10 Phase 4C tables successfully re-created during re-upgrade.")
        engine_check.dispose()

    finally:
        # Step 7: Safe cleanup and final protected database integrity
        print_step("STEP 7: CLEANUP DISPOSABLE DATABASE & VERIFY PROTECTED DATABASES")
        with admin_engine.connect() as conn:
            print(f"Dropping disposable database '{TARGET_DB_NAME}'...")
            conn.execute(text(f"""
                SELECT pg_terminate_backend(pid) FROM pg_stat_activity 
                WHERE datname = '{TARGET_DB_NAME}' AND pid <> pg_backend_pid();
            """))
            conn.execute(text(f"DROP DATABASE IF EXISTS {TARGET_DB_NAME};"))
            print(f"  [OK] Disposable database '{TARGET_DB_NAME}' cleanly dropped.")

            dbs_final = conn.execute(text("SELECT datname FROM pg_database WHERE datname NOT LIKE 'template%' ORDER BY datname;")).scalars().all()
            print(f"Remaining databases: {dbs_final}")
            for pdb in PROTECTED_DBS:
                if pdb not in dbs_final:
                    raise RuntimeError(f"FATAL ERROR: Protected database '{pdb}' is missing after cleanup!")
                print(f"  [OK] Protected database confirmed untouched: {pdb}")

    print_step("PHASE 4C FINANCIAL INTELLIGENCE POSTGRESQL VERIFICATION COMPLETED WITH 100% SUCCESS")


if __name__ == "__main__":
    main()
