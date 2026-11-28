# Interactive Web UI (`web/`)

<!-- index: design | checkgtp editorial architecture UI (React 19 + Vite), static web-bundle contract, routes, and verification | Changing the UI layout, the architecture map, findings, case files, evolution view, or the web data contract. -->
<!-- covers: web/src/** web/package.json web/vite.config.ts web/index.html web/tsconfig.json web/tsconfig.app.json web/tsconfig.node.json web/package-lock.json web/public/favicon.svg web/public/data/** web/scripts/** web/DESIGN.md -->

`web/` is checkgtp's zero-backend single-page app: React 19 + Vite + strict
TypeScript with a hand-written design system (`src/styles.css`, no UI framework)
and a custom SVG architecture map. The Atlas is the default view. It applies both
color schemes described in [the design guide](../design.md).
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
- `web/public/data/<slug>/code_snippets.json` — original Git source at the
  report commit for every Atlas file plus every evidence file. Fetched on first
  file or case selection, cached per repository. Missing source in legacy bundles
  displays an empty state. `file_inspections[file_id].symbols` lists class and
  method definitions with inclusive, one-based line ranges.

Regenerate one repository from a clean checkout of the commit you want to analyse:

```bash
.venv/bin/python -m engine.run --repo /path/to/Artemis --out /tmp/out/artemis --no-llm
.venv/bin/python -m engine.ui_export --report /tmp/out/artemis/report.json \
  --snippets /tmp/out/artemis/code_snippets.json --repo-root /path/to/Artemis \
  --slug artemis --name ls1intum/Artemis --description "..." --out web/public/data
```

## Routes and components

Hash routes include `#/<repo>/atlas[/<module>]`, `/overview`, `/findings`,
`/case/<finding>`, and `/evolution`. Atlas query parameters `file`, `symbol`,
`finding`, `evidence` and `view=files` preserve selection in links and browser
history. Legacy `/files/<file>` links continue to open the file in the Atlas.

| File | Responsibility |
|---|---|
| `src/App.tsx` | Shell, route and `⌘K` wiring, document title. |
| `src/components/Topbar.tsx` | Repository switcher and run receipt: commit, baseline, code surface, import-resolution coverage per language, model spend next to the whole-repo LLM baseline (tokens, € per read, context windows), runtime, determinism hash. |
| `src/lib/data.ts` | Loads reports and summaries. Source loads separately on demand. Both paths cache successful requests by repo slug and ignore stale responses after a repo switch. |
| `src/main.tsx`, `src/types.ts` | Entry point that mounts `App`; TypeScript types of the web bundle (the `ui_export.py` projection). |
| `src/lib/format.ts`, `src/lib/hooks.ts` | Category labels and shared formatting; element-size and media-query hooks. |
| `src/lib/tokenize.ts` | Stateful whole-file tokenizer for the code viewer: block comments/Javadoc, regex literals, multi-line template strings and text blocks, hex/underscore numbers, `try/catch/readonly/type/as/...` keywords. |
| `src/lib/contrast.ts` | WCAG contrast maths used by `contrast.test.ts`. |
| `src/lib/validate.ts` | Runtime contract checks (`assertReport`, `assertSummaries`, `assertSnippets`): invalid reports show the error screen. Unavailable source can be retried inside the inspector. |
| `src/lib/router.ts` | Hash router (`parseRoute`, `routeToHash`). |
| `src/pages/OverviewPage.tsx` | Verdict headline, health instrument, dimension scores, top findings, map, diff teaser. |
| `src/pages/AtlasPage.tsx` | Module and file graphs, repository minimap, linked breadcrumb, source viewer and symbol picker. The file inspector retains blast radius and File X-Ray data. Findings highlight their affected graph elements and jump to selected evidence. |
| `src/pages/FindingsPage.tsx` | Ranked findings index. |
| `src/pages/CasePage.tsx` | Case file (`rank / findings.length`): deterministic facts, judge diagnosis, fix, affected-surface trace, cited source with exact lines. |
| `src/pages/EvolutionPage.tsx` | Baseline vs current drift. |
| `src/components/ArchitectureMap.tsx` | SVG layered map (frontend → controller → service → repository bands), cycle/violation/co-change edge styles, hover isolate, keyboard focus. |
| `src/components/CodeViewer.tsx` | Tokenised source with the cited range highlighted and revealed. Rows have a fixed 18 px height; files over 400 lines are windowed (visible rows plus 30 overscan, spacers for the rest). An empty snippet renders "This file is empty."; an absent one says it is not in the snapshot. |
| `src/components/CommandPalette.tsx` | `⌘K` search across views, findings, modules and repos. |
| `src/components/Rail.tsx` | Left navigation rail with the finding count. |
| `src/components/RepoSwitcher.tsx` | Repository option list (`role="option"`, `aria-selected`). |
| `src/components/FindingTrace.tsx` | Affected-surface trace on the case page: the finding's modules, files, and edges. |
| `src/components/ModuleFileMap.tsx` | Module-to-file map used by the Atlas Files view. |
| `src/components/Primitives.tsx`, `src/components/Icons.tsx` | Shared small components (`Delta`, `SeverityMark`) and inline SVG icons and logo. |

## Accessibility and responsive rules

- Finding rows and map nodes are native `<button>`s (Tab + Enter/Space); toggle groups (Atlas Modules/Files) expose `aria-pressed`; repo options use `role="option"` with `aria-selected`.
- Exactly one `<h1>` per view (also on the error screen).
- Text tokens meet WCAG AA 4.5:1 on every paper surface (`--muted`, `--muted-2`, `--faint`, `--amber`, `--blue`, `--accent-deep`; accent-coloured text uses `--accent-deep`) and the code palette on `--code-bg`. Text on the dark panels uses cream at 0.58 alpha or more. `src/lib/contrast.test.ts` guards the tokens; `scripts/qa.mjs` audits computed colours on every rendered view.
- `prefers-reduced-motion: reduce` zeroes CSS animation and transition durations globally; no JavaScript scroll uses smooth behaviour.
- No horizontal page overflow at 375x667 and 1280x768 (checked per view by `qa.mjs`).
- The case page and the Atlas highlight the relevant nodes, edges and cited lines. Cycle, rule break and co-change use distinct stroke patterns.

## Verification

```bash
cd web && npm ci
npm test                      # Vitest (`vitest run`, config in vite.config.ts): format, router, tokenizer, contrast tokens, repo-switch race, CodeViewer
npm run build                 # strict tsc --noEmit (app + node configs) && vite build; no tsbuildinfo, no chunk over 500 kB
npx vite --port 4199 --strictPort                           # dev server (4100 is the default `npm run dev` port)
QA_BASE=http://127.0.0.1:4199 QA_VIEWPORT=1280x768 QA_THEME=light node scripts/qa.mjs
QA_BASE=http://127.0.0.1:4199 QA_VIEWPORT=375x667 QA_THEME=dark node scripts/qa.mjs
```

`qa.mjs` is data-driven: it reads `public/data/repositories.json` and each repo's
`report.json`, then checks every view and every finding's case file (one `<h1>`,
no horizontal overflow, text contrast, highlighted evidence, windowed code rows),
keyboard Tab+Enter on the findings index, `aria-pressed`, palette, repo switching
including a delayed first response, and reduced motion. Playwright needs a browser:
`npx playwright install chromium`. `QA_CONTRAST=report` lists contrast failures
instead of failing.
