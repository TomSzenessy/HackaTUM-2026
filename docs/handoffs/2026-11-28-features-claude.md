# Handoff — Studio/engine backlog on `features/claude`

<!-- index: operate | Continuation record for the features/claude backlog session (2026-11-28) | Picking up the open Studio/engine issues from branch features/claude. -->

- **Created (UTC):** `2026-11-28T19:50Z`
- **Author:** Claude (Claude Code), working for the repository owner after a Codex session
- **Next actor/session focus:** finish #41 (HTTP edges), #44, #56, then merge `features/claude` into `main`
- **Sharing boundary:** private team (this repository)

## Objective

Work through the owner's list of open Studio/engine issues on branch `features/claude`, closing
each issue on GitHub as soon as it is really done (with evidence in the closing comment), and keep
`main` green. The owner's list was: #37, #41, #44, #56, #57, #72, #74 (rest), #75 (rest), #77, #60,
#79. Ordering rule from the owner: bugs before features; #80 (Studio export tab) comes last of all.

## Current state

- **Branch:** `features/claude` @ `c1c00d7`, pushed, 15 commits ahead of `main` (`860e634`),
  **not merged**. Worktree used: `/private/tmp/checkgpt-features` (any clone works).
- **`main`** (pushed, green locally): `dde5c7d` Codex integration, `ffc5f9d` #62 docs,
  `60aa30c` #71, `b52e344` #70, `93c50dd` #69, `ac13e84` #74 (Python), `860e634` #72.
- **GitHub Actions does not start runs** for pushes since `12c272f` (its last run was red);
  `make ci-local` is the only CI evidence. Owner should check Actions settings/billing.

### What I did (all verified; issue comments carry the evidence)

On `main` (before the branch):

| Issue | Result |
|---|---|
| Codex handover | Merged the local integration (#40, #58, #59, #61) with Tom's `ed21aa5`; tests, `make done`, `make ci-local`, browser check; pushed `dde5c7d`. |
| #62 | Owner decided: web/ is replaced by Studio. Docs/manifest switched (`3c7c215`, `f4f254c`, `ffc5f9d`); web/ marked `DEPRECATED(remove-by=2026-12-31)`. Atlas tickets moved to Studio (#37, #41, #44); #38, #42, #63, #73 closed as superseded. Issue stays open for the actual removal of web/. |
| #40 | Closed (all criteria had tests). |
| #71 | Closed: Studio runtime crashes, render race, literal "null" text; new `studio/tests/runtime.cjs`. |
| #70 | Closed: like-for-like snapshot diff, plugin layers, JS via engine, clone groups, finding math, API guards. |
| #69 | Closed: server locks, POST hardening, bounded options, atomic writes, model-list retry. |
| #72 | Closed: WCAG AA contrast, bounded Tab stops, keyboard SVG controls, `studio/tests/a11y.cjs`. |

On `features/claude`:

| Issue | Result |
|---|---|
| #74 | Closed: Python suites run together with git isolation (`ac13e84` on main); web type-checks tests, `npm test` in verify, `qa.mjs` fails on console errors (`aa528a4`). |
| #75 | Closed after a critic **blocker** round: security/threat model (T16–T20), ADR 0003 amendment, studio covers/index, Dependabot, `.env.example`, data inventory, language coverage (`8eb0840`, `112ed02`, `0166d55`, `a5df808`). Follow-up #81 filed. |
| #79 | Closed: dead engine/studio code, `_legacy.py` deprecated, orphan HTML docs removed, web strict unused checks and −818 CSS lines with pixel-identical screenshots (`3800008`, `f7f7cb7`, `d59cd11`). |
| #37 | Closed: breadcrumb + symbol deep links `#/<repo>/code/<path>:@<symbol>`; `studio/tests/navigation.cjs` (`d0e2735`). |
| #77 | **Open.** Studio: shared in-flight loads, observer release, memoised flags/topics, debounced filter, bounded `safe_moves`, parser cache (`1be7c24`). web: 10 → 3 first-load requests (`e4c5e76`). |
| #57 | **Open.** fmt bug fixed (C/C++ namespace macro read as `namespace()`, `44f019a`); no-history negative test (`f3bb04d`). |
| #41 | **Open.** Zones (Frontend/API/Logic/Data) as the map's first view with camera zoom, URL state, keyboard, reduced motion; `studio/zones.py`, `studio/tests/zones.cjs` (`61571f6`). HTTP edges missing. |
| #60 | **Open.** Per-language comparison on 8 real repos (table in `studio/README.md` "Language ownership"); engine now parses Go/Kotlin/Scala/C#/PHP/Rust/Ruby/Swift; resolution stays Studio-owned for those (`c1c00d7`). |

### What I still had to do (open from the owner's list)

- **#41** — wire HTTP data flow into the report and map (see "In flight" below), then close.
- **#44** — Layers view (columns Frontend · Business logic · API · Data, shared domains in one
  row, cross-domain links only for a selected domain, module zoom with hover-only file edges and
  top callers/callees in the module card) **not started**; history compare is in flight.
- **#56** — every tab understandable: not started on this branch. Gaps: reword criterion 1 (it
  conflicts with the owner's "less text"), walk every tab on two repositories, per-tab screenshots.
- **#57** — the 10-repository usefulness review, two-run determinism **with embeddings**, cost
  per run. **Blocked:** no `.env`/`OPENAI_API_KEY` on this machine (owner said they would add it).
- **#77** — single-walk discovery (`git ls-files` + engine `discover_with_context`), avoid the
  second read/parse of engine-language files, viewer virtualization, `sourceCard` click race.
- **#60** — the engine CLI still has its own resolvers for those 8 languages
  (`engine/languages/resolvers.py`); moving Studio's name-based resolution into the engine
  plugins would leave one owner.

## Stopped agents and their jobs (unfinished, NOT committed, NOT reviewed)

Two implementer agents were **stopped on the owner's request** before they finished. Their work
exists only as uncommitted files in their worktrees. It was never reviewed: read it fully before
using any of it, or redo the job from the brief below.

### Job 1 — #41: link frontend HTTP calls to backend routes

- **Worktree / branch:** `.claude/worktrees/agent-a1f3c35d93480fead` / `claude-41-http`
  (based on `features/claude` @ `f3bb04d`).
- **State at stop:** untracked `studio/http_flow.py` (660 lines) and
  `studio/tests/test_http_flow.py` (142 lines); its 12 tests pass. Not done: the validation on real
  repositories (it was writing the validation script), the hand-check, the commit.
- **Brief (contract to keep):**
  - `http_edges(paths: list[str], text_of: Callable[[str], str | None]) -> list[dict]`, pure,
    deterministic, sorted, skips files > 1 MB. Each edge:
    `{"from", "line", "to", "targetLine", "method" ("GET"… or "ANY"), "route" (normalised, params → "{}"),
    "framework" ("spring"|"jaxrs"|"nestjs"|"next"|"trpc"|"express")}`.
  - Backends: Spring (class + method mappings), JAX-RS (`@Path` + `@GET`…), NestJS
    (`@Controller` + `@Get`…), Next.js API routes (`pages/api/**`, `app/**/route.ts`), tRPC
    (router nesting → `a.b`, client `trpc.a.b.useQuery/query/mutate`), Express/Koa `app.get`.
  - Callers: `fetch`, `axios` (methods and config form), Angular `HttpClient`, `$http`, `ky`;
    template literals with base URLs; strip query strings; external absolute URLs never link.
  - Tests per framework plus negatives (external URL, unmatched call, backend-only repo).
  - Validate on shallow clones of cal.com, ls1intum/Artemis and keycloak: edge counts, runtime,
    hand-check 10 random edges per repo (≥ 8/10 correct).
- **Then (my part, not started):** call it from `studio/pipeline.py` (report field such as
  `httpEdges`), draw dashed "HTTP" arrows in `studio/ui/js/map.js` (aggregated between zones,
  file-level inside open zones), add a test that HTTP edges never feed cycles, layering, scores or
  findings, document in `studio/README.md`, close #41.

### Job 2 — #44: compare the current snapshot with a chosen commit

- **Worktree / branch:** `.claude/worktrees/agent-a99d6f0913eda32c7` / `claude-44-history`
  (based on `features/claude` @ `c1c00d7`).
- **State at stop:** new `studio/history.py` (80 lines); changes to `studio/engine_bridge.py`,
  `studio/server.py`, `studio/tests/test_studio.py` (+173/−4); studio tests pass (67). Not done:
  the History tab UI in `studio/ui/js/insights.js` (it had just started), the browser check, the
  threat-model update, the commit.
- **Brief:**
  - Server (localhost-only, `trusted()` = Host/Origin + `X-CheckGPT: 1`):
    `GET /api/commits?repo=<slug>` lists about eight quarterly commits of the analysed repo's
    default branch plus the configured baseline (`{sha, date, subject}`);
    `POST /api/history-compare {repo, sha}` (JSON) accepts only a listed sha, runs
    `engine_bridge.extract_snapshot_evolution` as a background job (one at a time), caches per
    (repo, sha, HEAD sha) in `studio/cache/`; `GET /api/history-compare/<id>` returns status/result.
    Unknown repo/sha → 400/404; git never gets user-controlled arguments other than a listed sha.
  - History tab: commit picker (current vs chosen), headline numbers (LOC, health, new/resolved
    cycles, new/resolved rule violations), details in collapsed `<details>`, progress while running;
    a static copy without the server shows only the stored baseline evolution with a notice.
  - Tests: pytest for list / unlisted sha rejected / job runs and caches (small dated git repo
    fixture); a browser check for picker → result and the static fallback (block `/api/*`);
    keep `runtime.cjs`, `a11y.cjs`, `navigation.cjs`, `zones.cjs` green.
  - Name the new endpoints in `.security/threat-model.md` T16/T18 and in `studio/README.md`.
- **Still mine afterwards (not started):** the #44 Layers view in `map.js` (see "What I would
  have done next", step 2).

**How to pick them up:** `git -C <worktree> status` shows the files. To reuse them, copy them
onto a fresh branch from `features/claude`, review every line, run the gates, commit. The
worktrees can be removed with `git worktree remove --force <path>` once their files are saved or
judged not worth keeping.

## Evidence already collected

| Check | Result | Command | Type |
|---|---|---|---|
| Python tests on `c1c00d7` | 297 passed | `.venv/bin/python -m pytest -q engine/tests studio/tests` | measured |
| web | Vitest 75 passed, build OK, tsc 0 errors | `cd web && npm test && npm run build` | measured |
| Studio browser checks | runtime, a11y, navigation, zones, responsive all pass | `node studio/tests/<check>.cjs http://127.0.0.1:<port>/` | measured (local data) |
| `make ci-local` | last passed on main `860e634` and on `aa528a4` | `make ci-local` | measured |
| Critic | ship-with-residuals for #62, #74, #75 (after fixes) | critic role, `.agent/critic.md` (ignored) | review |

## Rejected — do not retry

| Tried | Result | Record |
|---|---|---|
| Race test with ever-growing dicts for #69 | quadratic, minutes per run, still not deterministic under the GIL | #69 closing comment |
| Moving Go/Kotlin/… resolution to the engine resolvers | engine kept Studio's edges in none of 8 languages | #60 comment, `studio/README.md` |
| Symlinking `web/node_modules` into worktrees | fails the file-hygiene check | use `cp -Rc` |

## Budget and how to re-evaluate

- **Model spend:** $0 — every analysis ran with `--set ai=false --set meaning=false`.
- **Re-evaluate:** `make start`, then the commands in "Evidence".

## Decisions and constraints

- web/ is replaced by Studio (#62, owner 2026-11-28); remove-by date 2026-12-31 still needs the
  owner's confirmation; `make check` fails after that date unless web/ is gone or the date moves.
- Close each finished issue immediately with evidence; partial work gets a progress comment.
- High-risk files (`project.toml`, `.github/*`, `.security/*`, security docs) need an independent
  critic verdict saved to `.agent/critic.md` before `make done` passes.
- Kit files changed for project reasons are recorded with `make kit-report REASON="..."`.
- Commit gate: every commit touching a covered path needs the owning doc updated or a
  `Docs-Reviewed:` / `Docs-Unaffected: <doc> <reason>` trailer in the last paragraph.

## Blockers and open questions

- `OPENAI_API_KEY` missing → #57 embedding runs (owner).
- GitHub Actions not running → owner to check repository Actions settings.
- Remove-by date for web/ → owner to confirm on #62.
- #64–#68 carry `status:in-progress` but nobody on this branch works on them; confirm with the
  team before starting.

## What I would have done next (in this order)

1. Finish the two stopped jobs above (review their files first); for #41 wire `http_flow.http_edges` into
   `studio/pipeline.py` (report field e.g. `httpEdges`), draw dashed "HTTP" arrows between zones
   (aggregated) and files (open zones) in `studio/ui/js/map.js`; never let them feed cycles,
   scores or findings (add a test for that); document in `studio/README.md`; close #41.
2. #44 Layers view in `map.js` (replace the raw `layer` layout, keep its id so URLs work): domain
   = module name's last segment; shared domains first, one row each; per-column stacks below;
   straight arrows within a shared row; cross-domain links only for the selected domain with
   "Actual links" on; hover-only file edges; top callers/callees in `CG.moduleCard`. Then close #44
   once the history part is in.
3. #56: walk every tab on two repositories (this repo and fmt are analysed locally), fix unclear
   wording, attach screenshots, agree the reworded criterion with the owner.
4. #77 remainder, then #57 once the key exists (10-repo review sheet, determinism with
   embeddings), #60 remainder.
5. Merge `features/claude` into `main` (fast-forward or PR), `make done`, `make ci-local`, push,
   and run a judged `make ui-review` for Studio so `docs/product/features.csv` row 9 can become
   `yes`.
6. Then the P1 engine bundles #64–#68 (verify each sub-item first; most came from an automated
   audit), P2 #76/#78/#81, the code-analysis features #45–#54, and #80 last.

## Environment notes for the next agent

- Python: no system numpy. `uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r studio/requirements.txt`
  (or `cp -Rc` an existing `.venv`). `make done` picks up `.venv` automatically.
- Node/Playwright: browser checks `require("../../web/node_modules/playwright")`; run
  `npm ci --prefix web` or `cp -Rc` an existing `web/node_modules` (no symlinks).
- Test data: `.venv/bin/python -m studio.pipeline --add <local repo> --set ai=false --set meaning=false`
  writes `studio/data/` (ignored); serve with `.venv/bin/python -m studio.server --port <port>`.
- macOS has no `timeout`; never use bare `git stash` (shared across worktrees).

## Relevant paths and issues

- Studio: `studio/pipeline.py`, `studio/findings.py`, `studio/server.py`, `studio/zones.py`,
  `studio/ui/js/{map,code,core,files,insights,run}.js`, `studio/tests/*.cjs`, `studio/README.md`
- Engine: `engine/languages/`, `engine/intended/`, `studio/engine_bridge.py`
- Security: `.security/threat-model.md` (T16–T20), `SECURITY.md`, `docs/legal/data-inventory.md`
- Issues: open on the owner's list #41, #44, #56, #57, #60, #77; follow-ups #81, #62.
