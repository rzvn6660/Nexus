export type ReadinessItemStatus = 'COMPLETE' | 'PENDING_APPROVAL' | 'MISSING_EVIDENCE' | 'UNAVAILABLE';

export interface ReadinessItem {
  id: 'COA' | 'WP24-01' | 'WP24-02' | 'WP24-03' | 'APPROVALS';
  label: string;
  status: ReadinessItemStatus;
  detail: string;
  nextApprover: string;
}

export interface AccountingReadinessInput {
  coaAccounts: Array<{ account_code?: string; code?: string; is_active?: boolean }>;
  bankAccounts: Array<{ is_active?: boolean }>;
  taxPolicies: Array<{ is_active?: boolean }>;
  openingBalanceBatches: Array<{ status?: string }>;
  fetchError?: string | null;
}

export interface AccountingReadinessResult {
  overallStatus: 'READY' | 'BLOCKED' | 'UNAVAILABLE';
  headline: string;
  items: ReadinessItem[];
}

const REQUIRED_CONTROL_CODES = ['1020', '1100', '1310', '2010', '2150', '2210', '2220', '3200'];

export function evaluateAccountingReadiness(
  input: AccountingReadinessInput
): AccountingReadinessResult {
  if (input.fetchError) {
    return {
      overallStatus: 'UNAVAILABLE',
      headline: 'ACCOUNTING READINESS UNAVAILABLE',
      items: [
        {
          id: 'COA',
          label: 'Accounting foundation',
          status: 'UNAVAILABLE',
          detail: 'Could not verify persisted setup data. No completion state assumed.',
          nextApprover: 'Retry when backend is reachable',
        },
      ],
    };
  }

  const presentCodes = new Set(
    input.coaAccounts
      .filter((a) => a.is_active !== false)
      .map((a) => String(a.account_code || a.code || '').trim())
      .filter(Boolean)
  );
  const missingCodes = REQUIRED_CONTROL_CODES.filter((c) => !presentCodes.has(c));
  const coaComplete = input.coaAccounts.length > 0 && missingCodes.length === 0;

  const activeBanks = input.bankAccounts.filter((b) => b.is_active !== false).length;
  const activePolicies = input.taxPolicies.filter((p) => p.is_active !== false).length;
  const postedOb = input.openingBalanceBatches.filter((b) => b.status === 'POSTED').length;
  const pendingOb = input.openingBalanceBatches.filter(
    (b) => b.status === 'DRAFT' || b.status === 'SUBMITTED'
  ).length;
  const rejectedOb = input.openingBalanceBatches.filter((b) => b.status === 'REJECTED').length;

  const wp2401Status: ReadinessItemStatus =
    pendingOb > 0 ? 'PENDING_APPROVAL' : postedOb > 0 ? 'COMPLETE' : 'MISSING_EVIDENCE';
  const wp2401Detail =
    pendingOb > 0 && postedOb > 0
      ? `${postedOb} opening-balance batch(es) posted, but ${pendingOb} additional batch(es) await independent approval/posting.`
      : pendingOb > 0
        ? `${pendingOb} opening-balance batch(es) awaiting independent Checker approval/posting.`
        : postedOb > 0
          ? `${postedOb} opening-balance batch(es) posted.`
          : rejectedOb > 0
            ? `${rejectedOb} opening-balance batch(es) rejected; a new evidence-backed batch and approval are required.`
            : 'No opening-balance batch or signed supporting evidence recorded (missing evidence — not zero).';

  const items: ReadinessItem[] = [
    {
      id: 'COA',
      label: 'Chart of Accounts & control mappings',
      status: coaComplete ? 'COMPLETE' : 'MISSING_EVIDENCE',
      detail: coaComplete
        ? `${input.coaAccounts.length} accounts configured; required control codes mapped.`
        : `Missing control codes: ${missingCodes.join(', ') || 'COA not initialized'}.`,
      nextApprover: coaComplete ? 'Verified' : 'Owner / Admin',
    },
    {
      id: 'WP24-01',
      label: 'WP24-01: Signed 2026-12-31 trial balance & schedules',
      status: wp2401Status,
      detail: wp2401Detail,
      nextApprover:
        pendingOb > 0 ? 'Independent Checker' : postedOb > 0 ? 'Posted' : 'Pilot Owner + Checker',
    },
    {
      id: 'WP24-02',
      label: 'WP24-02: Bank account & statement (GL 1020)',
      status: activeBanks > 0 ? 'COMPLETE' : 'MISSING_EVIDENCE',
      detail:
        activeBanks > 0
          ? `${activeBanks} active bank account(s) registered.`
          : '0 active bank accounts registered (missing evidence — not zero cash).',
      nextApprover: activeBanks > 0 ? 'Configured' : 'Owner / Admin',
    },
    {
      id: 'WP24-03',
      label: 'WP24-03: Approved UAE VAT policy & FTA evidence',
      status: activePolicies > 0 ? 'COMPLETE' : 'MISSING_EVIDENCE',
      detail:
        activePolicies > 0
          ? `${activePolicies} active tax policy(ies) configured.`
          : '0 active tax policies configured (FTA TRN & 5% VAT policy pending).',
      nextApprover: activePolicies > 0 ? 'Approved' : 'Owner + Checker',
    },
    {
      id: 'APPROVALS',
      label: 'Outstanding Maker/Checker approvals',
      status: pendingOb > 0 ? 'PENDING_APPROVAL' : 'COMPLETE',
      detail:
        pendingOb > 0
          ? `${pendingOb} opening-balance batch(es) require independent approval.`
          : rejectedOb > 0
            ? `0 pending approvals (${rejectedOb} rejected batch(es) recorded).`
            : '0 pending opening-balance approvals.',
      nextApprover: pendingOb > 0 ? 'Independent Checker' : 'None',
    },
  ];

  const isReady = items.every((i) => i.status === 'COMPLETE');

  return {
    overallStatus: isReady ? 'READY' : 'BLOCKED',
    headline: isReady
      ? 'ACCOUNTING FOUNDATION CONFIGURED'
      : 'NOT READY — ACCOUNTING ACTIVATION BLOCKED',
    items,
  };
}

export function formatNullableMetric(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === '') {
    return 'Unavailable';
  }
  const n = Number(value);
  if (!Number.isFinite(n)) {
    return 'Unavailable';
  }
  return n.toFixed(2);
}

export type TenantAccountingMode =
  | 'SYNTHETIC_DEMO'
  | 'ACCOUNTING_NOT_ACTIVATED'
  | 'LIVE_ACCOUNTING'
  | 'STATUS_UNAVAILABLE';

export interface TenantAccountingModeInfo {
  mode: TenantAccountingMode;
  label: string;
  description: string;
}

/**
 * Classifies tenant accounting mode using authoritative persisted readiness
 * state (and an optional explicit synthetic flag from a trusted test/backend
 * source). Never infers activation from organization names or browser storage.
 */
export function classifyTenantAccountingMode(input: {
  overallStatus: 'READY' | 'BLOCKED' | 'UNAVAILABLE';
  isSyntheticTest?: boolean;
}): TenantAccountingModeInfo {
  if (input.isSyntheticTest === true) {
    return {
      mode: 'SYNTHETIC_DEMO',
      label: 'Synthetic / Demo Testing',
      description: 'Isolated test workspace. Not real company accounting data.',
    };
  }
  if (input.overallStatus === 'UNAVAILABLE') {
    return {
      mode: 'STATUS_UNAVAILABLE',
      label: 'Accounting Status Unavailable',
      description: 'Persisted accounting state could not be verified. Activation is not assumed.',
    };
  }
  if (input.overallStatus === 'READY') {
    return {
      mode: 'LIVE_ACCOUNTING',
      label: 'Live Accounting',
      description: 'Persisted COA, opening balance, bank, and tax prerequisites are verified.',
    };
  }
  return {
    mode: 'ACCOUNTING_NOT_ACTIVATED',
    label: 'Live Accounting — Not Activated',
    description: 'Persisted prerequisites are incomplete. Real postings remain blocked.',
  };
}

export function formatSanitizedTabError(tabLabel: string, rawMessage?: string | null): string {
  const cleaned = (rawMessage || '').trim();
  const safeDetail =
    cleaned && cleaned.length <= 160 && !cleaned.includes('Traceback') && !cleaned.includes('\n')
      ? cleaned
      : 'The backend did not return data for this module.';
  return `Unable to load ${tabLabel}. ${safeDetail}`;
}
