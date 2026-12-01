# n8n-Automatisierungen mit lokaler KI

> Workflow-Automatisierung mit selbst gehostetem n8n und lokalen Modellen über Ollama. Schwerpunkte: Change-Detection gegen persistente Daten und die Frage, welche Arbeit ein LLM in einer Pipeline übernehmen sollte und welche nicht.

---

## Inhalt

- [Setup](#setup)
- [Workflow 1: Stellenangebote-Monitor](#workflow-1-stellenangebote-monitor)
- [Workflow 2: Chart-Analyse, drei Ansätze im Vergleich](#workflow-2-chart-analyse--drei-ansätze-im-vergleich)
- [Erkenntnisse](#erkenntnisse)
- [Grenzen](#grenzen)

---

## Setup

```mermaid
flowchart LR
    subgraph WSL2 ["WSL2 · Docker"]
        N[n8n<br/>Port 5678]
    end
    N -->|HTTP| O[("Ollama · Windows-Host<br/>RTX 5060 Ti 16 GB")]
    N -->|REST| A[Externe APIs]
    N -->|Bot API| T[Telegram]
    N <-->|Bind-Mount| F[(Dateien auf dem Host)]
```

| Komponente | Details |
|---|---|
| **n8n** | Offizielles Image `n8nio/n8n` in Docker, Daten im Volume `n8n_data` |
| **LLM** | Ollama nativ auf dem Windows-Host, angesprochen über die WSL-Bridge |
| **Modelle** | `llama3.2-vision:11b` (Bildanalyse), `mistral` (Textgenerierung) |
| **Dateizugriff** | Bind-Mount eines Host-Ordners, damit Workflows Dateien lesen und schreiben können (z. B. Chart-Screenshots) |

```bash
docker compose up -d
# → http://localhost:5678
```

---

## Workflow 1: Stellenangebote-Monitor

Sucht über die API der Bundesagentur für Arbeit nach neuen IT- und DevOps-Stellen, gleicht sie mit bereits bekannten Treffern ab und meldet **nur echte Neuzugänge** per Telegram.

```mermaid
flowchart LR
    S([Trigger]) --> A1[API: IT-Jobs] --> P1[Parse]
    S --> A2[API: DevOps-Jobs] --> P2[Parse]
    S --> G[Data Table<br/>seen_jobs lesen]
    P1 --> M[Merge · Append]
    P2 --> M
    M -->|Input A| C{Compare Datasets<br/>link ↔ referenznummer}
    G -->|Input B| C
    C -->|nur in A = neu| I[In seen_jobs<br/>speichern]
    C -->|nur in A = neu| F[Nachricht<br/>formatieren] --> T[Telegram]
```

**Muster:** Change-Detection gegen eine persistente Liste. In Power Automate entspräche das einem Abgleich gegen eine SharePoint-Liste.

- Zwei API-Abfragen laufen parallel. Ein dritter, unabhängiger Zweig lädt gleichzeitig alle bekannten Jobs aus einer n8n Data Table.
- `Compare Datasets` gibt nur Einträge aus, deren Link noch nicht gespeichert ist.
- Neue Jobs werden gespeichert, damit sie beim nächsten Lauf nicht erneut gemeldet werden, und verschickt. Ein Ausgang speist dazu zwei Folge-Nodes parallel.

**Debugging:** Der Workflow lief anfangs scheinbar fehlerfrei, lieferte aber falsche oder gar keine Ergebnisse. Vier Ursachen wurden gefunden und behoben. Die vollständige Analyse steht in [IT-Jobsuche-Workflow.md](IT-Jobsuche-Workflow.md).

| Fehler | Auswirkung | Fix |
|---|---|---|
| Merge im Modus `Combine` / `mergeByPosition` | Listen wurden positionsweise verschmolzen: 16 von 20 Treffern gingen stillschweigend verloren, gleichnamige Felder überschrieben sich gegenseitig | Modus `Append`: Alle 24 Treffer bleiben vollständig erhalten |
| `Compare Datasets` hatte nur einen Eingang | Kein Vergleich möglich, der Ausgang „nur in A“ blieb leer | Suchergebnisse an Input A, Data Table an Input B |
| Data Table lag hinter dem Merge | Die Tabelle wurde pro Item mehrfach gelesen statt einmal | Eigener paralleler Zweig direkt ab dem Trigger |
| Format-Node nicht verbunden | Keine Telegram-Nachrichten | „Nur in A“ → Speichern **und** Formatieren parallel |

---

## Workflow 2: Chart-Analyse, drei Ansätze im Vergleich

**Aufgabe:** Aus dem Screenshot einer BTC-Liquidations-Heatmap Preiszonen ableiten und einen kurzen Bericht erzeugen. Dieselbe Aufgabe wurde dreimal mit unterschiedlicher Rollenverteilung zwischen LLM und klassischem Code gelöst.

### Ansatz A: Vision-LLM macht alles (n8n)
[`btc_liquidation_analyzer_v2.json`](btc_liquidation_analyzer_v2.json) · [`analyzerv3.json`](analyzerv3.json)

```mermaid
flowchart LR
    T([Trigger]) --> V[Variablen<br/>Host · Modell · Pfad] --> R[Bild lesen] --> O[Ollama Vision<br/>llama3.2-vision:11b] --> P[JSON parsen] --> F[Report]
```

Das Bild geht mit einem ausführlichen Analyse-Prompt direkt an das Vision-Modell, das Zonen, Cluster und Einschätzung in einem Schritt liefern soll. Konfiguration (Host, Modell, Dateipfad) steht zentral in einem `Set`-Node, Sticky Notes dokumentieren jeden Schritt im Workflow selbst.

**Ergebnis:** Das Format stimmt meist, die **Zahlen aber nicht zuverlässig**. Das Modell liefert plausibel klingende Preisniveaus, die nicht aus dem Bild stammen.

### Ansatz B: Extraktion und Analyse getrennt (Python)
[`ollama_vision_report.py`](ollama_vision_report.py)

```mermaid
flowchart LR
    I[Bild] --> S1["Stufe 1 · Vision-LLM<br/>nur sichtbare Beschriftungen<br/>→ JSON"] --> S2["Stufe 2 · LLM<br/>Interpretation der<br/>extrahierten Daten"] --> R[Report .md]
```

- **Stufe 1** mit strengem Prompt: nur sichtbare Achsenwerte und Texte extrahieren, keine Interpretation, bei Unsicherheit leere Arrays.
- **Stufe 2** interpretiert nur noch das extrahierte JSON.
- JSON wird robust aus der Modellantwort herausgeschnitten, bei Fehlschlag gibt es einen sauberen Abbruch mit Rohausgabe.

**Ergebnis:** Die Extraktion wird nachvollziehbar und prüfbar. Die Interpretation bleibt aber anfällig: Stufe 2 verbietet „keine Daten“ als Antwort und verlangt, dass jeder Abschnitt gefüllt ist. Das zwingt das Modell bei dünnen Daten zum Raten.

### Ansatz C: LLM erklärt nur, Code rechnet (Python)
[`crypto_pipeline.py`](crypto_pipeline.py)

Eine allgemeine Pipeline für die Auswertung von Diagrammen: Alle Werte werden deterministisch aus dem Bild gewonnen und verarbeitet. Das LLM bekommt nur die fertigen Ergebnisse und formuliert daraus einen lesbaren Bericht.

```mermaid
flowchart LR
    I[Diagramm<br/>als Bild] --> OCR["OCR<br/>OpenCV + Tesseract"] --> CL["Häufungen erkennen<br/>Histogramm + find_peaks"] --> RU["Regelbasierte<br/>Einstufung"] --> L["LLM (mistral)<br/>nur Erklärung → JSON"] --> R[Report .md]
```

| Schritt | Technik | KI? |
|---|---|---|
| Zahlenwerte aus dem Bild lesen | Bildvorverarbeitung (Graustufen, Blur, Threshold) + Tesseract OCR | nein |
| Wertebereiche mit hoher Dichte finden | Histogramm + Peak-Erkennung (`scipy.signal.find_peaks`) | nein |
| Einstufung des Ergebnisses | Feste Regel (Stärke des größten Peaks gegen den Mittelwert) | nein |
| Text-Zusammenfassung | LLM mit Prompt „du berechnest nichts, du erklärst nur die gegebenen Daten“, Ausgabe als JSON | **ja** |

**Ergebnis:** Jede Zahl im Bericht ist reproduzierbar und lässt sich auf einen Verarbeitungsschritt zurückführen. Das LLM kann keine Werte erfinden, weil es keine berechnen darf. Das Muster lässt sich auf beliebige Diagramme und Messdaten übertragen.

---

## Erkenntnisse

- **LLMs für Sprache, Code für Fakten.** Je mehr Rechen- und Erkennungsarbeit beim Modell liegt, desto schwerer sind Fehler zu entdecken. Die zuverlässigste Variante (C) beschränkt das LLM auf das, was es gut kann: vorhandene Daten verständlich formulieren.
- **Pipelines in prüfbare Stufen schneiden.** Ein Zwischenergebnis als JSON (Ansatz B, Stufe 1) macht sichtbar, ob ein Fehler bei der Erkennung oder bei der Interpretation entsteht.
- **Prompts dürfen Unsicherheit nicht verbieten.** Ein Prompt, der leere Antworten verbietet, erzeugt Halluzinationen statt Lücken.
- **Workflow-Fehler sind oft still.** Beim Stellenangebote-Monitor gab es keine Fehlermeldung, nur fehlende Daten. Erkannt wurde das erst durch Nachzählen (20 + 4 Treffer erwartet, 4 erhalten).

---

## Grenzen

- **Die Diagramm-Auswertung ist ein Experiment.** Ansatz C liest per OCR die Beschriftungen und Zahlenwerte aus. Informationen, die nur in Farben oder Flächen stecken, werden noch nicht ausgewertet. Der nächste Schritt wäre eine Auswertung der Pixelfarben pro Wertebereich.
- Die Chart-Workflows werden manuell gestartet. Für einen Schedule-Trigger fehlt noch die automatische Beschaffung des Screenshots.
- Der Stellenangebote-Workflow liegt in der n8n-Instanz selbst und noch nicht als JSON-Export in diesem Ordner.
