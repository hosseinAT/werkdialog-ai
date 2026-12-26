# HTTP-Schnittstelle

Der Dienst akzeptiert auf dem lokalen Rechner Anfragen an `http://127.0.0.1:8040`. Der vollständige [OpenAPI-Vertrag](openapi.json) liegt auch unter `/openapi.json`. Alle Beispiele sind synthetisch. Zur Ausführung der folgenden Sequenz werden Bash, curl und jq benötigt.

## Vollständiger Servicevorgang

```bash
set -euo pipefail
base=http://127.0.0.1:8040/v1
post() { curl -fsS -H 'Content-Type: application/json' --data "$2" "$base/$1"; }

post search '{"station":"AOI-01","mode":"hybrid","query":"Das Bild ist zu dunkel"}' \
  | jq '{eligible,first:.hits[0].source.code}'

call=$(post calls '{"station":"AOI-01"}' | jq -er .id)
draft=$(post "calls/$call/turn" '{"version":0,"text":"Die Beleuchtung ist ausgefallen."}')
jq -e '.phase=="confirm" and .source.code=="OPT-12" and .ticket_id==null' <<<"$draft"

# Nur für die synthetische Testbestätigung. Für jeden neuen Vorgang eine neue UUID.
receipt='{"command_id":"ce9407b3-7727-4e27-a53d-9f9e01261d9c","version":1,"text":"Ja bitte"}'
ticket=$(post "calls/$call/turn" "$receipt" | jq -er .ticket_id)
again=$(post "calls/$call/turn" "$receipt" | jq -er .ticket_id)
test "$ticket" = "$again"

curl -fsS "$base/calls/$call/events" | jq
post "tickets/$ticket" '{"status":"assigned"}'
post "tickets/$ticket" '{"status":"resolved"}'
```

`version` bezieht sich auf den zuletzt gesehenen Zustand des Gesprächs. Eine neue Meldung erhält eine neue `command_id`. Bei einem Verbindungsfehler wird dieselbe Anfrage einschließlich UUID wiederholt. Pro Gespräch ist die erste quittierte Antwort für diese UUID maßgeblich. Eine Wiederholung mit geändertem Inhalt ist deshalb unzulässig und würde die alte Antwort liefern. Wird keine ID übermittelt, vergibt der Server eine neue. In diesem Fall fehlt dem aufrufenden Client die ID für eine Wiederholung.

## Medien und OCR

```bash
base=http://127.0.0.1:8040/v1
scratch=$(mktemp -d)
curl -fsS "$base/samples/light" -o "$scratch/probe.wav"
curl -fsS -H 'Content-Type: audio/wav' --data-binary "@$scratch/probe.wav" "$base/speech"
curl -fsS "$base/plates/2" -o "$scratch/schild.png"
curl -fsS -H 'Content-Type: application/octet-stream' --data-binary "@$scratch/schild.png" "$base/ocr"
rm "$scratch/probe.wav" "$scratch/schild.png"
rmdir "$scratch"
```

| Pfad | Verhalten |
| --- | --- |
| `GET /healthz` | Liefert Version, Schema und Zahl der Artikel. Die Sprachmodelle werden beim ersten Audiozugriff initialisiert. |
| `POST /v1/search` | Modi `text`, `vector`, `rrf`, `hybrid`. Nur die letzte Variante berechnet `eligible`. |
| `POST /v1/speech` | PCM-WAV, Mono, 16 Bit, 0,2 bis 18 s, Abtastrate 8 / 16 / 22,05 / 24 / 44,1 / 48 kHz |
| `POST /v1/ocr` | PNG oder JPEG, mindestens 40 Pixel pro Seite, maximal vier Millionen Pixel. Ausgabe enthält ausschließlich Kennung, Prüfwerte und Hinweis. |
| `GET /v1/calls/{id}/audio/{version}` | Nur Begrüßung oder bereits vorhandene Systemantwort als WAV |
| `GET /v1/calls/{id}/events` | Reihenfolge, Ergebnis, Verarbeitungszeit und Zeitpunkt |
| `GET /v1/tickets` | Neueste 100 Tickets, absteigend nach Erstellungszeit |
| `GET /v1/benchmarks` | Vorab gespeicherte Messungen aus dem Repository |

**Größen und Fehler.** Schreibende Anfragen erfordern `Content-Length` und den korrekten Inhaltstyp. Maximal 8.192 Byte JSON oder 2.000.000 Byte Binärinhalt. Fehler 409 meldet einen Versions- oder Statuskonflikt bzw. ausgelastete Sprachverarbeitung. Auf 413 Größe und Übertragung prüfen, auf 415 den Inhaltstyp und auf 422 den eigentlichen Inhalt. Eine nicht vorhandene Ressource führt zu 404.
