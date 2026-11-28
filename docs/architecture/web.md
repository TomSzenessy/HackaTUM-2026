# Interactive Web UI (`web/`)

<!-- index: design | checkgtp editorial architecture UI (React 19 + Vite), static web-bundle contract, routes, and verification | Changing the UI layout, the architecture map, findings, case files, evolution view, or the web data contract. -->
<!-- covers: web/src/** web/package.json web/vite.config.ts web/index.html web/tsconfig.json web/tsconfig.app.json web/tsconfig.node.json web/package-lock.json web/public/favicon.svg web/public/data/** web/scripts/** web/DESIGN.md -->

`web/` is checkgtp's zero-backend single-page app: React 19 + Vite + strict
TypeScript with a hand-written design system (`src/styles.css`, no UI framework)
and custom SVG graphs. The Atlas (zone map with graphical zoom) is the default view. It applies both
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

Hash routes are `#/<repo>/atlas[/<module>]`, `/findings`, `/case/<finding>`, and
`/evolution`; the sidebar offers only Atlas, Findings and Evolution. The Overview
page is gone: `#/<repo>/overview` and any unknown section open the Atlas, and the
command palette's repository pick goes to the Atlas. Atlas query parameters `zones`
(open zones, for example `zones=frontend,service`), `cluster`, `file`, `symbol`,
`finding` and `evidence` preserve zones, zoom level and selection in links and
browser history. Legacy `/files/<file>` links continue to open the file in the Atlas.
`App.tsx` keys the Atlas page on the repository only, so drilling down never
remounts it and the zoom can animate.

Start view: compact header with the overall health score and delta, breadcrumb,
the zone map (up to four zone cards with aggregated arrows), a footnote with a mini
legend. No inspector until a module, file or finding is selected; the minimap
appears from the module level on.

Zones come from `graph.modules[].layer` (`frontend` = Frontend, `controller` = API,
`service` = Business logic, `repository` = Data). `graph.edges` may hold
`edge_type: "http_call"` edges (module id `http:<src>-><tgt>`, weight = call sites,
optional `source_zone` / `target_zone`; never cycle or layer flags) and
`meta.http_links = {calls, matched, routes}`. While a module's zone is collapsed an
HTTP edge attaches to the card of its `source_zone` / `target_zone` (falling back to
the module's `layer`); in an open zone it attaches to the module
(`zoneMapEndpoint` in `src/lib/edges.ts`).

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
| `src/lib/router.ts` | Hash router (`parseRoute`, `routeToHash`): module, file, symbol, finding, evidence, `zones` and `cluster`; overview and unknown sections map to the Atlas. |
| `src/lib/layout.ts` | Deterministic layered layout (DFS back edges break cycles, longest-path ranks, barycenter ordering, lane wrapping) and `shelfPack`; used by the zone, module and cluster levels. |
| `src/lib/edges.ts` | Edge tone, log-scaled width, aggregation per zone or open zone (`aggregateEdges`, HTTP zone hints via `zoneMapEndpoint`) and the Bezier port geometry shared by every level (`routeEdges`). |
| `src/lib/zoneLayout.ts` | Zone cards side by side or stacked (open zones show their modules in a grid). |
| `src/lib/atlas.ts` | Zones, open-zone rules, module clusters by sub-directory, symbol tree (classes with their methods). |
| `src/pages/AtlasPage.tsx` | Atlas page: compact header with the overall health score, breadcrumb, minimap (module level and deeper), the zoom stack of layers, inspector (only with a selection) and footnote. The file inspector retains blast radius and File X-Ray data. Findings highlight their affected graph elements and jump to selected evidence. Escape zooms out one level. |
| `src/pages/FindingsPage.tsx` | Ranked findings index. |
| `src/pages/CasePage.tsx` | Case file (`rank / findings.length`): deterministic facts, judge diagnosis, fix, affected-surface trace, cited source with exact lines. |
| `src/pages/EvolutionPage.tsx` | Baseline vs current drift. |
| `src/components/ZoneMap.tsx` | The start view: zone cards with aggregated arrows, expandable in place into module nodes. |
| `src/components/ModuleZoom.tsx` | Module and cluster levels: cluster frames or cluster nodes, file nodes sized by LOC, arrows, outside-link stubs, the "+N more files" node. |
| `src/components/FileSymbolMap.tsx` | File level: classes as frames, methods as blocks by line span; selecting one highlights the definition in the code viewer. |
| `src/components/EdgeLayer.tsx` | SVG arrows for all levels: import lines, HTTP double lines with a chevron, cycle and layer-break styles, labels. |
| `src/components/ZoomLayer.tsx` | One drill-down level: grows out of the clicked node and shrinks back (Web Animations, cross-fade under reduced motion); arrow-key focus movement. |
| `src/components/CodeViewer.tsx` | Tokenised source with the cited range highlighted and revealed. Rows have a fixed 18 px height; files over 400 lines are windowed (visible rows plus 30 overscan, spacers for the rest). An empty snippet renders "This file is empty."; an absent one says it is not in the snapshot. |
| `src/components/CommandPalette.tsx` | `⌘K` search across views, findings, modules and repos. |
| `src/components/Rail.tsx` | Left navigation rail with the finding count. |
| `src/components/RepoSwitcher.tsx` | Repository option list (`role="option"`, `aria-selected`). |
| `src/components/FindingTrace.tsx` | Affected-surface trace on the case page: the finding's modules, files, and edges. |
| `src/components/Primitives.tsx`, `src/components/Icons.tsx` | Shared small components (`Delta`, `SeverityMark`) and inline SVG icons and logo. |

## Accessibility and responsive rules

- Finding rows and map nodes are native `<button>`s (Tab + Enter/Space); zone cards expose `aria-expanded` and symbol blocks `aria-pressed`; arrow keys move focus between nodes, Enter zooms in, Escape zooms out; repo options use `role="option"` with `aria-selected`.
- Exactly one `<h1>` per view (also on the error screen).
- Text tokens meet WCAG AA 4.5:1 on every paper surface (`--muted`, `--muted-2`, `--faint`, `--amber`, `--blue`, `--accent-deep`; accent-coloured text uses `--accent-deep`) and the code palette on `--code-bg`. Text on the dark panels uses cream at 0.58 alpha or more. `src/lib/contrast.test.ts` guards the tokens; `scripts/qa.mjs` audits computed colours on every rendered view.
- `prefers-reduced-motion: reduce` zeroes CSS animation and transition durations globally; no JavaScript scroll uses smooth behaviour.
- No horizontal page overflow at 375x667 and 1280x768 (checked per view by `qa.mjs`).
- The case page and the Atlas highlight the relevant nodes, edges and cited lines. Cycle and rule break use distinct stroke patterns; HTTP calls are double lines.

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
keyboard Tab+Enter on the findings index, the Atlas start view (three sidebar items, zone cards, arrow count equal to the aggregation, health badge), two open zones, the zoom through module, cluster, file and function with reload, Escape and direct links, no source fetch before a file is selected, palette, repo switching including a delayed first response, and reduced motion (cross-fade instead of zoom). Playwright needs a browser:
`npx playwright install chromium`. `QA_CONTRAST=report` lists contrast failures
instead of failing.
