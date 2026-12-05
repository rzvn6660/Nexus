"""
ORM model for NEXUS Phase 1K.1 — Merchant Legal Authorization Records.

Enforces that data ingestion and certification for commercial merchants strictly
verify against an authentic, persisted, auditable authorization record identifying
merchant identity, permitted scope, approval date, expiry/revocation status, and
DPA/agreement evidence reference.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class MerchantAuthorizationRecord(Base, TimestampMixin):
    """
    Persistent, auditable merchant authorization record (Phase 1K.1).

    Enforces that real merchant data imports strictly verify against an authentic,
    independently validated legal authorization record rather than unstructured string tokens.

    Invariants:
    - Multi-tenant isolation: bound strictly to business_id.
    - Unique reference: authorization_ref must be unique per business.
    - Status lifecycle: ACTIVE, REVOKED, EXPIRED, PENDING_VERIFICATION.
    - Auditability: verified_by and agreement_dpa_ref must be non-placeholder values.
    """

    __tablename__ = "merchant_authorization_records"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        doc="Tenant business workspace ownership (RESTRICT prevents accidental deletion of business with compliance authorizations)",
    )
    authorization_ref: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        index=True,
        doc="Unique authorization reference identifier (e.g. AUTH-APEX-WRITTEN-2026)",
    )
    scope: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: ["Sale", "Customer", "Inventory"],
        doc="List of permitted entity or operational scopes",
    )
    approval_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        doc="Timestamp when written authorization was executed",
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Expiration timestamp in UTC, or None for non-expiring authorization",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="ACTIVE",
        index=True,
        doc="Status: ACTIVE, REVOKED, EXPIRED, PENDING_VERIFICATION",
    )
    agreement_dpa_ref: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        doc="Reference to executed Data Processing Agreement or master merchant agreement",
    )
    verified_by: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        doc="Identity of compliance officer or administrator who verified the evidence",
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp when evidence was independently verified",
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Timestamp when authorization was revoked",
    )
    revoked_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Operational reason for revocation",
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
        doc="Optional structured metadata (signing officer, legal entity name, jurisdiction)",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "authorization_ref", name="uq_merchant_auth_biz_ref"),
        Index("ix_merchant_auth_status", "business_id", "status"),
    )
