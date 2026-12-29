import { useCallback, useEffect, useState } from 'react';
import { RbacApi } from '../services/rbac';

const permCache = new Map<string, Set<string>>();
const inflightRequests = new Map<string, Promise<Set<string>>>();

export function clearEffectivePermissionCache(organizationId?: string): void {
  if (organizationId) {
    permCache.delete(organizationId);
    inflightRequests.delete(organizationId);
  } else {
    permCache.clear();
    inflightRequests.clear();
  }
}

/**
 * Pure fail-closed permission evaluator (reusable by hooks & unit tests).
 * Never treats loading, error, or missing permission sets as authorized.
 */
export function evaluateEffectivePermission(
  effective: ReadonlySet<string> | null | undefined,
  permissionCode: string,
  options?: { loading?: boolean; error?: string | null; explicitDeny?: ReadonlySet<string> },
): boolean {
  if (!permissionCode || !effective) return false;
  if (options?.loading || options?.error) return false;
  if (options?.explicitDeny?.has(permissionCode)) return false;
  return effective.has(permissionCode);
}

/**
 * Fetches & caches the authenticated user's effective granular RBAC permissions.
 * Display-only helper: backend `require_permission(...)` remains strictly authoritative.
 * Fails closed on missing organizationId, loading, or network/auth error.
 */
export function useEffectivePermissions(organizationId?: string | null) {
  const orgKey = organizationId?.trim() || '';
  const cached = orgKey ? permCache.get(orgKey) : undefined;
  const [permissions, setPermissions] = useState<Set<string>>(() => cached ?? new Set());
  const [loading, setLoading] = useState<boolean>(() => Boolean(orgKey && !cached));
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!orgKey) {
      setPermissions(new Set());
      setLoading(false);
      setError(null);
      return;
    }

    const hit = nonce === 0 ? permCache.get(orgKey) : undefined;
    if (hit) {
      setPermissions(hit);
      setLoading(false);
      setError(null);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);

    let req = inflightRequests.get(orgKey);
    if (!req) {
      req = RbacApi.getMyEffective(orgKey)
        .then((res) => {
          const next = new Set(res.effective_permissions);
          permCache.set(orgKey, next);
          return next;
        })
        .finally(() => {
          inflightRequests.delete(orgKey);
        });
      inflightRequests.set(orgKey, req);
    }

    req
      .then((next) => {
        if (!cancelled) {
          setPermissions(next);
          setError(null);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setPermissions(new Set());
          setError('Unable to verify permissions. Write actions are temporarily disabled.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [orgKey, nonce]);

  const hasPermission = useCallback(
    (code: string) => evaluateEffectivePermission(permissions, code, { loading, error }),
    [permissions, loading, error],
  );

  const hasAnyPermission = useCallback(
    (...codes: string[]) => codes.some((c) => evaluateEffectivePermission(permissions, c, { loading, error })),
    [permissions, loading, error],
  );

  const refresh = useCallback(() => {
    if (orgKey) {
      clearEffectivePermissionCache(orgKey);
      setNonce((n) => n + 1);
    }
  }, [orgKey]);

  return { permissions, hasPermission, hasAnyPermission, loading, error, refresh };
}
