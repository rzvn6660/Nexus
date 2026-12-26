"""WP-47: Universal Approval Engine ORM models (9 tenant-scoped `apv_*` tables).

Design guarantees:
- Strictly tenant-scoped (`organization_id`, `business_id`).
- Workflow versions used by runtime instances remain immutable & inspectable.
- Approval decisions (`apv_decisions`) are strictly append-only (UPDATE/DELETE blocked).
- Runtime instances NEVER auto-post GL journals or execute external payments
  (`gl_posted=False`, `payment_executed=False`).
- Notification events (`apv_notification_events`) explicitly record
  `delivery_status='RECORDED_NOT_DISPATCHED'` when email/scheduler is disabled.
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
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class ApprovalDecisionImmutabilityError(PermissionError):
    """Raised when an UPDATE or DELETE is attempted on append-only apv_decisions."""


class WorkflowStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class WorkflowVersionStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"


class StageMode(str, Enum):
    SEQUENTIAL = "SEQUENTIAL"
    PARALLEL = "PARALLEL"


class ApprovalInstanceStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
    WITHDRAWN = "WITHDRAWN"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"


class ApprovalStageStatus(str, Enum):
    WAITING = "WAITING"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


class ApprovalAction(str, Enum):
    SUBMIT = "SUBMIT"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    RETURN = "RETURN"
    WITHDRAW = "WITHDRAW"
    REASSIGN = "REASSIGN"
    DELEGATE = "DELEGATE"
    ESCALATE = "ESCALATE"
    CANCEL = "CANCEL"
    EXPIRE = "EXPIRE"
    RESUBMIT = "RESUBMIT"
    INVALIDATE_STALE = "INVALIDATE_STALE"
    COMPLETE = "COMPLETE"


class SodPolicy(str, Enum):
    STRICT_DUAL_CONTROL = "STRICT_DUAL_CONTROL"
    CREATOR_NE_APPROVER = "CREATOR_NE_APPROVER"
    REQUESTER_NE_APPROVER = "REQUESTER_NE_APPROVER"
    PREPARER_NE_FINAL = "PREPARER_NE_FINAL"
    EDITOR_NE_APPROVER = "EDITOR_NE_APPROVER"


class PriorityLevel(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class ApprovalWorkflow(Base, TimestampMixin):
    __tablename__ = "apv_workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    module: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    transaction_type: Mapped[str] = mapped_column(String(64), nullable=False, default="DEFAULT")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=WorkflowStatus.DRAFT.value, index=True
    )
    active_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    versions: Mapped[list[ApprovalWorkflowVersion]] = relationship(
        "ApprovalWorkflowVersion",
        back_populates="workflow",
        cascade="all, delete-orphan",
        order_by="ApprovalWorkflowVersion.version_number.desc()",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_apv_wf_biz_code"),
        Index("ix_apv_wf_biz_mod_ent", "business_id", "module", "entity_type"),
    )


class ApprovalWorkflowVersion(Base, TimestampMixin):
    __tablename__ = "apv_workflow_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workflow_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=WorkflowVersionStatus.DRAFT.value, index=True
    )
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    min_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    max_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    department_scope: Mapped[str | None] = mapped_column(String(128), nullable=True)
    trigger_conditions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    sod_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SodPolicy.STRICT_DUAL_CONTROL.value
    )
    require_evidence: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    allow_self_approval_sole_prop: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    allow_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    allow_return_for_correction: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    allow_cancellation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    escalation_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    published_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    workflow: Mapped[ApprovalWorkflow] = relationship("ApprovalWorkflow", back_populates="versions")
    stages: Mapped[list[ApprovalWorkflowStage]] = relationship(
        "ApprovalWorkflowStage",
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="ApprovalWorkflowStage.stage_order",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint("workflow_id", "version_number", name="uq_apv_wf_ver_num"),
        CheckConstraint(
            "min_amount IS NULL OR max_amount IS NULL OR max_amount >= min_amount",
            name="chk_apv_ver_amount_range",
        ),
        CheckConstraint(
            "effective_from IS NULL OR effective_to IS NULL OR effective_to >= effective_from",
            name="chk_apv_ver_date_range",
        ),
        CheckConstraint(
            "escalation_hours IS NULL OR escalation_hours > 0",
            name="chk_apv_ver_esc_pos",
        ),
    )


class ApprovalWorkflowStage(Base, TimestampMixin):
    __tablename__ = "apv_workflow_stages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workflow_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_workflow_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default=StageMode.SEQUENTIAL.value)
    required_approvals: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approver_roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    approver_user_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    min_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    max_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    due_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    escalation_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    escalation_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    require_comment_on_reject: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    require_evidence: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    version: Mapped[ApprovalWorkflowVersion] = relationship("ApprovalWorkflowVersion", back_populates="stages")

    __table_args__ = (
        UniqueConstraint("workflow_version_id", "stage_order", name="uq_apv_stage_ver_order"),
        CheckConstraint("stage_order >= 1", name="chk_apv_stage_order_pos"),
        CheckConstraint("required_approvals >= 1", name="chk_apv_stage_req_pos"),
    )


class ApprovalInstance(Base, TimestampMixin):
    __tablename__ = "apv_instances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workflow_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_workflows.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    workflow_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_workflow_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    module: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    transaction_type: Mapped[str] = mapped_column(String(64), nullable=False, default="DEFAULT")
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    department: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default=PriorityLevel.NORMAL.value)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ApprovalInstanceStatus.PENDING.value, index=True
    )
    current_stage_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    transaction_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    submitted_by: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    requester_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    preparer_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_editor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bank_editor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_self_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Strict safety flags: WP-47 NEVER executes accounting postings or external payments
    gl_posted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    payment_executed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    stages: Mapped[list[ApprovalInstanceStage]] = relationship(
        "ApprovalInstanceStage",
        back_populates="instance",
        cascade="all, delete-orphan",
        order_by="ApprovalInstanceStage.stage_order",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint("transaction_version >= 1", name="chk_apv_inst_tx_ver_pos"),
        CheckConstraint("amount IS NULL OR amount >= 0", name="chk_apv_inst_amt_non_neg"),
        Index("ix_apv_inst_biz_status_due", "business_id", "status", "due_at"),
        Index("ix_apv_inst_biz_entity", "business_id", "entity_type", "entity_id"),
    )


class ApprovalInstanceStage(Base, TimestampMixin):
    __tablename__ = "apv_instance_stages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    instance_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default=StageMode.SEQUENTIAL.value)
    required_approvals: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ApprovalStageStatus.WAITING.value, index=True
    )
    eligible_roles_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    eligible_user_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    assigned_to_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    escalation_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    require_comment_on_reject: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    require_evidence: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    instance: Mapped[ApprovalInstance] = relationship("ApprovalInstance", back_populates="stages")

    __table_args__ = (
        UniqueConstraint("instance_id", "stage_order", name="uq_apv_inst_stage_order"),
        CheckConstraint("approved_count >= 0", name="chk_apv_inst_stage_cnt_non_neg"),
    )


class ApprovalDecision(Base):
    """Strictly append-only immutable approval decision & lifecycle log."""

    __tablename__ = "apv_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    instance_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False, index=True
    )
    instance_stage_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("apv_instance_stages.id", ondelete="SET NULL"), nullable=True
    )
    stage_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    workflow_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_workflow_versions.id", ondelete="RESTRICT"), nullable=False
    )
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    delegated_from_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    previous_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_state: Mapped[str] = mapped_column(String(32), nullable=False)
    transaction_version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    evidence_refs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key", name="uq_apv_decision_biz_idem"),
        Index("ix_apv_dec_inst_time", "instance_id", "decided_at"),
    )


@event.listens_for(ApprovalDecision, "before_update")
def _prevent_approval_decision_update(mapper: Any, connection: Any, target: Any) -> None:
    raise ApprovalDecisionImmutabilityError(
        "apv_decisions is strictly append-only. UPDATE operations are prohibited."
    )


@event.listens_for(ApprovalDecision, "before_delete")
def _prevent_approval_decision_delete(mapper: Any, connection: Any, target: Any) -> None:
    raise ApprovalDecisionImmutabilityError(
        "apv_decisions is strictly append-only. DELETE operations are prohibited."
    )


class ApprovalDelegation(Base, TimestampMixin):
    __tablename__ = "apv_delegations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    delegator_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    delegate_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    module: Mapped[str | None] = mapped_column(String(32), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    max_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        CheckConstraint("delegator_user_id <> delegate_user_id", name="chk_apv_del_no_self"),
        CheckConstraint("ends_at > starts_at", name="chk_apv_del_window"),
        CheckConstraint("max_amount IS NULL OR max_amount >= 0", name="chk_apv_del_amt_non_neg"),
        Index("ix_apv_del_biz_active", "business_id", "is_active", "delegate_user_id"),
    )


class ApprovalEvidenceRef(Base, TimestampMixin):
    __tablename__ = "apv_evidence_refs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    instance_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ref_type: Mapped[str] = mapped_column(String(32), nullable=False, default="DOCUMENT")
    ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    uri_or_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sha256_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    restricted_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)


class ApprovalNotificationEvent(Base):
    """Internal notification event log (explicitly NOT dispatched via email/scheduler)."""

    __tablename__ = "apv_notification_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    instance_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("apv_instances.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    recipient_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="INTERNAL_EVENT")
    delivery_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="RECORDED_NOT_DISPATCHED"
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
