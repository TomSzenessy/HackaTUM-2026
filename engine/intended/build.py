"""Build the intended architecture graph from providers and metrics (#39)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import networkx as nx

from engine.graph import has_layered_convention
from engine.intended.metrics import DEFAULT_METRICS, IntendedMetric
from engine.intended.model import FileFacts, IntendedArchitecture, IntendedContext, IntendedRule
from engine.intended.sources import DEFAULT_SOURCES, IntendedSource
from engine.parser import ParsedFile

if TYPE_CHECKING:
    from engine.graph import GraphAnalysis


def build_intended_graph(
    repo_root: Path,
    parsed_files: list[ParsedFile],
    context: IntendedContext,
    sources: Sequence[IntendedSource] | None = None,
    metrics: Sequence[IntendedMetric] | None = None,
    actual: GraphAnalysis | None = None,
) -> IntendedArchitecture:
    """Collect every applicable provider's rules, in provider order, into one intended graph.

    `sources`/`metrics` replace the defaults (`DEFAULT_SOURCES`, `DEFAULT_METRICS`) when given.
    Metrics run last and see `actual` only when it is passed (see `IntendedMetric`).
    """
    rules: list[IntendedRule] = []
    used: list[str] = []
    for source in DEFAULT_SOURCES if sources is None else sources:
        if source.applies(repo_root, parsed_files):
            used.append(source.name)
            rules.extend(source.extract(repo_root, parsed_files, context))

    graph = nx.DiGraph()
    for rule in rules:
        for src, tgt, constraint in rule.edges():
            for node in (src, tgt):
                if not graph.has_node(node):
                    graph.add_node(node, metrics={})
            if graph.has_edge(src, tgt):
                graph[src][tgt]["rules"].append(rule.name)
            else:
                graph.add_edge(src, tgt, constraint=constraint, rules=[rule.name], metrics={})

    intended = IntendedArchitecture(
        module_graph=graph,
        rules=rules,
        providers_used=used,
        layered_convention=has_layered_convention(parsed_files),
        has_declared_rules=any(r.declared for r in rules),
        files={pf.source.rel_path: FileFacts.of(pf) for pf in parsed_files},
    )
    for metric in DEFAULT_METRICS if metrics is None else metrics:
        for key, value in sorted(metric.compute(intended, parsed_files, actual).items(), key=lambda kv: str(kv[0])):
            if isinstance(key, tuple):
                if graph.has_edge(*key):
                    graph.edges[key]["metrics"][metric.name] = float(value)
            elif graph.has_node(key):
                graph.nodes[key]["metrics"][metric.name] = float(value)
    return intended
