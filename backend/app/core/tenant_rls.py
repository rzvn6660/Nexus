"""WP-53: Transaction-Scoped PostgreSQL Row-Level Security (RLS) Tenant Context.

Design guarantees:
- Single authoritative table inventory shared by migration `056_tenant_rls_policies`
  and runtime verification tests.
- Uses PostgreSQL `set_config('app.tenant_org_id', :org, true)` and
  `set_config('app.tenant_biz_id', :biz, true)` with `is_local=true` so tenant
  state is strictly transaction-scoped and automatically reset on COMMIT/ROLLBACK
  and connection pool return.
- Python `ContextVar` tracks the verified request/worker tenant so SQLAlchemy's
  `after_begin` hook re-applies `SET LOCAL` even across multi-commit handlers,
  while `finally` resets prevent cross-request or background-job context leakage.
- Fails closed: missing/empty context resolves to SQL `NULL`, matching zero rows.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import event, text
from sqlalchemy.orm import Session

# Dual-column tenant tables (`organization_id` AND `business_id`, NOT NULL).
RLS_DUAL_TENANT_TABLES: tuple[str, ...] = (
    "hr_employees",
    "hr_employment_contracts",
    "hr_payroll_periods",
    "hr_payroll_runs",
    "hr_payslips",
    "apv_workflows",
    "apv_instances",
    "apv_decisions",
    "ntf_outbox",
    "ntf_inbox",
    "procurement_purchase_requests",
    "crm_customers",
    "crm_contracts",
    "prj_projects",
    "inv_warehouses",
    "bi_saved_reports",
    "finance_loan_facilities",
    "finance_equity_stakeholders",
)

# Business-scoped tenant tables (`business_id` only).
RLS_BUSINESS_ONLY_TABLES: tuple[str, ...] = (
    "finance_journal_entries",
)

ALL_RLS_TENANT_TABLES: tuple[str, ...] = RLS_DUAL_TENANT_TABLES + RLS_BUSINESS_ONLY_TABLES

_active_tenant_org_var: ContextVar[str | None] = ContextVar("nexus_rls_org_id", default=None)
_active_tenant_biz_var: ContextVar[str | None] = ContextVar("nexus_rls_biz_id", default=None)
_SESSION_ORG_KEY = "nexus_rls_org_id"
_SESSION_BIZ_KEY = "nexus_rls_biz_id"
_hook_installed = False


class TenantContextError(ValueError):
    """Raised when an invalid or empty tenant context is supplied."""


def _validate_tenant_id(value: str | None, label: str) -> str:
    clean = (value or "").strip()
    if not clean or len(clean) > 64 or "\x00" in clean:
        raise TenantContextError(f"Invalid tenant identifier for {label}.")
    return clean


def get_active_tenant_context() -> tuple[str | None, str | None]:
    """Return currently bound `(organization_id, business_id)` for this task/thread."""
    return _active_tenant_org_var.get(), _active_tenant_biz_var.get()


def apply_pg_tenant_context(
    db: Session,
    *,
    organization_id: str | None,
    business_id: str | None,
) -> None:
    """Apply transaction-local PostgreSQL tenant GUCs (`is_local=true`).

    No-op on SQLite (which does not support PostgreSQL RLS or `set_config`).
    Passing `None` explicitly clears the setting to empty string (fail-closed).
    """
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    org_val = "" if organization_id is None else _validate_tenant_id(organization_id, "organization_id")
    biz_val = "" if business_id is None else _validate_tenant_id(business_id, "business_id")
    db.execute(
        text(
            "SELECT set_config('app.tenant_org_id', :org_id, true), "
            "set_config('app.tenant_biz_id', :biz_id, true)"
        ),
        {"org_id": org_val, "biz_id": biz_val},
    )


def install_rls_session_listener() -> None:
    """Install SQLAlchemy `after_begin` listener so multi-commit requests re-apply SET LOCAL."""
    global _hook_installed
    if _hook_installed:
        return

    @event.listens_for(Session, "after_begin")
    def _reapply_tenant_gucs(session: Session, transaction, connection) -> None:  # type: ignore[no-untyped-def]
        if connection.dialect.name != "postgresql":
            return
        org_id = session.info.get(_SESSION_ORG_KEY) if _SESSION_ORG_KEY in session.info else _active_tenant_org_var.get()
        biz_id = session.info.get(_SESSION_BIZ_KEY) if _SESSION_BIZ_KEY in session.info else _active_tenant_biz_var.get()
        if org_id is None and biz_id is None:
            return
        connection.execute(
            text(
                "SELECT set_config('app.tenant_org_id', :org_id, true), "
                "set_config('app.tenant_biz_id', :biz_id, true)"
            ),
            {"org_id": org_id or "", "biz_id": biz_id or ""},
        )

    _hook_installed = True


def bind_request_tenant_context(
    db: Session,
    *,
    organization_id: str,
    business_id: str,
) -> None:
    """Bind verified request tenant context to Session.info, ContextVar, and active PG tx.

    Storing tenant IDs on `db.info` ensures `after_begin` still re-applies `SET LOCAL`
    after `db.commit()` / `db.refresh()` even when FastAPI executes sync dependencies
    and endpoints in separate AnyIO threadpool contexts.
    """
    install_rls_session_listener()
    org_clean = _validate_tenant_id(organization_id, "organization_id")
    biz_clean = _validate_tenant_id(business_id, "business_id")
    db.info[_SESSION_ORG_KEY] = org_clean
    db.info[_SESSION_BIZ_KEY] = biz_clean
    _active_tenant_org_var.set(org_clean)
    _active_tenant_biz_var.set(biz_clean)
    apply_pg_tenant_context(db, organization_id=org_clean, business_id=biz_clean)


def reset_request_tenant_context() -> None:
    """Always clear ContextVar state at end of request/job to prevent context inheritance."""
    _active_tenant_org_var.set(None)
    _active_tenant_biz_var.set(None)


@contextmanager
def tenant_rls_context(
    db: Session,
    *,
    organization_id: str,
    business_id: str,
) -> Generator[None, None, None]:
    """Context manager for background workers, CLI tasks, and isolated tenant operations."""
    install_rls_session_listener()
    org_clean = _validate_tenant_id(organization_id, "organization_id")
    biz_clean = _validate_tenant_id(business_id, "business_id")
    had_org = _SESSION_ORG_KEY in db.info
    had_biz = _SESSION_BIZ_KEY in db.info
    prev_org = db.info.get(_SESSION_ORG_KEY)
    prev_biz = db.info.get(_SESSION_BIZ_KEY)
    db.info[_SESSION_ORG_KEY] = org_clean
    db.info[_SESSION_BIZ_KEY] = biz_clean
    t_org = _active_tenant_org_var.set(org_clean)
    t_biz = _active_tenant_biz_var.set(biz_clean)
    try:
        apply_pg_tenant_context(db, organization_id=org_clean, business_id=biz_clean)
        yield
    finally:
        if had_org:
            db.info[_SESSION_ORG_KEY] = prev_org
        else:
            db.info.pop(_SESSION_ORG_KEY, None)
        if had_biz:
            db.info[_SESSION_BIZ_KEY] = prev_biz
        else:
            db.info.pop(_SESSION_BIZ_KEY, None)
        _active_tenant_org_var.reset(t_org)
        _active_tenant_biz_var.reset(t_biz)
        # If an active PG transaction remains open inside a nested block, restore previous GUC.
        if db.in_transaction():
            apply_pg_tenant_context(
                db,
                organization_id=db.info.get(_SESSION_ORG_KEY) if _SESSION_ORG_KEY in db.info else _active_tenant_org_var.get(),
                business_id=db.info.get(_SESSION_BIZ_KEY) if _SESSION_BIZ_KEY in db.info else _active_tenant_biz_var.get(),
            )
