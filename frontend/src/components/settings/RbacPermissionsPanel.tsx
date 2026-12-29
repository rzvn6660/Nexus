import React, { useCallback, useEffect, useState } from 'react';
import { Shield, Lock, Plus, CheckCircle2, AlertTriangle } from 'lucide-react';
import {
  EffectivePermissionsResponse,
  PermissionSpec,
  RbacApi,
  RoleBlueprint,
  RoleTemplate,
} from '../../services/rbac';
import { OrganizationMember } from '../../services/organizations';

interface RbacPermissionsPanelProps {
  organizationId: string;
  currentUserId: string;
  currentUserRole: string;
  members: OrganizationMember[];
}

export const RbacPermissionsPanel: React.FC<RbacPermissionsPanelProps> = ({
  organizationId,
  currentUserId,
  currentUserRole,
  members,
}) => {
  const [permissions, setPermissions] = useState<PermissionSpec[]>([]);
  const [blueprints, setBlueprints] = useState<RoleBlueprint[]>([]);
  const [roles, setRoles] = useState<RoleTemplate[]>([]);
  const [selectedUserId, setSelectedUserId] = useState('');
  const [effective, setEffective] = useState<EffectivePermissionsResponse | null>(null);
  const [newCode, setNewCode] = useState('');
  const [newName, setNewName] = useState('');
  const [selectedPerms, setSelectedPerms] = useState<string[]>([]);
  const [ovPerm, setOvPerm] = useState('');
  const [ovEffect, setOvEffect] = useState<'ALLOW' | 'DENY'>('DENY');
  const [ovReason, setOvReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canManageRoles = currentUserRole === 'owner';

  const loadData = useCallback(async () => {
    if (!organizationId) return;
    try {
      const [cat, roleList] = await Promise.all([
        RbacApi.getCatalog(),
        RbacApi.listRoles(organizationId).catch(() => []),
      ]);
      setPermissions(cat.permissions);
      setBlueprints(cat.blueprints);
      setRoles(roleList);
      if (!ovPerm && cat.permissions.length > 0) setOvPerm(cat.permissions[0].code);
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to load RBAC catalog.');
    }
  }, [organizationId, ovPerm]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (!organizationId || !selectedUserId) {
      setEffective(null);
      return;
    }
    RbacApi.getEffective(organizationId, selectedUserId)
      .then(setEffective)
      .catch((err: any) => setError(err?.data?.detail || err?.message || 'Unable to load effective permissions.'));
  }, [organizationId, selectedUserId]);

  const togglePerm = (code: string) => {
    setSelectedPerms((prev) => (prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]));
  };

  const applyBlueprint = (bp: RoleBlueprint) => {
    setNewCode(bp.code);
    setNewName(bp.name);
    setSelectedPerms([...bp.permissions]);
  };

  const handleCreateRole = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await RbacApi.createRole(organizationId, {
        code: newCode.trim(),
        name: newName.trim(),
        permissions: selectedPerms,
      });
      setNotice(`Created role template '${newCode.trim()}' (${selectedPerms.length} permissions).`);
      setNewCode('');
      setNewName('');
      setSelectedPerms([]);
      await loadData();
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to create role template.');
    }
  };

  const handleSetOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedUserId || !ovPerm) return;
    setError(null);
    setNotice(null);
    try {
      await RbacApi.setOverride(organizationId, selectedUserId, {
        permission_code: ovPerm,
        effect: ovEffect,
        reason: ovReason.trim() || undefined,
      });
      setNotice(`Applied ${ovEffect} override for ${ovPerm}.`);
      setOvReason('');
      setEffective(await RbacApi.getEffective(organizationId, selectedUserId));
    } catch (err: any) {
      setError(err?.data?.detail || err?.message || 'Failed to apply override.');
    }
  };

  return (
    <div data-testid="rbac-permissions-panel" className="mt-6 rounded-xl border border-surface-border bg-surface p-5 space-y-4">
      <div className="flex items-center gap-2">
        <Shield className="h-4 w-4 text-cyan-400" />
        <h4 className="text-sm font-semibold text-slate-100">Granular RBAC &amp; Separation of Duties</h4>
      </div>
      <p className="text-xs text-slate-400">
        Least-privilege custom role templates and explicit ALLOW/DENY overrides. Explicit DENY always wins. Self-assignment is blocked.
      </p>

      {error && (
        <div role="alert" className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" /> {error}
        </div>
      )}
      {notice && (
        <div role="status" className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3 py-2 text-xs text-emerald-200">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" /> {notice}
        </div>
      )}

      {!canManageRoles && (
        <div className="flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-xs text-amber-200">
          <Lock className="h-3.5 w-3.5 shrink-0" /> Managing custom roles and overrides requires <code>iam.roles.manage</code> (Owner).
        </div>
      )}

      {canManageRoles && (
        <form onSubmit={handleCreateRole} className="space-y-3 rounded-lg border border-surface-border p-3">
          <div className="text-xs font-semibold text-slate-200">Create Custom Role Template</div>
          <div className="flex flex-wrap gap-1.5">
            {blueprints.map((bp) => (
              <button
                key={bp.code}
                type="button"
                onClick={() => applyBlueprint(bp)}
                className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300 hover:bg-cyan-500/20"
              >
                Use: {bp.name}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input required aria-label="Role template code" placeholder="code (e.g. sales_rep)" value={newCode} onChange={(e) => setNewCode(e.target.value)} className="rounded border border-surface-border bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100" />
            <input required aria-label="Role template name" placeholder="Display name" value={newName} onChange={(e) => setNewName(e.target.value)} className="rounded border border-surface-border bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100" />
            <button type="submit" className="inline-flex items-center justify-center gap-1 rounded bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white">
              <Plus className="h-3.5 w-3.5" /> Save Role ({selectedPerms.length})
            </button>
          </div>
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3 max-h-48 overflow-y-auto pt-1">
            {permissions.map((p) => (
              <label key={p.code} className="flex items-center gap-1.5 text-[11px] text-slate-300">
                <input type="checkbox" checked={selectedPerms.includes(p.code)} onChange={() => togglePerm(p.code)} />
                <span className="font-mono">{p.code}</span>
              </label>
            ))}
          </div>
        </form>
      )}

      <div className="space-y-2 rounded-lg border border-surface-border p-3">
        <div className="text-xs font-semibold text-slate-200">Effective Permissions Inspector</div>
        <select
          aria-label="Select member to inspect effective permissions"
          value={selectedUserId}
          onChange={(e) => setSelectedUserId(e.target.value)}
          className="w-full rounded border border-surface-border bg-slate-900/60 px-2.5 py-1.5 text-xs text-slate-100"
        >
          <option value="">Select member...</option>
          {members.map((m) => (
            <option key={m.user_id} value={m.user_id}>
              {m.email} ({m.role})
            </option>
          ))}
        </select>

        {effective && (
          <div className="space-y-2 pt-2 text-[11px]">
            <div className="text-slate-300">
              Base role: <span className="font-mono text-cyan-300">{effective.base_role}</span> · Effective count:{' '}
              <span className="font-semibold text-emerald-300">{effective.effective_permissions.length}</span>
            </div>
            <div className="flex flex-wrap gap-1">
              {effective.effective_permissions.map((code) => (
                <span key={code} className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] text-emerald-200">
                  {code}
                </span>
              ))}
            </div>
            {effective.deny_overrides.length > 0 && (
              <div className="text-rose-300">
                Explicit DENY: <span className="font-mono">{effective.deny_overrides.join(', ')}</span>
              </div>
            )}
          </div>
        )}

        {canManageRoles && selectedUserId && selectedUserId !== currentUserId && (
          <form onSubmit={handleSetOverride} className="grid grid-cols-1 gap-2 pt-2 border-t border-surface-border sm:grid-cols-4">
            <select aria-label="Override permission code" value={ovPerm} onChange={(e) => setOvPerm(e.target.value)} className="rounded border border-surface-border bg-slate-900/60 px-2 py-1 text-xs text-slate-100">
              {permissions.map((p) => (
                <option key={p.code} value={p.code}>{p.code}</option>
              ))}
            </select>
            <select aria-label="Override effect" value={ovEffect} onChange={(e) => setOvEffect(e.target.value as 'ALLOW' | 'DENY')} className="rounded border border-surface-border bg-slate-900/60 px-2 py-1 text-xs text-slate-100">
              <option value="DENY">DENY (Wins)</option>
              <option value="ALLOW">ALLOW</option>
            </select>
            <input aria-label="Override reason" placeholder="Reason (audit)" value={ovReason} onChange={(e) => setOvReason(e.target.value)} className="rounded border border-surface-border bg-slate-900/60 px-2 py-1 text-xs text-slate-100" />
            <button type="submit" className="rounded bg-slate-700 px-2 py-1 text-xs font-semibold text-white">Apply Override</button>
          </form>
        )}
      </div>

      {roles.length > 0 && (
        <div className="space-y-1.5 text-xs">
          <div className="font-semibold text-slate-200">Custom Organization Roles ({roles.length})</div>
          {roles.map((r) => (
            <div key={r.id} className="flex items-center justify-between rounded border border-surface-border px-2.5 py-1.5">
              <div>
                <span className="font-mono text-cyan-300">{r.code}</span> — {r.name}{' '}
                <span className="text-[11px] text-slate-400">({r.permissions.length} perms)</span>
              </div>
              {canManageRoles && selectedUserId && selectedUserId !== currentUserId && (
                <button
                  type="button"
                  onClick={async () => {
                    setError(null);
                    try {
                      await RbacApi.assignRole(organizationId, selectedUserId, r.id);
                      setNotice(`Assigned '${r.code}'.`);
                      setEffective(await RbacApi.getEffective(organizationId, selectedUserId));
                    } catch (err: any) {
                      setError(err?.data?.detail || err?.message || 'Failed to assign role.');
                    }
                  }}
                  className="rounded bg-cyan-700/80 px-2 py-0.5 text-[11px] text-white"
                >
                  Assign to Selected
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
