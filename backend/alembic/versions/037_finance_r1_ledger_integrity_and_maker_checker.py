"""Finance Brain R1: Cryptographic Ledger Integrity, Audit Immutability & Maker/Checker SoD.

Revision ID: 037_finance_r1_ledger_integrity_and_maker_checker
Revises: 036_persistent_import_approval_nonces
Create Date: 2026-12-01

Implements:
1. 49 schema columns across 14 tables for Maker/Checker attribution, hash_version,
   monotonic chain_sequence / audit_sequence, HMAC-SHA256/Ed25519 signatures, and
   tenant maker_checker_policy.
2. Zero-fabrication historical backfill: created_by remains NULL on pre-037 records;
   hash_version defaults to 1 on legacy entries; chain_sequence backfilled deterministically.
3. PostgreSQL NOT VALID + VALIDATE CHECK constraints for SoD and sequence positivity.
4. PostgreSQL BEFORE UPDATE OR DELETE trigger on finance_audit_events (SQLSTATE 42501).
5. Concurrent partial unique and workflow indexes via autocommit_block().
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "037_finance_r1_ledger_integrity_and_maker_checker"
down_revision: Union[str, None] = "036_persistent_import_approval_nonces"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_columns() -> list[tuple[str, list[sa.Column]]]:
    false_default = sa.text("false")
    return [
        (
            "businesses",
            [
                sa.Column(
                    "maker_checker_policy",
                    sa.String(32),
                    nullable=False,
                    server_default="STRICT_DUAL_CONTROL",
                ),
            ],
        ),
        (
            "finance_journal_entries",
            [
                sa.Column("chain_sequence", sa.BigInteger(), nullable=True),
                sa.Column("hash_version", sa.SmallInteger(), nullable=False, server_default="1"),
                sa.Column("signature_hex", sa.String(128), nullable=True),
                sa.Column("signature_key_id", sa.String(64), nullable=True),
                sa.Column("signature_algorithm", sa.String(32), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_vendor_bills",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("approved_by", sa.String(64), nullable=True),
                sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("rejected_by", sa.String(64), nullable=True),
                sa.Column("rejection_reason", sa.String(500), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_bill_payments",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("authorized_by", sa.String(64), nullable=True),
                sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_supplier_credit_notes",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("approved_by", sa.String(64), nullable=True),
                sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_invoices",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("issued_by", sa.String(64), nullable=True),
                sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_credit_notes",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("approved_by", sa.String(64), nullable=True),
                sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_invoice_payments",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("verified_by", sa.String(64), nullable=True),
                sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_fixed_assets",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("disposed_by", sa.String(64), nullable=True),
                sa.Column("disposed_at", sa.DateTime(timezone=True), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_inventory_movements",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_accounting_periods",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("reopened_by", sa.String(64), nullable=True),
                sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
            ],
        ),
        (
            "finance_budgets",
            [
                sa.Column("created_by", sa.String(64), nullable=True),
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_cfo_decisions",
            [
                sa.Column("is_self_approved", sa.Boolean(), nullable=False, server_default=false_default),
            ],
        ),
        (
            "finance_audit_events",
            [
                sa.Column("audit_sequence", sa.BigInteger(), nullable=True),
                sa.Column("prev_event_hash", sa.String(64), nullable=True),
                sa.Column("event_hash", sa.String(64), nullable=True),
                sa.Column("canonical_payload", sa.JSON(), nullable=True),
            ],
        ),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute("SET LOCAL lock_timeout = '3000ms';")

    # 1. Add columns across all 14 tables (O(1) metadata-only in PG16)
    for table_name, columns in _table_columns():
        for col in columns:
            op.add_column(table_name, col)

    # 2. Safe deterministic backfill for pre-037 posted journal chain_sequence
    if dialect == "postgresql":
        op.execute(
            """
            WITH sequenced AS (
                SELECT id, ROW_NUMBER() OVER (
                    PARTITION BY business_id
                    ORDER BY COALESCE(posted_at, created_at) ASC, id ASC
                ) AS seq
                FROM finance_journal_entries
                WHERE status IN ('POSTED', 'REVERSED')
            )
            UPDATE finance_journal_entries f
            SET chain_sequence = s.seq
            FROM sequenced s
            WHERE f.id = s.id AND f.chain_sequence IS NULL;
            """
        )

        # 3. Check constraints via NOT VALID + VALIDATE CONSTRAINT to minimize lock contention
        constraints = [
            (
                "finance_journal_entries",
                "chk_journal_maker_checker_sod",
                "(status NOT IN ('POSTED', 'REVERSED')) OR created_by IS NULL OR posted_by IS NULL "
                "OR created_by != posted_by OR is_self_approved = TRUE",
            ),
            (
                "finance_vendor_bills",
                "chk_vendor_bill_maker_checker_sod",
                "(status NOT IN ('APPROVED', 'PAID', 'PARTIALLY_PAID')) OR created_by IS NULL OR approved_by IS NULL "
                "OR created_by != approved_by OR is_self_approved = TRUE",
            ),
            (
                "finance_invoices",
                "chk_invoice_maker_checker_sod",
                "(status NOT IN ('ISSUED', 'PAID', 'PARTIALLY_PAID')) OR created_by IS NULL OR issued_by IS NULL "
                "OR created_by != issued_by OR is_self_approved = TRUE",
            ),
            (
                "finance_journal_entries",
                "chk_finance_journal_sequence_positive",
                "(status NOT IN ('POSTED', 'REVERSED')) OR chain_sequence > 0",
            ),
        ]
        for table_name, cname, expr in constraints:
            op.execute(f"ALTER TABLE {table_name} ADD CONSTRAINT {cname} CHECK ({expr}) NOT VALID;")
            op.execute(f"ALTER TABLE {table_name} VALIDATE CONSTRAINT {cname};")

        # 4. Install audit immutability trigger on finance_audit_events (after backfills)
        op.execute(
            """
            CREATE OR REPLACE FUNCTION nexus_prevent_audit_mutation()
            RETURNS trigger
            LANGUAGE plpgsql
            AS $$
            BEGIN
                RAISE EXCEPTION
                    'Audit ledger table "%" is strictly append-only: % operations are prohibited by database policy.',
                    TG_TABLE_NAME,
                    TG_OP
                    USING ERRCODE = '42501';
            END;
            $$;

            DROP TRIGGER IF EXISTS trg_finance_audit_events_immutable ON finance_audit_events;
            CREATE TRIGGER trg_finance_audit_events_immutable
            BEFORE UPDATE OR DELETE ON finance_audit_events
            FOR EACH ROW
            EXECUTE FUNCTION nexus_prevent_audit_mutation();
            """
        )

        # 5. Concurrent partial unique and approval workflow indexes outside txn
        with op.get_context().autocommit_block():
            op.execute(
                "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_finance_journal_chain_sequence "
                "ON finance_journal_entries (business_id, chain_sequence) WHERE chain_sequence IS NOT NULL;"
            )
            op.execute(
                "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_finance_audit_sequence "
                "ON finance_audit_events (business_id, audit_sequence) WHERE audit_sequence IS NOT NULL;"
            )
            op.execute(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_finance_journal_pending_approval "
                "ON finance_journal_entries (business_id, status) WHERE status = 'VALIDATED';"
            )
            op.execute(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_finance_vendor_bills_pending_approval "
                "ON finance_vendor_bills (business_id, status) WHERE status = 'DRAFT';"
            )
            op.execute(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_finance_invoices_pending_issuance "
                "ON finance_invoices (business_id, status) WHERE status = 'DRAFT';"
            )
    else:
        # SQLite fallback for non-PG Alembic runs
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_journal_chain_sequence "
            "ON finance_journal_entries (business_id, chain_sequence) WHERE chain_sequence IS NOT NULL;"
        )
        op.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_audit_sequence "
            "ON finance_audit_events (business_id, audit_sequence) WHERE audit_sequence IS NOT NULL;"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_finance_journal_pending_approval "
            "ON finance_journal_entries (business_id, status) WHERE status = 'VALIDATED';"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_finance_vendor_bills_pending_approval "
            "ON finance_vendor_bills (business_id, status) WHERE status = 'DRAFT';"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_finance_invoices_pending_issuance "
            "ON finance_invoices (business_id, status) WHERE status = 'DRAFT';"
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_finance_audit_events_immutable ON finance_audit_events;")
        op.execute("ALTER TABLE finance_journal_entries DROP CONSTRAINT IF EXISTS chk_finance_journal_sequence_positive;")
        op.execute("ALTER TABLE finance_invoices DROP CONSTRAINT IF EXISTS chk_invoice_maker_checker_sod;")
        op.execute("ALTER TABLE finance_vendor_bills DROP CONSTRAINT IF EXISTS chk_vendor_bill_maker_checker_sod;")
        op.execute("ALTER TABLE finance_journal_entries DROP CONSTRAINT IF EXISTS chk_journal_maker_checker_sod;")

    for idx_name in (
        "ix_finance_invoices_pending_issuance",
        "ix_finance_vendor_bills_pending_approval",
        "ix_finance_journal_pending_approval",
        "uq_finance_audit_sequence",
        "uq_finance_journal_chain_sequence",
    ):
        op.execute(f"DROP INDEX IF EXISTS {idx_name};")

    for table_name, columns in reversed(_table_columns()):
        with op.batch_alter_table(table_name) as batch_op:
            for col in reversed(columns):
                batch_op.drop_column(col.name)
