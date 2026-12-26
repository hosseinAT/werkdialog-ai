"""One transactional state machine shared between browser, tests and SIP."""

import re
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from werkdialog.db import Article, Call, Ticket, Turn, engine
from werkdialog.retrieval import Hit, Station, retrieve, supported, tokens


class Conflict(Exception):
    """The client must read the latest state before it can continue."""


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, str_strip_whitespace=True)


class Command(Contract):
    command_id: UUID = Field(default_factory=uuid4)
    version: int = Field(ge=0, le=1000)
    text: str = Field(max_length=400)


class Citation(Contract):
    code: str
    revision: int
    title: str
    team: str
    response: str


class Reply(Contract):
    id: UUID
    station: Station
    phase: str
    version: int
    message: str
    source: Citation | None = None
    ticket_id: UUID | None = None

    @property
    def closed(self) -> bool:
        return self.phase in {"created", "cancelled", "handoff"}


YES = {
    "ja bitte",
    "ja bitte erstellen",
    "ja ticket erstellen",
    "ja bitte ticket erstellen",
    "bitte das ticket anlegen",
    "ja bitte das ticket erstellen",
}
NO = {
    "nein",
    "nein danke",
    "nein bitte nicht",
    "kein ticket",
    "abbrechen",
    "abbruch",
    "stop",
    "stopp",
    "nicht erstellen",
}
AGENT = {
    "mitarbeiter",
    "mensch",
    "bitte weiterleiten",
    "service mitarbeiter",
    "mit einem menschen sprechen",
}
FINAL = {"created", "cancelled", "handoff"}


def normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def reply(call: Call, msg: str, article: Article | None = None, ticket: Ticket | None = None) -> Reply:
    return Reply(
        id=call.id,
        station=call.station,
        phase=call.phase,
        version=call.version,
        message=msg,
        source=Citation.model_validate(article) if article else None,
        ticket_id=ticket.id if ticket else None,
    )


def begin(station: Station, channel: Literal["sip", "web", "lab"] = "web") -> Reply:
    with Session(engine()) as db, db.begin():
        call = Call(station=station, channel=channel)
        db.add(call)
        db.flush()
        return reply(call, "Hier ist der automatische Prüfservice. Welche Störung liegt vor?")


def clarify(call: Call, article: Article | None = None) -> Reply:
    call.misses += 1
    if call.misses >= 2:
        call.phase = "handoff"
        return reply(
            call,
            "Ich konnte die Meldung nicht sicher zuordnen. Bitte wenden Sie sich an das Serviceteam. Es wurde kein Ticket angelegt.",
        )
    return reply(
        call,
        "Bitte antworten Sie mit Ja bitte oder Nein danke."
        if article
        else "Bitte beschreiben Sie das Problem genauer. Was sehen Sie am Prüfplatz?",
        article,
    )


def decide(db: Session, call: Call, text: str) -> tuple[str, Reply]:
    phrase = normalize(text)
    if phrase in NO:
        call.phase = "cancelled"
        return "declined", reply(call, "Abgebrochen. Es wurde kein Ticket angelegt.")
    if phrase in AGENT or re.search(
        r"\b(rauch|brand|gefahr|notfall|verletzung|feuer|stromschlag)\b", phrase
    ):
        call.phase = "handoff"
        return "manual", reply(
            call,
            "Für diese Meldung ist eine persönliche Klärung erforderlich. Bitte nutzen Sie den betrieblichen Meldeweg.",
        )
    if call.phase == "confirm":
        article = db.get(Article, call.article, with_for_update={"read": True})
        if (
            not article
            or article.station != call.station
            or article.revision != call.revision
            or phrase in {"korrektur", "neu", "anderes problem"}
        ):
            call.phase = "listening"
            call.article = None
            call.revision = None
            call.misses = 0
            return "reset", reply(
                call, "Der Entwurf ist verworfen. Bitte beschreiben Sie die Störung erneut."
            )
        if phrase not in YES:
            return "unclear", clarify(call, article)
        ticket = Ticket(
            call_id=call.id,
            station=call.station,
            title=article.title,
            team=article.team,
            article=article.code,
            revision=article.revision,
        )
        db.add(ticket)
        db.flush()
        call.phase = "created"
        return "accepted", reply(
            call,
            "Das Ticket wurde für das Team " + article.team + " angelegt. Vielen Dank.",
            article,
            ticket,
        )
    if phrase in YES or not set(tokens(text)) - {
        "kamera",
        "anlage",
        "prüfung",
        "defekt",
        "kaputt",
        "bild",
        "problem",
        "hilfe",
        "störung",
        "hallo",
        "ticket",
        "ja",
        "nein",
    }:
        return "incomplete", clarify(call)
    hits: list[Hit] = retrieve(db, call.station, text)
    if not supported(hits):
        return "no_evidence", clarify(call)
    doc = hits[0].source
    selected = db.get(Article, doc.code)
    if not selected or selected.station != call.station:
        return "no_evidence", clarify(call)
    call.phase = "confirm"
    call.misses = 0
    call.article = selected.code
    call.revision = selected.revision
    return "proposed", reply(
        call,
        f"{selected.title}. Soll ich dafür ein Ticket anlegen? Sagen Sie Ja bitte das Ticket erstellen oder Nein danke.",
        selected,
    )


def handle(key: UUID, command: Command) -> Reply:
    started = perf_counter()
    with Session(engine()) as db, db.begin():
        call = db.scalar(select(Call).where(Call.id == key).with_for_update())
        if call is None:
            raise KeyError(key)
        replay = db.get(Turn, (key, command.command_id))
        if replay:
            return Reply.model_validate(replay.result)
        if call.version != command.version or call.phase in FINAL:
            raise Conflict("Gespräch abgeschlossen oder Versionskonflikt.")
        call.version += 1
        outcome, result = decide(db, call, command.text)
        if call.version >= 10 and not result.closed:
            call.phase = "handoff"
            outcome = "turn_limit"
            result = reply(
                call, "Das Gesprächslimit ist erreicht. Bitte den Service persönlich kontaktieren."
            )
        db.add(
            Turn(
                call_id=call.id,
                command_id=command.command_id,
                sequence=call.version,
                outcome=outcome,
                latency_ms=round((perf_counter() - started) * 1000),
                result=result.model_dump(mode="json"),
            )
        )
        return result


def progress(key: UUID, status: Literal["assigned", "resolved"]) -> str:
    with Session(engine()) as db, db.begin():
        t = db.get(Ticket, key, with_for_update=True)
        if not t:
            raise KeyError(key)
        if {"open": "assigned", "assigned": "resolved"}.get(t.status) != status:
            raise Conflict("Unzulässiger Statuswechsel.")
        t.status = status
        return status
