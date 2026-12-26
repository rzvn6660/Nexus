"""WP-45 Service: Projects, Tasks, Milestones, Allocations, Timesheets & Cost Ledger.

Reuses:
- WP-41 (`CrmContract`, `CrmCustomer`) — zero automatic revenue recognition.
- WP-42 (`PurchaseRequest`, `ProcurementPoLink`, `PurchaseOrder`, `GoodsReceiptNote`, `VendorBill`).
- WP-43 (`InventoryMovement`).
- WP-44 (`Employee`, `Department`, `AttendanceRecord`).
- `MakerCheckerService.assert_can_approve` & `record_financial_audit_event`.
- ZERO real GL postings, ZERO payments, ZERO HR salary exposure.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, asc, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.crm import CrmContract
from app.models.finance.commercial import GoodsReceiptNote, PurchaseOrder
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.payables import VendorBill
from app.models.hr import AttendanceRecord, Employee
from app.models.procurement import ProcurementPoLink, PurchaseRequest
from app.models.projects import (
    CostCategory,
    CostStage,
    MilestoneStatus,
    Project,
    ProjectActivityEvent,
    ProjectAllocation,
    ProjectBudgetRevision,
    ProjectCostEntry,
    ProjectDocument,
    ProjectMilestone,
    ProjectStatus,
    ProjectTask,
    TaskDependency,
    TaskStatus,
    TimesheetEntry,
    TimesheetStatus,
)
from app.schemas.projects import (
    AllocationCreateIn,
    BudgetRevisionIn,
    ManualCostIn,
    MilestoneCreateIn,
    ProjectCreateIn,
    ProjectFromContractIn,
    ProjectsBiSummaryOut,
    ProjectUpdateIn,
    TaskCreateIn,
    TaskUpdateIn,
    TimesheetAmendIn,
    TimesheetCreateIn,
)
from app.security import sanitize_filename
from app.services.finance.maker_checker_service import (
    record_financial_audit_event,
)

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")
ZERO = Decimal(0)
ACTIVE_TS_STATUSES = (
    TimesheetStatus.DRAFT.value,
    TimesheetStatus.SUBMITTED.value,
    TimesheetStatus.APPROVED.value,
    TimesheetStatus.LOCKED.value,
)
ALLOWED_DOC_EXTS = frozenset({".pdf", ".docx", ".doc", ".txt", ".md", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"})
MAX_DOC_BYTES = 15 * 1024 * 1024


class ProjectsError(ValueError):
    """Domain validation or workflow state error."""


class ProjectsNotFoundError(LookupError):
    """Entity not found within business scope."""


class ProjectsConflictError(ValueError):
    """Duplicate record conflict."""


class ProjectsForbiddenError(PermissionError):
    """Access or role restriction denied."""


def _q4(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q4, rounding=ROUND_HALF_UP)


def _q2(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q2, rounding=ROUND_HALF_UP)


class ProjectsService:
    """Service layer implementing WP-45 end-to-end project management and cost tracking."""

    @staticmethod
    def _log_activity(db: Session, prj: Project, event_type: str, summary: str, actor_id: str, meta: dict[str, Any] | None = None) -> None:
        db.add(
            ProjectActivityEvent(
                organization_id=prj.organization_id,
                business_id=prj.business_id,
                project_id=prj.id,
                event_type=event_type,
                summary=summary[:500],
                metadata_json=meta or {},
                actor_id=actor_id,
                created_at=datetime.now(UTC),
            )
        )

    @classmethod
    def get_project(cls, db: Session, business_id: str, project_id: str, *, actor_role: str | None = None) -> Project:
        prj = db.execute(select(Project).where(and_(Project.id == project_id, Project.business_id == business_id))).scalar_one_or_none()
        if not prj:
            raise ProjectsNotFoundError("Project not found in this business.")
        if prj.is_restricted and actor_role and actor_role.lower() not in ("owner", "admin"):
            raise ProjectsForbiddenError("Restricted project access requires owner or admin authorization.")
        return prj

    @classmethod
    def compute_project_progress(cls, db: Session, project_id: str) -> Decimal:
        """Explicit honest progress: estimated-hours weighted mean, else simple mean of non-cancelled tasks."""
        tasks = list(
            db.execute(
                select(ProjectTask).where(
                    and_(ProjectTask.project_id == project_id, ProjectTask.status != TaskStatus.CANCELLED.value)
                )
            ).scalars().all()
        )
        if not tasks:
            return Decimal("0.00")
        tot_est = sum((_q2(t.estimated_hours) for t in tasks), ZERO)
        if tot_est > 0:
            weighted = sum((_q2(t.estimated_hours) * _q2(t.progress_pct) for t in tasks), ZERO)
            return _q2(weighted / tot_est)
        return _q2(sum((_q2(t.progress_pct) for t in tasks), ZERO) / Decimal(len(tasks)))

    @classmethod
    def serialize_project(cls, db: Session, p: Project) -> dict[str, Any]:
        prog = cls.compute_project_progress(db, p.id)
        return {
            "id": p.id,
            "project_code": p.project_code,
            "name": p.name,
            "description": p.description,
            "objectives": p.objectives,
            "customer_id": p.customer_id,
            "contract_id": p.contract_id,
            "project_manager_employee_id": p.project_manager_employee_id,
            "department_id": p.department_id,
            "team_id": p.team_id,
            "cost_center": p.cost_center,
            "classification": p.classification,
            "priority": p.priority,
            "status": p.status,
            "planned_start_date": p.planned_start_date.isoformat(),
            "planned_end_date": p.planned_end_date.isoformat(),
            "actual_completion_date": p.actual_completion_date.isoformat() if p.actual_completion_date else None,
            "budget_amount": str(_q4(p.budget_amount)),
            "budget_warning_pct": str(_q2(p.budget_warning_pct)),
            "currency": p.currency,
            "progress_pct": str(prog),
            "is_restricted": p.is_restricted,
            "is_archived": p.is_archived,
            "approved_by": p.approved_by,
            "hold_reason": p.hold_reason,
            "cancellation_reason": p.cancellation_reason,
        }

    # ------------------------------------------------------------------
    # Projects Lifecycle
    # ------------------------------------------------------------------
    @classmethod
    def create_project(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: ProjectCreateIn,
    ) -> Project:
        if db.execute(select(Project.id).where(and_(Project.business_id == business_id, Project.project_code == payload.project_code))).scalar_one_or_none():
            raise ProjectsConflictError(f"Project code '{payload.project_code}' already exists.")
        prj = Project(
            organization_id=organization_id, business_id=business_id,
            project_code=payload.project_code, name=payload.name.strip(),
            description=payload.description, objectives=payload.objectives,
            customer_id=payload.customer_id, contract_id=payload.contract_id,
            project_manager_employee_id=payload.project_manager_employee_id,
            department_id=payload.department_id, team_id=payload.team_id,
            cost_center=payload.cost_center, classification=payload.classification.value,
            priority=payload.priority.value, status=ProjectStatus.DRAFT.value,
            planned_start_date=payload.planned_start_date, planned_end_date=payload.planned_end_date,
            budget_amount=_q4(payload.budget_amount), budget_warning_pct=_q2(payload.budget_warning_pct),
            currency=payload.currency.upper(), is_restricted=payload.is_restricted,
            created_by=actor_id,
        )
        db.add(prj)
        db.flush()
        cls._log_activity(db, prj, "PROJECT_CREATED", f"Created project {prj.project_code}", actor_id)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PRJ_CREATED", target_entity="Project", target_id=prj.id,
            change_summary={"project_code": prj.project_code, "currency": prj.currency, "gl_posted": False},
        )
        return prj

    @classmethod
    def create_from_contract(
        cls, db: Session, *, organization_id: str, business_id: str,
        contract_id: str, actor_id: str, actor_role: str, payload: ProjectFromContractIn,
    ) -> Project:
        ct = db.execute(select(CrmContract).where(and_(CrmContract.id == contract_id, CrmContract.business_id == business_id))).scalar_one_or_none()
        if not ct:
            raise ProjectsNotFoundError("Contract not found in this business.")
        if ct.status not in ("APPROVED", "ACTIVE"):
            raise ProjectsError(f"Only APPROVED or ACTIVE contracts can create a project (got {ct.status}).")
        p_in = ProjectCreateIn(
            project_code=payload.project_code,
            name=payload.name or ct.title,
            description=f"Delivery project linked to contract {ct.contract_number} (zero automatic revenue recognition).",
            customer_id=ct.customer_id,
            contract_id=ct.id,
            project_manager_employee_id=payload.project_manager_employee_id,
            department_id=payload.department_id,
            cost_center=payload.cost_center,
            classification="CLIENT",
            planned_start_date=payload.planned_start_date or ct.start_date,
            planned_end_date=payload.planned_end_date or ct.end_date,
            budget_amount=payload.budget_amount,
            currency=ct.currency,
        )
        return cls.create_project(db, organization_id=organization_id, business_id=business_id, actor_id=actor_id, actor_role=actor_role, payload=p_in)

    @classmethod
    def update_project(cls, db: Session, *, business_id: str, project_id: str, actor_id: str, payload: ProjectUpdateIn) -> Project:
        prj = cls.get_project(db, business_id, project_id)
        data = payload.model_dump(exclude_unset=True)
        for k, v in data.items():
            setattr(prj, k, v.value if hasattr(v, "value") else v)
        if prj.planned_end_date < prj.planned_start_date:
            raise ProjectsError("planned_end_date must be on or after planned_start_date.")
        cls._log_activity(db, prj, "PROJECT_UPDATED", f"Updated fields: {', '.join(sorted(data.keys()))}", actor_id)
        db.flush()
        return prj

    @classmethod
    def transition_project(
        cls, db: Session, *, business_id: str, project_id: str, action: str,
        actor_id: str, actor_role: str, reason: str | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> Project:
        prj = cls.get_project(db, business_id, project_id)
        now = datetime.now(UTC)
        allowed = {
            "plan": ((ProjectStatus.DRAFT.value,), ProjectStatus.PLANNING.value),
            "activate": ((ProjectStatus.APPROVED.value, ProjectStatus.ON_HOLD.value), ProjectStatus.ACTIVE.value),
            "hold": ((ProjectStatus.ACTIVE.value, ProjectStatus.PLANNING.value), ProjectStatus.ON_HOLD.value),
            "complete": ((ProjectStatus.ACTIVE.value,), ProjectStatus.COMPLETED.value),
            "cancel": ((ProjectStatus.DRAFT.value, ProjectStatus.PLANNING.value, ProjectStatus.APPROVED.value, ProjectStatus.ACTIVE.value, ProjectStatus.ON_HOLD.value), ProjectStatus.CANCELLED.value),
            "archive": ((ProjectStatus.COMPLETED.value, ProjectStatus.CANCELLED.value), prj.status),
        }
        if action == "approve":
            if prj.status not in (ProjectStatus.DRAFT.value, ProjectStatus.PLANNING.value):
                raise ProjectsError(f"Cannot approve project in '{prj.status}'.")
            if _from_universal_engine:
                is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=prj.organization_id,
                    module="PROJECTS", entity_type="PROJECT_ACTIVATION", entity_id=prj.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=prj.created_by, record_description=f"Project {prj.project_code}",
                    target_entity="Project", amount=prj.budget_amount, currency=prj.currency,
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=ProjectsError,
                )
            if not fully_approved:
                cls._log_activity(db, prj, "PROJECT_APPROVAL_STAGE_ADVANCED", f"Approval stage advanced ({apv_id})", actor_id)
                db.flush()
                return prj
            prj.status = ProjectStatus.APPROVED.value
            prj.approved_by = actor_id
            prj.approved_at = now
            prj.is_self_approved = is_self
        elif action in allowed:
            valid_from, target = allowed[action]
            if prj.status not in valid_from:
                raise ProjectsError(f"Cannot execute '{action}' from status '{prj.status}'.")
            if action == "cancel" and not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PROJECT_ACTIVATION", entity_id=prj.id,
                    action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProjectsError,
                )
            prj.status = target
            if action == "hold":
                prj.hold_reason = (reason or "").strip()
            elif action == "cancel":
                prj.cancellation_reason = (reason or "").strip()
            elif action == "complete":
                prj.actual_completion_date = now.date()
            elif action == "archive":
                prj.is_archived = True
        else:
            raise ProjectsError(f"Unsupported project action '{action}'.")
        cls._log_activity(db, prj, f"PROJECT_{action.upper()}", f"Status -> {prj.status}", actor_id, {"reason": reason})
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"PRJ_{action.upper()}", target_entity="Project", target_id=prj.id,
            change_summary={"project_code": prj.project_code, "status": prj.status},
            rationale=reason,
        )
        db.flush()
        return prj

    @classmethod
    def request_budget_revision(
        cls, db: Session, *, business_id: str, project_id: str, actor_id: str, payload: BudgetRevisionIn
    ) -> ProjectBudgetRevision:
        prj = cls.get_project(db, business_id, project_id)
        prev_ver = db.execute(select(func.coalesce(func.max(ProjectBudgetRevision.version_number), 0)).where(ProjectBudgetRevision.project_id == prj.id)).scalar_one()
        rev = ProjectBudgetRevision(
            organization_id=prj.organization_id, business_id=business_id, project_id=prj.id,
            version_number=int(prev_ver) + 1, previous_budget=_q4(prj.budget_amount),
            new_budget=_q4(payload.new_budget), currency=prj.currency,
            reason=payload.reason.strip(), status="SUBMITTED", requested_by=actor_id,
        )
        db.add(rev)
        cls._log_activity(db, prj, "BUDGET_REVISION_SUBMITTED", f"Proposed budget v{rev.version_number}", actor_id)
        db.flush()
        return rev

    @classmethod
    def approve_budget_revision(
        cls, db: Session, *, business_id: str, revision_id: str, actor_id: str, actor_role: str,
        _from_universal_engine: bool = False,
    ) -> ProjectBudgetRevision:
        rev = db.execute(select(ProjectBudgetRevision).where(and_(ProjectBudgetRevision.id == revision_id, ProjectBudgetRevision.business_id == business_id))).scalar_one_or_none()
        if not rev:
            raise ProjectsNotFoundError("Budget revision not found.")
        if rev.status != "SUBMITTED":
            raise ProjectsError("Budget revision already decided.")
        if _from_universal_engine:
            fully_approved, apv_id = True, None
        else:
            from app.services.approval_module_bridge import authorize_and_record_module_approval

            _, fully_approved, apv_id = authorize_and_record_module_approval(
                db, business_id=business_id, organization_id=rev.organization_id,
                module="PROJECTS", entity_type="PROJECT_BUDGET", entity_id=rev.id,
                actor_id=actor_id, actor_role=actor_role,
                record_created_by=rev.requested_by, record_description=f"BudgetRevision v{rev.version_number}",
                target_entity="ProjectBudgetRevision", amount=rev.new_budget, currency=rev.currency,
                error_cls=ProjectsError,
            )
        if not fully_approved:
            record_financial_audit_event(
                db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                event_category="PRJ_BUDGET_STAGE_ADVANCED", target_entity="ProjectBudgetRevision",
                target_id=rev.id, change_summary={"approval_instance_id": apv_id, "status": rev.status},
            )
            db.flush()
            return rev
        prj = cls.get_project(db, business_id, rev.project_id)
        prj.budget_amount = _q4(rev.new_budget)
        rev.status = "APPROVED"
        rev.approved_by = actor_id
        rev.approved_at = datetime.now(UTC)
        cls._log_activity(db, prj, "BUDGET_REVISION_APPROVED", f"Approved budget v{rev.version_number}", actor_id)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PRJ_BUDGET_APPROVED", target_entity="ProjectBudgetRevision", target_id=rev.id,
            change_summary={"project_code": prj.project_code, "version": rev.version_number},
        )
        db.flush()
        return rev

    # ------------------------------------------------------------------
    # Milestones, Tasks & Circular-Dependency Detection
    # ------------------------------------------------------------------
    @classmethod
    def create_milestone(cls, db: Session, *, business_id: str, project_id: str, actor_id: str, payload: MilestoneCreateIn) -> ProjectMilestone:
        prj = cls.get_project(db, business_id, project_id)
        ms = ProjectMilestone(
            organization_id=prj.organization_id, business_id=business_id, project_id=prj.id,
            title=payload.title.strip(), description=payload.description,
            due_date=payload.due_date, status=MilestoneStatus.OPEN.value,
            contract_milestone_ref=payload.contract_milestone_ref,
        )
        db.add(ms)
        cls._log_activity(db, prj, "MILESTONE_CREATED", f"Milestone: {ms.title}", actor_id)
        db.flush()
        return ms

    @classmethod
    def create_task(cls, db: Session, *, business_id: str, project_id: str, actor_id: str, payload: TaskCreateIn) -> ProjectTask:
        prj = cls.get_project(db, business_id, project_id)
        t = ProjectTask(
            organization_id=prj.organization_id, business_id=business_id, project_id=prj.id,
            milestone_id=payload.milestone_id, title=payload.title.strip(), description=payload.description,
            owner_employee_id=payload.owner_employee_id, assigned_employee_id=payload.assigned_employee_id,
            priority=payload.priority.value, status=TaskStatus.TODO.value,
            start_date=payload.start_date, due_date=payload.due_date,
            estimated_hours=_q2(payload.estimated_hours), actual_hours=ZERO, progress_pct=ZERO,
        )
        db.add(t)
        cls._log_activity(db, prj, "TASK_CREATED", f"Task: {t.title}", actor_id)
        db.flush()
        return t

    @classmethod
    def update_task(cls, db: Session, *, business_id: str, task_id: str, actor_id: str, payload: TaskUpdateIn) -> ProjectTask:
        t = db.execute(select(ProjectTask).where(and_(ProjectTask.id == task_id, ProjectTask.business_id == business_id))).scalar_one_or_none()
        if not t:
            raise ProjectsNotFoundError("Task not found.")
        data = payload.model_dump(exclude_unset=True)
        for k, v in data.items():
            setattr(t, k, v.value if hasattr(v, "value") else v)
        if data.get("status") == TaskStatus.DONE and "progress_pct" not in data:
            t.progress_pct = Decimal("100.00")
        db.flush()
        return t

    @classmethod
    def add_task_dependency(cls, db: Session, *, business_id: str, project_id: str, task_id: str, depends_on_task_id: str) -> TaskDependency:
        cls.get_project(db, business_id, project_id)
        if task_id == depends_on_task_id:
            raise ProjectsError("A task cannot depend on itself.")
        t1 = db.execute(select(ProjectTask).where(and_(ProjectTask.id == task_id, ProjectTask.project_id == project_id))).scalar_one_or_none()
        t2 = db.execute(select(ProjectTask).where(and_(ProjectTask.id == depends_on_task_id, ProjectTask.project_id == project_id))).scalar_one_or_none()
        if not t1 or not t2:
            raise ProjectsNotFoundError("Both tasks must exist in the same project.")
        if db.execute(select(TaskDependency.id).where(and_(TaskDependency.task_id == task_id, TaskDependency.depends_on_task_id == depends_on_task_id))).scalar_one_or_none():
            raise ProjectsConflictError("Task dependency already exists.")
        # Build adjacency map and DFS from depends_on_task_id to ensure task_id is NOT reachable (no cycle!)
        deps = list(db.execute(select(TaskDependency).where(TaskDependency.project_id == project_id)).scalars().all())
        graph: dict[str, list[str]] = {}
        for d in deps:
            graph.setdefault(d.task_id, []).append(d.depends_on_task_id)
        stack = [depends_on_task_id]
        visited: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == task_id:
                raise ProjectsError("Circular task dependency detected and blocked.")
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(graph.get(cur, []))
        dep = TaskDependency(project_id=project_id, task_id=task_id, depends_on_task_id=depends_on_task_id)
        db.add(dep)
        db.flush()
        return dep

    # ------------------------------------------------------------------
    # Resource Allocations (HR linked, conflict warnings, NO salary exposure!)
    # ------------------------------------------------------------------
    @classmethod
    def create_allocation(cls, db: Session, *, business_id: str, project_id: str, actor_id: str, payload: AllocationCreateIn) -> dict[str, Any]:
        prj = cls.get_project(db, business_id, project_id)
        emp = db.execute(select(Employee).where(and_(Employee.id == payload.employee_id, Employee.business_id == business_id))).scalar_one_or_none()
        if not emp:
            raise ProjectsNotFoundError("Employee not found in this business.")
        overlaps = list(
            db.execute(
                select(ProjectAllocation).where(
                    and_(
                        ProjectAllocation.business_id == business_id,
                        ProjectAllocation.employee_id == emp.id,
                        ProjectAllocation.is_active.is_(True),
                        ProjectAllocation.start_date <= payload.end_date,
                        ProjectAllocation.end_date >= payload.start_date,
                    )
                )
            ).scalars().all()
        )
        existing_pct = sum((_q2(o.allocation_pct) for o in overlaps), ZERO)
        total_pct = _q2(existing_pct + _q2(payload.allocation_pct))
        alloc = ProjectAllocation(
            organization_id=prj.organization_id, business_id=business_id, project_id=prj.id,
            employee_id=emp.id, project_role=payload.project_role.upper(),
            start_date=payload.start_date, end_date=payload.end_date,
            planned_hours=_q2(payload.planned_hours), allocation_pct=_q2(payload.allocation_pct),
            notes=payload.notes,
        )
        db.add(alloc)
        cls._log_activity(db, prj, "RESOURCE_ALLOCATED", f"Allocated {emp.employee_number} ({alloc.allocation_pct}%)", actor_id)
        db.flush()
        return {
            "id": alloc.id,
            "project_id": alloc.project_id,
            "employee_id": alloc.employee_id,
            "project_role": alloc.project_role,
            "start_date": alloc.start_date.isoformat(),
            "end_date": alloc.end_date.isoformat(),
            "planned_hours": str(alloc.planned_hours),
            "allocation_pct": str(alloc.allocation_pct),
            "total_overlapping_pct": str(total_pct),
            "conflict_warning": total_pct > Decimal("100.00"),
        }

    # ------------------------------------------------------------------
    # Timesheets (Maker/Checker, No Self-Approval, Deduplicated Cost Sync!)
    # ------------------------------------------------------------------
    @classmethod
    def create_timesheet(cls, db: Session, *, business_id: str, emp: Employee, actor_id: str, payload: TimesheetCreateIn) -> TimesheetEntry:
        prj = cls.get_project(db, business_id, payload.project_id)
        if payload.task_id:
            t = db.execute(select(ProjectTask).where(and_(ProjectTask.id == payload.task_id, ProjectTask.project_id == prj.id))).scalar_one_or_none()
            if not t:
                raise ProjectsNotFoundError("Task not found in this project.")
        if payload.attendance_record_id:
            att = db.execute(select(AttendanceRecord).where(and_(AttendanceRecord.id == payload.attendance_record_id, AttendanceRecord.business_id == business_id, AttendanceRecord.employee_id == emp.id))).scalar_one_or_none()
            if not att:
                raise ProjectsNotFoundError("Linked attendance record not found for employee.")
        dup = db.execute(
            select(TimesheetEntry.id).where(
                and_(
                    TimesheetEntry.business_id == business_id,
                    TimesheetEntry.employee_id == emp.id,
                    TimesheetEntry.project_id == prj.id,
                    TimesheetEntry.task_id == payload.task_id,
                    TimesheetEntry.work_date == payload.work_date,
                    TimesheetEntry.status.in_(ACTIVE_TS_STATUSES),
                )
            )
        ).scalar_one_or_none()
        if dup:
            raise ProjectsConflictError("Duplicate timesheet entry already exists for this employee, project, task, and date.")
        ts = TimesheetEntry(
            organization_id=prj.organization_id, business_id=business_id,
            project_id=prj.id, task_id=payload.task_id, employee_id=emp.id,
            attendance_record_id=payload.attendance_record_id,
            work_date=payload.work_date, hours=_q2(payload.hours),
            description=payload.description.strip(), is_billable=payload.is_billable,
            cost_center=payload.cost_center or prj.cost_center,
            status=TimesheetStatus.DRAFT.value, created_by=actor_id,
        )
        db.add(ts)
        db.flush()
        return ts

    @classmethod
    def amend_timesheet(cls, db: Session, *, business_id: str, ts_id: str, actor_id: str, payload: TimesheetAmendIn) -> TimesheetEntry:
        orig = db.execute(select(TimesheetEntry).where(and_(TimesheetEntry.id == ts_id, TimesheetEntry.business_id == business_id))).scalar_one_or_none()
        if not orig:
            raise ProjectsNotFoundError("Timesheet entry not found.")
        if orig.status == TimesheetStatus.LOCKED.value:
            raise ProjectsError("Locked timesheet cannot be amended.")
        amended = TimesheetEntry(
            organization_id=orig.organization_id, business_id=business_id,
            project_id=orig.project_id, task_id=orig.task_id, employee_id=orig.employee_id,
            attendance_record_id=orig.attendance_record_id, work_date=orig.work_date,
            hours=_q2(payload.hours), description=payload.description.strip(),
            is_billable=payload.is_billable, cost_center=orig.cost_center,
            status=TimesheetStatus.SUBMITTED.value, amendment_of_id=orig.id,
            created_by=actor_id, submitted_at=datetime.now(UTC),
        )
        db.add(amended)
        db.flush()
        return amended

    @classmethod
    def transition_timesheet(
        cls, db: Session, *, business_id: str, ts_id: str, action: str,
        actor_id: str, actor_role: str, reason: str | None = None,
        hourly_cost_rate: Decimal | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> TimesheetEntry:
        ts = db.execute(select(TimesheetEntry).where(and_(TimesheetEntry.id == ts_id, TimesheetEntry.business_id == business_id))).scalar_one_or_none()
        if not ts:
            raise ProjectsNotFoundError("Timesheet entry not found.")
        now = datetime.now(UTC)
        if action == "submit":
            if ts.status != TimesheetStatus.DRAFT.value:
                raise ProjectsError(f"Only DRAFT timesheets can be submitted (got {ts.status}).")
            ts.status = TimesheetStatus.SUBMITTED.value
            ts.submitted_at = now
        elif action == "approve":
            if ts.status != TimesheetStatus.SUBMITTED.value:
                raise ProjectsError(f"Only SUBMITTED timesheets can be approved (got {ts.status}).")
            if _from_universal_engine:
                is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                ts_amt = (
                    (Decimal(str(ts.hours)) * Decimal(str(ts.hourly_cost_rate))).quantize(Decimal("0.0001"))
                    if ts.hourly_cost_rate is not None
                    else None
                )
                is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=ts.organization_id,
                    module="PROJECTS", entity_type="TIMESHEET", entity_id=ts.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=ts.created_by, record_description=f"Timesheet {ts.id}",
                    target_entity="TimesheetEntry", amount=ts_amt,
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=ProjectsError,
                )
            if not fully_approved:
                record_financial_audit_event(
                    db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                    event_category="PRJ_TIMESHEET_STAGE_ADVANCED", target_entity="TimesheetEntry",
                    target_id=ts.id, change_summary={"approval_instance_id": apv_id, "status": ts.status},
                )
                db.flush()
                return ts
            ts.status = TimesheetStatus.APPROVED.value
            ts.reviewed_by = actor_id
            ts.reviewed_at = now
            ts.is_self_approved = is_self
            if hourly_cost_rate is not None:
                ts.hourly_cost_rate = _q4(hourly_cost_rate)
            # Update task actual_hours
            if ts.task_id:
                task = db.get(ProjectTask, ts.task_id)
                if task:
                    task.actual_hours = _q2(task.actual_hours + _q2(ts.hours))
            # Create deduplicated operational LABOR cost entry only if explicit hourly_cost_rate supplied
            if ts.hourly_cost_rate is not None:
                prj = cls.get_project(db, business_id, ts.project_id)
                existing_cost = db.execute(
                    select(ProjectCostEntry.id).where(
                        and_(
                            ProjectCostEntry.business_id == business_id,
                            ProjectCostEntry.project_id == prj.id,
                            ProjectCostEntry.source_type == "TIMESHEET",
                            ProjectCostEntry.source_id == ts.id,
                            ProjectCostEntry.cost_stage == CostStage.ACTUAL.value,
                        )
                    )
                ).scalar_one_or_none()
                if not existing_cost:
                    amt = _q4(_q4(ts.hours) * _q4(ts.hourly_cost_rate))
                    db.add(ProjectCostEntry(
                        organization_id=prj.organization_id, business_id=business_id,
                        project_id=prj.id, task_id=ts.task_id, department_id=prj.department_id,
                        cost_center=ts.cost_center, category=CostCategory.LABOR.value,
                        cost_stage=CostStage.ACTUAL.value, source_type="TIMESHEET", source_id=ts.id,
                        entry_date=ts.work_date, amount=amt, currency=prj.currency,
                        description=f"Approved timesheet ({ts.hours}h)", gl_posted=False, created_by=actor_id,
                    ))
        elif action == "reject":
            if ts.status != TimesheetStatus.SUBMITTED.value:
                raise ProjectsError("Only SUBMITTED timesheets can be rejected.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="TIMESHEET", entity_id=ts.id,
                    action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProjectsError,
                )
            ts.status = TimesheetStatus.REJECTED.value
            ts.rejection_reason = (reason or "").strip()
            ts.reviewed_by = actor_id
            ts.reviewed_at = now
        elif action == "lock":
            if ts.status != TimesheetStatus.APPROVED.value:
                raise ProjectsError("Only APPROVED timesheets can be locked.")
            ts.status = TimesheetStatus.LOCKED.value
        else:
            raise ProjectsError(f"Unsupported timesheet action '{action}'.")
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"PRJ_TS_{action.upper()}", target_entity="TimesheetEntry", target_id=ts.id,
            change_summary={"project_id": ts.project_id, "hours": str(ts.hours), "status": ts.status, "gl_posted": False},
            rationale=reason,
        )
        db.flush()
        return ts

    # ------------------------------------------------------------------
    # Cost Ledger Integration (Deduplicated, Non-GL!)
    # ------------------------------------------------------------------
    @classmethod
    def _add_cost_if_new(
        cls, db: Session, *, prj: Project, category: str, cost_stage: str,
        source_type: str, source_id: str, entry_date: date, amount: Decimal,
        currency: str, description: str, actor_id: str, task_id: str | None = None,
        milestone_id: str | None = None,
    ) -> bool:
        exists = db.execute(
            select(ProjectCostEntry.id).where(
                and_(
                    ProjectCostEntry.business_id == prj.business_id,
                    ProjectCostEntry.project_id == prj.id,
                    ProjectCostEntry.source_type == source_type,
                    ProjectCostEntry.source_id == source_id,
                    ProjectCostEntry.cost_stage == cost_stage,
                )
            )
        ).scalar_one_or_none()
        if exists:
            return False
        db.add(ProjectCostEntry(
            organization_id=prj.organization_id, business_id=prj.business_id,
            project_id=prj.id, task_id=task_id, milestone_id=milestone_id,
            department_id=prj.department_id, cost_center=prj.cost_center,
            category=category, cost_stage=cost_stage,
            source_type=source_type, source_id=source_id,
            entry_date=entry_date, amount=_q4(amount), currency=currency.upper(),
            description=description[:255], gl_posted=False, created_by=actor_id,
        ))
        return True

    @classmethod
    def add_manual_cost(cls, db: Session, *, business_id: str, project_id: str, actor_id: str, payload: ManualCostIn) -> ProjectCostEntry:
        prj = cls.get_project(db, business_id, project_id)
        added = cls._add_cost_if_new(
            db, prj=prj, category=payload.category.value, cost_stage=payload.cost_stage.value,
            source_type=payload.source_type.upper(), source_id=payload.source_id,
            entry_date=payload.entry_date, amount=payload.amount, currency=payload.currency,
            description=payload.description, actor_id=actor_id,
            task_id=payload.task_id, milestone_id=payload.milestone_id,
        )
        if not added:
            raise ProjectsConflictError(f"Cost entry already exists for {payload.source_type}:{payload.source_id} ({payload.cost_stage.value}).")
        db.flush()
        return db.execute(
            select(ProjectCostEntry).where(
                and_(ProjectCostEntry.project_id == prj.id, ProjectCostEntry.source_type == payload.source_type.upper(), ProjectCostEntry.source_id == payload.source_id, ProjectCostEntry.cost_stage == payload.cost_stage.value)
            )
        ).scalar_one()

    @classmethod
    def sync_procurement_costs(cls, db: Session, *, business_id: str, project_id: str, actor_id: str, actor_role: str) -> dict[str, Any]:
        """Idempotently pull PO commitments and GRN actuals linked via `PurchaseRequest.project_ref == project_code`."""
        prj = cls.get_project(db, business_id, project_id)
        prs = list(db.execute(select(PurchaseRequest).where(and_(PurchaseRequest.business_id == business_id, PurchaseRequest.project_ref == prj.project_code))).scalars().all())
        pr_ids = [p.id for p in prs]
        links = list(db.execute(select(ProcurementPoLink).where(and_(ProcurementPoLink.business_id == business_id, ProcurementPoLink.purchase_request_id.in_(pr_ids)))).scalars().all()) if pr_ids else []
        po_added = grn_added = 0
        for lk in links:
            po = db.get(PurchaseOrder, lk.purchase_order_id)
            if not po:
                continue
            if lk.workflow_status in ("APPROVED", "ISSUED", "PARTIALLY_RECEIVED", "RECEIVED", "CLOSED") and cls._add_cost_if_new(
                db, prj=prj, category=CostCategory.PROCUREMENT.value, cost_stage=CostStage.COMMITTED.value,
                source_type="PURCHASE_ORDER", source_id=po.id, entry_date=po.order_date,
                amount=po.total_amount, currency=po.currency, description=f"PO {po.po_number}", actor_id=actor_id,
            ):
                po_added += 1
            for grn in db.execute(select(GoodsReceiptNote).where(GoodsReceiptNote.purchase_order_id == po.id)).scalars():
                grn_tot = sum((_q4(ln.quantity_received) * _q4(ln.unit_price) for ln in grn.lines), ZERO)
                if grn_tot > 0 and cls._add_cost_if_new(
                    db, prj=prj, category=CostCategory.PROCUREMENT.value, cost_stage=CostStage.ACTUAL.value,
                    source_type="GOODS_RECEIPT", source_id=grn.id, entry_date=grn.receipt_date,
                    amount=grn_tot, currency=po.currency, description=f"GRN {grn.grn_number}", actor_id=actor_id,
                ):
                    grn_added += 1
        cls._log_activity(db, prj, "PROCUREMENT_SYNCED", f"Synced +{po_added} PO commitments, +{grn_added} GRN actuals", actor_id)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PRJ_PROC_COST_SYNCED", target_entity="Project", target_id=prj.id,
            change_summary={"po_commitments_added": po_added, "grn_actuals_added": grn_added, "gl_posted": False},
        )
        db.flush()
        return {"po_commitments_added": po_added, "grn_actuals_added": grn_added, "gl_posted": False}

    @classmethod
    def link_inventory_cost(
        cls, db: Session, *, business_id: str, project_id: str, movement_id: str,
        task_id: str | None, description: str | None, actor_id: str,
    ) -> ProjectCostEntry:
        prj = cls.get_project(db, business_id, project_id)
        mov = db.execute(select(InventoryMovement).where(and_(InventoryMovement.id == movement_id, InventoryMovement.business_id == business_id))).scalar_one_or_none()
        if not mov:
            raise ProjectsNotFoundError("Inventory movement not found.")
        if mov.total_cost is None:
            raise ProjectsError("Cannot add uncosted inventory movement (Migration 027 UNCOSTED_HOLD).")
        added = cls._add_cost_if_new(
            db, prj=prj, category=CostCategory.INVENTORY.value, cost_stage=CostStage.ACTUAL.value,
            source_type="INVENTORY_MOVEMENT", source_id=mov.id, entry_date=mov.movement_date,
            amount=mov.total_cost, currency=prj.currency,
            description=description or f"Inventory {mov.movement_type} ({mov.reference or mov.id[:8]})",
            actor_id=actor_id, task_id=task_id,
        )
        if not added:
            raise ProjectsConflictError("Inventory movement is already linked to this project.")
        db.flush()
        return db.execute(
            select(ProjectCostEntry).where(and_(ProjectCostEntry.project_id == prj.id, ProjectCostEntry.source_type == "INVENTORY_MOVEMENT", ProjectCostEntry.source_id == mov.id))
        ).scalar_one()

    @classmethod
    def get_cost_summary(cls, db: Session, *, business_id: str, project_id: str) -> dict[str, Any]:
        prj = cls.get_project(db, business_id, project_id)
        entries = list(db.execute(select(ProjectCostEntry).where(ProjectCostEntry.project_id == prj.id)).scalars().all())
        committed = sum((_q4(e.amount) for e in entries if e.cost_stage == CostStage.COMMITTED.value and e.currency == prj.currency), ZERO)
        actual = sum((_q4(e.amount) for e in entries if e.cost_stage == CostStage.ACTUAL.value and e.currency == prj.currency), ZERO)
        by_cat: dict[str, Decimal] = {}
        for e in entries:
            if e.cost_stage == CostStage.ACTUAL.value and e.currency == prj.currency:
                by_cat[e.category] = by_cat.get(e.category, ZERO) + _q4(e.amount)

        # Separately report linked VendorBill invoiced/paid totals — NEVER double-counted into actual!
        prs = list(db.execute(select(PurchaseRequest.id).where(and_(PurchaseRequest.business_id == business_id, PurchaseRequest.project_ref == prj.project_code))).scalars().all())
        po_ids = [lk.purchase_order_id for lk in db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_request_id.in_(prs))).scalars()] if prs else []
        invoiced = paid = ZERO
        if po_ids:
            for po in db.execute(select(PurchaseOrder).where(PurchaseOrder.id.in_(po_ids))).scalars():
                if po.converted_bill_id:
                    bill = db.get(VendorBill, po.converted_bill_id)
                    if bill and bill.currency == prj.currency:
                        invoiced += _q4(bill.total_amount)
                        paid += _q4(bill.amount_paid)

        budget = _q4(prj.budget_amount)
        variance = _q4(budget - actual)
        remaining = _q4(max(ZERO, committed - actual))
        eac = _q4(actual + remaining)
        util_pct = _q2(actual * Decimal(100) / budget) if budget > 0 else ZERO
        return {
            "project_id": prj.id,
            "project_code": prj.project_code,
            "currency": prj.currency,
            "budget_amount": str(budget),
            "committed_cost": str(committed),
            "actual_operational_cost": str(actual),
            "invoiced_amount_separate": str(invoiced),
            "paid_amount_separate": str(paid),
            "accounting_posted_cost": "0.0000",
            "forecast_remaining_cost": str(remaining),
            "estimated_at_completion": str(eac),
            "budget_variance": str(variance),
            "budget_utilization_pct": str(util_pct),
            "threshold_warning": budget > 0 and util_pct >= _q2(prj.budget_warning_pct),
            "by_category": [{"category": k, "amount": str(_q4(v))} for k, v in sorted(by_cat.items())],
            "gl_posted": False,
        }

    # ------------------------------------------------------------------
    # Secure Documents
    # ------------------------------------------------------------------
    @classmethod
    def save_document(
        cls, db: Session, *, business_id: str, project_id: str,
        filename: str, content_type: str, data: bytes, actor_id: str,
    ) -> ProjectDocument:
        prj = cls.get_project(db, business_id, project_id)
        if not data or len(data) > MAX_DOC_BYTES:
            raise ProjectsError("Document must be non-empty and <= 15 MiB.")
        safe_orig = sanitize_filename(filename or "project_doc.pdf")
        ext = Path(safe_orig).suffix.lower()
        if ext not in ALLOWED_DOC_EXTS:
            raise ProjectsError(f"Unsupported extension '{ext}'.")
        base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
        target_dir = (base / "tenants" / sanitize_filename(business_id) / "projects" / sanitize_filename(prj.id)).resolve()
        if not target_dir.is_relative_to(base):
            raise ProjectsError("Invalid storage path.")
        target_dir.mkdir(parents=True, exist_ok=True)
        stored = f"{uuid4().hex}_{safe_orig}"
        fp = (target_dir / stored).resolve()
        fp.write_bytes(data)
        doc = ProjectDocument(
            organization_id=prj.organization_id, business_id=business_id, project_id=prj.id,
            entity_type="PROJECT", entity_id=prj.id,
            original_filename=safe_orig, stored_filename=stored,
            storage_key=str(fp.relative_to(base)).replace("\\", "/"),
            content_type=(content_type or "application/octet-stream")[:128],
            size_bytes=len(data), sha256_hash=hashlib.sha256(data).hexdigest(),
            uploaded_by=actor_id, created_at=datetime.now(UTC),
        )
        db.add(doc)
        cls._log_activity(db, prj, "DOCUMENT_UPLOADED", f"Uploaded {safe_orig}", actor_id)
        db.flush()
        return doc

    # ------------------------------------------------------------------
    # Portfolio BI Summary
    # ------------------------------------------------------------------
    @classmethod
    def get_bi_summary(cls, db: Session, *, business_id: str, as_of_date: date | None = None) -> ProjectsBiSummaryOut:
        ref = as_of_date or datetime.now(UTC).date()
        projects = list(db.execute(select(Project).where(and_(Project.business_id == business_id, Project.is_archived.is_(False))).order_by(asc(Project.project_code))).scalars().all())
        by_status: dict[str, int] = {}
        progs: list[Decimal] = []
        bud_by_cur: dict[str, dict[str, Decimal]] = {}
        cat_totals: dict[tuple[str, str], Decimal] = {}
        proj_cards: list[dict[str, Any]] = []
        overdue = open_ms = 0
        tot_planned = tot_actual = billable = non_billable = ZERO

        for p in projects:
            by_status[p.status] = by_status.get(p.status, 0) + 1
            prog = cls.compute_project_progress(db, p.id)
            progs.append(prog)
            cs = cls.get_cost_summary(db, business_id=business_id, project_id=p.id)
            b_cur = bud_by_cur.setdefault(p.currency, {"budget": ZERO, "committed": ZERO, "actual": ZERO})
            b_cur["budget"] += _q4(cs["budget_amount"])
            b_cur["committed"] += _q4(cs["committed_cost"])
            b_cur["actual"] += _q4(cs["actual_operational_cost"])
            for c_row in cs["by_category"]:
                cat_totals[(c_row["category"], p.currency)] = cat_totals.get((c_row["category"], p.currency), ZERO) + _q4(c_row["amount"])
            overdue += int(db.execute(select(func.count(ProjectTask.id)).where(and_(ProjectTask.project_id == p.id, ProjectTask.due_date.is_not(None), ProjectTask.due_date < ref, ProjectTask.status.notin_((TaskStatus.DONE.value, TaskStatus.CANCELLED.value))))).scalar_one())
            open_ms += int(db.execute(select(func.count(ProjectMilestone.id)).where(and_(ProjectMilestone.project_id == p.id, ProjectMilestone.status == MilestoneStatus.OPEN.value))).scalar_one())
            tot_planned += _q2(db.execute(select(func.coalesce(func.sum(ProjectAllocation.planned_hours), 0)).where(ProjectAllocation.project_id == p.id)).scalar_one())
            for ts in db.execute(select(TimesheetEntry).where(and_(TimesheetEntry.project_id == p.id, TimesheetEntry.status.in_((TimesheetStatus.APPROVED.value, TimesheetStatus.LOCKED.value))))).scalars():
                h = _q2(ts.hours)
                tot_actual += h
                if ts.is_billable:
                    billable += h
                else:
                    non_billable += h
            proj_cards.append({
                "id": p.id, "project_code": p.project_code, "name": p.name, "status": p.status,
                "currency": p.currency, "progress_pct": str(prog),
                "budget_amount": cs["budget_amount"], "committed_cost": cs["committed_cost"],
                "actual_operational_cost": cs["actual_operational_cost"], "budget_variance": cs["budget_variance"],
            })
        avg_prog = _q2(sum(progs, ZERO) / Decimal(len(progs))) if progs else Decimal("0.00")
        return ProjectsBiSummaryOut(
            business_id=business_id, as_of_date=ref,
            project_count=len(projects), projects_by_status=by_status,
            avg_progress_pct=str(avg_prog), overdue_task_count=overdue, open_milestone_count=open_ms,
            total_planned_hours=str(_q2(tot_planned)), total_actual_hours=str(_q2(tot_actual)),
            billable_hours=str(_q2(billable)), non_billable_hours=str(_q2(non_billable)),
            budget_by_currency=[{"currency": c, "budget": str(_q4(v["budget"])), "committed": str(_q4(v["committed"])), "actual": str(_q4(v["actual"]))} for c, v in sorted(bud_by_cur.items())],
            cost_by_category=[{"category": cat, "currency": cur, "amount": str(_q4(amt))} for (cat, cur), amt in sorted(cat_totals.items())],
            projects=proj_cards,
        )
