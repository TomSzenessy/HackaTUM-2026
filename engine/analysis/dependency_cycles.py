"""Export one deterministic import-backed cycle per strongly connected component."""

from collections import deque
from hashlib import sha256
import json

import networkx as nx

from engine.analysis.graph import GraphAnalysis, ResolvedEdge, runtime_graphs
from engine.core.models import DependencyCycle, DependencyCycleHop, DependencyCycles, GraphLevel


def _example_cycle(graph: nx.DiGraph, members: list[str]) -> list[str]:
    start = members[0]
    member_set = set(members)
    parents = {start: start}
    pending = deque([start])
    while pending:
        node = pending.popleft()
        for target in sorted(graph.successors(node)):
            if target == start:
                cycle = [start, node]
                while node != start:
                    node = parents[node]
                    cycle.append(node)
                return list(reversed(cycle))
            if target in member_set and target not in parents:
                parents[target] = node
                pending.append(target)
    raise ValueError("Strongly connected component has no cycle")


def _groups(
    graph: nx.DiGraph,
    components: list[list[str]],
    evidence: dict[tuple[str, str], ResolvedEdge],
    level: GraphLevel,
    exceptions: set[str],
) -> list[DependencyCycle]:
    groups = []
    for component in components:
        members = sorted(component)
        digest = sha256(json.dumps(members, ensure_ascii=False).encode()).hexdigest()
        cycle_id = f"{level}:{digest}"
        path = _example_cycle(graph, members)
        hops = []
        for source, target in zip(path, path[1:]):
            edge = evidence[source, target]
            hops.append(DependencyCycleHop(
                source=source, target=target, source_file=edge.source_file,
                target_file=edge.target_file, line=edge.import_line,
            ))
        groups.append(DependencyCycle(
            id=cycle_id, members=members, example=hops, excepted=cycle_id in exceptions,
        ))
    return sorted(groups, key=lambda group: (-len(group.members), group.members))


def build_dependency_cycles(graph: GraphAnalysis, exceptions: set[str]) -> DependencyCycles:
    file_evidence = {}
    module_evidence = {}
    runtime = [edge for edge in graph.edges if not edge.type_only]      # a type-only import is never a hop of a circle
    for edge in sorted(runtime, key=lambda edge: (edge.source_file, edge.target_file, edge.import_line)):
        file_evidence.setdefault((edge.source_file, edge.target_file), edge)
        if edge.source_module != edge.target_module:
            module_evidence.setdefault((edge.source_module, edge.target_module), edge)
    runtime_files, runtime_modules = runtime_graphs(runtime)
    files = _groups(runtime_files, graph.file_cycles, file_evidence, "file", exceptions)
    modules = _groups(runtime_modules, graph.module_cycles, module_evidence, "module", exceptions)
    return DependencyCycles(
        file_cycles=files,
        module_cycles=modules,
        self_imports=graph.self_imports,
        unresolved_imports=graph.unresolved_imports,
        unmatched_exceptions=sorted(exceptions - {group.id for group in files + modules}),
    )
