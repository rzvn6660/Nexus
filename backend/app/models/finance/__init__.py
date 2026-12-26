"""NEXUS Finance Brain ORM models package (Phase 4A & Phase 4B)."""

from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.accruals import (
    AccrualPrepaymentSchedule,
    AccrualScheduleLine,
)
from app.models.finance.advances_prepayments import (
    AdvancePrepaymentStatus,
    CreditNoteAllocation,
    CustomerAdvance,
    CustomerAdvanceAllocation,
    VendorPrepayment,
    VendorPrepaymentAllocation,
)
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.bank_reconciliation import (
    BankReconciliationAudit,
    BankReconciliationSession,
    BankReconciliationSessionStatus,
    BankReconciliationStatus,
    BankStatementImport,
    BankStatementMatch,
    BankStatementTransaction,
    FinanceBankAccount,
)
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
from app.models.finance.fixed_asset import (
    AssetCategory,
    AssetStatus,
    DepreciationMethod,
    DepreciationSchedule,
    FixedAsset,
)
from app.models.finance.governance import (
    FinanceDataLineage,
    FinanceForecastAccuracyEvaluation,
    FinanceForecastActualVariance,
    FinanceForecastRevision,
    FinanceQualityGateEvaluation,
)
from app.models.finance.intelligence import (
    CFODecisionRecommendation,
    FinancialAnomalyAlert,
    FinancialBudget,
    FinancialBudgetLine,
    FinancialForecast,
    FinancialForecastItem,
    FinancialHealthSnapshot,
    FinancialScenario,
    FinancialScenarioAssumption,
    ValuationModel,
)
from app.models.finance.inventory_movement import (
    InventoryMovement,
    MovementReasonCode,
    MovementStatus,
    MovementType,
)
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
)
from app.models.finance.loans_and_equity import (
    EquityStakeholder,
    EquityStakeholderType,
    EquityTransaction,
    EquityTransactionType,
    FinancingTxStatus,
    LoanAmortizationMethod,
    LoanFacility,
    LoanFacilityStatus,
    LoanRepaymentFrequency,
    LoanScheduleLine,
    LoanScheduleStatus,
    LoanTransaction,
    LoanTransactionType,
    LoanType,
)
from app.models.finance.opening_balances import (
    OpeningBalanceBatch,
    OpeningBalanceLine,
    OpeningBalanceStatus,
)
from app.models.finance.payables import (
    BillPayment,
    BillStatus,
    Supplier,
    SupplierCreditNote,
    VendorBill,
    VendorBillLine,
)
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import (
    CreditNote,
    CreditNoteLine,
    CreditNoteStatus,
    Invoice,
    InvoiceLine,
    InvoicePayment,
    InvoiceStatus,
    PaymentMethod,
    PaymentTerms,
)
from app.models.finance.tax_and_fx import (
    FxExchangeRate,
    FxRevaluationRun,
    TaxPolicy,
    TaxPolicySigningKey,
)

__all__ = [
    # Phase 4A Core Ledger
    "Account",
    "AccountSubtype",
    "AccountType",
    "AccountingPeriod",
    "AccrualPrepaymentSchedule",
    "AccrualScheduleLine",
    "AdvancePrepaymentStatus",
    "AssetCategory",
    "AssetStatus",
    "BankReconciliationAudit",
    "BankReconciliationSession",
    "BankReconciliationSessionStatus",
    "BankReconciliationStatus",
    "BankStatementImport",
    "BankStatementMatch",
    "BankStatementTransaction",
    "BillPayment",
    "BillStatus",
    "CFODecisionRecommendation",
    "CreditNote",
    "CreditNoteAllocation",
    "CreditNoteLine",
    "CreditNoteStatus",
    "CustomerAdvance",
    "CustomerAdvanceAllocation",
    "DepreciationMethod",
    "DepreciationSchedule",
    "EquityStakeholder",
    "EquityStakeholderType",
    "EquityTransaction",
    "EquityTransactionType",
    "FinanceBankAccount",
    "FinancingTxStatus",
    # Phase 4D Governance, Quality & Traceability
    "FinanceDataLineage",
    "FinanceForecastAccuracyEvaluation",
    "FinanceForecastActualVariance",
    "FinanceForecastRevision",
    "FinanceQualityGateEvaluation",
    "FinancialAnomalyAlert",
    "FinancialAuditEvent",
    # Phase 4C Financial Intelligence & CFO Engine
    "FinancialBudget",
    "FinancialBudgetLine",
    "FinancialForecast",
    "FinancialForecastItem",
    "FinancialHealthSnapshot",
    "FinancialScenario",
    "FinancialScenarioAssumption",
    # Phase 4B Fixed Assets
    "FixedAsset",
    "FxExchangeRate",
    "FxRevaluationRun",
    # Phase 4B Inventory
    "InventoryMovement",
    # Phase 4B Receivables
    "Invoice",
    "InvoiceLine",
    "InvoicePayment",
    "InvoiceStatus",
    "JournalEntry",
    "JournalEntryStatus",
    "JournalLine",
    "JournalSourceType",
    "LoanAmortizationMethod",
    "LoanFacility",
    "LoanFacilityStatus",
    "LoanRepaymentFrequency",
    "LoanScheduleLine",
    "LoanScheduleStatus",
    "LoanTransaction",
    "LoanTransactionType",
    "LoanType",
    "MovementReasonCode",
    "MovementStatus",
    "MovementType",
    "NormalBalance",
    # R5 Essential Accounting
    "OpeningBalanceBatch",
    "OpeningBalanceLine",
    "OpeningBalanceStatus",
    "PaymentMethod",
    "PaymentTerms",
    # Phase 4B Payables
    "Supplier",
    "SupplierCreditNote",
    "TaxPolicy",
    "TaxPolicySigningKey",
    "ValuationModel",
    "VendorBill",
    "VendorBillLine",
    "VendorPrepayment",
    "VendorPrepaymentAllocation",
]
