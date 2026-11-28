# Threat Model — checkGPT

<!-- index: design | STRIDE threat model and accepted trust boundaries | A security-sensitive tool, CI path, or agent permission is reviewed. -->

**Last Updated:** 2026-11-28
**Version:** 2.0.0
**Methodology:** STRIDE + natural-language analysis

## 1. System overview

checkGPT (`TomSzenessy/HackaTUM-2026`) analyses a git repository's architecture
and renders the result as a static interactive report. It has two product
surfaces:

- **`engine/`** — an offline Python pipeline. It reads a target git repository
  (`--repo`), runs `git log`, `git rev-parse` and `git worktree`, parses Java and
  TypeScript/TSX with tree-sitter, builds a NetworkX graph, stores results in a
  single embedded DuckDB file (`analysis.duckdb`), and writes
  `report.json` and `code_snippets.json`. Two optional network features exist:
  an OpenAI-compatible LLM judge and optional embedding endpoints.
- **`studio/`** — checkGPT Studio, the primary UI (#62). `studio/server.py` is a
  local HTTP server bound to `127.0.0.1` (default port 4177) that clones public
  GitHub repositories (`https://github.com/<owner>/<name>` only), runs the
  analysis in a worker thread, serves the static page plus `studio/data/*.json`,
  and answers `/api/file`, `/api/compare` and `/api/search` for files of an
  analysed repository. Optional OpenAI-compatible embedding and chat calls use
  the operator's `.env`. `engine/tools/embedding_lab.py --serve` is a second
  localhost-only server (`127.0.0.1:8787`) for the embedding explorer.
- **`web/`** — deprecated (#62); a static React + Vite app. It fetches
  `web/public/data/<slug>/report.json` and `code_snippets.json` from the same
  origin and renders source text and snippets. It has no backend, no
  authentication, no database and no secrets.

The governance kit (`AGENTS.md`, `tools/`, `.github/`, CI and issue adapters)
is also in the repository. Its own threat model is the same STRIDE analysis
kept in the version history of this file (1.x); its controls still apply.

### Components

| Component | Purpose | Security criticality | Entry points |
|---|---|---:|---|
| `engine/run.py` | Orchestrates the pipeline and CLI (`--repo`, `--out`, `--baseline`, `--baseline-date`, `--no-llm`, `--no-embeddings`) | High | Local CLI |
| `engine/analysis/git_forensics.py` | `git rev-parse` and `git log --numstat` for churn and co-change | High | Subprocess, untrusted repo history |
| `engine/history/diff.py` | Snapshot diff: `git rev-list --before`, `git worktree add --detach` on a baseline ref, then `worktree remove` | High | Subprocess, untrusted repo config and hooks |
| `engine/analysis/parser.py` | tree-sitter AST parsing of Java and TypeScript/TSX source | High | Native parser on untrusted bytes |
| `engine/core/db.py` | Embedded DuckDB storage and cosine search (parameterised SQL) | Medium | Local file, `--db` |
| `engine/evaluation/judge.py` | Optional LLM judge over the top findings (OpenAI-compatible client) | High | Network, `OPENAI_API_KEY` |
| `engine/core/envfile.py` | Reads the gitignored `.env` as plain data (never sourced) | High | Local file |
| `engine/evaluation/embedding_backends.py`, `engine/tools/embeddings_cli.py` | Embeddings: local SentenceTransformers, Ollama `/api/embed`, OpenAI-compatible `/v1/embeddings`, or local TF-IDF | Medium/High | Network when configured |
| `engine/export/exporter.py`, `engine/export/ui_export.py` | Writes `report.json` and `code_snippets.json` into `web/public/data/` | High | Local files, source text |
| `studio/server.py` | Local HTTP server: runs, status, file/compare/search APIs, static page and reports | High | `127.0.0.1` socket, browser requests |
| `studio/pipeline.py` | Clones a GitHub link (`git clone --depth`), analyses it, writes `studio/data/` | High | Subprocess, untrusted repo content |
| `studio/api.py` | Optional OpenAI-compatible embeddings and chat, cached in `studio/cache/` | High | Network, `OPENAI_API_KEY` |
| `engine/tools/embedding_lab.py --serve` | Localhost explorer with live semantic search | Medium | `127.0.0.1:8787` socket |
| `web/src/lib/data.ts` | Same-origin `fetch` of the static JSON bundle | Low | Browser |
| `web/src/components/CodeViewer.tsx` | Renders snippet text from the bundle | Medium | Browser DOM |
| `web/public/data/` | Committed analysis output, including source excerpts | Medium | Repository and static hosting |

### Data flows

1. The operator runs `python -m engine.run --repo <path>`. The engine reads
   the repository's tracked files and git history. The target repository is
   untrusted input.
2. Parsing produces a symbol and import graph. Deterministic metrics and
   findings are computed. Results go to the DuckDB file (`--db`) and to the JSON
   bundle under `web/public/data/<slug>/`.
3. With an LLM key available, the judge sends a bounded set of line windows
   for the top findings to `OPENAI_BASE_URL` (or the OpenAI default). Without a
   key, or with `--no-llm`, the deterministic fallback is used.
4. With embeddings enabled, class documents and commit texts go to the
   configured backend. `local-st` loads a model from the Hugging Face hub;
   `ollama` and `openai` send texts to `EMBEDDING_BASE_URL`.
5. The baseline snapshot creates a temporary detached `git worktree` of the
   baseline ref, analyses it, then removes it.
6. `web/` loads the static JSON from its own origin and renders it. Nothing is
   sent back to any server.

## 2. Trust boundaries and security zones

### Zone A — untrusted repository content

The analysed repository (its files, git history, commit messages, `.git/config`,
hooks and `.gitattributes`), its source code and comments, and all LLM output
are untrusted data. Source text can contain prompt-injection strings aimed at
the judge, and paths or symlinks can point outside the repository.

### Zone B — operator workspace

The operator's machine holds `.env` (gitignored) with `OPENAI_API_KEY`,
optional `OPENAI_BASE_URL` and `EMBEDDING_API_KEY`, the DuckDB file, and the
generated bundle. The engine runs with the operator's file permissions.

### Zone C — external providers

When configured, the judge and remote embeddings endpoints receive code
windows, class documents or commit text. The endpoint is whatever the operator
configured; the engine does not check its host.

### Zone D — browser

The viewer runs in the reader's browser with no secrets, no cookies it sets
itself, and no remote calls. It displays data from the bundle.

## 3. Threats and mitigations

### Engine: untrusted repository and git

- **T1 — Hostile repository config runs code.** `git worktree add` (in
  `engine/history/diff.py`, the baseline path) may run hooks such as `post-checkout`
  from the analysed repository. A `core.fsmonitor` or `core.hooksPath` setting
  in that repository can also run commands during later git calls.
  *Mitigation:* git runs as an argument list with `shell=False`. Inspect an
  untrusted repository's `.git/config` and `.git/hooks` before analysing it, or
  run the engine in a throwaway container. *Residual:* the engine does not yet
  override `core.hooksPath` or `core.fsmonitor` for its own git calls; this is a
  follow-up.
- **T2 — Option injection through a baseline ref.** `--baseline` and the
  `git worktree add ... <ref>` and `git rev-parse <ref>` calls pass the ref as
  a bare argument. A ref starting with `-` could be read as a git option.
  *Mitigation:* the value comes from the operator's command line, not from the
  repository, and there is no shell. *Residual:* validate the ref with
  `git rev-parse --verify --end-of-options` (or a SHA regex) before use; this is
  a follow-up.
- **T3 — Resource exhaustion from a large history or files.** Very large
  histories or source files can use a lot of memory or time. *Mitigations:*
  `--max-commits` (default 2000), a 60-second timeout on `git log` and a
  10-second timeout on `rev-parse` (`engine/analysis/git_forensics.py`), a 60-second
  timeout on worktree creation (`engine/history/diff.py`). *Residual:* no per-file size
  cap was found in the parser, which reads whole files (`engine/analysis/parser.py`).

### Engine: parsing untrusted source

- **T4 — Native parser memory-safety or crash on crafted input.** tree-sitter
  and its language grammars are native code that parses untrusted bytes.
  *Mitigations:* the grammars come from the `tree-sitter-language-pack`
  dependency (lower-bound pinned, see T11); parsing runs in the engine's own
  process with no shell involved. *Residual:* a native parser bug is a code-execution
  risk for whoever runs the engine on that repository. Run untrusted
  repositories in an isolated environment.
- **T5 — Symlink or path escape when exporting snippets.** The exporter reads
  each file named in the report relative to the repository root
  (`engine/export/exporter.py`, `collect_code_snippets`). A tracked symlink could point
  outside the repository and copy its contents into the public bundle.
  *Mitigation:* the set of paths is limited to files referenced by findings,
  and `is_file()` is the only check. *Residual:* there is no containment check
  and `read_text` follows symlinks; resolve the path and reject anything outside
  the repository root; this is a follow-up.

### Engine: LLM judge and secrets

- **T6 — Secret leakage through `.env` or logs.** A leaked key would let someone
  spend the operator's quota or read data sent to the provider. *Mitigations:*
  `.env` is gitignored (`.gitignore`) and `.env.example` ships placeholders
  only; `engine/core/envfile.py` parses `KEY=VALUE` lines as data and never sources
  or interpolates them; process environment wins over the file; `<...>`
  placeholders are treated as unset (so an unfilled copy never sends a
  placeholder key); the judge's warnings record exception type names, not
  request bodies or keys (`engine/evaluation/judge.py`). *Residual:* a key pasted into a
  committed file, a shell history or a bug report is outside the engine's
  control; rotate such a key.
- **T7 — Code egress to a configured LLM endpoint.** The judge sends bounded
  line windows of the analysed code to `OPENAI_BASE_URL`. A misconfigured or
  untrusted base URL receives that code. *Mitigations:* the judge is optional
  and off without a key; `--no-llm` forces the deterministic fallback; the
  engine sends only the line windows for top findings (`engine/evaluation/judge.py`,
  `_build_prompt_payload`). *Residual:* the operator must only point the base
  URL at a provider they trust with that code.
- **T8 — Prompt injection through analysed source.** Comments or strings in the
  analysed repository can try to steer the judge. *Mitigations:* temperature 0;
  the reply is parsed tolerantly into known fields (`parse_judgments`); any
  parse or provider failure falls back to the deterministic result
  (`engine/evaluation/judge.py`); LLM text is display data, not commands, and the engine
  takes no action from it. *Residual:* a judge may produce misleading prose;
  findings must be checked against the deterministic evidence.
- **T9 — Embedding endpoints receive repository text.** With `ollama` or
  `openai` backends, class documents and commit messages go to
  `EMBEDDING_BASE_URL`. `local-st` downloads the model from the Hugging Face
  hub on first use. *Mitigations:* `--no-embeddings` disables the feature;
  with no backend configured the engine uses the offline `local-tfidf`
  vectorizer, which makes no network call; remote backends are used only when
  configured. *Residual:* the operator
  chooses the endpoint; the model download is a supply-chain dependency on the
  hub.

### Engine: storage

- **T10 — DuckDB file tampering or SQL injection.** `analysis.duckdb` can be
  replaced, and an untrusted file could hold crafted rows. *Mitigations:*
  `engine/core/db.py` passes every value from input as a `?` parameter; table and
  column names in f-strings are internal constants. The file is a local
  artifact, not loaded from the network. *Residual:*
  a hostile `--db` file is treated as trusted local data.

### Engine: supply chain

- **T11 — Dependency compromise.** `engine/requirements.txt` uses lower-bound
  pins (`>=`), so a new malicious release could be installed. *Mitigation:*
  install into a virtual environment and review upgrades; the lock file for
  the web app is `web/package-lock.json`. *Residual:* add exact pins or a lock
  file for the Python engine before a public release.

### Web: static rendering of untrusted text

- **T12 — Cross-site scripting from repository text.** Source files, identifiers
  and comments from the analysed repository appear in the UI. *Mitigations:*
  React escapes text by default; `web/src` does not use `dangerouslySetInnerHTML`
  or `innerHTML`; snippets are rendered as text in `CodeViewer.tsx`. Keep it
  that way: a change that adds raw HTML rendering needs a new review.
- **T13 — Tampered data bundle.** Someone could change the committed JSON to
  show false findings or a link to a malicious page. *Mitigations:* the bundle
  is committed and reviewed like code; the viewer makes no requests besides
  its own static files; no secrets are in the bundle. *Residual:* the report is
  only as trustworthy as the run that produced it; review the bundle's
  `commit_sha` and generation inputs before publishing it.
- **T14 — Disclosure of analysed source in the public bundle.** `web/public/data/`
  contains source excerpts of the analysed repositories and their history.
  *Mitigations:* analyse only public repositories or ones the operator is
  allowed to publish; `.env` is not in the bundle. *Residual:* the operator
  must confirm licence and privacy before committing a bundle for a
  third-party repository.
- **T15 — Data handling in the browser.** The viewer has no backend, login or
  storage of personal data. Nothing is sent to a third party. No threat beyond
  the standard static-hosting risks (TLS, headers and cache) was identified;
  those belong to the hosting platform.

### Studio: local HTTP server

- **T16 — Cross-site requests to the local server.** A web page the operator
  visits could try to start runs or read files through `127.0.0.1:4177`.
  *Mitigations:* the server binds to `127.0.0.1` only; every request must carry
  a `Host` of `127.0.0.1`/`localhost` on its port and, when present, a matching
  `Origin` (blocks DNS rebinding and cross-origin reads); the file APIs
  (`GET /api/file`, `/api/compare`, `/api/search`) also require the custom
  `X-CheckGPT: 1` header, and `POST /api/runs` and `/cancel` require it plus
  `Content-Type: application/json`. A cross-origin page cannot send either
  without a CORS preflight, and the server answers `OPTIONS` with 501 and no CORS headers.
- **T17 — Reading files outside an analysis.** `/api/file` and `/api/compare`
  return source text. *Mitigations:* only paths that are files of a stored
  analysis are served (`test_server_reads_only_files_of_the_analysis`); data
  files must match `^/data/[a-z0-9-]+\.json$`.
- **T18 — Arbitrary clone targets and resource exhaustion.** *Mitigations:* run
  URLs must name a GitHub repository (`https://github.com/<owner>/<name>` or the bare
  `github.com/<owner>/<name>`; no other hosts, no option-like arguments) and the
  clone always uses `https://github.com/<owner>/<name>.git`; one run at a time; request bodies are capped at 20 kB;
  run options are clamped to working ranges and dates validated (#69); finished
  jobs are capped. *Residual:* a very large public repository still costs disk
  and CPU on the operator's machine.
- **T19 — Repository text in the Studio page.** Studio inserts repository text
  only as text nodes (`studio/ui/js/core.js` `h()`/`CG.add`), never as HTML.
- **T20 — The embedding lab's `--serve` mode.** `engine/tools/embedding_lab.py`
  binds to `127.0.0.1:8787` but checks neither `Host` nor `Origin`, so a DNS
  rebinding page could read search hits (file paths) and spend embedding quota.
  *Residual:* tracked in #81; run `--serve` only while needed.

## 4. STRIDE summary

| Category | Main threats | Controls | Open follow-ups |
|---|---|---|---|
| Spoofing | Fake provider endpoint receives code (T7, T9) | Operator-chosen endpoint, opt-in network features | Document the endpoint trust rule |
| Tampering | Hostile repo config or hooks (T1); tampered bundle (T13); hostile DuckDB file (T10) | Argument-list subprocess, no shell, parameterised values, reviewed bundle | Override hooks and fsmonitor for engine git calls (T1) |
| Repudiation | Unclear provenance of a bundle | Bundle carries the analysed snapshot's commit SHA; committed and reviewed | Record engine version and input hash in the bundle |
| Information disclosure | Secrets (T6); code to an LLM or embedding endpoint (T7, T9); source in the public bundle (T14) | `.env` gitignored and read as data, placeholders ignored, redacted warnings, opt-in network | Document which repositories may be published |
| Denial of service | Huge history or files (T3); crafted input to the parser (T4) | Commit cap, subprocess timeouts | Per-file size cap in the parser (T3) |
| Elevation of privilege | Native parser bug (T4); option injection (T2) | Pinned grammars, argument lists, operator-supplied refs | Validate refs before git calls (T2) |

## 5. Assumptions and accepted risks

1. The operator analyses a repository only after inspecting its git config and
   hooks, or runs the engine in an isolated environment (T1, T4).
2. The operator trusts the configured LLM and embedding endpoints with the code
   they receive (T7, T9).
3. The `web/` viewer is static: the hosting platform provides TLS, headers and
   cache policy, and checkGPT provides no authentication (the bundle is public
   by design).
4. The deterministic analysis is the source of truth; LLM output is advisory
   and is labelled as such in the UI (T8).
5. Secret detection is limited to the `.env` handling above; no dedicated secret
   scanner runs in the engine.

## 6. Changelog

### 2.1.0 — 2026-11-28

- Added checkGPT Studio's local HTTP server and the embedding lab's `--serve`
  mode (components and threats T16–T20); `web/` marked deprecated (#62, #75).

### 2.0.0 — 2026-11-28

- Rewrote the model for checkGPT: `engine/` (git subprocesses, tree-sitter
  parsing, DuckDB, optional LLM judge with `.env` key handling, optional
  embedding endpoints) and `web/` (static React rendering of untrusted source
  text, no backend or secrets).
- Recorded open follow-ups for hook and fsmonitor overrides, baseline-ref
  validation, a per-file size cap and the symlink check in the exporter.
- Kept the governance-kit controls by reference to the 1.3.0 model.

### 1.3.0 — 2026-10-07

- Added the issue-contract workflow, `kit-update`/`adopt` code replacement with
  `KIT_REF` pinning, network-calling checks and project plugins.
