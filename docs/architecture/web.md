# Interactive Web UI (`web/`)

> **Deprecated (#62):** `web/` is replaced by checkGPT Studio (`studio/`, see
> [`studio/README.md`](../../studio/README.md)). The code stays until its removal date,
> 2026-12-31; new UI work goes to Studio.

<!-- index: design | DEPRECATED (use Studio) checkGPT editorial architecture UI (React 19 + Vite), static web-bundle contract, routes, and verification | Changing the UI layout, the architecture map, findings, case files, evolution view, or the web data contract. -->
<!-- covers: web/src/** web/package.json web/vite.config.ts web/index.html web/tsconfig.json web/tsconfig.app.json web/tsconfig.node.json web/package-lock.json web/public/favicon.svg web/public/data/** web/scripts/** web/DESIGN.md -->

`web/` is checkGPT's zero-backend single-page app: React 19 + Vite + strict
TypeScript with a hand-written design system (`src/styles.css`, no UI framework)
and a custom SVG architecture map. It started from the "Strata" interface design
(rationale in [`web/DESIGN.md`](../../web/DESIGN.md)) and is renamed checkGPT.
It only reads static JSON from `web/public/data/`; there is no server and no key.

## Web data contract

The shipped Artemis bundle includes 1,800 commits from snapshot `d8fc4519563d`
with local TF-IDF topics. Change **Recent commits** in **Findings → Commit
topics** to explore that history.

The engine's native `report.json` (`engine/core/models.py`) is the full analysis.
The web app reads a smaller, presentation-shaped projection written by
`engine/export/ui_export.py` (types in `web/src/types.ts`):

- `web/public/data/repositories.json` — switcher summaries (slug, name, score, drift class).
- `web/public/data/<slug>/report.json` — `meta`, `health_scores`, `graph`
  (at most 28 modules, smaller ones folded into one `other:<layer>` node per layer;
  the 12 key files per module plus every cited file; module edges, co-change
  edges, and up to 400 file edges), ranked `findings` with 0–100 `impact_score`,
  `snapshot_diff`, per-file `file_inspections` (imports, callers, semantically
  similar files, co-change partners, related docs), and optional
  `semantic_insights` (cross-module twins, undocumented hotspots, concept
  queries).
- `web/public/data/<slug>/code_snippets.json` — full source of every file a
  finding cites, so every evidence line range resolves.
- `web/public/data/<slug>/commit_topics.json` — optional, versioned topic index.
  Findings fetches it on demand when the report sets `commit_topics_available`.
  It carries the snapshot SHA, embedding provenance, newest-first commit subjects
  and SHAs, assigned topics, skipped entries, and the roles and direct import
  counts of changed files. The loader checks the sidecar matches the report.

Regenerate one repository:

```bash
.venv/bin/python -m engine.run --repo /path/to/Artemis --out /tmp/out/artemis --no-llm
.venv/bin/python -m engine.export.ui_export --report /tmp/out/artemis/report.json \
  --snippets /tmp/out/artemis/code_snippets.json --repo-root /path/to/Artemis \
  --slug artemis --name ls1intum/Artemis --description "..." --out web/public/data
.venv/bin/python -m engine.export.enrich_bundles --data-root web/public/data
```

The last pass replaces fallback TF-IDF peers with real neural embeddings for
every shipped file and fills `semantic_insights`; it rewrites each bundle's
`report.json` in place.

## Routes and components

Hash routes: `#/<repo>/overview`, `/atlas[/<module>]`, `/files[/<file>]`, `/findings`, `/case/<finding>`, `/evolution`.

| File | Responsibility |
|---|---|
| `src/App.tsx` | Shell, route and `⌘K` wiring, document title. |
| `src/components/Topbar.tsx` | Repository switcher and run receipt: commit, baseline, code surface, import-resolution coverage per language, model spend next to the whole-repo LLM baseline (tokens, € per read, context windows), runtime, determinism hash. |
| `src/lib/data.ts` | Cached, de-duplicated loading of `repositories.json` and each repo bundle (respects `BASE_URL`, url-encodes the slug). `useRepoBundle` keys results by slug, so a slow earlier response never replaces the current repo and a render never shows the previous repo's bundle; failed requests are not cached. |
| `src/main.tsx`, `src/types.ts` | Entry point that mounts `App`; TypeScript types of the web bundle (the `ui_export.py` projection). |
| `src/lib/format.ts`, `src/lib/hooks.ts` | Category labels and shared formatting; element-size and media-query hooks. |
| `src/lib/tokenize.ts` | Stateful whole-file tokenizer for the code viewer: block comments/Javadoc, regex literals, multi-line template strings and text blocks, hex/underscore numbers, `try/catch/readonly/type/as/...` keywords. |
| `src/lib/contrast.ts` | WCAG contrast maths used by `contrast.test.ts`. |
| `src/lib/validate.ts` | Runtime contract checks (`assertReport`, `assertSummaries`, `assertSnippets`): a file that parses but misses fields the views dereference raises `ContractError` and shows the error screen. |
| `src/lib/router.ts` | Hash router (`parseRoute`, `routeToHash`). |
| `src/pages/OverviewPage.tsx` | Verdict headline, health instrument, dimension scores, top findings, map, semantic bottleneck radar (concept pills, cross-module twins, undocumented hotspots), diff teaser. |
| `src/pages/AtlasPage.tsx` | Layered system plate; module dossier with its key files; file inspector with blast radius (transitive dependents, precomputed on the full graph), a map highlight toggle (#14), and File X-Ray sections (imports, callers, neural similar files, co-change partners, related repo docs) when `file_inspections` are present (#32). A `/files/<file>` deep link opens that file's X-Ray directly, and similar-file rows jump to a known file in the same view. |
| `src/pages/FindingsPage.tsx`, `src/components/CommitTopicsPanel.tsx` | Ranked findings index and an on-demand explorer for commit topics. The input filters the exported history locally, starting at the latest 100 commits or the available count. Files in the logic role appear when at least two topics each contain two changing commits. Topic shares use the file's eligible commits in the selected window. |
| `src/pages/CasePage.tsx` | Case file (`rank / findings.length`): deterministic facts, judge diagnosis, fix, affected-surface trace, cited source with exact lines. |
| `src/pages/EvolutionPage.tsx` | Baseline vs current drift. |
| `src/components/ArchitectureMap.tsx` | SVG layered map (frontend → controller → service → repository bands), cycle/violation/co-change edge styles, hover isolate, keyboard focus. |
| `src/components/CodeViewer.tsx` | Tokenised source with the cited range highlighted and revealed. Rows have a fixed 18 px height; files over 400 lines are windowed (visible rows plus 30 overscan, spacers for the rest). An empty snippet renders "This file is empty."; an absent one says it is not in the snapshot. |
| `src/components/CommandPalette.tsx` | `⌘K` search across views, findings, files (path, language, symbols, related docs and similar peers), modules and repos; choosing a file opens its X-Ray. |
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
- The case page highlights a finding's affected nodes and edges in the trace; Atlas finding links and the Findings index both navigate there. The map is SVG, not Cytoscape, so there is no instance to destroy or resize.

## Verification

```bash
cd web && npm ci
npm test                      # type-checks tests (tsconfig.test.json), then Vitest (`vitest run`, config in vite.config.ts): format, router, tokenizer, contrast tokens, repo-switch race, CodeViewer; part of `make verify`
npm run build                 # strict tsc --noEmit (app + node configs) && vite build; no tsbuildinfo, no chunk over 500 kB
npx vite --port 4199 --strictPort                           # dev server (4100 is the default `npm run dev` port)
QA_BASE=http://127.0.0.1:4199 QA_VIEWPORT=1280x768 node scripts/qa.mjs   # repeat with QA_VIEWPORT=375x667
```

`qa.mjs` exits non-zero on any failure, console error or uncaught page error. `qa.mjs` is data-driven: it reads `public/data/repositories.json` and each repo's
`report.json`, then checks every view and every finding's case file (one `<h1>`,
no horizontal overflow, text contrast, highlighted evidence, windowed code rows),
keyboard Tab+Enter on the findings index, `aria-pressed`, palette, repo switching
including a delayed first response, and reduced motion. Playwright needs a browser:
`npx playwright install chromium`. `QA_CONTRAST=report` lists contrast failures
instead of failing.
