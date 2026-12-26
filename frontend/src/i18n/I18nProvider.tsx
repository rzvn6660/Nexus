import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { LOCALE_DIR, SupportedLocale, translate } from './translations';

interface I18nContextValue {
  locale: SupportedLocale;
  dir: 'ltr' | 'rtl';
  timezone: string;
  setLocale: (loc: SupportedLocale) => void;
  setTimezone: (tz: string) => void;
  t: (key: string, fallback?: string) => string;
  formatNumber: (value: string | number, decimals?: number) => string;
  formatCurrency: (value: string | number, currency: string) => string;
  formatDateTime: (iso: string | null | undefined) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

const LOCALE_STORAGE_KEY = 'nexus_locale';
const TZ_STORAGE_KEY = 'nexus_timezone';

export function formatLocaleNumber(
  value: string | number,
  locale: SupportedLocale,
  decimals = 2
): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  const tag = locale === 'ar' ? 'ar-AE-u-nu-latn' : 'en-US';
  return num.toLocaleString(tag, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatLocaleCurrency(
  value: string | number,
  currency: string,
  locale: SupportedLocale
): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  const tag = locale === 'ar' ? 'ar-AE-u-nu-latn' : 'en-US';
  const formatted = num.toLocaleString(tag, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${formatted} ${currency.toUpperCase()}`;
}

export function formatLocaleDateTime(
  iso: string | null | undefined,
  locale: SupportedLocale,
  timezone = 'UTC'
): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const tag = locale === 'ar' ? 'ar-AE-u-nu-latn' : 'en-US';
  try {
    return new Intl.DateTimeFormat(tag, {
      dateStyle: 'medium',
      timeStyle: 'short',
      timeZone: timezone || 'UTC',
    }).format(d);
  } catch {
    return d.toISOString();
  }
}

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [locale, setLocaleState] = useState<SupportedLocale>(() => {
    try {
      const saved = localStorage.getItem(LOCALE_STORAGE_KEY);
      return saved === 'ar' ? 'ar' : 'en';
    } catch {
      return 'en';
    }
  });
  const [timezone, setTimezoneState] = useState<string>(() => {
    try {
      return localStorage.getItem(TZ_STORAGE_KEY) || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    } catch {
      return 'UTC';
    }
  });

  const dir = LOCALE_DIR[locale];

  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = dir;
  }, [locale, dir]);

  const setLocale = useCallback((next: SupportedLocale) => {
    setLocaleState(next);
    try {
      localStorage.setItem(LOCALE_STORAGE_KEY, next);
    } catch {
      // ignore storage quota errors
    }
  }, []);

  const setTimezone = useCallback((tz: string) => {
    setTimezoneState(tz);
    try {
      localStorage.setItem(TZ_STORAGE_KEY, tz);
    } catch {
      // ignore storage quota errors
    }
  }, []);

  const t = useCallback((key: string, fallback?: string) => translate(locale, key, fallback), [locale]);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      dir,
      timezone,
      setLocale,
      setTimezone,
      t,
      formatNumber: (v, d = 2) => formatLocaleNumber(v, locale, d),
      formatCurrency: (v, c) => formatLocaleCurrency(v, c, locale),
      formatDateTime: (iso) => formatLocaleDateTime(iso, locale, timezone),
    }),
    [locale, dir, timezone, setLocale, setTimezone, t]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
};

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    return {
      locale: 'en',
      dir: 'ltr',
      timezone: 'UTC',
      setLocale: () => {},
      setTimezone: () => {},
      t: (k, f) => translate('en', k, f),
      formatNumber: (v, d = 2) => formatLocaleNumber(v, 'en', d),
      formatCurrency: (v, c) => formatLocaleCurrency(v, c, 'en'),
      formatDateTime: (iso) => formatLocaleDateTime(iso, 'en', 'UTC'),
    };
  }
  return ctx;
}
