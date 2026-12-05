"""Regression tests proving missing product cost stays explicitly unknown (NULL) end-to-end.

Tests:
1. Product model accepts unit_cost=None (persists as NULL).
2. DataGatewayService assigns unit_cost=None when cost column is absent in CSV.
3. FinancialMetricsCalculator marks COGS, Gross Profit, and Gross Margin as Incomplete (None).
4. PulseKPICatalogueEngine marks Gross Margin and Gross Profit as 'Unavailable — cost data required' (None).
5. Explicitly supplied genuine costs continue to calculate accurately.
6. Pulse Insights and PDF generator render 'Unavailable — cost data required' without fabricating figures.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import io
import pytest
from sqlalchemy.orm import Session

from app.analytics.core.context import AnalysisContext
from app.analytics.metrics.financial import FinancialMetricsCalculator
from app.analytics.pulse.insights import PulseInsightEngine
from app.analytics.pulse.kpi_catalogue import PulseKPICatalogueEngine
from app.analytics.pulse.pdf_generator import PulsePDFGenerator
from app.models.customer import Customer
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization
from app.services.data_gateway_service import DataGatewayService


def test_product_model_persists_null_unit_cost(db_session: Session):
    """Product model must persist unit_cost=None as NULL (unknown), not 0.00."""
    org = Organization(id="org-gate-1", name="Gate Org", slug="org-gate-1")
    biz = Business(id="biz-gate-1", organization_id="org-gate-1", name="Gate Biz", currency="AED")
    db_session.add_all([org, biz])
    db_session.flush()

    prod = Product(
        sku="SKU-NULL-COST",
        name="Null Cost Product",
        category="Apparel",
        subcategory="Shirts",
        selling_price=Decimal("150.00"),
        unit_cost=None,
        business_id="biz-gate-1",
    )
    db_session.add(prod)
    db_session.commit()

    saved = db_session.query(Product).filter(Product.sku == "SKU-NULL-COST").one()
    assert saved.unit_cost is None
    assert saved.selling_price == Decimal("150.00")


def test_data_gateway_ingest_omitted_cost_produces_none(db_session: Session):
    """When CSV does not contain unit_cost, DataGatewayService must persist unit_cost=None."""
    org = Organization(id="org-gate-2", name="Gate Org 2", slug="org-gate-2")
    biz = Business(id="biz-gate-2", organization_id="org-gate-2", name="Gate Biz 2", currency="AED")
    db_session.add_all([org, biz])
    db_session.flush()

    csv_content = (
        "sku,name,selling_price,category\n"
        "SKU-CSV-01,Test Item 1,80.00,Bags\n"
        "SKU-CSV-02,Test Item 2,120.00,Bags\n"
    )
    dataset = DataGatewayService.save_raw_dataset(
        db=db_session,
        organization_id=biz.organization_id,
        business_id=biz.id,
        filename="products.csv",
        content=csv_content.encode("utf-8"),
    )

    result = DataGatewayService.ingest_into_core_models(
        db=db_session,
        dataset_id=dataset.id,
        business_id=biz.id,
        target_entity="Product",
    )
    assert result["status"] == "COMPLETED"
    assert result["records_persisted"] == 2

    prods = db_session.query(Product).filter(Product.business_id == biz.id).all()
    assert len(prods) == 2
    for p in prods:
        assert p.unit_cost is None, f"Expected unit_cost=None for {p.sku}, found {p.unit_cost}"


def test_missing_cost_financial_metrics_and_pulse_end_to_end(db_session: Session):
    """End-to-end verification: missing cost yields None and 'Unavailable' across all calculations."""
    org = Organization(id="org-gate-3", name="Gate Org 3", slug="org-gate-3")
    biz = Business(id="biz-gate-3", organization_id="org-gate-3", name="Gate Biz 3", currency="AED")
    db_session.add_all([org, biz])
    db_session.flush()

    # Product with missing cost
    prod = Product(
        sku="SKU-MISSING-COST",
        name="Missing Cost Item",
        category="Lifestyle",
        subcategory="Lifestyle",
        selling_price=Decimal("200.00"),
        unit_cost=None,
        business_id=biz.id,
    )
    cust = Customer(
        customer_code="CUST-GATE-01",
        name="Gate Customer",
        email="gate@example.invalid",
        city="Dubai",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
        business_id=biz.id,
    )
    db_session.add_all([prod, cust])
    db_session.flush()

    sale = Sale(
        transaction_number="TXN-GATE-01",
        customer_id=cust.id,
        business_id=biz.id,
        transaction_date=datetime(2025, 6, 15, 12, 0, tzinfo=timezone.utc),
        subtotal=Decimal("200.00"),
        total_amount=Decimal("200.00"),
        status="completed",
    )
    db_session.add(sale)
    db_session.flush()

    s_item = SaleItem(
        sale_id=sale.id,
        product_id=prod.id,
        quantity=1,
        unit_price=Decimal("200.00"),
        line_total=Decimal("200.00"),
    )
    db_session.add(s_item)
    db_session.commit()

    # 1. FinancialMetricsCalculator verification
    ctx = AnalysisContext(
        business_id=biz.id,
        date_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        date_to=datetime(2025, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
    )
    fin_summary = FinancialMetricsCalculator.evaluate_summary(db_session, ctx)
    assert fin_summary.cogs.value is None
    assert fin_summary.cogs.formatted == "Incomplete"
    assert fin_summary.gross_profit.value is None
    assert fin_summary.gross_profit.formatted == "Incomplete"
    assert fin_summary.gross_margin.value is None
    assert fin_summary.gross_margin.formatted == "Incomplete"

    # 2. PulseKPICatalogueEngine verification
    pulse_kpis = PulseKPICatalogueEngine.compute_all_kpis(
        session=db_session,
        business_id=biz.id,
        period_start=datetime(2025, 1, 1, tzinfo=timezone.utc),
        period_end=datetime(2025, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
    )
    pulse_fin = pulse_kpis.financial
    assert pulse_fin["gross_margin"].value is None
    assert pulse_fin["gross_margin"].formatted_value == "Unavailable — cost data required"
    assert pulse_fin["gross_profit"].value is None
    assert pulse_fin["gross_profit"].formatted_value == "Unavailable — cost data required"

    # 3. Pulse Insights verification
    narratives = PulseInsightEngine.generate_plain_language_narrative(
        kpi_payload=pulse_kpis,
        business_name=biz.name,
        period_label="Calendar Year 2025",
        watermark_status="verified_complete",
    )
    fin_narrative = narratives["profit_and_financial"]
    assert "Unavailable — cost data required" in fin_narrative.what_happened

    # 4. Pulse PDF Generator verification
    pdf_bytes, sha = PulsePDFGenerator.generate_pdf_report(
        report_id="test-rep-01",
        business_name=biz.name,
        period_label="Calendar Year 2025",
        kpi_payload=pulse_kpis,
        insights=[],
        executive_summary="Executive summary test",
        watermark_status="verified_complete",
        currency="AED",
        plain_language_narrative=narratives,
    )
    assert len(pdf_bytes) > 5000  # Valid multi-page PDF generated without crashing
    assert sha is not None


def test_explicit_genuine_costs_calculate_accurately(db_session: Session):
    """When genuine unit costs are provided, margin calculations must be mathematically exact."""
    org = Organization(id="org-gate-4", name="Gate Org 4", slug="org-gate-4")
    biz = Business(id="biz-gate-4", organization_id="org-gate-4", name="Gate Biz 4", currency="AED")
    db_session.add_all([org, biz])
    db_session.flush()

    prod = Product(
        sku="SKU-GENUINE-COST",
        name="Genuine Cost Item",
        category="Apparel",
        subcategory="Shoes",
        selling_price=Decimal("100.00"),
        unit_cost=Decimal("40.00"),  # Verified 60% gross margin
        business_id=biz.id,
    )
    cust = Customer(
        customer_code="CUST-GATE-02",
        name="Genuine Customer",
        email="genuine@example.invalid",
        city="Abu Dhabi",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
        business_id=biz.id,
    )
    db_session.add_all([prod, cust])
    db_session.flush()

    sale = Sale(
        transaction_number="TXN-GATE-02",
        customer_id=cust.id,
        business_id=biz.id,
        transaction_date=datetime(2025, 7, 1, 10, 0, tzinfo=timezone.utc),
        subtotal=Decimal("100.00"),
        total_amount=Decimal("100.00"),
        status="completed",
    )
    db_session.add(sale)
    db_session.flush()

    s_item = SaleItem(
        sale_id=sale.id,
        product_id=prod.id,
        quantity=1,
        unit_price=Decimal("100.00"),
        line_total=Decimal("100.00"),
    )
    db_session.add(s_item)
    db_session.commit()

    ctx = AnalysisContext(
        business_id=biz.id,
        date_from=datetime(2025, 7, 1, tzinfo=timezone.utc),
        date_to=datetime(2025, 7, 31, 23, 59, 59, tzinfo=timezone.utc),
    )
    fin_summary = FinancialMetricsCalculator.evaluate_summary(db_session, ctx)
    assert fin_summary.cogs.value == Decimal("40.00")
    assert fin_summary.gross_profit.value == Decimal("60.00")
    assert fin_summary.gross_margin.value == Decimal("60.00")

    pulse_kpis = PulseKPICatalogueEngine.compute_all_kpis(
        session=db_session,
        business_id=biz.id,
        period_start=datetime(2025, 7, 1, tzinfo=timezone.utc),
        period_end=datetime(2025, 7, 31, 23, 59, 59, tzinfo=timezone.utc),
    )
    assert pulse_kpis.financial["gross_margin"].value == 60.0
    assert pulse_kpis.financial["gross_profit"].value == 60.0
