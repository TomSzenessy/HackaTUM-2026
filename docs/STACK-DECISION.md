# Stack decision record

<!-- index: operate | Framework/toolchain decision and rationale | Choosing a project stack or replacing an assumed tool. -->

Status: accepted
Project: ArchJudge
Owner: TomSzenessy
Date: 2026-11-28

## Decision

ArchJudge splits cleanly into two surfaces connected by a strict static JSON
artifact contract (`report.json` + `code_snippets.json`):

1. **Analysis Engine (`engine/`):** Python 3.11+ with `tree-sitter-language-pack`
   (precompiled Java & TypeScript/TSX AST parsing), `networkx` (directed graphs,
   Fan-In/Out, Tarjan Strongly Connected Components), `duckdb` (single embedded
   `analysis.duckdb` with 4 tables), `pydantic` v2 (shared output contract),
   `subprocess` `git` (fast single-pass `git log` forensics and detached
   `git worktree` snapshot diffs), and the `openai` SDK (OpenAI-compatible
   `temperature=0` LLM Judge and optional EmbeddingGemma 2 endpoint).
2. **Interactive UI (`web/`):** React 18 + Vite 6 + TypeScript 5.7 (strict) +
   Tailwind CSS v4 + Cytoscape.js + Lucide icons, loading static JSON bundles
   directly from `web/public/data/<repo>/` with zero live backend required at
   demo time.

## Decision criteria

- **Zero native build friction:** `tree-sitter-language-pack` ships prebuilt
  grammars for Java and TypeScript/TSX; `duckdb` ships as a single embedded wheel.
- **Deterministic & auditable core:** Every structural metric, cycle, boundary
  violation, and rank score is computed deterministically before any model call.
- **Demo reliability:** Static JSON export decouples expensive 300k+ LOC offline
  analysis from instant browser rendering and repo switching.
- **Shared contract:** `engine/models.py` (Pydantic v2) and
  `web/src/types/report.ts` (TypeScript) mirror each other 1:1.

## Options considered

- **Tree-sitter vs. regex / compiler ASTs (JavaParser + tsc):** Tree-sitter parses
  both Java and TypeScript/TSX uniformly in milliseconds without requiring target
  repo builds or dependency resolution.
- **DuckDB vs. SQLite / Postgres:** DuckDB natively handles analytical queries
  and `DOUBLE[]` embedding arrays in a single embedded file (`analysis.duckdb`).
- **Cytoscape.js vs. React Flow:** Cytoscape.js natively supports directed graph
  styling, class-based dim/highlight transitions, and smooth subgraph fitting for
  module-to-file drill-down.

## Confirmation

Owner: TomSzenessy
Date: 2026-11-28
Human confirmation: Stack specified in the CHECK24 HackaTUM mission brief and
verified end-to-end via `engine/tests` and `web` production build.
