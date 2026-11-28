# Interactive Web UI (`web/`)

<!-- index: design | React + Cytoscape.js interactive architecture visualizer, static data contract, and code viewer drawer | Changing the UI layout, Cytoscape graph, overlays, findings panel, code viewer, or static artifact loader. -->
<!-- covers: web/src/** web/package.json web/vite.config.ts web/index.html web/tsconfig.json web/public/data/repos.json -->

`web/` is a zero-backend React 18 + Vite 6 + TypeScript (strict) + Tailwind CSS
v4 + Cytoscape.js single-page application that loads static JSON artifacts
directly from `web/public/data/`.

## Static data contract

- `web/public/data/repos.json`: manifest powering the Top Bar 3-Repo Switcher.
- `web/public/data/<repo>/report.json`: validated against
  `web/src/types/report.ts` (exact 1:1 mirror of `engine/models.py`).
- `web/public/data/<repo>/code_snippets.json`: map of
  `{ "<repo_relative_path>": "<full source text>" }` for every file referenced
  in `report.findings[].evidence_refs`.

## Component topology

| File | Responsibility |
|---|---|
| `src/types/report.ts` | Strict TypeScript contract mirrored 1:1 from `engine/models.py`. |
| `src/data/loader.ts` | Fetches `repos.json`, `report.json`, and `code_snippets.json` with structured error propagation. |
| `src/components/TopBar.tsx` | 3-Repo Switcher, 0–100 Health Scorecard (Overall + Coupling/Cohesion/Modularity/Stability), Determinism SHA-256 + LLM €-cost badge, and Pre/Post-March 2025 Diff toggle. |
| `src/components/SnapshotDiffBar.tsx` | Expandable Pre- vs. Post-March 2025 comparison banner showing delta KPIs, verdict (`Healthy Evolution` / `AI-Induced Decay` / `Mixed`), and hotspot shifts table. |
| `src/components/ArchitectureGraph.tsx` | Cytoscape.js graph defaulting to layer-grouped modules; click to inspect, double-click (or button) to drill into files; overlay toggles (`Cycles`, `Violations`, `Hotspots`, `Co-Change`); synced dim/highlight & camera focus on selected finding. |
| `src/components/FindingsPanel.tsx` | Top 10 Actionable Findings with category filters, `Severity × Reach × Churn` score breakdown, **Deterministic Facts first**, then LLM Judge Diagnosis & Actionable Fix, and clickable `file:start–end` evidence chips. |
| `src/components/CodeViewerDrawer.tsx` | Auto-opening bottom slide-over code viewer with multi-file evidence tabs, deterministic Java/TS syntax highlighting (`src/utils/highlightCode.ts`), highlighted `start_line–end_line` band, smooth auto-scroll, expand toggle, and `Esc` close. |
| `src/App.tsx` | Split-screen state orchestrator synchronizing repo selection, finding selection, evidence tab, module drill-down, and overlays. |

## Verification

```bash
cd web && npm install
npm run build    # strict tsc -b && vite build
npm run dev      # local preview at http://localhost:5173/
```
