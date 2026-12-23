import React, { useState } from 'react';
import { ArrowLeft, CheckCircle2, Mail, ShieldAlert } from 'lucide-react';
import { AuthService } from '../services/auth';

interface ForgotPasswordPageProps {
  onNavigate: (route: string) => void;
}

export const ForgotPasswordPage: React.FC<ForgotPasswordPageProps> = ({ onNavigate }) => {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [submittedMessage, setSubmittedMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmittedMessage(null);
    if (!email.trim()) {
      setError('Please enter your work email address.');
      return;
    }
    setLoading(true);
    try {
      const res = await AuthService.forgotPassword(email);
      setSubmittedMessage(
        res.message ||
          'If an active account matches that email, a password reset link has been sent.'
      );
    } catch (err: any) {
      setError(err?.message || 'Unable to process request right now. Please try again later.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-obsidian flex flex-col justify-center px-4 py-8">
      <main className="w-full max-w-[420px] mx-auto space-y-5">
        <div className="text-center space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight text-white">Reset your password</h1>
          <p className="text-xs sm:text-sm text-slate-400">
            Enter your work email address and we&apos;ll send a single-use reset link if an active account exists.
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.08] bg-surface-card/85 p-5 sm:p-6 shadow-obsidian space-y-4">
          {submittedMessage && (
            <div
              role="status"
              data-testid="forgot-password-success"
              className="p-3 rounded-xl bg-emerald-950/50 border border-emerald-500/40 flex items-start gap-2.5 text-xs text-emerald-200"
            >
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <span>{submittedMessage}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="p-3 rounded-xl bg-rose-950/60 border border-rose-500/40 flex items-start gap-2.5 text-xs text-rose-200"
            >
              <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5" noValidate>
            <div>
              <label htmlFor="forgot-email" className="block text-xs font-medium text-slate-200 mb-1.5">
                Work email address
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                  <Mail className="w-4 h-4" />
                </div>
                <input
                  id="forgot-email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  disabled={loading}
                  className="input-obsidian text-sm h-11 pl-9 w-full border-white/[0.08]"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading || !email.trim()}
              data-testid="forgot-password-submit"
              className="w-full h-11 px-4 rounded-xl bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 text-slate-950 text-sm font-semibold transition-all"
            >
              {loading ? 'Sending reset link...' : 'Send reset link'}
            </button>
          </form>

          <div className="pt-3 border-t border-white/[0.06] text-center">
            <button
              type="button"
              onClick={() => onNavigate('/login')}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-400 hover:text-cyan-300"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back to sign in
            </button>
          </div>
        </div>
      </main>
    </div>
  );
};
