# Stack decision record

<!-- index: operate | Framework/toolchain decision and rationale | Choosing a project stack or replacing an assumed tool. -->

Status: accepted
Project: checkGPT
Owner: TomSzenessy
Date: 2026-11-28

## Decision

checkGPT splits cleanly into two surfaces connected by a strict static JSON
artifact contract (`report.json` + `code_snippets.json`):

1. **Analysis Engine (`engine/`):** Python 3.11+ with `tree-sitter-language-pack`
   (precompiled grammars; Java, TypeScript/TSX/JavaScript, Python and C/C++ have dedicated
   plugins, further languages one generic plugin), `networkx` (directed graphs,
   Fan-In/Out, Tarjan Strongly Connected Components), `duckdb` (single embedded
   `analysis.duckdb` with 4 core tables, plus the intended-architecture tables of #39), `pydantic` v2 (shared output contract),
   `subprocess` `git` (fast single-pass `git log` forensics and detached
   `git worktree` snapshot diffs), and the `openai` SDK (OpenAI-compatible
   `temperature=0` LLM Judge and optional EmbeddingGemma 2 endpoint).
2. **Interactive UI (`studio/`, primary):** checkGPT Studio, a local Python
   server plus page (Overview, Fix first, Files/Code, Map, Similarity, History)
   that reuses the engine; it replaces `web/` (#62, owner decision 2026-11-28).
   **Legacy UI (`web/`, deprecated, removal by 2026-12-31):** checkGPT, React 19 + Vite + strict TypeScript
   with a hand-written design system and a custom SVG layered architecture map
   (started from the "Strata" interface design), loading static JSON bundles
   directly from `web/public/data/<repo>/` with zero live backend required at
   demo time.

## Decision criteria

- **Zero native build friction:** `tree-sitter-language-pack` ships prebuilt
  grammars for Java and TypeScript/TSX; `duckdb` ships as a single embedded wheel.
- **Deterministic & auditable core:** Every structural metric, cycle, boundary
  violation, and rank score is computed deterministically before any model call.
- **Demo reliability:** Static JSON export decouples expensive 300k+ LOC offline
  analysis from instant browser rendering and repo switching.
- **Shared contract:** `engine/core/models.py` (Pydantic v2) is the native analysis;
  `engine/export/ui_export.py` projects it into the web types (`web/src/types.ts`).

## Options considered

- **Tree-sitter vs. regex / compiler ASTs (JavaParser + tsc):** Tree-sitter parses
  both Java and TypeScript/TSX uniformly in milliseconds without requiring target
  repo builds or dependency resolution.
- **DuckDB vs. SQLite / Postgres:** DuckDB natively handles analytical queries
  and `DOUBLE[]` embedding arrays in a single embedded file (`analysis.duckdb`).
- **Custom SVG layered map vs. Cytoscape.js / React Flow:** a force or generic
  graph turns into a hairball at 20+ modules; a measured top-to-bottom layered
  plate with distributed edge ports stays readable and keyboard-accessible.
  Cytoscape.js was used first and replaced for that reason.

## Confirmation

Owner: TomSzenessy
Date: 2026-11-28
Human confirmation: Stack specified in the CHECK24 HackaTUM mission brief and
verified end-to-end via `engine/tests` and `web` production build.
