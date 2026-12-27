"""add ravelry_id, which identifies the project on ravelry.com after a rename

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("handspun_projects", sa.Column("ravelry_id", sa.Integer()))
    op.create_index(
        "ix_handspun_projects_username_ravelry_id",
        "handspun_projects",
        ["username", "ravelry_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_handspun_projects_username_ravelry_id", "handspun_projects")
    op.drop_column("handspun_projects", "ravelry_id")
