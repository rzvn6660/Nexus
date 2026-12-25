import { apiRequest } from './api';

export type OrganizationRole = 'owner' | 'admin' | 'member' | 'viewer' | 'compliance_officer';

export interface OrganizationMember {
  membership_id: number;
  organization_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: OrganizationRole;
  is_active: boolean;
  created_at?: string | null;
}

export interface OrganizationInvitation {
  id: string;
  organization_id: string;
  email: string;
  role: OrganizationRole;
  status: 'pending' | 'accepted' | 'expired' | 'revoked';
  expires_at: string;
  accepted_at?: string | null;
  revoked_at?: string | null;
  created_at?: string | null;
}

export const OrganizationService = {
  async listMembers(organizationId: string): Promise<OrganizationMember[]> {
    return apiRequest<OrganizationMember[]>(`/api/v1/organizations/${organizationId}/members`);
  },

  async addMember(
    organizationId: string,
    payload: { email: string; role: OrganizationRole }
  ): Promise<OrganizationMember> {
    return apiRequest<OrganizationMember>(`/api/v1/organizations/${organizationId}/members`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async updateMemberRole(
    organizationId: string,
    membershipId: number,
    role: OrganizationRole
  ): Promise<OrganizationMember> {
    return apiRequest<OrganizationMember>(
      `/api/v1/organizations/${organizationId}/members/${membershipId}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ role }),
      }
    );
  },

  async removeMember(
    organizationId: string,
    membershipId: number
  ): Promise<{ removed: boolean; membership_id: number; user_id: string }> {
    return apiRequest<{ removed: boolean; membership_id: number; user_id: string }>(
      `/api/v1/organizations/${organizationId}/members/${membershipId}`,
      { method: 'DELETE' }
    );
  },

  async listInvitations(organizationId: string): Promise<OrganizationInvitation[]> {
    return apiRequest<OrganizationInvitation[]>(`/api/v1/organizations/${organizationId}/invitations`);
  },

  async createInvitation(
    organizationId: string,
    payload: { email: string; role: OrganizationRole }
  ): Promise<OrganizationInvitation> {
    return apiRequest<OrganizationInvitation>(`/api/v1/organizations/${organizationId}/invitations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async resendInvitation(
    organizationId: string,
    invitationId: string
  ): Promise<OrganizationInvitation> {
    return apiRequest<OrganizationInvitation>(
      `/api/v1/organizations/${organizationId}/invitations/${invitationId}/resend`,
      { method: 'POST' }
    );
  },

  async revokeInvitation(
    organizationId: string,
    invitationId: string
  ): Promise<OrganizationInvitation> {
    return apiRequest<OrganizationInvitation>(
      `/api/v1/organizations/${organizationId}/invitations/${invitationId}/revoke`,
      { method: 'POST' }
    );
  },

  async acceptInvitation(token: string): Promise<{
    accepted: boolean;
    organization_id: string;
    membership_id: number;
    role: OrganizationRole;
  }> {
    return apiRequest('/api/v1/organizations/invitations/accept', {
      method: 'POST',
      body: JSON.stringify({ token }),
    });
  },
};
