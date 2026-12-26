"""Organization Membership Management endpoints (WP-14B).

Eliminates direct SQL provisioning by providing tenant-isolated, role-enforced
endpoints to list, add, update, and remove organization members with last-owner
protection, self-elevation prevention, and immutable audit logging.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.auth import VALID_MEMBERSHIP_ROLES, get_current_user
from app.core.database import get_db_session
from app.core.logging import get_logger
from app.models.finance.audit import FinancialAuditEvent
from app.models.tenant import (
    Business,
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    UserIdentity,
)
from app.services.finance.maker_checker_service import record_financial_audit_event

router = APIRouter()
logger = get_logger(__name__)

# Injectable in-memory sink used only in automated tests (never logs raw tokens)
_invitation_email_sink: list[dict[str, str]] | None = None

ADMIN_MANAGEABLE_ROLES: tuple[str, ...] = ("member", "viewer", "compliance_officer")


class OrgMemberAddIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    role: str = Field(..., min_length=1, max_length=32)


class OrgMemberRoleUpdateIn(BaseModel):
    role: str = Field(..., min_length=1, max_length=32)


def _require_org_manager(
    db: Session,
    organization_id: str,
    current_user: UserIdentity,
    *,
    lock_org: bool = False,
) -> tuple[Organization, OrganizationMembership]:
    stmt = select(Organization).where(Organization.id == organization_id)
    if lock_org:
        stmt = stmt.with_for_update()
    org = db.execute(stmt).scalar_one_or_none()
    if not org or org.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to organization.",
        )
    membership = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if not membership or membership.role not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner or admin membership is required to manage organization members.",
        )
    return org, membership


def _validate_role(role: str) -> str:
    normalized = role.strip().lower()
    if normalized not in VALID_MEMBERSHIP_ROLES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid role '{role}'. Allowed roles: {', '.join(VALID_MEMBERSHIP_ROLES)}.",
        )
    return normalized


def _count_owners(db: Session, organization_id: str) -> int:
    return int(
        db.execute(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == "owner",
            )
        ).scalar_one()
    )


def _record_membership_audit(
    db: Session,
    *,
    organization_id: str,
    actor: UserIdentity,
    actor_role: str,
    category: str,
    membership_id: int,
    summary: dict[str, Any],
) -> None:
    biz = db.execute(
        select(Business.id).where(Business.organization_id == organization_id).limit(1)
    ).scalar_one_or_none()
    record_financial_audit_event(
        db,
        business_id=biz or organization_id,
        actor_id=actor.id,
        actor_role=actor_role,
        event_category=category,
        target_entity="OrganizationMembership",
        target_id=str(membership_id),
        change_summary={"organization_id": organization_id, **summary},
    )


def _serialize_member(m: OrganizationMembership, u: UserIdentity) -> dict[str, Any]:
    return {
        "membership_id": m.id,
        "organization_id": m.organization_id,
        "user_id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": m.role,
        "is_active": u.is_active,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.get("/{organization_id}/members")
def list_organization_members(
    organization_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """List all members of the active organization (owner/admin only)."""
    _require_org_manager(db, organization_id, current_user)
    rows = db.execute(
        select(OrganizationMembership, UserIdentity)
        .join(UserIdentity, OrganizationMembership.user_id == UserIdentity.id)
        .where(OrganizationMembership.organization_id == organization_id)
        .order_by(OrganizationMembership.created_at.asc(), UserIdentity.email.asc())
    ).all()
    return [_serialize_member(m, u) for m, u in rows]


@router.post("/{organization_id}/members", status_code=status.HTTP_201_CREATED)
def add_organization_member(
    organization_id: str,
    payload: OrgMemberAddIn,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Add an existing registered user to the organization."""
    _, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    target_role = _validate_role(payload.role)

    if actor_membership.role != "owner" and target_role not in ADMIN_MANAGEABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot assign owner or admin roles.",
        )

    normalized_email = payload.email.strip().lower()
    target_user = db.execute(
        select(UserIdentity).where(func.lower(UserIdentity.email) == normalized_email)
    ).scalar_one_or_none()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registered user with that email was not found.",
        )
    if not target_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive users cannot be added to an organization.",
        )
    if target_user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Users cannot modify their own membership.",
        )

    existing = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == target_user.id,
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this organization.",
        )

    membership = OrganizationMembership(
        organization_id=organization_id,
        user_id=target_user.id,
        role=target_role,
    )
    db.add(membership)
    db.flush()

    _record_membership_audit(
        db,
        organization_id=organization_id,
        actor=current_user,
        actor_role=actor_membership.role,
        category="ORG_MEMBER_ADD",
        membership_id=membership.id,
        summary={
            "target_user_id": target_user.id,
            "target_email": target_user.email,
            "new_role": target_role,
        },
    )
    db.commit()
    db.refresh(membership)
    return _serialize_member(membership, target_user)


@router.patch("/{organization_id}/members/{membership_id}")
def update_organization_member_role(
    organization_id: str,
    membership_id: int,
    payload: OrgMemberRoleUpdateIn,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Update a member's role with strict hierarchy and last-owner protection."""
    _, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    new_role = _validate_role(payload.role)

    target_membership = db.get(OrganizationMembership, membership_id)
    if not target_membership or target_membership.organization_id != organization_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Membership not found in this organization.",
        )

    if target_membership.user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Users cannot change their own role.",
        )

    if actor_membership.role != "owner" and (
        target_membership.role in ("owner", "admin") or new_role not in ADMIN_MANAGEABLE_ROLES
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot modify owner/admin memberships or assign owner/admin roles.",
        )

    old_role = target_membership.role
    if old_role == "owner" and new_role != "owner" and _count_owners(db, organization_id) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot demote the last owner of the organization.",
        )

    target_membership.role = new_role
    target_user = db.get(UserIdentity, target_membership.user_id)
    assert target_user is not None
    # WP-48: rotate token_version on role change so stale-privilege JWTs expire immediately
    target_user.token_version = int(target_user.token_version or 0) + 1

    _record_membership_audit(
        db,
        organization_id=organization_id,
        actor=current_user,
        actor_role=actor_membership.role,
        category="ORG_MEMBER_ROLE_UPDATE",
        membership_id=target_membership.id,
        summary={
            "target_user_id": target_user.id,
            "target_email": target_user.email,
            "old_role": old_role,
            "new_role": new_role,
        },
    )
    db.commit()
    db.refresh(target_membership)
    return _serialize_member(target_membership, target_user)


@router.delete("/{organization_id}/members/{membership_id}")
def remove_organization_member(
    organization_id: str,
    membership_id: int,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Remove a member from the organization with last-owner protection."""
    _, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)

    target_membership = db.get(OrganizationMembership, membership_id)
    if not target_membership or target_membership.organization_id != organization_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Membership not found in this organization.",
        )

    if target_membership.user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Users cannot remove themselves from the organization.",
        )

    if actor_membership.role != "owner" and target_membership.role in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot remove owner or admin memberships.",
        )

    if target_membership.role == "owner" and _count_owners(db, organization_id) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove the last owner of the organization.",
        )

    target_user = db.get(UserIdentity, target_membership.user_id)
    removed_email = target_user.email if target_user else None
    removed_user_id = target_membership.user_id
    removed_role = target_membership.role

    _record_membership_audit(
        db,
        organization_id=organization_id,
        actor=current_user,
        actor_role=actor_membership.role,
        category="ORG_MEMBER_REMOVE",
        membership_id=target_membership.id,
        summary={
            "target_user_id": removed_user_id,
            "target_email": removed_email,
            "removed_role": removed_role,
        },
    )
    db.delete(target_membership)
    db.flush()
    remaining = int(
        db.execute(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.user_id == removed_user_id
            )
        ).scalar_one()
    )
    if remaining == 0 and target_user is not None:
        target_user.token_version = int(target_user.token_version or 0) + 1
    db.commit()
    return {"removed": True, "membership_id": membership_id, "user_id": removed_user_id}


@router.post("/{organization_id}/members/{membership_id}/suspend")
def suspend_organization_member(
    organization_id: str,
    membership_id: int,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Owner-only account suspension with immediate global session revocation (`token_version += 1`)."""
    _, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    if actor_membership.role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Owner role required to suspend accounts.")
    target_membership = db.get(OrganizationMembership, membership_id)
    if not target_membership or target_membership.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found in this organization.")
    if target_membership.user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Users cannot suspend themselves.")
    if target_membership.role == "owner" and _count_owners(db, organization_id) <= 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot suspend the last owner.")
    target_user = db.get(UserIdentity, target_membership.user_id)
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    target_user.is_active = False
    target_user.token_version = int(target_user.token_version or 0) + 1
    _record_membership_audit(
        db,
        organization_id=organization_id,
        actor=current_user,
        actor_role=actor_membership.role,
        category="ORG_MEMBER_SUSPEND",
        membership_id=target_membership.id,
        summary={"target_user_id": target_user.id, "token_version": target_user.token_version},
    )
    db.commit()
    return {"suspended": True, "user_id": target_user.id, "token_version": target_user.token_version}


@router.post("/{organization_id}/members/{membership_id}/activate")
def activate_organization_member(
    organization_id: str,
    membership_id: int,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Owner-only account reactivation."""
    _, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    if actor_membership.role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Owner role required to activate accounts.")
    target_membership = db.get(OrganizationMembership, membership_id)
    if not target_membership or target_membership.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found in this organization.")
    target_user = db.get(UserIdentity, target_membership.user_id)
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    target_user.is_active = True
    _record_membership_audit(
        db,
        organization_id=organization_id,
        actor=current_user,
        actor_role=actor_membership.role,
        category="ORG_MEMBER_ACTIVATE",
        membership_id=target_membership.id,
        summary={"target_user_id": target_user.id},
    )
    db.commit()
    return {"activated": True, "user_id": target_user.id}


@router.get("/{organization_id}/security-audit")
def list_security_audit_events(
    organization_id: str,
    category: str | None = None,
    page: int = 1,
    page_size: int = 50,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Authorized tenant-scoped security & governance audit log (owner/admin only)."""
    _require_org_manager(db, organization_id, current_user)
    biz_ids = list(
        db.execute(select(Business.id).where(Business.organization_id == organization_id)).scalars().all()
    )
    scopes = [organization_id, *biz_ids]
    fl = [FinancialAuditEvent.business_id.in_(scopes)]
    if category:
        fl.append(FinancialAuditEvent.event_category == category.strip().upper())
    total = int(db.execute(select(func.count(FinancialAuditEvent.id)).where(*fl)).scalar_one())
    safe_page = max(1, page)
    safe_size = max(1, min(page_size, 200))
    rows = db.execute(
        select(FinancialAuditEvent)
        .where(*fl)
        .order_by(FinancialAuditEvent.event_timestamp.desc())
        .offset((safe_page - 1) * safe_size)
        .limit(safe_size)
    ).scalars().all()
    return {
        "organization_id": organization_id,
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "items": [
            {
                "id": r.id,
                "business_id": r.business_id,
                "actor_id": r.actor_id,
                "actor_role": r.actor_role,
                "event_category": r.event_category,
                "target_entity": r.target_entity,
                "target_id": r.target_id,
                "change_summary": r.change_summary,
                "rationale": r.rationale,
                "audit_sequence": r.audit_sequence,
                "event_hash": r.event_hash[:16] if r.event_hash else None,
                "event_timestamp": r.event_timestamp.isoformat() if r.event_timestamp else None,
            }
            for r in rows
        ],
    }


INVITATION_TTL_DAYS = 7


class OrgInvitationCreateIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    role: str = Field(..., min_length=1, max_length=32)


class OrgInvitationAcceptIn(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


def _hash_invitation_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _send_invitation_email(
    *,
    recipient_email: str,
    organization_name: str,
    inviter_name: str,
    role: str,
    accept_url: str,
) -> None:
    """Dispatch single-use organization invitation email without logging raw tokens."""
    if _invitation_email_sink is not None:
        _invitation_email_sink.append(
            {
                "to": recipient_email,
                "organization_name": organization_name,
                "inviter_name": inviter_name,
                "role": role,
                "accept_url": accept_url,
            }
        )
        return

    from app.analytics.pulse.notifications.base import NotificationPayload
    from app.analytics.pulse.notifications.email import EmailNotificationAdapter

    from_email = os.environ.get("RECOVERY_FROM_EMAIL", "no-reply@nexus.internal")
    try:
        adapter = EmailNotificationAdapter(from_email=from_email)
        result = adapter.send_notification(
            NotificationPayload(
                report_id=f"org_inv_{uuid4().hex[:12]}",
                business_id="organization_invitation",
                business_name=organization_name,
                report_title="Organization Invitation",
                period_label=f"Expires in {INVITATION_TTL_DAYS} days",
                messaging_summary=f"You are invited to join {organization_name} on NEXUS.",
                executive_summary=f"{inviter_name} invited you to join {organization_name} as {role}.",
                report_url=accept_url,
                recipient_name="NEXUS User",
                recipient_destination=recipient_email,
                is_test=False,
                metadata={
                    "purpose": "organization_invitation",
                    "inviter_name": inviter_name,
                    "role": role,
                },
            )
        )
        if getattr(result, "status", None) and str(result.status).endswith("FAILED"):
            logger.warning("SECURITY: Organization invitation email dispatch reported FAILED status.")
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "SECURITY: Organization invitation email dispatch error (%s).",
            type(exc).__name__,
        )


def _issue_and_dispatch_invitation(
    db: Session,
    *,
    org: Organization,
    actor: UserIdentity,
    actor_membership: OrganizationMembership,
    normalized_email: str,
    target_role: str,
    audit_category: str,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    db.execute(
        update(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == org.id,
            OrganizationInvitation.email == normalized_email,
            OrganizationInvitation.accepted_at.is_(None),
            OrganizationInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    raw_token = secrets.token_urlsafe(32)
    inv = OrganizationInvitation(
        organization_id=org.id,
        email=normalized_email,
        role=target_role,
        token_hash=_hash_invitation_token(raw_token),
        invited_by_user_id=actor.id,
        expires_at=now + timedelta(days=INVITATION_TTL_DAYS),
    )
    db.add(inv)
    db.flush()

    _record_membership_audit(
        db,
        organization_id=org.id,
        actor=actor,
        actor_role=actor_membership.role,
        category=audit_category,
        membership_id=0,
        summary={"invitation_id": inv.id, "target_email": normalized_email, "role": target_role},
    )
    db.commit()
    db.refresh(inv)

    base_url = (os.environ.get("APP_PUBLIC_URL") or "http://127.0.0.1:3001").rstrip("/")
    _send_invitation_email(
        recipient_email=normalized_email,
        organization_name=org.name,
        inviter_name=actor.full_name or actor.email,
        role=target_role,
        accept_url=f"{base_url}/accept-invitation?token={raw_token}",
    )
    return _serialize_invitation(inv, now)


def _serialize_invitation(inv: OrganizationInvitation, now: datetime) -> dict[str, Any]:
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=UTC)
    if inv.accepted_at is not None:
        inv_status = "accepted"
    elif inv.revoked_at is not None:
        inv_status = "revoked"
    elif exp < now:
        inv_status = "expired"
    else:
        inv_status = "pending"
    return {
        "id": inv.id,
        "organization_id": inv.organization_id,
        "email": inv.email,
        "role": inv.role,
        "status": inv_status,
        "expires_at": exp.isoformat(),
        "accepted_at": inv.accepted_at.isoformat() if inv.accepted_at else None,
        "revoked_at": inv.revoked_at.isoformat() if inv.revoked_at else None,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
    }


@router.get("/{organization_id}/invitations")
def list_organization_invitations(
    organization_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """List organization invitations (owner/admin only)."""
    _require_org_manager(db, organization_id, current_user)
    now = datetime.now(UTC)
    rows = db.execute(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.organization_id == organization_id)
        .order_by(OrganizationInvitation.created_at.desc())
    ).scalars().all()
    return [_serialize_invitation(inv, now) for inv in rows]


@router.post("/{organization_id}/invitations", status_code=status.HTTP_201_CREATED)
def create_organization_invitation(
    organization_id: str,
    payload: OrgInvitationCreateIn,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Create a hashed single-use invitation and dispatch email without user enumeration."""
    org, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    target_role = _validate_role(payload.role)
    if actor_membership.role != "owner" and target_role not in ADMIN_MANAGEABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot invite owner or admin roles.",
        )

    normalized_email = payload.email.strip().lower()
    existing_member = db.execute(
        select(OrganizationMembership)
        .join(UserIdentity, OrganizationMembership.user_id == UserIdentity.id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            func.lower(UserIdentity.email) == normalized_email,
        )
    ).scalar_one_or_none()
    if existing_member:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this organization.",
        )

    return _issue_and_dispatch_invitation(
        db,
        org=org,
        actor=current_user,
        actor_membership=actor_membership,
        normalized_email=normalized_email,
        target_role=target_role,
        audit_category="ORG_INVITATION_CREATED",
    )


@router.post("/{organization_id}/invitations/{invitation_id}/resend")
def resend_organization_invitation(
    organization_id: str,
    invitation_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Invalidate the old invitation token and issue/send a fresh single-use invitation."""
    org, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    inv = db.execute(
        select(OrganizationInvitation).where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found in this organization.",
        )
    if inv.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Accepted invitations cannot be resent.",
        )
    if actor_membership.role != "owner" and inv.role not in ADMIN_MANAGEABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot resend owner or admin invitations.",
        )
    return _issue_and_dispatch_invitation(
        db,
        org=org,
        actor=current_user,
        actor_membership=actor_membership,
        normalized_email=inv.email,
        target_role=inv.role,
        audit_category="ORG_INVITATION_RESENT",
    )


@router.post("/{organization_id}/invitations/{invitation_id}/revoke")
def revoke_organization_invitation(
    organization_id: str,
    invitation_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Revoke a pending organization invitation (owner/admin only)."""
    _, actor_membership = _require_org_manager(db, organization_id, current_user, lock_org=True)
    inv = db.execute(
        select(OrganizationInvitation).where(
            OrganizationInvitation.id == invitation_id,
            OrganizationInvitation.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found in this organization.",
        )
    if inv.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Accepted invitations cannot be revoked.",
        )
    now = datetime.now(UTC)
    if inv.revoked_at is None:
        inv.revoked_at = now
        _record_membership_audit(
            db,
            organization_id=organization_id,
            actor=current_user,
            actor_role=actor_membership.role,
            category="ORG_INVITATION_REVOKED",
            membership_id=0,
            summary={"invitation_id": inv.id, "target_email": inv.email},
        )
        db.commit()
        db.refresh(inv)
    return _serialize_invitation(inv, now)


@router.post("/invitations/accept")
def accept_organization_invitation(
    payload: OrgInvitationAcceptIn,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Atomically accept a single-use invitation matching the authenticated user's email."""
    now = datetime.now(UTC)
    token_hash = _hash_invitation_token(payload.token.strip())
    inv = db.execute(
        select(OrganizationInvitation).where(OrganizationInvitation.token_hash == token_hash)
    ).scalar_one_or_none()
    if not inv or inv.accepted_at is not None or inv.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, revoked, or already-used invitation.",
        )
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=UTC)
    if exp < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation has expired.",
        )
    if inv.email.lower() != current_user.email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation was issued for a different email address.",
        )

    claim = db.execute(
        update(OrganizationInvitation)
        .where(
            OrganizationInvitation.id == inv.id,
            OrganizationInvitation.accepted_at.is_(None),
            OrganizationInvitation.revoked_at.is_(None),
        )
        .values(accepted_at=now)
    )
    if claim.rowcount != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, revoked, or already-used invitation.",
        )

    existing = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == inv.organization_id,
            OrganizationMembership.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if existing:
        membership = existing
    else:
        membership = OrganizationMembership(
            organization_id=inv.organization_id,
            user_id=current_user.id,
            role=inv.role,
        )
        db.add(membership)
        db.flush()

    _record_membership_audit(
        db,
        organization_id=inv.organization_id,
        actor=current_user,
        actor_role=membership.role,
        category="ORG_INVITATION_ACCEPTED",
        membership_id=membership.id,
        summary={"invitation_id": inv.id, "role": membership.role},
    )
    db.commit()
    return {
        "accepted": True,
        "organization_id": inv.organization_id,
        "membership_id": membership.id,
        "role": membership.role,
    }
