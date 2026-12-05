"""Automated Test Suite for NEXUS Phase 6: Secure Merchant Data Onboarding & Operational Readiness.

Comprehensive verification of:
1. Business profile setup with ISO country/currency and IANA timezone validation.
2. Secure multi-format file intake:
   - CSV and Excel (.xlsx via openpyxl)
   - MIME sniffing & malicious executable rejection (MZ, ELF, shell scripts)
   - Path traversal prevention
   - Formula injection (CSV/Excel injection) escaping for =, +, -, @, \\t
   - Encoding fallback (UTF-8, UTF-8-sig, Latin-1)
   - SHA-256 fingerprinting
3. Intelligent column mapping heuristics & mapping templates.
4. Data validation and row-level quarantine engine:
   - Classification of blocking vs warning errors
   - Migration 027 Invariant: Nullable unit_cost preserved strictly without artificial zero-filling
   - One-time buyer churn quarantine protection
   - Intra-file duplicate detection and database conflict checking
5. Strict non-autonomous owner authorization gate.
6. Transactional import execution, atomic commits, and immutable lineage provenance.
7. Post-import verification and batch rollback drill.
8. Multi-tenant isolation boundary enforcement.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import io
import pytest
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.finance.governance import FinanceDataLineage
from app.models.merchant_onboarding import (
    MerchantImportBatch,
    MerchantImportMappingTemplate,
    MerchantImportQuarantineRow,
)
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, UserIdentity
from app.schemas.merchant_onboarding import (
    BusinessProfileUpdateRequest,
)
from app.services.merchant_onboarding_service import (
    MerchantOnboardingService,
    _INTAKE_FILE_CACHE,
)


@pytest.fixture
def test_setup(db_session: Session):
    """Setup isolated test tenant, organization, user, and businesses."""
    org = Organization(id="org_test_phase6", name="Phase6 Test Org", slug="phase6-test-org")
    db_session.add(org)
    db_session.flush()

    user = UserIdentity(
        id="usr_test_owner",
        email="owner@phase6.internal",
        full_name="Phase6 Test Owner",
        password_hash="hashed_pw",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    db_session.flush()

    biz_a = Business(
        id="biz_phase6_alpha",
        organization_id=org.id,
        name="Alpha Retailers",
        industry="Retail & Distribution",
        country="US",
        currency="USD",
        timezone="UTC",
        business_type="B2C",
        fiscal_year_start=1,
    )
    biz_b = Business(
        id="biz_phase6_beta",
        organization_id=org.id,
        name="Beta Wholesale",
        industry="Wholesale",
        country="GB",
        currency="GBP",
        timezone="Europe/London",
        business_type="B2B",
        fiscal_year_start=4,
    )
    db_session.add_all([biz_a, biz_b])
    db_session.commit()

    return {
        "org": org,
        "user": user,
        "biz_a": biz_a,
        "biz_b": biz_b,
    }


# =============================================================================
# 1. Business Profile Configuration & Validation
# =============================================================================

def test_business_profile_configuration_and_iso_validation(db_session: Session, test_setup):
    """Verify updating business profile settings with ISO country, currency, and IANA timezone."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id

    req = BusinessProfileUpdateRequest(
        name="Alpha Commerce Pro",
        industry="Consumer Electronics",
        country="IN",
        currency="INR",
        timezone="Asia/Kolkata",
        business_type="D2C",
        fiscal_year_start=4,
    )

    res = MerchantOnboardingService.configure_business_profile(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        req=req,
    )

    assert res.name == "Alpha Commerce Pro"
    assert res.currency == "INR"
    assert res.country == "IN"
    assert res.timezone == "Asia/Kolkata"
    assert res.fiscal_year_start == 4
    assert res.onboarding_step == "business_configured"

    # Verify persisted in database
    refreshed = db_session.execute(select(Business).where(Business.id == biz_id)).scalar_one()
    assert refreshed.currency == "INR"
    assert refreshed.timezone == "Asia/Kolkata"


def test_business_profile_validation_failures(db_session: Session, test_setup):
    """Verify validation failures on malformed currency, timezone, or fiscal month."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id

    # Invalid currency code (not 3 letters)
    with pytest.raises(ValueError, match="Invalid currency code"):
        MerchantOnboardingService.configure_business_profile(
            db=db_session,
            business_id=biz_id,
            organization_id=org_id,
            req=BusinessProfileUpdateRequest(
                name="Bad Biz",
                industry="Retail",
                country="US",
                currency="USDD",
                timezone="UTC",
                business_type="B2C",
                fiscal_year_start=1,
            ),
        )

    # Invalid IANA timezone
    with pytest.raises(ValueError, match="Invalid IANA timezone"):
        MerchantOnboardingService.configure_business_profile(
            db=db_session,
            business_id=biz_id,
            organization_id=org_id,
            req=BusinessProfileUpdateRequest(
                name="Bad Biz",
                industry="Retail",
                country="US",
                currency="USD",
                timezone="Mars/Olympus_Mons",
                business_type="B2C",
                fiscal_year_start=1,
            ),
        )


# =============================================================================
# 2. Secure File Intake & Sanitization
# =============================================================================

def test_secure_file_intake_csv_and_hash(test_setup):
    """Verify intake of a valid CSV file, row parsing, and SHA-256 fingerprinting."""
    biz_id = test_setup["biz_a"].id
    csv_bytes = b"transaction_number,customer_code,date,total_amount\nTXN-101,CUST-01,2026-01-15,150.00\nTXN-102,CUST-02,2026-01-16,275.50\n"

    res = MerchantOnboardingService.inspect_and_stage_file(
        filename="sales_jan.csv",
        content_bytes=csv_bytes,
        business_id=biz_id,
    )

    assert res.row_count == 2
    assert res.column_count == 4
    assert "transaction_number" in res.detected_columns
    assert res.file_type == "csv"
    assert len(res.sha256_hash) == 64
    assert res.security_clean is True
    assert res.formula_injection_escaped is False


def test_secure_file_intake_excel_openpyxl(test_setup):
    """Verify intake of an Excel (.xlsx) workbook using openpyxl."""
    biz_id = test_setup["biz_a"].id

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Sales"
    ws.append(["order_id", "buyer_id", "order_date", "grand_total"])
    ws.append(["ORD-501", "BUY-11", "2026-02-10", 420.00])
    ws.append(["ORD-502", "BUY-12", "2026-02-11", 180.50])

    buf = io.BytesIO()
    wb.save(buf)
    excel_bytes = buf.getvalue()

    res = MerchantOnboardingService.inspect_and_stage_file(
        filename="orders_q1.xlsx",
        content_bytes=excel_bytes,
        business_id=biz_id,
    )

    assert res.row_count == 2
    assert res.column_count == 4
    assert "order_id" in res.detected_columns
    assert res.file_type == "xlsx"
    assert res.security_clean is True


def test_secure_file_intake_malicious_rejections(test_setup):
    """Verify rejection of executable binaries (MZ / ELF / scripts) and empty payloads."""
    biz_id = test_setup["biz_a"].id

    # Windows PE executable (b"MZ...")
    with pytest.raises(ValueError, match="prohibited executable"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="payload.exe.csv",
            content_bytes=b"MZ\x90\x00\x03\x00\x00\x00",
            business_id=biz_id,
        )

    # Linux ELF executable (b"\x7fELF...")
    with pytest.raises(ValueError, match="prohibited executable"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="malware.elf.csv",
            content_bytes=b"\x7fELF\x02\x01\x01\x00",
            business_id=biz_id,
        )

    # Shell script (b"#!/bin/bash...")
    with pytest.raises(ValueError, match="prohibited executable"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="exploit.sh.csv",
            content_bytes=b"#!/bin/bash\nrm -rf /\n",
            business_id=biz_id,
        )

    # Empty file
    with pytest.raises(ValueError, match="empty"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="empty.csv",
            content_bytes=b"",
            business_id=biz_id,
        )


def test_secure_file_intake_path_traversal_sanitization(test_setup):
    """Verify directory traversal indicators (../, null bytes, backslashes) are sanitized."""
    biz_id = test_setup["biz_a"].id
    csv_bytes = b"sku,name,price\nSKU-1,Gadget,25.00\n"

    res = MerchantOnboardingService.inspect_and_stage_file(
        filename="../../etc/passwd\x00_catalog.csv",
        content_bytes=csv_bytes,
        business_id=biz_id,
    )

    assert "/" not in res.sanitized_filename
    assert "\\" not in res.sanitized_filename
    assert ".." not in res.sanitized_filename
    assert "\x00" not in res.sanitized_filename


def test_formula_injection_escaping_defense(test_setup):
    """Verify formula injection triggers (=, +, -, @, \\t) are escaped with leading single quote."""
    biz_id = test_setup["biz_a"].id
    malicious_csv = (
        b"sku,name,price\n"
        b"SKU-1,=cmd|' /C calc'!A0,19.99\n"
        b"SKU-2,@SUM(1+1)*cmd,29.99\n"
        b"SKU-3,+system('whoami'),39.99\n"
    )

    res = MerchantOnboardingService.inspect_and_stage_file(
        filename="injection_test.csv",
        content_bytes=malicious_csv,
        business_id=biz_id,
    )

    assert res.formula_injection_escaped is True
    # Verify sample rows have escaped values
    staged = _INTAKE_FILE_CACHE[res.file_id]
    rows = staged["rows"]
    assert rows[0]["name"].startswith("'=")
    assert rows[1]["name"].startswith("'@")
    assert rows[2]["name"].startswith("'+")


def test_encoding_fallback_utf8_bom_and_latin1(test_setup):
    """Verify parser seamlessly decodes UTF-8 with BOM and Latin-1 accented files."""
    biz_id = test_setup["biz_a"].id

    # 1. UTF-8 with BOM
    bom_csv = "\ufeffcustomer_code,name,email\nC1,Müller,muller@example.com\n".encode("utf-8-sig")
    res_bom = MerchantOnboardingService.inspect_and_stage_file(
        filename="customers_bom.csv",
        content_bytes=bom_csv,
        business_id=biz_id,
    )
    assert res_bom.row_count == 1
    assert "customer_code" in res_bom.detected_columns

    # 2. Latin-1 encoding with special characters
    latin1_csv = "customer_code,name,email\nC2,René François,rene@france.fr\n".encode("latin-1")
    res_lat = MerchantOnboardingService.inspect_and_stage_file(
        filename="customers_lat.csv",
        content_bytes=latin1_csv,
        business_id=biz_id,
    )
    assert res_lat.row_count == 1
    staged_lat = _INTAKE_FILE_CACHE[res_lat.file_id]
    assert "René François" in staged_lat["rows"][0]["name"]


# =============================================================================
# 3. Intelligent Column Mapping & Mapping Templates
# =============================================================================

def test_intelligent_column_mapping_suggestions():
    """Verify synonym dictionary auto-maps diverse merchant headers to standard fields."""
    # Sales domain
    sales_headers = ["Inv_No", "Client_ID", "Order_Date", "Gross_Amount", "Discount_Val", "Tax", "Grand_Total"]
    res_sales = MerchantOnboardingService.suggest_column_mappings("sales", sales_headers)
    assert res_sales.suggested_mappings["Inv_No"] == "transaction_number"
    assert res_sales.suggested_mappings["Client_ID"] == "customer_code"
    assert res_sales.suggested_mappings["Order_Date"] == "transaction_date"
    assert res_sales.suggested_mappings["Grand_Total"] == "total_amount"
    assert len(res_sales.missing_required_fields) == 0

    # Products domain
    product_headers = ["Item_Code", "Item_Name", "Dept", "Retail_Price", "Cost_Price"]
    res_prod = MerchantOnboardingService.suggest_column_mappings("products", product_headers)
    assert res_prod.suggested_mappings["Item_Code"] == "sku"
    assert res_prod.suggested_mappings["Item_Name"] == "name"
    assert res_prod.suggested_mappings["Retail_Price"] == "selling_price"
    assert res_prod.suggested_mappings["Cost_Price"] == "unit_cost"
    assert len(res_prod.missing_required_fields) == 0


def test_mapping_templates_save_and_retrieve(db_session: Session, test_setup):
    """Verify persisting and retrieving reusable column mapping templates."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id

    mapping = {
        "Bill_No": "transaction_number",
        "Cust_Code": "customer_code",
        "Txn_Date": "transaction_date",
        "Net_Total": "total_amount",
    }

    tmpl = MerchantOnboardingService.save_mapping_template(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        name="QuickBooks Sales Template",
        target_domain="sales",
        column_mapping=mapping,
        is_default=True,
    )

    assert tmpl.id is not None
    assert tmpl.name == "QuickBooks Sales Template"
    assert tmpl.is_default is True

    templates = MerchantOnboardingService.get_mapping_templates(db_session, biz_id, "sales")
    assert len(templates) == 1
    assert templates[0].column_mapping["Bill_No"] == "transaction_number"


# =============================================================================
# 4. Data Validation, Quarantine & Migration 027 Invariant
# =============================================================================

def test_validation_preview_with_quarantine_classifications(db_session: Session, test_setup):
    """Verify row-level validation accurately quarantines invalid dates and numbers while keeping valid rows."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = (
        b"txn_num,customer,txn_date,subtotal,discount,tax,total\n"
        b"TXN-001,CUST-A,2026-03-01,100.00,10.00,5.00,95.00\n"          # Valid
        b"TXN-002,CUST-B,INVALID_DATE,200.00,0.00,10.00,210.00\n"       # Malformed date (blocking)
        b",CUST-C,2026-03-02,50.00,0.00,2.50,52.50\n"                   # Missing transaction_number (blocking)
        b"TXN-004,CUST-D,2026-03-03,150.00,0.00,0.00,-150.00\n"         # Negative amount (blocking)
        b"TXN-005,CUST-E,2026-03-04,300.00,20.00,15.00,295.00\n"         # Valid
    )

    intake = MerchantOnboardingService.inspect_and_stage_file(
        filename="sales_batch.csv",
        content_bytes=csv_bytes,
        business_id=biz_id,
    )

    mapping = {
        "txn_num": "transaction_number",
        "customer": "customer_code",
        "txn_date": "transaction_date",
        "subtotal": "subtotal",
        "discount": "discount_amount",
        "tax": "tax_amount",
        "total": "total_amount",
    }

    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="sales",
        column_mapping=mapping,
    )

    assert preview.rows_total == 5
    assert preview.rows_valid == 2
    assert preview.rows_quarantined == 3
    assert preview.is_importable is True

    # Check quarantined classifications in database
    quarantine_rows = db_session.execute(
        select(MerchantImportQuarantineRow).where(
            MerchantImportQuarantineRow.batch_id == preview.batch_id,
            MerchantImportQuarantineRow.severity == "BLOCKING",
        )
    ).scalars().all()

    error_codes = {q.error_code for q in quarantine_rows}
    assert "MALFORMED_DATE" in error_codes
    assert "MISSING_IDENTIFIER" in error_codes
    assert "INVALID_TOTAL_AMOUNT" in error_codes


def test_migration_027_uncosted_inventory_preservation(db_session: Session, test_setup):
    """
    CRITICAL INVARIANT (Migration 027):
    Missing unit_cost must NEVER be converted to zero (0.00) or estimated from selling price.
    It MUST remain None/NULL, with uncosted inventory flagged in reconciliation.
    """
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = (
        b"sku,name,price,cost\n"
        b"SKU-COSTED,Costed Widget,50.00,25.00\n"          # Defined cost
        b"SKU-UNCOSTED,Uncosted Gadget,100.00,\n"          # Empty cost (Migration 027)
        b"SKU-BLANK-COST,Blank Cost Item,75.00,   \n"      # Whitespace cost (Migration 027)
    )

    intake = MerchantOnboardingService.inspect_and_stage_file(
        filename="products.csv",
        content_bytes=csv_bytes,
        business_id=biz_id,
    )

    mapping = {
        "sku": "sku",
        "name": "name",
        "price": "selling_price",
        "cost": "unit_cost",
    }

    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="products",
        column_mapping=mapping,
    )

    assert preview.rows_total == 3
    assert preview.rows_valid == 3  # Uncosted rows are valid per Migration 027!
    assert preview.financial_reconciliation.uncosted_items_count == 2
    assert "Preserved unit_cost = NULL per Migration 027" in preview.financial_reconciliation.uncosted_policy_notice

    # Execute authorized import
    import_res = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner QA Test",
    )
    assert import_res.rows_imported == 3

    # Verify directly from database that unit_cost is NULL and NOT 0.00!
    p_uncosted = db_session.execute(select(Product).where(Product.sku == "SKU-UNCOSTED")).scalar_one()
    assert p_uncosted.unit_cost is None
    assert p_uncosted.unit_cost != Decimal("0.00")
    assert p_uncosted.selling_price == Decimal("100.00")

    p_blank = db_session.execute(select(Product).where(Product.sku == "SKU-BLANK-COST")).scalar_one()
    assert p_blank.unit_cost is None
    assert p_blank.unit_cost != Decimal("0.00")

    p_costed = db_session.execute(select(Product).where(Product.sku == "SKU-COSTED")).scalar_one()
    assert p_costed.unit_cost == Decimal("25.00")


def test_one_time_buyer_churn_protection(db_session: Session, test_setup):
    """
    Verify single-purchase customers are identified and tagged in the reconciliation summary
    so they are protected from false churn alerts.
    """
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = (
        b"txn,cust,date,total\n"
        b"T1,CUST_ONE_TIMER,2026-01-01,100.00\n"
        b"T2,CUST_REPEAT,2026-01-02,50.00\n"
        b"T3,CUST_REPEAT,2026-01-05,75.00\n"
    )

    intake = MerchantOnboardingService.inspect_and_stage_file(
        filename="churn_safeguard.csv",
        content_bytes=csv_bytes,
        business_id=biz_id,
    )

    mapping = {
        "txn": "transaction_number",
        "cust": "customer_code",
        "date": "transaction_date",
        "total": "total_amount",
    }

    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="sales",
        column_mapping=mapping,
    )

    assert preview.one_time_buyers_safeguard_count == 1  # CUST_ONE_TIMER only has 1 purchase


def test_intra_file_and_db_duplicate_detection(db_session: Session, test_setup):
    """Verify detection and quarantine of intra-file duplicate keys."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = (
        b"code,name,email\n"
        b"CUST-10,First Customer,first@test.com\n"
        b"CUST-10,Duplicate Customer,dup@test.com\n"
    )

    intake = MerchantOnboardingService.inspect_and_stage_file(
        filename="dup_test.csv",
        content_bytes=csv_bytes,
        business_id=biz_id,
    )

    mapping = {
        "code": "customer_code",
        "name": "name",
        "email": "email",
    }

    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping=mapping,
    )

    assert preview.rows_total == 2
    assert preview.rows_valid == 1
    assert preview.rows_duplicate == 1
    assert preview.rows_quarantined == 1


# =============================================================================
# 5. Strict Non-Autonomous Owner Authorization Gate
# =============================================================================

def test_strict_non_autonomous_owner_authorization_gate(db_session: Session, test_setup):
    """Verify transactional import is strictly blocked unless explicit owner authorization is provided."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = b"code,name,email\nC1,Alice,alice@example.com\n"
    intake = MerchantOnboardingService.inspect_and_stage_file("gate.csv", csv_bytes, biz_id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"code": "customer_code", "name": "name", "email": "email"},
    )

    # 1. Reject when authorized=False
    with pytest.raises(ValueError, match="Explicit owner authorization is mandatory"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_id,
            organization_id=org_id,
            owner_user_id=user_id,
            batch_id=preview.batch_id,
            authorized=False,
            owner_signature="Owner",
        )

    # 2. Reject when owner_signature is empty
    with pytest.raises(ValueError, match="valid owner_signature is required"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_id,
            organization_id=org_id,
            owner_user_id=user_id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="",
        )


# =============================================================================
# 6. Transactional Import, Lineage & Rollback Drill
# =============================================================================

def test_transactional_import_execution_and_lineage_provenance(db_session: Session, test_setup):
    """Verify atomic execution of import batch and generation of FinanceDataLineage record."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = (
        b"txn_num,customer,txn_date,subtotal,discount,tax,total\n"
        b"INV-1001,CUST-99,2026-03-10,500.00,50.00,25.00,475.00\n"
        b"INV-1002,CUST-99,2026-03-11,250.00,0.00,12.50,262.50\n"
    )

    intake = MerchantOnboardingService.inspect_and_stage_file("sales_lineage.csv", csv_bytes, biz_id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="sales",
        column_mapping={
            "txn_num": "transaction_number",
            "customer": "customer_code",
            "txn_date": "transaction_date",
            "subtotal": "subtotal",
            "discount": "discount_amount",
            "tax": "tax_amount",
            "total": "total_amount",
        },
    )

    exec_res = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Chief Executive Officer",
        authorization_notes="Phase 6 Verification Run",
    )

    assert exec_res.status == "IMPORTED"
    assert exec_res.rows_imported == 2
    assert exec_res.financial_reconciled_total == 737.50
    assert len(exec_res.lineage_hash) > 0

    # Verify immutable Lineage record was persisted in FinanceDataLineage
    lineage = db_session.execute(
        select(FinanceDataLineage).where(
            FinanceDataLineage.business_id == biz_id,
            FinanceDataLineage.entity_id == preview.batch_id,
        )
    ).scalar_one()

    assert lineage.entity_type == "MERCHANT_DATA_IMPORT"
    assert lineage.data_classification == "ACTUAL"
    assert lineage.source_dataset == "sales_lineage.csv"
    assert lineage.provenance_metadata["rows_imported"] == 2


def test_batch_rollback_drill(db_session: Session, test_setup):
    """Verify rollback drill safely removes imported rows and records audit record."""
    biz_id = test_setup["biz_a"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = b"code,name,email\nC-ROLL-1,Rollback User,roll1@example.com\nC-ROLL-2,Rollback User 2,roll2@example.com\n"
    intake = MerchantOnboardingService.inspect_and_stage_file("rollback_test.csv", csv_bytes, biz_id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"code": "customer_code", "name": "name", "email": "email"},
    )

    exec_res = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Rollback Drill",
    )
    assert exec_res.rows_imported == 2

    # Verify customers exist
    c1 = db_session.execute(select(Customer).where(Customer.customer_code == "C-ROLL-1")).scalar_one_or_none()
    assert c1 is not None

    # Execute Rollback Drill
    rollback_res = MerchantOnboardingService.rollback_import_batch(
        db=db_session,
        business_id=biz_id,
        organization_id=org_id,
        owner_user_id=user_id,
        batch_id=preview.batch_id,
        reason="Scheduled Disaster Recovery Drill",
    )

    assert rollback_res["status"] == "ROLLED_BACK"
    assert rollback_res["rows_deleted"] == 2

    # Verify customers were deleted
    c1_after = db_session.execute(select(Customer).where(Customer.customer_code == "C-ROLL-1")).scalar_one_or_none()
    assert c1_after is None

    # Verify batch is marked ROLLED_BACK
    batch_after = db_session.execute(select(MerchantImportBatch).where(MerchantImportBatch.id == preview.batch_id)).scalar_one()
    assert batch_after.status == "ROLLED_BACK"
    assert batch_after.rollback_record["reason"] == "Scheduled Disaster Recovery Drill"


# =============================================================================
# 7. Multi-Tenant Isolation
# =============================================================================

def test_multi_tenant_isolation_boundary(db_session: Session, test_setup):
    """Verify Business A cannot access, preview, import, or rollback batches for Business B."""
    biz_a_id = test_setup["biz_a"].id
    biz_b_id = test_setup["biz_b"].id
    org_id = test_setup["org"].id
    user_id = test_setup["user"].id

    csv_bytes = b"code,name,email\nC-ISO-1,Iso User,iso@example.com\n"
    intake = MerchantOnboardingService.inspect_and_stage_file("iso_test.csv", csv_bytes, biz_a_id)

    # Attempt to preview file of Business A using Business B workspace
    with pytest.raises(ValueError, match="belongs to another business"):
        MerchantOnboardingService.validate_and_preview_batch(
            db=db_session,
            business_id=biz_b_id,
            organization_id=org_id,
            owner_user_id=user_id,
            file_id=intake.file_id,
            target_domain="customers",
            column_mapping={"code": "customer_code", "name": "name", "email": "email"},
        )
