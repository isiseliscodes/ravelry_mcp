"""create handspun projects

Revision ID: 0001
Revises:
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "handspun_projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(255, collation="NOCASE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("project_status_id", sa.Integer(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("started", sa.Date()),
        sa.Column("completed", sa.Date()),
        sa.Column("notes", sa.Text()),
        sa.Column("grist", sa.Float()),
        sa.Column("wpi", sa.Integer()),
        sa.Column("twist_direction", sa.String(1)),
        sa.Column("plies", sa.Integer()),
        sa.Column("tools", sa.JSON(), nullable=False),
        sa.Column("skein_names", sa.JSON(), nullable=False),
        sa.Column("fiber_stash_id", sa.Integer()),
        sa.Column("stash_id", sa.Integer()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("trim(name) <> ''", name="ck_handspun_name_not_blank"),
        sa.CheckConstraint(
            "project_status_id BETWEEN 1 AND 4", name="ck_handspun_status"
        ),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name="ck_handspun_progress"),
        sa.CheckConstraint("completed >= started", name="ck_handspun_date_order"),
        sa.CheckConstraint("grist > 0", name="ck_handspun_grist"),
        sa.CheckConstraint("wpi > 0", name="ck_handspun_wpi"),
        sa.CheckConstraint("plies > 0", name="ck_handspun_plies"),
        sa.CheckConstraint("twist_direction IN ('S', 'Z')", name="ck_handspun_twist"),
        sa.CheckConstraint("fiber_stash_id > 0", name="ck_handspun_fiber_stash_id"),
        sa.CheckConstraint("stash_id > 0", name="ck_handspun_stash_id"),
    )
    op.create_index(
        "ix_handspun_projects_username_id", "handspun_projects", ["username", "id"]
    )


def downgrade() -> None:
    op.drop_index("ix_handspun_projects_username_id", "handspun_projects")
    op.drop_table("handspun_projects")
