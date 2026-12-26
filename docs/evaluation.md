# Auswertung und Fehleranalyse

## Methode

Die 18 Artikel umfassen 14 Fälle für AOI-01 und vier für AOI-02. Die Tests stellen drei getrennte Fragen. Wird der passende Artikel oben angezeigt? Liefert der Bot nach der Mindestprüfung einen sinnvollen Vorschlag? Bleibt die Entscheidung nach der Umwandlung von Audio in Text richtig?

1. [Entwicklung](../data/queries.json) enthält 24 Störungen und sechs fachfremde Anfragen. Hier wurden Schwellenwerte und Gewichtung entwickelt.
2. [Zusatztest](../data/challenge.json) enthält pro Artikel eine neu formulierte Frage sowie sechs fachfremde Anfragen, teilweise mit ähnlichen Begriffen. Die ursprüngliche Suche wurde für diesen Lauf unverändert übernommen. Beide Sätze sind synthetisch und öffentlich einsehbar.
3. [Sprachproben](../data/utterances.json) prüfen zehn Meldungen der ersten Station, eine Zustimmung und eine Ablehnung mit derselben synthetischen Stimme. Keine Aufnahme stammt aus einem realen Werk.

## So entsteht die Rangfolge

Im [Suchmodul](../werkdialog/retrieval.py) wird die Station in beiden SQL-Abfragen gefiltert. PostgreSQL vergleicht deutsche Lexeme aus Titel, Begriffen und Antwort per `ts_rank_cd`. Der zweite Zweig vergleicht den Anfragevektor mit normalisierten Artikeldaten aus Titel und Begriffen über die Kosinusdistanz. Pro Zweig werden höchstens zehn Kandidaten ausgewählt. Die Vektoren entstehen durch maskiertes Mittelwert-Pooling und L2-Normierung der MiniLM-Ausgabe.

Für jeden gefundenen Artikel ergibt sich der Fusionswert aus der Summe `1 / (30 + Rang)` je vorhandener Trefferliste. Ein fehlender Rang liefert keinen Beitrag. Die Hybridvariante addiert `0,024 × Spezifität`. Für jeden genau übereinstimmenden Begriff aus Titel und Schlagwörtern geht der Kehrwert der Anzahl passender Dokumente im Kandidatensatz in die Spezifität ein. Seltene Begriffe gewinnen dadurch Gewicht.

Ein Entwurf benötigt einen Volltexttreffer mit mindestens 0,30 Kosinusähnlichkeit oder mindestens 1,8 Spezifität. Alternativ genügt eine Kosinusähnlichkeit von 0,65. Die Werte sind Heuristiken. Im eigentlichen Gespräch gelten zusätzlich Regeln für pauschale Meldungen, Abbruch, erneute Rückfragen und manuelle Klärung.

## Messergebnisse

| Prüfgröße | Entwicklung | Zusatztest |
| --- | ---: | ---: |
| Fachfälle mit richtigem ersten Hybridtreffer | 24/24 | 14/18 |
| Richtiger Artikel unter den ersten drei | 24/24 | 17/18 |
| Richtiger Vorschlag nach Mindestprüfung | 24/24 | 11/18 |
| Falscher Vorschlag bei einem Fachfall | 0/24 | 3/18 |
| Kein Vorschlag bei einem Fachfall | 0/24 | 4/18 |
| Kein Vorschlag bei fachfremder Frage | 6/6 | 3/6 |

Eine Frage zum Speicher kann wegen des Wortes „Bilder“ fälschlich der Optik zugeordnet werden. „Ich brauche eine neue Kamera für den Urlaub“ löst ebenfalls einen unpassenden Vorschlag aus. Im Zusatztest trifft die reine Rangfusion öfter den ersten Platz als die Neusortierung (15 gegenüber 14). Die Neusortierung erzielt dagegen 17 statt 16 Treffer in den ersten drei Plätzen. Als nächster Versuch bietet sich ein Auswahldialog zwischen ähnlich bewerteten Artikeln an. Für dessen Bewertung wird ein weiterer, zurückgehaltener Datensatz benötigt.

Die gemessenen Suchzeiten enthalten Encodierung, Datenbankabfrage und Auswertung je nach Modus. Sie werden über alle Fragen eines Satzes einschließlich fachfremder Fragen ermittelt. Es gibt keinen Lasttest. Bei 18 Artikeln kann der PostgreSQL-Planer einen vollständigen Tabellenscan bevorzugen. Die Existenz des HNSW- und GIN-Indexes beweist keinen Geschwindigkeitsvorteil.

## Vom Sprachsignal zum Ticketvorschlag

Piper mit festen Syntheseparametern erzeugt Audio. Nach Resampling auf 8 kHz folgt ein G.711-μ-law-Rundlauf. Der Test dekodiert die Samples, resampelt auf 16 kHz und führt Whisper auf der CPU in INT8 aus. Diese Messung enthält weder Netzwerkstörungen noch die Gesprächssteuerung. Die tatsächliche Übertragung prüft das [SIP-Labor](telephony.md).

Die Wortfehlerrate ist die Summe der Wortersetzungen, Einfügungen und Löschungen geteilt durch die Zahl der Referenzwörter. Großschreibung und Satzzeichen spielen nach Normalisierung keine Rolle.

| Modell | Wortfehler | Artikel korrekt | Median Erkennung |
| --- | ---: | ---: | ---: |
| Base | 10/53 | 8/10 | 1.464,5 ms |
| Small | 3/53 | 10/10 | 2.895,5 ms |

Base verwechselt im Beispiel „unscharf“ mit „unschauf“. Der richtige Handbuchartikel geht verloren. Small ordnet diesen Fall richtig zu. Beide liefern bei der negativen Probe „Mein Danke“. Die exakte Liste zulässiger Zustimmungen enthält diesen Wortlaut nicht. Die Anwendung fragt nach. Eine fälschlich als gültige Zustimmung erkannte Äußerung bleibt ein Restrisiko. Bei der Webvariante kann das Transkript vor dem Senden bearbeitet werden.

## Messung wiederholen

Nach [Vorbereitung](development.md) in der gleichen Shell ausführen.

```bash
WD_ASR=base python -m werkdialog.assets
WD_ASR=base python -m werkdialog.evaluation
WD_ASR=small python -m werkdialog.assets
WD_ASR=small python -m werkdialog.evaluation
```

Die Dateien unter `runtime/reports` enthalten Einzelfälle und Laufzeiten. Beide Läufe schreiben die identischen Suchaufgaben unter denselben Dateinamen. Die Sprachläufe erzeugen getrennte Dateien `speech.json` und `speech-small.json`. Die Webansicht liest ausschließlich die versionierten [Referenzberichte](../benchmarks). CPU, Laufzeitbibliotheken und Modellversionen können die Ergebnisse beeinflussen.
