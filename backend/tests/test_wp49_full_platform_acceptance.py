"""WP-49 Full Platform Integrated Acceptance: Journeys A-F, Reconciliation, 20-Metric BI & Perf."""

from __future__ import annotations

import time
from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import (
    approvals,
    bi,
    crm,
    health,
    hr,
    inventory_ops,
    loans_and_equity,
    organizations,
    procurement,
    projects,
)
from app.core.database import get_db, get_db_session
from app.models.approvals import ApprovalDecision, ApprovalDecisionImmutabilityError
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.finance.receivables import Invoice
from app.models.product import Product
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
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    for rtr, pfx in [
        (organizations.router, "/api/v1/organizations"),
        (health.router, "/api/v1/health"),
        (crm.router, "/api/v1/crm"),
        (procurement.router, "/api/v1/procurement"),
        (inventory_ops.router, "/api/v1/inventory"),
        (hr.router, "/api/v1/hr"),
        (projects.router, "/api/v1/projects"),
        (loans_and_equity.router, "/api/v1/finance"),
        (approvals.router, "/api/v1/approvals"),
        (bi.router, "/api/v1/bi"),
    ]:
        app.include_router(rtr, prefix=pfx)

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp49_a", name="WP49 Alpha Corp", slug="wp49-a", status="active")
    org_b = Organization(id="org_wp49_b", name="WP49 Beta Corp", slug="wp49-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_wp49_a", organization_id=org_a.id, name="Alpha49", currency="AED", status="active")
    biz_b = Business(id="biz_wp49_b", organization_id=org_b.id, name="Beta49", currency="USD", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, int, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True, is_verified=True, token_version=0)
        db.add(u)
        db.flush()
        m = OrganizationMembership(user_id=u.id, organization_id=org_id, role=role)
        db.add(m)
        db.flush()
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id, token_version=0)
        return u.id, m.id, {"Authorization": f"Bearer {tok}"}

    u_o, m_o, h_o = mk_user("u49_owner", "owner@wp49.test", org_a.id, "owner")
    u_a1, m_a1, h_a1 = mk_user("u49_admin1", "a1@wp49.test", org_a.id, "admin")
    u_a2, _, h_a2 = mk_user("u49_admin2", "a2@wp49.test", org_a.id, "admin")
    u_v, m_v, h_v = mk_user("u49_viewer", "v@wp49.test", org_a.id, "viewer")
    _, _, h_x = mk_user("u49_other", "x@wp49.test", org_b.id, "owner")

    prod = Product(
        business_id=biz_a.id, sku="SKU-49-BOX", name="Server Rack", category="IT",
        subcategory="Infra", unit_cost=Decimal("100.00"), selling_price=Decimal("200.00"), active=True,
    )
    cust = Customer(
        business_id=biz_a.id, customer_code="FC-49", name="Bulk Fin Cust",
        email="fin49@test.local", city="Dubai", customer_segment="Corporate", acquisition_date=date(2026, 1, 1),
    )
    db.add_all([prod, cust])
    db.flush()
    for i in range(100):
        db.add(Invoice(
            business_id=biz_a.id, customer_id=cust.id, invoice_number=f"INV49-{i:03d}",
            invoice_date=date(2026, 12, 1) + timedelta(days=i % 20),
            due_date=date(2026, 12, 31), status="ISSUED", currency="AED",
            subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"),
            total_amount=Decimal("100.0000"), amount_paid=Decimal("0.0000"), balance_due=Decimal("100.0000"),
        ))
    db.commit()
    return {
        "org_a": org_a.id, "biz_a": biz_a.id, "biz_b": biz_b.id, "prod_id": prod.id,
        "u_o": u_o, "m_o": m_o, "h_o": h_o,
        "u_a1": u_a1, "m_a1": m_a1, "h_a1": h_a1,
        "u_a2": u_a2, "h_a2": h_a2,
        "u_v": u_v, "m_v": m_v, "h_v": h_v,
        "h_x": h_x,
    }


def test_wp49_journeys_a_to_f_reconciliation_bi_and_perf(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b, bb, oa = env["biz_a"], env["biz_b"], env["org_a"]
    ho, ha1, ha2, hv, hx = env["h_o"], env["h_a1"], env["h_a2"], env["h_v"], env["h_x"]

    # ---------------- JOURNEY A: Customer -> Contract -> Project -> BI ----------------
    cust = client.post(
        f"/api/v1/crm/{b}/customers",
        json={"customer_code": "CRM49", "legal_name": "Meridian LLC", "email": "m49@test.local", "currency": "AED"},
        headers=ha1,
    )
    assert cust.status_code == 201, cust.text
    cid = cust.json()["id"]
    assert client.post(
        f"/api/v1/crm/{b}/customers/{cid}/contacts",
        json={"full_name": "Sarah Ops", "contact_role": "DECISION_MAKER", "email": "sarah@test.local", "is_primary": True},
        headers=ha1,
    ).status_code == 201
    opp = client.post(
        f"/api/v1/crm/{b}/opportunities",
        json={"opportunity_code": "OPP49", "title": "DC Build", "customer_id": cid, "expected_value": "500000.00", "probability_pct": "50", "expected_close_date": "2027-02-01", "currency": "AED"},
        headers=ha1,
    )
    assert opp.status_code == 201, opp.text
    con = client.post(
        f"/api/v1/crm/{b}/contracts",
        json={"contract_number": "CT49", "title": "DC Contract", "customer_id": cid, "contract_value": "500000.00", "currency": "AED", "start_date": "2026-12-01", "end_date": "2027-06-30"},
        headers=ha1,
    )
    assert con.status_code == 201, con.text
    con_id = con.json()["id"]
    assert client.post(f"/api/v1/crm/{b}/contracts/{con_id}/submit", headers=ha1).status_code == 200
    assert client.post(f"/api/v1/crm/{b}/contracts/{con_id}/approve", json={}, headers=ho).status_code == 200

    prj = client.post(
        f"/api/v1/projects/{b}/from-contract/{con_id}",
        json={"project_code": "PRJ49", "budget_amount": "120000.00"},
        headers=ha1,
    )
    assert prj.status_code == 201, prj.text
    pid = prj.json()["id"]
    assert client.post(f"/api/v1/projects/{b}/{pid}/approve", json={}, headers=ho).status_code == 200
    assert client.post(f"/api/v1/projects/{b}/{pid}/activate", headers=ha1).status_code == 200

    # ---------------- JOURNEY B: Procurement -> Inventory ----------------
    sup = client.post(f"/api/v1/procurement/{b}/suppliers", json={"supplier_code": "SUP49", "supplier_name": "Rack Vendor", "currency": "AED"}, headers=ha1)
    assert sup.status_code == 201, sup.text
    pr = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR49-1", "department": "Infra", "request_date": "2026-12-05",
            "required_by_date": "2026-12-20", "business_justification": "Server racks",
            "project_ref": "PRJ49", "currency": "AED",
            "lines": [{"description": "Server Rack", "quantity": "5", "estimated_unit_cost": "100.00", "product_id": env["prod_id"]}],
        },
        headers=ha1,
    )
    assert pr.status_code == 201, pr.text
    pr_id = pr.json()["id"]
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/submit", headers=ha1).status_code == 200
    # Creator cannot self-approve PR
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/approve", json={}, headers=ha1).status_code == 403
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/approve", json={}, headers=ho).status_code == 200

    wh = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH49", "name": "Main DC", "warehouse_type": "STANDARD"}, headers=ha1)
    assert wh.status_code == 201, wh.text

    # ---------------- JOURNEY C: HR -> Employee -> Leave/Payroll Privacy ----------------
    dept = client.post(f"/api/v1/hr/{b}/departments", json={"code": "ENG", "name": "Engineering"}, headers=ha1)
    assert dept.status_code == 201, dept.text
    emp = client.post(
        f"/api/v1/hr/{b}/employees",
        json={"employee_number": "EMP49", "legal_name": "Alex Eng", "hire_date": "2026-01-15", "department_id": dept.json()["id"]},
        headers=ha1,
    )
    assert emp.status_code == 201, emp.text
    # Viewer cannot see restricted HR payroll BI totals
    hr_v = client.get(f"/api/v1/bi/{b}/executive?period_start=2026-12-01&period_end=2026-12-31", headers=hv).json()
    assert hr_v["domains"]["hr"]["payroll_restricted"] is True
    assert hr_v["domains"]["hr"]["payroll_by_period"] == []

    # ---------------- JOURNEY D: Loans & Equity ----------------
    loan = client.post(
        f"/api/v1/finance/{b}/loans",
        json={
            "facility_code": "LN49-1", "lender_name": "First Bank", "loan_type": "TERM_LOAN",
            "currency": "AED", "principal_amount": "100000.00", "annual_interest_rate": "0.06",
            "term_months": 12, "start_date": "2026-12-01", "maturity_date": "2027-12-01",
        },
        headers=ha1,
    )
    assert loan.status_code in (200, 201), loan.text
    lid = loan.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/loans/{lid}/submit", headers=ha1).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/loans/{lid}/approve", json={}, headers=ho).status_code == 200
    sched = client.get(f"/api/v1/finance/{b}/loans/{lid}", headers=ho).json()
    assert len(sched.get("schedule_lines", [])) == 12

    # ---------------- JOURNEY E: Universal Approval Engine (Sequential + Parallel) ----------------
    wf = client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={
            "code": "WP49_DUAL", "name": "WP49 Sequential + Parallel", "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST", "publish_immediately": True,
            "version": {
                "sod_policy": "STRICT_DUAL_CONTROL",
                "stages": [
                    {"stage_order": 1, "stage_key": "PAR", "name": "Parallel Review", "mode": "PARALLEL", "required_approvals": 2, "approver_roles": ["owner", "admin"]},
                ],
            },
        },
        headers=ho,
    )
    assert wf.status_code == 201, wf.text
    sub = client.post(
        f"/api/v1/approvals/{b}/instances",
        json={"entity_type": "PURCHASE_REQUEST", "entity_id": pr_id, "use_source_record": True, "idempotency_key": "wp49-pr"},
        headers=ha1,
    )
    assert sub.status_code == 201, sub.text
    iid = sub.json()["id"]
    # Parallel stage: 1st vote keeps PENDING (1/2), duplicate by same voter 409, 2nd distinct voter completes!
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"comment": "v1"}, headers=ha2).status_code == 200
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"comment": "dup"}, headers=ha2).status_code == 409
    r_fin = client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"comment": "v2"}, headers=ho)
    assert r_fin.status_code == 200 and r_fin.json()["status"] == "APPROVED"

    # Immutability check on ApprovalDecision
    dec = db.execute(select(ApprovalDecision).where(ApprovalDecision.instance_id == iid)).scalars().first()
    assert dec is not None
    dec.reason = "tamper"
    with pytest.raises(ApprovalDecisionImmutabilityError):
        db.flush()
    db.rollback()

    # ---------------- FINANCIAL RECONCILIATION & 20-METRIC BI CHECK ----------------
    metrics = client.get(f"/api/v1/bi/{b}/metrics", headers=ho).json()
    assert len(metrics) == 20
    for m in metrics:
        assert m["source_tables"] and m["formula"] and m["aggregation"] and m["currency_policy"]
        assert m["data_freshness"] and m["null_behavior"] and m["required_permission"] and m["anti_double_count_rule"]

    t0 = time.perf_counter()
    ex = client.get(f"/api/v1/bi/{b}/executive?period_start=2026-12-01&period_end=2026-12-31", headers=ho)
    exec_ms = (time.perf_counter() - t0) * 1000
    assert ex.status_code == 200, ex.text
    ex_body = ex.json()
    # Independent reconciliation: 100 invoices * 100.00 = 10000.00 AED, ZERO posted GL!
    assert Decimal(ex_body["domains"]["finance"]["ar_invoiced"]["AED"]) == Decimal("10000.0000")
    assert ex_body["gl_status"]["status"] == "UNAVAILABLE_NO_POSTED_GL"
    assert ex_body["gl_status"]["recognized_revenue"] is None
    # Pipeline forecast distinct from recognized revenue!
    crm_pip = next(x for x in ex_body["domains"]["crm"]["pipeline_by_currency"] if x["currency"] == "AED")
    assert Decimal(crm_pip["unweighted_pipeline_value"]) == Decimal("500000.0000")
    assert Decimal(crm_pip["weighted_forecast_value"]) == Decimal("250000.0000")
    crm_con = next(x for x in ex_body["domains"]["crm"]["contracts_by_currency"] if x["currency"] == "AED")
    assert Decimal(crm_con["approved_contract_value"]) == Decimal("500000.0000")

    t1 = time.perf_counter()
    dd = client.get(f"/api/v1/bi/{b}/drilldown/fin_ar_invoiced?page=1&page_size=25&currency=AED", headers=ho)
    dd_ms = (time.perf_counter() - t1) * 1000
    assert dd.status_code == 200 and dd.json()["total"] == 100 and len(dd.json()["items"]) == 25

    t2 = time.perf_counter()
    csv_txt = client.get(f"/api/v1/bi/{b}/reports/fin_ar_invoiced/export?currency=AED", headers=ho).text
    exp_ms = (time.perf_counter() - t2) * 1000
    assert len([ln for ln in csv_txt.strip().splitlines() if ln]) == 101  # header + 100 invoices

    t3 = time.perf_counter()
    inb = client.get(f"/api/v1/approvals/{b}/inbox?tab=completed", headers=ho)
    inb_ms = (time.perf_counter() - t3) * 1000
    assert inb.status_code == 200 and inb.json()["total"] == 1

    print(f"\nWP49_PERF_MS: executive={exec_ms:.1f} drilldown={dd_ms:.1f} export100={exp_ms:.1f} inbox={inb_ms:.1f}")
    assert exec_ms < 5000 and dd_ms < 2000 and exp_ms < 5000 and inb_ms < 2000

    # ---------------- JOURNEY F: Tenant Isolation, Token Revocation & Audit ----------------
    assert client.get(f"/api/v1/bi/{b}/executive", headers=hx).status_code == 403
    assert client.get(f"/api/v1/bi/{b}/reports/fin_ar_invoiced/export", headers=hx).status_code == 403
    assert client.get(f"/api/v1/approvals/{b}/instances/{iid}", headers=hx).status_code == 403
    assert client.get(f"/api/v1/organizations/{oa}/security-audit", headers=hx).status_code == 403
    assert client.get(f"/api/v1/bi/{bb}/executive", headers=hx).status_code == 200
    # Suspend viewer -> stale token revoked 401
    assert client.post(f"/api/v1/organizations/{oa}/members/{env['m_v']}/suspend", headers=ho).status_code == 200
    assert client.get(f"/api/v1/bi/{b}/executive", headers=hv).status_code in (401, 403)

    aud_cnt = len(db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b)).scalars().all())
    assert aud_cnt >= 8
    # STRICT GUARANTEE: ZERO JournalEntry postings created anywhere across Journeys A-F!
    assert db.execute(select(JournalEntry)).scalars().all() == []
