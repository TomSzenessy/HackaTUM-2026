"""Dependency graph construction, Fan-In/Out, Tarjan SCC cycles, and layering/ArchUnit rules."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import networkx as nx

from engine.config import LAYER_RULES
from engine.parser import ArchUnitRule, ParsedFile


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


def _build_java_index(parsed_files: list[ParsedFile]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Build FQN -> rel_path and package -> [rel_path] indices for Java files."""
    fqn_to_file: dict[str, str] = {}
    pkg_to_files: dict[str, list[str]] = defaultdict(list)

    for pf in parsed_files:
        if pf.source.language != "java" or not pf.package_name:
            continue
        pkg = pf.package_name
        pkg_to_files[pkg].append(pf.source.rel_path)
        stem = PurePosixPath(pf.source.rel_path).stem
        fqn_to_file[f"{pkg}.{stem}"] = pf.source.rel_path
        for cls in pf.classes:
            fqn_to_file[f"{pkg}.{cls.name}"] = pf.source.rel_path

    return fqn_to_file, pkg_to_files


def _build_ts_index(parsed_files: list[ParsedFile]) -> dict[str, str]:
    """Build normalized path (without extension and /index) -> rel_path index for TS/TSX files."""
    index: dict[str, str] = {}
    for pf in parsed_files:
        if pf.source.language not in ("typescript", "tsx"):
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


def _check_layer_violation(src_layer: str, tgt_layer: str) -> str | None:
    for rule in LAYER_RULES:
        if src_layer == rule.forbidden_source and tgt_layer == rule.forbidden_target:
            return f"{rule.name}: {rule.description}"
    return None


def _check_archunit_violation(
    src_pkg: str | None,
    tgt_pkg: str | None,
    archunit_rules: list[ArchUnitRule],
) -> str | None:
    if not src_pkg or not tgt_pkg:
        return None
    for rule in archunit_rules:
        if (
            rule.forbidden_source_pkg
            and rule.forbidden_target_pkg
            and rule.forbidden_source_pkg in src_pkg
            and rule.forbidden_target_pkg in tgt_pkg
        ):
            return f"{rule.rule_name}: {rule.forbidden_source_pkg} must not depend on {rule.forbidden_target_pkg}"
    return None


def build_dependency_graph(
    parsed_files: list[ParsedFile],
    archunit_rules: list[ArchUnitRule] | None = None,
) -> GraphAnalysis:
    """Resolve imports into file & module DiGraphs, compute metrics, cycles, and rule violations."""
    archunit_rules = archunit_rules or []
    by_path: dict[str, ParsedFile] = {pf.source.rel_path: pf for pf in parsed_files}
    fqn_to_file, pkg_to_files = _build_java_index(parsed_files)
    ts_index = _build_ts_index(parsed_files)

    file_graph = nx.DiGraph()
    module_graph = nx.DiGraph()

    for pf in parsed_files:
        file_graph.add_node(pf.source.rel_path, module=pf.source.module, layer=pf.source.layer)
        if not module_graph.has_node(pf.source.module):
            module_graph.add_node(pf.source.module, language=pf.source.language)

    seen_file_edges: set[tuple[str, str]] = set()
    resolved_edges: list[ResolvedEdge] = []

    for pf in parsed_files:
        src_path = pf.source.rel_path
        src_mod = pf.source.module
        src_layer = pf.source.layer

        for imp in pf.imports:
            targets: list[str] = []
            if pf.source.language == "java":
                if imp.endswith(".*"):
                    pkg = imp[:-2]
                    # Cap wildcard expansion for determinism and to avoid exploding huge packages
                    targets = sorted(pkg_to_files.get(pkg, []))[:15]
                else:
                    exact = fqn_to_file.get(imp)
                    if exact:
                        targets = [exact]
                    else:
                        # Static member import: foo.bar.ClassName.MEMBER -> foo.bar.ClassName
                        parent_fqn = imp.rsplit(".", 1)[0] if "." in imp else ""
                        if parent_fqn in fqn_to_file:
                            targets = [fqn_to_file[parent_fqn]]
            else:
                resolved = _resolve_ts_import(src_path, imp, ts_index)
                if resolved:
                    targets = [resolved]

            imp_line = pf.import_lines.get(imp, 1)
            for tgt_path in targets:
                if tgt_path == src_path or (src_path, tgt_path) in seen_file_edges:
                    continue
                seen_file_edges.add((src_path, tgt_path))
                tgt_pf = by_path[tgt_path]
                tgt_mod = tgt_pf.source.module
                tgt_layer = tgt_pf.source.layer

                layer_rule = _check_layer_violation(src_layer, tgt_layer)
                arch_rule = _check_archunit_violation(
                    pf.package_name, tgt_pf.package_name, archunit_rules
                )
                is_layer_v = layer_rule is not None
                is_arch_v = arch_rule is not None
                edge_type = (
                    "archunit_violation"
                    if is_arch_v
                    else ("layer_violation" if is_layer_v else "import")
                )

                edge = ResolvedEdge(
                    source_file=src_path,
                    target_file=tgt_path,
                    source_module=src_mod,
                    target_module=tgt_mod,
                    edge_type=edge_type,
                    import_line=imp_line,
                    is_layer_violation=is_layer_v,
                    is_archunit_violation=is_arch_v,
                    rule_violated=arch_rule or layer_rule,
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

    layer_violations: list[ResolvedEdge] = []
    archunit_violations: list[ResolvedEdge] = []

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
        if edge.is_layer_violation:
            layer_violations.append(edge)
        if edge.is_archunit_violation:
            archunit_violations.append(edge)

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
        layer_violations=layer_violations,
        archunit_violations=archunit_violations,
    )
