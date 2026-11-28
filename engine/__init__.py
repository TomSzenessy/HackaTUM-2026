"""CHECK24 HackaTUM — Deterministic Codebase Architecture Analyzer & LLM Judge.

Layout (entry point: `python -m engine.run`):
    core/        config, .env settings, report contract (models), code model, DuckDB store (db)
    analysis/    stages 1-4 of the actual architecture: filters, parser, graph, git_forensics, roles
    languages/   one plugin per language (Java, TypeScript/JS, generic tree-sitter for 11 more)
    intended/    the intended architecture: rule sources, mapping, comparison, storage rows
    evaluation/  scoring, embeddings, LLM judge, cost
    history/     snapshot diff and AI evidence
    export/      report.json, web bundles and their enrichment
    tools/       stand-alone CLIs (pr_check, validate_history, stability, benchmark, ...)
Old flat names (`engine.parser`, `python -m engine.pr_check`) still work, see `engine._legacy`.
"""

from engine import _legacy

_legacy.install()

__version__ = "0.1.0"
