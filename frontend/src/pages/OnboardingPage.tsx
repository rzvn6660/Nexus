import React, { useState, useEffect } from 'react';
import {
  Building2,
  UploadCloud,
  CheckCircle2,
  AlertTriangle,
  FileSpreadsheet,
  Info,
  Database,
  RefreshCw,
  X,
  ShieldCheck,
  FileText,
  Lock,
  RotateCcw,
  Sliders,
  Check,
  AlertCircle,
} from 'lucide-react';
import { NexusLogo } from '../components/brand/NexusLogo';
import { formatNumber } from '../utils/formatters';
import { MerchantOnboardingService } from '../services/merchantOnboarding';
import {
  BusinessProfileResponse,
  ColumnMappingSuggestionResponse,
  FileIntakeResponse,
  ImportBatchSummary,
  ImportExecutionResponse,
  ValidationPreviewResponse,
} from '../types/merchantOnboarding';

interface OnboardingPageProps {
  onComplete: () => void;
  onNavigate: (route: string) => void;
}

export const OnboardingPage: React.FC<OnboardingPageProps> = ({
  onComplete,
  onNavigate,
}) => {
  // Mode selection: "wizard" (standard quick setup) or "secure_engine" (Phase 6 full operational intake)
  const [activeMode, setActiveMode] = useState<'secure_engine' | 'wizard'>('secure_engine');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Business Profile State
  const [bizForm, setBizForm] = useState({
    name: 'Apex Commercial Analytics',
    industry: 'Retail & Distribution',
    country: 'US',
    currency: 'USD',
    timezone: 'UTC',
    business_type: 'B2C',
    fiscal_year_start: 1,
  });

  const [profileData, setProfileData] = useState<BusinessProfileResponse | null>(null);

  // Phase 6 Secure Ingestion Pipeline State
  const [intakeFile, setIntakeFile] = useState<FileIntakeResponse | null>(null);
  const [targetDomain, setTargetDomain] = useState<string>('sales');
  const [mappingSuggestions, setMappingSuggestions] = useState<ColumnMappingSuggestionResponse | null>(null);
  const [activeMappings, setActiveMappings] = useState<Record<string, string>>({});
  const [previewResult, setPreviewResult] = useState<ValidationPreviewResponse | null>(null);
  const [importResult, setImportResult] = useState<ImportExecutionResponse | null>(null);
  const [importHistory, setImportHistory] = useState<ImportBatchSummary[]>([]);

  // Explicit Owner Authorization State
  const [showAuthModal, setShowAuthModal] = useState<boolean>(false);
  const [authSignature, setAuthSignature] = useState<string>('Business Owner');
  const [authConfirmed, setAuthConfirmed] = useState<boolean>(false);
  const [authNotes, setAuthNotes] = useState<string>('Phase 6 Synthetic Merchant Acceptance Verification');

  // Rollback Modal State
  const [showRollbackModal, setShowRollbackModal] = useState<boolean>(false);
  const [rollbackBatchId, setRollbackBatchId] = useState<string>('');
  const [rollbackReason, setRollbackReason] = useState<string>('Operational acceptance rehearsal verification');

  // Drag & drop
  const [isDragging, setIsDragging] = useState(false);

  // Load Profile and Status
  const loadProfileAndHistory = async () => {
    try {
      const p = await MerchantOnboardingService.getBusinessProfile();
      setProfileData(p);
      setBizForm({
        name: p.name || bizForm.name,
        industry: p.industry || bizForm.industry,
        country: p.country || bizForm.country,
        currency: p.currency || bizForm.currency,
        timezone: p.timezone || bizForm.timezone,
        business_type: p.business_type || bizForm.business_type,
        fiscal_year_start: p.fiscal_year_start || bizForm.fiscal_year_start,
      });

      const history = await MerchantOnboardingService.getImportHistory();
      setImportHistory(history);
    } catch (err: any) {
      console.warn('Profile/History fetch notice:', err);
    }
  };

  useEffect(() => {
    loadProfileAndHistory();
  }, []);

  // Handle Business Profile Configuration
  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await MerchantOnboardingService.configureBusinessProfile({
        name: bizForm.name,
        industry: bizForm.industry,
        country: bizForm.country,
        currency: bizForm.currency,
        timezone: bizForm.timezone,
        business_type: bizForm.business_type,
        fiscal_year_start: Number(bizForm.fiscal_year_start),
      });
      setProfileData(res);
      setSuccessMsg('Business workspace profile validated and configured successfully.');
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err: any) {
      setError(err?.message || 'Failed to update business profile.');
    } finally {
      setLoading(false);
    }
  };

  // Secure File Intake (CSV / TSV / XLSX)
  const handleFileUpload = async (file: File) => {
    setError(null);
    setLoading(true);
    try {
      const intake = await MerchantOnboardingService.intakeFile(file);
      setIntakeFile(intake);
      setPreviewResult(null);
      setImportResult(null);

      // Fetch auto-mapping suggestions
      const suggestions = await MerchantOnboardingService.suggestColumnMappings(
        targetDomain,
        intake.detected_columns
      );
      setMappingSuggestions(suggestions);
      setActiveMappings(suggestions.suggested_mappings);

      setSuccessMsg(
        `File "${intake.sanitized_filename}" staged securely (${intake.row_count} rows, SHA-256: ${intake.sha256_hash.substring(0, 10)}...).`
      );
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err: any) {
      setError(err?.message || 'Secure file intake failed.');
    } finally {
      setLoading(false);
    }
  };

  // Switch domain & re-suggest mappings
  const handleDomainChange = async (domain: string) => {
    setTargetDomain(domain);
    setPreviewResult(null);
    if (intakeFile) {
      setLoading(true);
      try {
        const suggestions = await MerchantOnboardingService.suggestColumnMappings(
          domain,
          intakeFile.detected_columns
        );
        setMappingSuggestions(suggestions);
        setActiveMappings(suggestions.suggested_mappings);
      } catch (err: any) {
        setError(err?.message || 'Failed to suggest mappings for selected domain.');
      } finally {
        setLoading(false);
      }
    }
  };

  // Update mapping for a column
  const handleMappingChange = (col: string, targetField: string) => {
    setActiveMappings((prev) => {
      const updated = { ...prev };
      if (!targetField) {
        delete updated[col];
      } else {
        updated[col] = targetField;
      }
      return updated;
    });
  };

  // Run Validation & Preview
  const handleValidationPreview = async () => {
    if (!intakeFile) return;
    setError(null);
    setLoading(true);
    try {
      const res = await MerchantOnboardingService.validatePreviewBatch({
        file_id: intakeFile.file_id,
        target_domain: targetDomain,
        column_mapping: activeMappings,
        duplicate_resolution: 'skip',
      });
      setPreviewResult(res);
      setSuccessMsg(`Validation preview ready: ${res.rows_valid} valid, ${res.rows_quarantined} quarantined rows.`);
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err: any) {
      setError(err?.message || 'Validation preview failed.');
    } finally {
      setLoading(false);
    }
  };

  // Authorize & Execute Transactional Import (Phase 7 Cryptographic Attestation)
  const handleExecuteImport = async () => {
    if (!previewResult || !profileData) return;
    if (!authConfirmed) {
      setError('Explicit authorization confirmation checkbox is required.');
      return;
    }
    setError(null);
    setLoading(true);
    setShowAuthModal(false);
    try {
      // Step 1: Sign authorization challenge with tenant key
      const signed = await MerchantOnboardingService.signAuthorizationChallenge(
        previewResult.batch_id,
        authSignature,
        profileData.id
      );

      // Step 2: Submit import execution with cryptographic attestation
      const res = await MerchantOnboardingService.authorizeAndImport({
        confirmed_business_id: profileData.id,
        batch_id: previewResult.batch_id,
        authorized: true,
        owner_signature: authSignature,
        authorization_notes: authNotes,
        challenge_payload: signed.challenge_payload,
        signature_hex: signed.signature_hex,
        key_id: signed.key_id,
      });
      setImportResult(res);
      setSuccessMsg(`Import successful: ${res.rows_imported} rows imported. Lineage hash: ${res.lineage_hash.substring(0, 12)}...`);
      await loadProfileAndHistory();
    } catch (err: any) {
      setError(err?.message || 'Import execution failed.');
    } finally {
      setLoading(false);
    }
  };

  // Rollback Drill
  const handleRollback = async () => {
    if (!rollbackBatchId || !profileData) return;
    setError(null);
    setLoading(true);
    setShowRollbackModal(false);
    try {
      const res = await MerchantOnboardingService.rollbackBatch(
        rollbackBatchId,
        profileData.id,
        rollbackReason
      );
      setSuccessMsg(res.message);
      await loadProfileAndHistory();
    } catch (err: any) {
      setError(err?.message || 'Rollback drill failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-void text-slate-100 flex flex-col selection:bg-cyan-500/20 selection:text-cyan-200">
      {/* Top Header */}
      <header className="h-16 px-6 border-b border-white/[0.08] bg-void/90 backdrop-blur-md flex items-center justify-between sticky top-0 z-20">
        <div className="flex items-center gap-3">
          <NexusLogo imageSize={32} />
          <span className="text-xs font-mono text-slate-600">•</span>
          <span className="text-xs font-mono tracking-wider uppercase text-cyan-400 font-semibold">
            MERCHANT ONBOARDING & OPERATIONAL READINESS
          </span>
        </div>
        <div className="flex items-center gap-4">
          <div className="flex items-center bg-surface border border-white/[0.08] rounded-lg p-0.5 text-xs">
            <button
              onClick={() => setActiveMode('secure_engine')}
              className={`px-3 py-1.5 rounded-md font-medium transition-all ${
                activeMode === 'secure_engine'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 shadow-sm'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              Secure Ingestion Engine
            </button>
            <button
              onClick={() => setActiveMode('wizard')}
              className={`px-3 py-1.5 rounded-md font-medium transition-all ${
                activeMode === 'wizard'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 shadow-sm'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              Quick Setup
            </button>
          </div>
          <button
            onClick={() => {
              onComplete();
              onNavigate('/');
            }}
            className="text-xs text-slate-400 hover:text-white transition-colors font-medium"
          >
            Dashboard
          </button>
        </div>
      </header>

      {/* Main Content Area */}
      <div className="flex-1 max-w-6xl w-full mx-auto p-4 sm:p-8 space-y-8">
        {/* Alerts */}
        {error && (
          <div className="p-4 rounded-xl bg-red-950/40 border border-red-500/30 flex items-center justify-between text-red-200 text-sm">
            <div className="flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 text-red-400 flex-shrink-0" />
              <span>{error}</span>
            </div>
            <button onClick={() => setError(null)} className="text-red-400 hover:text-red-200">
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {successMsg && (
          <div className="p-4 rounded-xl bg-emerald-950/40 border border-emerald-500/30 flex items-center justify-between text-emerald-200 text-sm">
            <div className="flex items-center gap-3">
              <CheckCircle2 className="w-5 h-5 text-emerald-400 flex-shrink-0" />
              <span>{successMsg}</span>
            </div>
            <button onClick={() => setSuccessMsg(null)} className="text-emerald-400 hover:text-emerald-200">
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {activeMode === 'secure_engine' ? (
          /* =========================================================================
             PHASE 6: SECURE MERCHANT DATA INGESTION ENGINE
             ========================================================================= */
          <div className="space-y-8">
            {/* 1. Readiness Overview Card */}
            <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md">
              <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 pb-6 border-b border-white/[0.08]">
                <div>
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="w-5 h-5 text-cyan-400" />
                    <h2 className="text-lg font-semibold text-white">Merchant Operational Readiness</h2>
                    <span
                      className={`text-xs px-2.5 py-0.5 rounded-full font-mono uppercase font-bold ${
                        profileData?.data_readiness_status === 'ready'
                          ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                          : 'bg-amber-500/20 text-amber-300 border border-amber-500/30'
                      }`}
                    >
                      {profileData?.data_readiness_status === 'ready' ? 'READY' : 'NOT READY'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-1">
                    Local-first merchant workspace validation, data sufficiency, and Migration 027 compliance status.
                  </p>
                </div>
                <button
                  onClick={loadProfileAndHistory}
                  className="flex items-center gap-2 text-xs text-slate-300 hover:text-cyan-400 bg-white/[0.04] border border-white/[0.08] px-3 py-1.5 rounded-lg transition-colors"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Refresh Audit
                </button>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-5 gap-4 mt-6">
                <div className="bg-void/60 border border-white/[0.05] p-3 rounded-xl">
                  <div className="text-[11px] text-slate-400 uppercase font-mono">Customers</div>
                  <div className="text-xl font-bold font-mono text-white mt-1">
                    {profileData?.readiness_details?.counts?.customers ?? 0}
                  </div>
                </div>
                <div className="bg-void/60 border border-white/[0.05] p-3 rounded-xl">
                  <div className="text-[11px] text-slate-400 uppercase font-mono">Products</div>
                  <div className="text-xl font-bold font-mono text-white mt-1">
                    {profileData?.readiness_details?.counts?.products ?? 0}
                  </div>
                </div>
                <div className="bg-void/60 border border-white/[0.05] p-3 rounded-xl">
                  <div className="text-[11px] text-slate-400 uppercase font-mono">Sales Orders</div>
                  <div className="text-xl font-bold font-mono text-white mt-1">
                    {profileData?.readiness_details?.counts?.sales ?? 0}
                  </div>
                </div>
                <div className="bg-void/60 border border-white/[0.05] p-3 rounded-xl">
                  <div className="text-[11px] text-amber-400 uppercase font-mono">Uncosted SKUs</div>
                  <div className="text-xl font-bold font-mono text-amber-300 mt-1">
                    {profileData?.readiness_details?.counts?.uncosted_products ?? 0}
                  </div>
                </div>
                <div className="bg-void/60 border border-white/[0.05] p-3 rounded-xl">
                  <div className="text-[11px] text-cyan-400 uppercase font-mono">Import Batches</div>
                  <div className="text-xl font-bold font-mono text-cyan-300 mt-1">
                    {profileData?.readiness_details?.counts?.imported_batches ?? 0}
                  </div>
                </div>
              </div>

              {profileData?.readiness_details?.migration_027_notice && (
                <div className="mt-4 p-3 rounded-xl bg-cyan-950/20 border border-cyan-500/20 flex items-start gap-2.5 text-xs text-cyan-200">
                  <Info className="w-4 h-4 text-cyan-400 flex-shrink-0 mt-0.5" />
                  <span>{profileData.readiness_details.migration_027_notice}</span>
                </div>
              )}
            </div>

            {/* 2. Workspace Settings Accordion / Form */}
            <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md">
              <div className="flex items-center gap-2 mb-4">
                <Building2 className="w-5 h-5 text-cyan-400" />
                <h3 className="text-base font-semibold text-white">Workspace Configuration</h3>
              </div>
              <form onSubmit={handleSaveProfile} className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Business Name</label>
                  <input
                    type="text"
                    value={bizForm.name}
                    onChange={(e) => setBizForm({ ...bizForm, name: e.target.value })}
                    className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Industry</label>
                  <input
                    type="text"
                    value={bizForm.industry}
                    onChange={(e) => setBizForm({ ...bizForm, industry: e.target.value })}
                    className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Country (ISO)</label>
                  <input
                    type="text"
                    value={bizForm.country}
                    onChange={(e) => setBizForm({ ...bizForm, country: e.target.value })}
                    className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Currency (ISO-4217)</label>
                  <input
                    type="text"
                    value={bizForm.currency}
                    onChange={(e) => setBizForm({ ...bizForm, currency: e.target.value.toUpperCase() })}
                    className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400 font-mono"
                    maxLength={3}
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Timezone (IANA)</label>
                  <input
                    type="text"
                    value={bizForm.timezone}
                    onChange={(e) => setBizForm({ ...bizForm, timezone: e.target.value })}
                    className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400 font-mono"
                    required
                  />
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-400 mb-1">Fiscal Year Start Month</label>
                  <select
                    value={bizForm.fiscal_year_start}
                    onChange={(e) => setBizForm({ ...bizForm, fiscal_year_start: Number(e.target.value) })}
                    className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
                  >
                    {[...Array(12)].map((_, i) => (
                      <option key={i + 1} value={i + 1}>
                        Month {i + 1} (
                        {new Date(2000, i, 1).toLocaleString('default', { month: 'long' })})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="md:col-span-3 flex justify-end mt-2">
                  <button
                    type="submit"
                    disabled={loading}
                    className="px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs transition-colors shadow-sm disabled:opacity-50"
                  >
                    Update Business Settings
                  </button>
                </div>
              </form>
            </div>

            {/* 3. Secure File Intake & Dropzone */}
            <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <UploadCloud className="w-5 h-5 text-cyan-400" />
                  <h3 className="text-base font-semibold text-white">Secure Data Intake</h3>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-mono bg-cyan-950/60 text-cyan-300 border border-cyan-500/20 px-2 py-0.5 rounded">
                    MIME SNIFFING: ACTIVE
                  </span>
                  <span className="text-[11px] font-mono bg-emerald-950/60 text-emerald-300 border border-emerald-500/20 px-2 py-0.5 rounded">
                    FORMULA INJECTION DEFENSE: ACTIVE
                  </span>
                </div>
              </div>

              {/* Drag & Drop Zone */}
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDragging(false);
                  const f = e.dataTransfer.files?.[0];
                  if (f) handleFileUpload(f);
                }}
                className={`border-2 border-dashed rounded-xl p-8 text-center transition-all ${
                  isDragging
                    ? 'border-cyan-400 bg-cyan-500/5'
                    : 'border-white/[0.1] hover:border-white/[0.2] bg-void/40'
                }`}
              >
                <input
                  type="file"
                  id="merchant-file-input"
                  accept=".csv,.tsv,.xlsx,.xls,.txt"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleFileUpload(f);
                  }}
                />
                <label
                  htmlFor="merchant-file-input"
                  className="cursor-pointer flex flex-col items-center gap-3"
                >
                  <div className="w-12 h-12 rounded-full bg-cyan-950/60 border border-cyan-500/30 flex items-center justify-center text-cyan-400">
                    <FileSpreadsheet className="w-6 h-6" />
                  </div>
                  <div>
                    <span className="text-sm font-semibold text-cyan-400 hover:text-cyan-300">
                      Click to stage merchant file
                    </span>
                    <span className="text-sm text-slate-400"> or drag and drop</span>
                  </div>
                  <p className="text-xs text-slate-500 font-mono">
                    CSV, TSV, or Excel (.xlsx) up to 25MB. Processed strictly locally.
                  </p>
                </label>
              </div>

              {/* Staged File Information */}
              {intakeFile && (
                <div className="mt-4 p-4 rounded-xl bg-void/80 border border-white/[0.08] flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <FileText className="w-4 h-4 text-cyan-400" />
                      <span className="text-sm font-semibold text-white">
                        {intakeFile.sanitized_filename}
                      </span>
                      <span className="text-xs font-mono bg-white/[0.05] text-slate-400 px-2 py-0.5 rounded">
                        {intakeFile.file_type.toUpperCase()}
                      </span>
                    </div>
                    <div className="text-xs font-mono text-slate-400 flex items-center gap-4">
                      <span>Rows: {intakeFile.row_count}</span>
                      <span>Cols: {intakeFile.column_count}</span>
                      <span>Encoding: {intakeFile.encoding}</span>
                      <span>SHA-256: {intakeFile.sha256_hash.substring(0, 16)}...</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {intakeFile.formula_injection_escaped && (
                      <span className="text-xs bg-amber-500/20 text-amber-300 border border-amber-500/30 px-2 py-1 rounded font-mono">
                        Formula Injection Escaped
                      </span>
                    )}
                    <span className="text-xs bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 px-2 py-1 rounded font-mono flex items-center gap-1">
                      <Check className="w-3 h-3" /> Security Clean
                    </span>
                  </div>
                </div>
              )}
            </div>

            {/* 4. Column Mapping & Schema Matching */}
            {intakeFile && (
              <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md space-y-6">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div>
                    <h3 className="text-base font-semibold text-white flex items-center gap-2">
                      <Sliders className="w-5 h-5 text-cyan-400" />
                      Schema Mapping & Heuristics
                    </h3>
                    <p className="text-xs text-slate-400 mt-1">
                      Select target domain entity and review intelligent column mapping.
                    </p>
                  </div>

                  {/* Target Domain Selector */}
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-slate-400 font-mono">Target Domain:</span>
                    <select
                      value={targetDomain}
                      onChange={(e) => handleDomainChange(e.target.value)}
                      className="bg-void border border-white/[0.1] rounded-lg px-3 py-1.5 text-xs text-cyan-300 font-semibold focus:outline-none focus:border-cyan-400"
                    >
                      <option value="sales">Sales (Orders / Transactions)</option>
                      <option value="customers">Customers</option>
                      <option value="products">Products (Catalog SKUs)</option>
                      <option value="sale_items">Sale Items (Line items)</option>
                    </select>
                  </div>
                </div>

                {/* Mapping Table */}
                <div className="border border-white/[0.08] rounded-xl overflow-hidden">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-void/80 text-slate-400 font-mono uppercase border-b border-white/[0.08]">
                      <tr>
                        <th className="p-3">File Column</th>
                        <th className="p-3">Target Field</th>
                        <th className="p-3">Requirement</th>
                        <th className="p-3">Sample Value</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {intakeFile.detected_columns.map((col) => {
                        const targetField = activeMappings[col] || '';
                        const isReq = mappingSuggestions?.domain_fields[targetField]?.is_required;
                        const sampleVal = intakeFile.sample_rows[0]?.[col] ?? '—';

                        return (
                          <tr key={col} className="hover:bg-white/[0.02]">
                            <td className="p-3 font-mono font-medium text-white">{col}</td>
                            <td className="p-3">
                              <select
                                value={targetField}
                                onChange={(e) => handleMappingChange(col, e.target.value)}
                                className="bg-void border border-white/[0.1] rounded px-2.5 py-1 text-xs text-cyan-300 focus:outline-none focus:border-cyan-400"
                              >
                                <option value="">(Ignore / Skip Column)</option>
                                {mappingSuggestions &&
                                  Object.keys(mappingSuggestions.domain_fields).map((df) => (
                                    <option key={df} value={df}>
                                      {df} {mappingSuggestions.domain_fields[df].is_required ? '*' : ''}
                                    </option>
                                  ))}
                              </select>
                            </td>
                            <td className="p-3">
                              {isReq ? (
                                <span className="text-[11px] font-mono text-cyan-400 bg-cyan-950/40 border border-cyan-500/20 px-2 py-0.5 rounded">
                                  REQUIRED
                                </span>
                              ) : targetField ? (
                                <span className="text-[11px] font-mono text-slate-400">OPTIONAL</span>
                              ) : (
                                <span className="text-[11px] font-mono text-slate-600">SKIPPED</span>
                              )}
                            </td>
                            <td className="p-3 font-mono text-slate-300 truncate max-w-xs">
                              {String(sampleVal)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <div className="flex justify-end gap-3">
                  <button
                    onClick={handleValidationPreview}
                    disabled={loading}
                    className="px-5 py-2.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs transition-colors shadow-sm flex items-center gap-2 disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    Run Validation & Reconciliation Preview
                  </button>
                </div>
              </div>
            )}

            {/* 5. Validation, Quarantine & Reconciliation Preview */}
            {previewResult && (
              <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md space-y-6">
                <div className="flex items-center justify-between pb-4 border-b border-white/[0.08]">
                  <div>
                    <h3 className="text-base font-semibold text-white flex items-center gap-2">
                      <FileSpreadsheet className="w-5 h-5 text-cyan-400" />
                      Pre-Import Reconciliation & Quarantine Review
                    </h3>
                    <p className="text-xs text-slate-400 mt-1">
                      Independent pre-flight calculation of financial totals, duplicates, and quarantined records.
                    </p>
                  </div>
                  <span className="text-xs font-mono text-slate-400">
                    BATCH: {previewResult.batch_id.substring(0, 8)}...
                  </span>
                </div>

                {/* Scorecards */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                  <div className="bg-void/60 border border-white/[0.05] p-3 rounded-xl">
                    <div className="text-[11px] text-slate-400 uppercase font-mono">Total File Rows</div>
                    <div className="text-lg font-bold font-mono text-white mt-1">
                      {previewResult.rows_total}
                    </div>
                  </div>
                  <div className="bg-void/60 border border-emerald-500/20 p-3 rounded-xl">
                    <div className="text-[11px] text-emerald-400 uppercase font-mono">Valid (Importable)</div>
                    <div className="text-lg font-bold font-mono text-emerald-300 mt-1">
                      {previewResult.rows_valid}
                    </div>
                  </div>
                  <div className="bg-void/60 border border-red-500/20 p-3 rounded-xl">
                    <div className="text-[11px] text-red-400 uppercase font-mono">Quarantined (Blocking)</div>
                    <div className="text-lg font-bold font-mono text-red-300 mt-1">
                      {previewResult.rows_quarantined}
                    </div>
                  </div>
                  <div className="bg-void/60 border border-amber-500/20 p-3 rounded-xl">
                    <div className="text-[11px] text-amber-400 uppercase font-mono">Duplicates Detected</div>
                    <div className="text-lg font-bold font-mono text-amber-300 mt-1">
                      {previewResult.rows_duplicate}
                    </div>
                  </div>
                </div>

                {/* Financial Totals Reconciliation Box */}
                {targetDomain === 'sales' && (
                  <div className="p-4 rounded-xl bg-cyan-950/20 border border-cyan-500/20 space-y-3">
                    <div className="text-xs font-mono text-cyan-400 uppercase font-semibold">
                      Financial Reconciliation Preview
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs font-mono">
                      <div>
                        <span className="text-slate-400 block">Gross Sales</span>
                        <span className="text-sm font-bold text-white">
                          ${formatNumber(previewResult.financial_reconciliation.expected_gross_sales, 2)}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Discounts</span>
                        <span className="text-sm font-bold text-white">
                          ${formatNumber(previewResult.financial_reconciliation.expected_discount_amount, 2)}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Tax / VAT</span>
                        <span className="text-sm font-bold text-white">
                          ${formatNumber(previewResult.financial_reconciliation.expected_tax_amount, 2)}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Expected Net Revenue</span>
                        <span className="text-sm font-bold text-cyan-300">
                          ${formatNumber(previewResult.financial_reconciliation.expected_net_total, 2)}
                        </span>
                      </div>
                    </div>
                    {previewResult.one_time_buyers_safeguard_count > 0 && (
                      <div className="text-xs text-slate-300 pt-2 border-t border-cyan-500/20 flex items-center gap-2">
                        <ShieldCheck className="w-4 h-4 text-cyan-400" />
                        <span>
                          <strong>One-Time Buyer Safeguard:</strong> {previewResult.one_time_buyers_safeguard_count} single-purchase buyers quarantined from churn risk alarms.
                        </span>
                      </div>
                    )}
                  </div>
                )}

                {/* Migration 027 Uncosted Notice */}
                {previewResult.financial_reconciliation.uncosted_items_count > 0 && (
                  <div className="p-3 rounded-xl bg-amber-950/20 border border-amber-500/20 flex items-start gap-2.5 text-xs text-amber-200">
                    <AlertCircle className="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5" />
                    <div>
                      <span className="font-semibold">Migration 027 Compliance: </span>
                      {previewResult.financial_reconciliation.uncosted_items_count} items have empty cost. They are preserved as NULL without artificial zero-filling or estimated margins.
                    </div>
                  </div>
                )}

                {/* Quarantined Rows Sample */}
                {previewResult.sample_quarantined_rows.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-mono uppercase text-red-400 font-semibold">
                      Quarantine Sample ({previewResult.sample_quarantined_rows.length} rows shown)
                    </div>
                    <div className="border border-red-500/20 rounded-xl overflow-hidden bg-void/60">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-red-950/40 text-red-300 font-mono border-b border-red-500/20">
                          <tr>
                            <th className="p-2.5">Row #</th>
                            <th className="p-2.5">Error Code</th>
                            <th className="p-2.5">Severity</th>
                            <th className="p-2.5">Error Description</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.05] font-mono">
                          {previewResult.sample_quarantined_rows.map((q) => (
                            <tr key={q.row_number} className="text-slate-300">
                              <td className="p-2.5 text-red-400 font-bold">{q.row_number}</td>
                              <td className="p-2.5 text-red-300">{q.error_code}</td>
                              <td className="p-2.5 text-red-400">{q.severity}</td>
                              <td className="p-2.5 text-slate-300">{q.error_message}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {/* Authorization Trigger */}
                <div className="flex items-center justify-between pt-4 border-t border-white/[0.08]">
                  <span className="text-xs text-slate-400 font-mono">
                    Owner Authorization Gate: Human confirmation required to commit transactions.
                  </span>
                  <button
                    onClick={() => setShowAuthModal(true)}
                    disabled={!previewResult.is_importable || loading}
                    className="px-6 py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs transition-colors shadow-sm flex items-center gap-2 disabled:opacity-50"
                  >
                    <Lock className="w-4 h-4" />
                    Authorize & Commit Transactional Import
                  </button>
                </div>
              </div>
            )}

            {/* 6. Post-Import Success Report */}
            {importResult && (
              <div className="bg-surface/60 border border-emerald-500/30 rounded-2xl p-6 backdrop-blur-md space-y-4">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-full bg-emerald-500/20 border border-emerald-500/40 flex items-center justify-center text-emerald-400">
                    <CheckCircle2 className="w-6 h-6" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-white">Import Execution Verified</h3>
                    <p className="text-xs text-emerald-300">
                      Transactional batch committed with immutable cryptographic lineage.
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs font-mono bg-void/60 p-4 rounded-xl border border-white/[0.05]">
                  <div>
                    <span className="text-slate-400 block">Rows Imported</span>
                    <span className="text-base font-bold text-emerald-300">
                      {importResult.rows_imported}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Rows Quarantined</span>
                    <span className="text-base font-bold text-red-400">
                      {importResult.rows_quarantined}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Reconciled Total</span>
                    <span className="text-base font-bold text-white">
                      ${formatNumber(importResult.financial_reconciled_total, 2)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400 block">Lineage Provenance</span>
                    <span className="text-xs font-bold text-cyan-400 truncate block">
                      {importResult.lineage_hash}
                    </span>
                  </div>
                </div>

                <div className="flex justify-end gap-3 pt-2">
                  <button
                    onClick={() => {
                      setRollbackBatchId(importResult.batch_id);
                      setShowRollbackModal(true);
                    }}
                    className="px-4 py-2 rounded-lg bg-red-950/40 hover:bg-red-900/40 text-red-300 border border-red-500/30 text-xs font-semibold flex items-center gap-1.5 transition-colors"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    Test Rollback Drill
                  </button>
                  <button
                    onClick={() => {
                      onComplete();
                      onNavigate('/');
                    }}
                    className="px-5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold text-xs transition-colors"
                  >
                    Enter Workspace Dashboard
                  </button>
                </div>
              </div>
            )}

            {/* 7. Import History & Audit Trail */}
            <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md space-y-4">
              <h3 className="text-base font-semibold text-white flex items-center gap-2">
                <Database className="w-5 h-5 text-cyan-400" />
                Import Batch Audit Trail & History
              </h3>

              {importHistory.length === 0 ? (
                <p className="text-xs text-slate-500 font-mono py-4 text-center">
                  No previous import batches recorded in this workspace.
                </p>
              ) : (
                <div className="border border-white/[0.08] rounded-xl overflow-hidden">
                  <table className="w-full text-left text-xs font-mono">
                    <thead className="bg-void/80 text-slate-400 uppercase border-b border-white/[0.08]">
                      <tr>
                        <th className="p-3">File / Target</th>
                        <th className="p-3">Status</th>
                        <th className="p-3">Rows</th>
                        <th className="p-3">Financial Total</th>
                        <th className="p-3">Lineage Hash</th>
                        <th className="p-3">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {importHistory.map((b) => (
                        <tr key={b.id} className="hover:bg-white/[0.02]">
                          <td className="p-3">
                            <div className="font-semibold text-white">{b.source_filename}</div>
                            <div className="text-[11px] text-slate-500">{b.target_domain.toUpperCase()}</div>
                          </td>
                          <td className="p-3">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                                b.status === 'IMPORTED'
                                  ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                                  : b.status === 'ROLLED_BACK'
                                  ? 'bg-purple-500/20 text-purple-300 border border-purple-500/30'
                                  : 'bg-slate-500/20 text-slate-300'
                              }`}
                            >
                              {b.status}
                            </span>
                          </td>
                          <td className="p-3 text-slate-300">
                            {b.rows_imported} / {b.rows_total}
                          </td>
                          <td className="p-3 text-slate-300">
                            {b.financial_total_amount !== null && b.financial_total_amount !== undefined
                              ? `$${formatNumber(b.financial_total_amount, 2)}`
                              : '—'}
                          </td>
                          <td className="p-3 text-cyan-400 truncate max-w-[120px]">
                            {b.lineage_hash || '—'}
                          </td>
                          <td className="p-3">
                            {b.status === 'IMPORTED' && (
                              <button
                                onClick={() => {
                                  setRollbackBatchId(b.id);
                                  setShowRollbackModal(true);
                                }}
                                className="text-[11px] text-red-400 hover:text-red-300 underline"
                              >
                                Rollback
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        ) : (
          /* =========================================================================
             LEGACY WIZARD MODE (QUICK SETUP)
             ========================================================================= */
          <div className="bg-surface/60 border border-white/[0.08] rounded-2xl p-6 backdrop-blur-md">
            <h3 className="text-base font-semibold text-white mb-4">Quick Setup Guide</h3>
            <p className="text-xs text-slate-400 mb-6">
              Use the Secure Ingestion Engine above for production-minded merchant imports with validation, quarantine, and rollback drills.
            </p>
            <button
              onClick={() => setActiveMode('secure_engine')}
              className="px-5 py-2.5 rounded-lg bg-cyan-500 text-slate-950 font-bold text-xs"
            >
              Switch to Secure Ingestion Engine
            </button>
          </div>
        )}
      </div>

      {/* Explicit Owner Authorization Modal */}
      {showAuthModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-surface border border-white/[0.1] rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between pb-3 border-b border-white/[0.08]">
              <div className="flex items-center gap-2 text-cyan-400">
                <Lock className="w-5 h-5" />
                <h4 className="text-base font-bold text-white">Owner Authorization Signoff</h4>
              </div>
              <button onClick={() => setShowAuthModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-slate-300">
              NEXUS is strictly non-autonomous. Transactional database imports require explicit human owner authorization.
            </p>

            <div className="p-3 rounded-xl bg-void border border-white/[0.08] text-xs font-mono space-y-1 text-slate-400">
              <div>Workspace ID: <span className="text-white">{profileData?.id}</span></div>
              <div>Batch ID: <span className="text-cyan-300">{previewResult?.batch_id}</span></div>
              <div>Valid Rows to Commit: <span className="text-emerald-300 font-bold">{previewResult?.rows_valid}</span></div>
              <div className="pt-1 text-[11px] text-cyan-400/90 flex items-center gap-1.5">
                <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse"></span>
                HMAC-SHA256 Cryptographic Tenant Attestation: Active
              </div>
            </div>

            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">
                Owner Signature / Signoff Identifier
              </label>
              <input
                type="text"
                value={authSignature}
                onChange={(e) => setAuthSignature(e.target.value)}
                className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
                placeholder="e.g. John Doe (Owner)"
              />
            </div>

            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">
                Authorization Notes
              </label>
              <input
                type="text"
                value={authNotes}
                onChange={(e) => setAuthNotes(e.target.value)}
                className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
              />
            </div>

            <div className="pt-2">
              <label className="flex items-start gap-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={authConfirmed}
                  onChange={(e) => setAuthConfirmed(e.target.checked)}
                  className="mt-0.5 rounded border-white/[0.2] bg-void text-cyan-500 focus:ring-cyan-400"
                />
                <span className="text-xs text-slate-200">
                  I explicitly authorize the transactional import of these validated records into this business workspace.
                </span>
              </label>
            </div>

            <div className="flex justify-end gap-3 pt-3 border-t border-white/[0.08]">
              <button
                onClick={() => setShowAuthModal(false)}
                className="px-4 py-2 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-xs text-slate-300 font-medium"
              >
                Cancel
              </button>
              <button
                onClick={handleExecuteImport}
                disabled={!authConfirmed || loading}
                className="px-5 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs transition-colors shadow-sm disabled:opacity-50"
              >
                Confirm & Commit Import
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Rollback Drill Modal */}
      {showRollbackModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-surface border border-red-500/30 rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between pb-3 border-b border-white/[0.08]">
              <div className="flex items-center gap-2 text-red-400">
                <RotateCcw className="w-5 h-5" />
                <h4 className="text-base font-bold text-white">Execute Batch Rollback</h4>
              </div>
              <button onClick={() => setShowRollbackModal(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-slate-300">
              This will atomically remove the entities created by this batch from the database and record a rollback audit event.
            </p>

            <div className="p-3 rounded-xl bg-void border border-white/[0.08] text-xs font-mono text-slate-400">
              Target Batch: <span className="text-cyan-300">{rollbackBatchId}</span>
            </div>

            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Reason for Rollback</label>
              <input
                type="text"
                value={rollbackReason}
                onChange={(e) => setRollbackReason(e.target.value)}
                className="w-full bg-void border border-white/[0.1] rounded-lg px-3 py-2 text-sm text-white focus:outline-none focus:border-red-400"
              />
            </div>

            <div className="flex justify-end gap-3 pt-3 border-t border-white/[0.08]">
              <button
                onClick={() => setShowRollbackModal(false)}
                className="px-4 py-2 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-xs text-slate-300 font-medium"
              >
                Cancel
              </button>
              <button
                onClick={handleRollback}
                disabled={loading}
                className="px-5 py-2 rounded-lg bg-red-600 hover:bg-red-500 text-white font-bold text-xs transition-colors shadow-sm disabled:opacity-50"
              >
                Execute Rollback
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
