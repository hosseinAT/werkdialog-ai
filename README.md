# WerkDialog AI

[![Voice and data](https://github.com/hosseinAT/werkdialog-ai/actions/workflows/voice.yml/badge.svg?branch=main)](https://github.com/hosseinAT/werkdialog-ai/actions/workflows/voice.yml)

**Ein deutschsprachiger Telefonassistent für die optische Qualitätsprüfung.** Eine Person an einer Prüflinie meldet „Die Beleuchtung ist ausgefallen“. Der Bot sucht im Handbuch des richtigen Prüfplatzes, liest den Vorschlag vor und wartet auf eine Bestätigung. Erst dann legt er ein Ticket für das zuständige Team an.

*German voice assistant for optical inspection support. Local speech recognition and synthesis, inbound SIP calls, station-specific document retrieval and explicit approval before ticket creation.*

[Demo starten](#demo-starten) · [Testläufe](#was-die-tests-zeigen) · [Telefonielabor](docs/telephony.md) · [Entwicklung](docs/development.md) · [OpenAPI](docs/openapi.json) · [Betriebsgrenzen](docs/operations.md)

![WerkDialog nach einer Sprachmeldung mit Artikel OPT-12 und offener Bestätigung](docs/leitstand.png)

## Demo starten

Docker mit Compose v2 und Linux-Containern verwenden. Zum Start werden Container und drei Modelldatensätze geladen. Dafür sind Internetzugang, einige Gigabyte freier Speicher und Zeit für den ersten Build erforderlich. Der getestete Zieltyp ist Linux x86-64 mit AVX2. Der Betrieb nutzt die CPU.

1. [Quellcode herunterladen](https://github.com/hosseinAT/werkdialog-ai/archive/refs/heads/main.zip) und entpacken.
2. Unter Windows bei laufendem Docker Desktop **Start-Demo.cmd** öffnen. Unter Linux im Projektordner `bash start.sh` ausführen. Die Skripte erzeugen beim ersten Start ein lokales Datenbankpasswort in `.env`.
3. [Die lokale Anwendung öffnen](http://127.0.0.1:8040). Für den ersten Versuch ist kein Mikrofon erforderlich.
4. **AOI-01** auswählen, **Hörprobe · Beleuchtung** anklicken, erkannten Text prüfen und **Senden** wählen. Die Probe wird tatsächlich synthetisiert und erneut transkribiert.
5. Die Quelle **OPT-12** prüfen, **Antwort anhören** und **Ja, Ticket anlegen** anklicken. Über **Zum Ticket** den Vorgang übernehmen und abschließen.
6. Ein neues Gespräch beginnen. Diesmal **Nein, danke** auswählen. Es entsteht kein weiteres Ticket. **Beispiel lesen** zeigt die OCR-Erkennung des zweiten Prüfplatzes.

Beenden mit `docker compose stop`. Die Daten und Modelle bleiben im lokalen Docker-Volume. Bei einem Neustart im selben Ordner die erzeugte `.env` beibehalten.

**Die Webdemo ist lokal und für synthetische Daten bestimmt.** Sie verarbeitet kurze WAV-Aufnahmen. Für Telefonie gibt es einen eigenen [SIP-Labortest](docs/telephony.md) mit LiveKit Agents auf Linux. Er verwendet keine externe Rufnummer. Hinweise zu Modellquellen und Nutzungsbedingungen stehen in den [Betriebshinweisen](docs/operations.md).

## Was im System passiert

```mermaid
flowchart TD
    Phone["SIP-Nebenstelle 7000"] --> LK["LiveKit SIP und Agents"]
    LK --> VAD["Silero erkennt Sprechpausen"]
    VAD --> ASR["Whisper · Speech-to-Text"]
    Web["Browser und Mikrofon"] --> API["FastAPI"]
    API --> ASR
    Plate["Foto eines Typenschilds"] --> OCR["Bildprüfung und OCR"]
    OCR --> API
    ASR --> Core["Dialog mit Versionsprüfung"]
    API --> Core
    Core --> Search["Stationsfilter und hybride Suche"]
    Search --> PG["PostgreSQL · Volltext und pgvector"]
    PG --> Source["Quelle mit Versionsnummer"]
    Source --> Decision{"Bestätigung erhalten?"}
    Decision -->|Ja| Ticket["Transaktion und Ticket"]
    Decision -->|Unklar| Clarify["Rückfrage oder Servicehinweis"]
    Decision -->|Nein| Cancel["Vorgang abbrechen"]
    Core --> Voice["Piper · Text-to-Speech"]
    Voice --> LK
    Voice --> Web
```

| Bereich | Technischer Beitrag |
| --- | --- |
| [Telefonie](werkdialog/voice/worker.py) | Inbound-Trunk, eigene Dispatch-Regel, Sprachaktivitätserkennung, lokale [LiveKit-Adapter](werkdialog/voice/adapters.py) für Whisper und Piper |
| [Dokumentensuche](werkdialog/retrieval.py) | 18 versionierte Artikel, deutsche PostgreSQL-Volltextsuche, GIN-Index, normalisierte 384-dimensionale MiniLM-Vektoren, pgvector und HNSW-Index, Rangfusion und Neusortierung |
| [Dialog](werkdialog/dialogue.py) | Begrenzter Zustandsautomat, Quellenprüfung, explizite Bestätigung, Schutz vor konkurrierenden und wiederholten Anfragen |
| [Datenhaltung](werkdialog/db.py) | SQLAlchemy mit vier Tabellen und [drei Alembic-Migrationen](alembic/versions), Statusfolge und getrennte Gesprächskanäle |
| [Computer Vision und OCR](werkdialog/vision.py) | Bildgröße, Kontrast, Laplace-Varianz, Polarität, Skalierung und Tesseract mit begrenztem Zeichensatz. Eine Übernahme erfordert eine Bestätigung im Browser. |
| [C#-Client](clients/StationDesk/Program.cs) | .NET-Konsolenanwendung für die Stationserkennung und eine lesende Handbuchabfrage über HTTP |
| [Qualitätssicherung](.github/workflows/voice.yml) | Python-Tests, Ruff, mypy, Playwright, Migrationsprüfung, Docker Compose, .NET und ein lokaler Anruf über SIP/RTP |

Die trainierten Modelle übernehmen Sprachverarbeitung und semantische Suche. Die Entscheidung über ein Ticket ist als überprüfbare Geschäftsregel implementiert. Ein generatives LLM oder ein externer KI-Schlüssel wird für diesen Ablauf nicht benötigt.

## Was die Tests zeigen

**Dokumentensuche.** Die Tabelle zählt den richtigen Artikel auf Platz eins vor der Mindestprüfung. Der Entwicklungssatz wurde zum Abstimmen der Suche verwendet. Im Zusatztest wurden die Regeln unverändert auf neue Formulierungen angewendet.

| Verfahren | [Entwicklung](benchmarks/search.json) · 24 Störungen | [Zusatztest](benchmarks/challenge.json) · 18 Störungen |
| --- | ---: | ---: |
| Deutsche Volltextsuche | 22 | 11 |
| pgvector | 21 | 14 |
| Reciprocal Rank Fusion | 23 | **15** |
| Fusion mit Neusortierung | **24** | 14 |

Nach Prüfung der Mindestwerte bleiben im Zusatztest **11 richtige Vorschläge**, drei falsche und vier Rückfragen. Bei drei von sechs fachfremden Anfragen verzichtet die Suche auf einen Vorschlag. Das Wort „Kamera“ kann beispielsweise auch in einer privaten Kaufanfrage vorkommen. Für einen breiteren Einsatz braucht es mehr Gegenbeispiele und eine unabhängige Validierung. Die [Auswertung](docs/evaluation.md) zeigt auch, wann die einfachere Rangfusion besser abschneidet.

**Spracherkennung.** Zwölf synthetische deutsche Aussagen wurden über den Telefoncodec G.711 μ-law mit 8 kHz verarbeitet. Zehn beschreiben Störungen, zwei sind Antworten auf die Bestätigungsfrage.

| CPU-Modell | Richtiger Artikel | Wortfehlerrate über alle 12 Aussagen | Median der Transkription |
| --- | ---: | ---: | ---: |
| [Whisper Base](benchmarks/speech.json) | 8/10 | 18,87 % | 1.464,5 ms |
| [Whisper Small](benchmarks/speech-small.json) | 10/10 | 5,66 % | 2.895,5 ms |

Beide Modelle erkannten „Nein, danke“ im Codec-Test als „Mein Danke“. Darauf folgt eine Rückfrage. Keine dieser Messungen belegt eine Erkennungsrate für echte Telefonate im Produktionslärm.

**Prüfbarer Ablauf.** [GitHub Actions](https://github.com/hosseinAT/werkdialog-ai/actions/workflows/voice.yml) startet PostgreSQL, führt Upgrade, Downgrade und erneutes Upgrade aus und testet die Anwendung. Der Telefonietest prüft sowohl hörbare RTP-Antworten als auch den resultierenden Datenbankzustand. Die [Quelldaten](data) sind vollständig synthetisch.

## Weiterführende Dokumentation

- [Telefonielabor mit SIP, RTP, LiveKit und Silero](docs/telephony.md)
- [Lokale Entwicklung, C# und Tests](docs/development.md)
- [Auswertungsmethode und Fehleranalyse](docs/evaluation.md)
- [Datenmodell, Datenschutz und Betrieb](docs/operations.md)
- [HTTP-Beispiele für Suche, Entwurf, Bestätigung und Status](docs/api.md)
