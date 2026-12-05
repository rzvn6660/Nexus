"""Financial Data Lineage & Evidence Traceability Service (Phase 4D).

Provides an auditable provenance framework across all Finance Brain outputs,
ensuring every metric, forecast, scenario, valuation, and decision recommendation
exposes clear calculation lineage, data classification, and confidence status.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance.governance import FinanceDataLineage


class DataClassification(str, Enum):
    """Categorization of financial data provenance and epistemic certainty."""
    ACTUAL = "ACTUAL"                  # Verified historical transactions from double-entry GL journals/subledgers
    ESTIMATE = "ESTIMATE"              # Statistical interpolations/projections based on partial observation samples
    FORECAST = "FORECAST"              # Multi-period forward financial projections (e.g. 13-week cash, 3-statement)
    ASSUMPTION = "ASSUMPTION"          # Strategic scenario drivers specified by owner or model (e.g. growth rate, margin)
    SYNTHETIC = "SYNTHETIC"            # Generated demonstration fixtures / synthetic stress trials
    UNAVAILABLE = "UNAVAILABLE"        # Missing or uncomputable metric due to insufficient source evidence


class LineageConfidenceStatus(str, Enum):
    """Data sufficiency and evidence integrity level."""
    COMPLETE = "COMPLETE"              # All required input variables present, reconciled, and fresh
    PARTIAL = "PARTIAL"                # Minor non-material parameters imputed or interpolated
    DEGRADED = "DEGRADED"              # Significant staleness or high estimation ratio
    INSUFFICIENT = "INSUFFICIENT"      # Input data deficient; calculation blocked or flagged provisional


class LineageProvenanceService:
    """Service for registering, tracing, and auditing evidence provenance across Finance Brain."""

    @classmethod
    def record_lineage(
        cls,
        db: Session,
        business_id: str,
        entity_type: str,
        entity_id: str,
        metric_name: str,
        reporting_period: str,
        currency: str,
        data_classification: DataClassification | str,
        source_dataset: str,
        calculation_method: str,
        policy_version: str = "v1.0.0",
        data_freshness_seconds: Optional[int] = None,
        missing_inputs: Optional[List[str]] = None,
        confidence_status: LineageConfidenceStatus | str = LineageConfidenceStatus.COMPLETE,
        model_version: str = "Phase4D-v1.0",
        provenance_metadata: Optional[Dict[str, Any]] = None,
        persist: bool = True,
    ) -> FinanceDataLineage:
        """Create and persist an immutable data lineage provenance record."""
        classification_val = (
            data_classification.value
            if isinstance(data_classification, DataClassification)
            else data_classification
        )
        confidence_val = (
            confidence_status.value
            if isinstance(confidence_status, LineageConfidenceStatus)
            else confidence_status
        )

        record = FinanceDataLineage(
            id=str(uuid4()),
            business_id=business_id,
            entity_type=entity_type,
            entity_id=entity_id,
            metric_name=metric_name,
            reporting_period=reporting_period,
            currency=currency,
            data_classification=classification_val,
            source_dataset=source_dataset,
            calculation_method=calculation_method,
            policy_version=policy_version,
            data_freshness_seconds=data_freshness_seconds,
            missing_inputs=missing_inputs or [],
            confidence_status=confidence_val,
            model_version=model_version,
            provenance_metadata=provenance_metadata or {},
        )
        if persist:
            db.add(record)
            db.flush()
        return record

    @classmethod
    def build_lineage_envelope(
        cls,
        entity_type: str,
        entity_id: str,
        metric_name: str,
        reporting_period: str,
        currency: str,
        data_classification: DataClassification | str,
        source_dataset: str,
        calculation_method: str,
        policy_version: str = "v1.0.0",
        data_freshness_seconds: Optional[int] = None,
        missing_inputs: Optional[List[str]] = None,
        confidence_status: LineageConfidenceStatus | str = LineageConfidenceStatus.COMPLETE,
        model_version: str = "Phase4D-v1.0",
        is_synthetic: bool = True,
        extra_details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Construct standard JSON-serializable provenance metadata for API and reporting envelopes."""
        classification_str = (
            data_classification.value
            if isinstance(data_classification, DataClassification)
            else data_classification
        )
        confidence_str = (
            confidence_status.value
            if isinstance(confidence_status, LineageConfidenceStatus)
            else confidence_status
        )

        return {
            "provenance_id": str(uuid4()),
            "entity_type": entity_type,
            "entity_id": entity_id,
            "metric_name": metric_name,
            "reporting_period": reporting_period,
            "currency": currency,
            "data_classification": classification_str,
            "source_dataset": source_dataset,
            "calculation_method": calculation_method,
            "policy_version": policy_version,
            "data_freshness_seconds": data_freshness_seconds,
            "missing_inputs": missing_inputs or [],
            "confidence_status": confidence_str,
            "model_version": model_version,
            "is_synthetic": is_synthetic,
            "synthetic_disclaimer": (
                "SYNTHETIC DEMONSTRATION / TRIAL FIXTURE ONLY - NOT VERIFIED MERCHANT PERFORMANCE"
                if is_synthetic
                else None
            ),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "extra_details": extra_details or {},
        }

    @classmethod
    def get_lineage_for_entity(
        cls,
        db: Session,
        business_id: str,
        entity_type: str,
        entity_id: str,
    ) -> List[FinanceDataLineage]:
        """Fetch all data lineage entries registered for a given financial entity."""
        stmt = select(FinanceDataLineage).where(
            FinanceDataLineage.business_id == business_id,
            FinanceDataLineage.entity_type == entity_type,
            FinanceDataLineage.entity_id == entity_id,
        ).order_by(FinanceDataLineage.created_at.desc())
        return list(db.execute(stmt).scalars().all())

    @classmethod
    def list_lineage(
        cls,
        db: Session,
        business_id: str,
        entity_type: Optional[str] = None,
        data_classification: Optional[str] = None,
        limit: int = 50,
    ) -> List[FinanceDataLineage]:
        """Query data lineage log with optional filters."""
        stmt = select(FinanceDataLineage).where(
            FinanceDataLineage.business_id == business_id
        )
        if entity_type:
            stmt = stmt.where(FinanceDataLineage.entity_type == entity_type)
        if data_classification:
            stmt = stmt.where(FinanceDataLineage.data_classification == data_classification)
        stmt = stmt.order_by(FinanceDataLineage.created_at.desc()).limit(limit)
        return list(db.execute(stmt).scalars().all())
