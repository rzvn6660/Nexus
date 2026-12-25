import React, { useEffect, useState } from 'react';
import { CheckCircle2, MailCheck, ShieldAlert } from 'lucide-react';
import { OrganizationService } from '../services/organizations';

interface AcceptInvitationPageProps {
  isAuthenticated: boolean;
  onNavigate: (route: string) => void;
  onAccepted?: (organizationId: string) => void;
}

const PENDING_INVITE_KEY = 'nexus_pending_invitation_token';

export const AcceptInvitationPage: React.FC<AcceptInvitationPageProps> = ({
  isAuthenticated,
  onNavigate,
  onAccepted,
}) => {
  const [token, setToken] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [acceptedRole, setAcceptedRole] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const params = new URLSearchParams(window.location.search);
    const raw = params.get('token') || '';
    if (raw) {
      setToken(raw);
      window.sessionStorage.setItem(PENDING_INVITE_KEY, raw);
      // Remove token from browser URL bar & history to prevent Referer/history leakage
      window.history.replaceState({}, '', '/accept-invitation');
      return;
    }
    const stored = window.sessionStorage.getItem(PENDING_INVITE_KEY) || '';
    if (stored) {
      setToken(stored);
    } else {
      setError('Invalid or missing organization invitation link.');
    }
  }, []);

  const handleAccept = async () => {
    if (!token) {
      setError('Invalid or missing organization invitation link.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await OrganizationService.acceptInvitation(token);
      window.sessionStorage.removeItem(PENDING_INVITE_KEY);
      setToken('');
      setAcceptedRole(res.role);
      onAccepted?.(res.organization_id);
    } catch (err: any) {
      setError(err?.message || 'Unable to accept this invitation. It may be invalid, revoked, or expired.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-obsidian flex flex-col justify-center px-4 py-8">
      <main className="w-full max-w-[440px] mx-auto space-y-5">
        <div className="text-center space-y-2">
          <div className="mx-auto w-11 h-11 rounded-xl bg-cyan-500/15 border border-cyan-500/30 flex items-center justify-center">
            <MailCheck className="w-5 h-5 text-cyan-400" />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Accept workspace invitation</h1>
          <p className="text-xs sm:text-sm text-slate-400">
            Sign in or create a NEXUS account matching the invited email address to join the organization.
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.08] bg-surface-card/85 p-5 sm:p-6 shadow-obsidian space-y-4">
          {acceptedRole && (
            <div
              role="status"
              data-testid="accept-invitation-success"
              className="p-3 rounded-xl bg-emerald-950/50 border border-emerald-500/40 flex items-start gap-2.5 text-xs text-emerald-200"
            >
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <span className="font-semibold block">Invitation accepted</span>
                <span>You joined the organization with the <strong>{acceptedRole}</strong> role.</span>
              </div>
            </div>
          )}

          {error && (
            <div
              role="alert"
              data-testid="accept-invitation-error"
              className="p-3 rounded-xl bg-rose-950/60 border border-rose-500/40 flex items-start gap-2.5 text-xs text-rose-200"
            >
              <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {acceptedRole ? (
            <button
              type="button"
              onClick={() => onNavigate('/')}
              className="w-full py-2.5 px-4 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium transition-colors"
            >
              Open Workspace
            </button>
          ) : !isAuthenticated ? (
            <div className="space-y-2.5">
              <button
                type="button"
                onClick={() => onNavigate('/login')}
                className="w-full py-2.5 px-4 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium transition-colors"
              >
                Sign in with invited email
              </button>
              <button
                type="button"
                onClick={() => onNavigate('/signup')}
                className="w-full py-2.5 px-4 rounded-xl border border-white/15 hover:bg-white/5 text-slate-200 text-sm font-medium transition-colors"
              >
                Create new account with invited email
              </button>
            </div>
          ) : (
            <button
              type="button"
              disabled={loading || !token}
              data-testid="accept-invitation-submit"
              onClick={handleAccept}
              className="w-full py-2.5 px-4 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium transition-colors disabled:opacity-50"
            >
              {loading ? 'Joining organization...' : 'Accept Invitation'}
            </button>
          )}
        </div>
      </main>
    </div>
  );
};
