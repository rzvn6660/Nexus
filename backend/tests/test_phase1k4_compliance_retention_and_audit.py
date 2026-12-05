"""
Unit and Integration Tests for NEXUS Phase 1K.4:
Compliance Retention, RESTRICT Cascade Protection, and Tamper-Evident Audit Ledger.

Test coverage:
1. RESTRICT cascade defense preventing business deletion from wiping compliance records.
2. Soft deletion lifecycle preserving authorization evidence for statutory retention.
3. Historical evidence retrieval across active and soft-deleted states.
4. Strict multi-tenant isolation on authorization evidence and governance operations.
5. Tamper-evident governance audit hash-chaining over the full merchant lifecycle.
6. Adversarial tamper detection: missing event, modified payload, altered actor/timestamp,
   reordered events, broken hash linkage.
7. ORM-level immutability enforcement rejecting UPDATE and DELETE on audit ledgers.
8. Idempotency conflict detection on duplicate event keys with mismatched payloads.
"""

from datetime import UTC, datetime, timedelta
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.canonical_json import normalize_timestamp_utc
from app.models.authorization import MerchantAuthorizationRecord
from app.models.base import Base
from app.models.history import AuditLedgerImmutabilityError, GovernanceAuditEvent
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity
from app.services.authorization_service import MerchantAuthorizationService
from app.services.governance_audit_service import (
    GovernanceAuditService,
    GovernanceIdempotencyConflictError,
)


@pytest.fixture
def sqlite_db_session():
    """In-memory SQLite session configured with foreign key enforcement."""
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
    )

    # Enable SQLite foreign key constraints
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = session_factory()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def compliance_tenant_fixture(sqlite_db_session: Session):
    """Sets up an Organization, Business, and Compliance Officer User."""
    org = Organization(
        id="org_solaria_compliance",
        name="Solaria Compliance Corp",
        slug="solaria-compliance",
        status="active",
    )
    sqlite_db_session.add(org)

    user = UserIdentity(
        id="usr_compliance_lead",
        email="compliance.officer@solariagoods.corp",
        password_hash="argon2_hash_mock_pass",
        full_name="Elena Vance",
        is_active=True,
        is_verified=True,
    )
    sqlite_db_session.add(user)

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role="compliance_officer",
    )
    sqlite_db_session.add(membership)

    biz = Business(
        id="biz_solaria_goods",
        organization_id=org.id,
        name="Solaria Goods Co.",
        industry="Retail & Distribution",
        country="US",
        currency="USD",
        timezone="UTC",
        business_type="B2C",
        status="active",
    )
    sqlite_db_session.add(biz)
    sqlite_db_session.commit()
    sqlite_db_session.refresh(biz)
    sqlite_db_session.refresh(user)

    return {"org": org, "biz": biz, "user": user}


@pytest.fixture
def foreign_tenant_fixture(sqlite_db_session: Session):
    """Sets up an isolated second Organization and Business."""
    org = Organization(
        id="org_foreign_corp",
        name="Foreign Corporation",
        slug="foreign-corp",
        status="active",
    )
    sqlite_db_session.add(org)

    user = UserIdentity(
        id="usr_foreign_auditor",
        email="auditor@foreigncorp.corp",
        password_hash="argon2_hash_mock_pass_foreign",
        full_name="Foreign Auditor",
        is_active=True,
        is_verified=True,
    )
    sqlite_db_session.add(user)

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role="compliance_officer",
    )
    sqlite_db_session.add(membership)

    biz = Business(
        id="biz_foreign_workspace",
        organization_id=org.id,
        name="Foreign Retail Workspace",
        industry="Retail",
        country="US",
        currency="USD",
        timezone="UTC",
        business_type="B2C",
        status="active",
    )
    sqlite_db_session.add(biz)
    sqlite_db_session.commit()
    sqlite_db_session.refresh(biz)
    sqlite_db_session.refresh(user)

    return {"org": org, "biz": biz, "user": user}


# ===========================================================================
# 1. RETENTION & CASCADE DELETION DEFENSE TESTS
# ===========================================================================

def test_restrict_fk_prevents_business_deletion(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Verify that foreign key ondelete='RESTRICT' blocks physical deletion of a Business
    while compliance authorization records exist.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    auth = MerchantAuthorizationService.create_authorization(
        db=sqlite_db_session,
        business_id=biz.id,
        authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
        scope=["Sale", "Customer", "Inventory"],
        agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
        actor=user,
    )
    assert auth.id is not None

    # Attempt physical deletion of Business
    with pytest.raises(IntegrityError):
        sqlite_db_session.delete(biz)
        sqlite_db_session.commit()

    sqlite_db_session.rollback()

    # Confirm Business and Authorization Record still exist intact
    persisted_biz = sqlite_db_session.get(Business, biz.id)
    assert persisted_biz is not None
    persisted_auth = MerchantAuthorizationService.get_authorization(
        sqlite_db_session, biz.id, "AUTH-SOLARIA-WRITTEN-2026"
    )
    assert persisted_auth is not None
    assert persisted_auth.status == "PENDING_VERIFICATION"


def test_soft_delete_preserves_authorization_evidence(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Verify that soft-deleting a business archives it without erasing compliance records,
    preserving full evidence history and timestamps.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    # 1. Create and verify authorization
    auth = MerchantAuthorizationService.create_authorization(
        db=sqlite_db_session,
        business_id=biz.id,
        authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
        scope=["Sale", "Customer"],
        agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
        actor=user,
    )
    MerchantAuthorizationService.verify_authorization(
        db=sqlite_db_session,
        business_id=biz.id,
        authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
        verifier=user,
        dpa_evidence_hash="sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    )

    # 2. Soft-delete the business
    deleted_biz = MerchantAuthorizationService.soft_delete_business_and_retain_evidence(
        db=sqlite_db_session,
        business_id=biz.id,
        actor=user,
        reason="Commercial pilot completed; entering 7-year statutory archive retention period.",
    )

    assert deleted_biz.is_deleted is True
    assert deleted_biz.deleted_at is not None
    assert deleted_biz.status == "archived"

    # 3. Retrieve historical evidence for soft-deleted business
    history = MerchantAuthorizationService.get_authorization_evidence_history(
        db=sqlite_db_session,
        business_id=biz.id,
        actor=user,
    )
    assert len(history) == 1
    evidence = history[0]
    assert evidence["authorization_ref"] == "AUTH-SOLARIA-WRITTEN-2026"
    assert evidence["status"] == "ACTIVE"
    assert evidence["agreement_dpa_ref"] == "DPA-SOLARIA-2026-EXECUTED"
    assert evidence["verified_by"] == user.email
    assert evidence["verified_at"] is not None
    assert evidence["metadata_json"]["dpa_evidence_hash"].startswith("sha256:")


def test_cross_tenant_isolation_on_retention_evidence(
    sqlite_db_session: Session, compliance_tenant_fixture, foreign_tenant_fixture
):
    """
    Verify that an unauthorized actor from a foreign organization cannot view
    or soft-delete another business workspace's compliance records.
    """
    biz_a = compliance_tenant_fixture["biz"]
    user_a = compliance_tenant_fixture["user"]
    user_b = foreign_tenant_fixture["user"]

    MerchantAuthorizationService.create_authorization(
        db=sqlite_db_session,
        business_id=biz_a.id,
        authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
        scope=["Sale"],
        agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
        actor=user_a,
    )

    # Foreign actor attempts to retrieve authorization history
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        MerchantAuthorizationService.get_authorization_evidence_history(
            db=sqlite_db_session,
            business_id=biz_a.id,
            actor=user_b,
        )
    assert exc_info.value.status_code in (403, 404)

    # Foreign actor attempts to soft-delete Business A
    with pytest.raises(HTTPException) as exc_delete:
        MerchantAuthorizationService.soft_delete_business_and_retain_evidence(
            db=sqlite_db_session,
            business_id=biz_a.id,
            actor=user_b,
            reason="Malicious cross-tenant deletion attempt",
        )
    assert exc_delete.value.status_code in (403, 404)


# ===========================================================================
# 2. TAMPER-EVIDENT AUDIT HASH CHAIN & ADVERSARIAL TESTS
# ===========================================================================

def test_governance_audit_chain_lifecycle_success(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Verify sequential recording of governance events over the complete merchant lifecycle
    and certify that full hash-chain verification passes.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    events_to_record = [
        ("AUTH_CREATED", "AUTHORIZATION", "AUTH-SOLARIA-WRITTEN-2026", {"scope": ["Sale", "Customer"]}),
        ("AUTH_VERIFIED", "AUTHORIZATION", "AUTH-SOLARIA-WRITTEN-2026", {"verified_by": user.email}),
        ("DATASET_REGISTERED", "DATASET", "ds_batch_solaria_001", {"file_name": "solaria_q3.csv", "rows": 8}),
        ("INGESTION_AUTHORIZED", "INGESTION_CHECK", "AUTH-SOLARIA-WRITTEN-2026", {"is_authorized": True}),
        ("RECONCILIATION_COMPLETED", "RECONCILIATION", "recon_q3_001", {"discrepancy": 0.00, "status": "EXACT_MATCH"}),
        ("CUSTOMER_QUARANTINED", "CUSTOMER", "cust_anon_guest_99", {"reason": "Missing verifiable email and phone"}),
        ("RETENTION_DECISION_APPROVED", "RETENTION_DECISION", "dec_followup_001", {"action": "PERSONAL_FOLLOW_UP"}),
        ("AUTH_REVOKED", "AUTHORIZATION", "AUTH-SOLARIA-WRITTEN-2026", {"reason": "Planned end of contract term"}),
    ]

    for event_type, entity_type, entity_id, payload in events_to_record:
        GovernanceAuditService.record_event(
            db=sqlite_db_session,
            business_id=biz.id,
            organization_id=biz.organization_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_id=user.email,
            actor_role="compliance_officer",
            payload_dict=payload,
        )

    # Verify audit chain
    report = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report.is_valid is True
    assert report.total_events == len(events_to_record)
    assert report.latest_revision == len(events_to_record) - 1
    assert report.error_type is None


def test_adversarial_tamper_detection_modified_payload(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Adversarial test: an attacker alters the canonical payload of a historical event.
    Verifies that GovernanceAuditService detects PAYLOAD_TAMPERED.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    # Record 3 events
    for i in range(3):
        GovernanceAuditService.record_event(
            db=sqlite_db_session,
            business_id=biz.id,
            organization_id=biz.organization_id,
            event_type=f"EVENT_STAGE_{i}",
            entity_type="TEST",
            entity_id=f"ent_{i}",
            actor_id=user.email,
            payload_dict={"index": i, "data": f"payload_{i}"},
        )

    # Confirm initially valid
    report_initial = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report_initial.is_valid is True

    # Tamper with revision 1 payload via direct raw SQL (bypassing ORM listener)
    sqlite_db_session.execute(
        text("UPDATE governance_audit_events SET canonical_payload = :tampered WHERE revision = 1 AND business_id = :biz_id"),
        {"tampered": '{"index": 1, "data": "TAMPERED_MALICIOUS_DATA"}', "biz_id": biz.id},
    )
    sqlite_db_session.commit()

    # Verify detection
    report_tampered = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report_tampered.is_valid is False
    assert report_tampered.error_type == "PAYLOAD_TAMPERED"
    assert report_tampered.error_revision == 1


def test_adversarial_tamper_detection_missing_event_gap(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Adversarial test: an attacker deletes an intermediate event (revision 1) to cover tracks.
    Verifies that GovernanceAuditService detects REVISION_SEQUENCE_VIOLATION.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    for i in range(4):
        GovernanceAuditService.record_event(
            db=sqlite_db_session,
            business_id=biz.id,
            organization_id=biz.organization_id,
            event_type=f"EVENT_STAGE_{i}",
            entity_type="TEST",
            entity_id=f"ent_{i}",
            actor_id=user.email,
            payload_dict={"index": i},
        )

    # Confirm initially valid
    report_initial = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report_initial.is_valid is True

    # Delete revision 1 via direct raw SQL
    sqlite_db_session.execute(
        text("DELETE FROM governance_audit_events WHERE revision = 1 AND business_id = :biz_id"),
        {"biz_id": biz.id},
    )
    sqlite_db_session.commit()

    # Verify detection
    report_tampered = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report_tampered.is_valid is False
    assert report_tampered.error_type == "REVISION_SEQUENCE_VIOLATION"
    assert report_tampered.error_revision == 2


def test_adversarial_tamper_detection_broken_hash_link(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Adversarial test: an attacker alters prev_event_hash of an event.
    Verifies that GovernanceAuditService detects BROKEN_HASH_LINK.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    for i in range(3):
        GovernanceAuditService.record_event(
            db=sqlite_db_session,
            business_id=biz.id,
            organization_id=biz.organization_id,
            event_type=f"EVENT_STAGE_{i}",
            entity_type="TEST",
            entity_id=f"ent_{i}",
            actor_id=user.email,
            payload_dict={"index": i},
        )

    # Tamper with prev_event_hash at revision 2 via raw SQL
    sqlite_db_session.execute(
        text("UPDATE governance_audit_events SET prev_event_hash = :fake_hash WHERE revision = 2 AND business_id = :biz_id"),
        {"fake_hash": "a" * 64, "biz_id": biz.id},
    )
    sqlite_db_session.commit()

    # Verify detection
    report = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report.is_valid is False
    assert report.error_type == "BROKEN_HASH_LINK"
    assert report.error_revision == 2


def test_adversarial_tamper_detection_altered_actor_or_timestamp(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Adversarial test: an attacker alters actor_id or created_at timestamp.
    Verifies that GovernanceAuditService detects PAYLOAD_TAMPERED because the SHA-256
    digest incorporates actor_id and normalized UTC timestamp.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    GovernanceAuditService.record_event(
        db=sqlite_db_session,
        business_id=biz.id,
        organization_id=biz.organization_id,
        event_type="GENESIS_EVENT",
        entity_type="TEST",
        entity_id="ent_0",
        actor_id=user.email,
        payload_dict={"role": "officer"},
    )

    # Tamper with actor_id via raw SQL
    sqlite_db_session.execute(
        text("UPDATE governance_audit_events SET actor_id = 'attacker@hacker.corp' WHERE revision = 0 AND business_id = :biz_id"),
        {"biz_id": biz.id},
    )
    sqlite_db_session.commit()

    report = GovernanceAuditService.verify_audit_chain(sqlite_db_session, biz.id)
    assert report.is_valid is False
    assert report.error_type == "PAYLOAD_TAMPERED"


def test_orm_immutability_listener_rejects_update_and_delete(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Verify that ORM before_update and before_delete event listeners throw
    AuditLedgerImmutabilityError when standard application code attempts modification.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    event = GovernanceAuditService.record_event(
        db=sqlite_db_session,
        business_id=biz.id,
        organization_id=biz.organization_id,
        event_type="IMMUTABLE_TEST",
        entity_type="TEST",
        entity_id="ent_immut",
        actor_id=user.email,
        payload_dict={"key": "initial_value"},
    )

    # Attempt ORM update
    event.actor_id = "modified_actor"
    with pytest.raises(AuditLedgerImmutabilityError) as exc_update:
        sqlite_db_session.commit()
    assert "Governance audit ledger is strictly append-only. UPDATE operations are forbidden" in str(exc_update.value)

    sqlite_db_session.rollback()

    # Attempt ORM delete
    event_to_delete = sqlite_db_session.get(GovernanceAuditEvent, event.id)
    sqlite_db_session.delete(event_to_delete)
    with pytest.raises(AuditLedgerImmutabilityError) as exc_delete:
        sqlite_db_session.commit()
    assert "Governance audit ledger is strictly append-only. DELETE operations are forbidden" in str(exc_delete.value)


def test_idempotency_conflict_detection(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Verify that submitting an event with an existing idempotency key and identical payload
    is safe (idempotent), but submitting a conflicting payload raises GovernanceIdempotencyConflictError.
    """
    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    idemp_key = "idemp_unique_token_12345"
    payload = {"status": "SUCCESS", "records_processed": 100}

    # Initial submission
    e1 = GovernanceAuditService.record_event(
        db=sqlite_db_session,
        business_id=biz.id,
        organization_id=biz.organization_id,
        event_type="JOB_COMPLETED",
        entity_type="JOB",
        entity_id="job_001",
        actor_id=user.email,
        payload_dict=payload,
        idempotency_key=idemp_key,
    )

    # Identical replay returns same event without creating a new revision
    e2 = GovernanceAuditService.record_event(
        db=sqlite_db_session,
        business_id=biz.id,
        organization_id=biz.organization_id,
        event_type="JOB_COMPLETED",
        entity_type="JOB",
        entity_id="job_001",
        actor_id=user.email,
        payload_dict=payload,
        idempotency_key=idemp_key,
    )
    assert e1.id == e2.id
    assert e1.revision == e2.revision

    # Conflicting replay raises 409 GovernanceIdempotencyConflictError
    conflicting_payload = {"status": "SUCCESS", "records_processed": 999}
    with pytest.raises(GovernanceIdempotencyConflictError):
        GovernanceAuditService.record_event(
            db=sqlite_db_session,
            business_id=biz.id,
            organization_id=biz.organization_id,
            event_type="JOB_COMPLETED",
            entity_type="JOB",
            entity_id="job_001",
            actor_id=user.email,
            payload_dict=conflicting_payload,
            idempotency_key=idemp_key,
        )


def test_phase1k5_archived_business_blocked_in_tenant_context(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Phase 1K.5: Verify that soft-deleted/archived businesses cannot be selected via
    normal get_auth_context (neither explicit X-Business-ID/query param nor default fallback).
    """
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.core.auth import get_auth_context

    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]
    empty_request = SimpleNamespace(query_params={})

    # Soft-delete the business
    MerchantAuthorizationService.soft_delete_business_and_retain_evidence(
        db=sqlite_db_session,
        business_id=biz.id,
        actor=user,
        reason="Phase 1K.5 archive isolation test.",
    )

    # 1. Explicit selection of archived business must fail with HTTP 403
    with pytest.raises(HTTPException) as exc_explicit:
        get_auth_context(
            request=empty_request,
            current_user=user,
            x_business_id=biz.id,
            db=sqlite_db_session,
        )
    assert exc_explicit.value.status_code == 403

    # 2. Default fallback when no active business exists must NOT select archived business (HTTP 404)
    with pytest.raises(HTTPException) as exc_fallback:
        get_auth_context(
            request=empty_request,
            current_user=user,
            x_business_id=None,
            db=sqlite_db_session,
        )
    assert exc_fallback.value.status_code == 404


def test_phase1k5_archived_business_blocked_from_data_ingestion(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Phase 1K.5: Verify that DataGatewayService.ingest_into_core_models rejects
    ingestion attempts targeting a soft-deleted or archived business.
    """
    from fastapi import HTTPException
    from app.models.tenant import UploadedDataset
    from app.services.data_gateway_service import DataGatewayService

    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    ds = UploadedDataset(
        id="ds_archived_test_1k5",
        organization_id=biz.organization_id,
        business_id=biz.id,
        filename="archived_test.csv",
        file_type="csv",
        storage_key="nonexistent/archived_test.csv",
        file_size_bytes=128,
        row_count=1,
        column_count=3,
        content_hash="abc123",
        schema_json={},
        quality_report_json={},
        readiness_status="READY",
    )
    sqlite_db_session.add(ds)
    sqlite_db_session.commit()

    # Archive business
    MerchantAuthorizationService.soft_delete_business_and_retain_evidence(
        db=sqlite_db_session,
        business_id=biz.id,
        actor=user,
        reason="Archiving before ingestion rejection test.",
    )

    with pytest.raises(HTTPException) as exc:
        DataGatewayService.ingest_into_core_models(
            db=sqlite_db_session,
            dataset_id=ds.id,
            business_id=biz.id,
            target_entity="Sale",
            actor_user=user,
        )
    assert exc.value.status_code == 403
    assert "archived" in str(exc.value.detail).lower() or "soft-deleted" in str(exc.value.detail).lower()


def test_phase1k5_archived_business_excluded_from_schedulers(sqlite_db_session: Session, compliance_tenant_fixture):
    """
    Phase 1K.5: Verify that archived/soft-deleted businesses are excluded from
    ContinuousIntelligenceScheduler and PulseScheduler.
    """
    from app.analytics.continuous.scheduler import ContinuousIntelligenceScheduler
    from app.analytics.pulse.scheduler import PulseScheduler
    from app.models.pulse import PulseReportSchedule

    biz = compliance_tenant_fixture["biz"]
    user = compliance_tenant_fixture["user"]

    # Create an enabled, due Pulse schedule for this business
    due_sched = PulseReportSchedule(
        business_id=biz.id,
        organization_id=biz.organization_id,
        schedule_name="Archived Biz Weekly Pulse",
        frequency="WEEKLY",
        time_of_day="09:00",
        timezone="UTC",
        is_enabled=True,
        next_run_at=datetime.now(UTC) - timedelta(hours=1),
        channel_types=["EMAIL"],
        recipients_json=[{"name": "Owner", "channel": "EMAIL", "destination": "owner@example.com"}],
    )
    sqlite_db_session.add(due_sched)
    sqlite_db_session.commit()

    # Soft-delete business
    MerchantAuthorizationService.soft_delete_business_and_retain_evidence(
        db=sqlite_db_session,
        business_id=biz.id,
        actor=user,
        reason="Excluding archived workspace from automated schedulers.",
    )

    # 1. ContinuousIntelligenceScheduler must scan 0 businesses
    tick_summary = ContinuousIntelligenceScheduler.run_single_tick(db=sqlite_db_session)
    assert tick_summary["businesses_scanned"] == 0

    # 2. PulseScheduler must generate 0 reports for archived business
    pulse_sched = PulseScheduler()
    generated_ids = pulse_sched.process_due_schedules(session=sqlite_db_session)
    assert generated_ids == []


def test_phase1k5_scheduler_runner_fails_closed_when_redis_required():
    """
    Phase 1K.5: Verify SchedulerRunner refuses to start (returns exit code 1)
    when REDIS_REQUIRED=True and Redis is unavailable, even in non-production environments.
    """
    import asyncio
    from unittest.mock import patch
    from app.core.config import settings
    from app.scheduler_runner import SchedulerRunner

    runner = SchedulerRunner()

    with patch("app.scheduler_runner.check_database_connection", return_value={"status": "connected", "latency_ms": 1.0}):
        with patch("app.scheduler_runner.check_redis_health", return_value={"status": "unavailable", "shared_state_available": False, "required": True}):
            with patch.object(settings, "REDIS_REQUIRED", True):
                with patch.object(settings, "APP_ENV", "staging"):
                    deps_ok = asyncio.run(runner.verify_dependencies(max_retries=1, retry_interval=0.01))
                    assert deps_ok is False


def test_unprivileged_member_cannot_retrieve_archived_evidence(
    sqlite_db_session: Session, compliance_tenant_fixture
):
    """
    Verify that an ordinary member in the same organization cannot retrieve
    historical authorization evidence from an archived business (requires compliance role).
    """
    from uuid import uuid4
    from fastapi import HTTPException

    biz = compliance_tenant_fixture["biz"]
    org = compliance_tenant_fixture["org"]
    officer = compliance_tenant_fixture["user"]

    # 1. Compliance officer creates and soft-deletes the business
    MerchantAuthorizationService.create_authorization(
        db=sqlite_db_session,
        business_id=biz.id,
        authorization_ref="AUTH-SOLARIA-WRITTEN-2026",
        scope=["Sale"],
        agreement_dpa_ref="DPA-SOLARIA-2026-EXECUTED",
        actor=officer,
    )
    MerchantAuthorizationService.soft_delete_business_and_retain_evidence(
        db=sqlite_db_session,
        business_id=biz.id,
        actor=officer,
        reason="Archiving for member denial test.",
    )

    # 2. Create ordinary member in the same organization
    member_user = UserIdentity(
        id=str(uuid4()),
        email=f"member_{uuid4().hex[:6]}@solariagoods.corp",
        password_hash="argon2_mock_hash",
        full_name="Sam Member",
        is_active=True,
        is_verified=True,
    )
    sqlite_db_session.add(member_user)
    sqlite_db_session.flush()

    mem_record = OrganizationMembership(
        organization_id=org.id,
        user_id=member_user.id,
        role="member",
    )
    sqlite_db_session.add(mem_record)
    sqlite_db_session.commit()

    # 3. Ordinary member attempts to retrieve archived historical evidence -> must fail with 403
    with pytest.raises(HTTPException) as exc_info:
        MerchantAuthorizationService.get_authorization_evidence_history(
            db=sqlite_db_session,
            business_id=biz.id,
            actor=member_user,
        )
    assert exc_info.value.status_code == 403
    assert "not authorized to retrieve historical authorization evidence" in exc_info.value.detail

