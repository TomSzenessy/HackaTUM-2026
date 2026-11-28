# Analysis Engine (`engine/`)

<!-- index: design | Deterministic Python analysis engine, DuckDB schema, scoring, embeddings, diff, and LLM judge | Changing AST parsing, graph rules, DuckDB tables, scoring, embeddings, or snapshot diff. -->
<!-- covers: engine/*.py engine/core/*.py engine/analysis/*.py engine/evaluation/*.py engine/history/*.py engine/export/*.py engine/tools/*.py engine/tools/*.html engine/intended/*.py engine/languages/*.py engine/pyproject.toml engine/requirements.txt engine/tests/*.py -->

`engine/` is the offline Python 3.11+ analysis pipeline that converts a local
Git repository into static JSON artifacts (`report.json` + `code_snippets.json`)
and a single embedded DuckDB database (`analysis.duckdb`).

## CLI

All entry points run from the repository root with the engine environment
(`uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r engine/requirements.txt`).
Flags below are the live `argparse` definitions; `--help` prints the same.

### `python -m engine.run` (the pipeline; `engine/run.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Target Git repository (a subdirectory of a repository works). |
| `--out PATH` | required | Output directory, e.g. `web/public/data/<slug>`; receives `report.json`, `code_snippets.json`, and the DuckDB file unless `--db` is given. |
| `--db PATH` | `<out>/analysis.duckdb` | DuckDB database to write; rows are replaced per `--snapshot`. |
| `--snapshot LABEL` | `HEAD` | Snapshot label used as the key of every DuckDB row and the report. Analysis reads the checkout and its HEAD history. Use `--baseline` or `--baseline-date` for historical comparison. |
| `--cycle-exception ID` | none | Mark a reported dependency cycle as an accepted exception. Repeat for multiple IDs. |
| `--blast-path-limit N` | `20` | Maximum reverse-dependency paths stored per file. Zero keeps only counts and direct dependents. |
| `--max-commits N` | `2000` | Positive bound for the non-merge Git history scanned by forensics, Commit topics, and snapshot diff. |
| `--top-k N` | `10` | Findings kept in the ranked list; must be `>= 1`. |
| `--no-llm` | off | Skip the LLM Judge; the deterministic fallback text is used and no request is made. |
| `--model NAME` | `OPENAI_MODEL` from the environment or `.env`, else `gpt-4o-mini` | OpenAI-compatible model for the Judge (ignored with `--no-llm`). |
| `--no-embeddings` | off | Skip Phase 3 selective embeddings and commit-message clustering. |
| `--embedding-backend {local-st,ollama,openai,local-tfidf}` | `EMBEDDING_BACKEND` from the environment, else auto-detected | Embedding backend. Without a backend, a HuggingFace-style model id (containing `/`) selects `local-st` and a URL selects Ollama or OpenAI-compatible; with neither set, the deterministic TF-IDF fallback runs. |
| `--embedding-model NAME` | `EMBEDDING_MODEL`, else `google/embeddinggemma-2` for `local-st` | Embedding model name. |
| `--embedding-url URL` | `EMBEDDING_BASE_URL` | Embedding server URL (Ollama `11434` or an OpenAI-compatible `/v1` base). |
| `--embedding-dim N` | `256` (`DEFAULT_TRUNCATE_DIM`) | Matryoshka truncation (the documented values are 128, 256, 512, 768). |
| `--baseline SHA-OR-TAG` | none | Historical ref for the snapshot diff; takes precedence over `--baseline-date`. |
| `--baseline-date YYYY-MM-DD` | none | Historical date; the diff uses the last commit before it. |
| `--ai-since YYYY-MM-DD` | `2025-03-01` | Count git-declared AI-assisted commits since this date; `''` skips the count. |

Settings read from the environment: `OPENAI_API_KEY`, `OPENAI_BASE_URL`,
`OPENAI_MODEL`, and the embedding variables (`EMBEDDING_BACKEND`,
`EMBEDDING_MODEL`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`,
`USE_REMOTE_EMBEDDINGS`) all come from the process environment or the gitignored
`.env` via `engine/core/envfile.py` (`get_setting`; process environment wins, `<...>`
placeholders are unset).
The Judge caches answers under `.cache/checkgpt/judge` (or `CHECKGPT_CACHE_DIR`).

```bash
# Deterministic offline analysis, no LLM, no embedding server:
.venv/bin/python -m engine.run --repo /path/to/Artemis --out web/public/data/artemis --no-llm

# Judge on, with the pre-March-2025 snapshot diff:
OPENAI_API_KEY=... .venv/bin/python -m engine.run --repo /path/to/Artemis \
  --out web/public/data/artemis --baseline-date 2025-02-28
```

### `python -m engine.export.ui_export` (web bundle projection; `engine/export/ui_export.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--report PATH` | required | Native `report.json` written by `engine.run`. |
| `--snippets PATH` | required | Native `code_snippets.json` written by `engine.run`. |
| `--repo-root PATH` | none | Analysed repository, used for test-file detection. |
| `--slug SLUG` | required | Bundle directory name and switcher key. |
| `--name OWNER/REPO` | required | Display name. |
| `--description TEXT` | `""` | Short description shown in the switcher. |
| `--out PATH` | required | Web data root, e.g. `web/public/data`; writes `<out>/<slug>/` and updates `repositories.json`. |

### `python -m engine.tools.pr_check` (PR mode; `engine/tools/pr_check.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to compare. |
| `--base REF` | required | Base ref (builds a temporary detached worktree, no history, no LLM). |
| `--head REF` | `HEAD` | Head ref. |
| `--json` | off | Print the full report as JSON instead of the summary. |

Exit status is `1` when the change adds a module cycle or a layering/module-API violation, else `0`.

### `python -m engine.tools.validate_history` (predictive validation, #9; `engine/tools/validate_history.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to validate. |
| `--before YYYY-MM-DD` | `2025-03-01` | Snapshot cut-off: findings are produced on the last commit before this date. |
| `--json PATH` | none | Also write the full result as JSON to this file. |

### `python -m engine.tools.stability` (ranking stability, #17; `engine/tools/stability.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to probe. |
| `--max-commits N [N ...]` | `800 1000 1200` | `--max-commits` values to compare; prints pairwise Jaccard similarity of the top-K sets. |
| `--top-k N` | `10` | Size of each compared set. |

The probe runs the deterministic pipeline only (no LLM, no embeddings).

### `python -m engine.tools.embeddings_cli` (DuckDB vectors; `engine/tools/embeddings_cli.py`)

| Subcommand | Flags | Meaning |
|---|---|---|
| `stats` | `--db PATH` (required), `--snapshot LABEL` | Vector row counts and dimensions. A missing database exits `2` and is not created. |
| `search` | `--db PATH` (required), `--query TEXT` (required), `--entity-type {class,method,commit_cluster}` (default `class`), `--snapshot LABEL` (default `HEAD`), `--top-k N` (default `5`), `--backend` (default `local-st`), `--model NAME` (default `google/embeddinggemma-2`), `--url URL`, `--truncate-dim N` (default `256`) | Embeds the query and ranks stored vectors by DuckDB `list_cosine_similarity`. |
| `test-live` | `--backend` (default `local-st`), `--model` (default `google/embeddinggemma-2`), `--url URL`, `--truncate-dim N` (default `256`), `--db PATH` (optional persistent database) | Strict live check (no silent fallback): embeds three sample texts, prints their cosine similarities, then runs the pipeline on a synthetic Java repository in a temporary directory and writes the vectors to DuckDB (`--db` keeps the database). |

### `python -m engine.tools.embedding_lab` (standalone embedding explorer; `engine/tools/embedding_lab.py`)

Indexes any Git repository — not only Java/TypeScript — into a self-contained
HTML explorer. It respects `.gitignore` through `git ls-files`, skips tiny,
huge and lock files, extracts real imports across Python, TypeScript/JS, Java,
and docs, embeds each eligible file, and derives the similarity matrix, 2-D
projection, domain clusters, hidden bridges, and doc gaps. The generated
`docs/architecture/embedding-lab.html` is not committed (it embeds local paths; it is
gitignored, regenerate it on demand); the DuckDB file stores one `lab_vectors` row per
indexed file for live search.

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to index. |
| `--out PATH` | required | Standalone HTML file to write. |
| `--db PATH` | `<out>.duckdb` | DuckDB file for `lab_vectors` and `--serve` queries. |
| `--min-lines N` | `15` | Skip files with fewer non-blank lines. |
| `--max-bytes N` | `150000` | Skip files larger than this. |
| `--max-files N` | `350` | Cap the indexed files (highest-signal first). |
| `--include-tests` | off | Include test files in the index. |
| `--backend {auto,openai,local-st,ollama,local-tfidf}` | `auto` | Embedding backend; `auto` prefers OpenAI when `OPENAI_API_KEY` is set, else `local-st`. |
| `--model NAME` | backend default | Embedding model (`text-embedding-3-small` or `google/embeddinggemma-2`). |
| `--url URL` | none | Embedding server URL. |
| `--truncate-dim N` | `256` | Matryoshka truncation. |
| `--serve` | off | Keep running and expose live `/api/search` on the lab's DuckDB vectors. |
| `--port N` | `8787` | Port for `--serve`. |

### `python -m engine.export.enrich_bundles` (neural bundle upgrade; `engine/export/enrich_bundles.py`)

Post-export pass over an existing web data root. For every `<slug>/report.json`
it replaces the local-TF-IDF fallback peers in `file_inspections` with real
neural neighbours for **all** shipped files (not only the key files), records
the backend/model in `embedding_source`, and writes `semantic_insights`:
cross-module semantic twins, undocumented high-blast hotspots, and pre-scored
concept queries (per-repo queries for artemis/calcom/keycloak, generic fallback
otherwise). It rewrites `report.json` in place, so run it after `ui_export`.

| Flag | Default | Meaning |
|---|---|---|
| `--data-root PATH` | `web/public/data` | Directory containing `<slug>/report.json` bundles. |
| `--backend {auto,openai,local-st,ollama,local-tfidf}` | `auto` | Embedding backend; `auto` prefers OpenAI when `OPENAI_API_KEY` is set, else `local-st`. |
| `--model NAME` | backend default | Embedding model. |
| `--truncate-dim N` | `256` | Matryoshka truncation. |

## Dependency cycles (#52)

`report.json.dependency_cycles` version 1 lists strongly connected file and module groups,
ordered by decreasing size and then by member path. Each group has an ID derived from
its level and sorted membership. Its example is one shortest directed cycle through
the lexicographically first member, with a concrete source file, target file, and import line
for each hop. Module hops use cross-module imports, so a cycle inside one module cannot
create a module cycle. File self-imports are listed separately. Unresolved internal import sites
and unmatched exception IDs are recorded. An import the type checker alone reads (Python inside
`if TYPE_CHECKING:` but not its `else`; TypeScript `import type` or `export type ... from`, not `import { type X }`,
which still loads the module under `verbatimModuleSyntax`) is still an edge with `ResolvedEdge.type_only = true`, but it is no hop of a cycle: the plugins list its
line in `ParsedFile.type_only_lines`, and `graph.runtime_graphs` builds the graphs cycles come from (#90). When a
spec is imported for types and at run time, `import_lines` names the runtime import; a line that also holds a
runtime import is never type-only. Resolution totals by language remain in
`meta.import_resolution`. The report covers resolved static dependencies and may miss runtime
relationships. Accepted exceptions remain visible with `excepted: true`.

## Change reach (#51)

`report.json.change_reach` version 1 is computed from every file in the analyzed
snapshot, before UI sampling. An import `A → B` means A depends on B, so a change
to B can reach A. For each file, the report lists direct dependents, the count of
unique reachable dependents, affected components, and Blast Ratio. The denominator
is the number of analyzed files minus one, clamped at zero. The starting file is
excluded, even when it belongs to a cycle. A zero denominator gives ratio zero.

Path examples follow imports in reverse. Breadth-first search selects shortest paths
and breaks ties by sorting predecessor paths. Exports keep at most the configured
number of examples per file and flag truncation. The path limit does not affect
total counts or affected components. Static import resolution totals and external
import counts describe the graph's coverage. Runtime relationships can be missing.

## Commit topics (#50)

With embeddings enabled, the pipeline exports `commit_topics` in the native
report. The web exporter writes it to `commit_topics.json` beside the web report
and marks it with `commit_topics_available`. The bundle includes the analyzed
snapshot SHA, actual embedding backend and model, shallow-history flag, GitHub
commit link prefix when available, ordered commits and their topic IDs, and
file roles and direct import counts. Commit subjects and file paths are
included in the bundle. Review the data before sharing an export of a private
repository. Choose `--embedding-backend local-tfidf` to keep embeddings local.

The window counts all scanned non-merge commits, including skipped entries.
Files are attributed to their current path across renames. Pure renames, commits
over the existing 25-file cap, commits without analyzed files, empty or generic
subjects, and invalid embeddings are excluded from topic evidence. A single
embedding batch deduplicates identical subjects while preserving individual
commit SHAs. Cosine similarity against each topic's first vector assigns
topics newest-first at 0.82 for neural models or 0.25 for TF-IDF. The size
of the exported corpus can affect TF-IDF weights. Browser window changes reuse
the exported assignments, and vectors stay in the engine.

The browser considers a logic file a candidate when two or more topics each
have at least two commits touching it. The result is evidence of repeated
changes across topics inferred from messages. Static roles exclude expected
shared files such as application entry points and configuration. Import
counts provide context for ordinary shared logic. Small or shallow history and
vague commit subjects limit what this approach can show.

## Module map

The pipeline (`run.py`) sits at the top of `engine/`; everything else lives in one subpackage per concern. Old flat module names (`engine.parser`, `python -m engine.pr_check`, ...) still resolve to the same modules through `engine/_legacy.py`, so existing commands and imports keep working; new code imports the new paths.

| Path | Responsibility |
|---|---|
| `run.py` | Orchestrator and CLI entry point (`python -m engine.run`). |

### `engine/core/`

Foundations shared by every stage.

| Module | Responsibility |
|---|---|
| `code.py` | The language-neutral code model every stage shares: `SourceFile` (path, language, module, layer), `ParsedFile`, `ClassInfo`, `MethodInfo`, plus the tree-sitter helpers every plugin uses (cached parsers, node text, non-blank LOC, LCOM, McCabe complexity). |
| `config.py` | Aggressive exclusion lists, concrete layering rules, scoring weights, and LLM € pricing constants. |
| `db.py` | Single embedded DuckDB (`analysis.duckdb`) owning the 4 core tables (`files_and_methods`, `dependency_edges`, `commit_history`, `vectors`; `files_and_methods` also stores each row's `layer` and McCabe `complexity`, per method or summed per file; `dependency_edges` the violated rule's message and the broken declared and convention rule names) and the intended-architecture tables (#39: `intended_rules` with the actual modules each rule reaches and its whitelist `exceptions`, `intended_module_edges`); columns added later are created when an older database is opened; columnar bulk inserts (one `unnest` statement per table), a transactional vector upsert keyed by `(snapshot, entity_type, entity_id)`, `vector_stats`, and native SQL `list_cosine_similarity` nearest-neighbor search (`query_nearest_neighbors`) that drops NaN similarities from zero-norm vectors. |
| `envfile.py` | Reads the gitignored `.env` as plain data for the judge (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`; `--model` overrides the model); the process environment wins and `<...>` placeholders count as unset. |
| `models.py` | Strict Pydantic v2 contract for `report.json` & `code_snippets.json` (the full native analysis; the web app reads the `ui_export.py` projection). |

### `engine/analysis/`

The actual architecture, stages 1–4.

| Module | Responsibility |
|---|---|
| `filters.py` | Deterministic sorted walker excluding generated code, `node_modules`, `i18n`, `liquibase`, tests; collects rule, lint, dependency and build files by kind in the same walk (`config_out`: `archunit` (Java test classes named `*Architecture*`, `*ArchUnit*`, `*ArchTest*`, announced by the Java plugin's `rule_file_kind`), `package.json`, Biome, ESLint, dependency-cruiser, Nx `project.json`, `.importlinter`, `setup.cfg`, `pyproject.toml`, `tach.toml`, `ruff.toml`, `.flake8` / `tox.ini`, `.pylintrc`, and `pyarch`: Python test files that may hold PyTestArch / pytest-archon rules, named by the Python plugin's `rule_file_kind`) and each plugin's build markers in the same walk; languages, exclusions, modules and layers come from the language plugins; plus Markdown documentation files (`discover_doc_files`) for File Inspector doc matching (#32). When a repository declares several build units, they become the intended modules (#5, #15): every `src/main/java` root is a Maven/Gradle module and every non-root `package.json` directory a TypeScript workspace package; single-unit repos keep package/folder modules. |
| `git_forensics.py` | Single-pass `git log --numstat -M --relative` parser for per-file churn and hidden co-change coupling (zero direct import edge). Renamed files keep their pre-rename history, non-ASCII paths are read verbatim (`core.quotePath=false`), a `--repo` subdirectory works, and a timeout or git failure is reported on stderr instead of silently zeroing history (#26). |
| `graph.py` | `networkx.DiGraph` at file & module levels; imports are resolved by the language plugin of each file (Java FQNs, wildcards and same-package type references; TS/JS relative/aliased imports, tsconfig `paths` and workspace package names; the generic strategies below); records per-language import-resolution coverage; computes Fan-In/Out and Tarjan SCC cycles. It checks no rules (#39): its edges are plain imports until `engine/intended` compares them; the TS/JS resolution helpers (tsconfig, workspaces) live in `languages/typescript.py`; `has_layered_convention` (#36) lives here as a fact about the layout. |
| `parser.py` | Stage 2: dispatches each file to its language plugin (`parse_source_file`, unknown languages raise). What is extracted per language (packages, imports with line numbers, classes, methods, exact line ranges, LOC, deterministic LCOM with accessors and constructors excluded, Java record components as fields, static members excluded from instance state, TS constructor parameter properties, `#private` fields, arrow-function members) lives in `languages/java.py`, `languages/typescript.py`, `languages/cfamily.py`, `languages/python.py` and `languages/generic.py`. |
| `roles.py` | Precision gate (#3): classifies each file as logic, entity, dto, constants, generated, test, config or entrypoint from path, name and a bounded header read, and declares which finding categories may be raised on which roles. |

### `engine/evaluation/`

Judging what the analysis found.

| Module | Responsibility |
|---|---|
| `cost.py` | Cost contrast (#13): estimates the analysed source as LLM input (~4 characters per token over the exact file bytes) and prices one whole-repo read at the judge's input price, with the number of 200k-token context windows it would need. |
| `embeddings.py` | Phase 3 Gatekeeper (`loc ≥ 300 AND fan_in ≥ 5 AND lcom ≥ 0.7`) for misplaced-method detection and commit-message clustering for divergent change. A file row identifies the class with the highest LCOM. Misplaced-method search embeds at most 250 candidate classes (the suspicious classes, their import neighbours, then their modules), reads each file once and finds the nearest class in memory (#23). Still re-exports the names that moved to `embedding_backends.py` and `file_inspections.py` until 2026-12-31. |
| `embedding_backends.py` | Text to normalised vectors: local `sentence-transformers` (`google/embeddinggemma-2` in 270M text-only selective loading with safe `bfloat16`/`float32` precision and Matryoshka truncation), Ollama `/api/embed`, OpenAI-compatible `/v1/embeddings`, and a deterministic local TF-IDF fallback; warns on stderr when a backend falls back, routes an explicit `backend` before URL heuristics, and truncates TF-IDF vectors like neural ones; the default dimension is 256 in both `engine.run` and `embeddings_cli` (#23). Also the shared cosine and mean-vector math. |
| `file_inspections.py` | Per-file inspection records of the report: symbols, dependencies, co-change partners, semantic neighbours and related documentation. |
| `judge.py` | OpenAI-compatible LLM Judge (`temperature=0`, `json_object`, bounded by `JUDGE_TIMEOUT_SECONDS` / `JUDGE_MAX_TOKENS`) receiving ONLY the Top 10 deterministic findings + exact `start_line–end_line` code slices; parses answers tolerantly (non-string or missing fields fall back per field), reports provider failures on stderr, caches answers by model + determinism hash + prompt under `.cache/checkgpt/judge` (or `CHECKGPT_CACHE_DIR`) so a rerun costs €0 and repeats the same text, tracks token € cost, and falls back deterministically when offline. |
| `scoring.py` | Builds the report graph, 0–100 `HealthScores` (a doubly-violating edge counts once in health), and the reproducible SHA-256 `determinism_hash` (covering files, edges, findings, churn, co-change pairs, health scores and declared rules) (#26). Still re-exports the names that moved to `ranking.py` and `cycle_cuts.py` until 2026-12-31. |
| `ranking.py` | Detects the deterministic findings and ranks them by `Score = Severity × Reach × Churn`; Top-K selection (`select_top_findings`: at most 3 findings per category, remaining slots by raw score, scores normalised to 0–100 as `100·ln(1+raw)/ln(1+max_raw)`) (#17). Hotspots are complexity × churn (#16): per-method McCabe cyclomatic complexity from the AST, gated at a method CC ≥ 10 or file CC ≥ 60, weighted by reach and churn, with the most complex methods as evidence; long-but-flat files are not hotspots. `apply_precision_gate` drops findings on file roles their category does not fit and accessor/constructor "misplaced methods" (#3). |
| `cycle_cuts.py` | Module and file cycles reported as a greedy weighted feedback-arc cut (the thinnest edges whose removal makes the group acyclic, entry-point imports ignored) (#4); used by `ranking.py`, `pr_check.py` and the studio findings. |

### `engine/history/`

Architecture over time.

| Module | Responsibility |
|---|---|
| `commit_topics.py` | Assigns stable topic IDs to the bounded Git history and supplies the versioned evidence for the Findings commit window (#50). |
| `ai_evidence.py` | Git-declared AI assistance since a date (default 2025-03-01, `--ai-since`) (#8): commits whose `Co-authored-by:` trailers name an AI tool (Claude, Copilot, Cursor, Codex, Devin, Gemini, …) or whose author is an AI agent account; per tool, per month, per file, and average change size. Dependency/CI bots do not count. |
| `diff.py` | Runs the deterministic pipeline on a historical commit via a temporary detached `git worktree`, compares whole module SCCs (a reshuffled cycle counts as new and resolved), honours a baseline date with or without a time, ranks hotspot shifts by absolute line impact, and classifies drift into `Healthy Evolution`, `AI-Induced Decay`, or `Mixed`. |

### `engine/export/`

Static artifacts for the web app.

| Module | Responsibility |
|---|---|
| `enrich_bundles.py` | Post-export neural enrichment of shipped web bundles: rebuilds `file_inspections` for every shipped file with neural similar files and doc matches, and computes `semantic_insights` (cross-module semantic twins, undocumented high-blast hotspots, concept queries) in `report.json`. |
| `exporter.py` | Writes `report.json` and `code_snippets.json` (only files referenced in `findings[].evidence_refs`). |
| `ui_export.py` | Projects a native report into the web bundle (`web/src/types.ts`): caps the module plate at 28 (folding the rest per layer), keeps key files per module plus every cited file, normalises impact and hotspot scores to 0–100, precomputes each shipped file's blast radius (transitive dependents and their modules) on the full file graph, exports DuckDB-backed `file_inspections` for shipped files (#32), and writes `repositories.json` (rows validated by `RepoManifestEntry`). |

### `engine/tools/`

Stand-alone CLIs around the pipeline.

| Module | Responsibility |
|---|---|
| `benchmark.py` | Seeded-defect recall benchmark (#10): in a throwaway worktree injects deterministic defects (a cycle-closing import between modules not yet in one cycle group, a domain→service import, a 25-branch method in a widely imported logic file), runs the pipeline and reports each seed's rank plus recall@10 / recall@50 (`python -m engine.tools.benchmark --repo <path>`). |
| `embedding_lab.py` | Standalone Embedding Lab: indexes any Git repository (Python/TS/JS/Java/docs, `.gitignore`-aware), embeds up to 350 files into DuckDB `lab_vectors`, computes similarity, 2-D projection, domain clusters, hidden dependency bridges, and doc gaps, and writes one self-contained HTML explorer (the page template is `embedding_lab.html` beside it); `--serve` adds live neural `/api/search`. |
| `embeddings_cli.py` | CLI for inspecting (`stats`), querying (`search` via DuckDB SQL `list_cosine_similarity`), and live-testing (`test-live`) the DuckDB embeddings database; `stats` on a missing database exits non-zero without creating it. |
| `pr_check.py` | PR mode (#12): builds the dependency graph for a base and a head ref in temporary detached worktrees (no history, no LLM) and reports new/removed cross-module dependencies, module cycles and boundary violations with head-side `file:line` evidence; exits 1 when a change adds a cycle or a violation (`python -m engine.tools.pr_check --repo <path> --base main --head HEAD`). |
| `rule_rediscovery.py` | Rule rediscovery (#11): infers each module's de facto public surface from where other modules' imports land (subpackages with ≥ 5% of incoming imports), compares it with declared module-API rules (agreement, share of imports inside the declared surface), and lists undeclared modules whose internals (service, repository, web, …) are imported from outside as candidate rules (`python -m engine.tools.rule_rediscovery --repo <path>`). |
| `stability.py` | Ranking-stability probe (#17): reruns the deterministic pipeline with several `--max-commits` values and reports the Jaccard similarity of the top-K finding sets (`python -m engine.tools.stability --repo <path>`). |
| `validate_history.py` | Predictive validation (#9): runs the detector on a snapshot before `--before` (default 2025-03-01) and checks each ranked finding against HEAD (cut edges / import edges gone, file gone, or cyclomatic complexity down ≥ 20%), with the resolving commit (`git log -S` for imports, largest deletion for files); compares the top 10 with ranks 11–50 as a control. |

### `engine/languages/` and `engine/intended/`

| Package | Responsibility |
|---|---|
| `languages/` | Language plugins: everything the pipeline knows about a language in one place, behind `LanguageSupport` (`base.py`: extensions, test/generated exclusions, `module_of`, `layer_of`, `assign_modules` from build markers, `parse`, `resolver`). `java.py` and `typescript.py` (TypeScript, TSX and JavaScript) parse Java and JS/TS declarations and imports. JS/TS import resolution covers literal CommonJS and dynamic imports, relative paths (including emitted `.js` paths backed by TS sources), ancestor tsconfig `paths` and workspace packages. `conventions.py` infers Java/TS modules and layers from paths, including Node backend conventions. `cfamily.py` (C and C++ as one family: the header language is decided by content, one resolver and one module scheme `cc:` cover both, includes resolve like the compiler does through the include directories the build declares, methods defined outside their class are attached to it across files, a C file is one unit of file-scope variables and functions; vendored, test and generated files are excluded) with `cbuild.py` (the build scan it and the intended sources share: a CMake command and variable evaluator for targets, links and include directories, Bazel `BUILD` files read with `ast`, `compile_commands.json`). `python.py`: Python modules are packages (import root and top package found from `__init__.py`; subpackages are the modules and split again when big; a flat top package gets one module per file; a build unit with 40 files or more is split by its packages too), Python layers by file name first (`models`, `crud`, `deps`, `views`) then the nearest folder, imports by string (`import_module`, `__import__`, Django `include`), Alembic revisions excluded, dotted package names from the import root. `generic.py`: one tree-sitter plugin driven by a `LanguageSpec` per language (grammar, class/function/field/import/decision node types, namespace, method owner for Go receivers and Rust `impl`, self-field access, Rust `#[cfg(test)]` modules left out of LOC, imports and methods). Studio parses these languages with this plugin too (see “Language ownership” in `studio/README.md`). It supports Go, Kotlin, Scala, C#, PHP, Rust, Ruby and Swift; modules come from build markers when a language has at least three units (`go.mod`, `Cargo.toml`, `*.csproj`, ...), else from the first folder below the shared root, skipping wrapper folders; layers from one path vocabulary. `resolvers.py`: per-strategy import resolution (Python dotted and relative modules from every plausible source root, Go module paths, Kotlin/Scala FQNs, C# namespaces, PHP namespaces and `require`, Rust `crate`/`super`/`self`/`mod` and workspace crates, Ruby `require(_relative)`, SwiftPM targets; the C/C++ include resolver lives in `cfamily.py`). `language_for` / `plugin_for` / `supported_languages` are the registry; filters, parser and graph ask it. |
| `intended/` | Intended architecture (#39), three steps: actual graph (`graph.py`) → intended graph → comparison. `model.py`: `Selector` (layer, package fragment, package prefix, package regex, path glob, path regex, module; `any_of` / `not_any` for unions and exceptions), `IntendedRule` (`forbidden` / `allowed_only` / `allowed` / `only_depends_on` / `only_accessed_by` with `exceptions`, `cross_module_only` for rules written by package name, declared or convention, provenance, the provider's `origin` object), `IntendedContext` (doc files, `config_files` by kind from the same walk, ArchUnit files among them, `extra` for future rule files; `discover_with_context()` builds it for every entry point, so HEAD and the baseline see the same rule sources), `IntendedArchitecture` (intended `module_graph` with `constraint`, `rules` and `metrics` on edges, selector-label nodes; file edges are checked through selectors, never materialised; `resolved_module_graph`, the same intent on the actual modules, and `selector_modules`). `mapping.py` (#39): `map_rules_to_modules` resolves each active rule's selectors to the actual modules whose files they match, so the intended and the actual module graph share their nodes: `forbidden`, `restricted` (module-API target) or `allowed` (documented) edges between modules, the strongest kind naming the pair, rules that bind inside one module as the node's `internal_rules`. `archunit_rules.py` reads the original ArchUnit forms (`noClasses()` statements into `ArchUnitRule`, Artemis-style module API tests into `ModuleApiRule` via `extract_module_api_rules`: an abstract base using `getModule<Api|Domain|Dto>Subpackage()` plus per-module subclasses naming `getModulePackage()` and `getIgnoredClasses()`). `adapters.py` turns `LayerRule`, `ArchUnitRule` and `ModuleApiRule` into `IntendedRule`. `sources.py`: the `IntendedSource` protocol and `DEFAULT_SOURCES` in order `JavaArchUnitSource` (also `archunit.py`: `noClasses()` with package lists or `accessClassesThat`, `classes().should().onlyDependOnClassesThat()` / `onlyBeAccessed().byAnyPackage()` / `onlyHaveDependentClassesThat()`, `layeredArchitecture()` with `whereLayer` constraints, constants and `+` resolved, ArchUnit package patterns including the exact forms `..a.b` and `a.b`, a `noClasses()` rule without a source limited to the `importPackages(...)` set it is checked against and skipped for other hand-built class sets, unknown conditions skipped), `LayerConventionSource` (only when `has_layered_convention`), the TypeScript sources of `lint.py` (#40; generic over repositories, literal config values only via `jsliteral.py`, switched-off rules and `importNames` restrictions skipped): `BiomeSource` (`noRestrictedImports` in `overrides[].includes`), `EslintSource` (`no-restricted-imports`, `@typescript-eslint/no-restricted-imports`, `import/no-restricted-paths` zones; `.eslintrc*`, `eslint.config.*`, `package.json#eslintConfig`; scoped by `files`; legacy `boundaries/element-types` for literal root configurations with simple non-overlapping file and folder patterns and policies between distinct element types, with later policies taking precedence. Config cascades, ignores and computed scopes are skipped), `DependencyCruiserSource` (`forbidden` path rules, `allowed` as documented edges, each with its configuration file and rule line), `NxSource` (`depConstraints` over `project.json` / `package.json#nx` tags), then `ImportLinterSource` and `TachSource` (`ecosystems.py`: import-linter `forbidden` / `layers` with `containers` / `independence` contracts from `.importlinter`, `setup.cfg` or `pyproject.toml`; Tach `depends_on` as `only_depends_on`), `PythonArchTestsSource` (`pyrules.py`: PyTestArch `Rule()` and `LayerRule()` with a `LayeredArchitecture()` and pytest-archon `archrule()` read from the test code with `ast`, module names with or without the repository folder or `src.`; rules built through helper functions or computed names are not read), `PythonBannedImportsSource` (ruff `flake8-tidy-imports.banned-api`, flake8 `banned-modules`, pylint `deprecated-modules` for internal modules; the per-file ignores of the ban's code are exceptions; a ruff ban that `select` does not switch on is documented only), `PythonWorkspaceSource` (uv workspace members and poetry path dependencies may import only the members they declare), `WorkspaceDependencySource` (`workspace.py`: declared dependencies between workspace packages as documented `allowed` edges; then `GoInternalSource` documents Go's `internal/` visibility as a non-enforced `only_accessed_by` rule; `CMakeSource`, `BazelSource` and `CppInternalConvention` (`cfamily.py`: a CMake directory with targets is a unit whose `target_link_libraries` (through `PUBLIC` / `INTERFACE`) declare which units it may include and whose `PRIVATE` include directories are closed to others; Bazel `visibility`, headers listed only in `srcs`, package-level `deps`; `internal/`, `detail/`, `impl/` and `private/` folders as non-enforced convention; targets whose links cannot be read literally declare nothing); `Workspace` turns file globs and import specifiers, i.e. package names, tsconfig aliases and relative paths, into selectors), `DocumentationSource` (`docs.py`: arrows in Mermaid `graph`/`flowchart` and PlantUML blocks become `allowed` rules, fixed English and German sentences such as "X must not depend on Y" / "X darf nicht auf Y zugreifen" become `forbidden` rules and "X may only use Y" / "X darf nur Y nutzen" `allowed` rules; names resolve to an actual module, a layer that exists, a unique class, a path or a Java package, or the statement is dropped; these rules are declared but not `enforced`, so they shape the intended graph and its module mapping only and never flag an edge, change `has_declared_rules` or enter the determinism hash). `metrics.py`: the `IntendedMetric` protocol, run last in `build_intended_graph`, may read the actual graph, writes to the selector graph or, for keys only there, the graph on actual modules; `DEFAULT_METRICS` is empty. `compare.py`: `compare_architectures` judges declared and convention rules separately (first violated rule in order wins, so an allowed API or ignored class can still break another rule; declared outranks convention for `edge_type`/`rule_violated`, #26), writes the verdicts back onto `GraphAnalysis` for every existing consumer, and returns `ArchitectureComparison` (violations with provenance, unconstrained modules). An outgoing whitelist constrains its source scope even when its target selector is empty. Package-based rules require package facts for both ends, including when projected onto actual modules. The selector graph skips inactive rules and displays a forbidden constraint ahead of an allowed one on the same edge. Comparing the intended and the actual module graph is left to the database consumers: `intended_module_edges` shares its module nodes with `dependency_edges`. `storage.py` turns them into DuckDB rows. `analyze_architecture()` runs all three for the helper entry points; `run.py` calls the three steps itself and stores the rules and the intended module graph. A new provider or metric is passed via `sources=` / `metrics=` or added to the default tuple; `graph.py` and the comparison stay unchanged. |

## Invariants

- Stages 1–5 and local fallback embeddings must be 100% deterministic: repeated
  runs on the same commit produce identical `determinism_hash`.
- Never pass whole files or whole repositories to an LLM; `evaluation/judge.py` slices only
  `evidence_refs` line windows.
- `history/diff.py` always cleans up its temporary `git worktree` and never mutates the
  target repository's working tree.
- Any schema change in `core/models.py` that the UI needs must be carried through `export/ui_export.py` into `web/src/types.ts`
  in the same commit.
