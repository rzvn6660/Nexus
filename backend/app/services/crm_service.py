"""WP-41 Service: Universal CRM & Contract Management.

Reuses:
- Existing `customers` table via nullable `finance_customer_id` link
- Existing `finance_invoices` table via `crm_contract_milestones.linked_invoice_id`
- Existing `MakerCheckerService.assert_can_approve(...)` (no parallel approval engine)
- Existing `record_financial_audit_event(...)` append-only chained audit log
- Existing `settings.DATA_DIR` & `app.security.sanitize_filename` for document storage

Guarantees zero automatic invoice, payment, receipt, or GL postings.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.crm import (
    ContractStatus,
    ContractVersionStatus,
    CrmActivity,
    CrmActivityType,
    CrmContact,
    CrmContract,
    CrmContractDocument,
    CrmContractMilestone,
    CrmContractType,
    CrmContractVersion,
    CrmCustomer,
    CrmEntityType,
    CrmLead,
    CrmOpportunity,
    CustomerLifecycle,
    LeadStatus,
    MilestoneStatus,
    OpportunityStage,
    RenewalStatus,
)
from app.models.customer import Customer
from app.models.finance.receivables import Invoice
from app.schemas.crm import (
    ContractCreate,
    ContractRenewIn,
    ContractTypeCreate,
    ContractUpdate,
    CrmActivityCreate,
    CrmBiSummaryOut,
    CrmContactCreate,
    CrmContractCurrencyOut,
    CrmCustomerCreate,
    CrmCustomerUpdate,
    CrmLeadConvertIn,
    CrmLeadCreate,
    CrmOpportunityCreate,
    CrmOpportunityOut,
    CrmOpportunityStageIn,
    CrmPipelineCurrencyOut,
    MilestoneCreate,
    MilestoneOut,
)
from app.security import sanitize_filename
from app.services.finance.maker_checker_service import (
    record_financial_audit_event,
)

MONEY_Q = Decimal("0.0001")
PCT_Q = Decimal("0.01")
ZERO = Decimal("0.0000")

ALLOWED_DOC_EXTENSIONS = frozenset(
    {".pdf", ".docx", ".doc", ".txt", ".md", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"}
)
MAX_DOC_BYTES = 15 * 1024 * 1024  # 15 MiB

_LEAD_TRANSITIONS: dict[str, set[str]] = {
    LeadStatus.NEW.value: {LeadStatus.QUALIFIED.value, LeadStatus.DISQUALIFIED.value},
    LeadStatus.QUALIFIED.value: {LeadStatus.DISQUALIFIED.value},
    LeadStatus.CONVERTED.value: set(),
    LeadStatus.DISQUALIFIED.value: {LeadStatus.NEW.value},
}

_ACTIVE_OPP_STAGES = frozenset(
    {
        OpportunityStage.IDENTIFIED.value,
        OpportunityStage.QUALIFIED.value,
        OpportunityStage.PROPOSAL.value,
        OpportunityStage.NEGOTIATION.value,
    }
)


class CrmError(ValueError):
    """Validation or workflow transition error in CRM & Contracts."""


class CrmNotFoundError(LookupError):
    """Entity not found within tenant business scope."""


class CrmConflictError(ValueError):
    """Duplicate record conflict within tenant business scope."""


def _q(val: Decimal | int | str) -> Decimal:
    return Decimal(str(val)).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def _lock_if_pg(stmt: Any, db: Session) -> Any:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


def _log_activity(
    db: Session,
    *,
    organization_id: str,
    business_id: str,
    entity_type: str,
    entity_id: str,
    activity_type: str,
    summary: str,
    actor_id: str,
    actor_role: str,
    details: str | None = None,
    due_date: date | None = None,
) -> CrmActivity:
    act = CrmActivity(
        organization_id=organization_id,
        business_id=business_id,
        entity_type=entity_type,
        entity_id=entity_id,
        activity_type=activity_type,
        summary=summary[:500],
        details=details,
        due_date=due_date,
        is_completed=False,
        actor_id=actor_id,
        actor_role=actor_role,
        created_at=datetime.now(UTC),
    )
    db.add(act)
    db.flush()
    return act


def _enrich_opp(opp: CrmOpportunity) -> CrmOpportunityOut:
    out = CrmOpportunityOut.model_validate(opp)
    out.weighted_value = _q(opp.expected_value * opp.probability_pct / Decimal(100))
    return out


class CrmService:
    """Service layer implementing WP-41 CRM & Contract Management workflows."""

    # ------------------------------------------------------------------
    # Customers & Contacts
    # ------------------------------------------------------------------
    @classmethod
    def create_customer(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmCustomerCreate,
    ) -> CrmCustomer:
        code = payload.customer_code.strip()
        if db.execute(
            select(CrmCustomer.id).where(
                and_(CrmCustomer.business_id == business_id, CrmCustomer.customer_code == code)
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Customer code '{code}' already exists in this business.")

        if payload.email and db.execute(
            select(CrmCustomer.id).where(
                and_(
                    CrmCustomer.business_id == business_id,
                    func.lower(CrmCustomer.email) == payload.email,
                )
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Customer email '{payload.email}' already exists in this business.")

        if db.execute(
            select(CrmCustomer.id).where(
                and_(
                    CrmCustomer.business_id == business_id,
                    func.lower(CrmCustomer.legal_name) == payload.legal_name.strip().lower(),
                    CrmCustomer.is_archived.is_(False),
                )
            )
        ).scalar_one_or_none():
            raise CrmConflictError(
                f"Active customer with legal name '{payload.legal_name.strip()}' already exists."
            )

        if payload.finance_customer_id is not None:
            cls._verify_finance_customer(db, business_id, payload.finance_customer_id)

        cust = CrmCustomer(
            organization_id=organization_id,
            business_id=business_id,
            finance_customer_id=payload.finance_customer_id,
            customer_code=code,
            legal_name=payload.legal_name.strip(),
            trading_name=payload.trading_name.strip() if payload.trading_name else None,
            classification=payload.classification.value,
            lifecycle_status=payload.lifecycle_status.value,
            tax_identifier=payload.tax_identifier.strip() if payload.tax_identifier else None,
            external_reference=payload.external_reference.strip() if payload.external_reference else None,
            billing_address=payload.billing_address,
            service_address=payload.service_address,
            city=payload.city.strip() if payload.city else None,
            country=payload.country.strip() if payload.country else None,
            currency=payload.currency,
            email=payload.email,
            phone=payload.phone.strip() if payload.phone else None,
            website=payload.website.strip() if payload.website else None,
            owner_user_id=payload.owner_user_id or actor_id,
            tags=[t.strip() for t in payload.tags if t.strip()],
            notes=payload.notes,
            created_by=actor_id,
        )
        db.add(cust)
        db.flush()
        _log_activity(
            db,
            organization_id=organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CUSTOMER.value,
            entity_id=cust.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Created CRM customer {cust.customer_code} ({cust.legal_name})",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_CUSTOMER_CREATED",
            target_entity="CrmCustomer",
            target_id=cust.id,
            change_summary={"customer_code": cust.customer_code, "legal_name": cust.legal_name},
        )
        db.flush()
        return cust

    @classmethod
    def _verify_finance_customer(cls, db: Session, business_id: str, finance_customer_id: int) -> Customer:
        fc = db.execute(
            select(Customer).where(
                and_(Customer.id == finance_customer_id, Customer.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not fc:
            raise CrmError(
                f"Finance customer '{finance_customer_id}' does not exist in this business workspace."
            )
        return fc

    @classmethod
    def list_customers(
        cls,
        db: Session,
        *,
        business_id: str,
        search: str | None = None,
        lifecycle_status: str | None = None,
        classification: str | None = None,
        include_archived: bool = False,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[CrmCustomer], int]:
        filters = [CrmCustomer.business_id == business_id]
        if not include_archived:
            filters.append(CrmCustomer.is_archived.is_(False))
        if lifecycle_status:
            filters.append(CrmCustomer.lifecycle_status == lifecycle_status)
        if classification:
            filters.append(CrmCustomer.classification == classification)
        if search and search.strip():
            pat = f"%{search.strip()}%"
            filters.append(
                or_(
                    CrmCustomer.legal_name.ilike(pat),
                    CrmCustomer.trading_name.ilike(pat),
                    CrmCustomer.customer_code.ilike(pat),
                    CrmCustomer.email.ilike(pat),
                )
            )

        sort_map = {
            "legal_name": CrmCustomer.legal_name,
            "customer_code": CrmCustomer.customer_code,
            "lifecycle_status": CrmCustomer.lifecycle_status,
            "created_at": CrmCustomer.created_at,
        }
        col = sort_map.get(sort_by, CrmCustomer.created_at)
        order = asc(col) if sort_dir.lower() == "asc" else desc(col)

        total = int(
            db.execute(select(func.count(CrmCustomer.id)).where(and_(*filters))).scalar() or 0
        )
        rows = list(
            db.execute(
                select(CrmCustomer)
                .where(and_(*filters))
                .order_by(order)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            .scalars()
            .all()
        )
        return rows, total

    @classmethod
    def get_customer(
        cls, db: Session, business_id: str, customer_id: str, *, for_update: bool = False
    ) -> CrmCustomer:
        stmt = select(CrmCustomer).where(
            and_(CrmCustomer.id == customer_id, CrmCustomer.business_id == business_id)
        )
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        cust = db.execute(stmt).scalar_one_or_none()
        if not cust:
            raise CrmNotFoundError(f"CRM customer '{customer_id}' not found.")
        return cust

    @classmethod
    def update_customer(
        cls,
        db: Session,
        *,
        business_id: str,
        customer_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmCustomerUpdate,
    ) -> CrmCustomer:
        cust = cls.get_customer(db, business_id, customer_id, for_update=True)
        data = payload.model_dump(exclude_unset=True)
        if (
            "email" in data
            and data["email"]
            and data["email"] != cust.email
            and db.execute(
                select(CrmCustomer.id).where(
                    and_(
                        CrmCustomer.business_id == business_id,
                        func.lower(CrmCustomer.email) == data["email"],
                        CrmCustomer.id != cust.id,
                    )
                )
            ).scalar_one_or_none()
        ):
            raise CrmConflictError(f"Customer email '{data['email']}' is already in use.")

        if "classification" in data and data["classification"] is not None:
            data["classification"] = data["classification"].value
        if "lifecycle_status" in data and data["lifecycle_status"] is not None:
            data["lifecycle_status"] = data["lifecycle_status"].value
        for k, v in data.items():
            setattr(cust, k, v)
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_CUSTOMER_UPDATED",
            target_entity="CrmCustomer",
            target_id=cust.id,
            change_summary={"fields": sorted(data.keys())},
        )
        db.flush()
        return cust

    @classmethod
    def archive_customer(
        cls, db: Session, *, business_id: str, customer_id: str, actor_id: str, actor_role: str
    ) -> CrmCustomer:
        cust = cls.get_customer(db, business_id, customer_id, for_update=True)
        cust.is_archived = True
        cust.lifecycle_status = CustomerLifecycle.ARCHIVED.value
        cust.archived_at = datetime.now(UTC)
        _log_activity(
            db,
            organization_id=cust.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CUSTOMER.value,
            entity_id=cust.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Archived customer {cust.customer_code}",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_CUSTOMER_ARCHIVED",
            target_entity="CrmCustomer",
            target_id=cust.id,
            change_summary={"customer_code": cust.customer_code, "is_archived": True},
        )
        db.flush()
        return cust

    @classmethod
    def link_finance_customer(
        cls,
        db: Session,
        *,
        business_id: str,
        customer_id: str,
        finance_customer_id: int,
        actor_id: str,
        actor_role: str,
    ) -> CrmCustomer:
        cust = cls.get_customer(db, business_id, customer_id, for_update=True)
        fc = cls._verify_finance_customer(db, business_id, finance_customer_id)
        cust.finance_customer_id = fc.id
        _log_activity(
            db,
            organization_id=cust.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CUSTOMER.value,
            entity_id=cust.id,
            activity_type=CrmActivityType.INVOICE_LINK.value,
            summary=f"Linked to finance customer {fc.customer_code} (#{fc.id})",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_FINANCE_LINK",
            target_entity="CrmCustomer",
            target_id=cust.id,
            change_summary={"finance_customer_id": fc.id, "finance_customer_code": fc.customer_code},
        )
        db.flush()
        return cust

    @classmethod
    def add_contact(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        customer_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmContactCreate,
    ) -> CrmContact:
        cust = cls.get_customer(db, business_id, customer_id)
        if payload.is_primary:
            for existing in db.execute(
                select(CrmContact).where(
                    and_(CrmContact.customer_id == cust.id, CrmContact.is_primary.is_(True))
                )
            ).scalars():
                existing.is_primary = False
        contact = CrmContact(
            organization_id=organization_id,
            business_id=business_id,
            customer_id=cust.id,
            full_name=payload.full_name.strip(),
            job_title=payload.job_title.strip() if payload.job_title else None,
            contact_role=payload.contact_role.value,
            email=payload.email,
            phone=payload.phone.strip() if payload.phone else None,
            is_primary=payload.is_primary,
            notes=payload.notes,
            created_by=actor_id,
        )
        db.add(contact)
        db.flush()
        _log_activity(
            db,
            organization_id=organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CUSTOMER.value,
            entity_id=cust.id,
            activity_type=CrmActivityType.NOTE.value,
            summary=f"Added contact {contact.full_name} ({contact.contact_role})",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        return contact

    # ------------------------------------------------------------------
    # Leads & Opportunities
    # ------------------------------------------------------------------
    @classmethod
    def create_lead(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmLeadCreate,
    ) -> CrmLead:
        code = payload.lead_code.strip()
        if db.execute(
            select(CrmLead.id).where(
                and_(CrmLead.business_id == business_id, CrmLead.lead_code == code)
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Lead code '{code}' already exists.")
        lead = CrmLead(
            organization_id=organization_id,
            business_id=business_id,
            lead_code=code,
            company_name=payload.company_name.strip(),
            contact_name=payload.contact_name.strip(),
            email=payload.email,
            phone=payload.phone.strip() if payload.phone else None,
            source=payload.source.value,
            status=LeadStatus.NEW.value,
            estimated_value=_q(payload.estimated_value) if payload.estimated_value is not None else None,
            currency=payload.currency,
            owner_user_id=payload.owner_user_id or actor_id,
            tags=[t.strip() for t in payload.tags if t.strip()],
            notes=payload.notes,
            created_by=actor_id,
        )
        db.add(lead)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_LEAD_CREATED",
            target_entity="CrmLead",
            target_id=lead.id,
            change_summary={"lead_code": lead.lead_code, "company_name": lead.company_name, "source": lead.source},
        )
        db.flush()
        return lead

    @classmethod
    def list_leads(cls, db: Session, business_id: str, status: str | None = None) -> list[CrmLead]:
        filters = [CrmLead.business_id == business_id]
        if status:
            filters.append(CrmLead.status == status)
        return list(
            db.execute(select(CrmLead).where(and_(*filters)).order_by(desc(CrmLead.created_at))).scalars().all()
        )

    @classmethod
    def update_lead_status(
        cls,
        db: Session,
        *,
        business_id: str,
        lead_id: str,
        new_status: str,
        reason: str | None,
        actor_id: str,
        actor_role: str,
    ) -> CrmLead:
        lead = db.execute(
            _lock_if_pg(
                select(CrmLead).where(and_(CrmLead.id == lead_id, CrmLead.business_id == business_id)),
                db,
            )
        ).scalar_one_or_none()
        if not lead:
            raise CrmNotFoundError("Lead not found.")
        allowed = _LEAD_TRANSITIONS.get(lead.status, set())
        if new_status not in allowed:
            raise CrmError(f"Invalid lead transition: {lead.status} -> {new_status}.")
        if new_status == LeadStatus.DISQUALIFIED.value and not (reason and reason.strip()):
            raise CrmError("Disqualification requires a reason.")
        old_status = lead.status
        lead.status = new_status
        if reason:
            lead.disqualification_reason = reason.strip()
        _log_activity(
            db,
            organization_id=lead.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.LEAD.value,
            entity_id=lead.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Lead status {old_status} -> {new_status}",
            details=reason,
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_LEAD_STATUS_CHANGED",
            target_entity="CrmLead",
            target_id=lead.id,
            change_summary={"from": old_status, "to": new_status},
            rationale=reason,
        )
        db.flush()
        return lead

    @classmethod
    def convert_lead(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        lead_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmLeadConvertIn,
    ) -> dict[str, Any]:
        lead = db.execute(
            _lock_if_pg(
                select(CrmLead).where(and_(CrmLead.id == lead_id, CrmLead.business_id == business_id)),
                db,
            )
        ).scalar_one_or_none()
        if not lead:
            raise CrmNotFoundError("Lead not found.")
        if lead.status != LeadStatus.QUALIFIED.value:
            raise CrmError(f"Only QUALIFIED leads can be converted (got {lead.status}).")

        cust = cls.create_customer(
            db,
            organization_id=organization_id,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            payload=CrmCustomerCreate(
                customer_code=payload.customer_code,
                legal_name=lead.company_name,
                classification=payload.classification,
                lifecycle_status=CustomerLifecycle.ACTIVE,
                currency=lead.currency,
                email=lead.email,
                phone=lead.phone,
                owner_user_id=lead.owner_user_id,
                tags=list(lead.tags or []),
                notes=lead.notes,
            ),
        )
        cls.add_contact(
            db,
            organization_id=organization_id,
            business_id=business_id,
            customer_id=cust.id,
            actor_id=actor_id,
            actor_role=actor_role,
            payload=CrmContactCreate(
                full_name=lead.contact_name,
                contact_role="PRIMARY",
                email=lead.email,
                phone=lead.phone,
                is_primary=True,
            ),
        )
        opp: CrmOpportunity | None = None
        if payload.create_opportunity:
            opp_code = payload.opportunity_code or f"OPP-{lead.lead_code}"
            opp = cls.create_opportunity(
                db,
                organization_id=organization_id,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=actor_role,
                payload=CrmOpportunityCreate(
                    opportunity_code=opp_code,
                    title=payload.opportunity_title or f"{lead.company_name} Opportunity",
                    customer_id=cust.id,
                    source_lead_id=lead.id,
                    stage=OpportunityStage.IDENTIFIED,
                    expected_value=lead.estimated_value or ZERO,
                    currency=lead.currency,
                    probability_pct=payload.probability_pct,
                    expected_close_date=payload.expected_close_date
                    or (datetime.now(UTC).date() + timedelta(days=30)),
                    owner_user_id=lead.owner_user_id,
                ),
            )
            lead.converted_opportunity_id = opp.id

        lead.status = LeadStatus.CONVERTED.value
        lead.converted_customer_id = cust.id
        lead.converted_at = datetime.now(UTC)
        _log_activity(
            db,
            organization_id=organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.LEAD.value,
            entity_id=lead.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Converted lead to customer {cust.customer_code}",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_LEAD_CONVERTED",
            target_entity="CrmLead",
            target_id=lead.id,
            change_summary={
                "customer_id": cust.id,
                "opportunity_id": opp.id if opp else None,
            },
        )
        db.flush()
        return {"lead": lead, "customer": cust, "opportunity": opp}

    @classmethod
    def create_opportunity(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmOpportunityCreate,
    ) -> CrmOpportunity:
        code = payload.opportunity_code.strip()
        if db.execute(
            select(CrmOpportunity.id).where(
                and_(CrmOpportunity.business_id == business_id, CrmOpportunity.opportunity_code == code)
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Opportunity code '{code}' already exists.")
        cls.get_customer(db, business_id, payload.customer_id)
        opp = CrmOpportunity(
            organization_id=organization_id,
            business_id=business_id,
            opportunity_code=code,
            title=payload.title.strip(),
            customer_id=payload.customer_id,
            primary_contact_id=payload.primary_contact_id,
            source_lead_id=payload.source_lead_id,
            stage=payload.stage.value,
            expected_value=_q(payload.expected_value),
            currency=payload.currency,
            probability_pct=Decimal(str(payload.probability_pct)).quantize(PCT_Q),
            expected_close_date=payload.expected_close_date,
            owner_user_id=payload.owner_user_id or actor_id,
            next_action=payload.next_action,
            next_action_date=payload.next_action_date,
            notes=payload.notes,
            created_by=actor_id,
        )
        db.add(opp)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_OPPORTUNITY_CREATED",
            target_entity="CrmOpportunity",
            target_id=opp.id,
            change_summary={
                "opportunity_code": opp.opportunity_code,
                "expected_value": str(opp.expected_value),
                "currency": opp.currency,
                "stage": opp.stage,
            },
        )
        db.flush()
        return opp

    @classmethod
    def list_opportunities(cls, db: Session, business_id: str, stage: str | None = None) -> list[CrmOpportunityOut]:
        filters = [CrmOpportunity.business_id == business_id]
        if stage:
            filters.append(CrmOpportunity.stage == stage)
        rows = list(
            db.execute(
                select(CrmOpportunity).where(and_(*filters)).order_by(CrmOpportunity.expected_close_date.asc())
            )
            .scalars()
            .all()
        )
        return [_enrich_opp(o) for o in rows]

    @classmethod
    def transition_opportunity_stage(
        cls,
        db: Session,
        *,
        business_id: str,
        opp_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmOpportunityStageIn,
    ) -> CrmOpportunity:
        opp = db.execute(
            _lock_if_pg(
                select(CrmOpportunity).where(
                    and_(CrmOpportunity.id == opp_id, CrmOpportunity.business_id == business_id)
                ),
                db,
            )
        ).scalar_one_or_none()
        if not opp:
            raise CrmNotFoundError("Opportunity not found.")
        if opp.stage in (OpportunityStage.WON.value, OpportunityStage.LOST.value):
            raise CrmError(f"Closed opportunity in '{opp.stage}' stage cannot transition.")
        target = payload.stage.value
        if target == OpportunityStage.LOST.value and not (payload.loss_reason and payload.loss_reason.strip()):
            raise CrmError("Closing an opportunity as LOST requires a loss_reason.")

        old_stage = opp.stage
        opp.stage = target
        if target == OpportunityStage.WON.value:
            opp.probability_pct = Decimal("100.00")
            opp.closed_at = datetime.now(UTC)
        elif target == OpportunityStage.LOST.value:
            opp.probability_pct = Decimal("0.00")
            opp.loss_reason = payload.loss_reason.strip() if payload.loss_reason else None
            opp.closed_at = datetime.now(UTC)
        elif payload.probability_pct is not None:
            opp.probability_pct = Decimal(str(payload.probability_pct)).quantize(PCT_Q)
        if payload.next_action is not None:
            opp.next_action = payload.next_action
        if payload.next_action_date is not None:
            opp.next_action_date = payload.next_action_date

        _log_activity(
            db,
            organization_id=opp.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.OPPORTUNITY.value,
            entity_id=opp.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Stage {old_stage} -> {target}",
            details=payload.loss_reason,
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CRM_OPPORTUNITY_STAGE_CHANGED",
            target_entity="CrmOpportunity",
            target_id=opp.id,
            change_summary={"from": old_stage, "to": target},
            rationale=payload.loss_reason,
        )
        db.flush()
        return opp

    @classmethod
    def add_activity(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: CrmActivityCreate,
    ) -> CrmActivity:
        return _log_activity(
            db,
            organization_id=organization_id,
            business_id=business_id,
            entity_type=payload.entity_type.value,
            entity_id=payload.entity_id,
            activity_type=payload.activity_type.value,
            summary=payload.summary.strip(),
            details=payload.details,
            due_date=payload.due_date,
            actor_id=actor_id,
            actor_role=actor_role,
        )

    @classmethod
    def list_activities(
        cls, db: Session, business_id: str, entity_type: str, entity_id: str
    ) -> list[CrmActivity]:
        return list(
            db.execute(
                select(CrmActivity)
                .where(
                    and_(
                        CrmActivity.business_id == business_id,
                        CrmActivity.entity_type == entity_type,
                        CrmActivity.entity_id == entity_id,
                    )
                )
                .order_by(desc(CrmActivity.created_at))
            )
            .scalars()
            .all()
        )

    # ------------------------------------------------------------------
    # Contracts, Types, Versions, Documents & Milestones
    # ------------------------------------------------------------------
    @classmethod
    def create_contract_type(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        payload: ContractTypeCreate,
    ) -> CrmContractType:
        code = payload.code.strip().upper()
        if db.execute(
            select(CrmContractType.id).where(
                and_(CrmContractType.business_id == business_id, CrmContractType.code == code)
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Contract type '{code}' already exists.")
        ct = CrmContractType(
            organization_id=organization_id,
            business_id=business_id,
            code=code,
            name=payload.name.strip(),
            description=payload.description,
            default_notice_days=payload.default_notice_days,
            requires_approval=payload.requires_approval,
            created_by=actor_id,
        )
        db.add(ct)
        db.flush()
        return ct

    @classmethod
    def list_contract_types(cls, db: Session, business_id: str) -> list[CrmContractType]:
        return list(
            db.execute(
                select(CrmContractType)
                .where(CrmContractType.business_id == business_id)
                .order_by(asc(CrmContractType.name))
            )
            .scalars()
            .all()
        )

    @classmethod
    def create_contract(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        payload: ContractCreate,
    ) -> CrmContract:
        num = payload.contract_number.strip()
        if db.execute(
            select(CrmContract.id).where(
                and_(CrmContract.business_id == business_id, CrmContract.contract_number == num)
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Contract number '{num}' already exists.")
        cust = cls.get_customer(db, business_id, payload.customer_id)
        if payload.opportunity_id:
            opp = db.execute(
                select(CrmOpportunity).where(
                    and_(
                        CrmOpportunity.id == payload.opportunity_id,
                        CrmOpportunity.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not opp:
                raise CrmError("Referenced opportunity does not exist in this business workspace.")
        if payload.contract_type_id:
            ct = db.execute(
                select(CrmContractType).where(
                    and_(
                        CrmContractType.id == payload.contract_type_id,
                        CrmContractType.business_id == business_id,
                    )
                )
            ).scalar_one_or_none()
            if not ct:
                raise CrmError("Referenced contract type does not exist in this business workspace.")

        contract = CrmContract(
            organization_id=organization_id,
            business_id=business_id,
            contract_number=num,
            title=payload.title.strip(),
            contract_type_id=payload.contract_type_id,
            customer_id=cust.id,
            opportunity_id=payload.opportunity_id,
            counterparty_name=(payload.counterparty_name or cust.legal_name).strip(),
            status=ContractStatus.DRAFT.value,
            contract_value=_q(payload.contract_value),
            currency=payload.currency,
            start_date=payload.start_date,
            end_date=payload.end_date,
            notice_period_days=payload.notice_period_days,
            auto_renew=payload.auto_renew,
            renewal_status=RenewalStatus.UPCOMING.value if payload.auto_renew else RenewalStatus.NONE.value,
            payment_terms=payload.payment_terms.strip().upper(),
            terms_summary=payload.terms_summary,
            obligations_summary=payload.obligations_summary,
            owner_user_id=payload.owner_user_id or actor_id,
            assigned_approver_id=payload.assigned_approver_id,
            current_version_number=1,
            created_by=actor_id,
        )
        db.add(contract)
        db.flush()
        db.add(
            CrmContractVersion(
                organization_id=organization_id,
                business_id=business_id,
                contract_id=contract.id,
                version_number=1,
                status=ContractVersionStatus.DRAFT.value,
                title=contract.title,
                contract_value=contract.contract_value,
                currency=contract.currency,
                start_date=contract.start_date,
                end_date=contract.end_date,
                payment_terms=contract.payment_terms,
                terms_summary=contract.terms_summary,
                obligations_summary=contract.obligations_summary,
                change_summary="Initial draft version",
                created_by=actor_id,
                created_at=datetime.now(UTC),
            )
        )
        _log_activity(
            db,
            organization_id=organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=contract.id,
            activity_type=CrmActivityType.VERSION.value,
            summary=f"Created contract {contract.contract_number} (v1 DRAFT)",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_CREATED",
            target_entity="CrmContract",
            target_id=contract.id,
            change_summary={
                "contract_number": contract.contract_number,
                "contract_value": str(contract.contract_value),
                "currency": contract.currency,
            },
        )
        db.flush()
        db.refresh(contract)
        return contract

    @classmethod
    def get_contract(
        cls, db: Session, business_id: str, contract_id: str, *, for_update: bool = False
    ) -> CrmContract:
        stmt = select(CrmContract).where(
            and_(CrmContract.id == contract_id, CrmContract.business_id == business_id)
        )
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        c = db.execute(stmt).scalar_one_or_none()
        if not c:
            raise CrmNotFoundError(f"Contract '{contract_id}' not found.")
        return c

    @classmethod
    def list_contracts(cls, db: Session, business_id: str, status: str | None = None) -> list[CrmContract]:
        filters = [CrmContract.business_id == business_id]
        if status:
            filters.append(CrmContract.status == status)
        return list(
            db.execute(select(CrmContract).where(and_(*filters)).order_by(desc(CrmContract.created_at))).scalars().all()
        )

    @classmethod
    def update_or_revise_contract(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        actor_id: str,
        actor_role: str,
        payload: ContractUpdate,
        force_new_version: bool = False,
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status in (ContractStatus.EXPIRED.value, ContractStatus.TERMINATED.value, ContractStatus.CANCELLED.value, ContractStatus.RENEWED.value):
            raise CrmError(f"Cannot modify contract in terminal status '{c.status}'.")

        if not force_new_version and c.status not in (ContractStatus.DRAFT.value, ContractStatus.REVIEW.value):
            raise CrmError(
                "Approved or active contracts cannot be overwritten silently. Use revise to create a new draft version."
            )

        data = payload.model_dump(exclude_unset=True)
        change_summary = data.pop("change_summary", None) or "Contract update"
        new_start = data.get("start_date", c.start_date)
        new_end = data.get("end_date", c.end_date)
        if new_end < new_start:
            raise CrmError("end_date must be on or after start_date.")
        if "contract_value" in data and data["contract_value"] is not None:
            data["contract_value"] = _q(data["contract_value"])

        for k, v in data.items():
            setattr(c, k, v)

        if force_new_version:
            next_v = c.current_version_number + 1
            c.current_version_number = next_v
            c.status = ContractStatus.DRAFT.value
            c.submitted_by = None
            c.submitted_at = None
            db.add(
                CrmContractVersion(
                    organization_id=c.organization_id,
                    business_id=business_id,
                    contract_id=c.id,
                    version_number=next_v,
                    status=ContractVersionStatus.DRAFT.value,
                    title=c.title,
                    contract_value=c.contract_value,
                    currency=c.currency,
                    start_date=c.start_date,
                    end_date=c.end_date,
                    payment_terms=c.payment_terms,
                    terms_summary=c.terms_summary,
                    obligations_summary=c.obligations_summary,
                    change_summary=change_summary,
                    created_by=actor_id,
                    created_at=datetime.now(UTC),
                )
            )
            _log_activity(
                db,
                organization_id=c.organization_id,
                business_id=business_id,
                entity_type=CrmEntityType.CONTRACT.value,
                entity_id=c.id,
                activity_type=CrmActivityType.VERSION.value,
                summary=f"Created new draft revision v{next_v} (approved version preserved)",
                details=change_summary,
                actor_id=actor_id,
                actor_role=actor_role,
            )
            record_financial_audit_event(
                db,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=actor_role,
                event_category="CONTRACT_REVISED",
                target_entity="CrmContract",
                target_id=c.id,
                change_summary={"new_version": next_v, "preserved_approved": c.approved_version_number},
                rationale=change_summary,
            )
        else:
            cur_ver = db.execute(
                select(CrmContractVersion).where(
                    and_(
                        CrmContractVersion.contract_id == c.id,
                        CrmContractVersion.version_number == c.current_version_number,
                    )
                )
            ).scalar_one_or_none()
            if cur_ver and cur_ver.status == ContractVersionStatus.DRAFT.value:
                cur_ver.title = c.title
                cur_ver.contract_value = c.contract_value
                cur_ver.start_date = c.start_date
                cur_ver.end_date = c.end_date
                cur_ver.payment_terms = c.payment_terms
                cur_ver.terms_summary = c.terms_summary
                cur_ver.obligations_summary = c.obligations_summary
                cur_ver.change_summary = change_summary

        db.flush()
        db.refresh(c)
        return c

    @classmethod
    def send_contract_to_review(
        cls, db: Session, *, business_id: str, contract_id: str, actor_id: str, actor_role: str
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status != ContractStatus.DRAFT.value:
            raise CrmError(f"Only DRAFT contracts can enter REVIEW (got {c.status}).")
        c.status = ContractStatus.REVIEW.value
        _log_activity(
            db,
            organization_id=c.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=c.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Moved v{c.current_version_number} to REVIEW",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        db.flush()
        return c

    @classmethod
    def submit_contract_for_approval(
        cls, db: Session, *, business_id: str, contract_id: str, actor_id: str, actor_role: str
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status not in (ContractStatus.DRAFT.value, ContractStatus.REVIEW.value):
            raise CrmError(f"Contract in '{c.status}' status cannot be submitted for approval.")
        c.status = ContractStatus.PENDING_APPROVAL.value
        c.submitted_by = actor_id
        c.submitted_at = datetime.now(UTC)
        _log_activity(
            db,
            organization_id=c.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=c.id,
            activity_type=CrmActivityType.APPROVAL.value,
            summary=f"Submitted v{c.current_version_number} for Checker approval",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_SUBMITTED",
            target_entity="CrmContract",
            target_id=c.id,
            change_summary={"contract_number": c.contract_number, "version": c.current_version_number},
        )
        db.flush()
        return c

    @classmethod
    def approve_contract(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        actor_id: str,
        actor_role: str,
        emergency_override: bool = False,
        emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status != ContractStatus.PENDING_APPROVAL.value:
            raise CrmError(f"Contract must be PENDING_APPROVAL to approve (got {c.status}).")
        maker_id = c.submitted_by or c.created_by
        if _from_universal_engine:
            is_self = _universal_is_self_approved
            fully_approved = True
            apv_id = None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                db,
                business_id=business_id,
                organization_id=c.organization_id,
                module="CRM",
                entity_type="CONTRACT_EXCEPTION",
                entity_id=c.id,
                actor_id=actor_id,
                actor_role=actor_role,
                record_created_by=maker_id,
                record_description=f"Contract {c.contract_number} v{c.current_version_number}",
                target_entity="CrmContract",
                amount=c.contract_value,
                currency=c.currency,
                allow_emergency_override=emergency_override,
                emergency_reason=emergency_reason,
                error_cls=CrmError,
            )
        if not fully_approved:
            _log_activity(
                db, organization_id=c.organization_id, business_id=business_id,
                entity_type=CrmEntityType.CONTRACT.value, entity_id=c.id,
                activity_type=CrmActivityType.APPROVAL.value,
                summary=f"Approval stage advanced ({apv_id})", actor_id=actor_id,
            )
            db.flush()
            return c
        now = datetime.now(UTC)
        # Preserve old approved version as SUPERSEDED
        for v in db.execute(
            select(CrmContractVersion).where(CrmContractVersion.contract_id == c.id)
        ).scalars():
            if v.version_number == c.current_version_number:
                v.status = ContractVersionStatus.APPROVED.value
                v.approved_by = actor_id
                v.approved_at = now
            elif v.status == ContractVersionStatus.APPROVED.value:
                v.status = ContractVersionStatus.SUPERSEDED.value

        c.status = ContractStatus.APPROVED.value
        c.approved_version_number = c.current_version_number
        c.approved_by = actor_id
        c.approved_at = now
        c.is_self_approved = is_self
        _log_activity(
            db,
            organization_id=c.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=c.id,
            activity_type=CrmActivityType.APPROVAL.value,
            summary=f"Approved v{c.current_version_number}",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_APPROVED",
            target_entity="CrmContract",
            target_id=c.id,
            change_summary={
                "contract_number": c.contract_number,
                "approved_version": c.approved_version_number,
                "is_self_approved": is_self,
            },
        )
        db.flush()
        db.refresh(c)
        return c

    @classmethod
    def reject_contract(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
        _from_universal_engine: bool = False,
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status != ContractStatus.PENDING_APPROVAL.value:
            raise CrmError(f"Only PENDING_APPROVAL contracts can be rejected (got {c.status}).")
        if not _from_universal_engine:
            from app.services.approval_module_bridge import sync_module_negative_decision

            sync_module_negative_decision(
                db, business_id=business_id, entity_type="CONTRACT_EXCEPTION", entity_id=c.id,
                action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                error_cls=CrmError,
            )
        c.status = ContractStatus.DRAFT.value
        c.rejected_by = actor_id
        c.rejected_at = datetime.now(UTC)
        c.rejection_reason = reason.strip()
        _log_activity(
            db,
            organization_id=c.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=c.id,
            activity_type=CrmActivityType.APPROVAL.value,
            summary="Rejected approval request (returned to DRAFT)",
            details=c.rejection_reason,
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_REJECTED",
            target_entity="CrmContract",
            target_id=c.id,
            change_summary={"contract_number": c.contract_number},
            rationale=c.rejection_reason,
        )
        db.flush()
        return c

    @classmethod
    def activate_contract(
        cls, db: Session, *, business_id: str, contract_id: str, actor_id: str, actor_role: str
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status != ContractStatus.APPROVED.value:
            raise CrmError(
                f"Contract must be APPROVED before activation (got {c.status}). Unauthorized activation blocked."
            )
        c.status = ContractStatus.ACTIVE.value
        c.activated_by = actor_id
        c.activated_at = datetime.now(UTC)
        _log_activity(
            db,
            organization_id=c.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=c.id,
            activity_type=CrmActivityType.STATUS_CHANGE.value,
            summary=f"Activated contract {c.contract_number} (v{c.approved_version_number})",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_ACTIVATED",
            target_entity="CrmContract",
            target_id=c.id,
            change_summary={"contract_number": c.contract_number, "approved_version": c.approved_version_number},
        )
        db.flush()
        return c

    @classmethod
    def cancel_or_terminate_contract(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        actor_id: str,
        actor_role: str,
        reason: str,
        _from_universal_engine: bool = False,
    ) -> CrmContract:
        c = cls.get_contract(db, business_id, contract_id, for_update=True)
        if c.status in (ContractStatus.DRAFT.value, ContractStatus.REVIEW.value, ContractStatus.PENDING_APPROVAL.value):
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="CONTRACT_EXCEPTION", entity_id=c.id,
                    action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=CrmError,
                )
            c.status = ContractStatus.CANCELLED.value
            c.cancellation_reason = reason.strip()
            ev = "CONTRACT_CANCELLED"
        elif c.status in (ContractStatus.APPROVED.value, ContractStatus.ACTIVE.value):
            c.status = ContractStatus.TERMINATED.value
            c.terminated_at = datetime.now(UTC)
            c.termination_reason = reason.strip()
            ev = "CONTRACT_TERMINATED"
        else:
            raise CrmError(f"Contract in '{c.status}' status cannot be cancelled or terminated.")
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category=ev,
            target_entity="CrmContract",
            target_id=c.id,
            change_summary={"contract_number": c.contract_number, "status": c.status},
            rationale=reason.strip(),
        )
        db.flush()
        return c

    @classmethod
    def renew_contract(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        actor_id: str,
        actor_role: str,
        payload: ContractRenewIn,
    ) -> CrmContract:
        old = cls.get_contract(db, business_id, contract_id, for_update=True)
        if old.status not in (ContractStatus.ACTIVE.value, ContractStatus.EXPIRED.value):
            raise CrmError(f"Only ACTIVE or EXPIRED contracts can be renewed (got {old.status}).")
        if payload.new_end_date < payload.new_start_date:
            raise CrmError("new_end_date must be on or after new_start_date.")
        new_c = cls.create_contract(
            db,
            organization_id=old.organization_id,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            payload=ContractCreate(
                contract_number=payload.new_contract_number,
                title=old.title,
                contract_type_id=old.contract_type_id,
                customer_id=old.customer_id,
                opportunity_id=old.opportunity_id,
                counterparty_name=old.counterparty_name,
                contract_value=payload.new_contract_value if payload.new_contract_value is not None else old.contract_value,
                currency=old.currency,
                start_date=payload.new_start_date,
                end_date=payload.new_end_date,
                notice_period_days=old.notice_period_days,
                auto_renew=old.auto_renew,
                payment_terms=old.payment_terms,
                terms_summary=old.terms_summary,
                obligations_summary=old.obligations_summary,
                owner_user_id=old.owner_user_id,
            ),
        )
        new_c.renewed_from_contract_id = old.id
        old.status = ContractStatus.RENEWED.value
        old.renewal_status = RenewalStatus.RENEWED.value
        old.renewed_to_contract_id = new_c.id
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_RENEWED",
            target_entity="CrmContract",
            target_id=old.id,
            change_summary={"renewed_to_contract_id": new_c.id, "new_contract_number": new_c.contract_number},
            rationale=payload.change_summary,
        )
        db.flush()
        db.refresh(new_c)
        return new_c

    @classmethod
    def mark_expired_contracts(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_id: str,
        actor_role: str,
        as_of_date: date | None = None,
    ) -> list[str]:
        ref = as_of_date or datetime.now(UTC).date()
        exp = list(
            db.execute(
                _lock_if_pg(
                    select(CrmContract).where(
                        and_(
                            CrmContract.business_id == business_id,
                            CrmContract.status == ContractStatus.ACTIVE.value,
                            CrmContract.end_date < ref,
                        )
                    ),
                    db,
                )
            )
            .scalars()
            .all()
        )
        ids: list[str] = []
        for c in exp:
            c.status = ContractStatus.EXPIRED.value
            ids.append(c.id)
            record_financial_audit_event(
                db,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=actor_role,
                event_category="CONTRACT_EXPIRED",
                target_entity="CrmContract",
                target_id=c.id,
                change_summary={"contract_number": c.contract_number, "end_date": c.end_date.isoformat()},
            )
        db.flush()
        return ids

    # ------------------------------------------------------------------
    # Secure Document Storage (reuses DATA_DIR + sanitize_filename)
    # ------------------------------------------------------------------
    @staticmethod
    def _tenant_contract_dir(business_id: str, contract_id: str) -> Path:
        base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
        target = (base / "tenants" / sanitize_filename(business_id) / "contracts" / sanitize_filename(contract_id)).resolve()
        if not target.is_relative_to(base):
            raise CrmError("Invalid storage path.")
        return target

    @classmethod
    def save_contract_document(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        filename: str,
        content_type: str,
        data: bytes,
        actor_id: str,
        actor_role: str,
    ) -> CrmContractDocument:
        c = cls.get_contract(db, business_id, contract_id)
        if len(data) == 0:
            raise CrmError("Uploaded document is empty.")
        if len(data) > MAX_DOC_BYTES:
            raise CrmError(f"Document exceeds maximum allowed size of {MAX_DOC_BYTES // (1024 * 1024)} MiB.")
        safe_orig = sanitize_filename(filename or "document.bin")
        ext = Path(safe_orig).suffix.lower()
        if ext not in ALLOWED_DOC_EXTENSIONS:
            raise CrmError(f"Unsupported file extension '{ext}'. Allowed: {sorted(ALLOWED_DOC_EXTENSIONS)}.")

        target_dir = cls._tenant_contract_dir(business_id, c.id)
        target_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid4().hex}_{safe_orig}"
        file_path = (target_dir / stored_name).resolve()
        if not file_path.is_relative_to(target_dir):
            raise CrmError("Path traversal detected.")
        file_path.write_bytes(data)

        digest = hashlib.sha256(data).hexdigest()
        base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
        storage_key = str(file_path.relative_to(base)).replace("\\", "/")

        doc = CrmContractDocument(
            organization_id=c.organization_id,
            business_id=business_id,
            contract_id=c.id,
            version_number=c.current_version_number,
            original_filename=safe_orig,
            stored_filename=stored_name,
            storage_key=storage_key,
            content_type=(content_type or "application/octet-stream")[:128],
            size_bytes=len(data),
            sha256_hash=digest,
            uploaded_by=actor_id,
            created_at=datetime.now(UTC),
        )
        db.add(doc)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_DOCUMENT_UPLOADED",
            target_entity="CrmContractDocument",
            target_id=doc.id,
            change_summary={"contract_id": c.id, "filename": safe_orig, "sha256": digest, "size_bytes": len(data)},
        )
        db.flush()
        return doc

    @classmethod
    def resolve_contract_document_file(
        cls, db: Session, *, business_id: str, contract_id: str, doc_id: str
    ) -> tuple[CrmContractDocument, Path]:
        doc = db.execute(
            select(CrmContractDocument).where(
                and_(
                    CrmContractDocument.id == doc_id,
                    CrmContractDocument.contract_id == contract_id,
                    CrmContractDocument.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if not doc:
            raise CrmNotFoundError("Contract document not found.")
        base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
        file_path = (base / doc.storage_key).resolve()
        if not file_path.is_relative_to(base) or not file_path.exists():
            raise CrmNotFoundError("Stored document file is unavailable.")
        return doc, file_path

    # ------------------------------------------------------------------
    # Billing Milestones & Existing Invoice Traceability (NO auto-invoice)
    # ------------------------------------------------------------------
    @classmethod
    def add_milestone(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        actor_id: str,
        payload: MilestoneCreate,
    ) -> CrmContractMilestone:
        c = cls.get_contract(db, business_id, contract_id)
        code = payload.milestone_code.strip()
        if db.execute(
            select(CrmContractMilestone.id).where(
                and_(CrmContractMilestone.contract_id == c.id, CrmContractMilestone.milestone_code == code)
            )
        ).scalar_one_or_none():
            raise CrmConflictError(f"Milestone code '{code}' already exists on this contract.")
        cur = payload.currency or c.currency
        if cur != c.currency:
            raise CrmError(f"Milestone currency ({cur}) must match contract currency ({c.currency}).")
        ms = CrmContractMilestone(
            organization_id=c.organization_id,
            business_id=business_id,
            contract_id=c.id,
            milestone_code=code,
            title=payload.title.strip(),
            due_date=payload.due_date,
            amount=_q(payload.amount),
            currency=cur,
            status=MilestoneStatus.PLANNED.value,
            notes=payload.notes,
            created_by=actor_id,
        )
        db.add(ms)
        db.flush()
        return ms

    @classmethod
    def link_milestone_invoice(
        cls,
        db: Session,
        *,
        business_id: str,
        contract_id: str,
        milestone_id: str,
        invoice_id: str,
        actor_id: str,
        actor_role: str,
    ) -> MilestoneOut:
        c = cls.get_contract(db, business_id, contract_id)
        ms = db.execute(
            _lock_if_pg(
                select(CrmContractMilestone).where(
                    and_(
                        CrmContractMilestone.id == milestone_id,
                        CrmContractMilestone.contract_id == c.id,
                        CrmContractMilestone.business_id == business_id,
                    )
                ),
                db,
            )
        ).scalar_one_or_none()
        if not ms:
            raise CrmNotFoundError("Billing milestone not found.")
        inv = db.execute(
            select(Invoice).where(and_(Invoice.id == invoice_id, Invoice.business_id == business_id))
        ).scalar_one_or_none()
        if not inv:
            raise CrmError("Referenced finance invoice does not exist in this business workspace.")
        if inv.currency != ms.currency:
            raise CrmError(f"Invoice currency ({inv.currency}) does not match milestone currency ({ms.currency}).")
        cust = cls.get_customer(db, business_id, c.customer_id)
        if cust.finance_customer_id is not None and inv.customer_id != cust.finance_customer_id:
            raise CrmError("Invoice belongs to a different finance customer than this contract's linked customer.")

        ms.linked_invoice_id = inv.id
        ms.status = MilestoneStatus.LINKED.value
        _log_activity(
            db,
            organization_id=c.organization_id,
            business_id=business_id,
            entity_type=CrmEntityType.CONTRACT.value,
            entity_id=c.id,
            activity_type=CrmActivityType.INVOICE_LINK.value,
            summary=f"Linked milestone {ms.milestone_code} to invoice {inv.invoice_number}",
            actor_id=actor_id,
            actor_role=actor_role,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="CONTRACT_INVOICE_LINKED",
            target_entity="CrmContractMilestone",
            target_id=ms.id,
            change_summary={"contract_id": c.id, "invoice_id": inv.id, "invoice_number": inv.invoice_number},
        )
        db.flush()
        out = MilestoneOut.model_validate(ms)
        out.linked_invoice_number = inv.invoice_number
        out.linked_invoice_status = inv.status
        return out

    # ------------------------------------------------------------------
    # BI Summary (Forecasts != Contract Values != Invoices != Recognized Revenue)
    # ------------------------------------------------------------------
    @classmethod
    def get_bi_summary(
        cls, db: Session, *, business_id: str, as_of_date: date | None = None
    ) -> CrmBiSummaryOut:
        ref = as_of_date or datetime.now(UTC).date()
        in_90d = ref + timedelta(days=90)

        customers = list(
            db.execute(select(CrmCustomer).where(CrmCustomer.business_id == business_id)).scalars().all()
        )
        cust_by_lc: dict[str, int] = {}
        for cu in customers:
            cust_by_lc[cu.lifecycle_status] = cust_by_lc.get(cu.lifecycle_status, 0) + 1

        leads = list(
            db.execute(select(CrmLead).where(CrmLead.business_id == business_id)).scalars().all()
        )
        leads_by_src: dict[str, int] = {}
        leads_by_st: dict[str, int] = {}
        for ld in leads:
            leads_by_src[ld.source] = leads_by_src.get(ld.source, 0) + 1
            leads_by_st[ld.status] = leads_by_st.get(ld.status, 0) + 1
        conv_count = leads_by_st.get(LeadStatus.CONVERTED.value, 0)
        conv_rate = (
            (Decimal(conv_count) / Decimal(len(leads)) * Decimal(100)).quantize(PCT_Q, rounding=ROUND_HALF_UP)
            if leads
            else Decimal("0.00")
        )

        opps = list(
            db.execute(select(CrmOpportunity).where(CrmOpportunity.business_id == business_id)).scalars().all()
        )
        pipe_by_stage: dict[str, int] = {}
        opp_curs: dict[str, list[CrmOpportunity]] = {}
        for o in opps:
            pipe_by_stage[o.stage] = pipe_by_stage.get(o.stage, 0) + 1
            opp_curs.setdefault(o.currency, []).append(o)
        pipe_by_cur: list[CrmPipelineCurrencyOut] = []
        for cur in sorted(opp_curs.keys()):
            group = opp_curs[cur]
            open_g = [o for o in group if o.stage in _ACTIVE_OPP_STAGES]
            won_g = [o for o in group if o.stage == OpportunityStage.WON.value]
            lost_g = [o for o in group if o.stage == OpportunityStage.LOST.value]
            pipe_by_cur.append(
                CrmPipelineCurrencyOut(
                    currency=cur,
                    open_count=len(open_g),
                    unweighted_pipeline_value=_q(sum((o.expected_value for o in open_g), ZERO)),
                    weighted_forecast_value=_q(
                        sum((o.expected_value * o.probability_pct / Decimal(100) for o in open_g), ZERO)
                    ),
                    won_count=len(won_g),
                    won_value=_q(sum((o.expected_value for o in won_g), ZERO)),
                    lost_count=len(lost_g),
                    lost_value=_q(sum((o.expected_value for o in lost_g), ZERO)),
                )
            )

        contracts = list(
            db.execute(select(CrmContract).where(CrmContract.business_id == business_id)).scalars().all()
        )
        contracts_by_status: dict[str, int] = {}
        c_curs: dict[str, list[CrmContract]] = {}
        renewals_90 = 0
        notices_due = 0
        for ct in contracts:
            contracts_by_status[ct.status] = contracts_by_status.get(ct.status, 0) + 1
            c_curs.setdefault(ct.currency, []).append(ct)
            if ct.status == ContractStatus.ACTIVE.value and ref <= ct.end_date <= in_90d:
                renewals_90 += 1
            if ct.status == ContractStatus.ACTIVE.value:
                notice_date = ct.end_date - timedelta(days=ct.notice_period_days)
                if ref <= notice_date <= in_90d:
                    notices_due += 1

        milestones = list(
            db.execute(
                select(CrmContractMilestone).where(CrmContractMilestone.business_id == business_id)
            )
            .scalars()
            .all()
        )
        inv_ids = {m.linked_invoice_id for m in milestones if m.linked_invoice_id}
        inv_map: dict[str, Invoice] = {}
        if inv_ids:
            for inv in db.execute(
                select(Invoice).where(and_(Invoice.business_id == business_id, Invoice.id.in_(inv_ids)))
            ).scalars():
                inv_map[inv.id] = inv

        c_by_cur: list[CrmContractCurrencyOut] = []
        for cur in sorted(c_curs.keys()):
            cg = c_curs[cur]
            act = [x for x in cg if x.status == ContractStatus.ACTIVE.value]
            app = [x for x in cg if x.status == ContractStatus.APPROVED.value]
            exp = [x for x in cg if x.status == ContractStatus.EXPIRED.value]
            exp90 = [x for x in act if ref <= x.end_date <= in_90d]
            ms_cur = [m for m in milestones if m.currency == cur]
            linked_inv_sum = _q(
                sum(
                    (
                        inv_map[m.linked_invoice_id].total_amount
                        for m in ms_cur
                        if m.linked_invoice_id and m.linked_invoice_id in inv_map
                    ),
                    ZERO,
                )
            )
            c_by_cur.append(
                CrmContractCurrencyOut(
                    currency=cur,
                    active_count=len(act),
                    active_contract_value=_q(sum((x.contract_value for x in act), ZERO)),
                    approved_count=len(app),
                    approved_contract_value=_q(sum((x.contract_value for x in app), ZERO)),
                    expired_count=len(exp),
                    expiring_90d_count=len(exp90),
                    milestone_total=_q(sum((m.amount for m in ms_cur), ZERO)),
                    linked_invoice_total=linked_inv_sum,
                )
            )

        return CrmBiSummaryOut(
            business_id=business_id,
            as_of_date=ref,
            customers_by_lifecycle=cust_by_lc,
            leads_by_source=leads_by_src,
            leads_by_status=leads_by_st,
            lead_conversion_rate_pct=conv_rate,
            pipeline_by_stage=pipe_by_stage,
            pipeline_by_currency=pipe_by_cur,
            contracts_by_status=contracts_by_status,
            contracts_by_currency=c_by_cur,
            renewals_due_90d=renewals_90,
            upcoming_notice_deadlines=notices_due,
            pending_contract_approvals=contracts_by_status.get(ContractStatus.PENDING_APPROVAL.value, 0),
            linked_milestones_count=sum(1 for m in milestones if m.linked_invoice_id),
            total_milestones_count=len(milestones),
        )
