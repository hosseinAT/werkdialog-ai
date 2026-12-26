"""Add an automatically maintained German search vector and two access paths."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.add_column(
        "article",
        sa.Column(
            "lexemes",
            TSVECTOR,
            sa.Computed(
                "to_tsvector('german'::regconfig, title || ' ' || terms || ' ' || response)",
                persisted=True,
            ),
            nullable=False,
        ),
    )
    op.create_index("ix_article_lexemes", "article", ["lexemes"], postgresql_using="gin")
    op.create_index(
        "ix_article_embedding",
        "article",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade():
    op.drop_index("ix_article_embedding", table_name="article")
    op.drop_index("ix_article_lexemes", table_name="article")
    op.drop_column("article", "lexemes")
