export type CoaLoadState = 'loading' | 'loaded_empty' | 'loaded' | 'error';

export interface OverviewMetricsInput {
  radarData: {
    overall_health_score?: string | number | null;
    overall_status?: string | null;
  } | null | undefined;
  wcData: {
    net_working_capital?: string | number | null;
    dso_days?: string | number | null;
    dpo_days?: string | number | null;
    ar_past_due_balance?: string | number | null;
  } | null | undefined;
  cashForecast: {
    ending_cash?: string | number | null;
  } | null | undefined;
  currency?: string;
}

export interface FormattedOverviewMetrics {
  healthScoreDisplay: string;
  healthStatusDisplay: string;
  nwcDisplay: string;
  dsoDisplay: string;
  dpoDisplay: string;
  endingCashDisplay: string;
  arPastDueDisplay: string;
}

function formatMoneyValue(
  raw: string | number | null | undefined,
  currency: string,
): string {
  if (raw === null || raw === undefined || raw === '') {
    return 'Data unavailable';
  }
  const num = Number(raw);
  if (Number.isNaN(num)) {
    return 'Data unavailable';
  }
  return `${currency} ${num.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatDaysValue(raw: string | number | null | undefined): string {
  if (raw === null || raw === undefined || raw === '') {
    return 'Unavailable';
  }
  const num = Number(raw);
  if (Number.isNaN(num)) {
    return 'Unavailable';
  }
  return `${num.toFixed(1)}d`;
}

/**
 * Format Finance Overview metrics truthfully: preserves genuine zero values
 * and never substitutes hardcoded demo/synthetic figures when API data is absent.
 */
export function formatOverviewMetrics({
  radarData,
  wcData,
  cashForecast,
  currency = 'AED',
}: OverviewMetricsInput): FormattedOverviewMetrics {
  const rawScore = radarData?.overall_health_score;
  const hasScore =
    rawScore !== null && rawScore !== undefined && rawScore !== '' && !Number.isNaN(Number(rawScore));
  const healthScoreDisplay = hasScore ? String(rawScore) : 'Unavailable';

  const rawStatus = radarData?.overall_status;
  const healthStatusDisplay =
    rawStatus && String(rawStatus).trim() ? String(rawStatus).trim() : 'Unavailable';

  return {
    healthScoreDisplay,
    healthStatusDisplay,
    nwcDisplay: formatMoneyValue(wcData?.net_working_capital, currency),
    dsoDisplay: formatDaysValue(wcData?.dso_days),
    dpoDisplay: formatDaysValue(wcData?.dpo_days),
    endingCashDisplay: formatMoneyValue(cashForecast?.ending_cash, currency),
    arPastDueDisplay: formatMoneyValue(wcData?.ar_past_due_balance, currency),
  };
}

/**
 * Render an unambiguous COA status label so loading or API failure is never
 * misrepresented as "Existing COA Accounts: 0".
 */
export function formatCoaStatusLabel(
  state: CoaLoadState,
  accountCount: number,
  errorMessage?: string | null,
): string {
  switch (state) {
    case 'loading':
      return 'Existing COA Accounts: Loading...';
    case 'error':
      return errorMessage
        ? `COA Status: Error (${errorMessage})`
        : 'COA Status: Unavailable (API error)';
    case 'loaded_empty':
      return 'Existing COA Accounts: 0 (Uninitialized)';
    case 'loaded':
      return `Existing COA Accounts: ${accountCount}`;
  }
}
