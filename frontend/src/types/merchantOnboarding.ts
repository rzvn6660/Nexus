/**
 * Types for Merchant Onboarding, Secure Ingestion & Operational Readiness (Phase 6).
 */

export interface BusinessProfileResponse {
  id: string;
  organization_id: string;
  name: string;
  industry: string;
  country: string;
  currency: string;
  timezone: string;
  business_type: string;
  fiscal_year_start: number;
  status: string;
  onboarding_step: string;
  data_readiness_status: string;
  readiness_details: {
    readiness_status: string;
    counts: {
      customers: number;
      products: number;
      uncosted_products: number;
      sales: number;
      imported_batches: number;
    };
    missing_prerequisites: string[];
    migration_027_notice: string;
  };
}

export interface BusinessProfileUpdateRequest {
  name: string;
  industry: string;
  country: string;
  currency: string;
  timezone: string;
  business_type: string;
  fiscal_year_start: number;
}

export interface FileIntakeResponse {
  file_id: string;
  filename: string;
  file_type: string;
  size_bytes: number;
  row_count: number;
  column_count: number;
  detected_columns: string[];
  sample_rows: Record<string, any>[];
  sha256_hash: string;
  encoding: string;
  sanitized_filename: string;
  security_clean: boolean;
  formula_injection_escaped: boolean;
}

export interface ColumnMappingSuggestionResponse {
  target_domain: string;
  suggested_mappings: Record<string, string>;
  unmapped_sources: string[];
  missing_required_fields: string[];
  domain_fields: Record<string, { is_required: boolean }>;
}

export interface MappingTemplateResponse {
  id: string;
  name: string;
  target_domain: string;
  column_mapping: Record<string, string>;
  date_format?: string;
  currency_code?: string;
  is_default: boolean;
}

export interface QuarantinedRowSummary {
  row_number: number;
  raw_data: Record<string, any>;
  error_code: string;
  severity: string;
  error_message: string;
}

export interface FinancialReconciliationSummary {
  expected_gross_sales: number;
  expected_discount_amount: number;
  expected_tax_amount: number;
  expected_net_total: number;
  uncosted_items_count: number;
  uncosted_policy_notice: string;
}

export interface ValidationPreviewResponse {
  batch_id: string;
  target_domain: string;
  rows_total: number;
  rows_valid: number;
  rows_quarantined: number;
  rows_warning: number;
  rows_duplicate: number;
  financial_reconciliation: FinancialReconciliationSummary;
  one_time_buyers_safeguard_count: number;
  sample_quarantined_rows: QuarantinedRowSummary[];
  sample_valid_rows: Record<string, any>[];
  is_importable: boolean;
}

export interface AuthorizationChallengeResponse {
  batch_id: string;
  business_id: string;
  target_domain: string;
  source_sha256: string;
  rows_valid: number;
  financial_total: string;
  mapping_hash: string;
  preview_hash: string;
  nonce: string;
  expires_at: string;
  challenge_digest: string;
}

export interface AuthorizationChallengeSignRequest {
  owner_signature: string;
}

export interface AuthorizationChallengeSignResponse {
  batch_id: string;
  challenge_payload: Record<string, any>;
  signature_hex: string;
  key_id: string;
  signed_at: string;
}

export interface ImportAuthorizationRequest {
  confirmed_business_id: string;
  batch_id: string;
  authorized: boolean;
  owner_signature: string;
  authorization_notes?: string;
  challenge_payload?: Record<string, any>;
  signature_hex?: string;
  key_id?: string;
}

export interface ImportExecutionResponse {
  batch_id: string;
  status: string;
  rows_imported: number;
  rows_quarantined: number;
  rows_skipped: number;
  financial_reconciled_total: number;
  lineage_hash: string;
  imported_at: string;
  audit_trail_registered: boolean;
}

export interface BatchRollbackResponse {
  batch_id: string;
  status: string;
  rows_deleted: number;
  rolled_back_at: string;
  message: string;
}

export interface ImportBatchSummary {
  id: string;
  source_filename: string;
  source_sha256: string;
  target_domain: string;
  status: string;
  rows_total: number;
  rows_imported: number;
  rows_quarantined: number;
  financial_total_amount?: number;
  lineage_hash?: string;
  created_at: string;
  imported_at?: string;
  rolled_back_at?: string;
}
