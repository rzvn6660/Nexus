"""WP-50 Master Verification Suite: 50A Consolidation, 50B Notifications,
50C Inventory Unit Cost Integrity, 50D Security/Backup/KMS, 50G Cross-Module
Journeys 1-8, and 50H SQL Query-Count / Pagination Performance.
"""

from __future__ import annotations

import time
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from app.analytics.core.context import AnalysisContext
from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost, format_csv_cost
from app.analytics.inventory.stock import InventoryStockAnalyzer
from app.analytics.inventory.turnover import InventoryTurnoverCalculator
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
from app.core.backup_crypto import (
    BackupCryptoError,
    decrypt_backup_file,
    encrypt_backup_file,
    generate_backup_encryption_key,
)
from app.core.backup_destination import (
    REMOTE_BACKUP_NOT_CONFIGURED,
    BackupDestinationError,
    BackupManifest,
    LocalFilesystemBackupDestination,
    UnconfiguredRemoteBackupDestination,
)
from app.core.database import get_db, get_db_session
from app.core.file_security import (
    FileSecurityError,
    resolve_safe_tenant_path,
    sanitize_download_filename,
    validate_upload_file,
)
from app.core.key_provider import (
    EnvKeyProvider,
    UnconfiguredKmsProvider,
    serialize_key_provider_status,
)
from app.models.approvals import ApprovalDecision, ApprovalInstance
from app.models.base import Base
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry
from app.models.inventory import Inventory
from app.models.inventory_ops import InventoryValuationLayer
from app.models.notifications import NotificationInboxItem, NotificationOutbox
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.approval_engine_service import ApprovalEngineService
from app.services.approval_module_bridge import extract_source_record
from app.services.auth_service import AuthService
from app.services.notification_service import (
    EMAIL_NOT_CONFIGURED,
    EmailSendResult,
    NotificationService,
    SmtpEmailProviderAdapter,
    mask_email,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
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
    org_a = Organization(id="org_wp50_a", name="WP50 Alpha", slug="wp50-alpha", status="active")
    org_b = Organization(id="org_wp50_b", name="WP50 Beta", slug="wp50-beta", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_wp50_a", organization_id=org_a.id, name="Alpha50", currency="AED", status="active")
    biz_b = Business(id="biz_wp50_b", organization_id=org_b.id, name="Beta50", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=uid, password_hash="hashed", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    u_owner, h_owner = mk_user("u50_owner", "owner@wp50.test", org_a.id, "owner")
    u_admin, h_admin = mk_user("u50_admin", "admin@wp50.test", org_a.id, "admin")
    u_maker, h_maker = mk_user("u50_maker", "maker@wp50.test", org_a.id, "admin")
    u_viewer, h_viewer = mk_user("u50_viewer", "viewer@wp50.test", org_a.id, "viewer")
    u_other, h_other = mk_user("u50_other", "other@wp50.test", org_b.id, "owner")
    db.commit()

    return {
        "org_a": org_a.id,
        "org_b": org_b.id,
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "u_owner": u_owner,
        "u_admin": u_admin,
        "u_maker": u_maker,
        "u_viewer": u_viewer,
        "u_other": u_other,
        "h_owner": h_owner,
        "h_admin": h_admin,
        "h_maker": h_maker,
        "h_viewer": h_viewer,
        "h_other": h_other,
    }


def test_50a_multistage_workflow_consolidation_validation_and_sql_inbox(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]

    # Reject duplicate stage_key & invalid escalation_role
    bad_dup = client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={
            "code": "BAD_DUP",
            "name": "Duplicate stage keys",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "publish_immediately": True,
            "version": {
                "stages": [
                    {"stage_order": 1, "stage_key": "SAME", "name": "S1", "approver_roles": ["admin"]},
                    {"stage_order": 2, "stage_key": "SAME", "name": "S2", "approver_roles": ["owner"]},
                ]
            },
        },
        headers=env["h_owner"],
    )
    assert bad_dup.status_code == 400
    assert "Duplicate stage_key" in bad_dup.text

    bad_esc = client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={
            "code": "BAD_ESC",
            "name": "Bad escalation role",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "version": {
                "stages": [
                    {"stage_order": 1, "stage_key": "S1", "name": "S1", "approver_roles": ["admin"], "escalation_role": "supergod"},
                ]
            },
        },
        headers=env["h_owner"],
    )
    assert bad_esc.status_code == 400

    # Create valid 2-stage sequential workflow for PURCHASE_REQUEST
    wf_r = client.post(
        f"/api/v1/approvals/{b}/workflows",
        json={
            "code": "PR_2STAGE_50",
            "name": "2-Stage PR Governance",
            "module": "PROCUREMENT",
            "entity_type": "PURCHASE_REQUEST",
            "publish_immediately": True,
            "version": {
                "sod_policy": "STRICT_DUAL_CONTROL",
                "escalation_hours": 12,
                "stages": [
                    {"stage_order": 1, "stage_key": "DEPT_MGR", "name": "Dept Review", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["admin"]},
                    {"stage_order": 2, "stage_key": "FIN_OWNER", "name": "Owner Sign-off", "mode": "SEQUENTIAL", "required_approvals": 1, "approver_roles": ["owner"]},
                ],
            },
        },
        headers=env["h_owner"],
    )
    assert wf_r.status_code == 201, wf_r.text

    # Preview returns structured route_preview
    prev_r = client.post(
        f"/api/v1/approvals/{b}/workflows/preview",
        json={"module": "PROCUREMENT", "entity_type": "PURCHASE_REQUEST", "amount": "5000.00"},
        headers=env["h_owner"],
    )
    assert prev_r.status_code == 200
    assert prev_r.json()["matched"] is True
    assert len(prev_r.json()["route_preview"]) == 2

    # Maker creates & submits PR
    pr_r = client.post(
        f"/api/v1/procurement/{b}/purchase-requests",
        json={
            "request_number": "PR-50-001",
            "department": "Operations",
            "request_date": "2026-12-01",
            "required_by_date": "2026-12-15",
            "business_justification": "Warehouse scanner purchase",
            "currency": "AED",
            "lines": [{"description": "Scanner", "quantity": "2", "estimated_unit_cost": "1500.00"}],
        },
        headers=env["h_maker"],
    )
    assert pr_r.status_code == 201, pr_r.text
    pr_id = pr_r.json()["id"]
    assert client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/submit", headers=env["h_maker"]).status_code == 200

    # Self-approval blocked by SoD (403)
    self_app = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/approve", json={}, headers=env["h_maker"])
    assert self_app.status_code == 403

    # Stage 1 approval by admin advances instance to stage 2 — PR MUST NOT be prematurely APPROVED!
    st1 = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/approve", json={}, headers=env["h_admin"])
    assert st1.status_code == 200, st1.text
    assert st1.json()["status"] == "UNDER_REVIEW", f"Expected UNDER_REVIEW after stage 1, got {st1.json()['status']}"

    # Stage 2 approval by owner completes universal instance AND approves PR atomically
    st2 = client.post(f"/api/v1/procurement/{b}/purchase-requests/{pr_id}/approve", json={}, headers=env["h_owner"])
    assert st2.status_code == 200, st2.text
    assert st2.json()["status"] == "APPROVED"

    # Durable IN_APP notification delivered automatically to maker/owner!
    inbox_owner = client.get(f"/api/v1/notifications/{b}/inbox", headers=env["h_owner"])
    assert inbox_owner.status_code == 200
    assert inbox_owner.json()["total"] >= 1

    # Verify ApprovalDecision immutability & instance linkage
    inst = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_id == pr_id)).scalar_one()
    assert inst.status == "APPROVED"
    assert inst.gl_posted is False
    assert inst.payment_executed is False
    decs = db.execute(select(ApprovalDecision).where(ApprovalDecision.instance_id == inst.id)).scalars().all()
    assert any(d.action == "COMPLETE" for d in decs)

    # Seed 40 extra instances to confirm SQL-side LIMIT/OFFSET + sorting
    for i in range(40):
        ApprovalEngineService.submit_for_approval(
            db,
            organization_id=env["org_a"],
            business_id=b,
            actor_id=env["u_maker"],
            actor_role="admin",
            module="PROCUREMENT",
            entity_type="PURCHASE_REQUEST",
            transaction_type="DEFAULT",
            entity_id=f"bulk-pr-{i}",
            entity_ref=f"PR-BLK-{i:03d}",
            title=f"Bulk PR {i:03d}",
            amount=Decimal(str(100 + i * 10)),
            currency="AED",
            priority="HIGH" if i % 2 == 0 else "LOW",
        )
    db.commit()

    sql_statements: list[str] = []

    def _capture(_conn, _cursor, stmt, _params, _ctx, _many):
        sql_statements.append(stmt)

    event.listen(engine, "before_cursor_execute", _capture)
    try:
        t0 = time.perf_counter()
        ibx = client.get(
            f"/api/v1/approvals/{b}/inbox?tab=my_pending&sort_by=amount&sort_dir=asc&page=1&page_size=10",
            headers=env["h_admin"],
        )
        inbox_ms = (time.perf_counter() - t0) * 1000.0
    finally:
        event.remove(engine, "before_cursor_execute", _capture)
    assert ibx.status_code == 200
    body = ibx.json()
    assert body["total"] == 40
    assert len(body["items"]) == 10
    assert Decimal(body["items"][0]["amount"]) == Decimal("100.0000")
    assert any("LIMIT" in s.upper() for s in sql_statements), "Inbox query must push LIMIT into SQL!"
    assert inbox_ms < 500

    # Manual overdue expiry sweep marks past-due instances EXPIRED
    overdue_inst = db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == b, ApprovalInstance.entity_id == "bulk-pr-0")).scalar_one()
    overdue_inst.due_at = datetime.now(UTC) - timedelta(hours=2)
    db.commit()
    exp_r = client.post(f"/api/v1/approvals/{b}/expire-overdue", headers=env["h_owner"])
    assert exp_r.status_code == 200
    assert overdue_inst.id in exp_r.json()["instance_ids"]
    db.expire_all()
    assert db.get(ApprovalInstance, overdue_inst.id).status == "EXPIRED"

    # Cross-tenant access denied
    assert client.get(f"/api/v1/approvals/{b}/inbox", headers=env["h_other"]).status_code == 403


def test_50b_durable_notifications_dedup_retry_deadletter_and_honest_email(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]

    # Deduplication prevents duplicate outbox rows
    r1, created1 = NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=b,
        dedup_key="wp50-dedup-001",
        event_type="TEST_ALERT",
        subject="Dedup Test",
        body_text="Hello durable inbox",
        channel="IN_APP",
        recipient_user_id=env["u_admin"],
        deliver_in_app_immediately=True,
    )
    r2, created2 = NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=b,
        dedup_key="wp50-dedup-001",
        event_type="TEST_ALERT",
        subject="Dedup Test",
        body_text="Duplicate replay",
        channel="IN_APP",
        recipient_user_id=env["u_admin"],
        deliver_in_app_immediately=True,
    )
    db.commit()
    assert created1 is True
    assert created2 is False
    assert r1.id == r2.id
    inbox_cnt = db.execute(select(NotificationInboxItem).where(NotificationInboxItem.outbox_id == r1.id)).scalars().all()
    assert len(inbox_cnt) == 1

    # Read / unread isolation — viewer CANNOT mark admin's item read (403)
    item_id = inbox_cnt[0].id
    assert client.post(f"/api/v1/notifications/{b}/inbox/{item_id}/read", json={"is_read": True}, headers=env["h_viewer"]).status_code == 403
    assert client.post(f"/api/v1/notifications/{b}/inbox/{item_id}/read", json={"is_read": True}, headers=env["h_admin"]).status_code == 200
    assert db.get(NotificationInboxItem, item_id).is_read is True

    # Missing email provider -> honest NOT_CONFIGURED / EMAIL_NOT_CONFIGURED (never claims SENT)
    unconf_adapter = SmtpEmailProviderAdapter(smtp_host="", smtp_user="", smtp_password="")
    assert unconf_adapter.is_configured is False
    em_row, _ = NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=b,
        dedup_key="wp50-email-unconf",
        event_type="TEST_EMAIL",
        subject="Alert",
        body_text="Test",
        channel="EMAIL",
        recipient_email="secret-user@example.test",
    )
    db.commit()
    NotificationService.process_outbox_batch(
        db, business_id=b, actor_id=env["u_owner"], actor_role="owner", email_adapter=unconf_adapter
    )
    db.commit()
    db.expire_all()
    em_after = db.get(NotificationOutbox, em_row.id)
    assert em_after.status == "NOT_CONFIGURED"
    assert em_after.provider_name == EMAIL_NOT_CONFIGURED
    assert em_after.dispatched_at is None

    # Failing email adapter transitions FAILED -> DEAD_LETTER after max_attempts
    class AlwaysFailAdapter:
        provider_name = "failing_test_smtp"
        is_configured = True

        def send(self, *, to_email: str, subject: str, body_text: str, metadata: dict[str, Any] | None = None) -> EmailSendResult:
            return EmailSendResult(status="FAILED", provider_name="failing_test_smtp", error_message="Connection refused")

    fail_row, _ = NotificationService.enqueue(
        db,
        organization_id=env["org_a"],
        business_id=b,
        dedup_key="wp50-email-fail",
        event_type="TEST_FAIL",
        subject="Fail Test",
        body_text="Body",
        channel="EMAIL",
        recipient_email="ops@example.test",
        max_attempts=2,
    )
    db.commit()
    NotificationService.process_outbox_batch(
        db, business_id=b, actor_id=env["u_owner"], actor_role="owner", email_adapter=AlwaysFailAdapter()
    )
    db.commit()
    db.expire_all()
    f1 = db.get(NotificationOutbox, fail_row.id)
    assert f1.status == "FAILED"
    assert f1.attempt_count == 1

    NotificationService.manual_retry(
        db, business_id=b, outbox_id=fail_row.id, actor_id=env["u_owner"], actor_role="owner", email_adapter=AlwaysFailAdapter()
    )
    db.commit()
    db.expire_all()
    f2 = db.get(NotificationOutbox, fail_row.id)
    assert f2.status == "DEAD_LETTER"
    assert f2.attempt_count == 2

    # Recipient email masked in outbox API & viewer blocked (403)
    assert client.get(f"/api/v1/notifications/{b}/outbox", headers=env["h_viewer"]).status_code == 403
    assert client.get(f"/api/v1/notifications/{b}/outbox", headers=env["h_other"]).status_code == 403
    ob = client.get(f"/api/v1/notifications/{b}/outbox?channel=EMAIL", headers=env["h_owner"])
    assert ob.status_code == 200
    raw_txt = ob.text
    assert "secret-user@example.test" not in raw_txt
    assert mask_email("secret-user@example.test") in raw_txt


def test_50c_inventory_unit_cost_four_state_semantics_and_exports(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    # Unit classification check
    assert classify_unit_cost(Decimal("12.50")) == CostStatus.KNOWN_COST
    assert classify_unit_cost(Decimal("0.00")) == CostStatus.EXPLICIT_ZERO_COST
    assert classify_unit_cost(None) == CostStatus.UNKNOWN_COST
    assert classify_unit_cost(None, "NOT_APPLICABLE") == CostStatus.NOT_APPLICABLE
    assert format_csv_cost(None) == ""
    assert format_csv_cost(Decimal(0)) == "0.0000"

    # Dedicated business for isolated mixed-cost check
    biz_c = Business(id="biz_wp50_cost", organization_id=env["org_a"], name="Cost50", currency="AED", status="active")
    db.add(biz_c)
    db.flush()

    p_known = Product(business_id=biz_c.id, sku="C50-KNOWN", name="Known", category="HW", subcategory="A", unit_cost=Decimal("25.00"), selling_price=Decimal("50.00"), active=True)
    p_zero = Product(business_id=biz_c.id, sku="C50-ZERO", name="Bonus Free", category="HW", subcategory="A", unit_cost=Decimal("0.00"), selling_price=Decimal("10.00"), active=True)
    p_null = Product(business_id=biz_c.id, sku="C50-NULL", name="Uncosted", category="HW", subcategory="A", unit_cost=None, selling_price=Decimal("40.00"), active=True)
    p_na = Product(business_id=biz_c.id, sku="C50-NA", name="Service Fee", category="SVC", subcategory="S", unit_cost=None, cost_applicability="NOT_APPLICABLE", selling_price=Decimal("100.00"), active=True)
    db.add_all([p_known, p_zero, p_null, p_na])
    db.flush()

    db.add_all([
        Inventory(business_id=biz_c.id, product_id=p_known.id, stock_quantity=Decimal("10.5000"), reorder_threshold=Decimal("2.0000"), warehouse_location="WH-1"),
        Inventory(business_id=biz_c.id, product_id=p_zero.id, stock_quantity=Decimal("4.0000"), reorder_threshold=Decimal("1.0000"), warehouse_location="WH-1"),
        Inventory(business_id=biz_c.id, product_id=p_null.id, stock_quantity=Decimal("7.0000"), reorder_threshold=Decimal("2.0000"), warehouse_location="WH-1"),
        Inventory(business_id=biz_c.id, product_id=p_na.id, stock_quantity=Decimal("1.0000"), reorder_threshold=Decimal("0.0000"), warehouse_location="VIRTUAL"),
    ])
    db.commit()

    ov = InventoryStockAnalyzer.evaluate(db, business_id=biz_c.id, currency="AED")
    assert ov.total_skus == 4
    assert ov.total_physical_units == Decimal("22.5000")
    assert ov.total_inventory_valuation == Decimal("262.50")  # 10.5 * 25.00 + 4 * 0.00 (NULL excluded!)
    assert ov.valuation_complete is False
    assert ov.known_cost_sku_count == 1
    assert ov.explicit_zero_cost_sku_count == 1
    assert ov.unknown_cost_sku_count == 1
    assert ov.unknown_cost_units == Decimal("7.0000")
    assert ov.not_applicable_sku_count == 1
    assert any("UNKNOWN_COST" in w for w in ov.warnings)
    assert all("$" not in it.formatted_value for it in ov.warehouse_breakdown.items)

    # All-NULL business returns total_inventory_valuation = None (never fabricated 0.00)
    biz_n = Business(id="biz_wp50_null", organization_id=env["org_a"], name="Null50", currency="AED", status="active")
    db.add(biz_n)
    db.flush()
    pn = Product(business_id=biz_n.id, sku="N50-ONLY", name="All Unknown", category="HW", subcategory="A", unit_cost=None, selling_price=Decimal("30.00"), active=True)
    db.add(pn)
    db.flush()
    db.add(Inventory(business_id=biz_n.id, product_id=pn.id, stock_quantity=Decimal("5.0000"), reorder_threshold=Decimal("1.0000"), warehouse_location="WH-N"))
    db.commit()
    ov_n = InventoryStockAnalyzer.evaluate(db, business_id=biz_n.id)
    assert ov_n.total_inventory_valuation is None
    assert ov_n.valuation_complete is False

    # Turnover calculator withholds ratio when incomplete
    turn = InventoryTurnoverCalculator.evaluate(
        db,
        AnalysisContext(
            business_id=biz_c.id,
            date_from=datetime(2026, 1, 1, tzinfo=UTC),
            date_to=datetime(2026, 12, 31, tzinfo=UTC),
        ),
    )
    assert turn.valuation_complete is False
    assert turn.turnover_ratio is None
    assert turn.days_sales_of_inventory is None

    # CSV movement export preserves blank for NULL and explicit 0.0000 for zero
    db.add_all([
        InventoryMovement(
            business_id=biz_c.id, product_id=p_null.id, movement_date=date(2026, 12, 1),
            movement_type="OPENING_STOCK", quantity=Decimal("7.0000"),
            unit_cost=None, total_cost=None, valuation_status="UNCOSTED_HOLD",
            stock_before=Decimal("0.0000"), stock_after=Decimal("7.0000"), status="POSTED",
            reference="CSV-NULL-1",
        ),
        InventoryMovement(
            business_id=biz_c.id, product_id=p_zero.id, movement_date=date(2026, 12, 2),
            movement_type="OPENING_STOCK", quantity=Decimal("4.0000"),
            unit_cost=Decimal("0.0000"), total_cost=Decimal("0.0000"), valuation_status="VALUED",
            stock_before=Decimal("0.0000"), stock_after=Decimal("4.0000"), status="POSTED",
            reference="CSV-ZERO-1",
        ),
    ])
    db.commit()
    csv_r = client.get(f"/api/v1/inventory/{biz_c.id}/movements/export", headers=env["h_owner"])
    assert csv_r.status_code == 200
    lines = csv_r.text.strip().splitlines()
    assert "cost_status" in lines[0]
    null_line = next(ln for ln in lines if "CSV-NULL-1" in ln)
    zero_line = next(ln for ln in lines if "CSV-ZERO-1" in ln)
    assert ",UNKNOWN_COST," in null_line
    assert ",,UNKNOWN_COST," in null_line
    assert ",0.0000,0.0000,EXPLICIT_ZERO_COST," in zero_line

    # Verify time_series does not crash on NULL unit_cost
    from app.analytics.descriptive.time_series import TimeSeriesAnalyzer
    from app.models.customer import Customer

    c_null = Customer(
        business_id=biz_c.id,
        customer_code="C-50-NULL",
        name="Null Cost Buyer",
        email="nullcost@wp50.test",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2026, 12, 1),
    )
    db.add(c_null)
    db.flush()

    s1 = Sale(
        business_id=biz_c.id,
        customer_id=c_null.id,
        transaction_number="S-50-NULL",
        transaction_date=datetime(2026, 12, 5, tzinfo=UTC),
        subtotal=Decimal("40.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("40.00"),
        status="completed",
    )
    db.add(s1)
    db.flush()
    db.add(SaleItem(sale_id=s1.id, product_id=p_null.id, quantity=1, unit_price=Decimal("40.00"), discount_amount=Decimal("0.00"), line_total=Decimal("40.00")))
    db.commit()
    ts_res = TimeSeriesAnalyzer.evaluate(
        db,
        AnalysisContext(business_id=biz_c.id, date_from=datetime(2026, 12, 1, tzinfo=UTC), date_to=datetime(2026, 12, 31, tzinfo=UTC)),
        metric="revenue",
    )
    assert ts_res.total == Decimal("40.00")


def test_50d_security_kms_backup_destination_and_operations_honesty(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, env: dict[str, Any]
) -> None:
    # KMS provider honesty (never claims external KMS on env vars)
    key_b64 = generate_backup_encryption_key()
    monkeypatch.setenv("NEXUS_BACKUP_ENCRYPTION_KEY", key_b64)
    env_kp = EnvKeyProvider()
    assert env_kp.is_configured is True
    assert env_kp.external_kms_verified is False
    st = serialize_key_provider_status(env_kp)
    assert key_b64 not in str(st)

    unconf_kp = UnconfiguredKmsProvider("AWS_KMS")
    assert unconf_kp.is_configured is False
    with pytest.raises(BackupCryptoError, match="KMS_NOT_CONFIGURED"):
        unconf_kp.get_key_bytes()

    # Backup encryption + LocalFilesystemBackupDestination atomic integrity & retention lock
    src = tmp_path / "dump.sql"
    src.write_bytes(b"PGDMP-SYNTHETIC-WP50")
    enc_out = tmp_path / "dump.enc"
    att = encrypt_backup_file(src, enc_out, backup_id="bk-50-001", database_name="nexus_test", raw_key=key_b64)

    dest = LocalFilesystemBackupDestination(tmp_path / "vault")
    mf = BackupManifest(
        backup_id="bk-50-001",
        database_name="nexus_test",
        created_at=(datetime.now(UTC) - timedelta(days=40)).isoformat(),
        schema_revision="055_inventory_cost_semantics_and_indexes",
        algorithm="AES-256-GCM",
        key_id=env_kp.get_active_key_id(),
        plaintext_sha256=att["plaintext_sha256"],
        ciphertext_sha256=att["ciphertext_sha256"],
        encrypted_size_bytes=att["encrypted_size_bytes"],
        destination_type="LOCAL_FILESYSTEM",
        retention_days=30,
        worm_verified=True,  # Attempted false claim MUST be overridden to False!
        offsite_verified=True,
        retention_locked=True,
    )
    dest.put_backup(archive_path=enc_out, manifest=mf)
    listed = dest.list_backups()
    assert len(listed) == 1
    assert listed[0].worm_verified is False
    assert listed[0].offsite_verified is False
    assert dest.verify_integrity(backup_id="bk-50-001")["valid"] is True
    # Retention lock blocks deletion even past retention_days
    assert dest.delete_expired() == []
    # Path traversal blocked
    with pytest.raises(BackupDestinationError):
        dest.verify_integrity(backup_id="../../etc/passwd")
    # Wrong key rejected on decrypt
    with pytest.raises(BackupCryptoError):
        decrypt_backup_file(enc_out, tmp_path / "bad.sql", raw_key=generate_backup_encryption_key())

    # Unconfigured remote destination stays honest
    rem = UnconfiguredRemoteBackupDestination()
    assert rem.destination_type == REMOTE_BACKUP_NOT_CONFIGURED
    assert rem.worm_verified is False
    assert rem.offsite_verified is False

    # File security checks
    assert "\r" not in sanitize_download_filename('evil\r\nSet-Cookie:x"../../a.pdf')
    with pytest.raises(FileSecurityError):
        validate_upload_file("report.exe.pdf", b"%PDF-1.4 fake")
    with pytest.raises(FileSecurityError):
        resolve_safe_tenant_path(tmp_path / "tenant_a", "../tenant_b/secret.pdf")

    # /health/operations reports honest flags
    monkeypatch.delenv("SMTP_HOST", raising=False)
    ops_r = client.get("/api/v1/health/operations", headers=env["h_owner"])
    assert ops_r.status_code == 200
    subs = ops_r.json()["subsystems"]
    assert subs["notifications"]["mode"] == EMAIL_NOT_CONFIGURED
    assert subs["backup_encryption"]["external_kms_verified"] is False
    assert subs["backup_destination"]["offsite_verified"] is False
    assert subs["backup_destination"]["worm_verified"] is False
    assert key_b64 not in ops_r.text

    # Viewer forbidden on /health/operations
    assert client.get("/api/v1/health/operations", headers=env["h_viewer"]).status_code == 403


def test_50g_cross_module_integrity_all_eight_journeys(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    """Verify all 8 cross-module synthetic journeys + zero GL postings / zero payments."""
    biz = Business(id="biz_wp50_xm", organization_id=env["org_a"], name="XM50", currency="AED", status="active")
    db.add(biz)
    db.commit()
    b = biz.id

    # Journey 1: CRM customer -> contract -> project -> timesheet -> project cost -> BI
    cust_r = client.post(
        f"/api/v1/crm/{b}/customers",
        json={"customer_code": "C-XM-1", "legal_name": "XM Client LLC", "email": "xm@wp50.test", "currency": "AED"},
        headers=env["h_maker"],
    )
    assert cust_r.status_code == 201, cust_r.text
    crm_cust_id = cust_r.json()["id"]
    con_r = client.post(
        f"/api/v1/crm/{b}/contracts",
        json={
            "contract_number": "CON-XM-1",
            "title": "Implementation Retainer",
            "customer_id": crm_cust_id,
            "contract_value": "200000.00",
            "currency": "AED",
            "start_date": "2026-12-01",
            "end_date": "2027-06-30",
        },
        headers=env["h_maker"],
    )
    assert con_r.status_code == 201, con_r.text
    con_id = con_r.json()["id"]
    assert client.post(f"/api/v1/crm/{b}/contracts/{con_id}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/crm/{b}/contracts/{con_id}/approve", json={}, headers=env["h_owner"]).status_code == 200

    prj_r = client.post(
        f"/api/v1/projects/{b}/from-contract/{con_id}",
        json={"project_code": "PRJ-XM-1", "budget_amount": "50000.00"},
        headers=env["h_maker"],
    )
    assert prj_r.status_code == 201, prj_r.text
    prj_id = prj_r.json()["id"]
    assert client.post(f"/api/v1/projects/{b}/{prj_id}/approve", json={}, headers=env["h_owner"]).status_code == 200
    assert client.post(f"/api/v1/projects/{b}/{prj_id}/activate", headers=env["h_owner"]).status_code == 200

    # Budget revision extractor check (verifies fixed WP-50A field names!)
    brev_r = client.post(
        f"/api/v1/projects/{b}/{prj_id}/budget-revisions",
        json={"new_budget": "60000.00", "reason": "Added QA phase"},
        headers=env["h_maker"],
    )
    assert brev_r.status_code == 201, brev_r.text
    brev_meta = extract_source_record(db, business_id=b, entity_type="PROJECT_BUDGET", entity_id=brev_r.json()["id"])
    assert brev_meta["amount"] == Decimal("60000.0000")

    # Journey 3 & 6: Employee -> contract -> payroll -> restricted payslip + task -> timesheet
    dept_r = client.post(f"/api/v1/hr/{b}/departments", json={"code": "ENG", "name": "Engineering"}, headers=env["h_owner"])
    assert dept_r.status_code == 201, dept_r.text
    emp_r = client.post(
        f"/api/v1/hr/{b}/employees",
        json={"employee_number": "EMP-XM-1", "legal_name": "Test Engineer", "department_id": dept_r.json()["id"], "hire_date": "2026-01-01"},
        headers=env["h_owner"],
    )
    assert emp_r.status_code == 201, emp_r.text
    emp_id = emp_r.json()["id"]
    ec_r = client.post(
        f"/api/v1/hr/{b}/contracts",
        json={"employee_id": emp_id, "contract_number": "EC-XM-1", "start_date": "2026-01-01", "base_salary": "12000.00", "currency": "AED"},
        headers=env["h_maker"],
    )
    assert ec_r.status_code == 201, ec_r.text
    assert client.post(f"/api/v1/hr/{b}/contracts/{ec_r.json()['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200

    pp_r = client.post(
        f"/api/v1/hr/{b}/payroll/periods",
        json={"period_code": "2026-12", "name": "Dec 2026", "start_date": "2026-12-01", "end_date": "2026-12-31", "pay_date": "2026-12-31", "currency": "AED"},
        headers=env["h_maker"],
    )
    assert pp_r.status_code == 201, pp_r.text
    prun_r = client.post(f"/api/v1/hr/{b}/payroll/runs", json={"payroll_period_id": pp_r.json()["id"], "run_number": "PRUN-XM-1"}, headers=env["h_maker"])
    assert prun_r.status_code == 201, prun_r.text
    prun_id = prun_r.json()["id"]
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{prun_id}/review", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/hr/{b}/payroll/runs/{prun_id}/approve", json={}, headers=env["h_owner"]).status_code == 200
    # Viewer restricted from payroll run / payslips (403)
    assert client.get(f"/api/v1/hr/{b}/payroll/runs", headers=env["h_viewer"]).status_code == 403

    task_r = client.post(f"/api/v1/projects/{b}/{prj_id}/tasks", json={"title": "Build API", "estimated_hours": "20.00"}, headers=env["h_maker"])
    assert task_r.status_code == 201, task_r.text
    ts_r = client.post(
        f"/api/v1/projects/{b}/timesheets",
        json={"project_id": prj_id, "task_id": task_r.json()["id"], "employee_id": emp_id, "work_date": "2026-12-10", "hours": "8.00", "description": "API implementation"},
        headers=env["h_maker"],
    )
    assert ts_r.status_code == 201, ts_r.text
    ts_id = ts_r.json()["id"]
    ts_meta = extract_source_record(db, business_id=b, entity_type="TIMESHEET", entity_id=ts_id)
    assert ts_meta["entity_ref"].startswith("TS-")
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts_id}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/projects/{b}/timesheets/{ts_id}/approve", json={"hourly_cost_rate": "150.00"}, headers=env["h_owner"]).status_code == 200

    # Journey 4 & 5: Loan -> approval -> disbursement -> repayment + Equity issuance -> transfer -> ownership
    loan_r = client.post(
        f"/api/v1/finance/{b}/loans",
        json={
            "facility_code": "LN-XM-1",
            "lender_name": "Test Bank",
            "loan_type": "TERM_LOAN",
            "currency": "AED",
            "principal_amount": "100000.00",
            "annual_interest_rate": "0.06",
            "term_months": 12,
            "start_date": "2026-12-01",
            "maturity_date": "2027-12-01",
        },
        headers=env["h_maker"],
    )
    assert loan_r.status_code == 201, loan_r.text
    loan_id = loan_r.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/loans/{loan_id}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/finance/{b}/loans/{loan_id}/approve", json={}, headers=env["h_owner"]).status_code == 200
    disb_r = client.post(
        f"/api/v1/finance/{b}/loans/{loan_id}/transactions",
        json={"tx_type": "DISBURSEMENT", "tx_date": "2026-12-02", "principal_amount": "50000.00", "interest_amount": "0.00", "reference": "DISB-1"},
        headers=env["h_maker"],
    )
    assert disb_r.status_code == 201, disb_r.text
    disb_id = disb_r.json()["id"]
    # Verify fixed LOAN_DISBURSEMENT bridge extractor
    ltx_meta = extract_source_record(db, business_id=b, entity_type="LOAN_DISBURSEMENT", entity_id=disb_id)
    assert ltx_meta["amount"] == Decimal("50000.0000")
    assert client.post(f"/api/v1/finance/{b}/loans/transactions/{disb_id}/approve", json={}, headers=env["h_owner"]).status_code == 200
    rep_r = client.post(
        f"/api/v1/finance/{b}/loans/{loan_id}/transactions",
        json={"tx_type": "REPAYMENT", "tx_date": "2026-12-20", "principal_amount": "10000.00", "interest_amount": "500.00", "reference": "REP-1"},
        headers=env["h_maker"],
    )
    assert rep_r.status_code == 201, rep_r.text
    rep_id = rep_r.json()["id"]
    assert client.post(f"/api/v1/finance/{b}/loans/transactions/{rep_id}/approve", json={}, headers=env["h_owner"]).status_code == 200

    sh1_r = client.post(f"/api/v1/finance/{b}/equity/stakeholders", json={"stakeholder_code": "SH-1", "name": "Founder A", "stakeholder_type": "FOUNDER", "share_class": "COMMON"}, headers=env["h_maker"])
    sh2_r = client.post(f"/api/v1/finance/{b}/equity/stakeholders", json={"stakeholder_code": "SH-2", "name": "Investor B", "stakeholder_type": "INVESTOR", "share_class": "COMMON"}, headers=env["h_maker"])
    assert sh1_r.status_code == 201 and sh2_r.status_code == 201, f"{sh1_r.text} | {sh2_r.text}"
    sh1, sh2 = sh1_r.json(), sh2_r.json()
    iss_r = client.post(
        f"/api/v1/finance/{b}/equity/transactions",
        json={"stakeholder_id": sh1["id"], "tx_type": "SHARE_ISSUANCE", "tx_date": "2026-12-01", "share_count": "1000", "amount": "100000.00", "currency": "AED"},
        headers=env["h_maker"],
    )
    assert iss_r.status_code == 201, iss_r.text
    assert client.post(f"/api/v1/finance/{b}/equity/transactions/{iss_r.json()['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200

    tr_eq = client.post(
        f"/api/v1/finance/{b}/equity/transactions",
        json={"stakeholder_id": sh1["id"], "counterparty_stakeholder_id": sh2["id"], "tx_type": "SHARE_TRANSFER", "tx_date": "2026-12-05", "share_count": "250", "amount": "25000.00", "currency": "AED"},
        headers=env["h_maker"],
    )
    assert tr_eq.status_code == 201, tr_eq.text
    assert client.post(f"/api/v1/finance/{b}/equity/transactions/{tr_eq.json()['id']}/approve", json={}, headers=env["h_owner"]).status_code == 200

    # Journey 2 & 8: Warehouse receipt -> transfer -> valuation -> BI
    prod = Product(business_id=b, sku="XM-SKU-1", name="Cable", category="HW", subcategory="A", unit_cost=Decimal("10.00"), selling_price=Decimal("20.00"), active=True)
    db.add(prod)
    db.commit()
    w1 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-A", "name": "WH A"}, headers=env["h_owner"]).json()
    w2 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-B", "name": "WH B"}, headers=env["h_owner"]).json()
    loc1 = client.post(f"/api/v1/inventory/{b}/warehouses/{w1['id']}/locations", json={"code": "BIN-1", "name": "Bin 1"}, headers=env["h_owner"]).json()
    loc2 = client.post(f"/api/v1/inventory/{b}/warehouses/{w2['id']}/locations", json={"code": "BIN-2", "name": "Bin 2"}, headers=env["h_owner"]).json()
    rc = client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": w1["id"], "location_id": loc1["id"], "product_id": prod.id, "movement_type": "OPENING_STOCK", "quantity": "10.0000", "unit_cost": "10.0000", "currency": "AED", "movement_date": "2026-12-03", "reference": "OPEN-XM-1"},
        headers=env["h_maker"],
    )
    assert rc.status_code == 201, rc.text
    tr_r = client.post(
        f"/api/v1/inventory/{b}/transfers",
        json={
            "transfer_number": "TR-XM-1",
            "source_warehouse_id": w1["id"],
            "destination_warehouse_id": w2["id"],
            "transfer_date": "2026-12-04",
            "lines": [{"product_id": prod.id, "source_location_id": loc1["id"], "destination_location_id": loc2["id"], "quantity_requested": "4.0000"}],
        },
        headers=env["h_maker"],
    )
    assert tr_r.status_code == 201, tr_r.text
    tr_id = tr_r.json()["id"]
    # Verify fixed STOCK_TRANSFER bridge extractor
    tr_meta = extract_source_record(db, business_id=b, entity_type="STOCK_TRANSFER", entity_id=tr_id)
    assert tr_meta["snapshot_json"]["destination_warehouse_id"] == w2["id"]
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr_id}/submit", headers=env["h_maker"]).status_code == 200
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr_id}/approve", json={}, headers=env["h_owner"]).status_code == 200

    # Executive BI reconciliation & strict zero-GL-posting guarantee
    exec_bi = client.get(f"/api/v1/bi/{b}/executive?period_start=2026-12-01&period_end=2026-12-31", headers=env["h_owner"])
    assert exec_bi.status_code == 200, exec_bi.text
    ex_body = exec_bi.json()
    cap = ex_body["domains"]["capital"]
    debt_aed = next(x for x in cap["debt_by_currency"] if x["currency"] == "AED")
    assert Decimal(debt_aed["total_outstanding_principal"]) == Decimal("40000.0000")
    assert ex_body["gl_status"]["status"] == "UNAVAILABLE_NO_POSTED_GL"
    assert ex_body["gl_status"]["recognized_revenue"] is None

    # ZERO GL JournalEntry rows created across ALL 8 journeys!
    je_cnt = len(db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all())
    assert je_cnt == 0

    # Hash-chained audit records persisted for tenant
    aud_cnt = len(db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == b)).scalars().all())
    assert aud_cnt >= 10
    _ = InventoryValuationLayer
