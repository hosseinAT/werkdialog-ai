"""Create station-specific service articles and vector storage."""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "article",
        sa.Column("code", sa.String(12), primary_key=True),
        sa.Column("station", sa.String(12), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("terms", sa.Text(), nullable=False),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("team", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
    )
    op.create_index("ix_article_station", "article", ["station"])


def downgrade():
    op.drop_table("article")
    # Keep vector installed. Other schemas may use the extension.
