"""Actual dependency graph: import resolution, Fan-In/Out, Tarjan SCC cycles (rules: engine/intended, #39)."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import networkx as nx

from engine.parser import ParsedFile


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


def _build_ts_index(parsed_files: list[ParsedFile]) -> dict[str, str]:
    """Build normalized path (without extension and /index) -> rel_path index for TS/TSX files."""
    index: dict[str, str] = {}
    for pf in parsed_files:
        if pf.source.language not in ("typescript", "tsx", "javascript"):
            continue
        rel = pf.source.rel_path
        p = PurePosixPath(rel)
        no_ext = rel[: -len(p.suffix)]
        index[rel] = rel
        index[no_ext] = rel
        if p.stem == "index":
            parent = p.parent.as_posix()
            if parent != ".":
                index[parent] = rel
    return index


def _resolve_ts_import(source_rel: str, spec: str, ts_index: dict[str, str]) -> str | None:
    """Resolve relative or aliased TS/TSX import specifier to a repo-relative file path."""
    if spec.startswith("."):
        parent = PurePosixPath(source_rel).parent
        # Normalize .. segments manually on POSIX path
        parts = list(parent.parts) + list(PurePosixPath(spec).parts)
        norm: list[str] = []
        for part in parts:
            if part in ("", "."):
                continue
            if part == "..":
                if norm:
                    norm.pop()
            else:
                norm.append(part)
        candidate = "/".join(norm)
        return ts_index.get(candidate)

    # Common aliases: app/..., @/..., src/...
    for prefix, replacement in (
        ("app/", "src/main/webapp/app/"),
        ("@/", "src/"),
    ):
        if spec.startswith(prefix):
            candidate = replacement + spec[len(prefix) :]
            if candidate in ts_index:
                return ts_index[candidate]
    if spec in ts_index:
        return ts_index[spec]
    return None


def _read_jsonc(path: Path) -> dict:
    """tsconfig/package.json reader tolerant of // and /* */ comments and trailing commas."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


@dataclass
class TsWorkspace:
    """Workspace package names and tsconfig path aliases discovered next to the parsed files (#15)."""

    packages: dict[str, str] = field(default_factory=dict)  # "@calcom/lib" -> "packages/lib"
    aliases: dict[str, list[tuple[str, list[str]]]] = field(default_factory=dict)  # root -> [(prefix, [targets])]
    roots: list[str] = field(default_factory=list)  # package roots, longest first


def build_ts_workspace(parsed_files: list[ParsedFile]) -> TsWorkspace:
    ws = TsWorkspace()
    ts_files = [pf for pf in parsed_files if pf.source.language in ("typescript", "tsx", "javascript")]
    if not ts_files:
        return ws
    first = ts_files[0].source
    repo_root = Path(str(first.abs_path)[: -len(first.rel_path)])
    seen: set[str] = set()
    for pf in ts_files:
        parts = pf.source.rel_path.split("/")[:-1]
        for i in range(len(parts), -1, -1):
            rel_dir = "/".join(parts[:i])
            if rel_dir in seen:
                break
            seen.add(rel_dir)
            directory = repo_root / rel_dir if rel_dir else repo_root
            pkg = directory / "package.json"
            if pkg.is_file():
                name = _read_jsonc(pkg).get("name")
                if isinstance(name, str) and name and rel_dir:
                    ws.packages.setdefault(name, rel_dir)
                ws.roots.append(rel_dir)
            tsconfig = directory / "tsconfig.json"
            if tsconfig.is_file():
                options = _read_jsonc(tsconfig).get("compilerOptions") or {}
                base = str(options.get("baseUrl") or ".")
                paths = options.get("paths") or {}
                entries = []
                for alias, targets in sorted(paths.items()):
                    if not isinstance(targets, list):
                        continue
                    prefix = alias[:-1] if alias.endswith("*") else alias
                    resolved = []
                    for target in targets:
                        if not isinstance(target, str):
                            continue
                        target = target[:-1] if target.endswith("*") else target
                        joined = PurePosixPath(rel_dir or ".", base, target).as_posix()
                        resolved.append(_normalise(joined))
                    if prefix and resolved:
                        entries.append((prefix, resolved))
                if entries:
                    ws.aliases[rel_dir] = sorted(entries, key=lambda e: -len(e[0]))
    ws.roots.sort(key=lambda r: -len(r))
    return ws


def _normalise(path: str) -> str:
    norm: list[str] = []
    for part in PurePosixPath(path).parts:
        if part in ("", "."):
            continue
        if part == "..":
            if norm:
                norm.pop()
        else:
            norm.append(part)
    return "/".join(norm)


def _lookup(candidate: str, ts_index: dict[str, str]) -> str | None:
    candidate = _normalise(candidate).rstrip("/")
    for c in (candidate, f"{candidate}/index", f"{candidate}/src/index", f"src/{candidate}" if candidate else ""):
        if c and c in ts_index:
            return ts_index[c]
    return None


def resolve_ts_workspace_import(source_rel: str, spec: str, ts_index: dict[str, str], ws: TsWorkspace) -> str | None:
    """Resolve tsconfig `paths` aliases (nearest tsconfig wins) and workspace package imports (#15)."""
    for root in ws.roots:
        if root and not source_rel.startswith(root + "/"):
            continue
        for prefix, targets in ws.aliases.get(root, []):
            if spec == prefix.rstrip("/") or spec.startswith(prefix):
                rest = spec[len(prefix):] if spec.startswith(prefix) else ""
                for target in targets:
                    hit = _lookup(f"{target}/{rest}" if rest else target, ts_index)
                    if hit:
                        return hit
        if root in ws.aliases:
            break
    best = None
    for name, directory in ws.packages.items():
        if spec == name or spec.startswith(name + "/"):
            if best is None or len(name) > len(best[0]):
                best = (name, directory)
    if best:
        rest = spec[len(best[0]):].lstrip("/")
        directory = best[1]
        for candidate in ((f"{directory}/{rest}", f"{directory}/src/{rest}") if rest else (directory, f"{directory}/src")):
            hit = _lookup(candidate, ts_index)
            if hit:
                return hit
    return None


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
    resolvers = {}  # one per language plugin, each indexing the parsed files once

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
            for tgt_path in imp.targets:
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

    # Tarjan Strongly Connected Components for circular dependencies
    file_cycles = sorted(
        [sorted(scc) for scc in nx.strongly_connected_components(file_graph) if len(scc) >= 2],
        key=lambda c: (-len(c), c[0]),
    )
    module_cycles = sorted(
        [sorted(scc) for scc in nx.strongly_connected_components(module_graph) if len(scc) >= 2],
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
        if in_file_scc or in_mod_scc:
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
    )
