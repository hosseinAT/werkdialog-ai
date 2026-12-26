# Entwicklung und Qualitätssicherung

Für die Webdemo genügt [Docker Compose](../README.md#demo-starten). Die folgende Anleitung richtet eine getrennte Testumgebung für Entwicklung und Telefonie ein. Die Befehle setzen Linux x86-64, Python 3.12 mit venv, Docker, Bash, OpenSSL, Tesseract mit dem Sprachpaket `eng` und freie lokale Ports voraus. Für die Audiobibliotheken siehe [Dockerfile](../Dockerfile). Python 3.12 wird wegen `audioop` für die G.711-Teststrecke verwendet.

## Testumgebung vorbereiten

Alle Befehle aus dem Projektstamm und in derselben Shell ausführen. Der Datenbankcontainer erhält kein dauerhaftes Volume. Beim Stoppen wird diese Testinstanz entfernt.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export WD_ASR=base
python -m werkdialog.assets

test_pw=$(openssl rand -hex 24)
docker run -d --rm --name wd-disposable-test \
  -e POSTGRES_PASSWORD="$test_pw" -e POSTGRES_DB=werkdialog_test \
  -p 127.0.0.1:15432:5432 pgvector/pgvector:pg17
export WD_DATABASE_URL="postgresql+psycopg://postgres:$test_pw@127.0.0.1:15432/werkdialog_test"
until docker exec wd-disposable-test pg_isready -U postgres -d werkdialog_test; do sleep 1; done
alembic upgrade head
alembic check
python -m werkdialog.retrieval
```

Die Dateien `requirements.txt` und `requirements-dev.txt` legen die Laufzeit- und Testabhängigkeiten einschließlich indirekter Bibliotheken fest. Die Modellgewichte sind separat. [assets.py](../werkdialog/assets.py) prüft auch bereits heruntergeladene Dateien. Ein neuer Download wird erst nach erfolgreichem Prüfsummenvergleich an den Zielort verschoben.

## Prüfen

```bash
ruff check .
ruff format --check .
mypy werkdialog
python -m werkdialog openapi | diff -u docs/openapi.json -
python -m pytest -q --cov=werkdialog --cov-report=term-missing --cov-fail-under=80
python -m playwright install --with-deps --only-shell chromium
python scripts/browser_check.py
bash scripts/sip_lab.sh
python -m werkdialog.evaluation
```

Die Tests erwarten eine Datenbank mit Endung `_test`. Keine bestehende Arbeitsdatenbank verwenden. Der Browsertest startet selbst einen temporären Server auf Port 18067. Er prüft OCR, Wechsel des Prüfplatzes, Spracherkennung, Audioausgabe, Ticketstatus, Suchmodi, beide Vergleiche, eine synthetische Mikrofonquelle und die Breite im mobilen Format. Die Ausgabe der Python-Testabdeckung enthält die getrennten Prozesse von Browser und SIP-Labor nicht.

Für eine interaktive Sitzung `python -m werkdialog serve` ausführen. Für einen zweiten Vergleich der Spracherkennung die Befehle aus [Auswertung](evaluation.md) nutzen. Zur Bereinigung ausschließlich den oben erzeugten Testcontainer mit `docker stop wd-disposable-test` stoppen und `unset WD_DATABASE_URL test_pw` ausführen.

## .NET-Stationsclient

Der [C#-Client](../clients/StationDesk/Program.cs) benötigt das .NET-10-SDK und einen laufenden lokalen Dienst unter `127.0.0.1:8040`. Der Client legt keine Tickets an. `--check` lädt das Musterschild von der API, übergibt es an die OCR und prüft, ob die Suche an der erkannten Station den Artikel OPT-12 liefert.

```bash
dotnet build clients/StationDesk -c Release
dotnet run -c Release --project clients/StationDesk -- --check
dotnet run -c Release --project clients/StationDesk -- AOI-01 "Das Bild ist unscharf"
dotnet run -c Release --project clients/StationDesk -- --scan schild.png
```

Für `--scan` eine synthetische PNG- oder JPEG-Datei verwenden. Rückgabewert 0 bedeutet Erfolg, 1 einen Anwendungsfehler, 2 einen Aufruffehler, 3 eine unklare Zuordnung und 4 einen Abbruch oder ein Zeitlimit.

## Änderungen nachvollziehbar halten

1. Einen neuen Artikel in [knowledge.json](../data/knowledge.json) mit eindeutiger Kennung ergänzen. Für Änderungen an bestehenden Artikeln die Revision erhöhen. Der Import verweigert einen Stationswechsel unter gleicher Kennung.
2. `python -m werkdialog.retrieval` erneut ausführen. Ein identischer Import ist wiederholbar. Das Entfernen eines Eintrags aus der Datei löscht keine historischen Datensätze. Nach einem Wechsel des Embedding-Modells oder der Vorverarbeitung mit derselben Dimension alle Vektoren mit `python -m werkdialog.retrieval --reindex` neu berechnen. Der normale Import überspringt unveränderte Artikel.
3. Neue Beispielanfragen und passende Regressionstests ergänzen. Die ursprünglichen Messwerte bleiben als Referenz erhalten. Änderungen an strukturellen Annahmen wie der Artikelanzahl erfordern angepasste Tests.
4. Bei einer Änderung des Datenmodells eine neue Alembic-Revision mit Vor- und Rückmigration anlegen. Den Rückweg ausschließlich in einer wegwerfbaren Testdatenbank prüfen. Die CI baut diese Datenbank für jeden Lauf neu auf.
5. Bei Änderungen des HTTP-Vertrags `python -m werkdialog openapi > docs/openapi.json` ausführen und die Unterschiede prüfen.

Eine [Regeldatei für Cursor](../.cursor/rules/werkdialog.mdc) beschreibt die Grenzen für Änderungen an Dialog und Datenmodell.
