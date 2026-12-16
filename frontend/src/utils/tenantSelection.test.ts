import test from 'node:test';
import assert from 'node:assert/strict';
import {
  resolveOrganizationAndBusiness,
  type TenantOrganizationSummary,
} from './tenantSelection';

const SINGLE_TENANT: TenantOrganizationSummary[] = [
  {
    organization_id: 'org-single',
    organization_name: 'Single Org',
    role: 'owner',
    businesses: [
      { id: 'biz-s1', name: 'Primary Biz', currency: 'AED' },
      { id: 'biz-s2', name: 'Secondary Biz', currency: 'AED' },
    ],
  },
];

const MULTI_TENANTS: TenantOrganizationSummary[] = [
  {
    organization_id: 'org-personal',
    organization_name: 'Personal Org',
    role: 'owner',
    businesses: [{ id: 'biz-p1', name: 'Shared Name', currency: 'USD' }],
  },
  {
    organization_id: 'org-target',
    organization_name: 'Target Org',
    role: 'admin',
    businesses: [
      { id: 'biz-t1', name: 'Shared Name', currency: 'AED' },
      { id: 'biz-t2', name: 'Target Branch 2', currency: 'AED' },
    ],
  },
];

test('Preserves existing single-organization behavior and defaults to first business', () => {
  const res = resolveOrganizationAndBusiness(SINGLE_TENANT, null, null);
  assert.equal(res.currentOrg?.organization_id, 'org-single');
  assert.equal(res.activeBiz?.id, 'biz-s1');

  const resSecond = resolveOrganizationAndBusiness(SINGLE_TENANT, 'org-single', 'biz-s2');
  assert.equal(resSecond.currentOrg?.organization_id, 'org-single');
  assert.equal(resSecond.activeBiz?.id, 'biz-s2');
});

test('Multi-organization user resolves explicitly selected organization instead of tenants[0]', () => {
  const res = resolveOrganizationAndBusiness(MULTI_TENANTS, 'org-target', null);
  assert.equal(res.currentOrg?.organization_id, 'org-target');
  assert.equal(res.currentOrg?.role, 'admin');
  assert.equal(res.activeBiz?.id, 'biz-t1');
  assert.equal(res.activeBiz?.currency, 'AED');
});

test('Infers owning organization when only requestedBizId is provided', () => {
  const res = resolveOrganizationAndBusiness(MULTI_TENANTS, null, 'biz-t2');
  assert.equal(res.currentOrg?.organization_id, 'org-target');
  assert.equal(res.activeBiz?.id, 'biz-t2');
});

test('Switching organization restricts business selection to businesses within the selected organization', () => {
  // User switched to org-target while stale requestedBizId still points to biz-p1 in org-personal
  const res = resolveOrganizationAndBusiness(MULTI_TENANTS, 'org-target', 'biz-p1');
  assert.equal(res.currentOrg?.organization_id, 'org-target');
  assert.equal(res.activeBiz?.id, 'biz-t1');
  assert.notEqual(res.activeBiz?.id, 'biz-p1');
});

test('Handles missing, empty, or invalid selections safely without throwing', () => {
  assert.deepEqual(resolveOrganizationAndBusiness([], 'org-target', 'biz-t1'), {
    currentOrg: undefined,
    activeBiz: undefined,
  });
  assert.deepEqual(resolveOrganizationAndBusiness(null, null, null), {
    currentOrg: undefined,
    activeBiz: undefined,
  });

  const invalidOrg = resolveOrganizationAndBusiness(MULTI_TENANTS, 'org-nonexistent', 'biz-nonexistent');
  assert.equal(invalidOrg.currentOrg?.organization_id, 'org-personal');
  assert.equal(invalidOrg.activeBiz?.id, 'biz-p1');

  const invalidBizInValidOrg = resolveOrganizationAndBusiness(MULTI_TENANTS, 'org-target', 'biz-nonexistent');
  assert.equal(invalidBizInValidOrg.currentOrg?.organization_id, 'org-target');
  assert.equal(invalidBizInValidOrg.activeBiz?.id, 'biz-t1');
});
