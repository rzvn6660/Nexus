"""WP-50T Release Preparation Regression Tests.

Covers:
1. Dormant GL cost guards in POSBridgeService.sync_sale_to_ledger (4-state semantics
   including legacy `Uncataloged Product*` 0.00 -> UNCOSTED_HOLD, never zero COGS).
2. Dormant GL cost guards in InventoryAccountingService (record_receipt,
   create_stock_adjustment, approve_and_post_adjustment, reconcile_inventory_with_gl).
3. MerchantOnboardingService CSV 4-state cost validation & rejection of malformed
   strings (`'0 items'`, `'10abc'`, negatives) and ambiguous placeholders (`'TBD'`,
   `'UNKNOWN'`, `'Uncataloged Product*'` with `0.00`).

Synthetic in-memory SQLite data only — zero real postings or accounting activation.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from app.models.base import Base
from app.models.customer import Customer
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry
from app.models.inventory import Inventory
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.finance.chart_of_accounts_service import ChartOfAccountsService
from app.services.finance.inventory_accounting_service import InventoryAccountingService
from app.services.finance.pos_bridge_service import POSBridgeService
from app.services.merchant_onboarding_service import MerchantOnboardingService
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db() -> Generator[Session, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def _seed_tenant(db: Session, suffix: str = "t") -> tuple[Organization, Business, UserIdentity]:
    org = Organization(id=f"org_50t_{suffix}", name="WP50T Org", slug=f"wp50t-{suffix}", status="active")
    biz = Business(id=f"biz_50t_{suffix}", organization_id=org.id, name="WP50T Biz", currency="AED", status="active")
    user = UserIdentity(
        id=f"u_50t_{suffix}",
        email=f"owner_{suffix}@wp50t.test",
        full_name="Owner",
        password_hash="hashed",
        is_active=True,
        is_verified=True,
    )
    db.add_all([org, biz, user])
    db.flush()
    db.add(OrganizationMembership(user_id=user.id, organization_id=org.id, role="owner"))
    db.flush()
    return org, biz, user


def test_50t_pos_bridge_dormant_four_state_cost_guards(db: Session) -> None:
    """POSBridgeService must hold legacy `Uncataloged Product*` 0.00 as UNCOSTED_HOLD,
    recognize EXPLICIT_ZERO_COST as confirmed zero without hold, and skip NOT_APPLICABLE.
    """
    _, biz, user = _seed_tenant(db, "pos")
    ChartOfAccountsService.seed_default_chart_of_accounts(db, biz.id, currency="AED")
    b = biz.id

    cust = Customer(
        business_id=b, customer_code="C-50T", name="Buyer T", email="t@50t.test",
        city="Dubai", customer_segment="SMB", acquisition_date=date(2026, 12, 1),
    )
    p_known = Product(business_id=b, sku="TP-K", name="Router", category="HW", subcategory="Net", unit_cost=Decimal("40.00"), selling_price=Decimal("100.00"), active=True)
    p_zero = Product(business_id=b, sku="TP-Z", name="Free Promo Sticker", category="Promo", subcategory="Free", unit_cost=Decimal("0.00"), selling_price=Decimal("20.00"), active=True)
    p_na = Product(business_id=b, sku="TP-NA", name="Consulting Hour", category="Svc", subcategory="Advisory", unit_cost=None, cost_applicability="NOT_APPLICABLE", selling_price=Decimal("150.00"), active=True)
    p_hist = Product(business_id=b, sku="TP-H", name="Uncataloged Product LEG-50T", category="Misc", subcategory="Misc", unit_cost=Decimal("0.00"), selling_price=Decimal("60.00"), active=True)
    db.add_all([cust, p_known, p_zero, p_na, p_hist])
    db.flush()

    def _mk_sale(num: str, items: list[tuple[Product, Decimal]]) -> Sale:
        total = sum(p.selling_price * q for p, q in items)
        s = Sale(
            business_id=b, customer_id=cust.id, transaction_number=num,
            transaction_date=datetime(2026, 12, 15, tzinfo=UTC),
            subtotal=total, discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"),
            total_amount=total, status="completed",
        )
        db.add(s)
        db.flush()
        for p, q in items:
            db.add(SaleItem(
                sale_id=s.id, product_id=p.id, quantity=int(q),
                unit_price=p.selling_price, discount_amount=Decimal("0.00"),
                line_total=p.selling_price * q,
            ))
        db.flush()
        return s

    s_hist = _mk_sale("ST-HIST", [(p_hist, Decimal("1"))])
    s_zero = _mk_sale("ST-ZERO", [(p_zero, Decimal("1"))])
    s_na = _mk_sale("ST-NA", [(p_na, Decimal("1"))])
    s_mix = _mk_sale("ST-MIX", [(p_known, Decimal("2")), (p_zero, Decimal("1")), (p_na, Decimal("1"))])
    db.commit()

    r_hist = POSBridgeService.sync_sale_to_ledger(db, b, s_hist.id, posted_by=user.id)
    assert r_hist["uncosted_hold"] is True
    assert r_hist["uncosted_items_count"] == 1
    assert r_hist["total_cogs_recognized"] == "UNAVAILABLE"

    r_zero = POSBridgeService.sync_sale_to_ledger(db, b, s_zero.id, posted_by=user.id)
    assert r_zero["uncosted_hold"] is False
    assert r_zero["uncosted_items_count"] == 0
    assert Decimal(r_zero["total_cogs_recognized"]) == Decimal("0.0000")

    r_na = POSBridgeService.sync_sale_to_ledger(db, b, s_na.id, posted_by=user.id)
    assert r_na["uncosted_hold"] is False
    assert r_na["uncosted_items_count"] == 0
    assert Decimal(r_na["total_cogs_recognized"]) == Decimal("0.0000")

    r_mix = POSBridgeService.sync_sale_to_ledger(db, b, s_mix.id, posted_by=user.id)
    assert r_mix["uncosted_hold"] is False
    assert r_mix["uncosted_items_count"] == 0
    assert Decimal(r_mix["total_cogs_recognized"]) == Decimal("80.0000")


def test_50t_inventory_accounting_four_state_guards_and_reconciliation(db: Session) -> None:
    """InventoryAccountingService must never post GL or treat legacy uncataloged 0.00
    or NOT_APPLICABLE as valued, and must preserve EXPLICIT_ZERO_COST separately.
    """
    _, biz, user = _seed_tenant(db, "inv")
    b = biz.id

    p_known = Product(business_id=b, sku="IA-K", name="Switch", category="HW", subcategory="Net", unit_cost=Decimal("50.00"), selling_price=Decimal("100.00"), active=True)
    p_zero = Product(business_id=b, sku="IA-Z", name="Free Sample Kit", category="Promo", subcategory="Free", unit_cost=Decimal("0.00"), selling_price=Decimal("10.00"), active=True)
    p_na = Product(business_id=b, sku="IA-NA", name="Onboarding Fee", category="Svc", subcategory="Fee", unit_cost=None, cost_applicability="NOT_APPLICABLE", selling_price=Decimal("200.00"), active=True)
    p_hist = Product(business_id=b, sku="IA-H", name="Uncataloged Product OLD-9", category="Misc", subcategory="Misc", unit_cost=Decimal("0.00"), selling_price=Decimal("30.00"), active=True)
    p_null = Product(business_id=b, sku="IA-U", name="Unnamed Costless Item", category="Misc", subcategory="Misc", unit_cost=None, selling_price=Decimal("25.00"), active=True)
    db.add_all([p_known, p_zero, p_na, p_hist, p_null])
    db.flush()

    m_hist = InventoryAccountingService.record_receipt(
        db, b, p_hist.id, 4, unit_cost=None, reference="RCP-HIST", posted_by=user.id, actor_role="owner"
    )
    assert m_hist.unit_cost is None
    assert m_hist.total_cost is None
    assert m_hist.valuation_status == "UNCOSTED_HOLD"
    assert m_hist.journal_entry_id is None

    m_zero = InventoryAccountingService.record_receipt(
        db, b, p_zero.id, 3, unit_cost=Decimal("0.00"), reference="RCP-ZERO", posted_by=user.id, actor_role="owner"
    )
    assert m_zero.unit_cost == Decimal("0.0000")
    assert m_zero.total_cost == Decimal("0.0000")
    assert m_zero.valuation_status == "EXPLICIT_ZERO_COST"
    assert m_zero.journal_entry_id is None

    m_na = InventoryAccountingService.record_receipt(
        db, b, p_na.id, 1, unit_cost=None, reference="RCP-NA", posted_by=user.id, actor_role="owner"
    )
    assert m_na.unit_cost is None
    assert m_na.total_cost is None
    assert m_na.valuation_status == "NOT_APPLICABLE"
    assert m_na.journal_entry_id is None

    adj_hist = InventoryAccountingService.create_stock_adjustment(
        db, b, p_hist.id, counted_quantity=6, reason_code="STOCKTAKE_GAIN", reference="ADJ-HIST"
    )
    assert adj_hist.unit_cost is None
    assert adj_hist.valuation_status == "UNCOSTED_HOLD"
    posted_adj = InventoryAccountingService.approve_and_post_adjustment(
        db, b, adj_hist.id, approved_by=user.id, actor_role="owner"
    )
    assert posted_adj.journal_entry_id is None

    db.add(Inventory(business_id=b, product_id=p_known.id, stock_quantity=Decimal("2"), reorder_threshold=Decimal("0")))
    db.add(Inventory(business_id=b, product_id=p_null.id, stock_quantity=Decimal("5"), reorder_threshold=Decimal("0")))
    db.commit()

    # Assert strictly zero GL JournalEntry postings were created by uncosted/zero/NA movements
    assert db.execute(select(JournalEntry).where(JournalEntry.business_id == b)).scalars().all() == []

    rec = InventoryAccountingService.reconcile_inventory_with_gl(db, b, as_of_date=date(2026, 12, 15))
    by_sku = {row["sku"]: row for row in rec["items"]}
    assert by_sku["IA-K"]["status"] == "VALUED"
    assert by_sku["IA-Z"]["status"] == "EXPLICIT_ZERO_COST"
    assert by_sku["IA-NA"]["status"] == "NOT_APPLICABLE"
    assert by_sku["IA-H"]["status"] == "UNAVAILABLE_MISSING_COST"
    assert by_sku["IA-U"]["status"] == "UNAVAILABLE_MISSING_COST"
    assert rec["uncosted_sku_count"] == 2
    assert rec["costed_sku_count"] == 2
    assert Decimal(rec["operational_valuation_costed"]) == Decimal("100.0000")
    assert rec["valuation_status"] == "PARTIALLY_UNAVAILABLE_MISSING_COSTS"
    assert db.execute(select(InventoryMovement).where(InventoryMovement.business_id == b)).scalars().all()


def test_50t_merchant_onboarding_csv_four_state_cost_validation(db: Session) -> None:
    """MerchantOnboardingService must classify empty/ambiguous/uncataloged-zero as NULL
    (UNKNOWN_COST), support explicit NOT_APPLICABLE and EXPLICIT_ZERO_COST, and block
    malformed strings such as '0 items', '10abc', or negative numbers.
    """
    org, biz, user = _seed_tenant(db, "onb")
    csv_bytes = (
        b"sku,name,selling_price,unit_cost\n"
        b"ONB-KNOWN,Rack Server,100.00,45.50\n"
        b"ONB-ZERO,Free Sample Badge,10.00,0.00\n"
        b"ONB-EMPTY,Missing Cost Item,50.00,\n"
        b"ONB-TBD,Pending Cost Item,60.00,TBD\n"
        b"ONB-NA,Advisory Service,120.00,NOT_APPLICABLE\n"
        b"ONB-HIST,Uncataloged Product 999,40.00,0.00\n"
        b"ONB-BAD1,Bad Trailing Text,20.00,0 items\n"
        b"ONB-BAD2,Bad Alpha Mix,20.00,10abc\n"
        b"ONB-NEG,Negative Cost,20.00,-5.00\n"
    )
    upload = MerchantOnboardingService.inspect_and_stage_file(
        filename="wp50t_products.csv",
        content_bytes=csv_bytes,
        business_id=biz.id,
    )
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db,
        business_id=biz.id,
        organization_id=org.id,
        owner_user_id=user.id,
        file_id=upload.file_id,
        target_domain="products",
        column_mapping={
            "sku": "sku",
            "name": "name",
            "selling_price": "selling_price",
            "unit_cost": "unit_cost",
        },
        duplicate_resolution="reject",
    )

    assert preview.rows_total == 9
    assert preview.rows_valid == 6
    assert preview.rows_quarantined == 3
    # ONB-EMPTY, ONB-TBD, and ONB-HIST (NOT ONB-NA or ONB-ZERO!)
    assert preview.financial_reconciliation.uncosted_items_count == 3

    exec_res = MerchantOnboardingService.execute_authorized_import(
        db=db,
        business_id=biz.id,
        organization_id=org.id,
        owner_user_id=user.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="WP50T QA Owner",
    )
    assert exec_res.rows_imported == 6

    prods = {p.sku: p for p in db.execute(select(Product).where(Product.business_id == biz.id)).scalars().all()}
    assert prods["ONB-KNOWN"].unit_cost == Decimal("45.50")
    assert prods["ONB-ZERO"].unit_cost == Decimal("0.00")
    assert prods["ONB-ZERO"].cost_applicability == "APPLICABLE"
    assert prods["ONB-EMPTY"].unit_cost is None
    assert prods["ONB-TBD"].unit_cost is None
    assert prods["ONB-HIST"].unit_cost is None
    assert prods["ONB-NA"].unit_cost is None
    assert prods["ONB-NA"].cost_applicability == "NOT_APPLICABLE"
    assert "ONB-BAD1" not in prods
    assert "ONB-BAD2" not in prods
    assert "ONB-NEG" not in prods
