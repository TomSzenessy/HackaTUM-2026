# ADR 0003: Deterministic analysis core with static JSON handoff to the UI

<!-- index: extend | ADR for deterministic Stages 1-5, Top-10-only LLM judge, and zero-backend static JSON artifacts | Changing the boundary between the offline engine, the LLM judge, and the web UI. -->

Status: accepted
Date: 2026-11-28

## Context

Analyzing 300k+ LOC repositories (`ls1intum/Artemis`, `keycloak/keycloak`,
`calcom/cal.com`) live during a hackathon demo introduces unacceptable latency,
network/API fragility, and nondeterministic LLM noise if whole repositories are
streamed into a language model.

## Decision

1. **Deterministic Spine first:** Stages 1–5 (`engine/analysis/filters.py`, `parser.py`,
   `graph.py`, `git_forensics.py`, `db.py`, `scoring.py`) execute 100%
   deterministically and compute a SHA-256 `determinism_hash`.
2. **Bounded LLM Judge (`temperature=0`):** `engine/evaluation/judge.py` receives ONLY the
   Top 10 deterministically ranked findings plus exact `start_line–end_line`
   code slices and returns strict JSON with tracked € cost. Offline `--no-llm`
   runs fall back cleanly to deterministic diagnoses.
3. **Zero live backend at demo time:** `engine/export/exporter.py` writes two static
   artifacts (`report.json` and `code_snippets.json`) per repository into the
   output directory, strictly typed by `engine/core/models.py`.

## Consequences

- **Positive:** Instant sub-100ms repo switching at demo time, auditable
  deterministic facts before LLM prose, minimal LLM token cost (fractions of a
  cent per 300k+ LOC repo), and reproducible CI tests.
- **Trade-off:** Updating a repo's visualization requires re-running the offline
  CLI (`python -m engine.run --repo <path> --out <dir>`).

## Amendment (2026-11-28, #62, #75)

checkGPT Studio (`studio/`) is now the primary UI. It keeps the deterministic core and
writes report files (`studio/data/*.json`; the page needs them served over HTTP, there is no
documented static publish path yet), but it also
ships a **local** HTTP server (`studio/server.py`, bound to `127.0.0.1`) to start
analyses and serve source on demand. "Zero live backend" therefore holds for published
reports, not for the operator's own Studio session. Security controls for that server are
in `.security/threat-model.md` (T16–T20).

The legacy static viewer `web/` and its bundle projection (`engine/export/ui_export.py`,
`engine/export/enrich_bundles.py`) were removed after the Studio merge.
