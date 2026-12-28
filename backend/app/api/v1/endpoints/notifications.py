"""WP-50B: FastAPI REST endpoints for durable notifications (`/api/v1/notifications`).

Strict privacy & access controls:
- In-app inbox endpoints are strictly isolated to the authenticated user AND tenant business.
- Outbox, provider status, manual dispatch, and retry require `owner` or `admin` role.
- Recipient emails are redacted in outbox responses.
- No background scheduler is started by any endpoint.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import FinanceAuthContext, require_finance_approver, require_finance_read
from app.core.database import get_db
from app.models.notifications import NotificationInboxItem, NotificationOutbox
from app.services.notification_service import (
    NotificationError,
    NotificationForbiddenError,
    NotificationNotFoundError,
    NotificationService,
    mask_email,
)

router = APIRouter()


class MarkReadIn(BaseModel):
    is_read: bool = True


class ProcessOutboxIn(BaseModel):
    batch_size: int = 50
    include_not_configured: bool = False


class RetryOutboxIn(BaseModel):
    reset_attempts: bool = False


def _http_err(exc: Exception) -> HTTPException:
    if isinstance(exc, NotificationNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, NotificationForbiddenError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, NotificationError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="Internal server error.")


def _ser_inbox(item: NotificationInboxItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "event_type": item.event_type,
        "title": item.title,
        "message": item.message,
        "source_entity_type": item.source_entity_type,
        "source_entity_id": item.source_entity_id,
        "priority": item.priority,
        "is_read": item.is_read,
        "read_at": item.read_at.isoformat() if item.read_at else None,
        "created_at": item.created_at.isoformat(),
    }


def _ser_outbox(row: NotificationOutbox) -> dict[str, Any]:
    return {
        "id": row.id,
        "event_type": row.event_type,
        "channel": row.channel,
        "recipient_user_id": row.recipient_user_id,
        "recipient_email_masked": mask_email(row.recipient_email),
        "recipient_role": row.recipient_role,
        "subject": row.subject,
        "priority": row.priority,
        "status": row.status,
        "attempt_count": row.attempt_count,
        "max_attempts": row.max_attempts,
        "next_attempt_at": row.next_attempt_at.isoformat() if row.next_attempt_at else None,
        "last_error": row.last_error,
        "provider_name": row.provider_name,
        "external_message_id": row.external_message_id,
        "source_entity_type": row.source_entity_type,
        "source_entity_id": row.source_entity_id,
        "dispatched_at": row.dispatched_at.isoformat() if row.dispatched_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/{business_id}/status", summary="Notification Channel Configuration Status (Owner/Admin)")
def get_notification_status(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
) -> dict[str, Any]:
    return NotificationService.get_provider_status()


@router.get("/{business_id}/inbox", summary="Current User's In-App Notification Inbox")
def list_inbox(
    business_id: str,
    unread_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = NotificationService.list_user_inbox(
        db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        unread_only=unread_only,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [_ser_inbox(i) for i in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.get("/{business_id}/unread-count", summary="Current User's Unread Notification Count")
def get_unread_count(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return {
        "unread_count": NotificationService.unread_count(
            db, business_id=ctx.business.id, user_id=ctx.user.id
        )
    }


@router.post("/{business_id}/inbox/{item_id}/read", summary="Mark In-App Notification Read/Unread")
def mark_notification_read(
    business_id: str,
    item_id: str,
    payload: MarkReadIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        item = NotificationService.mark_read(
            db,
            business_id=ctx.business.id,
            user_id=ctx.user.id,
            item_id=item_id,
            is_read=payload.is_read,
        )
        db.commit()
        return _ser_inbox(item)
    except (NotificationError, NotificationNotFoundError, NotificationForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/inbox/mark-all-read", summary="Mark All Current User Notifications Read")
def mark_all_notifications_read(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    updated = NotificationService.mark_all_read(
        db, business_id=ctx.business.id, user_id=ctx.user.id
    )
    db.commit()
    return {"updated_count": updated}


@router.get("/{business_id}/outbox/summary", summary="Notification Outbox Status Summary (Owner/Admin)")
def get_outbox_summary(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from sqlalchemy import func, select

    rows = db.execute(
        select(NotificationOutbox.status, func.count(NotificationOutbox.id))
        .where(NotificationOutbox.business_id == ctx.business.id)
        .group_by(NotificationOutbox.status)
    ).all()
    counts = {
        "QUEUED": 0,
        "PROCESSING": 0,
        "SENT": 0,
        "FAILED": 0,
        "DEAD_LETTER": 0,
        "NOT_CONFIGURED": 0,
    }
    for st, cnt in rows:
        counts[str(st)] = int(cnt)
    total = sum(counts.values())
    return {
        "counts": counts,
        "total": total,
        "attention_required": counts["FAILED"] + counts["DEAD_LETTER"],
    }


@router.get("/{business_id}/outbox", summary="Notification Delivery Outbox (Owner/Admin)")
def list_outbox(
    business_id: str,
    status_filter: str | None = Query(None, alias="status"),
    channel: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = NotificationService.list_outbox(
        db,
        business_id=ctx.business.id,
        status_filter=status_filter,
        channel=channel,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [_ser_outbox(r) for r in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.post("/{business_id}/outbox/process", summary="Manual Notification Outbox Dispatch (No Scheduler)")
def process_outbox(
    business_id: str,
    payload: ProcessOutboxIn,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    res = NotificationService.process_outbox_batch(
        db,
        business_id=ctx.business.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        batch_size=payload.batch_size,
        include_not_configured=payload.include_not_configured,
    )
    db.commit()
    return res


@router.post("/{business_id}/outbox/{outbox_id}/retry", summary="Manual Retry For Failed/Dead-Letter Notification")
def retry_outbox_item(
    business_id: str,
    outbox_id: str,
    payload: RetryOutboxIn,
    ctx: FinanceAuthContext = Depends(require_finance_approver),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        row = NotificationService.manual_retry(
            db,
            business_id=ctx.business.id,
            outbox_id=outbox_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            reset_attempts=payload.reset_attempts,
        )
        db.commit()
        return _ser_outbox(row)
    except (NotificationError, NotificationNotFoundError, NotificationForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)
