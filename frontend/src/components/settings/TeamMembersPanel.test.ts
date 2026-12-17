import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { OrganizationService } from '../../services/organizations';
import { TeamMembersPanel } from './TeamMembersPanel';

test('OrganizationService calls membership management endpoints with expected methods', async () => {
  const calls: string[] = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push(`${init?.method || 'GET'} ${String(input)}`);
    return new Response(JSON.stringify([]), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;

  try {
    await OrganizationService.listMembers('org_1');
    await OrganizationService.addMember('org_1', { email: 'viewer@nexus.test', role: 'viewer' });
    await OrganizationService.updateMemberRole('org_1', 42, 'member');
    await OrganizationService.removeMember('org_1', 42);
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.deepEqual(calls, [
    'GET /api/v1/organizations/org_1/members',
    'POST /api/v1/organizations/org_1/members',
    'PATCH /api/v1/organizations/org_1/members/42',
    'DELETE /api/v1/organizations/org_1/members/42',
  ]);
});

test('TeamMembersPanel enforces organization selection and owner/admin permission state', () => {
  const noOrgHtml = renderToStaticMarkup(
    React.createElement(TeamMembersPanel, {
      organizationId: '',
      organizationName: '',
      currentUserId: 'u_1',
      currentUserRole: 'owner',
    })
  );
  assert.match(noOrgHtml, /data-testid="team-org-required"/);

  const viewerHtml = renderToStaticMarkup(
    React.createElement(TeamMembersPanel, {
      organizationId: 'org_1',
      organizationName: 'NEXUS Pilot',
      currentUserId: 'u_2',
      currentUserRole: 'viewer',
    })
  );
  assert.match(viewerHtml, /data-testid="team-permission-denied"/);

  const ownerHtml = renderToStaticMarkup(
    React.createElement(TeamMembersPanel, {
      organizationId: 'org_1',
      organizationName: 'NEXUS Pilot',
      currentUserId: 'u_1',
      currentUserRole: 'owner',
    })
  );
  assert.match(ownerHtml, /data-testid="team-members-panel"/);
  assert.match(ownerHtml, /data-testid="add-member-form"/);
});
