"""Old flat module names (`engine.parser`, `python -m engine.pr_check`, ...) after the move into subpackages.

The engine used to keep every module directly in engine/. They now live in core/, analysis/,
evaluation/, history/, export/ and tools/. So that existing commands, scripts and imports keep
working without a forwarding file per module, this finder answers for the old names:

- `import engine.parser` / `from engine.parser import X` returns the *same* module object as
  `engine.analysis.parser` (no copy, so monkeypatching either name affects both);
- `python -m engine.pr_check` runs `engine/tools/pr_check.py` as `__main__`, exactly like
  `python -m engine.tools.pr_check`.

New code should import the new paths; this table only exists for compatibility.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys

MOVED: dict[str, str] = {
    # core: configuration, settings, report contract, code model, store
    "config": "core.config", "envfile": "core.envfile", "models": "core.models", "db": "core.db",
    # analysis: stages 1-4 of the actual architecture
    "filters": "analysis.filters", "parser": "analysis.parser", "graph": "analysis.graph",
    "git_forensics": "analysis.git_forensics", "roles": "analysis.roles",
    # evaluation: scoring, embeddings, LLM judge
    "scoring": "evaluation.scoring", "embeddings": "evaluation.embeddings", "judge": "evaluation.judge",
    "cost": "evaluation.cost",
    # history: snapshot diff, AI evidence
    "diff": "history.diff", "ai_evidence": "history.ai_evidence",
    # export: report.json, web bundles
    "exporter": "export.exporter", "ui_export": "export.ui_export", "enrich_bundles": "export.enrich_bundles",
    # tools: stand-alone CLIs
    "pr_check": "tools.pr_check", "validate_history": "tools.validate_history", "stability": "tools.stability",
    "benchmark": "tools.benchmark", "rule_rediscovery": "tools.rule_rediscovery",
    "embeddings_cli": "tools.embeddings_cli", "embedding_lab": "tools.embedding_lab",
}


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, target: str) -> None:
        self.target = target

    def create_module(self, spec):  # the alias *is* the target module
        return importlib.import_module(self.target)

    def exec_module(self, module) -> None:  # already executed by import_module
        sys.modules[self.target] = module

    def get_code(self, fullname: str):  # used by `python -m engine.<old name>`
        return importlib.util.find_spec(self.target).loader.get_code(self.target)


class _LegacyFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path=None, target=None):
        prefix, _, name = fullname.partition(".")
        if prefix != "engine" or name not in MOVED:
            return None
        new = f"engine.{MOVED[name]}"
        real = importlib.util.find_spec(new)
        spec = importlib.util.spec_from_loader(fullname, _AliasLoader(new), origin=real.origin if real else None)
        return spec


def install() -> None:
    if not any(isinstance(f, _LegacyFinder) for f in sys.meta_path):
        sys.meta_path.append(_LegacyFinder())
