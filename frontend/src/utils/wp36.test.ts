import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

function readRepoFile(relFromFrontend: string): string {
  return readFileSync(resolve(process.cwd(), relFromFrontend), 'utf8');
}

describe('WP-36 staging hygiene and minor UX polish', () => {
  it('displays short organization ID in TopBar switcher to disambiguate duplicate org names', () => {
    const src = readRepoFile('src/components/layout/TopBar.tsx');
    expect(src).toContain('org.organization_id.slice(0, 8)');
  });

  it('adds UTF-8 charset and charset_types in both nginx configs', () => {
    for (const cfg of ['nginx.conf', '../infra/docker/nginx.conf']) {
      const src = readRepoFile(cfg);
      expect(src).toContain('charset utf-8;');
      expect(src).toContain('charset_types text/css text/plain text/xml application/javascript application/json;');
    }
  });

  it('renders a fail-closed loading skeleton and explicit 401 sign-in prompt in AccountingReadinessBanner', () => {
    const src = readRepoFile('src/components/finance/AccountingReadinessBanner.tsx');
    expect(src).toContain('data-testid="accounting-readiness-loading"');
    expect(src).toContain('err?.status === 401');
    expect(src).toContain('data-testid="readiness-signin-link"');
    expect(src).toContain('href="/login"');
  });
});
