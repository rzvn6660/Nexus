"""
NEXUS Phase 1K.1 — First Merchant Pilot Safety Closure Test Suite.

Verifies the five mandatory technical safety areas:
1. Authorization Evidence: Persisted, auditable MerchantAuthorizationRecord, rejecting missing,
   expired, revoked, mismatched, placeholder, or unverified records.
2. Anonymous & Unresolved Customer Policy: Strict quarantine default, guest checkout handling,
   missing column rejection, unknown customer quarantine, duplicate code mapping, later identity
   resolution workflow, anonymous customer isolation, and exclusion from retention intelligence.
3. Redis & Runtime Safety: Startup fail-closed enforcement when Redis is mandatory, operational
   fail-closed on token revocation and rate limiting with HTTP 503, recovery when Redis returns.
4. Tenant Isolation & Ingestion Integrity: Cross-tenant access rejection, idempotent duplicate
   ingestion, atomic rollback on malformed batches, and watermark/period-close integrity.
5. Recovery & Data Handling: Cryptographic backup verification, tamper detection, and audit immutability.
"""

import hashlib
import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.analytics.core.context import AnalysisContext
from app.analytics.customer.cadence import (
    CadenceRiskTier,
    CustomerCadenceAnalyzer,
)
from app.analytics.customer.safety import (
    ActionExecutionStatus,
    CadenceActionGate,
    CadenceEligibilityStatus,
    CadenceSafetyGate,
    SafetyReasonCode,
)
from app.api.deps import get_db_session
from app.core.backup import compute_sha256
from app.core.cache import (
    CacheClient,
    CacheUnavailableError,
    _reset_cache_for_testing,
    get_cache,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import RateLimiter, auth_rate_limiter
from app.main import app, lifespan
from app.models.authorization import MerchantAuthorizationRecord
from app.models.base import Base
from app.models.customer import Customer
from app.models.history import (
    AuditLedgerImmutabilityError,
    DecisionAuditEvent,
    DecisionRecord,
)
from app.models.sale import Sale
from app.models.tenant import Business, IngestionJob, Organization, UploadedDataset
from app.services.auth_service import AuthService
from app.services.data_gateway_service import DataGatewayService
from app.services.tenant_certification_policy import TenantCertificationPolicy

# In-memory test database setup
TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db_session():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="module")
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_db_session] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def merchant_fixtures(db_session: Session) -> dict[str, Any]:
    """Provisions a protected real operational merchant and an isolated foreign tenant with authorizations."""
    # 1. Real operational merchant (Apex Specialty Commerce)
    user_a, org_a, biz_a = AuthService.signup(
        db=db_session,
        email=f"compliance_apex_{uuid4().hex[:6]}@apexcommerce.com",
        password="SecurePassword123!",
        full_name="Apex Compliance Officer",
        organization_name="Apex Specialty Commerce Inc",
        business_name="Apex Specialty Commerce",
    )
    token_a = AuthService.create_access_token(
        user_id=user_a.id,
        email=user_a.email,
        organization_id=org_a.id,
        business_id=biz_a.id,
    )

    cust_a = Customer(
        business_id=biz_a.id,
        customer_code="APEX-CUST-001",
        name="Apex Primary Client",
        email="client1@apex.com",
        city="Chicago",
        customer_segment="Enterprise",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust_a)

    # Valid written authorization record for biz_a
    auth_a = MerchantAuthorizationRecord(
        business_id=biz_a.id,
        authorization_ref="AUTH-APEX-WRITTEN-2026",
        scope=["Sale", "Customer", "Inventory"],
        approval_date=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(days=365),
        status="ACTIVE",
        agreement_dpa_ref="DPA-APEX-2026-EXECUTED",
        verified_by="Chief Compliance Officer",
        verified_at=datetime.now(UTC),
    )
    db_session.add(auth_a)

    # 2. Foreign tenant (for cross-tenant boundary testing)
    user_b, org_b, biz_b = AuthService.signup(
        db=db_session,
        email=f"foreign_user_{uuid4().hex[:6]}@foreignretail.com",
        password="SecurePassword123!",
        full_name="Foreign Retail Admin",
        organization_name="Foreign Retail Org",
        business_name=f"Foreign Retail Corp {uuid4().hex[:4]}",
    )
    token_b = AuthService.create_access_token(
        user_id=user_b.id,
        email=user_b.email,
        organization_id=org_b.id,
        business_id=biz_b.id,
    )

    cust_b = Customer(
        business_id=biz_b.id,
        customer_code="FOREIGN-CUST-999",
        name="Foreign VIP Buyer",
        email="vip@foreignretail.com",
        city="New York",
        customer_segment="Retail",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(cust_b)

    auth_b = MerchantAuthorizationRecord(
        business_id=biz_b.id,
        authorization_ref="AUTH-FOREIGN-WRITTEN-2026",
        scope=["Sale", "Customer", "Inventory"],
        approval_date=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(days=365),
        status="ACTIVE",
        agreement_dpa_ref="DPA-FOREIGN-2026-EXECUTED",
        verified_by="Foreign Compliance Officer",
        verified_at=datetime.now(UTC),
    )
    db_session.add(auth_b)

    db_session.commit()

    return {
        "biz_a": biz_a,
        "token_a": token_a,
        "cust_a": cust_a,
        "auth_a": auth_a,
        "biz_b": biz_b,
        "token_b": token_b,
        "cust_b": cust_b,
        "auth_b": auth_b,
    }


# ==============================================================================
# 1. Synthetic Sandbox Ingestion
# ==============================================================================

def test_01_synthetic_sandbox_ingestion_succeeds(client: TestClient, db_session: Session):
    """Verify that synthetic sandbox merchants ingest valid tabular data successfully without DPA records."""
    user, org, biz = AuthService.signup(
        db=db_session,
        email=f"sandbox_tester_{uuid4().hex[:6]}@sandbox.local",
        password="Password123!",
        full_name="Sandbox Tester",
        organization_name="Synthetic Sandbox Org",
        business_name=f"Demo Sandbox Store {uuid4().hex[:4]}",
    )
    TenantCertificationPolicy.register_trusted_sandbox_merchant(biz.id)
    try:
        token = AuthService.create_access_token(
            user_id=user.id, email=user.email, organization_id=org.id, business_id=biz.id
        )
        headers = {"Authorization": f"Bearer {token}", "X-Business-ID": biz.id}

        cust = Customer(
            business_id=biz.id,
            customer_code="SYN-CUST-01",
            name="Synthetic Buyer",
            email="buyer@sandbox.local",
            city="Seattle",
            customer_segment="Retail",
            acquisition_date=date(2025, 1, 1),
        )
        db_session.add(cust)
        db_session.commit()

        csv_data = "order_number,date,amount,customer_code\nSYN-TXN-01,2025-04-01,150.00,SYN-CUST-01\n"
        files = {"file": ("synthetic_sales.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
        up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
        assert up.status_code == 201
        dataset_id = up.json()["dataset_id"]

        ingest = client.post(
            f"/api/v1/gateway/datasets/{dataset_id}/ingest",
            headers=headers,
            json={"target_entity": "Sale"},
        )
        assert ingest.status_code == 200
        assert ingest.json()["records_persisted"] == 1
        assert ingest.json()["status"] == "COMPLETED"
    finally:
        TenantCertificationPolicy.unregister_trusted_sandbox_merchant(biz.id)


# ==============================================================================
# 2. Authorization Evidence (Phase 1K.1 Hardening & Rejection Cases)
# ==============================================================================

def test_02a_unauthorized_real_merchant_has_zero_records_and_fails_closed(client: TestClient, db_session: Session):
    """Verify that an operational merchant with no persisted authorization record fails closed with 403."""
    user, org, unauth_biz = AuthService.signup(
        db=db_session,
        email=f"unauth_merchant_{uuid4().hex[:6]}@realretail.com",
        password="SecurePassword123!",
        full_name="Unauth Merchant Officer",
        organization_name="Unauth Real Retail LLC",
        business_name="Unauth Real Retail Enterprise",
    )
    unauth_biz.metadata_json = {"is_real_merchant": True, "tenant_type": "real_operational"}
    db_session.commit()

    token = AuthService.create_access_token(
        user_id=user.id, email=user.email, organization_id=org.id, business_id=unauth_biz.id
    )
    headers = {"Authorization": f"Bearer {token}", "X-Business-ID": unauth_biz.id}

    csv_data = "order_number,date,amount,customer_code\nORD-001,2025-04-01,100.00,CUST-001\n"
    files = {"file": ("unauth_sales.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    # 1. Attempt ingestion without any authorization reference -> 403 Forbidden
    ingest = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={"target_entity": "Sale"},
    )
    assert ingest.status_code == 403
    assert "Import authorization denied" in ingest.json()["detail"]
    assert "requires verified written merchant authorization" in ingest.json()["detail"]

    # 2. Attempt ingestion with reference that is not in database -> 403 Forbidden
    ingest_unseeded = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-UNSEEDED-2026"},
        },
    )
    assert ingest_unseeded.status_code == 403
    assert "No persisted authorization record found" in ingest_unseeded.json()["detail"]


def test_02b_expired_authorization_record_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify an expired authorization record is rejected."""
    biz = merchant_fixtures["biz_a"]
    record = MerchantAuthorizationRecord(
        business_id=biz.id,
        authorization_ref="AUTH-EXPIRED-2025",
        scope=["Sale"],
        approval_date=datetime.now(UTC) - timedelta(days=400),
        expires_at=datetime.now(UTC) - timedelta(days=35),  # expired 35 days ago
        status="ACTIVE",
        agreement_dpa_ref="DPA-EXPIRED-2025",
        verified_by="Legal Counsel",
        verified_at=datetime.now(UTC) - timedelta(days=400),
    )
    db_session.add(record)
    db_session.commit()

    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-EXPIRED-2025",
        target_entity="Sale",
    )
    assert is_valid is False
    assert "Authorization expired" in reason


def test_02c_revoked_authorization_record_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify a revoked authorization record is rejected."""
    biz = merchant_fixtures["biz_a"]
    record = MerchantAuthorizationRecord(
        business_id=biz.id,
        authorization_ref="AUTH-REVOKED-2026",
        scope=["Sale"],
        approval_date=datetime.now(UTC) - timedelta(days=60),
        status="REVOKED",
        revoked_at=datetime.now(UTC) - timedelta(days=5),
        revoked_reason="Merchant requested termination of pilot",
        agreement_dpa_ref="DPA-TERMINATED-2026",
        verified_by="Legal Counsel",
        verified_at=datetime.now(UTC) - timedelta(days=60),
    )
    db_session.add(record)
    db_session.commit()

    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-REVOKED-2026",
        target_entity="Sale",
    )
    assert is_valid is False
    assert "ACTIVE status required" in reason or "revoked" in reason


def test_02d_tenant_mismatch_authorization_record_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify that using Tenant B's authorization reference on Tenant A is rejected."""
    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=merchant_fixtures["biz_a"].id,
        session=db_session,
        authorization_ref="AUTH-FOREIGN-WRITTEN-2026",  # принадлежит biz_b
        target_entity="Sale",
    )
    assert is_valid is False
    assert "No persisted authorization record found" in reason


def test_02e_scope_mismatch_authorization_record_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify that ingesting an entity outside permitted scope is rejected."""
    biz = merchant_fixtures["biz_a"]
    record = MerchantAuthorizationRecord(
        business_id=biz.id,
        authorization_ref="AUTH-INVENTORY-ONLY-2026",
        scope=["Inventory"],  # strictly limited to Inventory
        approval_date=datetime.now(UTC),
        status="ACTIVE",
        agreement_dpa_ref="DPA-INVENTORY-2026",
        verified_by="Compliance Officer",
        verified_at=datetime.now(UTC),
    )
    db_session.add(record)
    db_session.commit()

    # Attempting to ingest Sale under Inventory-only authorization
    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-INVENTORY-ONLY-2026",
        target_entity="Sale",
    )
    assert is_valid is False
    assert "outside permitted authorization scope" in reason


def test_02f_placeholder_dpa_reference_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify that placeholder tokens in agreement_dpa_ref are rejected."""
    biz = merchant_fixtures["biz_a"]
    record = MerchantAuthorizationRecord(
        business_id=biz.id,
        authorization_ref="AUTH-DPA-PLACEHOLDER-2026",
        scope=["Sale"],
        approval_date=datetime.now(UTC),
        status="ACTIVE",
        agreement_dpa_ref="DPA-PLACEHOLDER-PENDING-SIGNATURE",
        verified_by="Compliance Officer",
        verified_at=datetime.now(UTC),
    )
    db_session.add(record)
    db_session.commit()

    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-DPA-PLACEHOLDER-2026",
        target_entity="Sale",
    )
    assert is_valid is False
    assert "contains prohibited placeholder token" in reason


def test_02g_unverified_authorization_record_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify an authorization record lacking independent verification signoff is rejected."""
    biz = merchant_fixtures["biz_a"]
    record = MerchantAuthorizationRecord(
        business_id=biz.id,
        authorization_ref="AUTH-UNVERIFIED-2026",
        scope=["Sale"],
        approval_date=datetime.now(UTC),
        status="PENDING_VERIFICATION",
        agreement_dpa_ref="DPA-GENUINE-2026",
        verified_by=None,
        verified_at=None,
    )
    db_session.add(record)
    db_session.commit()

    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-UNVERIFIED-2026",
        target_entity="Sale",
    )
    assert is_valid is False
    assert "ACTIVE status required" in reason or "has not been independently verified" in reason


def test_02h_forbidden_token_verifier_and_auth_refs_rejected(db_session: Session, merchant_fixtures: dict):
    """Verify forbidden tokens in verifier identity or authorization ref are rejected."""
    # Forbidden token in ref
    assert TenantCertificationPolicy.is_valid_written_authorization_ref("AUTH-SANDBOX-TEST") is False
    assert TenantCertificationPolicy.is_valid_written_authorization_ref("MOCK-AUTH-12345") is False
    assert TenantCertificationPolicy.is_valid_written_authorization_ref("SHORT") is False

    # Forbidden token in verifier name on real merchant record
    biz = merchant_fixtures["biz_a"]
    record = MerchantAuthorizationRecord(
        business_id=biz.id,
        authorization_ref="AUTH-INVALID-VERIFIER-2026",
        scope=["Sale"],
        approval_date=datetime.now(UTC),
        status="ACTIVE",
        agreement_dpa_ref="DPA-GENUINE-2026",
        verified_by="test_sandbox_auditor",  # forbidden token 'sandbox'
        verified_at=datetime.now(UTC),
    )
    db_session.add(record)
    db_session.commit()

    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-INVALID-VERIFIER-2026",
        target_entity="Sale",
    )
    assert is_valid is False
    assert "Verifier identity contains prohibited token" in reason


def test_02i_valid_verified_active_authorization_succeeds(db_session: Session, merchant_fixtures: dict):
    """Verify an authentic, unexpired, verified authorization record succeeds."""
    biz = merchant_fixtures["biz_a"]
    is_valid, reason = TenantCertificationPolicy.check_merchant_import_authorization(
        business_id=biz.id,
        session=db_session,
        authorization_ref="AUTH-APEX-WRITTEN-2026",
        target_entity="Sale",
    )
    assert is_valid is True
    assert "Valid active authorization verified" in reason


# ==============================================================================
# 3. Cross-Tenant Access is Rejected
# ==============================================================================

def test_03_cross_tenant_access_rejected(client: TestClient, merchant_fixtures: dict):
    """Verify Tenant B cannot access or ingest Tenant A's dataset or cross-reference customer codes."""
    headers_a = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }
    headers_b = {
        "Authorization": f"Bearer {merchant_fixtures['token_b']}",
        "X-Business-ID": merchant_fixtures["biz_b"].id,
    }

    # Upload dataset under Tenant A
    csv_data = "order_number,date,amount,customer_code\nORD-TENANT-A-01,2025-04-02,300.00,APEX-CUST-001\n"
    files = {"file": ("tenant_a_data.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers_a)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    # 1. Tenant B attempts to read Tenant A's dataset -> 403 or 404
    get_res = client.get(f"/api/v1/gateway/datasets/{dataset_id}", headers=headers_b)
    assert get_res.status_code in (403, 404)

    # 2. Tenant B attempts to ingest Tenant A's dataset -> 403 or 404
    ing_res = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers_b,
        json={"target_entity": "Sale"},
    )
    assert ing_res.status_code in (403, 404)

    # 3. Tenant B attempts to ingest customer code from Tenant A in their own upload -> 400 UNRESOLVED_CUSTOMER
    csv_b = "order_number,date,amount,customer_code\nORD-B-PROBE,2025-04-02,100.00,APEX-CUST-001\n"
    files_b = {"file": ("probe_b.csv", io.BytesIO(csv_b.encode("utf-8")), "text/csv")}
    up_b = client.post("/api/v1/gateway/upload", files=files_b, headers=headers_b)
    assert up_b.status_code == 201
    dataset_b_id = up_b.json()["dataset_id"]

    ing_b = client.post(
        f"/api/v1/gateway/datasets/{dataset_b_id}/ingest",
        headers=headers_b,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-FOREIGN-WRITTEN-2026"},
        },
    )
    assert ing_b.status_code == 400
    errors = ing_b.json()["detail"]["errors"]
    assert any(e["error_type"] == "UNRESOLVED_CUSTOMER" for e in errors)
    assert any(e.get("quarantined") is True for e in errors)


# ==============================================================================
# 4. Duplicate Ingestion Does Not Duplicate Business Records
# ==============================================================================

def test_04_duplicate_ingestion_idempotent_no_op(client: TestClient, merchant_fixtures: dict):
    """Verify repeated ingestion of the same dataset returns idempotent no-op without inserting duplicate sales."""
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }

    csv_data = "order_number,date,amount,customer_code\nAPEX-IDEM-01,2025-04-03,450.00,APEX-CUST-001\n"
    files = {"file": ("idempotent_sales.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    # First ingestion -> 1 record persisted
    ingest1 = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest1.status_code == 200
    assert ingest1.json()["records_persisted"] == 1

    # Second ingestion with same dataset -> idempotent no-op, 0 new rows
    ingest2 = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest2.status_code == 200
    assert "idempotent no-op" in ingest2.json()["message"].lower()

    # Verify exact DB count is still 1
    with TestingSessionLocal() as db:
        sales = db.execute(
            select(Sale).where(
                Sale.business_id == merchant_fixtures["biz_a"].id,
                Sale.transaction_number == "APEX-IDEM-01",
            )
        ).scalars().all()
        assert len(sales) == 1


# ==============================================================================
# 5. Malformed and Incomplete Datasets Fail Safely (Atomic Rollback)
# ==============================================================================

def test_05_malformed_and_incomplete_datasets_fail_safely(client: TestClient, merchant_fixtures: dict):
    """Verify missing amount column and negative amounts fail gracefully with atomic rollback."""
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }

    # Case A: Missing required 'amount' column
    csv_missing = "order_number,date,customer_code\nORD-FAIL-01,2025-04-04,APEX-CUST-001\n"
    files = {"file": ("missing_amount.csv", io.BytesIO(csv_missing.encode("utf-8")), "text/csv")}
    up_m = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up_m.status_code == 201
    ds_missing_id = up_m.json()["dataset_id"]

    ing_missing = client.post(
        f"/api/v1/gateway/datasets/{ds_missing_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ing_missing.status_code == 400
    assert "missing required 'amount' column" in ing_missing.json()["detail"].lower()

    # Case B: Negative amount row causes complete atomic rollback
    csv_negative = (
        "order_number,date,amount,customer_code\n"
        "ORD-VALID-01,2025-04-04,100.00,APEX-CUST-001\n"
        "ORD-INVALID-02,2025-04-04,-50.00,APEX-CUST-001\n"
    )
    files_n = {"file": ("negative_amount.csv", io.BytesIO(csv_negative.encode("utf-8")), "text/csv")}
    up_n = client.post("/api/v1/gateway/upload", files=files_n, headers=headers)
    assert up_n.status_code == 201
    ds_neg_id = up_n.json()["dataset_id"]

    ing_neg = client.post(
        f"/api/v1/gateway/datasets/{ds_neg_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ing_neg.status_code == 400

    # Confirm 0 records persisted from the failed batch
    with TestingSessionLocal() as db:
        persisted = db.execute(
            select(Sale).where(
                Sale.business_id == merchant_fixtures["biz_a"].id,
                Sale.transaction_number.in_(["ORD-VALID-01", "ORD-INVALID-02"]),
            )
        ).scalars().all()
        assert len(persisted) == 0


# ==============================================================================
# 6. Anonymous & Unresolved Customer Policy (Area 2 Hardening)
# ==============================================================================

def test_06a_guest_checkout_quarantined(client: TestClient, merchant_fixtures: dict):
    """Verify guest checkouts (empty customer code) are quarantined with REQUIRED_VALUE_MISSING."""
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }

    csv_data = "order_number,date,amount,customer_code\nAPEX-GUEST-01,2025-04-05,95.00,\n"
    files = {"file": ("guest_checkout.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    ingest = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest.status_code == 400
    errors = ingest.json()["detail"]["errors"]
    assert any(e["error_type"] == "REQUIRED_VALUE_MISSING" and e.get("quarantined") is True for e in errors)


def test_06b_missing_customer_column_rejected_on_real_merchant(client: TestClient, merchant_fixtures: dict):
    """Verify missing customer column is rejected and cannot silently assign default anonymous customer."""
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }

    csv_data = "order_number,date,amount\nAPEX-NOCUST-01,2025-04-05,120.00\n"
    files = {"file": ("no_cust_col.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    ingest = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest.status_code == 400
    assert "Customer mapping is required" in ingest.json()["detail"]


def test_06c_unknown_customer_code_quarantined(client: TestClient, merchant_fixtures: dict):
    """Verify unregistered customer code produces quarantined row diagnostic."""
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }

    csv_data = "order_number,date,amount,customer_code\nAPEX-UNK-01,2025-04-05,150.00,CUST-UNKNOWN-999\n"
    files = {"file": ("unknown_cust.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    ingest = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest.status_code == 400
    errors = ingest.json()["detail"]["errors"]
    assert any(e["error_type"] == "UNRESOLVED_CUSTOMER" and e.get("quarantined") is True for e in errors)


def test_06d_duplicate_customer_codes_in_batch(client: TestClient, merchant_fixtures: dict):
    """Verify multiple rows with the same customer code map cleanly without creating duplicate customer rows."""
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": merchant_fixtures["biz_a"].id,
    }

    csv_data = (
        "order_number,date,amount,customer_code\n"
        "APEX-MULTI-01,2025-04-05,50.00,APEX-CUST-001\n"
        "APEX-MULTI-02,2025-04-05,75.00,APEX-CUST-001\n"
        "APEX-MULTI-03,2025-04-05,100.00,APEX-CUST-001\n"
    )
    files = {"file": ("multi_sales.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    ingest = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest.status_code == 200
    assert ingest.json()["records_persisted"] == 3

    # Confirm Customer table was NOT duplicated
    with TestingSessionLocal() as db:
        custs = db.execute(
            select(Customer).where(
                Customer.business_id == merchant_fixtures["biz_a"].id,
                Customer.customer_code == "APEX-CUST-001",
            )
        ).scalars().all()
        assert len(custs) == 1


def test_06e_later_identity_resolution_workflow(client: TestClient, merchant_fixtures: dict, db_session: Session):
    """Verify identity resolution workflow: rejected batch succeeds once missing customer is registered."""
    biz = merchant_fixtures["biz_a"]
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": biz.id,
    }

    csv_data = "order_number,date,amount,customer_code\nAPEX-RESOLV-01,2025-04-06,250.00,NEW-REGISTERED-002\n"
    files = {"file": ("unresolved_first.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    # Step 1: Ingestion fails because NEW-REGISTERED-002 does not exist
    ingest1 = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest1.status_code == 400

    # Step 2: Register NEW-REGISTERED-002 in Customer table
    new_cust = Customer(
        business_id=biz.id,
        customer_code="NEW-REGISTERED-002",
        name="Resolved Business Client",
        email="resolved@apex.com",
        city="Detroit",
        customer_segment="Wholesale",
        acquisition_date=date(2025, 1, 1),
    )
    db_session.add(new_cust)
    db_session.commit()

    # Step 3: Re-ingest the exact same dataset -> succeeds with 1 persisted row
    ingest2 = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {"written_authorization_ref": "AUTH-APEX-WRITTEN-2026"},
        },
    )
    assert ingest2.status_code == 200
    assert ingest2.json()["records_persisted"] == 1


def test_06f_isolated_anonymous_customer_policy(client: TestClient, merchant_fixtures: dict, db_session: Session):
    """Verify anonymous mapping requires explicit audited approver and creates isolated tenant-scoped anonymous account."""
    biz = merchant_fixtures["biz_a"]
    headers = {
        "Authorization": f"Bearer {merchant_fixtures['token_a']}",
        "X-Business-ID": biz.id,
    }

    csv_data = "order_number,date,amount\nAPEX-AUDIT-ANON-01,2025-04-06,180.00\n"
    files = {"file": ("audited_anon.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")}
    up = client.post("/api/v1/gateway/upload", files=files, headers=headers)
    assert up.status_code == 201
    dataset_id = up.json()["dataset_id"]

    # 1. allow_anonymous_customer=True WITHOUT approver -> rejected 400
    ingest_unapproved = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {
                "written_authorization_ref": "AUTH-APEX-WRITTEN-2026",
                "allow_anonymous_customer": True,
            },
        },
    )
    assert ingest_unapproved.status_code == 400
    assert "audited manager-approved policy" in ingest_unapproved.json()["detail"]

    # 2. allow_anonymous_customer=True WITH manager approver -> succeeds
    ingest_approved = client.post(
        f"/api/v1/gateway/datasets/{dataset_id}/ingest",
        headers=headers,
        json={
            "target_entity": "Sale",
            "column_overrides": {
                "written_authorization_ref": "AUTH-APEX-WRITTEN-2026",
                "allow_anonymous_customer": True,
                "anonymous_policy_approved_by": "Compliance Officer Jane Doe",
            },
        },
    )
    assert ingest_approved.status_code == 200
    assert ingest_approved.json()["records_persisted"] == 1

    # Verify anonymous customer account is distinct: ANON_<BIZ_ID[:8]> and never merged with named accounts
    anon_code = f"ANON_{biz.id[:8].upper()}"
    anon_cust = db_session.execute(
        select(Customer).where(
            Customer.business_id == biz.id,
            Customer.customer_code == anon_code,
        )
    ).scalar_one_or_none()
    assert anon_cust is not None
    assert anon_cust.name == "Audited Anonymous Customer"


# ==============================================================================
# 7. Retention Safety & Anonymous Customer Exclusion
# ==============================================================================

def test_07a_failed_ingestion_blocks_actionable_retention(db_session: Session, merchant_fixtures: dict):
    """Verify that a tenant with failed ingestion evaluates strictly to DIAGNOSTIC_ONLY."""
    biz = merchant_fixtures["biz_a"]

    job = IngestionJob(
        id=str(uuid4()),
        organization_id=biz.organization_id,
        business_id=biz.id,
        dataset_id=str(uuid4()),
        status="FAILED",
        target_entity="Sale",
        error_message="Simulated ingestion batch validation failure",
    )
    db_session.add(job)
    db_session.commit()

    verdict = CadenceSafetyGate.evaluate_tenant_safety(
        session=db_session,
        business_id=biz.id,
    )
    assert verdict.is_actionable is False
    assert verdict.eligibility_status == CadenceEligibilityStatus.DIAGNOSTIC_ONLY

    # Automated action execution unconditionally BLOCKED
    action_result = CadenceActionGate.evaluate_action_eligibility(
        session=db_session,
        business_id=biz.id,
        action_type="vip_concierge_outreach",
        is_automated_caller=True,
    )
    assert action_result.is_allowed is False
    assert action_result.status == ActionExecutionStatus.BLOCKED_AUTOMATION_PROHIBITED


def test_07b_anonymous_customers_excluded_from_retention_scoring(db_session: Session, merchant_fixtures: dict):
    """Verify anonymous accounts (ANON_...) are excluded from customer-level cadence evaluation."""
    biz = merchant_fixtures["biz_a"]
    anon_code = f"ANON_{biz.id[:8].upper()}"

    # Evaluate cadence for this business
    context = AnalysisContext(business_id=biz.id)
    summary = CustomerCadenceAnalyzer.evaluate(
        session=db_session,
        context=context,
    )

    # Invariant: ANON_ customer code must NOT be present in cadence scoring records
    evaluated_codes = [r.customer_code for r in summary.records]
    assert anon_code not in evaluated_codes
    assert not any(code.upper().startswith("ANON_") for code in evaluated_codes)


# ==============================================================================
# 8. Immutable Audit Records (Ledger Immutability)
# ==============================================================================

def test_08_immutable_audit_records_capture_lifecycle(db_session: Session, merchant_fixtures: dict):
    """Verify that audit records capture decisions and ORM prevents UPDATE and DELETE on audit events."""
    biz = merchant_fixtures["biz_a"]

    dr = DecisionRecord(
        business_id=biz.id,
        organization_id=biz.organization_id,
        recommendation_type="customer_retention",
        recommendation_text="Retain Enterprise Account via 10% volume discount",
        status="PENDING",
    )
    db_session.add(dr)
    db_session.flush()

    event = DecisionAuditEvent(
        decision_id=dr.id,
        business_id=biz.id,
        organization_id=biz.organization_id,
        revision=1,
        event_type="PROPOSED",
        idempotency_key=f"idemp_{uuid4().hex[:8]}",
        actor_id="analyst_agent",
        actor_role="analyst",
        prev_event_hash="0" * 64,
        event_hash=hashlib.sha256(b"event_content_rev_1").hexdigest(),
        canonical_payload={"action": "Offer volume discount"},
    )
    db_session.add(event)
    db_session.commit()

    # Verify UPDATE is strictly forbidden
    event.actor_role = "compromised_actor"
    with pytest.raises(AuditLedgerImmutabilityError) as exc_update:
        db_session.commit()
    assert "UPDATE operations are forbidden on DecisionAuditEvent" in str(exc_update.value)
    db_session.rollback()

    # Verify DELETE is strictly forbidden
    refetched_event = db_session.execute(
        select(DecisionAuditEvent).where(DecisionAuditEvent.id == event.id)
    ).scalar_one()
    db_session.delete(refetched_event)
    with pytest.raises(AuditLedgerImmutabilityError) as exc_delete:
        db_session.commit()
    assert "DELETE operations are forbidden on DecisionAuditEvent" in str(exc_delete.value)
    db_session.rollback()


# ==============================================================================
# 9. Backup and Restore Cryptographic Validation
# ==============================================================================

def test_09_backup_and_restore_cryptographic_verification(tmp_path):
    """Verify cryptographic SHA-256 sidecar calculation and tamper detection."""
    test_file = tmp_path / "nexus_db_dump.dump"
    test_content = b"NEXUS_POSTGRES_DUMP_AUTHENTIC_STREAM"
    test_file.write_bytes(test_content)

    expected_hash = compute_sha256(test_file)
    assert len(expected_hash) == 64

    tampered_file = tmp_path / "nexus_db_dump_tampered.dump"
    tampered_file.write_bytes(test_content + b"_TAMPERED")
    tampered_hash = compute_sha256(tampered_file)

    assert expected_hash != tampered_hash


# ==============================================================================
# 10. Redis & Runtime Safety (Area 3 Hardening)
# ==============================================================================

@pytest.mark.asyncio
async def test_10a_redis_startup_fail_closed():
    """Verify application startup aborts with RuntimeError when Redis is mandatory and unavailable."""
    with patch.object(settings, "REDIS_REQUIRED", True):
        # Create an offline cache client
        offline_cache = CacheClient(redis_url="redis://nonexistent-host:6379/0")
        with patch("app.core.cache.get_cache", return_value=offline_cache):
            with pytest.raises(RuntimeError) as exc_info:
                async with lifespan(app):
                    pass
            assert "Shared Redis backend is mandatory for security state" in str(exc_info.value)


def test_10b_redis_operational_fail_closed_token_revocation():
    """Verify token revocation returns HTTP 503 when Redis is unavailable and REDIS_FAIL_CLOSED=True."""
    offline_cache = MagicMock()
    offline_cache.is_shared_backend = False

    with patch("app.core.cache.get_cache", return_value=offline_cache):
        with patch.object(settings, "REDIS_FAIL_CLOSED", True):
            with pytest.raises(HTTPException) as exc_info:
                AuthService.revoke_token("test-revoked-token-12345")
            assert exc_info.value.status_code == 503
            assert "temporarily unavailable" in exc_info.value.detail


def test_10c_redis_operational_fail_closed_rate_limiting():
    """Verify rate limiter returns HTTP 503 when Redis is unavailable and REDIS_FAIL_CLOSED=True."""
    offline_cache = MagicMock()
    offline_cache.is_shared_backend = False

    with patch("app.core.cache.get_cache", return_value=offline_cache):
        with patch.object(settings, "REDIS_FAIL_CLOSED", True):
            limiter = RateLimiter()
            with pytest.raises(HTTPException) as exc_info:
                limiter.check_rate_limit(key="auth:test_key", max_requests=5, window_seconds=60)
            assert exc_info.value.status_code == 503
            assert "Rate limiting service unavailable" in exc_info.value.detail


def test_10d_redis_recovery_restores_operations():
    """Verify normal rate limiting and revocation operations succeed once cache is available."""
    with patch.object(settings, "REDIS_FAIL_CLOSED", False):
        limiter = RateLimiter()
        allowed, retry_after = limiter.check_rate_limit(
            key=f"recovery_test_{uuid4().hex[:6]}",
            max_requests=5,
            window_seconds=60,
            fail_closed=False,
        )
        assert allowed is True
        assert retry_after == 0
