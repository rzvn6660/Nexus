import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

function readSrc(relPath: string): string {
  return readFileSync(resolve(process.cwd(), relPath), 'utf8');
}

describe('WP-37B account recovery frontend wiring', () => {
  it('exposes forgotPassword and resetPassword in AuthService', () => {
    const src = readSrc('src/services/auth.ts');
    expect(src).toContain('/api/v1/auth/forgot-password');
    expect(src).toContain('/api/v1/auth/reset-password');
  });

  it('wires /forgot-password, /reset-password, and LoginPage Forgot password link', () => {
    const app = readSrc('src/App.tsx');
    expect(app).toContain("currentRoute === '/forgot-password'");
    expect(app).toContain("currentRoute === '/reset-password'");
    const login = readSrc('src/pages/LoginPage.tsx');
    expect(login).toContain('login-forgot-password-link');
    expect(login).toContain('/forgot-password');
  });

  it('strips reset token from URL history after reading on ResetPasswordPage', () => {
    const reset = readSrc('src/pages/ResetPasswordPage.tsx');
    expect(reset).toContain("window.history.replaceState({}, '', '/reset-password')");
    expect(reset).toContain('reset-password-success');
    expect(reset).toContain('reset-password-error');
  });
});
