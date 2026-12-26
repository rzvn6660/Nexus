"""Pydantic schemas for WP-47 Universal Approval Engine API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class WorkflowStageIn(BaseModel):
    stage_order: int = Field(..., ge=1, le=20)
    stage_key: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    mode: str = Field(default="SEQUENTIAL")
    required_approvals: int = Field(default=1, ge=1, le=20)
    approver_roles: list[str] = Field(default_factory=list)
    approver_user_ids: list[str] = Field(default_factory=list)
    min_amount: Decimal | None = Field(default=None, ge=0)
    max_amount: Decimal | None = Field(default=None, ge=0)
    due_hours: int | None = Field(default=None, ge=1)
    escalation_role: str | None = Field(default=None, max_length=32)
    escalation_user_id: str | None = Field(default=None, max_length=64)
    require_comment_on_reject: bool = True
    require_evidence: bool = False


class WorkflowVersionIn(BaseModel):
    effective_from: date | None = None
    effective_to: date | None = None
    min_amount: Decimal | None = Field(default=None, ge=0)
    max_amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)
    department_scope: str | None = Field(default=None, max_length=128)
    trigger_conditions_json: dict[str, Any] = Field(default_factory=dict)
    sod_policy: str = Field(default="STRICT_DUAL_CONTROL")
    require_evidence: bool = False
    allow_self_approval_sole_prop: bool = False
    allow_withdrawal: bool = True
    allow_return_for_correction: bool = True
    allow_cancellation: bool = True
    escalation_hours: int | None = Field(default=None, ge=1)
    stages: list[WorkflowStageIn] = Field(default_factory=list)


class WorkflowCreateIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    description: str | None = None
    module: str = Field(..., min_length=2, max_length=32)
    entity_type: str = Field(..., min_length=2, max_length=64)
    transaction_type: str = Field(default="DEFAULT", max_length=64)
    version: WorkflowVersionIn
    publish_immediately: bool = False


class WorkflowToggleIn(BaseModel):
    status: str = Field(..., description="ACTIVE or INACTIVE")


class WorkflowPreviewIn(BaseModel):
    module: str
    entity_type: str
    transaction_type: str = "DEFAULT"
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    department: str | None = None
    as_of_date: date | None = None


class SubmitInstanceIn(BaseModel):
    module: str | None = None
    entity_type: str
    transaction_type: str = "DEFAULT"
    entity_id: str
    entity_ref: str | None = None
    title: str | None = None
    department: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    priority: str = "NORMAL"
    workflow_id: str | None = None
    requester_id: str | None = None
    preparer_id: str | None = None
    last_editor_id: str | None = None
    bank_editor_id: str | None = None
    snapshot_json: dict[str, Any] = Field(default_factory=dict)
    use_source_record: bool = False
    comment: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=128)


class ApprovalActionIn(BaseModel):
    comment: str | None = Field(default=None, max_length=500)
    expected_transaction_version: int | None = Field(default=None, ge=1)
    expected_snapshot_hash: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=128)
    evidence_refs: list[str] = Field(default_factory=list)


class ReassignIn(BaseModel):
    stage_order: int = Field(..., ge=1)
    assign_to_user_id: str = Field(..., min_length=1, max_length=64)
    comment: str | None = Field(default=None, max_length=500)


class ResubmitIn(BaseModel):
    snapshot_json: dict[str, Any] | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    title: str | None = None
    comment: str | None = Field(default=None, max_length=500)


class MaterialChangeIn(BaseModel):
    snapshot_json: dict[str, Any]
    amount: Decimal | None = Field(default=None, ge=0)
    comment: str = Field(..., min_length=3, max_length=500)


class EvidenceRefIn(BaseModel):
    ref_type: str = Field(default="DOCUMENT", max_length=32)
    ref_id: str | None = Field(default=None, max_length=128)
    title: str = Field(..., min_length=1, max_length=200)
    uri_or_path: str | None = Field(default=None, max_length=500)
    sha256_hash: str | None = Field(default=None, max_length=64)
    restricted_role: str | None = Field(default=None, max_length=32)


class DelegationCreateIn(BaseModel):
    delegator_user_id: str | None = None
    delegate_user_id: str = Field(..., min_length=1, max_length=64)
    module: str | None = Field(default=None, max_length=32)
    entity_type: str | None = Field(default=None, max_length=64)
    max_amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)
    starts_at: datetime
    ends_at: datetime
    reason: str | None = Field(default=None, max_length=300)
