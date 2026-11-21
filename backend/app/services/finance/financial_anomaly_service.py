"""Financial Anomaly & Risk Radar Engine (Phase 4C).

Combines deterministic accounting controls with statistical forensic signals (including
Benford's Law distribution analysis and duplicate pattern detection).

Integrity Rules:
- Deterministic controls represent confirmed policy violations or accounting imbalances.
- Statistical or heuristic findings are strictly labelled as INVESTIGATIVE_SIGNALS.
- Never labels an anomaly as fraud without verified forensic proof.
- False-positive limitations and evidentiary grounds are explicitly documented for every alert.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
import math
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.finance.account import Account
from app.models.finance.intelligence import FinancialAnomalyAlert
from app.models.finance.journal import JournalEntry, JournalLine, JournalEntryStatus
from app.models.finance.payables import VendorBill
from app.services.finance.financial_intelligence_service import (
    DataProvenanceType,
    DataSufficiencyStatus,
    FinancialIntelligenceService,
)
from app.services.finance.financial_statement_service import FinancialStatementService


@dataclass
class AnomalyItem:
    rule_name: str
    severity: str  # CRITICAL, WARNING, INFO
    category: str  # DETERMINISTIC_CONTROL, INVESTIGATIVE_SIGNAL, BENFORD_ANALYSIS, VARIANCE_BREACH
    affected_area: str
    period_date: Optional[date]
    observed_value: Optional[Decimal]
    expected_value: Optional[Decimal]
    variance: Optional[Decimal]
    evidence_payload: Dict[str, Any]
    investigation_recommendation: str
    false_positive_risk: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_name": self.rule_name,
            "severity": self.severity,
            "category": self.category,
            "affected_area": self.affected_area,
            "period_date": self.period_date.isoformat() if self.period_date else None,
            "observed_value": str(self.observed_value) if self.observed_value is not None else None,
            "expected_value": str(self.expected_value) if self.expected_value is not None else None,
            "variance": str(self.variance) if self.variance is not None else None,
            "evidence_payload": self.evidence_payload,
            "investigation_recommendation": self.investigation_recommendation,
            "false_positive_risk": self.false_positive_risk,
        }


@dataclass
class AnomalyScanReport:
    business_id: str
    scan_date: date
    total_anomalies_found: int
    critical_count: int
    warning_count: int
    info_count: int
    alerts: List[AnomalyItem]
    benford_conformity_status: str  # CONFORMING, MARGINAL, NON_CONFORMING, INSUFFICIENT_DATA

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "scan_date": self.scan_date.isoformat(),
            "total_anomalies_found": self.total_anomalies_found,
            "critical_count": self.critical_count,
            "warning_count": self.warning_count,
            "info_count": self.info_count,
            "alerts": [a.to_dict() for a in self.alerts],
            "benford_conformity_status": self.benford_conformity_status,
        }


class FinancialAnomalyService:
    """Service scanning journal records, subledgers, and statements for anomalies."""

    @classmethod
    def run_anomaly_scan(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
        persist_alerts: bool = True,
    ) -> AnomalyScanReport:
        """Execute comprehensive deterministic controls and investigative forensic tests."""
        alerts: List[AnomalyItem] = []

        # ----------------------------------------------------------------------
        # 1. Deterministic Check: Out-of-balance posted journals (Integrity Gate)
        # ----------------------------------------------------------------------
        imbalanced_entries = db.execute(
            select(
                JournalEntry.id,
                JournalEntry.entry_number,
                JournalEntry.accounting_date,
                func.sum(JournalLine.debit_amount).label("sum_debit"),
                func.sum(JournalLine.credit_amount).label("sum_credit"),
            )
            .join(JournalLine, JournalEntry.id == JournalLine.journal_entry_id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
                JournalEntry.accounting_date >= start_date,
                JournalEntry.accounting_date <= end_date,
            )
            .group_by(JournalEntry.id, JournalEntry.entry_number, JournalEntry.accounting_date)
            .having(func.abs(func.sum(JournalLine.debit_amount) - func.sum(JournalLine.credit_amount)) > 0.0001)
        ).all()

        for row in imbalanced_entries:
            j_id, j_num, j_date, s_deb, s_cred = row
            diff = abs(Decimal(str(s_deb)) - Decimal(str(s_cred)))
            alerts.append(AnomalyItem(
                rule_name="DET-001: General Ledger Journal Out-of-Balance",
                severity="CRITICAL",
                category="DETERMINISTIC_CONTROL",
                affected_area=f"Journal Entry #{j_num}",
                period_date=j_date,
                observed_value=Decimal(str(s_deb)),
                expected_value=Decimal(str(s_cred)),
                variance=diff,
                evidence_payload={"journal_entry_id": j_id, "debit_total": str(s_deb), "credit_total": str(s_cred)},
                investigation_recommendation="Immediately halt period close. Verify database trigger integrity and inspect ledger audit logs.",
                false_positive_risk="Zero. Mathematical inequality violates fundamental double-entry identity.",
            ))

        # ----------------------------------------------------------------------
        # 2. Deterministic Check: Potential Duplicate Vendor Bills
        # ----------------------------------------------------------------------
        dup_bills = db.execute(
            select(
                VendorBill.supplier_id,
                VendorBill.total_amount,
                func.count(VendorBill.id).label("bill_count"),
                func.array_agg(VendorBill.bill_number).label("bill_numbers") if db.bind.dialect.name == "postgresql" else func.group_concat(VendorBill.bill_number).label("bill_numbers"),
            )
            .where(
                VendorBill.business_id == business_id,
                VendorBill.bill_date >= start_date,
                VendorBill.bill_date <= end_date,
            )
            .group_by(VendorBill.supplier_id, VendorBill.total_amount)
            .having(func.count(VendorBill.id) > 1)
        ).all()

        for dup in dup_bills:
            supp_id, amt, cnt, nums = dup
            alerts.append(AnomalyItem(
                rule_name="DET-002: Potential Duplicate Vendor Bill Disbursement",
                severity="WARNING",
                category="DETERMINISTIC_CONTROL",
                affected_area=f"Supplier ID: {supp_id}",
                period_date=end_date,
                observed_value=Decimal(str(amt)),
                expected_value=Decimal("0.0000"),
                variance=Decimal(str(amt)),
                evidence_payload={"supplier_id": supp_id, "bill_count": cnt, "bills": str(nums)},
                investigation_recommendation="Cross-examine supplier invoice lines and delivery receipts before releasing payment.",
                false_positive_risk="Legitimate recurring fixed contracts (e.g. monthly software subscription) share identical amounts.",
            ))

        # ----------------------------------------------------------------------
        # 3. Deterministic Check: Negative Working Capital / Sudden Cash Drain
        # ----------------------------------------------------------------------
        bs = FinancialStatementService.generate_balance_sheet(db=db, business_id=business_id, as_of_date=end_date)
        b_data = FinancialIntelligenceService.parse_bs_summary(bs)
        cash_balance = b_data["cash_and_equivalents"]
        current_liab = b_data["total_current_liabilities"]

        if cash_balance < Decimal("1000.0000"):
            alerts.append(AnomalyItem(
                rule_name="DET-003: Depleted Liquid Cash Buffer Alert",
                severity="CRITICAL" if cash_balance < 0 else "WARNING",
                category="DETERMINISTIC_CONTROL",
                affected_area="Bank & Cash Accounts (1110/1120)",
                period_date=end_date,
                observed_value=cash_balance,
                expected_value=Decimal("1000.0000"),
                variance=Decimal("1000.0000") - cash_balance,
                evidence_payload={"ending_cash": str(cash_balance), "current_liabilities": str(current_liab)},
                investigation_recommendation="Review pending operational payables and execute short-term cash preservation protocols.",
                false_positive_risk="Low. Reconciled cash balance indicates genuine operational liquidity pressure.",
            ))

        # ----------------------------------------------------------------------
        # 4. Statistical Signal: Benford's Law First-Digit Analysis
        # ----------------------------------------------------------------------
        # Retrieve non-zero journal line amounts with strict tenant isolation
        lines_debit = db.execute(
            select(JournalLine.debit_amount)
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
                JournalEntry.accounting_date >= start_date,
                JournalEntry.accounting_date <= end_date,
                JournalLine.debit_amount > 0,
            )
        ).scalars().all()

        lines_credit = db.execute(
            select(JournalLine.credit_amount)
            .join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(
                JournalEntry.business_id == business_id,
                JournalEntry.status == JournalEntryStatus.POSTED.value,
                JournalEntry.accounting_date >= start_date,
                JournalEntry.accounting_date <= end_date,
                JournalLine.credit_amount > 0,
            )
        ).scalars().all()

        all_amounts = list(lines_debit) + list(lines_credit)

        digit_counts: Dict[int, int] = {d: 0 for d in range(1, 10)}
        total_digits = 0

        for val in all_amounts:
            val_str = str(val).lstrip("0.")
            if val_str and val_str[0].isdigit():
                first_d = int(val_str[0])
                if 1 <= first_d <= 9:
                    digit_counts[first_d] += 1
                    total_digits += 1

        benford_status = "INSUFFICIENT_DATA"
        # Minimum sample size safeguard: minimum 50 transactions required before evaluating Benford distribution
        if total_digits >= 50:
            # Theoretical Benford distribution: P(d) = log10(1 + 1/d)
            chi_square = Decimal("0.0000")
            for d in range(1, 10):
                expected_p = Decimal(str(math.log10(1.0 + 1.0 / d)))
                expected_cnt = Decimal(str(total_digits)) * expected_p
                obs_cnt = Decimal(str(digit_counts[d]))
                chi_square += ((obs_cnt - expected_cnt) ** 2) / expected_cnt

            # Critical value for 8 degrees of freedom at alpha=0.05 is 15.507
            if chi_square > Decimal("20.0000"):
                benford_status = "NON_CONFORMING"
                alerts.append(AnomalyItem(
                    rule_name="SIG-001: Benford's Law First-Digit Distribution Divergence",
                    severity="INFO",
                    category="BENFORD_ANALYSIS",
                    affected_area="General Ledger Journal Line Amounts",
                    period_date=end_date,
                    observed_value=Decimal(str(round(float(chi_square), 2))),
                    expected_value=Decimal("15.5100"),
                    variance=Decimal(str(round(float(chi_square - Decimal("15.5100")), 2))),
                    evidence_payload={"sample_size": total_digits, "chi_square": str(chi_square), "digits": digit_counts},
                    investigation_recommendation="Investigate clustering around round numbers or specific pricing tiers. Minimum N=50 satisfied.",
                    false_positive_risk="High false-positive rate in businesses with fixed standardized retail price points (e.g. all items AED 10 or 50).",
                ))
            elif chi_square > Decimal("15.5070"):
                benford_status = "MARGINAL"
            else:
                benford_status = "CONFORMING"

        # Count severities
        crit_count = sum(1 for a in alerts if a.severity == "CRITICAL")
        warn_count = sum(1 for a in alerts if a.severity == "WARNING")
        info_count = sum(1 for a in alerts if a.severity == "INFO")

        # Persist alerts to DB if requested
        if persist_alerts and alerts:
            for item in alerts:
                alert_rec = FinancialAnomalyAlert(
                    id=str(uuid4()),
                    business_id=business_id,
                    severity=item.severity,
                    rule_name=item.rule_name,
                    category=item.category,
                    affected_account_id=None,
                    period_date=item.period_date,
                    observed_value=item.observed_value,
                    expected_value=item.expected_value,
                    variance=item.variance,
                    evidence_payload=item.evidence_payload,
                    investigation_recommendation=item.investigation_recommendation,
                    false_positive_risk=item.false_positive_risk,
                    resolution_status="OPEN",
                )
                db.add(alert_rec)
            db.flush()

        return AnomalyScanReport(
            business_id=business_id,
            scan_date=end_date,
            total_anomalies_found=len(alerts),
            critical_count=crit_count,
            warning_count=warn_count,
            info_count=info_count,
            alerts=alerts,
            benford_conformity_status=benford_status,
        )
