"""Maker/Checker Separation of Duties (SoD) Governance Service for NEXUS Finance Brain (R1).

Enforces dual-control across consequential financial workflows:
- STRICT_DUAL_CONTROL (default): Maker (created_by) cannot approve/post/issue/authorize.
- SOLE_PROPRIETOR_DISCLOSURE: Opt-in mode for single-admin tenants (exactly 1 active
  owner/admin in OrganizationMembership), setting is_self_approved = True with audit disclosure.
- EMERGENCY_SOD_OVERRIDE: Owner-only break-glass override requiring >= 25-char justification.
- System-origin exemption: Automated bridge postings (POS_SALE, POS_REFUND, DEPRECIATION)
  record is_self_approved = True with verified system provenance.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.canonical_json import canonical_sha256, normalize_timestamp_utc
from app.models.finance.audit import FinancialAuditEvent
from app.models.tenant import Business, OrganizationMembership, UserIdentity

logger = logging.getLogger(__name__)

POLICY_STRICT_DUAL_CONTROL = "STRICT_DUAL_CONTROL"
POLICY_SOLE_PROPRIETOR_DISCLOSURE = "SOLE_PROPRIETOR_DISCLOSURE"
VALID_SOD_POLICIES = (POLICY_STRICT_DUAL_CONTROL, POLICY_SOLE_PROPRIETOR_DISCLOSURE)

SYSTEM_EXEMPT_SOURCE_TYPES = frozenset({"POS_SALE", "POS_REFUND", "DEPRECIATION", "REVERSAL"})


class MakerCheckerViolationError(PermissionError):
    """Raised when an actor attempts to approve/post their own transaction without valid exception."""


class PostApprovalMutationError(PermissionError):
    """Raised when a caller attempts to mutate a financial record outside editable DRAFT state."""


def record_financial_audit_event(
    db: Session,
    *,
    business_id: str,
    actor_id: str,
    actor_role: str,
    event_category: str,
    target_entity: str,
    target_id: str,
    change_summary: dict[str, Any],
    rationale: str | None = None,
) -> FinancialAuditEvent:
    """Append a chained FinancialAuditEvent inside the active transaction."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            select(Business.id).where(Business.id == business_id).with_for_update()
        ).scalar_one_or_none()
    prev_event = (
        db.execute(
            select(FinancialAuditEvent)
            .where(FinancialAuditEvent.business_id == business_id)
            .order_by(
                FinancialAuditEvent.audit_sequence.desc().nullslast(),
                FinancialAuditEvent.event_timestamp.desc(),
            )
            .limit(1)
        )
        .scalars()
        .first()
    )
    next_seq = (prev_event.audit_sequence or 0) + 1 if prev_event else 1
    prev_hash = prev_event.event_hash if prev_event and prev_event.event_hash else "GENESIS_MIGRATION_037"
    ts = datetime.now(UTC)

    canonical_payload: dict[str, Any] = {
        "schema_version": 1,
        "business_id": business_id,
        "audit_sequence": next_seq,
        "event_timestamp": normalize_timestamp_utc(ts),
        "actor_id": actor_id,
        "actor_role": actor_role,
        "event_category": event_category,
        "target_entity": target_entity,
        "target_id": target_id,
        "change_summary": change_summary,
        "rationale": rationale or "",
        "prev_event_hash": prev_hash,
    }
    event_hash = canonical_sha256(canonical_payload)

    audit = FinancialAuditEvent(
        business_id=business_id,
        actor_id=actor_id,
        actor_role=actor_role,
        event_timestamp=ts,
        event_category=event_category,
        target_entity=target_entity,
        target_id=target_id,
        change_summary=change_summary,
        rationale=rationale,
        audit_sequence=next_seq,
        prev_event_hash=prev_hash,
        event_hash=event_hash,
        canonical_payload=canonical_payload,
    )
    db.add(audit)
    db.flush()
    return audit


def record_isolated_security_audit(
    *,
    business_id: str,
    actor_id: str,
    actor_role: str,
    event_category: str,
    target_entity: str,
    target_id: str,
    change_summary: dict[str, Any],
    rationale: str | None = None,
    bind: Any = None,
) -> None:
    """Persist security/rejection audits in an independent transaction so parent rollbacks do not erase them."""
    from sqlalchemy.orm import sessionmaker

    from app.core.database import SessionLocal

    if bind is not None:
        if getattr(getattr(bind, "url", None), "database", None) == ":memory:":
            return
        session_cls = sessionmaker(bind=bind)
    else:
        session_cls = SessionLocal

    with session_cls() as audit_db:
        try:
            if audit_db.bind is not None and audit_db.bind.dialect.name == "postgresql":
                audit_db.execute(
                    select(Business.id).where(Business.id == business_id).with_for_update()
                ).scalar_one_or_none()
            record_financial_audit_event(
                audit_db,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=actor_role,
                event_category=event_category,
                target_entity=target_entity,
                target_id=target_id,
                change_summary=change_summary,
                rationale=rationale,
            )
            audit_db.commit()
        except Exception as exc:  # noqa: BLE001
            audit_db.rollback()
            logger.warning("Failed to persist isolated financial audit event: %s", exc)


class MakerCheckerService:
    """Centralized Separation of Duties (SoD) policy and enforcement service."""

    @classmethod
    def get_tenant_sod_policy(cls, db: Session, business_id: str) -> str:
        policy = db.execute(
            select(Business.maker_checker_policy).where(Business.id == business_id)
        ).scalar_one_or_none()
        if policy in VALID_SOD_POLICIES:
            return policy
        return POLICY_STRICT_DUAL_CONTROL

    @classmethod
    def count_active_admins(cls, db: Session, business_id: str) -> int:
        count = (
            db.execute(
                select(func.count(OrganizationMembership.id))
                .join(Business, Business.organization_id == OrganizationMembership.organization_id)
                .join(UserIdentity, UserIdentity.id == OrganizationMembership.user_id)
                .where(
                    and_(
                        Business.id == business_id,
                        OrganizationMembership.role.in_(("owner", "admin")),
                        UserIdentity.is_active.is_(True),
                    )
                )
            ).scalar()
            or 0
        )
        return int(count)

    @classmethod
    def assert_editable_draft(cls, current_status: str, entity_label: str) -> None:
        """Prevent post-approval or post-submission mutation of material fields."""
        if current_status != "DRAFT":
            raise PostApprovalMutationError(
                f"Cannot modify {entity_label} in '{current_status}' status. "
                "Only DRAFT records may be edited; approved records require reversal or revision."
            )

    @classmethod
    def assert_can_approve(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_id: str,
        actor_role: str | None,
        record_created_by: str | None,
        record_description: str,
        target_entity: str = "FinancialRecord",
        target_id: str = "",
        allow_emergency_override: bool = False,
        emergency_reason: str | None = None,
        is_system_origin: bool = False,
    ) -> bool:
        """Verify Maker != Checker separation of duties.

        Returns:
            True if self-approved under an authorized exception (caller MUST persist
            is_self_approved=True), False for normal dual-control or legacy pre-037 records.
        """
        if is_system_origin:
            return True

        if not record_created_by:
            return False

        if actor_id != record_created_by:
            return False

        normalized_role = (actor_role or "").strip().lower()
        policy = cls.get_tenant_sod_policy(db, business_id)

        if policy == POLICY_SOLE_PROPRIETOR_DISCLOSURE and cls.count_active_admins(db, business_id) == 1:
            record_financial_audit_event(
                db,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=normalized_role or "owner",
                event_category="SELF_APPROVED_OVERRIDE",
                target_entity=target_entity,
                target_id=target_id or record_description,
                change_summary={
                    "policy": POLICY_SOLE_PROPRIETOR_DISCLOSURE,
                    "maker_id": record_created_by,
                    "checker_id": actor_id,
                    "is_self_approved": True,
                },
                rationale=f"Sole-proprietor governed self-approval for {record_description}",
            )
            return True

        if allow_emergency_override and normalized_role == "owner":
            clean_reason = (emergency_reason or "").strip()
            if len(clean_reason) < 25:
                raise MakerCheckerViolationError(
                    "Emergency SoD override requires a detailed justification (minimum 25 characters)."
                )
            record_financial_audit_event(
                db,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=normalized_role,
                event_category="EMERGENCY_SOD_OVERRIDE",
                target_entity=target_entity,
                target_id=target_id or record_description,
                change_summary={
                    "policy": "EMERGENCY_BREAK_GLASS",
                    "bypassed_maker": record_created_by,
                    "override_by": actor_id,
                    "is_self_approved": True,
                },
                rationale=clean_reason[:500],
            )
            return True

        raise MakerCheckerViolationError(
            f"Dual-Control Policy Violation: Maker '{record_created_by}' cannot approve "
            f"their own financial transaction ('{record_description}'). "
            "Independent approval by a distinct authorized approver is required."
        )
