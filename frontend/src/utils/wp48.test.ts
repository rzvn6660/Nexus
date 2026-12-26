import { describe, expect, it } from 'vitest';
import {
  formatLocaleCurrency,
  formatLocaleDateTime,
  formatLocaleNumber,
} from '../i18n/I18nProvider';
import { LOCALE_DIR, TRANSLATIONS, translate } from '../i18n/translations';

describe('WP-48 Localization, Arabic RTL & Timezone helpers', () => {
  it('maintains 100% EN/AR translation key parity', () => {
    const enKeys = Object.keys(TRANSLATIONS.en).sort();
    const arKeys = Object.keys(TRANSLATIONS.ar).sort();
    expect(arKeys).toEqual(enKeys);
    expect(enKeys.length).toBeGreaterThanOrEqual(40);
  });

  it('sets proper LTR/RTL direction metadata', () => {
    expect(LOCALE_DIR.en).toBe('ltr');
    expect(LOCALE_DIR.ar).toBe('rtl');
    expect(translate('ar', 'nav.approvals')).toBe('الموافقات وسير العمل');
    expect(translate('en', 'nav.approvals')).toBe('Approvals');
  });

  it('preserves exact financial precision across locales', () => {
    expect(formatLocaleNumber('12345.6789', 'en', 4)).toBe('12,345.6789');
    expect(formatLocaleNumber('12345.6789', 'ar', 4)).toContain('12');
    expect(formatLocaleCurrency('1050.5', 'AED', 'en')).toBe('1,050.50 AED');
    expect(formatLocaleCurrency('1050.5', 'AED', 'ar')).toContain('AED');
    expect(formatLocaleNumber('bad', 'en')).toBe('—');
  });

  it('converts UTC timestamps cleanly across timezone boundaries', () => {
    // 22:30 UTC on Dec 26 is Dec 27 02:30 in Asia/Dubai (UTC+4)
    const dubai = formatLocaleDateTime('2026-12-26T22:30:00Z', 'en', 'Asia/Dubai');
    const utc = formatLocaleDateTime('2026-12-26T22:30:00Z', 'en', 'UTC');
    expect(dubai).toContain('27');
    expect(utc).toContain('26');
  });
});
