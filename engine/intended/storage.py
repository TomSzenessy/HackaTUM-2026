"""Rows for the intended-architecture tables of `engine.db.AnalysisDB` (#39).

Pure functions from the intended graph and its comparison to DuckDB rows, so the pipeline
only inserts them and tests can check them without a database.
"""

from __future__ import annotations

import json

from engine.intended.compare import ArchitectureComparison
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
    modules = intended.selector_modules
    rows = []
    for r in intended.rules:
        if r.kind == "allowed_only":
            target_mods = modules.get(r.target.label(), [])
            source_mods = sorted(
                {
                    f.module
                    for f in intended.files.values()
                    if f.module and r.source.matches(f) and not r.target.matches(f)
                }
            ) if r.active else []
        else:
            source_mods = modules.get(r.source.label(), []) if r.active else []
            target_mods = modules.get(r.target.label(), []) if r.active else []
        rows.append(
            (
                snapshot,
                r.name,
                r.kind,
                r.provider,
                r.declared,
                r.active,
                r.source.label(),
                r.target.label(),
                json.dumps(list(r.allowed_subpackages)),
                json.dumps(source_mods),
                json.dumps(target_mods if r.active else []),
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


def comparison_rows(snapshot: str, comparison: ArchitectureComparison) -> list[tuple]:
    return [
        (
            snapshot,
            m.source_module,
            m.target_module,
            m.actual_edges,
            m.violating_edges,
            m.intended_constraint,
            json.dumps(list(m.rules)),
            m.status,
            m.bypasses_api,
        )
        for m in comparison.module_edges
    ]


def module_conformance_rows(
    snapshot: str, intended: IntendedArchitecture, comparison: ArchitectureComparison
) -> list[tuple]:
    nodes = intended.resolved_module_graph.nodes
    return [
        (
            snapshot,
            m.module,
            m.constrained,
            m.internal_violations,
            m.outgoing_violations,
            m.incoming_violations,
            json.dumps(nodes[m.module]["internal_rules"] if m.module in nodes else []),
        )
        for m in comparison.modules
    ]
