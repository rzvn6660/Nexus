"""WP-47 Comprehensive E2E, SoD, Concurrency, Security, Bridge & WP-46 Gap Tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import approvals, bi
from app.core.database import get_db, get_db_session
from app.models.approvals import (
    ApprovalDecision,
    ApprovalDecisionImmutabilityError,
    ApprovalInstance,
)
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import JournalEntry
from app.models.finance.receivables import Invoice
from app.models.hr import PayrollPeriod, PayrollRun
from app.models.procurement import PurchaseRequest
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
    app.include_router(approvals.router, prefix="/api/v1/approvals")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp47_a", name="WP47 Org A", slug="wp47-a", status="active")
    org_b = Organization(id="org_wp47_b", name="WP47 Org B", slug="wp47-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_wp47_a", organization_id=org_a.id, name="Alpha47", currency="AED", status="active")
    biz_b = Business(id="biz_wp47_b", organization_id=org_b.id, name="Beta47", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="x", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    u_owner, h_owner = mk_user("u47_owner", "owner@wp47.test", org_a.id, "owner")
    u_admin, h_admin = mk_user("u47_admin", "admin@wp47.test", org_a.id, "admin")
    u_admin2, h_admin2 = mk_user("u47_admin2", "admin2@wp47.test", org_a.id, "admin")
    u_viewer, h_viewer = mk_user("u47_viewer", "viewer@wp47.test", org_a.id, "viewer")
    _, h_other = mk_user("u47_other", "other@wp47.test", org_b.id, "owner")

    pr = PurchaseRequest(
        organization_id=org_a.id, business_id=biz_a.id, request_number="PR-47-001",
        department="Engineering", requester_id=u_admin, request_date=date(2026, 12, 1),
        required_by_date=date(2026, 12, 20), business_justification="Test equipment",
        currency="AED", estimated_total=Decimal("15000.0000"), status="DRAFT", created_by=u_admin,
    )
    pp = PayrollPeriod(
        organization_id=org_a.id, business_id=biz_a.id, period_code="2026-12",
        name="Dec 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
        pay_date=date(2026, 12, 31),
    )
    db.add_all([pr, pp])
    db.flush()
    payrun = PayrollRun(
        organization_id=org_a.id, business_id=biz_a.id, payroll_period_id=pp.id,
        run_number="PRUN-47", currency="AED", status="CALCULATED",
        total_gross=Decimal("45000.0000"), total_deductions=Decimal("3000.0000"),
        total_net=Decimal("42000.0000"), employee_count=2, input_snapshot_hash="b" * 64,
        created_by=u_admin, gl_posted=False, payment_executed=False,
    )
    db.add(payrun)

    # Seed 55 invoices to test WP-46 SQL pagination & large result set export consistency
    cust = Customer(
        business_id=biz_a.id, customer_code="C-47", name="Bulk Corp",
        email="bulk@wp47.test", city="Dubai", customer_segment="Corporate",
        acquisition_date=date(2026, 1, 1),
    )
    db.add(cust)
    db.flush()
    for i in range(55):
        db.add(Invoice(
            business_id=biz_a.id, customer_id=cust.id, invoice_number=f"INV-BULK-{i:03d}",
            invoice_date=date(2026, 11, 1) + timedelta(days=i % 25),
            due_date=date(2026, 12, 15), status="ISSUED" if i % 2 == 0 else "PAID",
            currency="AED" if i % 5 != 0 else "USD",
            subtotal=Decimal("100.0000"), tax_amount=Decimal("0.0000"),
            total_amount=Decimal("100.0000"), amount_paid=Decimal("0.0000"),
            balance_due=Decimal("100.0000"),
        ))
    db.commit()
    return {
        "biz_a": biz_a.id, "biz_b": biz_b.id, "pr_id": pr.id, "payrun_id": payrun.id,
        "u_owner": u_owner, "h_owner": h_owner,
        "u_admin": u_admin, "h_admin": h_admin,
        "u_admin2": u_admin2, "h_admin2": h_admin2,
        "u_viewer": u_viewer, "h_viewer": h_viewer,
        "h_other": h_other,
    }


def test_wp47_full_lifecycle_sod_delegation_bi_and_wp46_gaps(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b, bb = env["biz_a"], env["biz_b"]
    ho, ha, ha2, hv, hx = env["h_owner"], env["h_admin"], env["h_admin2"], env["h_viewer"], env["h_other"]

    # 0. Viewer cannot create workflows or submit approvals
    assert client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={"code": "DENY", "name": "D", "module": "PROCUREMENT", "entity_type": "PURCHASE_REQUEST", "version": {"stages": [{"stage_order": 1, "stage_key": "S1", "name": "S1", "approver_roles": ["owner"]}]}},
        headers=hv,
    ).status_code == 403

    # 1. Invalid workflow (stage without approvers) rejected
    assert client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={"code": "BAD", "name": "Bad", "module": "PROCUREMENT", "entity_type": "PURCHASE_REQUEST", "version": {"stages": [{"stage_order": 1, "stage_key": "S1", "name": "Empty", "approver_roles": []}]}},
        headers=ho,
    ).status_code == 400

    # 2. Configure 2-stage PR workflow (Stage 1: admin, Stage 2: owner) & publish
    r_wf = client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={
            "code": "PR_MULTI",
            "name": "Multi-Stage PR Approval",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "publish_immediately": True,
            "version": {
                "sod_policy": "STRICT_DUAL_CONTROL",
                "escalation_hours": 24,
                "stages": [
                    {"stage_order": 1, "stage_key": "MGR", "name": "Manager Review", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["admin"], "due_hours": 12},
                    {"stage_order": 2, "stage_key": "EXEC", "name": "Executive Final", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["owner"], "due_hours": 24},
                ],
            },
        },
        headers=ho,
    )
    assert r_wf.status_code == 201, r_wf.text
    wf_id = r_wf.json()["id"]

    # Policy preview matches
    prev = client.post(f"/api/v1/approvals/{b}/workflows/preview", json={"module": "PROCUREMENT", "entity_type": "PURCHASE_REQUEST", "amount": "15000"}, headers=ha)
    assert prev.status_code == 200 and prev.json()["matched"] is True and prev.json()["workflow"]["code"] == "PR_MULTI"

    # 3. Submit real PurchaseRequest through module bridge
    assert client.post(f"/api/v1/approvals/{b}/instances", json={"entity_type": "PURCHASE_REQUEST", "entity_id": env["pr_id"], "use_source_record": True}, headers=hv).status_code == 403
    r_sub = client.post(
        f"/api/v1/approvals/{b}/instances",
        json={"entity_type": "PURCHASE_REQUEST", "entity_id": env["pr_id"], "use_source_record": True, "idempotency_key": "sub-pr-47-1"},
        headers=ha,
    )
    assert r_sub.status_code == 201, r_sub.text
    inst = r_sub.json()
    iid = inst["id"]
    assert inst["entity_ref"] == "PR-47-001"
    assert inst["gl_posted"] is False and inst["payment_executed"] is False
    # Duplicate active instance rejected
    assert client.post(f"/api/v1/approvals/{b}/instances", json={"entity_type": "PURCHASE_REQUEST", "entity_id": env["pr_id"], "use_source_record": True}, headers=ha).status_code == 409

    # 4. Creator (u_admin) cannot approve own PR (SoD violation!)
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"comment": "self"}, headers=ha).status_code == 403
    # Owner cannot skip Stage 1 (only admin role allowed on Stage 1!)
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"comment": "skip"}, headers=ho).status_code == 403

    # 5. Distinct admin2 approves Stage 1 w/ idempotency key; replay rejected 409!
    r_s1 = client.post(
        f"/api/v1/approvals/{b}/instances/{iid}/approve",
        json={"comment": "Stage 1 OK", "expected_transaction_version": 1, "idempotency_key": "app-s1-1"},
        headers=ha2,
    )
    assert r_s1.status_code == 200 and r_s1.json()["current_stage_order"] == 2
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"idempotency_key": "app-s1-1"}, headers=ha2).status_code == 409

    # 6. Material change invalidates Stage 1 approval & bumps transaction_version -> v2 (RETURNED)
    r_mc = client.post(
        f"/api/v1/approvals/{b}/instances/{iid}/material-change",
        json={"snapshot_json": {"estimated_total": "25000.0000"}, "amount": "25000.00", "comment": "Quantity increased"},
        headers=ha,
    )
    assert r_mc.status_code == 200
    assert r_mc.json()["status"] == "RETURNED" and r_mc.json()["transaction_version"] == 2

    # 7. Resubmit -> v3, approve through Stage 1 (admin2) & Stage 2 (owner)
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/resubmit", json={"comment": "Corrected"}, headers=ha).status_code == 200
    # Stale expected_transaction_version (v1) rejected 409
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"expected_transaction_version": 1}, headers=ha2).status_code == 409
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"expected_transaction_version": 3}, headers=ha2).status_code == 200
    # Duplicate approval on stage 2 / wrong role blocked
    r_s2 = client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"expected_transaction_version": 3, "comment": "Final OK"}, headers=ho)
    assert r_s2.status_code == 200 and r_s2.json()["status"] == "APPROVED"
    # Post-completion approval replay blocked 409
    assert client.post(f"/api/v1/approvals/{b}/instances/{iid}/approve", json={"comment": "again"}, headers=ho).status_code == 409

    # 8. Restricted evidence access check
    r_ev = client.post(f"/api/v1/approvals/{b}/instances/{iid}/evidence", json={"title": "Payroll Sheet", "restricted_role": "owner"}, headers=ho)
    assert r_ev.status_code == 201
    ev_id = r_ev.json()["id"]
    assert client.get(f"/api/v1/approvals/{b}/instances/{iid}/evidence/{ev_id}", headers=hv).status_code == 403
    assert client.get(f"/api/v1/approvals/{b}/instances/{iid}/evidence/{ev_id}", headers=ho).status_code == 200

    # 9. Immutable ApprovalDecision tamper protection
    dec_row = db.execute(select(ApprovalDecision).where(ApprovalDecision.instance_id == iid)).scalars().first()
    assert dec_row is not None
    dec_row.reason = "tampered"
    with pytest.raises(ApprovalDecisionImmutabilityError):
        db.flush()
    db.rollback()

    # 10. Delegation & circular delegation DFS guard + Payroll bridge & bank-editor SoD
    now = datetime.now(UTC)
    r_d1 = client.post(
        f"/api/v1/approvals/{b}/delegations",
        json={"delegator_user_id": env["u_owner"], "delegate_user_id": env["u_admin2"], "module": "HR", "starts_at": (now - timedelta(hours=1)).isoformat(), "ends_at": (now + timedelta(days=2)).isoformat()},
        headers=ho,
    )
    assert r_d1.status_code == 201
    # Cycle admin2 -> owner blocked!
    assert client.post(
        f"/api/v1/approvals/{b}/delegations",
        json={"delegator_user_id": env["u_admin2"], "delegate_user_id": env["u_owner"], "module": "HR", "starts_at": (now - timedelta(hours=1)).isoformat(), "ends_at": (now + timedelta(days=2)).isoformat()},
        headers=ho,
    ).status_code == 400
    # Configure Payroll workflow (owner final stage), submit real PayrollRun via bridge
    assert client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={"code": "PAY_STD", "name": "Payroll Final", "module": "HR", "entity_type": "PAYROLL_RUN", "publish_immediately": True, "version": {"sod_policy": "STRICT_DUAL_CONTROL", "stages": [{"stage_order": 1, "stage_key": "FIN", "name": "Final Payroll", "approver_roles": ["owner"]}]}},
        headers=ho,
    ).status_code == 201
    r_pay = client.post(f"/api/v1/approvals/{b}/instances", json={"entity_type": "PAYROLL_RUN", "entity_id": env["payrun_id"], "use_source_record": True}, headers=ha)
    assert r_pay.status_code == 201
    pay_iid = r_pay.json()["id"]
    # admin2 approves via active delegation from owner!
    r_del_app = client.post(f"/api/v1/approvals/{b}/instances/{pay_iid}/approve", json={"comment": "Delegated"}, headers=ha2)
    assert r_del_app.status_code == 200 and r_del_app.json()["status"] == "APPROVED"

    # Bank-detail editor SoD violation on PAYMENT_AUTHORIZATION
    assert client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={"code": "PAYMT", "name": "Payment Auth", "module": "FINANCE", "entity_type": "PAYMENT_AUTHORIZATION", "publish_immediately": True, "version": {"stages": [{"stage_order": 1, "stage_key": "AUTH", "name": "Pay Auth", "approver_roles": ["owner"]}]}},
        headers=ho,
    ).status_code == 201
    r_pm = client.post(f"/api/v1/approvals/{b}/instances", json={"entity_type": "PAYMENT_AUTHORIZATION", "entity_id": "pm-1", "entity_ref": "PM-1", "title": "Vendor Payout", "amount": "5000", "currency": "AED", "bank_editor_id": env["u_owner"]}, headers=ha)
    assert r_pm.status_code == 201
    pm_iid = r_pm.json()["id"]
    assert client.post(f"/api/v1/approvals/{b}/instances/{pm_iid}/approve", json={}, headers=ho).status_code == 403

    # Reject + Return + Cancel + Manual overdue escalation sweep
    r_rej_inst = client.post(f"/api/v1/approvals/{b}/instances", json={"entity_type": "PAYMENT_AUTHORIZATION", "entity_id": "pm-2", "entity_ref": "PM-2", "title": "Overdue Test", "amount": "100", "currency": "AED"}, headers=ha)
    pm2_id = r_rej_inst.json()["id"]
    row2 = db.get(ApprovalInstance, pm2_id)
    assert row2 is not None
    row2.due_at = datetime.now(UTC) - timedelta(hours=5)
    db.commit()
    sweep = client.post(f"/api/v1/approvals/{b}/escalate-overdue", headers=ho)
    assert sweep.status_code == 200 and pm2_id in sweep.json()["instance_ids"]
    # Reject requires comment
    assert client.post(f"/api/v1/approvals/{b}/instances/{pm2_id}/reject", json={}, headers=ho).status_code == 400
    assert client.post(f"/api/v1/approvals/{b}/instances/{pm2_id}/reject", json={"comment": "Denied"}, headers=ho).status_code == 200
    # Cancel does NOT count as completed approval
    assert client.post(f"/api/v1/approvals/{b}/instances/{pm_iid}/cancel", json={"comment": "Not needed"}, headers=ho).status_code == 200

    # 11. Cross-tenant isolation
    assert client.get(f"/api/v1/approvals/{b}/workflows", headers=hx).status_code == 403
    assert client.get(f"/api/v1/approvals/{b}/instances/{iid}", headers=hx).status_code == 403
    assert client.post(f"/api/v1/approvals/{b}/instances/{pm_iid}/approve", json={}, headers=hx).status_code == 403
    assert client.get(f"/api/v1/approvals/{bb}/bi/summary", headers=hx).status_code == 200

    # 12. Notification events are honestly RECORDED_NOT_DISPATCHED
    notifs = client.get(f"/api/v1/approvals/{b}/notifications", headers=ho).json()
    assert notifs and all(n["delivery_status"] == "RECORDED_NOT_DISPATCHED" for n in notifs)

    # 13. Approval BI summary excludes cancelled from approved_count
    bi_apv = client.get(f"/api/v1/bi/{b}/approvals", headers=ho).json()
    assert bi_apv["approved_count"] == 2  # PR + Payroll
    assert bi_apv["rejected_count"] == 1
    assert bi_apv["cancelled_count"] == 1
    assert bi_apv["pending_count"] == 0
    assert len(client.get(f"/api/v1/bi/{b}/metrics", headers=ho).json()) == 20

    # 14. WP-46 Gap #2/#4: SQL pagination on 55 invoices & export consistency
    dd_p1 = client.get(f"/api/v1/bi/{b}/drilldown/fin_ar_invoiced?page=1&page_size=20&currency=AED", headers=ho).json()
    dd_p2 = client.get(f"/api/v1/bi/{b}/drilldown/fin_ar_invoiced?page=2&page_size=20&currency=AED", headers=ho).json()
    assert dd_p1["total"] == 44  # 55 minus 11 USD
    assert len(dd_p1["items"]) == 20 and len(dd_p2["items"]) == 20
    assert not ({x["id"] for x in dd_p1["items"]} & {x["id"] for x in dd_p2["items"]})
    csv_aed = client.get(f"/api/v1/bi/{b}/reports/fin_ar_invoiced/export?currency=AED", headers=ho).text
    assert len([ln for ln in csv_aed.strip().splitlines() if ln]) == 45  # header + 44 AED rows

    # 15. Audit chain & ZERO GL postings
    auds = db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b)).scalars().all()
    assert len(auds) >= 10
    assert db.execute(select(JournalEntry)).scalars().all() == []
    assert wf_id
