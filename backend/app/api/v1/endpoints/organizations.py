"""Organization Membership Management endpoints (WP-14B).

Eliminates direct SQL provisioning by providing tenant-isolated, role-enforced
endpoints to list, add, update, and remove organization members with last-owner
protection, self-elevation prevention, and immutable audit logging.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import VALID_MEMBERSHIP_ROLES, get_current_user
from app.core.database import get_db_session
from app.models.finance.audit import FinancialAuditEvent
from app.models.tenant import Business, Organization, OrganizationMembership, UserIdentity

router = APIRouter()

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
    db.add(
        FinancialAuditEvent(
            business_id=biz or organization_id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_category=category,
            target_entity="OrganizationMembership",
            target_id=str(membership_id),
            change_summary={"organization_id": organization_id, **summary},
        )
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
    db.commit()
    return {"removed": True, "membership_id": membership_id, "user_id": removed_user_id}
