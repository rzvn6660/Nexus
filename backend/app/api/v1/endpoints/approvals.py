"""WP-47: FastAPI REST endpoints for the Universal Approval Engine (`/api/v1/approvals`)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session

from app.core.auth import (
    FinanceAuthContext,
    require_finance_read,
    require_permission,
)
from app.core.database import get_db
from app.models.approvals import (
    ApprovalDecision,
    ApprovalDelegation,
    ApprovalEvidenceRef,
    ApprovalInstance,
    ApprovalNotificationEvent,
    ApprovalWorkflow,
    ApprovalWorkflowVersion,
)
from app.schemas.approvals import (
    ApprovalActionIn,
    DelegationCreateIn,
    EvidenceRefIn,
    MaterialChangeIn,
    ReassignIn,
    ResubmitIn,
    SubmitInstanceIn,
    WorkflowCreateIn,
    WorkflowPreviewIn,
    WorkflowToggleIn,
    WorkflowVersionIn,
)
from app.services.approval_engine_service import (
    ApprovalConflictError,
    ApprovalEngineService,
    ApprovalError,
    ApprovalForbiddenError,
    ApprovalNotFoundError,
)
from app.services.approval_module_bridge import (
    CATALOG_BY_TYPE,
    ENTITY_CATALOG,
    submit_module_record,
)

router = APIRouter()


def _http_err(exc: Exception) -> HTTPException:
    if isinstance(exc, ApprovalNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ApprovalConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ApprovalForbiddenError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ApprovalError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="Internal server error.")


def _ser_version(ver: ApprovalWorkflowVersion) -> dict[str, Any]:
    return {
        "id": ver.id,
        "version_number": ver.version_number,
        "status": ver.status,
        "effective_from": ver.effective_from.isoformat() if ver.effective_from else None,
        "effective_to": ver.effective_to.isoformat() if ver.effective_to else None,
        "min_amount": str(ver.min_amount) if ver.min_amount is not None else None,
        "max_amount": str(ver.max_amount) if ver.max_amount is not None else None,
        "currency": ver.currency,
        "department_scope": ver.department_scope,
        "trigger_conditions_json": ver.trigger_conditions_json or {},
        "sod_policy": ver.sod_policy,
        "require_evidence": ver.require_evidence,
        "allow_self_approval_sole_prop": ver.allow_self_approval_sole_prop,
        "allow_withdrawal": ver.allow_withdrawal,
        "allow_return_for_correction": ver.allow_return_for_correction,
        "allow_cancellation": ver.allow_cancellation,
        "escalation_hours": ver.escalation_hours,
        "published_by": ver.published_by,
        "published_at": ver.published_at.isoformat() if ver.published_at else None,
        "stages": [
            {
                "id": s.id,
                "stage_order": s.stage_order,
                "stage_key": s.stage_key,
                "name": s.name,
                "mode": s.mode,
                "required_approvals": s.required_approvals,
                "approver_roles": s.approver_roles_json,
                "approver_user_ids": s.approver_user_ids_json,
                "min_amount": str(s.min_amount) if s.min_amount is not None else None,
                "max_amount": str(s.max_amount) if s.max_amount is not None else None,
                "due_hours": s.due_hours,
                "escalation_role": s.escalation_role,
                "escalation_user_id": s.escalation_user_id,
                "require_comment_on_reject": s.require_comment_on_reject,
                "require_evidence": s.require_evidence,
            }
            for s in ver.stages
        ],
    }


def _ser_wf(wf: ApprovalWorkflow, include_versions: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": wf.id,
        "code": wf.code,
        "name": wf.name,
        "description": wf.description,
        "module": wf.module,
        "entity_type": wf.entity_type,
        "transaction_type": wf.transaction_type,
        "status": wf.status,
        "active_version_id": wf.active_version_id,
        "created_by": wf.created_by,
        "version_count": len(wf.versions),
    }
    if include_versions:
        out["versions"] = [_ser_version(v) for v in wf.versions]
    return out


def _ser_instance(inst: ApprovalInstance, include_stages: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": inst.id,
        "workflow_id": inst.workflow_id,
        "workflow_version_id": inst.workflow_version_id,
        "module": inst.module,
        "entity_type": inst.entity_type,
        "transaction_type": inst.transaction_type,
        "entity_id": inst.entity_id,
        "entity_ref": inst.entity_ref,
        "title": inst.title,
        "department": inst.department,
        "amount": str(inst.amount) if inst.amount is not None else None,
        "currency": inst.currency,
        "priority": inst.priority,
        "status": inst.status,
        "current_stage_order": inst.current_stage_order,
        "transaction_version": inst.transaction_version,
        "snapshot_hash": inst.snapshot_hash,
        "snapshot_json": inst.snapshot_json,
        "submitted_by": inst.submitted_by,
        "requester_id": inst.requester_id,
        "preparer_id": inst.preparer_id,
        "last_editor_id": inst.last_editor_id,
        "due_at": inst.due_at.isoformat() if inst.due_at else None,
        "escalated_at": inst.escalated_at.isoformat() if inst.escalated_at else None,
        "completed_at": inst.completed_at.isoformat() if inst.completed_at else None,
        "is_self_approved": inst.is_self_approved,
        "gl_posted": inst.gl_posted,
        "payment_executed": inst.payment_executed,
        "created_at": inst.created_at.isoformat() if inst.created_at else None,
    }
    if include_stages:
        out["stages"] = [
            {
                "id": s.id,
                "stage_order": s.stage_order,
                "stage_key": s.stage_key,
                "name": s.name,
                "mode": s.mode,
                "required_approvals": s.required_approvals,
                "approved_count": s.approved_count,
                "status": s.status,
                "eligible_roles": s.eligible_roles_json,
                "eligible_user_ids": s.eligible_user_ids_json,
                "assigned_to_user_id": s.assigned_to_user_id,
                "due_at": s.due_at.isoformat() if s.due_at else None,
                "escalated_at": s.escalated_at.isoformat() if s.escalated_at else None,
                "require_evidence": s.require_evidence,
            }
            for s in inst.stages
        ]
    return out


# ----------------------------------------------------------------------
# Catalog & BI
# ----------------------------------------------------------------------
@router.get("/{business_id}/catalog", summary="Supported Approval Modules & Entity Types")
def get_approval_catalog(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
) -> list[dict[str, str]]:
    return ENTITY_CATALOG


@router.get("/{business_id}/bi/summary", summary="Approval Engine Operational & Bottleneck Metrics")
def get_approval_bi_summary(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ApprovalEngineService.get_bi_summary(db, business_id=ctx.business.id)


# ----------------------------------------------------------------------
# Workflow Configuration & Versioning (Admin / Owner)
# ----------------------------------------------------------------------
@router.get("/{business_id}/workflows", summary="List Tenant Approval Workflows")
def list_workflows(
    business_id: str,
    module: str | None = Query(None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    fl = [ApprovalWorkflow.business_id == ctx.business.id]
    if module:
        fl.append(ApprovalWorkflow.module == module.strip().upper())
    rows = db.execute(select(ApprovalWorkflow).where(and_(*fl)).order_by(ApprovalWorkflow.code)).scalars().all()
    return [_ser_wf(w, include_versions=True) for w in rows]


@router.post("/{business_id}/workflows", status_code=status.HTTP_201_CREATED, summary="Create Approval Workflow")
def create_workflow(
    business_id: str,
    payload: WorkflowCreateIn,
    ctx: FinanceAuthContext = Depends(require_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        wf = ApprovalEngineService.create_workflow(
            db,
            organization_id=ctx.organization_id,
            business_id=ctx.business.id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            code=payload.code,
            name=payload.name,
            description=payload.description,
            module=payload.module,
            entity_type=payload.entity_type,
            transaction_type=payload.transaction_type,
            version_data=payload.version.model_dump(),
            publish_immediately=payload.publish_immediately,
        )
        db.commit()
        db.refresh(wf)
        return _ser_wf(wf, include_versions=True)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.get("/{business_id}/workflows/{workflow_id}", summary="Get Workflow With Immutable Version History")
def get_workflow(
    business_id: str,
    workflow_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wf = db.execute(
        select(ApprovalWorkflow).where(
            and_(ApprovalWorkflow.id == workflow_id, ApprovalWorkflow.business_id == ctx.business.id)
        )
    ).scalar_one_or_none()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    return _ser_wf(wf, include_versions=True)


@router.post("/{business_id}/workflows/{workflow_id}/versions", status_code=status.HTTP_201_CREATED)
def add_workflow_version(
    business_id: str,
    workflow_id: str,
    payload: WorkflowVersionIn,
    ctx: FinanceAuthContext = Depends(require_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ver = ApprovalEngineService.add_workflow_version(
            db,
            business_id=ctx.business.id,
            workflow_id=workflow_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
            version_data=payload.model_dump(),
            provided_fields=set(payload.model_fields_set),
        )
        db.commit()
        return _ser_version(ver)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/workflows/{workflow_id}/versions/{version_id}/publish")
def publish_workflow_version(
    business_id: str,
    workflow_id: str,
    version_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ver = ApprovalEngineService.publish_version(
            db,
            business_id=ctx.business.id,
            workflow_id=workflow_id,
            version_id=version_id,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
        )
        db.commit()
        return _ser_version(ver)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/workflows/{workflow_id}/toggle")
def toggle_workflow(
    business_id: str,
    workflow_id: str,
    payload: WorkflowToggleIn,
    ctx: FinanceAuthContext = Depends(require_permission("iam.roles.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        wf = ApprovalEngineService.toggle_workflow(
            db,
            business_id=ctx.business.id,
            workflow_id=workflow_id,
            status=payload.status,
            actor_id=ctx.user.id,
            actor_role=ctx.role,
        )
        db.commit()
        return _ser_wf(wf, include_versions=False)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/workflows/preview", summary="Simulate Matching Approval Policy")
def preview_workflow(
    business_id: str,
    payload: WorkflowPreviewIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    match = ApprovalEngineService.resolve_matching_workflow(
        db,
        business_id=ctx.business.id,
        module=payload.module,
        entity_type=payload.entity_type,
        transaction_type=payload.transaction_type,
        amount=payload.amount,
        currency=payload.currency,
        department=payload.department,
        as_of_date=payload.as_of_date,
    )
    if not match:
        return {"matched": False, "reason": "NO_MATCHING_WORKFLOW", "route_preview": []}
    wf, ver = match
    # Warn if multiple active workflows overlap for same module/entity/amount
    overlapping = [
        other.code
        for other in db.execute(
            select(ApprovalWorkflow).where(
                and_(
                    ApprovalWorkflow.business_id == ctx.business.id,
                    ApprovalWorkflow.status == "ACTIVE",
                    ApprovalWorkflow.module == payload.module.strip().upper(),
                    ApprovalWorkflow.entity_type == payload.entity_type.strip().upper(),
                    ApprovalWorkflow.id != wf.id,
                )
            )
        ).scalars().all()
        if other.transaction_type in ("DEFAULT", payload.transaction_type.strip().upper())
    ]
    applicable_stages = [
        s for s in ver.stages
        if (s.min_amount is None or payload.amount is None or payload.amount >= s.min_amount)
        and (s.max_amount is None or payload.amount is None or payload.amount <= s.max_amount)
    ] or list(ver.stages)
    return {
        "matched": True,
        "workflow": _ser_wf(wf),
        "version": _ser_version(ver),
        "route_preview": [
            {
                "stage_order": idx,
                "stage_key": s.stage_key,
                "name": s.name,
                "mode": s.mode,
                "required_approvals": s.required_approvals,
                "approver_roles": s.approver_roles_json,
                "approver_user_ids": s.approver_user_ids_json,
            }
            for idx, s in enumerate(sorted(applicable_stages, key=lambda x: x.stage_order), start=1)
        ],
        "overlap_warnings": (
            [f"Other active workflows exist for {payload.module}/{payload.entity_type}: {', '.join(overlapping)}"]
            if overlapping
            else []
        ),
    }


# ----------------------------------------------------------------------
# Inbox & Instance Lifecycle
# ----------------------------------------------------------------------
@router.get("/{business_id}/inbox", summary="SQL-Paginated Approval Inbox Across Tabs, Filters & Sort")
def list_approval_inbox(
    business_id: str,
    tab: str = Query("my_pending"),
    module: str | None = Query(None),
    entity_type: str | None = Query(None),
    priority: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None),
    sort_by: str = Query("created_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    res = ApprovalEngineService.list_inbox(
        db,
        business_id=ctx.business.id,
        actor_id=ctx.user.id,
        actor_role=ctx.role,
        tab=tab,
        module=module,
        entity_type=entity_type,
        priority=priority,
        status_filter=status_filter,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [_ser_instance(i) for i in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.post("/{business_id}/instances", status_code=status.HTTP_201_CREATED, summary="Submit Transaction For Approval")
def submit_instance(
    business_id: str,
    payload: SubmitInstanceIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    # Non-viewer check so viewers remain strictly read-only
    if ctx.is_read_only:
        raise HTTPException(status_code=403, detail="Viewer role is read-only and cannot submit approvals.")
    try:
        if payload.use_source_record:
            inst = submit_module_record(
                db,
                organization_id=ctx.organization_id,
                business_id=ctx.business.id,
                actor_id=ctx.user.id,
                actor_role=ctx.role,
                entity_type=payload.entity_type,
                entity_id=payload.entity_id,
                workflow_id=payload.workflow_id,
                priority=payload.priority,
                comment=payload.comment,
                idempotency_key=payload.idempotency_key,
            )
        else:
            cat = CATALOG_BY_TYPE.get(payload.entity_type.strip().upper())
            mod = payload.module or (cat["module"] if cat else "GENERAL")
            inst = ApprovalEngineService.submit_for_approval(
                db,
                organization_id=ctx.organization_id,
                business_id=ctx.business.id,
                actor_id=ctx.user.id,
                actor_role=ctx.role,
                module=mod,
                entity_type=payload.entity_type,
                transaction_type=payload.transaction_type,
                entity_id=payload.entity_id,
                entity_ref=payload.entity_ref or payload.entity_id,
                title=payload.title or f"{payload.entity_type} {payload.entity_id}",
                department=payload.department,
                amount=payload.amount,
                currency=payload.currency,
                priority=payload.priority,
                workflow_id=payload.workflow_id,
                requester_id=payload.requester_id,
                preparer_id=payload.preparer_id,
                last_editor_id=payload.last_editor_id,
                bank_editor_id=payload.bank_editor_id,
                snapshot_json=payload.snapshot_json,
                comment=payload.comment,
                idempotency_key=payload.idempotency_key,
            )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.get("/{business_id}/instances/{instance_id}", summary="Approval Detail With History, Policy & Evidence")
def get_instance_detail(
    business_id: str,
    instance_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inst = db.execute(
        select(ApprovalInstance).where(
            and_(ApprovalInstance.id == instance_id, ApprovalInstance.business_id == ctx.business.id)
        )
    ).scalar_one_or_none()
    if not inst:
        raise HTTPException(status_code=404, detail="Approval instance not found.")
    ver = db.get(ApprovalWorkflowVersion, inst.workflow_version_id)
    decisions = db.execute(
        select(ApprovalDecision).where(ApprovalDecision.instance_id == inst.id).order_by(ApprovalDecision.decided_at)
    ).scalars().all()
    evidence = db.execute(
        select(ApprovalEvidenceRef).where(ApprovalEvidenceRef.instance_id == inst.id)
    ).scalars().all()
    visible_evidence = [
        {
            "id": e.id, "ref_type": e.ref_type, "ref_id": e.ref_id,
            "title": e.title, "sha256_hash": e.sha256_hash,
            "restricted_role": e.restricted_role, "uploaded_by": e.uploaded_by,
        }
        for e in evidence
        if not e.restricted_role or ctx.role.lower() in ("owner", "admin", e.restricted_role.lower())
    ]
    return {
        "instance": _ser_instance(inst),
        "policy": _ser_version(ver) if ver else None,
        "decisions": [
            {
                "id": d.id, "stage_order": d.stage_order, "actor_id": d.actor_id,
                "actor_role": d.actor_role, "delegated_from_user_id": d.delegated_from_user_id,
                "action": d.action, "previous_state": d.previous_state, "new_state": d.new_state,
                "transaction_version": d.transaction_version, "snapshot_hash": d.snapshot_hash,
                "reason": d.reason, "decided_at": d.decided_at.isoformat(),
            }
            for d in decisions
        ],
        "evidence": visible_evidence,
    }


@router.post("/{business_id}/instances/{instance_id}/approve")
def approve_instance(
    business_id: str,
    instance_id: str,
    payload: ApprovalActionIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.approve_instance(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            comment=payload.comment,
            expected_transaction_version=payload.expected_transaction_version,
            expected_snapshot_hash=payload.expected_snapshot_hash,
            idempotency_key=payload.idempotency_key,
            evidence_refs=payload.evidence_refs,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/reject")
def reject_instance(
    business_id: str,
    instance_id: str,
    payload: ApprovalActionIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.reject_instance(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            comment=payload.comment,
            expected_transaction_version=payload.expected_transaction_version,
            idempotency_key=payload.idempotency_key,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/return")
def return_instance(
    business_id: str,
    instance_id: str,
    payload: ApprovalActionIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.return_for_correction(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            comment=payload.comment, idempotency_key=payload.idempotency_key,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/resubmit")
def resubmit_instance(
    business_id: str,
    instance_id: str,
    payload: ResubmitIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.resubmit_instance(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            snapshot_json=payload.snapshot_json, amount=payload.amount,
            title=payload.title, comment=payload.comment,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/withdraw")
def withdraw_instance(
    business_id: str,
    instance_id: str,
    payload: ApprovalActionIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.withdraw_instance(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role, comment=payload.comment,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/cancel")
def cancel_instance(
    business_id: str,
    instance_id: str,
    payload: ApprovalActionIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.cancel_instance(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role, comment=payload.comment,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/reassign")
def reassign_stage(
    business_id: str,
    instance_id: str,
    payload: ReassignIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.reassign_stage(
            db, business_id=ctx.business.id, instance_id=instance_id,
            stage_order=payload.stage_order, assign_to_user_id=payload.assign_to_user_id,
            actor_id=ctx.user.id, actor_role=ctx.role, comment=payload.comment,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/escalate")
def escalate_instance(
    business_id: str,
    instance_id: str,
    payload: ApprovalActionIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.escalate_instance(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role, comment=payload.comment,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/material-change")
def record_material_change(
    business_id: str,
    instance_id: str,
    payload: MaterialChangeIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        inst = ApprovalEngineService.record_material_change(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            snapshot_json=payload.snapshot_json, amount=payload.amount, comment=payload.comment,
        )
        db.commit()
        return _ser_instance(inst)
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/instances/{instance_id}/evidence", status_code=status.HTTP_201_CREATED)
def add_evidence(
    business_id: str,
    instance_id: str,
    payload: EvidenceRefIn,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ev = ApprovalEngineService.add_evidence(
            db, business_id=ctx.business.id, instance_id=instance_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            ref_type=payload.ref_type, ref_id=payload.ref_id, title=payload.title,
            uri_or_path=payload.uri_or_path, sha256_hash=payload.sha256_hash,
            restricted_role=payload.restricted_role,
        )
        db.commit()
        return {"id": ev.id, "title": ev.title, "restricted_role": ev.restricted_role}
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.get("/{business_id}/instances/{instance_id}/evidence/{evidence_id}")
def get_evidence(
    business_id: str,
    instance_id: str,
    evidence_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ev = ApprovalEngineService.get_evidence(
            db, business_id=ctx.business.id, instance_id=instance_id,
            evidence_id=evidence_id, actor_role=ctx.role,
        )
        return {
            "id": ev.id, "ref_type": ev.ref_type, "ref_id": ev.ref_id,
            "title": ev.title, "uri_or_path": ev.uri_or_path,
            "sha256_hash": ev.sha256_hash, "restricted_role": ev.restricted_role,
        }
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        raise _http_err(exc)


# ----------------------------------------------------------------------
# Delegations, Internal Notification Events & Manual Escalation Sweep
# ----------------------------------------------------------------------
@router.get("/{business_id}/delegations")
def list_delegations(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ApprovalDelegation)
        .where(ApprovalDelegation.business_id == ctx.business.id)
        .order_by(desc(ApprovalDelegation.created_at))
    ).scalars().all()
    return [
        {
            "id": d.id, "delegator_user_id": d.delegator_user_id,
            "delegate_user_id": d.delegate_user_id, "module": d.module,
            "entity_type": d.entity_type,
            "max_amount": str(d.max_amount) if d.max_amount is not None else None,
            "currency": d.currency, "starts_at": d.starts_at.isoformat(),
            "ends_at": d.ends_at.isoformat(), "reason": d.reason, "is_active": d.is_active,
        }
        for d in rows
    ]


@router.post("/{business_id}/delegations", status_code=status.HTTP_201_CREATED)
def create_delegation(
    business_id: str,
    payload: DelegationCreateIn,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.is_read_only:
        raise HTTPException(status_code=403, detail="Viewer role cannot create delegations.")
    try:
        d = ApprovalEngineService.create_delegation(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            actor_id=ctx.user.id, actor_role=ctx.role,
            delegator_user_id=payload.delegator_user_id,
            delegate_user_id=payload.delegate_user_id,
            module=payload.module, entity_type=payload.entity_type,
            max_amount=payload.max_amount, currency=payload.currency,
            starts_at=payload.starts_at, ends_at=payload.ends_at, reason=payload.reason,
        )
        db.commit()
        return {"id": d.id, "delegator_user_id": d.delegator_user_id, "delegate_user_id": d.delegate_user_id, "is_active": d.is_active}
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/delegations/{delegation_id}/revoke")
def revoke_delegation(
    business_id: str,
    delegation_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        d = ApprovalEngineService.revoke_delegation(
            db, business_id=ctx.business.id, delegation_id=delegation_id,
            actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return {"id": d.id, "is_active": d.is_active}
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.get("/{business_id}/notifications", summary="Internal Approval Notification Events (Not Externally Dispatched)")
def list_notification_events(
    business_id: str,
    limit: int = Query(100, ge=1, le=300),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ApprovalNotificationEvent)
        .where(ApprovalNotificationEvent.business_id == ctx.business.id)
        .order_by(desc(ApprovalNotificationEvent.created_at))
        .limit(limit)
    ).scalars().all()
    return [
        {
            "id": n.id, "instance_id": n.instance_id, "event_type": n.event_type,
            "recipient_user_id": n.recipient_user_id, "recipient_role": n.recipient_role,
            "channel": n.channel, "delivery_status": n.delivery_status,
            "payload": n.payload_json, "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/{business_id}/escalate-overdue", summary="Manual Overdue Escalation Sweep (No Scheduler)")
def escalate_overdue(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ids = ApprovalEngineService.escalate_overdue_sweep(
            db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role
        )
        db.commit()
        return {"escalated_count": len(ids), "instance_ids": ids}
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)


@router.post("/{business_id}/expire-overdue", summary="Manual Overdue Expiry Sweep (No Scheduler)")
def expire_overdue(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        ids = ApprovalEngineService.expire_overdue_sweep(
            db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role
        )
        db.commit()
        return {"expired_count": len(ids), "instance_ids": ids}
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
        db.rollback()
        raise _http_err(exc)
