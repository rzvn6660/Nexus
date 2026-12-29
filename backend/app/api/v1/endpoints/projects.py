"""FastAPI REST endpoints for WP-45 Projects, Tasks, Milestones, Allocations, Timesheets & Costs."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import and_, asc, desc, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.core.auth import (
    FinanceAuthContext,
    require_permission,
    require_finance_read,
)
from app.core.config import settings
from app.core.database import get_db
from app.models.hr import Employee
from app.models.projects import (
    Project,
    ProjectActivityEvent,
    ProjectAllocation,
    ProjectBudgetRevision,
    ProjectCostEntry,
    ProjectDocument,
    ProjectMilestone,
    ProjectTask,
    TaskComment,
    TaskDependency,
    TimesheetEntry,
)
from app.schemas.projects import (
    AllocationCreateIn,
    ApprovalIn,
    BudgetRevisionIn,
    LinkInventoryCostIn,
    ManualCostIn,
    MilestoneCreateIn,
    MilestoneStatusIn,
    ProjectCreateIn,
    ProjectFromContractIn,
    ProjectsBiSummaryOut,
    ProjectUpdateIn,
    ReasonIn,
    TaskCommentIn,
    TaskCreateIn,
    TaskDependencyIn,
    TaskUpdateIn,
    TimesheetAmendIn,
    TimesheetApproveIn,
    TimesheetCreateIn,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)
from app.services.projects_service import (
    ProjectsConflictError,
    ProjectsError,
    ProjectsForbiddenError,
    ProjectsNotFoundError,
    ProjectsService,
)

router = APIRouter()


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, (ProjectsForbiddenError, MakerCheckerViolationError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ProjectsNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ProjectsConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ProjectsError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="Internal server error.")


def _csv_stream(filename: str, headers: list[str], rows: list[list[object]]) -> StreamingResponse:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([_sanitize_csv_cell(v) for v in r])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _ser_ts(ts: TimesheetEntry) -> dict[str, Any]:
    """Never leaks `hourly_cost_rate` in standard timesheet responses."""
    return {
        "id": ts.id,
        "project_id": ts.project_id,
        "task_id": ts.task_id,
        "employee_id": ts.employee_id,
        "attendance_record_id": ts.attendance_record_id,
        "work_date": ts.work_date.isoformat(),
        "hours": str(ts.hours),
        "description": ts.description,
        "is_billable": ts.is_billable,
        "cost_center": ts.cost_center,
        "status": ts.status,
        "amendment_of_id": ts.amendment_of_id,
        "rejection_reason": ts.rejection_reason,
        "reviewed_by": ts.reviewed_by,
    }


def _ser_task(t: ProjectTask) -> dict[str, Any]:
    return {
        "id": t.id,
        "project_id": t.project_id,
        "milestone_id": t.milestone_id,
        "title": t.title,
        "description": t.description,
        "owner_employee_id": t.owner_employee_id,
        "assigned_employee_id": t.assigned_employee_id,
        "priority": t.priority,
        "status": t.status,
        "start_date": t.start_date.isoformat() if t.start_date else None,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "estimated_hours": str(t.estimated_hours),
        "actual_hours": str(t.actual_hours),
        "progress_pct": str(t.progress_pct),
    }


# ----------------------------------------------------------------------
# BI & Export
# ----------------------------------------------------------------------
@router.get("/{business_id}/bi/summary", response_model=ProjectsBiSummaryOut)
def get_projects_bi_summary(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> ProjectsBiSummaryOut:
    return ProjectsService.get_bi_summary(db, business_id=ctx.business.id, as_of_date=as_of_date)


@router.get("/{business_id}/export")
def export_projects_csv(
    business_id: str,
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    rows = db.execute(select(Project).where(Project.business_id == ctx.business.id).order_by(asc(Project.project_code))).scalars().all()
    sers = [ProjectsService.serialize_project(db, p) for p in rows if not (p.is_restricted and ctx.role.lower() not in ("owner", "admin"))]
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="PROJECTS_EXPORT", target_entity="Project", target_id=ctx.business.id,
        change_summary={"row_count": len(sers)},
    )
    db.commit()
    return _csv_stream(
        "nexus_projects.csv",
        ["project_code", "name", "status", "priority", "classification", "currency", "budget_amount", "progress_pct", "planned_start_date", "planned_end_date"],
        [[s["project_code"], s["name"], s["status"], s["priority"], s["classification"], s["currency"], s["budget_amount"], s["progress_pct"], s["planned_start_date"], s["planned_end_date"]] for s in sers],
    )


# ----------------------------------------------------------------------
# Projects CRUD & Lifecycle
# ----------------------------------------------------------------------
@router.get("/{business_id}")
def list_projects(
    business_id: str,
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    filters = [Project.business_id == ctx.business.id]
    if not include_archived:
        filters.append(Project.is_archived.is_(False))
    if status_filter:
        filters.append(Project.status == status_filter.upper())
    if search and search.strip():
        pat = f"%{search.strip()}%"
        filters.append(Project.name.ilike(pat) | Project.project_code.ilike(pat))
    if ctx.role.lower() not in ("owner", "admin"):
        filters.append(Project.is_restricted.is_(False))
    rows = db.execute(select(Project).where(and_(*filters)).order_by(desc(Project.created_at))).scalars().all()
    total = len(rows)
    start = (page - 1) * page_size
    return {"items": [ProjectsService.serialize_project(db, p) for p in rows[start : start + page_size]], "total": total, "page": page, "page_size": page_size}


@router.post("/{business_id}", status_code=status.HTTP_201_CREATED)
def create_project(business_id: str, payload: ProjectCreateIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.create_project(db, organization_id=ctx.organization_id, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/from-contract/{contract_id}", status_code=status.HTTP_201_CREATED)
def create_project_from_contract(business_id: str, contract_id: str, payload: ProjectFromContractIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.create_from_contract(db, organization_id=ctx.organization_id, business_id=ctx.business.id, contract_id=contract_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/timesheets")
def list_timesheets(business_id: str, project_id: str | None = Query(default=None), ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    filters = [TimesheetEntry.business_id == ctx.business.id]
    if project_id:
        filters.append(TimesheetEntry.project_id == project_id)
    if ctx.role.lower() not in ("owner", "admin"):
        emp = db.execute(select(Employee).where(and_(Employee.business_id == ctx.business.id, Employee.user_id == ctx.user.id))).scalar_one_or_none()
        if not emp:
            return []
        filters.append(TimesheetEntry.employee_id == emp.id)
    rows = db.execute(select(TimesheetEntry).where(and_(*filters)).order_by(desc(TimesheetEntry.work_date))).scalars().all()
    return [_ser_ts(t) for t in rows]


@router.get("/{business_id}/{project_id}")
def get_project_detail(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.get_project(db, ctx.business.id, project_id, actor_role=ctx.role)
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        raise _err(exc) from exc


@router.patch("/{business_id}/{project_id}")
def update_project(business_id: str, project_id: str, payload: ProjectUpdateIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.update_project(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/plan")
def plan_project(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="plan", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/approve")
def approve_project(business_id: str, project_id: str, payload: ApprovalIn = Body(default_factory=ApprovalIn), ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="approve", actor_id=ctx.user.id, actor_role=ctx.role, emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/activate")
def activate_project(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="activate", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/hold")
def hold_project(business_id: str, project_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="hold", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/complete")
def complete_project(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="complete", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/cancel")
def cancel_project(business_id: str, project_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="cancel", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/archive")
def archive_project(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = ProjectsService.transition_project(db, business_id=ctx.business.id, project_id=project_id, action="archive", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return ProjectsService.serialize_project(db, p)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Budget Revisions
# ----------------------------------------------------------------------
@router.get("/{business_id}/{project_id}/budget-revisions")
def list_budget_revisions(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(ProjectBudgetRevision).where(and_(ProjectBudgetRevision.business_id == ctx.business.id, ProjectBudgetRevision.project_id == project_id)).order_by(desc(ProjectBudgetRevision.version_number))).scalars().all()
    return [{"id": r.id, "version_number": r.version_number, "previous_budget": str(r.previous_budget), "new_budget": str(r.new_budget), "currency": r.currency, "reason": r.reason, "status": r.status, "approved_by": r.approved_by} for r in rows]


@router.post("/{business_id}/{project_id}/budget-revisions", status_code=status.HTTP_201_CREATED)
def submit_budget_revision(business_id: str, project_id: str, payload: BudgetRevisionIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        r = ProjectsService.request_budget_revision(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return {"id": r.id, "version_number": r.version_number, "previous_budget": str(r.previous_budget), "new_budget": str(r.new_budget), "status": r.status}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/budget-revisions/{revision_id}/approve")
def approve_budget_revision(business_id: str, revision_id: str, ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        r = ProjectsService.approve_budget_revision(db, business_id=ctx.business.id, revision_id=revision_id, actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return {"id": r.id, "version_number": r.version_number, "new_budget": str(r.new_budget), "status": r.status}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Milestones, Tasks, Dependencies & Comments
# ----------------------------------------------------------------------
@router.get("/{business_id}/{project_id}/milestones")
def list_milestones(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(ProjectMilestone).where(and_(ProjectMilestone.business_id == ctx.business.id, ProjectMilestone.project_id == project_id)).order_by(asc(ProjectMilestone.due_date))).scalars().all()
    return [{"id": m.id, "title": m.title, "due_date": m.due_date.isoformat(), "status": m.status, "contract_milestone_ref": m.contract_milestone_ref} for m in rows]


@router.post("/{business_id}/{project_id}/milestones", status_code=status.HTTP_201_CREATED)
def create_milestone(business_id: str, project_id: str, payload: MilestoneCreateIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = ProjectsService.create_milestone(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return {"id": m.id, "title": m.title, "due_date": m.due_date.isoformat(), "status": m.status}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/milestones/{milestone_id}")
def update_milestone_status(business_id: str, milestone_id: str, payload: MilestoneStatusIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    m = db.execute(select(ProjectMilestone).where(and_(ProjectMilestone.id == milestone_id, ProjectMilestone.business_id == ctx.business.id))).scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Milestone not found.")
    m.status = payload.status.value
    if m.status == "COMPLETED":
        m.completed_at = datetime.now(UTC)
    db.commit()
    return {"id": m.id, "status": m.status}


@router.get("/{business_id}/{project_id}/tasks")
def list_tasks(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(ProjectTask).where(and_(ProjectTask.business_id == ctx.business.id, ProjectTask.project_id == project_id)).order_by(asc(ProjectTask.created_at))).scalars().all()
    return [_ser_task(t) for t in rows]


@router.post("/{business_id}/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def create_task(business_id: str, project_id: str, payload: TaskCreateIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        t = ProjectsService.create_task(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return _ser_task(t)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/tasks/{task_id}")
def update_task(business_id: str, task_id: str, payload: TaskUpdateIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        t = ProjectsService.update_task(db, business_id=ctx.business.id, task_id=task_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return _ser_task(t)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/tasks/{task_id}/dependencies", status_code=status.HTTP_201_CREATED)
def add_dependency(business_id: str, project_id: str, task_id: str, payload: TaskDependencyIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        dep = ProjectsService.add_task_dependency(db, business_id=ctx.business.id, project_id=project_id, task_id=task_id, depends_on_task_id=payload.depends_on_task_id)
        db.commit()
        return {"id": dep.id, "task_id": dep.task_id, "depends_on_task_id": dep.depends_on_task_id}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/{project_id}/tasks/{task_id}/dependencies")
def list_dependencies(business_id: str, project_id: str, task_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(TaskDependency).where(and_(TaskDependency.project_id == project_id, TaskDependency.task_id == task_id))).scalars().all()
    return [{"id": d.id, "depends_on_task_id": d.depends_on_task_id} for d in rows]


@router.post("/{business_id}/{project_id}/tasks/{task_id}/comments", status_code=status.HTTP_201_CREATED)
def add_task_comment(business_id: str, project_id: str, task_id: str, payload: TaskCommentIn, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    c = TaskComment(organization_id=ctx.organization_id, business_id=ctx.business.id, project_id=project_id, task_id=task_id, author_id=ctx.user.id, body=payload.body.strip(), created_at=datetime.now(UTC))
    db.add(c)
    db.commit()
    return {"id": c.id, "body": c.body, "author_id": c.author_id}


# ----------------------------------------------------------------------
# Resource Allocations
# ----------------------------------------------------------------------
@router.get("/{business_id}/{project_id}/allocations")
def list_allocations(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(ProjectAllocation).where(and_(ProjectAllocation.business_id == ctx.business.id, ProjectAllocation.project_id == project_id))).scalars().all()
    return [{"id": a.id, "employee_id": a.employee_id, "project_role": a.project_role, "start_date": a.start_date.isoformat(), "end_date": a.end_date.isoformat(), "planned_hours": str(a.planned_hours), "allocation_pct": str(a.allocation_pct), "is_active": a.is_active} for a in rows]


@router.post("/{business_id}/{project_id}/allocations", status_code=status.HTTP_201_CREATED)
def create_allocation(business_id: str, project_id: str, payload: AllocationCreateIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProjectsService.create_allocation(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Timesheets
# ----------------------------------------------------------------------
@router.post("/{business_id}/timesheets", status_code=status.HTTP_201_CREATED)
def create_timesheet(business_id: str, payload: TimesheetCreateIn, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        if payload.employee_id and ctx.role.lower() in ("owner", "admin"):
            emp = db.execute(select(Employee).where(and_(Employee.id == payload.employee_id, Employee.business_id == ctx.business.id))).scalar_one_or_none()
        else:
            emp = db.execute(select(Employee).where(and_(Employee.business_id == ctx.business.id, Employee.user_id == ctx.user.id))).scalar_one_or_none()
        if not emp:
            raise ProjectsNotFoundError("No matching employee found.")
        ts = ProjectsService.create_timesheet(db, business_id=ctx.business.id, emp=emp, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return _ser_ts(ts)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/timesheets/{ts_id}/submit")
def submit_timesheet(business_id: str, ts_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        ts = ProjectsService.transition_timesheet(db, business_id=ctx.business.id, ts_id=ts_id, action="submit", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_ts(ts)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/timesheets/{ts_id}/approve")
def approve_timesheet(business_id: str, ts_id: str, payload: TimesheetApproveIn = Body(default_factory=TimesheetApproveIn), ctx: FinanceAuthContext = Depends(require_permission("projects.timesheets.approve")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        ts = ProjectsService.transition_timesheet(db, business_id=ctx.business.id, ts_id=ts_id, action="approve", actor_id=ctx.user.id, actor_role=ctx.role, hourly_cost_rate=payload.hourly_cost_rate, emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason)
        db.commit()
        return _ser_ts(ts)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/timesheets/{ts_id}/reject")
def reject_timesheet(business_id: str, ts_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("projects.timesheets.approve")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        ts = ProjectsService.transition_timesheet(db, business_id=ctx.business.id, ts_id=ts_id, action="reject", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_ts(ts)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/timesheets/{ts_id}/lock")
def lock_timesheet(business_id: str, ts_id: str, ctx: FinanceAuthContext = Depends(require_permission("projects.timesheets.submit")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        ts = ProjectsService.transition_timesheet(db, business_id=ctx.business.id, ts_id=ts_id, action="lock", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_ts(ts)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/timesheets/{ts_id}/amend", status_code=status.HTTP_201_CREATED)
def amend_timesheet(business_id: str, ts_id: str, payload: TimesheetAmendIn, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        ts = ProjectsService.amend_timesheet(db, business_id=ctx.business.id, ts_id=ts_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return _ser_ts(ts)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Costs, Procurement/Inventory Sync, Documents & Activity
# ----------------------------------------------------------------------
@router.get("/{business_id}/{project_id}/costs/summary")
def get_cost_summary(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ProjectsService.get_cost_summary(db, business_id=ctx.business.id, project_id=project_id)
    except Exception as exc:
        raise _err(exc) from exc


@router.get("/{business_id}/{project_id}/costs")
def list_cost_entries(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(ProjectCostEntry).where(and_(ProjectCostEntry.business_id == ctx.business.id, ProjectCostEntry.project_id == project_id)).order_by(desc(ProjectCostEntry.entry_date))).scalars().all()
    return [{"id": e.id, "category": e.category, "cost_stage": e.cost_stage, "source_type": e.source_type, "source_id": e.source_id, "entry_date": e.entry_date.isoformat(), "amount": str(e.amount), "currency": e.currency, "description": e.description, "gl_posted": e.gl_posted} for e in rows]


@router.post("/{business_id}/{project_id}/costs", status_code=status.HTTP_201_CREATED)
def add_manual_cost(business_id: str, project_id: str, payload: ManualCostIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        e = ProjectsService.add_manual_cost(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return {"id": e.id, "category": e.category, "cost_stage": e.cost_stage, "amount": str(e.amount), "gl_posted": e.gl_posted}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/costs/sync-procurement")
def sync_procurement_costs(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        res = ProjectsService.sync_procurement_costs(db, business_id=ctx.business.id, project_id=project_id, actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/costs/link-inventory", status_code=status.HTTP_201_CREATED)
def link_inventory_cost(business_id: str, project_id: str, payload: LinkInventoryCostIn, ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        e = ProjectsService.link_inventory_cost(db, business_id=ctx.business.id, project_id=project_id, movement_id=payload.inventory_movement_id, task_id=payload.task_id, description=payload.description, actor_id=ctx.user.id)
        db.commit()
        return {"id": e.id, "category": e.category, "amount": str(e.amount), "gl_posted": e.gl_posted}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/{project_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_project_document(business_id: str, project_id: str, file: UploadFile = File(...), ctx: FinanceAuthContext = Depends(require_permission("projects.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        doc = ProjectsService.save_document(db, business_id=ctx.business.id, project_id=project_id, filename=file.filename or "doc.pdf", content_type=file.content_type or "application/octet-stream", data=await file.read(), actor_id=ctx.user.id)
        db.commit()
        return {"id": doc.id, "original_filename": doc.original_filename, "sha256_hash": doc.sha256_hash}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/documents/{doc_id}")
def download_project_document(business_id: str, doc_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> FileResponse:
    doc = db.execute(select(ProjectDocument).where(and_(ProjectDocument.id == doc_id, ProjectDocument.business_id == ctx.business.id))).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
    fp = (base / doc.storage_key).resolve()
    if not fp.is_relative_to(base) or not fp.exists():
        raise HTTPException(status_code=404, detail="Document file unavailable.")
    return FileResponse(path=str(fp), filename=doc.original_filename, media_type="application/octet-stream", headers={"X-Content-Type-Options": "nosniff"})


@router.get("/{business_id}/{project_id}/activity")
def list_activity(business_id: str, project_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(ProjectActivityEvent).where(and_(ProjectActivityEvent.business_id == ctx.business.id, ProjectActivityEvent.project_id == project_id)).order_by(desc(ProjectActivityEvent.created_at))).scalars().all()
    return [{"id": a.id, "event_type": a.event_type, "summary": a.summary, "actor_id": a.actor_id, "created_at": a.created_at.isoformat()} for a in rows]
