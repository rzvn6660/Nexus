"""WP-50S Platform-Wide Inventory Cost Integrity Closure & WP-50R Gap Closure Tests.

Verifies:
1. Consistent 4-state cost semantics (KNOWN_COST, UNKNOWN_COST, EXPLICIT_ZERO_COST,
   NOT_APPLICABLE) + historical ambiguous `Uncataloged Product` 0.00 -> UNKNOWN_COST
   across every remaining analytics, BI, quality-gate, onboarding, semantic, and
   CSV-export path.
2. Zero quantity, negative adjustment, partial cost availability, and mixed-cost
   inventory never fabricate zero costs or hide incomplete-valuation warnings.
3. WP-50R gap closures: EMPLOYEE_CHANGE source extraction + tenant isolation,
   direct /approvals negative write-backs for EMPLOYEE_CHANGE, PROJECT_ACTIVATION,
   and PROJECT_BUDGET, and zero JournalEntry GL postings.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from app.analytics.analyst.models import ExecutionContext
from app.analytics.analyst.skills.commercial import ProductProfitabilitySkill
from app.analytics.continuous.dimensional import DimensionalDecomposer
from app.analytics.continuous.engine import ContinuousDetectionEngine
from app.analytics.core.context import AnalysisContext
from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost
from app.analytics.metrics.financial import FinancialMetricsCalculator
from app.api.v1.endpoints import (
    approvals,
    bi,
    hr,
    inventory_ops,
    projects,
)
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.journal import JournalEntry
from app.models.hr import EmploymentContract
from app.models.inventory import Inventory
from app.models.inventory_ops import InventoryValuationLayer
from app.models.product import Product
from app.models.projects import Project, ProjectBudgetRevision
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.approval_module_bridge import extract_source_record
from app.services.auth_service import AuthService
from app.services.bi.cross_module_bi_service import CrossModuleBIService
from app.services.bi.unified_bi_service import UnifiedBIService
from app.services.finance.quality_gate_service import QualityGateService
from app.services.finance.unit_economics_service import UnitEconomicsService
from app.services.merchant_onboarding_service import MerchantOnboardingService
from app.services.tenant_semantic_service import TenantSemanticService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(approvals.router, prefix="/api/v1/approvals")
    app.include_router(bi.router, prefix="/api/v1/bi")
    app.include_router(hr.router, prefix="/api/v1/hr")
    app.include_router(inventory_ops.router, prefix="/api/v1/inventory")
    app.include_router(projects.router, prefix="/api/v1/projects")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_50s_a", name="WP50S Alpha", slug="wp50s-alpha", status="active")
    org_b = Organization(id="org_50s_b", name="WP50S Beta", slug="wp50s-beta", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_50s_a", organization_id=org_a.id, name="Alpha50S", currency="AED", status="active")
    biz_b = Business(id="biz_50s_b", organization_id=org_b.id, name="Beta50S", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hashed", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    u_owner, h_owner = mk_user("u50s_owner", "owner@wp50s.test", org_a.id, "owner")
    u_maker, h_maker = mk_user("u50s_maker", "maker@wp50s.test", org_a.id, "admin")
    u_other, h_other = mk_user("u50s_other", "other@wp50s.test", org_b.id, "owner")
    db.commit()
    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "u_owner": u_owner,
        "u_maker": u_maker,
        "u_other": u_other,
        "h_owner": h_owner,
        "h_maker": h_maker,
        "h_other": h_other,
    }


def _publish_wf(
    client: TestClient, biz_id: str, headers: dict[str, str], *, code: str, module: str, entity_type: str
) -> None:
    r = client.post(
        f"/api/v1/approvals/{biz_id}/workflows",
        json={
            "code": code,
            "name": f"WF {code}",
            "module": module,
            "entity_type": entity_type,
            "transaction_type": "DEFAULT",
            "version": {
                "sod_policy": "STRICT_DUAL_CONTROL",
                "allow_return_for_correction": True,
                "allow_cancellation": True,
                "stages": [
                    {
                        "stage_order": 1,
                        "stage_key": "FIN",
                        "name": "Owner Review",
                        "mode": "SEQUENTIAL",
                        "required_approvals": 1,
                        "approver_roles": ["owner", "admin"],
                        "require_comment_on_reject": True,
                    }
                ],
            },
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    wf = r.json()
    pub = client.post(
        f"/api/v1/approvals/{biz_id}/workflows/{wf['id']}/versions/{wf['versions'][0]['id']}/publish",
        headers=headers,
    )
    assert pub.status_code == 200, pub.text


def test_50s_platform_wide_cost_integrity_all_consumers(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    """Every remaining consumer must honor 4-state semantics and classify
    legacy `Uncataloged Product*` 0.00 rows as UNKNOWN_COST without fabrication.
    """
    biz = Business(id="biz_50s_mix", organization_id=env["org_a"], name="Mix50S", currency="AED", status="active")
    db.add(biz)
    db.flush()
    b = biz.id

    p_known = Product(business_id=b, sku="S-KNOWN", name="Server", category="HW", subcategory="A", unit_cost=Decimal("40.00"), selling_price=Decimal("100.00"), active=True)
    p_zero = Product(business_id=b, sku="S-ZERO", name="Free Sample Promo", category="HW", subcategory="B", unit_cost=Decimal("0.00"), selling_price=Decimal("50.00"), active=True)
    p_null = Product(business_id=b, sku="S-NULL", name="Missing Cost SKU", category="MISC", subcategory="A", unit_cost=None, selling_price=Decimal("80.00"), active=True)
    p_hist = Product(business_id=b, sku="S-HIST", name="Uncataloged Product LEG-1", category="MISC", subcategory="A", unit_cost=Decimal("0.00"), selling_price=Decimal("60.00"), active=True)
    p_na = Product(business_id=b, sku="S-NA", name="Advisory Service", category="SVC", subcategory="A", unit_cost=None, cost_applicability="NOT_APPLICABLE", selling_price=Decimal("120.00"), active=True)
    p_zero_qty = Product(business_id=b, sku="S-ZQTY", name="Zero Qty Widget", category="HW", subcategory="C", unit_cost=Decimal("15.00"), selling_price=Decimal("30.00"), active=True)
    db.add_all([p_known, p_zero, p_null, p_hist, p_na, p_zero_qty])
    db.flush()

    db.add_all([
        Inventory(business_id=b, product_id=p_known.id, warehouse_location="Main", stock_quantity=Decimal("10"), reorder_threshold=Decimal("1")),
        Inventory(business_id=b, product_id=p_zero.id, warehouse_location="Main", stock_quantity=Decimal("5"), reorder_threshold=Decimal("1")),
        Inventory(business_id=b, product_id=p_null.id, warehouse_location="Main", stock_quantity=Decimal("3"), reorder_threshold=Decimal("1")),
        Inventory(business_id=b, product_id=p_hist.id, warehouse_location="Main", stock_quantity=Decimal("2"), reorder_threshold=Decimal("1")),
        Inventory(business_id=b, product_id=p_na.id, warehouse_location="Main", stock_quantity=Decimal("1"), reorder_threshold=Decimal("0")),
        Inventory(business_id=b, product_id=p_zero_qty.id, warehouse_location="Main", stock_quantity=Decimal("0"), reorder_threshold=Decimal("1")),
    ])

    cust = Customer(business_id=b, customer_code="C-50S", name="Buyer S", email="s@50s.test", city="Dubai", customer_segment="Enterprise", acquisition_date=date(2026, 11, 1))
    db.add(cust)
    db.flush()

    # Baseline period (Nov 2026) and current period (Dec 2026) include legacy `Uncataloged Product` 0.00!
    s_nov = Sale(business_id=b, customer_id=cust.id, transaction_number="S-50S-NOV", transaction_date=datetime(2026, 11, 10, tzinfo=UTC), subtotal=Decimal("160.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("160.00"), status="completed")
    s_dec = Sale(business_id=b, customer_id=cust.id, transaction_number="S-50S-DEC", transaction_date=datetime(2026, 12, 10, tzinfo=UTC), subtotal=Decimal("410.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("410.00"), status="completed")
    db.add_all([s_nov, s_dec])
    db.flush()
    db.add_all([
        SaleItem(sale_id=s_nov.id, product_id=p_known.id, quantity=1, unit_price=Decimal("100.00"), discount_amount=Decimal("0.00"), line_total=Decimal("100.00")),
        SaleItem(sale_id=s_nov.id, product_id=p_hist.id, quantity=1, unit_price=Decimal("60.00"), discount_amount=Decimal("0.00"), line_total=Decimal("60.00")),
        SaleItem(sale_id=s_dec.id, product_id=p_known.id, quantity=1, unit_price=Decimal("100.00"), discount_amount=Decimal("0.00"), line_total=Decimal("100.00")),
        SaleItem(sale_id=s_dec.id, product_id=p_zero.id, quantity=1, unit_price=Decimal("50.00"), discount_amount=Decimal("0.00"), line_total=Decimal("50.00")),
        SaleItem(sale_id=s_dec.id, product_id=p_null.id, quantity=1, unit_price=Decimal("80.00"), discount_amount=Decimal("0.00"), line_total=Decimal("80.00")),
        SaleItem(sale_id=s_dec.id, product_id=p_hist.id, quantity=1, unit_price=Decimal("60.00"), discount_amount=Decimal("0.00"), line_total=Decimal("60.00")),
        SaleItem(sale_id=s_dec.id, product_id=p_na.id, quantity=1, unit_price=Decimal("120.00"), discount_amount=Decimal("0.00"), line_total=Decimal("120.00")),
    ])

    # Valuation layer with legacy ambiguous 0.00 cost on `Uncataloged Product`
    wh = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WHS", "name": "Main S"}, headers=env["h_owner"]).json()
    loc = client.post(f"/api/v1/inventory/{b}/warehouses/{wh['id']}/locations", json={"code": "LS", "name": "Bin S"}, headers=env["h_owner"]).json()
    db.add(
        InventoryValuationLayer(
            organization_id=env["org_a"],
            business_id=b,
            warehouse_id=wh["id"],
            location_id=loc["id"],
            product_id=p_hist.id,
            source_type="OPENING_STOCK",
            source_id="hist-leg-1",
            currency="AED",
            qty_received=Decimal("2.0000"),
            qty_remaining=Decimal("2.0000"),
            unit_cost=Decimal("0.0000"),
            valuation_date=date(2026, 12, 1),
        )
    )
    db.commit()

    # 1. DimensionalDecomposer aggregate query detects UNKNOWN_COST (not 100% margin!)
    dim = DimensionalDecomposer.decompose_metric_variance(
        db=db,
        business_id=b,
        metric_key="gross_margin_pct",
        current_start=datetime(2026, 12, 1, tzinfo=UTC),
        current_end=datetime(2026, 12, 31, tzinfo=UTC),
        baseline_start=datetime(2026, 11, 1, tzinfo=UTC),
        baseline_end=datetime(2026, 11, 30, tzinfo=UTC),
        aggregate_delta=0.0,
        current_aggregate=0.0,
        baseline_aggregate=0.0,
    )
    assert dim["status"] == "UNAVAILABLE"
    assert "UNKNOWN_COST" in dim["limitations"][0]

    # 2. ContinuousDetectionEngine refuses to fabricate margin when legacy Uncataloged 0.00 is present
    val, cnt = ContinuousDetectionEngine.evaluate_metric_for_window(
        db=db,
        business_id=b,
        metric_key="gross_margin_pct",
        start_dt=datetime(2026, 11, 1, tzinfo=UTC),
        end_dt=datetime(2026, 11, 30, tzinfo=UTC),
    )
    assert (val, cnt) == (0.0, 0)

    # 3. ProductProfitabilitySkill withholds profit/margin for UNKNOWN_COST & NOT_APPLICABLE, keeps EXPLICIT_ZERO_COST
    prof_res = ProductProfitabilitySkill().execute(db, ExecutionContext(business_id=b, organization_id=env["org_a"]))
    assert prof_res.data["valuation_complete"] is False
    assert prof_res.data["unknown_cost_sku_count"] == 2
    by_name = {r["product"]: r for r in prof_res.data["top_profitable_products"]}
    assert by_name["Server"]["profit"] == 120.0  # 1 unit in Nov (60) + 1 unit in Dec (60)
    assert by_name["Free Sample Promo"]["cost_status"] == "EXPLICIT_ZERO_COST"
    assert by_name["Free Sample Promo"]["profit"] == 50.0
    assert by_name["Uncataloged Product LEG-1"]["cost_status"] == "UNKNOWN_COST"
    assert by_name["Uncataloged Product LEG-1"]["profit"] is None
    assert by_name["Missing Cost SKU"]["profit"] is None
    assert by_name["Advisory Service"]["cost_status"] == "NOT_APPLICABLE"
    assert by_name["Advisory Service"]["profit"] is None

    # 4. UnitEconomicsService catches legacy Uncataloged 0.00 -> DATA_UNAVAILABLE, preserves EXPLICIT_ZERO_COST & NOT_APPLICABLE
    ue = UnitEconomicsService.compute_unit_economics(db, b, date(2026, 12, 1), date(2026, 12, 31))
    ue_map = {p.sku: p for p in ue.product_economics}
    assert ue_map["S-KNOWN"].cost_status == "VERIFIED"
    assert ue_map["S-ZERO"].cost_status == "EXPLICIT_ZERO_COST"
    assert ue_map["S-HIST"].cost_status == "DATA_UNAVAILABLE"
    assert ue_map["S-HIST"].gross_margin is None
    assert ue_map["S-NULL"].cost_status == "DATA_UNAVAILABLE"
    assert ue_map["S-NA"].cost_status == "NOT_APPLICABLE"
    assert ue_map["S-NA"].gross_margin is None

    # 5. FinancialMetricsCalculator withholds COGS when ANY sold item in period is UNKNOWN_COST
    ctx_dec = AnalysisContext(business_id=b, date_from=datetime(2026, 12, 1, tzinfo=UTC), date_to=datetime(2026, 12, 31, tzinfo=UTC))
    fm = FinancialMetricsCalculator.compute_units_and_cogs(db, ctx_dec)
    assert fm["cogs"] is None
    assert fm["cogs_available"] is False

    # 6. CrossModuleBIService data quality check DQ-INV-01 flags legacy Uncataloged 0.00 valuation layer
    dq = CrossModuleBIService.get_data_quality_report(db, business_id=b, as_of_date=date(2026, 12, 15))
    dq_inv = next(c for c in dq["checks"] if c["id"] == "DQ-INV-01")
    assert dq_inv["count"] == 1

    # 7. MerchantOnboarding & QualityGate count both p_null and p_hist (NOT p_na or p_zero!)
    onb = MerchantOnboardingService.assess_business_readiness(db, b)
    assert onb["counts"]["uncosted_products"] == 2
    qg = QualityGateService.evaluate_quality_gate(db, b, persist=False)
    assert "2 of 6" in qg.checks_summary["MISSING_PRODUCT_COSTS"]["explanation"]

    # 8. UnifiedBIService customer performance flags UNKNOWN_COST business
    cp = UnifiedBIService.get_customer_performance_and_clv(db=db, business_id=b)
    assert cp.segments[0].cost_awareness_status == "REVENUE_BASED_ONLY_COSTS_MISSING"

    # 9. /inventory/{b}/products returns explicit cost_status & cost_applicability
    prods_api = {p["sku"]: p for p in client.get(f"/api/v1/inventory/{b}/products", headers=env["h_owner"]).json()}
    assert prods_api["S-KNOWN"]["cost_status"] == CostStatus.KNOWN_COST.value
    assert prods_api["S-ZERO"]["cost_status"] == CostStatus.EXPLICIT_ZERO_COST.value
    assert prods_api["S-NULL"]["cost_status"] == CostStatus.UNKNOWN_COST.value
    assert prods_api["S-HIST"]["cost_status"] == CostStatus.UNKNOWN_COST.value
    assert prods_api["S-NA"]["cost_status"] == CostStatus.NOT_APPLICABLE.value
    assert prods_api["S-NA"]["cost_applicability"] == "NOT_APPLICABLE"

    # 10. Business with ONLY EXPLICIT_ZERO_COST + legacy Uncataloged 0.00 tests
    biz_only_z = Business(id="biz_50s_onlyz", organization_id=env["org_a"], name="Zero50S", currency="AED", status="active")
    db.add(biz_only_z)
    db.flush()
    pz = Product(business_id=biz_only_z.id, sku="OZ-1", name="Confirmed Free Gift", category="Promo", subcategory="Free", unit_cost=Decimal("0.00"), selling_price=Decimal("25.00"), active=True)
    cz = Customer(business_id=biz_only_z.id, customer_code="C-OZ", name="Buyer OZ", email="oz@50s.test", city="Dubai", customer_segment="Retail", acquisition_date=date(2026, 12, 1))
    db.add_all([pz, cz])
    db.flush()
    sz = Sale(business_id=biz_only_z.id, customer_id=cz.id, transaction_number="S-OZ", transaction_date=datetime(2026, 12, 5, tzinfo=UTC), subtotal=Decimal("25.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("25.00"), status="completed")
    db.add(sz)
    db.flush()
    db.add(SaleItem(sale_id=sz.id, product_id=pz.id, quantity=1, unit_price=Decimal("25.00"), discount_amount=Decimal("0.00"), line_total=Decimal("25.00")))
    db.commit()

    fm_z = FinancialMetricsCalculator.compute_units_and_cogs(
        db,
        AnalysisContext(business_id=biz_only_z.id, date_from=datetime(2026, 12, 1, tzinfo=UTC), date_to=datetime(2026, 12, 31, tzinfo=UTC)),
    )
    assert fm_z["cogs"] == Decimal("0.00")
    assert fm_z["cogs_available"] is True
    sem_z = TenantSemanticService.generate_business_understanding(
        business_id=biz_only_z.id, organization_id=env["org_a"], db=db
    )
    assert [m for m in sem_z.metrics_json.values() if m.get("status") == "REQUIRES_COST_DATA"] == []

    # Negative adjustment & CSV export on UNKNOWN_COST legacy SKU
    rc_pos = client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh["id"], "location_id": loc["id"], "product_id": p_hist.id, "movement_type": "OPENING_STOCK", "quantity": "3.0000", "unit_cost": "0.0000", "currency": "AED", "movement_date": "2026-12-01", "reference": "50S-POS"},
        headers=env["h_maker"],
    )
    assert rc_pos.status_code == 201, rc_pos.text
    rc_neg = client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh["id"], "location_id": loc["id"], "product_id": p_hist.id, "movement_type": "DAMAGE", "quantity": "1.0000", "currency": "AED", "movement_date": "2026-12-02", "reference": "50S-NEG"},
        headers=env["h_maker"],
    )
    assert rc_neg.status_code == 201, rc_neg.text
    csv_text = client.get(f"/api/v1/inventory/{b}/movements/export", headers=env["h_owner"]).text
    assert "50S-POS" in csv_text and "50S-NEG" in csv_text
    assert ",UNKNOWN_COST," in csv_text
    assert ",EXPLICIT_ZERO_COST," not in csv_text
    assert classify_unit_cost(Decimal("0.00"), product_name="Uncataloged Product LEG-1") == CostStatus.UNKNOWN_COST


def test_50s_remaining_approval_bridge_gaps_and_employee_change(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    """Close WP-50R evidence gaps 4A & 4B:
    - EMPLOYEE_CHANGE source extraction + tenant isolation + direct /approvals reject.
    - PROJECT_ACTIVATION direct /approvals reject & cancel write-backs.
    - PROJECT_BUDGET direct /approvals reject & return write-backs.
    """
    biz = Business(id="biz_50s_apv", organization_id=env["org_a"], name="Apv50S", currency="AED", status="active")
    db.add(biz)
    db.commit()
    b = biz.id

    _publish_wf(client, b, env["h_owner"], code="WF50S_EC", module="HR", entity_type="EMPLOYEE_CHANGE")
    _publish_wf(client, b, env["h_owner"], code="WF50S_PA", module="PROJECTS", entity_type="PROJECT_ACTIVATION")
    _publish_wf(client, b, env["h_owner"], code="WF50S_PB", module="PROJECTS", entity_type="PROJECT_BUDGET")

    # 1. EMPLOYEE_CHANGE extractor + tenant isolation + direct /approvals reject -> DRAFT
    dept = client.post(f"/api/v1/hr/{b}/departments", json={"code": "HRS", "name": "HR S"}, headers=env["h_owner"]).json()
    emp = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-50S-1", "legal_name": "Emp S", "department_id": dept["id"], "hire_date": "2026-01-01"}, headers=env["h_owner"]).json()
    ec = client.post(f"/api/v1/hr/{b}/contracts", json={"employee_id": emp["id"], "contract_number": "EC-50S-1", "start_date": "2026-01-01", "base_salary": "11000.00", "currency": "AED"}, headers=env["h_maker"]).json()
    meta = extract_source_record(db, business_id=b, entity_type="EMPLOYEE_CHANGE", entity_id=ec["id"])
    assert meta["entity_ref"] == "EC-50S-1"
    assert meta["amount"] == Decimal("11000.0000")

    # Cross-tenant submit denied (403)
    assert client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "EMPLOYEE_CHANGE", "entity_id": ec["id"]}, headers=env["h_other"]).status_code == 403
    i_ec = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "EMPLOYEE_CHANGE", "entity_id": ec["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_ec['id']}/reject", json={"comment": "Salary band mismatch"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(EmploymentContract, ec["id"]).status == "DRAFT"

    # 2. PROJECT_ACTIVATION direct /approvals reject -> DRAFT and cancel -> CANCELLED
    p1 = client.post(f"/api/v1/projects/{b}", json={"project_code": "PRJ-50S-REJ", "name": "Rej Test", "budget_amount": "5000.00", "currency": "AED", "planned_start_date": "2026-12-01", "planned_end_date": "2027-03-31"}, headers=env["h_maker"]).json()
    i_pa1 = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PROJECT_ACTIVATION", "entity_id": p1["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_pa1['id']}/reject", json={"comment": "Deferred"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(Project, p1["id"]).status == "DRAFT"

    p2 = client.post(f"/api/v1/projects/{b}", json={"project_code": "PRJ-50S-CAN", "name": "Cancel Test", "budget_amount": "5000.00", "currency": "AED", "planned_start_date": "2026-12-01", "planned_end_date": "2027-03-31"}, headers=env["h_maker"]).json()
    i_pa2 = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PROJECT_ACTIVATION", "entity_id": p2["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_pa2['id']}/cancel", json={"comment": "Withdrawn scope"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(Project, p2["id"]).status == "CANCELLED"

    # 3. PROJECT_BUDGET direct /approvals reject -> REJECTED and return -> RETURNED
    br1 = client.post(f"/api/v1/projects/{b}/{p1['id']}/budget-revisions", json={"new_budget": "8000.00", "reason": "Extra QA"}, headers=env["h_maker"]).json()
    i_pb1 = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PROJECT_BUDGET", "entity_id": br1["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_pb1['id']}/reject", json={"comment": "Over cap"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(ProjectBudgetRevision, br1["id"]).status == "REJECTED"

    br2 = client.post(f"/api/v1/projects/{b}/{p1['id']}/budget-revisions", json={"new_budget": "7000.00", "reason": "Revised QA"}, headers=env["h_maker"]).json()
    i_pb2 = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PROJECT_BUDGET", "entity_id": br2["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_pb2['id']}/return", json={"comment": "Break down cost lines"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(ProjectBudgetRevision, br2["id"]).status == "RETURNED"

    # Strictly zero JournalEntry postings
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []
