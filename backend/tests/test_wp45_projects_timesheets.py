"""WP-45 comprehensive backend integration test.

Journey:
Approved CRM Contract -> Project -> Budget Revision -> Milestones & Tasks ->
Circular Dependency Prevention -> HR Allocation (conflict warning) ->
Timesheet (self-approval blocked, rejected excluded, approved labor cost) ->
WP-42 Purchase Request -> PO -> GRN -> Deduplicated Project Cost Sync ->
WP-43 Inventory Consumption Link -> Budget Variance -> BI -> Tenant Isolation ->
Zero GL postings / Zero revenue recognition.
"""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import bi, crm, hr, inventory_ops, procurement, projects
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.journal import JournalEntry
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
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
    for router, prefix in [
        (crm.router, "/api/v1/crm"),
        (hr.router, "/api/v1/hr"),
        (procurement.router, "/api/v1/procurement"),
        (inventory_ops.router, "/api/v1/inventory"),
        (projects.router, "/api/v1/projects"),
        (bi.router, "/api/v1/bi"),
    ]:
        app.include_router(router, prefix=prefix)

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp45_a", name="WP45 Org A", slug="wp45-a", status="active")
    org_b = Organization(id="org_wp45_b", name="WP45 Org B", slug="wp45-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()
    biz_a = Business(id="biz_wp45_a", organization_id=org_a.id, name="WP45 Biz A", currency="AED", status="active")
    biz_b = Business(id="biz_wp45_b", organization_id=org_b.id, name="WP45 Biz B", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    _, h_owner = mk_user("u45_owner", "o@wp45.test", org_a.id, "owner")
    _, h_admin = mk_user("u45_admin", "a@wp45.test", org_a.id, "admin")
    u_emp, h_emp = mk_user("u45_emp", "e@wp45.test", org_a.id, "member")
    _, h_other = mk_user("u45_other", "x@wp45.test", org_b.id, "owner")
    prod = Product(business_id=biz_a.id, sku="SKU-PRJ-1", name="Fiber Cable", category="Net", subcategory="Cable", unit_cost=Decimal("50.00"), selling_price=Decimal("90.00"), active=True)
    db.add(prod)
    db.commit()
    return {"biz_a": biz_a.id, "prod_id": prod.id, "u_emp": u_emp, "h_owner": h_owner, "h_admin": h_admin, "h_emp": h_emp, "h_other": h_other}


def test_wp45_end_to_end_journey_dedup_security_and_zero_gl(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    ho, ha, he, hx = env["h_owner"], env["h_admin"], env["h_emp"], env["h_other"]

    # 1. Approved CRM Contract -> Project (zero auto revenue)
    cust = client.post(f"/api/v1/crm/{b}/customers", json={"customer_code": "C-45", "legal_name": "Client 45", "email": "c45@test.local", "currency": "AED"}, headers=ha).json()
    con = client.post(f"/api/v1/crm/{b}/contracts", json={"contract_number": "CT-45", "title": "HQ Rollout", "customer_id": cust["id"], "contract_value": "200000.00", "currency": "AED", "start_date": "2026-12-01", "end_date": "2027-03-31"}, headers=ha).json()
    assert client.post(f"/api/v1/crm/{b}/contracts/{con['id']}/submit", headers=ha).status_code == 200
    assert client.post(f"/api/v1/crm/{b}/contracts/{con['id']}/approve", json={}, headers=ho).status_code == 200

    prj = client.post(f"/api/v1/projects/{b}/from-contract/{con['id']}", json={"project_code": "PRJ-45", "budget_amount": "50000.00"}, headers=ha).json()
    assert prj["status"] == "DRAFT" and prj["progress_pct"] == "0.00"
    pid = prj["id"]
    assert client.get(f"/api/v1/projects/{b}/{pid}", headers=hx).status_code == 403
    assert client.post(f"/api/v1/projects/{b}/{pid}/approve", json={}, headers=ha).status_code == 403
    assert client.post(f"/api/v1/projects/{b}/{pid}/approve", json={}, headers=ho).status_code == 200
    assert client.post(f"/api/v1/projects/{b}/{pid}/activate", headers=ha).status_code == 200

    # Budget revision (Maker/Checker)
    rev = client.post(f"/api/v1/projects/{b}/{pid}/budget-revisions", json={"new_budget": "60000.00", "reason": "Added cabling scope"}, headers=ha).json()
    assert client.post(f"/api/v1/projects/{b}/budget-revisions/{rev['id']}/approve", headers=ho).status_code == 200

    # 2. Tasks + circular dependency rejection + honest weighted progress
    ms = client.post(f"/api/v1/projects/{b}/{pid}/milestones", json={"title": "Design Signoff", "due_date": "2026-12-20"}, headers=ha).json()
    t1 = client.post(f"/api/v1/projects/{b}/{pid}/tasks", json={"title": "T1", "milestone_id": ms["id"], "estimated_hours": "30"}, headers=ha).json()
    t2 = client.post(f"/api/v1/projects/{b}/{pid}/tasks", json={"title": "T2", "estimated_hours": "10"}, headers=ha).json()
    assert client.post(f"/api/v1/projects/{b}/{pid}/tasks/{t2['id']}/dependencies", json={"depends_on_task_id": t1["id"]}, headers=ha).status_code == 201
    assert client.post(f"/api/v1/projects/{b}/{pid}/tasks/{t1['id']}/dependencies", json={"depends_on_task_id": t2["id"]}, headers=ha).status_code == 400
    # Creating tasks does NOT fake progress!
    assert client.get(f"/api/v1/projects/{b}/{pid}", headers=he).json()["progress_pct"] == "0.00"
    assert client.patch(f"/api/v1/projects/{b}/tasks/{t1['id']}", json={"status": "DONE"}, headers=ha).status_code == 200
    assert client.get(f"/api/v1/projects/{b}/{pid}", headers=he).json()["progress_pct"] == "75.00"

    # 3. HR Allocation with conflict warning (no salary exposure!)
    emp = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "E-45", "user_id": env["u_emp"], "legal_name": "Noor Engineer", "hire_date": "2026-01-01"}, headers=ha).json()
    a1 = client.post(f"/api/v1/projects/{b}/{pid}/allocations", json={"employee_id": emp["id"], "start_date": "2026-12-01", "end_date": "2026-12-31", "planned_hours": "80", "allocation_pct": "60"}, headers=ha).json()
    assert a1["conflict_warning"] is False
    a2 = client.post(f"/api/v1/projects/{b}/{pid}/allocations", json={"employee_id": emp["id"], "start_date": "2026-12-10", "end_date": "2026-12-20", "planned_hours": "40", "allocation_pct": "60"}, headers=ha).json()
    assert a2["conflict_warning"] is True and a2["total_overlapping_pct"] == "120.00"

    # 4. Timesheets: self-approval blocked, rejected ignored, approved adds LABOR cost
    ts_rej = client.post(f"/api/v1/projects/{b}/timesheets", json={"project_id": pid, "task_id": t2["id"], "work_date": "2026-12-12", "hours": "4", "description": "Draft work"}, headers=he).json()
    client.post(f"/api/v1/projects/{b}/timesheets/{ts_rej['id']}/submit", headers=he)
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts_rej['id']}/reject", json={"reason": "Wrong task"}, headers=ho).status_code == 200

    ts_ok = client.post(f"/api/v1/projects/{b}/timesheets", json={"project_id": pid, "task_id": t2["id"], "work_date": "2026-12-13", "hours": "5", "description": "Cabling setup"}, headers=he).json()
    assert "hourly_cost_rate" not in ts_ok
    client.post(f"/api/v1/projects/{b}/timesheets/{ts_ok['id']}/submit", headers=he)
    # Employee cannot approve own timesheet!
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts_ok['id']}/approve", json={"hourly_cost_rate": "100"}, headers=he).status_code == 403
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts_ok['id']}/approve", json={"hourly_cost_rate": "100.00"}, headers=ho).status_code == 200

    # 5. WP-42 PR -> PO -> GRN -> Deduplicated Project Cost Sync
    sup = client.post(f"/api/v1/procurement/{b}/suppliers", json={"supplier_code": "S-45", "supplier_name": "Supply 45", "currency": "AED"}, headers=ha).json()
    pr = client.post(f"/api/v1/procurement/{b}/purchase-requests", json={"request_number": "PR-45", "department": "Delivery", "request_date": "2026-12-10", "required_by_date": "2026-12-20", "business_justification": "Project cabling", "project_ref": "PRJ-45", "currency": "AED", "lines": [{"product_id": env["prod_id"], "description": "Fiber", "quantity": "10", "estimated_unit_cost": "50.00"}]}, headers=ha).json()
    client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/submit", headers=ha)
    client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/approve", json={}, headers=ho)
    po = client.post(f"/api/v1/procurement/{b}/purchase-orders", json={"po_number": "PO-45", "supplier_id": sup["id"], "purchase_request_id": pr["id"], "order_date": "2026-12-11", "currency": "AED"}, headers=ha).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/submit", headers=ha).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/approve", json={}, headers=ho).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/issue", headers=ha).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/goods-receipts", json={"grn_number": "GRN-45", "receipt_date": "2026-12-14", "sync_inventory": False, "lines": [{"po_line_id": po["lines"][0]["id"], "quantity_received": "10"}]}, headers=ha).status_code == 201

    s1 = client.post(f"/api/v1/projects/{b}/{pid}/costs/sync-procurement", headers=ha).json()
    assert s1["po_commitments_added"] == 1 and s1["grn_actuals_added"] == 1
    # Re-sync must NOT double-count!
    s2 = client.post(f"/api/v1/projects/{b}/{pid}/costs/sync-procurement", headers=ha).json()
    assert s2["po_commitments_added"] == 0 and s2["grn_actuals_added"] == 0

    # 6. WP-43 Inventory Consumption Link + duplicate rejection
    wh = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-45", "name": "Site Store"}, headers=ha).json()
    op = client.post(f"/api/v1/inventory/{b}/operations", json={"warehouse_id": wh["id"], "product_id": env["prod_id"], "movement_type": "OPENING_STOCK", "quantity": "20", "unit_cost": "50.00", "movement_date": "2026-12-01", "reference": "OPEN-45"}, headers=ha).json()
    assert client.post(f"/api/v1/projects/{b}/{pid}/costs/link-inventory", json={"inventory_movement_id": op["movement_id"], "task_id": t2["id"]}, headers=ha).status_code == 201
    assert client.post(f"/api/v1/projects/{b}/{pid}/costs/link-inventory", json={"inventory_movement_id": op["movement_id"]}, headers=ha).status_code == 409

    # 7. Cost summary & variance check:
    # Labor (5 * 100 = 500) + GRN (10 * 50 = 500) + Inventory (20 * 50 = 1000) = 2000.0000
    cs = client.get(f"/api/v1/projects/{b}/{pid}/costs/summary", headers=he).json()
    assert Decimal(cs["actual_operational_cost"]) == Decimal("2000.0000")
    assert Decimal(cs["budget_amount"]) == Decimal("60000.0000")
    assert Decimal(cs["budget_variance"]) == Decimal("58000.0000")
    assert cs["accounting_posted_cost"] == "0.0000" and cs["gl_posted"] is False

    # 8. BI endpoint, CSV export & Zero GL posting invariant
    bi_p = client.get(f"/api/v1/bi/{b}/projects", headers=he)
    assert bi_p.status_code == 200 and bi_p.json()["project_count"] == 1
    assert bi_p.json()["billable_hours"] == "5.00"
    assert client.get(f"/api/v1/projects/{b}/export", headers=he).status_code == 200
    assert db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b)).scalar_one() == 0
