"""Transactional dialogue state, replay log and a single ticket per call."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "002"
down_revision = "001"


def created():
    return sa.Column(
        "created", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade():
    op.create_table(
        "inquiry",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("station", sa.String(12), nullable=False),
        sa.Column("channel", sa.String(12), nullable=False),
        sa.Column("phase", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("article", sa.String(12), sa.ForeignKey("article.code")),
        sa.Column("revision", sa.Integer()),
        sa.Column("misses", sa.Integer(), nullable=False),
        created(),
        sa.CheckConstraint(
            "phase in ('listening','confirm','created','cancelled','handoff')", name="phase_values"
        ),
        sa.CheckConstraint("channel in ('web','sip','lab')", name="channel_values"),
    )
    op.create_table(
        "turn",
        sa.Column(
            "call_id", sa.Uuid(), sa.ForeignKey("inquiry.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("command_id", sa.Uuid(), primary_key=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("result", JSONB, nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        created(),
        sa.UniqueConstraint("call_id", "sequence", name="uq_turn_sequence"),
    )
    op.create_table(
        "ticket",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "call_id",
            sa.Uuid(),
            sa.ForeignKey("inquiry.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("station", sa.String(12), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("team", sa.String(32), nullable=False),
        sa.Column("article", sa.String(12), sa.ForeignKey("article.code"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        created(),
        sa.CheckConstraint("status in ('open','assigned','resolved')", name="ticket_status"),
    )


def downgrade():
    for table in ("ticket", "turn", "inquiry"):
        op.drop_table(table)
