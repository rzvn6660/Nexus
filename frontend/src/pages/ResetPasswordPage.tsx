import React, { useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, Lock, ShieldAlert } from 'lucide-react';
import { AuthService } from '../services/auth';

interface ResetPasswordPageProps {
  onNavigate: (route: string) => void;
}

export const ResetPasswordPage: React.FC<ResetPasswordPageProps> = ({ onNavigate }) => {
  const [token, setToken] = useState<string>('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const params = new URLSearchParams(window.location.search);
    const raw = params.get('token') || '';
    if (raw) {
      setToken(raw);
      // Remove token from browser URL bar & history to prevent Referer/history leakage
      window.history.replaceState({}, '', '/reset-password');
    } else {
      setError('Invalid or missing password reset link. Please request a new link.');
    }
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!token) {
      setError('Invalid or missing password reset link. Please request a new link.');
      return;
    }
    if (newPassword.length < 8 || newPassword.length > 128) {
      setError('Password must be between 8 and 128 characters.');
      return;
    }
    if (!newPassword.trim()) {
      setError('Password cannot consist entirely of whitespace.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setLoading(true);
    try {
      const res = await AuthService.resetPassword(token, newPassword);
      setSuccessMessage(
        res.message || 'Password updated successfully. Please sign in with your new password.'
      );
      setNewPassword('');
      setConfirmPassword('');
      setToken('');
    } catch (err: any) {
      setError(err?.message || 'Invalid or expired password reset link.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-obsidian flex flex-col justify-center px-4 py-8">
      <main className="w-full max-w-[420px] mx-auto space-y-5">
        <div className="text-center space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight text-white">Set a new password</h1>
          <p className="text-xs sm:text-sm text-slate-400">
            Choose a strong password (8–128 characters). Existing sessions will be signed out.
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.08] bg-surface-card/85 p-5 sm:p-6 shadow-obsidian space-y-4">
          {successMessage && (
            <div
              role="status"
              data-testid="reset-password-success"
              className="p-3 rounded-xl bg-emerald-950/50 border border-emerald-500/40 flex items-start gap-2.5 text-xs text-emerald-200"
            >
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <span>{successMessage}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              data-testid="reset-password-error"
              className="p-3 rounded-xl bg-rose-950/60 border border-rose-500/40 flex items-start gap-2.5 text-xs text-rose-200"
            >
              <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {!successMessage && (
            <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
              <div>
                <label htmlFor="reset-password" className="block text-xs font-medium text-slate-200 mb-1.5">
                  New password
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    id="reset-password"
                    type="password"
                    required
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="At least 8 characters"
                    disabled={loading}
                    className="input-obsidian text-sm h-11 pl-9 w-full border-white/[0.08]"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="reset-password-confirm" className="block text-xs font-medium text-slate-200 mb-1.5">
                  Confirm new password
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    id="reset-password-confirm"
                    type="password"
                    required
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter new password"
                    disabled={loading}
                    className="input-obsidian text-sm h-11 pl-9 w-full border-white/[0.08]"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={loading || !token || !newPassword || !confirmPassword}
                data-testid="reset-password-submit"
                className="w-full h-11 px-4 rounded-xl bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 text-slate-950 text-sm font-semibold transition-all"
              >
                {loading ? 'Updating password...' : 'Update password'}
              </button>
            </form>
          )}

          <div className="pt-3 border-t border-white/[0.06] flex items-center justify-between gap-2 text-xs">
            <button
              type="button"
              onClick={() => onNavigate('/login')}
              className="inline-flex items-center gap-1.5 font-medium text-cyan-400 hover:text-cyan-300"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back to sign in
            </button>
            <button
              type="button"
              onClick={() => onNavigate('/forgot-password')}
              className="font-medium text-slate-400 hover:text-slate-200"
            >
              Request a new link
            </button>
          </div>
        </div>
      </main>
    </div>
  );
};
