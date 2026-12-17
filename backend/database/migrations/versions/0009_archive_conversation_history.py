"""Keep the latest ten conversation archives per owner, including original exchanges."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "chat_summaries",
        sa.Column(
            "exchanges", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
    )
    op.add_column("chat_summaries", sa.Column("summary_model", sa.String(100), nullable=True))
    # The requested count cap also applies to previously archived summaries.
    op.execute(
        sa.text("""
        DELETE FROM chat_summaries AS archived
        USING (
            SELECT user_id, conversation_id,
                   row_number() OVER (
                       PARTITION BY user_id ORDER BY ended_at DESC, conversation_id DESC
                   ) AS position
            FROM chat_summaries
        ) AS ranked
        WHERE archived.user_id = ranked.user_id
          AND archived.conversation_id = ranked.conversation_id
          AND ranked.position > 10
    """)
    )


def downgrade() -> None:
    op.drop_column("chat_summaries", "summary_model")
    op.drop_column("chat_summaries", "exchanges")
