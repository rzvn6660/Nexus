"""Tax Policies, Explicit FX Rates & Period-End FX Revaluation ORM models (R5)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class TaxPolicy(Base, TimestampMixin):
    """Versioned tax policy scoped by business, jurisdiction, tax type, and effective dates."""

    __tablename__ = "finance_tax_policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    policy_code: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    tax_type: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(7, 6), nullable=False)
    is_inclusive: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    is_exempt: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    effective_from: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    output_tax_account_code: Mapped[str] = mapped_column(
        String(32), default="2210", nullable=False
    )
    input_tax_account_code: Mapped[str] = mapped_column(
        String(32), default="2220", nullable=False
    )
    evidence_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    gazette_reference: Mapped[str | None] = mapped_column(String(256), nullable=True)
    signature_hex: Mapped[str | None] = mapped_column(String(256), nullable=True)
    key_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    package_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    superseded_by_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "policy_code",
            "version",
            name="uq_tax_policy_biz_code_version",
        ),
        CheckConstraint("rate >= 0 AND rate <= 1", name="chk_tax_policy_rate_bounds"),
        Index(
            "ix_tax_policy_lookup",
            "business_id",
            "jurisdiction",
            "tax_type",
            "effective_from",
        ),
    )


class FxExchangeRate(Base, TimestampMixin):
    """Explicit dated FX rate record with source attribution (never guessed)."""

    __tablename__ = "finance_fx_rates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    from_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    to_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "business_id",
            "from_currency",
            "to_currency",
            "effective_date",
            "source",
            name="uq_fx_rate_biz_pair_date_source",
        ),
        CheckConstraint("rate > 0", name="chk_fx_rate_positive"),
        Index(
            "ix_fx_rate_pair_date",
            "business_id",
            "from_currency",
            "to_currency",
            "effective_date",
        ),
    )


class FxRevaluationRun(Base, TimestampMixin):
    """Controlled period-end unrealized FX revaluation run with Maker/Checker approval."""

    __tablename__ = "finance_fx_revaluation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    period_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("finance_accounting_periods.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    revaluation_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    functional_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", index=True, nullable=False)
    unrealized_gain_loss: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    reversal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reversal_journal_entry_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("finance_journal_entries.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )


class TaxPolicySigningKey(Base, TimestampMixin):
    """Trusted Ed25519 public key registry for signed tax policy packages (OD-001)."""

    __tablename__ = "finance_tax_signing_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    business_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(32), default="ed25519", nullable=False)
    public_key_pem: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", index=True, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "key_id", name="uq_tax_signing_key_biz_key_id"),
    )
