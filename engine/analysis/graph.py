"""Actual dependency graph: import resolution, Fan-In/Out, Tarjan SCC cycles (rules: engine/intended, #39)."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

import networkx as nx

from engine.core.code import ParsedFile
from engine.core.models import ImportSite


@dataclass
class ResolvedEdge:
    source_file: str
    target_file: str
    source_module: str
    target_module: str
    edge_type: str  # "import" | "cochange" | "layer_violation" | "archunit_violation"
    import_line: int = 1
    is_cycle: bool = False
    is_layer_violation: bool = False
    is_archunit_violation: bool = False
    rule_violated: str | None = None
    type_only: bool = False  # every import behind it exists only for the type checker: no runtime dependency


@dataclass
class GraphAnalysis:
    file_graph: nx.DiGraph
    module_graph: nx.DiGraph
    edges: list[ResolvedEdge]
    file_fan_in: dict[str, int]
    file_fan_out: dict[str, int]
    module_fan_in: dict[str, int]
    module_fan_out: dict[str, int]
    file_cycles: list[list[str]]  # SCCs with size >= 2
    module_cycles: list[list[str]]  # SCCs with size >= 2
    files_in_cycle: set[str]
    modules_in_cycle: set[str]
    layer_violations: list[ResolvedEdge] = field(default_factory=list)
    archunit_violations: list[ResolvedEdge] = field(default_factory=list)
    # {language: {"internal": n, "resolved": m}}: imports that point into the repo, and how many resolved (#15)
    import_resolution: dict[str, dict[str, int]] = field(default_factory=dict)
    layered_convention: bool = True
    has_declared_rules: bool = False
    unresolved_imports: list[ImportSite] = field(default_factory=list)
    self_imports: list[ImportSite] = field(default_factory=list)
    external_import_count: int = 0


CORE_LAYERS: tuple[str, ...] = ("web", "service", "repository", "domain")


def has_layered_convention(parsed_files: list[ParsedFile]) -> bool:
    """Return True when the repository follows a classic layered folder convention (#36).

    Small repos (< 50 files, e.g. unit fixtures) qualify when at least 2 core layers exist.
    Larger repos must populate all 4 core layers (web, service, repository, domain), each
    with at least max(3, 1% of files), so projects whose top-level build units happen to be
    named `model/` or `services/` (like Keycloak) do not trigger false layering violations.
    """
    counts = Counter(pf.source.layer for pf in parsed_files)
    if len(parsed_files) < 50:
        return sum(1 for layer in CORE_LAYERS if counts[layer] > 0) >= 2
    threshold = max(3, int(len(parsed_files) * 0.01))
    return all(counts[layer] >= threshold for layer in CORE_LAYERS)


def runtime_graphs(edges: list[ResolvedEdge]) -> tuple[nx.DiGraph, nx.DiGraph]:
    """File and module graphs of the imports the program runs (type-only imports left out): what circles are made of."""
    files, modules = nx.DiGraph(), nx.DiGraph()
    for edge in edges:
        if edge.type_only:
            continue
        files.add_edge(edge.source_file, edge.target_file)
        if edge.source_module != edge.target_module:
            modules.add_edge(edge.source_module, edge.target_module)
    return files, modules


def build_dependency_graph(parsed_files: list[ParsedFile]) -> GraphAnalysis:
    """Resolve imports into file & module DiGraphs and compute Fan-In/Out and cycles.

    Edges come back as plain imports; `engine.intended.compare_architectures` sets the rule
    fields (`is_layer_violation`, `is_archunit_violation`, `rule_violated`, `edge_type`).
    """
    from engine.languages import plugin_for

    by_path: dict[str, ParsedFile] = {pf.source.rel_path: pf for pf in parsed_files}

    file_graph = nx.DiGraph()
    module_graph = nx.DiGraph()

    for pf in parsed_files:
        file_graph.add_node(pf.source.rel_path, module=pf.source.module, layer=pf.source.layer)
        if not module_graph.has_node(pf.source.module):
            module_graph.add_node(pf.source.module, language=pf.source.language)

    seen_file_edges: set[tuple[str, str]] = set()
    resolved_edges: list[ResolvedEdge] = []
    coverage: dict[str, dict[str, int]] = defaultdict(lambda: {"internal": 0, "resolved": 0})
    unresolved_imports: set[tuple[str, int]] = set()
    self_imports: set[tuple[str, int]] = set()
    resolvers = {}  # one per language plugin, each indexing the parsed files once

    external_import_count = 0
    runtime_pairs: set[tuple[str, str]] = set()  # pairs with at least one import the program runs
    for pf in parsed_files:
        src_path = pf.source.rel_path
        src_mod = pf.source.module
        plugin = plugin_for(pf.source.language)
        if plugin.name not in resolvers:
            resolvers[plugin.name] = plugin.resolver(parsed_files)

        for imp in resolvers[plugin.name].resolve(pf):
            if imp.internal:
                coverage[plugin.coverage_key]["internal"] += 1
                coverage[plugin.coverage_key]["resolved"] += 1 if imp.targets else 0
                if not imp.targets:
                    unresolved_imports.add((src_path, imp.line))
            else:
                external_import_count += 1
            if src_path in imp.targets:
                self_imports.add((src_path, imp.line))
            for tgt_path in imp.targets:
                if tgt_path != src_path and imp.line not in pf.type_only_lines:
                    runtime_pairs.add((src_path, tgt_path))
                if tgt_path == src_path or (src_path, tgt_path) in seen_file_edges or tgt_path not in by_path:
                    continue
                seen_file_edges.add((src_path, tgt_path))
                tgt_pf = by_path[tgt_path]
                tgt_mod = tgt_pf.source.module

                edge = ResolvedEdge(
                    source_file=src_path,
                    target_file=tgt_path,
                    source_module=src_mod,
                    target_module=tgt_mod,
                    edge_type="import",
                    import_line=imp.line,
                )
                resolved_edges.append(edge)
                file_graph.add_edge(src_path, tgt_path, edge=edge)

                if src_mod != tgt_mod:
                    if module_graph.has_edge(src_mod, tgt_mod):
                        module_graph[src_mod][tgt_mod]["weight"] += 1
                    else:
                        module_graph.add_edge(src_mod, tgt_mod, weight=1)

    for edge in resolved_edges:
        edge.type_only = (edge.source_file, edge.target_file) not in runtime_pairs

    # Tarjan Strongly Connected Components for circular dependencies. Type-only imports stay in both graphs
    # (they are coupling), but a circle needs imports the program runs: `runtime_graphs` leaves them out.
    runtime_files, runtime_modules = runtime_graphs(resolved_edges)
    file_cycles = sorted(
        [sorted(scc) for scc in nx.strongly_connected_components(runtime_files) if len(scc) >= 2],
        key=lambda c: (-len(c), c[0]),
    )
    module_cycles = sorted(
        [sorted(scc) for scc in nx.strongly_connected_components(runtime_modules) if len(scc) >= 2],
        key=lambda c: (-len(c), c[0]),
    )

    files_in_cycle: set[str] = {f for scc in file_cycles for f in scc}
    modules_in_cycle: set[str] = {m for scc in module_cycles for m in scc}

    # Build lookup of SCC membership so we only flag edges *inside* the same SCC
    file_scc_id: dict[str, int] = {
        f: idx for idx, scc in enumerate(file_cycles) for f in scc
    }
    module_scc_id: dict[str, int] = {
        m: idx for idx, scc in enumerate(module_cycles) for m in scc
    }

    for edge in resolved_edges:
        in_file_scc = (
            edge.source_file in file_scc_id
            and file_scc_id[edge.source_file] == file_scc_id.get(edge.target_file)
        )
        in_mod_scc = (
            edge.source_module != edge.target_module
            and edge.source_module in module_scc_id
            and module_scc_id[edge.source_module] == module_scc_id.get(edge.target_module)
        )
        if (in_file_scc or in_mod_scc) and not edge.type_only:
            edge.is_cycle = True

    file_fan_in = {n: int(file_graph.in_degree(n)) for n in file_graph.nodes}
    file_fan_out = {n: int(file_graph.out_degree(n)) for n in file_graph.nodes}
    module_fan_in = {n: int(module_graph.in_degree(n)) for n in module_graph.nodes}
    module_fan_out = {n: int(module_graph.out_degree(n)) for n in module_graph.nodes}

    return GraphAnalysis(
        file_graph=file_graph,
        module_graph=module_graph,
        edges=resolved_edges,
        file_fan_in=file_fan_in,
        file_fan_out=file_fan_out,
        module_fan_in=module_fan_in,
        module_fan_out=module_fan_out,
        file_cycles=file_cycles,
        module_cycles=module_cycles,
        files_in_cycle=files_in_cycle,
        modules_in_cycle=modules_in_cycle,
        import_resolution={k: dict(v) for k, v in sorted(coverage.items())},
        layered_convention=has_layered_convention(parsed_files),
        unresolved_imports=[ImportSite(file=path, line=line) for path, line in sorted(unresolved_imports)],
        self_imports=[ImportSite(file=path, line=line) for path, line in sorted(self_imports)],
        external_import_count=external_import_count,
    )
