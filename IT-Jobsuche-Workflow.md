# IT-Jobsuche-Workflow — Funktionsweise und Fixes

Dokumentation des n8n-Workflows, der automatisch neue IT-/DevOps-Stellenangebote der Bundesagentur für Arbeit sucht, gegen bereits gesehene Jobs abgleicht und nur echte Neuzugänge per Telegram meldet.

## Was der Workflow macht

```
Manuell starten
   ├─→ Arbeitsagentur IT Jobs (API) ────→ Parse IT Jobs ──┐
   ├─→ Arbeitsagentur DevOps Jobs (API) → Parse DevOps Jobs ┤
   │                                        Jobs zusammenfuegen (Append)
   └─→ Get row(s) (Data Table "seen_jobs")                    │
              │                                               │
              └──────────────→ Compare Datasets ←─────────────┘
                            Input B                Input A
                                 │
                        Ausgang "In A only" (= neue, unbekannte Jobs)
                              ↙              ↘
                       Insert row      Nachricht formatieren
                    (in seen_jobs)              │
                                          Telegram senden
```

Zwei parallele API-Abfragen holen aktuelle Stellenangebote, ein zweiter unabhängiger Zweig liest gleichzeitig alle bereits bekannten Jobs aus einer persistenten Data Table. `Compare Datasets` vergleicht beide Listen und gibt nur das aus, was wirklich neu ist. Neue Jobs werden gespeichert (damit sie beim nächsten Lauf nicht erneut gemeldet werden) und per Telegram verschickt.

## Die drei Fehler im ursprünglichen Aufbau

### 1. `Get row(s)` hing an der falschen Stelle

Ursprünglich war `Get row(s)` hinter `Jobs zusammenführen` verdrahtet. Dadurch bekam der Node die 4 zusammengeführten Jobs als Eingabe und lief unnötig mehrfach, statt einmalig und unabhängig die gesamte Tabelle auszulesen.

**Fix:** `Get row(s)` läuft jetzt parallel, direkt ab dem Start-Trigger — unabhängig von den Job-Suchergebnissen.

### 2. `Compare Datasets` hatte nur einen Input

Ein Vergleichs-Node braucht zwingend zwei Eingänge (Input A und Input B), um zwei Datensätze gegeneinander abzugleichen. Im Originalworkflow war nur `Get row(s) → Compare Datasets` verbunden — die zweite Verbindung (die neuen Job-Ergebnisse) fehlte komplett. Ohne zwei Inputs kann der Node nicht sinnvoll vergleichen, der Ausgang "In A only" blieb leer.

**Fix:** `Jobs zusammenfuegen (Append)` geht in Input A, `Get row(s)` geht in Input B.

### 3. `Nachricht formatieren` war komplett unverbunden

Der Node zur Telegram-Formatierung tauchte im ursprünglichen `connections`-Block nirgends als Ziel auf — er bekam nie Daten und wurde nie ausgeführt, weshalb keine Telegram-Nachricht mehr ankam.

**Fix:** Der Ausgang "In A only" von `Compare Datasets` führt jetzt zu zwei parallelen Zielen gleichzeitig: `Insert row` (zum Speichern) und `Nachricht formatieren` (zum Versenden). Ein Ausgang kann in n8n problemlos mehrere Folge-Nodes gleichzeitig speisen.

## Der Merge-Modus-Fehler (Combine vs. Append)

Der ursprüngliche Merge-Node nutzte `Combine` mit `mergeByPosition`. Dieser Modus verschmilzt zwei Listen **Position für Position** (Item 1 aus Liste A mit Item 1 aus Liste B, Item 2 mit Item 2, usw.) und kürzt automatisch auf die kürzere Liste.

Da die IT-Suche 20 Treffer lieferte, die DevOps-Suche aber nur 4, führte das dazu, dass **16 der 20 IT-Jobs stillschweigend verworfen wurden** — und die verbleibenden 4 enthielten eine Mischung aus IT- und DevOps-Feldern, weil gleichnamige Felder (`titel`, `firma`, ...) beim Verschmelzen gegenseitig überschrieben wurden.

**Fix:** Modus auf `Append` umgestellt — beide Listen werden einfach hintereinander gehängt, ohne Positionsabgleich oder Feldüberschreibung. Ergebnis: alle 24 Jobs (20 + 4) bleiben vollständig erhalten.

Wichtiger Hinweis für künftige Merge-Nodes: `Append` erfordert kein "Fields to Match" — das war der Fehler nach dem JSON-Import, weil der Node fälschlich noch im `Combine`-Modus mit Feld-Abgleich konfiguriert war. Nach manueller Umstellung auf `Append` im UI verschwand die Fehlermeldung.

## Die Data-Table-Logik (Dedupe)

`seen_jobs` ist eine n8n Data Table mit den Spalten `referenznummer`, `titel`, `firma`, `ort`, `erstmals_gesehen`. Als eindeutiger Schlüssel dient der Job-Link (`link`-Feld aus den API-Ergebnissen), gespeichert in der Spalte `referenznummer`.

Bei jedem Lauf:
1. Alle bisher gespeicherten Links werden geladen (`Get row(s)`, `returnAll: true`).
2. Die aktuellen Suchergebnisse werden dagegen verglichen (`Compare Datasets`, Matching-Feld `link` ↔ `referenznummer`).
3. Nur Jobs, deren Link noch nicht in der Tabelle steht, gelten als "In A only" — echte Neuzugänge.
4. Diese werden gespeichert und gemeldet; bereits bekannte Jobs werden stillschweigend ignoriert.

Das entspricht strukturell einem Change-Detection-Flow gegen eine persistente Liste, wie er in Power Automate typischerweise gegen eine SharePoint-Liste umgesetzt würde.

## Aktueller Stand

Getestet und funktionsfähig: Merge liefert alle 24 Jobs vollständig, Compare Datasets erkennt Neuzugänge korrekt, Data Table wird befüllt, Telegram-Nachricht kommt an.