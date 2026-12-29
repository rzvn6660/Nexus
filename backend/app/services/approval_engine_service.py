"""WP-47: Universal Approval Engine Service.

Provides one reusable, tenant-scoped, concurrency-safe approval foundation for
all NEXUS modules, integrating directly with `MakerCheckerService` and the
append-only RFC 8785 hash-chained `finance_audit_events` ledger.

Guarantees:
- Never executes GL journal postings or external payments.
- Enforces Segregation of Duties (creator, requester, preparer, last editor,
  supplier bank-detail editor) and sole-proprietor disclosure rules.
- Locks instances/stages on PostgreSQL with `SELECT ... FOR UPDATE`.
- Invalidates stale approvals on material transaction changes via canonical
  SHA-256 `snapshot_hash` and `transaction_version`.
- Prevents circular delegations via DFS cycle detection.
- Records honest internal notification events (`RECORDED_NOT_DISPATCHED`).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import String, and_, asc, cast, desc, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.canonical_json import canonical_sha256
from app.models.approvals import (
    ApprovalAction,
    ApprovalDecision,
    ApprovalDelegation,
    ApprovalEvidenceRef,
    ApprovalInstance,
    ApprovalInstanceStage,
    ApprovalInstanceStatus,
    ApprovalNotificationEvent,
    ApprovalStageStatus,
    ApprovalWorkflow,
    ApprovalWorkflowStage,
    ApprovalWorkflowVersion,
    PriorityLevel,
    SodPolicy,
    StageMode,
    WorkflowStatus,
    WorkflowVersionStatus,
)
from app.models.tenant import OrganizationMembership
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    MakerCheckerViolationError,
    record_financial_audit_event,
)

VALID_ROLES = frozenset({"owner", "admin", "maker", "checker", "member", "viewer"})
VALID_MODES = frozenset({StageMode.SEQUENTIAL.value, StageMode.PARALLEL.value})
VALID_SOD = frozenset(p.value for p in SodPolicy)
VALID_PRIORITIES = frozenset(p.value for p in PriorityLevel)
TERMINAL_STATUSES = frozenset({
    "APPROVED", "REJECTED", "WITHDRAWN", "CANCELLED", "EXPIRED", "SUPERSEDED"
})
ALLOWED_INBOX_SORTS = frozenset({"created_at", "due_at", "amount", "priority"})
PAYMENT_SENSITIVE_ENTITIES = frozenset({
    "PAYMENT_AUTHORIZATION", "VENDOR_BILL", "SUPPLIER_PAYMENT", "PAYROLL_RUN"
})
Q2 = Decimal("0.01")


class ApprovalError(ValueError):
    """Invalid approval configuration, filter, or state transition."""


class ApprovalConflictError(RuntimeError):
    """Concurrent update, duplicate action, stale version, or idempotency replay."""


class ApprovalNotFoundError(LookupError):
    """Workflow, instance, delegation, or evidence record not found."""


class ApprovalForbiddenError(PermissionError):
    """Unauthorized actor, missing role, SoD violation, or restricted evidence."""


def _now() -> datetime:
    return datetime.now(UTC)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _lock_instance(db: Session, business_id: str, instance_id: str) -> ApprovalInstance:
    stmt = select(ApprovalInstance).where(
        and_(ApprovalInstance.id == instance_id, ApprovalInstance.business_id == business_id)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    inst = db.execute(stmt).scalar_one_or_none()
    if inst is None:
        raise ApprovalNotFoundError(f"Approval instance '{instance_id}' not found.")
    return inst


def _lock_stage(db: Session, instance_id: str, stage_order: int) -> ApprovalInstanceStage:
    stmt = select(ApprovalInstanceStage).where(
        and_(
            ApprovalInstanceStage.instance_id == instance_id,
            ApprovalInstanceStage.stage_order == stage_order,
        )
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    st = db.execute(stmt).scalar_one_or_none()
    if st is None:
        raise ApprovalError(f"Approval stage {stage_order} not found on instance '{instance_id}'.")
    return st


def _emit_notification(
    db: Session,
    *,
    inst: ApprovalInstance,
    event_type: str,
    recipient_user_id: str | None = None,
    recipient_role: str | None = None,
    payload: dict[str, Any] | None = None,
) -> ApprovalNotificationEvent:
    from app.services.notification_service import NotificationService

    ev = ApprovalNotificationEvent(
        organization_id=inst.organization_id,
        business_id=inst.business_id,
        instance_id=inst.id,
        event_type=event_type,
        recipient_user_id=recipient_user_id,
        recipient_role=recipient_role,
        channel="INTERNAL_EVENT",
        delivery_status="RECORDED_NOT_DISPATCHED",
        payload_json=payload or {"entity_ref": inst.entity_ref, "status": inst.status},
        created_at=_now(),
    )
    db.add(ev)
    db.flush()

    # WP-50B: Also enqueue durable IN_APP outbox notification (dedup-safe, zero email/scheduler dispatch).
    if recipient_user_id or recipient_role:
        target_tag = f"u:{recipient_user_id}" if recipient_user_id else f"r:{recipient_role.lower()}"
        dedup = f"apv:{inst.id}:v{inst.transaction_version}:s{inst.current_stage_order}:{event_type}:{target_tag}"
        NotificationService.enqueue(
            db,
            organization_id=inst.organization_id,
            business_id=inst.business_id,
            dedup_key=dedup,
            event_type=f"APPROVAL_{event_type}",
            subject=f"[{event_type}] {inst.title}",
            body_text=(
                f"Approval {inst.entity_ref} ({inst.module}/{inst.entity_type}) "
                f"is {inst.status} at stage {inst.current_stage_order}."
            ),
            channel="IN_APP",
            recipient_user_id=recipient_user_id,
            recipient_role=recipient_role,
            payload_json={
                "instance_id": inst.id,
                "entity_ref": inst.entity_ref,
                "status": inst.status,
                "transaction_version": inst.transaction_version,
            },
            priority=inst.priority,
            source_entity_type=inst.entity_type,
            source_entity_id=inst.entity_id,
            deliver_in_app_immediately=True,
        )
    return ev


def _record_decision(
    db: Session,
    *,
    inst: ApprovalInstance,
    stage: ApprovalInstanceStage | None,
    actor_id: str,
    actor_role: str,
    action: str,
    prev_state: str | None,
    new_state: str,
    reason: str | None = None,
    delegated_from_user_id: str | None = None,
    evidence_refs: list[str] | None = None,
    idempotency_key: str | None = None,
) -> ApprovalDecision:
    clean_idem = idempotency_key.strip() if idempotency_key else None
    if clean_idem:
        dup = db.execute(
            select(ApprovalDecision.id).where(
                and_(
                    ApprovalDecision.business_id == inst.business_id,
                    ApprovalDecision.idempotency_key == clean_idem,
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise ApprovalConflictError(
                f"Duplicate/replayed approval action rejected (idempotency_key='{clean_idem}')."
            )
    dec = ApprovalDecision(
        organization_id=inst.organization_id,
        business_id=inst.business_id,
        instance_id=inst.id,
        instance_stage_id=stage.id if stage else None,
        stage_order=stage.stage_order if stage else inst.current_stage_order,
        workflow_version_id=inst.workflow_version_id,
        actor_id=actor_id,
        actor_role=actor_role.lower(),
        delegated_from_user_id=delegated_from_user_id,
        action=action,
        previous_state=prev_state,
        new_state=new_state,
        transaction_version=inst.transaction_version,
        snapshot_hash=inst.snapshot_hash,
        reason=(reason or "").strip()[:500] or None,
        evidence_refs_json=evidence_refs or [],
        idempotency_key=clean_idem,
        decided_at=_now(),
    )
    db.add(dec)
    try:
        db.flush()
    except IntegrityError as exc:
        raise ApprovalConflictError("Duplicate/replayed approval action rejected.") from exc
    return dec


def _validate_version_payload(
    version_data: dict[str, Any],
    *,
    require_stages: bool = True,
    db: Session | None = None,
    organization_id: str | None = None,
) -> None:
    sod = str(version_data.get("sod_policy", SodPolicy.STRICT_DUAL_CONTROL.value)).upper()
    if sod not in VALID_SOD:
        raise ApprovalError(f"Invalid sod_policy '{sod}'.")
    min_a = version_data.get("min_amount")
    max_a = version_data.get("max_amount")
    if min_a is not None and max_a is not None and Decimal(str(max_a)) < Decimal(str(min_a)):
        raise ApprovalError("max_amount must be greater than or equal to min_amount.")
    ef = version_data.get("effective_from")
    et = version_data.get("effective_to")
    if ef is not None and et is not None and et < ef:
        raise ApprovalError("effective_to must be on or after effective_from.")
    stages = version_data.get("stages") or []
    if require_stages and not stages:
        raise ApprovalError("Workflow version must define at least one approval stage.")
    seen_orders: set[int] = set()
    seen_keys: set[str] = set()
    for st in stages:
        ord_n = int(st["stage_order"])
        if ord_n in seen_orders:
            raise ApprovalError(f"Duplicate stage_order {ord_n}.")
        seen_orders.add(ord_n)
        s_key = str(st.get("stage_key") or "").strip().upper()
        if not s_key:
            raise ApprovalError(f"Stage {ord_n} must define a non-empty stage_key.")
        if s_key in seen_keys:
            raise ApprovalError(f"Duplicate stage_key '{s_key}' is not allowed.")
        seen_keys.add(s_key)
        esc_role = (st.get("escalation_role") or "").strip().lower()
        if esc_role and esc_role not in VALID_ROLES:
            raise ApprovalError(f"Invalid escalation_role '{esc_role}' on stage {ord_n}.")
        mode = str(st.get("mode", StageMode.SEQUENTIAL.value)).upper()
        if mode not in VALID_MODES:
            raise ApprovalError(f"Invalid stage mode '{mode}'.")
        roles = [r.strip().lower() for r in (st.get("approver_roles") or []) if r and r.strip()]
        users = [u.strip() for u in (st.get("approver_user_ids") or []) if u and u.strip()]
        if not roles and not users:
            raise ApprovalError(
                f"Stage {ord_n} ('{st.get('name')}') must have at least one approver role or user."
            )
        for r in roles:
            if r not in VALID_ROLES:
                raise ApprovalError(f"Invalid approver role '{r}' on stage {ord_n}.")
        if db is not None and organization_id:
            esc_uid = (st.get("escalation_user_id") or "").strip()
            ids_to_check = sorted({*users, *([esc_uid] if esc_uid else [])})
            if ids_to_check:
                from app.models.tenant import OrganizationMembership, UserIdentity

                valid_ids = set(
                    db.execute(
                        select(OrganizationMembership.user_id)
                        .join(UserIdentity, UserIdentity.id == OrganizationMembership.user_id)
                        .where(
                            and_(
                                OrganizationMembership.organization_id == organization_id,
                                OrganizationMembership.user_id.in_(ids_to_check),
                                OrganizationMembership.role.in_(
                                    ("owner", "admin", "member", "viewer", "compliance_officer")
                                ),
                                UserIdentity.is_active.is_(True),
                            )
                        )
                    ).scalars().all()
                )
                invalid = [uid for uid in ids_to_check if uid not in valid_ids]
                if invalid:
                    raise ApprovalError(
                        f"Stage {ord_n} contains approver or escalation user ID(s) that are "
                        f"inactive, unknown, or not members of this organization: "
                        f"{', '.join(invalid)}."
                    )
        if int(st.get("required_approvals", 1)) < 1:
            raise ApprovalError(f"required_approvals must be >= 1 on stage {ord_n}.")
        s_min = st.get("min_amount")
        s_max = st.get("max_amount")
        if s_min is not None and s_max is not None and Decimal(str(s_max)) < Decimal(str(s_min)):
            raise ApprovalError(f"Stage {ord_n} max_amount must be >= min_amount.")
    if stages:
        expected = list(range(1, len(stages) + 1))
        if sorted(seen_orders) != expected:
            raise ApprovalError(f"Stage orders must be contiguous starting at 1: expected {expected}.")


def _build_snapshot_hash(
    *,
    entity_type: str,
    entity_id: str,
    amount: Decimal | None,
    currency: str | None,
    snapshot_json: dict[str, Any],
    transaction_version: int,
) -> str:
    canonical = {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "amount": str(amount) if amount is not None else None,
        "currency": currency,
        "transaction_version": transaction_version,
        "payload": snapshot_json,
    }
    return canonical_sha256(canonical)


class ApprovalEngineService:
    """Universal multi-tenant approval workflow configuration & execution engine."""

    # ------------------------------------------------------------------
    # Workflow Configuration & Versioning
    # ------------------------------------------------------------------
    @classmethod
    def create_workflow(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        code: str,
        name: str,
        description: str | None,
        module: str,
        entity_type: str,
        transaction_type: str,
        version_data: dict[str, Any],
        publish_immediately: bool = False,
    ) -> ApprovalWorkflow:
        _validate_version_payload(
            version_data, require_stages=True, db=db, organization_id=organization_id
        )
        norm_code = code.strip().upper()
        existing = db.execute(
            select(ApprovalWorkflow.id).where(
                and_(ApprovalWorkflow.business_id == business_id, ApprovalWorkflow.code == norm_code)
            )
        ).scalar_one_or_none()
        if existing:
            raise ApprovalConflictError(f"Workflow with code '{norm_code}' already exists.")

        wf = ApprovalWorkflow(
            organization_id=organization_id,
            business_id=business_id,
            code=norm_code,
            name=name.strip(),
            description=description,
            module=module.strip().upper(),
            entity_type=entity_type.strip().upper(),
            transaction_type=(transaction_type or "DEFAULT").strip().upper(),
            status=WorkflowStatus.DRAFT.value,
            created_by=actor_id,
        )
        db.add(wf)
        db.flush()

        ver = cls._create_version_row(
            db, wf=wf, version_number=1, actor_id=actor_id, version_data=version_data
        )
        if publish_immediately:
            cls._publish_version_internal(db, wf=wf, ver=ver, actor_id=actor_id, actor_role=actor_role)

        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="APPROVAL_WF_CREATE",
            target_entity="ApprovalWorkflow",
            target_id=wf.id,
            change_summary={
                "code": wf.code,
                "module": wf.module,
                "entity_type": wf.entity_type,
                "status": wf.status,
                "version_number": ver.version_number,
                "stages": len(ver.stages),
            },
        )
        return wf

    @classmethod
    def _create_version_row(
        cls,
        db: Session,
        *,
        wf: ApprovalWorkflow,
        version_number: int,
        actor_id: str,
        version_data: dict[str, Any],
    ) -> ApprovalWorkflowVersion:
        ver = ApprovalWorkflowVersion(
            organization_id=wf.organization_id,
            business_id=wf.business_id,
            workflow_id=wf.id,
            version_number=version_number,
            status=WorkflowVersionStatus.DRAFT.value,
            effective_from=version_data.get("effective_from"),
            effective_to=version_data.get("effective_to"),
            min_amount=version_data.get("min_amount"),
            max_amount=version_data.get("max_amount"),
            currency=(version_data.get("currency") or "").strip().upper() or None,
            department_scope=(version_data.get("department_scope") or "").strip() or None,
            trigger_conditions_json=version_data.get("trigger_conditions_json") or {},
            sod_policy=str(version_data.get("sod_policy", SodPolicy.STRICT_DUAL_CONTROL.value)).upper(),
            require_evidence=bool(version_data.get("require_evidence", False)),
            allow_self_approval_sole_prop=bool(version_data.get("allow_self_approval_sole_prop", False)),
            allow_withdrawal=bool(version_data.get("allow_withdrawal", True)),
            allow_return_for_correction=bool(version_data.get("allow_return_for_correction", True)),
            allow_cancellation=bool(version_data.get("allow_cancellation", True)),
            escalation_hours=version_data.get("escalation_hours"),
            created_by=actor_id,
        )
        db.add(ver)
        db.flush()

        for st in sorted(version_data.get("stages") or [], key=lambda s: int(s["stage_order"])):
            db.add(
                ApprovalWorkflowStage(
                    workflow_version_id=ver.id,
                    stage_order=int(st["stage_order"]),
                    stage_key=str(st["stage_key"]).strip().upper(),
                    name=str(st["name"]).strip(),
                    mode=str(st.get("mode", StageMode.SEQUENTIAL.value)).upper(),
                    required_approvals=int(st.get("required_approvals", 1)),
                    approver_roles_json=sorted({r.strip().lower() for r in (st.get("approver_roles") or []) if r and r.strip()}),
                    approver_user_ids_json=sorted({u.strip() for u in (st.get("approver_user_ids") or []) if u and u.strip()}),
                    min_amount=st.get("min_amount"),
                    max_amount=st.get("max_amount"),
                    due_hours=st.get("due_hours"),
                    escalation_role=(st.get("escalation_role") or "").strip().lower() or None,
                    escalation_user_id=(st.get("escalation_user_id") or "").strip() or None,
                    require_comment_on_reject=bool(st.get("require_comment_on_reject", True)),
                    require_evidence=bool(st.get("require_evidence", False)),
                )
            )
        db.flush()
        db.refresh(ver)
        return ver

    @classmethod
    def add_workflow_version(
        cls,
        db: Session,
        *,
        business_id: str,
        workflow_id: str,
        actor_id: str,
        actor_role: str,
        version_data: dict[str, Any],
        provided_fields: set[str] | None = None,
    ) -> ApprovalWorkflowVersion:
        wf = db.execute(
            select(ApprovalWorkflow).where(
                and_(ApprovalWorkflow.id == workflow_id, ApprovalWorkflow.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not wf:
            raise ApprovalNotFoundError(f"Workflow '{workflow_id}' not found.")

        effective_data = dict(version_data)
        latest_ver = db.execute(
            select(ApprovalWorkflowVersion)
            .where(ApprovalWorkflowVersion.workflow_id == wf.id)
            .order_by(desc(ApprovalWorkflowVersion.version_number))
            .limit(1)
        ).scalar_one_or_none()
        if provided_fields is not None and latest_ver is not None:
            inheritable_fields = (
                "effective_from",
                "effective_to",
                "min_amount",
                "max_amount",
                "currency",
                "department_scope",
                "trigger_conditions_json",
                "sod_policy",
                "require_evidence",
                "allow_self_approval_sole_prop",
                "allow_withdrawal",
                "allow_return_for_correction",
                "allow_cancellation",
                "escalation_hours",
            )
            for field in inheritable_fields:
                if field not in provided_fields:
                    val = getattr(latest_ver, field)
                    if field == "trigger_conditions_json":
                        effective_data[field] = dict(val) if val else {}
                    else:
                        effective_data[field] = val

        _validate_version_payload(
            effective_data, require_stages=True, db=db, organization_id=wf.organization_id
        )
        max_ver = latest_ver.version_number if latest_ver is not None else 0
        ver = cls._create_version_row(
            db, wf=wf, version_number=max_ver + 1, actor_id=actor_id, version_data=effective_data
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="APPROVAL_WF_VERSION",
            target_entity="ApprovalWorkflowVersion",
            target_id=ver.id,
            change_summary={"workflow_id": wf.id, "version_number": ver.version_number, "stages": len(ver.stages)},
        )
        return ver

    @classmethod
    def _publish_version_internal(
        cls,
        db: Session,
        *,
        wf: ApprovalWorkflow,
        ver: ApprovalWorkflowVersion,
        actor_id: str,
        actor_role: str,
    ) -> None:
        if not ver.stages:
            raise ApprovalError("Cannot activate workflow version without at least one approval stage.")
        for st in ver.stages:
            if not st.approver_roles_json and not st.approver_user_ids_json:
                raise ApprovalError(f"Cannot activate: stage {st.stage_order} has no valid approvers.")
        # Retire previously active version — NEVER mutate or delete versions!
        if wf.active_version_id and wf.active_version_id != ver.id:
            prev = db.get(ApprovalWorkflowVersion, wf.active_version_id)
            if prev and prev.status == WorkflowVersionStatus.ACTIVE.value:
                prev.status = WorkflowVersionStatus.RETIRED.value
        ver.status = WorkflowVersionStatus.ACTIVE.value
        ver.published_by = actor_id
        ver.published_at = _now()
        wf.active_version_id = ver.id
        wf.status = WorkflowStatus.ACTIVE.value
        db.flush()

    @classmethod
    def publish_version(
        cls,
        db: Session,
        *,
        business_id: str,
        workflow_id: str,
        version_id: str,
        actor_id: str,
        actor_role: str,
    ) -> ApprovalWorkflowVersion:
        wf = db.execute(
            select(ApprovalWorkflow).where(
                and_(ApprovalWorkflow.id == workflow_id, ApprovalWorkflow.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not wf:
            raise ApprovalNotFoundError(f"Workflow '{workflow_id}' not found.")
        ver = db.execute(
            select(ApprovalWorkflowVersion).where(
                and_(ApprovalWorkflowVersion.id == version_id, ApprovalWorkflowVersion.workflow_id == wf.id)
            )
        ).scalar_one_or_none()
        if not ver:
            raise ApprovalNotFoundError(f"Workflow version '{version_id}' not found.")
        cls._publish_version_internal(db, wf=wf, ver=ver, actor_id=actor_id, actor_role=actor_role)
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="APPROVAL_WF_PUBLISH",
            target_entity="ApprovalWorkflowVersion",
            target_id=ver.id,
            change_summary={"workflow_id": wf.id, "version_number": ver.version_number},
        )
        return ver

    @classmethod
    def toggle_workflow(
        cls,
        db: Session,
        *,
        business_id: str,
        workflow_id: str,
        status: str,
        actor_id: str,
        actor_role: str,
    ) -> ApprovalWorkflow:
        norm = status.strip().upper()
        if norm not in (WorkflowStatus.ACTIVE.value, WorkflowStatus.INACTIVE.value):
            raise ApprovalError("Status must be ACTIVE or INACTIVE.")
        wf = db.execute(
            select(ApprovalWorkflow).where(
                and_(ApprovalWorkflow.id == workflow_id, ApprovalWorkflow.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not wf:
            raise ApprovalNotFoundError(f"Workflow '{workflow_id}' not found.")
        if norm == WorkflowStatus.ACTIVE.value:
            if not wf.active_version_id:
                raise ApprovalError("Cannot activate workflow with no published version.")
            ver = db.get(ApprovalWorkflowVersion, wf.active_version_id)
            if not ver or not ver.stages or any(
                not s.approver_roles_json and not s.approver_user_ids_json for s in ver.stages
            ):
                raise ApprovalError("Cannot activate workflow without valid approvers on every stage.")
        prev_st = wf.status
        wf.status = norm
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="APPROVAL_WF_STATUS",
            target_entity="ApprovalWorkflow",
            target_id=wf.id,
            change_summary={"previous_status": prev_st, "new_status": norm},
        )
        return wf

    @classmethod
    def resolve_matching_workflow(
        cls,
        db: Session,
        *,
        business_id: str,
        module: str,
        entity_type: str,
        transaction_type: str = "DEFAULT",
        amount: Decimal | None = None,
        currency: str | None = None,
        department: str | None = None,
        as_of_date: date | None = None,
    ) -> tuple[ApprovalWorkflow, ApprovalWorkflowVersion] | None:
        mod_u = module.strip().upper()
        ent_u = entity_type.strip().upper()
        tx_u = (transaction_type or "DEFAULT").strip().upper()
        ref_d = as_of_date or _now().date()
        cur_u = currency.strip().upper() if currency else None
        dept_l = department.strip().lower() if department else None

        wfs = list(
            db.execute(
                select(ApprovalWorkflow).where(
                    and_(
                        ApprovalWorkflow.business_id == business_id,
                        ApprovalWorkflow.status == WorkflowStatus.ACTIVE.value,
                        ApprovalWorkflow.module == mod_u,
                        ApprovalWorkflow.entity_type == ent_u,
                    )
                )
            ).scalars().all()
        )
        candidates: list[tuple[int, ApprovalWorkflow, ApprovalWorkflowVersion]] = []
        for wf in wfs:
            if wf.transaction_type not in ("DEFAULT", tx_u):
                continue
            if not wf.active_version_id:
                continue
            ver = db.get(ApprovalWorkflowVersion, wf.active_version_id)
            if not ver or ver.status != WorkflowVersionStatus.ACTIVE.value:
                continue
            if ver.effective_from and ref_d < ver.effective_from:
                continue
            if ver.effective_to and ref_d > ver.effective_to:
                continue
            if ver.currency and cur_u and ver.currency != cur_u:
                continue
            if ver.department_scope and dept_l != ver.department_scope.lower():
                continue
            if amount is not None:
                if ver.min_amount is not None and amount < ver.min_amount:
                    continue
                if ver.max_amount is not None and amount > ver.max_amount:
                    continue
            elif ver.min_amount is not None and ver.min_amount > 0:
                continue
            score = 0
            if wf.transaction_type == tx_u and tx_u != "DEFAULT":
                score += 4
            if ver.department_scope:
                score += 2
            if ver.currency:
                score += 1
            if ver.min_amount is not None or ver.max_amount is not None:
                score += 1
            candidates.append((score, wf, ver))
        if not candidates:
            return None
        candidates.sort(key=lambda t: (t[0], t[2].version_number), reverse=True)
        _, wf, ver = candidates[0]
        return wf, ver

    # ------------------------------------------------------------------
    # Delegation & DFS Cycle Guard
    # ------------------------------------------------------------------
    @classmethod
    def create_delegation(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        delegator_user_id: str | None,
        delegate_user_id: str,
        module: str | None,
        entity_type: str | None,
        max_amount: Decimal | None,
        currency: str | None,
        starts_at: datetime,
        ends_at: datetime,
        reason: str | None,
    ) -> ApprovalDelegation:
        eff_delegator = (delegator_user_id or actor_id).strip()
        eff_delegate = delegate_user_id.strip()
        if eff_delegator != actor_id and actor_role.lower() not in ("owner", "admin"):
            raise ApprovalForbiddenError("Only owner or admin may configure delegation for another user.")
        if eff_delegator == eff_delegate:
            raise ApprovalError("Self-delegation is prohibited.")
        s_utc = _as_utc(starts_at)
        e_utc = _as_utc(ends_at)
        if not s_utc or not e_utc or e_utc <= s_utc:
            raise ApprovalError("Delegation ends_at must be strictly after starts_at.")

        # DFS cycle check across active delegations in this business
        active = list(
            db.execute(
                select(ApprovalDelegation).where(
                    and_(
                        ApprovalDelegation.business_id == business_id,
                        ApprovalDelegation.is_active.is_(True),
                    )
                )
            ).scalars().all()
        )
        graph: dict[str, set[str]] = {}
        for d in active:
            graph.setdefault(d.delegator_user_id, set()).add(d.delegate_user_id)
        graph.setdefault(eff_delegator, set()).add(eff_delegate)

        visited: set[str] = set()
        stack = [eff_delegate]
        while stack:
            cur = stack.pop()
            if cur == eff_delegator:
                raise ApprovalError(
                    f"Circular delegation blocked: '{eff_delegator}' -> '{eff_delegate}' creates a cycle."
                )
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(graph.get(cur, set()))

        rec = ApprovalDelegation(
            organization_id=organization_id,
            business_id=business_id,
            delegator_user_id=eff_delegator,
            delegate_user_id=eff_delegate,
            module=module.strip().upper() if module else None,
            entity_type=entity_type.strip().upper() if entity_type else None,
            max_amount=max_amount,
            currency=currency.strip().upper() if currency else None,
            starts_at=s_utc,
            ends_at=e_utc,
            reason=(reason or "").strip()[:300] or None,
            is_active=True,
            created_by=actor_id,
        )
        db.add(rec)
        db.flush()
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="APPROVAL_DELEGATION",
            target_entity="ApprovalDelegation",
            target_id=rec.id,
            change_summary={
                "delegator_user_id": eff_delegator,
                "delegate_user_id": eff_delegate,
                "module": rec.module,
                "entity_type": rec.entity_type,
                "max_amount": str(rec.max_amount) if rec.max_amount is not None else None,
            },
            rationale=rec.reason,
        )
        return rec

    @classmethod
    def revoke_delegation(
        cls,
        db: Session,
        *,
        business_id: str,
        delegation_id: str,
        actor_id: str,
        actor_role: str,
    ) -> ApprovalDelegation:
        rec = db.execute(
            select(ApprovalDelegation).where(
                and_(ApprovalDelegation.id == delegation_id, ApprovalDelegation.business_id == business_id)
            )
        ).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"Delegation '{delegation_id}' not found.")
        if rec.delegator_user_id != actor_id and actor_role.lower() not in ("owner", "admin"):
            raise ApprovalForbiddenError("Not authorized to revoke this delegation.")
        rec.is_active = False
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="APPROVAL_DEL_REVOKE",
            target_entity="ApprovalDelegation",
            target_id=rec.id,
            change_summary={"delegator_user_id": rec.delegator_user_id, "delegate_user_id": rec.delegate_user_id},
        )
        return rec

    @classmethod
    def _find_effective_authority(
        cls,
        db: Session,
        *,
        inst: ApprovalInstance,
        stage: ApprovalInstanceStage,
        actor_id: str,
        actor_role: str,
    ) -> str | None:
        """Return delegated_from_user_id if authorized via delegation, '' if direct, else None."""
        norm_role = actor_role.lower()
        roles = [r.lower() for r in (stage.eligible_roles_json or [])]
        users = list(stage.eligible_user_ids_json or [])
        if stage.assigned_to_user_id and stage.assigned_to_user_id == actor_id:
            return ""
        if actor_id in users or norm_role in roles:
            return ""

        now = _now()
        dels = list(
            db.execute(
                select(ApprovalDelegation).where(
                    and_(
                        ApprovalDelegation.business_id == inst.business_id,
                        ApprovalDelegation.delegate_user_id == actor_id,
                        ApprovalDelegation.is_active.is_(True),
                    )
                )
            ).scalars().all()
        )
        for d in dels:
            s_at, e_at = _as_utc(d.starts_at), _as_utc(d.ends_at)
            if (s_at and now < s_at) or (e_at and now > e_at):
                continue
            if d.module and d.module != inst.module:
                continue
            if d.entity_type and d.entity_type != inst.entity_type:
                continue
            if d.max_amount is not None and inst.amount is not None and inst.amount > d.max_amount:
                continue
            if d.currency and inst.currency and d.currency != inst.currency:
                continue
            # Confirm delegator itself is eligible for this stage (by user list, assignment, or org role)
            if d.delegator_user_id in users or stage.assigned_to_user_id == d.delegator_user_id:
                return d.delegator_user_id
            delegator_role = db.execute(
                select(OrganizationMembership.role).where(
                    and_(
                        OrganizationMembership.organization_id == inst.organization_id,
                        OrganizationMembership.user_id == d.delegator_user_id,
                    )
                )
            ).scalar_one_or_none()
            if delegator_role and delegator_role.lower() in roles:
                return d.delegator_user_id
        return None

    # ------------------------------------------------------------------
    # Runtime Approval Execution
    # ------------------------------------------------------------------
    @classmethod
    def submit_for_approval(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        actor_id: str,
        actor_role: str,
        module: str,
        entity_type: str,
        transaction_type: str,
        entity_id: str,
        entity_ref: str,
        title: str,
        department: str | None = None,
        amount: Decimal | None = None,
        currency: str | None = None,
        priority: str = "NORMAL",
        workflow_id: str | None = None,
        requester_id: str | None = None,
        preparer_id: str | None = None,
        last_editor_id: str | None = None,
        bank_editor_id: str | None = None,
        snapshot_json: dict[str, Any] | None = None,
        comment: str | None = None,
        idempotency_key: str | None = None,
    ) -> ApprovalInstance:
        mod_u = module.strip().upper()
        ent_u = entity_type.strip().upper()
        tx_u = (transaction_type or "DEFAULT").strip().upper()
        prio_u = (priority or "NORMAL").strip().upper()
        if prio_u not in VALID_PRIORITIES:
            raise ApprovalError(f"Invalid priority '{prio_u}'.")
        cur_u = currency.strip().upper() if currency else None

        existing = db.execute(
            select(ApprovalInstance.id).where(
                and_(
                    ApprovalInstance.business_id == business_id,
                    ApprovalInstance.entity_type == ent_u,
                    ApprovalInstance.entity_id == entity_id,
                    ApprovalInstance.status == ApprovalInstanceStatus.PENDING.value,
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise ApprovalConflictError(
                f"Active PENDING approval instance already exists for {ent_u}:{entity_id}."
            )

        if workflow_id:
            wf = db.execute(
                select(ApprovalWorkflow).where(
                    and_(
                        ApprovalWorkflow.id == workflow_id,
                        ApprovalWorkflow.business_id == business_id,
                        ApprovalWorkflow.status == WorkflowStatus.ACTIVE.value,
                    )
                )
            ).scalar_one_or_none()
            if not wf or not wf.active_version_id:
                raise ApprovalNotFoundError(f"Active workflow '{workflow_id}' not found.")
            ver = db.get(ApprovalWorkflowVersion, wf.active_version_id)
            if not ver:
                raise ApprovalError("Active workflow version missing.")
        else:
            match = cls.resolve_matching_workflow(
                db,
                business_id=business_id,
                module=mod_u,
                entity_type=ent_u,
                transaction_type=tx_u,
                amount=amount,
                currency=cur_u,
                department=department,
            )
            if not match:
                raise ApprovalError(
                    f"No active approval workflow matches {mod_u}/{ent_u}/{tx_u} (amount={amount}, currency={cur_u})."
                )
            wf, ver = match

        snap = snapshot_json or {}
        snap_hash = _build_snapshot_hash(
            entity_type=ent_u, entity_id=entity_id, amount=amount,
            currency=cur_u, snapshot_json=snap, transaction_version=1,
        )
        now = _now()
        applicable_stages = [
            s for s in sorted(ver.stages, key=lambda x: x.stage_order)
            if (s.min_amount is None or amount is None or amount >= s.min_amount)
            and (s.max_amount is None or amount is None or amount <= s.max_amount)
        ]
        if not applicable_stages:
            applicable_stages = sorted(ver.stages, key=lambda x: x.stage_order)

        first_due_hours = applicable_stages[0].due_hours or ver.escalation_hours
        inst = ApprovalInstance(
            organization_id=organization_id,
            business_id=business_id,
            workflow_id=wf.id,
            workflow_version_id=ver.id,
            module=mod_u,
            entity_type=ent_u,
            transaction_type=tx_u,
            entity_id=entity_id,
            entity_ref=entity_ref.strip()[:128],
            title=title.strip()[:240],
            department=department.strip() if department else None,
            amount=amount,
            currency=cur_u,
            priority=prio_u,
            status=ApprovalInstanceStatus.PENDING.value,
            current_stage_order=1,
            transaction_version=1,
            snapshot_hash=snap_hash,
            snapshot_json=snap,
            submitted_by=actor_id,
            requester_id=requester_id or actor_id,
            preparer_id=preparer_id,
            last_editor_id=last_editor_id,
            bank_editor_id=bank_editor_id,
            due_at=(now + timedelta(hours=first_due_hours)) if first_due_hours else None,
            gl_posted=False,
            payment_executed=False,
        )
        db.add(inst)
        db.flush()

        first_stage: ApprovalInstanceStage | None = None
        for idx, s in enumerate(applicable_stages, start=1):
            st_status = ApprovalStageStatus.PENDING.value if idx == 1 else ApprovalStageStatus.WAITING.value
            due = (now + timedelta(hours=s.due_hours or ver.escalation_hours)) if (idx == 1 and (s.due_hours or ver.escalation_hours)) else None
            st_row = ApprovalInstanceStage(
                instance_id=inst.id,
                stage_order=idx,
                stage_key=s.stage_key,
                name=s.name,
                mode=s.mode,
                required_approvals=s.required_approvals,
                approved_count=0,
                status=st_status,
                eligible_roles_json=list(s.approver_roles_json),
                eligible_user_ids_json=list(s.approver_user_ids_json),
                due_at=due,
                escalation_role=s.escalation_role,
                escalation_user_id=s.escalation_user_id,
                require_comment_on_reject=s.require_comment_on_reject,
                require_evidence=s.require_evidence or ver.require_evidence,
            )
            db.add(st_row)
            if idx == 1:
                first_stage = st_row
        db.flush()

        _record_decision(
            db, inst=inst, stage=first_stage, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.SUBMIT.value, prev_state=None, new_state="PENDING",
            reason=comment, idempotency_key=idempotency_key,
        )
        if first_stage:
            for r in first_stage.eligible_roles_json:
                _emit_notification(db, inst=inst, event_type="PENDING", recipient_role=r)
            for u in first_stage.eligible_user_ids_json:
                _emit_notification(db, inst=inst, event_type="PENDING", recipient_user_id=u)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_SUBMIT", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"entity_type": ent_u, "entity_id": entity_id, "workflow_code": wf.code, "version": ver.version_number, "snapshot_hash": snap_hash[:12]},
        )
        db.refresh(inst)
        return inst

    @classmethod
    def _enforce_sod(
        cls,
        db: Session,
        *,
        inst: ApprovalInstance,
        ver: ApprovalWorkflowVersion,
        is_final_stage: bool,
        actor_id: str,
        actor_role: str,
    ) -> bool:
        """Enforce Segregation of Duties reusing MakerCheckerService rules. Returns is_self_approved."""
        # Always block supplier bank-detail editor from approving payment-sensitive records
        if inst.entity_type in PAYMENT_SENSITIVE_ENTITIES and inst.bank_editor_id and actor_id == inst.bank_editor_id:
            raise ApprovalForbiddenError(
                "SoD Violation: Supplier bank-detail editor cannot approve related payment."
            )

        policy = ver.sod_policy
        disallowed_ids: list[tuple[str, str]] = []
        if policy in (SodPolicy.STRICT_DUAL_CONTROL.value, SodPolicy.CREATOR_NE_APPROVER.value):
            disallowed_ids.append(("creator/submitter", inst.submitted_by))
        if policy in (SodPolicy.STRICT_DUAL_CONTROL.value, SodPolicy.REQUESTER_NE_APPROVER.value) and inst.requester_id:
            disallowed_ids.append(("requester", inst.requester_id))
        if policy in (SodPolicy.STRICT_DUAL_CONTROL.value, SodPolicy.PREPARER_NE_FINAL.value) and is_final_stage and inst.preparer_id:
            disallowed_ids.append(("preparer", inst.preparer_id))
        if policy in (SodPolicy.STRICT_DUAL_CONTROL.value, SodPolicy.EDITOR_NE_APPROVER.value) and inst.last_editor_id:
            disallowed_ids.append(("last editor", inst.last_editor_id))

        for label, uid in disallowed_ids:
            if uid == actor_id:
                if (
                    ver.allow_self_approval_sole_prop
                    and MakerCheckerService.count_active_admins(db, inst.business_id) == 1
                ):
                    try:
                        MakerCheckerService.assert_can_approve(
                            db,
                            business_id=inst.business_id,
                            actor_id=actor_id,
                            actor_role=actor_role,
                            record_created_by=uid,
                            record_description=inst.entity_ref,
                            target_entity="ApprovalInstance",
                            target_id=inst.id,
                        )
                    except MakerCheckerViolationError as exc:
                        raise ApprovalForbiddenError(str(exc)) from exc
                    return True
                raise ApprovalForbiddenError(
                    f"SoD Violation ({policy}): {label} '{actor_id}' cannot approve '{inst.entity_ref}'."
                )
        return False

    @classmethod
    def _verify_expected_version(
        cls,
        inst: ApprovalInstance,
        expected_version: int | None,
        expected_hash: str | None,
    ) -> None:
        if expected_version is not None and expected_version != inst.transaction_version:
            raise ApprovalConflictError(
                f"Stale transaction version: expected v{expected_version}, current is v{inst.transaction_version}."
            )
        if expected_hash is not None and expected_hash.strip() != inst.snapshot_hash:
            raise ApprovalConflictError(
                "Stale transaction snapshot hash: record changed since last review."
            )

    @classmethod
    def approve_instance(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
        expected_transaction_version: int | None = None,
        expected_snapshot_hash: str | None = None,
        idempotency_key: str | None = None,
        evidence_refs: list[str] | None = None,
        skip_source_sync: bool = False,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if idempotency_key and idempotency_key.strip():
            clean_k = idempotency_key.strip()
            if (
                db.execute(
                    select(ApprovalDecision.id).where(
                        and_(
                            ApprovalDecision.business_id == business_id,
                            ApprovalDecision.idempotency_key == clean_k,
                        )
                    )
                ).scalar_one_or_none()
                is not None
            ):
                raise ApprovalConflictError(
                    f"Duplicate/replayed approval action rejected (idempotency_key='{clean_k}')."
                )
        if inst.status != ApprovalInstanceStatus.PENDING.value:
            raise ApprovalConflictError(f"Cannot approve instance in '{inst.status}' state.")
        cls._verify_expected_version(inst, expected_transaction_version, expected_snapshot_hash)

        stage = _lock_stage(db, inst.id, inst.current_stage_order)
        if stage.status != ApprovalStageStatus.PENDING.value:
            raise ApprovalConflictError(f"Stage {stage.stage_order} is '{stage.status}', not PENDING.")

        ver = db.get(ApprovalWorkflowVersion, inst.workflow_version_id)
        if not ver:
            raise ApprovalError("Workflow version snapshot not found.")

        authority = cls._find_effective_authority(db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role)
        if authority is None:
            raise ApprovalForbiddenError(
                f"Actor '{actor_id}' (role '{actor_role}') is not authorized for stage {stage.stage_order}."
            )
        delegated_from = authority or None

        is_final = inst.current_stage_order == max(s.stage_order for s in inst.stages)
        self_approved = cls._enforce_sod(
            db, inst=inst, ver=ver, is_final_stage=is_final, actor_id=actor_id, actor_role=actor_role
        )

        # Duplicate vote guard for same actor/version/stage
        dup_vote = db.execute(
            select(ApprovalDecision.id).where(
                and_(
                    ApprovalDecision.instance_id == inst.id,
                    ApprovalDecision.instance_stage_id == stage.id,
                    ApprovalDecision.transaction_version == inst.transaction_version,
                    ApprovalDecision.action == ApprovalAction.APPROVE.value,
                    or_(
                        ApprovalDecision.actor_id == actor_id,
                        ApprovalDecision.actor_id == delegated_from if delegated_from else False,
                    ),
                )
            )
        ).scalar_one_or_none()
        if dup_vote is not None:
            raise ApprovalConflictError(
                f"Duplicate approval blocked: '{actor_id}' already approved stage {stage.stage_order} (v{inst.transaction_version})."
            )

        # Required supporting evidence guard
        if stage.require_evidence or ver.require_evidence:
            ev_cnt = int(
                db.execute(
                    select(func.count(ApprovalEvidenceRef.id)).where(
                        ApprovalEvidenceRef.instance_id == inst.id
                    )
                ).scalar_one()
            )
            if ev_cnt == 0 and not (evidence_refs or []):
                raise ApprovalError("Supporting evidence is required before approving this stage.")

        prev_state = inst.status
        stage.approved_count += 1
        if self_approved:
            inst.is_self_approved = True

        stage_done = stage.approved_count >= stage.required_approvals
        now = _now()
        if stage_done:
            stage.status = ApprovalStageStatus.APPROVED.value
            stage.completed_at = now
            if is_final:
                inst.status = ApprovalInstanceStatus.APPROVED.value
                inst.completed_at = now
                new_state = "APPROVED"
            else:
                next_order = inst.current_stage_order + 1
                next_stage = _lock_stage(db, inst.id, next_order)
                next_stage.status = ApprovalStageStatus.PENDING.value
                due_h = ver.escalation_hours
                next_stage.due_at = (now + timedelta(hours=due_h)) if due_h else None
                inst.current_stage_order = next_order
                inst.due_at = next_stage.due_at
                new_state = f"PENDING_STAGE_{next_order}"
                for r in next_stage.eligible_roles_json:
                    _emit_notification(db, inst=inst, event_type="PENDING", recipient_role=r)
                for u in next_stage.eligible_user_ids_json:
                    _emit_notification(db, inst=inst, event_type="PENDING", recipient_user_id=u)
        else:
            new_state = f"STAGE_{stage.stage_order}_PARTIAL_{stage.approved_count}_OF_{stage.required_approvals}"

        _record_decision(
            db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.APPROVE.value, prev_state=prev_state, new_state=new_state,
            reason=comment, delegated_from_user_id=delegated_from,
            evidence_refs=evidence_refs, idempotency_key=idempotency_key,
        )
        if inst.status == ApprovalInstanceStatus.APPROVED.value:
            _record_decision(
                db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role,
                action=ApprovalAction.COMPLETE.value, prev_state=prev_state, new_state="APPROVED",
                reason="All required stages approved. Zero GL/payment side effects.",
            )
            _emit_notification(db, inst=inst, event_type="COMPLETED", recipient_user_id=inst.submitted_by)

        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_APPROVE", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={
                "stage": stage.stage_order, "approved_count": stage.approved_count,
                "required": stage.required_approvals, "new_state": new_state,
                "delegated_from": delegated_from, "is_self_approved": inst.is_self_approved,
                "transaction_version": inst.transaction_version,
            },
            rationale=comment,
        )
        db.flush()
        if not skip_source_sync and inst.status == ApprovalInstanceStatus.APPROVED.value:
            from app.services.approval_module_bridge import apply_universal_decision_to_source_record

            apply_universal_decision_to_source_record(
                db, inst=inst, final_action="approve",
                actor_id=actor_id, actor_role=actor_role, reason=comment,
            )
            db.flush()
        db.refresh(inst)
        return inst

    @classmethod
    def reject_instance(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
        expected_transaction_version: int | None = None,
        idempotency_key: str | None = None,
        skip_source_sync: bool = False,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if idempotency_key and idempotency_key.strip():
            clean_k = idempotency_key.strip()
            if (
                db.execute(
                    select(ApprovalDecision.id).where(
                        and_(
                            ApprovalDecision.business_id == business_id,
                            ApprovalDecision.idempotency_key == clean_k,
                        )
                    )
                ).scalar_one_or_none()
                is not None
            ):
                raise ApprovalConflictError(
                    f"Duplicate/replayed approval action rejected (idempotency_key='{clean_k}')."
                )
        if inst.status != ApprovalInstanceStatus.PENDING.value:
            raise ApprovalConflictError(f"Cannot reject instance in '{inst.status}' state.")
        cls._verify_expected_version(inst, expected_transaction_version, None)
        stage = _lock_stage(db, inst.id, inst.current_stage_order)
        authority = cls._find_effective_authority(db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role)
        if authority is None:
            raise ApprovalForbiddenError("Not authorized to reject this stage.")
        if stage.require_comment_on_reject and not (comment or "").strip():
            raise ApprovalError("A reason/comment is required to reject this request.")

        prev = inst.status
        now = _now()
        stage.status = ApprovalStageStatus.REJECTED.value
        stage.completed_at = now
        inst.status = ApprovalInstanceStatus.REJECTED.value
        inst.completed_at = now
        _record_decision(
            db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.REJECT.value, prev_state=prev, new_state="REJECTED",
            reason=comment, delegated_from_user_id=authority or None, idempotency_key=idempotency_key,
        )
        _emit_notification(db, inst=inst, event_type="REJECTED", recipient_user_id=inst.submitted_by)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_REJECT", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"stage": stage.stage_order, "entity_ref": inst.entity_ref},
            rationale=comment,
        )
        db.flush()
        if not skip_source_sync:
            from app.services.approval_module_bridge import apply_universal_decision_to_source_record

            apply_universal_decision_to_source_record(
                db, inst=inst, final_action="reject",
                actor_id=actor_id, actor_role=actor_role, reason=comment,
            )
            db.flush()
        db.refresh(inst)
        return inst

    @classmethod
    def return_for_correction(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
        idempotency_key: str | None = None,
        skip_source_sync: bool = False,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if idempotency_key and idempotency_key.strip():
            clean_k = idempotency_key.strip()
            if (
                db.execute(
                    select(ApprovalDecision.id).where(
                        and_(
                            ApprovalDecision.business_id == business_id,
                            ApprovalDecision.idempotency_key == clean_k,
                        )
                    )
                ).scalar_one_or_none()
                is not None
            ):
                raise ApprovalConflictError(
                    f"Duplicate/replayed approval action rejected (idempotency_key='{clean_k}')."
                )
        if inst.status != ApprovalInstanceStatus.PENDING.value:
            raise ApprovalConflictError(f"Cannot return instance in '{inst.status}' state.")
        ver = db.get(ApprovalWorkflowVersion, inst.workflow_version_id)
        if ver and not ver.allow_return_for_correction:
            raise ApprovalError("This workflow policy does not allow return-for-correction.")
        stage = _lock_stage(db, inst.id, inst.current_stage_order)
        authority = cls._find_effective_authority(db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role)
        if authority is None:
            raise ApprovalForbiddenError("Not authorized to return this stage.")
        if not (comment or "").strip():
            raise ApprovalError("A reason/comment is required when returning for correction.")

        prev = inst.status
        stage.status = ApprovalStageStatus.RETURNED.value
        inst.status = ApprovalInstanceStatus.RETURNED.value
        _record_decision(
            db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.RETURN.value, prev_state=prev, new_state="RETURNED",
            reason=comment, delegated_from_user_id=authority or None, idempotency_key=idempotency_key,
        )
        _emit_notification(db, inst=inst, event_type="RETURNED", recipient_user_id=inst.submitted_by)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_RETURN", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"stage": stage.stage_order, "entity_ref": inst.entity_ref},
            rationale=comment,
        )
        db.flush()
        if not skip_source_sync:
            from app.services.approval_module_bridge import apply_universal_decision_to_source_record

            apply_universal_decision_to_source_record(
                db, inst=inst, final_action="return",
                actor_id=actor_id, actor_role=actor_role, reason=comment,
            )
            db.flush()
        db.refresh(inst)
        return inst

    @classmethod
    def resubmit_instance(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        snapshot_json: dict[str, Any] | None = None,
        amount: Decimal | None = None,
        title: str | None = None,
        comment: str | None = None,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if inst.status != ApprovalInstanceStatus.RETURNED.value:
            raise ApprovalConflictError(f"Only RETURNED instances may be resubmitted (current: '{inst.status}').")
        if actor_id != inst.submitted_by and actor_role.lower() not in ("owner", "admin"):
            raise ApprovalForbiddenError("Only submitter, owner, or admin may resubmit.")
        prev = inst.status
        inst.transaction_version += 1
        if snapshot_json is not None:
            inst.snapshot_json = snapshot_json
        if amount is not None:
            inst.amount = amount
        if title:
            inst.title = title.strip()[:240]
        inst.last_editor_id = actor_id
        inst.snapshot_hash = _build_snapshot_hash(
            entity_type=inst.entity_type, entity_id=inst.entity_id,
            amount=inst.amount, currency=inst.currency,
            snapshot_json=inst.snapshot_json, transaction_version=inst.transaction_version,
        )
        inst.status = ApprovalInstanceStatus.PENDING.value
        inst.current_stage_order = 1
        for s in inst.stages:
            s.approved_count = 0
            s.completed_at = None
            s.status = ApprovalStageStatus.PENDING.value if s.stage_order == 1 else ApprovalStageStatus.WAITING.value
        first = _lock_stage(db, inst.id, 1)
        _record_decision(
            db, inst=inst, stage=first, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.RESUBMIT.value, prev_state=prev, new_state="PENDING",
            reason=comment,
        )
        for r in first.eligible_roles_json:
            _emit_notification(db, inst=inst, event_type="PENDING", recipient_role=r)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_RESUBMIT", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"transaction_version": inst.transaction_version, "snapshot_hash": inst.snapshot_hash[:12]},
            rationale=comment,
        )
        db.flush()
        db.refresh(inst)
        return inst

    @classmethod
    def record_material_change(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        snapshot_json: dict[str, Any],
        amount: Decimal | None,
        comment: str,
    ) -> ApprovalInstance:
        """Invalidate existing approvals when material transaction data changes."""
        inst = _lock_instance(db, business_id, instance_id)
        if inst.status not in (ApprovalInstanceStatus.PENDING.value, ApprovalInstanceStatus.APPROVED.value):
            raise ApprovalConflictError(f"Cannot invalidate instance in '{inst.status}' state.")
        prev = inst.status
        inst.transaction_version += 1
        inst.snapshot_json = snapshot_json
        if amount is not None:
            inst.amount = amount
        inst.last_editor_id = actor_id
        inst.snapshot_hash = _build_snapshot_hash(
            entity_type=inst.entity_type, entity_id=inst.entity_id,
            amount=inst.amount, currency=inst.currency,
            snapshot_json=inst.snapshot_json, transaction_version=inst.transaction_version,
        )
        inst.status = ApprovalInstanceStatus.RETURNED.value
        inst.completed_at = None
        inst.is_self_approved = False
        for s in inst.stages:
            s.approved_count = 0
            s.completed_at = None
            s.status = ApprovalStageStatus.RETURNED.value if s.stage_order == 1 else ApprovalStageStatus.WAITING.value
        first = _lock_stage(db, inst.id, 1)
        _record_decision(
            db, inst=inst, stage=first, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.INVALIDATE_STALE.value, prev_state=prev, new_state="RETURNED",
            reason=comment,
        )
        _emit_notification(db, inst=inst, event_type="RETURNED", recipient_user_id=inst.submitted_by)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_INVALIDATE", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={
                "previous_state": prev, "new_version": inst.transaction_version,
                "snapshot_hash": inst.snapshot_hash[:12],
            },
            rationale=comment,
        )
        db.flush()
        db.refresh(inst)
        return inst

    @classmethod
    def withdraw_instance(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
        skip_source_sync: bool = False,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if inst.status != ApprovalInstanceStatus.PENDING.value:
            raise ApprovalConflictError(f"Cannot withdraw instance in '{inst.status}' state.")
        ver = db.get(ApprovalWorkflowVersion, inst.workflow_version_id)
        if ver and not ver.allow_withdrawal:
            raise ApprovalError("Withdrawal is disabled by workflow policy.")
        if actor_id != inst.submitted_by and actor_role.lower() not in ("owner", "admin"):
            raise ApprovalForbiddenError("Only the submitter may withdraw this request.")
        prev = inst.status
        inst.status = ApprovalInstanceStatus.WITHDRAWN.value
        inst.completed_at = _now()
        for s in inst.stages:
            if s.status in (ApprovalStageStatus.PENDING.value, ApprovalStageStatus.WAITING.value):
                s.status = ApprovalStageStatus.CANCELLED.value
        _record_decision(
            db, inst=inst, stage=None, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.WITHDRAW.value, prev_state=prev, new_state="WITHDRAWN", reason=comment,
        )
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_WITHDRAW", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"entity_ref": inst.entity_ref}, rationale=comment,
        )
        if not skip_source_sync:
            from app.services.approval_module_bridge import apply_universal_decision_to_source_record

            apply_universal_decision_to_source_record(
                db,
                inst=inst,
                final_action="return",
                actor_id=actor_id,
                actor_role=actor_role,
                reason=comment or f"Withdrawn via universal approval {inst.entity_ref}; returned to editable state.",
            )
        db.flush()
        db.refresh(inst)
        return inst

    @classmethod
    def cancel_instance(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
        skip_source_sync: bool = False,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if inst.status in TERMINAL_STATUSES:
            raise ApprovalConflictError(f"Cannot cancel instance already in '{inst.status}' state.")
        ver = db.get(ApprovalWorkflowVersion, inst.workflow_version_id)
        if ver and not ver.allow_cancellation:
            raise ApprovalError("Cancellation is disabled by workflow policy.")
        if actor_role.lower() not in ("owner", "admin") and actor_id != inst.submitted_by:
            raise ApprovalForbiddenError("Not authorized to cancel this workflow.")
        prev = inst.status
        inst.status = ApprovalInstanceStatus.CANCELLED.value
        inst.cancelled_by = actor_id
        inst.cancellation_reason = (comment or "").strip()[:500] or None
        inst.completed_at = _now()
        for s in inst.stages:
            if s.status in (ApprovalStageStatus.PENDING.value, ApprovalStageStatus.WAITING.value):
                s.status = ApprovalStageStatus.CANCELLED.value
        _record_decision(
            db, inst=inst, stage=None, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.CANCEL.value, prev_state=prev, new_state="CANCELLED", reason=comment,
        )
        _emit_notification(db, inst=inst, event_type="CANCELLED", recipient_user_id=inst.submitted_by)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_CANCEL", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"entity_ref": inst.entity_ref}, rationale=comment,
        )
        db.flush()
        if not skip_source_sync:
            from app.services.approval_module_bridge import apply_universal_decision_to_source_record

            apply_universal_decision_to_source_record(
                db, inst=inst, final_action="cancel",
                actor_id=actor_id, actor_role=actor_role, reason=comment,
            )
            db.flush()
        return inst

    @classmethod
    def reassign_stage(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        stage_order: int,
        assign_to_user_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if inst.status != ApprovalInstanceStatus.PENDING.value:
            raise ApprovalConflictError("Can only reassign stages on PENDING instances.")
        stage = _lock_stage(db, inst.id, stage_order)
        if stage.status not in (ApprovalStageStatus.PENDING.value, ApprovalStageStatus.WAITING.value):
            raise ApprovalConflictError(f"Stage {stage_order} is '{stage.status}'.")
        prev_assignee = stage.assigned_to_user_id
        stage.assigned_to_user_id = assign_to_user_id.strip()
        _record_decision(
            db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.REASSIGN.value, prev_state=prev_assignee or "UNASSIGNED",
            new_state=stage.assigned_to_user_id, reason=comment,
        )
        _emit_notification(db, inst=inst, event_type="REASSIGNED", recipient_user_id=stage.assigned_to_user_id)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_REASSIGN", target_entity="ApprovalInstanceStage", target_id=stage.id,
            change_summary={"from": prev_assignee, "to": stage.assigned_to_user_id}, rationale=comment,
        )
        return inst

    @classmethod
    def escalate_instance(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        comment: str | None = None,
    ) -> ApprovalInstance:
        inst = _lock_instance(db, business_id, instance_id)
        if inst.status != ApprovalInstanceStatus.PENDING.value:
            raise ApprovalConflictError("Only PENDING instances can be escalated.")
        stage = _lock_stage(db, inst.id, inst.current_stage_order)
        now = _now()
        stage.escalated_at = now
        inst.escalated_at = now
        inst.priority = PriorityLevel.URGENT.value
        _record_decision(
            db, inst=inst, stage=stage, actor_id=actor_id, actor_role=actor_role,
            action=ApprovalAction.ESCALATE.value, prev_state="PENDING", new_state="ESCALATED",
            reason=comment or "Escalated for overdue/priority review.",
        )
        _emit_notification(
            db, inst=inst, event_type="ESCALATED",
            recipient_user_id=stage.escalation_user_id,
            recipient_role=stage.escalation_role or "owner",
        )
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_ESCALATE", target_entity="ApprovalInstance", target_id=inst.id,
            change_summary={"stage": stage.stage_order, "escalation_role": stage.escalation_role or "owner"},
            rationale=comment,
        )
        return inst

    @classmethod
    def escalate_overdue_sweep(
        cls, db: Session, *, business_id: str, actor_id: str, actor_role: str
    ) -> list[str]:
        """Explicit manual escalation sweep (no background scheduler)."""
        now = _now()
        overdue = list(
            db.execute(
                select(ApprovalInstance).where(
                    and_(
                        ApprovalInstance.business_id == business_id,
                        ApprovalInstance.status == ApprovalInstanceStatus.PENDING.value,
                        ApprovalInstance.due_at.is_not(None),
                        ApprovalInstance.due_at < now,
                        ApprovalInstance.escalated_at.is_(None),
                    )
                )
            ).scalars().all()
        )
        ids: list[str] = []
        for inst in overdue:
            _emit_notification(db, inst=inst, event_type="OVERDUE", recipient_role="owner")
            cls.escalate_instance(
                db, business_id=business_id, instance_id=inst.id,
                actor_id=actor_id, actor_role=actor_role,
                comment="Manual overdue escalation sweep (scheduler disabled).",
            )
            ids.append(inst.id)
        return ids

    # ------------------------------------------------------------------
    # Evidence & Queries
    # ------------------------------------------------------------------
    @classmethod
    def add_evidence(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        actor_id: str,
        actor_role: str,
        ref_type: str,
        ref_id: str | None,
        title: str,
        uri_or_path: str | None,
        sha256_hash: str | None,
        restricted_role: str | None,
    ) -> ApprovalEvidenceRef:
        inst = _lock_instance(db, business_id, instance_id)
        ev = ApprovalEvidenceRef(
            organization_id=inst.organization_id,
            business_id=business_id,
            instance_id=inst.id,
            ref_type=ref_type.strip().upper(),
            ref_id=ref_id,
            title=title.strip()[:200],
            uri_or_path=uri_or_path,
            sha256_hash=sha256_hash,
            restricted_role=restricted_role.strip().lower() if restricted_role else None,
            uploaded_by=actor_id,
        )
        db.add(ev)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="APPROVAL_EVIDENCE", target_entity="ApprovalEvidenceRef", target_id=ev.id,
            change_summary={"instance_id": inst.id, "title": ev.title, "restricted_role": ev.restricted_role},
        )
        return ev

    @classmethod
    def get_evidence(
        cls,
        db: Session,
        *,
        business_id: str,
        instance_id: str,
        evidence_id: str,
        actor_role: str,
    ) -> ApprovalEvidenceRef:
        ev = db.execute(
            select(ApprovalEvidenceRef).where(
                and_(
                    ApprovalEvidenceRef.id == evidence_id,
                    ApprovalEvidenceRef.instance_id == instance_id,
                    ApprovalEvidenceRef.business_id == business_id,
                )
            )
        ).scalar_one_or_none()
        if not ev:
            raise ApprovalNotFoundError("Evidence reference not found.")
        if ev.restricted_role and actor_role.lower() not in ("owner", "admin", ev.restricted_role.lower()):
            raise ApprovalForbiddenError(
                f"Evidence restricted to '{ev.restricted_role}' or owner/admin roles."
            )
        return ev

    @classmethod
    def expire_overdue_sweep(
        cls, db: Session, *, business_id: str, actor_id: str, actor_role: str
    ) -> list[str]:
        """Explicit manual sweep marking overdue PENDING instances EXPIRED (no scheduler)."""
        now = _now()
        overdue = list(
            db.execute(
                select(ApprovalInstance).where(
                    and_(
                        ApprovalInstance.business_id == business_id,
                        ApprovalInstance.status == ApprovalInstanceStatus.PENDING.value,
                        ApprovalInstance.due_at.is_not(None),
                        ApprovalInstance.due_at < now,
                    )
                )
            ).scalars().all()
        )
        ids: list[str] = []
        for inst in overdue:
            locked = _lock_instance(db, business_id, inst.id)
            if locked.status != ApprovalInstanceStatus.PENDING.value:
                continue
            prev = locked.status
            locked.status = ApprovalInstanceStatus.EXPIRED.value
            locked.completed_at = now
            for s in locked.stages:
                if s.status in (ApprovalStageStatus.PENDING.value, ApprovalStageStatus.WAITING.value):
                    s.status = ApprovalStageStatus.CANCELLED.value
            _record_decision(
                db, inst=locked, stage=None, actor_id=actor_id, actor_role=actor_role,
                action=ApprovalAction.EXPIRE.value, prev_state=prev, new_state="EXPIRED",
                reason="Marked EXPIRED by manual overdue expiry sweep (scheduler disabled).",
            )
            _emit_notification(db, inst=locked, event_type="EXPIRED", recipient_user_id=locked.submitted_by)
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="APPROVAL_EXPIRE", target_entity="ApprovalInstance", target_id=locked.id,
                change_summary={"entity_ref": locked.entity_ref, "previous_state": prev},
            )
            from app.services.approval_module_bridge import apply_universal_decision_to_source_record

            apply_universal_decision_to_source_record(
                db,
                inst=locked,
                final_action="return",
                actor_id=actor_id,
                actor_role=actor_role,
                reason=f"Approval request {locked.entity_ref} expired; returned to editable state.",
            )
            ids.append(locked.id)
        db.flush()
        return ids

    @classmethod
    def _escape_like_literal(cls, value: str) -> str:
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    @classmethod
    def list_inbox(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_id: str,
        actor_role: str,
        tab: str = "my_pending",
        module: str | None = None,
        entity_type: str | None = None,
        priority: str | None = None,
        status_filter: str | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        """SQL-side filtered, sorted, counted, and paginated approval inbox."""
        now = _now()
        fl = [ApprovalInstance.business_id == business_id]
        if module:
            fl.append(ApprovalInstance.module == module.strip().upper())
        if entity_type:
            fl.append(ApprovalInstance.entity_type == entity_type.strip().upper())
        if priority:
            fl.append(ApprovalInstance.priority == priority.strip().upper())
        if status_filter:
            fl.append(ApprovalInstance.status == status_filter.strip().upper())
        if search:
            pat = f"%{cls._escape_like_literal(search.strip())}%"
            fl.append(
                or_(
                    ApprovalInstance.entity_ref.ilike(pat, escape="\\"),
                    ApprovalInstance.title.ilike(pat, escape="\\"),
                )
            )

        t = tab.strip().lower()
        if t == "submitted_by_me":
            fl.append(ApprovalInstance.submitted_by == actor_id)
        elif t == "overdue":
            fl.append(
                and_(
                    ApprovalInstance.status == ApprovalInstanceStatus.PENDING.value,
                    ApprovalInstance.due_at.is_not(None),
                    ApprovalInstance.due_at < now,
                )
            )
        elif t == "completed":
            fl.append(ApprovalInstance.status == ApprovalInstanceStatus.APPROVED.value)
        elif t == "rejected_returned":
            fl.append(
                ApprovalInstance.status.in_(
                    (ApprovalInstanceStatus.REJECTED.value, ApprovalInstanceStatus.RETURNED.value)
                )
            )
        elif t in ("my_pending", "delegated"):
            fl.append(ApprovalInstance.status == ApprovalInstanceStatus.PENDING.value)
            stage_alias = aliased(ApprovalInstanceStage)
            norm_role = actor_role.strip().lower()

            auth_clauses = []
            if t == "my_pending":
                direct_parts = [stage_alias.assigned_to_user_id == actor_id]
                if '"' not in actor_id:
                    esc_uid = cls._escape_like_literal(actor_id)
                    direct_parts.append(
                        cast(stage_alias.eligible_user_ids_json, String).like(f'%"{esc_uid}"%', escape="\\")
                    )
                if norm_role and '"' not in norm_role:
                    esc_role = cls._escape_like_literal(norm_role)
                    direct_parts.append(
                        cast(stage_alias.eligible_roles_json, String).like(f'%"{esc_role}"%', escape="\\")
                    )
                auth_clauses.append(or_(*direct_parts))

            # Pre-fetch only this actor's active delegations (bounded small lookup)
            active_dels = list(
                db.execute(
                    select(ApprovalDelegation).where(
                        and_(
                            ApprovalDelegation.business_id == business_id,
                            ApprovalDelegation.delegate_user_id == actor_id,
                            ApprovalDelegation.is_active.is_(True),
                        )
                    )
                ).scalars().all()
            )
            valid_dels = [
                d for d in active_dels
                if (not _as_utc(d.starts_at) or now >= _as_utc(d.starts_at))
                and (not _as_utc(d.ends_at) or now <= _as_utc(d.ends_at))
            ]
            if valid_dels:
                delegator_ids = sorted({d.delegator_user_id for d in valid_dels})
                org_id = db.execute(
                    select(ApprovalInstance.organization_id)
                    .where(ApprovalInstance.business_id == business_id)
                    .limit(1)
                ).scalar_one_or_none()
                role_map: dict[str, str] = {}
                if org_id:
                    for uid_m, role_m in db.execute(
                        select(OrganizationMembership.user_id, OrganizationMembership.role).where(
                            and_(
                                OrganizationMembership.organization_id == org_id,
                                OrganizationMembership.user_id.in_(delegator_ids),
                            )
                        )
                    ).all():
                        role_map[uid_m] = (role_m or "").strip().lower()
                for d in valid_dels:
                    d_parts = [stage_alias.assigned_to_user_id == d.delegator_user_id]
                    if '"' not in d.delegator_user_id:
                        esc_duid = cls._escape_like_literal(d.delegator_user_id)
                        d_parts.append(
                            cast(stage_alias.eligible_user_ids_json, String).like(f'%"{esc_duid}"%', escape="\\")
                        )
                    d_role = role_map.get(d.delegator_user_id, "")
                    if d_role and '"' not in d_role:
                        esc_dr = cls._escape_like_literal(d_role)
                        d_parts.append(
                            cast(stage_alias.eligible_roles_json, String).like(f'%"{esc_dr}"%', escape="\\")
                        )
                    scope_parts = [or_(*d_parts)]
                    if d.module:
                        scope_parts.append(ApprovalInstance.module == d.module)
                    if d.entity_type:
                        scope_parts.append(ApprovalInstance.entity_type == d.entity_type)
                    if d.currency:
                        scope_parts.append(
                            or_(ApprovalInstance.currency.is_(None), ApprovalInstance.currency == d.currency)
                        )
                    if d.max_amount is not None:
                        scope_parts.append(
                            or_(ApprovalInstance.amount.is_(None), ApprovalInstance.amount <= d.max_amount)
                        )
                    auth_clauses.append(and_(*scope_parts))

            if not auth_clauses:
                return {"items": [], "total": 0, "page": page, "page_size": page_size}
            fl.append(
                exists(
                    select(stage_alias.id).where(
                        and_(
                            stage_alias.instance_id == ApprovalInstance.id,
                            stage_alias.stage_order == ApprovalInstance.current_stage_order,
                            or_(*auth_clauses),
                        )
                    )
                )
            )

        sort_key = (sort_by or "created_at").strip().lower()
        if sort_key not in ALLOWED_INBOX_SORTS:
            sort_key = "created_at"
        sort_col = {
            "created_at": ApprovalInstance.created_at,
            "due_at": ApprovalInstance.due_at,
            "amount": ApprovalInstance.amount,
            "priority": ApprovalInstance.priority,
        }[sort_key]
        order_expr = asc(sort_col) if (sort_dir or "desc").strip().lower() == "asc" else desc(sort_col)

        total = int(
            db.execute(select(func.count(ApprovalInstance.id)).where(and_(*fl))).scalar_one()
        )
        rows = list(
            db.execute(
                select(ApprovalInstance)
                .where(and_(*fl))
                .order_by(order_expr, desc(ApprovalInstance.id))
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars().all()
        )
        return {"items": rows, "total": total, "page": page, "page_size": page_size}

    # ------------------------------------------------------------------
    # WP-46 / WP-47 BI Summary (Excludes Cancelled & Duplicate Votes)
    # ------------------------------------------------------------------
    @classmethod
    def get_bi_summary(cls, db: Session, *, business_id: str) -> dict[str, Any]:
        now = _now()
        instances = list(
            db.execute(select(ApprovalInstance).where(ApprovalInstance.business_id == business_id)).scalars().all()
        )
        counts = {"PENDING": 0, "APPROVED": 0, "REJECTED": 0, "RETURNED": 0, "WITHDRAWN": 0, "CANCELLED": 0, "EXPIRED": 0, "SUPERSEDED": 0}
        overdue = 0
        by_module: dict[str, int] = {}
        by_dept: dict[str, int] = {}
        turnaround_hours: list[float] = []
        bottlenecks: dict[str, list[float]] = {}

        for inst in instances:
            counts[inst.status] = counts.get(inst.status, 0) + 1
            by_module[inst.module] = by_module.get(inst.module, 0) + 1
            dept_k = inst.department or "UNASSIGNED"
            by_dept[dept_k] = by_dept.get(dept_k, 0) + 1
            due_utc = _as_utc(inst.due_at)
            if inst.status == "PENDING":
                if due_utc and due_utc < now:
                    overdue += 1
                created_utc = _as_utc(inst.created_at)
                if created_utc:
                    age_h = max(0.0, (now - created_utc).total_seconds() / 3600.0)
                    bkey = f"{inst.module}:STAGE_{inst.current_stage_order}"
                    bottlenecks.setdefault(bkey, []).append(age_h)
            elif inst.status == "APPROVED" and inst.completed_at and inst.created_at:
                c_at = _as_utc(inst.completed_at)
                s_at = _as_utc(inst.created_at)
                if c_at and s_at and c_at >= s_at:
                    turnaround_hours.append((c_at - s_at).total_seconds() / 3600.0)

        decided_denom = counts["APPROVED"] + counts["REJECTED"]
        return_denom = decided_denom + counts["RETURNED"]
        rej_rate = str((Decimal(counts["REJECTED"]) * Decimal(100) / Decimal(decided_denom)).quantize(Q2, rounding=ROUND_HALF_UP)) if decided_denom else None
        ret_rate = str((Decimal(counts["RETURNED"]) * Decimal(100) / Decimal(return_denom)).quantize(Q2, rounding=ROUND_HALF_UP)) if return_denom else None
        avg_turn = str((Decimal(str(sum(turnaround_hours))) / Decimal(len(turnaround_hours))).quantize(Q2, rounding=ROUND_HALF_UP)) if turnaround_hours else None

        bn_list = sorted(
            [
                {
                    "stage_key": k,
                    "pending_count": len(vals),
                    "avg_pending_age_hours": str(Decimal(str(sum(vals) / len(vals))).quantize(Q2, rounding=ROUND_HALF_UP)),
                }
                for k, vals in bottlenecks.items()
            ],
            key=lambda x: (-x["pending_count"], -float(x["avg_pending_age_hours"])),
        )
        return {
            "business_id": business_id,
            "total_instances": len(instances),
            "pending_count": counts["PENDING"],
            "overdue_count": overdue,
            "approved_count": counts["APPROVED"],
            "rejected_count": counts["REJECTED"],
            "returned_count": counts["RETURNED"],
            "cancelled_count": counts["CANCELLED"],
            "expired_count": counts["EXPIRED"],
            "withdrawn_count": counts["WITHDRAWN"],
            "rejection_rate_pct": rej_rate,
            "return_rate_pct": ret_rate,
            "avg_turnaround_hours": avg_turn,
            "volume_by_module": by_module,
            "volume_by_department": by_dept,
            "bottlenecks": bn_list,
            "note": "Cancelled/withdrawn workflows and duplicate votes are excluded from completed approvals.",
        }
