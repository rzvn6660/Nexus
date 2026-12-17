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
};
