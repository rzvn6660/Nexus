"""
Governance Audit Service for NEXUS Phase 1K.4.

Provides an append-only, cryptographically hash-chained audit ledger for merchant
governance, data ingestion certification, cross-source reconciliation, customer quarantine,
and human-in-the-loop retention approvals.

Enforces:
1. Multi-tenant isolation: strictly scoped to business_id and organization_id.
2. Cryptographic hash-chaining: SHA-256 over RFC 8785 canonical JSON bytes.
3. Strictly monotonic revision sequencing: 0, 1, 2, ...
4. Concurrency safety: row-level locking with graceful collision handling.
5. Idempotent submission with payload-mismatch conflict detection.
6. Comprehensive chain verification detecting missing, altered, reordered, or deleted events.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.analytics.outcome.schemas import AuditChainVerificationReport
from app.core.canonical_json import jcs_rfc8785_serialize, normalize_timestamp_utc
from app.models.history import GovernanceAuditEvent

logger = logging.getLogger(__name__)


class GovernanceIdempotencyConflictError(HTTPException):
    """Raised when an idempotency key is reused with a conflicting payload."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)


class GovernanceAuditService:
    """Service governing persistent append-only tamper-evident audit ledgers."""

    GENESIS_PREV_HASH: str = "0" * 64

    @staticmethod
    def _compute_event_hash(
        business_id: str,
        prev_hash: str,
        revision: int,
        event_type: str,
        actor_id: str,
        timestamp_iso: str,
        payload_dict: dict[str, Any],
        organization_id: str = "",
        entity_type: str = "",
        entity_id: str = "",
        actor_role: str = "",
    ) -> tuple[str, bytes]:
        """Compute RFC 8785 canonical bytes and SHA-256 event digest over all audit envelope fields."""
        canonical_bytes = jcs_rfc8785_serialize(payload_dict)
        digest_input = (
            f"{prev_hash}:{business_id}:{organization_id}:{revision}:{event_type}:"
            f"{entity_type}:{entity_id}:{actor_id}:{actor_role}:"
            f"{timestamp_iso}:{canonical_bytes.decode('utf-8')}"
        )
        event_hash = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
        return event_hash, canonical_bytes

    @classmethod
    def record_event(
        cls,
        db: Session,
        business_id: str,
        organization_id: str,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor_id: str,
        actor_role: str = "compliance_officer",
        payload_dict: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        auto_commit: bool = True,
    ) -> GovernanceAuditEvent:
        """
        Append a new cryptographically chained governance audit event.

        Guarantees:
        - Scoped strictly to business_id.
        - Next sequential revision linked to latest event_hash.
        - RFC 8785 canonical serialization over complete audit envelope.
        - Idempotency with conflict detection.
        - Supports atomic single-transaction commits via `auto_commit=False`.
        """
        payload = payload_dict or {}
        idemp_key = idempotency_key or f"gov_{business_id}_{event_type}_{entity_id}_{uuid4().hex[:12]}"

        # Check existing idempotency
        existing = db.execute(
            select(GovernanceAuditEvent).where(
                GovernanceAuditEvent.business_id == business_id,
                GovernanceAuditEvent.idempotency_key == idemp_key,
            )
        ).scalar_one_or_none()

        if existing:
            # Compare payloads
            if existing.canonical_payload != payload:
                raise GovernanceIdempotencyConflictError(
                    f"Idempotency conflict: key '{idemp_key}' previously recorded with conflicting payload."
                )
            return existing

        # Serialize concurrent per-business audit appends on PostgreSQL so that
        # READ COMMITTED SELECT ... ORDER BY revision DESC LIMIT 1 FOR UPDATE
        # never observes a stale tip revision and raises UniqueViolation.
        if db.bind and db.bind.dialect.name == "postgresql":
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                {"lock_key": f"gov_audit:{business_id}"},
            )

        # Determine next revision and predecessor hash (serialized via pg_advisory_xact_lock above;
        # avoid FOR UPDATE so append-only runtime roles without UPDATE privilege can append cleanly)
        stmt = (
            select(GovernanceAuditEvent)
            .where(GovernanceAuditEvent.business_id == business_id)
            .order_by(GovernanceAuditEvent.revision.desc())
            .limit(1)
        )

        latest = db.execute(stmt).scalar_one_or_none()

        if latest is None:
            next_revision = 0
            prev_hash = cls.GENESIS_PREV_HASH
        else:
            next_revision = latest.revision + 1
            prev_hash = latest.event_hash

        now_utc = datetime.now(UTC)
        timestamp_iso = normalize_timestamp_utc(now_utc)

        event_hash, _ = cls._compute_event_hash(
            business_id=business_id,
            prev_hash=prev_hash,
            revision=next_revision,
            event_type=event_type,
            actor_id=actor_id,
            timestamp_iso=timestamp_iso,
            payload_dict=payload,
            organization_id=organization_id,
            entity_type=entity_type,
            entity_id=str(entity_id),
            actor_role=actor_role,
        )

        event = GovernanceAuditEvent(
            business_id=business_id,
            organization_id=organization_id,
            revision=next_revision,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=str(entity_id),
            idempotency_key=idemp_key,
            actor_id=actor_id,
            actor_role=actor_role,
            prev_event_hash=prev_hash,
            event_hash=event_hash,
            canonical_payload=payload,
            created_at=now_utc,
        )
        db.add(event)
        if auto_commit:
            db.commit()
            db.refresh(event)
        else:
            db.flush()

        logger.info(
            "Governance audit event recorded: biz=%s rev=%d type=%s hash=%s",
            business_id,
            next_revision,
            event_type,
            event_hash[:16],
        )
        return event

    @classmethod
    def verify_audit_chain(
        cls,
        db: Session,
        business_id: str,
    ) -> AuditChainVerificationReport:
        """
        Verify cryptographic integrity, revision sequence, and immutability of the audit chain.

        Detects:
        - Revision sequence gaps or reordering (missing/skipped events).
        - Broken cryptographic hash linkage (prev_event_hash mismatch).
        - Payload, actor, or timestamp tampering (recomputed hash mismatch).
        """
        events = db.execute(
            select(GovernanceAuditEvent)
            .where(GovernanceAuditEvent.business_id == business_id)
            .order_by(GovernanceAuditEvent.revision.asc())
        ).scalars().all()

        if not events:
            return AuditChainVerificationReport(
                decision_id=0,
                is_valid=False,
                total_events=0,
                latest_revision=-1,
                error_type="EMPTY_AUDIT_CHAIN",
                details=f"No governance audit events found for business '{business_id}'.",
            )

        expected_prev_hash = cls.GENESIS_PREV_HASH

        for idx, event in enumerate(events):
            # 1. Revision ordering and continuity
            if event.revision != idx:
                return AuditChainVerificationReport(
                    decision_id=0,
                    is_valid=False,
                    total_events=len(events),
                    latest_revision=events[-1].revision,
                    error_type="REVISION_SEQUENCE_VIOLATION",
                    error_revision=event.revision,
                    details=(
                        f"Sequence gap detected: expected revision {idx} at position {idx}, "
                        f"but found revision {event.revision}."
                    ),
                )

            # 2. Hash link verification
            if event.prev_event_hash != expected_prev_hash:
                return AuditChainVerificationReport(
                    decision_id=0,
                    is_valid=False,
                    total_events=len(events),
                    latest_revision=events[-1].revision,
                    error_type="BROKEN_HASH_LINK",
                    error_revision=event.revision,
                    details=(
                        f"Hash chain broken at revision {event.revision}: "
                        f"prev_event_hash '{event.prev_event_hash[:16]}...' does not match predecessor."
                    ),
                )

            # 3. Payload & envelope integrity and hash recalculation
            timestamp_iso = normalize_timestamp_utc(event.created_at)
            recomputed_hash, _ = cls._compute_event_hash(
                business_id=event.business_id,
                prev_hash=event.prev_event_hash,
                revision=event.revision,
                event_type=event.event_type,
                actor_id=event.actor_id,
                timestamp_iso=timestamp_iso,
                payload_dict=event.canonical_payload,
                organization_id=event.organization_id,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                actor_role=event.actor_role,
            )

            if event.event_hash != recomputed_hash:
                return AuditChainVerificationReport(
                    decision_id=0,
                    is_valid=False,
                    total_events=len(events),
                    latest_revision=events[-1].revision,
                    error_type="PAYLOAD_TAMPERED",
                    error_revision=event.revision,
                    details=(
                        f"Tampering detected at revision {event.revision}: "
                        f"stored hash does not match canonical re-hash."
                    ),
                )

            expected_prev_hash = event.event_hash

        return AuditChainVerificationReport(
            decision_id=0,
            is_valid=True,
            total_events=len(events),
            latest_revision=events[-1].revision,
            details="All governance audit events cryptographically verified with unbroken hash-chain integrity.",
        )

    @classmethod
    def export_signed_checkpoint(
        cls,
        db: Session,
        business_id: str,
        signing_secret: str,
    ) -> dict[str, Any]:
        """
        Export an HMAC-SHA256–signed external checkpoint for the tenant's verified audit tip.

        Allows independent detection of full-table rewrites or truncations even by a
        privileged DBA when checkpoints are archived externally (e.g., offline read-only
        storage, independent Git/WORM bucket, or RFC 3161 TSA).
        """
        clean_secret = (signing_secret or "").strip()
        if len(clean_secret) < 32:
            raise ValueError("Checkpoint signing secret must be at least 32 characters.")

        report = cls.verify_audit_chain(db=db, business_id=business_id)
        if not report.is_valid:
            raise ValueError(
                f"Refusing to sign checkpoint for invalid audit chain: {report.error_type} — {report.details}"
            )

        tip = db.execute(
            select(GovernanceAuditEvent)
            .where(GovernanceAuditEvent.business_id == business_id)
            .order_by(GovernanceAuditEvent.revision.desc())
            .limit(1)
        ).scalar_one()

        checkpoint_body = {
            "business_id": business_id,
            "organization_id": tip.organization_id,
            "latest_revision": tip.revision,
            "total_events": report.total_events,
            "tip_event_hash": tip.event_hash,
            "tip_created_at": normalize_timestamp_utc(tip.created_at),
            "exported_at": normalize_timestamp_utc(datetime.now(UTC)),
        }
        canonical = jcs_rfc8785_serialize(checkpoint_body)
        sig = hmac.new(clean_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
        return {
            **checkpoint_body,
            "signature_algorithm": "HMAC-SHA256",
            "checkpoint_signature": sig,
        }

    @classmethod
    def verify_external_checkpoint(
        cls,
        db: Session,
        business_id: str,
        checkpoint: dict[str, Any],
        signing_secret: str,
    ) -> dict[str, Any]:
        """
        Verify an externally archived checkpoint against both its HMAC signature and
        the live database governance_audit_events chain (detecting history rewrites or rollbacks).
        """
        clean_secret = (signing_secret or "").strip()
        if len(clean_secret) < 32:
            return {"valid": False, "reason": "INVALID_SIGNING_SECRET"}

        expected_sig = str(checkpoint.get("checkpoint_signature") or "")
        body_keys = (
            "business_id",
            "organization_id",
            "latest_revision",
            "total_events",
            "tip_event_hash",
            "tip_created_at",
            "exported_at",
        )
        checkpoint_body = {k: checkpoint.get(k) for k in body_keys}
        canonical = jcs_rfc8785_serialize(checkpoint_body)
        actual_sig = hmac.new(clean_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(actual_sig, expected_sig):
            return {"valid": False, "reason": "CHECKPOINT_SIGNATURE_INVALID"}

        if checkpoint_body["business_id"] != business_id:
            return {"valid": False, "reason": "TENANT_MISMATCH"}

        chain_report = cls.verify_audit_chain(db=db, business_id=business_id)
        if not chain_report.is_valid:
            return {"valid": False, "reason": f"CHAIN_INVALID:{chain_report.error_type}"}

        cp_rev = int(checkpoint_body["latest_revision"])
        anchored_event = db.execute(
            select(GovernanceAuditEvent).where(
                GovernanceAuditEvent.business_id == business_id,
                GovernanceAuditEvent.revision == cp_rev,
            )
        ).scalar_one_or_none()
        if anchored_event is None:
            return {
                "valid": False,
                "reason": "ANCHORED_REVISION_MISSING_OR_TRUNCATED",
            }
        if anchored_event.event_hash != checkpoint_body["tip_event_hash"]:
            return {
                "valid": False,
                "reason": "HISTORY_REWRITE_DETECTED_HASH_MISMATCH",
            }

        return {
            "valid": True,
            "reason": "VERIFIED",
            "anchored_revision": cp_rev,
            "current_latest_revision": chain_report.latest_revision,
        }
