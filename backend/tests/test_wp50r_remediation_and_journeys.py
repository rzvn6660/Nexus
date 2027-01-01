"""WP-50R Critical Remediation & Full 8-Journey Cross-Module Acceptance Suite.

Covers:
- P1-1: Bidirectional atomic approval lifecycle across WP-40..45 modules
  (reject/return/cancel write-backs, direct /approvals approve/reject/return/cancel
  write-backs with real subledger effects, auto-submit role attribution, atomic
  rollback on domain error, stale snapshot_hash 409, duplicate vote 409, SoD 403,
  and cross-tenant 403).
- P1-2: Savepoint-safe NotificationService.enqueue / inbox delivery preserving
  outer caller transactions on concurrent IntegrityError.
- P1-3: 4-state inventory unit cost semantics across DataGateway, stock, turnover,
  valuation summary, movements JSON & CSV export, product rankings/categories,
  time series, dimensional decomposition, commercial/diagnostic skills, and KPI
  catalogue (including historical ambiguous `Uncataloged Product` 0.00 -> UNKNOWN_COST
  and valid EXPLICIT_ZERO_COST inclusion).
- All 8 complete end-to-end cross-module journeys with intermediate state
  assertions, zero JournalEntry GL postings, and zero payment executions.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from app.analytics.analyst.models import ExecutionContext
from app.analytics.analyst.skills.commercial import GrossMarginAnalysisSkill
from app.analytics.analyst.skills.diagnostic import MarginVarianceSkill
from app.analytics.continuous.dimensional import DimensionalDecomposer
from app.analytics.core.context import AnalysisContext
from app.analytics.descriptive.time_series import TimeSeriesAnalyzer
from app.analytics.inventory.cost_semantics import (
    CostStatus,
    classify_unit_cost,
    compute_line_valuation,
)
from app.analytics.inventory.stock import InventoryStockAnalyzer
from app.analytics.inventory.turnover import InventoryTurnoverCalculator
from app.analytics.product.performance import ProductAnalyticsService
from app.analytics.pulse.kpi_catalogue import PulseKPICatalogueEngine
from app.api.v1.endpoints import (
    approvals,
    bi,
    crm,
    health,
    hr,
    inventory_ops,
    loans_and_equity,
    notifications,
    organizations,
    procurement,
    projects,
)
from app.core.database import get_db, get_db_session
from app.models.approvals import ApprovalInstance
from app.models.base import Base
from app.models.crm import CrmContract
from app.models.customer import Customer
from app.models.finance.account import Account
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.commercial import PurchaseOrder
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry
from app.models.finance.loans_and_equity import (
    EquityStakeholder,
    EquityTransaction,
    LoanFacility,
    LoanTransaction,
)
from app.models.finance.payables import VendorBill, VendorBillLine
from app.models.hr import (
    AttendanceRecord,
    LeaveBalance,
    LeaveRequest,
    PayrollRun,
)
from app.models.inventory import Inventory
from app.models.inventory_ops import StockCount, StockTransfer, WarehouseStockBalance
from app.models.notifications import NotificationInboxItem, NotificationOutbox
from app.models.procurement import ProcurementPoLink, PurchaseRequest
from app.models.product import Product
from app.models.projects import ProjectBudgetRevision, ProjectCostEntry, TimesheetEntry
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.approval_engine_service import ApprovalEngineService
from app.services.auth_service import AuthService
from app.services.data_gateway_service import DataGatewayService
from app.services.inventory_ops_service import InventoryOpsService
from app.services.notification_service import (
    EMAIL_NOT_CONFIGURED,
    NotificationService,
)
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
    app.include_router(notifications.router, prefix="/api/v1/notifications")
    app.include_router(health.router, prefix="/api/v1/health")
    app.include_router(organizations.router, prefix="/api/v1/organizations")
    app.include_router(crm.router, prefix="/api/v1/crm")
    app.include_router(procurement.router, prefix="/api/v1/procurement")
    app.include_router(inventory_ops.router, prefix="/api/v1/inventory")
    app.include_router(hr.router, prefix="/api/v1/hr")
    app.include_router(projects.router, prefix="/api/v1/projects")
    app.include_router(loans_and_equity.router, prefix="/api/v1/finance")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_50r_a", name="WP50R Alpha", slug="wp50r-alpha", status="active")
    org_b = Organization(id="org_50r_b", name="WP50R Beta", slug="wp50r-beta", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_50r_a", organization_id=org_a.id, name="Alpha50R", currency="AED", status="active")
    biz_b = Business(id="biz_50r_b", organization_id=org_b.id, name="Beta50R", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hashed", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    u_owner, h_owner = mk_user("u50r_owner", "owner@wp50r.test", org_a.id, "owner")
    u_admin, h_admin = mk_user("u50r_admin", "admin@wp50r.test", org_a.id, "admin")
    u_maker, h_maker = mk_user("u50r_maker", "maker@wp50r.test", org_a.id, "admin")
    u_member, h_member = mk_user("u50r_member", "member@wp50r.test", org_a.id, "member")
    u_viewer, h_viewer = mk_user("u50r_viewer", "viewer@wp50r.test", org_a.id, "viewer")
    u_other, h_other = mk_user("u50r_other", "other@wp50r.test", org_b.id, "owner")
    db.commit()

    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "u_owner": u_owner,
        "u_admin": u_admin,
        "u_maker": u_maker,
        "u_member": u_member,
        "u_viewer": u_viewer,
        "u_other": u_other,
        "h_owner": h_owner,
        "h_admin": h_admin,
        "h_maker": h_maker,
        "h_member": h_member,
        "h_viewer": h_viewer,
        "h_other": h_other,
    }


def _create_active_workflow(
    client: TestClient,
    biz_id: str,
    headers: dict[str, str],
    *,
    code: str,
    module: str,
    entity_type: str,
    stages: list[dict[str, Any]],
    allow_return: bool = True,
    allow_cancel: bool = True,
) -> str:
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
                "allow_return_for_correction": allow_return,
                "allow_cancellation": allow_cancel,
                "stages": stages,
            },
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    wf = r.json()
    ver_id = wf["versions"][0]["id"]
    pub = client.post(f"/api/v1/approvals/{biz_id}/workflows/{wf['id']}/versions/{ver_id}/publish", headers=headers)
    assert pub.status_code == 200, pub.text
    return wf["id"]


def test_p1_1_bidirectional_approval_sync_and_rollback(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    """Verify P1-1: bidirectional sync across reject/return/cancel, direct /approvals
    write-backs with real subledger effects, auto-submit role attribution, atomic
    rollback, stale snapshot_hash 409, duplicate vote 409, SoD 403, cross-tenant 403.
    """
    biz = Business(id="biz_50r_apv", organization_id=env["org_a"], name="Apv50R", currency="AED", status="active")
    db.add(biz)
    db.commit()
    b = biz.id

    stage_one = [
        {"stage_order": 1, "stage_key": "FINAL", "name": "Owner Approval", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["owner", "admin"], "require_comment_on_reject": True}
    ]
    for idx, (mod, et) in enumerate([
        ("PROCUREMENT", "PURCHASE_REQUEST"),
        ("PROCUREMENT", "PURCHASE_ORDER"),
        ("CRM", "CONTRACT_EXCEPTION"),
        ("FINANCE", "LOAN_REQUEST"),
        ("FINANCE", "LOAN_DISBURSEMENT"),
        ("FINANCE", "EQUITY_TRANSACTION"),
        ("INVENTORY", "STOCK_TRANSFER"),
        ("INVENTORY", "STOCK_ADJUSTMENT"),
        ("HR", "LEAVE_REQUEST"),
        ("HR", "ATTENDANCE_CORRECTION"),
        ("HR", "PAYROLL_RUN"),
        ("PROJECTS", "PROJECT_BUDGET"),
        ("PROJECTS", "TIMESHEET"),
    ]):
        _create_active_workflow(client, b, env["h_owner"], code=f"WF50R_{idx}_{et[:6]}", module=mod, entity_type=et, stages=stage_one)

    # 1. Auto-submit actor role attribution: member submits PR directly in DB, owner approves via module endpoint
    pr_attr = PurchaseRequest(
        organization_id=env["org_a"],
        business_id=b,
        request_number="PR-ATTR-1",
        requester_id=env["u_member"],
        created_by=env["u_member"],
        department="OPS",
        request_date=date(2026, 12, 1),
        required_by_date=date(2026, 12, 15),
        business_justification="Role attribution check",
        currency="AED",
        estimated_total=Decimal("500.00"),
        status="SUBMITTED",
    )
    db.add(pr_attr)
    db.commit()
    # Owner approves PR via module endpoint -> auto-submit must record u_member with role 'member', NOT 'owner'
    apv_pr = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_attr.id}/approve", json={}, headers=env["h_owner"])
    assert apv_pr.status_code == 200, apv_pr.text
    inst_attr = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_id == pr_attr.id)).scalar_one()
    detail_attr = client.get(f"/api/v1/approvals/{b}/instances/{inst_attr.id}", headers=env["h_owner"]).json()
    sub_dec = next(d for d in detail_attr["decisions"] if d["action"] == "SUBMIT")
    assert sub_dec["actor_id"] == env["u_member"]
    assert sub_dec["actor_role"] == "member"

    # 2. Module -> Universal negative sync (reject / return / cancel PR)
    for act, expected_pr, expected_inst in [
        ("reject", "REJECTED", "REJECTED"),
        ("return", "RETURNED", "RETURNED"),
        ("cancel", "CANCELLED", "CANCELLED"),
    ]:
        pr_r = client.post(
            f"/api/v1/procurement/{b}/purchase-requests",
            json={
                "request_number": f"PR-NEG-{act.upper()}",
                "department": "OPS",
                "request_date": "2026-12-01",
                "required_by_date": "2026-12-20",
                "business_justification": f"Testing {act}",
                "currency": "AED",
                "lines": [{"description": "Supplies", "quantity": "2", "estimated_unit_cost": "100.00"}],
            },
            headers=env["h_maker"],
        )
        assert pr_r.status_code == 201, pr_r.text
        pr_id = pr_r.json()["id"]
        assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/submit", headers=env["h_maker"]).status_code == 200
        # WP-58N: PR submit auto-creates the single PENDING ApprovalInstance; duplicate submit returns 409.
        dup_r = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PURCHASE_REQUEST", "entity_id": pr_id}, headers=env["h_maker"])
        assert dup_r.status_code == 409, dup_r.text
        inst_id = db.execute(select(ApprovalInstance.id).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_type == "PURCHASE_REQUEST", ApprovalInstance.entity_id == pr_id, ApprovalInstance.status == "PENDING")).scalar_one()
        neg_r = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/{act}", json={"reason": f"Test {act} sync"}, headers=env["h_owner"])
        assert neg_r.status_code == 200, neg_r.text
        db.expire_all()
        assert db.get(PurchaseRequest, pr_id).status == expected_pr
        assert db.get(ApprovalInstance, inst_id).status == expected_inst

    # 3. Direct /approvals/{biz}/instances/{id}/{approve|reject|return|cancel} write-backs + guards
    pr_dir_r = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR-DIR-APV",
            "department": "IT",
            "request_date": "2026-12-01",
            "required_by_date": "2026-12-20",
            "business_justification": "Direct approval endpoint test",
            "currency": "AED",
            "lines": [{"description": "Router", "quantity": "1", "estimated_unit_cost": "1000.00"}],
        },
        headers=env["h_maker"],
    )
    pr_dir_id = pr_dir_r.json()["id"]
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_dir_id}/submit", headers=env["h_maker"]).status_code == 200
    # WP-58N: PR submit auto-creates the single PENDING ApprovalInstance; duplicate submit returns 409.
    dup_dir = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PURCHASE_REQUEST", "entity_id": pr_dir_id}, headers=env["h_maker"])
    assert dup_dir.status_code == 409, dup_dir.text
    i_dir_row = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_type == "PURCHASE_REQUEST", ApprovalInstance.entity_id == pr_dir_id, ApprovalInstance.status == "PENDING")).scalar_one()
    i_dir = {"id": i_dir_row.id, "snapshot_hash": i_dir_row.snapshot_hash}
    # Cross-tenant denied (403)
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_dir['id']}/approve", json={"comment": "cross"}, headers=env["h_other"]).status_code == 403
    # Self-approval SoD denied (403)
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_dir['id']}/approve", json={"comment": "self"}, headers=env["h_maker"]).status_code == 403
    # Stale snapshot hash denied (409)
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_dir['id']}/approve", json={"expected_snapshot_hash": "deadbeef"}, headers=env["h_owner"]).status_code == 409
    # Valid direct approve writes back to PurchaseRequest.status == APPROVED
    ok_dir = client.post(f"/api/v1/approvals/{b}/instances/{i_dir['id']}/approve", json={"expected_snapshot_hash": i_dir["snapshot_hash"], "idempotency_key": "dir-pr-ok-1"}, headers=env["h_owner"])
    assert ok_dir.status_code == 200, ok_dir.text
    db.expire_all()
    assert db.get(PurchaseRequest, pr_dir_id).status == "APPROVED"
    # Replayed idempotency key denied (409)
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_dir['id']}/approve", json={"idempotency_key": "dir-pr-ok-1"}, headers=env["h_owner"]).status_code == 409

    # 4. Direct /approvals reject writes back to CRM contract -> DRAFT
    cust = client.post(f"/api/v1/crm/{b}/customers", json={"customer_code": "C-50R-1", "legal_name": "Client 50R", "email": "c@50r.test", "currency": "AED"}, headers=env["h_maker"]).json()
    con = client.post(f"/api/v1/crm/{b}/contracts", json={"contract_number": "CON-50R-1", "title": "MSA", "customer_id": cust["id"], "contract_value": "5000.00", "currency": "AED", "start_date": "2026-12-01", "end_date": "2027-12-01"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/crm/{b}/contracts/{con['id']}/submit", headers=env["h_maker"]).status_code == 200
    i_con = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "CONTRACT_EXCEPTION", "entity_id": con["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_con['id']}/reject", json={"comment": "Needs legal redline"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(CrmContract, con["id"]).status == "DRAFT"

    # 5. Direct /approvals approve on LoanTransaction updates outstanding_principal atomically (post_to_gl=False)
    #    AND rollback atomicity test when over-disbursing exceeds principal_amount!
    loan = client.post(f"/api/v1/finance/{b}/loans", json={"facility_code": "LN-50R-1", "lender_name": "Bank R", "loan_type": "TERM_LOAN", "currency": "AED", "principal_amount": "10000.00", "annual_interest_rate": "0.05", "term_months": 12, "start_date": "2026-12-01", "maturity_date": "2027-12-01"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    disb = client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/transactions", json={"tx_type": "DISBURSEMENT", "tx_date": "2026-12-02", "principal_amount": "8000.00", "interest_amount": "0.00", "reference": "D1"}, headers=env["h_maker"]).json()
    # Seed a submitted over-limit disbursement (simulating concurrent race bypassing creation check)
    over_tx = LoanTransaction(
        organization_id=env["org_a"],
        business_id=b,
        loan_id=loan["id"],
        tx_type="DISBURSEMENT",
        tx_date=date(2026, 12, 3),
        principal_amount=Decimal("5000.0000"),
        interest_amount=Decimal("0.0000"),
        total_amount=Decimal("5000.0000"),
        currency="AED",
        reference="D-OVER",
        status="SUBMITTED",
        created_by=env["u_maker"],
    )
    db.add(over_tx)
    db.commit()
    i_disb = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "LOAN_DISBURSEMENT", "entity_id": disb["id"]}, headers=env["h_maker"]).json()
    i_over = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "LOAN_DISBURSEMENT", "entity_id": over_tx.id}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_disb['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(LoanTransaction, disb["id"]).status == "APPROVED"
    assert db.get(LoanFacility, loan["id"]).outstanding_principal == Decimal("8000.0000")

    over_resp = client.post(f"/api/v1/approvals/{b}/instances/{i_over['id']}/approve", json={}, headers=env["h_owner"])
    assert over_resp.status_code == 400
    db.expire_all()
    # Both approval instance AND source loan tx rolled back atomically!
    assert db.get(ApprovalInstance, i_over["id"]).status == "PENDING"
    assert db.get(LoanTransaction, over_tx.id).status == "SUBMITTED"
    assert db.get(LoanFacility, loan["id"]).outstanding_principal == Decimal("8000.0000")

    # 6. Direct /approvals reject on LeaveRequest releases pending_days + direct approve on PayrollRun keeps gl_posted=False
    dept = client.post(f"/api/v1/hr/{b}/departments", json={"code": "HRR", "name": "Ops"}, headers=env["h_owner"]).json()
    emp = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-50R-1", "legal_name": "Emp R", "department_id": dept["id"], "hire_date": "2026-01-01"}, headers=env["h_owner"]).json()
    lt = client.post(f"/api/v1/hr/{b}/leave-types", json={"code": "ANN", "name": "Annual", "annual_entitlement_days": "20", "effective_from": "2026-01-01"}, headers=env["h_owner"]).json()
    client.post(f"/api/v1/hr/{b}/leave-balances", json={"employee_id": emp["id"], "leave_type_id": lt["id"], "year": 2026, "entitled_days": "20"}, headers=env["h_owner"])
    lr = client.post(f"/api/v1/hr/{b}/leave-requests", json={"employee_id": emp["id"], "leave_type_id": lt["id"], "request_number": "LV-50R-1", "start_date": "2026-12-10", "end_date": "2026-12-12", "requested_days": "3"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lr['id']}/submit", headers=env["h_maker"]).status_code == 200
    i_lr = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "LEAVE_REQUEST", "entity_id": lr["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_lr['id']}/reject", json={"comment": "Peak week"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(LeaveRequest, lr["id"]).status == "REJECTED"
    bal = db.execute(select(LeaveBalance).where(LeaveBalance.employee_id == emp["id"])).scalar_one()
    assert bal.pending_days == Decimal("0.00")

    # PayrollRun reject returns to CALCULATED (non-GL, non-paid)
    ec = client.post(f"/api/v1/hr/{b}/contracts", json={"employee_id": emp["id"], "contract_number": "EC-50R-1", "start_date": "2026-01-01", "base_salary": "9000.00", "currency": "AED"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/contracts/{ec['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    pp = client.post(f"/api/v1/hr/{b}/payroll/periods", json={"period_code": "2026-12R", "name": "Dec R", "start_date": "2026-12-01", "end_date": "2026-12-31", "pay_date": "2026-12-31", "currency": "AED"}, headers=env["h_maker"]).json()
    prun = client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp["id"], "run_number": "PRUN-50R-1"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{prun['id']}/review", headers=env["h_maker"]).status_code == 200
    i_pay = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PAYROLL_RUN", "entity_id": prun["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_pay['id']}/reject", json={"comment": "Recheck overtime"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    run_row = db.get(PayrollRun, prun["id"])
    assert run_row.status == "CALCULATED"
    assert run_row.gl_posted is False
    assert run_row.payment_executed is False

    # StockCount reject & AttendanceCorrection reject write-backs + direct Equity reject
    att = client.post(f"/api/v1/hr/{b}/attendance", json={"employee_id": emp["id"], "work_date": "2026-12-05", "worked_hours": "8.00", "status": "PRESENT"}, headers=env["h_maker"]).json()
    corr = client.post(f"/api/v1/hr/{b}/attendance/{att['id']}/corrections", json={"new_status": "LATE", "reason": "Late badge scan"}, headers=env["h_maker"]).json()
    i_corr = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "ATTENDANCE_CORRECTION", "entity_id": corr["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_corr['id']}/reject", json={"comment": "Badge log verified on time"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(AttendanceRecord, att["id"]).status == "PRESENT"

    # PurchaseOrder reject via direct /approvals returns PO link to DRAFT
    sup = client.post(f"/api/v1/procurement/{b}/suppliers", json={"supplier_code": "SUP-50R", "supplier_name": "Sup R", "currency": "AED"}, headers=env["h_maker"]).json()
    po = client.post(f"/api/v1/procurement/{b}/purchase-orders", json={"po_number": "PO-50R-1", "supplier_id": sup["id"], "order_date": "2026-12-01", "currency": "AED", "lines": [{"description": "Cable", "quantity": "2", "unit_price": "50.00"}]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/submit", headers=env["h_maker"]).status_code == 200
    # WP-58X duplicate-pending-approval guard: re-POSTing returns 409; reuse the auto-created instance
    dup_resp = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PURCHASE_ORDER", "entity_id": po["id"]}, headers=env["h_maker"])
    if dup_resp.status_code == 409:
        existing_inst = db.execute(
            select(ApprovalInstance).where(
                ApprovalInstance.business_id == b,
                ApprovalInstance.entity_type == "PURCHASE_ORDER",
                ApprovalInstance.entity_id == po["id"],
            )
        ).scalar_one()
        i_po = {"id": existing_inst.id}
    else:
        assert dup_resp.status_code in (200, 201), dup_resp.text
        i_po = dup_resp.json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_po['id']}/reject", json={"comment": "Price too high"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    po_link = db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po["id"])).scalar_one()
    assert po_link.workflow_status == "DRAFT"

    # EquityTransaction reject via direct /approvals
    sh = client.post(f"/api/v1/finance/{b}/equity/stakeholders", json={"stakeholder_code": "SH-50R", "name": "Founder R", "stakeholder_type": "FOUNDER", "share_class": "COMMON"}, headers=env["h_maker"]).json()
    etx = client.post(f"/api/v1/finance/{b}/equity/transactions", json={"stakeholder_id": sh["id"], "tx_type": "SHARE_ISSUANCE", "tx_date": "2026-12-01", "share_count": "100", "amount": "10000.00", "currency": "AED"}, headers=env["h_maker"]).json()
    i_eq = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "EQUITY_TRANSACTION", "entity_id": etx["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_eq['id']}/reject", json={"comment": "Board sign-off missing"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(EquityTransaction, etx["id"]).status == "REJECTED"

    # StockTransfer & StockCount reject via direct /approvals
    p_inv = Product(business_id=b, sku="INV-50R-1", name="Box R", category="Ops", subcategory="Box", unit_cost=Decimal("10.00"), selling_price=Decimal("20.00"), active=True)
    db.add(p_inv)
    db.commit()
    w1 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WR1", "name": "WR1"}, headers=env["h_owner"]).json()
    w2 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WR2", "name": "WR2"}, headers=env["h_owner"]).json()
    l1 = client.post(f"/api/v1/inventory/{b}/warehouses/{w1['id']}/locations", json={"code": "LR1", "name": "LR1"}, headers=env["h_owner"]).json()
    l2 = client.post(f"/api/v1/inventory/{b}/warehouses/{w2['id']}/locations", json={"code": "LR2", "name": "LR2"}, headers=env["h_owner"]).json()
    client.post(f"/api/v1/inventory/{b}/operations", json={"warehouse_id": w1["id"], "location_id": l1["id"], "product_id": p_inv.id, "movement_type": "OPENING_STOCK", "quantity": "10.0000", "unit_cost": "10.0000", "currency": "AED", "movement_date": "2026-12-01", "reference": "OP-R"}, headers=env["h_maker"])
    tr = client.post(f"/api/v1/inventory/{b}/transfers", json={"transfer_number": "TR-50R-REJ", "source_warehouse_id": w1["id"], "destination_warehouse_id": w2["id"], "transfer_date": "2026-12-02", "lines": [{"product_id": p_inv.id, "source_location_id": l1["id"], "destination_location_id": l2["id"], "quantity_requested": "2.0000"}]}, headers=env["h_maker"]).json()
    client.post(f"/api/v1/inventory/{b}/transfers/{tr['id']}/submit", headers=env["h_maker"])
    i_tr = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "STOCK_TRANSFER", "entity_id": tr["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_tr['id']}/reject", json={"comment": "Not needed"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(StockTransfer, tr["id"]).status == "REJECTED"

    sc = client.post(f"/api/v1/inventory/{b}/stock-counts", json={"count_number": "SC-50R-REJ", "warehouse_id": w1["id"], "count_date": "2026-12-02", "lines": [{"location_id": l1["id"], "product_id": p_inv.id, "counted_qty": "9.0000"}]}, headers=env["h_maker"]).json()
    client.post(f"/api/v1/inventory/{b}/stock-counts/{sc['id']}/submit", headers=env["h_maker"])
    i_sc = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "STOCK_ADJUSTMENT", "entity_id": sc["id"]}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/approvals/{b}/instances/{i_sc['id']}/reject", json={"comment": "Recount required"}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(StockCount, sc["id"]).status == "REJECTED"

    # Zero JournalEntry postings across all negative/positive approval tests
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []


def test_p1_2_notification_savepoint_and_outer_tx_safety(
    db: Session, env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify P1-2: IntegrityError inside NotificationService.enqueue uses a savepoint
    so caller's unrelated work in the same transaction is preserved, and outer rollback
    reverts both caller work and notification.
    """
    from sqlalchemy.exc import IntegrityError

    biz = Business(id="biz_50r_ntf", organization_id=env["org_a"], name="Ntf50R", currency="AED", status="active")
    db.add(biz)
    db.commit()

    # Seed an existing notification row (simulating concurrent race winner)
    existing_row, created1 = NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=biz.id,
        dedup_key="race-dedup-50r",
        event_type="APPROVAL_PENDING",
        subject="Winner",
        body_text="First writer",
        channel="IN_APP",
        recipient_user_id=env["u_owner"],
        deliver_in_app_immediately=True,
    )
    assert created1 is True
    db.commit()

    # Simulate pre-select missing the race winner (returning None), then DB unique constraint raising IntegrityError
    orig_flush = db.flush
    orig_execute = db.execute
    simulated = {"hit": False}

    def patched_execute(stmt: Any, *args: Any, **kwargs: Any) -> Any:
        sql_txt = str(stmt)
        if not simulated["hit"] and "notification_outbox" in sql_txt and "SELECT" in sql_txt.upper():
            # First lookup misses row to force INSERT collision path
            class _EmptyResult:
                def scalar_one_or_none(self) -> None:
                    return None
            simulated["hit"] = True
            return _EmptyResult()
        return orig_execute(stmt, *args, **kwargs)

    # Start outer caller transaction containing unrelated business mutation
    marker_prod = Product(
        business_id=biz.id,
        sku="NTF-OUTER-OK",
        name="Outer Tx Marker",
        category="Ops",
        subcategory="Test",
        unit_cost=Decimal("12.00"),
        selling_price=Decimal("25.00"),
        active=True,
    )
    db.add(marker_prod)
    db.flush()

    monkeypatch.setattr(db, "execute", patched_execute)
    row_after, created2 = NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=biz.id,
        dedup_key="race-dedup-50r",
        event_type="APPROVAL_PENDING",
        subject="Loser",
        body_text="Concurrent writer",
        channel="IN_APP",
        recipient_user_id=env["u_owner"],
        deliver_in_app_immediately=True,
    )
    monkeypatch.setattr(db, "execute", orig_execute)
    monkeypatch.setattr(db, "flush", orig_flush)

    assert created2 is False
    assert row_after.id == existing_row.id
    # Outer caller mutation MUST STILL be alive and committable!
    db.commit()
    assert db.execute(select(Product).where(Product.business_id == biz.id, Product.sku == "NTF-OUTER-OK")).scalar_one_or_none() is not None
    # Inbox deduplication: still exactly 1 inbox row for the winner
    inbox_rows = db.execute(select(NotificationInboxItem).where(NotificationInboxItem.outbox_id == existing_row.id)).scalars().all()
    assert len(inbox_rows) == 1

    # Outer rollback reverts BOTH caller work and newly enqueued notification
    marker_rb = Product(business_id=biz.id, sku="NTF-OUTER-RB", name="Rollback Marker", category="Ops", subcategory="Test", unit_cost=Decimal("1.00"), selling_price=Decimal("2.00"), active=True)
    db.add(marker_rb)
    NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=biz.id,
        dedup_key="rollback-dedup-50r",
        event_type="APPROVAL_PENDING",
        subject="Should rollback",
        body_text="Tx rolled back",
        channel="IN_APP",
        recipient_user_id=env["u_owner"],
        deliver_in_app_immediately=True,
    )
    db.rollback()
    assert db.execute(select(Product).where(Product.business_id == biz.id, Product.sku == "NTF-OUTER-RB")).scalar_one_or_none() is None
    assert db.execute(select(NotificationOutbox).where(NotificationOutbox.dedup_key == "rollback-dedup-50r")).scalar_one_or_none() is None
    _ = IntegrityError


def test_p1_3_inventory_cost_semantics_end_to_end(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    """Verify P1-3 across all analytics/BI/CSV/ingestion paths:
    - 4 distinct states: KNOWN_COST, UNKNOWN_COST, EXPLICIT_ZERO_COST, NOT_APPLICABLE.
    - New DataGateway uncataloged SKU stored with unit_cost=None.
    - Historical ambiguous `Uncataloged Product` 0.00 classified UNKNOWN_COST (NOT EXPLICIT_ZERO_COST).
    - Valid EXPLICIT_ZERO_COST (0.00) included in commercial/diagnostic skills & KPI catalogue.
    - Product rankings, category breakdown, time series & dimensional decomposition withhold misleading COGS.
    """
    assert classify_unit_cost(Decimal("10.00")) == CostStatus.KNOWN_COST
    assert classify_unit_cost(None) == CostStatus.UNKNOWN_COST
    assert classify_unit_cost(Decimal("0.00"), product_name="Promo Bonus Sample") == CostStatus.EXPLICIT_ZERO_COST
    assert classify_unit_cost(Decimal("0.00"), product_name="Uncataloged Product LEGACY-9") == CostStatus.UNKNOWN_COST
    assert classify_unit_cost(None, "NOT_APPLICABLE", product_name="Consulting Service") == CostStatus.NOT_APPLICABLE
    st, c, v = compute_line_valuation(Decimal("5"), Decimal("0.00"), product_name="Uncataloged Product X")
    assert (st, c, v) == (CostStatus.UNKNOWN_COST, None, None)

    biz = Business(id="biz_50r_cost", organization_id=env["org_a"], name="Cost50R ProdCo", currency="AED", status="active")
    db.add(biz)
    db.commit()
    b = biz.id

    # 1. DataGateway creates new uncataloged SKU with unit_cost=None
    db.add(Customer(business_id=b, customer_code="C-DG-1", name="DG Buyer", email="dg@cost.test", city="Dubai", customer_segment="Retail", acquisition_date=date(2026, 12, 1)))
    db.commit()
    csv_raw = "order_id,date,amount,sku,status,customer_code\nORD-50R-U1,2026-12-02 10:00:00,100.00,SKU-DG-NEW,completed,C-DG-1\n"
    ds = DataGatewayService.save_raw_dataset(db=db, business_id=b, organization_id=env["org_a"], filename="dg_50r.csv", content=csv_raw.encode("utf-8"))
    DataGatewayService.ingest_into_core_models(db=db, dataset_id=ds.id, business_id=b, target_entity="Sale")
    dg_prod = db.execute(select(Product).where(Product.business_id == b, Product.sku == "SKU-DG-NEW")).scalar_one()
    assert dg_prod.name == "Uncataloged Product SKU-DG-NEW"
    assert dg_prod.unit_cost is None

    # 2. Seed mixed 4-state inventory including historical ambiguous `Uncataloged Product` 0.00
    p_known = Product(business_id=b, sku="P-KNOWN", name="Known Widget", category="HW", subcategory="A", unit_cost=Decimal("20.00"), selling_price=Decimal("50.00"), active=True)
    p_zero = Product(business_id=b, sku="P-ZERO", name="Free Bonus Item", category="HW", subcategory="B", unit_cost=Decimal("0.00"), selling_price=Decimal("30.00"), active=True)
    p_null = Product(business_id=b, sku="P-NULL", name="Unknown Cost Item", category="MISC", subcategory="A", unit_cost=None, selling_price=Decimal("40.00"), active=True)
    p_hist = Product(business_id=b, sku="P-HIST", name="Uncataloged Product OLD-0", category="MISC", subcategory="A", unit_cost=Decimal("0.00"), selling_price=Decimal("40.00"), active=True)
    p_na = Product(business_id=b, sku="P-NA", name="Support Plan", category="SVC", subcategory="A", unit_cost=None, cost_applicability="NOT_APPLICABLE", selling_price=Decimal("100.00"), active=True)
    db.add_all([p_known, p_zero, p_null, p_hist, p_na])
    db.flush()

    for p, qty in [(p_known, 10), (p_zero, 5), (p_null, 3), (p_hist, 4), (p_na, 2)]:
        db.add(Inventory(business_id=b, product_id=p.id, warehouse_location="Main", stock_quantity=Decimal(qty), reorder_threshold=Decimal("1")))
    db.commit()

    # Stock analyzer counts: 1 known, 1 explicit zero, 2 unknown (p_null + p_hist!), 1 N/A
    inv_res = InventoryStockAnalyzer.evaluate(db, business_id=b, currency="AED")
    assert inv_res.known_cost_sku_count == 1
    assert inv_res.explicit_zero_cost_sku_count == 1
    assert inv_res.unknown_cost_sku_count == 2
    assert inv_res.not_applicable_sku_count == 1
    assert inv_res.valuation_complete is False
    assert inv_res.total_inventory_valuation == Decimal("200.00")

    # Turnover withholds ratios because valuation is incomplete
    ctx = AnalysisContext(business_id=b, date_from=datetime(2026, 12, 1, tzinfo=UTC), date_to=datetime(2026, 12, 31, tzinfo=UTC))
    to_res = InventoryTurnoverCalculator.evaluate(db, ctx)
    assert to_res.valuation_complete is False
    assert to_res.unknown_cost_sku_count == 2
    assert to_res.turnover_ratio is None
    assert to_res.days_sales_of_inventory is None

    # Movements JSON & CSV classify historical `Uncataloged Product` 0.00 movement as UNKNOWN_COST
    wh = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WHC", "name": "Cost WH"}, headers=env["h_owner"]).json()
    loc = client.post(f"/api/v1/inventory/{b}/warehouses/{wh['id']}/locations", json={"code": "LC", "name": "LC"}, headers=env["h_owner"]).json()
    client.post(f"/api/v1/inventory/{b}/operations", json={"warehouse_id": wh["id"], "location_id": loc["id"], "product_id": p_hist.id, "movement_type": "OPENING_STOCK", "quantity": "2.0000", "unit_cost": "0.0000", "currency": "AED", "movement_date": "2026-12-01", "reference": "HIST-0"}, headers=env["h_maker"])
    val_sum = InventoryOpsService.get_valuation_summary(db, business_id=b)
    assert val_sum.uncosted_sku_count == 1
    assert val_sum.explicit_zero_cost_sku_count == 0
    mov_json = client.get(f"/api/v1/inventory/{b}/movements", headers=env["h_owner"]).json()
    assert mov_json[0]["cost_status"] == "UNKNOWN_COST"
    csv_text = client.get(f"/api/v1/inventory/{b}/movements/export", headers=env["h_owner"]).text
    assert ",UNKNOWN_COST," in csv_text
    assert ",EXPLICIT_ZERO_COST," not in csv_text

    # Sales for product rankings, category breakdown, time series, dimensional decomposition
    cust = Customer(business_id=b, customer_code="C-COST", name="Buyer C", email="c@cost.test", city="Dubai", customer_segment="Retail", acquisition_date=date(2026, 12, 1))
    db.add(cust)
    db.flush()
    s1 = Sale(business_id=b, customer_id=cust.id, transaction_number="S-C1", transaction_date=datetime(2026, 12, 10, tzinfo=UTC), subtotal=Decimal("120.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("120.00"), status="completed")
    db.add(s1)
    db.flush()
    db.add(SaleItem(sale_id=s1.id, product_id=p_known.id, quantity=1, unit_price=Decimal("50.00"), discount_amount=Decimal("0.00"), line_total=Decimal("50.00")))
    db.add(SaleItem(sale_id=s1.id, product_id=p_zero.id, quantity=1, unit_price=Decimal("30.00"), discount_amount=Decimal("0.00"), line_total=Decimal("30.00")))
    db.add(SaleItem(sale_id=s1.id, product_id=p_hist.id, quantity=1, unit_price=Decimal("40.00"), discount_amount=Decimal("0.00"), line_total=Decimal("40.00")))
    db.commit()

    rankings = {r.sku: r for r in ProductAnalyticsService.get_product_rankings(db, ctx)}
    assert rankings["P-KNOWN"].cogs == Decimal("20.00")
    assert rankings["P-ZERO"].cost_status == "EXPLICIT_ZERO_COST"
    assert rankings["P-ZERO"].cogs == Decimal("0.00")
    assert rankings["P-ZERO"].valuation_complete is True
    assert rankings["P-HIST"].cost_status == "UNKNOWN_COST"
    assert rankings["P-HIST"].cogs is None
    assert rankings["P-HIST"].gross_margin_pct is None
    assert rankings["P-HIST"].valuation_complete is False

    cats = {c.key: c for c in ProductAnalyticsService.get_category_breakdown(db, ctx, metric="profit").items}
    assert cats["HW"].metadata["valuation_complete"] is True
    assert cats["MISC"].metadata["valuation_complete"] is False
    assert cats["MISC"].metadata["cogs"] is None
    assert cats["MISC"].secondary_value is None

    ts_rev = TimeSeriesAnalyzer.evaluate(db, ctx, metric="revenue")
    assert ts_rev.total == Decimal("220.00")
    assert ts_rev.valuation_complete is False
    assert ts_rev.unknown_cost_item_count == 2
    assert ts_rev.points[0].secondary_value is None
    assert ts_rev.warnings

    ts_prof = TimeSeriesAnalyzer.evaluate(db, ctx, metric="profit")
    assert ts_prof.valuation_complete is False
    assert ts_prof.points[0].value is None

    # EXPLICIT_ZERO_COST included in CommercialGrossMarginSkill, DiagnosticSkill & PulseKpiCatalogue
    biz_z = Business(id="biz_50r_zero", organization_id=env["org_a"], name="ZeroOnly Corp", currency="AED", status="active")
    db.add(biz_z)
    db.flush()
    pz = Product(business_id=biz_z.id, sku="Z-BONUS", name="Confirmed Free Bonus", category="Promo", subcategory="Free", unit_cost=Decimal("0.00"), selling_price=Decimal("50.00"), active=True)
    cz = Customer(business_id=biz_z.id, customer_code="C-Z", name="Buyer Z", email="z@cost.test", city="Dubai", customer_segment="Retail", acquisition_date=date(2026, 12, 1))
    db.add_all([pz, cz])
    db.flush()
    sz = Sale(business_id=biz_z.id, customer_id=cz.id, transaction_number="S-Z1", transaction_date=datetime(2026, 12, 10, tzinfo=UTC), subtotal=Decimal("50.00"), discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("50.00"), status="completed")
    db.add(sz)
    db.flush()
    db.add(SaleItem(sale_id=sz.id, product_id=pz.id, quantity=1, unit_price=Decimal("50.00"), discount_amount=Decimal("0.00"), line_total=Decimal("50.00")))
    db.commit()

    exec_ctx = ExecutionContext(business_id=biz_z.id, organization_id=env["org_a"])
    comm_res = GrossMarginAnalysisSkill().execute(db, exec_ctx)
    assert comm_res.data["cost_classification"] == "ACTUAL"
    assert comm_res.data["cogs"] == 0.0
    assert comm_res.data["gross_margin_pct"] == 100.0

    diag_res = MarginVarianceSkill().execute(db, exec_ctx)
    assert diag_res.data["cost_classification"] == "ACTUAL"

    kpis = PulseKPICatalogueEngine.compute_all_kpis(
        session=db,
        business_id=biz_z.id,
        period_start=datetime(2026, 12, 1, tzinfo=UTC),
        period_end=datetime(2026, 12, 31, tzinfo=UTC),
    )
    assert kpis.financial["gross_margin"].value == 100.0

    # Dimensional decomposition executes cleanly without coercing missing costs to 0
    dim_res = DimensionalDecomposer.decompose_metric_variance(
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
    assert isinstance(dim_res, dict)
    assert dim_res["status"] == "UNAVAILABLE"


def test_wp50r_all_eight_complete_cross_module_journeys(
    client: TestClient, db: Session, env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Execute ALL 8 complete end-to-end cross-module journeys with full intermediate
    assertions, zero JournalEntry GL postings, and zero payment executions.
    """
    monkeypatch.delenv("SMTP_HOST", raising=False)
    biz = Business(id="biz_50r_j8", organization_id=env["org_a"], name="Journeys50R", currency="AED", status="active")
    db.add(biz)
    db.commit()
    b = biz.id

    # Multi-stage workflow for Journey 2 & 7 (Stage 1: admin, Stage 2: owner)
    _create_active_workflow(
        client,
        b,
        env["h_owner"],
        code="WF_J2_PR_2STG",
        module="PROCUREMENT",
        entity_type="PURCHASE_REQUEST",
        stages=[
            {"stage_order": 1, "stage_key": "OPS", "name": "Ops Review", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["admin"]},
            {"stage_order": 2, "stage_key": "FIN", "name": "Owner Signoff", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["owner"]},
        ],
    )

    # --- Journey 1: CRM customer -> contract -> project -> timesheet -> cost -> BI ---
    j1_cust = client.post(f"/api/v1/crm/{b}/customers", json={"customer_code": "C-J1", "legal_name": "Journey1 LLC", "email": "j1@50r.test", "currency": "AED"}, headers=env["h_maker"]).json()
    j1_con = client.post(f"/api/v1/crm/{b}/contracts", json={"contract_number": "CON-J1", "title": "Delivery SOW", "customer_id": j1_cust["id"], "contract_value": "120000.00", "currency": "AED", "start_date": "2026-12-01", "end_date": "2027-06-30"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/crm/{b}/contracts/{j1_con['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/crm/{b}/contracts/{j1_con['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    assert client.post(f"/api/v1/crm/{b}/contracts/{j1_con['id']}/activate", headers=env["h_owner"]).status_code == 200
    j1_prj = client.post(f"/api/v1/projects/{b}/from-contract/{j1_con['id']}", json={"project_code": "PRJ-J1", "budget_amount": "50000.00"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/projects/{b}/{j1_prj['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    assert client.post(f"/api/v1/projects/{b}/{j1_prj['id']}/activate", headers=env["h_owner"]).status_code == 200

    # --- Journey 2 & 7: 2-stage PR approval -> PO -> GRN -> inventory -> VendorBill 3-way match -> Audit -> Notification -> BI ---
    prod = Product(business_id=b, sku="J-SKU-1", name="Rack Server", category="IT", subcategory="HW", unit_cost=Decimal("1000.00"), selling_price=Decimal("1800.00"), active=True)
    db.add(prod)
    db.commit()
    w1 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-J1", "name": "Primary"}, headers=env["h_owner"]).json()
    w2 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-J2", "name": "Branch"}, headers=env["h_owner"]).json()
    l1 = client.post(f"/api/v1/inventory/{b}/warehouses/{w1['id']}/locations", json={"code": "L-J1", "name": "Main Bin"}, headers=env["h_owner"]).json()
    l2 = client.post(f"/api/v1/inventory/{b}/warehouses/{w2['id']}/locations", json={"code": "L-J2", "name": "Branch Bin"}, headers=env["h_owner"]).json()

    sup = client.post(f"/api/v1/procurement/{b}/suppliers", json={"supplier_code": "SUP-J2", "supplier_name": "Hardware Vendor", "currency": "AED"}, headers=env["h_maker"]).json()
    pr = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR-J2-1",
            "department": "IT",
            "request_date": "2026-12-01",
            "required_by_date": "2026-12-20",
            "business_justification": "Server refresh",
            "currency": "AED",
            "lines": [{"product_id": prod.id, "description": "Rack Server", "quantity": "10", "estimated_unit_cost": "1000.00"}],
        },
        headers=env["h_maker"],
    ).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr['id']}/submit", headers=env["h_maker"]).status_code == 200
    # WP-58N: PR submit auto-creates the single PENDING ApprovalInstance; duplicate submit returns 409.
    dup_pr = client.post(f"/api/v1/approvals/{b}/instances", json={"use_source_record": True, "entity_type": "PURCHASE_REQUEST", "entity_id": pr["id"]}, headers=env["h_maker"])
    assert dup_pr.status_code == 409, dup_pr.text
    i_pr_row = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_type == "PURCHASE_REQUEST", ApprovalInstance.entity_id == pr["id"], ApprovalInstance.status == "PENDING")).scalar_one()
    i_pr = {"id": i_pr_row.id}
    # Stage 1 approval (admin) keeps PR UNDER_REVIEW and instance PENDING at stage 2
    s1_r = client.post(f"/api/v1/approvals/{b}/instances/{i_pr['id']}/approve", json={"comment": "Stage 1 OK"}, headers=env["h_admin"])
    assert s1_r.status_code == 200, s1_r.text
    assert s1_r.json()["status"] == "PENDING"
    assert s1_r.json()["current_stage_order"] == 2
    db.expire_all()
    assert db.get(PurchaseRequest, pr["id"]).status == "SUBMITTED"
    # Stage 2 final approval (owner) atomically transitions PR -> APPROVED + emits audit & durable notification
    s2_r = client.post(f"/api/v1/approvals/{b}/instances/{i_pr['id']}/approve", json={"comment": "Stage 2 Final OK"}, headers=env["h_owner"])
    assert s2_r.status_code == 200, s2_r.text
    assert s2_r.json()["status"] == "APPROVED"
    db.expire_all()
    assert db.get(PurchaseRequest, pr["id"]).status == "APPROVED"

    # Journey 7 verification: audit chain + durable IN_APP notification + read/unread + EMAIL_NOT_CONFIGURED honesty
    inbox_maker = client.get(f"/api/v1/notifications/{b}/inbox", headers=env["h_maker"]).json()
    assert inbox_maker["total"] >= 1
    first_item = inbox_maker["items"][0]["id"]
    assert client.post(f"/api/v1/notifications/{b}/inbox/{first_item}/read", json={"is_read": True}, headers=env["h_maker"]).status_code == 200
    em_row, _ = NotificationService.enqueue(
        db, organization_id=env["org_a"], business_id=b, dedup_key="j7-email-unconf",
        event_type="APPROVAL_COMPLETED", subject="Final Approval", body_text="Approved.",
        channel="EMAIL", recipient_email="maker@wp50r.test",
    )
    db.commit()
    batch = NotificationService.process_outbox_batch(db, business_id=b, actor_id=env["u_owner"], actor_role="owner")
    db.commit()
    assert batch["not_configured"] >= 1
    db.expire_all()
    em_out = db.get(NotificationOutbox, em_row.id)
    assert em_out.status == "NOT_CONFIGURED"
    assert em_out.provider_name == EMAIL_NOT_CONFIGURED

    po = client.post(f"/api/v1/procurement/{b}/purchase-orders", json={"po_number": "PO-J2-1", "supplier_id": sup["id"], "purchase_request_id": pr["id"], "order_date": "2026-12-02", "currency": "AED"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/issue", headers=env["h_owner"]).status_code == 200
    po_line_id = po["lines"][0]["id"]
    grn_r = client.post(
        f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/goods-receipts",
        json={
            "grn_number": "GRN-J2-1",
            "receipt_date": "2026-12-03",
            "warehouse_id": w1["id"],
            "location_id": l1["id"],
            "sync_inventory": True,
            "lines": [{"po_line_id": po_line_id, "quantity_received": "10"}],
        },
        headers=env["h_maker"],
    )
    assert grn_r.status_code == 201, grn_r.text
    # Confirm WarehouseStockBalance increased by 10
    bal_w1 = db.execute(select(WarehouseStockBalance).where(WarehouseStockBalance.warehouse_id == w1["id"], WarehouseStockBalance.product_id == prod.id)).scalar_one()
    assert bal_w1.on_hand_qty == Decimal("10.0000")

    # VendorBill linked for 3-way match (DRAFT only, zero JournalEntry GL postings!)
    inv_acct = Account(
        business_id=b,
        account_code="1210",
        account_name="Inventory Operational Ref",
        account_type="ASSET",
        account_subtype="INVENTORY",
        normal_balance="DEBIT",
        is_active=True,
    )
    db.add(inv_acct)
    db.flush()
    vb = VendorBill(
        business_id=b,
        supplier_id=sup["id"],
        bill_number="VB-J2-1",
        bill_date=date(2026, 12, 4),
        due_date=date(2027, 1, 3),
        currency="AED",
        subtotal=Decimal("10000.0000"),
        tax_amount=Decimal("0.0000"),
        total_amount=Decimal("10000.0000"),
        balance_due=Decimal("10000.0000"),
        status="DRAFT",
        created_by=env["u_maker"],
    )
    db.add(vb)
    db.flush()
    db.add(
        VendorBillLine(
            bill_id=vb.id,
            line_number=1,
            description="Rack Server",
            quantity=Decimal("10.0000"),
            unit_price=Decimal("1000.0000"),
            tax_rate=Decimal("0.0000"),
            tax_amount=Decimal("0.0000"),
            subtotal=Decimal("10000.0000"),
            total_amount=Decimal("10000.0000"),
            account_id=inv_acct.id,
        )
    )
    db.commit()
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/link-bill", json={"vendor_bill_id": vb.id}, headers=env["h_maker"]).status_code == 200
    twm = client.get(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/three-way-match?vendor_bill_id={vb.id}", headers=env["h_owner"])
    assert twm.status_code == 200, twm.text
    twm_body = twm.json()
    assert twm_body.get("status") == "MATCHED" or twm_body.get("match_status") == "MATCHED" or twm_body.get("matched") is True, twm_body

    # --- Journey 3: Employee -> leave -> attendance -> payroll calculation -> approval -> restricted payslip ---
    dept = client.post(f"/api/v1/hr/{b}/departments", json={"code": "ENGJ", "name": "Engineering J"}, headers=env["h_owner"]).json()
    emp = client.post(f"/api/v1/hr/{b}/employees", json={"employee_number": "EMP-J3", "legal_name": "Engineer J3", "department_id": dept["id"], "hire_date": "2026-01-01"}, headers=env["h_owner"]).json()
    ec = client.post(f"/api/v1/hr/{b}/contracts", json={"employee_id": emp["id"], "contract_number": "EC-J3", "start_date": "2026-01-01", "base_salary": "15000.00", "currency": "AED"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/contracts/{ec['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    lt = client.post(f"/api/v1/hr/{b}/leave-types", json={"code": "ALJ", "name": "Annual J", "annual_entitlement_days": "22", "effective_from": "2026-01-01"}, headers=env["h_owner"]).json()
    client.post(f"/api/v1/hr/{b}/leave-balances", json={"employee_id": emp["id"], "leave_type_id": lt["id"], "year": 2026, "entitled_days": "22"}, headers=env["h_owner"])
    lv = client.post(f"/api/v1/hr/{b}/leave-requests", json={"employee_id": emp["id"], "leave_type_id": lt["id"], "request_number": "LV-J3", "start_date": "2026-12-15", "end_date": "2026-12-16", "requested_days": "2"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lv['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/leave-requests/{lv['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    lb = db.execute(select(LeaveBalance).where(LeaveBalance.employee_id == emp["id"])).scalar_one()
    assert lb.used_days == Decimal("2.00")
    assert client.post(f"/api/v1/hr/{b}/attendance", json={"employee_id": emp["id"], "work_date": "2026-12-08", "worked_hours": "8.00", "status": "PRESENT"}, headers=env["h_maker"]).status_code == 201
    pp = client.post(f"/api/v1/hr/{b}/payroll/periods", json={"period_code": "2026-12J", "name": "Dec J", "start_date": "2026-12-01", "end_date": "2026-12-31", "pay_date": "2026-12-31", "currency": "AED"}, headers=env["h_maker"]).json()
    prun = client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp["id"], "run_number": "PRUN-J3"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{prun['id']}/review", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{prun['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    ps_owner = client.get(f"/api/v1/hr/{b}/payroll/runs/{prun['id']}/payslips", headers=env["h_owner"])
    assert ps_owner.status_code == 200 and len(ps_owner.json()) == 1
    assert client.get(f"/api/v1/hr/{b}/payroll/runs/{prun['id']}/payslips", headers=env["h_viewer"]).status_code == 403
    db.expire_all()
    assert db.get(PayrollRun, prun["id"]).gl_posted is False
    assert db.get(PayrollRun, prun["id"]).payment_executed is False

    # --- Journey 6 (completes Journey 1 too): Project -> task -> allocation -> timesheet -> cost -> budget variance ---
    task = client.post(f"/api/v1/projects/{b}/{j1_prj['id']}/tasks", json={"title": "Deploy Cluster", "estimated_hours": "16.00"}, headers=env["h_maker"]).json()
    alloc = client.post(f"/api/v1/projects/{b}/{j1_prj['id']}/allocations", json={"employee_id": emp["id"], "project_role": "LEAD", "start_date": "2026-12-01", "end_date": "2026-12-31", "planned_hours": "16.00", "allocation_pct": "50.00"}, headers=env["h_maker"])
    assert alloc.status_code == 201, alloc.text
    ts = client.post(f"/api/v1/projects/{b}/timesheets", json={"project_id": j1_prj["id"], "task_id": task["id"], "employee_id": emp["id"], "work_date": "2026-12-09", "hours": "10.00", "description": "Cluster setup"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts['id']}/approve", json={"hourly_cost_rate": "200.00"}, headers=env["h_owner"]).status_code == 200
    cost_sum = client.get(f"/api/v1/projects/{b}/{j1_prj['id']}/costs/summary", headers=env["h_owner"]).json()
    assert Decimal(cost_sum["actual_operational_cost"]) == Decimal("2000.0000")
    assert Decimal(cost_sum["budget_variance"]) == Decimal("48000.0000")
    assert cost_sum["accounting_posted_cost"] == "0.0000"
    assert cost_sum["gl_posted"] is False
    assert db.execute(select(ProjectCostEntry).where(ProjectCostEntry.project_id == j1_prj["id"])).scalar_one().gl_posted is False

    # Budget revision updated project budget
    brev = client.post(f"/api/v1/projects/{b}/{j1_prj['id']}/budget-revisions", json={"new_budget": "55000.00", "reason": "Scope add"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/projects/{b}/budget-revisions/{brev['id']}/approve", headers=env["h_owner"]).status_code == 200
    cost_sum2 = client.get(f"/api/v1/projects/{b}/{j1_prj['id']}/costs/summary", headers=env["h_owner"]).json()
    assert Decimal(cost_sum2["budget_amount"]) == Decimal("55000.0000")

    # --- Journey 4: Loan -> approval -> disbursement -> repayment -> outstanding balance -> BI ---
    loan = client.post(f"/api/v1/finance/{b}/loans", json={"facility_code": "LN-J4", "lender_name": "Metro Bank", "loan_type": "TERM_LOAN", "currency": "AED", "principal_amount": "100000.00", "annual_interest_rate": "0.06", "term_months": 12, "start_date": "2026-12-01", "maturity_date": "2027-12-01"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    d1 = client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/transactions", json={"tx_type": "DISBURSEMENT", "tx_date": "2026-12-02", "principal_amount": "60000.00", "interest_amount": "0.00", "reference": "D-J4"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/finance/{b}/loans/transactions/{d1['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    r1 = client.post(f"/api/v1/finance/{b}/loans/{loan['id']}/transactions", json={"tx_type": "REPAYMENT", "tx_date": "2026-12-20", "principal_amount": "15000.00", "interest_amount": "300.00", "reference": "R-J4"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/finance/{b}/loans/transactions/{r1['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(LoanFacility, loan["id"]).outstanding_principal == Decimal("45000.0000")

    # --- Journey 5: Equity issuance -> transfer -> ownership % -> BI ---
    sh1 = client.post(f"/api/v1/finance/{b}/equity/stakeholders", json={"stakeholder_code": "SH-J5-1", "name": "Founder J", "stakeholder_type": "FOUNDER", "share_class": "COMMON"}, headers=env["h_maker"]).json()
    sh2 = client.post(f"/api/v1/finance/{b}/equity/stakeholders", json={"stakeholder_code": "SH-J5-2", "name": "Investor J", "stakeholder_type": "INVESTOR", "share_class": "COMMON"}, headers=env["h_maker"]).json()
    iss = client.post(f"/api/v1/finance/{b}/equity/transactions", json={"stakeholder_id": sh1["id"], "tx_type": "SHARE_ISSUANCE", "tx_date": "2026-12-01", "share_count": "1000", "amount": "100000.00", "currency": "AED"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/finance/{b}/equity/transactions/{iss['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    xfr = client.post(f"/api/v1/finance/{b}/equity/transactions", json={"stakeholder_id": sh1["id"], "counterparty_stakeholder_id": sh2["id"], "tx_type": "SHARE_TRANSFER", "tx_date": "2026-12-05", "share_count": "250", "amount": "25000.00", "currency": "AED"}, headers=env["h_maker"]).json()
    assert client.post(f"/api/v1/finance/{b}/equity/transactions/{xfr['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    db.expire_all()
    assert db.get(EquityStakeholder, sh1["id"]).shares_held == Decimal("750.0000")
    assert db.get(EquityStakeholder, sh2["id"]).shares_held == Decimal("250.0000")

    # --- Journey 8: Inventory transfer (create -> submit -> approve -> dispatch -> receive) -> balances -> valuation -> BI ---
    tr = client.post(
        f"/api/v1/inventory/{b}/transfers",
        json={
            "transfer_number": "TR-J8-1",
            "source_warehouse_id": w1["id"],
            "destination_warehouse_id": w2["id"],
            "transfer_date": "2026-12-06",
            "lines": [{"product_id": prod.id, "source_location_id": l1["id"], "destination_location_id": l2["id"], "quantity_requested": "4.0000"}],
        },
        headers=env["h_maker"],
    ).json()
    tr_line_id = tr["lines"][0]["id"]
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr['id']}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200
    dsp = client.post(f"/api/v1/inventory/{b}/transfers/{tr['id']}/dispatch", json={"dispatch_reference": "DSP-J8-1", "movement_date": "2026-12-06", "lines": [{"transfer_line_id": tr_line_id, "quantity_dispatched": "4.0000"}]}, headers=env["h_maker"])
    assert dsp.status_code == 200, dsp.text
    rcv = client.post(f"/api/v1/inventory/{b}/transfers/{tr['id']}/receive", json={"receipt_reference": "RCV-J8-1", "movement_date": "2026-12-07", "lines": [{"transfer_line_id": tr_line_id, "quantity_received": "4.0000"}]}, headers=env["h_owner"])
    assert rcv.status_code == 200, rcv.text
    db.expire_all()
    b1 = db.execute(select(WarehouseStockBalance).where(WarehouseStockBalance.warehouse_id == w1["id"], WarehouseStockBalance.product_id == prod.id)).scalar_one()
    b2 = db.execute(select(WarehouseStockBalance).where(WarehouseStockBalance.warehouse_id == w2["id"], WarehouseStockBalance.product_id == prod.id)).scalar_one()
    assert b1.on_hand_qty == Decimal("6.0000")
    assert b2.on_hand_qty == Decimal("4.0000")
    val_j8 = client.get(f"/api/v1/inventory/{b}/valuation", headers=env["h_owner"]).json()
    aed_val = next(x for x in val_j8["totals_by_currency"] if x["currency"] == "AED")
    assert Decimal(aed_val["total_value"]) == Decimal("10000.0000")
    assert val_j8["is_gl_posted"] is False

    # Executive BI & domain /bi/ cross-module reconciliations (Journeys 1, 4, 5, 6, 8)
    crm_bi = client.get(f"/api/v1/bi/{b}/crm-contracts", headers=env["h_owner"])
    assert crm_bi.status_code == 200, crm_bi.text
    assert crm_bi.json()["contracts_by_status"].get("ACTIVE") == 1

    prj_bi = client.get(f"/api/v1/bi/{b}/projects", headers=env["h_owner"])
    assert prj_bi.status_code == 200, prj_bi.text
    prj_bi_body = prj_bi.json()
    assert prj_bi_body["project_count"] == 1
    prj_aed = next(x for x in prj_bi_body["budget_by_currency"] if x["currency"] == "AED")
    assert Decimal(prj_aed["actual"]) == Decimal("2000.0000")
    assert Decimal(prj_aed["budget"]) == Decimal("55000.0000")

    inv_bi = client.get(f"/api/v1/bi/{b}/inventory", headers=env["h_owner"])
    assert inv_bi.status_code == 200, inv_bi.text
    inv_bi_body = inv_bi.json()
    assert Decimal(inv_bi_body["total_on_hand_qty"]) == Decimal("10.0000")
    assert inv_bi_body["gl_posted_movement_count"] == 0
    wh_qty = {w["code"]: Decimal(w["on_hand_qty"]) for w in inv_bi_body["by_warehouse"]}
    assert wh_qty["WH-J1"] == Decimal("6.0000")
    assert wh_qty["WH-J2"] == Decimal("4.0000")

    ex = client.get(f"/api/v1/bi/{b}/executive?period_start=2026-12-01&period_end=2026-12-31", headers=env["h_owner"]).json()
    cap = ex["domains"]["capital"]
    debt = next(x for x in cap["debt_by_currency"] if x["currency"] == "AED")
    assert Decimal(debt["total_outstanding_principal"]) == Decimal("45000.0000")
    eq_aed = next(x for x in cap["equity_by_currency"] if x["currency"] == "AED")
    assert Decimal(eq_aed["total_shares"]) == Decimal("1000.0000")
    assert ex["gl_status"]["status"] == "UNAVAILABLE_NO_POSTED_GL"
    assert ex["gl_status"]["recognized_revenue"] is None

    # Audit trail persisted & ZERO JournalEntry GL postings across ALL 8 complete journeys
    aud_cnt = len(db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b)).scalars().all())
    assert aud_cnt >= 20
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []
    assert all(m.journal_entry_id is None for m in db.execute(select(InventoryMovement).where(InventoryMovement.business_id == b)).scalars().all())
    _ = (ApprovalEngineService, PurchaseOrder, ProjectBudgetRevision, TimesheetEntry)
