"""Database-Level Journal Balancing and Integrity Triggers (Phase 4A Verification Gate).

Revision ID: 029_finance_ledger_db_integrity_triggers
Revises: 028_finance_core_ledger
Create Date: 2026-11-20

Implements database-level accounting integrity controls for PostgreSQL:
1. Header balance equality constraint: (status NOT IN ('POSTED', 'REVERSED')) OR (total_debit = total_credit AND total_debit > 0)
2. Partial unique index on (business_id, source_type, source_id) WHERE source_id IS NOT NULL for concurrent posting idempotency
3. Deferred constraint trigger enforcing at COMMIT that POSTED entries have >= 2 lines, debits == credits > 0, and match header totals
4. Trigger preventing UPDATE or DELETE of lines belonging to POSTED or REVERSED entries
5. Trigger preventing DELETE of POSTED entries, preventing status reversion (POSTED -> DRAFT), and preventing alteration of posted totals
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "029_finance_ledger_db_integrity_triggers"
down_revision: Union[str, None] = "028_finance_core_ledger"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    # 1. Partial Unique Index on (business_id, source_type, source_id) for non-null source_id
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_finance_journal_source
        ON finance_journal_entries (business_id, source_type, source_id)
        WHERE source_id IS NOT NULL;
        """
    )

    if dialect_name == "postgresql":
        # 2. Check Constraint on Journal Entry Balance Equality
        op.create_check_constraint(
            "chk_journal_posted_balance_equality",
            "finance_journal_entries",
            "(status NOT IN ('POSTED', 'REVERSED')) OR (total_debit = total_credit AND total_debit > 0)",
        )

        # 3. Deferred Constraint Trigger: Line count, mathematical line balance, and header total reconciliation
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_verify_journal_posted_balance()
            RETURNS TRIGGER AS $$
            DECLARE
                v_line_count INT;
                v_sum_debit NUMERIC(18, 4);
                v_sum_credit NUMERIC(18, 4);
            BEGIN
                IF NEW.status IN ('POSTED', 'REVERSED') THEN
                    SELECT COUNT(*), COALESCE(SUM(debit_amount), 0), COALESCE(SUM(credit_amount), 0)
                    INTO v_line_count, v_sum_debit, v_sum_credit
                    FROM finance_journal_lines
                    WHERE journal_entry_id = NEW.id;

                    IF v_line_count < 2 THEN
                        RAISE EXCEPTION 'POSTED journal entry % (ID: %) must have at least 2 lines, found %',
                            NEW.entry_number, NEW.id, v_line_count
                            USING ERRCODE = '23514';
                    END IF;

                    IF v_sum_debit != v_sum_credit OR v_sum_debit <= 0 THEN
                        RAISE EXCEPTION 'POSTED journal entry % (ID: %) lines are unbalanced: debits=%, credits=%',
                            NEW.entry_number, NEW.id, v_sum_debit, v_sum_credit
                            USING ERRCODE = '23514';
                    END IF;

                    IF NEW.total_debit != v_sum_debit OR NEW.total_credit != v_sum_credit THEN
                        RAISE EXCEPTION 'POSTED journal entry % (ID: %) header totals (Dr=%, Cr=%) do not match line sums (Dr=%, Cr=%)',
                            NEW.entry_number, NEW.id, NEW.total_debit, NEW.total_credit, v_sum_debit, v_sum_credit
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            DROP TRIGGER IF EXISTS trg_verify_journal_posted_balance ON finance_journal_entries;
            CREATE CONSTRAINT TRIGGER trg_verify_journal_posted_balance
            AFTER INSERT OR UPDATE ON finance_journal_entries
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW
            EXECUTE FUNCTION fn_verify_journal_posted_balance();
            """
        )

        # 4. Trigger: Prevent line mutation or deletion for POSTED / REVERSED entries
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_prevent_posted_line_mutation()
            RETURNS TRIGGER AS $$
            DECLARE
                v_status VARCHAR(32);
                v_entry_num VARCHAR(64);
                v_entry_id VARCHAR(36);
            BEGIN
                v_entry_id := COALESCE(OLD.journal_entry_id, NEW.journal_entry_id);
                SELECT status, entry_number INTO v_status, v_entry_num
                FROM finance_journal_entries
                WHERE id = v_entry_id;

                IF v_status IN ('POSTED', 'REVERSED') THEN
                    RAISE EXCEPTION 'Cannot modify or delete lines of a % journal entry (Entry: %, ID: %)',
                        v_status, v_entry_num, v_entry_id
                        USING ERRCODE = '23514';
                END IF;
                RETURN COALESCE(NEW, OLD);
            END;
            $$ LANGUAGE plpgsql;

            DROP TRIGGER IF EXISTS trg_prevent_posted_line_mutation ON finance_journal_lines;
            CREATE TRIGGER trg_prevent_posted_line_mutation
            BEFORE UPDATE OR DELETE ON finance_journal_lines
            FOR EACH ROW
            EXECUTE FUNCTION fn_prevent_posted_line_mutation();
            """
        )

        # 5. Trigger: Prevent entry deletion, status reversion, or total tampering for POSTED / REVERSED entries
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_prevent_posted_entry_tampering()
            RETURNS TRIGGER AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    IF OLD.status IN ('POSTED', 'REVERSED') THEN
                        RAISE EXCEPTION 'Cannot delete a % journal entry (Entry: %, ID: %)',
                            OLD.status, OLD.entry_number, OLD.id
                            USING ERRCODE = '23514';
                    END IF;
                    RETURN OLD;
                END IF;

                IF TG_OP = 'UPDATE' THEN
                    IF OLD.status = 'POSTED' AND NEW.status NOT IN ('POSTED', 'REVERSED') THEN
                        RAISE EXCEPTION 'Cannot revert status of POSTED journal entry % to %',
                            OLD.entry_number, NEW.status
                            USING ERRCODE = '23514';
                    END IF;

                    IF OLD.status = 'REVERSED' AND NEW.status != 'REVERSED' THEN
                        RAISE EXCEPTION 'Cannot change status of REVERSED journal entry %',
                            OLD.entry_number
                            USING ERRCODE = '23514';
                    END IF;

                    IF OLD.status IN ('POSTED', 'REVERSED') THEN
                        IF NEW.total_debit != OLD.total_debit OR NEW.total_credit != OLD.total_credit THEN
                            RAISE EXCEPTION 'Cannot alter financial totals of % journal entry %',
                                OLD.status, OLD.entry_number
                                USING ERRCODE = '23514';
                        END IF;
                        IF NEW.entry_number != OLD.entry_number OR NEW.business_id != OLD.business_id THEN
                            RAISE EXCEPTION 'Cannot alter core identifiers of % journal entry %',
                                OLD.status, OLD.entry_number
                                USING ERRCODE = '23514';
                        END IF;
                    END IF;
                    RETURN NEW;
                END IF;

                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            DROP TRIGGER IF EXISTS trg_prevent_posted_entry_tampering ON finance_journal_entries;
            CREATE TRIGGER trg_prevent_posted_entry_tampering
            BEFORE UPDATE OR DELETE ON finance_journal_entries
            FOR EACH ROW
            EXECUTE FUNCTION fn_prevent_posted_entry_tampering();
            """
        )

    elif dialect_name == "sqlite":
        # SQLite dialect support for local testing
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sqlite_prevent_posted_line_update
            BEFORE UPDATE ON finance_journal_lines
            FOR EACH ROW
            WHEN (SELECT status FROM finance_journal_entries WHERE id = OLD.journal_entry_id) IN ('POSTED', 'REVERSED')
            BEGIN
                SELECT RAISE(FAIL, 'Cannot modify lines of a POSTED or REVERSED journal entry');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sqlite_prevent_posted_line_delete
            BEFORE DELETE ON finance_journal_lines
            FOR EACH ROW
            WHEN (SELECT status FROM finance_journal_entries WHERE id = OLD.journal_entry_id) IN ('POSTED', 'REVERSED')
            BEGIN
                SELECT RAISE(FAIL, 'Cannot delete lines of a POSTED or REVERSED journal entry');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sqlite_prevent_posted_entry_delete
            BEFORE DELETE ON finance_journal_entries
            FOR EACH ROW
            WHEN OLD.status IN ('POSTED', 'REVERSED')
            BEGIN
                SELECT RAISE(FAIL, 'Cannot delete a POSTED or REVERSED journal entry');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sqlite_prevent_posted_entry_status_revert
            BEFORE UPDATE OF status ON finance_journal_entries
            FOR EACH ROW
            WHEN OLD.status = 'POSTED' AND NEW.status NOT IN ('POSTED', 'REVERSED')
            BEGIN
                SELECT RAISE(FAIL, 'Cannot change status of POSTED journal entry');
            END;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    if dialect_name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_verify_journal_posted_balance ON finance_journal_entries;")
        op.execute("DROP FUNCTION IF EXISTS fn_verify_journal_posted_balance();")
        op.execute("DROP TRIGGER IF EXISTS trg_prevent_posted_line_mutation ON finance_journal_lines;")
        op.execute("DROP FUNCTION IF EXISTS fn_prevent_posted_line_mutation();")
        op.execute("DROP TRIGGER IF EXISTS trg_prevent_posted_entry_tampering ON finance_journal_entries;")
        op.execute("DROP FUNCTION IF EXISTS fn_prevent_posted_entry_tampering();")
        op.drop_constraint("chk_journal_posted_balance_equality", "finance_journal_entries", type_="check")
        op.drop_index("uq_finance_journal_source", table_name="finance_journal_entries")
    elif dialect_name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_sqlite_prevent_posted_line_update;")
        op.execute("DROP TRIGGER IF EXISTS trg_sqlite_prevent_posted_line_delete;")
        op.execute("DROP TRIGGER IF EXISTS trg_sqlite_prevent_posted_entry_delete;")
        op.execute("DROP TRIGGER IF EXISTS trg_sqlite_prevent_posted_entry_status_revert;")
        op.drop_index("uq_finance_journal_source", table_name="finance_journal_entries")
