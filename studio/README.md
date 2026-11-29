# checkGPT studio
<!-- index: design | checkGPT Studio, the primary UI: pipeline, local server, findings, page and its browser checks | Changing anything under studio/: analysis, findings, server, UI or its tests. -->
<!-- covers: studio/*.py studio/config.json studio/requirements.txt studio/.gitignore studio/ui/** studio/tests/** -->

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
| Files, one file, its code | What does a file import, who imports it, its commit topics, and which lines have problems? A file in a circle shows the way back (each hop links to its import line); a file whose import a module circle finding asks to cut says "closes a module circle" and links to that finding |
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
> **Architecture rules weight**. `intended` has weight `1.0` out of `10.5` when all 15 checks are measured (weights in `studio/config.json`). The score and its estimated changes use the share of imports that break enforceable rules stated by the project. If no such rules are recognised, the check is marked **Not measured** and excluded from the weighted average. Folder conventions remain visible in findings.

Intended architecture is read by `engine/intended`: ArchUnit tests; Biome, ESLint, dependency-cruiser and Nx
import boundaries; workspace dependencies; import-linter, Tach, Python architecture tests and banned imports;
Go `internal/`; CMake, Bazel and C/C++ `internal/`; and rules written in Markdown (shown in provenance and on the map). **Source files** lists discovered inputs and marks files where no rule was recognised. Recognised rules the engine cannot enforce appear in the relevant documented or unreadable list. Architecture test statements about methods, fields and naming are outside the dependency analysis.

## What is deliberately not reported

An action is only useful if following it helps, so these are left out:

- Circles made of links the language creates by itself: files of one Go package or Swift module, a Rust
  module using its own sub-modules, platform variants of one Kotlin declaration. The links stay on the map.
- Rust test-only modules and their test attributes, generated files (including Bison and Flex output),
  generated `.docset` documentation bundles, and recognised bundled copies of Typeahead.
- Circles closed by a Java import that no code uses: one kept only for a Javadoc `{@link}`, or not used at all (#93).
  The compiler drops it, so the class never loads the other one (in Artemis, leaving them out shrank the largest file circle from 1,050 to 814 files).
- Circles closed only by imports the type checker reads (`if TYPE_CHECKING:` but not its `else`, `import type`,
  `export type ... from`): they are gone when the program runs. One runtime import in the same direction, or on the
  same line, keeps the circle. `import { type A }` counts as a runtime import: under `verbatimModuleSyntax` it still
  loads the module.
- Moving a file that nothing imports (an entry point), or into a module that would then depend on something
  new or form a new circle. One-way use of another module is ordinary layering. Also no move from one kind folder
  into another (`pages/`, `components/`, `lib/`, `hooks/`, `utils/`, ...: a page does not become a component), no move
  that makes a module importing the file depend on the new module, and no move of a shared provider (used by several
  modules, using nothing of the new one) into one of its users. A module that reaches another only through
  `import type` does not call into it, and two modules are not tangled by it.
- "Add a first test" for a file a test reaches through the code it calls: a test that calls a function of a package's
  front door (`__init__.py`, `index.ts`) or of a dispatcher also tests the files that function calls, step by step
  through the names each declaration uses (`studio/reach.py`). A file that is only imported next to the called code,
  but never called, still counts as untested, and so does code reached only from module level (`register(cmd)`,
  `if __name__ == "__main__":`) or through an attribute of another object (`obj.validate()`).
- Files that change together but are already connected: through a package front door, or by one test that imports
  both and uses names from each (a round trip, for example). Files in one folder are only reported with a shared
  literal or name as evidence. Names both files mention are not offered as the shared assumption when each declares
  its own (two `WRAPPERS` constants) or both take them from a third file they import.
- "Protect" for a central file that is protected already: every name its users rely on that has code is used or called
  by a test under that name (a method counts on its own, not with its class), and it rests on no file that is less stable and changes more often than itself (the Stable Dependencies
  Principle). Types and constants need no test. The Blast radius score still counts every central file.
- Ruby modules that only hold other classes, and declarations without members, as "two things with one name".
- Swift and Go repositories are not scored on circles when no import states one.
- Single-file modules as module borders (#93): when several one-file modules share a folder (a flat package, where each
  file of `studio/` or `httpx/` is a module), Folder boundaries and Self-contained modules judge them as that folder.
  The map still shows each file's own module.
- Change patterns from a short history (#93): Risky hotspots and Invisible links need 20 commits and a history of at
  least `historyMinDays` (30) days. In one day of hackathon commits every file looks busy and everything changes together.
- Files of two languages that change together (#93), such as a Python server and the JavaScript page that reads its
  JSON: they cannot import each other, so no import could make the link visible.
- Code that `.gitattributes` marks `linguist-vendored` or `linguist-generated` (#93): a bundled toolkit or a checked-in
  generated client is not judged as the repository's own code. This repository marks its `tools/` kit that way.
- "Add a first test" for a script an HTML page loads with `<script src>` when a browser test (Playwright, Cypress,
  Puppeteer: `page.goto`, `cy.visit`) in the same top folder opens pages (#93): it exercises the script without
  importing it.
- Tool directives as documentation: `/* eslint-disable */` and `/* global */` are not prose, but a plain `/* ... */`
  header above a JavaScript declaration documents it like `/** ... */` (#93).
- A named inner function in its parent's difficulty (#93): it is scored as a method of its own, so counting it in the
  parent too would count it twice. An anonymous callback still counts in the function it sits in.
- "Methods out of place" in a class with fewer than 8 methods (#93): the spread of so few distances flags ordinary
  siblings.

## What a repository can do to get better results

| If the repository adds | The analysis can then |
|---|---|
| Architecture tests, module declarations or lint boundaries | score intended against real architecture and name each broken import |
| Tests that import what they test | say which test to run before a change, instead of "no test imports this file" |
| A comment on the main declaration of each file | stop asking for it, and compare files by meaning more accurately |
| Folders that follow what changes together | judge module borders; with fewer than 3 modules they are not scored |
| At least 20 commits over 30 days or more | find risky files and files that change together |
| `linguist-vendored` / `linguist-generated` in `.gitattributes` | leave bundled or generated code out of every score |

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

## Language ownership

One owner per concern for every language (#60). The engine owns the parse of every language it has a plugin for
(`ParsedFile`: classes, methods, LOC, LCOM, McCabe complexity); Studio keeps its own tree walk only for what the engine
does not model (declared names, references, per-method cognitive difficulty, excerpts). Import resolution:

| Language | Parse | Import resolution | Why |
|---|---|---|---|
| Java, TS/JS, Python, C/C++ | engine | engine (`build_dependency_graph`) | engine resolver is at least as good |
| Go, Kotlin, Scala, C#, PHP, Rust, Ruby, Swift | engine (`ENGINE_LANGUAGES` in `source.py`) | Studio (`RESOLVERS` in `resolve.py`) | engine links only what an import statement names; Studio links the names a file uses |
| Dart, Vue, Svelte | Studio (no engine plugin) | Studio | no engine plugin |

Comparison on small public repositories (shallow clones at the stated commit; "before" is Studio's own generic parse
against the engine plugin; edges are Studio's resolver against the engine's `build_dependency_graph`, coverage is
resolved / internal imports):

| Repo @ commit | Symbols studio / engine (methods, classes) | Method difficulty on shared methods | Edges studio / engine / both | Coverage studio / engine |
|---|---|---|---|---|
| Go `spf13/cobra` @ adbc881 | 270 / 270, 17 / 15 | 81 of 270 differ (cognitive+1 vs McCabe) | 53 / 70 / 6 | 5 of 5 / 5 of 5 |
| Rust `BurntSushi/ripgrep` @ 3e85c6c (87 files, a few Ruby) | 2400 / 2865, 394 / 369 | 154 of 1161 differ | 175 / 195 / 133 | 461 of 461 / 467 of 602 |
| Kotlin `Kotlin/kotlinx-cli` @ 32112b6 | 57 / 62, 44 / 43 | 11 of 57 differ | 23 / 0 / 0 | none counted |
| C# `jbogard/MediatR` @ 1fad4c7 | 249 / 268, 109 / 108 | 53 of 243 differ | 298 / 268 / 79 | 25 of 42 / 42 of 49 |
| PHP `Seldaek/monolog` @ 6d4cf3a | 708 / 724, 123 / 123 | 147 of 701 differ | 529 / 294 / 294 | 294 of 294 / 294 of 294 |
| Ruby `sinatra/sinatra` @ 2e3f791 | 583 / 582, 81 / 156 | 96 of 563 differ | 106 / 58 / 58 | 77 of 85 / 58 of 59 |
| Swift `JohnSundell/Ink` @ bcc9f21 | 109 / 108, 38 / 60 | 37 of 98 differ | 110 / 15 / 1 | none counted / 1 of 1 |
| Scala `scala/scala-parser-combinators` @ ff7b25f | 255 / 229, 52 / 59 | 57 of 205 differ | 40 / 10 / 0 | 4 of 5 / 2 of 19 |

Reading it: the symbol sets agree closely and the engine finds more methods (Rust, Kotlin, C#, PHP), so the parse moved
to the engine. The engine's Rust plugin first counted `#[cfg(test)]` modules as code and imports of the file; it now
leaves them out like Studio did. The difficulty Studio shows per method is its own cognitive score from its walk and is
unchanged; the engine's McCabe value now fills `ParsedFile.methods` for these languages (the DuckDB export), as it
already did for Java and Python. Edges are not interchangeable: the engine expands an import to every file of the
namespace or package (C# `Program.cs` to a whole namespace, Go `doc/man_docs.go` to every file of `cobra`) and sees no
same-package use (Kotlin 0 of 23, Swift 15 of 110, Scala 10 of 40), while Studio links only names a file uses and
marks same-package edges as free. In none of the eight did the engine keep every Studio edge, so resolution stays with
Studio and is documented here instead of being a second, silent resolver. The engine's own pipeline still resolves these
languages with `engine/languages/resolvers.py`; moving name-based resolution into the plugins is the way to end that.

Files are parsed on every core (`parse_units` in `pipeline.py`, one spawned worker per 200 files up to the core count):
the parse is pure Python walking syntax trees, so one process left the other cores idle. Results come back in input order
and equal a one-by-one parse (11,754 files across the local clones, 2.9× faster on a busy 8-core M1). A file that
cannot be read or parsed (`source.parse_or_none`) is left out and counted in the report's notes.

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
with `npm ci --prefix studio/tests` and `studio/tests/node_modules/.bin/playwright install chromium`.

```bash
node studio/tests/responsive.cjs http://127.0.0.1:4177 .agent/reviews/studio-responsive
node studio/tests/runtime.cjs http://127.0.0.1:4177 [slug]
node studio/tests/navigation.cjs http://127.0.0.1:4177 [slug]
node studio/tests/zones.cjs http://127.0.0.1:4177 [slug]
node studio/tests/a11y.cjs http://127.0.0.1:4177 [slug]
```

`zones.cjs` checks the map's zone view: it opens on Frontend / API / Logic / Data with arrows for
imports between zones, Enter on a zone moves focus into its modules, at most two zones are open, the
address (`map/zone:API,Data`) survives reload and back, and an unknown zone shows a notice.
`navigation.cjs` checks the code view's breadcrumb (repo › module › file › symbol), symbol links
(`#/<repo>/code/<path>:@<symbol>`), browser back and the notice for an unknown symbol.
`runtime.cjs` opens every tab and criterion page plus malformed addresses (`map/file:abc`,
`map/layout:meaning` without embeddings, `code/…:L0-5`) and fails on an uncaught error, the
"could not be shown" card or a literal `null` in the page.

`a11y.cjs` (#72) fails when text in a button, chip or muted label drops below 4.5:1 on any page in
light or dark, when an SVG mark that reacts to a click lacks `role="button"`, a name, focus or
Enter/Space activation, when a page has more than 200 Tab stops, or when quick find ignores the
arrow keys or a dialog ignores a click on its backdrop. Chart dots and table dots are deliberately
not Tab stops; the lists next to them are the keyboard path.

Reports, clones and caches (`data/`, `repos/`, `cache/`) are never committed.
