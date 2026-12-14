/**
 * Centralized active-business selection utilities.
 *
 * Security & tenant isolation note:
 * localStorage only records the operator's currently selected workspace ID for UX
 * and X-Business-ID header routing. The backend remains the sole authority for
 * verifying organization/business authorization.
 *
 * Never fall back to hardcoded pilot or demo business IDs.
 */

export const ACTIVE_BUSINESS_STORAGE_KEY = 'nexus_business_id';

export function getActiveBusinessId(explicitBusinessId?: string | null): string {
  const explicit = explicitBusinessId?.trim();
  if (explicit) {
    return explicit;
  }
  if (typeof window === 'undefined') {
    return '';
  }
  const stored = window.localStorage.getItem(ACTIVE_BUSINESS_STORAGE_KEY)?.trim();
  return stored || '';
}

export function requireActiveBusinessId(explicitBusinessId?: string | null): string {
  const businessId = getActiveBusinessId(explicitBusinessId);
  if (!businessId) {
    throw new Error('No active business selected. Please select a business workspace first.');
  }
  return businessId;
}
