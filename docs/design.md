# Visual direction and UX design

<!-- index: design | Visual direction, design tokens, and UX principles for ArchJudge | Designing, modifying, or reviewing any UI surface. -->
<!-- covers: web/src/index.css web/src/components/TopBar.tsx web/src/components/ArchitectureGraph.tsx web/src/components/FindingsPanel.tsx web/src/components/CodeViewerDrawer.tsx web/src/components/SnapshotDiffBar.tsx -->

## Aesthetic direction

**Engineering Instrument (Dark-First).** ArchJudge presents dense architectural
telemetry (300k+ LOC dependency graphs, Fan-In/LCOM metrics, Git churn, source
code evidence) with the restraint of a precision developer tool rather than a
marketing dashboard.

- **No decorative clutter:** Zero purple/neon gradients, zero glassmorphism
  blurs on content cards, zero unranked warning dumps.
- **Hierarchy:** One primary interactive canvas (Hierarchical Module Graph on
  the left) paired with one prioritized action queue (Top 10 Findings on the
  right) and an on-demand slide-over Code Viewer drawer anchored at the bottom.
- **Evidence-first reading order:** Every finding card renders **Deterministic
  Facts** above **LLM Judge Diagnosis** and **Actionable Fix**, followed by
  clickable `file:start–end` evidence chips.

## Design tokens

| Role | Token / Value | Usage |
|---|---|---|
| Ground | `slate-950` (`#020617`) | App background, graph canvas, code viewer |
| Surface | `slate-900` (`#0f172a`) | Top bar, panel headers, cards, inspector |
| Hairline border | `slate-800` / `slate-700` | Structural separation without heavy drop shadows |
| Primary text | `slate-100` (`#f1f5f9`) | Headings, metrics, code identifiers |
| Secondary text | `slate-400` (`#94a3b8`) | Metadata, labels, captions |
| Selection & Co-Change | `sky-400` / `sky-500` (`#38bdf8`) | Active selection ring, co-change dashed edges, evidence chips |
| Cycles & Critical / Decay | `rose-400` / `rose-500` (`#f43f5e`) | Tarjan SCC nodes/edges, critical severity, AI-Induced Decay |
| Violations & High | `amber-300` / `amber-500` (`#f59e0b`) | Layering & ArchUnit violations, highlighted code band |
| Healthy & Verified | `emerald-400` / `emerald-500` (`#10b981`) | Healthy scores (≥80), determinism badge, Healthy Evolution |
| Numerals | `tabular-nums` | All health scores, LOC, Fan-In, LCOM, line numbers, € costs |

## Interaction & accessibility invariants

- **60-second clarity:** Graph defaults to layer-grouped **Modules** (`client` →
  `web` → `service` → `repository` → `domain` → `shared`); double-click or click
  "Drill down" to inspect files with a single-click breadcrumb return.
- **Synced click-through traceability:** Clicking any finding dims unrelated
  graph elements, highlights `affected_nodes` and `affected_edges`, fits the
  subgraph, and opens the Code Viewer drawer auto-scrolled to `start_line`.
- **Keyboard & motion:** `Esc` closes the code viewer; all interactive controls
  use native `<button>` / `<select>` with `aria-pressed` / `aria-label`; CSS
  respects `prefers-reduced-motion: reduce`.
- **Every screen state:** Explicit skeleton loading state, actionable retry
  error state, empty category filter state, and missing-snippet fallback state.
