"""add regular email and password accounts

Revision ID: c3b6e8f91a24
Revises: 9f4a2c7d8e10
"""

from alembic import op
import sqlalchemy as sa

revision = "c3b6e8f91a24"
down_revision = "9f4a2c7d8e10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("wallet_address", existing_type=sa.String(44), nullable=True)
        batch.add_column(sa.Column("email", sa.String(320), nullable=True))
        batch.add_column(sa.Column("password_hash", sa.String(255), nullable=True))
        batch.create_index("ix_users_email", ["email"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_index("ix_users_email")
        batch.drop_column("password_hash")
        batch.drop_column("email")
        batch.alter_column("wallet_address", existing_type=sa.String(44), nullable=False)
