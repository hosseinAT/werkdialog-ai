"""Local-only HTTP service with binary limits and replay-safe dialogue commands."""

import json
from datetime import datetime
from pathlib import Path
from threading import BoundedSemaphore
from time import perf_counter
from typing import Any, Literal
from uuid import UUID

from fastapi import Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from werkdialog import __version__
from werkdialog.db import Article, Call, Ticket, Turn, engine
from werkdialog.dialogue import Command, Conflict, Contract, Reply, begin, handle, progress
from werkdialog.retrieval import Hit, Mode, Station, retrieve, supported
from werkdialog.vision import Scan, example, identify
from werkdialog.voice.audio import decode_wav, speech, wav

ROOT = Path(__file__).with_name("web")
app = FastAPI(
    title="WerkDialog AI",
    version=__version__,
    docs_url=None,
    redoc_url=None,
    description="Local voice and inspection service for synthetic data. Speech responses are server-selected.",
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
gate = BoundedSemaphore(2)


class Start(Contract):
    station: Station = "AOI-01"


class Question(Start):
    query: str = Field(min_length=2, max_length=240)
    mode: Mode = "hybrid"


class Results(Contract):
    hits: list[Hit]
    eligible: bool | None


class TicketView(Contract):
    id: UUID
    station: str
    title: str
    team: str
    article: str
    status: str
    created: datetime


class Update(Contract):
    status: Literal["assigned", "resolved"]


class Recognition(Contract):
    text: str
    audio_ms: int
    recognition_ms: int


class Event(Contract):
    sequence: int
    outcome: str
    latency_ms: int
    created: datetime


@app.middleware("http")
async def local(request: Request, call_next: Any) -> Response:
    if request.method not in {"GET", "HEAD"}:
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Fremder Ursprung."}, status_code=403)
        header = request.headers.get("content-length", "")
        binary = {"/v1/speech": "audio/wav", "/v1/ocr": "application/octet-stream"}
        expected = binary.get(request.url.path, "application/json")
        if request.headers.get("content-type", "").split(";")[0] != expected:
            return JSONResponse({"detail": "Unzulässiger Inhaltstyp."}, status_code=415)
        if (
            not header.isdigit()
            or len(header) > 8
            or int(header) > (2_000_000 if request.url.path in binary else 8192)
            or request.headers.get("transfer-encoding")
        ):
            return JSONResponse({"detail": "Anfrage zu groß."}, status_code=413)
    out = await call_next(request)
    out.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Permissions-Policy": "microphone=(self), camera=()",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; media-src 'self' blob:",
        }
    )
    return out


@app.exception_handler(Conflict)
async def stale(request: Request, exc: Conflict):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(KeyError)
async def missing(request: Request, exc: KeyError):
    return JSONResponse({"detail": "Eintrag fehlt."}, status_code=404)


@app.exception_handler(ValueError)
@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: Exception):
    return JSONResponse(
        {"detail": "Ungültige Eingabe. Bitte Format und Länge prüfen."}, status_code=422
    )


@app.exception_handler(RuntimeError)
async def unavailable(request: Request, exc: RuntimeError):
    return JSONResponse(
        {"detail": "Lokales Modul nicht verfügbar. Installation prüfen."}, status_code=503
    )


@app.get("/healthz")
@app.get("/v1/healthz", include_in_schema=False)
def health() -> dict:
    with Session(engine()) as db:
        return {
            "version": __version__,
            "schema": db.scalar(text("select version_num from alembic_version")),
            "articles": db.scalar(select(func.count()).select_from(Article)),
        }


@app.post("/v1/calls")
def create(body: Start) -> Reply:
    return begin(body.station)


@app.post("/v1/calls/{key}/turn")
def turn(key: UUID, body: Command) -> Reply:
    return handle(key, body)


@app.get("/v1/calls/{key}/events")
def events(key: UUID) -> list[Event]:
    with Session(engine()) as db:
        if not db.get(Call, key):
            raise KeyError(key)
        return [
            Event.model_validate(t)
            for t in db.scalars(select(Turn).where(Turn.call_id == key).order_by(Turn.sequence))
        ]


@app.post("/v1/search")
def search(body: Question) -> Results:
    with Session(engine()) as db:
        hits = retrieve(db, body.station, body.query, body.mode)
        return Results(hits=hits, eligible=supported(hits) if body.mode == "hybrid" else None)


@app.get("/v1/tickets")
def list_tickets() -> list[TicketView]:
    with Session(engine()) as db:
        return [
            TicketView.model_validate(t)
            for t in db.scalars(select(Ticket).order_by(Ticket.created.desc()).limit(100))
        ]


@app.post("/v1/tickets/{key}")
def move(key: UUID, body: Update) -> dict:
    return {"status": progress(key, body.status)}


@app.post("/v1/ocr")
def scan(payload: bytes = Body(media_type="application/octet-stream")) -> Scan:
    return identify(payload)


@app.get("/v1/plates/{number}")
def plate(number: Literal["1", "2"]) -> Response:
    return Response(example(int(number)), media_type="image/png")


@app.post("/v1/speech")
def transcribe(payload: bytes = Body(media_type="audio/wav")) -> Recognition:
    if not gate.acquire(blocking=False):
        raise Conflict("Spracherkennung ist ausgelastet.")
    try:
        samples = decode_wav(payload)
        started = perf_counter()
        heard = speech().recognize(samples)
        return Recognition(
            text=heard,
            audio_ms=round(len(samples) / 16),
            recognition_ms=round((perf_counter() - started) * 1000),
        )
    finally:
        gate.release()


def render(message: str) -> Response:
    if not gate.acquire(blocking=False):
        raise Conflict("Sprachausgabe ist ausgelastet.")
    try:
        model = speech()
        return Response(wav(model.synthesize(message), model.rate), media_type="audio/wav")
    finally:
        gate.release()


@app.get("/v1/samples/{name}")
def sample(name: Literal["light", "focus", "yes", "no"]) -> Response:
    return render(
        {
            "light": "Die Beleuchtung ist ausgefallen.",
            "focus": "Die Kamera liefert unscharfe Bilder.",
            "yes": "Ja bitte das Ticket erstellen.",
            "no": "Nein, danke.",
        }[name]
    )


@app.get("/v1/calls/{key}/audio/{version}")
def play(key: UUID, version: int) -> Response:
    with Session(engine()) as db:
        if not db.get(Call, key):
            raise KeyError(key)
        if version == 0:
            message = "Hier ist der automatische Prüfservice. Welche Störung liegt vor?"
        else:
            record = db.scalar(select(Turn).where(Turn.call_id == key, Turn.sequence == version))
            if not record:
                raise KeyError(key)
            message = Reply.model_validate(record.result).message
    return render(message)


@app.get("/v1/benchmarks")
def benchmarks() -> dict:
    return {
        name: json.loads(Path(f"benchmarks/{name}.json").read_bytes())
        for name in ("search", "challenge", "speech", "speech-small")
    }


app.mount("/ui", StaticFiles(directory=ROOT), name="ui")


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(ROOT / "index.html")
