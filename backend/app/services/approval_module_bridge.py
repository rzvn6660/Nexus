"""WP-47: Module Integration Bridge for the Universal Approval Engine.

Maps all eligible Finance, Procurement, Inventory, HR, Projects, and CRM
entities to real persisted database rows so submissions use authoritative
amounts, departments, snapshot payloads, and SoD actor IDs without duplicating
approval logic or executing GL postings / external payments.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.approvals import ApprovalInstance
from app.models.crm import CrmContract, ContractStatus as CrmContractStatus
from app.models.finance.commercial import PurchaseOrder
from app.models.finance.loans_and_equity import (
    EquityTransaction,
    FinancingTxStatus,
    LoanFacility,
    LoanFacilityStatus,
    LoanTransaction,
)
from app.models.finance.payables import VendorBill
from app.models.hr import (
    AttendanceCorrection,
    ContractStatus as HrContractStatus,
    EmploymentContract,
    LeaveRequest,
    LeaveStatus,
    PayrollRun,
    PayrollRunStatus,
)
from app.models.inventory_ops import StockCount, StockCountStatus, StockTransfer, TransferStatus
from app.models.procurement import PoWorkflowStatus, ProcurementPoLink, PurchaseRequest, PurchaseRequestStatus
from app.models.projects import Project, ProjectBudgetRevision, ProjectStatus, TimesheetEntry, TimesheetStatus
from app.models.tenant import OrganizationMembership
from app.services.approval_engine_service import (
    ApprovalConflictError,
    ApprovalEngineService,
    ApprovalError,
    ApprovalForbiddenError,
    ApprovalNotFoundError,
)
from app.services.finance.maker_checker_service import (
    MakerCheckerService,
    MakerCheckerViolationError,
)

ENTITY_CATALOG: list[dict[str, str]] = [
    # FINANCE
    {"module": "FINANCE", "entity_type": "PAYMENT_AUTHORIZATION", "label": "Payment Authorization"},
    {"module": "FINANCE", "entity_type": "EXPENSE_CLAIM", "label": "Expense Claim"},
    {"module": "FINANCE", "entity_type": "LOAN_REQUEST", "label": "Loan Facility Request"},
    {"module": "FINANCE", "entity_type": "LOAN_DISBURSEMENT", "label": "Loan Disbursement"},
    {"module": "FINANCE", "entity_type": "EQUITY_TRANSACTION", "label": "Equity Transaction"},
    {"module": "FINANCE", "entity_type": "BUDGET_REVISION", "label": "Finance Budget Revision"},
    # PROCUREMENT
    {"module": "PROCUREMENT", "entity_type": "PURCHASE_REQUEST", "label": "Purchase Request"},
    {"module": "PROCUREMENT", "entity_type": "PURCHASE_ORDER", "label": "Purchase Order"},
    {"module": "PROCUREMENT", "entity_type": "VENDOR_BILL", "label": "Supplier Vendor Bill"},
    {"module": "PROCUREMENT", "entity_type": "THREE_WAY_MATCH_EXCEPTION", "label": "3-Way Match Exception"},
    {"module": "PROCUREMENT", "entity_type": "GRN_EXCEPTION", "label": "Goods Receipt Exception"},
    # INVENTORY
    {"module": "INVENTORY", "entity_type": "STOCK_ADJUSTMENT", "label": "Stock Adjustment / Count"},
    {"module": "INVENTORY", "entity_type": "STOCK_TRANSFER", "label": "Inter-Warehouse Transfer"},
    {"module": "INVENTORY", "entity_type": "HIGH_VALUE_MOVEMENT", "label": "High-Value Movement"},
    # HR
    {"module": "HR", "entity_type": "LEAVE_REQUEST", "label": "Leave Request"},
    {"module": "HR", "entity_type": "EMPLOYEE_CHANGE", "label": "Employee Change / Contract"},
    {"module": "HR", "entity_type": "ATTENDANCE_CORRECTION", "label": "Attendance Correction"},
    {"module": "HR", "entity_type": "PAYROLL_RUN", "label": "Payroll Run Preparation & Final"},
    # PROJECTS
    {"module": "PROJECTS", "entity_type": "PROJECT_ACTIVATION", "label": "Project Activation"},
    {"module": "PROJECTS", "entity_type": "PROJECT_BUDGET", "label": "Project Budget Revision"},
    {"module": "PROJECTS", "entity_type": "TIMESHEET", "label": "Timesheet Entry"},
    {"module": "PROJECTS", "entity_type": "COST_EXCEPTION", "label": "Project Cost Exception"},
    # CRM
    {"module": "CRM", "entity_type": "CONTRACT_EXCEPTION", "label": "CRM Contract Exception"},
    {"module": "CRM", "entity_type": "COMMERCIAL_DISCOUNT", "label": "Commercial Discount"},
]

CATALOG_BY_TYPE = {c["entity_type"]: c for c in ENTITY_CATALOG}


def extract_source_record(
    db: Session, *, business_id: str, entity_type: str, entity_id: str
) -> dict[str, Any]:
    """Read authoritative snapshot fields from the real module ORM record."""
    et = entity_type.strip().upper()
    if et == "PURCHASE_REQUEST":
        rec = db.execute(select(PurchaseRequest).where(and_(PurchaseRequest.id == entity_id, PurchaseRequest.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"PurchaseRequest '{entity_id}' not found.")
        return {
            "module": "PROCUREMENT", "entity_ref": rec.request_number,
            "title": f"Purchase Request {rec.request_number}",
            "department": rec.department, "amount": Decimal(str(rec.estimated_total)),
            "currency": rec.currency, "requester_id": rec.requester_id,
            "last_editor_id": rec.created_by,
            "snapshot_json": {"request_number": rec.request_number, "department": rec.department, "status": rec.status, "estimated_total": str(rec.estimated_total), "project_ref": rec.project_ref},
        }
    if et == "PURCHASE_ORDER":
        rec = db.execute(select(PurchaseOrder).where(and_(PurchaseOrder.id == entity_id, PurchaseOrder.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"PurchaseOrder '{entity_id}' not found.")
        return {
            "module": "PROCUREMENT", "entity_ref": rec.po_number,
            "title": f"Purchase Order {rec.po_number}",
            "amount": Decimal(str(rec.total_amount)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {"po_number": rec.po_number, "status": rec.status, "total_amount": str(rec.total_amount), "supplier_id": rec.supplier_id},
        }
    if et == "VENDOR_BILL":
        rec = db.execute(select(VendorBill).where(and_(VendorBill.id == entity_id, VendorBill.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"VendorBill '{entity_id}' not found.")
        return {
            "module": "PROCUREMENT", "entity_ref": rec.bill_number,
            "title": f"Vendor Bill {rec.bill_number}",
            "amount": Decimal(str(rec.total_amount)), "currency": rec.currency,
            "snapshot_json": {"bill_number": rec.bill_number, "status": rec.status, "total_amount": str(rec.total_amount), "supplier_id": rec.supplier_id},
        }
    if et == "LOAN_REQUEST":
        rec = db.execute(select(LoanFacility).where(and_(LoanFacility.id == entity_id, LoanFacility.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"LoanFacility '{entity_id}' not found.")
        return {
            "module": "FINANCE", "entity_ref": rec.facility_code,
            "title": f"Loan Facility {rec.facility_code} ({rec.lender_name})",
            "amount": Decimal(str(rec.principal_amount)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {"facility_code": rec.facility_code, "lender_name": rec.lender_name, "principal_amount": str(rec.principal_amount), "status": rec.status},
        }
    if et == "LOAN_DISBURSEMENT":
        rec = db.execute(select(LoanTransaction).where(and_(LoanTransaction.id == entity_id, LoanTransaction.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"LoanTransaction '{entity_id}' not found.")
        return {
            "module": "FINANCE", "entity_ref": rec.reference or f"LTX-{rec.id[:8]}",
            "title": f"Loan {rec.tx_type} ({rec.currency} {rec.total_amount})",
            "amount": Decimal(str(rec.total_amount)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {"loan_id": rec.loan_id, "tx_type": rec.tx_type, "total_amount": str(rec.total_amount), "status": rec.status},
        }
    if et == "EQUITY_TRANSACTION":
        rec = db.execute(select(EquityTransaction).where(and_(EquityTransaction.id == entity_id, EquityTransaction.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"EquityTransaction '{entity_id}' not found.")
        ref = rec.reference or f"EQX-{rec.id[:8]}"
        return {
            "module": "FINANCE", "entity_ref": ref,
            "title": f"Equity {rec.tx_type} ({ref})",
            "amount": Decimal(str(rec.amount)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {"reference": ref, "tx_type": rec.tx_type, "share_count": str(rec.share_count), "amount": str(rec.amount), "status": rec.status},
        }
    if et == "CONTRACT_EXCEPTION":
        rec = db.execute(select(CrmContract).where(and_(CrmContract.id == entity_id, CrmContract.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"CrmContract '{entity_id}' not found.")
        return {
            "module": "CRM", "entity_ref": rec.contract_number,
            "title": f"Contract {rec.contract_number}: {rec.title}",
            "amount": Decimal(str(rec.contract_value)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {"contract_number": rec.contract_number, "counterparty": rec.counterparty_name, "contract_value": str(rec.contract_value), "status": rec.status},
        }
    if et == "STOCK_ADJUSTMENT":
        rec = db.execute(select(StockCount).where(and_(StockCount.id == entity_id, StockCount.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"StockCount '{entity_id}' not found.")
        return {
            "module": "INVENTORY", "entity_ref": rec.count_number,
            "title": f"Stock Count Adjustment {rec.count_number}",
            "requester_id": rec.created_by,
            "snapshot_json": {"count_number": rec.count_number, "warehouse_id": rec.warehouse_id, "status": rec.status},
        }
    if et == "STOCK_TRANSFER":
        rec = db.execute(select(StockTransfer).where(and_(StockTransfer.id == entity_id, StockTransfer.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"StockTransfer '{entity_id}' not found.")
        return {
            "module": "INVENTORY", "entity_ref": rec.transfer_number,
            "title": f"Stock Transfer {rec.transfer_number}",
            "requester_id": rec.submitted_by or rec.created_by,
            "snapshot_json": {"transfer_number": rec.transfer_number, "source_warehouse_id": rec.source_warehouse_id, "destination_warehouse_id": rec.destination_warehouse_id, "status": rec.status},
        }
    if et == "LEAVE_REQUEST":
        rec = db.execute(select(LeaveRequest).where(and_(LeaveRequest.id == entity_id, LeaveRequest.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"LeaveRequest '{entity_id}' not found.")
        return {
            "module": "HR", "entity_ref": rec.request_number,
            "title": f"Leave Request {rec.request_number} ({rec.requested_days}d)",
            "requester_id": rec.created_by,
            "snapshot_json": {"request_number": rec.request_number, "start_date": rec.start_date.isoformat(), "end_date": rec.end_date.isoformat(), "requested_days": str(rec.requested_days), "status": rec.status},
        }
    if et == "ATTENDANCE_CORRECTION":
        rec = db.execute(select(AttendanceCorrection).where(and_(AttendanceCorrection.id == entity_id, AttendanceCorrection.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"AttendanceCorrection '{entity_id}' not found.")
        return {
            "module": "HR", "entity_ref": f"ATTC-{rec.id[:8]}",
            "title": "Attendance Correction Request",
            "requester_id": getattr(rec, "requested_by", None),
            "snapshot_json": {"id": rec.id, "status": rec.status, "reason": getattr(rec, "reason", None)},
        }
    if et == "EMPLOYEE_CHANGE":
        rec = db.execute(select(EmploymentContract).where(and_(EmploymentContract.id == entity_id, EmploymentContract.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"EmploymentContract '{entity_id}' not found.")
        return {
            "module": "HR", "entity_ref": rec.contract_number,
            "title": f"Employment Contract {rec.contract_number}",
            "amount": Decimal(str(rec.base_salary)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {
                "contract_number": rec.contract_number,
                "contract_type": rec.contract_type,
                "current_version_number": rec.current_version_number,
                "status": rec.status,
            },
        }
    if et == "PAYROLL_RUN":
        rec = db.execute(select(PayrollRun).where(and_(PayrollRun.id == entity_id, PayrollRun.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"PayrollRun '{entity_id}' not found.")
        return {
            "module": "HR", "entity_ref": rec.run_number,
            "title": f"Payroll Run {rec.run_number} (Non-GL)",
            "amount": Decimal(str(rec.total_gross)), "currency": rec.currency,
            "preparer_id": rec.created_by,
            "snapshot_json": {"run_number": rec.run_number, "total_gross": str(rec.total_gross), "total_net": str(rec.total_net), "employee_count": rec.employee_count, "gl_posted": False, "payment_executed": False},
        }
    if et == "PROJECT_ACTIVATION":
        rec = db.execute(select(Project).where(and_(Project.id == entity_id, Project.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"Project '{entity_id}' not found.")
        return {
            "module": "PROJECTS", "entity_ref": rec.project_code,
            "title": f"Project {rec.project_code}: {rec.name}",
            "amount": Decimal(str(rec.budget_amount)), "currency": rec.currency,
            "requester_id": rec.created_by,
            "snapshot_json": {"project_code": rec.project_code, "name": rec.name, "budget_amount": str(rec.budget_amount), "status": rec.status},
        }
    if et == "PROJECT_BUDGET":
        rec = db.execute(select(ProjectBudgetRevision).where(and_(ProjectBudgetRevision.id == entity_id, ProjectBudgetRevision.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"ProjectBudgetRevision '{entity_id}' not found.")
        return {
            "module": "PROJECTS", "entity_ref": f"PBR-{rec.version_number}",
            "title": f"Project Budget Revision #{rec.version_number}",
            "amount": Decimal(str(rec.new_budget)), "currency": rec.currency,
            "requester_id": rec.requested_by,
            "snapshot_json": {"version_number": rec.version_number, "previous_budget": str(rec.previous_budget), "new_budget": str(rec.new_budget), "status": rec.status},
        }
    if et == "TIMESHEET":
        rec = db.execute(select(TimesheetEntry).where(and_(TimesheetEntry.id == entity_id, TimesheetEntry.business_id == business_id))).scalar_one_or_none()
        if not rec:
            raise ApprovalNotFoundError(f"TimesheetEntry '{entity_id}' not found.")
        labor_cost = (
            (Decimal(str(rec.hours)) * Decimal(str(rec.hourly_cost_rate))).quantize(Decimal("0.0001"))
            if rec.hourly_cost_rate is not None
            else None
        )
        return {
            "module": "PROJECTS", "entity_ref": f"TS-{rec.id[:8]}",
            "title": f"Timesheet {rec.work_date.isoformat()} ({rec.hours}h)",
            "amount": labor_cost,
            "requester_id": rec.created_by,
            "snapshot_json": {"work_date": rec.work_date.isoformat(), "hours": str(rec.hours), "has_hourly_rate": rec.hourly_cost_rate is not None, "status": rec.status},
        }
    raise ApprovalError(f"Source record extraction not supported for entity_type '{et}'.")


def submit_module_record(
    db: Session,
    *,
    organization_id: str,
    business_id: str,
    actor_id: str,
    actor_role: str,
    entity_type: str,
    entity_id: str,
    workflow_id: str | None = None,
    priority: str = "NORMAL",
    comment: str | None = None,
    idempotency_key: str | None = None,
) -> ApprovalInstance:
    meta = extract_source_record(db, business_id=business_id, entity_type=entity_type, entity_id=entity_id)
    return ApprovalEngineService.submit_for_approval(
        db,
        organization_id=organization_id,
        business_id=business_id,
        actor_id=actor_id,
        actor_role=actor_role,
        module=meta["module"],
        entity_type=entity_type,
        transaction_type="DEFAULT",
        entity_id=entity_id,
        entity_ref=meta["entity_ref"],
        title=meta["title"],
        department=meta.get("department"),
        amount=meta.get("amount"),
        currency=meta.get("currency"),
        priority=priority,
        workflow_id=workflow_id,
        requester_id=meta.get("requester_id"),
        preparer_id=meta.get("preparer_id"),
        last_editor_id=meta.get("last_editor_id"),
        snapshot_json=meta["snapshot_json"],
        comment=comment,
        idempotency_key=idempotency_key,
    )


def authorize_and_record_module_approval(
    db: Session,
    *,
    business_id: str,
    organization_id: str | None = None,
    module: str,
    entity_type: str,
    entity_id: str,
    actor_id: str,
    actor_role: str,
    record_created_by: str | None,
    record_description: str,
    target_entity: str,
    amount: Decimal | None = None,
    currency: str | None = None,
    department: str | None = None,
    comment: str | None = None,
    allow_emergency_override: bool = False,
    emergency_reason: str | None = None,
    error_cls: type[Exception] = PermissionError,
) -> tuple[bool, bool, str | None]:
    """WP-50A: Route module approval decisions through the Universal Approval Engine
    whenever a PENDING ApprovalInstance exists or an active workflow matches.

    Returns `(is_self_approved, is_fully_approved, instance_id)`:
    - If no active workflow/instance exists for this module/entity, enforces
      `MakerCheckerService.assert_can_approve(...)` directly and returns
      `(is_self, True, None)` (100% backward compatible).
    - If a multi-stage universal workflow is only partially approved (still `PENDING`
      after this actor's decision), returns `(is_self, False, inst.id)` so the caller
      keeps the source business record in pending/submitted state until final approval!
    - Preserves atomicity in the caller's DB transaction: any SoD or conflict error
      aborts both the approval decision and the source record transition together.
    """
    ent_u = entity_type.strip().upper()
    mod_u = module.strip().upper()
    inst = db.execute(
        select(ApprovalInstance).where(
            and_(
                ApprovalInstance.business_id == business_id,
                ApprovalInstance.entity_type == ent_u,
                ApprovalInstance.entity_id == entity_id,
                ApprovalInstance.status == "PENDING",
            )
        )
    ).scalar_one_or_none()

    if inst is None:
        match = ApprovalEngineService.resolve_matching_workflow(
            db,
            business_id=business_id,
            module=mod_u,
            entity_type=ent_u,
            amount=amount,
            currency=currency,
            department=department,
        )
        if match is None:
            is_self = MakerCheckerService.assert_can_approve(
                db,
                business_id=business_id,
                actor_id=actor_id,
                actor_role=actor_role,
                record_created_by=record_created_by,
                record_description=record_description,
                target_entity=target_entity,
                target_id=entity_id,
                allow_emergency_override=allow_emergency_override,
                emergency_reason=emergency_reason,
            )
            return is_self, True, None

        wf, _ = match
        org_id = organization_id or wf.organization_id
        submitter_id = record_created_by or actor_id
        submitter_role = actor_role
        if submitter_id != actor_id:
            lookup_role = db.execute(
                select(OrganizationMembership.role).where(
                    and_(
                        OrganizationMembership.organization_id == org_id,
                        OrganizationMembership.user_id == submitter_id,
                    )
                )
            ).scalar_one_or_none()
            submitter_role = lookup_role.lower() if lookup_role else "member"
        try:
            inst = ApprovalEngineService.submit_for_approval(
                db,
                organization_id=org_id,
                business_id=business_id,
                actor_id=submitter_id,
                actor_role=submitter_role,
                module=mod_u,
                entity_type=ent_u,
                transaction_type="DEFAULT",
                entity_id=entity_id,
                entity_ref=record_description[:128],
                title=record_description[:240],
                department=department,
                amount=amount,
                currency=currency,
                workflow_id=wf.id,
                requester_id=record_created_by,
                last_editor_id=record_created_by,
                snapshot_json={"entity_type": ent_u, "entity_id": entity_id, "amount": str(amount) if amount is not None else None},
                comment="Auto-routed via WP-50A Universal Approval Engine bridge.",
            )
        except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError, ApprovalForbiddenError) as exc:
            raise error_cls(str(exc)) from exc

    try:
        updated = ApprovalEngineService.approve_instance(
            db,
            business_id=business_id,
            instance_id=inst.id,
            actor_id=actor_id,
            actor_role=actor_role,
            comment=comment,
            skip_source_sync=True,
        )
    except ApprovalForbiddenError as exc:
        raise MakerCheckerViolationError(str(exc)) from exc
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError) as exc:
        raise error_cls(str(exc)) from exc

    return updated.is_self_approved, (updated.status == "APPROVED"), updated.id


def sync_module_negative_decision(
    db: Session,
    *,
    business_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    actor_id: str,
    actor_role: str,
    reason: str | None = None,
    error_cls: type[Exception] = ValueError,
) -> str | None:
    """WP-50R: Propagate module-initiated reject/return/cancel to any PENDING universal instance.

    Runs inside the caller's DB transaction with `skip_source_sync=True` so source records
    and universal approval instances can never diverge. Returns the instance ID if synced.
    """
    ent_u = entity_type.strip().upper()
    inst = db.execute(
        select(ApprovalInstance).where(
            and_(
                ApprovalInstance.business_id == business_id,
                ApprovalInstance.entity_type == ent_u,
                ApprovalInstance.entity_id == entity_id,
                ApprovalInstance.status == "PENDING",
            )
        )
    ).scalar_one_or_none()
    if inst is None:
        return None

    act = action.strip().lower()
    comment = (reason or "").strip() or None
    try:
        if act == "reject":
            ApprovalEngineService.reject_instance(
                db,
                business_id=business_id,
                instance_id=inst.id,
                actor_id=actor_id,
                actor_role=actor_role,
                comment=comment,
                skip_source_sync=True,
            )
        elif act == "return":
            ApprovalEngineService.return_for_correction(
                db,
                business_id=business_id,
                instance_id=inst.id,
                actor_id=actor_id,
                actor_role=actor_role,
                comment=comment,
                skip_source_sync=True,
            )
        elif act == "cancel":
            ApprovalEngineService.cancel_instance(
                db,
                business_id=business_id,
                instance_id=inst.id,
                actor_id=actor_id,
                actor_role=actor_role,
                comment=comment,
                skip_source_sync=True,
            )
        else:
            raise ApprovalError(f"Unsupported negative approval sync action '{action}'.")
    except ApprovalForbiddenError as exc:
        raise MakerCheckerViolationError(str(exc)) from exc
    except (ApprovalError, ApprovalConflictError, ApprovalNotFoundError) as exc:
        raise error_cls(str(exc)) from exc
    return inst.id


def apply_universal_decision_to_source_record(
    db: Session,
    *,
    inst: ApprovalInstance,
    final_action: str,
    actor_id: str,
    actor_role: str,
    reason: str | None = None,
) -> bool:
    """WP-50R: Atomically write back a terminal/negative universal approval decision
    to the authoritative WP-40..45 source business record (including real subledger effects).

    Safeguards:
    - Runs strictly inside the caller's DB transaction; any domain failure aborts both.
    - Passes `_from_universal_engine=True` so module services never recurse back into the engine.
    - No-ops cleanly if the source row does not exist or is no longer in a pending/review state.
    - Strictly preserves `post_to_gl=False` and `payment_executed=False`.
    """
    from app.services.crm_service import CrmService
    from app.services.finance.loans_and_equity_service import LoansAndEquityService
    from app.services.finance.maker_checker_service import record_financial_audit_event
    from app.services.hr_service import HrService
    from app.services.inventory_ops_service import InventoryOpsService
    from app.services.procurement_service import ProcurementService
    from app.services.projects_service import ProjectsService

    et = inst.entity_type.strip().upper()
    act = final_action.strip().lower()
    biz_id = inst.business_id
    eid = inst.entity_id
    note = (reason or "").strip() or f"{act.capitalize()}d via universal approval {inst.entity_ref}."
    is_self = bool(inst.is_self_approved)

    try:
        if et == "PURCHASE_REQUEST":
            rec = db.execute(select(PurchaseRequest).where(and_(PurchaseRequest.id == eid, PurchaseRequest.business_id == biz_id))).scalar_one_or_none()
            if not rec:
                return False
            if act == "approve" and rec.status in (PurchaseRequestStatus.SUBMITTED.value, PurchaseRequestStatus.UNDER_REVIEW.value):
                ProcurementService.transition_pr(db, business_id=biz_id, pr_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return") and rec.status in (PurchaseRequestStatus.SUBMITTED.value, PurchaseRequestStatus.UNDER_REVIEW.value):
                ProcurementService.transition_pr(db, business_id=biz_id, pr_id=eid, action=act, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "cancel" and rec.status not in (PurchaseRequestStatus.CONVERTED.value, PurchaseRequestStatus.CLOSED.value, PurchaseRequestStatus.CANCELLED.value):
                ProcurementService.transition_pr(db, business_id=biz_id, pr_id=eid, action="cancel", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "PURCHASE_ORDER":
            po = db.execute(select(PurchaseOrder).where(and_(PurchaseOrder.id == eid, PurchaseOrder.business_id == biz_id))).scalar_one_or_none()
            if not po:
                return False
            link = db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po.id)).scalar_one_or_none()
            wf_status = link.workflow_status if link else po.status
            if act == "approve" and wf_status == PoWorkflowStatus.PENDING_APPROVAL.value:
                ProcurementService.po_action(db, business_id=biz_id, po_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return") and wf_status == PoWorkflowStatus.PENDING_APPROVAL.value:
                ProcurementService.po_action(db, business_id=biz_id, po_id=eid, action="reject", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "cancel" and wf_status not in (PoWorkflowStatus.RECEIVED.value, PoWorkflowStatus.CLOSED.value, PoWorkflowStatus.CANCELLED.value):
                ProcurementService.po_action(db, business_id=biz_id, po_id=eid, action="cancel", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "LOAN_REQUEST":
            loan = db.execute(select(LoanFacility).where(and_(LoanFacility.id == eid, LoanFacility.business_id == biz_id))).scalar_one_or_none()
            if not loan:
                return False
            if act == "approve" and loan.status == LoanFacilityStatus.PENDING_APPROVAL.value:
                LoansAndEquityService.approve_loan_facility(db, business_id=biz_id, loan_id=eid, actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act == "reject" and loan.status == LoanFacilityStatus.PENDING_APPROVAL.value:
                LoansAndEquityService.reject_loan_facility(db, business_id=biz_id, loan_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "cancel" and loan.status in (LoanFacilityStatus.DRAFT.value, LoanFacilityStatus.PENDING_APPROVAL.value):
                LoansAndEquityService.cancel_loan_facility(db, business_id=biz_id, loan_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "return" and loan.status == LoanFacilityStatus.PENDING_APPROVAL.value:
                loan.status = LoanFacilityStatus.DRAFT.value
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category="LOAN_RETURNED", target_entity="LoanFacility", target_id=loan.id, change_summary={"facility_code": loan.facility_code, "status": loan.status}, rationale=note)
                db.flush()
                return True
            return False

        if et == "LOAN_DISBURSEMENT":
            tx = db.execute(select(LoanTransaction).where(and_(LoanTransaction.id == eid, LoanTransaction.business_id == biz_id))).scalar_one_or_none()
            if not tx or tx.status != FinancingTxStatus.SUBMITTED.value:
                return False
            if act == "approve":
                LoansAndEquityService.approve_loan_transaction(db, business_id=biz_id, tx_id=eid, actor_id=actor_id, actor_role=actor_role, post_to_gl=False, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "cancel"):
                LoansAndEquityService.reject_loan_transaction(db, business_id=biz_id, tx_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "return":
                tx.status = FinancingTxStatus.DRAFT.value
                tx.rejection_reason = note
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category="LOAN_TX_RETURNED", target_entity="LoanTransaction", target_id=tx.id, change_summary={"status": tx.status}, rationale=note)
                db.flush()
                return True
            return False

        if et == "EQUITY_TRANSACTION":
            tx = db.execute(select(EquityTransaction).where(and_(EquityTransaction.id == eid, EquityTransaction.business_id == biz_id))).scalar_one_or_none()
            if not tx or tx.status != FinancingTxStatus.SUBMITTED.value:
                return False
            if act == "approve":
                LoansAndEquityService.approve_equity_transaction(db, business_id=biz_id, tx_id=eid, actor_id=actor_id, actor_role=actor_role, post_to_gl=False, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "cancel"):
                LoansAndEquityService.reject_equity_transaction(db, business_id=biz_id, tx_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "return":
                tx.status = FinancingTxStatus.DRAFT.value
                tx.rejection_reason = note
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category="EQUITY_TX_RETURNED", target_entity="EquityTransaction", target_id=tx.id, change_summary={"status": tx.status}, rationale=note)
                db.flush()
                return True
            return False

        if et == "CONTRACT_EXCEPTION":
            c = db.execute(select(CrmContract).where(and_(CrmContract.id == eid, CrmContract.business_id == biz_id))).scalar_one_or_none()
            if not c:
                return False
            if act == "approve" and c.status == CrmContractStatus.PENDING_APPROVAL.value:
                CrmService.approve_contract(db, business_id=biz_id, contract_id=eid, actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return") and c.status == CrmContractStatus.PENDING_APPROVAL.value:
                CrmService.reject_contract(db, business_id=biz_id, contract_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "cancel" and c.status in (CrmContractStatus.DRAFT.value, CrmContractStatus.REVIEW.value, CrmContractStatus.PENDING_APPROVAL.value):
                CrmService.cancel_or_terminate_contract(db, business_id=biz_id, contract_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "STOCK_TRANSFER":
            tr = db.execute(select(StockTransfer).where(and_(StockTransfer.id == eid, StockTransfer.business_id == biz_id))).scalar_one_or_none()
            if not tr:
                return False
            if act == "approve" and tr.status == TransferStatus.SUBMITTED.value:
                InventoryOpsService.transition_transfer(db, business_id=biz_id, transfer_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return") and tr.status == TransferStatus.SUBMITTED.value:
                InventoryOpsService.transition_transfer(db, business_id=biz_id, transfer_id=eid, action="reject", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "cancel" and tr.status not in (
                TransferStatus.DISPATCHED.value,
                TransferStatus.IN_TRANSIT.value,
                TransferStatus.PARTIALLY_RECEIVED.value,
                TransferStatus.RECEIVED.value,
                TransferStatus.CANCELLED.value,
            ):
                InventoryOpsService.transition_transfer(db, business_id=biz_id, transfer_id=eid, action="cancel", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "STOCK_ADJUSTMENT":
            sc = db.execute(select(StockCount).where(and_(StockCount.id == eid, StockCount.business_id == biz_id))).scalar_one_or_none()
            if not sc or sc.status != StockCountStatus.SUBMITTED.value:
                return False
            if act == "approve":
                InventoryOpsService.approve_stock_count(db, business_id=biz_id, count_id=eid, actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return", "cancel"):
                InventoryOpsService.reject_stock_count(db, business_id=biz_id, count_id=eid, actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "LEAVE_REQUEST":
            lr = db.execute(select(LeaveRequest).where(and_(LeaveRequest.id == eid, LeaveRequest.business_id == biz_id))).scalar_one_or_none()
            if not lr:
                return False
            if act == "approve" and lr.status in (LeaveStatus.SUBMITTED.value, LeaveStatus.UNDER_REVIEW.value):
                HrService.transition_leave(db, business_id=biz_id, leave_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return") and lr.status in (LeaveStatus.SUBMITTED.value, LeaveStatus.UNDER_REVIEW.value):
                HrService.transition_leave(db, business_id=biz_id, leave_id=eid, action="reject", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            if act == "cancel" and lr.status not in (LeaveStatus.REJECTED.value, LeaveStatus.CANCELLED.value, LeaveStatus.COMPLETED.value):
                HrService.transition_leave(db, business_id=biz_id, leave_id=eid, action="cancel", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "ATTENDANCE_CORRECTION":
            corr = db.execute(select(AttendanceCorrection).where(and_(AttendanceCorrection.id == eid, AttendanceCorrection.business_id == biz_id))).scalar_one_or_none()
            if not corr or corr.status != "PENDING":
                return False
            HrService.review_attendance_correction(db, business_id=biz_id, correction_id=eid, approve=(act == "approve"), actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True)
            return True

        if et == "EMPLOYEE_CHANGE":
            ec = db.execute(select(EmploymentContract).where(and_(EmploymentContract.id == eid, EmploymentContract.business_id == biz_id))).scalar_one_or_none()
            if not ec or ec.status not in (HrContractStatus.DRAFT.value, HrContractStatus.SUBMITTED.value):
                return False
            if act == "approve":
                HrService.approve_contract(db, business_id=biz_id, contract_id=eid, actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return", "cancel"):
                ec.status = HrContractStatus.DRAFT.value
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category=f"HR_CONTRACT_{act.upper()}", target_entity="EmploymentContract", target_id=ec.id, change_summary={"contract_number": ec.contract_number, "status": ec.status}, rationale=note)
                db.flush()
                return True
            return False

        if et == "PAYROLL_RUN":
            run = db.execute(select(PayrollRun).where(and_(PayrollRun.id == eid, PayrollRun.business_id == biz_id))).scalar_one_or_none()
            if not run or run.status != PayrollRunStatus.REVIEWED.value:
                return False
            if act == "approve":
                HrService.transition_payroll_run(db, business_id=biz_id, run_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return", "cancel"):
                # Return payroll run back to CALCULATED (non-GL, non-paid) and clear prior review metadata so re-review is required.
                run.status = PayrollRunStatus.CALCULATED.value
                run.reviewed_by = None
                run.reviewed_at = None
                run.gl_posted = False
                run.payment_executed = False
                for ps in run.payslips:
                    ps.status = run.status
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category=f"HR_PAYROLL_{act.upper()}", target_entity="PayrollRun", target_id=run.id, change_summary={"run_number": run.run_number, "status": run.status, "gl_posted": False, "payment_executed": False}, rationale=note)
                db.flush()
                return True
            return False

        if et == "PROJECT_ACTIVATION":
            prj = db.execute(select(Project).where(and_(Project.id == eid, Project.business_id == biz_id))).scalar_one_or_none()
            if not prj:
                return False
            if act == "approve" and prj.status in (ProjectStatus.DRAFT.value, ProjectStatus.PLANNING.value):
                ProjectsService.transition_project(db, business_id=biz_id, project_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return") and prj.status in (ProjectStatus.DRAFT.value, ProjectStatus.PLANNING.value):
                prj.status = ProjectStatus.DRAFT.value
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category=f"PRJ_{act.upper()}", target_entity="Project", target_id=prj.id, change_summary={"project_code": prj.project_code, "status": prj.status}, rationale=note)
                db.flush()
                return True
            if act == "cancel" and prj.status in (ProjectStatus.DRAFT.value, ProjectStatus.PLANNING.value, ProjectStatus.APPROVED.value, ProjectStatus.ACTIVE.value, ProjectStatus.ON_HOLD.value):
                ProjectsService.transition_project(db, business_id=biz_id, project_id=eid, action="cancel", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False

        if et == "PROJECT_BUDGET":
            rev = db.execute(select(ProjectBudgetRevision).where(and_(ProjectBudgetRevision.id == eid, ProjectBudgetRevision.business_id == biz_id))).scalar_one_or_none()
            if not rev or rev.status != "SUBMITTED":
                return False
            if act == "approve":
                ProjectsService.approve_budget_revision(db, business_id=biz_id, revision_id=eid, actor_id=actor_id, actor_role=actor_role, _from_universal_engine=True)
                return True
            if act in ("reject", "return", "cancel"):
                rev.status = "REJECTED" if act == "reject" else ("RETURNED" if act == "return" else "CANCELLED")
                record_financial_audit_event(db, business_id=biz_id, actor_id=actor_id, actor_role=actor_role, event_category=f"PRJ_BUDGET_{act.upper()}", target_entity="ProjectBudgetRevision", target_id=rev.id, change_summary={"version": rev.version_number, "status": rev.status}, rationale=note)
                db.flush()
                return True
            return False

        if et == "TIMESHEET":
            ts = db.execute(select(TimesheetEntry).where(and_(TimesheetEntry.id == eid, TimesheetEntry.business_id == biz_id))).scalar_one_or_none()
            if not ts or ts.status != TimesheetStatus.SUBMITTED.value:
                return False
            if act == "approve":
                ProjectsService.transition_timesheet(db, business_id=biz_id, ts_id=eid, action="approve", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True, _universal_is_self_approved=is_self)
                return True
            if act in ("reject", "return", "cancel"):
                ProjectsService.transition_timesheet(db, business_id=biz_id, ts_id=eid, action="reject", actor_id=actor_id, actor_role=actor_role, reason=note, _from_universal_engine=True)
                return True
            return False
    except (PermissionError, MakerCheckerViolationError) as exc:
        raise ApprovalForbiddenError(str(exc)) from exc
    except LookupError as exc:
        raise ApprovalNotFoundError(str(exc)) from exc
    except RuntimeError as exc:
        raise ApprovalConflictError(str(exc)) from exc
    except ValueError as exc:
        raise ApprovalError(str(exc)) from exc
    return False
