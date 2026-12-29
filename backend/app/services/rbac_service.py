"""WP-58S: Universal Granular RBAC & Separation-of-Duties Service.

Provides:
- Canonical permission taxonomy across CRM, Procurement, Approvals, Inventory,
  Projects, HR, Finance, Settings, and IAM.
- Built-in least-privilege role template blueprints (pure reference definitions;
  never auto-assigned during migration and containing zero company names).
- Effective permission resolution:
    1. `owner` holds all canonical permissions (still subject to Maker/Checker SoD).
    2. Base coarse-role defaults (strictly excluding sensitive finance posting,
       payments, payroll disbursement, and IAM role editing from non-owners).
    3. Union of active tenant-scoped `IamRoleTemplate` assignments.
    4. Explicit per-user `ALLOW` overrides added.
    5. Explicit per-user `DENY` overrides ALWAYS removed last (DENY wins).
- Privilege-escalation guards (no self-assignment, no granting unheld permissions).
- Safe append-only audit trail (`iam_permission_audit_events`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.rbac import (
    IamPermissionAuditEvent,
    IamRoleTemplate,
    IamUserPermissionOverride,
    IamUserRoleAssignment,
)
from app.models.tenant import OrganizationMembership


class RbacError(ValueError):
    """Domain error for RBAC validation failures."""


class RbacForbiddenError(PermissionError):
    """Raised when an actor attempts privilege escalation or unauthorized IAM changes."""


class RbacConflictError(ValueError):
    """Raised on duplicate role template codes within an organization."""


class RbacNotFoundError(LookupError):
    """Raised when a tenant-scoped role template or member is not found."""


@dataclass(frozen=True)
class PermissionSpec:
    code: str
    domain: str
    label: str
    sensitivity: str  # "standard" | "sensitive" | "critical"


PERMISSION_CATALOG: tuple[PermissionSpec, ...] = (
    # CRM
    PermissionSpec("crm.customers.read", "CRM", "View CRM customers", "standard"),
    PermissionSpec("crm.customers.create", "CRM", "Create CRM customers", "standard"),
    PermissionSpec("crm.customers.update", "CRM", "Update / activate / archive customers", "standard"),
    PermissionSpec("crm.opportunities.read", "CRM", "View CRM opportunities and contracts", "standard"),
    PermissionSpec("crm.opportunities.manage", "CRM", "Create and manage opportunities and contracts", "standard"),
    # Procurement
    PermissionSpec("procurement.suppliers.read", "PROCUREMENT", "View suppliers", "standard"),
    PermissionSpec("procurement.requests.read", "PROCUREMENT", "View purchase requests", "standard"),
    PermissionSpec("procurement.requests.create", "PROCUREMENT", "Create draft purchase requests", "standard"),
    PermissionSpec("procurement.requests.submit", "PROCUREMENT", "Submit purchase requests for approval", "standard"),
    PermissionSpec("procurement.orders.manage", "PROCUREMENT", "Manage suppliers, quotes, POs, and GRNs", "sensitive"),
    # Approvals
    PermissionSpec("approvals.read", "APPROVALS", "View approval workflows and inbox", "standard"),
    PermissionSpec("approvals.approve", "APPROVALS", "Approve assigned requests (Maker/Checker enforced)", "sensitive"),
    PermissionSpec("approvals.reject", "APPROVALS", "Reject or return assigned requests", "sensitive"),
    # Inventory
    PermissionSpec("inventory.products.read", "INVENTORY", "View product catalog", "standard"),
    PermissionSpec("inventory.products.create", "INVENTORY", "Create catalog products", "standard"),
    PermissionSpec("inventory.products.update", "INVENTORY", "Update catalog products", "standard"),
    PermissionSpec("inventory.stock.read", "INVENTORY", "View warehouses and stock balances", "standard"),
    PermissionSpec("inventory.stock.manage", "INVENTORY", "Manage warehouses, stock moves, transfers, and counts", "sensitive"),
    # Projects
    PermissionSpec("projects.read", "PROJECTS", "View projects and costs", "standard"),
    PermissionSpec("projects.manage", "PROJECTS", "Create and manage projects, tasks, and milestones", "standard"),
    PermissionSpec("projects.timesheets.read", "PROJECTS", "View timesheets", "standard"),
    PermissionSpec("projects.timesheets.submit", "PROJECTS", "Submit timesheets", "standard"),
    PermissionSpec("projects.timesheets.approve", "PROJECTS", "Approve or reject timesheets", "sensitive"),
    # HR
    PermissionSpec("hr.employees.read", "HR", "View employee directory and records", "sensitive"),
    PermissionSpec("hr.employees.manage", "HR", "Create and manage employees, leave, and attendance", "sensitive"),
    PermissionSpec("hr.payroll.calculate", "HR", "Run non-GL payroll calculations", "sensitive"),
    PermissionSpec("hr.payroll.approve", "HR", "Approve payroll runs", "critical"),
    PermissionSpec("hr.payroll.disburse", "HR", "Execute payroll disbursements", "critical"),
    # Finance
    PermissionSpec("finance.reports.read", "FINANCE", "View financial and executive BI reports", "standard"),
    PermissionSpec("finance.journals.read", "FINANCE", "View journal entries (read-only)", "sensitive"),
    PermissionSpec("finance.journals.post", "FINANCE", "Create and post GL journal entries", "critical"),
    PermissionSpec("finance.payments.manage", "FINANCE", "Manage payments and settlements", "critical"),
    # Settings & IAM
    PermissionSpec("settings.business.read", "SETTINGS", "View workspace settings", "standard"),
    PermissionSpec("settings.business.manage", "SETTINGS", "Update workspace currency, timezone, and profile", "sensitive"),
    PermissionSpec("iam.members.read", "IAM", "View organization members and permission audit", "standard"),
    PermissionSpec("iam.members.manage", "IAM", "Invite and manage organization memberships", "sensitive"),
    PermissionSpec("iam.roles.manage", "IAM", "Manage custom roles and permission overrides", "critical"),
)

ALL_PERMISSION_CODES: frozenset[str] = frozenset(p.code for p in PERMISSION_CATALOG)
CRITICAL_PERMISSIONS: frozenset[str] = frozenset(p.code for p in PERMISSION_CATALOG if p.sensitivity == "critical")

# Coarse backward-compatibility defaults (STRICT least privilege: admin does NOT
# implicitly receive GL posting, payments, payroll disbursement, or IAM role editing).
COARSE_ROLE_DEFAULTS: dict[str, frozenset[str]] = {
    "owner": ALL_PERMISSION_CODES,
    "admin": frozenset(
        p.code
        for p in PERMISSION_CATALOG
        if p.code
        not in {
            "finance.journals.post",
            "finance.payments.manage",
            "hr.payroll.disburse",
            "iam.roles.manage",
        }
    ),
    "member": frozenset(
        {
            "crm.customers.read",
            "crm.opportunities.read",
            "procurement.suppliers.read",
            "procurement.requests.read",
            "inventory.products.read",
            "inventory.stock.read",
            "projects.read",
            "projects.timesheets.read",
            "approvals.read",
            "settings.business.read",
        }
    ),
    "viewer": frozenset(
        {
            "crm.customers.read",
            "crm.opportunities.read",
            "procurement.suppliers.read",
            "procurement.requests.read",
            "inventory.products.read",
            "inventory.stock.read",
            "projects.read",
            "projects.timesheets.read",
            "approvals.read",
            "finance.reports.read",
            "finance.journals.read",
            "settings.business.read",
        }
    ),
    "compliance_officer": frozenset(
        {
            "finance.reports.read",
            "finance.journals.read",
            "approvals.read",
            "iam.members.read",
            "settings.business.read",
        }
    ),
}

# Universal least-privilege role template blueprints (reference only; NOT auto-created).
BUILTIN_ROLE_BLUEPRINTS: tuple[dict[str, Any], ...] = (
    {
        "code": "sales_representative",
        "name": "Sales Representative",
        "description": "CRM customer and opportunity permissions only. No HR, payroll, or finance posting.",
        "permissions": [
            "crm.customers.read",
            "crm.customers.create",
            "crm.customers.update",
            "crm.opportunities.read",
            "crm.opportunities.manage",
        ],
    },
    {
        "code": "procurement_officer",
        "name": "Procurement Officer",
        "description": "Supplier and purchase request permissions. No approval or finance posting.",
        "permissions": [
            "procurement.suppliers.read",
            "procurement.requests.read",
            "procurement.requests.create",
            "procurement.requests.submit",
            "procurement.orders.manage",
        ],
    },
    {
        "code": "procurement_approver",
        "name": "Procurement Approver",
        "description": "Approval inbox actions only (self-approval blocked by Maker/Checker). No finance posting.",
        "permissions": [
            "procurement.requests.read",
            "approvals.read",
            "approvals.approve",
            "approvals.reject",
        ],
    },
    {
        "code": "inventory_officer",
        "name": "Inventory Officer",
        "description": "Product catalog and warehouse inventory operations only.",
        "permissions": [
            "inventory.products.read",
            "inventory.products.create",
            "inventory.products.update",
            "inventory.stock.read",
            "inventory.stock.manage",
        ],
    },
    {
        "code": "project_manager",
        "name": "Project Manager",
        "description": "Project and timesheet permissions. No HR payroll or finance posting.",
        "permissions": [
            "projects.read",
            "projects.manage",
            "projects.timesheets.read",
            "projects.timesheets.submit",
            "projects.timesheets.approve",
        ],
    },
    {
        "code": "hr_officer",
        "name": "HR Officer",
        "description": "Employee management and payroll calculation only. No payroll disbursement.",
        "permissions": [
            "hr.employees.read",
            "hr.employees.manage",
            "hr.payroll.calculate",
        ],
    },
    {
        "code": "finance_viewer",
        "name": "Finance Viewer",
        "description": "Read-only financial and executive reporting. No writes, postings, or payments.",
        "permissions": [
            "finance.reports.read",
            "finance.journals.read",
            "settings.business.read",
        ],
    },
)


def validate_permission_codes(codes: list[str]) -> list[str]:
    """Normalize and validate canonical permission codes."""
    cleaned = sorted({str(c).strip().lower() for c in codes if str(c).strip()})
    unknown = [c for c in cleaned if c not in ALL_PERMISSION_CODES]
    if unknown:
        raise RbacError(f"Unknown permission code(s): {', '.join(unknown)}.")
    return cleaned


class RbacService:
    """Tenant-scoped granular RBAC resolution, management, and audit service."""

    @staticmethod
    def record_audit(
        db: Session,
        *,
        organization_id: str,
        event_type: str,
        actor_id: str | None = None,
        business_id: str | None = None,
        target_user_id: str | None = None,
        permission_code: str | None = None,
        detail_json: dict[str, Any] | None = None,
    ) -> IamPermissionAuditEvent:
        ev = IamPermissionAuditEvent(
            organization_id=organization_id,
            business_id=business_id,
            actor_id=actor_id,
            target_user_id=target_user_id,
            event_type=event_type,
            permission_code=permission_code,
            detail_json=detail_json or {},
        )
        db.add(ev)
        db.flush()
        return ev

    @staticmethod
    def resolve_effective_permissions(
        db: Session,
        *,
        organization_id: str,
        user_id: str,
        base_role: str,
    ) -> dict[str, Any]:
        """Compute effective permissions and source breakdown. Fail closed on bad inputs."""
        if not organization_id or not user_id or not base_role:
            return {
                "effective": frozenset(),
                "base_role": base_role or "",
                "base_permissions": frozenset(),
                "assigned_roles": [],
                "allow_overrides": frozenset(),
                "deny_overrides": frozenset(),
            }

        role_norm = base_role.strip().lower()
        base_perms = COARSE_ROLE_DEFAULTS.get(role_norm, frozenset())

        # Fetch active assigned role templates for this (org, user)
        rows = db.execute(
            select(IamRoleTemplate)
            .join(
                IamUserRoleAssignment,
                IamUserRoleAssignment.role_template_id == IamRoleTemplate.id,
            )
            .where(
                and_(
                    IamUserRoleAssignment.organization_id == organization_id,
                    IamUserRoleAssignment.user_id == user_id,
                    IamRoleTemplate.organization_id == organization_id,
                    IamRoleTemplate.is_active.is_(True),
                )
            )
        ).scalars().all()

        role_perms: set[str] = set()
        assigned_roles: list[dict[str, Any]] = []
        for rt in rows:
            valid = [p for p in (rt.permissions_json or []) if p in ALL_PERMISSION_CODES]
            role_perms.update(valid)
            assigned_roles.append({"id": rt.id, "code": rt.code, "name": rt.name, "permissions": sorted(valid)})

        overrides = db.execute(
            select(IamUserPermissionOverride).where(
                and_(
                    IamUserPermissionOverride.organization_id == organization_id,
                    IamUserPermissionOverride.user_id == user_id,
                )
            )
        ).scalars().all()

        allow_ov = {o.permission_code for o in overrides if o.effect == "ALLOW" and o.permission_code in ALL_PERMISSION_CODES}
        deny_ov = {o.permission_code for o in overrides if o.effect == "DENY" and o.permission_code in ALL_PERMISSION_CODES}

        # Explicit DENY ALWAYS wins, including over role templates and ALLOW overrides.
        # (Owner base role retains administrative control; explicit DENY still respected if set by owner.)
        effective = (set(base_perms) | role_perms | allow_ov) - deny_ov
        return {
            "effective": frozenset(effective),
            "base_role": role_norm,
            "base_permissions": base_perms,
            "assigned_roles": assigned_roles,
            "allow_overrides": frozenset(allow_ov),
            "deny_overrides": frozenset(deny_ov),
        }

    @classmethod
    def has_permission(
        cls,
        db: Session,
        *,
        organization_id: str,
        user_id: str,
        base_role: str,
        permission_code: str,
    ) -> bool:
        if not permission_code or permission_code not in ALL_PERMISSION_CODES:
            return False
        resolved = cls.resolve_effective_permissions(
            db,
            organization_id=organization_id,
            user_id=user_id,
            base_role=base_role,
        )
        return permission_code in resolved["effective"]

    @classmethod
    def _assert_can_grant(
        cls,
        db: Session,
        *,
        organization_id: str,
        actor_id: str,
        actor_role: str,
        target_permissions: set[str],
    ) -> None:
        if actor_role.strip().lower() == "owner":
            return
        actor_eff = cls.resolve_effective_permissions(
            db,
            organization_id=organization_id,
            user_id=actor_id,
            base_role=actor_role,
        )["effective"]
        missing = sorted(target_permissions - set(actor_eff))
        if missing:
            raise RbacForbiddenError(
                f"Cannot grant permission(s) you do not hold: {', '.join(missing)}."
            )

    @classmethod
    def create_role_template(
        cls,
        db: Session,
        *,
        organization_id: str,
        actor_id: str,
        actor_role: str,
        code: str,
        name: str,
        description: str | None,
        permissions: list[str],
    ) -> IamRoleTemplate:
        code_n = code.strip().lower()
        name_n = name.strip()
        if not code_n or not name_n:
            raise RbacError("Role template code and name are required.")
        if len(code_n) > 64 or len(name_n) > 128:
            raise RbacError("Role template code or name exceeds maximum length.")
        perms = validate_permission_codes(permissions)
        cls._assert_can_grant(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            actor_role=actor_role,
            target_permissions=set(perms),
        )
        dup = db.execute(
            select(IamRoleTemplate.id).where(
                and_(
                    IamRoleTemplate.organization_id == organization_id,
                    IamRoleTemplate.code == code_n,
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise RbacConflictError(f"Role template '{code_n}' already exists in this organization.")
        rt = IamRoleTemplate(
            organization_id=organization_id,
            code=code_n,
            name=name_n,
            description=(description or "").strip()[:500] or None,
            permissions_json=perms,
            created_by=actor_id,
            updated_by=actor_id,
        )
        db.add(rt)
        db.flush()
        cls.record_audit(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            event_type="ROLE_TEMPLATE_CREATED",
            detail_json={"role_id": rt.id, "code": rt.code, "permissions": perms},
        )
        return rt

    @classmethod
    def update_role_template(
        cls,
        db: Session,
        *,
        organization_id: str,
        role_id: str,
        actor_id: str,
        actor_role: str,
        name: str | None = None,
        description: str | None = None,
        permissions: list[str] | None = None,
        is_active: bool | None = None,
    ) -> IamRoleTemplate:
        rt = db.execute(
            select(IamRoleTemplate).where(
                and_(
                    IamRoleTemplate.id == role_id,
                    IamRoleTemplate.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not rt:
            raise RbacNotFoundError("Role template not found.")
        if permissions is not None:
            perms = validate_permission_codes(permissions)
            cls._assert_can_grant(
                db,
                organization_id=organization_id,
                actor_id=actor_id,
                actor_role=actor_role,
                target_permissions=set(perms),
            )
            rt.permissions_json = perms
        if name is not None:
            n = name.strip()
            if not n:
                raise RbacError("Role template name cannot be empty.")
            rt.name = n[:128]
        if description is not None:
            rt.description = description.strip()[:500] or None
        if is_active is not None:
            rt.is_active = bool(is_active)
        rt.updated_by = actor_id
        db.flush()
        cls.record_audit(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            event_type="ROLE_TEMPLATE_UPDATED",
            detail_json={"role_id": rt.id, "code": rt.code, "is_active": rt.is_active, "permissions": rt.permissions_json},
        )
        return rt

    @classmethod
    def assign_role(
        cls,
        db: Session,
        *,
        organization_id: str,
        actor_id: str,
        actor_role: str,
        target_user_id: str,
        role_template_id: str,
    ) -> IamUserRoleAssignment:
        if target_user_id == actor_id:
            raise RbacForbiddenError("Self-assignment of role templates is forbidden.")
        membership = db.execute(
            select(OrganizationMembership).where(
                and_(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.user_id == target_user_id,
                )
            )
        ).scalar_one_or_none()
        if not membership:
            raise RbacNotFoundError("Target user is not a member of this organization.")
        rt = db.execute(
            select(IamRoleTemplate).where(
                and_(
                    IamRoleTemplate.id == role_template_id,
                    IamRoleTemplate.organization_id == organization_id,
                    IamRoleTemplate.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if not rt:
            raise RbacNotFoundError("Active role template not found in this organization.")
        cls._assert_can_grant(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            actor_role=actor_role,
            target_permissions=set(rt.permissions_json or []),
        )
        existing = db.execute(
            select(IamUserRoleAssignment).where(
                and_(
                    IamUserRoleAssignment.organization_id == organization_id,
                    IamUserRoleAssignment.user_id == target_user_id,
                    IamUserRoleAssignment.role_template_id == role_template_id,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return existing
        asgn = IamUserRoleAssignment(
            organization_id=organization_id,
            user_id=target_user_id,
            role_template_id=role_template_id,
            assigned_by=actor_id,
        )
        db.add(asgn)
        db.flush()
        cls.record_audit(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            target_user_id=target_user_id,
            event_type="ROLE_TEMPLATE_ASSIGNED",
            detail_json={"role_id": rt.id, "code": rt.code},
        )
        return asgn

    @classmethod
    def revoke_role(
        cls,
        db: Session,
        *,
        organization_id: str,
        actor_id: str,
        target_user_id: str,
        role_template_id: str,
    ) -> None:
        if target_user_id == actor_id:
            raise RbacForbiddenError("Self-revocation of role templates is forbidden.")
        existing = db.execute(
            select(IamUserRoleAssignment).where(
                and_(
                    IamUserRoleAssignment.organization_id == organization_id,
                    IamUserRoleAssignment.user_id == target_user_id,
                    IamUserRoleAssignment.role_template_id == role_template_id,
                )
            )
        ).scalar_one_or_none()
        if not existing:
            raise RbacNotFoundError("Role assignment not found.")
        db.delete(existing)
        db.flush()
        cls.record_audit(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            target_user_id=target_user_id,
            event_type="ROLE_TEMPLATE_REVOKED",
            detail_json={"role_id": role_template_id},
        )

    @classmethod
    def set_permission_override(
        cls,
        db: Session,
        *,
        organization_id: str,
        actor_id: str,
        actor_role: str,
        target_user_id: str,
        permission_code: str,
        effect: str,
        reason: str | None = None,
    ) -> IamUserPermissionOverride:
        if target_user_id == actor_id:
            raise RbacForbiddenError("Self-modification of permissions is forbidden.")
        perm = validate_permission_codes([permission_code])[0]
        eff_u = effect.strip().upper()
        if eff_u not in ("ALLOW", "DENY"):
            raise RbacError("Override effect must be ALLOW or DENY.")
        membership = db.execute(
            select(OrganizationMembership).where(
                and_(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.user_id == target_user_id,
                )
            )
        ).scalar_one_or_none()
        if not membership:
            raise RbacNotFoundError("Target user is not a member of this organization.")
        if eff_u == "ALLOW":
            cls._assert_can_grant(
                db,
                organization_id=organization_id,
                actor_id=actor_id,
                actor_role=actor_role,
                target_permissions={perm},
            )
        ov = db.execute(
            select(IamUserPermissionOverride).where(
                and_(
                    IamUserPermissionOverride.organization_id == organization_id,
                    IamUserPermissionOverride.user_id == target_user_id,
                    IamUserPermissionOverride.permission_code == perm,
                )
            )
        ).scalar_one_or_none()
        if ov:
            ov.effect = eff_u
            ov.reason = (reason or "").strip()[:500] or None
            ov.granted_by = actor_id
        else:
            ov = IamUserPermissionOverride(
                organization_id=organization_id,
                user_id=target_user_id,
                permission_code=perm,
                effect=eff_u,
                reason=(reason or "").strip()[:500] or None,
                granted_by=actor_id,
            )
            db.add(ov)
        db.flush()
        cls.record_audit(
            db,
            organization_id=organization_id,
            actor_id=actor_id,
            target_user_id=target_user_id,
            event_type="PERMISSION_OVERRIDE_SET",
            permission_code=perm,
            detail_json={"effect": eff_u, "reason": ov.reason},
        )
        return ov
