# Data inventory and processing register

<!-- index: launch | Factual data-flow inventory | A data field, vendor, retention period, or transfer is added. -->

Project: `checkGPT`
Date: `2026-11-28`
Reviewer: `agent draft from source review (#75); owner review pending`

**Status:** working record populated from the code (`studio/`, `engine/`, `web/`). Legal
bases are left for counsel. This document is not a formal Article 30 record or legal
conclusion. checkGPT runs on the operator's own machine; there is no hosted service and no
user account.

| Activity / purpose | Data subjects | Data categories | Source | System / region | Recipient / role | Retention trigger and maximum | Deletion / export path | Legal basis / exception | Evidence / owner |
|---|---|---|---|---|---|---|---|---|---|
| Analyse a repository (Studio, engine) | Authors and committers of the analysed repository | Source code; commit metadata read from git (author names, timestamps, commit subjects, `Co-authored-by` trailers for AI evidence) | Public GitHub repositories cloned by Studio (`https://github.com/<owner>/<name>` only) or local folders named by the operator | Operator's machine: `studio/repos/`, `studio/data/`, `studio/cache/`, engine `--out` folder | Operator only | Until the operator deletes the folders; no automatic expiry | Delete `studio/repos/<slug>`, `studio/data/<slug>*`, `studio/cache/`; engine output folder | `[counsel validation]` | `studio/pipeline.py`, `engine/analysis/git_forensics.py`, `engine/history/ai_evidence.py` |
| Embeddings and AI explanations (optional) | Authors of the analysed code | Code and documentation excerpts, commit subjects, top findings with line slices | Analysis above | OpenAI-compatible provider set in `.env` (`OPENAI_BASE_URL`; region per provider) | Provider as processor/recipient of the request | Provider policy; local answer cache in `studio/cache/` and `.cache/checkgpt/` until deleted | Delete local caches; provider deletion per provider terms | `[counsel validation]` | `studio/api.py`, `engine/evaluation/judge.py`, `engine/evaluation/embeddings.py`; off with `--set ai=false --set meaning=false` / `--no-llm` |
| Published demo bundles (deprecated web/) | Authors of the three demo repositories | Source excerpts and history metrics | Engine export | Committed in this repository (`web/public/data/`) | Anyone who can read the repository | While the files are tracked | Remove from the repository (history keeps them) | `[counsel validation]` | `engine/export/ui_export.py`; licence of each public repository |
| Operator credentials | Operator | API keys | Operator's `.env` (gitignored) | Operator's machine | Sent only to the configured provider | Until the operator removes them | Edit `.env` | N/A — operator's own secret | `engine/core/envfile.py`, `studio/api.py` |

## Browser and device state

| Name | Purpose | Provider | Type | Duration | Necessary or optional | Consent/withdrawal behavior | Evidence |
|---|---|---|---|---|---|---|---|
| `cg:theme`, `cg:limits`, `cg:options`, `cg:url`, `cg:fixFilter` | Studio page settings: theme, user score thresholds, run options, last repository link, Fix-first filter | checkGPT Studio (same origin, `127.0.0.1`) | localStorage | Until cleared in the browser | Necessary for the settings the operator chose | No consent prompt; nothing leaves the browser; clear site data to remove | `studio/ui/js/core.js` (`store`) |
| Third-party requests on page load | Studio loads fonts from Google Fonts and d3 from cdnjs (Cloudflare); both see the viewer's IP address and user agent | Google, Cloudflare | network request (no cookie set by Studio) | Per provider policy | Optional in principle (could be self-hosted) | No consent prompt today; self-hosting both files would remove the transfer | `studio/ui/index.html` |
| none verified | No cookies, pixels or analytics set by Studio or web/ | — | — | — | — | — | source review |

## Rights and deletion drill

Record the owner, authenticated intake channel, identity-verification method,
search scope across stores/providers, response deadline basis, export format,
secure delivery, correction/restriction path, deletion target, retries/alerts,
and evidence. A row deletion, HTTP success, queue status, or counsel opinion is
not proof that replicas, backups, logs, and providers are deleted.

## Agent and review data stores

Treat the following as possible data-processing stores even when they are not
part of the product database:

| Store | Possible contents | Owner / access | Retention and deletion evidence |
|---|---|---|---|
| Agent prompts, transcripts, and memory | User text, secrets accidentally included, project decisions | Host/provider; project owner | Host policy, redaction, deletion/export evidence |
| Issues, pull requests, and review packets | Intent, diffs, artifacts, vulnerability reports | Repository permissions | Issue retention, private advisory route, deletion evidence |
| CI logs and artifacts | Test output, build metadata, provider/deployment data | CI/provider | Log/artifact expiry and access review |
| Installed skills and provenance | Third-party instructions, scripts, source/revision, permissions | Project owner/host | Trust review, digest, update/rollback record |
| Support exports and analytics | User content, identifiers, usage events | Support/provider | Export minimization, retention, deletion path |

Record the factual role, provider, region, access boundary, and retention path;
do not infer a legal basis or compliance status from this table.

## Review triggers

Review this record when code/schema/config changes a data flow, a provider or
region changes, a new field is collected, a retention job changes, a rights
request/incident occurs, or the operator/jurisdiction changes. Link the current
issue and evidence rather than adding an open-task matrix here.
