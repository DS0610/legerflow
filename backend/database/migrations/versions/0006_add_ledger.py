"""Add double-entry journals, reconciliation guards and synthetic profiles."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("display_name", sa.String(60), nullable=True))
    op.create_table(
        "journal_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("merchant", sa.String(100), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('FUNDING', 'INCOME', 'EXPENSE', 'TRANSFER', 'OPENING')", name="kind_allowed"
        ),
    )
    op.create_index("ix_journal_entries_occurred_at", "journal_entries", ["occurred_at"])
    op.create_table(
        "postings",
        sa.Column(
            "journal_id",
            sa.Uuid(),
            sa.ForeignKey("journal_entries.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("signed_amount", sa.Numeric(20, 0), nullable=False),
        sa.Column("balance_after", sa.Numeric(20, 0), nullable=False),
        sa.CheckConstraint(
            "signed_amount != 0 AND signed_amount != 'NaN'::numeric", name="amount_valid"
        ),
    )
    op.create_index("ix_postings_account_id", "postings", ["account_id"])
    op.create_table(
        "ledger_requests",
        sa.Column(
            "actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
        ),
        sa.Column("request_key", sa.Uuid(), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column(
            "journal_id",
            sa.Uuid(),
            sa.ForeignKey(
                "journal_entries.id", ondelete="RESTRICT", deferrable=True, initially="DEFERRED"
            ),
        ),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "financial_profiles",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
        ),
        sa.Column("display_name", sa.String(60), nullable=False),
        sa.Column("occupation", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # Preserve pre-ledger balances as explicit opening entries, never reset balances.
    op.execute("""
        INSERT INTO accounts (id, kind, balance, display_name)
        SELECT '6b8901c4-e986-45d4-861a-9087cce3e684'::uuid, 'SYSTEM', -sum(balance),
               '기존 잔액 이관 상대계정'
        FROM accounts HAVING count(*) FILTER (WHERE balance != 0) > 0;
    """)
    op.execute("""
        INSERT INTO journal_entries (id, actor_id, kind, merchant, category, occurred_at)
        SELECT md5('legacy-opening:' || id::text)::uuid, owner_id, 'OPENING',
               '기존 잔액 이관', '기초잔액', now()
        FROM accounts WHERE balance != 0 AND id != '6b8901c4-e986-45d4-861a-9087cce3e684'::uuid;
    """)
    op.execute("""
        INSERT INTO postings (journal_id, account_id, signed_amount, balance_after)
        SELECT md5('legacy-opening:' || id::text)::uuid, id, balance, balance
        FROM accounts WHERE balance != 0 AND id != '6b8901c4-e986-45d4-861a-9087cce3e684'::uuid;
    """)
    op.execute("""
        INSERT INTO postings (journal_id, account_id, signed_amount, balance_after)
        SELECT md5('legacy-opening:' || id::text)::uuid,
               '6b8901c4-e986-45d4-861a-9087cce3e684'::uuid, -balance,
               -sum(balance) OVER (ORDER BY id)
        FROM accounts WHERE balance != 0 AND id != '6b8901c4-e986-45d4-861a-9087cce3e684'::uuid;
    """)
    op.execute("""
        CREATE FUNCTION ledger_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Posted ledger rows are immutable' USING ERRCODE = '23514';
        END $$;
    """)
    for table in ("journal_entries", "postings"):
        op.execute(
            f"CREATE TRIGGER immutable_rows BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION ledger_immutable()"
        )
    op.execute("""
        CREATE FUNCTION ledger_check_journal() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE journal uuid; row_count bigint; total numeric;
        BEGIN
            IF TG_TABLE_NAME = 'journal_entries' THEN journal := NEW.id;
            ELSE journal := NEW.journal_id; END IF;
            SELECT count(*), sum(signed_amount) INTO row_count, total
            FROM postings WHERE journal_id = journal;
            IF row_count != 2 OR total != 0 THEN
                RAISE EXCEPTION 'Journal must contain two balanced postings'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER balanced_journal AFTER INSERT ON journal_entries
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledger_check_journal();
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER balanced_posting AFTER INSERT ON postings
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledger_check_journal();
    """)
    op.execute("""
        CREATE FUNCTION ledger_check_balance() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE target uuid; current_balance numeric; ledger_balance numeric;
        BEGIN
            IF TG_TABLE_NAME = 'accounts' THEN target := NEW.id;
            ELSE target := NEW.account_id; END IF;
            SELECT balance INTO current_balance FROM accounts WHERE id = target;
            SELECT coalesce(sum(signed_amount), 0) INTO ledger_balance
            FROM postings WHERE account_id = target;
            IF current_balance IS DISTINCT FROM ledger_balance THEN
                RAISE EXCEPTION 'Account balance does not match ledger' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER reconciled_account AFTER INSERT OR UPDATE ON accounts
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledger_check_balance();
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER reconciled_posting AFTER INSERT ON postings
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION ledger_check_balance();
    """)


def downgrade() -> None:
    # Removing the accounting history while retaining balances is intentionally blocked.
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM journal_entries)")):
        raise RuntimeError("Ledger contains financial history; downgrade is blocked")
    op.execute("DROP TRIGGER reconciled_account ON accounts")
    op.execute("DROP TRIGGER reconciled_posting ON postings")
    op.execute("DROP TRIGGER balanced_journal ON journal_entries")
    op.execute("DROP TRIGGER balanced_posting ON postings")
    op.execute("DROP TRIGGER immutable_rows ON journal_entries")
    op.execute("DROP TRIGGER immutable_rows ON postings")
    op.execute("DROP FUNCTION ledger_check_balance()")
    op.execute("DROP FUNCTION ledger_check_journal()")
    op.execute("DROP FUNCTION ledger_immutable()")
    op.drop_table("financial_profiles")
    op.drop_table("ledger_requests")
    op.drop_table("postings")
    op.drop_table("journal_entries")
    op.drop_column("accounts", "display_name")
