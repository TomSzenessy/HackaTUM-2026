# checkGPT studio
<!-- covers: studio/server.py studio/pipeline.py studio/api.py -->

A second front end for checkGPT that runs on your computer: paste a GitHub link, watch the analysis, and
get scores that each say what to change, in which file and on which lines. It reuses the engine's parser,
import resolver, architecture rules and Git analysis, and adds more languages and embedding-based checks.

> Status: in progress. The analysis is ahead of the page; some views do not show all of it yet.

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

`--add PATH` analyses a folder on this computer, `--known` repeats every earlier analysis, and
`--set ai=false --set meaning=false` makes a run that calls no model and costs nothing.

## Models and privacy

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
| `source.py`, `resolve.py` | classes, methods, difficulty and imports for each language |
| `pipeline.py` | the stages of a run and the report files in `studio/data/` |
| `findings.py`, `measure.py`, `compare.py` | what to change, with code excerpts and file comparison |
| `config.json` | the scores, their plain-language texts, thresholds and defaults |
| `server.py`, `ui/` | the page and its local interface |

The pipeline passes discovered ArchUnit test files to the engine as the
`archunit` entry in `IntendedContext.config_files`. Markdown architecture
documents are passed separately through `IntendedContext.doc_files`.

## Tests

```bash
cd studio && ../.venv/bin/python -m pytest -q tests
```

Reports, clones and caches (`data/`, `repos/`, `cache/`) are never committed.
