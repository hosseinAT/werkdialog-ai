import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from werkdialog.db import Article, engine
from werkdialog.evaluation import distance, evaluate_search
from werkdialog.retrieval import encoder, entries, retrieve, rrf, seed, supported, tokens


def test_database_schema():
    with Session(engine()) as db:
        assert db.scalar(text("select version_num from alembic_version")) == "003"
        indexes = " ".join(
            db.scalars(text("select indexdef from pg_indexes where tablename='article'"))
        )
        assert "USING gin" in indexes and "USING hnsw" in indexes and "vector_cosine_ops" in indexes
        assert db.scalar(text("select count(*) from article where vector_dims(embedding)=384")) == 18


def test_repeatable_indexing():
    assert seed() == seed() == len(entries()) == 18


def test_encoder_normalized():
    v = encoder().encode("Die Kamera liefert unscharfe Bilder")
    assert len(v) == 384 and np.isclose(np.linalg.norm(v), 1.0)


@pytest.mark.parametrize("mode", ["text", "vector", "rrf", "hybrid"])
def test_station_scope_applies_to_both_legs(mode):
    with Session(engine()) as db:
        for station in ["AOI-01", "AOI-02"]:
            hits = retrieve(db, station, "Kamera", mode)
            assert all(h.source.station == station for h in hits)
            if mode != "text":
                assert hits
            if mode == "text":
                assert all(h.rank_vector is None for h in hits)
            if mode == "vector":
                assert all(h.rank_text is None for h in hits)
        assert not retrieve(db, "AOI-01", "und der die!", mode)


def test_tokens_do_not_allow_query_syntax():
    assert tokens("  BILD&(!Bild) & die : Linse*! | ?") == ["bild", "linse"]
    assert not supported([])
    assert rrf(2, 2) > rrf(1, None) > rrf(None, None)
    assert distance("das bild fehlt".split(), "das teil fehlt".split()) == 1
    assert distance([], ["Hallo"]) == 1


@pytest.mark.models
def test_german_development_set_regression():
    data = evaluate_search()["results"]
    assert data["hybrid"]["first"] >= 23
    assert data["hybrid_after_gate"]["correct"] >= 23
    assert data["hybrid_after_gate"]["abstained"] == 6


def test_reindex_repairs_stale_vectors_without_changing_revision():
    doc = entries()[0]
    with Session(engine()) as db, db.begin():
        stored = db.get(Article, doc.code)
        original = np.array(stored.embedding)
        stored.embedding = [1.0] + [0.0] * 383
    try:
        seed()
        with Session(engine()) as db:
            assert db.get(Article, doc.code).embedding[0] == 1.0
    finally:
        seed(reindex=True)
    with Session(engine()) as db:
        repaired = db.get(Article, doc.code)
        assert np.allclose(repaired.embedding, original, atol=1e-5)
        assert repaired.revision == doc.revision
