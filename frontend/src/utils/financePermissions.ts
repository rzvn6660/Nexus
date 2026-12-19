import { UserProfileResponse } from '../services/auth';

export interface FinanceOverviewCapabilities {
  canReadFinance: boolean;
  canOperateFinance: boolean;
  canApproveFinance: boolean;
  isOwner: boolean;
}

const READ_ROLES = new Set(['owner', 'admin', 'member', 'viewer', 'compliance_officer']);
const OPERATION_ROLES = new Set(['owner', 'admin']);
const APPROVAL_ROLES = new Set(['owner', 'admin']);

export function getFinanceOverviewCapabilities(
  role?: string | null
): FinanceOverviewCapabilities {
  const normalized = (role || '').trim().toLowerCase();
  return {
    canReadFinance: READ_ROLES.has(normalized),
    canOperateFinance: OPERATION_ROLES.has(normalized),
    canApproveFinance: APPROVAL_ROLES.has(normalized),
    isOwner: normalized === 'owner',
  };
}

export function resolveActiveTenantRole(
  profile: UserProfileResponse | null | undefined,
  businessId?: string | null,
  activeOrgId?: string | null
): string | null {
  const tenants = profile?.tenants || [];
  if (tenants.length === 0) return null;

  if (businessId) {
    const byBiz = tenants.find((t) =>
      (t.businesses || []).some((b) => b.id === businessId)
    );
    if (byBiz?.role) return byBiz.role;
  }

  if (activeOrgId) {
    const byOrg = tenants.find((t) => t.organization_id === activeOrgId);
    if (byOrg?.role) return byOrg.role;
  }

  return null;
}
