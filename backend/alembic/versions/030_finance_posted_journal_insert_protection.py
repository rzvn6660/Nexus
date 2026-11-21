"""Posted Journal Immutability: INSERT Protection and Provenance Tampering Defense (Phase 4A Integrity Closure).

Revision ID: 030_finance_posted_journal_insert_protection
Revises: 029_finance_ledger_db_integrity_triggers
Create Date: 2026-11-20

Implements complete database-level immutability for posted journals:
1. BEFORE INSERT trigger on finance_journal_lines: Rejects inserting lines into an already POSTED or REVERSED entry.
2. Parent reference tampering protection: Blocks updating journal_entry_id to move lines into or out of a POSTED/REVERSED entry.
3. Header provenance immutability: Blocks altering accounting_date, entry_date, currency, source_type, or source_id once POSTED.
4. Preserves legitimate multi-line creation for DRAFT vouchers and within-transaction lifecycle posting.
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "030_finance_posted_journal_insert_protection"
down_revision: Union[str, None] = "029_finance_ledger_db_integrity_triggers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    if dialect_name == "postgresql":
        # 1. Enhanced Line Mutation Prevention: INSERT, UPDATE, and DELETE
        op.execute(
            """
            CREATE OR REPLACE FUNCTION fn_prevent_posted_line_mutation()
            RETURNS TRIGGER AS $$
            DECLARE
                v_status VARCHAR(32);
                v_entry_num VARCHAR(64);
            BEGIN
                -- Case 1: INSERT — Cannot insert new line into a POSTED or REVERSED journal entry
                IF TG_OP = 'INSERT' THEN
                    SELECT status, entry_number INTO v_status, v_entry_num
                    FROM finance_journal_entries
                    WHERE id = NEW.journal_entry_id;

                    IF v_status IN ('POSTED', 'REVERSED') THEN
                        RAISE EXCEPTION 'Cannot insert line into a % journal entry (Entry: %, ID: %)',
                            v_status, v_entry_num, NEW.journal_entry_id
                            USING ERRCODE = '23514';
                    END IF;
                    RETURN NEW;
                END IF;

                -- Case 2: DELETE — Cannot delete line from a POSTED or REVERSED journal entry
                IF TG_OP = 'DELETE' THEN
                    SELECT status, entry_number INTO v_status, v_entry_num
                    FROM finance_journal_entries
                    WHERE id = OLD.journal_entry_id;

                    IF v_status IN ('POSTED', 'REVERSED') THEN
                        RAISE EXCEPTION 'Cannot delete line from a % journal entry (Entry: %, ID: %)',
                            v_status, v_entry_num, OLD.journal_entry_id
                            USING ERRCODE = '23514';
                    END IF;
                    RETURN OLD;
                END IF;

                -- Case 3: UPDATE — Cannot modify lines of a POSTED or REVERSED journal entry
                IF TG_OP = 'UPDATE' THEN
                    -- Check source entry status (OLD)
                    SELECT status, entry_number INTO v_status, v_entry_num
                    FROM finance_journal_entries
                    WHERE id = OLD.journal_entry_id;

                    IF v_status IN ('POSTED', 'REVERSED') THEN
                        RAISE EXCEPTION 'Cannot modify lines of a % journal entry (Entry: %, ID: %)',
                            v_status, v_entry_num, OLD.journal_entry_id
                            USING ERRCODE = '23514';
                    END IF;

                    -- Check target entry status (NEW) if parent entry is being changed
                    IF NEW.journal_entry_id != OLD.journal_entry_id THEN
                        SELECT status, entry_number INTO v_status, v_entry_num
                        FROM finance_journal_entries
                        WHERE id = NEW.journal_entry_id;

                        IF v_status IN ('POSTED', 'REVERSED') THEN
                            RAISE EXCEPTION 'Cannot transfer line into a % journal entry (Entry: %, ID: %)',
                                v_status, v_entry_num, NEW.journal_entry_id
                                USING ERRCODE = '23514';
                        END IF;
                    END IF;

                    RETURN NEW;
                END IF;

                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;

            DROP TRIGGER IF EXISTS trg_prevent_posted_line_mutation ON finance_journal_lines;
            CREATE TRIGGER trg_prevent_posted_line_mutation
            BEFORE INSERT OR UPDATE OR DELETE ON finance_journal_lines
            FOR EACH ROW
            EXECUTE FUNCTION fn_prevent_posted_line_mutation();
            """
        )

        # 2. Enhanced Header Tampering Prevention: Lock all financial, date, and provenance fields once POSTED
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
                        IF NEW.accounting_date != OLD.accounting_date OR NEW.entry_date != OLD.entry_date OR NEW.currency != OLD.currency THEN
                            RAISE EXCEPTION 'Cannot alter dates or currency of % journal entry %',
                                OLD.status, OLD.entry_number
                                USING ERRCODE = '23514';
                        END IF;
                        IF COALESCE(NEW.source_type, '') != COALESCE(OLD.source_type, '') OR COALESCE(NEW.source_id, '') != COALESCE(OLD.source_id, '') THEN
                            RAISE EXCEPTION 'Cannot alter source provenance of % journal entry %',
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
        # SQLite trigger for INSERT protection
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_sqlite_prevent_posted_line_insert
            BEFORE INSERT ON finance_journal_lines
            FOR EACH ROW
            WHEN (SELECT status FROM finance_journal_entries WHERE id = NEW.journal_entry_id) IN ('POSTED', 'REVERSED')
            BEGIN
                SELECT RAISE(FAIL, 'Cannot insert lines into a POSTED or REVERSED journal entry');
            END;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect_name = bind.dialect.name

    if dialect_name == "postgresql":
        # Restore 029 definitions (BEFORE UPDATE OR DELETE)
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
    elif dialect_name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_sqlite_prevent_posted_line_insert;")
