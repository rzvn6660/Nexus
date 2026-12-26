"""WP-50B: Durable Notification Outbox, In-App Inbox & Provider-Neutral Email Adapter.

Guarantees:
- Event deduplication via unique `(business_id, dedup_key)`.
- Idempotent processing: retrying inbox delivery never duplicates rows.
- Strict recipient & tenant isolation (inbox queries scoped to `user.id` + `business.id`).
- Honest email delivery states: never pretends an email was sent when unconfigured
  or merely queued (`EMAIL_NOT_CONFIGURED`).
- Exponential backoff retries + `DEAD_LETTER` transition when `attempt_count >= max_attempts`.
- No background scheduler enabled; all processing is explicitly invoked.
- Admin dispatch/retry actions are audited via `record_financial_audit_event`.
"""

from __future__ import annotations

import os
import re
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.mime.text import MIMEText
from typing import Any, Protocol
from uuid import uuid4

from sqlalchemy import and_, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.notifications import (
    NotificationChannel,
    NotificationInboxItem,
    NotificationOutbox,
    NotificationStatus,
)
from app.models.tenant import OrganizationMembership, UserIdentity
from app.services.finance.maker_checker_service import record_financial_audit_event

logger = get_logger(__name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
EMAIL_NOT_CONFIGURED = "EMAIL_NOT_CONFIGURED"
BASE_RETRY_SECONDS = 60
MAX_RETRY_SECONDS = 3600


class NotificationError(ValueError):
    """Invalid notification request or transition."""


class NotificationNotFoundError(LookupError):
    """Notification item not found in tenant scope."""


class NotificationForbiddenError(PermissionError):
    """Caller not authorized to access this notification or recipient record."""


@dataclass(frozen=True)
class EmailSendResult:
    status: str  # SENT | FAILED | NOT_CONFIGURED
    provider_name: str
    external_message_id: str | None = None
    error_message: str | None = None


class EmailProviderAdapter(Protocol):
    """Provider-neutral email delivery adapter interface."""

    @property
    def provider_name(self) -> str: ...

    @property
    def is_configured(self) -> bool: ...

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> EmailSendResult: ...


class SmtpEmailProviderAdapter:
    """Honest SMTP email adapter. Never mocks delivery as SENT when unconfigured."""

    def __init__(
        self,
        *,
        smtp_host: str | None = None,
        smtp_port: int | None = None,
        smtp_user: str | None = None,
        smtp_password: str | None = None,
        from_email: str | None = None,
        use_tls: bool | None = None,
        allow_unauthenticated_relay: bool | None = None,
    ) -> None:
        self._smtp_host = (smtp_host if smtp_host is not None else os.getenv("SMTP_HOST", "")).strip()
        raw_port = smtp_port if smtp_port is not None else int(os.getenv("SMTP_PORT", "587") or "587")
        self._smtp_port = int(raw_port)
        self._smtp_user = (smtp_user if smtp_user is not None else os.getenv("SMTP_USER", "")).strip()
        self._smtp_password = (smtp_password if smtp_password is not None else os.getenv("SMTP_PASSWORD", "")).strip()
        self._from_email = (
            from_email if from_email is not None else os.getenv("NOTIFICATION_FROM_EMAIL", "nexus-alerts@nexus.internal")
        ).strip()
        self._use_tls = (
            use_tls
            if use_tls is not None
            else os.getenv("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes")
        )
        self._allow_no_auth = (
            allow_unauthenticated_relay
            if allow_unauthenticated_relay is not None
            else os.getenv("SMTP_ALLOW_UNAUTHENTICATED", "false").lower() in ("1", "true", "yes")
        )

    @property
    def provider_name(self) -> str:
        if not self.is_configured:
            return EMAIL_NOT_CONFIGURED
        return "smtp"

    @property
    def is_configured(self) -> bool:
        if not self._smtp_host or self._smtp_host.lower().startswith("mock"):
            return False
        if self._allow_no_auth:
            return True
        return bool(self._smtp_user and self._smtp_password)

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        metadata: dict[str, Any] | None = None,
    ) -> EmailSendResult:
        if not self.is_configured:
            return EmailSendResult(
                status=NotificationStatus.NOT_CONFIGURED.value,
                provider_name=EMAIL_NOT_CONFIGURED,
                error_message=f"{EMAIL_NOT_CONFIGURED}: No email provider credentials are configured.",
            )
        clean_to = (to_email or "").strip()
        if not _EMAIL_RE.match(clean_to):
            return EmailSendResult(
                status=NotificationStatus.FAILED.value,
                provider_name=self.provider_name,
                error_message="Invalid recipient email address.",
            )
        try:
            msg = MIMEText(body_text, "plain", "utf-8")
            msg["Subject"] = subject[:240]
            msg["From"] = self._from_email
            msg["To"] = clean_to
            with smtplib.SMTP(self._smtp_host, self._smtp_port, timeout=5) as server:
                if self._use_tls and self._smtp_user:
                    server.starttls()
                if self._smtp_user and self._smtp_password:
                    server.login(self._smtp_user, self._smtp_password)
                server.send_message(msg)
            return EmailSendResult(
                status=NotificationStatus.SENT.value,
                provider_name=self.provider_name,
                external_message_id=f"smtp_{uuid4().hex[:16]}",
            )
        except Exception as exc:  # noqa: BLE001
            # Do not log credentials or recipient PII.
            logger.error("Notification email delivery failed via %s: %s", self.provider_name, type(exc).__name__)
            return EmailSendResult(
                status=NotificationStatus.FAILED.value,
                provider_name=self.provider_name,
                error_message=f"SMTP delivery error ({type(exc).__name__}).",
            )


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def mask_email(email: str | None) -> str | None:
    """Redact recipient email address for safe operational displays."""
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        return f"***@{domain}"
    return f"{local[0]}***{local[-1]}@{domain}"


class NotificationService:
    """Durable notification outbox & in-app inbox service (scheduler-free)."""

    @classmethod
    def get_provider_status(cls, email_adapter: EmailProviderAdapter | None = None) -> dict[str, Any]:
        adapter = email_adapter or SmtpEmailProviderAdapter()
        configured = adapter.is_configured
        return {
            "in_app": {"status": "HEALTHY", "mode": "DATABASE_INBOX"},
            "email": {
                "status": "CONFIGURED" if configured else EMAIL_NOT_CONFIGURED,
                "provider_name": adapter.provider_name,
                "configured": configured,
                "scheduler_enabled": False,
                "dispatch_mode": "MANUAL_OR_EXPLICIT_ONLY",
            },
        }

    @classmethod
    def enqueue(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        dedup_key: str,
        event_type: str,
        subject: str,
        body_text: str,
        channel: str = NotificationChannel.IN_APP.value,
        recipient_user_id: str | None = None,
        recipient_email: str | None = None,
        recipient_role: str | None = None,
        payload_json: dict[str, Any] | None = None,
        priority: str = "NORMAL",
        source_entity_type: str | None = None,
        source_entity_id: str | None = None,
        max_attempts: int = 3,
        deliver_in_app_immediately: bool = False,
    ) -> tuple[NotificationOutbox, bool]:
        """Idempotently enqueue a notification outbox row.

        Returns `(outbox_row, created)` where `created=False` indicates deduplicated replay.
        """
        ch = channel.strip().upper()
        if ch not in (NotificationChannel.IN_APP.value, NotificationChannel.EMAIL.value):
            raise NotificationError(f"Unsupported notification channel '{channel}'.")
        clean_key = (dedup_key or "").strip()[:160]
        if not clean_key:
            raise NotificationError("dedup_key is required for idempotent notification creation.")

        existing = db.execute(
            select(NotificationOutbox).where(
                and_(
                    NotificationOutbox.business_id == business_id,
                    NotificationOutbox.dedup_key == clean_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing, False

        row = NotificationOutbox(
            organization_id=organization_id,
            business_id=business_id,
            dedup_key=clean_key,
            event_type=event_type.strip().upper()[:64],
            channel=ch,
            recipient_user_id=recipient_user_id,
            recipient_email=(recipient_email or "").strip()[:255] or None,
            recipient_role=(recipient_role or "").strip().lower()[:32] or None,
            subject=(subject or event_type).strip()[:240],
            body_text=(body_text or "").strip(),
            payload_json=payload_json or {},
            priority=(priority or "NORMAL").strip().upper()[:16],
            status=NotificationStatus.QUEUED.value,
            attempt_count=0,
            max_attempts=max(1, int(max_attempts)),
            next_attempt_at=_now(),
            source_entity_type=source_entity_type,
            source_entity_id=source_entity_id,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            existing = db.execute(
                select(NotificationOutbox).where(
                    and_(
                        NotificationOutbox.business_id == business_id,
                        NotificationOutbox.dedup_key == clean_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                raise
            return existing, False

        if deliver_in_app_immediately and ch == NotificationChannel.IN_APP.value:
            cls._deliver_single_row(db, row)
        return row, True

    @classmethod
    def _resolve_recipient_user_ids(cls, db: Session, row: NotificationOutbox) -> list[str]:
        if row.recipient_user_id:
            # Confirm user belongs to this tenant organization (strict tenant isolation)
            member = db.execute(
                select(OrganizationMembership.user_id).where(
                    and_(
                        OrganizationMembership.organization_id == row.organization_id,
                        OrganizationMembership.user_id == row.recipient_user_id,
                    )
                )
            ).scalar_one_or_none()
            return [member] if member else []
        if row.recipient_role:
            return list(
                db.execute(
                    select(OrganizationMembership.user_id)
                    .join(UserIdentity, UserIdentity.id == OrganizationMembership.user_id)
                    .where(
                        and_(
                            OrganizationMembership.organization_id == row.organization_id,
                            OrganizationMembership.role == row.recipient_role.lower(),
                            UserIdentity.is_active.is_(True),
                        )
                    )
                ).scalars().all()
            )
        return []

    @classmethod
    def _deliver_single_row(
        cls,
        db: Session,
        row: NotificationOutbox,
        *,
        email_adapter: EmailProviderAdapter | None = None,
    ) -> NotificationOutbox:
        now = _now()
        row.status = NotificationStatus.PROCESSING.value
        row.attempt_count += 1
        db.flush()

        if row.channel == NotificationChannel.IN_APP.value:
            user_ids = cls._resolve_recipient_user_ids(db, row)
            if not user_ids:
                row.last_error = "No active recipient matched inside tenant organization."
                row.provider_name = "in_app_inbox"
                if row.attempt_count >= row.max_attempts:
                    row.status = NotificationStatus.DEAD_LETTER.value
                    row.next_attempt_at = None
                else:
                    delay = min(MAX_RETRY_SECONDS, BASE_RETRY_SECONDS * (2 ** (row.attempt_count - 1)))
                    row.status = NotificationStatus.FAILED.value
                    row.next_attempt_at = now + timedelta(seconds=delay)
                db.flush()
                return row

            for uid in user_ids:
                exists = db.execute(
                    select(NotificationInboxItem.id).where(
                        and_(
                            NotificationInboxItem.outbox_id == row.id,
                            NotificationInboxItem.recipient_user_id == uid,
                        )
                    )
                ).scalar_one_or_none()
                if exists is None:
                    try:
                        with db.begin_nested():
                            db.add(
                                NotificationInboxItem(
                                    organization_id=row.organization_id,
                                    business_id=row.business_id,
                                    outbox_id=row.id,
                                    recipient_user_id=uid,
                                    event_type=row.event_type,
                                    title=row.subject,
                                    message=row.body_text,
                                    source_entity_type=row.source_entity_type,
                                    source_entity_id=row.source_entity_id,
                                    priority=row.priority,
                                    is_read=False,
                                    created_at=now,
                                )
                            )
                            db.flush()
                    except IntegrityError:
                        # Concurrent worker already inserted this recipient's inbox item.
                        pass
            row.status = NotificationStatus.SENT.value
            row.provider_name = "in_app_inbox"
            row.dispatched_at = now
            row.next_attempt_at = None
            row.last_error = None
            db.flush()
            return row

        # EMAIL channel — strict honesty, never pretend delivery when unconfigured
        adapter = email_adapter or SmtpEmailProviderAdapter()
        if not adapter.is_configured:
            row.status = NotificationStatus.NOT_CONFIGURED.value
            row.provider_name = EMAIL_NOT_CONFIGURED
            row.last_error = f"{EMAIL_NOT_CONFIGURED}: Email provider not configured; message was NOT sent."
            row.next_attempt_at = None
            db.flush()
            return row

        target_email = row.recipient_email
        if not target_email and row.recipient_user_id:
            target_email = db.execute(
                select(UserIdentity.email)
                .join(OrganizationMembership, OrganizationMembership.user_id == UserIdentity.id)
                .where(
                    and_(
                        OrganizationMembership.organization_id == row.organization_id,
                        UserIdentity.id == row.recipient_user_id,
                        UserIdentity.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()

        if not target_email:
            row.last_error = "Missing recipient email address within tenant."
            row.provider_name = adapter.provider_name
            row.status = (
                NotificationStatus.DEAD_LETTER.value
                if row.attempt_count >= row.max_attempts
                else NotificationStatus.FAILED.value
            )
            row.next_attempt_at = None if row.status == NotificationStatus.DEAD_LETTER.value else now + timedelta(seconds=BASE_RETRY_SECONDS)
            db.flush()
            return row

        res = adapter.send(
            to_email=target_email,
            subject=row.subject,
            body_text=row.body_text,
            metadata=row.payload_json,
        )
        row.provider_name = res.provider_name
        if res.status == NotificationStatus.SENT.value:
            row.status = NotificationStatus.SENT.value
            row.external_message_id = res.external_message_id
            row.dispatched_at = now
            row.last_error = None
            row.next_attempt_at = None
        elif res.status == NotificationStatus.NOT_CONFIGURED.value:
            row.status = NotificationStatus.NOT_CONFIGURED.value
            row.last_error = res.error_message
            row.next_attempt_at = None
        else:
            row.last_error = (res.error_message or "Email delivery failed.")[:500]
            if row.attempt_count >= row.max_attempts:
                row.status = NotificationStatus.DEAD_LETTER.value
                row.next_attempt_at = None
            else:
                delay = min(MAX_RETRY_SECONDS, BASE_RETRY_SECONDS * (2 ** (row.attempt_count - 1)))
                row.status = NotificationStatus.FAILED.value
                row.next_attempt_at = now + timedelta(seconds=delay)
        db.flush()
        return row

    @classmethod
    def process_outbox_batch(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_id: str,
        actor_role: str,
        batch_size: int = 50,
        include_not_configured: bool = False,
        email_adapter: EmailProviderAdapter | None = None,
    ) -> dict[str, int]:
        """Manually process eligible outbox rows in tenant scope (scheduler-free)."""
        now = _now()
        eligible_statuses = [NotificationStatus.QUEUED.value, NotificationStatus.FAILED.value]
        if include_not_configured:
            eligible_statuses.append(NotificationStatus.NOT_CONFIGURED.value)

        stmt = (
            select(NotificationOutbox)
            .where(
                and_(
                    NotificationOutbox.business_id == business_id,
                    NotificationOutbox.status.in_(eligible_statuses),
                )
            )
            .order_by(NotificationOutbox.created_at)
            .limit(max(1, min(batch_size, 200)))
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)

        rows = list(db.execute(stmt).scalars().all())
        counts = {"processed": 0, "sent": 0, "failed": 0, "dead_letter": 0, "not_configured": 0, "skipped_backoff": 0}
        for row in rows:
            nxt = _as_utc(row.next_attempt_at)
            if row.status == NotificationStatus.FAILED.value and nxt is not None and nxt > now:
                counts["skipped_backoff"] += 1
                continue
            cls._deliver_single_row(db, row, email_adapter=email_adapter)
            counts["processed"] += 1
            if row.status == NotificationStatus.SENT.value:
                counts["sent"] += 1
            elif row.status == NotificationStatus.DEAD_LETTER.value:
                counts["dead_letter"] += 1
            elif row.status == NotificationStatus.NOT_CONFIGURED.value:
                counts["not_configured"] += 1
            else:
                counts["failed"] += 1

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="NOTIFICATION_DISPATCH_BATCH",
            target_entity="NotificationOutbox",
            target_id=business_id,
            change_summary=counts,
            rationale="Manual notification outbox processing (scheduler disabled).",
        )
        db.flush()
        return counts

    @classmethod
    def manual_retry(
        cls,
        db: Session,
        *,
        business_id: str,
        outbox_id: str,
        actor_id: str,
        actor_role: str,
        reset_attempts: bool = False,
        email_adapter: EmailProviderAdapter | None = None,
    ) -> NotificationOutbox:
        stmt = select(NotificationOutbox).where(
            and_(NotificationOutbox.id == outbox_id, NotificationOutbox.business_id == business_id)
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        row = db.execute(stmt).scalar_one_or_none()
        if row is None:
            raise NotificationNotFoundError(f"Notification outbox record '{outbox_id}' not found.")
        if row.status == NotificationStatus.SENT.value:
            raise NotificationError("Cannot retry a notification that is already SENT.")
        if reset_attempts:
            row.attempt_count = 0
        elif row.attempt_count >= row.max_attempts:
            row.max_attempts = row.attempt_count + 1
        row.next_attempt_at = _now()
        cls._deliver_single_row(db, row, email_adapter=email_adapter)
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="NOTIFICATION_MANUAL_RETRY",
            target_entity="NotificationOutbox",
            target_id=row.id,
            change_summary={"channel": row.channel, "status": row.status, "attempt_count": row.attempt_count},
        )
        db.flush()
        return row

    @classmethod
    def list_user_inbox(
        cls,
        db: Session,
        *,
        business_id: str,
        user_id: str,
        unread_only: bool = False,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        filters = [
            NotificationInboxItem.business_id == business_id,
            NotificationInboxItem.recipient_user_id == user_id,
        ]
        if unread_only:
            filters.append(NotificationInboxItem.is_read.is_(False))
        total = int(db.execute(select(func.count(NotificationInboxItem.id)).where(and_(*filters))).scalar_one())
        rows = list(
            db.execute(
                select(NotificationInboxItem)
                .where(and_(*filters))
                .order_by(desc(NotificationInboxItem.created_at))
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars().all()
        )
        return {"items": rows, "total": total, "page": page, "page_size": page_size}

    @classmethod
    def unread_count(cls, db: Session, *, business_id: str, user_id: str) -> int:
        return int(
            db.execute(
                select(func.count(NotificationInboxItem.id)).where(
                    and_(
                        NotificationInboxItem.business_id == business_id,
                        NotificationInboxItem.recipient_user_id == user_id,
                        NotificationInboxItem.is_read.is_(False),
                    )
                )
            ).scalar_one()
        )

    @classmethod
    def mark_read(
        cls, db: Session, *, business_id: str, user_id: str, item_id: str, is_read: bool = True
    ) -> NotificationInboxItem:
        item = db.execute(
            select(NotificationInboxItem).where(
                and_(
                    NotificationInboxItem.id == item_id,
                    NotificationInboxItem.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if item is None:
            raise NotificationNotFoundError("Notification not found.")
        if item.recipient_user_id != user_id:
            raise NotificationForbiddenError("Cannot modify another user's notification.")
        item.is_read = is_read
        item.read_at = _now() if is_read else None
        db.flush()
        return item

    @classmethod
    def mark_all_read(cls, db: Session, *, business_id: str, user_id: str) -> int:
        rows = list(
            db.execute(
                select(NotificationInboxItem).where(
                    and_(
                        NotificationInboxItem.business_id == business_id,
                        NotificationInboxItem.recipient_user_id == user_id,
                        NotificationInboxItem.is_read.is_(False),
                    )
                )
            ).scalars().all()
        )
        now = _now()
        for r in rows:
            r.is_read = True
            r.read_at = now
        db.flush()
        return len(rows)

    @classmethod
    def list_outbox(
        cls,
        db: Session,
        *,
        business_id: str,
        status_filter: str | None = None,
        channel: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        filters = [NotificationOutbox.business_id == business_id]
        if status_filter:
            filters.append(NotificationOutbox.status == status_filter.strip().upper())
        if channel:
            filters.append(NotificationOutbox.channel == channel.strip().upper())
        total = int(db.execute(select(func.count(NotificationOutbox.id)).where(and_(*filters))).scalar_one())
        rows = list(
            db.execute(
                select(NotificationOutbox)
                .where(and_(*filters))
                .order_by(desc(NotificationOutbox.created_at))
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars().all()
        )
        return {"items": rows, "total": total, "page": page, "page_size": page_size}
