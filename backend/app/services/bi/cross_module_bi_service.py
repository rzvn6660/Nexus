"""WP-46 Unified Cross-Module BI, Executive Intelligence & Data Quality Service.

Connects all NEXUS source-of-truth modules (Finance, WP-40 Loans & Equity,
WP-41 CRM & Contracts, WP-42 Procurement, WP-43 Multi-Warehouse Inventory,
WP-44 HR & Payroll, WP-45 Projects & Timesheets) with:
- Strict tenant isolation (`business_id`).
- Strict currency separation (never blending currencies without verified FX).
- Strict permission masking (HR payroll totals restricted to owner/admin).
- Zero fabricated zeros when data/posted GL entries are unavailable.
- Zero double-counting across POs, GRNs, AP bills, inventory, payroll, and project labor.
- Read-only diagnostics (never silently mutates source-of-truth financial records).
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, asc, desc, func, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.gateway import _sanitize_csv_cell
from app.models.bi_saved_report import BISavedReport
from app.models.crm import CrmContract, CrmCustomer, CrmOpportunity
from app.models.finance.commercial import PurchaseOrder
from app.models.finance.inventory_movement import InventoryMovement
from app.models.finance.journal import JournalEntry, JournalEntryStatus
from app.models.finance.loans_and_equity import LoanFacility
from app.models.finance.payables import VendorBill
from app.models.finance.receivables import Invoice
from app.models.hr import Employee, PayrollRun, PayrollRunStatus
from app.models.inventory_ops import InventoryValuationLayer, WarehouseStockBalance
from app.models.procurement import ProcurementPoLink, PurchaseRequest
from app.models.projects import (
    Project,
    ProjectAllocation,
    ProjectCostEntry,
    TimesheetEntry,
    TimesheetStatus,
)
from app.services.approval_engine_service import ApprovalEngineService
from app.services.bi.cross_module_metrics import CROSS_MODULE_METRICS
from app.services.crm_service import CrmService
from app.services.finance.loans_and_equity_service import LoansAndEquityService
from app.services.finance.maker_checker_service import record_financial_audit_event
from app.services.hr_service import HrService
from app.services.inventory_ops_service import InventoryOpsService
from app.services.procurement_service import ProcurementService
from app.services.projects_service import ProjectsService

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")
ZERO = Decimal(0)
AR_ISSUED = ("ISSUED", "PARTIALLY_PAID", "PAID")
AP_APPROVED = ("APPROVED", "PARTIALLY_PAID", "PAID")


def _q4(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q4, rounding=ROUND_HALF_UP)


def _q2(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q2, rounding=ROUND_HALF_UP)


def _delta(curr: Decimal | None, prev: Decimal | None) -> tuple[str | None, str | None]:
    if curr is None or prev is None:
        return None, None
    diff = _q4(curr - prev)
    if prev == 0:
        return str(diff), None
    pct = _q2(diff * Decimal(100) / prev)
    return str(diff), str(pct)


def _aging_bucket(due: date, ref: date) -> str:
    days = (ref - due).days
    if days <= 0:
        return "current"
    if days <= 30:
        return "1_30"
    if days <= 60:
        return "31_60"
    if days <= 90:
        return "61_90"
    return "90_plus"


class CrossModuleBiError(ValueError):
    """Invalid BI filter or metric identifier."""


class CrossModuleBiForbiddenError(PermissionError):
    """Caller lacks permission for restricted BI data or drilldown."""


class CrossModuleBiNotFoundError(LookupError):
    """Saved report or resource not found."""


class CrossModuleBIService:
    """Unified read-only analytics engine across all NEXUS operational and finance modules."""

    @staticmethod
    def _is_hr_role(role: str) -> bool:
        return HrService.is_payroll_privileged_role(role)

    @classmethod
    def _ar_ap_snapshot(
        cls,
        db: Session,
        *,
        business_id: str,
        start_d: date,
        end_d: date,
        currency: str | None = None,
        customer_id: str | None = None,
        supplier_id: str | None = None,
    ) -> dict[str, Any]:
        inv_filters = [
            Invoice.business_id == business_id,
            Invoice.status.in_(AR_ISSUED),
            Invoice.invoice_date >= start_d,
            Invoice.invoice_date <= end_d,
        ]
        if currency:
            inv_filters.append(Invoice.currency == currency)
        if customer_id:
            if customer_id.isdigit():
                inv_filters.append(Invoice.customer_id == int(customer_id))
            else:
                crm_cust = db.get(CrmCustomer, customer_id)
                if crm_cust and crm_cust.business_id == business_id and crm_cust.finance_customer_id is not None:
                    inv_filters.append(Invoice.customer_id == crm_cust.finance_customer_id)
                else:
                    inv_filters.append(Invoice.customer_id == -1)
        invs = list(db.execute(select(Invoice).where(and_(*inv_filters))).scalars().all())

        ar_by_cur: dict[str, Decimal] = {}
        ar_open_by_cur: dict[str, Decimal] = {}
        ar_aging: dict[str, dict[str, Decimal]] = {}
        for inv in invs:
            cur = inv.currency
            ar_by_cur[cur] = ar_by_cur.get(cur, ZERO) + _q4(inv.total_amount)
            rem = _q4(max(ZERO, _q4(inv.total_amount) - _q4(inv.amount_paid)))
            if inv.status != "PAID" and rem > 0:
                ar_open_by_cur[cur] = ar_open_by_cur.get(cur, ZERO) + rem
                bkt = _aging_bucket(inv.due_date, end_d)
                ag = ar_aging.setdefault(cur, {"current": ZERO, "1_30": ZERO, "31_60": ZERO, "61_90": ZERO, "90_plus": ZERO})
                ag[bkt] += rem

        bill_filters = [
            VendorBill.business_id == business_id,
            VendorBill.status.in_(AP_APPROVED),
            VendorBill.bill_date >= start_d,
            VendorBill.bill_date <= end_d,
        ]
        if currency:
            bill_filters.append(VendorBill.currency == currency)
        if supplier_id:
            bill_filters.append(VendorBill.supplier_id == supplier_id)
        bills = list(db.execute(select(VendorBill).where(and_(*bill_filters))).scalars().all())

        ap_by_cur: dict[str, Decimal] = {}
        ap_open_by_cur: dict[str, Decimal] = {}
        ap_aging: dict[str, dict[str, Decimal]] = {}
        for b in bills:
            cur = b.currency
            ap_by_cur[cur] = ap_by_cur.get(cur, ZERO) + _q4(b.total_amount)
            rem = _q4(max(ZERO, _q4(b.total_amount) - _q4(b.amount_paid)))
            if b.status != "PAID" and rem > 0:
                ap_open_by_cur[cur] = ap_open_by_cur.get(cur, ZERO) + rem
                bkt = _aging_bucket(b.due_date, end_d)
                ag = ap_aging.setdefault(cur, {"current": ZERO, "1_30": ZERO, "31_60": ZERO, "61_90": ZERO, "90_plus": ZERO})
                ag[bkt] += rem

        return {
            "ar_invoiced": {k: str(_q4(v)) for k, v in sorted(ar_by_cur.items())},
            "ar_outstanding": {k: str(_q4(v)) for k, v in sorted(ar_open_by_cur.items())},
            "ar_aging": {k: {bk: str(_q4(bv)) for bk, bv in v.items()} for k, v in sorted(ar_aging.items())},
            "ap_billed": {k: str(_q4(v)) for k, v in sorted(ap_by_cur.items())},
            "ap_outstanding": {k: str(_q4(v)) for k, v in sorted(ap_open_by_cur.items())},
            "ap_aging": {k: {bk: str(_q4(bv)) for bk, bv in v.items()} for k, v in sorted(ap_aging.items())},
            "invoice_count": len(invs),
            "bill_count": len(bills),
        }

    @classmethod
    def get_executive_intelligence(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_role: str,
        period_start: date | None = None,
        period_end: date | None = None,
        currency: str | None = None,
        department_id: str | None = None,
        project_id: str | None = None,
        customer_id: str | None = None,
        supplier_id: str | None = None,
        warehouse_id: str | None = None,
    ) -> dict[str, Any]:
        end_d = period_end or datetime.now(UTC).date()
        start_d = period_start or date(end_d.year, end_d.month, 1)
        if end_d < start_d:
            raise CrossModuleBiError("period_end must be on or after period_start.")
        span_days = (end_d - start_d).days + 1
        prev_end = start_d - timedelta(days=1)
        prev_start = prev_end - timedelta(days=span_days - 1)
        cur_filter = currency.strip().upper() if currency else None
        is_hr = cls._is_hr_role(actor_role)

        # GL status check (read-only; NEVER fabricates zero revenue/expense when accounting inactive!)
        posted_gl_cnt = int(
            db.execute(
                select(func.count(JournalEntry.id)).where(
                    and_(
                        JournalEntry.business_id == business_id,
                        JournalEntry.status == JournalEntryStatus.POSTED.value,
                        JournalEntry.accounting_date >= start_d,
                        JournalEntry.accounting_date <= end_d,
                    )
                )
            ).scalar_one()
        )
        fin_curr = cls._ar_ap_snapshot(
            db, business_id=business_id, start_d=start_d, end_d=end_d,
            currency=cur_filter, customer_id=customer_id, supplier_id=supplier_id,
        )
        fin_prev = cls._ar_ap_snapshot(
            db, business_id=business_id, start_d=prev_start, end_d=prev_end,
            currency=cur_filter, customer_id=customer_id, supplier_id=supplier_id,
        )

        # Reuse module BI summaries (no duplicate logic!)
        cap = LoansAndEquityService.get_capital_structure_summary(db, business_id=business_id, as_of_date=end_d).model_dump(mode="json")
        crm = CrmService.get_bi_summary(db, business_id=business_id, as_of_date=end_d).model_dump(mode="json")
        proc = ProcurementService.get_bi_summary(db, business_id=business_id, as_of_date=end_d).model_dump(mode="json")
        inv = InventoryOpsService.get_bi_summary(db, business_id=business_id, as_of_date=end_d).model_dump(mode="json")
        hr_sum = HrService.get_bi_summary(db, business_id=business_id, actor_role=actor_role, as_of_date=end_d).model_dump(mode="json")
        prj = ProjectsService.get_bi_summary(db, business_id=business_id, as_of_date=end_d).model_dump(mode="json")
        apv = ApprovalEngineService.get_bi_summary(db, business_id=business_id)

        # Narrow optional currency filter cleanly
        if cur_filter:
            proc["spend_by_currency"] = [x for x in proc["spend_by_currency"] if x["currency"] == cur_filter]
            inv["valuation_by_currency"] = [x for x in inv["valuation_by_currency"] if x["currency"] == cur_filter]
            prj["budget_by_currency"] = [x for x in prj["budget_by_currency"] if x["currency"] == cur_filter]
            cap["debt_by_currency"] = [x for x in cap.get("debt_by_currency", []) if x["currency"] == cur_filter]
            cap["equity_by_currency"] = [x for x in cap.get("equity_by_currency", []) if x["currency"] == cur_filter]
        if warehouse_id:
            inv["by_warehouse"] = [w for w in inv["by_warehouse"] if w["warehouse_id"] == warehouse_id]
        if project_id:
            prj["projects"] = [p for p in prj["projects"] if p["id"] == project_id]

        # Enforce HR payroll privacy strictly server-side!
        if not is_hr:
            hr_sum["payroll_by_period"] = []
            hr_sum["payroll_by_department"] = []
            hr_sum["payroll_restricted"] = True
        else:
            hr_sum["payroll_restricted"] = False

        # Structured KPI cards with comparison periods & provenance
        kpis: list[dict[str, Any]] = []
        primary_cur = (
            cur_filter
            or next(iter(fin_curr["ar_invoiced"].keys()), None)
            or next(iter(fin_curr["ap_billed"].keys()), None)
        )
        ar_curr_val = Decimal(fin_curr["ar_invoiced"][primary_cur]) if primary_cur and primary_cur in fin_curr["ar_invoiced"] else None
        ar_prev_val = Decimal(fin_prev["ar_invoiced"][primary_cur]) if primary_cur and primary_cur in fin_prev["ar_invoiced"] else None
        ar_d, ar_p = _delta(ar_curr_val, ar_prev_val)
        kpis.append({
            "metric_id": "fin_ar_invoiced", "label": "AR Invoiced", "value": str(ar_curr_val) if ar_curr_val is not None else None,
            "previous_value": str(ar_prev_val) if ar_prev_val is not None else None,
            "change_amount": ar_d, "change_pct": ar_p, "unit": primary_cur or "CURRENCY",
            "nature": "ACTUAL", "status": "AVAILABLE" if ar_curr_val is not None else "NO_DATA_IN_PERIOD",
            "drilldown": True,
        })
        ap_curr_val = Decimal(fin_curr["ap_billed"][primary_cur]) if primary_cur and primary_cur in fin_curr["ap_billed"] else None
        ap_prev_val = Decimal(fin_prev["ap_billed"][primary_cur]) if primary_cur and primary_cur in fin_prev["ap_billed"] else None
        ap_d, ap_p = _delta(ap_curr_val, ap_prev_val)
        kpis.append({
            "metric_id": "fin_ap_billed", "label": "AP Vendor Bills", "value": str(ap_curr_val) if ap_curr_val is not None else None,
            "previous_value": str(ap_prev_val) if ap_prev_val is not None else None,
            "change_amount": ap_d, "change_pct": ap_p, "unit": primary_cur or "CURRENCY",
            "nature": "ACTUAL", "status": "AVAILABLE" if ap_curr_val is not None else "NO_DATA_IN_PERIOD",
            "drilldown": True,
        })
        kpis.append({
            "metric_id": "fin_gl_posted_entries", "label": "Posted GL Journals", "value": str(posted_gl_cnt),
            "previous_value": None, "change_amount": None, "change_pct": None, "unit": "COUNT",
            "nature": "ACTUAL", "status": "AVAILABLE" if posted_gl_cnt > 0 else "ACCOUNTING_NOT_ACTIVE",
            "drilldown": False,
        })
        kpis.append({
            "metric_id": "inv_available_qty", "label": "Available Inventory", "value": inv["total_available_qty"],
            "previous_value": None, "change_amount": None, "change_pct": None, "unit": "UNITS",
            "nature": "ACTUAL", "status": "AVAILABLE", "drilldown": True,
        })
        kpis.append({
            "metric_id": "hr_headcount_active", "label": "Active Headcount",
            "value": str(hr_sum["headcount_by_status"].get("ACTIVE", 0)),
            "previous_value": None, "change_amount": None, "change_pct": None, "unit": "EMPLOYEES",
            "nature": "ACTUAL", "status": "AVAILABLE", "drilldown": True,
        })
        kpis.append({
            "metric_id": "prj_portfolio_progress", "label": "Project Avg Progress", "value": prj["avg_progress_pct"],
            "previous_value": None, "change_amount": None, "change_pct": None, "unit": "PERCENT",
            "nature": "CALCULATED", "status": "AVAILABLE" if prj["project_count"] > 0 else "NO_DATA_IN_PERIOD",
            "drilldown": True,
        })

        return {
            "business_id": business_id,
            "period": {"start": start_d.isoformat(), "end": end_d.isoformat(), "comparison_start": prev_start.isoformat(), "comparison_end": prev_end.isoformat()},
            "filters": {"currency": cur_filter, "department_id": department_id, "project_id": project_id, "customer_id": customer_id, "supplier_id": supplier_id, "warehouse_id": warehouse_id},
            "freshness": {"computed_at": datetime.now(UTC).isoformat(), "source_mode": "LIVE_TRANSACTIONAL"},
            "gl_status": {
                "posted_entries_in_period": posted_gl_cnt,
                "recognized_revenue": None if posted_gl_cnt == 0 else "USE_FINANCE_STATEMENTS",
                "status": "ACTIVE" if posted_gl_cnt > 0 else "UNAVAILABLE_NO_POSTED_GL",
            },
            "kpis": kpis,
            "domains": {
                "finance": fin_curr,
                "capital": cap,
                "crm": crm,
                "procurement": proc,
                "inventory": inv,
                "hr": hr_sum,
                "projects": prj,
                "approvals": apv,
            },
            "metric_catalog_count": len(CROSS_MODULE_METRICS),
            "note": (
                "All currencies remain strictly separated. Forecasts, commitments, operational costs, and "
                "non-GL valuations are never blended with recognized GL revenue or cash expenditure."
            ),
        }

    # ------------------------------------------------------------------
    # Cross-Module Relationships & Anti-Double-Count Reconciliation
    # ------------------------------------------------------------------
    @classmethod
    def get_cross_module_lineage(
        cls,
        db: Session,
        *,
        business_id: str,
        actor_role: str,
        project_id: str | None = None,
        customer_id: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        is_hr = cls._is_hr_role(actor_role)
        p_filters = [Project.business_id == business_id]
        if project_id:
            p_filters.append(Project.id == project_id)
        if customer_id:
            p_filters.append(Project.customer_id == customer_id)
        projects = list(db.execute(select(Project).where(and_(*p_filters)).order_by(asc(Project.project_code))).scalars().all())
        cust_map = {c.id: c.legal_name for c in db.execute(select(CrmCustomer).where(CrmCustomer.business_id == business_id)).scalars()}
        con_map = {c.id: c.contract_number for c in db.execute(select(CrmContract).where(CrmContract.business_id == business_id)).scalars()}

        links: list[dict[str, Any]] = []
        for p in projects:
            pr_ids = list(db.execute(select(PurchaseRequest.id).where(and_(PurchaseRequest.business_id == business_id, PurchaseRequest.project_ref == p.project_code))).scalars().all())
            po_cnt = int(db.execute(select(func.count(ProcurementPoLink.id)).where(ProcurementPoLink.purchase_request_id.in_(pr_ids))).scalar_one()) if pr_ids else 0
            inv_cost = _q4(db.execute(select(func.coalesce(func.sum(ProjectCostEntry.amount), 0)).where(and_(ProjectCostEntry.project_id == p.id, ProjectCostEntry.source_type == "INVENTORY_MOVEMENT"))).scalar_one())
            labor_cost = _q4(db.execute(select(func.coalesce(func.sum(ProjectCostEntry.amount), 0)).where(and_(ProjectCostEntry.project_id == p.id, ProjectCostEntry.source_type == "TIMESHEET"))).scalar_one())
            alloc_cnt = int(db.execute(select(func.count(ProjectAllocation.id)).where(and_(ProjectAllocation.project_id == p.id, ProjectAllocation.is_active.is_(True)))).scalar_one())
            links.append({
                "project_id": p.id,
                "project_code": p.project_code,
                "project_name": p.name,
                "customer_name": cust_map.get(p.customer_id) if p.customer_id else None,
                "contract_number": con_map.get(p.contract_id) if p.contract_id else None,
                "linked_pr_count": len(pr_ids),
                "linked_po_count": po_cnt,
                "active_employee_allocations": alloc_cnt,
                "inventory_consumption_cost": str(inv_cost),
                "project_timesheet_labor_cost": str(labor_cost),
                "currency": p.currency,
            })

        # Payroll vs Project Labor Reconciliation (NEVER additive!)
        prj_labor_by_cur: dict[str, Decimal] = {}
        for row in db.execute(
            select(ProjectCostEntry.currency, func.sum(ProjectCostEntry.amount))
            .where(and_(ProjectCostEntry.business_id == business_id, ProjectCostEntry.source_type == "TIMESHEET"))
            .group_by(ProjectCostEntry.currency)
        ).all():
            prj_labor_by_cur[row[0]] = _q4(row[1])

        payroll_by_cur: dict[str, Decimal] | None = None
        recon_rows: list[dict[str, Any]] = []
        if is_hr:
            payroll_by_cur = {}
            for row in db.execute(
                select(PayrollRun.currency, func.sum(PayrollRun.total_gross))
                .where(and_(PayrollRun.business_id == business_id, PayrollRun.status != PayrollRunStatus.SUPERSEDED.value))
                .group_by(PayrollRun.currency)
            ).all():
                payroll_by_cur[row[0]] = _q4(row[1])
            for cur in sorted(set(payroll_by_cur) | set(prj_labor_by_cur)):
                pg = payroll_by_cur.get(cur, ZERO)
                pl = prj_labor_by_cur.get(cur, ZERO)
                recon_rows.append({
                    "currency": cur,
                    "hr_payroll_gross": str(pg),
                    "project_timesheet_labor": str(pl),
                    "unallocated_or_variance": str(_q4(pg - pl)),
                    "double_count_prevented": True,
                })

        total = len(links)
        start = (page - 1) * page_size
        return {
            "business_id": business_id,
            "items": links[start : start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "payroll_labor_reconciliation": recon_rows if is_hr else None,
            "payroll_restricted": not is_hr,
            "note": "Project timesheet labor is an operational allocation lens and is NEVER added to HR payroll gross.",
        }

    # ------------------------------------------------------------------
    # SQL-Paginated Drill-Down (WP-46 Gap #2 Closed!)
    # ------------------------------------------------------------------
    @classmethod
    def get_drilldown(
        cls,
        db: Session,
        *,
        business_id: str,
        metric_id: str,
        actor_role: str,
        currency: str | None = None,
        status_filter: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        mid = metric_id.strip()
        is_hr = cls._is_hr_role(actor_role)
        cur = currency.strip().upper() if currency else None
        sf = status_filter.strip().upper() if status_filter else None
        offset = (page - 1) * page_size

        def _page(stmt, count_stmt, serializer):
            total = int(db.execute(count_stmt).scalar_one())
            recs = db.execute(stmt.offset(offset).limit(page_size)).scalars().all()
            return {"metric_id": mid, "items": [serializer(r) for r in recs], "total": total, "page": page, "page_size": page_size}

        if mid in ("fin_ar_invoiced", "fin_ar_outstanding"):
            fl = [Invoice.business_id == business_id, Invoice.status.in_(AR_ISSUED)]
            if cur:
                fl.append(Invoice.currency == cur)
            if sf:
                fl.append(Invoice.status == sf)
            return _page(
                select(Invoice).where(and_(*fl)).order_by(desc(Invoice.invoice_date), desc(Invoice.id)),
                select(func.count(Invoice.id)).where(and_(*fl)),
                lambda inv: {"id": inv.id, "ref": inv.invoice_number, "date": inv.invoice_date.isoformat(), "status": inv.status, "currency": inv.currency, "total": str(inv.total_amount), "paid": str(inv.amount_paid)},
            )
        if mid in ("fin_ap_billed", "fin_ap_outstanding"):
            fl = [VendorBill.business_id == business_id, VendorBill.status.in_(AP_APPROVED)]
            if cur:
                fl.append(VendorBill.currency == cur)
            if sf:
                fl.append(VendorBill.status == sf)
            return _page(
                select(VendorBill).where(and_(*fl)).order_by(desc(VendorBill.bill_date), desc(VendorBill.id)),
                select(func.count(VendorBill.id)).where(and_(*fl)),
                lambda b: {"id": b.id, "ref": b.bill_number, "date": b.bill_date.isoformat(), "status": b.status, "currency": b.currency, "total": str(b.total_amount), "paid": str(b.amount_paid)},
            )
        if mid == "cap_loan_outstanding":
            fl = [LoanFacility.business_id == business_id]
            if cur:
                fl.append(LoanFacility.currency == cur)
            if sf:
                fl.append(LoanFacility.status == sf)
            return _page(
                select(LoanFacility).where(and_(*fl)).order_by(desc(LoanFacility.created_at), desc(LoanFacility.id)),
                select(func.count(LoanFacility.id)).where(and_(*fl)),
                lambda ln: {"id": ln.id, "ref": ln.facility_code, "status": ln.status, "currency": ln.currency, "principal": str(ln.principal_amount)},
            )
        if mid == "crm_pipeline_unweighted":
            fl = [CrmOpportunity.business_id == business_id]
            if cur:
                fl.append(CrmOpportunity.currency == cur)
            if sf:
                fl.append(CrmOpportunity.stage == sf)
            return _page(
                select(CrmOpportunity).where(and_(*fl)).order_by(desc(CrmOpportunity.created_at), desc(CrmOpportunity.id)),
                select(func.count(CrmOpportunity.id)).where(and_(*fl)),
                lambda op: {"id": op.id, "ref": op.title, "stage": op.stage, "currency": op.currency, "expected_value": str(op.expected_value)},
            )
        if mid == "crm_contract_value_active":
            fl = [CrmContract.business_id == business_id]
            if cur:
                fl.append(CrmContract.currency == cur)
            if sf:
                fl.append(CrmContract.status == sf)
            return _page(
                select(CrmContract).where(and_(*fl)).order_by(desc(CrmContract.created_at), desc(CrmContract.id)),
                select(func.count(CrmContract.id)).where(and_(*fl)),
                lambda c: {"id": c.id, "ref": c.contract_number, "status": c.status, "currency": c.currency, "value": str(c.contract_value)},
            )
        if mid == "proc_pr_draft_total":
            fl = [PurchaseRequest.business_id == business_id]
            if cur:
                fl.append(PurchaseRequest.currency == cur)
            if sf:
                fl.append(PurchaseRequest.status == sf)
            return _page(
                select(PurchaseRequest).where(and_(*fl)).order_by(desc(PurchaseRequest.request_date), desc(PurchaseRequest.id)),
                select(func.count(PurchaseRequest.id)).where(and_(*fl)),
                lambda pr: {"id": pr.id, "ref": pr.request_number, "status": pr.status, "currency": pr.currency, "estimated_total": str(pr.estimated_total), "project_ref": pr.project_ref},
            )
        if mid == "proc_po_committed":
            fl = [PurchaseOrder.business_id == business_id]
            if cur:
                fl.append(PurchaseOrder.currency == cur)
            if sf:
                fl.append(PurchaseOrder.status == sf)
            return _page(
                select(PurchaseOrder).where(and_(*fl)).order_by(desc(PurchaseOrder.order_date), desc(PurchaseOrder.id)),
                select(func.count(PurchaseOrder.id)).where(and_(*fl)),
                lambda po: {"id": po.id, "ref": po.po_number, "status": po.status, "currency": po.currency, "total": str(po.total_amount)},
            )
        if mid == "inv_available_qty":
            fl = [WarehouseStockBalance.business_id == business_id]
            return _page(
                select(WarehouseStockBalance).where(and_(*fl)).order_by(asc(WarehouseStockBalance.id)),
                select(func.count(WarehouseStockBalance.id)).where(and_(*fl)),
                lambda b: {"id": b.id, "warehouse_id": b.warehouse_id, "product_id": b.product_id, "on_hand": str(b.on_hand_qty), "reserved": str(b.reserved_qty), "available": str(b.available_qty)},
            )
        if mid == "hr_headcount_active":
            fl = [Employee.business_id == business_id]
            if sf:
                fl.append(Employee.status == sf)
            return _page(
                select(Employee).where(and_(*fl)).order_by(asc(Employee.employee_number), asc(Employee.id)),
                select(func.count(Employee.id)).where(and_(*fl)),
                lambda e: {"id": e.id, "employee_number": e.employee_number, "legal_name": e.legal_name, "department_id": e.department_id, "status": e.status},
            )
        if mid == "hr_payroll_gross":
            if not is_hr:
                raise CrossModuleBiForbiddenError("Restricted: payroll drill-down requires owner or admin role.")
            fl = [PayrollRun.business_id == business_id]
            if cur:
                fl.append(PayrollRun.currency == cur)
            if sf:
                fl.append(PayrollRun.status == sf)
            return _page(
                select(PayrollRun).where(and_(*fl)).order_by(desc(PayrollRun.created_at), desc(PayrollRun.id)),
                select(func.count(PayrollRun.id)).where(and_(*fl)),
                lambda r: {"id": r.id, "run_number": r.run_number, "status": r.status, "currency": r.currency, "gross": str(r.total_gross), "net": str(r.total_net), "gl_posted": r.gl_posted},
            )
        if mid == "prj_portfolio_progress":
            fl = [Project.business_id == business_id]
            if cur:
                fl.append(Project.currency == cur)
            if sf:
                fl.append(Project.status == sf)
            return _page(
                select(Project).where(and_(*fl)).order_by(asc(Project.project_code), asc(Project.id)),
                select(func.count(Project.id)).where(and_(*fl)),
                lambda p: {"id": p.id, "project_code": p.project_code, "name": p.name, "status": p.status, "budget": str(p.budget_amount), "currency": p.currency},
            )
        if mid == "prj_cost_actual_operational":
            fl = [ProjectCostEntry.business_id == business_id]
            if cur:
                fl.append(ProjectCostEntry.currency == cur)
            if sf:
                fl.append(ProjectCostEntry.cost_stage == sf)
            return _page(
                select(ProjectCostEntry).where(and_(*fl)).order_by(desc(ProjectCostEntry.entry_date), desc(ProjectCostEntry.id)),
                select(func.count(ProjectCostEntry.id)).where(and_(*fl)),
                lambda ce: {"id": ce.id, "project_id": ce.project_id, "category": ce.category, "stage": ce.cost_stage, "source_type": ce.source_type, "amount": str(ce.amount), "currency": ce.currency, "gl_posted": ce.gl_posted},
            )
        raise CrossModuleBiError(f"Unsupported drill-down metric_id '{mid}'.")

    # ------------------------------------------------------------------
    # Data Quality & Reconciliation Diagnostics (Read-Only!)
    # ------------------------------------------------------------------
    @classmethod
    def get_data_quality_report(cls, db: Session, *, business_id: str, as_of_date: date | None = None) -> dict[str, Any]:
        ref = as_of_date or datetime.now(UTC).date()
        checks: list[dict[str, Any]] = []

        # 1. GL accounting activation status
        posted_gl = int(db.execute(select(func.count(JournalEntry.id)).where(and_(JournalEntry.business_id == business_id, JournalEntry.status == JournalEntryStatus.POSTED.value))).scalar_one())
        if posted_gl == 0:
            checks.append({"id": "DQ-GL-01", "severity": "INFO", "domain": "FINANCE", "count": 0, "message": "No posted GL journal entries exist; GL revenue/expense remain explicitly unavailable.", "remediation": "Accounting remains inactive pending WP24-01..03 and explicit authorization."})

        # 2. Uncosted inventory layers (Migration 027 / WP-50S shared predicate)
        from app.analytics.inventory.cost_semantics import unknown_cost_sql_expr
        from app.models.product import Product

        uncosted = int(
            db.execute(
                select(func.count(InventoryValuationLayer.id))
                .join(Product, Product.id == InventoryValuationLayer.product_id)
                .where(
                    and_(
                        InventoryValuationLayer.business_id == business_id,
                        InventoryValuationLayer.qty_remaining > 0,
                        unknown_cost_sql_expr(
                            InventoryValuationLayer.unit_cost,
                            Product.name,
                            Product.cost_applicability,
                        ),
                    )
                )
            ).scalar_one()
        )
        if uncosted > 0:
            checks.append({"id": "DQ-INV-01", "severity": "WARNING", "domain": "INVENTORY", "count": uncosted, "message": f"{uncosted} open inventory valuation layer(s) lack verified unit cost (Migration 027).", "remediation": "Provide verified purchase cost evidence through authorized receiving/costing workflow."})

        # 3. PRs referencing unknown project codes
        known_codes = {r[0] for r in db.execute(select(Project.project_code).where(Project.business_id == business_id)).all()}
        orphan_prs = [
            p.request_number
            for p in db.execute(select(PurchaseRequest).where(and_(PurchaseRequest.business_id == business_id, PurchaseRequest.project_ref.is_not(None)))).scalars()
            if p.project_ref and p.project_ref not in known_codes
        ]
        if orphan_prs:
            checks.append({"id": "DQ-XM-01", "severity": "WARNING", "domain": "CROSS_MODULE", "count": len(orphan_prs), "sample_refs": orphan_prs[:5], "message": "Purchase requests reference project codes not found in WP-45 Projects.", "remediation": "Verify project_ref code on PR or create the corresponding project record."})

        # 4. Duplicate inventory movement references (ERROR if ever present)
        dup_refs = db.execute(
            select(InventoryMovement.reference, func.count(InventoryMovement.id))
            .where(and_(InventoryMovement.business_id == business_id, InventoryMovement.reference.is_not(None)))
            .group_by(InventoryMovement.reference)
            .having(func.count(InventoryMovement.id) > 1)
        ).all()
        if dup_refs:
            checks.append({"id": "DQ-INV-02", "severity": "ERROR", "domain": "INVENTORY", "count": len(dup_refs), "message": "Duplicate inventory movement references detected.", "remediation": "Investigate movement lineage before relying on stock totals."})

        # 5. Projects exceeding warning threshold / budget
        over_budget = []
        for p in db.execute(select(Project).where(and_(Project.business_id == business_id, Project.is_archived.is_(False)))).scalars():
            actual = _q4(db.execute(select(func.coalesce(func.sum(ProjectCostEntry.amount), 0)).where(and_(ProjectCostEntry.project_id == p.id, ProjectCostEntry.cost_stage == "ACTUAL", ProjectCostEntry.currency == p.currency))).scalar_one())
            if p.budget_amount > 0 and actual > p.budget_amount:
                over_budget.append(p.project_code)
        if over_budget:
            checks.append({"id": "DQ-PRJ-01", "severity": "WARNING", "domain": "PROJECTS", "count": len(over_budget), "sample_refs": over_budget[:5], "message": "Projects have operational actual costs exceeding approved budget.", "remediation": "Submit a formal budget revision for Maker/Checker approval."})

        # 6. Pending submitted timesheets awaiting approval
        pend_ts = int(db.execute(select(func.count(TimesheetEntry.id)).where(and_(TimesheetEntry.business_id == business_id, TimesheetEntry.status == TimesheetStatus.SUBMITTED.value))).scalar_one())
        if pend_ts > 0:
            checks.append({"id": "DQ-PRJ-02", "severity": "INFO", "domain": "PROJECTS", "count": pend_ts, "message": f"{pend_ts} submitted timesheet(s) await manager approval before entering labor costs.", "remediation": "Review and approve or reject under Projects -> Timesheets."})

        # 7. Historical slow-moving inventory check
        checks.append({"id": "DQ-INV-03", "severity": "NOT_APPLICABLE", "domain": "INVENTORY", "count": 0, "message": "Slow-moving inventory aging requires multi-period historical outbound data.", "remediation": "Re-evaluate once 90+ days of movement history accumulate."})

        counts = {"ERROR": 0, "WARNING": 0, "INFO": 0, "NOT_APPLICABLE": 0}
        for c in checks:
            counts[c["severity"]] = counts.get(c["severity"], 0) + 1
        return {"business_id": business_id, "as_of_date": ref.isoformat(), "counts": counts, "checks": checks}

    # ------------------------------------------------------------------
    # Saved Reports & Formula-Safe Audited CSV Exports
    # ------------------------------------------------------------------
    @classmethod
    def list_saved_reports(cls, db: Session, *, business_id: str, user_id: str) -> list[BISavedReport]:
        return list(
            db.execute(
                select(BISavedReport)
                .where(and_(BISavedReport.business_id == business_id, (BISavedReport.is_shared.is_(True)) | (BISavedReport.created_by == user_id)))
                .order_by(desc(BISavedReport.created_at))
            ).scalars().all()
        )

    @classmethod
    def export_report_csv(
        cls,
        db: Session,
        *,
        business_id: str,
        report_key: str,
        actor_id: str,
        actor_role: str,
        period_start: date | None = None,
        period_end: date | None = None,
        currency: str | None = None,
    ) -> tuple[str, str]:
        rk = report_key.strip().lower()
        is_hr = cls._is_hr_role(actor_role)
        if rk in ("hr_payroll", "hr_payroll_gross") and not is_hr:
            raise CrossModuleBiForbiddenError("Restricted: payroll export requires owner or admin role.")

        intel = cls.get_executive_intelligence(
            db, business_id=business_id, actor_role=actor_role,
            period_start=period_start, period_end=period_end, currency=currency,
        )
        buf = io.StringIO()
        w = csv.writer(buf)
        if rk in ("executive_summary", "executive"):
            w.writerow(["report_key", "period_start", "period_end", "currency_filter", "metric_id", "label", "value", "previous_value", "change_amount", "change_pct", "unit", "nature", "status"])
            for k in intel["kpis"]:
                w.writerow([_sanitize_csv_cell(x) for x in [rk, intel["period"]["start"], intel["period"]["end"], currency or "ALL", k["metric_id"], k["label"], k["value"], k["previous_value"], k["change_amount"], k["change_pct"], k["unit"], k["nature"], k["status"]]])
            fname = "nexus_bi_executive.csv"
        elif rk == "data_quality":
            dq = cls.get_data_quality_report(db, business_id=business_id, as_of_date=period_end)
            w.writerow(["check_id", "severity", "domain", "count", "message", "remediation"])
            for c in dq["checks"]:
                w.writerow([_sanitize_csv_cell(x) for x in [c["id"], c["severity"], c["domain"], c["count"], c["message"], c["remediation"]]])
            fname = "nexus_bi_data_quality.csv"
        elif rk == "cross_module":
            xm = cls.get_cross_module_lineage(db, business_id=business_id, actor_role=actor_role, page=1, page_size=500)
            w.writerow(["project_code", "project_name", "customer_name", "contract_number", "linked_pr_count", "linked_po_count", "inventory_consumption_cost", "project_timesheet_labor_cost", "currency"])
            for it in xm["items"]:
                w.writerow([_sanitize_csv_cell(x) for x in [it["project_code"], it["project_name"], it["customer_name"], it["contract_number"], it["linked_pr_count"], it["linked_po_count"], it["inventory_consumption_cost"], it["project_timesheet_labor_cost"], it["currency"]]])
            fname = "nexus_bi_cross_module.csv"
        else:
            target_metric = "hr_payroll_gross" if rk == "hr_payroll" else rk
            dd = cls.get_drilldown(db, business_id=business_id, metric_id=target_metric, actor_role=actor_role, currency=currency, page=1, page_size=1000)
            headers = sorted(dd["items"][0].keys()) if dd["items"] else ["empty"]
            w.writerow(headers)
            for row in dd["items"]:
                w.writerow([_sanitize_csv_cell(row.get(h)) for h in headers])
            fname = f"nexus_bi_{rk}.csv"

        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="BI_REPORT_EXPORT", target_entity="BIReport", target_id=business_id,
            change_summary={"report_key": rk, "currency_filter": currency or "ALL", "period_start": intel["period"]["start"], "period_end": intel["period"]["end"]},
        )
        db.commit()
        return fname, buf.getvalue()
