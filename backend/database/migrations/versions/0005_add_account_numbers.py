"""Assign unique numeric account numbers to new and existing accounts."""

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        sa.schema.CreateSequence(
            sa.Sequence(
                "account_number_seq", start=100_000_000_000, maxvalue=999_999_999_999, cycle=False
            )
        )
    )
    # A volatile default also assigns a distinct number to every existing row.
    op.add_column(
        "accounts",
        sa.Column(
            "account_number",
            sa.String(12),
            server_default=sa.text("nextval('account_number_seq')::text"),
            nullable=False,
        ),
    )
    op.create_unique_constraint(op.f("uq_accounts_account_number"), "accounts", ["account_number"])
    op.create_check_constraint(
        op.f("ck_accounts_account_number_digits"), "accounts", "account_number ~ '^[0-9]{12}$'"
    )
    # Retried pre-migration openings must return the assigned number as well.
    op.execute(
        "UPDATE account_openings AS opening "
        "SET response_body = opening.response_body || "
        "jsonb_build_object('account_number', account.account_number) "
        "FROM accounts AS account WHERE opening.account_id = account.id"
    )


def downgrade() -> None:
    op.execute("UPDATE account_openings SET response_body = response_body - 'account_number'")
    op.drop_constraint(op.f("ck_accounts_account_number_digits"), "accounts", type_="check")
    op.drop_constraint(op.f("uq_accounts_account_number"), "accounts", type_="unique")
    op.drop_column("accounts", "account_number")
    op.execute(sa.schema.DropSequence(sa.Sequence("account_number_seq")))
