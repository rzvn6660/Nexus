"""WP-50B: Durable Notification Outbox & In-App Inbox ORM models.

Design guarantees:
- Strictly tenant-scoped (`organization_id`, `business_id`).
- Event deduplication via unique `(business_id, dedup_key)` on `ntf_outbox`.
- Honest delivery state machine: `QUEUED`, `PROCESSING`, `SENT`, `FAILED`,
  `DEAD_LETTER`, `NOT_CONFIGURED` (never claims sent when only queued or unconfigured).
- Duplicate inbox delivery prevented via unique `(outbox_id, recipient_user_id)`.
- Zero background scheduler activation; processing is manual or explicitly invoked.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class NotificationChannel(str, Enum):
    IN_APP = "IN_APP"
    EMAIL = "EMAIL"


class NotificationStatus(str, Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    SENT = "SENT"
    FAILED = "FAILED"
    DEAD_LETTER = "DEAD_LETTER"
    NOT_CONFIGURED = "NOT_CONFIGURED"


class NotificationOutbox(Base, TimestampMixin):
    """Durable notification delivery outbox with deduplication, retry, and dead-letter state."""

    __tablename__ = "ntf_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationChannel.IN_APP.value, index=True
    )
    recipient_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    recipient_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recipient_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="NORMAL")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=NotificationStatus.QUEUED.value, index=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    provider_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    external_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "dedup_key", name="uq_ntf_outbox_biz_dedup"),
        CheckConstraint("attempt_count >= 0", name="chk_ntf_outbox_attempts_non_neg"),
        CheckConstraint("max_attempts >= 1", name="chk_ntf_outbox_max_attempts_pos"),
        CheckConstraint("channel IN ('IN_APP', 'EMAIL')", name="chk_ntf_outbox_channel"),
        CheckConstraint(
            "status IN ('QUEUED', 'PROCESSING', 'SENT', 'FAILED', 'DEAD_LETTER', 'NOT_CONFIGURED')",
            name="chk_ntf_outbox_status",
        ),
        Index("ix_ntf_outbox_biz_status_next", "business_id", "status", "next_attempt_at"),
    )


class NotificationInboxItem(Base):
    """Recipient-isolated in-app notification inbox item with read/unread tracking."""

    __tablename__ = "ntf_inbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    outbox_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ntf_outbox.id", ondelete="SET NULL"), nullable=True, index=True
    )
    recipient_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    source_entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="NORMAL")
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false", index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("outbox_id", "recipient_user_id", name="uq_ntf_inbox_outbox_user"),
        Index(
            "ix_ntf_inbox_biz_user_read_crt",
            "business_id",
            "recipient_user_id",
            "is_read",
            "created_at",
        ),
    )
