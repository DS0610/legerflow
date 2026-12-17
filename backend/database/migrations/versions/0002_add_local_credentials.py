"""Add local email/password login without deleting existing users or accounts."""

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.String(254), nullable=True))
    op.add_column("users", sa.Column("password_hash", sa.String(255), nullable=True))
    op.alter_column("users", "auth_issuer", existing_type=sa.String(255), nullable=True)
    op.alter_column("users", "auth_subject", existing_type=sa.String(255), nullable=True)
    op.create_unique_constraint(op.f("uq_users_email"), "users", ["email"])
    for name, condition in (
        ("email_normalized", "email = lower(btrim(email))"),
        ("email_not_blank", "length(email) > 0"),
        ("password_hash_not_blank", "length(password_hash) > 0"),
        ("local_credentials_paired", "(email IS NULL) = (password_hash IS NULL)"),
        ("legacy_identity_paired", "(auth_issuer IS NULL) = (auth_subject IS NULL)"),
        ("identity_required", "email IS NOT NULL OR auth_issuer IS NOT NULL"),
    ):
        op.create_check_constraint(op.f(f"ck_users_{name}"), "users", condition)


def downgrade() -> None:
    # Restoring the old NOT NULL identity columns must never delete local users.
    op.execute(
        sa.text("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM users WHERE auth_issuer IS NULL OR auth_subject IS NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade: local users require the current schema';
            END IF;
        END $$;
    """)
    )
    for name in (
        "identity_required",
        "legacy_identity_paired",
        "local_credentials_paired",
        "password_hash_not_blank",
        "email_not_blank",
        "email_normalized",
    ):
        op.drop_constraint(op.f(f"ck_users_{name}"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_email"), "users", type_="unique")
    op.alter_column("users", "auth_subject", existing_type=sa.String(255), nullable=False)
    op.alter_column("users", "auth_issuer", existing_type=sa.String(255), nullable=False)
    op.drop_column("users", "password_hash")
    op.drop_column("users", "email")
