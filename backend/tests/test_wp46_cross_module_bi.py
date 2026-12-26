"""WP-46 End-to-End Integration, Privacy, Anti-Double-Count & Export Tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import bi
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.crm import CrmContract, CrmCustomer, CrmOpportunity
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.finance.payables import Supplier, VendorBill
from app.models.finance.receivables import Invoice
from app.models.hr import Employee, PayrollPeriod, PayrollRun
from app.models.procurement import PurchaseRequest
from app.models.projects import Project, ProjectCostEntry
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp46_a", name="WP46 Org A", slug="wp46-a", status="active")
    org_b = Organization(id="org_wp46_b", name="WP46 Org B", slug="wp46-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_wp46_a", organization_id=org_a.id, name="Alpha Corp", currency="AED", status="active")
    biz_b = Business(id="biz_wp46_b", organization_id=org_b.id, name="Beta Corp", currency="USD", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> dict[str, str]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return {"Authorization": f"Bearer {tok}"}

    h_owner = mk_user("u46_owner", "owner@wp46.test", org_a.id, "owner")
    h_viewer = mk_user("u46_viewer", "viewer@wp46.test", org_a.id, "viewer")
    h_other = mk_user("u46_other", "other@wp46.test", org_b.id, "owner")

    # Finance AR / AP (current + equal-length prior period)
    fcust = Customer(
        business_id=biz_a.id,
        customer_code="FC-46",
        name="Acme Customer",
        email="acme@wp46.test",
        city="Dubai",
        customer_segment="Corporate",
        acquisition_date=date(2026, 1, 1),
    )
    sup = Supplier(business_id=biz_a.id, supplier_code="FS-46", supplier_name="Acme Vendor")
    db.add_all([fcust, sup])
    db.flush()

    db.add_all([
        Invoice(
            business_id=biz_a.id, customer_id=fcust.id, invoice_number="INV-WP46-001",
            invoice_date=date(2026, 5, 10), due_date=date(2026, 6, 10), status="ISSUED",
            currency="AED", subtotal=Decimal("1000.0000"), tax_amount=Decimal("50.0000"),
            total_amount=Decimal("1050.0000"), amount_paid=Decimal("200.0000"),
            balance_due=Decimal("850.0000"),
        ),
        Invoice(
            business_id=biz_a.id, customer_id=fcust.id, invoice_number="INV-WP46-PREV",
            invoice_date=date(2026, 4, 10), due_date=date(2026, 5, 10), status="PAID",
            currency="AED", subtotal=Decimal("500.0000"), tax_amount=Decimal("0.0000"),
            total_amount=Decimal("500.0000"), amount_paid=Decimal("500.0000"),
            balance_due=Decimal("0.0000"),
        ),
        VendorBill(
            business_id=biz_a.id, supplier_id=sup.id, bill_number="=SUM(1,2)",
            bill_date=date(2026, 5, 12), due_date=date(2026, 6, 12), status="APPROVED",
            currency="AED", subtotal=Decimal("300.0000"), tax_amount=Decimal("0.0000"),
            total_amount=Decimal("300.0000"), amount_paid=Decimal("0.0000"),
            balance_due=Decimal("300.0000"),
        ),
    ])

    # Cross-module lineage: CRM -> Contract -> Project -> PR & ProjectCostEntry
    cc = CrmCustomer(
        organization_id=org_a.id, business_id=biz_a.id, customer_code="CRM-46",
        legal_name="Global Client LLC", finance_customer_id=fcust.id, currency="AED",
    )
    db.add(cc)
    db.flush()
    db.add(CrmOpportunity(
        organization_id=org_a.id, business_id=biz_a.id, customer_id=cc.id,
        opportunity_code="OPP-46", title="Expansion Deal", stage="PROPOSAL",
        expected_value=Decimal("50000.0000"), probability_pct=Decimal("40.00"),
        expected_close_date=date(2026, 6, 30), currency="AED",
    ))
    con = CrmContract(
        organization_id=org_a.id, business_id=biz_a.id, customer_id=cc.id,
        contract_number="CT-46", title="Rollout Contract", counterparty_name="Global Client LLC",
        status="ACTIVE", contract_value=Decimal("100000.0000"), currency="AED",
        start_date=date(2026, 5, 1), end_date=date(2026, 12, 31),
    )
    db.add(con)
    db.flush()
    prj = Project(
        organization_id=org_a.id, business_id=biz_a.id, project_code="PRJ-46",
        name="Alpha Rollout", customer_id=cc.id, contract_id=con.id,
        planned_start_date=date(2026, 5, 1), planned_end_date=date(2026, 12, 31),
        currency="AED", budget_amount=Decimal("20000.0000"), status="ACTIVE",
    )
    db.add(prj)
    db.flush()
    db.add(PurchaseRequest(
        organization_id=org_a.id, business_id=biz_a.id, request_number="PR-46",
        department="Ops", requester_id="u46_owner", request_date=date(2026, 5, 5),
        required_by_date=date(2026, 5, 20), business_justification="Test",
        project_ref="PRJ-46", currency="AED", estimated_total=Decimal("5000.0000"), status="DRAFT",
    ))
    db.add(PurchaseRequest(
        organization_id=org_a.id, business_id=biz_a.id, request_number="PR-46-ORPHAN",
        department="Ops", requester_id="u46_owner", request_date=date(2026, 5, 6),
        required_by_date=date(2026, 5, 21), business_justification="Orphan check",
        project_ref="NO-SUCH-PRJ", currency="AED", estimated_total=Decimal("100.0000"), status="DRAFT",
    ))
    db.add(ProjectCostEntry(
        organization_id=org_a.id, business_id=biz_a.id, project_id=prj.id,
        cost_stage="ACTUAL", category="LABOR", source_type="TIMESHEET", source_id="ts-46",
        entry_date=date(2026, 5, 15), amount=Decimal("12000.0000"), currency="AED",
        description="Approved labor allocation", gl_posted=False,
    ))

    # HR & Payroll (non-GL, masked for viewer)
    emp = Employee(
        organization_id=org_a.id, business_id=biz_a.id, employee_number="EMP-46",
        legal_name="Jordan Analyst", status="ACTIVE", hire_date=date(2026, 1, 1),
    )
    pp = PayrollPeriod(
        organization_id=org_a.id, business_id=biz_a.id, period_code="2026-05",
        name="May 2026", start_date=date(2026, 5, 1), end_date=date(2026, 5, 31),
        pay_date=date(2026, 5, 31),
    )
    db.add_all([emp, pp])
    db.flush()
    db.add(PayrollRun(
        organization_id=org_a.id, business_id=biz_a.id, payroll_period_id=pp.id,
        run_number="PRUN-46", currency="AED", status="APPROVED",
        total_gross=Decimal("30000.0000"), total_deductions=Decimal("2000.0000"),
        total_net=Decimal("28000.0000"), employee_count=1, input_snapshot_hash="a" * 64,
        gl_posted=False, payment_executed=False,
    ))
    db.commit()
    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "crm_cust_id": cc.id,
        "h_owner": h_owner,
        "h_viewer": h_viewer,
        "h_other": h_other,
    }


def test_wp46_cross_module_bi_privacy_reconciliation_and_exports(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    biz_a = env["biz_a"]
    biz_b = env["biz_b"]
    ho, hv, hx = env["h_owner"], env["h_viewer"], env["h_other"]

    # 1. Governed metric catalog
    r = client.get(f"/api/v1/bi/{biz_a}/metrics", headers=ho)
    assert r.status_code == 200, r.text
    catalog = r.json()
    assert len(catalog) == 20
    assert any(m["id"] == "xm_payroll_vs_project_labor" for m in catalog)

    # 2. Executive intelligence with equal-length prior period, CRM UUID filter & UNAVAILABLE_NO_POSTED_GL
    r = client.get(
        f"/api/v1/bi/{biz_a}/executive?period_start=2026-05-01&period_end=2026-05-31&customer_id={env['crm_cust_id']}",
        headers=ho,
    )
    assert r.status_code == 200, r.text
    ex = r.json()
    assert ex["gl_status"]["status"] == "UNAVAILABLE_NO_POSTED_GL"
    assert ex["gl_status"]["recognized_revenue"] is None
    ar_kpi = next(k for k in ex["kpis"] if k["metric_id"] == "fin_ar_invoiced")
    assert Decimal(ar_kpi["value"]) == Decimal("1050.0000")
    assert Decimal(ar_kpi["previous_value"]) == Decimal("500.0000")
    assert Decimal(ar_kpi["change_amount"]) == Decimal("550.0000")
    assert ex["domains"]["hr"]["payroll_restricted"] is False

    # 3. Cross-module lineage & payroll vs labor reconciliation (non-additive)
    r = client.get(f"/api/v1/bi/{biz_a}/cross-module", headers=ho)
    assert r.status_code == 200, r.text
    xm = r.json()
    assert xm["payroll_restricted"] is False
    assert xm["items"][0]["project_code"] == "PRJ-46"
    assert xm["items"][0]["customer_name"] == "Global Client LLC"
    assert xm["items"][0]["contract_number"] == "CT-46"
    assert xm["items"][0]["linked_pr_count"] == 1
    recon = xm["payroll_labor_reconciliation"][0]
    assert Decimal(recon["hr_payroll_gross"]) == Decimal("30000.0000")
    assert Decimal(recon["project_timesheet_labor"]) == Decimal("12000.0000")
    assert Decimal(recon["unallocated_or_variance"]) == Decimal("18000.0000")
    assert recon["double_count_prevented"] is True

    # 4. Data quality diagnostics (read-only) catches GL inactive + orphan PR ref
    r = client.get(f"/api/v1/bi/{biz_a}/data-quality", headers=ho)
    assert r.status_code == 200, r.text
    dq_ids = {c["id"] for c in r.json()["checks"]}
    assert "DQ-GL-01" in dq_ids
    assert "DQ-XM-01" in dq_ids

    # 5. Saved report CRUD & duplicate protection
    r = client.post(
        f"/api/v1/bi/{biz_a}/reports/saved",
        json={"name": "Monthly Executive", "report_key": "executive_summary", "filters_json": {"currency": "AED"}, "is_shared": True},
        headers=ho,
    )
    assert r.status_code == 201, r.text
    rep_id = r.json()["id"]
    dup = client.post(
        f"/api/v1/bi/{biz_a}/reports/saved",
        json={"name": "Monthly Executive", "report_key": "executive_summary", "filters_json": {}, "is_shared": False},
        headers=ho,
    )
    assert dup.status_code == 409

    # 6. Formula-safe CSV export sanitizes '=SUM(1,2)' + writes BI_REPORT_EXPORT audit row
    r_exp = client.get(f"/api/v1/bi/{biz_a}/reports/fin_ap_billed/export", headers=ho)
    assert r_exp.status_code == 200, r_exp.text
    assert "'=SUM(1,2)" in r_exp.text
    r_p_exp = client.get(f"/api/v1/bi/{biz_a}/reports/hr_payroll/export", headers=ho)
    assert r_p_exp.status_code == 200, r_p_exp.text
    assert "PRUN-46" in r_p_exp.text
    audits = list(db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.event_category == "BI_REPORT_EXPORT")).scalars())
    assert len(audits) >= 2

    # 7. Drill-down status filter for CRM stage
    r_dd = client.get(f"/api/v1/bi/{biz_a}/drilldown/crm_pipeline_unweighted?status=PROPOSAL", headers=ho)
    assert r_dd.status_code == 200 and r_dd.json()["total"] == 1

    # 8. Viewer restrictions: payroll masked, payroll drilldown/export 403, saved report write/delete 403
    r_ex_v = client.get(f"/api/v1/bi/{biz_a}/executive?period_start=2026-05-01&period_end=2026-05-31", headers=hv)
    assert r_ex_v.status_code == 200
    assert r_ex_v.json()["domains"]["hr"]["payroll_restricted"] is True
    assert r_ex_v.json()["domains"]["hr"]["payroll_by_period"] == []
    assert client.get(f"/api/v1/bi/{biz_a}/cross-module", headers=hv).json()["payroll_restricted"] is True
    assert client.get(f"/api/v1/bi/{biz_a}/drilldown/hr_payroll_gross", headers=hv).status_code == 403
    assert client.get(f"/api/v1/bi/{biz_a}/reports/hr_payroll/export", headers=hv).status_code == 403
    assert client.get(f"/api/v1/bi/{biz_a}/reports/hr_payroll_gross/export", headers=hv).status_code == 403
    assert client.post(f"/api/v1/bi/{biz_a}/reports/saved", json={"name": "V", "report_key": "executive_summary"}, headers=hv).status_code == 403
    assert client.delete(f"/api/v1/bi/{biz_a}/reports/saved/{rep_id}", headers=hv).status_code == 403
    assert any(x["id"] == rep_id for x in client.get(f"/api/v1/bi/{biz_a}/reports/saved", headers=hv).json())

    # 9. Cross-tenant isolation
    assert client.get(f"/api/v1/bi/{biz_a}/executive", headers=hx).status_code == 403
    assert client.get(f"/api/v1/bi/{biz_b}/executive", headers=hx).status_code == 200

    # 10. Zero GL journal entries created
    assert list(db.execute(select(JournalEntry)).scalars().all()) == []

    # 11. Cleanup delete by owner
    assert client.delete(f"/api/v1/bi/{biz_a}/reports/saved/{rep_id}", headers=ho).status_code == 200
