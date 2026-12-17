"""Give unnamed customer accounts an initial, editable display name."""

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE accounts SET display_name = '나의 통장 · ' || right(account_number, 4) "
        "WHERE kind = 'CUSTOMER' AND (display_name IS NULL OR btrim(display_name) = '')"
    )


def downgrade() -> None:
    # Names may have been edited after migration; retain user content on downgrade.
    pass
