# Übergabe von Codex für `features/codex`

> Historischer Stand vor der Integration. Branch-Vorgaben und nächste Schritte unten beziehen sich auf die ursprüngliche Sitzung. Den aktuellen Stand dokumentieren der Integrations-PR und die verlinkten Issues.

- **Stand (UTC)** 2026-11-28, 19:35
- **Repository** TomSzenessy/HackaTUM-2026
- **Autor:** Codex
- **Branch** `features/codex` bei `e835ecd`, fünf Commits vor `origin/main` (`860e634`). Die ursprüngliche Arbeitskopie auf `main` wurde nicht umgeschaltet.
- **Freigabe** Bereinigte Fassung für das private Repository.

## Auftrag und Grenzen

Ausschließlich GitHub-Issues **#64, #66, #68, #65, #67, #52, #51, #54, #45, #46, #53, #47, #48, #49, #76, #78** bearbeiten. Alle Änderungen auf `features/codex` zusammenführen und pushen. Jedes Issue erst bei nachgewiesener Erfüllung seiner eigenen Akzeptanzkriterien mit Commit- und Testnachweis als `completed` schließen und auf `status:fixed` setzen. Bestehende sonstige Labels erhalten. Der Nutzer hat ausdrücklich **Branch-only** gewählt. Kein PR, kein Merge nach `main`. Remote-CI startet für diesen Branch ohne PR nach der aktuellen Workflow-Konfiguration nicht.

Der Nutzer hat die Implementierung angehalten und diese Übergabe erbeten. Die beiden aktiven Implementer und die laufenden Prüfläufe wurden gestoppt. Ich habe **nichts gepusht und kein Issue geschlossen**. Die Claims und Plan-Kommentare für #45, #46, #47, #48, #49, #51, #52, #53, #54, #64, #65, #66, #67 und #68 stehen bereits auf GitHub. #76 und #78 wurden noch nicht geclaimt.

## Commits auf dem Zielbranch

| Issue | Commit | Inhalt |
|---|---|---|
| #64 | `2d68645` | Rollen, Discovery, LCOM/Gatekeeper und Trennung von Snapshot-Label und HEAD-Historie |
| #65 | `16338eb` | Parser-, Resolver- und C/C++-Build-Fixes |
| #66 | `841cb87` | Semantik und Priorität deklarierter Regeln, Polyglot-Mapping |
| #52 | `4ae486a` | Dateizyklen und Modul-SCCs mit echten Importpfaden und Ausnahmen |
| #51 | `e835ecd` | Exakte Reichweite im vollständigen Importgraphen, begrenzte Erklärungspfade |

**Gemessen bei `e835ecd`**: `make done` vollständig bestanden. 754 Kit-Tests (82 übersprungen), 255 Engine-Tests, 52 Studio-Tests und Web-Produktionsbuild. `make ci-local` startete drei Jobs und wurde im ersten Job gestoppt. Für #51/#52 wurde ein realer Offline-Export mit 170 Dateien, 169 als Blast-Ratio-Nenner und je zwei Datei- und Modulzyklusgruppen geprüft. Der vollständige CLI-Lauf dauerte 2,92 s mit 116.097.024 Byte maximalem RSS. Artefakt: `report.json` aus dem lokalen Reach-Prüflauf.

## Fertige Einzelcommits zum Integrieren

| Issue | Commit / Worktree | Gemessene Einzelprüfung |
|---|---|---|
| #67 | `4b67099` · lokaler Worktree zu #67 | 95 fokussierte Intended-Tests. Echter Offline-Export und DuckDB-Kante mit Regelverstoß im Zwei-Paket-Fall geprüft. |
| #68 | `dc03e86` · lokaler Worktree zu #68 | 301 Engine-/Studio-Tests, 83 Web-Tests und Web-Build bestanden. Historischer Diff mit echten Zyklen, Verstößen und Subscore-Deltas geprüft. Legacy-Web zeigt die numerische Kostenangabe weiterhin an, wenn der Export Preise als unbekannt markiert. |
| #54 | `ee1a167` · lokaler Worktree zu #54 | 289 Engine-/Studio-Tests. Echter Export mit 105 Methoden/Funktionen, Summen und Beiträgen geprüft. |
| #45 | `1e02c44` · lokaler Worktree zu #45 | Zwei fokussierte Export-Tests. Echter Offline-Export mit 80 Komponenten und 309 Kanten geprüft. |

`git cherry-pick` einzeln mit Prüfung nach jedem Commit. Überlappungen sind vor allem in `engine/run.py`, `engine/core/models.py` und `docs/architecture/engine.md` zu erwarten. #68 und #64 teilen zusätzlich `engine/core/db.py` und `engine/analysis/git_forensics.py`. Beide Änderungen erhalten. #67 benötigt die Zwei-Paket-Erkennung in `TypeScriptPlugin.assign_modules` zusätzlich zu den #65-Parseränderungen. #54 verändert die Java-/TypeScript-AST-Anbindung. Frühere detached Commits für #65, #66, #51, #52 liegen **bereits** auf dem Zielbranch und müssen nicht erneut übernommen werden.

## Uncommittete und offene Arbeit

- **#53** · lokaler Worktree zu #53 enthält die Implementierung und Tests uncommittet. 16 fokussierte Tests waren grün (einschließlich aller gerichteten Vergleichskategorien). Der echte Offline-Export lieferte nachvollziehbar `unavailable`, fünf nicht vollständig aufgelöste Aussagen und fünf Constraints. Letzte Doku- und Importbereinigung noch einmal testen, dann committen. Reuse: `DocumentationSource` parst bereits einmal, der Vergleich liest dieselben aufgelösten Beobachtungen. Integration kann mit #67 in `engine/intended/docs.py` und `model.py` überlappen.
- **#46** · lokaler Worktree zu #46 enthält uncommittete Änderungen, inklusive neuer `engine/analysis/cohesion.py` und `engine/tests/test_cohesion.py`. Fokussierte Export-Fixtures liefen laut Implementer grün. Letzten Diff sichten und breitere Prüfung plus echten Export nachholen. Überlappt möglicherweise mit #54 im Parser und gemeinsamen Report-Modell.
- **#47** · lokaler Worktree zu #47, Basis `dc03e86`, beim Stopp keine Änderungen im Worktree. Vorgesehen: opt-in `--code-duplicates`, begrenzte Methodenkandidaten, bestehende Embedding-Pipeline und DuckDB-Nachbarsuche, lokale TF-IDF-Verifikation. Semantische Ähnlichkeit dient als Kandidatensignal, Quellbelege tragen die Klassifikation.
- **#48** · lokaler Worktree zu #48, sauber, Implementierung noch offen. Vorgesehen: `--coverage-manifest` für vorhandene JaCoCo-/LCOV-Artefakte samt Git-SHA, Messzeitpunkt, Scope und Ausschlüssen. Gewichtet aggregierte Line-/Branch-Zähler, unbekannt versus gemessene 0 %, testbezogene Dateinamen als separates heuristisches Signal. Keine fremden Tests ausführen.
- **#49** · lokaler Worktree zu #49, sauber, noch nicht delegiert. Abschnitts-/Aussagenextraktion, explizite Pfad-/Symbolbelege und begrenztes lokales Embedding-Retrieval. Roadmap und nicht statisch belegbare Claims sichtbar halten.
- **#78** · Noch nicht begonnen. Kanonische Engine-Helfer und Worktree-/Embedding-/Scoring-Logik, restliche Studio-Sprachdelegation, öffentliche Bridge-APIs und gezielte Web-/Studio-Konsolidierung. #54 liefert bereits gemeinsam genutzte kognitive AST-Regeln, #67 einen gemeinsamen Pfadglob-Compiler. Issue-Checkliste vollständig abgleichen und UI real prüfen.
- **#76** · Noch nicht begonnen. Auf gepinntem Snapshot die Vorher-Messung nach Integration der Korrekturen erfassen. Cache-Frische nach Dateienänderung, I/O, SQL-Anfragen, Embedding-Batches, Laufzeit und Speicher vergleichen. Determinismushash muss für die reine Optimierung identisch bleiben.

## Konkreter Wiedereinstieg

1. Im Worktree von `features/codex` `git status --short --branch` ausführen. Die ursprüngliche lokale Übergabe war ignoriert. Lokale Issue-Claims und Remote-Status mit GitHub abgleichen.
2. Auf exakt `e835ecd` `env REPOCTL_SURFACE_PYTHON="$PWD/.venv/bin/python" make ci-local` wiederholen. Der integrierte `make done`-Lauf für diesen Commit war grün. Studio benötigt für einen Test Zugriff auf Loopback; gegebenenfalls mit Freigabe ausführen. Der externe `.venv`-Symlink löste die Repo-Hygieneprüfung aus und wurde entfernt. Für die Prüfung bei Bedarf `REPOCTL_SURFACE_PYTHON` auf den absoluten Pfad einer geeigneten lokalen Umgebung setzen.
3. Ist die lokale CI grün, `git push -u origin features/codex` ausführen und #64, #65, #66, #52 und #51 einzeln mit Nachweis schließen. Danach #67 und #68 integrieren, weitere fertige Slices übernehmen und die Restliste abschließen.
4. Für neue Änderungen `make risk`, fokussierte Tests, beobachtetes Artefakt, `make done` und `make ci-local` einplanen. Die in `make next` erwähnten Studio-/Atlas-Issues liegen außerhalb des Nutzerauftrags. Der vollständige Kit-Testlauf dauerte hier etwa vier Minuten.

Die Übergabe enthält keine Zugangsdaten und keine vollständigen Analyseexporte. Bei einem Maschinenwechsel zuerst Commits und uncommittete Diffs sichern.
