"""FastAPI REST endpoints for WP-44 HR, Employee Management, Leave, Attendance & Payroll."""

from __future__ import annotations

import csv
import io
from datetime import date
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
    require_finance_owner,
    require_finance_read,
)
from app.core.config import settings
from app.core.file_security import sanitize_download_filename
from app.core.database import get_db
from app.models.hr import (
    AttendanceCorrection,
    AttendanceRecord,
    Department,
    Employee,
    EmployeeDocument,
    EmployeeHistoryEvent,
    EmploymentContract,
    HolidayCalendar,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    PayrollComponent,
    PayrollPeriod,
    PayrollRun,
    Payslip,
    Position,
    Team,
    WorkLocation,
    WorkSchedule,
)
from app.schemas.hr import (
    ApprovalIn,
    AttendanceCorrectionIn,
    AttendanceRecordIn,
    ContractAmendIn,
    ContractCreateIn,
    DepartmentCreateIn,
    EmployeeCreateIn,
    EmployeeUpdateIn,
    HolidayCalendarIn,
    HrBiSummaryOut,
    LeaveBalanceInitIn,
    LeaveRequestCreateIn,
    LeaveTypeCreateIn,
    PaymentEvidenceIn,
    PayrollComponentCreateIn,
    PayrollPeriodCreateIn,
    PayrollRunCreateIn,
    PositionCreateIn,
    ReasonIn,
    SelfContactUpdateIn,
    TeamCreateIn,
    WorkLocationCreateIn,
    WorkScheduleCreateIn,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerViolationError,
    record_financial_audit_event,
)
from app.services.hr_service import (
    HrConflictError,
    HrError,
    HrForbiddenError,
    HrNotFoundError,
    HrService,
)

router = APIRouter()


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, (HrForbiddenError, MakerCheckerViolationError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, HrNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, HrConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, HrError):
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


def _ser_leave(lr: LeaveRequest) -> dict[str, Any]:
    return {
        "id": lr.id,
        "request_number": lr.request_number,
        "employee_id": lr.employee_id,
        "leave_type_id": lr.leave_type_id,
        "start_date": lr.start_date.isoformat(),
        "end_date": lr.end_date.isoformat(),
        "requested_days": str(lr.requested_days),
        "is_partial_day": lr.is_partial_day,
        "partial_hours": str(lr.partial_hours) if lr.partial_hours is not None else None,
        "employee_comment": lr.employee_comment,
        "status": lr.status,
        "rejection_reason": lr.rejection_reason,
        "cancellation_reason": lr.cancellation_reason,
        "manager_approved_by": lr.manager_approved_by,
        "hr_approved_by": lr.hr_approved_by,
    }


def _ser_att(a: AttendanceRecord) -> dict[str, Any]:
    return {
        "id": a.id,
        "employee_id": a.employee_id,
        "work_date": a.work_date.isoformat(),
        "timezone": a.timezone,
        "clock_in_at": a.clock_in_at.isoformat() if a.clock_in_at else None,
        "clock_out_at": a.clock_out_at.isoformat() if a.clock_out_at else None,
        "worked_hours": str(a.worked_hours),
        "overtime_hours": str(a.overtime_hours),
        "status": a.status,
        "timesheet_ref": a.timesheet_ref,
        "is_corrected": a.is_corrected,
        "notes": a.notes,
    }


# ----------------------------------------------------------------------
# Privacy-Aware BI
# ----------------------------------------------------------------------
@router.get("/{business_id}/bi/summary", response_model=HrBiSummaryOut)
def get_hr_bi_summary(
    business_id: str,
    as_of_date: date | None = Query(default=None),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> HrBiSummaryOut:
    return HrService.get_bi_summary(
        db,
        business_id=ctx.business.id,
        actor_role=ctx.role,
        as_of_date=as_of_date,
    )


# ----------------------------------------------------------------------
# Organization Structure
# ----------------------------------------------------------------------
@router.get("/{business_id}/departments")
def list_departments(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(Department).where(Department.business_id == ctx.business.id).order_by(asc(Department.code))).scalars().all()
    return [{"id": d.id, "code": d.code, "name": d.name, "parent_department_id": d.parent_department_id, "manager_employee_id": d.manager_employee_id, "cost_center": d.cost_center, "is_active": d.is_active} for d in rows]


@router.post("/{business_id}/departments", status_code=status.HTTP_201_CREATED)
def create_department(business_id: str, payload: DepartmentCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        d = HrService.create_department(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": d.id, "code": d.code, "name": d.name, "cost_center": d.cost_center}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/teams")
def list_teams(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(Team).where(Team.business_id == ctx.business.id).order_by(asc(Team.code))).scalars().all()
    return [{"id": t.id, "department_id": t.department_id, "code": t.code, "name": t.name, "lead_employee_id": t.lead_employee_id} for t in rows]


@router.post("/{business_id}/teams", status_code=status.HTTP_201_CREATED)
def create_team(business_id: str, payload: TeamCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        t = HrService.create_team(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": t.id, "department_id": t.department_id, "code": t.code, "name": t.name}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/positions")
def list_positions(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(Position).where(Position.business_id == ctx.business.id).order_by(asc(Position.code))).scalars().all()
    return [{"id": p.id, "department_id": p.department_id, "code": p.code, "title": p.title, "employment_category": p.employment_category, "grade": p.grade} for p in rows]


@router.post("/{business_id}/positions", status_code=status.HTTP_201_CREATED)
def create_position(business_id: str, payload: PositionCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = HrService.create_position(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": p.id, "code": p.code, "title": p.title, "grade": p.grade}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/work-locations")
def list_work_locations(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(WorkLocation).where(WorkLocation.business_id == ctx.business.id).order_by(asc(WorkLocation.code))).scalars().all()
    return [{"id": lo.id, "code": lo.code, "name": lo.name, "country": lo.country, "city": lo.city, "timezone": lo.timezone} for lo in rows]


@router.post("/{business_id}/work-locations", status_code=status.HTTP_201_CREATED)
def create_work_location(business_id: str, payload: WorkLocationCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        lo = HrService.create_work_location(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": lo.id, "code": lo.code, "name": lo.name, "timezone": lo.timezone}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/work-schedules")
def list_work_schedules(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(WorkSchedule).where(WorkSchedule.business_id == ctx.business.id).order_by(asc(WorkSchedule.code))).scalars().all()
    return [{"id": s.id, "code": s.code, "name": s.name, "timezone": s.timezone, "weekly_hours": str(s.weekly_hours), "working_days": s.working_days_json, "start_time": s.start_time, "end_time": s.end_time} for s in rows]


@router.post("/{business_id}/work-schedules", status_code=status.HTTP_201_CREATED)
def create_work_schedule(business_id: str, payload: WorkScheduleCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        s = HrService.create_work_schedule(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": s.id, "code": s.code, "name": s.name, "weekly_hours": str(s.weekly_hours)}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Employees (directory strictly excludes salary, PII, emergency contact!)
# ----------------------------------------------------------------------
@router.get("/{business_id}/employees/export")
def export_employees_csv(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> StreamingResponse:
    items, _ = HrService.list_employees(db, business_id=ctx.business.id, page=1, page_size=2000)
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="HR_EXPORT", target_entity="Employee", target_id=ctx.business.id,
        change_summary={"export": "employee_directory_csv", "row_count": len(items)},
    )
    db.commit()
    return _csv_stream(
        "nexus_employee_directory.csv",
        ["employee_number", "legal_name", "work_email", "department_id", "job_title", "employment_type", "status", "hire_date"],
        [[e["employee_number"], e["legal_name"], e["work_email"], e["department_id"], e["job_title"], e["employment_type"], e["status"], e["hire_date"]] for e in items],
    )


@router.get("/{business_id}/employees")
def list_employees(
    business_id: str,
    search: str | None = Query(default=None),
    department_id: str | None = Query(default=None),
    emp_status: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: FinanceAuthContext = Depends(require_finance_read),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items, total = HrService.list_employees(db, business_id=ctx.business.id, search=search, department_id=department_id, status=emp_status, page=page, page_size=page_size)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/{business_id}/employees", status_code=status.HTTP_201_CREATED)
def create_employee(business_id: str, payload: EmployeeCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        emp = HrService.create_employee(db, organization_id=ctx.organization_id, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return HrService.serialize_employee_directory(emp)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.patch("/{business_id}/employees/{employee_id}")
def update_employee(business_id: str, employee_id: str, payload: EmployeeUpdateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        emp = HrService.update_employee(db, business_id=ctx.business.id, emp_id=employee_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return HrService.serialize_employee_directory(emp)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/employees/{employee_id}/sensitive")
def get_employee_sensitive(business_id: str, employee_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    emp = db.execute(select(Employee).where(and_(Employee.id == employee_id, Employee.business_id == ctx.business.id))).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")
    if ctx.role.lower() not in ("owner", "admin") and emp.user_id != ctx.user.id:
        raise HTTPException(status_code=403, detail="Restricted: sensitive employee details require HR/admin or self-service ownership.")
    record_financial_audit_event(
        db, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role,
        event_category="HR_SENSITIVE_VIEWED", target_entity="Employee", target_id=emp.id,
        change_summary={"self_view": emp.user_id == ctx.user.id},
    )
    db.commit()
    return HrService.serialize_employee_sensitive(emp)


@router.get("/{business_id}/employees/{employee_id}/history")
def get_employee_history(business_id: str, employee_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(
        select(EmployeeHistoryEvent)
        .where(and_(EmployeeHistoryEvent.business_id == ctx.business.id, EmployeeHistoryEvent.employee_id == employee_id))
        .order_by(desc(EmployeeHistoryEvent.effective_date), desc(EmployeeHistoryEvent.created_at))
    ).scalars().all()
    return [{"id": h.id, "effective_date": h.effective_date.isoformat(), "change_type": h.change_type, "previous": h.previous_value_json, "new": h.new_value_json, "reason": h.reason, "changed_by": h.changed_by} for h in rows]


# ----------------------------------------------------------------------
# Secure HR Documents
# ----------------------------------------------------------------------
@router.post("/{business_id}/employees/{employee_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_hr_document(
    business_id: str, employee_id: str,
    category: str = Query(default="GENERAL"),
    entity_type: str = Query(default="EMPLOYEE"),
    entity_id: str | None = Query(default=None),
    file: UploadFile = File(...),
    ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        data = await file.read()
        doc = HrService.save_document(
            db, organization_id=ctx.organization_id, business_id=ctx.business.id,
            employee_id=employee_id, entity_type=entity_type, entity_id=entity_id or employee_id,
            category=category, filename=file.filename or "doc.pdf",
            content_type=file.content_type or "application/octet-stream",
            data=data, actor_id=ctx.user.id, actor_role=ctx.role,
        )
        db.commit()
        return {"id": doc.id, "original_filename": doc.original_filename, "sha256_hash": doc.sha256_hash}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/documents/{doc_id}")
def download_hr_document(business_id: str, doc_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> FileResponse:
    doc = db.execute(select(EmployeeDocument).where(and_(EmployeeDocument.id == doc_id, EmployeeDocument.business_id == ctx.business.id))).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    emp = db.get(Employee, doc.employee_id)
    if ctx.role.lower() not in ("owner", "admin") and not (emp and emp.user_id == ctx.user.id):
        raise HTTPException(status_code=403, detail="Restricted HR document access denied.")
    base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
    fp = (base / doc.storage_key).resolve()
    if not fp.is_relative_to(base) or not fp.exists():
        raise HTTPException(status_code=404, detail="Document file unavailable.")
    safe_name = sanitize_download_filename(doc.original_filename)
    return FileResponse(path=str(fp), filename=safe_name, media_type="application/octet-stream", headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": f'attachment; filename="{safe_name}"'})


# ----------------------------------------------------------------------
# Employment Contracts & Compensation (HR/Admin/Owner ONLY!)
# ----------------------------------------------------------------------
@router.get("/{business_id}/contracts")
def list_contracts(business_id: str, employee_id: str | None = Query(default=None), ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    filters = [EmploymentContract.business_id == ctx.business.id]
    if employee_id:
        filters.append(EmploymentContract.employee_id == employee_id)
    rows = db.execute(select(EmploymentContract).where(and_(*filters)).order_by(desc(EmploymentContract.created_at))).scalars().all()
    return [HrService.serialize_contract(c) for c in rows]


@router.post("/{business_id}/contracts", status_code=status.HTTP_201_CREATED)
def create_contract(business_id: str, payload: ContractCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        c = HrService.create_contract(db, organization_id=ctx.organization_id, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return HrService.serialize_contract(c)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/amend")
def amend_contract(business_id: str, contract_id: str, payload: ContractAmendIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        c = HrService.amend_contract(db, business_id=ctx.business.id, contract_id=contract_id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return HrService.serialize_contract(c)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/contracts/{contract_id}/approve")
def approve_contract(business_id: str, contract_id: str, payload: ApprovalIn = Body(default_factory=ApprovalIn), ctx: FinanceAuthContext = Depends(require_permission("approvals.approve")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        c = HrService.approve_contract(db, business_id=ctx.business.id, contract_id=contract_id, actor_id=ctx.user.id, actor_role=ctx.role, emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason)
        db.commit()
        return HrService.serialize_contract(c)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Leave & Holiday Calendars
# ----------------------------------------------------------------------
@router.get("/{business_id}/holiday-calendars")
def list_holiday_calendars(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(HolidayCalendar).where(HolidayCalendar.business_id == ctx.business.id).order_by(desc(HolidayCalendar.year))).scalars().all()
    return [{"id": h.id, "code": h.code, "name": h.name, "country": h.country, "year": h.year, "holidays": h.holidays_json} for h in rows]


@router.post("/{business_id}/holiday-calendars", status_code=status.HTTP_201_CREATED)
def create_holiday_calendar(business_id: str, payload: HolidayCalendarIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        h = HrService.create_holiday_calendar(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": h.id, "code": h.code, "name": h.name, "year": h.year, "holidays": h.holidays_json}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/leave-types")
def list_leave_types(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(LeaveType).where(LeaveType.business_id == ctx.business.id).order_by(asc(LeaveType.code))).scalars().all()
    return [{"id": t.id, "code": t.code, "name": t.name, "annual_entitlement_days": str(t.annual_entitlement_days), "carry_forward_limit_days": str(t.carry_forward_limit_days), "is_paid": t.is_paid, "requires_hr_review": t.requires_hr_review, "allow_partial_day": t.allow_partial_day} for t in rows]


@router.post("/{business_id}/leave-types", status_code=status.HTTP_201_CREATED)
def create_leave_type(business_id: str, payload: LeaveTypeCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        t = HrService.create_leave_type(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": t.id, "code": t.code, "name": t.name, "annual_entitlement_days": str(t.annual_entitlement_days), "is_paid": t.is_paid}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/leave-balances", status_code=status.HTTP_201_CREATED)
def init_leave_balance(business_id: str, payload: LeaveBalanceInitIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        b = HrService.init_leave_balance(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": b.id, "employee_id": b.employee_id, "leave_type_id": b.leave_type_id, "year": b.year, "entitled_days": str(b.entitled_days), "used_days": str(b.used_days), "pending_days": str(b.pending_days), "remaining_days": str(b.remaining_days)}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/leave-balances")
def list_leave_balances(business_id: str, employee_id: str | None = Query(default=None), ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    filters = [LeaveBalance.business_id == ctx.business.id]
    if employee_id:
        filters.append(LeaveBalance.employee_id == employee_id)
    rows = db.execute(select(LeaveBalance).where(and_(*filters))).scalars().all()
    return [{"id": b.id, "employee_id": b.employee_id, "leave_type_id": b.leave_type_id, "year": b.year, "entitled_days": str(b.entitled_days), "carried_forward_days": str(b.carried_forward_days), "used_days": str(b.used_days), "pending_days": str(b.pending_days), "remaining_days": str(b.remaining_days)} for b in rows]


@router.get("/{business_id}/leave-requests")
def list_leave_requests(business_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(LeaveRequest).where(LeaveRequest.business_id == ctx.business.id).order_by(desc(LeaveRequest.created_at))).scalars().all()
    return [_ser_leave(r) for r in rows]


@router.post("/{business_id}/leave-requests", status_code=status.HTTP_201_CREATED)
def create_leave_request(business_id: str, payload: LeaveRequestCreateIn, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        if payload.employee_id and ctx.role.lower() in ("owner", "admin"):
            emp = HrService._get_emp(db, ctx.business.id, payload.employee_id)
        else:
            emp = HrService.get_my_employee(db, ctx.business.id, ctx.user.id)
        lr = HrService.create_leave_request(db, organization_id=ctx.organization_id, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role, emp=emp, payload=payload)
        db.commit()
        return _ser_leave(lr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/leave-requests/{leave_id}/submit")
def submit_leave_request(business_id: str, leave_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        lr = db.execute(select(LeaveRequest).where(and_(LeaveRequest.id == leave_id, LeaveRequest.business_id == ctx.business.id))).scalar_one_or_none()
        if not lr:
            raise HrNotFoundError("Leave request not found.")
        emp = db.get(Employee, lr.employee_id)
        if ctx.role.lower() not in ("owner", "admin") and not (emp and emp.user_id == ctx.user.id):
            raise HrForbiddenError("Cannot submit another employee's leave request.")
        lr = HrService.transition_leave(db, business_id=ctx.business.id, leave_id=leave_id, action="submit", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return _ser_leave(lr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/leave-requests/{leave_id}/approve")
def approve_leave_request(business_id: str, leave_id: str, payload: ApprovalIn = Body(default_factory=ApprovalIn), ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        lr = HrService.transition_leave(db, business_id=ctx.business.id, leave_id=leave_id, action="approve", actor_id=ctx.user.id, actor_role=ctx.role, emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason)
        db.commit()
        return _ser_leave(lr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/leave-requests/{leave_id}/reject")
def reject_leave_request(business_id: str, leave_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_permission("approvals.reject")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        lr = HrService.transition_leave(db, business_id=ctx.business.id, leave_id=leave_id, action="reject", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_leave(lr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/leave-requests/{leave_id}/cancel")
def cancel_leave_request(business_id: str, leave_id: str, payload: ReasonIn, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        lr = db.execute(select(LeaveRequest).where(and_(LeaveRequest.id == leave_id, LeaveRequest.business_id == ctx.business.id))).scalar_one_or_none()
        if not lr:
            raise HrNotFoundError("Leave request not found.")
        emp = db.get(Employee, lr.employee_id)
        if ctx.role.lower() not in ("owner", "admin") and not (emp and emp.user_id == ctx.user.id):
            raise HrForbiddenError("Cannot cancel another employee's leave request.")
        lr = HrService.transition_leave(db, business_id=ctx.business.id, leave_id=leave_id, action="cancel", actor_id=ctx.user.id, actor_role=ctx.role, reason=payload.reason)
        db.commit()
        return _ser_leave(lr)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


# ----------------------------------------------------------------------
# Attendance & Corrections
# ----------------------------------------------------------------------
@router.get("/{business_id}/attendance")
def list_attendance(business_id: str, employee_id: str | None = Query(default=None), ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    filters = [AttendanceRecord.business_id == ctx.business.id]
    if employee_id:
        filters.append(AttendanceRecord.employee_id == employee_id)
    rows = db.execute(select(AttendanceRecord).where(and_(*filters)).order_by(desc(AttendanceRecord.work_date))).scalars().all()
    return [_ser_att(a) for a in rows]


@router.post("/{business_id}/attendance", status_code=status.HTTP_201_CREATED)
def record_attendance(business_id: str, payload: AttendanceRecordIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        a = HrService.record_attendance(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return _ser_att(a)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/attendance/{attendance_id}/corrections", status_code=status.HTTP_201_CREATED)
def request_correction(business_id: str, attendance_id: str, payload: AttendanceCorrectionIn, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        corr = HrService.request_attendance_correction(db, organization_id=ctx.organization_id, business_id=ctx.business.id, attendance_id=attendance_id, actor_id=ctx.user.id, payload=payload)
        db.commit()
        return {"id": corr.id, "attendance_record_id": corr.attendance_record_id, "orig_status": corr.orig_status, "new_status": corr.new_status, "status": corr.status}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/attendance/corrections/{correction_id}/review")
def review_correction(business_id: str, correction_id: str, approve: bool = Query(...), ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        corr = HrService.review_attendance_correction(db, business_id=ctx.business.id, correction_id=correction_id, approve=approve, actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return {"id": corr.id, "status": corr.status, "reviewed_by": corr.reviewed_by}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/attendance/{attendance_id}/corrections")
def list_corrections(business_id: str, attendance_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(AttendanceCorrection).where(and_(AttendanceCorrection.business_id == ctx.business.id, AttendanceCorrection.attendance_record_id == attendance_id))).scalars().all()
    return [{"id": c.id, "orig_status": c.orig_status, "new_status": c.new_status, "reason": c.reason, "status": c.status, "reviewed_by": c.reviewed_by} for c in rows]


# ----------------------------------------------------------------------
# Payroll (HR/Admin/Owner ONLY; ZERO GL postings or bank payments!)
# ----------------------------------------------------------------------
@router.get("/{business_id}/payroll/periods")
def list_payroll_periods(business_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(PayrollPeriod).where(PayrollPeriod.business_id == ctx.business.id).order_by(desc(PayrollPeriod.start_date))).scalars().all()
    return [{"id": p.id, "period_code": p.period_code, "name": p.name, "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(), "pay_date": p.pay_date.isoformat(), "currency": p.currency, "status": p.status} for p in rows]


@router.post("/{business_id}/payroll/periods", status_code=status.HTTP_201_CREATED)
def create_payroll_period(business_id: str, payload: PayrollPeriodCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        p = HrService.create_payroll_period(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": p.id, "period_code": p.period_code, "name": p.name, "currency": p.currency, "status": p.status}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/payroll/components")
def list_payroll_components(business_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(PayrollComponent).where(PayrollComponent.business_id == ctx.business.id).order_by(asc(PayrollComponent.code))).scalars().all()
    return [{"id": c.id, "code": c.code, "name": c.name, "component_type": c.component_type, "calc_method": c.calc_method, "default_value": str(c.default_value), "rule_version": c.rule_version} for c in rows]


@router.post("/{business_id}/payroll/components", status_code=status.HTTP_201_CREATED)
def create_payroll_component(business_id: str, payload: PayrollComponentCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        c = HrService.create_payroll_component(db, organization_id=ctx.organization_id, business_id=ctx.business.id, payload=payload)
        db.commit()
        return {"id": c.id, "code": c.code, "name": c.name, "component_type": c.component_type, "default_value": str(c.default_value)}
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/payroll/runs")
def list_payroll_runs(business_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(PayrollRun).where(PayrollRun.business_id == ctx.business.id).order_by(desc(PayrollRun.created_at))).scalars().all()
    return [HrService.serialize_run(r) for r in rows]


@router.post("/{business_id}/payroll/runs", status_code=status.HTTP_201_CREATED)
def calculate_payroll_run(business_id: str, payload: PayrollRunCreateIn, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        r = HrService.calculate_payroll_run(db, organization_id=ctx.organization_id, business_id=ctx.business.id, actor_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return HrService.serialize_run(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/payroll/runs/{run_id}/review")
def review_payroll_run(business_id: str, run_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        r = HrService.transition_payroll_run(db, business_id=ctx.business.id, run_id=run_id, action="review", actor_id=ctx.user.id, actor_role=ctx.role)
        db.commit()
        return HrService.serialize_run(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/payroll/runs/{run_id}/approve")
def approve_payroll_run(business_id: str, run_id: str, payload: ApprovalIn = Body(default_factory=ApprovalIn), ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.approve")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        r = HrService.transition_payroll_run(db, business_id=ctx.business.id, run_id=run_id, action="approve", actor_id=ctx.user.id, actor_role=ctx.role, emergency_override=payload.emergency_override, emergency_reason=payload.emergency_reason)
        db.commit()
        return HrService.serialize_run(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.post("/{business_id}/payroll/runs/{run_id}/confirm-paid")
def confirm_payroll_paid(business_id: str, run_id: str, payload: PaymentEvidenceIn, ctx: FinanceAuthContext = Depends(require_finance_owner), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        r = HrService.transition_payroll_run(db, business_id=ctx.business.id, run_id=run_id, action="confirm-paid", actor_id=ctx.user.id, actor_role=ctx.role, payment_evidence_ref=payload.payment_evidence_ref)
        db.commit()
        return HrService.serialize_run(r)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/payroll/runs/{run_id}/finance-summary")
def get_payroll_finance_summary(business_id: str, run_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.payroll.calculate")), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return HrService.get_payroll_finance_summary(db, business_id=ctx.business.id, run_id=run_id)
    except Exception as exc:
        raise _err(exc) from exc


@router.get("/{business_id}/payroll/runs/{run_id}/payslips")
def list_run_payslips(business_id: str, run_id: str, ctx: FinanceAuthContext = Depends(require_permission("hr.employees.manage")), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(select(Payslip).where(and_(Payslip.business_id == ctx.business.id, Payslip.payroll_run_id == run_id))).scalars().all()
    return [HrService.serialize_payslip(p) for p in rows]


@router.get("/{business_id}/payslips/{payslip_id}")
def get_payslip(business_id: str, payslip_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    ps = db.execute(select(Payslip).where(and_(Payslip.id == payslip_id, Payslip.business_id == ctx.business.id))).scalar_one_or_none()
    if not ps:
        raise HTTPException(status_code=404, detail="Payslip not found.")
    emp = db.get(Employee, ps.employee_id)
    if ctx.role.lower() not in ("owner", "admin") and not (emp and emp.user_id == ctx.user.id):
        raise HTTPException(status_code=403, detail="Restricted: you can only view your own payslip.")
    return HrService.serialize_payslip(ps)


# ----------------------------------------------------------------------
# Employee Self-Service (strictly scoped to current user's linked Employee!)
# ----------------------------------------------------------------------
@router.get("/{business_id}/me/profile")
def get_my_profile(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        emp = HrService.get_my_employee(db, ctx.business.id, ctx.user.id)
        return {**HrService.serialize_employee_directory(emp), "sensitive": HrService.serialize_employee_sensitive(emp)}
    except Exception as exc:
        raise _err(exc) from exc


@router.patch("/{business_id}/me/contact")
def update_my_contact(business_id: str, payload: SelfContactUpdateIn, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        emp = HrService.update_self_contact(db, business_id=ctx.business.id, user_id=ctx.user.id, actor_role=ctx.role, payload=payload)
        db.commit()
        return HrService.serialize_employee_sensitive(emp)
    except Exception as exc:
        db.rollback()
        raise _err(exc) from exc


@router.get("/{business_id}/me/leave-balances")
def get_my_leave_balances(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        emp = HrService.get_my_employee(db, ctx.business.id, ctx.user.id)
        rows = db.execute(select(LeaveBalance).where(and_(LeaveBalance.business_id == ctx.business.id, LeaveBalance.employee_id == emp.id))).scalars().all()
        return [{"id": b.id, "leave_type_id": b.leave_type_id, "year": b.year, "entitled_days": str(b.entitled_days), "used_days": str(b.used_days), "pending_days": str(b.pending_days), "remaining_days": str(b.remaining_days)} for b in rows]
    except Exception as exc:
        raise _err(exc) from exc


@router.get("/{business_id}/me/leave-requests")
def get_my_leave_requests(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        emp = HrService.get_my_employee(db, ctx.business.id, ctx.user.id)
        rows = db.execute(select(LeaveRequest).where(and_(LeaveRequest.business_id == ctx.business.id, LeaveRequest.employee_id == emp.id)).order_by(desc(LeaveRequest.created_at))).scalars().all()
        return [_ser_leave(r) for r in rows]
    except Exception as exc:
        raise _err(exc) from exc


@router.get("/{business_id}/me/attendance")
def get_my_attendance(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        emp = HrService.get_my_employee(db, ctx.business.id, ctx.user.id)
        rows = db.execute(select(AttendanceRecord).where(and_(AttendanceRecord.business_id == ctx.business.id, AttendanceRecord.employee_id == emp.id)).order_by(desc(AttendanceRecord.work_date))).scalars().all()
        return [_ser_att(a) for a in rows]
    except Exception as exc:
        raise _err(exc) from exc


@router.get("/{business_id}/me/payslips")
def get_my_payslips(business_id: str, ctx: FinanceAuthContext = Depends(require_finance_read), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        emp = HrService.get_my_employee(db, ctx.business.id, ctx.user.id)
        rows = db.execute(select(Payslip).where(and_(Payslip.business_id == ctx.business.id, Payslip.employee_id == emp.id)).order_by(desc(Payslip.created_at))).scalars().all()
        return [HrService.serialize_payslip(p) for p in rows]
    except Exception as exc:
        raise _err(exc) from exc
