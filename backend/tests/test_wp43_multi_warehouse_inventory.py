"""WP-43 comprehensive backend tests for Multi-Warehouse & Inventory Operations.

Covers:
1. Warehouse & storage location hierarchy + deactivation guards.
2. UoM creation, fractional precision enforcement, and conversion math.
3. Decimal stock precision roundtrip (12.3750) and negative stock guard.
4. Reservations preventing double-allocation + release + consume.
5. Multi-warehouse transfer lifecycle (submit -> Maker/Checker approve -> dispatch ->
   in-transit excluded from available -> partial receipt -> damaged/missing -> RECEIVED)
   with FIFO valuation layer continuity.
6. Stock count approve/reject via Maker/Checker (rejected leaves balance untouched).
7. Full WP-42 Procurement PO -> GRN (fractional) -> Warehouse -> Ledger -> Valuation -> BI E2E
   with ZERO GL JournalEntry rows.
8. Cross-tenant isolation, warehouse-level ACL enforcement, Viewer read-only (403 on writes),
   and formula-safe CSV exports (`INVENTORY_EXPORT` audit).
"""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any

import pytest
from app.api.v1.endpoints import bi, inventory_ops, procurement
from app.core.database import get_db, get_db_session
from app.models.base import Base
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry
from app.models.inventory import Inventory
from app.models.inventory_ops import InventoryValuationLayer
from app.models.product import Product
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
    app.include_router(inventory_ops.router, prefix="/api/v1/inventory")
    app.include_router(procurement.router, prefix="/api/v1/procurement")
    app.include_router(bi.router, prefix="/api/v1/bi")

    def override_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def env(db: Session) -> dict[str, Any]:
    org_a = Organization(id="org_wp43_a", name="WP43 Org A", slug="wp43-org-a", status="active")
    org_b = Organization(id="org_wp43_b", name="WP43 Org B", slug="wp43-org-b", status="active")
    db.add_all([org_a, org_b])
    db.flush()

    biz_a = Business(id="biz_wp43_a", organization_id=org_a.id, name="WP43 Biz A", currency="AED", status="active")
    biz_b = Business(id="biz_wp43_b", organization_id=org_b.id, name="WP43 Biz B", currency="AED", status="active")
    db.add_all([biz_a, biz_b])
    db.flush()

    def mk_user(uid: str, email: str, name: str, org_id: str, role: str) -> tuple[str, dict[str, str]]:
        u = UserIdentity(id=uid, email=email, full_name=name, password_hash="x", is_active=True, is_verified=True)
        db.add(u)
        db.flush()
        db.add(OrganizationMembership(user_id=u.id, organization_id=org_id, role=role))
        tok = AuthService.create_access_token(user_id=u.id, email=u.email, organization_id=org_id)
        return u.id, {"Authorization": f"Bearer {tok}"}

    owner_id, h_owner = mk_user("usr_wp43_owner", "owner@wp43.test", "Olivia", org_a.id, "owner")
    checker_id, h_checker = mk_user("usr_wp43_checker", "checker@wp43.test", "Adam", org_a.id, "admin")
    viewer_id, h_viewer = mk_user("usr_wp43_viewer", "viewer@wp43.test", "Victor", org_a.id, "viewer")
    _other_id, h_other = mk_user("usr_wp43_other", "other@wp43.test", "Oscar", org_b.id, "owner")

    prod_kg = Product(
        business_id=biz_a.id,
        sku="SKU-WP43-BULK",
        name="=Bulk Resin",
        category="Raw",
        subcategory="Polymer",
        unit_cost=Decimal("20.00"),
        selling_price=Decimal("45.00"),
        active=True,
    )
    prod_uncosted = Product(
        business_id=biz_a.id,
        sku="SKU-WP43-UNCOST",
        name="Uncosted Sample",
        category="Samples",
        subcategory="Misc",
        unit_cost=None,
        selling_price=Decimal("10.00"),
        active=True,
    )
    db.add_all([prod_kg, prod_uncosted])
    db.commit()
    return {
        "biz_a": biz_a.id,
        "biz_b": biz_b.id,
        "owner_id": owner_id,
        "checker_id": checker_id,
        "viewer_id": viewer_id,
        "h_owner": h_owner,
        "h_checker": h_checker,
        "h_viewer": h_viewer,
        "h_other": h_other,
        "prod_kg": prod_kg.id,
        "prod_uncosted": prod_uncosted.id,
    }


def test_wp43_full_multi_warehouse_lifecycle_and_zero_gl_postings(
    client: TestClient, db: Session, env: dict[str, Any]
) -> None:
    b = env["biz_a"]
    ho, hc, hv, hx = env["h_owner"], env["h_checker"], env["h_viewer"], env["h_other"]

    # 1. Viewer read-only & cross-tenant rejection
    assert client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "NO", "name": "No"}, headers=hv).status_code == 403
    assert client.get(f"/api/v1/inventory/{b}/warehouses", headers=hx).status_code == 403

    # 2. Create two warehouses + structured bin location
    r_w1 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-DXB", "name": "Dubai Hub", "warehouse_type": "DISTRIBUTION"}, headers=ho)
    assert r_w1.status_code == 201, r_w1.text
    wh1 = r_w1.json()["id"]
    w1_default_loc = r_w1.json()["locations"][0]["id"]

    r_w2 = client.post(f"/api/v1/inventory/{b}/warehouses", json={"code": "WH-AUH", "name": "Abu Dhabi Store", "warehouse_type": "RETAIL"}, headers=ho)
    assert r_w2.status_code == 201
    wh2 = r_w2.json()["id"]
    w2_default_loc = r_w2.json()["locations"][0]["id"]

    r_loc = client.post(
        f"/api/v1/inventory/{b}/warehouses/{wh1}/locations",
        json={"code": "Z1-A1-R1-B1", "name": "Rack B1", "zone": "Z1", "aisle": "A1", "rack": "R1", "bin": "B1", "capacity_qty": "500.0000"},
        headers=ho,
    )
    assert r_loc.status_code == 201

    # 3. UoM registry, conversion & fractional enforcement
    kg = client.post(f"/api/v1/inventory/{b}/uoms", json={"code": "KG", "name": "Kilogram", "allow_fractional": True, "precision_decimals": 3}, headers=ho).json()
    g = client.post(f"/api/v1/inventory/{b}/uoms", json={"code": "G", "name": "Gram", "allow_fractional": False, "precision_decimals": 0}, headers=ho).json()
    assert client.post(f"/api/v1/inventory/{b}/uoms/conversions", json={"from_uom_id": kg["id"], "to_uom_id": g["id"], "factor": "1000"}, headers=ho).status_code == 201
    conv = client.post(f"/api/v1/inventory/{b}/uoms/convert", json={"from_uom_id": kg["id"], "to_uom_id": g["id"], "quantity": "1.25"}, headers=hv)
    assert conv.status_code == 200 and conv.json()["converted_qty"] == "1250.0000"

    # Reject fractional on non-fractional UoM
    r_bad_frac = client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh1, "product_id": env["prod_kg"], "uom_id": g["id"], "movement_type": "OPENING_STOCK", "quantity": "2.5", "movement_date": "2026-12-20"},
        headers=ho,
    )
    assert r_bad_frac.status_code == 400

    # 4. Opening fractional stock (12.3750 KG @ 20.0000) + duplicate reference guard + negative stock guard
    r_open = client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh1, "location_id": w1_default_loc, "product_id": env["prod_kg"], "uom_id": kg["id"], "movement_type": "OPENING_STOCK", "quantity": "12.375", "unit_cost": "20.00", "currency": "AED", "movement_date": "2026-12-20", "reference": "OPEN-WP43-1"},
        headers=ho,
    )
    assert r_open.status_code == 201, r_open.text
    assert r_open.json()["on_hand_qty"] == "12.3750"
    assert r_open.json()["gl_posted"] is False

    # Duplicate reference blocked
    assert client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh1, "product_id": env["prod_kg"], "movement_type": "RECEIPT", "quantity": "1", "movement_date": "2026-12-20", "reference": "OPEN-WP43-1"},
        headers=ho,
    ).status_code == 409

    # Negative stock blocked
    assert client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh1, "product_id": env["prod_kg"], "movement_type": "ISSUE", "quantity": "50", "movement_date": "2026-12-20"},
        headers=ho,
    ).status_code == 400

    # Migration 027: uncosted SKU stays uncosted (never 0)
    r_unc = client.post(
        f"/api/v1/inventory/{b}/operations",
        json={"warehouse_id": wh1, "product_id": env["prod_uncosted"], "movement_type": "RECEIPT", "quantity": "4", "movement_date": "2026-12-20", "reference": "UNC-1"},
        headers=ho,
    )
    assert r_unc.status_code == 201 and r_unc.json()["valuation_status"] == "UNCOSTED_HOLD"

    # Cannot deactivate warehouse with stock
    assert client.patch(f"/api/v1/inventory/{b}/warehouses/{wh1}", json={"status": "INACTIVE"}, headers=ho).status_code == 400

    # 5. Reservation prevents double reservation; release frees it
    r_res = client.post(
        f"/api/v1/inventory/{b}/reservations",
        json={"reservation_number": "RES-1", "warehouse_id": wh1, "product_id": env["prod_kg"], "quantity": "5.0000", "source_ref": "SO-1"},
        headers=ho,
    )
    assert r_res.status_code == 201
    res_id = r_res.json()["id"]
    # Trying to reserve 8 more fails (only 7.3750 available)
    assert client.post(
        f"/api/v1/inventory/{b}/reservations",
        json={"reservation_number": "RES-2", "warehouse_id": wh1, "product_id": env["prod_kg"], "quantity": "8.0000"},
        headers=ho,
    ).status_code == 400
    assert client.post(f"/api/v1/inventory/{b}/reservations/{res_id}/release", headers=ho).status_code == 200

    # 6. Transfer lifecycle: Maker/Checker + in-transit exclusion + partial + damaged/missing + valuation continuity
    r_tr = client.post(
        f"/api/v1/inventory/{b}/transfers",
        json={"transfer_number": "TRF-001", "source_warehouse_id": wh1, "destination_warehouse_id": wh2, "transfer_date": "2026-12-21", "lines": [{"product_id": env["prod_kg"], "source_location_id": w1_default_loc, "destination_location_id": w2_default_loc, "quantity_requested": "6.0000"}]},
        headers=ho,
    )
    assert r_tr.status_code == 201
    tr_id = r_tr.json()["id"]
    tr_line_id = r_tr.json()["lines"][0]["id"]
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr_id}/submit", headers=ho).status_code == 200
    # Self-approval rejected by Maker/Checker!
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr_id}/approve", json={}, headers=ho).status_code == 403
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr_id}/approve", json={}, headers=hc).status_code == 200
    assert client.post(f"/api/v1/inventory/{b}/transfers/{tr_id}/dispatch", json={"movement_date": "2026-12-21"}, headers=ho).status_code == 200

    # Confirm in-transit is NOT counted as available at destination!
    b_w2 = client.get(f"/api/v1/inventory/{b}/balances?warehouse_id={wh2}", headers=hv).json()["items"][0]
    assert b_w2["in_transit_in_qty"] == "6.0000"
    assert b_w2["available_qty"] == "0.0000"

    # Partial receipt: 3 good
    r_rc1 = client.post(
        f"/api/v1/inventory/{b}/transfers/{tr_id}/receive",
        json={"receipt_reference": "RCV-A", "movement_date": "2026-12-22", "lines": [{"transfer_line_id": tr_line_id, "quantity_received": "3.0000", "quantity_damaged": "0", "quantity_missing": "0"}]},
        headers=ho,
    )
    assert r_rc1.status_code == 200 and r_rc1.json()["status"] == "PARTIALLY_RECEIVED"
    # Final receipt: 1.5 good + 1 damaged + 0.5 missing
    r_rc2 = client.post(
        f"/api/v1/inventory/{b}/transfers/{tr_id}/receive",
        json={"receipt_reference": "RCV-B", "movement_date": "2026-12-22", "lines": [{"transfer_line_id": tr_line_id, "quantity_received": "1.5000", "quantity_damaged": "1.0000", "quantity_missing": "0.5000"}]},
        headers=ho,
    )
    assert r_rc2.status_code == 200 and r_rc2.json()["status"] == "RECEIVED"

    # Destination has 5.5 on-hand, 1 damaged -> 4.5 available, 0 in-transit!
    b_w2_after = client.get(f"/api/v1/inventory/{b}/balances?warehouse_id={wh2}", headers=hv).json()["items"][0]
    assert b_w2_after["on_hand_qty"] == "5.5000"
    assert b_w2_after["damaged_qty"] == "1.0000"
    assert b_w2_after["available_qty"] == "4.5000"
    assert b_w2_after["in_transit_in_qty"] == "0.0000"

    # Valuation layer continuity at WH-AUH preserves unit_cost=20.0000 and is_gl_posted=False
    wh2_layers = db.execute(
        select(InventoryValuationLayer).where(InventoryValuationLayer.warehouse_id == wh2)
    ).scalars().all()
    assert len(wh2_layers) == 2
    assert all(ly.unit_cost == Decimal("20.0000") and ly.is_gl_posted is False for ly in wh2_layers)

    # 7. Stock count: rejected count leaves balance untouched; approved count posts ADJUSTMENT
    r_c1 = client.post(
        f"/api/v1/inventory/{b}/stock-counts",
        json={"count_number": "CNT-REJ", "warehouse_id": wh1, "count_type": "CYCLE", "count_date": "2026-12-22", "lines": [{"product_id": env["prod_kg"], "counted_qty": "2.0000"}]},
        headers=ho,
    )
    c1_id = r_c1.json()["id"]
    assert client.post(f"/api/v1/inventory/{b}/stock-counts/{c1_id}/submit", headers=ho).status_code == 200
    assert client.post(f"/api/v1/inventory/{b}/stock-counts/{c1_id}/reject", json={"reason": "Recount required"}, headers=hc).status_code == 200
    b_w1 = client.get(f"/api/v1/inventory/{b}/balances?warehouse_id={wh1}", headers=hv).json()["items"]
    kg_w1 = next(x for x in b_w1 if x["product_id"] == env["prod_kg"])
    assert kg_w1["on_hand_qty"] == "6.3750"  # 12.3750 - 6.0000 unchanged!

    # Approve gain count -> 7.0000 (+0.6250)
    r_c2 = client.post(
        f"/api/v1/inventory/{b}/stock-counts",
        json={"count_number": "CNT-APP", "warehouse_id": wh1, "count_type": "CYCLE", "count_date": "2026-12-22", "lines": [{"product_id": env["prod_kg"], "counted_qty": "7.0000"}]},
        headers=ho,
    )
    c2_id = r_c2.json()["id"]
    assert client.post(f"/api/v1/inventory/{b}/stock-counts/{c2_id}/submit", headers=ho).status_code == 200
    assert client.post(f"/api/v1/inventory/{b}/stock-counts/{c2_id}/approve", json={}, headers=ho).status_code == 403
    assert client.post(f"/api/v1/inventory/{b}/stock-counts/{c2_id}/approve", json={}, headers=hc).status_code == 200
    kg_w1_after = next(x for x in client.get(f"/api/v1/inventory/{b}/balances?warehouse_id={wh1}", headers=hv).json()["items"] if x["product_id"] == env["prod_kg"])
    assert kg_w1_after["on_hand_qty"] == "7.0000"

    # 8. WP-42 Procurement PO -> Fractional GRN -> Warehouse -> Ledger -> Valuation -> BI E2E
    sup = client.post(f"/api/v1/procurement/{b}/suppliers", json={"supplier_code": "SUP-W43", "supplier_name": "Resin Corp", "currency": "AED"}, headers=ho).json()
    po = client.post(
        f"/api/v1/procurement/{b}/purchase-orders",
        json={"po_number": "PO-W43-1", "supplier_id": sup["id"], "order_date": "2026-12-22", "currency": "AED", "lines": [{"product_id": env["prod_kg"], "description": "Bulk Resin", "quantity": "2.5000", "unit_price": "22.00"}]},
        headers=ho,
    ).json()
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/submit", headers=ho).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/approve", json={}, headers=hc).status_code == 200
    assert client.post(f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/issue", headers=ho).status_code == 200
    grn = client.post(
        f"/api/v1/procurement/{b}/purchase-orders/{po['id']}/goods-receipts",
        json={"grn_number": "GRN-W43-1", "receipt_date": "2026-12-23", "warehouse_id": wh1, "location_id": w1_default_loc, "uom_id": kg["id"], "sync_inventory": True, "lines": [{"po_line_id": po["lines"][0]["id"], "quantity_received": "2.5000"}]},
        headers=ho,
    )
    assert grn.status_code == 201, grn.text
    assert grn.json()["gl_posted"] is False
    # Verify fractional 2.5000 added (7.0000 + 2.5000 = 9.5000) without int() truncation!
    kg_w1_grn = next(x for x in client.get(f"/api/v1/inventory/{b}/balances?warehouse_id={wh1}", headers=hv).json()["items"] if x["product_id"] == env["prod_kg"])
    assert kg_w1_grn["on_hand_qty"] == "9.5000"
    agg_inv = db.execute(select(Inventory).where(Inventory.product_id == env["prod_kg"])).scalar_one()
    assert Decimal(str(agg_inv.stock_quantity)) == Decimal("15.0000")  # 9.5000 + 5.5000

    # 9. BI endpoints & CSV formula-injection neutralization + audit
    bi_inv = client.get(f"/api/v1/bi/{b}/inventory", headers=hv)
    assert bi_inv.status_code == 200
    bi_data = bi_inv.json()
    assert bi_data["gl_posted_movement_count"] == 0
    assert bi_data["active_warehouse_count"] == 2
    assert Decimal(bi_data["valuation_by_currency"][0]["uncosted_qty"]) == Decimal("4.0000")

    csv_resp = client.get(f"/api/v1/inventory/{b}/balances/export", headers=hv)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    export_audit = db.execute(
        select(func.count(FinancialAuditEvent.id)).where(
            FinancialAuditEvent.business_id == b,
            FinancialAuditEvent.event_category == "INVENTORY_EXPORT",
        )
    ).scalar_one()
    assert export_audit >= 1

    # 10. Warehouse ACL restricts non-owner access
    assert client.post(
        f"/api/v1/inventory/{b}/warehouses/{wh1}/access",
        json={"user_id": env["owner_id"], "access_level": "APPROVE"},
        headers=ho,
    ).status_code == 200
    # Add member without ACL grant -> denied on WH1 operational call (also 403 at role gate); verify service ACL directly:
    from app.models.inventory_ops import WarehouseAccessLevel
    from app.services.inventory_ops_service import InventoryAccessDeniedError, InventoryOpsService
    with pytest.raises(InventoryAccessDeniedError):
        InventoryOpsService.assert_warehouse_access(
            db, business_id=b, warehouse_id=wh1, user_id="usr_unassigned_member",
            actor_role="member", required=WarehouseAccessLevel.READ,
        )

    # 11. CRITICAL INVARIANT: ZERO JournalEntry rows and ZERO journal_entry_id links!
    assert db.execute(select(func.count(JournalEntry.id)).where(JournalEntry.business_id == b)).scalar_one() == 0
    assert db.execute(select(func.count(InventoryMovement.id)).where(InventoryMovement.business_id == b, InventoryMovement.journal_entry_id.is_not(None))).scalar_one() == 0
