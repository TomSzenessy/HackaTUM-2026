# Interactive Web UI (`web/`)

<!-- index: design | checkGPT editorial architecture UI (React 19 + Vite), static web-bundle contract, routes, and verification | Changing the UI layout, the architecture map, findings, case files, evolution view, or the web data contract. -->
<!-- covers: web/src/** web/package.json web/vite.config.ts web/index.html web/tsconfig.json web/tsconfig.app.json web/tsconfig.node.json web/public/data/** web/scripts/** web/DESIGN.md -->

`web/` is checkGPT's zero-backend single-page app: React 19 + Vite + strict
TypeScript with a hand-written design system (`src/styles.css`, no UI framework)
and a custom SVG architecture map. It started from the "Strata" interface design
(rationale in [`web/DESIGN.md`](../../web/DESIGN.md)) and is renamed checkGPT.
It only reads static JSON from `web/public/data/`; there is no server and no key.

## Web data contract

The engine's native `report.json` (`engine/models.py`) is the full analysis.
The web app reads a smaller, presentation-shaped projection written by
`engine/ui_export.py` (types in `web/src/types.ts`):

- `web/public/data/repositories.json` — switcher summaries (slug, name, score, drift class).
- `web/public/data/<slug>/report.json` — `meta`, `health_scores`, `graph`
  (at most 28 modules, smaller ones folded into one `other:<layer>` node per layer;
  the 12 key files per module plus every cited file; module edges, co-change
  edges, and up to 400 file edges), ranked `findings` with 0–100 `impact_score`,
  and `snapshot_diff`.
- `web/public/data/<slug>/code_snippets.json` — full source of every file a
  finding cites, so every evidence line range resolves.

Regenerate one repository:

```bash
.venv/bin/python -m engine.run --repo /path/to/Artemis --out /tmp/out/artemis --no-llm
.venv/bin/python -m engine.ui_export --report /tmp/out/artemis/report.json \
  --snippets /tmp/out/artemis/code_snippets.json --repo-root /path/to/Artemis \
  --slug artemis --name ls1intum/Artemis --description "..." --out web/public/data
```

## Routes and components

Hash routes: `#/<repo>/overview`, `/atlas[/<module>]`, `/findings`, `/case/<finding>`, `/evolution`.

| File | Responsibility |
|---|---|
| `src/App.tsx` | Shell, route and `⌘K` wiring, document title. |
| `src/components/Topbar.tsx` | Repository switcher and run receipt: commit, baseline, code surface, import-resolution coverage per language, model spend next to the whole-repo LLM baseline (tokens, € per read, context windows), runtime, determinism hash. |
| `src/lib/data.ts` | Cached, de-duplicated loading of `repositories.json` and each repo bundle (respects `BASE_URL`). |
| `src/lib/router.ts` | Hash router (`parseRoute`, `routeToHash`). |
| `src/pages/OverviewPage.tsx` | Verdict headline, health instrument, dimension scores, top findings, map, diff teaser. |
| `src/pages/AtlasPage.tsx` | Layered system plate; module dossier with its key files. |
| `src/pages/FindingsPage.tsx` | Ranked findings index. |
| `src/pages/CasePage.tsx` | Case file: deterministic facts, judge diagnosis, fix, affected-surface trace, cited source with exact lines. |
| `src/pages/EvolutionPage.tsx` | Baseline vs current drift. |
| `src/components/ArchitectureMap.tsx` | SVG layered map (frontend → controller → service → repository bands), cycle/violation/co-change edge styles, hover isolate, keyboard focus. |
| `src/components/CodeViewer.tsx` | Tokenised source with the cited range highlighted and revealed. |
| `src/components/CommandPalette.tsx` | `⌘K` search across views, findings, modules and repos. |

## Verification

```bash
cd web && npm ci
npm run build                 # strict tsc -b && vite build
npm run dev                   # http://localhost:4100
node scripts/qa.mjs           # with the dev server running: every repo, view and case file
```
