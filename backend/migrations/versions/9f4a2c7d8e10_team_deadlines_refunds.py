"""add project teams, deadlines, and refunds

Revision ID: 9f4a2c7d8e10
Revises: 545057e8fc6e
"""

from alembic import op
import sqlalchemy as sa

revision = "9f4a2c7d8e10"
down_revision = "545057e8fc6e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column(
            "funding_deadline",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("'2038-01-19 03:14:07'"),
        ),
    )
    op.add_column(
        "projects",
        sa.Column("cancelled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_projects_funding_deadline", "projects", ["funding_deadline"])
    op.add_column(
        "contributions",
        sa.Column("refunded", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "contributions",
        sa.Column("refund_signature", sa.String(length=88), nullable=True),
    )
    op.create_index(
        "ix_contributions_refund_signature", "contributions", ["refund_signature"]
    )
    op.create_table(
        "project_invitations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("inviter_wallet", sa.String(length=44), nullable=False),
        sa.Column("invitee_wallet", sa.String(length=44), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_project_invitations_project_id", "project_invitations", ["project_id"]
    )
    op.create_index(
        "ix_project_invitations_invitee_wallet",
        "project_invitations",
        ["invitee_wallet"],
    )
    op.create_index("ix_project_invitations_status", "project_invitations", ["status"])
    op.create_table(
        "project_members",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("wallet_address", sa.String(length=44), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "wallet_address"),
    )
    op.create_index("ix_project_members_project_id", "project_members", ["project_id"])
    op.create_index(
        "ix_project_members_wallet_address", "project_members", ["wallet_address"]
    )


def downgrade() -> None:
    op.drop_table("project_members")
    op.drop_table("project_invitations")
    op.drop_index("ix_contributions_refund_signature", table_name="contributions")
    op.drop_column("contributions", "refund_signature")
    op.drop_column("contributions", "refunded")
    op.drop_index("ix_projects_funding_deadline", table_name="projects")
    op.drop_column("projects", "cancelled")
    op.drop_column("projects", "funding_deadline")
