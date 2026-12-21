"""Commercial & Purchasing Workflows Service (WP-4E).

Implements Customer Quotations, Sales Orders, Purchase Orders, Goods Receipt Notes (GRNs),
and Three-Way Matching (PO <-> GRN <-> Vendor Bill), reusing ReceivablesService and PayablesService
without duplicating GL posting logic.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.commercial import (
    CustomerQuotation,
    CustomerQuotationLine,
    GoodsReceiptLine,
    GoodsReceiptNote,
    PurchaseOrder,
    PurchaseOrderLine,
    SalesOrder,
    SalesOrderLine,
)
from app.models.finance.payables import Supplier, VendorBill
from app.services.finance.maker_checker_service import MakerCheckerService
from app.services.finance.payables_service import PayablesError, PayablesService
from app.services.finance.receivables_service import ReceivablesError, ReceivablesService

Q4 = Decimal("0.0001")


class CommercialError(Exception):
    """Domain error for commercial and purchasing workflows."""


class CommercialNotFoundError(CommercialError):
    """Raised when a commercial record does not exist in the target business."""


def _compute_line_amounts(lines_data: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Decimal, Decimal, Decimal]:
    if not lines_data:
        raise CommercialError("At least one line item is required.")
    computed: list[dict[str, Any]] = []
    subtotal = Decimal("0.0000")
    tax_total = Decimal("0.0000")
    for idx, item in enumerate(lines_data, start=1):
        qty = Decimal(str(item.get("quantity", 0))).quantize(Q4)
        price = Decimal(str(item.get("unit_price", 0))).quantize(Q4)
        tax_rate = Decimal(str(item.get("tax_rate", "0.0000"))).quantize(Q4)
        if qty <= Decimal(0):
            raise CommercialError(f"Line {idx}: quantity must be strictly positive.")
        if price < Decimal(0):
            raise CommercialError(f"Line {idx}: unit_price cannot be negative.")
        if tax_rate < Decimal(0):
            raise CommercialError(f"Line {idx}: tax_rate cannot be negative.")
        line_sub = (qty * price).quantize(Q4)
        line_tax = (line_sub * tax_rate).quantize(Q4)
        line_tot = (line_sub + line_tax).quantize(Q4)
        subtotal += line_sub
        tax_total += line_tax
        computed.append(
            {
                "line_number": idx,
                "product_id": item.get("product_id"),
                "description": str(item.get("description") or "").strip(),
                "quantity": qty,
                "unit_price": price,
                "tax_rate": tax_rate,
                "line_subtotal": line_sub,
                "line_tax": line_tax,
                "line_total": line_tot,
            }
        )
        if not computed[-1]["description"]:
            raise CommercialError(f"Line {idx}: description is required.")
    total = (subtotal + tax_total).quantize(Q4)
    return computed, subtotal.quantize(Q4), tax_total.quantize(Q4), total


def _record_audit(
    db: Session,
    *,
    business_id: str,
    actor_id: str,
    actor_role: str,
    category: str,
    target_entity: str,
    target_id: str,
    summary: dict[str, Any],
    rationale: str | None = None,
) -> None:
    db.add(
        FinancialAuditEvent(
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            event_category=category,
            target_entity=target_entity,
            target_id=target_id,
            change_summary=summary,
            rationale=rationale,
        )
    )


class CommercialService:
    """Service layer for Quotations, Sales Orders, Purchase Orders, GRNs, and 3-Way Match."""

    # --------------------------------------------------------------------------
    # SALES: QUOTATIONS & SALES ORDERS
    # --------------------------------------------------------------------------

    @classmethod
    def create_quotation(
        cls,
        db: Session,
        business_id: str,
        *,
        customer_id: int,
        quotation_number: str,
        quotation_date: date,
        valid_until: date,
        currency: str = "AED",
        lines_data: list[dict[str, Any]],
        notes: str | None = None,
        created_by: str,
        actor_role: str = "operator",
    ) -> CustomerQuotation:
        cust = db.execute(
            select(Customer).where(Customer.business_id == business_id, Customer.id == customer_id)
        ).scalar_one_or_none()
        if not cust:
            raise CommercialError(f"Customer '{customer_id}' not found in this business.")
        qnum = quotation_number.strip()
        if not qnum:
            raise CommercialError("quotation_number is required.")
        if valid_until < quotation_date:
            raise CommercialError("valid_until cannot precede quotation_date.")
        dup = db.execute(
            select(CustomerQuotation).where(
                CustomerQuotation.business_id == business_id,
                CustomerQuotation.quotation_number == qnum,
            )
        ).scalar_one_or_none()
        if dup:
            raise CommercialError(f"Quotation '{qnum}' already exists in this business.")

        computed, sub, tax, tot = _compute_line_amounts(lines_data)
        q = CustomerQuotation(
            business_id=business_id,
            customer_id=customer_id,
            quotation_number=qnum,
            quotation_date=quotation_date,
            valid_until=valid_until,
            currency=currency.upper(),
            status="DRAFT",
            subtotal=sub,
            tax_amount=tax,
            total_amount=tot,
            notes=notes,
            created_by=created_by,
        )
        db.add(q)
        db.flush()
        for cl in computed:
            db.add(CustomerQuotationLine(quotation_id=q.id, **cl))
        _record_audit(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            category="QUOTATION_CREATE",
            target_entity="CustomerQuotation",
            target_id=q.id,
            summary={"quotation_number": qnum, "total_amount": str(tot)},
        )
        db.flush()
        db.refresh(q)
        return q

    @classmethod
    def update_quotation(
        cls,
        db: Session,
        business_id: str,
        quotation_id: str,
        *,
        customer_id: int | None = None,
        quotation_date: date | None = None,
        valid_until: date | None = None,
        currency: str | None = None,
        notes: str | None = None,
        update_notes: bool = False,
        lines_data: list[dict[str, Any]] | None = None,
        updated_by: str,
        actor_role: str = "operator",
    ) -> CustomerQuotation:
        """Update a DRAFT customer quotation and recalculate totals if lines change."""
        q = db.get(CustomerQuotation, quotation_id)
        if not q or q.business_id != business_id:
            raise CommercialNotFoundError("Quotation not found in this business.")
        if q.status != "DRAFT":
            raise CommercialError(f"Quotation in status '{q.status}' cannot be edited.")

        updated_fields: list[str] = []
        if customer_id is not None:
            cust = db.execute(
                select(Customer).where(Customer.business_id == business_id, Customer.id == customer_id)
            ).scalar_one_or_none()
            if not cust:
                raise CommercialError(f"Customer '{customer_id}' not found in this business.")
            q.customer_id = customer_id
            updated_fields.append("customer_id")

        new_q_date = quotation_date if quotation_date is not None else q.quotation_date
        new_valid_until = valid_until if valid_until is not None else q.valid_until
        if new_valid_until < new_q_date:
            raise CommercialError("valid_until cannot precede quotation_date.")
        if quotation_date is not None:
            q.quotation_date = quotation_date
            updated_fields.append("quotation_date")
        if valid_until is not None:
            q.valid_until = valid_until
            updated_fields.append("valid_until")

        if currency is not None:
            curr = currency.strip().upper()
            if len(curr) < 3:
                raise CommercialError("currency must be a valid ISO code.")
            q.currency = curr
            updated_fields.append("currency")

        if update_notes:
            q.notes = notes
            updated_fields.append("notes")

        if lines_data is not None:
            computed, sub, tax, tot = _compute_line_amounts(lines_data)
            for old_line in list(q.lines):
                db.delete(old_line)
            db.flush()
            for cl in computed:
                db.add(CustomerQuotationLine(quotation_id=q.id, **cl))
            q.subtotal = sub
            q.tax_amount = tax
            q.total_amount = tot
            updated_fields.append("lines")

        _record_audit(
            db,
            business_id=business_id,
            actor_id=updated_by,
            actor_role=actor_role,
            category="QUOTATION_UPDATE",
            target_entity="CustomerQuotation",
            target_id=q.id,
            summary={
                "quotation_number": q.quotation_number,
                "updated_fields": sorted(updated_fields),
                "total_amount": str(q.total_amount),
            },
        )
        db.flush()
        db.refresh(q)
        return q

    @classmethod
    def approve_quotation(
        cls,
        db: Session,
        business_id: str,
        quotation_id: str,
        *,
        approved_by: str,
        actor_role: str,
    ) -> CustomerQuotation:
        q = db.get(CustomerQuotation, quotation_id)
        if not q or q.business_id != business_id:
            raise CommercialError("Quotation not found in this business.")
        if q.status != "DRAFT":
            raise CommercialError(f"Quotation in status '{q.status}' cannot be approved.")
        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            record_created_by=q.created_by,
            record_description=f"CustomerQuotation {q.quotation_number}",
            target_entity="CustomerQuotation",
            target_id=q.id,
        )
        q.status = "APPROVED"
        q.approved_by = approved_by
        q.approved_at = datetime.now(UTC)
        _record_audit(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            category="QUOTATION_APPROVE",
            target_entity="CustomerQuotation",
            target_id=q.id,
            summary={"quotation_number": q.quotation_number, "status": "APPROVED"},
        )
        db.flush()
        return q

    @classmethod
    def accept_quotation(
        cls,
        db: Session,
        business_id: str,
        quotation_id: str,
        *,
        actor_id: str,
        actor_role: str,
    ) -> CustomerQuotation:
        q = db.get(CustomerQuotation, quotation_id)
        if not q or q.business_id != business_id:
            raise CommercialError("Quotation not found in this business.")
        if q.status != "APPROVED":
            raise CommercialError(f"Only APPROVED quotations can be accepted (current: '{q.status}').")
        q.status = "ACCEPTED"
        _record_audit(
            db,
            business_id=business_id,
            actor_id=actor_id,
            actor_role=actor_role,
            category="QUOTATION_ACCEPT",
            target_entity="CustomerQuotation",
            target_id=q.id,
            summary={"quotation_number": q.quotation_number, "status": "ACCEPTED"},
        )
        db.flush()
        return q

    @classmethod
    def convert_quotation_to_sales_order(
        cls,
        db: Session,
        business_id: str,
        quotation_id: str,
        *,
        order_number: str,
        order_date: date,
        expected_delivery_date: date | None = None,
        created_by: str,
        actor_role: str = "operator",
    ) -> SalesOrder:
        q = db.get(CustomerQuotation, quotation_id)
        if not q or q.business_id != business_id:
            raise CommercialError("Quotation not found in this business.")
        if q.converted_sales_order_id or q.status == "CONVERTED":
            raise CommercialError("Quotation has already been converted to a Sales Order.")
        if q.status != "ACCEPTED":
            raise CommercialError(f"Only ACCEPTED quotations can be converted (current: '{q.status}').")

        lines_data = [
            {
                "product_id": ln.product_id,
                "description": ln.description,
                "quantity": ln.quantity,
                "unit_price": ln.unit_price,
                "tax_rate": ln.tax_rate,
            }
            for ln in q.lines
        ]
        so = cls.create_sales_order(
            db,
            business_id,
            customer_id=q.customer_id,
            order_number=order_number,
            order_date=order_date,
            expected_delivery_date=expected_delivery_date,
            currency=q.currency,
            lines_data=lines_data,
            notes=q.notes,
            source_quotation_id=q.id,
            created_by=created_by,
            actor_role=actor_role,
        )
        q.status = "CONVERTED"
        q.converted_sales_order_id = so.id
        db.flush()
        return so

    @classmethod
    def create_sales_order(
        cls,
        db: Session,
        business_id: str,
        *,
        customer_id: int,
        order_number: str,
        order_date: date,
        expected_delivery_date: date | None = None,
        currency: str = "AED",
        lines_data: list[dict[str, Any]],
        notes: str | None = None,
        source_quotation_id: str | None = None,
        created_by: str,
        actor_role: str = "operator",
    ) -> SalesOrder:
        cust = db.execute(
            select(Customer).where(Customer.business_id == business_id, Customer.id == customer_id)
        ).scalar_one_or_none()
        if not cust:
            raise CommercialError(f"Customer '{customer_id}' not found in this business.")
        onum = order_number.strip()
        if not onum:
            raise CommercialError("order_number is required.")
        dup = db.execute(
            select(SalesOrder).where(
                SalesOrder.business_id == business_id, SalesOrder.order_number == onum
            )
        ).scalar_one_or_none()
        if dup:
            raise CommercialError(f"Sales Order '{onum}' already exists in this business.")

        computed, sub, tax, tot = _compute_line_amounts(lines_data)
        so = SalesOrder(
            business_id=business_id,
            customer_id=customer_id,
            order_number=onum,
            order_date=order_date,
            expected_delivery_date=expected_delivery_date,
            currency=currency.upper(),
            status="DRAFT",
            source_quotation_id=source_quotation_id,
            subtotal=sub,
            tax_amount=tax,
            total_amount=tot,
            notes=notes,
            created_by=created_by,
        )
        db.add(so)
        db.flush()
        for cl in computed:
            db.add(SalesOrderLine(sales_order_id=so.id, **cl))
        _record_audit(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            category="SALES_ORDER_CREATE",
            target_entity="SalesOrder",
            target_id=so.id,
            summary={"order_number": onum, "source_quotation_id": source_quotation_id, "total_amount": str(tot)},
        )
        db.flush()
        db.refresh(so)
        return so

    @classmethod
    def approve_sales_order(
        cls,
        db: Session,
        business_id: str,
        sales_order_id: str,
        *,
        approved_by: str,
        actor_role: str,
    ) -> SalesOrder:
        so = db.get(SalesOrder, sales_order_id)
        if not so or so.business_id != business_id:
            raise CommercialError("Sales Order not found in this business.")
        if so.status != "DRAFT":
            raise CommercialError(f"Sales Order in status '{so.status}' cannot be approved.")
        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            record_created_by=so.created_by,
            record_description=f"SalesOrder {so.order_number}",
            target_entity="SalesOrder",
            target_id=so.id,
        )
        so.status = "APPROVED"
        so.approved_by = approved_by
        so.approved_at = datetime.now(UTC)
        _record_audit(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            category="SALES_ORDER_APPROVE",
            target_entity="SalesOrder",
            target_id=so.id,
            summary={"order_number": so.order_number, "status": "APPROVED"},
        )
        db.flush()
        return so

    @classmethod
    def convert_sales_order_to_invoice(
        cls,
        db: Session,
        business_id: str,
        sales_order_id: str,
        *,
        invoice_number: str,
        invoice_date: date,
        due_date: date,
        created_by: str,
        actor_role: str = "operator",
    ) -> dict[str, Any]:
        so = db.get(SalesOrder, sales_order_id)
        if not so or so.business_id != business_id:
            raise CommercialError("Sales Order not found in this business.")
        if so.converted_invoice_id or so.status == "INVOICED":
            raise CommercialError("Sales Order has already been converted to an Invoice.")
        if so.status != "APPROVED":
            raise CommercialError(f"Only APPROVED sales orders can be invoiced (current: '{so.status}').")

        try:
            inv = ReceivablesService.create_invoice(
                db=db,
                business_id=business_id,
                customer_id=so.customer_id,
                invoice_number=invoice_number,
                invoice_date=invoice_date,
                due_date=due_date,
                currency=so.currency,
                lines_data=[
                    {
                        "product_id": ln.product_id,
                        "description": ln.description,
                        "quantity": ln.quantity,
                        "unit_price": ln.unit_price,
                        "tax_rate": ln.tax_rate,
                    }
                    for ln in so.lines
                ],
                notes=f"Converted from Sales Order {so.order_number}",
                created_by=created_by,
            )
        except ReceivablesError as e:
            raise CommercialError(str(e)) from e

        so.status = "INVOICED"
        so.converted_invoice_id = inv.id
        _record_audit(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            category="SALES_ORDER_TO_INVOICE",
            target_entity="SalesOrder",
            target_id=so.id,
            summary={"order_number": so.order_number, "invoice_id": inv.id, "invoice_number": inv.invoice_number},
        )
        db.flush()
        return {"sales_order_id": so.id, "invoice_id": inv.id, "invoice_number": inv.invoice_number, "status": inv.status}

    # --------------------------------------------------------------------------
    # PURCHASING: PURCHASE ORDERS, GRNs & 3-WAY MATCH
    # --------------------------------------------------------------------------

    @classmethod
    def create_purchase_order(
        cls,
        db: Session,
        business_id: str,
        *,
        supplier_id: str,
        po_number: str,
        order_date: date,
        expected_date: date | None = None,
        currency: str = "AED",
        lines_data: list[dict[str, Any]],
        notes: str | None = None,
        created_by: str,
        actor_role: str = "operator",
    ) -> PurchaseOrder:
        sup = db.get(Supplier, supplier_id)
        if not sup or sup.business_id != business_id:
            raise CommercialError(f"Supplier '{supplier_id}' not found in this business.")
        pnum = po_number.strip()
        if not pnum:
            raise CommercialError("po_number is required.")
        dup = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.business_id == business_id, PurchaseOrder.po_number == pnum
            )
        ).scalar_one_or_none()
        if dup:
            raise CommercialError(f"Purchase Order '{pnum}' already exists in this business.")

        computed, sub, tax, tot = _compute_line_amounts(lines_data)
        po = PurchaseOrder(
            business_id=business_id,
            supplier_id=supplier_id,
            po_number=pnum,
            order_date=order_date,
            expected_date=expected_date,
            currency=currency.upper(),
            status="DRAFT",
            subtotal=sub,
            tax_amount=tax,
            total_amount=tot,
            notes=notes,
            created_by=created_by,
        )
        db.add(po)
        db.flush()
        for cl in computed:
            db.add(
                PurchaseOrderLine(
                    purchase_order_id=po.id,
                    line_number=cl["line_number"],
                    product_id=cl["product_id"],
                    description=cl["description"],
                    quantity_ordered=cl["quantity"],
                    quantity_received=Decimal("0.0000"),
                    unit_price=cl["unit_price"],
                    tax_rate=cl["tax_rate"],
                    line_subtotal=cl["line_subtotal"],
                    line_tax=cl["line_tax"],
                    line_total=cl["line_total"],
                )
            )
        _record_audit(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            category="PO_CREATE",
            target_entity="PurchaseOrder",
            target_id=po.id,
            summary={"po_number": pnum, "total_amount": str(tot)},
        )
        db.flush()
        db.refresh(po)
        return po

    @classmethod
    def approve_purchase_order(
        cls,
        db: Session,
        business_id: str,
        purchase_order_id: str,
        *,
        approved_by: str,
        actor_role: str,
    ) -> PurchaseOrder:
        po = db.get(PurchaseOrder, purchase_order_id)
        if not po or po.business_id != business_id:
            raise CommercialError("Purchase Order not found in this business.")
        if po.status != "DRAFT":
            raise CommercialError(f"Purchase Order in status '{po.status}' cannot be approved.")
        MakerCheckerService.assert_can_approve(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            record_created_by=po.created_by,
            record_description=f"PurchaseOrder {po.po_number}",
            target_entity="PurchaseOrder",
            target_id=po.id,
        )
        po.status = "APPROVED"
        po.approved_by = approved_by
        po.approved_at = datetime.now(UTC)
        _record_audit(
            db,
            business_id=business_id,
            actor_id=approved_by,
            actor_role=actor_role,
            category="PO_APPROVE",
            target_entity="PurchaseOrder",
            target_id=po.id,
            summary={"po_number": po.po_number, "status": "APPROVED"},
        )
        db.flush()
        return po

    @classmethod
    def create_goods_receipt(
        cls,
        db: Session,
        business_id: str,
        purchase_order_id: str,
        *,
        grn_number: str,
        receipt_date: date,
        lines_data: list[dict[str, Any]],
        notes: str | None = None,
        allow_over_receipt: bool = False,
        created_by: str,
        actor_role: str = "operator",
    ) -> GoodsReceiptNote:
        po = db.get(PurchaseOrder, purchase_order_id)
        if not po or po.business_id != business_id:
            raise CommercialError("Purchase Order not found in this business.")
        if po.status not in ("APPROVED", "PARTIALLY_RECEIVED", "RECEIVED"):
            raise CommercialError(f"PO in status '{po.status}' cannot receive goods.")
        gnum = grn_number.strip()
        if not gnum:
            raise CommercialError("grn_number is required.")
        dup = db.execute(
            select(GoodsReceiptNote).where(
                GoodsReceiptNote.business_id == business_id, GoodsReceiptNote.grn_number == gnum
            )
        ).scalar_one_or_none()
        if dup:
            raise CommercialError(f"GRN '{gnum}' already exists in this business.")
        if not lines_data:
            raise CommercialError("GRN must contain at least one received line.")

        po_lines_by_id = {ln.id: ln for ln in po.lines}
        grn = GoodsReceiptNote(
            business_id=business_id,
            purchase_order_id=po.id,
            supplier_id=po.supplier_id,
            grn_number=gnum,
            receipt_date=receipt_date,
            status="POSTED",
            notes=notes,
            created_by=created_by,
        )
        db.add(grn)
        db.flush()

        for item in lines_data:
            po_line = po_lines_by_id.get(item.get("po_line_id", ""))
            if not po_line:
                raise CommercialError(f"PO line '{item.get('po_line_id')}' does not belong to this PO.")
            qty_recv = Decimal(str(item.get("quantity_received", 0))).quantize(Q4)
            if qty_recv <= Decimal(0):
                raise CommercialError("Received quantity must be strictly positive.")
            new_cum = (po_line.quantity_received + qty_recv).quantize(Q4)
            if not allow_over_receipt and new_cum > po_line.quantity_ordered:
                raise CommercialError(
                    f"Over-receipt detected on '{po_line.description}': received {new_cum} > ordered {po_line.quantity_ordered}."
                )
            po_line.quantity_received = new_cum
            db.add(
                GoodsReceiptLine(
                    grn_id=grn.id,
                    po_line_id=po_line.id,
                    product_id=po_line.product_id,
                    description=po_line.description,
                    quantity_received=qty_recv,
                    unit_price=po_line.unit_price,
                )
            )

        all_received = all(ln.quantity_received >= ln.quantity_ordered for ln in po.lines)
        po.status = "RECEIVED" if all_received else "PARTIALLY_RECEIVED"
        _record_audit(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            category="GRN_POST",
            target_entity="GoodsReceiptNote",
            target_id=grn.id,
            summary={"grn_number": gnum, "po_number": po.po_number, "po_status": po.status},
        )
        db.flush()
        db.refresh(grn)
        return grn

    @classmethod
    def convert_po_to_vendor_bill(
        cls,
        db: Session,
        business_id: str,
        purchase_order_id: str,
        *,
        bill_number: str,
        bill_date: date,
        due_date: date,
        tax_policy_reference: str | None = None,
        created_by: str,
        actor_role: str = "operator",
    ) -> dict[str, Any]:
        po = db.get(PurchaseOrder, purchase_order_id)
        if not po or po.business_id != business_id:
            raise CommercialError("Purchase Order not found in this business.")
        if po.converted_bill_id or po.status == "BILLED":
            raise CommercialError("Purchase Order has already been converted to a Vendor Bill.")
        if po.status not in ("APPROVED", "PARTIALLY_RECEIVED", "RECEIVED"):
            raise CommercialError(f"PO in status '{po.status}' cannot be converted to a Vendor Bill.")

        bill_lines = []
        for ln in po.lines:
            qty_to_bill = ln.quantity_received if ln.quantity_received > Decimal(0) else ln.quantity_ordered
            bill_lines.append(
                {
                    "description": ln.description,
                    "quantity": qty_to_bill,
                    "unit_price": ln.unit_price,
                    "tax_rate": ln.tax_rate,
                }
            )
        try:
            validated_tax_ref = PayablesService.validate_tax_policy_reference(
                db, business_id, tax_policy_reference
            )
            bill = PayablesService.create_vendor_bill(
                db=db,
                business_id=business_id,
                supplier_id=po.supplier_id,
                bill_number=bill_number,
                bill_date=bill_date,
                due_date=due_date,
                currency=po.currency,
                lines_data=bill_lines,
                tax_policy_reference=validated_tax_ref,
                document_reference=po.po_number,
                created_by=created_by,
            )
        except PayablesError as e:
            raise CommercialError(str(e)) from e

        po.converted_bill_id = bill.id
        po.status = "BILLED"
        for grn in po.receipts:
            grn.linked_bill_id = bill.id
        _record_audit(
            db,
            business_id=business_id,
            actor_id=created_by,
            actor_role=actor_role,
            category="PO_TO_VENDOR_BILL",
            target_entity="PurchaseOrder",
            target_id=po.id,
            summary={
                "po_number": po.po_number,
                "bill_id": bill.id,
                "bill_number": bill.bill_number,
                "tax_policy_reference": bill.tax_policy_reference,
            },
        )
        db.flush()
        return {
            "purchase_order_id": po.id,
            "bill_id": bill.id,
            "bill_number": bill.bill_number,
            "status": bill.status,
            "tax_policy_reference": bill.tax_policy_reference,
        }

    @classmethod
    def evaluate_three_way_match(
        cls,
        db: Session,
        business_id: str,
        purchase_order_id: str,
        vendor_bill_id: str,
    ) -> dict[str, Any]:
        """Perform 3-way match (PO <-> GRN <-> Vendor Bill); never auto-approves mismatches."""
        po = db.get(PurchaseOrder, purchase_order_id)
        if not po or po.business_id != business_id:
            raise CommercialError("Purchase Order not found in this business.")
        bill = db.get(VendorBill, vendor_bill_id)
        if not bill or bill.business_id != business_id:
            raise CommercialError("Vendor Bill not found in this business.")

        exceptions: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []

        if bill.supplier_id != po.supplier_id:
            exceptions.append({"code": "SUPPLIER_MISMATCH", "message": "Vendor Bill supplier does not match PO supplier."})
        if bill.currency != po.currency:
            exceptions.append({"code": "CURRENCY_MISMATCH", "message": f"Currency mismatch: PO {po.currency} vs Bill {bill.currency}."})

        # Missing receipt & over-receipt checks
        total_received = sum((ln.quantity_received for ln in po.lines), Decimal("0.0000"))
        if not po.receipts or total_received <= Decimal(0):
            exceptions.append({"code": "MISSING_RECEIPT", "message": "No Goods Receipt Note (GRN) recorded for this PO."})

        for ln in po.lines:
            if ln.quantity_received > ln.quantity_ordered:
                exceptions.append({
                    "code": "OVER_RECEIPT",
                    "message": f"Over-receipt on '{ln.description}': received {ln.quantity_received} > ordered {ln.quantity_ordered}.",
                })
            elif Decimal(0) < ln.quantity_received < ln.quantity_ordered:
                warnings.append({
                    "code": "PARTIAL_RECEIPT",
                    "message": f"Partial receipt on '{ln.description}': received {ln.quantity_received} of {ln.quantity_ordered}.",
                })

        # Duplicate bill reference check for this PO
        dup_bills = db.execute(
            select(VendorBill).where(
                VendorBill.business_id == business_id,
                VendorBill.supplier_id == po.supplier_id,
                VendorBill.document_reference == po.po_number,
                VendorBill.id != bill.id,
            )
        ).scalars().all()
        if dup_bills:
            exceptions.append({
                "code": "DUPLICATE_BILL_REFERENCE",
                "message": f"Multiple vendor bills reference PO {po.po_number}.",
            })

        # Line-by-line quantity and price match (Bill vs PO & GRN)
        bill_lines_by_desc = {bl.description.strip().lower(): bl for bl in bill.lines}
        for po_ln in po.lines:
            key = po_ln.description.strip().lower()
            bl = bill_lines_by_desc.get(key)
            if not bl:
                exceptions.append({
                    "code": "MISSING_BILL_LINE",
                    "message": f"PO line '{po_ln.description}' is missing from Vendor Bill.",
                })
                continue
            if bl.quantity != po_ln.quantity_received:
                exceptions.append({
                    "code": "QUANTITY_MISMATCH",
                    "message": f"Quantity mismatch on '{po_ln.description}': bill {bl.quantity} vs received {po_ln.quantity_received}.",
                })
            if bl.unit_price != po_ln.unit_price:
                exceptions.append({
                    "code": "PRICE_MISMATCH",
                    "message": f"Price mismatch on '{po_ln.description}': bill {bl.unit_price} vs PO {po_ln.unit_price}.",
                })

        match_status = "EXCEPTION" if exceptions else ("WARNING" if warnings else "MATCHED")
        return {
            "purchase_order_id": po.id,
            "po_number": po.po_number,
            "vendor_bill_id": bill.id,
            "bill_number": bill.bill_number,
            "grn_count": len(po.receipts),
            "match_status": match_status,
            "auto_approved": False,
            "exceptions": exceptions,
            "warnings": warnings,
        }

    @classmethod
    def list_audit_history(cls, db: Session, business_id: str, target_entity: str, target_id: str) -> list[dict[str, Any]]:
        rows = (
            db.execute(
                select(FinancialAuditEvent)
                .where(
                    FinancialAuditEvent.business_id == business_id,
                    FinancialAuditEvent.target_entity == target_entity,
                    FinancialAuditEvent.target_id == target_id,
                )
                .order_by(desc(FinancialAuditEvent.event_timestamp))
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": r.id,
                "actor_id": r.actor_id,
                "actor_role": r.actor_role,
                "event_category": r.event_category,
                "event_timestamp": r.event_timestamp.isoformat(),
                "change_summary": r.change_summary,
            }
            for r in rows
        ]
