import { apiRequest } from './api';

export interface PermissionSpec {
  code: string;
  domain: string;
  label: string;
  sensitivity: 'standard' | 'sensitive' | 'critical';
}

export interface RoleBlueprint {
  code: string;
  name: string;
  description: string;
  permissions: string[];
}

export interface RoleTemplate {
  id: string;
  organization_id: string;
  code: string;
  name: string;
  description?: string | null;
  permissions: string[];
  is_system: boolean;
  is_active: boolean;
}

export interface EffectivePermissionsResponse {
  user_id: string;
  base_role: string;
  effective_permissions: string[];
  base_permissions: string[];
  assigned_roles: Array<{ id: string; code: string; name: string; permissions: string[] }>;
  allow_overrides: string[];
  deny_overrides: string[];
}

export const RbacApi = {
  getCatalog: (): Promise<{ permissions: PermissionSpec[]; blueprints: RoleBlueprint[] }> =>
    apiRequest('/api/v1/rbac/catalog'),
  listRoles: (orgId: string): Promise<RoleTemplate[]> =>
    apiRequest(`/api/v1/rbac/${orgId}/roles`),
  createRole: (orgId: string, payload: { code: string; name: string; description?: string; permissions: string[] }): Promise<RoleTemplate> =>
    apiRequest(`/api/v1/rbac/${orgId}/roles`, { method: 'POST', body: JSON.stringify(payload) }),
  assignRole: (orgId: string, userId: string, roleTemplateId: string): Promise<Record<string, unknown>> =>
    apiRequest(`/api/v1/rbac/${orgId}/members/${userId}/roles`, {
      method: 'POST',
      body: JSON.stringify({ role_template_id: roleTemplateId }),
    }),
  revokeRole: (orgId: string, userId: string, roleId: string): Promise<{ status: string }> =>
    apiRequest(`/api/v1/rbac/${orgId}/members/${userId}/roles/${roleId}`, { method: 'DELETE' }),
  setOverride: (orgId: string, userId: string, payload: { permission_code: string; effect: 'ALLOW' | 'DENY'; reason?: string }): Promise<Record<string, unknown>> =>
    apiRequest(`/api/v1/rbac/${orgId}/members/${userId}/overrides`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getEffective: (orgId: string, userId: string): Promise<EffectivePermissionsResponse> =>
    apiRequest(`/api/v1/rbac/${orgId}/members/${userId}/effective`),
  getMyEffective: (orgId: string): Promise<EffectivePermissionsResponse> =>
    apiRequest(`/api/v1/rbac/${orgId}/me/effective`),
};
