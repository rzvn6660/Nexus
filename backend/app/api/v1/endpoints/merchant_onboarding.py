"""FastAPI REST router for Merchant Onboarding and Secure Data Ingestion (Phase 6).

Provides tenant-isolated, owner-authorized endpoints for:
- Business profile setup & readiness verification
- Secure multi-format file intake (CSV/XLSX) with MIME & formula injection defenses
- Column auto-mapping and template management
- Validation preview with quarantine classifications
- Strictly non-autonomous, owner-signed transactional import execution
- Post-import verification and rollback drills
"""

from typing import Any, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_db_session
from app.core.auth import TenantContext, get_auth_context
from app.core.logging import get_logger
from app.schemas.merchant_onboarding import (
    AuthorizationChallengeResponse,
    AuthorizationChallengeSignRequest,
    AuthorizationChallengeSignResponse,
    BatchRollbackRequest,
    BatchRollbackResponse,
    BusinessProfileResponse,
    BusinessProfileUpdateRequest,
    ColumnMappingSuggestionResponse,
    FileIntakeResponse,
    ImportAuthorizationRequest,
    ImportBatchSummary,
    ImportExecutionResponse,
    MappingTemplateCreateRequest,
    MappingTemplateResponse,
    ValidationPreviewRequest,
    ValidationPreviewResponse,
)
from app.services.merchant_onboarding_service import MerchantOnboardingService

router = APIRouter()
logger = get_logger(__name__)


@router.get("/profile", response_model=BusinessProfileResponse)
def get_business_profile(
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> BusinessProfileResponse:
    """Fetch business workspace profile and current operational data readiness."""
    biz = context.business
    readiness = MerchantOnboardingService.assess_business_readiness(db, biz.id)
    return BusinessProfileResponse(
        id=biz.id,
        organization_id=biz.organization_id,
        name=biz.name,
        industry=biz.industry,
        country=biz.country,
        currency=biz.currency,
        timezone=biz.timezone,
        business_type=biz.business_type,
        fiscal_year_start=biz.fiscal_year_start,
        status=biz.status,
        onboarding_step=biz.onboarding_step,
        data_readiness_status=biz.data_readiness_status,
        readiness_details=readiness,
    )


@router.post("/configure", response_model=BusinessProfileResponse)
def configure_business_profile(
    req: BusinessProfileUpdateRequest,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> BusinessProfileResponse:
    """Configure or update the business workspace profile with ISO validation."""
    try:
        return MerchantOnboardingService.configure_business_profile(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            req=req,
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.post("/intake", response_model=FileIntakeResponse)
async def intake_merchant_file(
    file: UploadFile = File(...),
    context: TenantContext = Depends(get_auth_context),
) -> FileIntakeResponse:
    """
    Secure file intake endpoint for CSV, TSV, and Excel (.xlsx) files.
    Applies MIME sniffing, path traversal sanitization, and formula injection defenses.
    """
    try:
        content_bytes = await file.read()
        return MerchantOnboardingService.inspect_and_stage_file(
            filename=file.filename or "upload.csv",
            content_bytes=content_bytes,
            business_id=context.business_id,
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.post("/mapping/suggest", response_model=ColumnMappingSuggestionResponse)
def suggest_column_mappings(
    target_domain: str = Query(..., description="Target domain: customers, products, sales, sale_items"),
    columns: List[str] = Query(..., description="Detected columns from uploaded file"),
    context: TenantContext = Depends(get_auth_context),
) -> ColumnMappingSuggestionResponse:
    """Heuristic auto-mapping suggestions based on synonym dictionaries."""
    try:
        return MerchantOnboardingService.suggest_column_mappings(
            target_domain=target_domain,
            detected_columns=columns,
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.post("/mapping/templates", response_model=MappingTemplateResponse)
def save_mapping_template(
    req: MappingTemplateCreateRequest,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> MappingTemplateResponse:
    """Save a reusable column-mapping template for this tenant workspace."""
    try:
        return MerchantOnboardingService.save_mapping_template(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            name=req.name,
            target_domain=req.target_domain,
            column_mapping=req.column_mapping,
            date_format=req.date_format,
            currency_code=req.currency_code,
            is_default=req.is_default,
        )
    except Exception as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.get("/mapping/templates", response_model=List[MappingTemplateResponse])
def list_mapping_templates(
    target_domain: Optional[str] = Query(None, description="Filter by domain"),
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> List[MappingTemplateResponse]:
    """Retrieve saved mapping templates for this workspace."""
    return MerchantOnboardingService.get_mapping_templates(
        db=db,
        business_id=context.business_id,
        target_domain=target_domain,
    )


@router.post("/validate-preview", response_model=ValidationPreviewResponse)
def validate_preview_batch(
    req: ValidationPreviewRequest,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> ValidationPreviewResponse:
    """
    Run row-level validation, populate quarantine for rejected rows,
    preserve Migration 027 nullable unit costs, and calculate reconciliation totals.
    """
    try:
        return MerchantOnboardingService.validate_and_preview_batch(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            owner_user_id=context.user_id,
            file_id=req.file_id,
            target_domain=req.target_domain,
            column_mapping=req.column_mapping,
            date_format=req.date_format,
            duplicate_resolution=req.duplicate_resolution or "skip",
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.post("/batches/{batch_id}/challenge", response_model=AuthorizationChallengeResponse)
def generate_import_challenge(
    batch_id: str,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> AuthorizationChallengeResponse:
    """Generate a cryptographically verifiable authorization challenge for batch execution."""
    try:
        return MerchantOnboardingService.generate_authorization_challenge(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            owner_user_id=context.user_id,
            batch_id=batch_id,
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.post("/batches/{batch_id}/sign-challenge", response_model=AuthorizationChallengeSignResponse)
def sign_import_challenge(
    batch_id: str,
    req: AuthorizationChallengeSignRequest,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> AuthorizationChallengeSignResponse:
    """Sign an authorization challenge using the tenant signing key."""
    try:
        return MerchantOnboardingService.sign_authorization_challenge(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            owner_user_id=context.user_id,
            batch_id=batch_id,
            owner_signature=req.owner_signature,
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.post("/authorize-and-import", response_model=ImportExecutionResponse)
def authorize_and_import(
    req: ImportAuthorizationRequest,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> ImportExecutionResponse:
    """
    Strictly non-autonomous import gate.
    Requires explicit owner confirmation payload, signature, and executes
    transactionally with immutable lineage registration.
    """
    if req.confirmed_business_id != context.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorization mismatch: confirmed_business_id does not match active workspace.",
        )

    try:
        return MerchantOnboardingService.execute_authorized_import(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            owner_user_id=context.user_id,
            batch_id=req.batch_id,
            authorized=req.authorized,
            owner_signature=req.owner_signature,
            authorization_notes=req.authorization_notes,
            challenge_payload=req.challenge_payload,
            signature_hex=req.signature_hex,
            key_id=req.key_id,
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))
    except RuntimeError as ex:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(ex))


@router.post("/batches/{batch_id}/rollback", response_model=BatchRollbackResponse)
def rollback_import_batch(
    batch_id: str,
    req: BatchRollbackRequest,
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> BatchRollbackResponse:
    """Rollback an imported batch safely, deleting entities created by the batch."""
    if req.confirmed_business_id != context.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorization mismatch: confirmed_business_id does not match active workspace.",
        )

    try:
        res = MerchantOnboardingService.rollback_import_batch(
            db=db,
            business_id=context.business_id,
            organization_id=context.organization_id,
            owner_user_id=context.user_id,
            batch_id=batch_id,
            reason=req.reason,
        )
        return BatchRollbackResponse(
            batch_id=res["batch_id"],
            status=res["status"],
            rows_deleted=res["rows_deleted"],
            rolled_back_at=res["rolled_back_at"],
            message=res["message"],
        )
    except ValueError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))


@router.get("/batches", response_model=List[ImportBatchSummary])
def list_import_batches(
    context: TenantContext = Depends(get_auth_context),
    db: Session = Depends(get_db_session),
) -> List[ImportBatchSummary]:
    """Fetch audit history of all import batches for the business workspace."""
    return MerchantOnboardingService.get_import_history(
        db=db,
        business_id=context.business_id,
    )
