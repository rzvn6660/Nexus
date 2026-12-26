"""WP-41: Universal CRM & Contract Management schema (10 tenant-scoped tables).

Revision ID: 047_crm_and_contracts
Revises: 046_loans_and_equity
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "047_crm_and_contracts"
down_revision = "046_loans_and_equity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crm_customers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finance_customer_id", sa.Integer(), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_code", sa.String(length=64), nullable=False),
        sa.Column("legal_name", sa.String(length=255), nullable=False),
        sa.Column("trading_name", sa.String(length=255), nullable=True),
        sa.Column("classification", sa.String(length=32), nullable=False, server_default="SMB"),
        sa.Column("lifecycle_status", sa.String(length=24), nullable=False, server_default="PROSPECT"),
        sa.Column("tax_identifier", sa.String(length=64), nullable=True),
        sa.Column("external_reference", sa.String(length=128), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("service_address", sa.Text(), nullable=True),
        sa.Column("city", sa.String(length=128), nullable=True),
        sa.Column("country", sa.String(length=64), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=64), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
        sa.Column("owner_user_id", sa.String(length=64), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "customer_code", name="uq_crm_customers_biz_code"),
        sa.UniqueConstraint("business_id", "email", name="uq_crm_customers_biz_email"),
    )
    for col in ("organization_id", "business_id", "finance_customer_id", "customer_code", "legal_name", "classification", "lifecycle_status", "email", "owner_user_id", "is_archived"):
        op.create_index(f"ix_crm_customers_{col}", "crm_customers", [col])
    op.create_index("ix_crm_customers_biz_lifecycle", "crm_customers", ["business_id", "lifecycle_status"])
    op.create_index("ix_crm_customers_org_biz", "crm_customers", ["organization_id", "business_id"])

    op.create_table(
        "crm_contacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", sa.String(length=36), sa.ForeignKey("crm_customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("job_title", sa.String(length=128), nullable=True),
        sa.Column("contact_role", sa.String(length=32), nullable=False, server_default="GENERAL"),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=64), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "customer_id"):
        op.create_index(f"ix_crm_contacts_{col}", "crm_contacts", [col])
    op.create_index("ix_crm_contacts_cust_primary", "crm_contacts", ["customer_id", "is_primary"])

    op.create_table(
        "crm_leads",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_code", sa.String(length=64), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=False),
        sa.Column("contact_name", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=64), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="WEBSITE"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="NEW"),
        sa.Column("disqualification_reason", sa.String(length=500), nullable=True),
        sa.Column("estimated_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("owner_user_id", sa.String(length=64), nullable=True),
        sa.Column("converted_customer_id", sa.String(length=36), sa.ForeignKey("crm_customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("converted_opportunity_id", sa.String(length=36), nullable=True),
        sa.Column("converted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "lead_code", name="uq_crm_leads_biz_code"),
        sa.CheckConstraint("estimated_value IS NULL OR estimated_value >= 0", name="chk_crm_lead_est_val_non_neg"),
    )
    for col in ("organization_id", "business_id", "lead_code", "company_name", "email", "source", "status", "owner_user_id"):
        op.create_index(f"ix_crm_leads_{col}", "crm_leads", [col])
    op.create_index("ix_crm_leads_biz_status", "crm_leads", ["business_id", "status"])

    op.create_table(
        "crm_opportunities",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("opportunity_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("customer_id", sa.String(length=36), sa.ForeignKey("crm_customers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("primary_contact_id", sa.String(length=36), sa.ForeignKey("crm_contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_lead_id", sa.String(length=36), sa.ForeignKey("crm_leads.id", ondelete="SET NULL"), nullable=True),
        sa.Column("stage", sa.String(length=24), nullable=False, server_default="IDENTIFIED"),
        sa.Column("expected_value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("probability_pct", sa.Numeric(5, 2), nullable=False, server_default="20.00"),
        sa.Column("expected_close_date", sa.Date(), nullable=False),
        sa.Column("owner_user_id", sa.String(length=64), nullable=True),
        sa.Column("loss_reason", sa.String(length=500), nullable=True),
        sa.Column("next_action", sa.String(length=255), nullable=True),
        sa.Column("next_action_date", sa.Date(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "opportunity_code", name="uq_crm_opp_biz_code"),
        sa.CheckConstraint("expected_value >= 0", name="chk_crm_opp_value_non_neg"),
        sa.CheckConstraint("probability_pct >= 0 AND probability_pct <= 100", name="chk_crm_opp_prob_bounds"),
    )
    for col in ("organization_id", "business_id", "opportunity_code", "customer_id", "stage", "expected_close_date", "owner_user_id"):
        op.create_index(f"ix_crm_opportunities_{col}", "crm_opportunities", [col])
    op.create_index("ix_crm_opp_biz_stage_close", "crm_opportunities", ["business_id", "stage", "expected_close_date"])

    op.create_table(
        "crm_activities",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(length=24), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("activity_type", sa.String(length=32), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("is_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    for col in ("organization_id", "business_id", "entity_type", "entity_id"):
        op.create_index(f"ix_crm_activities_{col}", "crm_activities", [col])
    op.create_index("ix_crm_activities_biz_entity", "crm_activities", ["business_id", "entity_type", "entity_id"])

    op.create_table(
        "crm_contract_types",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("default_notice_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "code", name="uq_crm_contract_types_biz_code"),
        sa.CheckConstraint("default_notice_days >= 0", name="chk_crm_ctype_notice_non_neg"),
    )
    for col in ("organization_id", "business_id"):
        op.create_index(f"ix_crm_contract_types_{col}", "crm_contract_types", [col])

    op.create_table(
        "crm_contracts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contract_number", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("contract_type_id", sa.String(length=36), sa.ForeignKey("crm_contract_types.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_id", sa.String(length=36), sa.ForeignKey("crm_customers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("opportunity_id", sa.String(length=36), sa.ForeignKey("crm_opportunities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("counterparty_name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
        sa.Column("contract_value", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("notice_period_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("auto_renew", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("renewal_status", sa.String(length=24), nullable=False, server_default="NONE"),
        sa.Column("payment_terms", sa.String(length=32), nullable=False, server_default="NET_30"),
        sa.Column("terms_summary", sa.Text(), nullable=True),
        sa.Column("obligations_summary", sa.Text(), nullable=True),
        sa.Column("owner_user_id", sa.String(length=64), nullable=True),
        sa.Column("assigned_approver_id", sa.String(length=64), nullable=True),
        sa.Column("current_version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approved_version_number", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_by", sa.String(length=64), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_by", sa.String(length=64), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rejected_by", sa.String(length=64), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=500), nullable=True),
        sa.Column("terminated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("termination_reason", sa.String(length=500), nullable=True),
        sa.Column("renewed_from_contract_id", sa.String(length=36), sa.ForeignKey("crm_contracts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("renewed_to_contract_id", sa.String(length=36), sa.ForeignKey("crm_contracts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "contract_number", name="uq_crm_contracts_biz_num"),
        sa.CheckConstraint("contract_value >= 0", name="chk_crm_contract_val_non_neg"),
        sa.CheckConstraint("end_date >= start_date", name="chk_crm_contract_dates"),
        sa.CheckConstraint("notice_period_days >= 0", name="chk_crm_contract_notice_non_neg"),
    )
    for col in ("organization_id", "business_id", "contract_number", "customer_id", "status", "start_date", "end_date", "owner_user_id"):
        op.create_index(f"ix_crm_contracts_{col}", "crm_contracts", [col])
    op.create_index("ix_crm_contracts_biz_status_end", "crm_contracts", ["business_id", "status", "end_date"])

    op.create_table(
        "crm_contract_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contract_id", sa.String(length=36), sa.ForeignKey("crm_contracts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="DRAFT"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("contract_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("payment_terms", sa.String(length=32), nullable=False),
        sa.Column("terms_summary", sa.Text(), nullable=True),
        sa.Column("obligations_summary", sa.Text(), nullable=True),
        sa.Column("change_summary", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("contract_id", "version_number", name="uq_crm_contract_ver_num"),
    )
    for col in ("organization_id", "business_id", "contract_id"):
        op.create_index(f"ix_crm_contract_versions_{col}", "crm_contract_versions", [col])

    op.create_table(
        "crm_contract_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contract_id", sa.String(length=36), sa.ForeignKey("crm_contracts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("content_type", sa.String(length=128), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("uploaded_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("size_bytes >= 0", name="chk_crm_doc_size_non_neg"),
    )
    for col in ("organization_id", "business_id", "contract_id"):
        op.create_index(f"ix_crm_contract_documents_{col}", "crm_contract_documents", [col])

    op.create_table(
        "crm_contract_milestones",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contract_id", sa.String(length=36), sa.ForeignKey("crm_contracts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("milestone_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="AED"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="PLANNED"),
        sa.Column("linked_invoice_id", sa.String(length=36), sa.ForeignKey("finance_invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("contract_id", "milestone_code", name="uq_crm_milestone_code"),
        sa.CheckConstraint("amount >= 0", name="chk_crm_milestone_amt_non_neg"),
    )
    for col in ("organization_id", "business_id", "contract_id", "due_date", "status", "linked_invoice_id"):
        op.create_index(f"ix_crm_contract_milestones_{col}", "crm_contract_milestones", [col])


def downgrade() -> None:
    op.drop_table("crm_contract_milestones")
    op.drop_table("crm_contract_documents")
    op.drop_table("crm_contract_versions")
    op.drop_table("crm_contracts")
    op.drop_table("crm_contract_types")
    op.drop_table("crm_activities")
    op.drop_table("crm_opportunities")
    op.drop_table("crm_leads")
    op.drop_table("crm_contacts")
    op.drop_table("crm_customers")
