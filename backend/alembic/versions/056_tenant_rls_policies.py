"""WP-53: PostgreSQL Row-Level Security (RLS) Policies for Core Tenant Tables.

Revision ID: 056_tenant_rls_policies
Revises: 055_inventory_cost_semantics_and_indexes
Create Date: 2026-12-27

Design & Safety:
- No-op on SQLite (PostgreSQL-only feature).
- Enables ROW LEVEL SECURITY (without FORCE) on 19 high-sensitivity tenant tables:
  * Table owner (`nexus_migrator`) retains DDL, migration, and backup maintenance access.
  * Non-owner `NOBYPASSRLS` application role (`nexus_app`) is strictly enforced by RLS.
- Fails closed whenever `app.tenant_biz_id` (and `app.tenant_org_id` on dual-column
  tables) is unset or empty (`NULLIF(..., '')` evaluates to NULL -> zero rows matched).
- Reversible: `downgrade()` cleanly drops all policies and disables RLS.
- NOTE: Staging/production MUST audit background workers and ensure `bind_request_tenant_context`
  / `tenant_rls_context` wraps every tenant query before applying `056`.
"""

from alembic import op

revision = "056_tenant_rls_policies"
down_revision = "055_inventory_cost_semantics_and_indexes"
branch_labels = None
depends_on = None

DUAL_TENANT_TABLES: tuple[str, ...] = (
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

BUSINESS_ONLY_TABLES: tuple[str, ...] = (
    "finance_journal_entries",
)

POLICY_NAME = "nexus_tenant_isolation"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for tbl in DUAL_TENANT_TABLES:
        op.execute(f'ALTER TABLE "{tbl}" ENABLE ROW LEVEL SECURITY;')
        op.execute(f'DROP POLICY IF EXISTS "{POLICY_NAME}" ON "{tbl}";')
        op.execute(
            f'CREATE POLICY "{POLICY_NAME}" ON "{tbl}" '
            "USING ("
            "business_id = NULLIF(current_setting('app.tenant_biz_id', true), '') "
            "AND organization_id = NULLIF(current_setting('app.tenant_org_id', true), '')"
            ") "
            "WITH CHECK ("
            "business_id = NULLIF(current_setting('app.tenant_biz_id', true), '') "
            "AND organization_id = NULLIF(current_setting('app.tenant_org_id', true), '')"
            ");"
        )

    for tbl in BUSINESS_ONLY_TABLES:
        op.execute(f'ALTER TABLE "{tbl}" ENABLE ROW LEVEL SECURITY;')
        op.execute(f'DROP POLICY IF EXISTS "{POLICY_NAME}" ON "{tbl}";')
        op.execute(
            f'CREATE POLICY "{POLICY_NAME}" ON "{tbl}" '
            "USING (business_id = NULLIF(current_setting('app.tenant_biz_id', true), '')) "
            "WITH CHECK (business_id = NULLIF(current_setting('app.tenant_biz_id', true), ''));"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for tbl in DUAL_TENANT_TABLES + BUSINESS_ONLY_TABLES:
        op.execute(f'DROP POLICY IF EXISTS "{POLICY_NAME}" ON "{tbl}";')
        op.execute(f'ALTER TABLE "{tbl}" DISABLE ROW LEVEL SECURITY;')
