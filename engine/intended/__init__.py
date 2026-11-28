"""Intended architecture (#39): what the repository says its dependencies should be.

Three steps, each replaceable on its own:

1. actual graph: `engine.graph.build_dependency_graph(parsed_files)`, imports only
2. intended graph: `build_intended_graph(...)` from providers (`IntendedSource`) and metrics (`IntendedMetric`)
3. comparison: `compare_architectures(intended, actual)`, which checks every actual edge against the
   rules and fills the rule fields of `actual`

The intended graph is also mapped onto the actual modules (`mapping.map_rules_to_modules`), so it
shares its nodes with the actual module graph; comparing the two module graphs is left to the
consumers of the database (`intended_module_edges` next to `dependency_edges`).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from engine.graph import GraphAnalysis, build_dependency_graph
from engine.intended.build import build_intended_graph
from engine.intended.compare import ArchitectureComparison, EdgeViolation, compare_architectures
from engine.intended.mapping import map_rules_to_modules
from engine.intended.metrics import DEFAULT_METRICS, IntendedMetric
from engine.intended.model import FileFacts, IntendedArchitecture, IntendedContext, IntendedRule, Selector
from engine.intended.sources import (
    DEFAULT_SOURCES,
    DocumentationSource,
    IntendedSource,
    JavaArchUnitSource,
    LayerConventionSource,
    TypeScriptSource,
)
from engine.parser import ParsedFile


def analyze_architecture(
    repo_root: Path,
    parsed_files: list[ParsedFile],
    context: IntendedContext,
    sources: Sequence[IntendedSource] | None = None,
    metrics: Sequence[IntendedMetric] | None = None,
) -> tuple[GraphAnalysis, IntendedArchitecture, ArchitectureComparison]:
    """Actual graph, then intended graph (metrics see the actual graph), then their comparison."""
    actual = build_dependency_graph(parsed_files)
    intended = build_intended_graph(repo_root, parsed_files, context, sources=sources, metrics=metrics, actual=actual)
    return actual, intended, compare_architectures(intended, actual)


__all__ = [
    "DEFAULT_METRICS",
    "DEFAULT_SOURCES",
    "DocumentationSource",
    "ArchitectureComparison",
    "EdgeViolation",
    "FileFacts",
    "IntendedArchitecture",
    "IntendedContext",
    "IntendedMetric",
    "IntendedRule",
    "IntendedSource",
    "JavaArchUnitSource",
    "LayerConventionSource",
    "Selector",
    "TypeScriptSource",
    "analyze_architecture",
    "build_intended_graph",
    "compare_architectures",
    "map_rules_to_modules",
]
