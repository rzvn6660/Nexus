"""WP-58S: FastAPI REST endpoints for Granular RBAC & Separation of Duties."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.auth import require_org_permission
from app.core.database import get_db
from app.models.rbac import IamPermissionAuditEvent, IamRoleTemplate
from app.models.tenant import Organization, OrganizationMembership, UserIdentity
from app.services.rbac_service import (
    BUILTIN_ROLE_BLUEPRINTS,
    PERMISSION_CATALOG,
    RbacConflictError,
    RbacError,
    RbacForbiddenError,
    RbacNotFoundError,
    RbacService,
)

router = APIRouter()


class RoleTemplateCreateIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    permissions: list[str] = Field(default_factory=list)


class RoleTemplateUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    permissions: list[str] | None = None
    is_active: bool | None = None


class AssignRoleIn(BaseModel):
    role_template_id: str = Field(..., min_length=1, max_length=36)


class SetOverrideIn(BaseModel):
    permission_code: str = Field(..., min_length=1, max_length=96)
    effect: str = Field(..., pattern="^(ALLOW|DENY|allow|deny)$")
    reason: str | None = Field(default=None, max_length=500)


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, RbacForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, RbacNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, RbacConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, RbacError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Internal server error.")


def _serialize_role(rt: IamRoleTemplate) -> dict[str, Any]:
    return {
        "id": rt.id,
        "organization_id": rt.organization_id,
        "code": rt.code,
        "name": rt.name,
        "description": rt.description,
        "permissions": sorted(rt.permissions_json or []),
        "is_system": rt.is_system,
        "is_active": rt.is_active,
        "created_at": rt.created_at.isoformat() if rt.created_at else None,
    }


@router.get("/catalog")
def get_permission_catalog() -> dict[str, Any]:
    """Return canonical permission codes and universal least-privilege blueprints."""
    return {
        "permissions": [
            {
                "code": p.code,
                "domain": p.domain,
                "label": p.label,
                "sensitivity": p.sensitivity,
            }
            for p in PERMISSION_CATALOG
        ],
        "blueprints": list(BUILTIN_ROLE_BLUEPRINTS),
    }


@router.get("/{org_id}/roles")
def list_role_templates(
    org_id: str,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.members.read")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(IamRoleTemplate)
        .where(IamRoleTemplate.organization_id == org_id)
        .order_by(IamRoleTemplate.code)
    ).scalars().all()
    return [_serialize_role(r) for r in rows]


@router.post("/{org_id}/roles", status_code=status.HTTP_201_CREATED)
def create_role_template(
    org_id: str,
    payload: RoleTemplateCreateIn,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    actor, _, actor_role = auth
    try:
        rt = RbacService.create_role_template(
            db,
            organization_id=org_id,
            actor_id=actor.id,
            actor_role=actor_role,
            code=payload.code,
            name=payload.name,
            description=payload.description,
            permissions=payload.permissions,
        )
        db.commit()
        db.refresh(rt)
        return _serialize_role(rt)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{org_id}/roles/{role_id}")
def update_role_template(
    org_id: str,
    role_id: str,
    payload: RoleTemplateUpdateIn,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    actor, _, actor_role = auth
    try:
        rt = RbacService.update_role_template(
            db,
            organization_id=org_id,
            role_id=role_id,
            actor_id=actor.id,
            actor_role=actor_role,
            name=payload.name,
            description=payload.description,
            permissions=payload.permissions,
            is_active=payload.is_active,
        )
        db.commit()
        db.refresh(rt)
        return _serialize_role(rt)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{org_id}/members/{user_id}/roles", status_code=status.HTTP_201_CREATED)
def assign_role_to_member(
    org_id: str,
    user_id: str,
    payload: AssignRoleIn,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    actor, _, actor_role = auth
    try:
        asgn = RbacService.assign_role(
            db,
            organization_id=org_id,
            actor_id=actor.id,
            actor_role=actor_role,
            target_user_id=user_id,
            role_template_id=payload.role_template_id,
        )
        db.commit()
        return {
            "id": asgn.id,
            "organization_id": asgn.organization_id,
            "user_id": asgn.user_id,
            "role_template_id": asgn.role_template_id,
        }
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.delete("/{org_id}/members/{user_id}/roles/{role_id}")
def revoke_role_from_member(
    org_id: str,
    user_id: str,
    role_id: str,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    actor, _, _ = auth
    try:
        RbacService.revoke_role(
            db,
            organization_id=org_id,
            actor_id=actor.id,
            target_user_id=user_id,
            role_template_id=role_id,
        )
        db.commit()
        return {"status": "revoked"}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.put("/{org_id}/members/{user_id}/overrides")
def set_member_override(
    org_id: str,
    user_id: str,
    payload: SetOverrideIn,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    actor, _, actor_role = auth
    try:
        ov = RbacService.set_permission_override(
            db,
            organization_id=org_id,
            actor_id=actor.id,
            actor_role=actor_role,
            target_user_id=user_id,
            permission_code=payload.permission_code,
            effect=payload.effect,
            reason=payload.reason,
        )
        db.commit()
        return {
            "id": ov.id,
            "permission_code": ov.permission_code,
            "effect": ov.effect,
            "reason": ov.reason,
        }
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{org_id}/me/effective")
def get_my_effective_permissions(
    org_id: str,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("settings.business.read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return the authenticated caller's own effective permissions inside `org_id`."""
    user, _, role_norm = auth
    res = RbacService.resolve_effective_permissions(
        db,
        organization_id=org_id,
        user_id=user.id,
        base_role=role_norm,
    )
    return {
        "user_id": user.id,
        "base_role": res["base_role"],
        "effective_permissions": sorted(res["effective"]),
        "base_permissions": sorted(res["base_permissions"]),
        "assigned_roles": res["assigned_roles"],
        "allow_overrides": sorted(res["allow_overrides"]),
        "deny_overrides": sorted(res["deny_overrides"]),
    }


@router.get("/{org_id}/members/{user_id}/effective")
def get_member_effective_permissions(
    org_id: str,
    user_id: str,
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.members.read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mem = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    res = RbacService.resolve_effective_permissions(
        db,
        organization_id=org_id,
        user_id=user_id,
        base_role=mem.role,
    )
    return {
        "user_id": user_id,
        "base_role": res["base_role"],
        "effective_permissions": sorted(res["effective"]),
        "base_permissions": sorted(res["base_permissions"]),
        "assigned_roles": res["assigned_roles"],
        "allow_overrides": sorted(res["allow_overrides"]),
        "deny_overrides": sorted(res["deny_overrides"]),
    }


@router.get("/{org_id}/audit")
def list_permission_audit_events(
    org_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    auth: tuple[UserIdentity, Organization, str] = Depends(require_org_permission("iam.members.read")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(IamPermissionAuditEvent)
        .where(IamPermissionAuditEvent.organization_id == org_id)
        .order_by(desc(IamPermissionAuditEvent.created_at))
        .limit(limit)
    ).scalars().all()
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "actor_id": r.actor_id,
            "target_user_id": r.target_user_id,
            "permission_code": r.permission_code,
            "detail_json": r.detail_json,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
