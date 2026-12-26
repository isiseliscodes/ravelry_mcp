"""add permalink, which identifies projects imported from ravelry.com

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("handspun_projects", sa.Column("permalink", sa.String(255)))
    op.create_index(
        "ix_handspun_projects_username_permalink",
        "handspun_projects",
        ["username", "permalink"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_handspun_projects_username_permalink", "handspun_projects")
    op.drop_column("handspun_projects", "permalink")
