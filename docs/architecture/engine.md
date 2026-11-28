# Analysis Engine (`engine/`)

<!-- index: design | Deterministic Python analysis engine, DuckDB schema, scoring, embeddings, diff, and LLM judge | Changing AST parsing, graph rules, DuckDB tables, scoring, embeddings, or snapshot diff. -->
<!-- covers: engine/*.py engine/pyproject.toml engine/requirements.txt engine/tests/*.py -->

`engine/` is the offline Python 3.11+ analysis pipeline that converts a local
Git repository into static JSON artifacts (`report.json` + `code_snippets.json`)
and a single embedded DuckDB database (`analysis.duckdb`).

## Public CLI interface

```bash
# Deterministic offline analysis (with Gatekeeper embeddings & commit clustering):
.venv/bin/python -m engine.run --repo /path/to/Artemis --out web/public/data/artemis --no-llm

# With Pre/Post-March 2025 snapshot diff and OpenAI-compatible LLM Judge (temperature=0):
OPENAI_API_KEY=... .venv/bin/python -m engine.run \
  --repo /path/to/Artemis \
  --out web/public/data/artemis \
  --baseline-date 2025-02-28

# Project a native report into the checkGPT web bundle (see docs/architecture/web.md):
.venv/bin/python -m engine.ui_export --report <out>/report.json --snippets <out>/code_snippets.json \
  --repo-root /path/to/Artemis --slug artemis --name ls1intum/Artemis --out web/public/data
```

## Module map

| Module | Responsibility |
|---|---|
| `models.py` | Strict Pydantic v2 contract for `report.json` & `code_snippets.json` (the full native analysis; the web app reads the `ui_export.py` projection). |
| `ai_evidence.py` | Git-declared AI assistance since a date (default 2025-03-01, `--ai-since`) (#8): commits whose `Co-authored-by:` trailers name an AI tool (Claude, Copilot, Cursor, Codex, Devin, Gemini, …) or whose author is an AI agent account; per tool, per month, per file, and average change size. Dependency/CI bots do not count. |
| `validate_history.py` | Predictive validation (#9): runs the detector on a snapshot before `--before` (default 2025-03-01) and checks each ranked finding against HEAD (cut edges / import edges gone, file gone, or cyclomatic complexity down ≥ 20%), with the resolving commit (`git log -S` for imports, largest deletion for files); compares the top 10 with ranks 11–50 as a control. |
| `stability.py` | Ranking-stability probe (#17): reruns the deterministic pipeline with several `--max-commits` values and reports the Jaccard similarity of the top-K finding sets (`python -m engine.stability --repo <path>`). |
| `ui_export.py` | Projects a native report into the web bundle (`web/src/types.ts`): caps the module plate at 28 (folding the rest per layer), keeps key files per module plus every cited file, normalises impact and hotspot scores to 0–100, precomputes each shipped file's blast radius (transitive dependents and their modules) on the full file graph, and writes `repositories.json`. |
| `config.py` | Aggressive exclusion lists, concrete layering rules, scoring weights, and LLM € pricing constants. |
| `filters.py` | Deterministic sorted walker excluding generated code, `node_modules`, `i18n`, `liquibase`, tests; infers intended module & layer; discovers `*Architecture*.java` ArchUnit files. When a repository declares several build units, they become the intended modules (#5, #15): every `src/main/java` root is a Maven/Gradle module and every non-root `package.json` directory a TypeScript workspace package; single-unit repos keep package/folder modules. |
| `parser.py` | `tree-sitter-language-pack` AST parser for Java & TypeScript/TSX extracting packages, imports with line numbers, classes, methods, exact line ranges, LOC, deterministic LCOM (accessors and constructors excluded, so entities are not god classes), Java record components as fields, static members excluded from instance state, enclosing classes registered before nested ones, TS constructor parameter properties, `#private` fields and arrow-function members/functions, ArchUnit `noClasses()` rules, and declared module-API boundaries (`extract_module_api_rules`: an abstract ArchUnit base using `getModule<Api|Domain|Dto>Subpackage()` plus per-module subclasses naming `getModulePackage()` and `getIgnoredClasses()`). |
| `pr_check.py` | PR mode (#12): builds the dependency graph for a base and a head ref in temporary detached worktrees (no history, no LLM) and reports new/removed cross-module dependencies, module cycles and boundary violations with head-side `file:line` evidence; exits 1 when a change adds a cycle or a violation (`python -m engine.pr_check --repo <path> --base main --head HEAD`). |
| `roles.py` | Precision gate (#3): classifies each file as logic, entity, dto, constants, generated, test, config or entrypoint from path, name and a bounded header read, and declares which finding categories may be raised on which roles. |
| `graph.py` | `networkx.DiGraph` at file & module levels; resolves Java FQNs, wildcards and same-package type references (no import needed), TS relative/aliased imports, tsconfig `paths` (nearest tsconfig wins) and workspace package names (`@scope/pkg[/sub]`); records per-language import-resolution coverage; computes Fan-In/Out, Tarjan SCC cycles, layering, ArchUnit, and declared module-API violations (#5, #15). |
| `git_forensics.py` | Single-pass `git log --numstat -M --relative` parser for per-file churn and hidden co-change coupling (zero direct import edge). Renamed files keep their pre-rename history, non-ASCII paths are read verbatim (`core.quotePath=false`), a `--repo` subdirectory works, and a timeout or git failure is reported on stderr instead of silently zeroing history (#26). |
| `benchmark.py` | Seeded-defect recall benchmark (#10): in a throwaway worktree injects deterministic defects (a cycle-closing import between modules not yet in one cycle group, a domain→service import, a 25-branch method in a widely imported logic file), runs the pipeline and reports each seed's rank plus recall@10 / recall@50 (`python -m engine.benchmark --repo <path>`). |
| `cost.py` | Cost contrast (#13): estimates the analysed source as LLM input (~4 characters per token over the exact file bytes) and prices one whole-repo read at the judge's input price, with the number of 200k-token context windows it would need. |
| `db.py` | Single embedded DuckDB (`analysis.duckdb`) owning the 4 tables (`files_and_methods`, `dependency_edges`, `commit_history`, `vectors`), columnar bulk inserts (one `unnest` statement per table), a transactional vector upsert keyed by `(snapshot, entity_type, entity_id)`, `vector_stats`, and native SQL `list_cosine_similarity` nearest-neighbor search (`query_nearest_neighbors`) that drops NaN similarities from zero-norm vectors. |
| `embeddings.py` | Phase 3 Gatekeeper (`loc > 300 AND fan_in > 5 AND lcom > 0.7`) for misplaced-method detection and commit-message clustering for divergent change. Supports local `sentence-transformers` (`google/embeddinggemma-2` in 270M text-only selective loading with safe `bfloat16`/`float32` precision and Matryoshka truncation), Ollama `/api/embed`, OpenAI-compatible `/v1/embeddings`, and a deterministic local TF-IDF fallback. |
| `embeddings_cli.py` | CLI for inspecting (`stats`), querying (`search` via DuckDB SQL `list_cosine_similarity`), and live-testing (`test-live`) the DuckDB embeddings database; `stats` on a missing database exits non-zero without creating it. |
| `scoring.py` | Computes `Score = Severity × Reach × Churn`, 0–100 `HealthScores`, Top-K selection (`select_top_findings`: at most 3 findings per category, remaining slots by raw score, scores normalised to 0–100 as `100·ln(1+raw)/ln(1+max_raw)`) (#17), and reproducible SHA-256 `determinism_hash` (covering files, edges, findings, churn, co-change pairs, health scores and declared rules; a doubly-violating edge counts once in health) (#26). Hotspots are complexity × churn (#16): per-method McCabe cyclomatic complexity from the AST, gated at a method CC ≥ 10 or file CC ≥ 60, weighted by reach and churn, with the most complex methods as evidence; long-but-flat files are not hotspots. Module cycles are reported as a greedy weighted feedback-arc cut (the thinnest module edges whose removal makes the group acyclic, entry-point imports ignored) (#4); `apply_precision_gate` drops findings on file roles their category does not fit and accessor/constructor "misplaced methods" (#3). |
| `judge.py` | OpenAI-compatible LLM Judge (`temperature=0`, `json_object`, bounded by `JUDGE_TIMEOUT_SECONDS` / `JUDGE_MAX_TOKENS`) receiving ONLY the Top 10 deterministic findings + exact `start_line–end_line` code slices; parses answers tolerantly (non-string or missing fields fall back per field), reports provider failures on stderr, caches answers by model + determinism hash + prompt under `.cache/checkgpt/judge` (or `CHECKGPT_CACHE_DIR`) so a rerun costs €0 and repeats the same text, tracks token € cost, and falls back deterministically when offline. |
| `envfile.py` | Reads the gitignored `.env` as plain data for the judge (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`; `--model` overrides the model); the process environment wins and `<...>` placeholders count as unset. |
| `diff.py` | Runs the deterministic pipeline on a historical commit via a temporary detached `git worktree`, compares whole module SCCs (a reshuffled cycle counts as new and resolved), honours a baseline date with or without a time, ranks hotspot shifts by absolute line impact, and classifies drift into `Healthy Evolution`, `AI-Induced Decay`, or `Mixed`. |
| `exporter.py` | Writes `report.json` and `code_snippets.json` (only files referenced in `findings[].evidence_refs`). |
| `run.py` | Orchestrator and CLI entry point (`python -m engine.run`). |

## Invariants

- Stages 1–5 and local fallback embeddings must be 100% deterministic: repeated
  runs on the same commit produce identical `determinism_hash`.
- Never pass whole files or whole repositories to an LLM; `judge.py` slices only
  `evidence_refs` line windows.
- `diff.py` always cleans up its temporary `git worktree` and never mutates the
  target repository's working tree.
- Any schema change in `models.py` that the UI needs must be carried through `ui_export.py` into `web/src/types.ts`
  in the same commit.
