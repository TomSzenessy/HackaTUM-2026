"""Rows for the intended-architecture tables of `engine.core.db.AnalysisDB` (#39).

Pure functions from the intended architecture and the per-edge rule check to DuckDB rows, so
the pipeline only inserts them and tests can check them without a database.
"""

from __future__ import annotations

import json

from engine.intended.compare import ArchitectureComparison
from engine.intended.mapping import ModuleResolver
from engine.intended.model import IntendedArchitecture


def edge_rule_names(comparison: ArchitectureComparison) -> dict[tuple[str, str], tuple[str | None, str | None]]:
    """(source_file, target_file) -> (broken declared rule name, broken convention rule name)."""
    return {
        (v.edge.source_file, v.edge.target_file): (
            v.declared.name if v.declared else None,
            v.convention.name if v.convention else None,
        )
        for v in comparison.violations
    }


def intended_rule_rows(snapshot: str, intended: IntendedArchitecture) -> list[tuple]:
    resolver = ModuleResolver(intended.files)
    rows = []
    for r in intended.rules:
        sources, targets, _ = resolver.resolve(r) if r.active else (set(), set(), "")
        rows.append(
            (
                snapshot,
                r.name,
                r.kind,
                r.provider,
                r.declared,
                r.active,
                r.enforced,
                r.source.label(),
                r.target.label(),
                json.dumps(list(r.allowed_subpackages)),
                json.dumps([e.label() for e in r.exceptions]),
                json.dumps(sorted(sources)),
                json.dumps(sorted(targets)),
                r.file,
                r.line,
                r.message,
            )
        )
    return rows


def intended_module_edge_rows(snapshot: str, intended: IntendedArchitecture) -> list[tuple]:
    graph = intended.resolved_module_graph
    return [
        (snapshot, src, tgt, data["constraint"], json.dumps(data["rules"]))
        for src, tgt, data in sorted(graph.edges(data=True), key=lambda e: (e[0], e[1]))
    ]
