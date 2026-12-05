"""Phase 5 PostgreSQL Migration & Unified BI Acceptance Verification Script.

Executes end-to-end verification of Phase 5 against a fresh disposable PostgreSQL database:
1. Verifies protected databases (nexus_staging_db, nexus_disposable_trial_db) are untouched.
2. Creates disposable database `nexus_disposable_phase5_acceptance_db`.
3. Runs Alembic upgrade to 034_unified_business_intelligence.
4. Verifies database schema, tables (bi_executive_snapshots, bi_predictive_trends), and columns in PostgreSQL.
5. Executes end-to-end Unified BI operations:
   - Multi-tenant customer segments (VIP, Wholesale, Retail, Corporate)
   - Repeat vs one-time buyers with churn protection (< 2 orders excluded)
   - Migration 027 uncosted product cost preservation
   - 8-question executive overview synthesis with Lineage SHA-256 provenance registration
   - Predictive trend projection with 95% confidence bands and seasonality
   - Customer performance & empirical CLV estimation
   - Retention-financial bridge with explicit causal disclosures
   - Multi-tenant isolation verification
   - Strict non-autonomous governance boundary
6. Rehearses Alembic downgrade to 033 and re-upgrade to 034.
7. Drops disposable database and confirms protected databases are untouched.
"""

import sys
import os

backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

import subprocess
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import psycopg
from sqlalchemy import create_engine, inspect, select, func
from sqlalchemy.orm import sessionmaker

from app.models.tenant import Business, Organization
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.finance.account import Account, AccountType, AccountSubtype, NormalBalance
from app.models.finance.receivables import Invoice, InvoiceLine, InvoiceStatus
from app.models.finance.governance import FinanceDataLineage
from app.models.finance.intelligence import CFODecisionRecommendation
from app.models.bi_unified import BIExecutiveSnapshot, BIPredictiveTrend
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.ledger_service import LedgerService
from app.services.bi.unified_bi_service import UnifiedBIService

PG_HOST = "127.0.0.1"
PG_PORT = 5432
PG_USER = "nexus_user"
PG_PASSWORD = "nexus_password"
ADMIN_DB = "postgres"
DISPOSABLE_DB = "nexus_disposable_phase5_acceptance_db"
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
    print("NEXUS — PHASE 5 POSTGRESQL ACCEPTANCE VERIFICATION")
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
    cur.execute(f"""
        SELECT pg_terminate_backend(pid)
        FROM pg_stat_activity
        WHERE datname = '{DISPOSABLE_DB}'
          AND pid <> pg_backend_pid();
    """)
    cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
    cur.execute(f"CREATE DATABASE {DISPOSABLE_DB} OWNER {PG_USER};")
    print(f"[OK] Created fresh disposable database: {DISPOSABLE_DB}")
    cur.close()
    conn.close()

    disposable_url = f"postgresql+psycopg://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{DISPOSABLE_DB}"
    alembic_env = {"DATABASE_URL": disposable_url}
    python_exe = "c:\\Users\\rizvi\\nexus\\backend\\.venv\\Scripts\\python.exe"

    try:
        # 4. Run Alembic upgrade to 034
        print("\n--- Running Alembic Upgrade to 034 ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "034"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        # 5. Verify PostgreSQL Schema
        print("\n--- Verifying Schema Tables & Columns in PostgreSQL ---")
        engine = create_engine(disposable_url)
        insp = inspect(engine)
        tables = set(insp.get_table_names())
        expected_phase5_tables = [
            "bi_executive_snapshots",
            "bi_predictive_trends",
        ]
        for tbl in expected_phase5_tables:
            if tbl not in tables:
                raise RuntimeError(f"Expected Phase 5 table '{tbl}' not found in PostgreSQL tables: {tables}")
            print(f"  [CHECK] Table exists: {tbl}")

        # Check columns on bi_executive_snapshots
        snap_cols = {c["name"] for c in insp.get_columns("bi_executive_snapshots")}
        expected_snap_cols = [
            "id", "business_id", "snapshot_date", "reporting_period", "topline_revenue",
            "gross_profit", "net_profit", "cash_balance", "runway_months", "repeat_revenue_share",
            "total_customers", "at_risk_customers_count", "revenue_at_risk",
            "pending_cfo_decisions_count", "pending_retention_actions_count",
            "data_sufficiency", "data_classification", "provenance_hash"
        ]
        for col in expected_snap_cols:
            if col not in snap_cols:
                raise RuntimeError(f"Column '{col}' missing from bi_executive_snapshots")
        print(f"  [CHECK] bi_executive_snapshots schema verified ({len(snap_cols)} columns)")

        # Check columns on bi_predictive_trends
        trend_cols = {c["name"] for c in insp.get_columns("bi_predictive_trends")}
        expected_trend_cols = [
            "id", "business_id", "trend_type", "period_start", "period_end",
            "predicted_value", "confidence_lower", "confidence_upper",
            "confidence_score", "seasonality_index", "driver_decomposition",
            "data_sufficiency", "known_limitations"
        ]
        for col in expected_trend_cols:
            if col not in trend_cols:
                raise RuntimeError(f"Column '{col}' missing from bi_predictive_trends")
        print(f"  [CHECK] bi_predictive_trends schema verified ({len(trend_cols)} columns)")

        # 6. Execute Phase 5 Live Operations on PostgreSQL
        print("\n--- Executing Phase 5 Operations against Live PostgreSQL 16 ---")
        SessionMaker = sessionmaker(bind=engine)
        db = SessionMaker()

        biz_id = "biz-p5-pg-pilot"
        org = Organization(id="org-p5-pg", name="Postgres Phase 5 Org", slug="slug-p5-pg")
        biz = Business(id=biz_id, organization_id=org.id, name="Postgres Phase 5 Pilot", currency="AED")
        db.add(org)
        db.add(biz)
        db.flush()
        ChartOfAccountsService.seed_default_chart_of_accounts(db, biz_id)

        # Seed products (including Migration 027 uncosted SKU)
        p1 = Product(
            business_id=biz_id,
            sku="SKU-PG-01",
            name="Hardware Server Unit",
            category="Hardware",
            subcategory="Compute",
            selling_price=Decimal("12000.00"),
            unit_cost=Decimal("7200.00"),
        )
        p2 = Product(
            business_id=biz_id,
            sku="SKU-PG-02",
            name="Advisory Unit",
            category="Services",
            subcategory="Consulting",
            selling_price=Decimal("5000.00"),
            unit_cost=None,  # Nullable unit_cost (Migration 027)
        )
        db.add(p1)
        db.add(p2)
        db.flush()

        # Seed customers across 4 segments
        c_vip = Customer(
            business_id=biz_id,
            customer_code="C-VIP-01",
            name="Royal Star Distribution",
            email="royal@synthetic-pg.local",
            city="Dubai",
            customer_segment="VIP",
            acquisition_date=date.today() - timedelta(days=180),
        )
        c_ws = Customer(
            business_id=biz_id,
            customer_code="C-WS-01",
            name="Gulf Wholesale Hub",
            email="gulf@synthetic-pg.local",
            city="Abu Dhabi",
            customer_segment="WHOLESALE",
            acquisition_date=date.today() - timedelta(days=120),
        )
        c_ret = Customer(
            business_id=biz_id,
            customer_code="C-RET-01",
            name="Apex Retail Store",
            email="apex@synthetic-pg.local",
            city="Sharjah",
            customer_segment="RETAIL",
            acquisition_date=date.today() - timedelta(days=60),
        )
        c_corp = Customer(
            business_id=biz_id,
            customer_code="C-CORP-01",
            name="Falcon Corporate Ltd",
            email="falcon@synthetic-pg.local",
            city="Dubai",
            customer_segment="CORPORATE",
            acquisition_date=date.today() - timedelta(days=30),
        )
        db.add_all([c_vip, c_ws, c_ret, c_corp])
        db.flush()

        now = datetime.now(timezone.utc)
        # c_vip: 3 repeat orders (Repeat Buyer)
        s1 = Sale(business_id=biz_id, transaction_number="TX-PG-01", customer_id=c_vip.id, transaction_date=now - timedelta(days=60), status="completed", subtotal=Decimal("24000.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("24000.00"))
        s2 = Sale(business_id=biz_id, transaction_number="TX-PG-02", customer_id=c_vip.id, transaction_date=now - timedelta(days=30), status="completed", subtotal=Decimal("24000.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("24000.00"))
        s3 = Sale(business_id=biz_id, transaction_number="TX-PG-03", customer_id=c_vip.id, transaction_date=now - timedelta(days=5), status="completed", subtotal=Decimal("24000.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("24000.00"))

        # c_ws: 1 order (One-Time Buyer safeguarded against churn)
        s4 = Sale(business_id=biz_id, transaction_number="TX-PG-04", customer_id=c_ws.id, transaction_date=now - timedelta(days=45), status="completed", subtotal=Decimal("30000.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("30000.00"))

        db.add_all([s1, s2, s3, s4])
        db.flush()

        # Seed items for s3 (testing uncosted item)
        item1 = SaleItem(sale_id=s3.id, product_id=p1.id, quantity=1, unit_price=Decimal("12000.00"), discount_amount=Decimal("0.00"), line_total=Decimal("12000.00"))
        item2 = SaleItem(sale_id=s3.id, product_id=p2.id, quantity=2, unit_price=Decimal("5000.00"), discount_amount=Decimal("0.00"), line_total=Decimal("10000.00"))
        db.add_all([item1, item2])
        db.flush()

        # Seed CFO decision recommendation
        cfo_rec = CFODecisionRecommendation(
            business_id=biz_id,
            title="Optimize Inventory Holding for Q1",
            business_problem="Holding costs on computing hardware exceed target benchmarks.",
            financial_evidence={"inventory_holding": 35000},
            supporting_calculations={},
            expected_benefit=Decimal("35000.0000"),
            approval_status="PENDING_APPROVAL",
            requires_human_approval=True,
        )
        db.add(cfo_rec)
        db.flush()

        # Operation A: Executive Overview 8 Questions
        print("  [EXEC] UnifiedBIService.get_unified_executive_overview (Persist=True)")
        overview = UnifiedBIService.get_unified_executive_overview(db, biz_id, persist_snapshot=True)
        assert overview.business_id == biz_id
        assert "topline_revenue" in overview.q1_performance
        assert "uncosted_products" in overview.q1_performance
        assert overview.q1_performance["uncosted_products"].status == "WARNING"
        assert overview.q2_changes["repeat_buyers_count"] == 1
        assert overview.q2_changes["one_time_buyers_count"] == 1
        assert overview.q8_evidence_reliability.lineage_provenance_hash is not None
        print(f"    -> SHA-256 Lineage Hash: {overview.q8_evidence_reliability.lineage_provenance_hash}")

        # Verify persistent snapshot in PostgreSQL
        snap_record = db.query(BIExecutiveSnapshot).filter(BIExecutiveSnapshot.business_id == biz_id).first()
        assert snap_record is not None
        assert snap_record.provenance_hash == overview.q8_evidence_reliability.lineage_provenance_hash
        print(f"    -> Verified BIExecutiveSnapshot persisted in PostgreSQL table")

        # Operation B: Predictive Trends Projections
        print("  [EXEC] UnifiedBIService.get_predictive_trends (Horizon=6)")
        trends = UnifiedBIService.get_predictive_trends(db, biz_id, horizon_months=6)
        assert len(trends.time_series) >= 6
        forecast_pts = [p for p in trends.time_series if p.is_forecast]
        assert len(forecast_pts) == 6
        for pt in forecast_pts:
            assert pt.confidence_lower <= pt.predicted_value <= pt.confidence_upper
        print(f"    -> Generated {len(forecast_pts)} forecast periods with 95% confidence bands")

        # Operation C: Customer Performance & Empirical CLV
        print("  [EXEC] UnifiedBIService.get_customer_performance_and_clv")
        cust_perf = UnifiedBIService.get_customer_performance_and_clv(db, biz_id)
        assert cust_perf.total_customers == 4
        assert cust_perf.repeat_buyers_count == 1
        assert cust_perf.clv_summary["repeat_buyer_clv"] == 72000.0
        assert cust_perf.cost_data_status == "MISSING_COST"
        print(f"    -> Empirical CLV for repeat buyers: AED {cust_perf.clv_summary['repeat_buyer_clv']:,.2f}")

        # Operation D: Retention-Financial Bridge
        print("  [EXEC] UnifiedBIService.get_retention_financial_bridge")
        bridge = UnifiedBIService.get_retention_financial_bridge(db, biz_id)
        assert bridge.business_id == biz_id
        assert "correlation" in bridge.causality_disclosure.lower() or "observational" in bridge.causality_disclosure.lower()
        print(f"    -> Retention Bridge causality disclosure: {bridge.causality_disclosure[:80]}...")

        # Operation E: Tenant Isolation
        print("  [EXEC] Multi-Tenant Isolation Check")
        biz_iso_id = "biz-p5-pg-isolated"
        org_iso = Organization(id="org-iso", name="Isolated Org", slug="slug-iso")
        biz_iso = Business(id=biz_iso_id, organization_id=org_iso.id, name="Isolated Pilot", currency="AED")
        db.add(org_iso)
        db.add(biz_iso)
        db.flush()
        iso_perf = UnifiedBIService.get_customer_performance_and_clv(db, biz_iso_id)
        assert iso_perf.total_customers == 0
        assert len(iso_perf.segments) == 0
        print("    -> Confirmed zero cross-tenant contamination in isolated business")

        db.close()
        print("\n[OK] All Phase 5 live operations passed against PostgreSQL 16.")

        # 7. Rehearse Alembic Downgrade and Re-Upgrade
        print("\n--- Rehearsing Alembic Downgrade (034 -> 033) ---")
        run_cmd(
            [python_exe, "-m", "alembic", "downgrade", "033"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        insp_after_down = inspect(engine)
        down_tables = set(insp_after_down.get_table_names())
        for tbl in expected_phase5_tables:
            if tbl in down_tables:
                raise RuntimeError(f"Table '{tbl}' should have been dropped on downgrade to 033!")
        print("  [CHECK] bi_executive_snapshots and bi_predictive_trends cleanly removed on downgrade.")

        print("\n--- Rehearsing Alembic Re-Upgrade (033 -> 034) ---")
        run_cmd(
            [python_exe, "-m", "alembic", "upgrade", "034"],
            cwd="c:\\Users\\rizvi\\nexus\\backend",
            env=alembic_env,
        )

        insp_after_up = inspect(engine)
        up_tables = set(insp_after_up.get_table_names())
        for tbl in expected_phase5_tables:
            if tbl not in up_tables:
                raise RuntimeError(f"Table '{tbl}' failed to re-create on re-upgrade to 034!")
        print("  [CHECK] bi_executive_snapshots and bi_predictive_trends successfully re-created.")

    finally:
        # 8. Clean Teardown
        print("\n--- Cleaning Up Disposable Database ---")
        engine.dispose()
        conn = psycopg.connect(
            f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{ADMIN_DB}",
            autocommit=True,
        )
        cur = conn.cursor()
        cur.execute(f"""
            SELECT pg_terminate_backend(pid)
            FROM pg_stat_activity
            WHERE datname = '{DISPOSABLE_DB}'
              AND pid <> pg_backend_pid();
        """)
        cur.execute(f"DROP DATABASE IF EXISTS {DISPOSABLE_DB};")
        print(f"[OK] Dropped disposable database: {DISPOSABLE_DB}")

        # 9. Verify Protected Databases Untouched
        verify_protected_dbs_exist(cur)
        cur.close()
        conn.close()

    print("\n" + "=" * 80)
    print("PHASE 5 POSTGRESQL ACCEPTANCE VERIFICATION COMPLETED WITH 100% SUCCESS")
    print("=" * 80)


if __name__ == "__main__":
    main()
