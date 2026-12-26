"""Database contract. DDL is owned by Alembic, never by HTTP requests."""

import os
from datetime import datetime
from functools import lru_cache
from typing import Literal
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Article(Base):
    __tablename__ = "article"
    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    station: Mapped[Literal["AOI-01", "AOI-02"]] = mapped_column(String(12), index=True)
    title: Mapped[str] = mapped_column(String(128))
    terms: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text)
    team: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    lexemes: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('german'::regconfig, title || ' ' || terms || ' ' || response)", persisted=True
        ),
    )
    __table_args__ = (
        Index("ix_article_lexemes", "lexemes", postgresql_using="gin"),
        Index(
            "ix_article_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Call(Base):
    __tablename__ = "inquiry"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    station: Mapped[Literal["AOI-01", "AOI-02"]] = mapped_column(String(12))
    channel: Mapped[str] = mapped_column(String(12))
    phase: Mapped[str] = mapped_column(String(16), default="listening")
    version: Mapped[int] = mapped_column(default=0)
    article: Mapped[str | None] = mapped_column(ForeignKey("article.code"))
    revision: Mapped[int | None]
    misses: Mapped[int] = mapped_column(default=0)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "phase in ('listening','confirm','created','cancelled','handoff')", name="phase_values"
        ),
        CheckConstraint("channel in ('web','sip','lab')", name="channel_values"),
    )


class Turn(Base):
    __tablename__ = "turn"
    call_id: Mapped[UUID] = mapped_column(
        ForeignKey("inquiry.id", ondelete="CASCADE"), primary_key=True
    )
    command_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence: Mapped[int]
    outcome: Mapped[str] = mapped_column(String(32))
    result: Mapped[dict] = mapped_column(JSONB)
    latency_ms: Mapped[int]
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("call_id", "sequence", name="uq_turn_sequence"),)


class Ticket(Base):
    __tablename__ = "ticket"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    call_id: Mapped[UUID] = mapped_column(ForeignKey("inquiry.id", ondelete="CASCADE"), unique=True)
    station: Mapped[Literal["AOI-01", "AOI-02"]] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(128))
    team: Mapped[str] = mapped_column(String(32))
    article: Mapped[str] = mapped_column(ForeignKey("article.code"))
    revision: Mapped[int]
    status: Mapped[str] = mapped_column(String(12), default="open")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint("status in ('open','assigned','resolved')", name="ticket_status"),
    )


def database_url() -> str:
    url = os.getenv("WD_DATABASE_URL", "")
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("Set WD_DATABASE_URL to a PostgreSQL psycopg URL")
    return url


@lru_cache(maxsize=1)
def engine() -> Engine:
    return create_engine(
        database_url(), pool_pre_ping=True, pool_size=4, max_overflow=4, hide_parameters=True
    )
