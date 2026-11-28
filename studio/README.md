# checkGPT studio
<!-- covers: studio/server.py studio/pipeline.py studio/api.py studio/engine_bridge.py studio/discover.py studio/meaning.py studio/finding_context.py studio/source.py studio/imports.py studio/complexity.py studio/syntax.py studio/handoff.py studio/ui/** studio/tests/responsive.cjs studio/tests/runtime.cjs studio/tests/export.cjs -->

A local-first architecture visualizer and judge for checkGPT: paste a GitHub link, watch the real-time
animated pipeline flowchart, and inspect deterministic scores, actionable fixes, and exact code lines.
It shares the engine's canonical language plugins (Java, TypeScript/JS, Python, C/C++), intended-architecture
extractors, DuckDB 6-table persistence, commit-topic divergent-change analysis, Git-declared AI commit
evidence, and Pre-/Post-March 2025 snapshot diff, plus adds broad multi-language and embedding-based checks.

## What the page shows

| Page | Question it answers |
|---|---|
| Overview | How healthy is the repository, and what should be fixed first? |
| Fix first | For each action: why it matters, exact steps, AI diagnosis, and shaded code lines |
| Files, one file, its code | What does a file import, who imports it, its commit topics, and which lines have problems? |
| Map | Which modules exist, how they connect, and an **Intended rules** vs. **Actual links** overlay |
| Similarity | Topics, hidden bridges, documentation gaps, misplaced files, search, and two whole files compared |
| History | Pre-/Post-March 2025 evolution diff (baseline and HEAD analysed the same way in clean worktrees), AI-declared commits, commit topics (divergent change), risk hotspots, and hidden co-change links |
| Export | Every ranked finding as one bundle for an AI coding agent: **AI Prompt** (Markdown, tells the agent to confirm each finding against the code, skip false positives and fix the rest idiomatically, then run tests and report), **JSON**, **XML** or **TXT**. Choose the findings (all, Top 15, without Good criteria, one group), include or leave out code excerpts, AI review notes and the scorecard, and read count, files, size and estimated tokens before you copy or download `<slug>-findings-*`. Works in a static copy too |
| Pipeline (`+ Analyse` / replay) | Real-time animated branching flowchart with live node counters and `checkGPT` vs. whole-repo LLM token contrast |

Every criterion page explains what is counted, labels `Good` / `Watch` thresholds with their exact unit,
and shows the live 0–100 score formula and weight contribution directly in **How it is measured & scored**.
Arrows on a file page run from what it imports, through the file, to what imports it. Counts from Git
history name the time span they cover.
The History risk chart lists files above both thresholds with direct links and
explains the shaded area, including when no files meet both thresholds.
Chart labels appear when their full names fit. Hover, Tab, or tap a mark to read its name and details.
On touch screens, tap a chart action or a file dependency a second time to open it.
The map legend sits below the map on phones and lists every group for the selected
colour setting. Use its buttons to isolate any group.

> Status: active. A check that cannot be measured is shown as **Not measured** and its weight is excluded from the overall total.
> **Architecture rules weight**. `intended` has weight `1.0` out of `10.1` when all 15 checks are measured. The score and its estimated changes use the share of imports that break enforceable rules stated by the project. If no such rules are recognised, the check is marked **Not measured** and excluded from the weighted average. Folder conventions remain visible in findings.

Intended architecture is read by `engine/intended`: ArchUnit tests; Biome, ESLint, dependency-cruiser and Nx
import boundaries; workspace dependencies; import-linter, Tach, Python architecture tests and banned imports;
Go `internal/`; CMake, Bazel and C/C++ `internal/`; and rules written in Markdown (shown in provenance and on the map). **Source files** lists discovered inputs and marks files where no rule was recognised. Recognised rules the engine cannot enforce appear in the relevant documented or unreadable list. Architecture test statements about methods, fields and naming are outside the dependency analysis.

## What is deliberately not reported

An action is only useful if following it helps, so these are left out:

- Circles made of links the language creates by itself: files of one Go package or Swift module, a Rust
  module using its own sub-modules, platform variants of one Kotlin declaration. The links stay on the map.
- Rust test-only modules and their test attributes, generated files (including Bison and Flex output),
  generated `.docset` documentation bundles, and recognised bundled copies of Typeahead.
- Moving a file that nothing imports (an entry point), or into a module that would then depend on something
  new or form a new circle. One-way use of another module is ordinary layering.
- Ruby modules that only hold other classes, and declarations without members, as "two things with one name".
- Swift and Go repositories are not scored on circles when no import states one.

## What a repository can do to get better results

| If the repository adds | The analysis can then |
|---|---|
| Architecture tests, module declarations or lint boundaries | score intended against real architecture and name each broken import |
| Tests that import what they test | say which test to run before a change, instead of "no test imports this file" |
| A comment on the main declaration of each file | stop asking for it, and compare files by meaning more accurately |
| Folders that follow what changes together | judge module borders; with fewer than 3 modules they are not scored |
| At least 20 commits | find risky files and files that change together |

## Run

From the repository root, with Python 3.11 or newer:

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r studio/requirements.txt
```

```bash
.venv/bin/python -m studio.server
```

Then open <http://127.0.0.1:4177>.

The same analysis without the page:

```bash
.venv/bin/python -m studio.pipeline https://github.com/pallets/flask
```

### An earlier version

Below the link field, **Version** picks which commit is analysed; choosing nothing analyses the newest
commit of the default branch. Two ways, both always on screen, and choosing one clears the other:

- **Pick a month** on the timeline (commits per month on the default branch). A purple dot marks months
  with commits that declare AI assistance (a `Co-authored-by:` trailer naming an AI tool, or an AI agent
  account, the same rule as the History tab); the line below names the first one. A click analyses the
  last commit of that month, a second click undoes it.
- **Type a commit, tag or branch**, such as `3f2c1ab`, `v8.5.0` or `main`. Pasting a link like
  `https://github.com/owner/name/tree/v8.5.0`, `.../commit/<sha>` or `.../releases/tag/<tag>` fills it in.

The same from the command line:

```bash
.venv/bin/python -m studio.pipeline https://github.com/pallets/flask --ref 2.0.0
.venv/bin/python -m studio.pipeline https://github.com/pallets/flask/commit/2f0c62f5
```

The timeline comes from a copy of the history without file contents (`git clone --bare --filter=tree:0`,
in `studio/cache/history/`; about 20 MB and 2 s for Artemis), refreshed on each lookup. A commit is
fetched with `cloneDepth` commits of history before it into a folder of its own, so the history numbers
end at that commit and the newest report keeps its code view. Its report is a separate entry
(`<name>-<sha7>`, shown as `name @ <commit> (<date>)` in the repository menu and marked "earlier version"
on the overview). A commit not newer than `baselineDate` has no before/after comparison. A commit must be
on a branch or tag of the repository; a folder added with `--add` cannot be pinned.

`--add PATH` analyses a folder on this computer, `--known` repeats every earlier analysis (an earlier
version at its own commit), and
`--set ai=false --set meaning=false` makes a run that calls no model and costs nothing.
Run options are clamped to working ranges (`LIMITS` in `studio/pipeline.py`); `baselineDate` and
`aiSince` must be ISO dates such as `2025-02-28`, otherwise the run is refused with HTTP 400.
New reports include the full source of files named by findings. Their code view works in a
static copy, including recorded line highlights. A line can show several overlapping
highlights, for example when a declaration also uses an import. `snapshotBytes` limits additional files
bundled for optional comparisons. Rerun older reports to build the complete source snapshot
and apply the current architecture score.

## Models and privacy

**Write with AI** on the Export tab (AI Prompt, local server only) sends the facts the page already shows for the
top 12 findings of the chosen scope (paths, steps, numbers, at most two code excerpts each, the AI review) to
`POST /api/handoff`, which asks the configured chat model to write them as one compact Markdown task prompt. If no
model answers, the full deterministic export stays in place and the page says why. The answer is cached like every
other model answer.

Embeddings and text come only from the API configured in the root `.env` (`OPENAI_API_KEY`,
`OPENAI_BASE_URL`, `OPENAI_MODEL`). With either one switched on, excerpts of the analysed source are sent to
that API. Scores and rankings never come from a model. Answers and vectors are cached in `studio/cache/`, so
unchanged text is not paid for twice. The key stays in the server process.

## Safety

The server listens on `127.0.0.1` only. It serves the files of an analysis and nothing else on disk, and
requests that read source, start a run or cost money need a header a foreign web page cannot send. Analysed
repositories are cloned, read and measured; none of their code is executed.

## Layout

| Part | Job |
|---|---|
| `discover.py`, `languages.py` | which files are sources, tests, documents; what was left out and why |
| `source.py`, `imports.py`, `resolve.py` | classes, methods and imports for each language, and where each import points |
| `complexity.py`, `syntax.py` | how hard each method is to read and which blocks to move out; shared node helpers |
| `pipeline.py`, `meaning.py`, `engine_bridge.py` | stages of a run, everything learned from embeddings, engine integration (plugins, commit topics, AI evidence, snapshot diff, DuckDB), and `studio/data/` export |
| `findings.py`, `finding_context.py`, `measure.py`, `compare.py` | what to change, with code excerpts and file comparison; what every finding builder reads |
| `config.json` | the scores, their plain-language texts, thresholds and defaults |
| `server.py`, `ui/` | the page and its local interface |

The pipeline passes discovered ArchUnit test files to the engine as the
`archunit` entry in `IntendedContext.config_files`. Markdown architecture
documents are passed separately through `IntendedContext.doc_files`.

## Tests

```bash
cd studio && ../.venv/bin/python -m pytest -q tests
```

With Studio running and a completed analysis, run the Chromium layout and
interaction checks from the repository root. Install Playwright and Chromium
with `npm ci --prefix web` and `web/node_modules/.bin/playwright install chromium`.

```bash
node studio/tests/responsive.cjs http://127.0.0.1:4177 .agent/reviews/studio-responsive
node studio/tests/runtime.cjs http://127.0.0.1:4177 [slug]
```

`runtime.cjs` opens every tab and criterion page plus malformed addresses (`map/file:abc`,
`map/layout:meaning` without embeddings, `code/…:L0-5`) and fails on an uncaught error, the
"could not be shown" card or a literal `null` in the page.

Reports, clones and caches (`data/`, `repos/`, `cache/`) are never committed.
