"""add savable project drafts

Revision ID: a1b2c3d4e5f6
Revises: c3b6e8f91a24
"""

from alembic import op
import sqlalchemy as sa

revision = "a1b2c3d4e5f6"
down_revision = "c3b6e8f91a24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_drafts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("funding_goal_sol", sa.String(length=32), nullable=False),
        sa.Column("funding_deadline", sa.String(length=32), nullable=False),
        sa.Column("milestones", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_drafts_user_id", "project_drafts", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_project_drafts_user_id", table_name="project_drafts")
    op.drop_table("project_drafts")
