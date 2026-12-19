import { describe, expect, it } from 'vitest';
import {
  getFinanceOverviewCapabilities,
  resolveActiveTenantRole,
} from './financePermissions';
import { UserProfileResponse } from '../services/auth';

describe('getFinanceOverviewCapabilities', () => {
  it('grants full operational capabilities to owner and admin', () => {
    expect(getFinanceOverviewCapabilities('owner')).toEqual({
      canReadFinance: true,
      canOperateFinance: true,
      canApproveFinance: true,
      isOwner: true,
    });
    expect(getFinanceOverviewCapabilities('admin')).toEqual({
      canReadFinance: true,
      canOperateFinance: true,
      canApproveFinance: true,
      isOwner: false,
    });
  });

  it('keeps viewer read-only so operator POST endpoints are never invoked', () => {
    expect(getFinanceOverviewCapabilities('viewer')).toEqual({
      canReadFinance: true,
      canOperateFinance: false,
      canApproveFinance: false,
      isOwner: false,
    });
    expect(getFinanceOverviewCapabilities('member').canOperateFinance).toBe(false);
    expect(getFinanceOverviewCapabilities('compliance_officer').canOperateFinance).toBe(false);
  });

  it('fails closed when role is missing or unknown', () => {
    expect(getFinanceOverviewCapabilities(null)).toEqual({
      canReadFinance: false,
      canOperateFinance: false,
      canApproveFinance: false,
      isOwner: false,
    });
    expect(getFinanceOverviewCapabilities('unknown').canReadFinance).toBe(false);
  });
});

describe('resolveActiveTenantRole', () => {
  const profile: UserProfileResponse = {
    user: {
      id: 'u1',
      email: 'u1@nexus.test',
      full_name: 'Multi Org User',
      is_active: true,
      is_verified: true,
    },
    tenants: [
      {
        organization_id: 'org_a',
        organization_name: 'Org A',
        organization_slug: 'org-a',
        role: 'owner',
        businesses: [{ id: 'biz_a', name: 'Biz A', status: 'active', onboarding_step: 'DONE' }],
      },
      {
        organization_id: 'org_b',
        organization_name: 'Org B',
        organization_slug: 'org-b',
        role: 'viewer',
        businesses: [{ id: 'biz_b', name: 'Biz B', status: 'active', onboarding_step: 'DONE' }],
      },
    ],
  };

  it('resolves distinct roles when switching between organizations/businesses', () => {
    expect(resolveActiveTenantRole(profile, 'biz_a', 'org_a')).toBe('owner');
    expect(resolveActiveTenantRole(profile, 'biz_b', 'org_b')).toBe('viewer');
    expect(resolveActiveTenantRole(profile, 'missing', 'missing')).toBeNull();
  });
});
