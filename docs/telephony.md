# Telefonielabor

Das Labor prüft eingehende deutschsprachige Anrufe an der synthetischen Nebenstelle **7000**. Der Prüfplatz ist für diesen Trunk fest auf AOI-01 eingestellt. Der Browser hat einen eigenen HTTP-Eingang. Beide Kanäle benutzen dasselbe Dialogmodul.

## Ausführen

Eine isolierte Linux-Testmaschine mit Docker, Bash, curl und OpenSSL verwenden. Die [Entwicklungsumgebung](development.md) mit einem eigenen Testschema vorbereiten. Die Datenbank muss die Migrationen und 18 Artikel enthalten. Anwendung, Worker und Labor aus dem Projektstamm starten.

```bash
bash scripts/sip_lab.sh
```

Das [Startskript](../scripts/sip_lab.sh) erzeugt kurzlebige Zugangsdaten, startet Redis, LiveKit Server und die SIP-Brücke und konfiguriert den Inbound-Trunk. Der Worker registriert sich als `werkdialog`. Eine individuelle Dispatch-Regel weist jedem Anruf einen eigenen Raum und dem Raum den Worker zu. Der Client ruft nur das feste Loopback-Ziel an. Für diese Prüfung sind keine SIP-Providerdaten erforderlich.

| Dienst | Anschlüsse im Labor |
| --- | --- |
| SIP-Signalisierung | 15060, UDP |
| RTP zur SIP-Brücke | 16000–16100, UDP |
| LiveKit und Medien | 17880, 17881 und 17900–17950 |
| Redis | 16379 |
| Agent-Status | 18081 |

Die Container benutzen das Hostnetzwerk für die Medienübertragung. Nur in einer isolierten Testumgebung ohne eingehende externe Netzfreigaben ausführen. Die erlaubte Quelladresse des Trunks ist `127.0.0.1/32`. Das Skript räumt die drei Laborcontainer und seine temporäre Konfiguration beim Beenden auf. Gesprächsdaten in der Testdatenbank bleiben für die Kontrolle erhalten.

## Medien und Entscheidungen

```mermaid
sequenceDiagram
    participant P as SIP-Testclient
    participant L as LiveKit SIP
    participant A as Agent
    participant D as Dialog und PostgreSQL
    P->>L: INVITE mit PCMU
    L->>A: Raum und Agent zuordnen
    L-->>P: 200 OK
    P->>L: ACK
    A->>D: Gespräch öffnen
    A-->>P: Begrüßung über die Brücke
    P->>L: RTP mit Störungsmeldung
    L->>A: Audio im Raum
    A->>D: Erkannte Meldung prüfen
    D-->>A: Entwurf OPT-12
    A-->>P: Gesprochene Rückfrage
    P->>L: Antwort als RTP
    L->>A: Audio im Raum
    A->>D: Entscheidung mit Version
    alt Explizite Zustimmung
        D-->>A: Ticket angelegt
    else Ablehnung oder unklarer Wortlaut
        D-->>A: Abbruch oder Rückfrage
    end
    A-->>P: Ergebnis über die Brücke
    P->>L: BYE
```

Der [Testclient](../scripts/lab_call.py) erzeugt synthetische Sprache und sendet 160 Samples pro 20-ms-Paket als G.711 μ-law mit 8 kHz. Die Brücke stellt Audio im LiveKit-Raum bereit. Silero VAD grenzt Sprecherbeiträge ab. Der Adapter mischt bei Bedarf auf Mono, resampelt auf 16 kHz und ruft Faster-Whisper lokal auf. Piper wandelt die Antwort in PCM um. Die Modelle laufen außerhalb der asynchronen Ereignisschleife. Die Erkennung erfolgt nach Sprechpausen. Während einer Ausgabe ist die Unterbrechung der Ansage deaktiviert.

In [worker.py](../werkdialog/voice/worker.py) führt `on_user_turn_completed` die Geschäftslogik aus. `StopResponse` beendet die automatische Antwortverarbeitung. Der Bot kann nur vordefinierte Ansagen und geprüfte Artikelinformationen verwenden. Es gibt keinen freien SQL-Zugriff über Sprachbefehle.

## Was als erfolgreicher Test zählt

- SIP meldet 200 und das Testtelefon empfängt drei Abschnitte mit Sprachenergie. Die Messung prüft die Audiopräsenz. Sie beurteilt weder Aussprache noch semantische Qualität des Rückkanals.
- Beim positiven Anruf müssen die gespeicherten Ereignisse `proposed` und `accepted` vorliegen. Genau ein Ticket muss auf `OPT-12` verweisen.
- Beim negativen Anruf sind `declined` oder `unclear` nach dem Vorschlag zulässig. Keine Variante darf ein Ticket erzeugen. Das Testtelefon beendet den Anruf nach der Antwort.
- Die Eindeutigkeitsprüfung setzt voraus, dass währenddessen keine weiteren Anrufe in dieselbe Testdatenbank geschrieben werden.

Die Prüfergebnisse stehen in [GitHub Actions](https://github.com/hosseinAT/werkdialog-ai/actions/workflows/voice.yml) im Schritt **Exercise a real local SIP and RTP call**. Bei einem Fehler zuerst freie Ports und die Registrierung des Workers prüfen. Ein Webtest allein verifiziert keine SIP-Verbindung.

**Grenze des Labors.** Ein öffentlicher Telefonanschluss, TLS/SRTP mit einem Carrier, Nebenstellen einer echten Anlage, Gesprächsweiterleitung an Menschen und produktive Last sind nicht Bestandteil des Tests. Der Zustand `handoff` fordert zur persönlichen Klärung auf.

## Schnittstellenreferenzen

[LiveKit · SIP-Server](https://docs.livekit.io/transport/self-hosting/sip-server/) · [Inbound-Trunk](https://docs.livekit.io/telephony/accepting-calls/inbound-trunk/) · [Dispatch-Regeln](https://docs.livekit.io/telephony/accepting-calls/dispatch-rule/) · [Agent-Dispatch](https://docs.livekit.io/agents/server/agent-dispatch/) · [Agentenknoten](https://docs.livekit.io/agents/logic/nodes/)
