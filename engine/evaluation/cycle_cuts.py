"""Module and file circles reported as the few imports to cut (#4): a greedy weighted feedback-arc set per circle."""

from __future__ import annotations

from collections import defaultdict

import networkx as nx

from engine.analysis.graph import GraphAnalysis
from engine.analysis.roles import allowed

MAX_CYCLE_CUTS = 5


def module_cycle_cuts(
    graph: GraphAnalysis, roles: dict[str, str]
) -> list[tuple[list[str], list[tuple[str, str, list]], int, int]]:
    """Per module SCC, the cheapest set of module edges whose removal makes the group acyclic (#4).

    Edges whose import originates in an application entry point (or generated/test code) are
    ignored: the composition root imports every module by design. The cut is a greedy weighted
    feedback-arc set: repeatedly remove the edge with the fewest imports among edges that still lie
    on a cycle, ties broken by module ids, until the group is acyclic. Only edges that remain
    necessary are kept (a later removal can make an earlier one redundant).
    """
    imports: dict[tuple[str, str], list] = defaultdict(list)
    for e in graph.edges:
        if e.source_module == e.target_module:
            continue
        if not allowed("cycle", roles.get(e.source_file, "logic")):
            continue
        imports[(e.source_module, e.target_module)].append(e)

    digraph = nx.DiGraph()
    for (a, b), edges in imports.items():
        digraph.add_edge(a, b, weight=len(edges))

    results = []
    sccs = sorted(
        (sorted(c) for c in nx.strongly_connected_components(digraph) if len(c) > 1),
        key=lambda c: (-len(c), c),
    )
    for scc in sccs:
        sub = digraph.subgraph(scc).copy()
        removed: list[tuple[str, str]] = []
        while True:
            cyclic = [c for c in nx.strongly_connected_components(sub) if len(c) > 1]
            if not cyclic:
                break
            on_cycle = [
                (a, b) for comp in cyclic for a, b in sub.subgraph(comp).edges()
            ]
            a, b = min(on_cycle, key=lambda ab: (sub.edges[ab]["weight"], ab))
            sub.remove_edge(a, b)
            removed.append((a, b))
        # Drop cuts that turned out unnecessary once later edges were removed.
        for edge in list(reversed(removed)):
            sub.add_edge(*edge, weight=len(imports[edge]))
            if any(len(c) > 1 for c in nx.strongly_connected_components(sub)):
                sub.remove_edge(*edge)
            else:
                removed.remove(edge)
        removed.sort(key=lambda ab: (len(imports[ab]), ab))
        cuts = [
            (a, b, sorted(imports[(a, b)], key=lambda e: (e.source_file, e.import_line)))
            for a, b in removed[:MAX_CYCLE_CUTS]
        ]
        total_imports = sum(len(imports[edge]) for edge in removed)
        results.append((scc, cuts, len(removed), total_imports))
    return results


def file_cycle_cuts(
    graph: GraphAnalysis, roles: dict[str, str]
) -> list[tuple[str, list[str], list, int, int]]:
    """Per intra-module file SCC, a minimal cut set of file import edges that breaks all cycles (#36).

    Mirrors `module_cycle_cuts`: ignores imports originating in entry points / generated code,
    repeatedly cuts the lowest-traffic cyclic edge (preferring edges pointing into lower fan-in
    targets, ties broken by path), then prunes any cut that became redundant via O(V+E) path check.
    Returns `(module_id, scc_files, cuts[:MAX_CYCLE_CUTS], total_cuts, total_cycle_edges)`.
    """
    by_mod: dict[str, list] = defaultdict(list)
    for e in graph.edges:
        if e.source_module != e.target_module:
            continue
        if not allowed("cycle", roles.get(e.source_file, "logic")):
            continue
        by_mod[e.source_module].append(e)

    results: list[tuple[str, list[str], list, int, int]] = []
    for mod in sorted(by_mod.keys()):
        mod_edges = by_mod[mod]
        edge_lookup: dict[tuple[str, str], object] = {}
        digraph = nx.DiGraph()
        for e in mod_edges:
            key = (e.source_file, e.target_file)
            if key in edge_lookup:
                continue
            edge_lookup[key] = e
            weight = graph.file_fan_in.get(e.target_file, 0) + graph.file_fan_out.get(e.source_file, 0)
            digraph.add_edge(e.source_file, e.target_file, weight=weight)

        sccs = sorted(
            (sorted(c) for c in nx.strongly_connected_components(digraph) if len(c) > 1),
            key=lambda c: (-len(c), c),
        )
        for scc in sccs:
            sub = digraph.subgraph(scc).copy()
            total_cycle_edges = sub.number_of_edges()
            removed: list[tuple[str, str]] = []
            while True:
                cyclic = [c for c in nx.strongly_connected_components(sub) if len(c) > 1]
                if not cyclic:
                    break
                on_cycle = [
                    (a, b) for comp in cyclic for a, b in sub.subgraph(comp).edges()
                ]
                a, b = min(on_cycle, key=lambda ab: (sub.edges[ab]["weight"], ab))
                sub.remove_edge(a, b)
                removed.append((a, b))
            # Prune any cut that turned out redundant once later edges were removed.
            for a, b in list(reversed(removed)):
                if nx.has_path(sub, b, a):
                    continue
                sub.add_edge(a, b, weight=digraph.edges[(a, b)]["weight"])
                removed.remove((a, b))
            removed.sort(key=lambda ab: (digraph.edges[ab]["weight"], ab))
            cuts = [edge_lookup[ab] for ab in removed[:MAX_CYCLE_CUTS]]
            results.append((mod, scc, cuts, len(removed), total_cycle_edges))
    results.sort(key=lambda item: (-len(item[1]), item[0], item[1][0]))
    return results
