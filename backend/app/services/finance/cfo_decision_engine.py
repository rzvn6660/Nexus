"""CFO Decision Engine & Strategic Governance Service (Phase 4D).

Generates evidence-backed, structured CFO decision recommendations with explicit costs,
benefits, downside risks, scenario alternatives, and strict human-in-the-loop governance.

Non-Autonomous Financial Boundary:
The CFO Decision Engine NEVER executes financial transactions, modifies GL balances,
transfers funds, or initiates disbursements autonomously. Every consequential recommendation
requires explicit human owner-operator review and approval.

Enforces strict lifecycle state transitions:
  PENDING_APPROVAL -> APPROVED -> IMPLEMENTED
  PENDING_APPROVAL -> REJECTED
All other transitions, duplicate implementations, repeated approvals, and unapproved
executions are rejected with explicit domain errors.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance.intelligence import CFODecisionRecommendation
from app.services.finance.cfo_radar_service import CFORadarService
from app.services.finance.working_capital_service import WorkingCapitalService


class CFODecisionError(Exception):
    """Domain error during CFO decision lifecycle management."""
    pass


class CFODecisionEngine:
    """Service generating, governing, and tracking institutional CFO strategic decisions."""

    RECOMMENDATION_VALIDITY_DAYS = 30  # Recommendations older than 30 days are flagged stale

    @classmethod
    def _compute_data_hash(cls, business_id: str, title: str, source_metrics: Dict[str, Any]) -> str:
        """Compute deterministic SHA-256 fingerprint of the diagnostic evidence."""
        serialized = json.dumps(
            {"business_id": business_id, "title": title, "metrics": source_metrics},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @classmethod
    def generate_proactive_recommendations(
        cls,
        db: Session,
        business_id: str,
        radar_report: Any,
        working_capital_report: Any,
        persist_in_db: bool = True,
    ) -> List[CFODecisionRecommendation]:
        """Synthesize multi-source diagnostic signals into structured executive decision briefs."""
        created_decisions: List[CFODecisionRecommendation] = []

        # ----------------------------------------------------------------------
        # 1. Overdue Receivables Recovery Decision
        # ----------------------------------------------------------------------
        if working_capital_report.ar_past_due_balance > Decimal("0.0000") or working_capital_report.dso_days > Decimal("45.0000"):
            basis_ar = working_capital_report.ar_past_due_balance if working_capital_report.ar_past_due_balance > Decimal("0.0000") else working_capital_report.ar_total_balance
            if basis_ar == Decimal("0.0000"):
                basis_ar = working_capital_report.total_current_assets * Decimal("0.4000")
            title = "Institute Early Settlement Discount to Liquidate Outstanding AR"
            problem = (
                f"Days Sales Outstanding stands at {working_capital_report.dso_days} days, "
                f"suppressing liquid cash buffers and extending the cash conversion cycle."
            )
            evidence = {
                "total_ar": str(working_capital_report.ar_total_balance),
                "past_due_ar": str(working_capital_report.ar_past_due_balance),
                "dso_days": str(working_capital_report.dso_days),
            }
            benefit_val = basis_ar * Decimal("0.7000")
            cost_val = basis_ar * Decimal("0.0200")
            data_hash = cls._compute_data_hash(business_id, title, evidence)

            dec1 = CFODecisionRecommendation(
                id=str(uuid4()),
                business_id=business_id,
                title=title,
                business_problem=problem,
                financial_objective="Accelerate cash collections to contract cash conversion cycle and bolster liquid operating buffer.",
                financial_evidence=evidence,
                source_metrics=evidence,
                supporting_calculations={
                    "gross_recovery_target": str(benefit_val),
                    "discount_cost_2pct": str(cost_val),
                    "net_cash_unlocked": str(benefit_val - cost_val),
                },
                expected_benefit=benefit_val,
                benefit_description=f"Unlock up to AED {benefit_val:,.2f} in immediate operational liquidity within 10 days.",
                estimated_cost=cost_val,
                cost_description=f"2% prompt settlement concession cost of AED {cost_val:,.2f}.",
                potential_downside="Customers may delay baseline payments to await discount periods if not framed as a strictly time-limited incentive.",
                risks=[
                    "Customers may come to expect perpetual discounts if terms are not clearly framed as a time-limited incentive.",
                    "Gross profit margin experiences a nominal 200 bps reduction on settled receivables.",
                ],
                assumptions=[
                    "70% of overdue accounts respond favorably to early payment discount terms.",
                    "Discount applies exclusively to settlements made within 10 days of notification.",
                ],
                confidence_score=Decimal("0.8500"),
                data_sufficiency="COMPLETE",
                generation_version=1,
                underlying_data_hash=data_hash,
                alternatives=[
                    {"name": "Status Quo", "impact": "Zero cost but receivables risk migrating into >90 day default bucket."},
                    {"name": "Collections Agency", "impact": "High 20-30% recovery fee with significant customer relationship friction."},
                ],
                requires_human_approval=True,
                approval_status="PENDING_APPROVAL",
            )
            if persist_in_db:
                db.add(dec1)
            created_decisions.append(dec1)

        # ----------------------------------------------------------------------
        # 2. Operating Margin & Discretionary Cost Containment Decision
        # ----------------------------------------------------------------------
        if radar_report.profitability_score < Decimal("65.00"):
            title = "Institute Pre-Approval Gate on Discretionary OPEX"
            problem = (
                f"Core operating margins have softened (Profitability score: {radar_report.profitability_score}/100), "
                "compressing cash flow from operations."
            )
            evidence = {"profitability_score": str(radar_report.profitability_score)}
            data_hash = cls._compute_data_hash(business_id, title, evidence)

            dec2 = CFODecisionRecommendation(
                id=str(uuid4()),
                business_id=business_id,
                title=title,
                business_problem=problem,
                financial_objective="Restore EBITDA margin above 20% hurdle by curtailing discretionary recurring overhead.",
                financial_evidence=evidence,
                source_metrics=evidence,
                supporting_calculations={"estimated_monthly_savings": "3500.0000"},
                expected_benefit=Decimal("3500.0000"),
                benefit_description="Preserve approximately AED 3,500/month by curbing non-essential vendor subscriptions and discretionary spend.",
                estimated_cost=Decimal("0.0000"),
                cost_description="Zero capital outlay; operational governance process update.",
                potential_downside="Minor incidental supply lead times increased by 24-48 hours during manager review.",
                risks=["May introduce minor procurement delays for small incidental supplies."],
                assumptions=["10-15% of recent discretionary overhead can be deferred or rationalized without customer impact."],
                confidence_score=Decimal("0.9000"),
                data_sufficiency="COMPLETE",
                generation_version=1,
                underlying_data_hash=data_hash,
                alternatives=[
                    {"name": "Across-the-Board Budget Cuts", "impact": "Risk of impairing core service delivery quality."},
                ],
                requires_human_approval=True,
                approval_status="PENDING_APPROVAL",
            )
            if persist_in_db:
                db.add(dec2)
            created_decisions.append(dec2)

        if persist_in_db and created_decisions:
            db.flush()

        return created_decisions

    @classmethod
    def approve_decision(
        cls,
        db: Session,
        business_id: str,
        decision_id: str,
        approver_name: str,
        current_data_hash: Optional[str] = None,
        force_stale: bool = False,
    ) -> CFODecisionRecommendation:
        """Record formal human owner sign-off for a strategic recommendation.

        Enforces safeguards:
        - Prevents repeated approvals on already APPROVED or IMPLEMENTED decisions.
        - Rejects approval on REJECTED decisions.
        - Detects stale recommendations (> 30 days old).
        - Detects changed underlying data via cryptographic hash comparison.
        - Guaranteed non-autonomous: Does NOT execute payments or GL mutations.
        """
        if not approver_name or not approver_name.strip():
            raise CFODecisionError("Approver identity is mandatory for consequential financial decisions.")

        dec = db.execute(
            select(CFODecisionRecommendation).where(
                CFODecisionRecommendation.id == decision_id,
                CFODecisionRecommendation.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not dec:
            raise CFODecisionError(f"Decision '{decision_id}' not found for business '{business_id}'.")

        # 1. State machine validation
        if dec.approval_status == "APPROVED":
            raise CFODecisionError(f"Decision '{decision_id}' is already APPROVED. Repeated approval is blocked.")
        if dec.approval_status == "IMPLEMENTED":
            raise CFODecisionError(f"Decision '{decision_id}' is already IMPLEMENTED. Cannot re-approve an implemented decision.")
        if dec.approval_status == "REJECTED":
            raise CFODecisionError(f"Decision '{decision_id}' was REJECTED. Cannot approve a rejected recommendation without re-evaluation.")
        if dec.approval_status != "PENDING_APPROVAL":
            raise CFODecisionError(f"Unauthorized state transition from '{dec.approval_status}' to 'APPROVED'.")

        # 2. Staleness check
        if dec.created_at:
            created_at_utc = (
                dec.created_at
                if dec.created_at.tzinfo is not None
                else dec.created_at.replace(tzinfo=timezone.utc)
            )
            age_days = (datetime.now(timezone.utc) - created_at_utc).days
            if age_days > cls.RECOMMENDATION_VALIDITY_DAYS and not force_stale:
                raise CFODecisionError(
                    f"Decision recommendation '{decision_id}' is STALE ({age_days} days old > {cls.RECOMMENDATION_VALIDITY_DAYS} days). "
                    "Financial conditions may have shifted. Re-evaluate or provide explicit re-validation confirmation."
                )

        # 3. Underlying data shift check
        if current_data_hash and dec.underlying_data_hash:
            if current_data_hash != dec.underlying_data_hash:
                raise CFODecisionError(
                    f"Underlying financial diagnostic evidence has changed since recommendation was drafted. "
                    "Re-evaluation is mandatory before approval."
                )

        # Apply approval
        dec.approval_status = "APPROVED"
        dec.approved_by = approver_name.strip()
        dec.approved_at = datetime.now(timezone.utc)
        db.flush()
        return dec

    @classmethod
    def reject_decision(
        cls,
        db: Session,
        business_id: str,
        decision_id: str,
        rejection_reason: str,
        rejector_name: Optional[str] = None,
    ) -> CFODecisionRecommendation:
        """Record human owner rejection for a strategic recommendation."""
        if not rejection_reason or not rejection_reason.strip():
            raise CFODecisionError("Rejection reason is mandatory to document executive governance rationale.")

        dec = db.execute(
            select(CFODecisionRecommendation).where(
                CFODecisionRecommendation.id == decision_id,
                CFODecisionRecommendation.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not dec:
            raise CFODecisionError(f"Decision '{decision_id}' not found for business '{business_id}'.")

        if dec.approval_status != "PENDING_APPROVAL":
            raise CFODecisionError(
                f"Cannot reject decision '{decision_id}': Current status is '{dec.approval_status}'. "
                "Only PENDING_APPROVAL recommendations can be rejected."
            )

        dec.approval_status = "REJECTED"
        dec.rejection_reason = rejection_reason.strip()
        actor_label = rejector_name.strip() if rejector_name and rejector_name.strip() else "system_governance"
        dec.outcome_tracked = f"Rejected by {actor_label}: {rejection_reason.strip()}"
        db.flush()
        return dec

    @classmethod
    def implement_decision(
        cls,
        db: Session,
        business_id: str,
        decision_id: str,
        implemented_by: str,
        implementation_notes: str,
        implementation_metadata: Optional[Dict[str, Any]] = None,
    ) -> CFODecisionRecommendation:
        """Transition an APPROVED recommendation to IMPLEMENTED with complete execution audit trail.

        Enforces safeguards:
        - Must be in APPROVED status (strictly blocks implementing PENDING_APPROVAL or REJECTED decisions).
        - Blocks duplicate implementation if already IMPLEMENTED.
        - Guaranteed non-autonomous: Does NOT execute payments or GL transfers.
        """
        if not implemented_by or not implemented_by.strip():
            raise CFODecisionError("Implementer identity is required to establish accountability.")

        dec = db.execute(
            select(CFODecisionRecommendation).where(
                CFODecisionRecommendation.id == decision_id,
                CFODecisionRecommendation.business_id == business_id,
            )
        ).scalar_one_or_none()
        if not dec:
            raise CFODecisionError(f"Decision '{decision_id}' not found.")

        # Strict state validation
        if dec.approval_status == "IMPLEMENTED":
            raise CFODecisionError(f"Decision '{decision_id}' is already IMPLEMENTED. Duplicate execution is blocked.")
        if dec.approval_status == "PENDING_APPROVAL":
            raise CFODecisionError(
                f"Unauthorized implementation: Decision '{decision_id}' has not been approved. "
                "Explicit human owner approval is required prior to implementation."
            )
        if dec.approval_status == "REJECTED":
            raise CFODecisionError(
                f"Unauthorized implementation: Decision '{decision_id}' was REJECTED and cannot be implemented."
            )
        if dec.approval_status != "APPROVED":
            raise CFODecisionError(f"Invalid state transition from '{dec.approval_status}' to 'IMPLEMENTED'.")

        now = datetime.now(timezone.utc)
        dec.approval_status = "IMPLEMENTED"
        dec.implemented_by = implemented_by.strip()
        dec.implemented_at = now
        dec.outcome_tracked = implementation_notes.strip()
        dec.implementation_record = {
            "implemented_by": implemented_by.strip(),
            "implemented_at": now.isoformat(),
            "implementation_notes": implementation_notes.strip(),
            "approved_by": dec.approved_by,
            "approved_at": dec.approved_at.isoformat() if dec.approved_at else None,
            "non_autonomous_payment": True,
            "metadata": implementation_metadata or {},
        }
        db.flush()
        return dec

    @classmethod
    def record_outcome(
        cls,
        db: Session,
        business_id: str,
        decision_id: str,
        outcome_notes: str,
        implemented_by: Optional[str] = None,
    ) -> CFODecisionRecommendation:
        """Backwards-compatible wrapper calling `implement_decision`."""
        actor = (implemented_by if implemented_by is not None else "system_outcome_tracker").strip()
        if not actor:
            raise CFODecisionError("Implementer identity cannot be blank.")
        return cls.implement_decision(
            db=db,
            business_id=business_id,
            decision_id=decision_id,
            implemented_by=actor,
            implementation_notes=outcome_notes,
        )

    @classmethod
    def list_decisions(
        cls,
        db: Session,
        business_id: str,
        approval_status: Optional[str] = None,
    ) -> List[CFODecisionRecommendation]:
        """Query stored decision recommendations with optional status filter."""
        stmt = select(CFODecisionRecommendation).where(
            CFODecisionRecommendation.business_id == business_id
        )
        if approval_status:
            stmt = stmt.where(CFODecisionRecommendation.approval_status == approval_status)
        stmt = stmt.order_by(CFODecisionRecommendation.created_at.desc())
        return list(db.execute(stmt).scalars().all())
