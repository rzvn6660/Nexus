"""Financial Audit Event ORM model for NEXUS Finance Brain (Phase 4A).

Records an immutable, tenant-scoped audit trail of all general ledger postings,
reversals, account modifications, period closures, and rejected transactions.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4
from sqlalchemy import (
    BigInteger,
    DateTime,
    Index,
    JSON,
    String,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class AuditImmutabilityError(PermissionError):
    """Raised when an UPDATE or DELETE is attempted on append-only FinancialAuditEvent."""
    pass


class FinancialAuditEvent(Base, TimestampMixin):
    """
    Cryptographic and operational audit log for financial events.
    """
    __tablename__ = "finance_audit_events"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36), index=True, nullable=False, doc="Tenant business workspace ownership"
    )
    actor_id: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="User ID, Service ID, or System Agent performing the action"
    )
    actor_role: Mapped[str] = mapped_column(
        String(32), default="owner", nullable=False, doc="Role: owner, admin, finance_lead, bridge_worker"
    )
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    event_category: Mapped[str] = mapped_column(
        String(32),
        index=True,
        nullable=False,
        doc="JOURNAL_POST, JOURNAL_REVERSAL, ACCOUNT_CHANGE, PERIOD_CLOSE, FAILED_POSTING, BRIDGE_SYNC",
    )
    target_entity: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="Entity name: JournalEntry, Account, AccountingPeriod"
    )
    target_id: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="Primary key of modified or posted entity"
    )
    change_summary: Mapped[Dict[str, Any]] = mapped_column(
        JSON, nullable=False, doc="Detailed diff or state snapshot payload"
    )
    rationale: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True, doc="Business justification text string"
    )
    audit_sequence: Mapped[Optional[int]] = mapped_column(
        BigInteger, nullable=True, doc="Monotonic per-business audit event sequence number"
    )
    prev_event_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="SHA-256 hash of previous audit event for tenant"
    )
    event_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, doc="RFC 8785 canonical SHA-256 hash of this audit event"
    )
    canonical_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, doc="Deterministic JCS payload snapshot"
    )

    __table_args__ = (
        Index("ix_finance_audit_biz_category", "business_id", "event_category"),
        Index("ix_finance_audit_biz_timestamp", "business_id", "event_timestamp"),
    )

    @property
    def tenant_id(self) -> str:
        return self.business_id

    def __repr__(self) -> str:
        return f"<FinancialAuditEvent({self.event_category}, entity={self.target_entity}:{self.target_id}, actor={self.actor_id})>"


@event.listens_for(FinancialAuditEvent, "before_update")
def _prevent_financial_audit_update(mapper: Any, connection: Any, target: Any) -> None:
    raise AuditImmutabilityError(
        "finance_audit_events is strictly append-only. UPDATE operations are prohibited."
    )


@event.listens_for(FinancialAuditEvent, "before_delete")
def _prevent_financial_audit_delete(mapper: Any, connection: Any, target: Any) -> None:
    raise AuditImmutabilityError(
        "finance_audit_events is strictly append-only. DELETE operations are prohibited."
    )
