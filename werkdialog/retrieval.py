"""Rank fusion over two independent PostgreSQL candidate lists."""

import argparse
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.orm import Session

from werkdialog.assets import EMBED
from werkdialog.db import Article, engine

type Station = Literal["AOI-01", "AOI-02"]
type Mode = Literal["hybrid", "rrf", "vector", "text"]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    station: Station
    code: str = Field(pattern=r"^[A-Z]{2,3}-[0-9]{2}$")
    title: str = Field(min_length=4, max_length=95)
    terms: str
    team: str
    response: str = Field(max_length=180)
    revision: int = Field(ge=1)


class Hit(BaseModel):
    source: Entry
    rank_text: int | None
    rank_vector: int | None
    cosine: float
    fusion: float
    specificity: float = 0.0


class Encoder:
    def __init__(self):
        import onnxruntime as rt

        rt.disable_telemetry_events()
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(EMBED.directory / "tokenizer.json"))
        self.tok.enable_truncation(max_length=128)
        cfg = rt.SessionOptions()
        cfg.intra_op_num_threads = 2
        cfg.inter_op_num_threads = 1
        self.session = rt.InferenceSession(
            str(EMBED.directory / "onnx/model_quint8_avx2.onnx"),
            cfg,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, text: str) -> list[float]:
        enc = self.tok.encode(text)
        inputs = {
            k: np.asarray([v], dtype=np.int64)
            for k, v in {
                "input_ids": enc.ids,
                "attention_mask": enc.attention_mask,
                "token_type_ids": enc.type_ids,
            }.items()
        }
        hidden = self.session.run(None, inputs)[0][0]
        vector = hidden[np.asarray(enc.attention_mask, dtype=bool)].mean(axis=0)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm < 1e-8:
            raise ValueError("Invalid embedding")
        return (vector / norm).tolist()


@lru_cache(maxsize=1)
def encoder() -> Encoder:
    return Encoder()


def entries() -> list[Entry]:
    docs = [Entry.model_validate(x) for x in json.loads(Path("data/knowledge.json").read_bytes())]
    if len({x.code for x in docs}) != len(docs):
        raise ValueError("Duplicate article id")
    return docs


def seed(*, reindex: bool = False) -> int:
    docs = entries()
    with Session(engine()) as db, db.begin():
        for doc in docs:
            old = db.get(Article, doc.code)
            if old:
                if Entry.model_validate(old) == doc:
                    if reindex:
                        old.embedding = encoder().encode(f"{doc.title}. {doc.terms}")
                    continue
                if old.station != doc.station or old.revision >= doc.revision:
                    raise ValueError("Increment revision before changing an existing document")
            db.merge(
                Article(**doc.model_dump(), embedding=encoder().encode(f"{doc.title}. {doc.terms}"))
            )
    return len(docs)


STOP = set(
    "es das ist die der zu mein meine meiner werden wurde wird ich wir kann nicht kein keine mit bitte den dem an einer hat haben sind und oder für sie ein eine auf in im noch bei jetzt von mehr sehr immer".split()
)


def tokens(text: str) -> list[str]:
    parts = re.findall(r"[a-zäöüß0-9]+", text.lower())
    return list(dict.fromkeys(t for t in parts if len(t) >= 2 and t not in STOP))[:24]


def rrf(text_rank: int | None, vector_rank: int | None) -> float:
    return sum(1 / (30 + r) for r in (text_rank, vector_rank) if r is not None)


def retrieve(
    db: Session, station: Station, query: str, mode: Mode = "hybrid", limit: int = 4
) -> list[Hit]:
    words = tokens(query)
    if not words:
        return []
    ranks: dict[str, dict] = {}
    scope = Article.station == station
    if mode != "vector":
        phrase = func.to_tsquery(cast("german", REGCONFIG), " | ".join(words))
        strength = func.ts_rank_cd(Article.lexemes, phrase)
        lexical = (
            select(Article)
            .where(scope, Article.lexemes.op("@@")(phrase))
            .order_by(strength.desc(), Article.code)
            .limit(10)
        )
        for i, doc in enumerate(db.scalars(lexical), 1):
            ranks[doc.code] = {"doc": doc, "text": i}
    if mode != "text":
        distance = Article.embedding.cosine_distance(encoder().encode(query))
        stmt = select(Article, distance.label("distance")).where(scope).order_by(distance).limit(10)
        for i, (doc, dist) in enumerate(db.execute(stmt), 1):
            item = ranks.setdefault(doc.code, {"doc": doc})
            item.update(vector=i, cosine=float(1 - dist))
    # A rare exact service term can resolve a conflict between dense and lexical ranks.
    # Compute document frequency on this bounded, station-filtered candidate set.
    query_terms = set(words)
    matches = {
        code: query_terms & set(tokens(entry["doc"].title + " " + entry["doc"].terms))
        for code, entry in ranks.items()
    }
    freq = Counter(term for terms in matches.values() for term in terms)
    hits = [
        Hit(
            source=Entry.model_validate(d["doc"]),
            rank_text=d.get("text"),
            rank_vector=d.get("vector"),
            cosine=round(d.get("cosine", 0.0), 5),
            fusion=rrf(d.get("text"), d.get("vector")),
            specificity=sum(1 / freq[term] for term in sorted(matches[code]))
            if mode == "hybrid"
            else 0.0,
        )
        for code, d in ranks.items()
    ]
    return sorted(hits, key=lambda h: (-(h.fusion + 0.024 * h.specificity), -h.cosine, h.source.code))[
        :limit
    ]


def supported(hits: list[Hit]) -> bool:
    """Require a joint match, two discriminative terms or strong semantic similarity."""
    if not hits:
        return False
    top = hits[0]
    return (
        top.rank_text is not None and (top.cosine >= 0.30 or top.specificity >= 1.8)
    ) or top.cosine >= 0.65


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Index the two local station manuals")
    parser.add_argument(
        "--reindex", action="store_true", help="Recompute embeddings even for unchanged articles"
    )
    print(seed(reindex=parser.parse_args().reindex), "articles available")
