"""Tenant authorization context and FastAPI authentication dependencies (Phase 15E & 15I).

Enforces server-side authorization:
- Extracts and verifies JWT credentials from Authorization: Bearer <token>
- Resolves authenticated UserIdentity
- Validates OrganizationMembership and Business ownership
- Strictly prevents Insecure Direct Object Reference (IDOR) attacks
"""

from dataclasses import dataclass
from typing import Any
from fastapi import Depends, Header, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db_session
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import api_key_header
from app.core.security_events import SEC_CROSS_TENANT_ATTEMPT, emit_security_event
from app.core.tenant_rls import bind_request_tenant_context
from app.models.tenant import (
    Business,
    Organization,
    OrganizationMembership,
    UserIdentity,
)
from app.services.auth_service import AuthService

bearer_security = HTTPBearer(auto_error=False)
logger = get_logger(__name__)

VALID_MEMBERSHIP_ROLES: tuple[str, ...] = (
    "owner",
    "admin",
    "member",
    "viewer",
    "compliance_officer",
)

FINANCE_READ_ROLES: tuple[str, ...] = VALID_MEMBERSHIP_ROLES
FINANCE_OPERATION_ROLES: tuple[str, ...] = ("owner", "admin")
FINANCE_APPROVAL_ROLES: tuple[str, ...] = ("owner", "admin")
FINANCE_OWNER_ROLES: tuple[str, ...] = ("owner",)


def get_user_active_organization_ids(db: Session, user_id: str) -> list[str]:
    """
    Return IDs of active organizations where the user holds an active authorized role (owner, admin, member).
    Rejects inactive, revoked, disabled, unknown, or empty membership roles.
    """
    return list(
        db.execute(
            select(OrganizationMembership.organization_id)
            .join(Organization, OrganizationMembership.organization_id == Organization.id)
            .where(
                OrganizationMembership.user_id == user_id,
                Organization.status == "active",
                OrganizationMembership.role.in_(VALID_MEMBERSHIP_ROLES),
            )
        ).scalars().all()
    )


@dataclass
class TenantContext:
    """Authenticated user context with verified organization and business workspace."""
    user: UserIdentity
    organization: Organization
    business: Business
    role: str

    @property
    def organization_id(self) -> str:
        return self.organization.id

    @property
    def business_id(self) -> str:
        return self.business.id

    @property
    def user_id(self) -> str:
        return self.user.id


def _verify_token_version(payload: dict, user: UserIdentity) -> None:
    """Enforce global session invalidation via JWT `tv` claim vs `users.token_version`."""
    token_tv = payload.get("tv", 0)
    user_tv = getattr(user, "token_version", 0) or 0
    try:
        token_tv_int = int(token_tv)
    except (TypeError, ValueError):
        token_tv_int = -1
    if isinstance(token_tv, bool) or token_tv_int != int(user_tv):
        logger.warning("SECURITY: Revoked or malformed token_version rejected user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated due to password change. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_user(
    bearer_creds: HTTPAuthorizationCredentials | None = Security(bearer_security),
    x_api_key: str | None = Security(api_key_header),
    db: Session = Depends(get_db_session),
) -> UserIdentity:
    """
    Authenticate request via JWT Bearer token or API key (when API_KEY_ENABLED).
    Raises HTTP 401 if token is missing, expired, or invalid.
    """
    if settings.API_KEY_ENABLED and settings.API_KEY:
        token = x_api_key or (bearer_creds.credentials if bearer_creds else None)
        if token == settings.API_KEY:
            system_user = db.execute(
                select(UserIdentity).where(UserIdentity.email == "system@nexus.internal")
            ).scalar_one_or_none()
            if not system_user:
                sys_org = db.execute(
                    select(Organization).where(Organization.id == "org_system_service")
                ).scalar_one_or_none()
                if not sys_org:
                    sys_org = Organization(id="org_system_service", name="System Service Org", slug="system-service-org")
                    db.add(sys_org)
                    db.flush()
                system_user = UserIdentity(
                    id="usr_system_service",
                    email="system@nexus.internal",
                    full_name="NEXUS System Service",
                    password_hash="N/A",
                    is_active=True,
                    is_verified=True,
                )
                db.add(system_user)
                db.flush()
                sys_mem = OrganizationMembership(
                    user_id=system_user.id,
                    organization_id=sys_org.id,
                    role="owner",
                )
                db.add(sys_mem)
                sys_biz = db.execute(
                    select(Business).where(Business.id == "biz_system_service")
                ).scalar_one_or_none()
                if not sys_biz:
                    sys_biz = Business(
                        id="biz_system_service",
                        organization_id=sys_org.id,
                        name="System Primary Business",
                    )
                    db.add(sys_biz)
                db.commit()
                db.refresh(system_user)
            return system_user
    if not bearer_creds or not bearer_creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided. Include 'Authorization: Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = AuthService.decode_access_token(bearer_creds.credentials)
    user_id = payload.get("sub")
    if not user_id:
        logger.warning("SECURITY: Malformed JWT token rejected — missing sub claim")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token: missing user ID subject.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.execute(
        select(UserIdentity).where(UserIdentity.id == user_id)
    ).scalar_one_or_none()

    if not user:
        logger.warning("SECURITY: JWT token references non-existent user_id=%s", user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account associated with this token was not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        logger.warning("SECURITY: Deactivated account access attempt user_id=%s", user_id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    _verify_token_version(payload, user)
    return user


def get_auth_context(
    request: Request,
    current_user: UserIdentity = Depends(get_current_user),
    x_business_id: str | None = Header(default=None, alias="X-Business-ID"),
    db: Session = Depends(get_db_session),
) -> TenantContext:
    """
    Resolve tenant boundary and verify authorization for requested business workspace.
    
    Guarantees:
    - Resolves organization membership for current_user
    - Validates business ownership
    - Throws HTTP 403 if user attempts to access a business outside their organizations (IDOR defense)
    - Never accepts organization_id or business_id blindly from client
    """
    # Check requested business_id from header or query param
    target_business_id = (
        x_business_id if isinstance(x_business_id, str) and x_business_id else None
    ) or request.query_params.get("business_id")

    # Fetch user memberships in active organizations with active authorized roles
    stmt = (
        select(OrganizationMembership, Organization)
        .join(Organization, OrganizationMembership.organization_id == Organization.id)
        .where(
            OrganizationMembership.user_id == current_user.id,
            Organization.status == "active",
            OrganizationMembership.role.in_(VALID_MEMBERSHIP_ROLES),
        )
    )
    results = db.execute(stmt).all()

    if not results:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a member of any active organization.",
        )

    user_org_ids = [org.id for _, org in results]
    memberships_by_org = {org.id: (m, org) for m, org in results}

    if target_business_id:
        # User explicitly requested a specific business workspace
        biz = db.execute(
            select(Business).where(Business.id == target_business_id)
        ).scalar_one_or_none()

        if not biz:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Business workspace '{target_business_id}' does not exist.",
            )

        # IDOR Defense: Check if business belongs to one of user's organizations
        if biz.organization_id not in user_org_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You do not have permission to access this business workspace.",
            )

        # Phase 1K.5: Prevent archived or soft-deleted businesses from participating in active workflows
        if biz.deleted_at is not None or (biz.status or "").lower() == "archived":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Business workspace '{target_business_id}' is archived or deleted.",
            )

        membership, org = memberships_by_org[biz.organization_id]
        return TenantContext(
            user=current_user,
            organization=org,
            business=biz,
            role=membership.role,
        )

    # If no specific business requested, pick user's primary/first available active business
    biz_stmt = (
        select(Business)
        .where(Business.organization_id.in_(user_org_ids))
        .where(Business.status == "active")
        .where(Business.deleted_at.is_(None))
        .order_by(Business.created_at.asc())
    )
    primary_biz = db.execute(biz_stmt).scalars().first()

    if not primary_biz:
        # Fallback to any non-archived, non-deleted business under user's orgs (e.g. during onboarding)
        primary_biz = db.execute(
            select(Business)
            .where(Business.organization_id.in_(user_org_ids))
            .where(Business.deleted_at.is_(None))
            .where(Business.status != "archived")
        ).scalars().first()

    if not primary_biz:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No business workspace configured for user's organization. Please complete onboarding.",
        )

    membership, org = memberships_by_org[primary_biz.organization_id]
    return TenantContext(
        user=current_user,
        organization=org,
        business=primary_biz,
        role=membership.role,
    )


def get_optional_current_user(
    bearer_creds: HTTPAuthorizationCredentials | None = Security(bearer_security),
    db: Session = Depends(get_db_session),
) -> UserIdentity | None:
    """
    Resolve authenticated user if Bearer token is provided.
    Raises HTTP 401 if a token IS provided but is expired, revoked, or invalid.
    Returns None if no credentials were provided at all.
    """
    if not bearer_creds or not bearer_creds.credentials:
        return None

    payload = AuthService.decode_access_token(bearer_creds.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token: missing user ID subject.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.execute(
        select(UserIdentity).where(UserIdentity.id == user_id)
    ).scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account associated with this token was not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    _verify_token_version(payload, user)
    return user


def verify_user_business_access(
    db: Session,
    user: UserIdentity | None,
    business_id: str,
    action: str = "access",
    allow_archived: bool = False,
) -> Business:
    """
    Strictly verify that the user is authenticated and belongs to the organization
    owning the requested business_id.
    """
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication credentials required to {action} this business workspace.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    biz = db.execute(select(Business).where(Business.id == business_id)).scalar_one_or_none()
    if not biz:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Business workspace '{business_id}' does not exist.",
        )

    user_org_ids = get_user_active_organization_ids(db, user.id)

    if biz.organization_id not in user_org_ids:
        logger.warning(
            "SECURITY: IDOR attempt — user_id=%s attempted to %s business_id=%s (org_id=%s not in user orgs)",
            user.id, action, business_id, biz.organization_id,
        )
        emit_security_event(
            SEC_CROSS_TENANT_ATTEMPT,
            severity="WARNING",
            organization_id=biz.organization_id,
            business_id=business_id,
            actor_id=user.id,
            target=action,
            outcome="DENIED",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: You do not have permission to access this business workspace.",
        )

    if not allow_archived and (biz.deleted_at is not None or (biz.status or "").lower() == "archived"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Business workspace '{business_id}' is archived or deleted.",
        )

    # WP-53: Bind verified server-side tenant context for transaction-local PostgreSQL RLS.
    bind_request_tenant_context(db, organization_id=biz.organization_id, business_id=biz.id)
    return biz


def verify_path_business_access(
    business_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Business:
    """
    FastAPI path dependency: validates caller authentication and tenant IDOR access
    for endpoints accepting {business_id} in their route path.
    """
    return verify_user_business_access(db, current_user, business_id, action="access finance records for")


@dataclass(frozen=True)
class FinanceAuthContext:
    """Verified caller identity, normalized membership role, and target business workspace."""

    user: UserIdentity
    organization_id: str
    business: Business
    role: str

    @property
    def actor_id(self) -> str:
        return self.user.id

    @property
    def business_id(self) -> str:
        return self.business.id

    @property
    def is_read_only(self) -> bool:
        return self.role not in FINANCE_OPERATION_ROLES


def verify_user_business_role(
    db: Session,
    user: UserIdentity | None,
    business_id: str,
    allowed_roles: tuple[str, ...],
    action: str = "access financial records for",
    allow_archived: bool = False,
) -> FinanceAuthContext:
    """
    Enforce authentication, tenant/business boundary, and membership RBAC for Finance endpoints.

    Fails closed when:
    - caller principal or actor_id is missing (HTTP 401),
    - tenant/business boundary check fails (HTTP 403/404),
    - caller lacks an active OrganizationMembership matching `allowed_roles` (HTTP 403).
    """
    biz = verify_user_business_access(
        db, user, business_id, action=action, allow_archived=allow_archived
    )
    if not user or not (user.id or "").strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user identity is required for financial operations.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    membership = (
        db.execute(
            select(OrganizationMembership)
            .join(Organization, OrganizationMembership.organization_id == Organization.id)
            .where(
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.organization_id == biz.organization_id,
                Organization.status == "active",
            )
        )
        .scalars()
        .first()
    )

    normalized_role = (membership.role or "").strip().lower() if membership else ""
    if normalized_role not in VALID_MEMBERSHIP_ROLES or normalized_role not in allowed_roles:
        logger.warning(
            "SECURITY: RBAC denial — user_id=%s role='%s' attempted to %s business_id=%s (required=%s)",
            user.id,
            normalized_role or "none",
            action,
            business_id,
            ",".join(allowed_roles),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Insufficient permissions: role '{normalized_role or 'none'}' cannot {action}. "
                f"Required role: {', '.join(allowed_roles)}."
            ),
        )

    return FinanceAuthContext(
        user=user,
        organization_id=biz.organization_id,
        business=biz,
        role=normalized_role,
    )


def require_finance_read(
    business_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FinanceAuthContext:
    """FastAPI dependency permitting read-only Finance & BI access to active org members."""
    return verify_user_business_role(
        db=db,
        user=current_user,
        business_id=business_id,
        allowed_roles=FINANCE_READ_ROLES,
        action="read financial records for",
    )


def require_finance_operator(
    business_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FinanceAuthContext:
    """FastAPI dependency restricting operational financial writes/postings to owner or admin."""
    return verify_user_business_role(
        db=db,
        user=current_user,
        business_id=business_id,
        allowed_roles=FINANCE_OPERATION_ROLES,
        action="modify or post financial records for",
    )


def require_finance_approver(
    business_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FinanceAuthContext:
    """FastAPI dependency restricting financial approvals, settlements, and period locks to owner or admin."""
    return verify_user_business_role(
        db=db,
        user=current_user,
        business_id=business_id,
        allowed_roles=FINANCE_APPROVAL_ROLES,
        action="approve or finalize financial actions for",
    )


def require_finance_owner(
    business_id: str,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> FinanceAuthContext:
    """FastAPI dependency restricting high-risk executive governance (period reopen, CFO sign-off) to owner."""
    return verify_user_business_role(
        db=db,
        user=current_user,
        business_id=business_id,
        allowed_roles=FINANCE_OWNER_ROLES,
        action="execute owner-level financial governance for",
    )


def require_permission(permission_code: str):
    """WP-58S: Centralized granular RBAC dependency for business-scoped endpoints.

    Fails closed when tenant, user, membership, or permission code is missing/denied.
    Records a redacted `PERMISSION_DENIED` audit event without exposing private payloads.
    """
    from app.services.rbac_service import ALL_PERMISSION_CODES, RbacService

    if permission_code not in ALL_PERMISSION_CODES:
        raise ValueError(f"Unknown RBAC permission code: '{permission_code}'.")

    def _dependency(
        business_id: str,
        current_user: UserIdentity = Depends(get_current_user),
        db: Session = Depends(get_db_session),
    ) -> FinanceAuthContext:
        ctx = verify_user_business_role(
            db=db,
            user=current_user,
            business_id=business_id,
            allowed_roles=FINANCE_READ_ROLES,
            action=f"access '{permission_code}' for",
        )
        allowed = RbacService.has_permission(
            db,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            base_role=ctx.role,
            permission_code=permission_code,
        )
        if not allowed:
            try:
                RbacService.record_audit(
                    db,
                    organization_id=ctx.organization_id,
                    business_id=ctx.business.id,
                    actor_id=ctx.user.id,
                    event_type="PERMISSION_DENIED",
                    permission_code=permission_code,
                    detail_json={"base_role": ctx.role},
                )
                db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: '{permission_code}'.",
            )
        return ctx

    return _dependency


def require_org_permission(permission_code: str):
    """WP-58S: Centralized granular RBAC dependency for organization-scoped IAM endpoints."""
    from app.services.rbac_service import ALL_PERMISSION_CODES, RbacService

    if permission_code not in ALL_PERMISSION_CODES:
        raise ValueError(f"Unknown RBAC permission code: '{permission_code}'.")

    def _dependency(
        org_id: str,
        current_user: UserIdentity = Depends(get_current_user),
        db: Session = Depends(get_db_session),
    ) -> tuple[UserIdentity, Organization, str]:
        org = db.execute(select(Organization).where(Organization.id == org_id)).scalar_one_or_none()
        if not org:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
        mem = db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == current_user.id,
            )
        ).scalar_one_or_none()
        if not mem or mem.role not in VALID_MEMBERSHIP_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied for this organization.",
            )
        role_norm = mem.role.strip().lower()
        if not RbacService.has_permission(
            db,
            organization_id=org_id,
            user_id=current_user.id,
            base_role=role_norm,
            permission_code=permission_code,
        ):
            try:
                RbacService.record_audit(
                    db,
                    organization_id=org_id,
                    actor_id=current_user.id,
                    event_type="PERMISSION_DENIED",
                    permission_code=permission_code,
                    detail_json={"base_role": role_norm},
                )
                db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: '{permission_code}'.",
            )
        return current_user, org, role_norm

    return _dependency


def verify_user_document_access(
    db: Session,
    user: UserIdentity | None,
    doc_business_id: str | None,
    is_global: bool,
    requested_business_id: str | None = None,
) -> None:
    """Enforce multi-tenant boundary on KnowledgeDocument access."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to access knowledge documents.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if is_global:
        return

    if doc_business_id is not None:
        if requested_business_id and requested_business_id != doc_business_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Knowledge document belongs to another business workspace.",
            )
        verify_user_business_access(db, user, doc_business_id, action="access documents of")


def verify_user_analysis_access(
    db: Session,
    user: UserIdentity | None,
    run_business_id: str | None,
    requested_business_id: str | None = None,
) -> None:
    """Enforce multi-tenant boundary on AnalysisRun access."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to access analysis runs.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if run_business_id is not None:
        if requested_business_id and requested_business_id != run_business_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Analysis run belongs to another business workspace.",
            )
        verify_user_business_access(db, user, run_business_id, action="access analysis run of")


def verify_user_decision_access(
    db: Session,
    user: UserIdentity | None,
    record_business_id: str | None,
    requested_business_id: str | None = None,
) -> None:
    """Enforce multi-tenant boundary on DecisionRecord access."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to access decision records.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if record_business_id is not None:
        if requested_business_id and requested_business_id != record_business_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Decision record belongs to another business workspace.",
            )
        verify_user_business_access(db, user, record_business_id, action="access decision record of")
