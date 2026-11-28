# checkGPT
<!-- repoctl:description -->
checkGPT — Deterministic codebase architecture visualizer and LLM judge for CHECK24 HackaTUM: tree-sitter AST parsing, NetworkX Tarjan cycles, DuckDB forensics, selective embeddings, and the local checkGPT Studio UI.
<!-- /repoctl:description -->

## Quick start
<!-- repoctl:quickstart -->
```bash
# 1. Install the Python 3.11+ engine (engine/) and run its deterministic tests:
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r engine/requirements.txt
.venv/bin/pytest -v engine/tests/

# 2. Analyze any Java/TypeScript Git repository offline (optional --baseline-date for Pre/Post-March 2025 diff):
.venv/bin/python -m engine.run --repo /path/to/Artemis --out /tmp/out/artemis --baseline-date 2025-02-28 --no-llm
.venv/bin/python -m engine.export.ui_export --report /tmp/out/artemis/report.json --snippets /tmp/out/artemis/code_snippets.json --repo-root /path/to/Artemis --slug artemis --name ls1intum/Artemis --out web/public/data

# 3. Launch checkGPT Studio (studio/, the primary UI): analyse a repository, then serve it.
.venv/bin/python -m studio.pipeline --add /path/to/repo --set ai=false --set meaning=false
.venv/bin/python -m studio.server    # http://127.0.0.1:4177
# The legacy React UI in web/ is DEPRECATED (remove-by 2026-12-31); use Studio instead.

# 4. Run full repository verification (kit checks, engine tests, web TypeScript + Vite build):
make verify
```

The Judge reads its settings from a gitignored `.env` at the repository root:
copy `.env.example` to `.env` and set `OPENAI_API_KEY`, `OPENAI_BASE_URL` (optional),
and `OPENAI_MODEL`. Without a key, or with `--no-llm`, the engine uses its
deterministic fallback. Never commit `.env`.
<!-- /repoctl:quickstart -->
<!-- repoctl:project-readme -->
> Project initialized: **checkGPT** (`web`). Built for the **CHECK24 HackaTUM**
> challenge (*"Visualise and judge a codebase"*).

## About

**checkGPT** visualizes and judges large (300k+ LOC) Java and TypeScript
codebases by comparing **Intended Architecture** (folder hierarchy, layering
rules, and existing `ArchUnit` rules) against **Actual Architecture** (real
AST dependency graphs, Git co-change coupling, and selective semantic
embeddings).

### Core winning principles

1. **Deterministic Core First, LLM on Top:** Stages 1–5 (`tree-sitter-language-pack`
   AST parsing, `networkx` Fan-In/Out & Tarjan SCC cycles, layering/ArchUnit
   rules, `git log` forensics, embedded `duckdb`, and `Score = Severity × Reach × Churn`
   ranking) are 100% deterministic with a reproducible SHA-256 hash. The LLM
   Judge (`temperature=0`, strict JSON) receives ONLY the **Top 10 findings** +
   exact code slices.
2. **Actionability Over Noise:** Ruthlessly ranks every detected issue into the
   Top 5–10 highest-impact findings instead of a 500-warning dump.
3. **End-to-End Traceability:** Clicking any finding highlights its exact
   modules and edges on the layered architecture map and opens its case file
   with the cited `file:start_line-end_line` highlighted.
4. **Local-First UI:** checkGPT Studio (`studio/`) runs the engine locally and
   serves the results; the legacy static `web/` bundle UI is deprecated (#62).
5. **Pre/Post-March 2025 Snapshot Diff:** Re-runs the identical pipeline on a
   historical baseline commit via temporary detached `git worktree` and
   classifies drift into **Healthy Evolution**, **AI-Induced Decay**, or **Mixed**.

### Architecture & docs

- [`VISION.md`](./VISION.md) — product direction, constraints, and success evidence.
- [`docs/STACK-DECISION.md`](./docs/STACK-DECISION.md) — stack rationale (`engine/` + `studio/`; `web/` deprecated).
- [`docs/architecture/engine.md`](./docs/architecture/engine.md) — deterministic Python pipeline, DuckDB 4-table schema, Gatekeeper embeddings, and Snapshot Diff.
- [`studio/README.md`](./studio/README.md) — checkGPT Studio, the primary UI: pages, pipeline, and server.
- [`docs/architecture/web.md`](./docs/architecture/web.md) — deprecated legacy web UI, routes, and the web data contract.
- [`docs/adr/0003-deterministic-core-and-static-artifacts.md`](./docs/adr/0003-deterministic-core-and-static-artifacts.md) — ADR for the deterministic core & static artifact seam.
- [`LICENSE`](./LICENSE) — MIT license.

## Working on this repository

People and agents start with [`AGENTS.md`](./AGENTS.md): `make start`, `make next`, `make done`; the documents
are indexed in [`docs/README.md`](./docs/README.md). The tooling comes from the kit at https://github.com/TomSzenessy/AI_TEMPLATE;
`make kit-update` brings its fixes.

## Everyday commands

Every command is a `make` target that runs the Python tool in `tools/`. The
list below is printed by `make help` and written here by `make sync` from the
same declarations, so the two can never disagree; editing this block by hand
fails `make check`.

Three words are used throughout the tools, so here they are first:

- A **capability** is one file that adds exactly one thing to the repository: a
  `skill` (repeated instructions an agent follows), an `agent` (a delegated role
  with its own access level and model choice), a `doc` (an owned document under
  `docs/`), a `rule` (one instruction agents must obey), a `check` (a test the
  tools run), a `command` (a new `make` target), an `mcp` route (a connection to
  an outside tool the agent may call, over the Model Context Protocol), or a
  `pack` (a named group of these that stays switched off until you turn it on).
- **Ceremony** is how much review and evidence a change needs: `low`, `normal`,
  or `high`. It follows where the change lands, not how many lines it touches.
- The **kit** is the shared tooling this repository ships and every project
  keeps: `tools/`, the `Makefile` targets, the git hooks, and `.agents/`.

<!-- repoctl:commands -->
```bash
EVERY SESSION (this is all most tasks need)
  make start                         Print the session brief: branch, handover, map, next step, what needs attention
  make next                          The single next step toward a complete product
  make where Q="login form"          Find files, symbols, owning docs, indexed doc triggers, rules, capabilities, read-only resources, and past failures
  make ui-review                     Screenshot the UI (phone/desktop, light/dark) for a judged review
  make done                          Before saying "done": heal derived files, gates, all tests

EXTEND THE SYSTEM (one path for every kind of capability)
  make new KIND=skill|agent|doc|rule|check|command|mcp|pack NAME=x DESC="what; when"
                                     Create any capability with valid metadata and wire it in
  make similar Q="release notes"     Does a similar capability (any kind, any pack) already exist? Optional CODE=1 adds consent-gated semantic code results (#115)
  make capabilities                  Every capability by kind and pack, plus tools, agent hosts, and MCP routes

WHEN NEEDED
  make risk                          How much ceremony this change needs (low, normal, high)
  make kit-report TITLE="..." BODY=path TYPE=... PRIORITY=... TOPIC=... | REASON="..."
                                     Draft kit feedback locally for owner review, or record why it is local
  make upstream [ID=<id>] [CHECK=1]  List pinned upstream records, print commit-pinned raw URLs for one, or CHECK=1 compare pins with the remote (network)
  make kit-publish TITLE="..." BODY=.agent/kit-reports/<draft>.md TYPE=... PRIORITY=... TOPIC=...
                                     File a reviewed kit-report draft on the template repository (the owner's step)
  make ci-status                     The CI result of what you pushed: green, red, pending, or why it cannot tell
  make ci-local [GROUP="verify"] [CHECK=1|LIST=1|PLAN=1|BLESS=1] [ALLOW_SKIP=1] [SLOW=1] [DIRTY=1]
                                     Run every locally reproducible workflow job on this exact tree before a push (PASS/FAIL/SKIP; repoctl exits 3 when incomplete)
  make ci-doctor                     Show the tools each local CI job needs, the detected versions, and the declared minimums
  make pull-first [CHECK_ONLY=1]     Before a run others rely on: refuse a dirty or unpushed tree, pull new commits (exit 3: restart)
  make ready                         Merge the default branch, run make done once, push once, then mark the PR ready
  make integrate BRANCHES="feature/a feature/b"
                                     Merge finished branches into one gated branch and open one PR carrying every Fixes #N
  make handover                      Write HANDOVER.md before pausing (git facts pre-filled)
  make map                           One-screen repository map
  make garden                        Full rot report: every check, advisory ones included
  make sync                          Regenerate derived files after editing their sources
  make issue BODY=path TITLE="..." TYPE=... PRIORITY=... AREA=... TOPIC=...
                                     Validate and file a duplicate-aware issue (or Local-WAL drafts)
  make review-packet ISSUE_FILE=path Print a fresh-agent critic brief for an issue
  make incident TITLE="..." SUMMARY="..."
                                     Create a private incident regression record

PROJECT SETUP AND MAINTENANCE
  make init NAME=my-project KIND=web [OWNER=you] [--answers file] [--guided] [--consent] [--reshape]
                                     Turn the template into your project
  make -f <kit>/Makefile adopt NAME=x KIND=web OWNER=you
                                     Bring this kit into an existing repository (--root) without overwriting it
  make kit-update [KIT=<template checkout>] [KIT_REF=<sha>]
                                     Pull template fixes into this project (keeps your changes)
  make check                         Every blocking check of the enabled packs
  make doctor                        Check initialization and the readiness of the declared phase
  make readiness                     Enforce public-launch evidence gates
  make inventory                     Show detected and declared product surfaces
  make resources                     Show the validated read-only resource router
  make skill-digest SKILL_PATH=.agents/skills/name
                                     Hash a reviewed skill directory for provenance
  make validate BODY=path            Validate a canonical issue body
  make labels                        Create or update the canonical GitHub issue labels
  make github-sync                   Apply project.toml description, topics, and template flag to GitHub
  make verify                        Tests, every surface's verification, and doctor (CI runs this)
  make test                          The kit's and every skill's unit tests
  make test-future                   The suite 800 days ahead: catches checks that rot with the calendar

Packs switched off hide: eval, trial (make capabilities shows how to enable them)
```
<!-- /repoctl:commands -->

**Once per session.** `make start` prints where you are: the branch, the last
handover note, a one-screen map of the repository, the single next step, and
anything that needs attention. It also installs the git commit gate.
`make where Q="checkout flow"` answers "where does this live?" with file paths,
code symbols, the document that owns each path, and past failures, so run it
before searching by hand. `make next` names the one step that moves a product
forward. `make done` is the gate before you call work finished: it rewrites the
generated files, runs the checks, and runs the tests.

**Before you edit.** `make risk` prints `low`, `normal`, or `high` -- the
ceremony this branch's change needs, decided from where the change lands.
`make sync` rewrites every file that is built from other files -- this command
list, the Makefile targets, the documentation index -- so run it after editing
whatever feeds them, or the commit gate refuses the change.

**When you add something to the repository.** `make similar Q="release notes"`
searches every kind of capability before you write a duplicate. When nothing
similar exists, `make new KIND=... NAME=... DESC="what it does; when to use it"`
writes that file with its metadata already wired in; `KIND` is one of the eight
kinds listed above (`repoctl new --help` prints them). `make capabilities` lists
everything the project already has.

**When something looks stale.** `make garden` runs every check, the advisory
ones included, and each finding names the fix that clears it. `make handover`
writes `HANDOVER.md` with the git facts filled in before you pause. `make map`
prints the repository map on its own.

**Before you file or hand off work.** `make issue` checks an issue body for
duplicates and files it on GitHub; with no remote configured it records it
locally as a `Local-WAL` (a write-ahead log: the issue is written down before
any code changes, so an interrupted session loses nothing).
`make review-packet ISSUE_FILE=path` prints a brief a fresh agent can judge the
work against.

## Layout

| Path | Role |
|---|---|
| `AGENTS.md` | The rules every agent session follows, plus a table that points to the right document for each kind of task (`CLAUDE.md` and `GEMINI.md` import it rather than repeat it). |
| `project.toml`, `resources.toml` | The facts the tools read instead of prose: which surfaces the project has, byte budgets, which changes count as risky, which groups of files are switched on, and which outside documents may be read. |
| `.agents/` | Everything you add to the project, one file each: skills, agent roles, rules, checks, commands, MCP routes, packs, and the fresh-agent benchmark. |
| `.claude/`, `.mcp.json` | Generated from `.agents/` for each agent tool; never edited by hand. |
| `engine/` | The checkGPT analysis pipeline (Python 3.11+): tree-sitter parsing, graph and scoring rules, Git forensics, DuckDB, embeddings, and the LLM Judge. It writes the bundles Studio and the deprecated web UI read. See [`docs/architecture/engine.md`](./docs/architecture/engine.md). |
| `studio/` | checkGPT Studio, the primary UI: a local Python server and page that analyse a repository and show Overview, Fix first, Files/Code, Map, Similarity, and History. See [`studio/README.md`](./studio/README.md). |
| `web/` | **Deprecated** (replaced by Studio, #62; removal by 2026-12-31): the legacy React 19 + Vite single-page app that reads `web/public/data/`. See [`docs/architecture/web.md`](./docs/architecture/web.md) and [`docs/design.md`](./docs/design.md). |
| `docs/` | One owner document per concern; [`docs/README.md`](./docs/README.md) is the generated index. |
| `tools/` | `repoctl` (standard-library Python 3.11+) and the small focused modules it is split into. |
| `.githooks/`, `.github/` | The commit gate, CI, the weekly gardener, and issue forms. |

Live work belongs in GitHub Issues -- one issue per problem, carrying the
evidence that it was fixed -- not in a Markdown backlog on the side. See
[`docs/ISSUE_TEMPLATE.md`](./docs/ISSUE_TEMPLATE.md) and
[`CONTRIBUTING.md`](./CONTRIBUTING.md).

## Requirements

Python 3.11+ and git for `engine/` and the kit; Node.js with npm only for the
deprecated `web/` (`npm ci` installs from `web/package-lock.json`). Optional: the GitHub CLI
(`gh`) for issues and `make github-sync`, and Node for the Playwright MCP route.
Project toolchains are declared per surface in `project.toml`.

## Before publishing a real project

Confirm the MIT license in [`LICENSE`](./LICENSE), name accountable owners,
configure branch protection and secret scanning, replace the placeholders in
[`docs/legal/`](./docs/legal/README.md) with verified facts, and attach runtime,
provider, and counsel evidence to the launch issue. Start at
[`docs/production.md`](./docs/production.md).
