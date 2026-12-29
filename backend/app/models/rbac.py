"""WP-58S: Tenant-scoped Granular RBAC ORM models.

Supports:
- Custom organization role templates (iam_role_templates)
- User-to-role-template assignments (iam_user_role_assignments)
- Explicit ALLOW/DENY per-user permission overrides (iam_user_permission_overrides)
- Append-only IAM permission audit events (iam_permission_audit_events)

Universal platform capability: no company-specific data or hardcoded tenants.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class IamRoleTemplate(Base, TimestampMixin):
    """Tenant-scoped custom role template holding canonical permission codes."""

    __tablename__ = "iam_role_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    permissions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_iam_role_templates_org_code"),
        Index("ix_iam_role_templates_org_active", "organization_id", "is_active"),
    )


class IamUserRoleAssignment(Base):
    """Assigns a tenant-scoped role template to an organization member."""

    __tablename__ = "iam_user_role_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_template_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("iam_role_templates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "user_id",
            "role_template_id",
            name="uq_iam_user_role_assignment",
        ),
    )


class IamUserPermissionOverride(Base, TimestampMixin):
    """Per-user explicit ALLOW or DENY permission override within an organization.

    Explicit DENY always takes precedence over role templates and ALLOW grants.
    """

    __tablename__ = "iam_user_permission_overrides"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    permission_code: Mapped[str] = mapped_column(String(96), nullable=False)
    effect: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    granted_by: Mapped[str | None] = mapped_column(String(36), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "user_id",
            "permission_code",
            name="uq_iam_user_perm_override",
        ),
        CheckConstraint("effect IN ('ALLOW', 'DENY')", name="chk_iam_override_effect"),
    )


class IamPermissionAuditEvent(Base):
    """Append-only audit trail for IAM role/permission changes and sensitive denials."""

    __tablename__ = "iam_permission_audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    target_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    permission_code: Mapped[str | None] = mapped_column(String(96), nullable=True)
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True
    )
