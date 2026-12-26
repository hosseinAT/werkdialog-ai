# Datenmodell und Betriebsgrenzen

WerkDialog ist ein lokal ausführbarer Prototyp mit synthetischen Servicefällen. Er ist für die Demonstration an einem einzelnen Rechner eingerichtet. Keine realen Kundengespräche, Namen, Produktionsunterlagen, Kennzeichen oder Telefonnummern eingeben. Die Entscheidung über ein Ticket ist keine Störungsdiagnose, keine Sicherheitsfunktion und keine Maschinenfreigabe. Die Anwendung gibt keine Steuerbefehle an Anlagen aus.

## Gespeicherte Objekte

| Tabelle | Aufgabe | Schutz gegen widersprüchliche Zustände |
| --- | --- | --- |
| `article` | Stationskennung, Artikel, Revision, Team, Text, Embedding und Suchvektor | Artikelcode als Schlüssel. Der Import prüft neue Revisionen und unveränderte Stationen. |
| `inquiry` | Kanal, Station, Phase, Version, Rückfragen und aktuelle Artikelreferenz | Zeilensperre pro Gespräch. Endzustände sind für weitere Befehle gesperrt. |
| `turn` | Befehlskennung, Reihenfolge, Ergebniscode, Zeitmessung und strukturierte Serverantwort | Zusammengesetzter Primärschlüssel aus Gespräch und Befehl, eindeutige Reihenfolge pro Gespräch |
| `ticket` | Gespräch, Prüfplatz, Artikelrevision, Team, Titel und Status | Eindeutige Gesprächsreferenz. Nur `open` → `assigned` → `resolved` ist erlaubt. |

Migration [001](../alembic/versions/001_knowledge.py) bereitet pgvector und die Artikeltabelle vor. [002](../alembic/versions/002_dialogue.py) ergänzt Vorgänge, Schritte und Tickets. [003](../alembic/versions/003_hybrid.py) erstellt den berechneten deutschen Suchvektor sowie GIN- und HNSW-Indizes. Ein Downgrade ist ein destruktiver Test und wird in der CI nur auf einer eigens gestarteten Datenbank ausgeführt.

## Wenn zwei Antworten gleichzeitig eintreffen

`handle` öffnet eine Transaktion und sperrt das Gespräch über `SELECT FOR UPDATE`. Liegt die Befehlskennung schon vor, gibt die Anwendung die gespeicherte Antwort zurück. Andernfalls müssen Gesprächsversion und Zustand passen. Bei der Bestätigung liest die Anwendung den Artikel mit einer geteilten Zeilensperre erneut. Eine geänderte Revision verwirft den Entwurf. Nach einer gültigen Zustimmung werden Ticket und Antwort in derselben Transaktion gespeichert.

Bei zwei unterschiedlichen Befehlen derselben Version gewinnt der zuerst unter Sperre verarbeitete Befehl. Die zweite Anfrage erhält 409. Eine spätere Ablehnung kann ein bereits angelegtes Ticket nicht über die Sprachverarbeitung zurücknehmen. Diese Semantik und die Wiederholung identischer Anfragen sind in den [Parallelitätstests](../tests/test_workflow.py) geprüft.

## Datenfluss

- Der Browser zeigt die Nutzeräußerung und das bearbeitbare Transkript für die laufende Sitzung an. Audio, Text und Bild werden zur lokalen Verarbeitung übertragen. Es gibt keine Anwendungstabelle für die Nutzereingabe oder das Rohmaterial.
- `turn.result` enthält die Antwort des Servers, den ausgewählten Artikel und gegebenenfalls die Ticketkennung. Die Ereignis-API liefert nur reduzierte Statusinformationen. Tags, Zeitangaben und technische Kennungen können dennoch sensibel sein.
- Der LiveKit-Worker deaktiviert die Aufzeichnung von Audio, Transkripten, Protokollen und Traces für die Agentensitzung. Infrastrukturkomponenten können eigene Betriebsprotokolle führen. Die Anwendung startet keinen externen Telefondienst.
- Die Webdemo bindet den Hostport an `127.0.0.1`. Die Datenbank hat in Compose keine Hostfreigabe. Uvicorn läuft ohne Zugriffsprotokoll. Lokale Prozesse können die API weiterhin aufrufen. Es gibt keine Mehrbenutzeranmeldung oder Rollenprüfung.
- `docker compose stop` behält Modelle und Daten. Es gibt keine automatische Löschfrist. Für einen vollständigen, absichtlichen Reset des eigenen Demobestands entfernt `docker compose down -v` unwiderruflich die zugehörigen Datenbank- und Modellvolumes. Zuerst Projekt und Sicherungsbedarf prüfen. Die lokale `.env` bleibt bestehen.

## Modellquellen und Abhängigkeiten

Das Repository enthält weder Gewichte noch Aufnahmen. Das [Downloadmodul](../werkdialog/assets.py) verwendet feste Revisionen und SHA-256-Prüfsummen. Beim erstmaligen Start ruft es die Dateien von Hugging Face ab. Vorhandene gültige Dateien werden wiederverwendet. Der Modellabruf und die Installation benötigen Netzwerkkonnektivität. Die Spracherkennung, Sprachsynthese, OCR und Vektorisierung laufen lokal.

| Funktion | Modell | Optionaler Pfad |
| --- | --- | --- |
| Speech-to-Text | [Faster-Whisper Base](https://huggingface.co/Systran/faster-whisper-base) | `WD_WHISPER` |
| Größere Alternative | [Faster-Whisper Small](https://huggingface.co/Systran/faster-whisper-small), aktiv mit `WD_ASR=small` | `WD_WHISPER_SMALL` |
| Semantische Suche | [Multilingual MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2), ONNX mit AVX2 | `WD_EMBED` |
| Text-to-Speech | [Piper, deutsche Modellkarte](https://huggingface.co/rhasspy/piper-voices/blob/main/de/de_DE/pavoque/low/MODEL_CARD) | `WD_PIPER` |

Für die gewählte Stimme weist die Modellkarte beim Trainingsdatensatz auf CC BY-NC-SA hin. Die Demo dient der technischen Erprobung. Vor einer Weitergabe von Sprachmaterial oder einem kommerziellen Einsatz die konkreten Rechte an Stimme, Datensatz, Gewichten und Bibliotheken prüfen. Die Demo erteilt keine Nutzungsrechte Dritter. Bei einigen Lauten kann Piper eine fehlende Phonemzuordnung melden. Verständlichkeit und Aussprache sind separat zu prüfen.

## Vor einem produktiven Einsatz

Ein Betreiber müsste insbesondere eine Rechtsgrundlage und Information der Anrufenden, Aufbewahrung und Löschung, Identitäts- und Rechteverwaltung, gesicherte Transportwege, Abgrenzung von Telefonie und internen Diensten, Schlüsselverwaltung, Missbrauchsschutz, Betriebsüberwachung und eine echte Weiterleitung an das Serviceteam klären. Arbeitsplatzgeräusche, Dialekte, Fehlannahmen und Last sind mit dafür freigegebenen Daten zu untersuchen. Für risikoreiche Vorgänge ist ein zusätzlicher, unabhängiger Bestätigungskanal sinnvoll. Das Projekt bescheinigt keine DSGVO-Konformität.
