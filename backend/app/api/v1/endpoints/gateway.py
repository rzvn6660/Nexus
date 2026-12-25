"""API endpoints for the NEXUS Production Data Gateway (Phase 16).

Provides:
- Secure tenant-scoped tabular data upload (CSV / XLSX)
- Deterministic profiling, quality auditing, and schema mapping
- Data preview sample inspection
- Ingestion of validated datasets into unified analytical models
"""

from typing import Any
import base64
import csv
import io
import math
from datetime import date, datetime

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_db_session
from app.core.auth import (
    get_current_user,
    verify_user_business_access,
)
from app.models.finance.audit import FinancialAuditEvent
from app.models.tenant import Business, OrganizationMembership, UploadedDataset, UserIdentity
from app.security import sanitize_filename
from app.schemas.data_gateway import (
    DataPreviewResponse,
    DatasetIngestRequest,
)
from app.schemas.manifest import PeriodCloseManifest
from app.services.data_gateway_service import DataGatewayService
from app.services.manifest_service import ManifestService

router = APIRouter()


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload, profile, and audit business dataset",
    description="Accepts CSV or Excel files, saves to tenant-isolated storage, computes deterministic profiling, data quality scorecard, and schema mapping.",
)
async def upload_dataset(
    file: UploadFile = File(..., description="Tabular data file (.csv, .xlsx, .xls)"),
    x_business_id: str | None = Header(None, alias="X-Business-ID"),
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Upload and process tabular business dataset."""
    target_biz_id = x_business_id
    if not target_biz_id:
        # Fallback to user's first business
        from app.models.tenant import OrganizationMembership
        user_org_ids = db.execute(
            select(OrganizationMembership.organization_id).where(OrganizationMembership.user_id == current_user.id)
        ).scalars().all()
        biz = db.execute(select(Business).where(Business.organization_id.in_(user_org_ids))).scalars().first()
        if not biz:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No business workspace found for user. Please complete onboarding first.",
            )
        target_biz_id = biz.id

    biz = verify_user_business_access(db, current_user, target_biz_id, action="upload data to")
    content = await file.read()

    dataset = DataGatewayService.save_raw_dataset(
        db=db,
        organization_id=biz.organization_id,
        business_id=biz.id,
        filename=file.filename or "data.csv",
        content=content,
    )

    schema_json = dataset.schema_json or {}
    quality_json = dataset.quality_report_json or {}

    return {
        "dataset_id": dataset.id,
        "filename": dataset.filename,
        "file_type": dataset.file_type,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "readiness_status": dataset.readiness_status,
        "readiness_score": quality_json.get("readiness_score", 70),
        "target_entity": schema_json.get("mapping_proposal", {}).get("target_entity", "Sale"),
        "mapping_proposal": schema_json.get("mapping_proposal"),
        "quality_summary": quality_json,
    }


@router.get(
    "/datasets",
    summary="List uploaded datasets for workspace",
)
def list_datasets(
    x_business_id: str | None = Header(None, alias="X-Business-ID"),
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """List datasets belonging to the authorized business workspace."""
    target_biz_id = x_business_id
    if not target_biz_id:
        from app.models.tenant import OrganizationMembership
        user_org_ids = db.execute(
            select(OrganizationMembership.organization_id).where(OrganizationMembership.user_id == current_user.id)
        ).scalars().all()
        biz = db.execute(select(Business).where(Business.organization_id.in_(user_org_ids))).scalars().first()
        target_biz_id = biz.id if biz else None

    if not target_biz_id:
        return []

    verify_user_business_access(db, current_user, target_biz_id, action="view datasets of")

    stmt = select(UploadedDataset).where(
        UploadedDataset.business_id == target_biz_id
    ).order_by(desc(UploadedDataset.created_at))
    datasets = db.execute(stmt).scalars().all()

    results = []
    for d in datasets:
        quality = d.quality_report_json or {}
        schema = d.schema_json or {}
        mapping = schema.get("mapping_proposal", {})
        results.append({
            "id": d.id,
            "filename": d.filename,
            "file_type": d.file_type,
            "file_size_bytes": d.file_size_bytes,
            "row_count": d.row_count,
            "column_count": d.column_count,
            "readiness_status": d.readiness_status,
            "readiness_score": quality.get("readiness_score", 75),
            "target_entity": mapping.get("target_entity"),
            "ingestion_status": schema.get("ingestion_status", "COMPLETED"),
            "ingestion_errors": schema.get("ingestion_errors", []),
            "total_validation_errors": schema.get("total_validation_errors", 0),
            "created_at": d.created_at.isoformat() if d.created_at else None,
        })
    return results


@router.get(
    "/datasets/{dataset_id}",
    summary="Get detailed dataset report",
)
def get_dataset_detail(
    dataset_id: str,
    x_business_id: str | None = Header(None, alias="X-Business-ID"),
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Retrieve full profiling, quality audit, and schema mapping for a dataset."""
    dataset = db.execute(
        select(UploadedDataset).where(UploadedDataset.id == dataset_id)
    ).scalar_one_or_none()

    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset '{dataset_id}' not found.",
        )

    verify_user_business_access(db, current_user, dataset.business_id, action="access dataset")
    if x_business_id and x_business_id != dataset.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Dataset belongs to another business workspace.",
        )

    schema_json = dataset.schema_json or {}
    quality_json = dataset.quality_report_json or {}

    return {
        "id": dataset.id,
        "business_id": dataset.business_id,
        "organization_id": dataset.organization_id,
        "filename": dataset.filename,
        "file_type": dataset.file_type,
        "file_size_bytes": dataset.file_size_bytes,
        "row_count": dataset.row_count,
        "column_count": dataset.column_count,
        "content_hash": dataset.content_hash,
        "ingestion_status": schema_json.get("ingestion_status", "COMPLETED"),
        "ingestion_errors": schema_json.get("ingestion_errors", []),
        "total_validation_errors": schema_json.get("total_validation_errors", 0),
        "readiness_status": dataset.readiness_status,
        "readiness_score": quality_json.get("readiness_score", 75),
        "date_coverage": schema_json.get("date_coverage"),
        "column_profiles": schema_json.get("column_profiles", []),
        "mapping_proposal": schema_json.get("mapping_proposal"),
        "quality_summary": quality_json,
        "created_at": dataset.created_at.isoformat() if dataset.created_at else None,
    }


@router.get(
    "/datasets/{dataset_id}/preview",
    response_model=DataPreviewResponse,
    summary="Preview raw data sample records",
)
def preview_dataset(
    dataset_id: str,
    x_business_id: str | None = Header(None, alias="X-Business-ID"),
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> DataPreviewResponse:
    """Retrieve top 15 sanitized sample rows and column telemetry."""
    dataset = db.execute(
        select(UploadedDataset).where(UploadedDataset.id == dataset_id)
    ).scalar_one_or_none()

    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset '{dataset_id}' not found.",
        )

    verify_user_business_access(db, current_user, dataset.business_id, action="preview dataset")
    if x_business_id and x_business_id != dataset.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Dataset belongs to another business workspace.",
        )

    return DataGatewayService.get_dataset_preview(
        db=db,
        dataset_id=dataset_id,
        business_id=dataset.business_id,
    )


def _sanitize_csv_cell(value: Any) -> str:
    """Format scalar values consistently and mitigate spreadsheet formula injection."""
    if value is None:
        return ""
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@router.get(
    "/datasets/{dataset_id}/export",
    summary="Export permitted gateway dataset as safe CSV",
)
def export_dataset_csv(
    dataset_id: str,
    columns: str | None = Query(None, description="Optional comma-separated column allowlist"),
    max_rows: int = Query(50000, ge=1, le=50000, description="Maximum rows to export"),
    x_business_id: str | None = Header(None, alias="X-Business-ID"),
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StreamingResponse:
    """Stream a tenant-isolated, formula-injection-safe CSV export of an uploaded dataset."""
    dataset = db.execute(
        select(UploadedDataset).where(UploadedDataset.id == dataset_id)
    ).scalar_one_or_none()

    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset '{dataset_id}' not found.",
        )

    biz = verify_user_business_access(db, current_user, dataset.business_id, action="export dataset from")
    if x_business_id and x_business_id != dataset.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Dataset belongs to another business workspace.",
        )

    storage_path = DataGatewayService.resolve_storage_path(dataset.storage_key)
    if not storage_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset file is no longer available on storage.",
        )

    try:
        if dataset.file_type == "csv":
            df = DataGatewayService.read_csv_dataframe(storage_path, nrows=max_rows)
        else:
            df = pd.read_excel(storage_path, nrows=max_rows)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read dataset for export: {str(exc).splitlines()[0]}",
        )

    available_cols = [str(c) for c in df.columns]
    if columns:
        requested = [c.strip() for c in columns.split(",") if c.strip()]
        invalid = [c for c in requested if c not in available_cols]
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown export columns requested: {', '.join(invalid)}.",
            )
        selected_cols = requested
    else:
        selected_cols = available_cols

    df_out = df[selected_cols].replace({np.nan: None})
    membership = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == biz.organization_id,
            OrganizationMembership.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    db.add(
        FinancialAuditEvent(
            business_id=biz.id,
            actor_id=current_user.id,
            actor_role=membership.role if membership else "unknown",
            event_category="DATASET_EXPORT",
            target_entity="UploadedDataset",
            target_id=dataset.id,
            change_summary={
                "filename": dataset.filename,
                "row_count": len(df_out),
                "column_count": len(selected_cols),
            },
        )
    )
    db.commit()

    safe_name = sanitize_filename(dataset.filename or "dataset.csv")
    if not safe_name.lower().endswith(".csv"):
        safe_name = f"{safe_name}.csv"

    def _stream():
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(selected_cols)
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)
        for row in df_out.itertuples(index=False, name=None):
            writer.writerow([_sanitize_csv_cell(v) for v in row])
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    return StreamingResponse(
        _stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.post(
    "/datasets/{dataset_id}/ingest",
    summary="Ingest dataset records into core analytical models",
)
def ingest_dataset_to_core(
    dataset_id: str,
    payload: DatasetIngestRequest,
    x_business_id: str | None = Header(None, alias="X-Business-ID"),
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Commit mapped tabular records into unified NEXUS domain models."""
    dataset = db.execute(
        select(UploadedDataset).where(UploadedDataset.id == dataset_id)
    ).scalar_one_or_none()

    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset '{dataset_id}' not found.",
        )

    verify_user_business_access(db, current_user, dataset.business_id, action="ingest dataset")
    if x_business_id and x_business_id != dataset.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Dataset belongs to another business workspace.",
        )

    return DataGatewayService.ingest_into_core_models(
        db=db,
        dataset_id=dataset_id,
        business_id=dataset.business_id,
        target_entity=payload.target_entity,
        column_overrides=payload.column_overrides,
        actor_user=current_user,
    )


class ManifestSubmitRequest(BaseModel):
    """Request payload for submitting and validating a period-close manifest."""

    manifest: PeriodCloseManifest
    file_content_base64: str | None = Field(default=None, description="Base64-encoded raw export file bytes")
    file_content_text: str | None = Field(default=None, description="Raw CSV text content")
    source_close_evidence: dict[str, Any] | None = Field(default=None, description="Corroborating source-close evidence")
    promote_immediately: bool = Field(default=False, description="Promote provisional watermark if verification passes")


@router.post(
    "/manifest/submit",
    summary="Submit and verify signed period-close manifest",
    status_code=status.HTTP_200_OK,
)
def submit_period_close_manifest(
    payload: ManifestSubmitRequest,
    current_user: UserIdentity = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """
    Submit and verify signed period-close manifest with export data (Finding M1, M2).
    - Requires authenticated caller identity via dependency injection (Finding M1).
    - Prevents caller override: server-side current_user.id is strictly enforced.
    - Fails closed if caller is unauthenticated (401), not a member of the business org (403),
      not an owner/admin (403), or does not match the claimed attesting user (403).
    - Durably records submission audit record in manifest_submissions (Finding M2).
    - Prevents duplicate manifest submission replay (Finding M2).
    """
    # 1. Enforce tenant-scoped access
    biz = verify_user_business_access(db, current_user, payload.manifest.business_id, action="submit manifest for")

    # 2. Enforce owner or admin role
    membership = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == biz.organization_id,
            OrganizationMembership.user_id == current_user.id,
        )
    ).scalar_one_or_none()

    if not membership or membership.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: Only organization 'owner' or 'admin' can submit authoritative period-close manifests.",
        )

    # 3. Caller identity binding: attesting user MUST match authenticated user
    if payload.manifest.attestation.attested_by_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Forbidden: Authenticated user '{current_user.id}' cannot attest on behalf of user '{payload.manifest.attestation.attested_by_user_id}'.",
        )

    # 4. Resolve file content bytes
    if payload.file_content_base64:
        try:
            file_bytes = base64.b64decode(payload.file_content_base64)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid base64 encoding for file content: {e}",
            )
    elif payload.file_content_text is not None:
        file_bytes = payload.file_content_text.encode("utf-8")
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing file content: either file_content_base64 or file_content_text is required.",
        )

    # 5. Execute verification, ledger persistence, and provisional watermarking
    result = ManifestService.verify_and_ingest_manifest(
        session=db,
        manifest=payload.manifest,
        file_bytes=file_bytes,
        calling_user_id=current_user.id,
        source_close_evidence=payload.source_close_evidence,
        promote_immediately_if_verified=payload.promote_immediately,
    )
    db.commit()

    # Replay prevention check
    if any("replay rejected" in err.lower() for err in result.errors):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Manifest replay rejected: manifest_id '{payload.manifest.manifest_id}' was already submitted.",
        )

    return result.model_dump(mode="json")
