"""Build the intended architecture graph from providers and metrics (#39)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import networkx as nx

from engine.analysis.graph import has_layered_convention
from engine.intended.mapping import map_rules_to_modules
from engine.intended.metrics import DEFAULT_METRICS, IntendedMetric
from engine.intended.model import FileFacts, IntendedArchitecture, IntendedContext, IntendedRule
from engine.intended.sources import DEFAULT_SOURCES, IntendedSource
from engine.core.code import ParsedFile

if TYPE_CHECKING:
    from engine.analysis.graph import GraphAnalysis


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
        if not rule.active:
            continue
        for src, tgt, constraint in rule.edges():
            for node in (src, tgt):
                if not graph.has_node(node):
                    graph.add_node(node, metrics={})
            if graph.has_edge(src, tgt):
                edge = graph[src][tgt]
                edge["rules"].append(rule.name)
                if constraint == "forbidden":
                    edge["constraint"] = constraint
            else:
                graph.add_edge(src, tgt, constraint=constraint, rules=[rule.name], metrics={})

    files = {pf.source.rel_path: FileFacts.of(pf) for pf in parsed_files}
    resolved, selector_modules = map_rules_to_modules(rules, files)
    intended = IntendedArchitecture(
        module_graph=graph,
        rules=rules,
        providers_used=used,
        layered_convention=has_layered_convention(parsed_files),
        has_declared_rules=any(r.declared and r.enforced for r in rules),
        files=files,
        resolved_module_graph=resolved,
        selector_modules=selector_modules,
    )
    for metric in DEFAULT_METRICS if metrics is None else metrics:
        for key, value in sorted(metric.compute(intended, parsed_files, actual).items(), key=lambda kv: str(kv[0])):
            _write_metric(intended, key, metric.name, float(value))
    return intended


def _write_metric(intended: IntendedArchitecture, key: tuple[str, str] | str, name: str, value: float) -> None:
    """A key names a selector-graph edge/node first, else a resolved (actual-module) edge/node."""
    for graph in (intended.module_graph, intended.resolved_module_graph):
        if isinstance(key, tuple):
            if graph.has_edge(*key):
                graph.edges[key]["metrics"][name] = value
                return
        elif graph.has_node(key):
            graph.nodes[key]["metrics"][name] = value
            return
