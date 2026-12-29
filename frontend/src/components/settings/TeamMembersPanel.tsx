import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, MailPlus, RefreshCw, RotateCcw, Trash2, UserPlus, Users } from 'lucide-react';
import {
  OrganizationInvitation,
  OrganizationMember,
  OrganizationRole,
  OrganizationService,
} from '../../services/organizations';
import {
  MAKER_CHECKER_GUIDANCE,
  ROLE_GUIDANCE,
} from '../../utils/roleGuidance';
import { RbacPermissionsPanel } from './RbacPermissionsPanel';

interface TeamMembersPanelProps {
  organizationId: string;
  organizationName: string;
  currentUserId: string;
  currentUserRole: string;
}

const ALL_ROLES: OrganizationRole[] = ['owner', 'admin', 'member', 'viewer', 'compliance_officer'];
const ADMIN_ROLES: OrganizationRole[] = ['member', 'viewer', 'compliance_officer'];

export const TeamMembersPanel: React.FC<TeamMembersPanelProps> = ({
  organizationId,
  organizationName,
  currentUserId,
  currentUserRole,
}) => {
  const [members, setMembers] = useState<OrganizationMember[]>([]);
  const [invitations, setInvitations] = useState<OrganizationInvitation[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [email, setEmail] = useState('');
  const [role, setRole] = useState<OrganizationRole>('viewer');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<OrganizationRole>('viewer');

  const isOwner = currentUserRole === 'owner';
  const canManage = currentUserRole === 'owner' || currentUserRole === 'admin';
  const assignableRoles = isOwner ? ALL_ROLES : ADMIN_ROLES;

  const loadMembers = useCallback(async () => {
    if (!organizationId || !canManage) return;
    setLoading(true);
    setError(null);
    try {
      const [list, invList] = await Promise.all([
        OrganizationService.listMembers(organizationId),
        OrganizationService.listInvitations(organizationId).catch(() => []),
      ]);
      setMembers(list);
      setInvitations(invList);
    } catch (err: any) {
      setError(err?.message || 'Failed to load organization members.');
    } finally {
      setLoading(false);
    }
  }, [organizationId, canManage]);

  useEffect(() => {
    loadMembers();
  }, [loadMembers]);

  if (!organizationId) {
    return (
      <div
        data-testid="team-org-required"
        className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200"
      >
        Select an active organization before managing team members.
      </div>
    );
  }

  if (!canManage) {
    return (
      <div
        data-testid="team-permission-denied"
        className="p-6 rounded-xl bg-surface border border-surface-border text-xs text-slate-400 flex items-center gap-3"
      >
        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
        <span>
          Owner or admin membership is required to view or manage members for {organizationName}.
        </span>
      </div>
    );
  }

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = email.trim().toLowerCase();
    if (!trimmed || !trimmed.includes('@') || !trimmed.split('@')[1]?.includes('.')) {
      setError('Enter a valid registered user email address.');
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await OrganizationService.addMember(organizationId, { email: trimmed, role });
      setEmail('');
      setNotice(`Added ${trimmed} as ${role}.`);
      await loadMembers();
    } catch (err: any) {
      setError(err?.message || 'Failed to add member.');
    } finally {
      setBusy(false);
    }
  };

  const handleRoleChange = async (m: OrganizationMember, nextRole: OrganizationRole) => {
    if (nextRole === m.role) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await OrganizationService.updateMemberRole(organizationId, m.membership_id, nextRole);
      setNotice(`Updated ${m.email} role to ${nextRole}.`);
      await loadMembers();
    } catch (err: any) {
      setError(err?.message || 'Failed to update member role.');
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = async (m: OrganizationMember) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await OrganizationService.removeMember(organizationId, m.membership_id);
      setNotice(`Removed ${m.email} from ${organizationName}.`);
      await loadMembers();
    } catch (err: any) {
      setError(err?.message || 'Failed to remove member.');
    } finally {
      setBusy(false);
    }
  };

  const handleSendInvitation = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = inviteEmail.trim().toLowerCase();
    if (!trimmed || !trimmed.includes('@') || !trimmed.split('@')[1]?.includes('.')) {
      setError('Enter a valid email address to invite.');
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await OrganizationService.createInvitation(organizationId, { email: trimmed, role: inviteRole });
      setInviteEmail('');
      setNotice(`Invitation sent to ${trimmed} for the ${inviteRole} role.`);
      await loadMembers();
    } catch (err: any) {
      setError(err?.message || 'Failed to send invitation.');
    } finally {
      setBusy(false);
    }
  };

  const handleResendInvitation = async (inv: OrganizationInvitation) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await OrganizationService.resendInvitation(organizationId, inv.id);
      setNotice(`Resent invitation to ${inv.email} (previous link invalidated).`);
      await loadMembers();
    } catch (err: any) {
      setError(err?.message || 'Failed to resend invitation.');
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeInvitation = async (inv: OrganizationInvitation) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await OrganizationService.revokeInvitation(organizationId, inv.id);
      setNotice(`Revoked invitation for ${inv.email}.`);
      await loadMembers();
    } catch (err: any) {
      setError(err?.message || 'Failed to revoke invitation.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div data-testid="team-members-panel" className="space-y-5">
      <div className="bg-surface rounded-xl border border-surface-border p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-slate-900 dark:text-white flex items-center gap-2">
            <Users className="w-4 h-4 text-indigo-500" />
            Team &amp; Members — {organizationName}
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Manage organization access and Maker/Checker/Viewer roles ({currentUserRole} session).
          </p>
        </div>
        <button
          type="button"
          onClick={() => loadMembers()}
          disabled={loading || busy}
          className="px-3 py-1.5 rounded-lg bg-surface-elevated border border-surface-border text-xs text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Refresh
        </button>
      </div>

      {notice && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-400 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-400 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div
        data-testid="team-role-guidance"
        className="bg-surface rounded-xl border border-surface-border p-5 space-y-3"
      >
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Role Permissions &amp; Maker/Checker Separation
        </h4>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {ALL_ROLES.map((r) => {
            const info = ROLE_GUIDANCE[r];
            return (
              <div
                key={r}
                className="rounded-lg border border-surface-border/70 bg-surface-elevated/40 p-3 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-900 dark:text-white">
                    {info.label}
                  </span>
                  <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                    {info.makerCheckerScope}
                  </span>
                </div>
                <p className="text-[11px] text-slate-600 dark:text-slate-400 leading-relaxed">
                  {info.summary}
                </p>
              </div>
            );
          })}
        </div>
        <p className="text-[11px] text-amber-600 dark:text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
          {MAKER_CHECKER_GUIDANCE}
        </p>
      </div>

      <form
        onSubmit={handleSendInvitation}
        data-testid="invite-member-form"
        className="bg-surface rounded-xl border border-surface-border p-5 space-y-3"
      >
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
          <MailPlus className="w-3.5 h-3.5" /> Invite Member by Email
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <input
            type="email"
            aria-label="Invitation email"
            value={inviteEmail}
            onChange={(e) => setInviteEmail(e.target.value)}
            placeholder="colleague@company.com"
            className="sm:col-span-2 px-3 py-2 rounded-lg bg-surface-elevated border border-surface-border text-xs text-slate-900 dark:text-white"
          />
          <select
            aria-label="Invitation role"
            value={inviteRole}
            onChange={(e) => setInviteRole(e.target.value as OrganizationRole)}
            className="px-3 py-2 rounded-lg bg-surface-elevated border border-surface-border text-xs text-slate-900 dark:text-white"
          >
            {assignableRoles.map((r) => (
              <option key={r} value={r}>
                {ROLE_GUIDANCE[r]?.label || r}
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={busy}
          data-testid="invite-member-submit"
          className="px-4 py-2 rounded-lg bg-cyan-600 text-xs font-medium text-white disabled:opacity-50"
        >
          Send Invitation
        </button>
      </form>

      <div className="bg-surface rounded-xl border border-surface-border p-5 overflow-x-auto" data-testid="invitations-table-panel">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3">
          Invitations ({invitations.length})
        </h4>
        {invitations.length === 0 ? (
          <p className="text-xs text-slate-400">No invitations sent yet.</p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-surface-border text-slate-500 dark:text-slate-400">
              <tr>
                <th className="py-2">Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Expires</th>
                <th className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {invitations.map((inv) => {
                const blocked = busy || (!isOwner && !ADMIN_ROLES.includes(inv.role));
                const badgeClass =
                  inv.status === 'pending'
                    ? 'bg-amber-500/10 text-amber-400 border-amber-500/30'
                    : inv.status === 'accepted'
                      ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                      : 'bg-slate-500/10 text-slate-400 border-slate-500/30';
                return (
                  <tr key={inv.id} className="border-b border-surface-border/50">
                    <td className="py-2.5 text-slate-600 dark:text-slate-300 font-mono">{inv.email}</td>
                    <td>{ROLE_GUIDANCE[inv.role]?.label || inv.role}</td>
                    <td>
                      <span className={`text-[10px] font-medium px-2 py-0.5 rounded-full border capitalize ${badgeClass}`}>
                        {inv.status}
                      </span>
                    </td>
                    <td className="text-slate-500 dark:text-slate-400">
                      {new Date(inv.expires_at).toLocaleDateString()}
                    </td>
                    <td className="text-right space-x-1.5 whitespace-nowrap">
                      {inv.status !== 'accepted' && (
                        <>
                          <button
                            type="button"
                            disabled={blocked}
                            onClick={() => handleResendInvitation(inv)}
                            className="px-2 py-1 rounded bg-surface-elevated border border-surface-border text-[11px] inline-flex items-center gap-1 disabled:opacity-40"
                          >
                            <RotateCcw className="w-3 h-3" /> Resend
                          </button>
                          {inv.status === 'pending' && (
                            <button
                              type="button"
                              disabled={blocked}
                              onClick={() => handleRevokeInvitation(inv)}
                              className="px-2 py-1 rounded bg-rose-600/90 text-white text-[11px] inline-flex items-center gap-1 disabled:opacity-40"
                            >
                              Revoke
                            </button>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <form
        onSubmit={handleAddMember}
        data-testid="add-member-form"
        className="bg-surface rounded-xl border border-surface-border p-5 space-y-3"
      >
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
          <UserPlus className="w-3.5 h-3.5" /> Add Registered User
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <input
            type="email"
            aria-label="Member email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="registered.user@company.com"
            className="sm:col-span-2 px-3 py-2 rounded-lg bg-surface-elevated border border-surface-border text-xs text-slate-900 dark:text-white"
          />
          <select
            aria-label="Member role"
            value={role}
            onChange={(e) => setRole(e.target.value as OrganizationRole)}
            className="px-3 py-2 rounded-lg bg-surface-elevated border border-surface-border text-xs text-slate-900 dark:text-white"
          >
            {assignableRoles.map((r) => (
              <option key={r} value={r}>
                {ROLE_GUIDANCE[r]?.label || r}
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={busy}
          data-testid="add-member-submit"
          className="px-4 py-2 rounded-lg bg-indigo-600 text-xs font-medium text-white disabled:opacity-50"
        >
          Add Member
        </button>
      </form>

      <div className="bg-surface rounded-xl border border-surface-border p-5 overflow-x-auto">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-3">
          Members ({members.length})
        </h4>
        {loading ? (
          <p className="text-xs text-slate-400">Loading organization members...</p>
        ) : members.length === 0 ? (
          <p className="text-xs text-slate-400">No members found.</p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-surface-border text-slate-500 dark:text-slate-400">
              <tr>
                <th className="py-2">Name</th>
                <th>Email</th>
                <th>Role</th>
                <th className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => {
                const isSelf = m.user_id === currentUserId;
                const adminBlocked = !isOwner && (m.role === 'owner' || m.role === 'admin');
                const rowLocked = busy || isSelf || adminBlocked;
                return (
                  <tr key={m.membership_id} className="border-b border-surface-border/50">
                    <td className="py-2.5 text-slate-900 dark:text-white font-medium">
                      {m.full_name} {isSelf && <span className="text-[10px] text-indigo-400">(You)</span>}
                    </td>
                    <td className="text-slate-600 dark:text-slate-300 font-mono">{m.email}</td>
                    <td>
                      <select
                        aria-label={`Role for ${m.email}`}
                        disabled={rowLocked}
                        value={m.role}
                        onChange={(e) => handleRoleChange(m, e.target.value as OrganizationRole)}
                        className="px-2 py-1 rounded bg-surface-elevated border border-surface-border text-xs text-slate-900 dark:text-white disabled:opacity-50"
                      >
                        {ALL_ROLES.map((r) => (
                          <option
                            key={r}
                            value={r}
                            disabled={!isOwner && !ADMIN_ROLES.includes(r)}
                          >
                            {ROLE_GUIDANCE[r]?.label || r}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="text-right">
                      <button
                        type="button"
                        disabled={rowLocked}
                        aria-label={`Remove ${m.email}`}
                        onClick={() => handleRemove(m)}
                        className="px-2.5 py-1 rounded bg-rose-600/90 text-white text-[11px] inline-flex items-center gap-1 disabled:opacity-40"
                      >
                        <Trash2 className="w-3 h-3" /> Remove
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <RbacPermissionsPanel
        organizationId={organizationId}
        currentUserId={currentUserId}
        currentUserRole={currentUserRole}
        members={members}
      />
    </div>
  );
};
