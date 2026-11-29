# checkGPT launch film
<!-- index: design | The two-minute launch film: storyboard, data provenance, how to render it | Changing the film, its numbers or its soundtrack. -->
<!-- covers: video/src/** video/scripts/** video/package.json -->

A two-minute, 2560×1440, 60 fps film that shows what happens **under the hood** of checkGPT, encoded for video
platforms (H.264, 48 kHz audio at about −14 LUFS). It is meant to be played next to the pitch, not instead of the demo:
the demo shows the product, the film shows the breadth of the analysis.

## The idea

Every one of the 6,883 dots is one file of [Artemis](https://github.com/ls1intum/Artemis). The same dots form the
codebase, the wordmark, the module map, the dependency circle, the communities, the blast radius, the meaning map, the
test grid, the churn chart and the score ring. Colours, type and surfaces are the ones in `studio/ui/app.css`; the brand
is the page's text wordmark only.

| Time | Scene | What it proves |
|---|---|---|
| 0:00 | 747,206 lines, 36,618 connections | the problem |
| 0:08 | checkGPT wordmark | the product |
| 0:13 | 18 languages, syntax trees | parsing |
| 0:19 | import graph | resolution |
| 0:23 | every file circle; one of 19 files opened by cutting 9 of 57 imports | cycles and the cut planner |
| 0:29 | folders against import communities | modularity, cohesion |
| 0:36 | `User.java` blast radius, hop by hop | transitive reach, PageRank |
| 0:42 | the project's own architecture rules | intended against actual |
| 0:50 | three copies merged | clones, duplicate names |
| 0:56 | a method from difficulty 52 to 15 | cognitive complexity, extraction plan |
| 1:06 | meaning map | topics, misplaced files, outliers, bridges, doc gaps |
| 1:16 | files no test reaches | static reach, generated test cases, docs |
| 1:22 | hotspots, hidden links, AI-declared commits | Git forensics |
| 1:32 | 15 checks into one score, ranked fixes | scoring |
| 1:43 | LLM tokens | the language model explains, it never sets a score |
| 1:49 | 24 capabilities | breadth |
| 1:56 | wordmark and line | close |

## Where the numbers come from

`scripts/prepare.py` reads `studio/data/artemis.json` (a real run; not committed) and the analysed clone, and writes
`src/data.json` (committed, so the film renders without them). The scenes print every figure from that file. The script
also runs the product's own code for the two things the report does not hold in full: `scripts/circles.py` rebuilds the
file circles and all their cuts (and the script checks the cuts leave the shown circle without a loop), and
`scripts/rank.mjs` runs the page's ranking for the list of fixes. It fails when the clone is not the analysed commit or
a fact the film states in words no longer holds. **After a new analysis, run `npm run data`, then render again**, so the
film shows what the product shows.

The showcase circle is chosen by file name (`SHOWCASE` in `prepare.py`). If the analysis stops reporting it, pick
another of the report's "Break the circle of N files" actions.

Choices to know before presenting:

- The method names `extracted1` and `extracted2` stand in for names the tool does not propose; the line ranges,
  parameters and scores are the report's. Method bodies are drawn as the shape of the real lines.
- "≈ 9¢" is the report's cost at OpenAI list price for the whole run, text and embeddings; a re-run that reuses cached
  answers bills less.
- The "fewer LLM tokens" ratio compares the language-model tokens of the run with the repository's source tokens.
  Embedding tokens are not part of it, and the frame says so.
- Two of the 15 checks (files in the wrong folder, methods out of place) compare embedding vectors made by a model, so
  the film claims only that no *language* model sets a score.
- The report keeps at most 60 documentation gaps and 60 hidden bridges of each kind, so the film prints those counts
  as "at least" (`60+`, `156+`).
- `npm run data` rebuilds file circles with the engine in this checkout. It must be the version that made the report,
  or the script stops because the circle it shows no longer matches. The current data needs the changes of
  [pull request 94](https://github.com/TomSzenessy/HackaTUM-2026/pull/94).

## Render

Node 20 or newer. From `video/`:

```bash
npm install
```

```bash
npm run audio
```

```bash
npm run render
```

`npm run thumbnail` writes the 1280×720 video thumbnail to `out/thumbnail.png`; its figures come from `src/data.json`.

The film lands in `out/checkgpt-launch.mp4`. It is rendered in ten-second parts: `npm run render -- --only=2` renders
part 2 again (frames 1200–1799) and joins it with the others, after a change that touches only that stretch.
`npm run draft` renders a 960×540 preview, `npm run stills` writes review frames to
`out/stills/`, `npm run studio` opens Remotion's scrubbable preview, and `npm run data` rebuilds `src/data.json`.
An installed Playwright Chromium is reused when present; otherwise Remotion downloads its own (`CHROME_PATH` overrides).

Timing lives in one place, `src/timeline.json`: the scenes and the sound cues both read it, so a moved cut keeps its
sound.

## Licences

The soundtrack is synthesised by `scripts/soundtrack.py`: no samples, nothing to clear. Fonts are Inter and JetBrains
Mono (SIL OFL). Code excerpts come from Artemis (MIT). [Remotion](https://www.remotion.dev/license) is free for
individuals and for companies of up to three people; larger companies need a licence.
