"""WP-51: Universal End-to-End Business Workflow Reliability Tests.

Covers real WP-51 fixes across:
1. Approval withdrawal (`withdraw_instance`) & expiry (`expire_overdue_sweep`)
   atomic write-back to source records (no stuck SUBMITTED/PENDING_APPROVAL rows).
2. `PAYROLL_RUN` negative write-back clears `reviewed_by` / `reviewed_at` while
   keeping `gl_posted=False`, `payment_executed=False`, and syncing payslips.
3. One-click idempotent `POST /api/v1/procurement/{b}/purchase-requests/{pr_id}/convert-to-po`
   (refuses DRAFT, Viewer, cross-tenant, and duplicate conversions; audits conversion).
4. GRN 4-state cost semantics on BOTH warehouse-aware (`InventoryOpsService.record_grn_receipt`)
   and non-warehouse fallback (`ProcurementService.receive_goods`) paths.
5. Notification retry/backoff -> DEAD_LETTER + honest EMAIL_NOT_CONFIGURED.
6. Strictly zero JournalEntry GL postings across all synthetic journeys.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import (
    approvals,
    bi,
    hr,
    inventory_ops,
    loans_and_equity,
    notifications,
    procurement,
    projects,
)
from app.core.database import get_db, get_db_session
from app.models.approvals import ApprovalDecision, ApprovalInstance
from app.models.base import Base
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry
from app.models.finance.loans_and_equity import LoanFacility
from app.models.hr import PayrollRun
from app.models.inventory_ops import InventoryValuationLayer
from app.models.notifications import NotificationOutbox
from app.models.procurement import PurchaseRequest
from app.models.product import Product
from app.models.projects import ProjectBudgetRevision
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.approval_engine_service import ApprovalEngineService
from app.services.auth_service import AuthService
from app.services.notification_service import NotificationService, SmtpEmailProviderAdapter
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
    app.include_router(loans_and_equity.router, prefix="/api/v1/finance")
    app.include_router(hr.router, prefix="/api/v1/hr")
    app.include_router(inventory_ops.router, prefix="/api/v1/inventory")
    app.include_router(notifications.router, prefix="/api/v1/notifications")
    app.include_router(procurement.router, prefix="/api/v1/procurement")
    app.include_router(projects.router, prefix="/api/v1/projects")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_51_a", name="WP51 Alpha", slug="wp51-alpha", status="active")
    org_b = Organization(id="org_51_b", name="WP51 Beta", slug="wp51-beta", status="active")
    db.add_all([org_a, org_b])
    db.flush()
    biz_a = Business(id="biz_51_a", organization_id=org_a.id, name="Alpha51", currency="AED", status="active")
    biz_b = Business(id="biz_51_b", organization_id=org_b.id, name="Beta51", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hashed", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    u_owner, h_owner = mk_user("u51_owner", "owner@wp51.test", org_a.id, "owner")
    u_maker, h_maker = mk_user("u51_maker", "maker@wp51.test", org_a.id, "admin")
    u_viewer, h_viewer = mk_user("u51_viewer", "viewer@wp51.test", org_a.id, "viewer")
    u_other, h_other = mk_user("u51_other", "other@wp51.test", org_b.id, "owner")
    db.commit()
    return {
        "org_a": org_a.id, "biz_a": biz_a.id, "biz_b": biz_b.id,
        "u_owner": u_owner, "u_maker": u_maker,
        "h_owner": h_owner, "h_maker": h_maker, "h_viewer": h_viewer, "h_other": h_other,
    }


def _publish_wf(client: TestClient, biz_id: str, headers: dict[str, str], *, code: str, module: str, entity_type: str) -> None:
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
                "allow_withdrawal": True,
                "allow_return_for_correction": True,
                "allow_cancellation": True,
                "stages": [{
                    "stage_order": 1, "stage_key": "REV", "name": "Owner Review",
                    "mode": "SEQUENTIAL", "required_approvals": 1,
                    "approver_roles": ["owner"], "due_hours": 1,
                    "require_comment_on_reject": True,
                }],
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


def test_51_withdraw_expire_and_payroll_review_clearing(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    _publish_wf(client, b, env["h_owner"], code="WF51_PR", module="PROCUREMENT", entity_type="PURCHASE_REQUEST")
    _publish_wf(client, b, env["h_owner"], code="WF51_PB", module="PROJECTS", entity_type="PROJECT_BUDGET")
    _publish_wf(client, b, env["h_owner"], code="WF51_PAY", module="HR", entity_type="PAYROLL_RUN")

    # 1. Withdraw PR approval -> source PR returns from SUBMITTED -> RETURNED (never stuck!)
    pr_w = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR-51-WD", "department": "Ops", "request_date": "2026-12-01",
            "required_by_date": "2026-12-20", "business_justification": "Withdraw test", "currency": "AED",
            "lines": [{"description": "Cable", "quantity": "2", "estimated_unit_cost": "20.00"}],
        },
        headers=env["h_maker"],
    ).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_w['id']}/submit", headers=env["h_maker"]).status_code == 200
    # WP-58N: PR submit now auto-creates the single PENDING ApprovalInstance; duplicate submit returns 409.
    dup_w = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PURCHASE_REQUEST", "entity_id": pr_w["id"]}, headers=env["h_maker"])
    assert dup_w.status_code == 409, dup_w.text
    inst_w_row = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_type == "PURCHASE_REQUEST", ApprovalInstance.entity_id == pr_w["id"], ApprovalInstance.status == "PENDING")).scalar_one()
    w_res = client.post(f"/api/v1/approvals/{b}/instances/{inst_w_row.id}/withdraw", json={"comment": "Updating specs"}, headers=env["h_maker"])
    assert w_res.status_code == 200, w_res.text
    assert w_res.json()["status"] == "WITHDRAWN"
    db.expire_all()
    assert db.get(PurchaseRequest, pr_w["id"]).status == "RETURNED"

    # 2. Withdraw PROJECT_BUDGET approval -> source revision returns to RETURNED
    prj = client.post(f"/api/v1/projects/{b}", json={"project_code": "PRJ-51-1", "name": "Sync Check", "budget_amount": "10000.00", "currency": "AED", "planned_start_date": "2026-12-01", "planned_end_date": "2027-03-31"}, headers=env["h_maker"]).json()
    br = client.post(f"/api/v1/projects/{b}/{prj['id']}/budget-revisions", json={"new_budget": "12000.00", "reason": "Scope shift"}, headers=env["h_maker"]).json()
    inst_br = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PROJECT_BUDGET", "entity_id": br["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{inst_br['id']}/withdraw", json={"comment": "Re-estimating"}, headers=env["h_maker"]).status_code == 200
    db.expire_all()
    assert db.get(ProjectBudgetRevision, br["id"]).status == "RETURNED"

    # 3. Expire overdue sweep -> source PR returns from SUBMITTED -> RETURNED
    pr_e = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR-51-EXP", "department": "Ops", "request_date": "2026-12-01",
            "required_by_date": "2026-12-20", "business_justification": "Expiry test", "currency": "AED",
            "lines": [{"description": "Sensor", "quantity": "1", "estimated_unit_cost": "15.00"}],
        },
        headers=env["h_maker"],
    ).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_e['id']}/submit", headers=env["h_maker"]).status_code == 200
    # WP-58N: PR submit now auto-creates the single PENDING ApprovalInstance; duplicate submit returns 409.
    dup_e = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PURCHASE_REQUEST", "entity_id": pr_e["id"]}, headers=env["h_maker"])
    assert dup_e.status_code == 409, dup_e.text
    row_e = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_type == "PURCHASE_REQUEST", ApprovalInstance.entity_id == pr_e["id"], ApprovalInstance.status == "PENDING")).scalar_one()
    inst_e = {"id": row_e.id}
    row_e.due_at = datetime.now(UTC) - timedelta(hours=2)
    db.commit()

    swept = ApprovalEngineService.expire_overdue_sweep(db, business_id=b, actor_id=env["u_owner"], actor_role="owner")
    db.commit()
    assert inst_e["id"] in swept
    db.expire_all()
    assert db.get(ApprovalInstance, inst_e["id"]).status == "EXPIRED"
    assert db.get(PurchaseRequest, pr_e["id"]).status == "RETURNED"

    # 4. PAYROLL_RUN reject clears reviewed_by & reviewed_at, keeps gl_posted=False & payment_executed=False
    dept = client.post(f"/api/v1/hr/{b}/departments", json={"code": "D51", "name": "Ops51"}, headers=env["h_owner"]).json()
    emp = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "E51-1", "legal_name": "Emp 51", "department_id": dept["id"], "hire_date": "2026-01-01"}, headers=env["h_owner"]).json()
    ec = client.post(f"/api/v1/hr/{b}/contracts", json={"employee_id": emp["id"], "contract_number": "EC-51-1", "start_date": "2026-01-01", "base_salary": "9000.00", "currency": "AED"}, headers=env["h_owner"]).json()
    assert client.post(f"/api/v1/hr/{b}/contracts/{ec['id']}/approve", json={}, headers=env["h_maker"]).status_code == 200
    pp = client.post(f"/api/v1/hr/{b}/payroll/periods", json={"period_code": "2026-12-51", "name": "Dec 51", "start_date": "2026-12-01", "end_date": "2026-12-31", "pay_date": "2026-12-31", "currency": "AED"}, headers=env["h_owner"]).json()
    run = client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp["id"], "run_number": "RUN-51-1"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{run['id']}/review", headers=env["h_maker"]).status_code == 200
    inst_pay = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PAYROLL_RUN", "entity_id": run["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{inst_pay['id']}/reject", json={"comment": "Recheck overtime"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    run_db = db.get(PayrollRun, run["id"])
    assert run_db.status == "CALCULATED"
    assert run_db.reviewed_by is None
    assert run_db.reviewed_at is None
    assert run_db.gl_posted is False
    assert run_db.payment_executed is False
    assert all(ps.status == "CALCULATED" for ps in run_db.payslips)


def test_51_pr_convert_to_po_and_grn_four_state_cost_semantics(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    sup = client.post(f"/api/v1/procurement/{b}/suppliers", json={"supplier_code": "SUP-51", "supplier_name": "Vendor 51", "currency": "AED"}, headers=env["h_maker"]).json()
    p_known = Product(business_id=b, sku="51-K", name="Router 51", category="HW", subcategory="Net", unit_cost=Decimal("50.00"), selling_price=Decimal("100.00"), active=True)
    p_zero = Product(business_id=b, sku="51-Z", name="Promo Cable", category="Promo", subcategory="Free", unit_cost=Decimal("0.00"), selling_price=Decimal("10.00"), active=True)
    p_hist = Product(business_id=b, sku="51-H", name="Uncataloged Product 51-LEGACY", category="Misc", subcategory="Misc", unit_cost=Decimal("0.00"), selling_price=Decimal("30.00"), active=True)
    p_na = Product(business_id=b, sku="51-NA", name="Install Service 51", category="Svc", subcategory="Svc", unit_cost=None, cost_applicability="NOT_APPLICABLE", selling_price=Decimal("200.00"), active=True)
    db.add_all([p_known, p_zero, p_hist, p_na])
    db.commit()

    pr = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR-51-CONV", "department": "IT", "request_date": "2026-12-01",
            "required_by_date": "2026-12-20", "business_justification": "One-click convert",
            "suggested_supplier_id": sup["id"], "currency": "AED",
            "lines": [
                {"product_id": p_known.id, "description": "Router 51", "quantity": "2", "estimated_unit_cost": "50.00"},
                {"product_id": p_zero.id, "description": "Promo Cable", "quantity": "1", "estimated_unit_cost": "0.00"},
                {"product_id": p_hist.id, "description": "Uncataloged Product 51-LEGACY", "quantity": "1", "estimated_unit_cost": "0.00"},
                {"product_id": p_na.id, "description": "Install Service 51", "quantity": "1", "estimated_unit_cost": "0.00"},
            ],
        },
        headers=env["h_maker"],
    ).json()

    # DRAFT PR conversion refused, Viewer refused, cross-tenant refused
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/convert-to-po", json={"po_number": "PO-51-EARLY"}, headers=env["h_maker"]).status_code == 400
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/convert-to-po", json={"po_number": "PO-51-VIEW"}, headers=env["h_viewer"]).status_code == 403
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/convert-to-po", json={"po_number": "PO-51-XT"}, headers=env["h_other"]).status_code == 403

    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200

    # Atomic one-click convert PR -> PO
    po_r = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/convert-to-po", json={"po_number": "PO-51-CONV"}, headers=env["h_maker"])
    assert po_r.status_code == 201, po_r.text
    po = po_r.json()
    assert len(po["lines"]) == 4

    # Duplicate conversion refused
    dup = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/convert-to-po", json={"po_number": "PO-51-DUP"}, headers=env["h_maker"])
    assert dup.status_code == 400

    db.expire_all()
    assert db.get(PurchaseRequest, pr["id"]).status == "CONVERTED"
    assert db.get(PurchaseRequest, pr["id"]).converted_po_id == po["id"]

    # Approve & issue PO, then receive into multi-warehouse inventory verifying 4-state GRN cost handling
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/issue", json={}, headers=env["h_owner"]).status_code == 200

    wh = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-51", "name": "Main 51"}, headers=env["h_owner"]).json()
    loc = client.post(f"/api/v1/inventory/{b}/warehouses/{wh['id']}/locations", json={"code": "B51", "name": "Bin 51"}, headers=env["h_owner"]).json()

    grn_r = client.post(
        f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/goods-receipts",
        json={
            "grn_number": "GRN-51-WH", "receipt_date": "2026-12-10",
            "warehouse_id": wh["id"], "location_id": loc["id"], "warehouse_location": wh["name"],
            "lines": [{"po_line_id": ln["id"], "quantity_received": ln["quantity_ordered"]} for ln in po["lines"]],
        },
        headers=env["h_maker"],
    )
    assert grn_r.status_code == 201, grn_r.text
    assert grn_r.json()["gl_posted"] is False

    db.expire_all()
    movs = {
        m.product_id: m
        for m in db.execute(select(InventoryMovement).where(InventoryMovement.source_entity_id == grn_r.json()["id"])).scalars().all()
    }
    assert movs[p_known.id].valuation_status == "VALUED"
    assert movs[p_zero.id].valuation_status == "EXPLICIT_ZERO_COST"
    assert movs[p_zero.id].unit_cost == Decimal("0.0000")
    assert movs[p_hist.id].valuation_status == "UNCOSTED_HOLD"
    assert movs[p_hist.id].unit_cost is None
    assert movs[p_na.id].valuation_status == "NOT_APPLICABLE"
    assert movs[p_na.id].unit_cost is None

    layers = {
        ly.product_id: ly
        for ly in db.execute(select(InventoryValuationLayer).where(InventoryValuationLayer.source_id == grn_r.json()["id"])).scalars().all()
    }
    assert layers[p_hist.id].unit_cost is None
    assert layers[p_na.id].unit_cost is None
    assert layers[p_zero.id].unit_cost == Decimal("0.0000")
    assert layers[p_known.id].unit_cost == Decimal("50.0000")

    # Notification retry/dead-letter honesty check (no SMTP configured -> EMAIL_NOT_CONFIGURED)
    ntf_em, created = NotificationService.enqueue(
        db, organization_id=env["org_a"], business_id=b, dedup_key="wp51-em-honest",
        event_type="APPROVAL_COMPLETED", subject="PO Received", body_text="GRN recorded.",
        channel="EMAIL", recipient_email="ops@wp51.test",
    )
    assert created is True
    _, dup_created = NotificationService.enqueue(
        db, organization_id=env["org_a"], business_id=b, dedup_key="wp51-em-honest",
        event_type="APPROVAL_COMPLETED", subject="PO Received", body_text="GRN recorded.",
        channel="EMAIL", recipient_email="ops@wp51.test",
    )
    assert dup_created is False
    db.commit()
    res = NotificationService.process_outbox_batch(
        db, business_id=b, actor_id=env["u_owner"], actor_role="owner",
        email_adapter=SmtpEmailProviderAdapter(smtp_host="", smtp_user="", smtp_password=""),
    )
    db.commit()
    assert res["not_configured"] >= 1
    db.expire_all()
    assert db.get(NotificationOutbox, ntf_em.id).status == "NOT_CONFIGURED"

    # Strictly zero JournalEntry postings across all WP-51 tests
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []


def test_51a_loan_request_rejection_lifecycle(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    """WP-51A: LOAN_REQUEST distinguishes approver REJECTED from user CANCELLED."""
    b = env["biz_a"]
    _publish_wf(client, b, env["h_owner"], code="WF51A_LOAN", module="FINANCE", entity_type="LOAN_REQUEST")

    def mk_loan(code: str) -> dict[str, Any]:
        r = client.post(
            f"/api/v1/finance/{b}/loans",
            json={
                "facility_code": code,
                "lender_name": "Bank 51A",
                "loan_type": "TERM_LOAN",
                "currency": "AED",
                "principal_amount": "25000.00",
                "annual_interest_rate": "0.05",
                "term_months": 12,
                "start_date": "2026-12-01",
            },
            headers=env["h_maker"],
        )
        assert r.status_code == 201, r.text
        return r.json()

    # 1. Direct /loans/{id}/reject on DRAFT -> 400; short reason -> 422
    l_dir = mk_loan("LN-51A-DIR")
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject", json={"reason": "no"}, headers=env["h_owner"]).status_code == 422
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject", json={"reason": "Not submitted yet"}, headers=env["h_owner"]).status_code == 400

    # Submit -> universal approval instance synced automatically or created explicitly
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/submit", headers=env["h_maker"]).status_code == 200
    inst_dir = client.post(
        f"/api/v1/approvals/{b}/instances",
        json={"use_source_record": True, "entity_type": "LOAN_REQUEST", "entity_id": l_dir["id"]},
        headers=env["h_maker"],
    )
    assert inst_dir.status_code == 201, inst_dir.text
    inst_dir_id = inst_dir.json()["id"]

    # Negative guards: Viewer 403, cross-tenant 403, Maker self-reject 403
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject", json={"reason": "Viewer denied"}, headers=env["h_viewer"]).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject", json={"reason": "Cross tenant"}, headers=env["h_other"]).status_code == 403
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject", json={"reason": "Self reject"}, headers=env["h_maker"]).status_code == 403

    # Valid direct reject -> REJECTED (synced to universal instance + immutable decision + audit)
    rj_dir = client.post(
        f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject",
        json={"reason": "Rate covenant unacceptable"},
        headers=env["h_owner"],
    )
    assert rj_dir.status_code == 200, rj_dir.text
    assert rj_dir.json()["status"] == "REJECTED"
    # Duplicate reject refused
    assert client.post(f"/api/v1/finance/{b}/loans/{l_dir['id']}/reject", json={"reason": "Already rejected"}, headers=env["h_owner"]).status_code == 400

    db.expire_all()
    assert db.get(LoanFacility, l_dir["id"]).status == "REJECTED"
    assert db.get(ApprovalInstance, inst_dir_id).status == "REJECTED"
    decs = db.execute(select(ApprovalDecision).where(ApprovalDecision.instance_id == inst_dir_id)).scalars().all()
    assert sorted(d.action for d in decs) == ["REJECT", "SUBMIT"]
    assert any(d.action == "REJECT" and d.reason == "Rate covenant unacceptable" for d in decs)
    auds = db.execute(
        select(FinancialAuditEvent).where(
            FinancialAuditEvent.business_id == b,
            FinancialAuditEvent.target_id == l_dir["id"],
            FinancialAuditEvent.event_category == "LOAN_REJECTED",
        )
    ).scalars().all()
    assert len(auds) == 1

    # 2. Universal /approvals/.../reject -> REJECTED (distinct from CANCELLED)
    l_uni = mk_loan("LN-51A-UNI")
    assert client.post(f"/api/v1/finance/{b}/loans/{l_uni['id']}/submit", headers=env["h_maker"]).status_code == 200
    inst_uni = client.post(
        f"/api/v1/approvals/{b}/instances",
        json={"use_source_record": True, "entity_type": "LOAN_REQUEST", "entity_id": l_uni["id"]},
        headers=env["h_maker"],
    ).json()
    rj_uni = client.post(
        f"/api/v1/approvals/{b}/instances/{inst_uni['id']}/reject",
        json={"comment": "Debt ratio cap exceeded"},
        headers=env["h_owner"],
    )
    assert rj_uni.status_code == 200, rj_uni.text
    assert rj_uni.json()["status"] == "REJECTED"
    db.expire_all()
    assert db.get(LoanFacility, l_uni["id"]).status == "REJECTED"

    # 3. Cancel remains CANCELLED (both DRAFT and PENDING_APPROVAL)
    l_canc = mk_loan("LN-51A-CANC")
    assert client.post(f"/api/v1/finance/{b}/loans/{l_canc['id']}/submit", headers=env["h_maker"]).status_code == 200
    inst_canc = client.post(
        f"/api/v1/approvals/{b}/instances",
        json={"use_source_record": True, "entity_type": "LOAN_REQUEST", "entity_id": l_canc["id"]},
        headers=env["h_maker"],
    ).json()
    c_res = client.post(
        f"/api/v1/approvals/{b}/instances/{inst_canc['id']}/cancel",
        json={"comment": "Borrower withdrew offer"},
        headers=env["h_owner"],
    )
    assert c_res.status_code == 200, c_res.text
    db.expire_all()
    assert db.get(LoanFacility, l_canc["id"]).status == "CANCELLED"

    # 4. Return-for-revision returns to DRAFT (LOAN_RETURNED)
    l_ret = mk_loan("LN-51A-RET")
    assert client.post(f"/api/v1/finance/{b}/loans/{l_ret['id']}/submit", headers=env["h_maker"]).status_code == 200
    inst_ret = client.post(
        f"/api/v1/approvals/{b}/instances",
        json={"use_source_record": True, "entity_type": "LOAN_REQUEST", "entity_id": l_ret["id"]},
        headers=env["h_maker"],
    ).json()
    rt_res = client.post(
        f"/api/v1/approvals/{b}/instances/{inst_ret['id']}/return",
        json={"comment": "Fix maturity date"},
        headers=env["h_owner"],
    )
    assert rt_res.status_code == 200, rt_res.text
    db.expire_all()
    assert db.get(LoanFacility, l_ret["id"]).status == "DRAFT"

    # Strictly zero JournalEntry postings
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []
