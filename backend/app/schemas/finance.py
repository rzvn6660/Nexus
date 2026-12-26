"""Pydantic request and response schemas for NEXUS Finance Brain (Phase 4B)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# ==============================================================================
# ACCOUNTS RECEIVABLE SCHEMAS
# ==============================================================================

class InvoiceLineCreate(BaseModel):
    product_id: Optional[int] = None
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(default=Decimal("1.0000"), gt=0)
    unit_price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("0.0500"), ge=0)
    account_id: Optional[str] = None


class InvoiceCreate(BaseModel):
    customer_id: int
    invoice_date: date
    due_date: date
    lines: List[InvoiceLineCreate] = Field(..., min_length=1)
    payment_terms: str = "NET_30"
    currency: str = "AED"
    discount_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    notes: Optional[str] = None
    invoice_number: Optional[str] = None


class InvoiceUpdate(BaseModel):
    customer_id: Optional[int] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    payment_terms: Optional[str] = None
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    discount_amount: Optional[Decimal] = Field(default=None, ge=0)
    notes: Optional[str] = None
    lines: Optional[List[InvoiceLineCreate]] = Field(default=None, min_length=1)


class InvoiceCancelReverseRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class InvoiceResponse(BaseModel):
    id: str
    business_id: str
    customer_id: int
    invoice_number: str
    invoice_date: date
    due_date: date
    payment_terms: str
    status: str
    currency: str
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    amount_paid: Decimal
    balance_due: Decimal
    journal_entry_id: Optional[str] = None


class PaymentCreate(BaseModel):
    amount: Decimal = Field(..., gt=0)
    payment_date: date
    payment_method: str = "BANK_TRANSFER"
    reference: Optional[str] = None
    payment_number: Optional[str] = None


class PaymentResponse(BaseModel):
    id: str
    invoice_id: str
    payment_number: str
    payment_date: date
    amount: Decimal
    payment_method: str
    reference: Optional[str] = None
    status: str
    journal_entry_id: Optional[str] = None


class CreditNoteLineCreate(BaseModel):
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(default=Decimal("1.0000"), gt=0)
    unit_price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("0.0500"), ge=0)
    account_id: Optional[str] = None


class CreditNoteCreate(BaseModel):
    customer_id: int
    credit_note_date: date
    reason: str
    lines: List[CreditNoteLineCreate] = Field(..., min_length=1)
    invoice_id: Optional[str] = None
    currency: str = "AED"
    credit_note_number: Optional[str] = None


class CreditNoteResponse(BaseModel):
    id: str
    customer_id: int
    credit_note_number: str
    credit_note_date: date
    reason: str
    status: str
    total_amount: Decimal
    allocated_amount: Decimal
    journal_entry_id: Optional[str] = None


# ==============================================================================
# ACCOUNTS PAYABLE SCHEMAS
# ==============================================================================

class SupplierCreate(BaseModel):
    supplier_name: str = Field(..., min_length=1, max_length=255)
    supplier_code: Optional[str] = None
    tax_id: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    payment_terms: str = "NET_30"


class SupplierResponse(BaseModel):
    id: str
    business_id: str
    supplier_code: str
    supplier_name: str
    tax_id: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    payment_terms: str
    is_active: bool


class VendorBillLineCreate(BaseModel):
    description: str = Field(..., min_length=1, max_length=255)
    quantity: Decimal = Field(default=Decimal("1.0000"), gt=0)
    unit_price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("0.0500"), ge=0)
    account_id: Optional[str] = None


class VendorBillCreate(BaseModel):
    supplier_id: str
    bill_number: str = Field(..., min_length=1, max_length=64)
    bill_date: date
    due_date: date
    lines: List[VendorBillLineCreate] = Field(..., min_length=1)
    payment_terms: str = "NET_30"
    currency: str = "AED"
    expense_category: str = "General Supplies and Administration"
    tax_jurisdiction: str = "AE"
    tax_policy_reference: Optional[str] = None
    is_tax_recoverable: bool = True
    document_reference: Optional[str] = None


class VendorBillUpdate(BaseModel):
    due_date: Optional[date] = None
    tax_jurisdiction: Optional[str] = None
    tax_policy_reference: Optional[str] = None
    is_tax_recoverable: Optional[bool] = None
    document_reference: Optional[str] = None


class VendorBillResponse(BaseModel):
    id: str
    business_id: str
    supplier_id: str
    bill_number: str
    bill_date: date
    due_date: date
    status: str
    currency: str
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    amount_paid: Decimal
    balance_due: Decimal
    tax_policy_reference: Optional[str] = None
    journal_entry_id: Optional[str] = None


class BillPaymentCreate(BaseModel):
    amount: Decimal = Field(..., gt=0)
    payment_date: date
    payment_method: str = "BANK_TRANSFER"
    reference: Optional[str] = None
    payment_number: Optional[str] = None


class BillPaymentResponse(BaseModel):
    id: str
    bill_id: str
    payment_number: str
    payment_date: date
    amount: Decimal
    payment_method: str
    status: str
    journal_entry_id: Optional[str] = None


class SupplierCreditNoteCreate(BaseModel):
    supplier_id: str
    credit_note_number: str
    credit_note_date: date
    reason: str
    total_amount: Decimal = Field(..., gt=0)
    subtotal: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    bill_id: Optional[str] = None


class SupplierCreditNoteResponse(BaseModel):
    id: str
    supplier_id: str
    credit_note_number: str
    credit_note_date: date
    reason: str
    total_amount: Decimal
    allocated_amount: Decimal
    status: str
    journal_entry_id: Optional[str] = None


# ==============================================================================
# PURCHASES AND EXPENSES SCHEMAS
# ==============================================================================

class ExpenseRecordRequest(BaseModel):
    expense_date: date
    category: str
    description: str
    amount: Decimal = Field(..., gt=0)
    tax_amount: Decimal = Field(default=Decimal("0.0000"), ge=0)
    tax_jurisdiction: str = "AE"
    tax_policy_reference: Optional[str] = "UAE-VAT-STD-5PCT"
    is_tax_recoverable: bool = True
    payment_method: str = "BANK_TRANSFER"
    document_reference: Optional[str] = None


class ExpenseRecordResponse(BaseModel):
    expense_id: int
    journal_entry_id: str
    entry_number: str
    amount: str
    tax_amount: str
    status: str


# ==============================================================================
# INVENTORY ACCOUNTING SCHEMAS
# ==============================================================================

class StockReceiptRequest(BaseModel):
    product_id: int
    quantity: Decimal = Field(..., gt=0)
    unit_cost: Optional[Decimal] = Field(default=None, ge=0)
    reference: Optional[str] = None
    movement_date: Optional[date] = None
    payment_method: str = "CREDIT"


class StockAdjustmentRequest(BaseModel):
    product_id: int
    counted_quantity: Decimal = Field(..., ge=0)
    reason_code: str
    movement_date: Optional[date] = None
    reference: Optional[str] = None


class InventoryMovementResponse(BaseModel):
    id: str
    business_id: str
    product_id: int
    movement_date: date
    movement_type: str
    quantity: Decimal
    unit_cost: Optional[Decimal] = None
    total_cost: Optional[Decimal] = None
    valuation_status: str
    reason_code: Optional[str] = None
    stock_before: Decimal
    stock_after: Decimal
    status: str
    journal_entry_id: Optional[str] = None


# ==============================================================================
# FIXED ASSET SCHEMAS
# ==============================================================================

class FixedAssetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    acquisition_date: date
    acquisition_cost: Decimal = Field(..., gt=0)
    useful_life_months: int = Field(..., gt=0)
    category: str = "STORE_FIXTURES"
    salvage_value: Decimal = Field(default=Decimal("0.0000"), ge=0)
    asset_tag: Optional[str] = None
    notes: Optional[str] = None


class FixedAssetResponse(BaseModel):
    id: str
    business_id: str
    asset_tag: str
    name: str
    category: str
    acquisition_date: date
    acquisition_cost: Decimal
    salvage_value: Decimal
    useful_life_months: int
    accumulated_depreciation: Decimal
    net_book_value: Decimal
    status: str
    acquisition_journal_entry_id: Optional[str] = None


class CapitalizeAssetRequest(BaseModel):
    payment_source_account: str = "1020"


class AssetDisposalRequest(BaseModel):
    disposal_date: date
    proceeds: Decimal = Field(default=Decimal("0.0000"), ge=0)


# ==============================================================================
# PERIOD CLOSING SCHEMAS
# ==============================================================================

class PeriodCloseRequest(BaseModel):
    force: bool = False


class PeriodReopenRequest(BaseModel):
    justification: str = Field(..., min_length=10)


# ==============================================================================
# MASTER DATA SCHEMAS (CUSTOMERS, PRODUCTS, SUPPLIERS)
# ==============================================================================

class CustomerCreate(BaseModel):
    customer_code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=255)
    email: str = Field(..., min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    city: str = Field(default="", max_length=128)
    customer_segment: str = Field(default="Corporate", min_length=1, max_length=64)
    acquisition_date: date | None = None


class CustomerUpdate(BaseModel):
    customer_code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    city: str | None = Field(default=None, max_length=128)
    customer_segment: str | None = Field(default=None, min_length=1, max_length=64)
    acquisition_date: date | None = None


class CustomerResponse(BaseModel):
    id: int
    business_id: str
    customer_code: str
    name: str
    email: str
    phone: str | None = None
    city: str
    customer_segment: str
    acquisition_date: date


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=255)
    category: str = Field(..., min_length=1, max_length=128)
    subcategory: str = Field(default="General", min_length=1, max_length=128)
    selling_price: Decimal = Field(..., ge=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    active: bool = True


class ProductUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=128)
    subcategory: str | None = Field(default=None, min_length=1, max_length=128)
    selling_price: Decimal | None = Field(default=None, ge=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    active: bool | None = None


class ProductResponse(BaseModel):
    id: int
    business_id: str
    sku: str
    name: str
    category: str
    subcategory: str
    unit_cost: Decimal | None = None
    selling_price: Decimal
    active: bool


class SupplierUpdate(BaseModel):
    supplier_code: str | None = Field(default=None, min_length=1, max_length=32)
    supplier_name: str | None = Field(default=None, min_length=1, max_length=255)
    tax_id: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    payment_terms: str | None = Field(default=None, min_length=1, max_length=32)
    is_active: bool | None = None


# ==============================================================================
# MULTI-INVOICE / MULTI-BILL ALLOCATION SCHEMAS (WP-4D)
# ==============================================================================

class InvoiceAllocationItem(BaseModel):
    invoice_id: str = Field(..., min_length=1)
    amount: Decimal = Field(..., gt=0)


class MultiInvoicePaymentAllocateRequest(BaseModel):
    total_amount: Decimal = Field(..., gt=0)
    payment_date: date
    payment_method: str = "BANK_TRANSFER"
    reference: str | None = Field(default=None, max_length=128)
    allocations: list[InvoiceAllocationItem] = Field(..., min_length=1)


class BillAllocationItem(BaseModel):
    bill_id: str = Field(..., min_length=1)
    amount: Decimal = Field(..., gt=0)


class MultiBillPaymentAllocateRequest(BaseModel):
    total_amount: Decimal = Field(..., gt=0)
    payment_date: date
    payment_method: str = "BANK_TRANSFER"
    reference: str | None = Field(default=None, max_length=128)
    allocations: list[BillAllocationItem] = Field(..., min_length=1)


# ==============================================================================
# WP-16: CREDIT NOTES, CUSTOMER ADVANCES, VENDOR PREPAYMENTS & BANK RECON
# ==============================================================================


class CreditNoteUpdate(BaseModel):
    customer_id: int | None = None
    credit_note_date: date | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=500)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    invoice_id: str | None = None
    lines: List[CreditNoteLineCreate] | None = Field(default=None, min_length=1)


class CreditNoteActionReasonRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class CreditNoteApplyRequest(BaseModel):
    allocation_date: date
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[InvoiceAllocationItem] = Field(..., min_length=1)


class CustomerAdvanceCreate(BaseModel):
    customer_id: int
    receipt_date: date
    amount: Decimal = Field(..., gt=0)
    payment_method: str = Field(default="BANK_TRANSFER", min_length=1, max_length=32)
    bank_account_id: str | None = Field(
        default=None,
        description="Active FinanceBankAccount.id (resolved to its linked GL account) or a legacy ASSET GL Account.id in the same business.",
    )
    currency: str = Field(default="AED", min_length=3, max_length=3)
    reference: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=500)
    advance_number: str | None = Field(default=None, max_length=64)


class CustomerAdvanceApplyRequest(BaseModel):
    allocation_date: date
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[InvoiceAllocationItem] = Field(..., min_length=1)


class AdvanceRefundRequest(BaseModel):
    refund_amount: Decimal = Field(..., gt=0)
    refund_date: date
    reason: str = Field(..., min_length=1, max_length=500)


class VendorPrepaymentCreate(BaseModel):
    supplier_id: str = Field(..., min_length=1)
    payment_date: date
    amount: Decimal = Field(..., gt=0)
    payment_method: str = Field(default="BANK_TRANSFER", min_length=1, max_length=32)
    bank_account_id: str | None = Field(
        default=None,
        description="Active FinanceBankAccount.id (resolved to its linked GL account) or a legacy ASSET GL Account.id in the same business.",
    )
    currency: str = Field(default="AED", min_length=3, max_length=3)
    reference: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=500)
    prepayment_number: str | None = Field(default=None, max_length=64)


class VendorPrepaymentApplyRequest(BaseModel):
    allocation_date: date
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[BillAllocationItem] = Field(..., min_length=1)


class BankMultiMatchRequest(BaseModel):
    journal_line_ids: list[str] = Field(..., min_length=1)


class BankExcludeRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class BankReconciliationSessionCreate(BaseModel):
    statement_start_date: date
    statement_end_date: date
    opening_balance: Decimal
    closing_balance: Decimal
    notes: str | None = Field(default=None, max_length=500)
