# WerkDialog AI

**Deutschsprachiger Voicebot für die Störungsannahme an optischen Prüfanlagen.**

Der Assistent verarbeitet deutschsprachige Meldungen per Telefon, ordnet sie dem Handbuch der jeweiligen Station zu und fragt vor dem Anlegen eines Servicetickets ausdrücklich nach.

Die Sprachpipeline verbindet LiveKit Agents, SIP-Telefonie, Silero VAD, Whisper und Piper. SQLAlchemy und Alembic verwalten das Datenmodell. Die hybride Suche verbindet PostgreSQL-Volltextsuche und pgvector mit einem multilingualen ONNX-Modell.

Das Projekt verwendet synthetische Anlagen und Servicefälle. Der SIP-Test ist für ein isoliertes Linux-Labor ohne externe Rufnummer ausgelegt.

```sh
python -m pip install -r requirements-dev.txt
python -m werkdialog.assets
alembic upgrade head
python -m werkdialog.retrieval
bash scripts/sip_lab.sh
```

Erforderlich sind Python 3.12, eine separate PostgreSQL-17-Testdatenbank mit pgvector, `WD_DATABASE_URL` im Format `postgresql+psycopg://...` sowie Docker unter Linux für den SIP-Test. Die lokale SIP-Nebenstelle 7000 ist für den Prüfplatz AOI-01 vorgesehen. Das Labor legt ein synthetisches Ticket in der konfigurierten Datenbank an.

Die Modelldateien werden separat heruntergeladen und anhand ihrer Prüfsummen kontrolliert. Für die Stimme gelten die Hinweise der [Piper-Modellkarte](https://huggingface.co/rhasspy/piper-voices/blob/main/de/de_DE/pavoque/low/MODEL_CARD).

## Webdemo

Mit Docker Desktop und Linux-Containern unter Windows `Start-Demo.cmd` öffnen. Unter Linux oder macOS `bash start.sh` ausführen. Die Demo läuft auf [localhost](http://127.0.0.1:8040). Beim ersten Start werden drei Modelle heruntergeladen. Ausschließlich mit synthetischen Testdaten verwenden.

![Auswahl eines Handbuchartikels vor der Bestätigung](docs/leitstand.png)
