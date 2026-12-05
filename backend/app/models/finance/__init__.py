"""NEXUS Finance Brain ORM models package (Phase 4A & Phase 4B)."""

from app.models.finance.account import Account, AccountSubtype, AccountType, NormalBalance
from app.models.finance.audit import FinancialAuditEvent
from app.models.finance.journal import (
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    JournalSourceType,
)
from app.models.finance.period import AccountingPeriod
from app.models.finance.receivables import (
    Invoice,
    InvoiceLine,
    InvoicePayment,
    InvoiceStatus,
    PaymentTerms,
    PaymentMethod,
    CreditNote,
    CreditNoteLine,
    CreditNoteStatus,
)
from app.models.finance.payables import (
    Supplier,
    VendorBill,
    VendorBillLine,
    BillPayment,
    BillStatus,
    SupplierCreditNote,
)
from app.models.finance.inventory_movement import (
    InventoryMovement,
    MovementType,
    MovementReasonCode,
    MovementStatus,
)
from app.models.finance.fixed_asset import (
    FixedAsset,
    AssetCategory,
    AssetStatus,
    DepreciationMethod,
    DepreciationSchedule,
)
from app.models.finance.intelligence import (
    FinancialBudget,
    FinancialBudgetLine,
    FinancialForecast,
    FinancialForecastItem,
    FinancialScenario,
    FinancialScenarioAssumption,
    FinancialHealthSnapshot,
    FinancialAnomalyAlert,
    ValuationModel,
    CFODecisionRecommendation,
)
from app.models.finance.governance import (
    FinanceDataLineage,
    FinanceForecastActualVariance,
    FinanceForecastRevision,
    FinanceForecastAccuracyEvaluation,
    FinanceQualityGateEvaluation,
)
from app.models.finance.opening_balances import (
    OpeningBalanceBatch,
    OpeningBalanceLine,
    OpeningBalanceStatus,
)
from app.models.finance.bank_reconciliation import (
    FinanceBankAccount,
    BankStatementImport,
    BankStatementTransaction,
    BankReconciliationAudit,
    BankReconciliationStatus,
)
from app.models.finance.tax_and_fx import (
    TaxPolicy,
    FxExchangeRate,
    FxRevaluationRun,
)

__all__ = [
    # Phase 4A Core Ledger
    "Account",
    "AccountSubtype",
    "AccountType",
    "AccountingPeriod",
    "FinancialAuditEvent",
    "JournalEntry",
    "JournalEntryStatus",
    "JournalLine",
    "JournalSourceType",
    "NormalBalance",
    
    # Phase 4B Receivables
    "Invoice",
    "InvoiceLine",
    "InvoicePayment",
    "InvoiceStatus",
    "PaymentTerms",
    "PaymentMethod",
    "CreditNote",
    "CreditNoteLine",
    "CreditNoteStatus",
    
    # Phase 4B Payables
    "Supplier",
    "VendorBill",
    "VendorBillLine",
    "BillPayment",
    "BillStatus",
    "SupplierCreditNote",
    
    # Phase 4B Inventory
    "InventoryMovement",
    "MovementType",
    "MovementReasonCode",
    "MovementStatus",
    
    # Phase 4B Fixed Assets
    "FixedAsset",
    "AssetCategory",
    "AssetStatus",
    "DepreciationMethod",
    "DepreciationSchedule",

    # Phase 4C Financial Intelligence & CFO Engine
    "FinancialBudget",
    "FinancialBudgetLine",
    "FinancialForecast",
    "FinancialForecastItem",
    "FinancialScenario",
    "FinancialScenarioAssumption",
    "FinancialHealthSnapshot",
    "FinancialAnomalyAlert",
    "ValuationModel",
    "CFODecisionRecommendation",

    # Phase 4D Governance, Quality & Traceability
    "FinanceDataLineage",
    "FinanceForecastActualVariance",
    "FinanceForecastRevision",
    "FinanceForecastAccuracyEvaluation",
    "FinanceQualityGateEvaluation",
    # R5 Essential Accounting
    "OpeningBalanceBatch",
    "OpeningBalanceLine",
    "OpeningBalanceStatus",
    "FinanceBankAccount",
    "BankStatementImport",
    "BankStatementTransaction",
    "BankReconciliationAudit",
    "BankReconciliationStatus",
    "TaxPolicy",
    "FxExchangeRate",
    "FxRevaluationRun",
]
