"""WP-42 Service: Universal Procurement & Purchase Requests.

Reuses existing NEXUS tables & services:
- `finance_suppliers` (`Supplier`) extended by `ProcurementSupplierProfile`
- `finance_purchase_orders` (`PurchaseOrder`) via `CommercialService.create_purchase_order`
- `finance_goods_receipt_notes` (`GoodsReceiptNote`) via `CommercialService.create_goods_receipt`
- `inventory` + `finance_inventory_movements` (NO GL journal postings!)
- `finance_vendor_bills` + `CommercialService.evaluate_three_way_match`
- `MakerCheckerService.assert_can_approve(...)` + `record_financial_audit_event(...)`
- `settings.DATA_DIR` + `app.security.sanitize_filename` for secure document attachments
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.finance.commercial import (
    GoodsReceiptNote,
    PurchaseOrder,
)
from app.models.finance.inventory_movement import (
    InventoryMovement,
    MovementReasonCode,
    MovementStatus,
    MovementType,
)
from app.models.finance.payables import Supplier, VendorBill
from app.models.inventory import Inventory
from app.models.procurement import (
    PoWorkflowStatus,
    ProcurementDocument,
    ProcurementPoLink,
    ProcurementPoVersion,
    ProcurementReceiptMeta,
    ProcurementSupplierContact,
    ProcurementSupplierProfile,
    PurchaseRequest,
    PurchaseRequestLine,
    PurchaseRequestStatus,
    QuotationStatus,
    SupplierLifecycle,
    SupplierQuotation,
    SupplierQuotationLine,
)
from app.models.product import Product
from app.models.tenant import Business
from app.schemas.procurement import (
    PoCreateIn,
    PoReviseIn,
    ProcurementBiSummaryOut,
    ProcurementCurrencySpendOut,
    ProcurementGrnIn,
    PurchaseRequestCreateIn,
    PurchaseRequestUpdateIn,
    QuotationCreateIn,
    SupplierContactIn,
    SupplierCreateIn,
    SupplierUpdateIn,
)
from app.security import sanitize_filename
from app.services.finance.commercial_service import CommercialError, CommercialService
from app.services.finance.maker_checker_service import (
    record_financial_audit_event,
)

Q4 = Decimal("0.0001")
ZERO = Decimal("0.0000")
ALLOWED_DOC_EXTS = frozenset({".pdf", ".docx", ".doc", ".txt", ".md", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"})
MAX_DOC_BYTES = 15 * 1024 * 1024


class ProcurementError(ValueError):
    """Domain validation or workflow state error."""


class ProcurementNotFoundError(LookupError):
    """Record not found within business scope."""


class ProcurementConflictError(ValueError):
    """Duplicate record conflict within business scope."""


def _q(v: Decimal | int | str) -> Decimal:
    return Decimal(str(v)).quantize(Q4, rounding=ROUND_HALF_UP)


def _lock_if_pg(stmt: Any, db: Session) -> Any:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


def _mask_last4(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join(ch for ch in raw if ch.isalnum())
    if len(digits) <= 4:
        return "****"
    return digits[-4:]


def _mask_iban(raw: str | None) -> str | None:
    if not raw:
        return None
    clean = "".join(ch for ch in raw.upper() if ch.isalnum())
    if len(clean) <= 6:
        return "****"
    return f"{clean[:4]}{'*' * (len(clean) - 8)}{clean[-4:]}"


class ProcurementService:
    """Service layer implementing WP-42 end-to-end Procurement workflows."""

    # ------------------------------------------------------------------
    # Suppliers (reuses `finance_suppliers`)
    # ------------------------------------------------------------------
    @classmethod
    def serialize_supplier(cls, db: Session, sup: Supplier) -> dict[str, Any]:
        prof = db.execute(
            select(ProcurementSupplierProfile).where(ProcurementSupplierProfile.supplier_id == sup.id)
        ).scalar_one_or_none()
        contacts = list(
            db.execute(
                select(ProcurementSupplierContact)
                .where(ProcurementSupplierContact.supplier_id == sup.id)
                .order_by(desc(ProcurementSupplierContact.is_primary), asc(ProcurementSupplierContact.full_name))
            ).scalars().all()
        )
        return {
            "id": sup.id,
            "business_id": sup.business_id,
            "supplier_code": sup.supplier_code,
            "supplier_name": sup.supplier_name,
            "trading_name": prof.trading_name if prof else None,
            "external_reference": prof.external_reference if prof else None,
            "category": prof.category if prof else "GENERAL",
            "tax_id": sup.tax_id,
            "email": sup.email,
            "phone": sup.phone,
            "country": prof.country if prof else None,
            "currency": prof.currency if prof else "AED",
            "payment_terms": sup.payment_terms,
            "billing_address": prof.billing_address if prof else None,
            "remittance_address": prof.remittance_address if prof else None,
            "bank_name": prof.bank_name if prof else None,
            "bank_account_last4": prof.bank_account_last4 if prof else None,
            "bank_iban_masked": prof.bank_iban_masked if prof else None,
            "lifecycle_status": prof.lifecycle_status if prof else (SupplierLifecycle.ACTIVE.value if sup.is_active else SupplierLifecycle.ARCHIVED.value),
            "is_active": sup.is_active,
            "is_archived": prof.is_archived if prof else not sup.is_active,
            "notes": prof.notes if prof else None,
            "contacts": [
                {
                    "id": c.id,
                    "full_name": c.full_name,
                    "role": c.role,
                    "email": c.email,
                    "phone": c.phone,
                    "is_primary": c.is_primary,
                }
                for c in contacts
            ],
        }

    @classmethod
    def create_supplier(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: SupplierCreateIn,
    ) -> dict[str, Any]:
        code = payload.supplier_code.strip()
        if db.execute(select(Supplier.id).where(and_(Supplier.business_id == business_id, Supplier.supplier_code == code))).scalar_one_or_none():
            raise ProcurementConflictError(f"Supplier code '{code}' already exists.")
        if db.execute(
            select(Supplier.id).where(
                and_(
                    Supplier.business_id == business_id,
                    func.lower(Supplier.supplier_name) == payload.supplier_name.strip().lower(),
                    Supplier.is_active.is_(True),
                )
            )
        ).scalar_one_or_none():
            raise ProcurementConflictError(f"Active supplier '{payload.supplier_name.strip()}' already exists.")

        sup = Supplier(
            business_id=business_id,
            supplier_code=code,
            supplier_name=payload.supplier_name.strip(),
            tax_id=payload.tax_id.strip() if payload.tax_id else None,
            email=payload.email.strip().lower() if payload.email else None,
            phone=payload.phone.strip() if payload.phone else None,
            payment_terms=payload.payment_terms.strip().upper(),
            is_active=True,
        )
        db.add(sup)
        db.flush()
        prof = ProcurementSupplierProfile(
            organization_id=organization_id,
            business_id=business_id,
            supplier_id=sup.id,
            trading_name=payload.trading_name,
            external_reference=payload.external_reference,
            category=payload.category.strip().upper(),
            country=payload.country,
            currency=payload.currency,
            billing_address=payload.billing_address,
            remittance_address=payload.remittance_address,
            bank_name=payload.bank_name,
            bank_account_last4=_mask_last4(payload.bank_account_number),
            bank_iban_masked=_mask_iban(payload.bank_iban),
            lifecycle_status=SupplierLifecycle.ACTIVE.value,
            owner_user_id=payload.owner_user_id or actor_id,
            notes=payload.notes,
        )
        db.add(prof)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="SUPPLIER_CREATED", target_entity="Supplier", target_id=sup.id,
            change_summary={"supplier_code": sup.supplier_code, "category": prof.category},
        )
        db.flush()
        return cls.serialize_supplier(db, sup)

    @classmethod
    def list_suppliers(
        cls, db: Session, *, business_id: str, search: str | None = None,
        category: str | None = None, include_archived: bool = False,
        page: int = 1, page_size: int = 25,
    ) -> tuple[list[dict[str, Any]], int]:
        filters = [Supplier.business_id == business_id]
        if not include_archived:
            filters.append(Supplier.is_active.is_(True))
        if search and search.strip():
            pat = f"%{search.strip()}%"
            filters.append(or_(Supplier.supplier_name.ilike(pat), Supplier.supplier_code.ilike(pat), Supplier.email.ilike(pat)))
        rows = list(
            db.execute(select(Supplier).where(and_(*filters)).order_by(asc(Supplier.supplier_name))).scalars().all()
        )
        serialized = [cls.serialize_supplier(db, s) for s in rows]
        if category:
            cat_up = category.strip().upper()
            serialized = [s for s in serialized if s["category"] == cat_up]
        total = len(serialized)
        start = (page - 1) * page_size
        return serialized[start : start + page_size], total

    @classmethod
    def update_supplier(
        cls, db: Session, *, business_id: str, supplier_id: str,
        actor_id: str, actor_role: str, payload: SupplierUpdateIn,
    ) -> dict[str, Any]:
        sup = db.execute(_lock_if_pg(select(Supplier).where(and_(Supplier.id == supplier_id, Supplier.business_id == business_id)), db)).scalar_one_or_none()
        if not sup:
            raise ProcurementNotFoundError("Supplier not found.")
        prof = db.execute(select(ProcurementSupplierProfile).where(ProcurementSupplierProfile.supplier_id == sup.id)).scalar_one_or_none()
        if not prof:
            raise ProcurementNotFoundError("Supplier profile not found.")
        data = payload.model_dump(exclude_unset=True)
        for field in ("supplier_name", "tax_id", "email", "phone", "payment_terms"):
            if field in data and data[field] is not None:
                setattr(sup, field, data[field])
        for field in ("trading_name", "country", "billing_address", "remittance_address", "bank_name", "notes"):
            if field in data:
                setattr(prof, field, data[field])
        if data.get("category"):
            prof.category = data["category"].strip().upper()
        if "bank_account_number" in data:
            prof.bank_account_last4 = _mask_last4(data["bank_account_number"])
        if "bank_iban" in data:
            prof.bank_iban_masked = _mask_iban(data["bank_iban"])
        if "lifecycle_status" in data and data["lifecycle_status"] is not None:
            prof.lifecycle_status = data["lifecycle_status"].value
            sup.is_active = data["lifecycle_status"] != SupplierLifecycle.ARCHIVED
        # Audit omits banking values strictly
        safe_fields = sorted(k for k in data if not k.startswith("bank_"))
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="SUPPLIER_UPDATED", target_entity="Supplier", target_id=sup.id,
            change_summary={"fields": safe_fields},
        )
        db.flush()
        return cls.serialize_supplier(db, sup)

    @classmethod
    def archive_supplier(
        cls, db: Session, *, business_id: str, supplier_id: str, actor_id: str, actor_role: str
    ) -> dict[str, Any]:
        sup = db.execute(_lock_if_pg(select(Supplier).where(and_(Supplier.id == supplier_id, Supplier.business_id == business_id)), db)).scalar_one_or_none()
        if not sup:
            raise ProcurementNotFoundError("Supplier not found.")
        sup.is_active = False
        prof = db.execute(select(ProcurementSupplierProfile).where(ProcurementSupplierProfile.supplier_id == sup.id)).scalar_one_or_none()
        if prof:
            prof.is_archived = True
            prof.lifecycle_status = SupplierLifecycle.ARCHIVED.value
            prof.archived_at = datetime.now(UTC)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="SUPPLIER_ARCHIVED", target_entity="Supplier", target_id=sup.id,
            change_summary={"supplier_code": sup.supplier_code},
        )
        db.flush()
        return cls.serialize_supplier(db, sup)

    @classmethod
    def add_supplier_contact(
        cls, db: Session, *, organization_id: str, business_id: str,
        supplier_id: str, payload: SupplierContactIn,
    ) -> ProcurementSupplierContact:
        sup = db.execute(select(Supplier).where(and_(Supplier.id == supplier_id, Supplier.business_id == business_id))).scalar_one_or_none()
        if not sup:
            raise ProcurementNotFoundError("Supplier not found.")
        if payload.is_primary:
            for prev in db.execute(select(ProcurementSupplierContact).where(and_(ProcurementSupplierContact.supplier_id == sup.id, ProcurementSupplierContact.is_primary.is_(True)))).scalars():
                prev.is_primary = False
        ct = ProcurementSupplierContact(
            organization_id=organization_id, business_id=business_id, supplier_id=sup.id,
            full_name=payload.full_name.strip(), role=payload.role.strip().upper(),
            email=payload.email.strip().lower() if payload.email else None,
            phone=payload.phone, is_primary=payload.is_primary,
        )
        db.add(ct)
        db.flush()
        return ct

    # ------------------------------------------------------------------
    # Purchase Requests
    # ------------------------------------------------------------------
    @classmethod
    def create_purchase_request(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: PurchaseRequestCreateIn,
    ) -> PurchaseRequest:
        num = payload.request_number.strip()
        if db.execute(select(PurchaseRequest.id).where(and_(PurchaseRequest.business_id == business_id, PurchaseRequest.request_number == num))).scalar_one_or_none():
            raise ProcurementConflictError(f"Purchase request '{num}' already exists.")
        if payload.suggested_supplier_id:
            sup = db.execute(select(Supplier.id).where(and_(Supplier.id == payload.suggested_supplier_id, Supplier.business_id == business_id))).scalar_one_or_none()
            if not sup:
                raise ProcurementError("Suggested supplier not found in this business.")
        total = ZERO
        line_objs: list[PurchaseRequestLine] = []
        for idx, ln in enumerate(payload.lines, start=1):
            lt = _q(ln.quantity * ln.estimated_unit_cost)
            total += lt
            line_objs.append(
                PurchaseRequestLine(
                    line_number=idx, product_id=ln.product_id, description=ln.description.strip(),
                    quantity=_q(ln.quantity), unit_of_measure=ln.unit_of_measure.strip().upper(),
                    estimated_unit_cost=_q(ln.estimated_unit_cost), estimated_total=lt, notes=ln.notes,
                )
            )
        pr = PurchaseRequest(
            organization_id=organization_id, business_id=business_id, request_number=num,
            department=payload.department.strip(), requester_id=actor_id,
            request_date=payload.request_date, required_by_date=payload.required_by_date,
            business_justification=payload.business_justification.strip(),
            cost_center=payload.cost_center, project_ref=payload.project_ref,
            currency=payload.currency, estimated_total=_q(total),
            suggested_supplier_id=payload.suggested_supplier_id,
            assigned_approver_id=payload.assigned_approver_id,
            status=PurchaseRequestStatus.DRAFT.value,
            notes=payload.notes, created_by=actor_id,
        )
        pr.lines = line_objs
        db.add(pr)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PR_CREATED", target_entity="PurchaseRequest", target_id=pr.id,
            change_summary={"request_number": pr.request_number, "estimated_total": str(pr.estimated_total), "currency": pr.currency},
        )
        db.flush()
        return pr

    @classmethod
    def get_pr(cls, db: Session, business_id: str, pr_id: str, *, for_update: bool = False) -> PurchaseRequest:
        stmt = select(PurchaseRequest).where(and_(PurchaseRequest.id == pr_id, PurchaseRequest.business_id == business_id))
        if for_update:
            stmt = _lock_if_pg(stmt, db)
        pr = db.execute(stmt).scalar_one_or_none()
        if not pr:
            raise ProcurementNotFoundError("Purchase request not found.")
        return pr

    @classmethod
    def update_pr(cls, db: Session, *, business_id: str, pr_id: str, payload: PurchaseRequestUpdateIn) -> PurchaseRequest:
        pr = cls.get_pr(db, business_id, pr_id, for_update=True)
        if pr.status not in (PurchaseRequestStatus.DRAFT.value, PurchaseRequestStatus.RETURNED.value):
            raise ProcurementError(f"Only DRAFT or RETURNED purchase requests can be edited (got {pr.status}).")
        data = payload.model_dump(exclude_unset=True)
        lines = data.pop("lines", None)
        for k, v in data.items():
            setattr(pr, k, v)
        if lines is not None:
            pr.lines.clear()
            total = ZERO
            for idx, ln in enumerate(payload.lines or [], start=1):
                lt = _q(ln.quantity * ln.estimated_unit_cost)
                total += lt
                pr.lines.append(
                    PurchaseRequestLine(
                        line_number=idx, product_id=ln.product_id, description=ln.description.strip(),
                        quantity=_q(ln.quantity), unit_of_measure=ln.unit_of_measure.strip().upper(),
                        estimated_unit_cost=_q(ln.estimated_unit_cost), estimated_total=lt, notes=ln.notes,
                    )
                )
            pr.estimated_total = _q(total)
        db.flush()
        return pr

    @classmethod
    def transition_pr(
        cls, db: Session, *, business_id: str, pr_id: str, action: str,
        actor_id: str, actor_role: str, reason: str | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> PurchaseRequest:
        pr = cls.get_pr(db, business_id, pr_id, for_update=True)
        now = datetime.now(UTC)
        created_apv_id: str | None = None
        if action == "submit":
            if pr.status not in (PurchaseRequestStatus.DRAFT.value, PurchaseRequestStatus.RETURNED.value):
                raise ProcurementError(f"Cannot submit PR from status '{pr.status}'.")
            pr.status = PurchaseRequestStatus.SUBMITTED.value
            pr.submitted_at = now
            db.flush()
            from app.models.approvals import ApprovalInstance
            from app.services.approval_engine_service import ApprovalEngineService
            from app.services.approval_module_bridge import submit_module_record

            existing_apv = db.execute(
                select(ApprovalInstance.id).where(
                    and_(
                        ApprovalInstance.business_id == business_id,
                        ApprovalInstance.entity_type == "PURCHASE_REQUEST",
                        ApprovalInstance.entity_id == pr.id,
                        ApprovalInstance.status == "PENDING",
                    )
                )
            ).scalar_one_or_none()
            if existing_apv:
                created_apv_id = existing_apv
            else:
                wf_match = ApprovalEngineService.resolve_matching_workflow(
                    db,
                    business_id=business_id,
                    module="PROCUREMENT",
                    entity_type="PURCHASE_REQUEST",
                    amount=pr.estimated_total,
                    currency=pr.currency,
                    department=pr.department,
                )
                if wf_match is not None:
                    wf, _ = wf_match
                    apv_inst = submit_module_record(
                        db,
                        organization_id=pr.organization_id or wf.organization_id,
                        business_id=business_id,
                        actor_id=actor_id,
                        actor_role=actor_role,
                        entity_type="PURCHASE_REQUEST",
                        entity_id=pr.id,
                        workflow_id=wf.id,
                        comment=reason or f"Submitted PR {pr.request_number} for approval.",
                    )
                    created_apv_id = apv_inst.id
        elif action == "review":
            if pr.status != PurchaseRequestStatus.SUBMITTED.value:
                raise ProcurementError(f"Only SUBMITTED PRs can move to UNDER_REVIEW (got {pr.status}).")
            pr.status = PurchaseRequestStatus.UNDER_REVIEW.value
        elif action == "approve":
            if pr.status not in (PurchaseRequestStatus.SUBMITTED.value, PurchaseRequestStatus.UNDER_REVIEW.value):
                raise ProcurementError(f"PR in status '{pr.status}' cannot be approved.")
            if _from_universal_engine:
                is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=pr.organization_id,
                    module="PROCUREMENT", entity_type="PURCHASE_REQUEST", entity_id=pr.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=pr.created_by or pr.requester_id,
                    record_description=f"PurchaseRequest {pr.request_number}",
                    target_entity="PurchaseRequest",
                    amount=pr.estimated_total, currency=pr.currency, department=pr.department,
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=ProcurementError,
                )
            if not fully_approved:
                pr.status = PurchaseRequestStatus.UNDER_REVIEW.value
                record_financial_audit_event(
                    db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                    event_category="PROC_PR_STAGE_ADVANCED", target_entity="PurchaseRequest",
                    target_id=pr.id, change_summary={"approval_instance_id": apv_id, "status": pr.status},
                )
                db.flush()
                return pr
            pr.status = PurchaseRequestStatus.APPROVED.value
            pr.approved_by = actor_id
            pr.approved_at = now
            pr.is_self_approved = is_self
        elif action == "reject":
            if pr.status not in (PurchaseRequestStatus.SUBMITTED.value, PurchaseRequestStatus.UNDER_REVIEW.value):
                raise ProcurementError(f"PR in status '{pr.status}' cannot be rejected.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PURCHASE_REQUEST", entity_id=pr.id,
                    action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProcurementError,
                )
            pr.status = PurchaseRequestStatus.REJECTED.value
            pr.rejection_reason = (reason or "").strip()
        elif action == "return":
            if pr.status not in (PurchaseRequestStatus.SUBMITTED.value, PurchaseRequestStatus.UNDER_REVIEW.value):
                raise ProcurementError(f"PR in status '{pr.status}' cannot be returned.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PURCHASE_REQUEST", entity_id=pr.id,
                    action="return", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProcurementError,
                )
            pr.status = PurchaseRequestStatus.RETURNED.value
            pr.return_reason = (reason or "").strip()
        elif action == "cancel":
            if pr.status in (PurchaseRequestStatus.CONVERTED.value, PurchaseRequestStatus.CLOSED.value, PurchaseRequestStatus.CANCELLED.value):
                raise ProcurementError(f"PR in status '{pr.status}' cannot be cancelled.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PURCHASE_REQUEST", entity_id=pr.id,
                    action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProcurementError,
                )
            pr.status = PurchaseRequestStatus.CANCELLED.value
            pr.cancellation_reason = (reason or "").strip()
        elif action == "close":
            if pr.status != PurchaseRequestStatus.CONVERTED.value:
                raise ProcurementError("Only CONVERTED PRs can be closed.")
            pr.status = PurchaseRequestStatus.CLOSED.value
        else:
            raise ProcurementError(f"Unsupported PR action '{action}'.")

        change_summary: dict[str, Any] = {"request_number": pr.request_number, "status": pr.status}
        if action == "submit":
            change_summary["approval_instance_id"] = created_apv_id
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"PR_{action.upper()}", target_entity="PurchaseRequest", target_id=pr.id,
            change_summary=change_summary,
            rationale=reason,
        )
        db.flush()
        return pr

    # ------------------------------------------------------------------
    # Quotations & Comparison (human selection + documented rationale)
    # ------------------------------------------------------------------
    @classmethod
    def create_quotation(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: QuotationCreateIn,
    ) -> SupplierQuotation:
        num = payload.quotation_number.strip()
        if db.execute(select(SupplierQuotation.id).where(and_(SupplierQuotation.business_id == business_id, SupplierQuotation.quotation_number == num))).scalar_one_or_none():
            raise ProcurementConflictError(f"Quotation '{num}' already exists.")
        sup = db.execute(select(Supplier.id).where(and_(Supplier.id == payload.supplier_id, Supplier.business_id == business_id))).scalar_one_or_none()
        if not sup:
            raise ProcurementError("Supplier not found in this business.")
        if payload.purchase_request_id:
            cls.get_pr(db, business_id, payload.purchase_request_id)

        total = ZERO
        line_objs: list[SupplierQuotationLine] = []
        for ln in payload.lines:
            sub = _q(ln.quantity * ln.unit_price)
            tax = _q(sub * ln.tax_rate)
            lt = _q(sub + tax)
            total += lt
            line_objs.append(
                SupplierQuotationLine(
                    pr_line_id=ln.pr_line_id, product_id=ln.product_id, description=ln.description.strip(),
                    quantity=_q(ln.quantity), unit_of_measure=ln.unit_of_measure.strip().upper(),
                    unit_price=_q(ln.unit_price), tax_rate=_q(ln.tax_rate), line_total=lt,
                )
            )
        qt = SupplierQuotation(
            organization_id=organization_id, business_id=business_id,
            rfq_reference=payload.rfq_reference, quotation_number=num,
            purchase_request_id=payload.purchase_request_id, supplier_id=payload.supplier_id,
            quote_date=payload.quote_date, valid_until=payload.valid_until,
            delivery_lead_days=payload.delivery_lead_days, payment_terms=payload.payment_terms.upper(),
            currency=payload.currency, total_amount=_q(total), status=QuotationStatus.RECEIVED.value,
            notes=payload.notes, created_by=actor_id,
        )
        qt.lines = line_objs
        db.add(qt)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="QUOTATION_CREATED", target_entity="SupplierQuotation", target_id=qt.id,
            change_summary={"quotation_number": qt.quotation_number, "total_amount": str(qt.total_amount), "currency": qt.currency},
        )
        db.flush()
        return qt

    @classmethod
    def compare_quotations(cls, db: Session, *, business_id: str, purchase_request_id: str) -> dict[str, Any]:
        quotes = list(
            db.execute(
                select(SupplierQuotation)
                .where(and_(SupplierQuotation.business_id == business_id, SupplierQuotation.purchase_request_id == purchase_request_id))
                .order_by(asc(SupplierQuotation.total_amount), asc(SupplierQuotation.delivery_lead_days))
            ).scalars().all()
        )
        sup_map = {
            s.id: s.supplier_name
            for s in db.execute(select(Supplier).where(Supplier.business_id == business_id)).scalars()
        }
        items = [
            {
                "id": q.id,
                "quotation_number": q.quotation_number,
                "supplier_id": q.supplier_id,
                "supplier_name": sup_map.get(q.supplier_id, q.supplier_id),
                "currency": q.currency,
                "total_amount": str(q.total_amount),
                "delivery_lead_days": q.delivery_lead_days,
                "payment_terms": q.payment_terms,
                "valid_until": q.valid_until.isoformat(),
                "status": q.status,
                "is_selected": q.is_selected,
                "selection_rationale": q.selection_rationale,
            }
            for q in quotes
        ]
        # Lowest price computed ONLY when all quotes share one currency — never blend currencies!
        currencies = {q.currency for q in quotes}
        lowest_id = quotes[0].id if quotes and len(currencies) == 1 else None
        fastest_id = min(quotes, key=lambda x: x.delivery_lead_days).id if quotes else None
        return {
            "purchase_request_id": purchase_request_id,
            "auto_selected": False,
            "single_currency": len(currencies) <= 1,
            "lowest_price_quotation_id": lowest_id,
            "fastest_lead_time_quotation_id": fastest_id,
            "quotations": items,
        }

    @classmethod
    def select_quotation(
        cls, db: Session, *, business_id: str, quotation_id: str,
        actor_id: str, actor_role: str, rationale: str,
    ) -> SupplierQuotation:
        qt = db.execute(_lock_if_pg(select(SupplierQuotation).where(and_(SupplierQuotation.id == quotation_id, SupplierQuotation.business_id == business_id)), db)).scalar_one_or_none()
        if not qt:
            raise ProcurementNotFoundError("Quotation not found.")
        if qt.purchase_request_id:
            for other in db.execute(
                select(SupplierQuotation).where(
                    and_(
                        SupplierQuotation.business_id == business_id,
                        SupplierQuotation.purchase_request_id == qt.purchase_request_id,
                        SupplierQuotation.id != qt.id,
                        SupplierQuotation.is_selected.is_(True),
                    )
                )
            ).scalars():
                other.is_selected = False
                other.status = QuotationStatus.RECEIVED.value
        qt.is_selected = True
        qt.status = QuotationStatus.SELECTED.value
        qt.selection_rationale = rationale.strip()
        qt.selected_by = actor_id
        qt.selected_at = datetime.now(UTC)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="QUOTATION_SELECTED", target_entity="SupplierQuotation", target_id=qt.id,
            change_summary={"quotation_number": qt.quotation_number, "supplier_id": qt.supplier_id},
            rationale=qt.selection_rationale,
        )
        db.flush()
        return qt

    # ------------------------------------------------------------------
    # Purchase Orders (reuses `finance_purchase_orders` + immutable versions)
    # ------------------------------------------------------------------
    @classmethod
    def serialize_po(cls, db: Session, po: PurchaseOrder) -> dict[str, Any]:
        link = db.execute(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po.id)).scalar_one_or_none()
        versions = list(
            db.execute(
                select(ProcurementPoVersion)
                .where(ProcurementPoVersion.purchase_order_id == po.id)
                .order_by(asc(ProcurementPoVersion.version_number))
            ).scalars().all()
        )
        return {
            "id": po.id,
            "po_number": po.po_number,
            "supplier_id": po.supplier_id,
            "order_date": po.order_date.isoformat(),
            "expected_date": po.expected_date.isoformat() if po.expected_date else None,
            "currency": po.currency,
            "status": po.status,
            "workflow_status": link.workflow_status if link else po.status,
            "purchase_request_id": link.purchase_request_id if link else None,
            "quotation_id": link.quotation_id if link else None,
            "payment_terms": link.payment_terms if link else "NET_30",
            "delivery_address": link.delivery_address if link else None,
            "subtotal": str(po.subtotal),
            "tax_amount": str(po.tax_amount),
            "total_amount": str(po.total_amount),
            "converted_bill_id": po.converted_bill_id,
            "current_version_number": link.current_version_number if link else 1,
            "approved_version_number": link.approved_version_number if link else None,
            "issued_at": link.issued_at.isoformat() if link and link.issued_at else None,
            "rejection_reason": link.rejection_reason if link else None,
            "cancellation_reason": link.cancellation_reason if link else None,
            "lines": [
                {
                    "id": ln.id,
                    "product_id": ln.product_id,
                    "description": ln.description,
                    "quantity_ordered": str(ln.quantity_ordered),
                    "quantity_received": str(ln.quantity_received),
                    "unit_price": str(ln.unit_price),
                    "tax_rate": str(ln.tax_rate),
                    "line_total": str(ln.line_total),
                }
                for ln in po.lines
            ],
            "versions": [
                {
                    "version_number": v.version_number,
                    "status": v.status,
                    "total_amount": str(v.total_amount),
                    "change_summary": v.change_summary,
                    "approved_by": v.approved_by,
                }
                for v in versions
            ],
        }

    @classmethod
    def create_po(
        cls, db: Session, *, organization_id: str, business_id: str,
        actor_id: str, actor_role: str, payload: PoCreateIn,
    ) -> dict[str, Any]:
        pr: PurchaseRequest | None = None
        if payload.purchase_request_id:
            pr = cls.get_pr(db, business_id, payload.purchase_request_id, for_update=True)
            if pr.status != PurchaseRequestStatus.APPROVED.value:
                raise ProcurementError(
                    f"Only APPROVED purchase requests can create a PO (got {pr.status})."
                )
            if pr.converted_po_id:
                raise ProcurementError("Purchase request has already been converted to a PO.")

        qt: SupplierQuotation | None = None
        if payload.quotation_id:
            qt = db.execute(select(SupplierQuotation).where(and_(SupplierQuotation.id == payload.quotation_id, SupplierQuotation.business_id == business_id))).scalar_one_or_none()
            if not qt:
                raise ProcurementError("Referenced quotation not found.")

        if payload.lines:
            lines_data = [ln.model_dump() for ln in payload.lines]
        elif qt:
            lines_data = [
                {
                    "product_id": ln.product_id,
                    "description": ln.description,
                    "quantity": ln.quantity,
                    "unit_price": ln.unit_price,
                    "tax_rate": ln.tax_rate,
                }
                for ln in qt.lines
            ]
        elif pr:
            lines_data = [
                {
                    "product_id": ln.product_id,
                    "description": ln.description,
                    "quantity": ln.quantity,
                    "unit_price": ln.estimated_unit_cost,
                    "tax_rate": ZERO,
                }
                for ln in pr.lines
            ]
        else:
            raise ProcurementError("PO lines are required when no PR or quotation is linked.")

        try:
            po = CommercialService.create_purchase_order(
                db, business_id, supplier_id=payload.supplier_id, po_number=payload.po_number,
                order_date=payload.order_date, expected_date=payload.expected_date,
                currency=payload.currency, lines_data=lines_data, notes=payload.notes,
                created_by=actor_id, actor_role=actor_role,
            )
        except CommercialError as exc:
            raise ProcurementError(str(exc)) from exc

        link = ProcurementPoLink(
            organization_id=organization_id, business_id=business_id, purchase_order_id=po.id,
            purchase_request_id=pr.id if pr else None, quotation_id=qt.id if qt else None,
            payment_terms=payload.payment_terms.upper(), delivery_address=payload.delivery_address,
            workflow_status=PoWorkflowStatus.DRAFT.value, current_version_number=1,
        )
        db.add(link)
        db.add(
            ProcurementPoVersion(
                organization_id=organization_id, business_id=business_id, purchase_order_id=po.id,
                version_number=1, status="DRAFT", total_amount=po.total_amount, currency=po.currency,
                snapshot_json={"po_number": po.po_number, "lines": len(po.lines), "total": str(po.total_amount)},
                change_summary="Initial draft PO", created_by=actor_id, created_at=datetime.now(UTC),
            )
        )
        if pr:
            pr.status = PurchaseRequestStatus.CONVERTED.value
            pr.converted_po_id = po.id
        db.flush()
        return cls.serialize_po(db, po)

    @classmethod
    def convert_pr_to_po(
        cls,
        db: Session,
        *,
        organization_id: str,
        business_id: str,
        pr_id: str,
        actor_id: str,
        actor_role: str,
        po_number: str,
        supplier_id: str | None = None,
        quotation_id: str | None = None,
        order_date: date | None = None,
        expected_date: date | None = None,
        payment_terms: str = "NET_30",
        delivery_address: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """WP-51: Atomically convert an APPROVED purchase request into a draft PO.

        Delegates to `create_po` so locking, idempotency, currency, and line copying
        share one authoritative code path. Zero GL postings.
        """
        pr = cls.get_pr(db, business_id, pr_id, for_update=True)
        resolved_supplier = supplier_id or pr.suggested_supplier_id
        if not resolved_supplier:
            raise ProcurementError("A supplier_id is required to convert this PR to a PO.")
        resolved_order_date = order_date or datetime.now(UTC).date()
        resolved_expected_date = (
            expected_date
            if expected_date is not None
            else (
                pr.required_by_date
                if pr.required_by_date and pr.required_by_date >= resolved_order_date
                else None
            )
        )
        po_payload = PoCreateIn(
            po_number=po_number,
            supplier_id=resolved_supplier,
            purchase_request_id=pr.id,
            quotation_id=quotation_id,
            order_date=resolved_order_date,
            expected_date=resolved_expected_date,
            currency=pr.currency,
            payment_terms=payment_terms,
            delivery_address=delivery_address,
            notes=notes or f"Converted from PR {pr.request_number}",
        )
        po_out = cls.create_po(
            db,
            organization_id=organization_id,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            payload=po_payload,
        )
        record_financial_audit_event(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category="PROC_PR_CONVERTED_TO_PO",
            target_entity="PurchaseRequest",
            target_id=pr.id,
            change_summary={"request_number": pr.request_number, "po_id": po_out["id"], "po_number": po_number},
        )
        db.flush()
        return po_out

    @classmethod
    def _get_po_and_link(cls, db: Session, business_id: str, po_id: str) -> tuple[PurchaseOrder, ProcurementPoLink]:
        po = db.execute(_lock_if_pg(select(PurchaseOrder).where(and_(PurchaseOrder.id == po_id, PurchaseOrder.business_id == business_id)), db)).scalar_one_or_none()
        if not po:
            raise ProcurementNotFoundError("Purchase Order not found.")
        link = db.execute(_lock_if_pg(select(ProcurementPoLink).where(ProcurementPoLink.purchase_order_id == po.id), db)).scalar_one_or_none()
        if not link:
            biz_org = db.execute(select(Business.organization_id).where(Business.id == business_id)).scalar_one()
            link = ProcurementPoLink(
                organization_id=biz_org, business_id=business_id, purchase_order_id=po.id,
                workflow_status=po.status, current_version_number=1,
            )
            db.add(link)
            db.flush()
        return po, link

    @classmethod
    def po_action(
        cls, db: Session, *, business_id: str, po_id: str, action: str,
        actor_id: str, actor_role: str, reason: str | None = None,
        emergency_override: bool = False, emergency_reason: str | None = None,
        _from_universal_engine: bool = False,
        _universal_is_self_approved: bool = False,
    ) -> dict[str, Any]:
        po, link = cls._get_po_and_link(db, business_id, po_id)
        now = datetime.now(UTC)
        if action == "review":
            if link.workflow_status != PoWorkflowStatus.DRAFT.value:
                raise ProcurementError(f"Only DRAFT POs can enter REVIEW (got {link.workflow_status}).")
            link.workflow_status = PoWorkflowStatus.REVIEW.value
        elif action == "submit":
            if link.workflow_status not in (PoWorkflowStatus.DRAFT.value, PoWorkflowStatus.REVIEW.value):
                raise ProcurementError(f"PO in '{link.workflow_status}' cannot be submitted.")
            link.workflow_status = PoWorkflowStatus.PENDING_APPROVAL.value
            link.submitted_by = actor_id
            link.submitted_at = now
            db.flush()
            from app.models.approvals import ApprovalInstance
            from app.services.approval_engine_service import ApprovalEngineService
            from app.services.approval_module_bridge import submit_module_record

            existing_apv = db.execute(
                select(ApprovalInstance.id).where(
                    and_(
                        ApprovalInstance.business_id == business_id,
                        ApprovalInstance.entity_type == "PURCHASE_ORDER",
                        ApprovalInstance.entity_id == po.id,
                        ApprovalInstance.status == "PENDING",
                    )
                )
            ).scalar_one_or_none()
            if existing_apv:
                created_apv_id = existing_apv
            else:
                wf_match = ApprovalEngineService.resolve_matching_workflow(
                    db,
                    business_id=business_id,
                    module="PROCUREMENT",
                    entity_type="PURCHASE_ORDER",
                    amount=po.total_amount,
                    currency=po.currency,
                )
                if wf_match is not None:
                    wf, _ = wf_match
                    apv_inst = submit_module_record(
                        db,
                        organization_id=link.organization_id or wf.organization_id,
                        business_id=business_id,
                        actor_id=actor_id,
                        actor_role=actor_role,
                        entity_type="PURCHASE_ORDER",
                        entity_id=po.id,
                        workflow_id=wf.id,
                        comment=reason or f"Submitted PO {po.po_number} for approval.",
                    )
                    created_apv_id = apv_inst.id
                else:
                    created_apv_id = None
        elif action == "approve":
            if link.workflow_status != PoWorkflowStatus.PENDING_APPROVAL.value:
                raise ProcurementError(f"PO must be PENDING_APPROVAL to approve (got {link.workflow_status}).")
            if _from_universal_engine:
                is_self, fully_approved, apv_id = _universal_is_self_approved, True, None
            else:
                from app.services.approval_module_bridge import authorize_and_record_module_approval

                is_self, fully_approved, apv_id = authorize_and_record_module_approval(
                    db, business_id=business_id, organization_id=link.organization_id,
                    module="PROCUREMENT", entity_type="PURCHASE_ORDER", entity_id=po.id,
                    actor_id=actor_id, actor_role=actor_role,
                    record_created_by=link.submitted_by or po.created_by,
                    record_description=f"PurchaseOrder {po.po_number}",
                    target_entity="PurchaseOrder",
                    amount=po.total_amount, currency=po.currency,
                    allow_emergency_override=emergency_override, emergency_reason=emergency_reason,
                    error_cls=ProcurementError,
                )
            if not fully_approved:
                record_financial_audit_event(
                    db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
                    event_category="PROC_PO_STAGE_ADVANCED", target_entity="PurchaseOrder",
                    target_id=po.id, change_summary={"approval_instance_id": apv_id, "status": link.workflow_status},
                )
                db.flush()
                return cls.serialize_po(db, po)
            link.workflow_status = PoWorkflowStatus.APPROVED.value
            link.approved_version_number = link.current_version_number
            link.approved_by = actor_id
            link.approved_at = now
            link.is_self_approved = is_self
            po.status = "APPROVED"
            po.approved_by = actor_id
            po.approved_at = now
            for ver in db.execute(select(ProcurementPoVersion).where(ProcurementPoVersion.purchase_order_id == po.id)).scalars():
                if ver.version_number == link.current_version_number:
                    ver.status = "APPROVED"
                    ver.approved_by = actor_id
                    ver.approved_at = now
                elif ver.status == "APPROVED":
                    ver.status = "SUPERSEDED"
        elif action == "reject":
            if link.workflow_status != PoWorkflowStatus.PENDING_APPROVAL.value:
                raise ProcurementError(f"PO in '{link.workflow_status}' cannot be rejected.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PURCHASE_ORDER", entity_id=po.id,
                    action="reject", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProcurementError,
                )
            link.workflow_status = PoWorkflowStatus.DRAFT.value
            link.rejection_reason = (reason or "").strip()
        elif action == "return":
            if link.workflow_status != PoWorkflowStatus.PENDING_APPROVAL.value:
                raise ProcurementError(f"PO in '{link.workflow_status}' cannot be returned.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PURCHASE_ORDER", entity_id=po.id,
                    action="return", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProcurementError,
                )
            link.workflow_status = PoWorkflowStatus.DRAFT.value
            link.rejection_reason = (reason or "").strip()
        elif action == "issue":
            if link.workflow_status != PoWorkflowStatus.APPROVED.value:
                raise ProcurementError(f"Unapproved PO cannot be issued (current status: {link.workflow_status}).")
            if po.expected_date is not None and po.expected_date < po.order_date:
                raise ProcurementError("Cannot issue PO when expected_date is earlier than order_date.")
            link.workflow_status = PoWorkflowStatus.ISSUED.value
            link.issued_by = actor_id
            link.issued_at = now
        elif action == "close":
            if link.workflow_status not in (PoWorkflowStatus.RECEIVED.value, PoWorkflowStatus.PARTIALLY_RECEIVED.value):
                raise ProcurementError(f"PO in '{link.workflow_status}' cannot be closed.")
            link.workflow_status = PoWorkflowStatus.CLOSED.value
        elif action == "cancel":
            if link.workflow_status in (PoWorkflowStatus.RECEIVED.value, PoWorkflowStatus.CLOSED.value, PoWorkflowStatus.CANCELLED.value):
                raise ProcurementError(f"PO in '{link.workflow_status}' cannot be cancelled.")
            if not _from_universal_engine:
                from app.services.approval_module_bridge import sync_module_negative_decision

                sync_module_negative_decision(
                    db, business_id=business_id, entity_type="PURCHASE_ORDER", entity_id=po.id,
                    action="cancel", actor_id=actor_id, actor_role=actor_role, reason=reason,
                    error_cls=ProcurementError,
                )
            link.workflow_status = PoWorkflowStatus.CANCELLED.value
            link.cancellation_reason = (reason or "").strip()
            po.status = "CANCELLED"
        else:
            raise ProcurementError(f"Unsupported PO action '{action}'.")

        change_summary: dict[str, Any] = {"po_number": po.po_number, "workflow_status": link.workflow_status}
        if action == "submit":
            change_summary["approval_instance_id"] = created_apv_id
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category=f"PO_{action.upper()}", target_entity="PurchaseOrder", target_id=po.id,
            change_summary=change_summary,
            rationale=reason,
        )
        db.flush()
        return cls.serialize_po(db, po)

    @classmethod
    def revise_po(
        cls, db: Session, *, business_id: str, po_id: str,
        actor_id: str, actor_role: str, payload: PoReviseIn,
    ) -> dict[str, Any]:
        po, link = cls._get_po_and_link(db, business_id, po_id)
        if link.workflow_status not in (PoWorkflowStatus.APPROVED.value, PoWorkflowStatus.ISSUED.value):
            raise ProcurementError("Only APPROVED or ISSUED POs require revision versioning.")
        next_v = link.current_version_number + 1
        link.current_version_number = next_v
        link.workflow_status = PoWorkflowStatus.DRAFT.value
        link.submitted_by = None
        link.submitted_at = None
        if payload.delivery_address is not None:
            link.delivery_address = payload.delivery_address
        if payload.payment_terms is not None:
            link.payment_terms = payload.payment_terms.upper()
        if payload.expected_date is not None:
            if payload.expected_date < po.order_date:
                raise ProcurementError("expected_date must be on or after order_date.")
            po.expected_date = payload.expected_date
        if payload.notes is not None:
            po.notes = payload.notes
        po.status = "DRAFT"
        db.add(
            ProcurementPoVersion(
                organization_id=link.organization_id, business_id=business_id, purchase_order_id=po.id,
                version_number=next_v, status="DRAFT", total_amount=po.total_amount, currency=po.currency,
                snapshot_json={"delivery_address": link.delivery_address, "payment_terms": link.payment_terms},
                change_summary=payload.change_summary, created_by=actor_id, created_at=datetime.now(UTC),
            )
        )
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PO_REVISED", target_entity="PurchaseOrder", target_id=po.id,
            change_summary={"new_version": next_v, "preserved_approved": link.approved_version_number},
            rationale=payload.change_summary,
        )
        db.flush()
        return cls.serialize_po(db, po)

    # ------------------------------------------------------------------
    # Goods Receipt & Safe Inventory Sync (NO GL postings!)
    # ------------------------------------------------------------------
    @classmethod
    def receive_goods(
        cls, db: Session, *, organization_id: str, business_id: str, po_id: str,
        actor_id: str, actor_role: str, payload: ProcurementGrnIn,
    ) -> dict[str, Any]:
        po, link = cls._get_po_and_link(db, business_id, po_id)
        if link.workflow_status not in (
            PoWorkflowStatus.ISSUED.value,
            PoWorkflowStatus.PARTIALLY_RECEIVED.value,
        ):
            raise ProcurementError(f"Cannot receive goods for PO in '{link.workflow_status}' status.")
        try:
            grn = CommercialService.create_goods_receipt(
                db, business_id, po.id, grn_number=payload.grn_number,
                receipt_date=payload.receipt_date,
                lines_data=[ln.model_dump() for ln in payload.lines],
                notes=payload.notes, allow_over_receipt=False,
                created_by=actor_id, actor_role=actor_role,
            )
        except CommercialError as exc:
            raise ProcurementError(str(exc)) from exc

        movement_ids: list[str] = []
        if payload.sync_inventory:
            for gline in grn.lines:
                if gline.product_id is None:
                    continue
                prod = db.get(Product, gline.product_id)
                if not prod or (prod.business_id and prod.business_id != business_id):
                    raise ProcurementError(f"Product '{gline.product_id}' does not belong to this business.")
                ref_key = f"GRN:{grn.id}:{gline.po_line_id}"
                dup_mov = db.execute(
                    select(InventoryMovement.id).where(
                        and_(InventoryMovement.business_id == business_id, InventoryMovement.reference == ref_key)
                    )
                ).scalar_one_or_none()
                if dup_mov:
                    continue
                qty_dec = _q(gline.quantity_received)
                if qty_dec <= 0:
                    continue
                if payload.warehouse_id:
                    from app.services.inventory_ops_service import (
                        InventoryAccessDeniedError,
                        InventoryConflictError,
                        InventoryNotFoundError,
                        InventoryOpsError,
                        InventoryOpsService,
                    )
                    try:
                        mov = InventoryOpsService.record_grn_receipt(
                            db,
                            organization_id=organization_id,
                            business_id=business_id,
                            warehouse_id=payload.warehouse_id,
                            location_id=payload.location_id,
                            uom_id=payload.uom_id,
                            product_id=prod.id,
                            quantity=qty_dec,
                            unit_cost=gline.unit_price,
                            currency=po.currency,
                            receipt_date=payload.receipt_date,
                            reference=ref_key,
                            grn_id=grn.id,
                            actor_id=actor_id,
                            actor_role=actor_role,
                        )
                    except (InventoryOpsError, InventoryNotFoundError, InventoryConflictError, InventoryAccessDeniedError) as exc:
                        raise ProcurementError(str(exc)) from exc
                    movement_ids.append(mov.id)
                    continue
                inv = db.execute(
                    _lock_if_pg(select(Inventory).where(and_(Inventory.business_id == business_id, Inventory.product_id == prod.id)), db)
                ).scalar_one_or_none()
                if not inv:
                    inv = Inventory(
                        business_id=business_id, product_id=prod.id, stock_quantity=ZERO,
                        reorder_threshold=Decimal("10.0000"), warehouse_location=payload.warehouse_location,
                    )
                    db.add(inv)
                    db.flush()
                before = _q(inv.stock_quantity)
                inv.stock_quantity = _q(before + qty_dec)
                inv.warehouse_location = payload.warehouse_location
                from app.analytics.inventory.cost_semantics import CostStatus, classify_unit_cost

                cost_status = classify_unit_cost(
                    gline.unit_price,
                    getattr(prod, "cost_applicability", None),
                    product_name=prod.name,
                )
                norm_cost = (
                    _q(gline.unit_price)
                    if cost_status in (CostStatus.KNOWN_COST, CostStatus.EXPLICIT_ZERO_COST)
                    and gline.unit_price is not None
                    else None
                )
                mov = InventoryMovement(
                    business_id=business_id, product_id=prod.id, movement_date=payload.receipt_date,
                    movement_type=MovementType.RECEIPT.value, quantity=qty_dec,
                    unit_cost=norm_cost, reason_code=MovementReasonCode.PURCHASE_RECEIPT.value,
                    stock_before=before, stock_after=inv.stock_quantity,
                    status=MovementStatus.POSTED.value, reference=ref_key,
                    journal_entry_id=None,  # Strictly NO automatic GL posting in WP-42/43
                    approved_by=actor_id, approved_at=datetime.now(UTC),
                )
                mov.calculate_valuation()
                if cost_status == CostStatus.EXPLICIT_ZERO_COST:
                    mov.valuation_status = CostStatus.EXPLICIT_ZERO_COST.value
                elif cost_status == CostStatus.NOT_APPLICABLE:
                    mov.valuation_status = CostStatus.NOT_APPLICABLE.value
                db.add(mov)
                db.flush()
                movement_ids.append(mov.id)

        meta = ProcurementReceiptMeta(
            organization_id=organization_id, business_id=business_id, grn_id=grn.id,
            warehouse_location=payload.warehouse_location,
            inspection_status=payload.inspection_status.value,
            rejected_quantity=_q(payload.rejected_quantity),
            damaged_quantity=_q(payload.damaged_quantity),
            stock_movement_ids=movement_ids,
            inventory_synced=bool(movement_ids),
            notes=payload.notes, created_by=actor_id,
        )
        db.add(meta)
        link.workflow_status = PoWorkflowStatus.RECEIVED.value if po.status == "RECEIVED" else PoWorkflowStatus.PARTIALLY_RECEIVED.value
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PROC_GRN_RECORDED", target_entity="GoodsReceiptNote", target_id=grn.id,
            change_summary={"grn_number": grn.grn_number, "warehouse": payload.warehouse_location, "stock_movements": len(movement_ids), "gl_posted": False},
        )
        db.flush()
        return {
            "id": grn.id,
            "grn_number": grn.grn_number,
            "purchase_order_id": po.id,
            "po_status": link.workflow_status,
            "warehouse_location": meta.warehouse_location,
            "inspection_status": meta.inspection_status,
            "stock_movement_ids": movement_ids,
            "gl_posted": False,
        }

    @classmethod
    def link_vendor_bill(
        cls, db: Session, *, business_id: str, po_id: str, vendor_bill_id: str,
        actor_id: str, actor_role: str,
    ) -> dict[str, Any]:
        po, _ = cls._get_po_and_link(db, business_id, po_id)
        bill = db.execute(select(VendorBill).where(and_(VendorBill.id == vendor_bill_id, VendorBill.business_id == business_id))).scalar_one_or_none()
        if not bill:
            raise ProcurementError("Vendor Bill not found in this business.")
        if bill.supplier_id != po.supplier_id:
            raise ProcurementError("Vendor Bill supplier does not match PO supplier.")
        if bill.currency != po.currency:
            raise ProcurementError("Vendor Bill currency does not match PO currency.")
        po.converted_bill_id = bill.id
        for grn in po.receipts:
            grn.linked_bill_id = bill.id
        match = CommercialService.evaluate_three_way_match(db, business_id, po.id, bill.id)
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PO_BILL_LINKED", target_entity="PurchaseOrder", target_id=po.id,
            change_summary={"vendor_bill_id": bill.id, "bill_number": bill.bill_number, "match_status": match["match_status"]},
        )
        db.flush()
        return {"purchase_order_id": po.id, "vendor_bill_id": bill.id, "match": match}

    # ------------------------------------------------------------------
    # Secure Documents
    # ------------------------------------------------------------------
    @classmethod
    def save_document(
        cls, db: Session, *, organization_id: str, business_id: str,
        entity_type: str, entity_id: str, filename: str, content_type: str,
        data: bytes, actor_id: str, actor_role: str,
    ) -> ProcurementDocument:
        if not data:
            raise ProcurementError("Uploaded file is empty.")
        if len(data) > MAX_DOC_BYTES:
            raise ProcurementError("Uploaded file exceeds 15 MiB limit.")
        safe_orig = sanitize_filename(filename or "attachment.bin")
        ext = Path(safe_orig).suffix.lower()
        if ext not in ALLOWED_DOC_EXTS:
            raise ProcurementError(f"Unsupported file extension '{ext}'.")
        base = Path(getattr(settings, "DATA_DIR", "data")).resolve()
        target_dir = (base / "tenants" / sanitize_filename(business_id) / "procurement" / entity_type.lower() / sanitize_filename(entity_id)).resolve()
        if not target_dir.is_relative_to(base):
            raise ProcurementError("Invalid storage path.")
        target_dir.mkdir(parents=True, exist_ok=True)
        stored = f"{uuid4().hex}_{safe_orig}"
        fp = (target_dir / stored).resolve()
        if not fp.is_relative_to(target_dir):
            raise ProcurementError("Path traversal detected.")
        fp.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        doc = ProcurementDocument(
            organization_id=organization_id, business_id=business_id,
            entity_type=entity_type.upper(), entity_id=entity_id,
            original_filename=safe_orig, stored_filename=stored,
            storage_key=str(fp.relative_to(base)).replace("\\", "/"),
            content_type=(content_type or "application/octet-stream")[:128],
            size_bytes=len(data), sha256_hash=digest, uploaded_by=actor_id,
            created_at=datetime.now(UTC),
        )
        db.add(doc)
        db.flush()
        record_financial_audit_event(
            db, business_id=business_id, actor_id=actor_id, actor_role=actor_role,
            event_category="PROC_DOCUMENT_UPLOADED", target_entity="ProcurementDocument", target_id=doc.id,
            change_summary={"entity_type": doc.entity_type, "filename": safe_orig, "sha256": digest},
        )
        db.flush()
        return doc

    # ------------------------------------------------------------------
    # BI Summary (distinct requested / approved / ordered / received / invoiced / paid)
    # ------------------------------------------------------------------
    @classmethod
    def get_bi_summary(cls, db: Session, *, business_id: str, as_of_date: date | None = None) -> ProcurementBiSummaryOut:
        ref = as_of_date or datetime.now(UTC).date()
        prs = list(db.execute(select(PurchaseRequest).where(PurchaseRequest.business_id == business_id)).scalars().all())
        pos = list(db.execute(select(PurchaseOrder).where(PurchaseOrder.business_id == business_id)).scalars().all())
        links = {
            lk.purchase_order_id: lk
            for lk in db.execute(select(ProcurementPoLink).where(ProcurementPoLink.business_id == business_id)).scalars()
        }
        grns = list(db.execute(select(GoodsReceiptNote).where(GoodsReceiptNote.business_id == business_id)).scalars().all())
        bills = {b.id: b for b in db.execute(select(VendorBill).where(VendorBill.business_id == business_id)).scalars()}
        sup_map = {s.id: s for s in db.execute(select(Supplier).where(Supplier.business_id == business_id)).scalars()}
        prof_map = {p.supplier_id: p for p in db.execute(select(ProcurementSupplierProfile).where(ProcurementSupplierProfile.business_id == business_id)).scalars()}

        pr_by_status: dict[str, int] = {}
        turnarounds: list[float] = []
        curs: set[str] = set()
        for p in prs:
            pr_by_status[p.status] = pr_by_status.get(p.status, 0) + 1
            curs.add(p.currency)
            if p.submitted_at and p.approved_at:
                s_ts = p.submitted_at if p.submitted_at.tzinfo else p.submitted_at.replace(tzinfo=UTC)
                a_ts = p.approved_at if p.approved_at.tzinfo else p.approved_at.replace(tzinfo=UTC)
                turnarounds.append(max(0.0, (a_ts - s_ts).total_seconds() / 3600.0))

        po_by_status: dict[str, int] = {}
        overdue = 0
        partial = 0
        sup_spend: dict[tuple[str, str], Decimal] = {}
        cat_spend: dict[tuple[str, str], Decimal] = {}
        committed_statuses = {"APPROVED", "ISSUED", "PARTIALLY_RECEIVED", "RECEIVED", "CLOSED"}

        for po in pos:
            curs.add(po.currency)
            ws = links[po.id].workflow_status if po.id in links else po.status
            po_by_status[ws] = po_by_status.get(ws, 0) + 1
            if ws == "PARTIALLY_RECEIVED":
                partial += 1
            if ws in ("APPROVED", "ISSUED", "PARTIALLY_RECEIVED") and po.expected_date and po.expected_date < ref:
                overdue += 1
            if ws in committed_statuses:
                sup_spend[(po.supplier_id, po.currency)] = sup_spend.get((po.supplier_id, po.currency), ZERO) + po.total_amount
                cat = prof_map[po.supplier_id].category if po.supplier_id in prof_map else "GENERAL"
                cat_spend[(cat, po.currency)] = cat_spend.get((cat, po.currency), ZERO) + po.total_amount

        spend_by_cur: list[ProcurementCurrencySpendOut] = []
        for cur in sorted(curs):
            req_draft = sum((p.estimated_total for p in prs if p.currency == cur and p.status in ("DRAFT", "SUBMITTED", "UNDER_REVIEW", "RETURNED")), ZERO)
            app_pr = sum((p.estimated_total for p in prs if p.currency == cur and p.status in ("APPROVED", "CONVERTED", "CLOSED")), ZERO)
            cur_pos = [po for po in pos if po.currency == cur]
            ord_pos = [po for po in cur_pos if (links[po.id].workflow_status if po.id in links else po.status) in committed_statuses]
            ord_tot = sum((po.total_amount for po in ord_pos), ZERO)
            out_tot = sum(
                (
                    po.total_amount
                    for po in ord_pos
                    if (links[po.id].workflow_status if po.id in links else po.status) in ("APPROVED", "ISSUED", "PARTIALLY_RECEIVED")
                ),
                ZERO,
            )
            po_cur_ids = {po.id for po in cur_pos}
            recv_tot = sum(
                (ln.quantity_received * ln.unit_price for g in grns if g.purchase_order_id in po_cur_ids for ln in g.lines),
                ZERO,
            )
            linked_bills = [bills[po.converted_bill_id] for po in cur_pos if po.converted_bill_id and po.converted_bill_id in bills]
            inv_tot = sum((b.total_amount for b in linked_bills), ZERO)
            paid_tot = sum((b.amount_paid for b in linked_bills), ZERO)
            spend_by_cur.append(
                ProcurementCurrencySpendOut(
                    currency=cur,
                    requested_draft_total=_q(req_draft),
                    approved_pr_total=_q(app_pr),
                    ordered_po_total=_q(ord_tot),
                    outstanding_po_total=_q(out_tot),
                    received_grn_total=_q(recv_tot),
                    linked_invoiced_total=_q(inv_tot),
                    paid_total=_q(paid_tot),
                )
            )

        avg_turn = Decimal(str(sum(turnarounds) / len(turnarounds))).quantize(Decimal("0.01")) if turnarounds else None
        return ProcurementBiSummaryOut(
            business_id=business_id,
            as_of_date=ref,
            pr_by_status=pr_by_status,
            po_by_status=po_by_status,
            avg_pr_approval_hours=avg_turn,
            overdue_po_count=overdue,
            partial_delivery_po_count=partial,
            spend_by_currency=spend_by_cur,
            spend_by_supplier=[
                {"supplier_id": sid, "supplier_name": sup_map[sid].supplier_name if sid in sup_map else sid, "currency": cur, "ordered_total": str(_q(amt))}
                for (sid, cur), amt in sorted(sup_spend.items())
            ],
            spend_by_category=[
                {"category": cat, "currency": cur, "ordered_total": str(_q(amt))}
                for (cat, cur), amt in sorted(cat_spend.items())
            ],
        )
