"""Small transparent regression experiments. No evaluation call creates a ticket."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter

from sqlalchemy.orm import Session

from werkdialog.assets import ASR
from werkdialog.db import engine
from werkdialog.dialogue import NO, YES, normalize
from werkdialog.retrieval import encoder, retrieve, supported
from werkdialog.voice.audio import decode_wav, speech, wav


def distance(a: list[str], b: list[str]) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + int(x != y)))
    return row[-1]


def evaluate_search(dataset: str = "queries") -> dict:
    records = json.loads(Path(f"data/{dataset}.json").read_bytes())
    encoder()
    rows = []
    with Session(engine()) as db:
        for station, q, expected in records:
            rec = {"station": station, "query": q, "expected": expected}
            for mode in ("text", "vector", "rrf", "hybrid"):
                start = perf_counter()
                hits = retrieve(db, station, q, mode)
                rec[mode] = [h.source.code for h in hits[:3]]
                rec[mode + "_ms"] = round((perf_counter() - start) * 1000, 2)
                if mode == "hybrid":
                    rec["decision"] = hits[0].source.code if supported(hits) else None
            rows.append(rec)
    results = {}
    valid = [r for r in rows if r["expected"]]
    unknown = [r for r in rows if not r["expected"]]
    for mode in ("text", "vector", "rrf", "hybrid"):
        results[mode] = dict(
            questions=len(valid),
            first=sum(r[mode][:1] == [r["expected"]] for r in valid),
            top3=sum(r["expected"] in r[mode] for r in valid),
            median_ms=round(median(r[mode + "_ms"] for r in rows), 2),
        )
    results["hybrid_after_gate"] = {
        "correct": sum(r["expected"] == r["decision"] for r in valid),
        "unknown": len(unknown),
        "abstained": sum(r["decision"] is None for r in unknown),
    }
    return {"results": results, "examples": rows}


def evaluate_voice() -> dict:
    import audioop

    from scripts.lab_call import utterance

    records = json.loads(Path("data/utterances.json").read_bytes())
    s = speech()
    rows = []
    with Session(engine()) as db:
        for phrase, expected in records:
            start = perf_counter()
            packet = utterance(phrase)
            tts_done = perf_counter()
            samples = decode_wav(wav(audioop.ulaw2lin(packet, 2), 8000))
            heard = s.recognize(samples)
            t_done = perf_counter()
            if expected in ("yes", "no"):
                actual = "yes" if normalize(heard) in YES else "no" if normalize(heard) in NO else None
            else:
                hits = retrieve(db, "AOI-01", heard)
                actual = hits[0].source.code if supported(hits) else None
            words = normalize(phrase).split()
            rows.append(
                dict(
                    input=phrase,
                    recognized=heard,
                    words=len(words),
                    edits=distance(words, normalize(heard).split()),
                    expected=expected,
                    decision=actual,
                    tts_ms=round((tts_done - start) * 1000),
                    asr_ms=round((t_done - tts_done) * 1000),
                    audio_ms=round(len(packet) / 8),
                )
            )
    service = [r for r in rows if r["expected"] not in {"yes", "no"}]
    confirmations = [r["decision"] for r in rows if r["expected"] in {"yes", "no"}]
    return {
        "results": {
            "model": ASR.name,
            "codec": "PCMU/8000",
            "utterances": len(rows),
            "word_error_rate": round(sum(r["edits"] for r in rows) / sum(r["words"] for r in rows), 4),
            "service_cases": len(service),
            "correct_article": sum(r["expected"] == r["decision"] for r in service),
            "confirmations": confirmations,
            "median_asr_ms": median(r["asr_ms"] for r in rows),
        },
        "examples": rows,
    }


def main():
    directory = Path("runtime/reports")
    directory.mkdir(exist_ok=True, parents=True)
    voice_file = "speech-small" if ASR.name == "whisper-small" else "speech"
    for name, evaluator in [
        ("search", evaluate_search),
        ("challenge", lambda: evaluate_search("challenge")),
        (voice_file, evaluate_voice),
    ]:
        report = evaluator()
        (directory / f"{name}.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(report["results"], flush=True)


if __name__ == "__main__":
    main()
