# Analysis Engine (`engine/`)

<!-- index: design | Deterministic Python analysis engine, DuckDB schema, scoring, embeddings, diff, and LLM judge | Changing AST parsing, graph rules, DuckDB tables, scoring, embeddings, or snapshot diff. -->
<!-- covers: engine/*.py engine/pyproject.toml engine/requirements.txt engine/tests/*.py -->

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
| `--snapshot LABEL` | `HEAD` | Snapshot label used as the key of every DuckDB row and the report. |
| `--max-commits N` | `2000` | Maximum Git commits scanned by forensics and by the snapshot diff. |
| `--top-k N` | `10` | Findings kept in the ranked list; must be `>= 1`. |
| `--no-llm` | off | Skip the LLM Judge; the deterministic fallback text is used and no request is made. |
| `--model NAME` | `OPENAI_MODEL` from the environment or `.env`, else `gpt-4o-mini` | OpenAI-compatible model for the Judge (ignored with `--no-llm`). |
| `--no-embeddings` | off | Skip Phase 3 selective embeddings and commit-message clustering. |
| `--embedding-backend {local-st,ollama,openai,local-tfidf}` | `EMBEDDING_BACKEND` from the environment, else auto-detected | Embedding backend. Without a backend, a HuggingFace-style model id (containing `/`) selects `local-st` and a URL selects Ollama or OpenAI-compatible; with neither set, the deterministic TF-IDF fallback runs. |
| `--embedding-model NAME` | `EMBEDDING_MODEL`, else `google/embeddinggemma-2` for `local-st` | Embedding model name. |
| `--embedding-url URL` | `EMBEDDING_BASE_URL` | Embedding server URL (Ollama `11434` or an OpenAI-compatible `/v1` base). |
| `--embedding-dim N` | full dimension | Matryoshka truncation (the documented values are 128, 256, 512, 768). |
| `--baseline SHA-OR-TAG` | none | Historical ref for the snapshot diff; takes precedence over `--baseline-date`. |
| `--baseline-date YYYY-MM-DD` | none | Historical date; the diff uses the last commit before it. |
| `--ai-since YYYY-MM-DD` | `2025-03-01` | Count git-declared AI-assisted commits since this date; `''` skips the count. |

Settings read from the environment: `OPENAI_API_KEY`, `OPENAI_BASE_URL`,
`OPENAI_MODEL`, and the embedding variables (`EMBEDDING_BACKEND`,
`EMBEDDING_MODEL`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY`,
`USE_REMOTE_EMBEDDINGS`) all come from the process environment or the gitignored
`.env` via `engine/envfile.py` (`get_setting`; process environment wins, `<...>`
placeholders are unset).
The Judge caches answers under `.cache/checkgpt/judge` (or `CHECKGPT_CACHE_DIR`).

```bash
# Deterministic offline analysis, no LLM, no embedding server:
.venv/bin/python -m engine.run --repo /path/to/Artemis --out web/public/data/artemis --no-llm

# Judge on, with the pre-March-2025 snapshot diff:
OPENAI_API_KEY=... .venv/bin/python -m engine.run --repo /path/to/Artemis \
  --out web/public/data/artemis --baseline-date 2025-02-28
```

### `python -m engine.ui_export` (web bundle projection; `engine/ui_export.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--report PATH` | required | Native `report.json` written by `engine.run`. |
| `--snippets PATH` | required | Native `code_snippets.json` written by `engine.run`. |
| `--repo-root PATH` | none | Analysed Git checkout. Exports source at the report commit and detects test files. |
| `--slug SLUG` | required | Bundle directory name and switcher key. |
| `--name OWNER/REPO` | required | Display name. |
| `--description TEXT` | `""` | Short description shown in the switcher. |
| `--out PATH` | required | Web data root, e.g. `web/public/data`; writes `<out>/<slug>/` and updates `repositories.json`. |

Run analysis on a clean checkout so findings and symbols describe the recorded
commit. With `--repo-root`, the web exporter reads the original Git blobs for
every displayed file and referenced finding from that commit, indexes all
recognised classes and methods in the displayed files, and rejects
missing blobs or evidence text that disagrees with Git. Without a checkout,
the export retains only the finding source in the native snippet input and adds no HTTP edges.
With a checkout it also reads every analysed source file (plus `resources/`) from the commit to detect HTTP calls (`http_links.py`).

### `python -m engine.bundle_enrich` (zones and HTTP edges for a shipped bundle; `engine/bundle_enrich.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--bundle PATH` | required | A shipped bundle directory, e.g. `web/public/data/calcom`; its `report.json` is rewritten in place. |
| `--source PATH` | required | The bundle's source at `meta.current_commit_sha`: a GitHub source archive (`.tar.gz`, top directory `<repo>-<sha>`, checked against the commit) or a checkout. |

The shipped bundles carry live-LLM diagnoses and no native reports exist for them, so this
step does not re-run the analysis. It rediscovers the files with the engine's own walker
(`filters.discover_source_files`, so module ids match the bundle), then changes exactly three
things: module `layer` values (zones), added `http_call` edges, and `meta.http_links`. Finding,
module, file and edge ids, scores, findings and inspections stay byte-identical; a rerun is a
no-op. It refuses a source whose modules or files do not cover the bundle. `ui_export.py`
calls the same `zones.py` and `http_links.py` functions, so a full run produces the same fields.

**Source provenance.** The archives are the GitHub `tar.gz` of the pinned commit
(`https://github.com/<owner>/<repo>/archive/<sha>.tar.gz`; the commits are listed in
`THIRD_PARTY_NOTICES.md`). Only `.java`, `.ts`, `.tsx` and `package.json` entries are unpacked
into a temporary directory.

### `python -m engine.pr_check` (PR mode; `engine/pr_check.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to compare. |
| `--base REF` | required | Base ref (builds a temporary detached worktree, no history, no LLM). |
| `--head REF` | `HEAD` | Head ref. |
| `--json` | off | Print the full report as JSON instead of the summary. |

Exit status is `1` when the change adds a module cycle or a layering/module-API violation, else `0`.

### `python -m engine.validate_history` (predictive validation, #9; `engine/validate_history.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to validate. |
| `--before YYYY-MM-DD` | `2025-03-01` | Snapshot cut-off: findings are produced on the last commit before this date. |
| `--json PATH` | none | Also write the full result as JSON to this file. |

### `python -m engine.stability` (ranking stability, #17; `engine/stability.py`)

| Flag | Default | Meaning |
|---|---|---|
| `--repo PATH` | required | Repository to probe. |
| `--max-commits N [N ...]` | `800 1000 1200` | `--max-commits` values to compare; prints pairwise Jaccard similarity of the top-K sets. |
| `--top-k N` | `10` | Size of each compared set. |

The probe runs the deterministic pipeline only (no LLM, no embeddings).

### `python -m engine.embeddings_cli` (DuckDB vectors; `engine/embeddings_cli.py`)

| Subcommand | Flags | Meaning |
|---|---|---|
| `stats` | `--db PATH` (required), `--snapshot LABEL` | Vector row counts and dimensions. A missing database exits `2` and is not created. |
| `search` | `--db PATH` (required), `--query TEXT` (required), `--entity-type {class,method,commit_cluster}` (default `class`), `--snapshot LABEL` (default `HEAD`), `--top-k N` (default `5`), `--backend` (default `local-st`), `--model NAME` (default `google/embeddinggemma-2`), `--url URL`, `--truncate-dim N` (default `256`) | Embeds the query and ranks stored vectors by DuckDB `list_cosine_similarity`. |
| `test-live` | `--backend` (default `local-st`), `--model` (default `google/embeddinggemma-2`), `--url URL`, `--truncate-dim N` (default `256`), `--db PATH` (optional persistent database) | Strict live check (no silent fallback): embeds three sample texts, prints their cosine similarities, then runs the pipeline on a synthetic Java repository in a temporary directory and writes the vectors to DuckDB (`--db` keeps the database). |

### `python -m engine.serve` (live compare for the Evolution page, #44; `engine/serve.py`)

```bash
.venv/bin/python -m engine.serve --repo artemis=/path/to/Artemis --repo calcom=... --repo keycloak=... [--port 8765] [--data web/public/data]
```

Standard library only (`http.server`). Binds `127.0.0.1` and refuses every other host. CORS allows only
`http://localhost:*` and `http://127.0.0.1:*`; a request with another `Origin` or a non-local `Host` header gets `403`
(no foreign page or rebinding name can start an analysis). The web dev server proxies `/api` here.

| Endpoint | Answer |
|---|---|
| `GET /api/health` | `{"ok": true, "repos": [slug, ...]}` |
| `GET /api/<slug>/commits` | `{"current": {sha, date, subject}, "commits": [{sha, date, subject, label}]}`. `current` is the bundle's `meta.current_commit_sha`; `commits` are the last first-parent commit of each of the 8 calendar quarters (UTC) before it (label `2026 Q3`) plus the bundle's baseline (label `baseline`), newest first. No author data. |
| `POST /api/<slug>/compare` `{"base": "<40-hex sha>"}` | `202` `{job, status, stage, elapsed_sec}`; `status: "done"` with `result` at once when cached. Only a sha from that repo's commit list is accepted (`400` otherwise, and the string never reaches `git` unless it matched the list). The same comparison already in flight returns the same job. |
| `GET /api/jobs/<id>` | `{job, status: queued\|running\|done\|error, stage, elapsed_sec, result?, error?}` |

`result` = `{base: {sha, date, health_scores}, current: {sha, date, health_scores}, snapshot_diff, counts, current_check}`.
`health_scores` carries the web `HealthScores` fields (`current` also the deltas against the base). `snapshot_diff` is the web
`SnapshotDiff` shape, projected by `ui_export.ui_snapshot_diff` (the same function the static bundle uses; its cycle and
violation lists stay empty, the exact numbers are in `counts`). `current_check` states whether the recomputed current health
equals the bundle's `health_scores.overall_score`.

Clones: each `--repo` is a checkout of the public upstream at the bundle's pinned SHA (URLs and SHAs in
`THIRD_PARTY_NOTICES.md`). Blob-less partial clones keep the disk small; `compute_snapshot_diff` fetches the blobs of the
compared commit on demand:

```bash
git clone --filter=blob:none --no-checkout https://github.com/ls1intum/Artemis.git clones/artemis
git -C clones/artemis checkout --detach d8fc4519563de28366e80edd77d2020a2c7a5157
```

In a blob-less clone `git log --numstat` would fetch each blob lazily, one round trip per commit (about 10 minutes, and
`git_forensics` times out at 300 s and silently zeroes churn), so the job first fetches the blobs of the last 2000 commits in one
batched request (`prefetch_history_blobs`; a no-op in a full clone). Measured on the Artemis clone: first compare about 2 min
(current analysed, then base), a further base about 40 s, a cached repeat instantly.

`/commits` and `/compare` answer `409` when the clone's `HEAD` is not `meta.current_commit_sha`. The first compare per repo
runs the deterministic pipeline (no LLM, no embeddings) on the clone to get the native report `compute_snapshot_diff` needs
and caches it by sha under `.cache/checkgpt/native/<slug>/`; each result is cached under
`.cache/checkgpt/compare/<slug>/<base-sha>.json` (both below `CHECKGPT_CACHE_DIR` when set; a cached result whose current sha
no longer matches the bundle is ignored). A recomputed current health that differs from the bundle's makes the job fail
(and is not cached) instead of comparing against a skewed baseline. One analysis runs at a time per clone; later jobs wait as `queued`.

## Module map

| Module | Responsibility |
|---|---|
| `models.py` | Strict Pydantic v2 contract for `report.json` & `code_snippets.json` (the full native analysis; the web app reads the `ui_export.py` projection). |
| `ai_evidence.py` | Git-declared AI assistance since a date (default 2025-03-01, `--ai-since`) (#8): commits whose `Co-authored-by:` trailers name an AI tool (Claude, Copilot, Cursor, Codex, Devin, Gemini, …) or whose author is an AI agent account; per tool, per month, per file, and average change size. Dependency/CI bots do not count. |
| `validate_history.py` | Predictive validation (#9): runs the detector on a snapshot before `--before` (default 2025-03-01) and checks each ranked finding against HEAD (cut edges / import edges gone, file gone, or cyclomatic complexity down ≥ 20%), with the resolving commit (`git log -S` for imports, largest deletion for files); compares the top 10 with ranks 11–50 as a control. |
| `rule_rediscovery.py` | Rule rediscovery (#11): infers each module's de facto public surface from where other modules' imports land (subpackages with ≥ 5% of incoming imports), compares it with declared module-API rules (agreement, share of imports inside the declared surface), and lists undeclared modules whose internals (service, repository, web, …) are imported from outside as candidate rules (`python -m engine.rule_rediscovery --repo <path>`). |
| `stability.py` | Ranking-stability probe (#17): reruns the deterministic pipeline with several `--max-commits` values and reports the Jaccard similarity of the top-K finding sets (`python -m engine.stability --repo <path>`). |
| `ui_export.py` | Projects a native report into the web bundle (`web/src/types.ts`; `ui_snapshot_diff` is the shared diff projection): caps the module plate at 28 (folding the rest per layer), labels each kept module with its zone (`zones.py`), adds the `http_call` edges and `meta.http_links` of `http_links.py` when `--repo-root` is given, keeps key files per module plus every cited file, normalises impact and hotspot scores to 0–100, precomputes each shipped file's blast radius (transitive dependents and their modules) on the full file graph, exports DuckDB-backed `file_inspections` for shipped files (#32), and writes `repositories.json` (rows validated by `RepoManifestEntry`). |
| `zones.py` | Architecture zones (#41), the four areas of the Atlas, stored in the UI `layer` field: `frontend`=Frontend, `controller`=API, `service`=Business logic, `repository`=Data. Java files keep the engine layer mapping (`LAYER_MAP`). TypeScript, which `infer_layer` treats as client code wholesale, is classified from its path, first match wins: `webapp`/`frontend` segment → Frontend; `api`, `trpc`, `routers`, `controllers`, `routes`, `handlers` segment or `*.controller/router/handler.ts` → API; `prisma`, `db`, `database`, `repository`, `repositories`, `migrations` or `*.repository.ts` → Data; `.tsx` or a `components`, `pages`, `app`, `ui` segment → Frontend; `lib`, `services`, `server`, `domain`, `features` segment → Business logic; otherwise Frontend. A module's zone is the zone with the most non-blank lines over **all** its analysed files (not only the shipped ones). Folded "+N smaller" nodes keep the pre-zone layer (`ui_layer`: the module's dominant engine layer), so `other:<layer>` ids stay stable. |
| `http_links.py` | Static HTTP call edges (#41); imports never connect a TS frontend to a Java, Nest or tRPC backend. Routes: Spring (`@RequestMapping` + `@Get/Post/…Mapping`), JAX-RS (`@Path` on classes and methods, composed through sub-resource locator methods up to depth 6; interfaces are client mirrors and skipped), NestJS (`@Controller` + `@Get/…`), Next.js (`app/api/**/route.ts` exports, `pages/api/**`, `[x]` → `*`, `[...x]` → `**`), tRPC (procedure paths composed from `router({…})` objects resolved through imports from the router nothing includes). Calls: literals and templates in `fetch`, `http`/`httpClient`/`axios` verbs (same-file `url`/`resourceUrl`-style constants and class fields resolve to the nearest earlier assignment; an unresolved base constant such as `SERVER_API_URL` is dropped, an unresolved `this.field` rejects the call; comments, external hosts and static assets are ignored), keycloak-admin-client `method`/`path` descriptors with the class base path, and `trpc.a.b.useQuery`/`utils.a.b.invalidate` chains. Paths are normalised to segments (`{id}`, `:id`, `${…}` → `*`; leading `api` and `vN` dropped). A call links only when exactly one route **file** is the best match; a call parameter standing in for a literal route segment, all-wildcard routes, a wrong verb and several equally good route files are all dropped, not guessed (a Next catch-all ranks below any specific route). `resources/` is re-admitted for detection (`HTTP_SOURCE_DIRS`) because the analysis skips it yet keycloak's REST resources and admin client live there. Output: file → file call counts, shaped by `ui_edges` into `graph.edges` entries `http:<src>-><dst>` with `edge_type: "http_call"` at module level (self edges dropped) and file level (both files shipped), plus `meta.http_links = {calls, matched, routes}`. Every http edge also carries `source_zone` (zone of the calling file) and `target_zone` (zone of the matched route **file**, so a Spring `*Resource.java` under `web/` is API even when its module is Business-logic dominated). A module pair whose calls reach several zone pairs is split into one edge per pair, id `http:<src>-><dst>@<srcZone>-><dstZone>`; a single pair keeps the plain id. HTTP edges are display-only: the analysis graph, cycles, layering, scoring and findings never see them. |
| `bundle_enrich.py` | CLI and `enrich()` described above: applies zones and HTTP edges to a shipped bundle from its pinned source archive without a native run. |
| `config.py` | Aggressive exclusion lists, concrete layering rules, scoring weights, and LLM € pricing constants. |
| `filters.py` | Deterministic sorted walker excluding generated code, `node_modules`, `i18n`, `liquibase`, tests; infers intended module & layer; discovers Java ArchUnit test files whose name contains `Architecture`, `ArchUnit`, or `ArchTest`, plus Markdown documentation files (`discover_doc_files`) for File Inspector doc matching (#32). When a repository declares several build units, they become the intended modules (#5, #15): every `src/main/java` root is a Maven/Gradle module and every non-root `package.json` directory a TypeScript workspace package; single-unit repos keep package/folder modules. `discover_source_files(include_dirs=…)` re-admits excluded directory names for HTTP detection only (#41). |
| `parser.py` | `tree-sitter-language-pack` AST parser for Java & TypeScript/TSX extracting packages, imports with line numbers, classes, methods, exact line ranges, LOC, deterministic LCOM (accessors and constructors excluded, so entities are not god classes), Java record components as fields, static members excluded from instance state, enclosing classes registered before nested ones, TS constructor parameter properties, `#private` fields and arrow-function members/functions, ArchUnit `noClasses()` rules, and declared module-API boundaries (`extract_module_api_rules`: an abstract ArchUnit base using `getModule<Api|Domain|Dto>Subpackage()` plus per-module subclasses naming `getModulePackage()` and `getIgnoredClasses()`). |
| `pr_check.py` | PR mode (#12): builds the dependency graph for a base and a head ref in temporary detached worktrees (no history, no LLM) and reports new/removed cross-module dependencies, module cycles and boundary violations with head-side `file:line` evidence; exits 1 when a change adds a cycle or a violation (`python -m engine.pr_check --repo <path> --base main --head HEAD`). |
| `roles.py` | Precision gate (#3): classifies each file as logic, entity, dto, constants, generated, test, config or entrypoint from path, name and a bounded header read, and declares which finding categories may be raised on which roles. |
| `graph.py` | `networkx.DiGraph` at file & module levels; resolves Java FQNs, wildcards and same-package type references (no import needed), TS relative/aliased imports, tsconfig `paths` (nearest tsconfig wins) and workspace package names (`@scope/pkg[/sub]`); records per-language import-resolution coverage; computes Fan-In/Out, Tarjan SCC cycles, ArchUnit and declared module-API violations (#5, #15), and gates generic `LAYER_RULES` behind `has_layered_convention` so repos lacking layered folders (e.g. Keycloak) do not emit false layering violations (#36). |
| `git_forensics.py` | Single-pass `git log --numstat -M --relative` parser for per-file churn and hidden co-change coupling (zero direct import edge). Renamed files keep their pre-rename history, non-ASCII paths are read verbatim (`core.quotePath=false`), a `--repo` subdirectory works, and a timeout or git failure is reported on stderr instead of silently zeroing history (#26). |
| `benchmark.py` | Seeded-defect recall benchmark (#10): in a throwaway worktree injects deterministic defects (a cycle-closing import between modules not yet in one cycle group, a domain→service import, a 25-branch method in a widely imported logic file), runs the pipeline and reports each seed's rank plus recall@10 / recall@50 (`python -m engine.benchmark --repo <path>`). |
| `cost.py` | Cost contrast (#13): estimates the analysed source as LLM input (~4 characters per token over the exact file bytes) and prices one whole-repo read at the judge's input price, with the number of 200k-token context windows it would need. |
| `db.py` | Single embedded DuckDB (`analysis.duckdb`) owning the 4 tables (`files_and_methods`, `dependency_edges`, `commit_history`, `vectors`), columnar bulk inserts (one `unnest` statement per table), a transactional vector upsert keyed by `(snapshot, entity_type, entity_id)`, `vector_stats`, and native SQL `list_cosine_similarity` nearest-neighbor search (`query_nearest_neighbors`) that drops NaN similarities from zero-norm vectors. |
| `embeddings.py` | Phase 3 Gatekeeper (`loc > 300 AND fan_in > 5 AND lcom > 0.7`) for misplaced-method detection and commit-message clustering for divergent change. Supports local `sentence-transformers` (`google/embeddinggemma-2` in 270M text-only selective loading with safe `bfloat16`/`float32` precision and Matryoshka truncation), Ollama `/api/embed`, OpenAI-compatible `/v1/embeddings`, and a deterministic local TF-IDF fallback. Misplaced-method search embeds at most 250 candidate classes (the suspicious classes, their import neighbours, then their modules), reads each file once, finds the nearest class in memory, warns on stderr when a backend falls back, routes an explicit `backend` before URL heuristics, and truncates TF-IDF vectors like neural ones; the default dimension is 256 in both `engine.run` and `embeddings_cli` (#23). |
| `embeddings_cli.py` | CLI for inspecting (`stats`), querying (`search` via DuckDB SQL `list_cosine_similarity`), and live-testing (`test-live`) the DuckDB embeddings database; `stats` on a missing database exits non-zero without creating it. |
| `scoring.py` | Computes `Score = Severity × Reach × Churn`, 0–100 `HealthScores`, Top-K selection (`select_top_findings`: at most 3 findings per category, remaining slots by raw score, scores normalised to 0–100 as `100·ln(1+raw)/ln(1+max_raw)`) (#17), and reproducible SHA-256 `determinism_hash` (covering files, edges, findings, churn, co-change pairs, health scores and declared rules; a doubly-violating edge counts once in health) (#26). Hotspots are complexity × churn (#16): per-method McCabe cyclomatic complexity from the AST, gated at a method CC ≥ 10 or file CC ≥ 60, weighted by reach and churn, with the most complex methods as evidence; long-but-flat files are not hotspots. Module cycles are reported as a greedy weighted feedback-arc cut (the thinnest module edges whose removal makes the group acyclic, entry-point imports ignored) (#4); `apply_precision_gate` drops findings on file roles their category does not fit and accessor/constructor "misplaced methods" (#3). |
| `judge.py` | OpenAI-compatible LLM Judge (`temperature=0`, `json_object`, bounded by `JUDGE_TIMEOUT_SECONDS` / `JUDGE_MAX_TOKENS`) receiving ONLY the Top 10 deterministic findings + exact `start_line–end_line` code slices; parses answers tolerantly (non-string or missing fields fall back per field), reports provider failures on stderr, caches answers by model + determinism hash + prompt under `.cache/checkgpt/judge` (or `CHECKGPT_CACHE_DIR`) so a rerun costs €0 and repeats the same text, tracks token € cost, and falls back deterministically when offline. |
| `envfile.py` | Reads the gitignored `.env` as plain data for the judge (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`; `--model` overrides the model); the process environment wins and `<...>` placeholders count as unset. |
| `diff.py` | Runs the deterministic pipeline on a historical commit via a temporary detached `git worktree`, compares whole module SCCs (a reshuffled cycle counts as new and resolved), honours a baseline date with or without a time, ranks hotspot shifts by absolute line impact, classifies drift into `Healthy Evolution`, `AI-Induced Decay`, or `Mixed`, and keeps the baseline's five health scores (`baseline_health`). |
| `serve.py` | Local live-compare server (above): commit whitelist, per-repo job queue, disk cache, loopback-only bind. |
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
