"""SQLAlchemy ORM models for Merchant Onboarding, Data Import, and Quarantine (Phase 6).

Implements the persistent operational layer for secure merchant data onboarding:
1. MerchantImportMappingTemplate: Reusable column-mapping templates per business/domain.
2. MerchantImportBatch: Lifecycle and provenance records for every data import batch
   (intake -> preview -> explicit authorization -> transactional import -> rollback).
3. MerchantImportQuarantineRow: Rejected or quarantined rows with raw payload and error classification.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class MerchantImportMappingTemplate(Base, TimestampMixin):
    """Reusable column-to-field mapping template for merchant data imports."""

    __tablename__ = "merchant_import_mapping_templates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    target_domain: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        doc="Target entity: customers, products, sales, sale_items, product_costs",
    )
    column_mapping: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        doc="Mapping of file column headers to domain model attributes",
    )
    date_format: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True, default="%Y-%m-%d"
    )
    currency_code: Mapped[Optional[str]] = mapped_column(
        String(10), nullable=True, default="USD"
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    __table_args__ = (
        Index("ix_mapping_biz_domain", "business_id", "target_domain"),
    )


class MerchantImportBatch(Base, TimestampMixin):
    """Tracks the end-to-end lifecycle, reconciliation totals, and authorization of an import batch."""

    __tablename__ = "merchant_import_batches"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    owner_user_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True, doc="User ID who uploaded/authorized this batch"
    )
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_sha256: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False, doc="SHA-256 fingerprint of uploaded file"
    )
    target_domain: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True
    )
    mapping_template_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("merchant_import_mapping_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        default="PREVIEWED",
        nullable=False,
        index=True,
        doc="Lifecycle: PREVIEWED, AUTHORIZED, IMPORTED, ROLLED_BACK, FAILED",
    )
    rows_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_valid: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_quarantined: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_skipped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_imported: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    financial_total_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(15, 2), default=Decimal("0.00"), nullable=True
    )
    reconciliation_summary: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True, doc="Pre-import and post-import reconciliation metrics"
    )
    authorization_record: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True, doc="Owner authorization evidence, signature, timestamp, notes"
    )
    rollback_record: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON, nullable=True, doc="Rollback timestamp, reason, deleted row counts"
    )
    lineage_hash: Mapped[Optional[str]] = mapped_column(
        String(64), index=True, nullable=True, doc="FinanceDataLineage provenance hash"
    )
    authorized_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    imported_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rolled_back_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    quarantine_rows: Mapped[list["MerchantImportQuarantineRow"]] = relationship(
        "MerchantImportQuarantineRow",
        back_populates="batch",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_import_batch_biz_status", "business_id", "status"),
        Index("ix_import_batch_sha256", "business_id", "source_sha256"),
    )


class MerchantImportQuarantineRow(Base, TimestampMixin):
    """Individual rejected or quarantined data row from an import batch."""

    __tablename__ = "merchant_import_quarantine_rows"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    batch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("merchant_import_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_data: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, doc="Raw row dictionary as parsed from file"
    )
    error_code: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        doc="Classification code: MISSING_KEY, MALFORMED_DATE, INVALID_AMOUNT, DUPLICATE_KEY, ORPHAN_REFERENCE, etc.",
    )
    severity: Mapped[str] = mapped_column(
        String(16),
        default="BLOCKING",
        nullable=False,
        doc="Severity: BLOCKING (excluded from import), WARNING (advisory)",
    )
    error_message: Mapped[str] = mapped_column(String(512), nullable=False)

    # Relationships
    batch: Mapped["MerchantImportBatch"] = relationship(
        "MerchantImportBatch", back_populates="quarantine_rows"
    )

    __table_args__ = (
        Index("ix_quarantine_batch_severity", "batch_id", "severity"),
    )


class MerchantImportApprovalNonce(Base, TimestampMixin):
    """
    Persistent replay-protection store for cryptographic import authorizations.
    Enforces atomic, once-and-only-once nonce consumption at database level.
    """

    __tablename__ = "merchant_import_approval_nonces"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("merchant_import_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    owner_user_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True, doc="Owner who authorized import"
    )
    nonce: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
        doc="CSPRNG unique approval nonce, guaranteed unique across entire database.",
    )
    challenge_digest: Mapped[str] = mapped_column(
        String(64), nullable=False, doc="Canonical SHA-256 digest of challenge payload"
    )
    signature_hex: Mapped[str] = mapped_column(
        String(128), nullable=False, doc="HMAC-SHA256 signature produced by owner"
    )
    consumed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        doc="Expiration timestamp of the challenge",
    )
    key_id: Mapped[str] = mapped_column(
        String(64), nullable=False, default="tenant_signing_key"
    )

    __table_args__ = (
        Index("ix_approval_nonce_lookup", "nonce", unique=True),
        Index("ix_approval_nonce_batch", "business_id", "batch_id"),
    )
