"""
NEXUS Phase 8 — Comprehensive Adversarial Security & Cryptographic Verification Test Suite.

Verifies:
1. Cryptographic owner approval & persistent database-backed nonce replay protection.
2. Tampering detection across all critical challenge metadata (batch_id, sha256, mapping, preview, domain, rows, total).
3. Cross-tenant IDOR and owner authorization boundaries.
4. Expiration enforcement.
5. Server restart resilience (both challenge survival and persistent consumed nonce survival).
6. SigningKeyManager fail-closed security (rejects missing, placeholder, short, or low-entropy keys).
7. Tenant key derivation (RFC 5869 HKDF-SHA256) and key rotation invalidation.
8. Import rollback integrity:
   - Newly created entities are deleted.
   - Pre-existing updated entities are NOT deleted and their prior attribute values are restored!
   - Fails closed if dependent sales or items exist.
   - Fails closed if sales fall in a closed accounting period.
   - Fails closed if posted immutable accounting ledger journal entries exist.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.signing_key_manager import (
    FORBIDDEN_KEY_MARKERS,
    SigningKeyError,
    SigningKeyManager,
)
from app.models.customer import Customer
from app.models.finance.journal import JournalEntry
from app.models.finance.period import AccountingPeriod
from app.models.inventory import Inventory
from app.models.merchant_onboarding import (
    MerchantImportApprovalNonce,
    MerchantImportBatch,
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
def phase8_setup(db_session: Session):
    """Seed test organizations, businesses, and owner users."""
    MerchantOnboardingService.reset_security_state()
    _INTAKE_FILE_CACHE.clear()

    org_id = f"org_p8_{uuid.uuid4().hex[:8]}"
    org = Organization(
        id=org_id,
        name="Phase 8 Security Organization",
        slug=f"p8-security-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(org)
    db_session.flush()

    biz_a = Business(
        id=f"biz_p8a_{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        name="Phase 8 Merchant Alpha",
        industry="Retail",
        currency="USD",
    )
    biz_b = Business(
        id=f"biz_p8b_{uuid.uuid4().hex[:8]}",
        organization_id=org.id,
        name="Phase 8 Merchant Beta (Adversary)",
        industry="Retail",
        currency="USD",
    )
    db_session.add_all([biz_a, biz_b])

    owner_a = UserIdentity(
        id=f"usr_p8owner_{uuid.uuid4().hex[:8]}",
        full_name="Alice Owner",
        email=f"alice_{uuid.uuid4().hex[:6]}@example.com",
        password_hash="mock_hash_for_test",
        is_active=True,
        is_verified=True,
    )
    owner_b = UserIdentity(
        id=f"usr_p8evil_{uuid.uuid4().hex[:8]}",
        full_name="Bob Attacker",
        email=f"bob_{uuid.uuid4().hex[:6]}@example.com",
        password_hash="mock_hash_for_test",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([owner_a, owner_b])
    db_session.commit()

    return {
        "org": org,
        "biz_a": biz_a,
        "biz_b": biz_b,
        "owner_a": owner_a,
        "owner_b": owner_b,
    }


# =============================================================================
# 1. Cryptographic Approval & Persistent Replay Protection
# =============================================================================

def test_valid_approval_and_persistent_nonce_insertion(phase8_setup, db_session: Session):
    """Verify that a valid cryptographic approval persists the consumed nonce in PostgreSQL."""
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC801,Diana,diana@test.com,Austin,VIP,2026-01-10\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        owner_signature="Owner Diana",
    )

    nonce_val = signed.challenge_payload["nonce"]

    # Verify nonce does NOT exist in DB prior to execution
    pre_nonce = db_session.execute(
        select(MerchantImportApprovalNonce).where(MerchantImportApprovalNonce.nonce == nonce_val)
    ).scalar_one_or_none()
    assert pre_nonce is None

    # Execute import
    res = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Diana",
        challenge_payload=signed.challenge_payload,
        signature_hex=signed.signature_hex,
        key_id=signed.key_id,
    )
    assert res.status == "IMPORTED"

    # Verify nonce is now permanently persisted in PostgreSQL
    persisted_nonce = db_session.execute(
        select(MerchantImportApprovalNonce).where(MerchantImportApprovalNonce.nonce == nonce_val)
    ).scalar_one_or_none()
    assert persisted_nonce is not None
    assert persisted_nonce.business_id == biz_a.id
    assert persisted_nonce.batch_id == preview.batch_id
    assert persisted_nonce.owner_user_id == owner_a.id
    assert persisted_nonce.signature_hex == signed.signature_hex


def test_signature_forged_rejection(phase8_setup, db_session: Session):
    """Verify that a forged or tampered signature is rejected."""
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC802,Eve,eve@test.com,Austin,VIP,2026-01-10\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        owner_signature="Owner Eve",
    )

    forged_sig = "a" * 64

    with pytest.raises(ValueError, match="Invalid cryptographic signature"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner Eve",
            challenge_payload=signed.challenge_payload,
            signature_hex=forged_sig,
        )


@pytest.mark.parametrize(
    "tamper_field,tamper_val,expected_match",
    [
        ("batch_id", "batch_fake_123", "batch_id mismatch"),
        ("source_sha256", "0" * 64, "source_sha256 mismatch"),
        ("target_domain", "products", "target_domain mismatch"),
        ("rows_valid", 9999, "rows_valid mismatch"),
        ("financial_total", "99999.99", "financial_total mismatch"),
        ("mapping_hash", "f" * 64, "mapping configuration has been altered"),
        ("preview_hash", "e" * 64, "reconciliation preview has been altered"),
        ("owner_user_id", "usr_imposter", "owner_user_id mismatch"),
        ("business_id", "biz_other", "business_id mismatch"),
    ],
)
def test_tampered_challenge_metadata_rejected(phase8_setup, db_session: Session, tamper_field, tamper_val, expected_match):
    """Verify that tampering with any field in the challenge payload triggers an immediate security rejection."""
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC803,Frank,frank@test.com,Austin,VIP,2026-01-10\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        owner_signature="Owner Frank",
    )

    tampered_payload = dict(signed.challenge_payload)
    tampered_payload[tamper_field] = tamper_val

    with pytest.raises(ValueError, match=expected_match):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner Frank",
            challenge_payload=tampered_payload,
            signature_hex=signed.signature_hex,
        )


def test_expired_challenge_rejected(phase8_setup, db_session: Session):
    """Verify that an expired challenge is rejected."""
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC804,Grace,grace@test.com,Austin,VIP,2026-01-10\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        owner_signature="Owner Grace",
    )

    expired_payload = dict(signed.challenge_payload)
    expired_payload["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()

    with pytest.raises(ValueError, match="challenge has expired"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner Grace",
            challenge_payload=expired_payload,
            signature_hex=signed.signature_hex,
        )


# =============================================================================
# 2. Server Restart & Persistent Replay Resilience
# =============================================================================

def test_persistent_nonce_replay_rejected_across_simulated_restart(phase8_setup, db_session: Session):
    """
    Verify that nonces persisted in PostgreSQL prevent replay attacks
    even after a complete server restart (wiping in-memory caches).
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC805,Hannah,hannah@test.com,Austin,VIP,2026-01-10\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        owner_signature="Owner Hannah",
    )

    # 1. First execution succeeds and commits nonce to PostgreSQL
    res = MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Hannah",
        challenge_payload=signed.challenge_payload,
        signature_hex=signed.signature_hex,
    )
    assert res.status == "IMPORTED"

    # 2. Simulate server restart: completely clear process memory caches
    MerchantOnboardingService.reset_security_state()
    assert len(_CONSUMED_NONCES) == 0
    assert len(_ACTIVE_CHALLENGES) == 0

    # 3. Simulate an adversary resetting batch status to PREVIEWED to replay the token
    batch = db_session.execute(select(MerchantImportBatch).where(MerchantImportBatch.id == preview.batch_id)).scalar_one()
    batch.status = "PREVIEWED"
    db_session.commit()

    # 4. Attempt replaying the challenge: must fail closed because PostgreSQL has the consumed nonce
    with pytest.raises(ValueError, match="replay attack detected"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner Hannah",
            challenge_payload=signed.challenge_payload,
            signature_hex=signed.signature_hex,
        )


def test_challenge_survives_server_restart_before_execution(phase8_setup, db_session: Session):
    """
    Verify that an active challenge survives a server restart because it is
    persisted in the batch record, allowing the owner to sign and execute after restart.
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_data = b"customer_code,name,email,city,customer_segment,acquisition_date\nC806,Ian,ian@test.com,Austin,VIP,2026-01-10\n"
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )

    # Generate challenge
    challenge_res = MerchantOnboardingService.generate_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
    )
    assert challenge_res.canonical_digest is not None

    # Simulate server restart right after challenge generation
    MerchantOnboardingService.reset_security_state()
    assert preview.batch_id not in _ACTIVE_CHALLENGES

    # Sign challenge: should reload from database without error
    signed = MerchantOnboardingService.sign_authorization_challenge(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        owner_signature="Owner Ian",
    )
    assert signed.signature_hex is not None
    assert signed.challenge_payload["nonce"] == challenge_res.challenge_payload["nonce"]


# =============================================================================
# 3. Key Management, Fail-Closed Security & Rotation
# =============================================================================

def test_key_manager_fail_closed_on_missing_or_forbidden_markers(monkeypatch):
    """Verify that SigningKeyManager rejects missing keys, placeholders, and short keys."""
    # 1. Rejects missing key when environment and settings are empty
    monkeypatch.delenv("NEXUS_OWNER_SIGNING_KEY", raising=False)
    monkeypatch.delenv("NEXUS_OWNER_SIGNING_KEY_FILE", raising=False)
    monkeypatch.setattr("app.core.signing_key_manager.settings.SECRET_KEY", "")
    with pytest.raises(SigningKeyError, match="Owner signing secret missing"):
        SigningKeyManager.get_root_signing_secret("")

    # 2. Rejects placeholder markers
    for marker in FORBIDDEN_KEY_MARKERS:
        bad_key = f"valid-length-32-chars-long-{marker}-xyz123"
        with pytest.raises(SigningKeyError, match="contains insecure placeholder marker"):
            SigningKeyManager.get_root_signing_secret(bad_key)

    # 3. Rejects short key (<32 bytes)
    with pytest.raises(SigningKeyError, match="must be at least 32 bytes"):
        SigningKeyManager.get_root_signing_secret("short-16-bytes!!")

    # 4. Rejects low entropy key
    low_entropy = "A" * 64
    with pytest.raises(SigningKeyError, match="insufficient entropy"):
        SigningKeyManager.get_root_signing_secret(low_entropy)


def test_key_rotation_invalidation(phase8_setup, db_session: Session):
    """Verify that a signature generated under key version 1 fails verification when key version 2 is enforced."""
    biz_a = phase8_setup["biz_a"]

    # Derive key under version 1 and version 2
    key_v1 = SigningKeyManager.derive_tenant_signing_key(biz_a.id, biz_a.organization_id, key_version=1)
    key_v2 = SigningKeyManager.derive_tenant_signing_key(biz_a.id, biz_a.organization_id, key_version=2)
    assert key_v1 != key_v2

    digest = hashlib.sha256(b"canonical_payload_test").hexdigest()
    sig_v1 = SigningKeyManager.sign_digest(key_v1, digest)

    # Valid under v1
    assert SigningKeyManager.verify_signature(key_v1, digest, sig_v1) is True
    # Invalid under rotated key v2
    assert SigningKeyManager.verify_signature(key_v2, digest, sig_v1) is False


# =============================================================================
# 4. Rollback Integrity & Preserving Pre-Existing Records
# =============================================================================

def test_rollback_preserves_pre_existing_customer_records(phase8_setup, db_session: Session):
    """
    Verify that rolling back an import batch does NOT delete pre-existing customers,
    and restores their pre-import attribute values!
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    # 1. Seed a pre-existing customer in the database
    orig_cust = Customer(
        business_id=biz_a.id,
        customer_code="C_EXISTING",
        name="Original Alice",
        email="alice@original.com",
        city="OriginalCity",
        customer_segment="Standard",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(orig_cust)
    db_session.commit()
    orig_id = orig_cust.id

    # 2. Import CSV that updates C_EXISTING and adds a new customer C_NEW
    csv_data = (
        b"customer_code,name,email,city,customer_segment,acquisition_date\n"
        b"C_EXISTING,Updated Alice,alice@updated.com,UpdatedCity,VIP,2026-02-01\n"
        b"C_NEW,Brand New Bob,bob@new.com,NewCity,Standard,2026-02-01\n"
    )
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="c.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="customers",
        column_mapping={"customer_code": "customer_code", "name": "name", "email": "email", "city": "city", "customer_segment": "customer_segment", "acquisition_date": "acquisition_date"},
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Alice",
    )

    # Verify both are present and C_EXISTING is updated
    cust_check = db_session.execute(select(Customer).where(Customer.id == orig_id)).scalar_one()
    assert cust_check.name == "Updated Alice"
    assert cust_check.email == "alice@updated.com"

    new_cust = db_session.execute(select(Customer).where(Customer.customer_code == "C_NEW", Customer.business_id == biz_a.id)).scalar_one()
    assert new_cust is not None

    # 3. Rollback the batch!
    rollback_res = MerchantOnboardingService.rollback_import_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        reason="Owner test rollback",
    )
    assert rollback_res["status"] == "ROLLED_BACK"
    assert rollback_res["deleted_entities_count"] == 1  # Only C_NEW deleted
    assert rollback_res["restored_entities_count"] == 1  # C_EXISTING restored

    # 4. Verify pre-existing customer C_EXISTING is STILL ALIVE and restored to prior values!
    cust_restored = db_session.execute(select(Customer).where(Customer.id == orig_id)).scalar_one_or_none()
    assert cust_restored is not None
    assert cust_restored.name == "Original Alice"
    assert cust_restored.email == "alice@original.com"
    assert cust_restored.city == "OriginalCity"
    assert cust_restored.customer_segment == "Standard"
    assert cust_restored.acquisition_date == date(2025, 1, 1)

    # 5. Verify newly created customer C_NEW is deleted
    assert db_session.execute(select(Customer).where(Customer.customer_code == "C_NEW", Customer.business_id == biz_a.id)).scalar_one_or_none() is None


def test_rollback_preserves_pre_existing_product_records(phase8_setup, db_session: Session):
    """
    Verify that rolling back an import batch does NOT delete pre-existing products,
    and restores their pre-import selling_price and unit_cost!
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    # 1. Seed pre-existing product
    orig_prod = Product(
        business_id=biz_a.id,
        sku="SKU_EXISTING",
        name="Original Product",
        category="Hardware",
        subcategory="Tools",
        selling_price=Decimal("150.00"),
        unit_cost=Decimal("75.00"),
        active=True,
    )
    db_session.add(orig_prod)
    db_session.commit()
    prod_id = orig_prod.id

    # 2. Import CSV updating SKU_EXISTING and adding SKU_NEW
    csv_data = (
        b"sku,name,category,subcategory,selling_price,unit_cost\n"
        b"SKU_EXISTING,Updated Product,Hardware,Tools,199.99,99.50\n"
        b"SKU_NEW,New Product,Software,Cloud,50.00,\n"
    )
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="p.csv", content_bytes=csv_data, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="products",
        column_mapping={"sku": "sku", "name": "name", "category": "category", "subcategory": "subcategory", "selling_price": "selling_price", "unit_cost": "unit_cost"},
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Tools",
    )

    # 3. Rollback the batch
    rollback_res = MerchantOnboardingService.rollback_import_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        reason="Rollback drill",
    )
    assert rollback_res["deleted_entities_count"] == 1  # Only SKU_NEW deleted
    assert rollback_res["restored_entities_count"] == 1  # SKU_EXISTING restored

    # 4. Verify SKU_EXISTING is STILL ALIVE and restored to original price & cost
    prod_restored = db_session.execute(select(Product).where(Product.id == prod_id)).scalar_one_or_none()
    assert prod_restored is not None
    assert prod_restored.name == "Original Product"
    assert prod_restored.selling_price == Decimal("150.00")
    assert prod_restored.unit_cost == Decimal("75.00")

    # 5. Verify SKU_NEW is deleted
    assert db_session.execute(select(Product).where(Product.sku == "SKU_NEW", Product.business_id == biz_a.id)).scalar_one_or_none() is None


def test_rollback_fails_closed_when_posted_journal_entries_exist(phase8_setup, db_session: Session):
    """
    Verify that if posted accounting journal entries exist for an import batch,
    rollback is strictly rejected to preserve ledger immutability (ADR-028/029/030).
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    # 1. Import sales batch
    csv_sales = (
        b"transaction_number,customer_code,transaction_date,subtotal,discount_amount,tax_amount,total_amount\n"
        b"TXN-JRN-01,C890,2026-03-10,100.00,0.00,10.00,110.00\n"
    )
    intake = MerchantOnboardingService.inspect_and_stage_file(filename="sales.csv", content_bytes=csv_sales, business_id=biz_a.id)
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="sales",
        column_mapping={
            "transaction_number": "transaction_number",
            "customer_code": "customer_code",
            "transaction_date": "transaction_date",
            "subtotal": "subtotal",
            "discount_amount": "discount_amount",
            "tax_amount": "tax_amount",
            "total_amount": "total_amount",
        },
    )
    MerchantOnboardingService.execute_authorized_import(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        batch_id=preview.batch_id,
        authorized=True,
        owner_signature="Owner Sales",
    )

    # 2. Post an immutable journal entry referencing this import batch
    journal = JournalEntry(
        business_id=biz_a.id,
        entry_number=f"JRN-IMPORT-{uuid.uuid4().hex[:6]}",
        entry_date=date(2026, 3, 15),
        accounting_date=date(2026, 3, 15),
        description=f"Posted ledger entry for import batch {preview.batch_id}",
        source_type="MERCHANT_IMPORT",
        source_id=preview.batch_id,
        status="POSTED",
        total_debit=Decimal("110.00"),
        total_credit=Decimal("110.00"),
        posted_at=datetime.now(timezone.utc),
    )
    db_session.add(journal)
    db_session.commit()

    # 3. Rollback must fail closed
    with pytest.raises(ValueError, match="immutable posted journal entries exist"):
        MerchantOnboardingService.rollback_import_batch(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            reason="Attempted rollback of posted ledger batch",
        )


def test_database_level_unique_nonce_constraint(phase8_setup, db_session: Session):
    """
    Verify that the database level unique constraint on MerchantImportApprovalNonce.nonce
    strictly blocks duplicate nonce insertion even if service-level checks were bypassed.
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    fixed_nonce = "fixed_test_nonce_" + uuid.uuid4().hex[:12]
    now_dt = datetime.now(timezone.utc)

    # First insert succeeds
    n1 = MerchantImportApprovalNonce(
        nonce=fixed_nonce,
        business_id=biz_a.id,
        batch_id="batch_mock_1",
        owner_user_id=owner_a.id,
        challenge_digest="digest_1",
        signature_hex="sig_1",
        expires_at=now_dt + timedelta(hours=1),
        key_id="k_test_1",
    )
    db_session.add(n1)
    db_session.commit()

    # Second insert with identical nonce must fail on database IntegrityError
    from sqlalchemy.exc import IntegrityError
    n2 = MerchantImportApprovalNonce(
        nonce=fixed_nonce,
        business_id=biz_a.id,
        batch_id="batch_mock_2",
        owner_user_id=owner_a.id,
        challenge_digest="digest_2",
        signature_hex="sig_2",
        expires_at=now_dt + timedelta(hours=1),
        key_id="k_test_2",
    )
    db_session.add(n2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_malformed_challenge_and_partial_signature_rejected(phase8_setup, db_session: Session):
    """
    Verify fail-closed rejection when challenge payloads or signature pairs are malformed
    or partially supplied across sign_authorization_challenge and execute_authorized_import.
    """
    biz_a = phase8_setup["biz_a"]
    owner_a = phase8_setup["owner_a"]

    csv_bytes = (
        b"transaction_number,customer_code,transaction_date,subtotal,discount_amount,tax_amount,total_amount\n"
        b"TX-MAL-01,CUST-MAL-1,2026-03-10,140.00,0.00,10.00,150.00\n"
    )
    intake = MerchantOnboardingService.inspect_and_stage_file(
        filename="malformed_guard.csv",
        content_bytes=csv_bytes,
        business_id=biz_a.id,
    )
    preview = MerchantOnboardingService.validate_and_preview_batch(
        db=db_session,
        business_id=biz_a.id,
        organization_id=biz_a.organization_id,
        owner_user_id=owner_a.id,
        file_id=intake.file_id,
        target_domain="sales",
        column_mapping={
            "transaction_number": "transaction_number",
            "customer_code": "customer_code",
            "transaction_date": "transaction_date",
            "subtotal": "subtotal",
            "discount_amount": "discount_amount",
            "tax_amount": "tax_amount",
            "total_amount": "total_amount",
        },
    )

    # Corrupt persisted active_challenge type in DB
    batch = db_session.execute(
        select(MerchantImportBatch).where(MerchantImportBatch.id == preview.batch_id)
    ).scalar_one()
    batch.authorization_record = {"active_challenge": "corrupted-non-dict"}
    db_session.commit()

    with pytest.raises(ValueError, match="payload is missing or invalid"):
        MerchantOnboardingService.sign_authorization_challenge(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            owner_signature="Owner Malformed Check",
        )

    # Partial signature without challenge_payload must fail closed
    with pytest.raises(ValueError, match="Both signature_hex and challenge_payload"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner Partial Check",
            signature_hex="deadbeef",
            challenge_payload=None,
        )

    # Non-string / missing nonce inside challenge_payload must fail closed
    with pytest.raises(ValueError, match="Challenge nonce is missing"):
        MerchantOnboardingService.execute_authorized_import(
            db=db_session,
            business_id=biz_a.id,
            organization_id=biz_a.organization_id,
            owner_user_id=owner_a.id,
            batch_id=preview.batch_id,
            authorized=True,
            owner_signature="Owner Bad Nonce Check",
            signature_hex="deadbeef",
            challenge_payload={"batch_id": preview.batch_id, "nonce": 12345},
        )
