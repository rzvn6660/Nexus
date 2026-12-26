"""WP-41 ORM Models: Universal CRM & Contract Management.

Multi-tenant (`organization_id` + `business_id`) models reusing existing:
- `customers` (`finance_customer_id` link without duplicating AR/GL customer records)
- `finance_invoices` (`linked_invoice_id` traceability on billing milestones)
- `MakerCheckerService` & `finance_audit_events` for approvals and audit trail
- `DATA_DIR` / `sanitize_filename` pattern for secure contract attachments
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class CustomerClassification(str, Enum):
    ENTERPRISE = "ENTERPRISE"
    SMB = "SMB"
    RETAIL = "RETAIL"
    WHOLESALE = "WHOLESALE"
    GOVERNMENT = "GOVERNMENT"
    PARTNER = "PARTNER"


class CustomerLifecycle(str, Enum):
    PROSPECT = "PROSPECT"
    ACTIVE = "ACTIVE"
    AT_RISK = "AT_RISK"
    INACTIVE = "INACTIVE"
    ARCHIVED = "ARCHIVED"


class ContactRole(str, Enum):
    PRIMARY = "PRIMARY"
    DECISION_MAKER = "DECISION_MAKER"
    BILLING = "BILLING"
    LEGAL = "LEGAL"
    TECHNICAL = "TECHNICAL"
    GENERAL = "GENERAL"


class LeadStatus(str, Enum):
    NEW = "NEW"
    QUALIFIED = "QUALIFIED"
    CONVERTED = "CONVERTED"
    DISQUALIFIED = "DISQUALIFIED"


class LeadSource(str, Enum):
    WEBSITE = "WEBSITE"
    REFERRAL = "REFERRAL"
    OUTBOUND = "OUTBOUND"
    EVENT = "EVENT"
    PARTNER = "PARTNER"
    OTHER = "OTHER"


class OpportunityStage(str, Enum):
    IDENTIFIED = "IDENTIFIED"
    QUALIFIED = "QUALIFIED"
    PROPOSAL = "PROPOSAL"
    NEGOTIATION = "NEGOTIATION"
    WON = "WON"
    LOST = "LOST"


class ContractStatus(str, Enum):
    DRAFT = "DRAFT"
    REVIEW = "REVIEW"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    RENEWED = "RENEWED"
    TERMINATED = "TERMINATED"
    CANCELLED = "CANCELLED"


class RenewalStatus(str, Enum):
    NONE = "NONE"
    UPCOMING = "UPCOMING"
    RENEWED = "RENEWED"
    NON_RENEWING = "NON_RENEWING"


class ContractVersionStatus(str, Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    SUPERSEDED = "SUPERSEDED"


class MilestoneStatus(str, Enum):
    PLANNED = "PLANNED"
    READY = "READY"
    LINKED = "LINKED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class CrmEntityType(str, Enum):
    CUSTOMER = "CUSTOMER"
    LEAD = "LEAD"
    OPPORTUNITY = "OPPORTUNITY"
    CONTRACT = "CONTRACT"


class CrmActivityType(str, Enum):
    NOTE = "NOTE"
    CALL = "CALL"
    EMAIL = "EMAIL"
    MEETING = "MEETING"
    TASK = "TASK"
    STATUS_CHANGE = "STATUS_CHANGE"
    APPROVAL = "APPROVAL"
    VERSION = "VERSION"
    INVOICE_LINK = "INVOICE_LINK"


class CrmCustomer(Base, TimestampMixin):
    """Extended CRM customer profile optionally linked to Finance `customers.id`."""

    __tablename__ = "crm_customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    finance_customer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    customer_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    trading_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    classification: Mapped[str] = mapped_column(
        String(32), nullable=False, default=CustomerClassification.SMB.value, index=True
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=CustomerLifecycle.PROSPECT.value, index=True
    )
    tax_identifier: Mapped[str | None] = mapped_column(String(64), nullable=True)
    external_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    billing_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(128), nullable=True)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false", index=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    contacts: Mapped[list[CrmContact]] = relationship(
        "CrmContact", back_populates="customer", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("business_id", "customer_code", name="uq_crm_customers_biz_code"),
        UniqueConstraint("business_id", "email", name="uq_crm_customers_biz_email"),
        Index("ix_crm_customers_biz_lifecycle", "business_id", "lifecycle_status"),
        Index("ix_crm_customers_org_biz", "organization_id", "business_id"),
    )


class CrmContact(Base, TimestampMixin):
    """Contact person belonging to a CRM customer."""

    __tablename__ = "crm_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("crm_customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(128), nullable=True)
    contact_role: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ContactRole.GENERAL.value
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    customer: Mapped[CrmCustomer] = relationship("CrmCustomer", back_populates="contacts")

    __table_args__ = (
        Index("ix_crm_contacts_cust_primary", "customer_id", "is_primary"),
    )


class CrmLead(Base, TimestampMixin):
    """Pre-qualification lead convertible into a CRM customer (and optional opportunity)."""

    __tablename__ = "crm_leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    contact_name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, default=LeadSource.WEBSITE.value, index=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=LeadStatus.NEW.value, index=True
    )
    disqualification_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    converted_customer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_customers.id", ondelete="SET NULL"), nullable=True
    )
    converted_opportunity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "lead_code", name="uq_crm_leads_biz_code"),
        CheckConstraint(
            "estimated_value IS NULL OR estimated_value >= 0",
            name="chk_crm_lead_est_val_non_neg",
        ),
        Index("ix_crm_leads_biz_status", "business_id", "status"),
    )


class CrmOpportunity(Base, TimestampMixin):
    """Sales pipeline opportunity (forecast only; never recognized revenue)."""

    __tablename__ = "crm_opportunities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    opportunity_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("crm_customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    primary_contact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_contacts.id", ondelete="SET NULL"), nullable=True
    )
    source_lead_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_leads.id", ondelete="SET NULL"), nullable=True
    )
    stage: Mapped[str] = mapped_column(
        String(24), nullable=False, default=OpportunityStage.IDENTIFIED.value, index=True
    )
    expected_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    probability_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("20.00")
    )
    expected_close_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    loss_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    next_action: Mapped[str | None] = mapped_column(String(255), nullable=True)
    next_action_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "opportunity_code", name="uq_crm_opp_biz_code"),
        CheckConstraint("expected_value >= 0", name="chk_crm_opp_value_non_neg"),
        CheckConstraint(
            "probability_pct >= 0 AND probability_pct <= 100",
            name="chk_crm_opp_prob_bounds",
        ),
        Index("ix_crm_opp_biz_stage_close", "business_id", "stage", "expected_close_date"),
    )


class CrmActivity(Base):
    """Append-only activity timeline item for Customers, Leads, Opportunities, and Contracts."""

    __tablename__ = "crm_activities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    activity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_crm_activities_biz_entity", "business_id", "entity_type", "entity_id"),
    )


class CrmContractType(Base, TimestampMixin):
    """Configurable contract category per business workspace."""

    __tablename__ = "crm_contract_types"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    default_notice_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    requires_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_crm_contract_types_biz_code"),
        CheckConstraint("default_notice_days >= 0", name="chk_crm_ctype_notice_non_neg"),
    )


class CrmContract(Base, TimestampMixin):
    """Contract register header with Maker/Checker approval & immutable version references."""

    __tablename__ = "crm_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    contract_type_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_contract_types.id", ondelete="SET NULL"), nullable=True
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("crm_customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    opportunity_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_opportunities.id", ondelete="SET NULL"), nullable=True
    )
    counterparty_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ContractStatus.DRAFT.value, index=True
    )
    contract_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    notice_period_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    auto_renew: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    renewal_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=RenewalStatus.NONE.value
    )
    payment_terms: Mapped[str] = mapped_column(String(32), nullable=False, default="NET_30")
    terms_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    obligations_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    assigned_approver_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    rejected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    terminated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    termination_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    renewed_from_contract_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_contracts.id", ondelete="SET NULL"), nullable=True
    )
    renewed_to_contract_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crm_contracts.id", ondelete="SET NULL"), nullable=True
    )

    versions: Mapped[list[CrmContractVersion]] = relationship(
        "CrmContractVersion",
        back_populates="contract",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CrmContractVersion.version_number",
    )
    documents: Mapped[list[CrmContractDocument]] = relationship(
        "CrmContractDocument",
        back_populates="contract",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CrmContractDocument.created_at.desc()",
    )
    milestones: Mapped[list[CrmContractMilestone]] = relationship(
        "CrmContractMilestone",
        back_populates="contract",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CrmContractMilestone.due_date",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "contract_number", name="uq_crm_contracts_biz_num"),
        CheckConstraint("contract_value >= 0", name="chk_crm_contract_val_non_neg"),
        CheckConstraint("end_date >= start_date", name="chk_crm_contract_dates"),
        CheckConstraint("notice_period_days >= 0", name="chk_crm_contract_notice_non_neg"),
        Index("ix_crm_contracts_biz_status_end", "business_id", "status", "end_date"),
    )


class CrmContractVersion(Base):
    """Immutable snapshot of a contract version (approved versions are never overwritten)."""

    __tablename__ = "crm_contract_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("crm_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ContractVersionStatus.DRAFT.value
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    contract_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_terms: Mapped[str] = mapped_column(String(32), nullable=False)
    terms_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    obligations_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    change_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    contract: Mapped[CrmContract] = relationship("CrmContract", back_populates="versions")

    __table_args__ = (
        UniqueConstraint("contract_id", "version_number", name="uq_crm_contract_ver_num"),
    )


class CrmContractDocument(Base):
    """Secure document attachment metadata stored inside tenant DATA_DIR."""

    __tablename__ = "crm_contract_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("crm_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    contract: Mapped[CrmContract] = relationship("CrmContract", back_populates="documents")

    __table_args__ = (
        CheckConstraint("size_bytes >= 0", name="chk_crm_doc_size_non_neg"),
    )


class CrmContractMilestone(Base, TimestampMixin):
    """Billing milestone linking a contract to an existing Finance invoice (no auto-posting)."""

    __tablename__ = "crm_contract_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("crm_contracts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    milestone_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AED")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=MilestoneStatus.PLANNED.value, index=True
    )
    linked_invoice_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("finance_invoices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    contract: Mapped[CrmContract] = relationship("CrmContract", back_populates="milestones")

    __table_args__ = (
        UniqueConstraint("contract_id", "milestone_code", name="uq_crm_milestone_code"),
        CheckConstraint("amount >= 0", name="chk_crm_milestone_amt_non_neg"),
    )


def build_activity_snapshot(obj: Any) -> dict[str, Any]:
    """Minimal helper returning a clean metadata dict for audit logs."""
    return {"id": getattr(obj, "id", None)}
