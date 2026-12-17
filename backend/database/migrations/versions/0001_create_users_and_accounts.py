"""Create users and accounts.

Revision ID: 0001
Revises: None
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("auth_issuer", sa.String(255), nullable=False),
        sa.Column("auth_subject", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), server_default=sa.text("'CUSTOMER'"), nullable=False),
        sa.Column("status", sa.String(16), server_default=sa.text("'ACTIVE'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint(
            "auth_issuer", "auth_subject", name=op.f("uq_users_auth_issuer_auth_subject")
        ),
        sa.CheckConstraint(
            "length(btrim(auth_issuer)) > 0", name=op.f("ck_users_auth_issuer_not_blank")
        ),
        sa.CheckConstraint(
            "length(btrim(auth_subject)) > 0", name=op.f("ck_users_auth_subject_not_blank")
        ),
        sa.CheckConstraint(
            "role IN ('CUSTOMER', 'OPERATOR', 'AUDITOR')", name=op.f("ck_users_role_allowed")
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'SUSPENDED', 'CLOSED')", name=op.f("ck_users_status_allowed")
        ),
    )
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(16), server_default=sa.text("'CUSTOMER'"), nullable=False),
        sa.Column("currency", sa.String(3), server_default=sa.text("'KRW'"), nullable=False),
        sa.Column("status", sa.String(16), server_default=sa.text("'ACTIVE'"), nullable=False),
        sa.Column("balance", sa.Numeric(20, 0), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_accounts_owner_id_users"), ondelete="RESTRICT"
        ),
        sa.CheckConstraint("kind IN ('CUSTOMER', 'SYSTEM')", name=op.f("ck_accounts_kind_allowed")),
        sa.CheckConstraint("currency = 'KRW'", name=op.f("ck_accounts_currency_krw")),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'FROZEN', 'CLOSED')", name=op.f("ck_accounts_status_allowed")
        ),
        sa.CheckConstraint(
            "(kind = 'CUSTOMER' AND owner_id IS NOT NULL) OR "
            "(kind = 'SYSTEM' AND owner_id IS NULL)",
            name=op.f("ck_accounts_owner_matches_kind"),
        ),
        sa.CheckConstraint(
            "kind = 'SYSTEM' OR balance >= 0", name=op.f("ck_accounts_customer_balance_nonnegative")
        ),
        sa.CheckConstraint("balance != 'NaN'::numeric", name=op.f("ck_accounts_balance_finite")),
    )
    op.create_index(op.f("ix_accounts_owner_id"), "accounts", ["owner_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_accounts_owner_id"), table_name="accounts")
    op.drop_table("accounts")
    op.drop_table("users")
