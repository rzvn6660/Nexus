import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ALL_FINANCE_TAB_IDS } from './financeNavigation';

const MOJIBAKE_RE =
  /[\u00c2\u00c3\u00e2][\u0080-\u00bf\u20ac-\u2122\u0152-\u017e\u02c6\u02dc\u2013-\u203a\u2020-\u2026]/;

function readFrontendSource(relPath: string): string {
  return readFileSync(resolve(process.cwd(), relPath), 'utf8');
}

describe('WP-30D encoding polish (USAB-08)', () => {
  it('contains zero UTF-8 mojibake sequences in R5AccountingWorkspace.tsx and preserves clean punctuation', () => {
    const src = readFrontendSource('src/components/finance/R5AccountingWorkspace.tsx');
    expect(MOJIBAKE_RE.test(src)).toBe(false);
    expect(src).toContain('Draft → Submit → Independent Approve & Post');
    expect(src).toContain('{a.account_code} — {a.account_name}');
    expect(src).toContain("{b.source_reference || '—'}");
    expect(src).toContain('Human Confirmation Required — Never Auto-Posted');
    expect(src).toContain('{s.statement_start_date} → {s.statement_end_date}');
    expect(src).toContain("reasons.join(' · ')");
  });

  it('contains zero UTF-8 mojibake sequences in FinanceBrainPage.tsx', () => {
    const src = readFrontendSource('src/pages/FinanceBrainPage.tsx');
    expect(MOJIBAKE_RE.test(src)).toBe(false);
  });
});

describe('WP-30D Finance Brain tab label clarity (USAB-09)', () => {
  it('keeps all 34 tab IDs with unique, unambiguous labels', () => {
    const src = readFrontendSource('src/pages/FinanceBrainPage.tsx');
    const blockMatch = src.match(/const allTabs = \[([\s\S]*?)\];/);
    expect(blockMatch).not.toBeNull();
    const block = blockMatch![1];

    const entries = [...block.matchAll(/\{\s*id:\s*'([^']+)',\s*label:\s*'([^']+)'/g)].map(
      (m) => ({ id: m[1], label: m[2] })
    );

    expect(entries).toHaveLength(34);
    expect(entries.map((e) => e.id).sort()).toEqual([...ALL_FINANCE_TAB_IDS].sort());
    expect(new Set(entries.map((e) => e.label)).size).toBe(34);

    const byId = Object.fromEntries(entries.map((e) => [e.id, e.label]));
    expect(byId.invoices).toBe('Invoices');
    expect(byId.receivables).toBe('AR Aging & Statements');
    expect(byId.vendor_prepayments).toBe('Vendor Prepayments');
    expect(byId.accruals).toBe('Expense Accruals');
    expect(byId.loans_equity).toBe('Loans & Equity');
  });
});
