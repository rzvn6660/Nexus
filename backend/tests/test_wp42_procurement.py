"""WP-42 End-to-End Tests: Procurement, PRs, Quotations, PO Versioning, GRN/Inventory, 3-Way Match & BI."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from app.api.v1.endpoints import bi, procurement
from app.core.config import settings
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.account import Account
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry
from app.models.finance.payables import BillStatus, VendorBill, VendorBillLine
from app.models.inventory import Inventory
from app.models.product import Product
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.auth_service import AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


def _user(db: Session, email: str) -> UserIdentity:
    u = UserIdentity(id=str(uuid4()), email=email, full_name=email.split("@")[0], password_hash="x", is_active=True)
    db.add(u)
    db.flush()
    return u


def _tenant(db: Session, prefix: str) -> tuple[Organization, Business]:
    org = Organization(id=str(uuid4()), name=f"Org {prefix}", slug=f"{prefix}-{uuid4().hex[:6]}", status="active")
    db.add(org)
    db.flush()
    biz = Business(id=str(uuid4()), organization_id=org.id, name=f"Biz {prefix}", status="active", maker_checker_policy="STRICT_DUAL_CONTROL")
    db.add(biz)
    db.flush()
    return org, biz


def _auth(u: UserIdentity) -> dict[str, str]:
    tok = AuthService.create_access_token(user_id=u.id, email=u.email, token_version=u.token_version)
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[dict[str, object], None, None]:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Sess = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    Base.metadata.create_all(bind=eng)
    db = Sess()

    org_a, biz_a = _tenant(db, "wp42a")
    org_b, _ = _tenant(db, "wp42b")
    owner_a = _user(db, "owner.a@wp42.test")
    checker_a = _user(db, "checker.a@wp42.test")
    viewer_a = _user(db, "viewer.a@wp42.test")
    owner_b = _user(db, "owner.b@wp42.test")
    for u, org, role in [
        (owner_a, org_a, "owner"), (checker_a, org_a, "admin"),
        (viewer_a, org_a, "viewer"), (owner_b, org_b, "owner"),
    ]:
        db.add(OrganizationMembership(organization_id=org.id, user_id=u.id, role=role))

    prod = Product(
        business_id=biz_a.id, sku="SKU-WP42-01", name="Synthetic Widget",
        category="Hardware", subcategory="General", selling_price=Decimal("50.00"), unit_cost=Decimal("20.00"),
    )
    db.add(prod)
    db.commit()

    app = FastAPI()
    app.include_router(procurement.router, prefix="/api/v1/procurement")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db

    with TestClient(app) as client:
        yield {
            "db": db, "client": client, "biz_a": biz_a, "owner_a": owner_a,
            "checker_a": checker_a, "viewer_a": viewer_a, "owner_b": owner_b, "prod": prod,
        }
    db.close()
    eng.dispose()


def test_full_procurement_end_to_end_journey(env: dict[str, object]) -> None:
    client: TestClient = env["client"]  # type: ignore[assignment]
    db: Session = env["db"]  # type: ignore[assignment]
    biz_a: Business = env["biz_a"]  # type: ignore[assignment]
    owner_a: UserIdentity = env["owner_a"]  # type: ignore[assignment]
    checker_a: UserIdentity = env["checker_a"]  # type: ignore[assignment]
    viewer_a: UserIdentity = env["viewer_a"]  # type: ignore[assignment]
    owner_b: UserIdentity = env["owner_b"]  # type: ignore[assignment]
    prod: Product = env["prod"]  # type: ignore[assignment]
    today = datetime.now(UTC).date()

    # 1. Auth & RBAC
    assert client.get(f"/api/v1/procurement/{biz_a.id}/suppliers").status_code == 401
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/suppliers", headers=_auth(viewer_a),
        json={"supplier_code": "S-NO", "supplier_name": "Nope"},
    ).status_code == 403

    # 2. Suppliers (banking masked, raw never returned or audited!)
    raw_acct = "9876543210123456"
    s1 = client.post(
        f"/api/v1/procurement/{biz_a.id}/suppliers", headers=_auth(owner_a),
        json={
            "supplier_code": "SUP-4201", "supplier_name": "=Acme Hardware",
            "category": "HARDWARE", "currency": "AED",
            "bank_name": "Synthetic Bank", "bank_account_number": raw_acct,
        },
    )
    assert s1.status_code == 201, s1.text
    sup1_id = s1.json()["id"]
    assert s1.json()["bank_account_last4"] == "3456"
    assert raw_acct not in s1.text

    # Duplicate supplier blocked (409)
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/suppliers", headers=_auth(owner_a),
        json={"supplier_code": "SUP-4201", "supplier_name": "Dup"},
    ).status_code == 409

    sup2_id = client.post(
        f"/api/v1/procurement/{biz_a.id}/suppliers", headers=_auth(owner_a),
        json={"supplier_code": "SUP-4202", "supplier_name": "Beta Parts", "category": "HARDWARE", "currency": "AED"},
    ).json()["id"]

    # Cross-tenant denied
    assert client.get(f"/api/v1/procurement/{biz_a.id}/suppliers", headers=_auth(owner_b)).status_code == 403

    # 3. Draft PR (excluded from committed spend!) + Rejected PR cannot convert to PO
    pr_rej = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-requests", headers=_auth(owner_a),
        json={
            "request_number": "PR-REJ", "department": "Ops", "request_date": today.isoformat(),
            "required_by_date": (today + timedelta(days=5)).isoformat(),
            "business_justification": "Unbudgeted request",
            "lines": [{"description": "Extra item", "quantity": "2", "estimated_unit_cost": "100.00"}],
        },
    ).json()
    client.post(f"/api/v1/procurement/{biz_a.id}/purchase-requests/{pr_rej['id']}/submit", headers=_auth(owner_a))
    client.post(f"/api/v1/procurement/{biz_a.id}/purchase-requests/{pr_rej['id']}/reject", headers=_auth(checker_a), json={"reason": "Out of budget"})
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders", headers=_auth(owner_a),
        json={"po_number": "PO-BLOCKED", "supplier_id": sup1_id, "purchase_request_id": pr_rej["id"], "order_date": today.isoformat()},
    ).status_code == 400

    # Valid PR -> Submit -> Self-approve denied (403) -> Approve
    pr = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-requests", headers=_auth(owner_a),
        json={
            "request_number": "PR-4201", "department": "Warehouse", "request_date": today.isoformat(),
            "required_by_date": (today + timedelta(days=10)).isoformat(),
            "business_justification": "Restock core widgets",
            "lines": [{"product_id": prod.id, "description": "Synthetic Widget", "quantity": "10", "estimated_unit_cost": "20.00"}],
        },
    ).json()
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-requests/{pr['id']}/submit", headers=_auth(owner_a)).status_code == 200
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-requests/{pr['id']}/approve", headers=_auth(owner_a)).status_code == 403
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-requests/{pr['id']}/approve", headers=_auth(checker_a)).status_code == 200

    # 4. Quotations & Comparison (no auto-selection, documented rationale required)
    q1 = client.post(
        f"/api/v1/procurement/{biz_a.id}/quotations", headers=_auth(owner_a),
        json={
            "quotation_number": "QT-4201", "purchase_request_id": pr["id"], "supplier_id": sup1_id,
            "quote_date": today.isoformat(), "valid_until": (today + timedelta(days=15)).isoformat(), "delivery_lead_days": 3,
            "lines": [{"product_id": prod.id, "description": "Synthetic Widget", "quantity": "10", "unit_price": "20.00"}],
        },
    ).json()
    client.post(
        f"/api/v1/procurement/{biz_a.id}/quotations", headers=_auth(owner_a),
        json={
            "quotation_number": "QT-4202", "purchase_request_id": pr["id"], "supplier_id": sup2_id,
            "quote_date": today.isoformat(), "valid_until": (today + timedelta(days=15)).isoformat(), "delivery_lead_days": 10,
            "lines": [{"product_id": prod.id, "description": "Synthetic Widget", "quantity": "10", "unit_price": "19.00"}],
        },
    )
    cmp = client.get(f"/api/v1/procurement/{biz_a.id}/quotations/compare?purchase_request_id={pr['id']}", headers=_auth(viewer_a)).json()
    assert cmp["auto_selected"] is False
    assert cmp["fastest_lead_time_quotation_id"] == q1["id"]
    sel = client.post(
        f"/api/v1/procurement/{biz_a.id}/quotations/{q1['id']}/select", headers=_auth(checker_a),
        json={"rationale": "Faster 3-day lead time outweighs small unit difference"},
    )
    assert sel.status_code == 200 and sel.json()["is_selected"] is True

    # 5. PO from Approved PR -> Unapproved Issue Blocked -> Approve -> Revise (v1 preserved) -> Approve v2 -> Issue
    po = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders", headers=_auth(owner_a),
        json={
            "po_number": "PO-4201", "supplier_id": sup1_id, "purchase_request_id": pr["id"],
            "quotation_id": q1["id"], "order_date": today.isoformat(), "expected_date": (today + timedelta(days=5)).isoformat(),
        },
    ).json()
    po_id = po["id"]
    po_line_id = po["lines"][0]["id"]

    # Duplicate PR conversion blocked
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders", headers=_auth(owner_a),
        json={"po_number": "PO-DUP", "supplier_id": sup1_id, "purchase_request_id": pr["id"], "order_date": today.isoformat()},
    ).status_code == 400

    # Unapproved PO cannot be issued
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/issue", headers=_auth(checker_a)).status_code == 400
    client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/submit", headers=_auth(owner_a))
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/approve", headers=_auth(owner_a)).status_code == 403
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/approve", headers=_auth(checker_a)).status_code == 200

    # Revise PO -> v2 DRAFT, v1 APPROVED preserved -> approve v2 -> v1 SUPERSEDED
    rev = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/revise", headers=_auth(owner_a),
        json={"delivery_address": "Dock 2, Dubai", "change_summary": "Updated delivery dock"},
    ).json()
    assert rev["current_version_number"] == 2 and rev["approved_version_number"] == 1
    client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/submit", headers=_auth(owner_a))
    app2 = client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/approve", headers=_auth(checker_a)).json()
    vers = {v["version_number"]: v for v in app2["versions"]}
    assert vers[1]["status"] == "SUPERSEDED" and vers[2]["status"] == "APPROVED"
    assert client.post(f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/issue", headers=_auth(checker_a)).status_code == 200

    # 6. Partial GRN -> Inventory sync (NO GL!) -> Over-receipt blocked -> Duplicate GRN blocked -> Final GRN
    g1 = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/goods-receipts", headers=_auth(owner_a),
        json={
            "grn_number": "GRN-4201", "receipt_date": today.isoformat(), "warehouse_location": "Dubai WH-1",
            "sync_inventory": True, "lines": [{"po_line_id": po_line_id, "quantity_received": "6"}],
        },
    )
    assert g1.status_code == 201, g1.text
    assert g1.json()["po_status"] == "PARTIALLY_RECEIVED"
    assert g1.json()["gl_posted"] is False

    # Duplicate GRN blocked
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/goods-receipts", headers=_auth(owner_a),
        json={"grn_number": "GRN-4201", "receipt_date": today.isoformat(), "lines": [{"po_line_id": po_line_id, "quantity_received": "1"}]},
    ).status_code == 400

    # Over-receipt blocked
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/goods-receipts", headers=_auth(owner_a),
        json={"grn_number": "GRN-OVER", "receipt_date": today.isoformat(), "lines": [{"po_line_id": po_line_id, "quantity_received": "5"}]},
    ).status_code == 400

    # Final 4 units
    g2 = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/goods-receipts", headers=_auth(owner_a),
        json={"grn_number": "GRN-4202", "receipt_date": today.isoformat(), "warehouse_location": "Dubai WH-1", "sync_inventory": True, "lines": [{"po_line_id": po_line_id, "quantity_received": "4"}]},
    )
    assert g2.status_code == 201 and g2.json()["po_status"] == "RECEIVED"
    inv_row = db.execute(select(Inventory).where(Inventory.business_id == biz_a.id, Inventory.product_id == prod.id)).scalar_one()
    assert inv_row.stock_quantity == 10
    movs = db.execute(select(InventoryMovement).where(InventoryMovement.business_id == biz_a.id)).scalars().all()
    assert len(movs) == 2 and all(m.journal_entry_id is None for m in movs)

    # 7. Link existing synthetic VendorBill -> 3-way match = MATCHED (zero GL posting!)
    bill = VendorBill(
        id=str(uuid4()), business_id=biz_a.id, supplier_id=sup1_id,
        bill_number="BILL-4201", bill_date=today, due_date=today + timedelta(days=30),
        status=BillStatus.DRAFT.value, currency="AED",
        subtotal=Decimal("200.0000"), tax_amount=Decimal("0.0000"),
        total_amount=Decimal("200.0000"), amount_paid=Decimal("0.0000"), balance_due=Decimal("200.0000"),
        document_reference="PO-4201",
    )
    exp_acc = Account(
        id=str(uuid4()), business_id=biz_a.id, account_code="6060",
        account_name="Synthetic Supplies", account_type="EXPENSE",
        account_subtype="OPERATING_EXPENSE", normal_balance="DEBIT",
        currency="AED", is_active=True,
    )
    db.add(exp_acc)
    db.flush()
    bill.lines.append(
        VendorBillLine(
            line_number=1, description="Synthetic Widget", quantity=Decimal("10.0000"),
            unit_price=Decimal("20.0000"), tax_rate=Decimal("0.0000"),
            tax_amount=Decimal("0.0000"), subtotal=Decimal("200.0000"),
            total_amount=Decimal("200.0000"), account_id=exp_acc.id,
        )
    )
    db.add(bill)
    db.commit()

    lk = client.post(
        f"/api/v1/procurement/{biz_a.id}/purchase-orders/{po_id}/link-bill", headers=_auth(owner_a),
        json={"vendor_bill_id": bill.id},
    )
    assert lk.status_code == 200, lk.text
    assert lk.json()["match"]["match_status"] == "MATCHED"

    # 8. Secure doc upload/download & disallowed ext
    assert client.post(
        f"/api/v1/procurement/{biz_a.id}/documents/PURCHASE_ORDER/{po_id}", headers=_auth(owner_a),
        files={"file": ("bad.exe", b"MZ", "application/octet-stream")},
    ).status_code == 400
    up = client.post(
        f"/api/v1/procurement/{biz_a.id}/documents/PURCHASE_ORDER/{po_id}", headers=_auth(owner_a),
        files={"file": ("../../po.pdf", b"%PDF-1.4 po", "application/pdf")},
    )
    assert up.status_code == 201
    dl = client.get(f"/api/v1/procurement/{biz_a.id}/documents/{up.json()['id']}", headers=_auth(viewer_a))
    assert dl.status_code == 200 and dl.headers["x-content-type-options"] == "nosniff"

    # 9. BI parity (/procurement and /bi) + formula-safe CSV export
    bi_p = client.get(f"/api/v1/procurement/{biz_a.id}/bi/summary", headers=_auth(viewer_a)).json()
    bi_m = client.get(f"/api/v1/bi/{biz_a.id}/procurement", headers=_auth(viewer_a)).json()
    assert bi_p == bi_m
    aed = bi_p["spend_by_currency"][0]
    assert Decimal(aed["ordered_po_total"]) == Decimal("200.0000")
    assert Decimal(aed["received_grn_total"]) == Decimal("200.0000")
    assert Decimal(aed["linked_invoiced_total"]) == Decimal("200.0000")
    assert Decimal(aed["paid_total"]) == Decimal("0.0000")

    csv_res = client.get(f"/api/v1/procurement/{biz_a.id}/suppliers/export", headers=_auth(viewer_a))
    assert csv_res.status_code == 200 and "'=Acme Hardware" in csv_res.text

    # 10. Zero GL journal entries & raw bank account never in audit logs!
    assert db.execute(select(JournalEntry)).scalars().all() == []
    audits = db.execute(select(FinancialAuditEvent).where(FinancialAuditEvent.business_id == biz_a.id)).scalars().all()
    assert all(raw_acct not in str(a.change_summary) for a in audits)
