export interface TenantBusinessSummary {
  id: string;
  name: string;
  currency?: string;
}

export interface TenantOrganizationSummary<
  TBiz extends TenantBusinessSummary = TenantBusinessSummary,
> {
  organization_id: string;
  organization_name: string;
  role: 'owner' | 'admin' | 'member' | 'viewer' | 'compliance_officer';
  businesses: TBiz[];
}

export interface ResolvedTenantSelection<
  TOrg extends TenantOrganizationSummary<TBiz>,
  TBiz extends TenantBusinessSummary,
> {
  currentOrg: TOrg | undefined;
  activeBiz: TBiz | undefined;
}

/**
 * Resolve the active organization and business workspace from the user's memberships.
 * Business selection is always restricted to businesses belonging to the selected organization.
 */
export function resolveOrganizationAndBusiness<
  TOrg extends TenantOrganizationSummary<TBiz>,
  TBiz extends TenantBusinessSummary,
>(
  tenants: TOrg[] | null | undefined,
  requestedOrgId?: string | null,
  requestedBizId?: string | null,
): ResolvedTenantSelection<TOrg, TBiz> {
  if (!tenants || tenants.length === 0) {
    return { currentOrg: undefined, activeBiz: undefined };
  }

  const cleanOrgId = requestedOrgId?.trim() || '';
  const cleanBizId = requestedBizId?.trim() || '';

  let currentOrg: TOrg | undefined = cleanOrgId
    ? tenants.find((t) => t.organization_id === cleanOrgId)
    : undefined;

  if (!currentOrg && cleanBizId) {
    currentOrg = tenants.find((t) =>
      (t.businesses || []).some((b) => b.id === cleanBizId),
    );
  }

  if (!currentOrg) {
    currentOrg = tenants[0];
  }

  const orgBusinesses = currentOrg.businesses || [];
  const activeBiz =
    (cleanBizId ? orgBusinesses.find((b) => b.id === cleanBizId) : undefined) ||
    orgBusinesses[0];

  return { currentOrg, activeBiz };
}
