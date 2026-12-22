export type OrganizationRoleKey =
  | 'owner'
  | 'admin'
  | 'member'
  | 'viewer'
  | 'compliance_officer';

export interface RoleGuidanceItem {
  role: OrganizationRoleKey;
  label: string;
  makerCheckerScope: string;
  summary: string;
  canReadFinance: boolean;
  canOperateFinance: boolean;
  canApproveFinance: boolean;
  isOwner: boolean;
  canManageTeam: boolean;
}

/**
 * Aligned strictly with backend/app/core/auth.py:
 * - FINANCE_OPERATION_ROLES = ('owner', 'admin')
 * - FINANCE_APPROVAL_ROLES = ('owner', 'admin')
 * - FINANCE_OWNER_ROLES = ('owner',)
 * - Read-only finance roles: member, viewer, compliance_officer
 */
export const ROLE_GUIDANCE: Record<OrganizationRoleKey, RoleGuidanceItem> = {
  owner: {
    role: 'owner',
    label: 'Owner',
    makerCheckerScope: 'Maker / Checker + Owner Governance',
    summary:
      'Full organization access, team/role management, finance operations, approvals, and owner-only governance actions (e.g., period reopen). Cannot approve own Maker submissions.',
    canReadFinance: true,
    canOperateFinance: true,
    canApproveFinance: true,
    isOwner: true,
    canManageTeam: true,
  },
  admin: {
    role: 'admin',
    label: 'Admin',
    makerCheckerScope: 'Maker / Checker Operator',
    summary:
      'Manages member roles (except owner/admin), creates and operates finance records, and approves independent Maker submissions. Owner-only actions remain blocked.',
    canReadFinance: true,
    canOperateFinance: true,
    canApproveFinance: true,
    isOwner: false,
    canManageTeam: true,
  },
  member: {
    role: 'member',
    label: 'Member',
    makerCheckerScope: 'Read-Only (Finance)',
    summary:
      'Standard workspace member. Finance module access is read-only; cannot create, edit, approve, or post accounting records.',
    canReadFinance: true,
    canOperateFinance: false,
    canApproveFinance: false,
    isOwner: false,
    canManageTeam: false,
  },
  viewer: {
    role: 'viewer',
    label: 'Viewer',
    makerCheckerScope: 'Read-Only (Audit / Observer)',
    summary:
      'Read-only access to permitted finance views and reports. All mutation, approval, posting, and team management actions are blocked.',
    canReadFinance: true,
    canOperateFinance: false,
    canApproveFinance: false,
    isOwner: false,
    canManageTeam: false,
  },
  compliance_officer: {
    role: 'compliance_officer',
    label: 'Compliance Officer',
    makerCheckerScope: 'Read-Only (Oversight)',
    summary:
      'Read-only finance oversight for control checks, lineage, and audit review. Cannot mutate, approve, or post accounting records.',
    canReadFinance: true,
    canOperateFinance: false,
    canApproveFinance: false,
    isOwner: false,
    canManageTeam: false,
  },
};

export const MAKER_CHECKER_GUIDANCE =
  'Maker/Checker separation is enforced independently of role: the Owner or Admin who creates or submits an accounting record (Maker) cannot approve, verify, or authorize that same record (Checker). Assign at least two separate Owner/Admin users to complete approvals.';
