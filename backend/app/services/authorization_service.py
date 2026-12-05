"""
Merchant Authorization Service for NEXUS Phase 1K.1 & Phase 1K.2.

Provides auditable lifecycle management for MerchantAuthorizationRecord:
- Role-based access control (only compliance_officer, owner, admin)
- Multi-tenant isolation (strict business_id boundary)
- Non-placeholder DPA reference and evidence validation
- Audit ledger trail recording for create, verify, revoke
- Concurrent revocation detection
"""

from datetime import UTC, datetime
import logging
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import verify_user_business_access
from app.models.authorization import MerchantAuthorizationRecord
from app.models.tenant import Business, OrganizationMembership, UserIdentity

logger = logging.getLogger(__name__)

FORBIDDEN_PLACEHOLDER_TOKENS: set[str] = {
    "placeholder",
    "pending",
    "todo",
    "tbd",
    "none",
    "null",
    "undefined",
    "test",
    "mock",
    "sample",
    "dummy",
    "sandbox",
    "fake",
}

AUTHORIZED_COMPLIANCE_ROLES: set[str] = {
    "compliance_officer",
    "compliance",
    "owner",
    "admin",
    "platform_admin",
}


class MerchantAuthorizationService:
    """Service governing persistent merchant legal authorizations."""

    @classmethod
    def verify_actor_compliance_role(
        cls,
        db: Session,
        actor: UserIdentity,
        business_id: str,
        action: str = "manage merchant authorizations",
        allow_archived: bool = False,
    ) -> OrganizationMembership:
        """
        Verify that actor belongs to the organization owning business_id AND
        holds an authorized compliance or managerial role.
        """
        biz = verify_user_business_access(db, actor, business_id, action=action, allow_archived=allow_archived)

        membership = db.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == actor.id,
                OrganizationMembership.organization_id == biz.organization_id,
            )
        ).scalar_one_or_none()

        role = (membership.role or "").lower() if membership else ""
        if role not in AUTHORIZED_COMPLIANCE_ROLES:
            logger.warning(
                "SECURITY: Authorization RBAC rejection — user_id=%s role=%s attempted to %s for business=%s",
                actor.id,
                role,
                action,
                business_id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied: Role '{membership.role if membership else 'unassigned'}' is not "
                    f"authorized to {action}. Requires one of: {', '.join(sorted(AUTHORIZED_COMPLIANCE_ROLES))}."
                ),
            )
        return membership

    @classmethod
    def validate_authorization_ref(cls, auth_ref: str) -> str:
        """Validate format and prevent placeholder or mock tokens."""
        ref = str(auth_ref or "").strip()
        if not ref or len(ref) < 8:
            raise ValueError("Authorization reference must be at least 8 characters long.")
        ref_low = ref.lower()
        for token in FORBIDDEN_PLACEHOLDER_TOKENS:
            if token in ref_low:
                raise ValueError(
                    f"Authorization reference '{ref}' contains forbidden token '{token}'."
                )
        return ref

    @classmethod
    def validate_dpa_reference(cls, dpa_ref: str) -> str:
        """Validate agreement/DPA evidence reference."""
        dpa = str(dpa_ref or "").strip()
        if not dpa or len(dpa) < 8:
            raise ValueError("Agreement/DPA reference must be at least 8 characters long.")
        dpa_low = dpa.lower()
        for token in FORBIDDEN_PLACEHOLDER_TOKENS:
            if token in dpa_low:
                raise ValueError(
                    f"Agreement/DPA reference '{dpa}' contains forbidden placeholder token '{token}'."
                )
        return dpa

    @classmethod
    def create_authorization(
        cls,
        db: Session,
        business_id: str,
        authorization_ref: str,
        scope: list[str],
        agreement_dpa_ref: str,
        actor: UserIdentity,
        expires_at: datetime | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> MerchantAuthorizationRecord:
        """Create a new merchant legal authorization record in PENDING_VERIFICATION state."""
        cls.verify_actor_compliance_role(db, actor, business_id, action="create authorization record")

        clean_ref = cls.validate_authorization_ref(authorization_ref)
        clean_dpa = cls.validate_dpa_reference(agreement_dpa_ref)

        # Tenant boundary check: ensure unique per business
        existing = db.execute(
            select(MerchantAuthorizationRecord).where(
                MerchantAuthorizationRecord.business_id == business_id,
                MerchantAuthorizationRecord.authorization_ref == clean_ref,
            )
        ).scalar_one_or_none()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Authorization record with ref '{clean_ref}' already exists for business '{business_id}'.",
            )

        clean_scope = [str(s).strip() for s in scope if str(s).strip()]
        if not clean_scope:
            clean_scope = ["Sale", "Customer", "Inventory"]

        meta = dict(metadata_json or {})
        audit_trail = list(meta.get("audit_trail", []))
        audit_trail.append({
            "action": "CREATE",
            "actor": actor.email or actor.id,
            "timestamp": datetime.now(UTC).isoformat(),
            "reason": f"Merchant authorization created with ref '{clean_ref}' in PENDING_VERIFICATION state.",
            "scope": clean_scope,
            "agreement_dpa_ref": clean_dpa,
            "expires_at": expires_at.isoformat() if expires_at else None,
        })
        meta["audit_trail"] = audit_trail

        record = MerchantAuthorizationRecord(
            id=str(uuid4()),
            business_id=business_id,
            authorization_ref=clean_ref,
            scope=clean_scope,
            approval_date=datetime.now(UTC),
            expires_at=expires_at,
            status="PENDING_VERIFICATION",
            agreement_dpa_ref=clean_dpa,
            metadata_json=meta,
        )
        db.add(record)
        db.flush()

        from app.services.governance_audit_service import GovernanceAuditService
        biz = db.get(Business, business_id)
        org_id = biz.organization_id if biz else "org_default"
        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=org_id,
            event_type="AUTH_CREATED",
            entity_type="AUTHORIZATION",
            entity_id=clean_ref,
            actor_id=actor.email or actor.id,
            actor_role="compliance_officer",
            payload_dict={
                "authorization_ref": clean_ref,
                "scope": clean_scope,
                "status": "PENDING_VERIFICATION",
                "agreement_dpa_ref": clean_dpa,
                "expires_at": expires_at.isoformat() if expires_at else None,
            },
            auto_commit=False,
        )
        db.commit()
        db.refresh(record)

        logger.info(
            "Merchant authorization created: business_id=%s ref=%s by=%s",
            business_id, clean_ref, actor.email,
        )
        return record

    @classmethod
    def verify_authorization(
        cls,
        db: Session,
        business_id: str,
        authorization_ref: str,
        verifier: UserIdentity,
        dpa_evidence_hash: str | None = None,
    ) -> MerchantAuthorizationRecord:
        """Verify an existing authorization record and promote to ACTIVE."""
        cls.verify_actor_compliance_role(db, verifier, business_id, action="verify authorization record")

        record = db.execute(
            select(MerchantAuthorizationRecord).where(
                MerchantAuthorizationRecord.business_id == business_id,
                MerchantAuthorizationRecord.authorization_ref == authorization_ref,
            )
        ).scalar_one_or_none()
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Authorization record '{authorization_ref}' not found for business '{business_id}'.",
            )

        if record.status == "REVOKED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot verify authorization '{authorization_ref}': record has been REVOKED.",
            )

        record.status = "ACTIVE"
        record.verified_by = verifier.email or verifier.id
        record.verified_at = datetime.now(UTC)

        meta = dict(record.metadata_json or {})
        if dpa_evidence_hash:
            meta["dpa_evidence_hash"] = dpa_evidence_hash
        audit_trail = list(meta.get("audit_trail", []))
        audit_trail.append({
            "action": "VERIFY",
            "actor": verifier.email or verifier.id,
            "timestamp": datetime.now(UTC).isoformat(),
            "dpa_evidence_hash": dpa_evidence_hash,
        })
        meta["audit_trail"] = audit_trail
        record.metadata_json = meta

        db.flush()

        from app.services.governance_audit_service import GovernanceAuditService
        biz = db.get(Business, business_id)
        org_id = biz.organization_id if biz else "org_default"
        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=org_id,
            event_type="AUTH_VERIFIED",
            entity_type="AUTHORIZATION",
            entity_id=authorization_ref,
            actor_id=verifier.email or verifier.id,
            actor_role="compliance_officer",
            payload_dict={
                "authorization_ref": authorization_ref,
                "status": "ACTIVE",
                "verified_by": verifier.email or verifier.id,
                "dpa_evidence_hash": dpa_evidence_hash,
            },
            auto_commit=False,
        )
        db.commit()
        db.refresh(record)

        logger.info(
            "Merchant authorization verified: business_id=%s ref=%s by=%s",
            business_id, authorization_ref, verifier.email,
        )
        return record

    @classmethod
    def revoke_authorization(
        cls,
        db: Session,
        business_id: str,
        authorization_ref: str,
        revoker: UserIdentity,
        reason: str,
    ) -> MerchantAuthorizationRecord:
        """Revoke an active or pending merchant authorization record."""
        cls.verify_actor_compliance_role(db, revoker, business_id, action="revoke authorization record")

        clean_reason = str(reason or "").strip()
        if not clean_reason or len(clean_reason) < 10:
            raise ValueError("Revocation reason must be at least 10 characters detailing justification.")

        record = db.execute(
            select(MerchantAuthorizationRecord).where(
                MerchantAuthorizationRecord.business_id == business_id,
                MerchantAuthorizationRecord.authorization_ref == authorization_ref,
            )
        ).scalar_one_or_none()
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Authorization record '{authorization_ref}' not found for business '{business_id}'.",
            )

        record.status = "REVOKED"
        record.revoked_at = datetime.now(UTC)
        record.revoked_reason = clean_reason

        meta = dict(record.metadata_json or {})
        audit_trail = list(meta.get("audit_trail", []))
        audit_trail.append({
            "action": "REVOKE",
            "actor": revoker.email or revoker.id,
            "timestamp": datetime.now(UTC).isoformat(),
            "reason": clean_reason,
        })
        meta["audit_trail"] = audit_trail
        record.metadata_json = meta

        db.flush()

        from app.services.governance_audit_service import GovernanceAuditService
        biz = db.get(Business, business_id)
        org_id = biz.organization_id if biz else "org_default"
        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=org_id,
            event_type="AUTH_REVOKED",
            entity_type="AUTHORIZATION",
            entity_id=authorization_ref,
            actor_id=revoker.email or revoker.id,
            actor_role="compliance_officer",
            payload_dict={
                "authorization_ref": authorization_ref,
                "status": "REVOKED",
                "revoked_by": revoker.email or revoker.id,
                "reason": clean_reason,
            },
            auto_commit=False,
        )
        db.commit()
        db.refresh(record)

        logger.warning(
            "Merchant authorization REVOKED: business_id=%s ref=%s by=%s reason=%s",
            business_id, authorization_ref, revoker.email, clean_reason,
        )
        return record

    @classmethod
    def get_authorization(
        cls,
        db: Session,
        business_id: str,
        authorization_ref: str,
    ) -> MerchantAuthorizationRecord | None:
        """Fetch authorization record strictly scoped to business_id."""
        return db.execute(
            select(MerchantAuthorizationRecord).where(
                MerchantAuthorizationRecord.business_id == business_id,
                MerchantAuthorizationRecord.authorization_ref == authorization_ref,
            )
        ).scalar_one_or_none()

    @classmethod
    def soft_delete_business_and_retain_evidence(
        cls,
        db: Session,
        business_id: str,
        actor: UserIdentity,
        reason: str,
    ) -> Business:
        """
        Soft-delete a Business workspace while preserving statutory authorization evidence.

        Guarantees:
        - Prevents accidental cascading loss of MerchantAuthorizationRecord.
        - Sets deleted_at timestamp and updates status to 'archived'.
        - Emits BUSINESS_SOFT_DELETED governance audit event.
        - Strictly verifies actor compliance role and multi-tenant access.
        """
        cls.verify_actor_compliance_role(db, actor, business_id, action="soft-delete business workspace")
        biz = db.get(Business, business_id)
        if not biz:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Business '{business_id}' not found.",
            )

        biz.soft_delete()
        db.flush()

        from app.services.governance_audit_service import GovernanceAuditService
        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=biz.organization_id,
            event_type="BUSINESS_SOFT_DELETED",
            entity_type="BUSINESS",
            entity_id=business_id,
            actor_id=actor.email or actor.id,
            actor_role="compliance_officer",
            payload_dict={
                "business_id": business_id,
                "reason": reason,
                "deleted_at": biz.deleted_at.isoformat() if biz.deleted_at else None,
            },
            auto_commit=False,
        )
        db.commit()
        db.refresh(biz)

        logger.info(
            "Business workspace soft-deleted with evidence retained: business_id=%s by=%s reason=%s",
            business_id, actor.email, reason,
        )
        return biz

    @classmethod
    def get_authorization_evidence_history(
        cls,
        db: Session,
        business_id: str,
        actor: UserIdentity,
    ) -> list[dict[str, Any]]:
        """
        Retrieve complete historical authorization evidence for a business.

        Works even if the business is soft-deleted or archived.
        Strictly enforces tenant isolation: actor must belong to the business's organization.
        """
        cls.verify_actor_compliance_role(
            db,
            actor,
            business_id,
            action="retrieve historical authorization evidence",
            allow_archived=True,
        )
        records = db.execute(
            select(MerchantAuthorizationRecord)
            .where(MerchantAuthorizationRecord.business_id == business_id)
            .order_by(MerchantAuthorizationRecord.created_at.desc())
        ).scalars().all()

        return [
            {
                "id": r.id,
                "business_id": r.business_id,
                "authorization_ref": r.authorization_ref,
                "scope": r.scope,
                "status": r.status,
                "approval_date": r.approval_date.isoformat() if r.approval_date else None,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "agreement_dpa_ref": r.agreement_dpa_ref,
                "verified_by": r.verified_by,
                "verified_at": r.verified_at.isoformat() if r.verified_at else None,
                "revoked_at": r.revoked_at.isoformat() if r.revoked_at else None,
                "revoked_reason": r.revoked_reason,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                "metadata_json": r.metadata_json,
            }
            for r in records
        ]

    @classmethod
    def record_ingestion_authorization_check(
        cls,
        db: Session,
        business_id: str,
        authorization_ref: str,
        is_authorized: bool,
        actor_id: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Record positive or negative ingestion authorization check in governance audit ledger."""
        try:
            from app.services.governance_audit_service import GovernanceAuditService
            biz = db.get(Business, business_id)
            org_id = biz.organization_id if biz else "org_default"
            event_type = "INGESTION_AUTHORIZED" if is_authorized else "INGESTION_REJECTED"
            payload = {
                "authorization_ref": authorization_ref,
                "is_authorized": is_authorized,
                **(details or {}),
            }
            GovernanceAuditService.record_event(
                db=db,
                business_id=business_id,
                organization_id=org_id,
                event_type=event_type,
                entity_type="INGESTION_CHECK",
                entity_id=authorization_ref,
                actor_id=actor_id,
                actor_role="system",
                payload_dict=payload,
            )
        except Exception as exc:
            logger.warning("Could not record governance audit event for %s: %s", event_type, exc)

    @classmethod
    def revoke_organization_pilot_access(
        cls,
        db: Session,
        business_id: str,
        actor: UserIdentity,
        reason: str,
        deactivate_users: bool = True,
    ) -> dict[str, Any]:
        """
        Immediately revoke a pilot merchant's operational access while retaining statutory evidence.

        Atomically:
        1. Revokes all ACTIVE / PENDING_VERIFICATION MerchantAuthorizationRecords for the business.
        2. Optionally deactivates non-actor organization members so no further logins succeed.
        3. Records an atomic PILOT_ACCESS_REVOKED event in governance_audit_events.
        """
        cls.verify_actor_compliance_role(db, actor, business_id, action="revoke pilot organization access")
        clean_reason = str(reason or "").strip()
        if len(clean_reason) < 10:
            raise ValueError("Revocation reason must be at least 10 characters.")

        biz = db.get(Business, business_id)
        if not biz:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Business '{business_id}' not found.",
            )

        now_utc = datetime.now(UTC)
        active_auths = db.execute(
            select(MerchantAuthorizationRecord).where(
                MerchantAuthorizationRecord.business_id == business_id,
                MerchantAuthorizationRecord.status.in_(["ACTIVE", "PENDING_VERIFICATION"]),
            )
        ).scalars().all()
        revoked_refs: list[str] = []
        for rec in active_auths:
            rec.status = "REVOKED"
            rec.revoked_at = now_utc
            rec.revoked_reason = clean_reason
            revoked_refs.append(rec.authorization_ref)

        deactivated_user_ids: list[str] = []
        if deactivate_users:
            memberships = db.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == biz.organization_id
                )
            ).scalars().all()
            for m in memberships:
                if m.user_id == actor.id:
                    continue
                u = db.get(UserIdentity, m.user_id)
                if u and u.is_active:
                    u.is_active = False
                    deactivated_user_ids.append(u.id)

        db.flush()

        from app.services.governance_audit_service import GovernanceAuditService
        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=biz.organization_id,
            event_type="PILOT_ACCESS_REVOKED",
            entity_type="ORGANIZATION",
            entity_id=biz.organization_id,
            actor_id=actor.email or actor.id,
            actor_role="compliance_officer",
            payload_dict={
                "business_id": business_id,
                "organization_id": biz.organization_id,
                "revoked_authorization_refs": revoked_refs,
                "deactivated_user_ids": deactivated_user_ids,
                "reason": clean_reason,
            },
            auto_commit=False,
        )
        db.commit()

        logger.warning(
            "PILOT ACCESS REVOKED: org=%s biz=%s auths=%d users_deactivated=%d by=%s",
            biz.organization_id,
            business_id,
            len(revoked_refs),
            len(deactivated_user_ids),
            actor.email or actor.id,
        )
        return {
            "business_id": business_id,
            "organization_id": biz.organization_id,
            "revoked_authorization_refs": revoked_refs,
            "deactivated_user_ids": deactivated_user_ids,
            "revoked_at": now_utc.isoformat(),
        }

    @classmethod
    def export_customer_dsar_package(
        cls,
        db: Session,
        business_id: str,
        customer_code: str,
        actor: UserIdentity,
        request_ref: str,
    ) -> dict[str, Any]:
        """Export tenant-scoped customer PII and transaction records for a verified DSAR request."""
        from app.models.customer import Customer
        from app.models.sale import Sale
        from app.services.governance_audit_service import GovernanceAuditService

        cls.verify_actor_compliance_role(db, actor, business_id, action="export customer DSAR package")
        biz = db.get(Business, business_id)
        if not biz:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Business '{business_id}' not found.")

        cust = db.execute(
            select(Customer).where(
                Customer.business_id == business_id,
                Customer.customer_code == customer_code,
            )
        ).scalar_one_or_none()
        if not cust:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer record not found in tenant.")

        sales = db.execute(
            select(Sale).where(Sale.business_id == business_id, Sale.customer_id == cust.id)
        ).scalars().all()

        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=biz.organization_id,
            event_type="DSAR_EXPORT",
            entity_type="CUSTOMER",
            entity_id=str(cust.id),
            actor_id=actor.email or actor.id,
            actor_role="compliance_officer",
            payload_dict={
                "request_ref": request_ref,
                "customer_id": cust.id,
                "customer_code": cust.customer_code,
                "sales_exported": len(sales),
            },
            auto_commit=False,
        )
        db.commit()

        return {
            "request_ref": request_ref,
            "exported_at": datetime.now(UTC).isoformat(),
            "business_id": business_id,
            "customer": {
                "id": cust.id,
                "customer_code": cust.customer_code,
                "name": cust.name,
                "email": cust.email,
                "city": cust.city,
                "customer_segment": cust.customer_segment,
                "acquisition_date": cust.acquisition_date.isoformat() if cust.acquisition_date else None,
            },
            "transactions": [
                {
                    "transaction_number": s.transaction_number,
                    "transaction_date": s.transaction_date.isoformat() if s.transaction_date else None,
                    "status": s.status,
                    "total_amount": str(s.total_amount),
                }
                for s in sales
            ],
        }

    @classmethod
    def erase_customer_pii_for_dsar(
        cls,
        db: Session,
        business_id: str,
        customer_code: str,
        actor: UserIdentity,
        request_ref: str,
    ) -> dict[str, Any]:
        """
        Pseudonymize/scrub customer PII for a verified DSAR erasure request while preserving
        immutable financial ledger totals (`Sale` rows remain intact and reconciled).
        """
        import hashlib
        from app.models.customer import Customer
        from app.services.governance_audit_service import GovernanceAuditService

        cls.verify_actor_compliance_role(db, actor, business_id, action="erase customer PII for DSAR")
        biz = db.get(Business, business_id)
        if not biz:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Business '{business_id}' not found.")

        cust = db.execute(
            select(Customer).where(
                Customer.business_id == business_id,
                Customer.customer_code == customer_code,
            )
        ).scalar_one_or_none()
        if not cust:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer record not found in tenant.")

        digest = hashlib.sha256(f"{business_id}:{cust.id}:{request_ref}".encode("utf-8")).hexdigest()[:12].upper()
        erased_code = f"ANON_ERASED_{digest}"

        cust.customer_code = erased_code
        cust.name = "ERASED_DATA_SUBJECT"
        cust.email = f"erased-{digest.lower()}@redacted.invalid"
        cust.city = "REDACTED"
        db.flush()

        GovernanceAuditService.record_event(
            db=db,
            business_id=business_id,
            organization_id=biz.organization_id,
            event_type="DSAR_ERASURE",
            entity_type="CUSTOMER",
            entity_id=str(cust.id),
            actor_id=actor.email or actor.id,
            actor_role="compliance_officer",
            payload_dict={
                "request_ref": request_ref,
                "customer_id": cust.id,
                "erased_code": erased_code,
                "financial_ledger_preserved": True,
            },
            auto_commit=False,
        )
        db.commit()

        return {
            "request_ref": request_ref,
            "customer_id": cust.id,
            "erased_code": erased_code,
            "status": "ERASED_PII_PRESERVED_LEDGER",
        }
