"""Potential change reach on the full static file graph."""

from collections import deque

import networkx as nx

from engine.core.models import ChangeReach, DependentPath, FileChangeReach


def _path_to(file: str, origin: str, parents: dict[str, str]) -> DependentPath:
    path = [file]
    while path[-1] != origin:
        path.append(parents[path[-1]])
    path.reverse()
    return DependentPath(file=file, distance=len(path) - 1, path=path)


def build_change_reach(
    graph: nx.DiGraph,
    snapshot: str,
    commit_sha: str,
    path_limit: int,
    *,
    import_resolution: dict[str, dict[str, int]] | None = None,
    external_import_count: int = 0,
) -> ChangeReach:
    if path_limit < 0:
        raise ValueError("path_limit must be >= 0")
    denominator = max(0, len(graph) - 1)
    predecessors = {path: sorted(parent for parent in graph.predecessors(path) if parent != path)
                    for path in graph}
    files = {}
    for origin in sorted(graph):
        parents = {origin: origin}
        pending = deque([origin])
        examples = []
        components = set()
        while pending:
            current = pending.popleft()
            for dependent in predecessors[current]:
                if dependent in parents:
                    continue
                parents[dependent] = current
                pending.append(dependent)
                module = graph.nodes[dependent].get("module")
                if module is not None:
                    components.add(module)
                if len(examples) < path_limit:
                    examples.append(_path_to(dependent, origin, parents))

        count = len(parents) - 1
        files[origin] = FileChangeReach(
            direct_dependents=predecessors[origin],
            dependent_count=count,
            blast_ratio=count / denominator if denominator else 0.0,
            affected_components=sorted(components),
            paths=examples,
            paths_truncated=count > len(examples),
        )
    return ChangeReach(
        snapshot=snapshot, commit_sha=commit_sha, denominator=denominator, path_limit=path_limit,
        import_resolution=import_resolution or {}, external_import_count=external_import_count,
        files=files,
    )
