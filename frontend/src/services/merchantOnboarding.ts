/**
 * API client service for NEXUS Phase 6 — Secure Merchant Data Onboarding & Operational Readiness
 */

import { apiRequest } from './api';
import {
  AuthorizationChallengeResponse,
  AuthorizationChallengeSignResponse,
  BatchRollbackResponse,
  BusinessProfileResponse,
  BusinessProfileUpdateRequest,
  ColumnMappingSuggestionResponse,
  FileIntakeResponse,
  ImportAuthorizationRequest,
  ImportBatchSummary,
  ImportExecutionResponse,
  MappingTemplateResponse,
  ValidationPreviewResponse,
} from '../types/merchantOnboarding';

export const MerchantOnboardingService = {
  /**
   * Fetch business profile and data readiness status.
   */
  async getBusinessProfile(): Promise<BusinessProfileResponse> {
    return apiRequest<BusinessProfileResponse>('/api/v1/merchant-onboarding/profile');
  },

  /**
   * Configure/update business profile with ISO country, currency, and timezone validation.
   */
  async configureBusinessProfile(
    payload: BusinessProfileUpdateRequest
  ): Promise<BusinessProfileResponse> {
    return apiRequest<BusinessProfileResponse>('/api/v1/merchant-onboarding/configure', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  /**
   * Secure multi-format file intake (CSV/TSV/XLSX) with MIME and formula injection checks.
   */
  async intakeFile(file: File): Promise<FileIntakeResponse> {
    const formData = new FormData();
    formData.append('file', file);
    return apiRequest<FileIntakeResponse>('/api/v1/merchant-onboarding/intake', {
      method: 'POST',
      body: formData,
    });
  },

  /**
   * Auto-suggest column mappings for a chosen domain using synonym heuristics.
   */
  async suggestColumnMappings(
    targetDomain: string,
    columns: string[]
  ): Promise<ColumnMappingSuggestionResponse> {
    const params = new URLSearchParams();
    params.append('target_domain', targetDomain);
    columns.forEach((col) => params.append('columns', col));
    return apiRequest<ColumnMappingSuggestionResponse>(
      `/api/v1/merchant-onboarding/mapping/suggest?${params.toString()}`,
      { method: 'POST' }
    );
  },

  /**
   * Save a reusable mapping template.
   */
  async saveMappingTemplate(payload: {
    name: string;
    target_domain: string;
    column_mapping: Record<string, string>;
    date_format?: string;
    currency_code?: string;
    is_default?: boolean;
  }): Promise<MappingTemplateResponse> {
    return apiRequest<MappingTemplateResponse>(
      '/api/v1/merchant-onboarding/mapping/templates',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Retrieve saved mapping templates for this workspace.
   */
  async getMappingTemplates(targetDomain?: string): Promise<MappingTemplateResponse[]> {
    const q = targetDomain ? `?target_domain=${encodeURIComponent(targetDomain)}` : '';
    return apiRequest<MappingTemplateResponse[]>(
      `/api/v1/merchant-onboarding/mapping/templates${q}`
    );
  },

  /**
   * Run row-level validation, populate quarantine, and preview financial reconciliation.
   */
  async validatePreviewBatch(payload: {
    file_id: string;
    target_domain: string;
    column_mapping: Record<string, string>;
    date_format?: string;
    duplicate_resolution?: string;
  }): Promise<ValidationPreviewResponse> {
    return apiRequest<ValidationPreviewResponse>(
      '/api/v1/merchant-onboarding/validate-preview',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Request a cryptographic authorization challenge for a previewed batch (Phase 7).
   */
  async getAuthorizationChallenge(batchId: string): Promise<AuthorizationChallengeResponse> {
    return apiRequest<AuthorizationChallengeResponse>(
      `/api/v1/merchant-onboarding/batches/${batchId}/challenge`,
      { method: 'POST' }
    );
  },

  /**
   * Cryptographically sign an authorization challenge using the tenant signing key (Phase 7).
   */
  async signAuthorizationChallenge(
    batchId: string,
    ownerSignature: string,
    confirmedBusinessId?: string
  ): Promise<AuthorizationChallengeSignResponse> {
    const resolvedBizId =
      confirmedBusinessId ||
      (typeof window !== 'undefined' ? localStorage.getItem('nexus_business_id') : '') ||
      '';
    return apiRequest<AuthorizationChallengeSignResponse>(
      `/api/v1/merchant-onboarding/batches/${batchId}/sign-challenge`,
      {
        method: 'POST',
        body: JSON.stringify({
          confirmed_business_id: resolvedBizId,
          batch_id: batchId,
          owner_signature: ownerSignature,
        }),
      }
    );
  },

  /**
   * Explicit human owner authorization and transactional import execution.
   */
  async authorizeAndImport(
    payload: ImportAuthorizationRequest
  ): Promise<ImportExecutionResponse> {
    return apiRequest<ImportExecutionResponse>(
      '/api/v1/merchant-onboarding/authorize-and-import',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  /**
   * Rollback an imported batch.
   */
  async rollbackBatch(
    batchId: string,
    confirmedBusinessId: string,
    reason: string
  ): Promise<BatchRollbackResponse> {
    return apiRequest<BatchRollbackResponse>(
      `/api/v1/merchant-onboarding/batches/${batchId}/rollback`,
      {
        method: 'POST',
        body: JSON.stringify({
          confirmed_business_id: confirmedBusinessId,
          reason,
        }),
      }
    );
  },

  /**
   * List batch import history for workspace.
   */
  async getImportHistory(): Promise<ImportBatchSummary[]> {
    return apiRequest<ImportBatchSummary[]>('/api/v1/merchant-onboarding/batches');
  },
};
