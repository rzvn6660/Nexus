"""WP-44 comprehensive backend tests: HR, Employees, Leave, Attendance & Payroll.

Covers:
- Full Employee -> Contract (with amendment history) -> Leave (overlap, rejected leave,
  manager approval) -> Attendance + correction preserving original -> Payroll Calculation
  (deterministic Decimal + SHA-256 snapshot hash + duplicate guard + adjustment version) ->
  Review -> Maker/Checker Approve -> Owner external payment evidence -> Payslip -> Privacy BI.
- Privacy & isolation:
  - Directory never returns salary, emergency contacts, or national IDs.
  - Non-HR employee cannot access another employee's sensitive PII or payslip (403).
  - Viewer/Member cannot view contracts or payroll runs (403).
  - Cross-tenant access denied (403).
  - Audit events never contain raw salary values or national IDs.
- Financial safety: ZERO JournalEntry rows, gl_posted=False, payment_executed=False.
"""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import bi, hr
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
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
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="module")
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(hr.router, prefix="/api/v1/hr")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp44_a", name="WP44 Org A", slug="wp44-a", status="active")
    org_b = Organization(id="org_wp44_b", name="WP44 Org B", slug="wp44-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()
    biz_a = Business(id="biz_wp44_a", organization_id=org_a.id, name="WP44 Biz A", currency="AED", status="active")
    biz_b = Business(id="biz_wp44_b", organization_id=org_b.id, name="WP44 Biz B", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, name: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=name, password_hash="x", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    u_owner, h_owner = mk_user("u44_owner", "o@wp44.test", "Owner", org_a.id, "owner")
    u_admin, h_admin = mk_user("u44_admin", "a@wp44.test", "HR Admin", org_a.id, "admin")
    u_mgr, h_mgr = mk_user("u44_mgr", "m@wp44.test", "Manager", org_a.id, "member")
    u_emp1, h_emp1 = mk_user("u44_emp1", "e1@wp44.test", "Emp One", org_a.id, "member")
    u_emp2, h_emp2 = mk_user("u44_emp2", "e2@wp44.test", "Emp Two", org_a.id, "member")
    _u_other, h_other = mk_user("u44_other", "x@wp44.test", "Other Org", org_b.id, "owner")
    db.commit()
    return {
        "biz_a": biz_a.id, "biz_b": biz_b.id,
        "u_owner": u_owner, "u_admin": u_admin, "u_mgr": u_mgr, "u_emp1": u_emp1, "u_emp2": u_emp2,
        "h_owner": h_owner, "h_admin": h_admin, "h_mgr": h_mgr, "h_emp1": h_emp1, "h_emp2": h_emp2, "h_other": h_other,
    }


def test_wp44_full_hr_payroll_journey_privacy_and_zero_gl(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    ho, ha, hm, he1, he2, hx = env["h_owner"], env["h_admin"], env["h_mgr"], env["h_emp1"], env["h_emp2"], env["h_other"]

    # 1. Cross-tenant rejected
    assert client.get(f"/api/v1/hr/{b}/employees", headers=hx).status_code == 403

    # 2. Org structure
    dept = client.post(f"/api/v1/hr/{b}/departments", json={"code": "ENG", "name": "Engineering", "cost_center": "CC-100"}, headers=ha).json()
    loc = client.post(f"/api/v1/hr/{b}/work-locations", json={"code": "DXB", "name": "Dubai HQ", "timezone": "Asia/Dubai"}, headers=ha).json()
    sched = client.post(f"/api/v1/hr/{b}/work-schedules", json={"code": "STD40", "name": "Standard 40h", "timezone": "Asia/Dubai", "weekly_hours": "40"}, headers=ha).json()

    # 3. Employees (linked manager + emp1 + emp2 + non-login contractor)
    mgr = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-M1", "user_id": env["u_mgr"], "legal_name": "Maya Manager", "department_id": dept["id"], "work_location_id": loc["id"], "hire_date": "2026-01-05"}, headers=ha).json()
    e1 = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-01", "user_id": env["u_emp1"], "legal_name": "=Ali Alpha", "department_id": dept["id"], "manager_employee_id": mgr["id"], "work_location_id": loc["id"], "work_schedule_id": sched["id"], "national_id": "784-1990-9999999-1", "emergency_contact_phone": "+971500001111", "hire_date": "2026-02-01"}, headers=ha).json()
    client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-02", "user_id": env["u_emp2"], "legal_name": "Sara Beta", "department_id": dept["id"], "hire_date": "2026-03-01"}, headers=ha)
    # Employee without platform login is allowed!
    assert client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-NL", "legal_name": "No Login Staff", "hire_date": "2026-04-01"}, headers=ha).status_code == 201

    # Directory strictly hides sensitive fields & salaries
    dir_row = client.get(f"/api/v1/hr/{b}/employees", headers=he2).json()["items"][0]
    for forbidden in ("base_salary", "national_id", "national_id_masked", "emergency_contact_phone", "personal_email"):
        assert forbidden not in dir_row

    # Emp2 cannot read Emp1 sensitive PII; manager cannot read unauthorized salary
    assert client.get(f"/api/v1/hr/{b}/employees/{e1['id']}/sensitive", headers=he2).status_code == 403
    assert client.get(f"/api/v1/hr/{b}/employees/{e1['id']}/sensitive", headers=he1).status_code == 200
    assert client.get(f"/api/v1/hr/{b}/contracts", headers=hm).status_code == 403

    # 4. Contract + amendment history + Maker/Checker
    con = client.post(
        f"/api/v1/hr/{b}/contracts",
        json={"employee_id": e1["id"], "contract_number": "CON-E1", "start_date": "2026-02-01", "weekly_hours": "40", "base_salary": "15000.00", "currency": "AED", "allowances": [{"code": "HOU", "name": "Housing", "amount": "3000.00"}], "deductions": [{"code": "PEN", "name": "Voluntary", "amount": "500.00"}], "employer_costs": [{"code": "MED", "name": "Medical", "amount": "400.00"}]},
        headers=ha,
    ).json()
    assert client.post(f"/api/v1/hr/{b}/contracts/{con['id']}/approve", json={}, headers=ha).status_code == 403
    assert client.post(f"/api/v1/hr/{b}/contracts/{con['id']}/approve", json={}, headers=ho).status_code == 200
    amended = client.post(f"/api/v1/hr/{b}/contracts/{con['id']}/amend", json={"effective_date": "2026-12-01", "base_salary": "18000.00", "change_reason": "Annual merit review"}, headers=ha).json()
    assert amended["current_version_number"] == 2 and len(amended["versions"]) == 2
    assert client.post(f"/api/v1/hr/{b}/contracts/{con['id']}/approve", json={}, headers=ho).status_code == 200

    # 5. Leave lifecycle: paid balance, rejected leave doesn't deduct, overlap blocked, manager approves, unpaid leave feeds payroll!
    lt_paid = client.post(f"/api/v1/hr/{b}/leave-types", json={"code": "ANNUAL", "name": "Annual", "annual_entitlement_days": "20", "is_paid": True, "effective_from": "2026-01-01"}, headers=ha).json()
    lt_unpaid = client.post(f"/api/v1/hr/{b}/leave-types", json={"code": "UNPAID", "name": "Unpaid", "annual_entitlement_days": "0", "is_paid": False, "effective_from": "2026-01-01"}, headers=ha).json()
    client.post(f"/api/v1/hr/{b}/leave-balances", json={"employee_id": e1["id"], "leave_type_id": lt_paid["id"], "year": 2026, "entitled_days": "20"}, headers=ha)

    # Rejected leave leaves balance intact
    lr_rej = client.post(f"/api/v1/hr/{b}/leave-requests", json={"leave_type_id": lt_paid["id"], "request_number": "LV-REJ", "start_date": "2026-12-02", "end_date": "2026-12-03", "requested_days": "2"}, headers=he1).json()
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lr_rej['id']}/submit", headers=he1).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lr_rej['id']}/reject", json={"reason": "Peak sprint"}, headers=ha).status_code == 200
    bal_after_rej = client.get(f"/api/v1/hr/{b}/me/leave-balances", headers=he1).json()[0]
    assert bal_after_rej["used_days"] == "0.00" and bal_after_rej["pending_days"] == "0.00"

    # Paid leave approved by linked manager; overlapping request rejected!
    lr_ok = client.post(f"/api/v1/hr/{b}/leave-requests", json={"leave_type_id": lt_paid["id"], "request_number": "LV-OK", "start_date": "2026-12-05", "end_date": "2026-12-06", "requested_days": "2"}, headers=he1).json()
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lr_ok['id']}/submit", headers=he1).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/leave-requests", json={"leave_type_id": lt_paid["id"], "request_number": "LV-OVR", "start_date": "2026-12-06", "end_date": "2026-12-07", "requested_days": "2"}, headers=he1).status_code == 400
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lr_ok['id']}/approve", json={}, headers=hm).status_code == 200

    # Unpaid leave 2 days in Dec 2026
    lr_up = client.post(f"/api/v1/hr/{b}/leave-requests", json={"leave_type_id": lt_unpaid["id"], "request_number": "LV-UP", "start_date": "2026-12-10", "end_date": "2026-12-11", "requested_days": "2"}, headers=he1).json()
    client.post(f"/api/v1/hr/{b}/leave-requests/{lr_up['id']}/submit", headers=he1)
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lr_up['id']}/approve", json={}, headers=hm).status_code == 200

    # 6. Attendance with overtime & correction preserving original record
    att = client.post(f"/api/v1/hr/{b}/attendance", json={"employee_id": e1["id"], "work_date": "2026-12-15", "timezone": "Asia/Dubai", "clock_in_at": "2026-12-15T05:00:00Z", "clock_out_at": "2026-12-15T15:00:00Z", "overtime_hours": "2.00", "status": "PRESENT"}, headers=ha).json()
    assert att["worked_hours"] == "10.00"
    corr = client.post(f"/api/v1/hr/{b}/attendance/{att['id']}/corrections", json={"new_status": "LATE", "reason": "Manual gate log adjustment"}, headers=ha).json()
    assert corr["orig_status"] == "PRESENT"
    assert client.post(f"/api/v1/hr/{b}/attendance/corrections/{corr['id']}/review?approve=true", headers=ho).status_code == 200
    assert client.get(f"/api/v1/hr/{b}/attendance/{att['id']}/corrections", headers=ha).json()[0]["orig_status"] == "PRESENT"

    # 7. Payroll period, deterministic calculation, duplicate prevention, adjustment versioning, Maker/Checker & owner-only paid evidence
    pp = client.post(f"/api/v1/hr/{b}/payroll/periods", json={"period_code": "2026-12", "name": "Dec 2026", "start_date": "2026-12-01", "end_date": "2026-12-31", "pay_date": "2026-12-28", "currency": "AED"}, headers=ha).json()
    r1 = client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp["id"], "run_number": "PR-1"}, headers=ha).json()
    assert r1["gl_posted"] is False and r1["payment_executed"] is False
    # Duplicate active run blocked!
    assert client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp["id"], "run_number": "PR-DUP"}, headers=ha).status_code == 409
    # Adjustment creates v2 and preserves v1 as SUPERSEDED
    r2 = client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp["id"], "run_number": "PR-2", "is_adjustment": True}, headers=ha).json()
    assert r2["run_version"] == 2 and r2["supersedes_run_id"] == r1["id"]
    assert r2["input_snapshot_hash"] == r1["input_snapshot_hash"]  # Deterministic reproducible hash!
    assert r2["total_gross"] == r1["total_gross"]

    # Confirm cannot mark paid before approval; self-approval blocked; owner-only paid evidence!
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/confirm-paid", json={"payment_evidence_ref": "BNK-123"}, headers=ho).status_code == 400
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/review", headers=ha).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/approve", json={}, headers=ha).status_code == 403
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/approve", json={}, headers=ho).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/confirm-paid", json={"payment_evidence_ref": "BNK-123"}, headers=ha).status_code == 403
    paid = client.post(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/confirm-paid", json={"payment_evidence_ref": "BNK-123"}, headers=ho).json()
    assert paid["status"] == "PAID_CONFIRMED" and paid["gl_posted"] is False and paid["payment_executed"] is False

    # Finance draft summary balanced & unposted
    fin = client.get(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/finance-summary", headers=ha).json()
    assert fin["draft_journal_preview"]["posted"] is False and fin["draft_journal_preview"]["balanced"] is True

    # 8. Payslip isolation: emp1 can read own, emp2 gets 403!
    ps_id = client.get(f"/api/v1/hr/{b}/payroll/runs/{r2['id']}/payslips", headers=ha).json()[0]["id"]
    assert client.get(f"/api/v1/hr/{b}/payslips/{ps_id}", headers=he1).status_code == 200
    assert client.get(f"/api/v1/hr/{b}/payslips/{ps_id}", headers=he2).status_code == 403
    assert len(client.get(f"/api/v1/hr/{b}/me/payslips", headers=he2).json()) == 0
    assert len(client.get(f"/api/v1/hr/{b}/me/payslips", headers=he1).json()) >= 1
    assert Decimal(client.get(f"/api/v1/hr/{b}/me/payslips", headers=he1).json()[0]["unpaid_leave_deduction"]) == Decimal("1200.0000")  # 2 * (18000 / 30)

    # 9. Privacy-aware BI & CSV export
    bi_hr = client.get(f"/api/v1/bi/{b}/hr", headers=he2)
    assert bi_hr.status_code == 200
    assert bi_hr.json()["headcount_total"] == 4
    assert "payslips" not in bi_hr.text and "784-1990" not in bi_hr.text
    csv_r = client.get(f"/api/v1/hr/{b}/employees/export", headers=he2)
    assert csv_r.status_code == 200 and "'=Ali Alpha" in csv_r.text

    # 10. Audit privacy check: no salary or national ID leaked in audit summaries!
    audits = db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b)).scalars().all()
    for a in audits:
        blob = str(a.change_summary)
        assert "18000" not in blob and "784-1990" not in blob and "+971500001111" not in blob

    # 11. Zero real GL postings!
    assert db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b)).scalar_one() == 0
