# Project vision

<!-- index: operate | Accepted product direction, constraints, and success evidence | Starting a project or making a high-impact scope decision. -->

Status: accepted
Project: checkGPT
Owner: TomSzenessy
Date: 2026-11-28

## Outcome

checkGPT is a codebase architecture visualizer and judge built for the CHECK24
HackaTUM challenge ("Visualise and judge a codebase", targeting `ls1intum/Artemis`
and two other 300k+ LOC repositories). A newcomer can grasp a 300k+ LOC system's
intended vs. actual architecture in under 60 seconds, inspect the Top 5–10
highest-impact architectural flaws ranked deterministically by
`Score = Severity × Reach (Fan-In) × Churn`, and jump straight from any finding
to the highlighted dependency subgraph and exact `file:start_line-end_line`
source code.

## Users and context

- **Hackathon judges and principal architects** evaluating large Java/TypeScript
  monorepos (`ls1intum/Artemis`, `keycloak/keycloak`, `calcom/cal.com`) who need
  high-signal, verifiable findings instead of 500-warning linter dumps.
- **Engineers onboarding to large codebases** who need a layered module map with
  on-demand file drill-down and Pre- vs. Post-March 2025 drift visibility
  (**Healthy Evolution** vs. **AI-Induced Decay**).

## Platforms and constraints

- **Deterministic core first, LLM on top:** Stages 1–5 (file filtering, AST
  parsing, dependency graph, Tarjan cycles, layering/ArchUnit rules, git
  forensics, scoring) are 100% deterministic with a reproducible SHA-256 hash.
  The LLM Judge (`temperature=0`, strict JSON) receives ONLY the Top 10 ranked
  findings plus exact code slices—never whole files or full repositories.
- **Local-first UI:** checkGPT Studio (`studio/`, start with
  `python3 -m studio.pipeline --add <repo>` then `python3 -m studio.server`) is the
  primary UI and reuses the engine locally. The legacy `web/` app, which loaded
  static bundles under `web/public/data/<repo>/`, is deprecated (#62).
- **Selective embeddings (Gatekeeper):** EmbeddingGemma 2 / OpenAI-compatible
  embeddings (with deterministic local TF-IDF fallback offline) run only on
  DuckDB-filtered suspicious classes (`loc > 300 AND fan_in > 5 AND lcom > 0.7`)
  and high-churn commit histories.

## Non-goals

- Running a hosted multi-tenant SaaS backend or continuous live git polling at
  demo time.
- Piping entire repositories into LLMs or emitting unranked static-analysis dumps.
- Deep, language-specific semantics for every language: beyond the dedicated plugins
  (Java, TypeScript/JavaScript, Python, C/C++), languages share one generic tree-sitter plugin.

## Success evidence

- `make verify` passes cleanly across both registered surfaces (`engine` pytest
  suite and the `web` build while `web/` still exists; `studio` has its own pytest suite).
- Repeated runs of `python -m engine.run --repo <path> --out <dir> --no-llm`
  produce byte-identical `determinism_hash` values and populate all 4 DuckDB
  tables (`files_and_methods`, `dependency_edges`, `commit_history`, `vectors`).
- Clicking any finding in the UI highlights its `affected_nodes` and
  `affected_edges` on the architecture map and opens the syntax-highlighted code viewer
  scrolled to `start_line–end_line`.
