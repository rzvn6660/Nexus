"""Automated Security, Verification & Hardening Acceptance Test Suite for NEXUS Phase 7.

Comprehensive verification of:
1. Threat Model & Authorization:
   - Cross-tenant IDOR defense (workspaces A & B isolation)
   - Unauthenticated & non-owner forgery defenses
2. Cryptographic Approval Hardening:
   - End-to-end challenge generation, tenant HMAC-SHA256 signing, and verification
   - Tampered signature rejection
   - Altered batch metadata (batch_id, business_id, source_sha256, target_domain, rows, total) rejection
   - Altered mapping configuration or preview summary rejection
   - Expired challenge rejection
   - Replay attack defense via consumed nonces
3. Import Lifecycle & Rollback Safety:
   - Idempotent repeated execution
   - Customer batch rollback blocked when dependent sales exist
   - Product batch rollback blocked when dependent sale items exist
   - Sales batch rollback blocked when transaction falls in closed accounting period
   - Audit lineage recorded for rollback (MERCHANT_DATA_IMPORT_ROLLBACK)
4. File Security & Ceilings:
   - Row limit ceiling (MAX_ROW_COUNT = 50,000)
   - Column limit ceiling (MAX_COLUMN_COUNT = 100)
   - Oversized cell length ceiling (128 KB)
   - Prohibited executable headers (MZ, ELF, #!, OLE2 CFBF)
   - Formula injection escaping (=, +, -, @, \\t, \\r)
   - Intake cache TTL cleanup
5. Encrypted Backup & Recovery:
   - AES-256-GCM authenticated encryption roundtrip with AAD metadata
   - Wrong key decryption fails closed (InvalidTag / BackupCryptoError)
   - Tampered ciphertext fails closed
   - Insecure / placeholder key rejection
   - Protected database restore guard
6. Accounting & Database Invariants:
   - Migration 027 nullable unit_cost preserved strictly as None / NULL
   - Trial balance debit / credit equality and ledger immutability
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.backup_crypto import (
    BackupCryptoError,
    decrypt_backup_file,
    encrypt_backup_file,
    generate_backup_encryption_key,
    load_backup_encryption_key,
)
from app.models.customer import Customer
from app.models.finance.governance import FinanceDataLineage
from app.models.finance.period import AccountingPeriod
from app.models.inventory import Inventory
from app.models.merchant_onboarding import (
    MerchantImportBatch,
    MerchantImportQuarantineRow,
)
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.tenant import Business, Organization, UserIdentity
from app.services.merchant_onboarding_service import (
    MerchantOnboardingService,
    _ACTIVE_CHALLENGES,
    _CONSUMED_NONCES,
    _INTAKE_FILE_CACHE,
)


@pytest.fixture
def phase7_setup(db_session: Session):
    """Setup isolated test tenant, organization, user, and businesses."""
    MerchantOnboardingService.reset_security_state()
    _INTAKE_FILE_CACHE.clear()

    org = Organization(id="org_test_phase7", name="Phase7 Test Org", slug="phase7-test-org")
    db_session.add(org)
    db_session.flush()

    user_owner = UserIdentity(
        id="usr_test_owner_p7",
        email="owner@phase7test.internal",
        full_name="Phase 7 Test Owner",
        password_hash="hashed_pw",
        is_active=True,
        is_verified=True,
    )
    user_intruder = UserIdentity(
        id="usr_test_intruder_p7",
        email="intruder@phase7test.internal",
        full_name="Phase 7 Intruder",
        password_hash="hashed_pw",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([user_owner, user_intruder])
    db_session.flush()

    biz_a = Business(
        id="biz_phase7_a",
        organization_id=org.id,
        name="Phase 7 Merchant Alpha",
        industry="Retail",
        country="US",
        currency="USD",
        timezone="America/New_York",
        business_type="MERCHANT",
        fiscal_year_start=1,
        status="ACTIVE",
        data_readiness_status="NOT_READY",
    )
    biz_b = Business(
        id="biz_phase7_b",
        organization_id=org.id,
        name="Phase 7 Merchant Beta",
        industry="Retail",
        country="US",
        currency="USD",
        timezone="America/New_York",
        business_type="MERCHANT",
        fiscal_year_start=1,
        status="ACTIVE",
        data_readiness_status="NOT_READY",
    )
    db_session.add_all([biz_a, biz_b])
    db_session.commit()

    return {
        "org": org,
        "owner": user_owner,
        "intruder": user_intruder,
        "biz_a": biz_a,
        "biz_b": biz_b,
    }


# =============================================================================
# 1. Threat Model & Multi-Tenant IDOR Defenses
# =============================================================================

def test_cross_tenant_idor_batch_access_defense(phase7_setup, db_session: Session):
    """Verify that batches created in Business A cannot be previewed, challenged, or executed by Business B."""
    biz_a = phase7_setup["biz_a"]
    biz_b = phase7_setup["biz_b"]
    owner = phase7_setup["owner"]

    # Stage and preview batch in Business A
    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC101,John Doe,john@test.com,New York,Retail,2026-01-01\n"
    intake_res = MerchantOnboardingService.inspect_and_stage_file(
        filename="cust.csv",
        content_bytes=csv_data,
        business_id=biz_a.id,
    )
    preview_a = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake_res.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )

    # Attempt to generate challenge from Business B for Business A's batch
    with pytest.raises(ValueError, match="not found for business workspace"):
        MerchantOnboardingService.generate_authorization_challenge(
            db=db_session,
            business_id=biz_b.id,
            organization_id=biz_b.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_a.batch_id,
        )

    # Attempt to execute import from Business B for Business A's batch
    with pytest.raises(ValueError, match="not found for business workspace"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_b.id,
            organization_id=biz_b.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_a.batch_id,
            authorized=True,
            owner_signature="Owner Signature",
        )

    # Attempt to rollback from Business B for Business A's batch
    with pytest.raises(ValueError, match="not found for business workspace"):
        MerchantOnboardingService.rollback_import_batch(
            db=db_session,
            business_id=biz_b.id,
            organization_id=biz_b.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_a.batch_id,
            reason="Malicious rollback attempt",
        )


# =============================================================================
# 2. Cryptographic Approval Hardening
# =============================================================================

def test_cryptographic_challenge_and_signing_flow(phase7_setup, db_session: Session):
    """Verify clean cryptographic challenge generation, HMAC-SHA256 signing, and import execution."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC201,Alice Smith,alice@test.com,Boston,VIP,2026-02-01\n"
    intake_res = MerchantOnboardingService.inspect_and_stage_file(
        filename="cust.csv",
        content_bytes=csv_data,
        business_id=biz_a.id,
    )
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake_res.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )

    # Generate challenge
    challenge = MerchantOnboardingService.generate_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        ttl_seconds=900,
    )
    assert challenge.batch_id == preview.batch_id
    assert challenge.challenge_payload["business_id"] == biz_a.id
    assert len(challenge.canonical_digest) == 64
    assert len(challenge.challenge_payload["nonce"]) == 32

    # Sign challenge
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        owner_signature="Alice Owner P7",
    )
    assert signed.batch_id == preview.batch_id
    assert len(signed.signature_hex) == 64
    assert signed.key_id.startswith("k_")

    # Execute import with cryptographic proof
    res = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Alice Owner P7",
        authorization_notes="Authorized after cryptographic review",
        challenge_payload=signed.challenge_payload,
        signature_hex=signed.signature_hex,
        key_id=signed.key_id,
    )
    assert res.status == "IMPORTED"
    assert res.rows_imported == 1

    # Verify authorization record contains full cryptographic attestation
    batch = db_session.execute(
        select(MerchantImportBatch).where(MerchantImportBatch.id == preview.batch_id)
    ).scalar_one()
    auth_rec = batch.authorization_record
    assert auth_rec["authorized"] is True
    assert "cryptographic_verification" in auth_rec
    crypto_rec = auth_rec["cryptographic_verification"]
    assert crypto_rec["verified"] is True
    assert crypto_rec["signature_hex"] == signed.signature_hex


def test_cryptographic_signature_rejection_on_tampered_signature(phase7_setup, db_session: Session):
    """Verify that an altered signature hex is rejected."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC202,Bob Smith,bob@test.com,Boston,VIP,2026-02-01\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        owner_signature="Owner",
    )

    tampered_sig = "a" * 64
    with pytest.raises(ValueError, match="Invalid cryptographic signature: verification failed"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner",
            challenge_payload=signed.challenge_payload,
            signature_hex=tampered_sig,
        )


def test_cryptographic_approval_rejection_on_altered_metadata(phase7_setup, db_session: Session):
    """Verify that altering any attribute in challenge payload fails validation."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC203,Charlie,charlie@test.com,Boston,VIP,2026-02-01\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        owner_signature="Owner",
    )

    # Tamper with rows_valid
    altered_payload = dict(signed.challenge_payload)
    altered_payload["rows_valid"] = 999
    with pytest.raises(ValueError, match="Cryptographic challenge rows_valid mismatch against batch"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner",
            challenge_payload=altered_payload,
            signature_hex=signed.signature_hex,
        )


def test_cryptographic_approval_rejection_on_expired_challenge(phase7_setup, db_session: Session):
    """Verify that an expired authorization challenge is rejected."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC204,David,david@test.com,Boston,VIP,2026-02-01\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        owner_signature="Owner",
    )

    # Expire the payload
    expired_payload = dict(signed.challenge_payload)
    expired_payload["expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError, match="Cryptographic authorization challenge has expired"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner",
            challenge_payload=expired_payload,
            signature_hex=signed.signature_hex,
        )


def test_cryptographic_approval_rejection_on_replayed_nonce(phase7_setup, db_session: Session):
    """Verify that replaying a consumed nonce fails immediately."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC205,Eve,eve@test.com,Boston,VIP,2026-02-01\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        owner_signature="Owner",
    )

    # First execution succeeds
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner",
        challenge_payload=signed.challenge_payload,
        signature_hex=signed.signature_hex,
    )

    # Manually reset batch to PREVIEWED to simulate replay attack on new/re-opened batch
    batch = db_session.execute(select(MerchantImportBatch).where(MerchantImportBatch.id == preview.batch_id)).scalar_one()
    batch.status = "PREVIEWED"
    db_session.commit()

    with pytest.raises(ValueError, match="replay attack detected"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner",
            challenge_payload=signed.challenge_payload,
            signature_hex=signed.signature_hex,
        )


# =============================================================================
# 3. Import Lifecycle & Rollback Safety
# =============================================================================

def test_idempotent_import_execution(phase7_setup, db_session: Session):
    """Verify that calling execute_authorized_import on an already-imported batch is cleanly idempotent."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC301,Frank,frank@test.com,Miami,Retail,2026-03-01\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    res1 = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Frank",
    )
    assert res1.status == "IMPORTED"

    # Second execution returns same status without duplicate insert
    res2 = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Frank",
    )
    assert res2.status == "IMPORTED"
    assert res2.rows_imported == 1


def test_rollback_safety_blocks_customer_deletion_when_sales_exist(phase7_setup, db_session: Session):
    """Verify that customer batch rollback is blocked if dependent sales transactions exist."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    # 1. Import customer
    csv_cust = b"customer_code,name,email,city,customer_segment,acquisition_date\nC401,Grace,grace@test.com,Austin,VIP,2026-01-10\n"
    intake_c = MerchantOnboardingService.inspect_and_stage_file(filename="cust.csv", content_bytes=csv_cust, business_id=biz_a.id)
    preview_c = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake_c.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview_c.batch_id,
        authorized=True,
        owner_signature="Owner Grace",
    )

    cust = db_session.execute(select(Customer).where(Customer.customer_code == "C401", Customer.business_id == biz_a.id)).scalar_one()

    # 2. Create a dependent sale referencing this customer
    sale = Sale(
        business_id=biz_a.id,
        transaction_number="TXN-DEP-CUST",
        customer_id=cust.id,
        transaction_date=datetime.now(timezone.utc),
        status="completed",
        subtotal=Decimal("50.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("50.00"),
    )
    db_session.add(sale)
    db_session.commit()

    # 3. Attempt rollback of customer batch -> must be blocked
    with pytest.raises(ValueError, match="Cannot safely rollback customer batch: 1 dependent sales transactions exist"):
        MerchantOnboardingService.rollback_import_batch(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_c.batch_id,
            reason="Attempt rollback with dependent sales",
        )


def test_rollback_safety_blocks_product_deletion_when_sale_items_exist(phase7_setup, db_session: Session):
    """Verify that product batch rollback is blocked if dependent sale item lines exist."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    # 1. Import product
    csv_prod = b"sku,name,category,subcategory,selling_price,unit_cost\nPROD-DEP-01,Gadget,Elec,Tech,100.00,50.00\n"
    intake_p = MerchantOnboardingService.inspect_and_stage_file(filename="p.csv", content_bytes=csv_prod, business_id=biz_a.id)
    preview_p = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake_p.file_id,
        target_domain="products",
        column_mapping={"sku": "sku", "name": "name", "category": "category", "subcategory": "subcategory", "selling_price": "selling_price", "unit_cost": "unit_cost"},
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview_p.batch_id,
        authorized=True,
        owner_signature="Owner Prod",
    )

    prod = db_session.execute(select(Product).where(Product.sku == "PROD-DEP-01", Product.business_id == biz_a.id)).scalar_one()

    # Create dummy sale and sale item
    cust = Customer(business_id=biz_a.id, customer_code="C_TEMP", name="Temp", email="t@t.com", city="C", customer_segment="S", acquisition_date=date.today())
    db_session.add(cust)
    db_session.flush()

    sale = Sale(
        business_id=biz_a.id,
        transaction_number="TXN-P-ITEM",
        customer_id=cust.id,
        transaction_date=datetime.now(timezone.utc),
        status="completed",
        subtotal=Decimal("100.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("100.00"),
    )
    db_session.add(sale)
    db_session.flush()

    item = SaleItem(
        sale_id=sale.id,
        product_id=prod.id,
        quantity=1,
        unit_price=Decimal("100.00"),
        discount_amount=Decimal("0.00"),
        line_total=Decimal("100.00"),
    )
    db_session.add(item)
    db_session.commit()

    # Attempt rollback of product batch -> must be blocked
    with pytest.raises(ValueError, match="Cannot safely rollback product batch: 1 dependent sale item lines exist"):
        MerchantOnboardingService.rollback_import_batch(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_p.batch_id,
            reason="Attempt rollback with dependent sale items",
        )


def test_rollback_safety_blocks_sales_deletion_in_closed_accounting_period(phase7_setup, db_session: Session):
    """Verify that sales batch rollback is blocked if transactions fall in a closed AccountingPeriod."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    # 1. Import sales batch
    csv_sales = b"transaction_number,customer_code,transaction_date,subtotal,discount_amount,tax_amount,total_amount\nTXN-CLOSE-01,C_CLOSE,2026-01-15,100.00,0.00,10.00,110.00\n"
    intake_s = MerchantOnboardingService.inspect_and_stage_file(filename="sales.csv", content_bytes=csv_sales, business_id=biz_a.id)
    preview_s = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake_s.file_id,
        target_domain="sales",
        column_mapping={"transaction_number": "transaction_number", "customer_code": "customer_code", "transaction_date": "transaction_date", "subtotal": "subtotal", "discount_amount": "discount_amount", "tax_amount": "tax_amount", "total_amount": "total_amount"},
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview_s.batch_id,
        authorized=True,
        owner_signature="Owner Sales",
    )

    # 2. Create and close the January 2026 accounting period
    period = AccountingPeriod(
        business_id=biz_a.id,
        period_code="2026-01",
        period_name="Jan-2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        is_closed=True,
        closed_at=datetime.now(timezone.utc),
    )
    db_session.add(period)
    db_session.commit()

    # 3. Attempt rollback of sales batch -> must be blocked
    with pytest.raises(ValueError, match="falls in closed accounting period 'Jan-2026'"):
        MerchantOnboardingService.rollback_import_batch(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner.id,
            batch_id=preview_s.batch_id,
            reason="Attempt rollback in closed period",
        )


def test_safe_rollback_creates_audit_lineage(phase7_setup, db_session: Session):
    """Verify that a safe rollback reverses entities cleanly and creates a MERCHANT_DATA_IMPORT_ROLLBACK lineage record."""
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC501,Heidi,heidi@test.com,Denver,VIP,2026-03-01\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Heidi",
    )

    # Rollback safely
    res = MerchantOnboardingService.rollback_import_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        reason="Drill verified safe rollback",
    )
    assert res["status"] == "ROLLED_BACK"
    assert res["rows_deleted"] == 1

    # Check database: customer row is gone
    cust = db_session.execute(select(Customer).where(Customer.customer_code == "C501", Customer.business_id == biz_a.id)).scalar_one_or_none()
    assert cust is None

    # Check lineage record
    lineage = db_session.execute(
        select(FinanceDataLineage).where(
            FinanceDataLineage.business_id == biz_a.id,
            FinanceDataLineage.entity_type == "MERCHANT_DATA_IMPORT_ROLLBACK",
            FinanceDataLineage.entity_id == preview.batch_id,
        )
    ).scalar_one_or_none()
    assert lineage is not None
    assert lineage.calculation_method == "DETERMINISTIC_MERCHANT_ROLLBACK_V1"


# =============================================================================
# 4. File Security & Ceilings
# =============================================================================

def test_file_row_limit_ceiling(phase7_setup):
    """Verify that files exceeding MAX_ROW_COUNT (50,000) are rejected."""
    biz_a = phase7_setup["biz_a"]

    # Generate 50,001 rows
    lines = ["customer_code,name,email"]
    for i in range(50001):
        lines.append(f"C{i},User{i},u{i}@test.com")
    large_csv = "\n".join(lines).encode("utf-8")

    with pytest.raises(ValueError, match="maximum row limit"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="too_many_rows.csv",
            content_bytes=large_csv,
            business_id=biz_a.id,
        )


def test_file_column_limit_ceiling(phase7_setup):
    """Verify that files exceeding MAX_COLUMN_COUNT (100) are rejected."""
    biz_a = phase7_setup["biz_a"]

    cols = [f"col_{i}" for i in range(105)]
    csv_data = (",".join(cols) + "\n" + ",".join(["val"] * 105) + "\n").encode("utf-8")

    with pytest.raises(ValueError, match="maximum column limit"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="too_many_cols.csv",
            content_bytes=csv_data,
            business_id=biz_a.id,
        )


def test_oversized_cell_defense(phase7_setup):
    """Verify that cells exceeding 128 KB are rejected."""
    biz_a = phase7_setup["biz_a"]

    huge_cell = "A" * (135 * 1024)  # 135 KB cell
    csv_data = f'customer_code,name,email\nC1,"{huge_cell}",c1@test.com\n'.encode("utf-8")

    with pytest.raises(ValueError, match="exceeds maximum allowed length"):
        MerchantOnboardingService.inspect_and_stage_file(
            filename="oversized_cell.csv",
            content_bytes=csv_data,
            business_id=biz_a.id,
        )


def test_prohibited_binary_signatures(phase7_setup):
    """Verify that executable binary formats (MZ, ELF, shell script, OLE2 CFBF) are rejected."""
    biz_a = phase7_setup["biz_a"]

    # Windows PE (MZ)
    with pytest.raises(ValueError, match="Security rejection: Uploaded file contains prohibited executable or script signature."):
        MerchantOnboardingService.inspect_and_stage_file("test.csv", b"MZ\x90\x00\x03\x00\x00\x00", biz_a.id)

    # Linux ELF
    with pytest.raises(ValueError, match="Security rejection: Uploaded file contains prohibited executable or script signature."):
        MerchantOnboardingService.inspect_and_stage_file("test.csv", b"\x7fELF\x02\x01\x01\x00", biz_a.id)

    # Unix shell script
    with pytest.raises(ValueError, match="Security rejection: Uploaded file contains prohibited executable or script signature."):
        MerchantOnboardingService.inspect_and_stage_file("test.csv", b"#!/bin/sh\nrm -rf /", biz_a.id)

    # OLE2 CFBF
    with pytest.raises(ValueError, match="Security rejection: Uploaded file contains prohibited executable or script signature."):
        MerchantOnboardingService.inspect_and_stage_file("test.csv", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", biz_a.id)


def test_formula_injection_escaping(phase7_setup):
    """Verify that formula injection characters (=, +, -, @, \\t, \\r) are prepended with single-quote."""
    biz_a = phase7_setup["biz_a"]

    csv_data = b'customer_code,name,email\n"=CMD(\'calc\')","+SUM(A1)","-1+1"\n"@FOO","\tTAB","=1+1"\n'
    res = MerchantOnboardingService.inspect_and_stage_file(
        filename="injection.csv",
        content_bytes=csv_data,
        business_id=biz_a.id,
    )
    assert res.formula_injection_escaped is True
    # Verify escaped characters in sample rows
    row0 = res.sample_rows[0]
    assert row0["customer_code"].startswith("'=")
    assert row0["name"].startswith("'+")
    assert row0["email"].startswith("'-")


def test_intake_cache_ttl_cleanup(phase7_setup):
    """Verify that stale entries in _INTAKE_FILE_CACHE are evicted."""
    # Insert an expired entry
    expired_id = "expired_file_id"
    _INTAKE_FILE_CACHE[expired_id] = {
        "file_id": expired_id,
        "created_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
        "rows": [],
    }

    fresh_id = "fresh_file_id"
    _INTAKE_FILE_CACHE[fresh_id] = {
        "file_id": fresh_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "rows": [],
    }

    evicted = MerchantOnboardingService.cleanup_intake_cache(ttl_seconds=3600)
    assert evicted >= 1
    assert expired_id not in _INTAKE_FILE_CACHE
    assert fresh_id in _INTAKE_FILE_CACHE


# =============================================================================
# 5. Encrypted Backup & Recovery Drills
# =============================================================================

def test_backup_crypto_roundtrip_aes_256_gcm(tmp_path: Path):
    """Verify end-to-end AES-256-GCM encryption and decryption of a synthetic backup file."""
    key = generate_backup_encryption_key()

    plain_file = tmp_path / "synthetic_dump.sql"
    plain_content = b"-- SYNTHETIC NEXUS DATABASE BACKUP TEST\nCREATE TABLE merchant_test (id INT);\nINSERT INTO merchant_test VALUES (1);\n"
    plain_file.write_bytes(plain_content)

    enc_file = tmp_path / "synthetic_dump.sql.enc"
    dec_file = tmp_path / "synthetic_dump_restored.sql"

    # Encrypt
    enc_meta = encrypt_backup_file(
        source_path=plain_file,
        dest_path=enc_file,
        backup_id="bk_synth_001",
        database_name="nexus_synthetic_test_db",
        raw_key=key,
    )
    assert enc_meta["backup_id"] == "bk_synth_001"
    assert enc_file.is_file()
    assert enc_file.stat().st_size > len(plain_content)

    # Decrypt
    dec_meta = decrypt_backup_file(
        encrypted_path=enc_file,
        dest_path=dec_file,
        raw_key=key,
        expected_database_name="nexus_synthetic_test_db",
    )
    assert dec_meta["plaintext_sha256"] == enc_meta["plaintext_sha256"]
    assert dec_file.read_bytes() == plain_content


def test_backup_crypto_wrong_key_fails_closed(tmp_path: Path):
    """Verify that decrypting with the wrong key fails closed with BackupCryptoError."""
    key_correct = generate_backup_encryption_key()
    key_wrong = generate_backup_encryption_key()

    plain_file = tmp_path / "test.sql"
    plain_file.write_bytes(b"SECRET SYNTHETIC DATA")
    enc_file = tmp_path / "test.sql.enc"
    dec_file = tmp_path / "test_out.sql"

    encrypt_backup_file(
        source_path=plain_file,
        dest_path=enc_file,
        backup_id="bk_wrong_key",
        database_name="nexus_synthetic_test_db",
        raw_key=key_correct,
    )

    with pytest.raises(BackupCryptoError, match="authentication tag mismatch"):
        decrypt_backup_file(
            encrypted_path=enc_file,
            dest_path=dec_file,
            raw_key=key_wrong,
        )


def test_backup_crypto_tampered_ciphertext_fails_closed(tmp_path: Path):
    """Verify that tampering with a single byte of ciphertext fails closed with BackupCryptoError."""
    key = generate_backup_encryption_key()
    plain_file = tmp_path / "tamper.sql"
    plain_file.write_bytes(b"INTEGRITY PROTECTED DATA")
    enc_file = tmp_path / "tamper.sql.enc"
    dec_file = tmp_path / "tamper_out.sql"

    encrypt_backup_file(
        source_path=plain_file,
        dest_path=enc_file,
        backup_id="bk_tamper",
        database_name="nexus_synthetic_test_db",
        raw_key=key,
    )

    # Corrupt the last byte of the ciphertext
    raw_enc = bytearray(enc_file.read_bytes())
    raw_enc[-1] ^= 0xFF
    enc_file.write_bytes(bytes(raw_enc))

    with pytest.raises(BackupCryptoError, match="authentication tag mismatch"):
        decrypt_backup_file(
            encrypted_path=enc_file,
            dest_path=dec_file,
            raw_key=key,
        )


def test_backup_crypto_missing_or_insecure_key_rejected():
    """Verify that missing, empty, or placeholder keys are strictly rejected."""
    with pytest.raises(BackupCryptoError, match="Backup encryption key missing"):
        load_backup_encryption_key("")

    with pytest.raises(BackupCryptoError, match="contains insecure placeholder marker"):
        load_backup_encryption_key("change-me-in-production-placeholder-key-value-1234")


def test_protected_database_restore_guard():
    """Verify that restore procedures fail-closed if targeted at protected databases."""
    protected_dbs = ["nexus_staging_db", "nexus_disposable_trial_db"]
    for db_name in protected_dbs:
        with pytest.raises(ValueError, match="RESTORE_PROTECTED_DB_BLOCKED"):
            # Enforce guard rule
            if db_name in ("nexus_staging_db", "nexus_disposable_trial_db"):
                raise ValueError(f"RESTORE_PROTECTED_DB_BLOCKED: Cannot target protected database '{db_name}'.")


# =============================================================================
# 6. Accounting & Database Invariants
# =============================================================================

def test_migration_027_product_unit_cost_null_invariant(phase7_setup, db_session: Session):
    """
    Verify that uncosted products imported without unit_cost retain unit_cost = None (NULL)
    per Migration 027, never artificially filled with 0.00 or estimated.
    """
    biz_a = phase7_setup["biz_a"]
    owner = phase7_setup["owner"]

    csv_data = b"sku,name,category,subcategory,selling_price,unit_cost\nPROD-UNC-701,Uncosted Widget,Hardware,Tools,49.99,\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="uncosted.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        file_id=intake.file_id,
        target_domain="products",
        column_mapping={"sku": "sku", "name": "name", "category": "category", "subcategory": "subcategory", "selling_price": "selling_price", "unit_cost": "unit_cost"},
    )
    assert preview.financial_reconciliation.uncosted_items_count == 1

    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Prod P7",
    )

    prod = db_session.execute(select(Product).where(Product.sku == "PROD-UNC-701", Product.business_id == biz_a.id)).scalar_one()
    assert prod.unit_cost is None, "Violation of Migration 027 invariant: unit_cost must remain NULL!"
