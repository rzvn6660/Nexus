"""Pydantic v2 schemas for WP-41 Universal CRM & Contract Management."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.crm import (
    ContactRole,
    CrmActivityType,
    CrmEntityType,
    CustomerClassification,
    CustomerLifecycle,
    LeadSource,
    LeadStatus,
    MilestoneStatus,
    OpportunityStage,
)


def _norm_currency(val: str) -> str:
    clean = val.strip().upper()
    if len(clean) != 3 or not clean.isalpha():
        raise ValueError("Currency must be a 3-letter ISO code (e.g., AED, USD).")
    return clean


def _norm_email(val: str | None) -> str | None:
    if val is None:
        return None
    clean = val.strip().lower()
    if not clean:
        return None
    if "@" not in clean or "." not in clean.split("@")[-1]:
        raise ValueError("Invalid email address format.")
    return clean


# ----------------------------------------------------------------------
# Customers & Contacts
# ----------------------------------------------------------------------
class CrmContactCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)
    job_title: str | None = Field(default=None, max_length=128)
    contact_role: ContactRole = ContactRole.GENERAL
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    is_primary: bool = False
    notes: str | None = Field(default=None, max_length=500)

    _email = field_validator("email")(_norm_email)


class CrmContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_id: str
    full_name: str
    job_title: str | None = None
    contact_role: str
    email: str | None = None
    phone: str | None = None
    is_primary: bool
    is_active: bool
    notes: str | None = None
    created_at: datetime


class CrmCustomerCreate(BaseModel):
    customer_code: str = Field(..., min_length=1, max_length=64)
    legal_name: str = Field(..., min_length=1, max_length=255)
    trading_name: str | None = Field(default=None, max_length=255)
    classification: CustomerClassification = CustomerClassification.SMB
    lifecycle_status: CustomerLifecycle = CustomerLifecycle.PROSPECT
    tax_identifier: str | None = Field(default=None, max_length=64)
    external_reference: str | None = Field(default=None, max_length=128)
    billing_address: str | None = None
    service_address: str | None = None
    city: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    website: str | None = Field(default=None, max_length=255)
    owner_user_id: str | None = Field(default=None, max_length=64)
    finance_customer_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None

    _currency = field_validator("currency")(_norm_currency)
    _email = field_validator("email")(_norm_email)


class CrmCustomerUpdate(BaseModel):
    legal_name: str | None = Field(default=None, min_length=1, max_length=255)
    trading_name: str | None = Field(default=None, max_length=255)
    classification: CustomerClassification | None = None
    lifecycle_status: CustomerLifecycle | None = None
    tax_identifier: str | None = Field(default=None, max_length=64)
    external_reference: str | None = Field(default=None, max_length=128)
    billing_address: str | None = None
    service_address: str | None = None
    city: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    website: str | None = Field(default=None, max_length=255)
    owner_user_id: str | None = Field(default=None, max_length=64)
    tags: list[str] | None = None
    notes: str | None = None

    @field_validator("currency")
    @classmethod
    def _val_cur(cls, v: str | None) -> str | None:
        return _norm_currency(v) if v is not None else None

    _email = field_validator("email")(_norm_email)


class LinkFinanceCustomerIn(BaseModel):
    finance_customer_id: int = Field(..., gt=0)


class CrmCustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    business_id: str
    finance_customer_id: int | None = None
    customer_code: str
    legal_name: str
    trading_name: str | None = None
    classification: str
    lifecycle_status: str
    tax_identifier: str | None = None
    external_reference: str | None = None
    billing_address: str | None = None
    service_address: str | None = None
    city: str | None = None
    country: str | None = None
    currency: str
    email: str | None = None
    phone: str | None = None
    website: str | None = None
    owner_user_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None
    is_archived: bool
    archived_at: datetime | None = None
    contacts: list[CrmContactOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PaginatedCustomersOut(BaseModel):
    items: list[CrmCustomerOut]
    total: int
    page: int
    page_size: int


# ----------------------------------------------------------------------
# Leads & Opportunities
# ----------------------------------------------------------------------
class CrmLeadCreate(BaseModel):
    lead_code: str = Field(..., min_length=1, max_length=64)
    company_name: str = Field(..., min_length=1, max_length=255)
    contact_name: str = Field(..., min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    source: LeadSource = LeadSource.WEBSITE
    estimated_value: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    owner_user_id: str | None = Field(default=None, max_length=64)
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None

    _currency = field_validator("currency")(_norm_currency)
    _email = field_validator("email")(_norm_email)


class CrmLeadStatusIn(BaseModel):
    status: LeadStatus
    reason: str | None = Field(default=None, max_length=500)


class CrmLeadConvertIn(BaseModel):
    customer_code: str = Field(..., min_length=1, max_length=64)
    classification: CustomerClassification = CustomerClassification.SMB
    create_opportunity: bool = True
    opportunity_code: str | None = Field(default=None, max_length=64)
    opportunity_title: str | None = Field(default=None, max_length=255)
    expected_close_date: date | None = None
    probability_pct: Decimal = Field(default=Decimal("25.00"), ge=0, le=100)


class CrmLeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    lead_code: str
    company_name: str
    contact_name: str
    email: str | None = None
    phone: str | None = None
    source: str
    status: str
    disqualification_reason: str | None = None
    estimated_value: Decimal | None = None
    currency: str
    owner_user_id: str | None = None
    converted_customer_id: str | None = None
    converted_opportunity_id: str | None = None
    converted_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None
    created_at: datetime


class CrmOpportunityCreate(BaseModel):
    opportunity_code: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=255)
    customer_id: str
    primary_contact_id: str | None = None
    source_lead_id: str | None = None
    stage: OpportunityStage = OpportunityStage.IDENTIFIED
    expected_value: Decimal = Field(..., ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    probability_pct: Decimal = Field(default=Decimal("20.00"), ge=0, le=100)
    expected_close_date: date
    owner_user_id: str | None = Field(default=None, max_length=64)
    next_action: str | None = Field(default=None, max_length=255)
    next_action_date: date | None = None
    notes: str | None = None

    _currency = field_validator("currency")(_norm_currency)


class CrmOpportunityStageIn(BaseModel):
    stage: OpportunityStage
    probability_pct: Decimal | None = Field(default=None, ge=0, le=100)
    loss_reason: str | None = Field(default=None, max_length=500)
    next_action: str | None = Field(default=None, max_length=255)
    next_action_date: date | None = None


class CrmOpportunityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    opportunity_code: str
    title: str
    customer_id: str
    primary_contact_id: str | None = None
    source_lead_id: str | None = None
    stage: str
    expected_value: Decimal
    currency: str
    probability_pct: Decimal
    weighted_value: Decimal = Decimal("0.0000")
    expected_close_date: date
    owner_user_id: str | None = None
    loss_reason: str | None = None
    next_action: str | None = None
    next_action_date: date | None = None
    closed_at: datetime | None = None
    notes: str | None = None
    created_at: datetime


class CrmActivityCreate(BaseModel):
    entity_type: CrmEntityType
    entity_id: str
    activity_type: CrmActivityType = CrmActivityType.NOTE
    summary: str = Field(..., min_length=1, max_length=500)
    details: str | None = None
    due_date: date | None = None


class CrmActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_type: str
    entity_id: str
    activity_type: str
    summary: str
    details: str | None = None
    due_date: date | None = None
    is_completed: bool
    actor_id: str
    actor_role: str
    created_at: datetime


# ----------------------------------------------------------------------
# Contract Types, Contracts, Versions, Documents & Milestones
# ----------------------------------------------------------------------
class ContractTypeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    default_notice_days: int = Field(default=30, ge=0, le=365)
    requires_approval: bool = True


class ContractTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    description: str | None = None
    default_notice_days: int
    requires_approval: bool
    is_active: bool


class ContractCreate(BaseModel):
    contract_number: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=255)
    contract_type_id: str | None = None
    customer_id: str
    opportunity_id: str | None = None
    counterparty_name: str | None = Field(default=None, max_length=255)
    contract_value: Decimal = Field(..., ge=0)
    currency: str = Field(default="AED", min_length=3, max_length=3)
    start_date: date
    end_date: date
    notice_period_days: int = Field(default=30, ge=0, le=365)
    auto_renew: bool = False
    payment_terms: str = Field(default="NET_30", max_length=32)
    terms_summary: str | None = None
    obligations_summary: str | None = None
    owner_user_id: str | None = Field(default=None, max_length=64)
    assigned_approver_id: str | None = Field(default=None, max_length=64)

    _currency = field_validator("currency")(_norm_currency)

    @model_validator(mode="after")
    def check_dates(self) -> CrmContractDateMixin:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        return self


CrmContractDateMixin = Any


class ContractUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    contract_value: Decimal | None = Field(default=None, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    auto_renew: bool | None = None
    payment_terms: str | None = Field(default=None, max_length=32)
    terms_summary: str | None = None
    obligations_summary: str | None = None
    owner_user_id: str | None = Field(default=None, max_length=64)
    assigned_approver_id: str | None = Field(default=None, max_length=64)
    change_summary: str | None = Field(default=None, max_length=500)


class ContractApproveIn(BaseModel):
    emergency_override: bool = False
    emergency_reason: str | None = Field(default=None, max_length=500)


class ContractReasonIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class ContractRenewIn(BaseModel):
    new_contract_number: str = Field(..., min_length=1, max_length=64)
    new_start_date: date
    new_end_date: date
    new_contract_value: Decimal | None = Field(default=None, ge=0)
    change_summary: str | None = Field(default=None, max_length=500)


class ContractVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    version_number: int
    status: str
    title: str
    contract_value: Decimal
    currency: str
    start_date: date
    end_date: date
    payment_terms: str
    terms_summary: str | None = None
    obligations_summary: str | None = None
    change_summary: str | None = None
    created_by: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    created_at: datetime


class ContractDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    version_number: int | None = None
    original_filename: str
    content_type: str
    size_bytes: int
    sha256_hash: str
    uploaded_by: str
    created_at: datetime


class MilestoneCreate(BaseModel):
    milestone_code: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=255)
    due_date: date
    amount: Decimal = Field(..., ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("currency")
    @classmethod
    def _val_cur(cls, v: str | None) -> str | None:
        return _norm_currency(v) if v is not None else None


class LinkInvoiceIn(BaseModel):
    invoice_id: str = Field(..., min_length=1, max_length=36)


class MilestoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    contract_id: str
    milestone_code: str
    title: str
    due_date: date
    amount: Decimal
    currency: str
    status: str
    linked_invoice_id: str | None = None
    linked_invoice_number: str | None = None
    linked_invoice_status: str | None = None
    notes: str | None = None
    created_at: datetime


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    contract_number: str
    title: str
    contract_type_id: str | None = None
    customer_id: str
    opportunity_id: str | None = None
    counterparty_name: str
    status: str
    contract_value: Decimal
    currency: str
    start_date: date
    end_date: date
    notice_period_days: int
    auto_renew: bool
    renewal_status: str
    payment_terms: str
    terms_summary: str | None = None
    obligations_summary: str | None = None
    owner_user_id: str | None = None
    assigned_approver_id: str | None = None
    current_version_number: int
    approved_version_number: int | None = None
    created_by: str | None = None
    submitted_by: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    activated_by: str | None = None
    activated_at: datetime | None = None
    is_self_approved: bool = False
    rejection_reason: str | None = None
    cancellation_reason: str | None = None
    termination_reason: str | None = None
    renewed_from_contract_id: str | None = None
    renewed_to_contract_id: str | None = None
    created_at: datetime
    updated_at: datetime


class ContractDetailOut(ContractOut):
    versions: list[ContractVersionOut] = Field(default_factory=list)
    documents: list[ContractDocumentOut] = Field(default_factory=list)
    milestones: list[MilestoneOut] = Field(default_factory=list)


class MilestoneStatusIn(BaseModel):
    status: MilestoneStatus
    notes: str | None = Field(default=None, max_length=500)


# ----------------------------------------------------------------------
# BI Summary
# ----------------------------------------------------------------------
class CrmPipelineCurrencyOut(BaseModel):
    currency: str
    open_count: int
    unweighted_pipeline_value: Decimal
    weighted_forecast_value: Decimal
    won_count: int
    won_value: Decimal
    lost_count: int
    lost_value: Decimal


class CrmContractCurrencyOut(BaseModel):
    currency: str
    active_count: int
    active_contract_value: Decimal
    approved_count: int
    approved_contract_value: Decimal
    expired_count: int
    expiring_90d_count: int
    milestone_total: Decimal
    linked_invoice_total: Decimal


class CrmBiSummaryOut(BaseModel):
    business_id: str
    as_of_date: date
    customers_by_lifecycle: dict[str, int]
    leads_by_source: dict[str, int]
    leads_by_status: dict[str, int]
    lead_conversion_rate_pct: Decimal
    pipeline_by_stage: dict[str, int]
    pipeline_by_currency: list[CrmPipelineCurrencyOut]
    contracts_by_status: dict[str, int]
    contracts_by_currency: list[CrmContractCurrencyOut]
    renewals_due_90d: int
    upcoming_notice_deadlines: int
    pending_contract_approvals: int
    linked_milestones_count: int
    total_milestones_count: int
    revenue_distinction_note: str = (
        "Forecasts (weighted pipeline) and contract values are NOT recognized revenue. "
        "Recognized revenue comes exclusively from posted General Ledger revenue accounts."
    )
