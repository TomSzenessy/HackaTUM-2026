"""Deterministic scoring (Score = Severity * Reach * Churn), Top 10 selection, and health scores."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from engine.core.config import (
    HOTSPOT_MIN_FILE_COMPLEXITY,
    HOTSPOT_MIN_LCOM,
    HOTSPOT_MIN_METHOD_COMPLEXITY,
    SEVERITY_WEIGHTS,
)
from engine.analysis.git_forensics import GitForensics
from engine.analysis.graph import GraphAnalysis
from engine.core.models import (
    ArchitectureGraph,
    EvidenceRef,
    FileNode,
    FindingCategory,
    GraphEdge,
    HealthScores,
    ModuleNode,
    ScoreBreakdown,
    SeverityLevel,
)
import networkx as nx

from engine.core.code import ParsedFile
from engine.analysis.roles import allowed, classify_roles


@dataclass
class DeterministicFinding:
    id: str
    category: FindingCategory
    severity: SeverityLevel
    title: str
    score: float
    score_breakdown: ScoreBreakdown
    deterministic_facts: list[str]
    affected_nodes: list[str]
    affected_edges: list[str]
    evidence_refs: list[EvidenceRef]
    default_diagnosis: str
    default_fix: str


def _severity_label(score: float, category: FindingCategory) -> SeverityLevel:
    if category in ("cycle", "layer_violation") and score >= 120:
        return "critical"
    if score >= 80:
        return "high"
    if score >= 30:
        return "medium"
    return "low"


def build_architecture_graph(
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
    git_data: GitForensics,
) -> ArchitectureGraph:
    """Convert internal graph analysis + git forensics into the report.json ArchitectureGraph."""
    by_module: dict[str, list[ParsedFile]] = defaultdict(list)
    for pf in parsed_files:
        by_module[pf.source.module].append(pf)

    # Count violations per file and per module
    file_violations: dict[str, int] = defaultdict(int)
    module_violations: dict[str, int] = defaultdict(int)
    for e in graph.edges:
        if e.is_layer_violation or e.is_archunit_violation:
            file_violations[e.source_file] += 1
            module_violations[e.source_module] += 1

    file_nodes: list[FileNode] = []
    for pf in parsed_files:
        rel = pf.source.rel_path
        file_nodes.append(
            FileNode(
                id=rel,
                label=PurePosixPath(rel).name,
                module=pf.source.module,
                layer=pf.source.layer,
                language=pf.source.language,
                loc=pf.loc,
                class_count=len(pf.classes),
                method_count=len(pf.methods),
                lcom=round(pf.lcom, 4),
                fan_in=graph.file_fan_in.get(rel, 0),
                fan_out=graph.file_fan_out.get(rel, 0),
                churn=git_data.file_churn.get(rel, 0),
                in_cycle=rel in graph.files_in_cycle,
                violation_count=file_violations.get(rel, 0),
            )
        )

    module_nodes: list[ModuleNode] = []
    for mod_id in sorted(by_module.keys()):
        mod_files = by_module[mod_id]
        # Dominant layer & language in module
        layer_counts: dict[str, int] = defaultdict(int)
        lang_counts: dict[str, int] = defaultdict(int)
        for pf in mod_files:
            layer_counts[pf.source.layer] += 1
            lang_counts[pf.source.language] += 1
        dominant_layer = max(layer_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
        dominant_lang = max(lang_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]

        total_loc = sum(pf.loc for pf in mod_files)
        avg_lcom = round(sum(pf.lcom for pf in mod_files) / max(1, len(mod_files)), 4)
        total_churn = sum(git_data.file_churn.get(pf.source.rel_path, 0) for pf in mod_files)
        in_cycle = mod_id in graph.modules_in_cycle
        v_count = module_violations.get(mod_id, 0)

        # Simple deterministic module health [0..100]
        penalty = (
            (18.0 if in_cycle else 0.0)
            + min(25.0, v_count * 6.0)
            + min(20.0, avg_lcom * 25.0)
            + min(15.0, graph.module_fan_out.get(mod_id, 0) * 1.5)
        )
        m_health = round(max(10.0, 100.0 - penalty), 1)

        module_nodes.append(
            ModuleNode(
                id=mod_id,
                label=mod_id.split(":", 1)[-1],
                layer=dominant_layer,
                language=dominant_lang,
                file_count=len(mod_files),
                loc=total_loc,
                fan_in=graph.module_fan_in.get(mod_id, 0),
                fan_out=graph.module_fan_out.get(mod_id, 0),
                avg_lcom=avg_lcom,
                churn=total_churn,
                in_cycle=in_cycle,
                violation_count=v_count,
                health_score=m_health,
            )
        )

    # Aggregate module-level edges
    mod_edge_agg: dict[tuple[str, str], dict] = {}
    for e in graph.edges:
        if e.source_module == e.target_module:
            continue
        key = (e.source_module, e.target_module)
        if key not in mod_edge_agg:
            mod_edge_agg[key] = {
                "weight": 0,
                "is_cycle": False,
                "is_violation": False,
                "is_archunit": False,
                "rule": None,
            }
        agg = mod_edge_agg[key]
        agg["weight"] += 1
        agg["is_cycle"] = agg["is_cycle"] or e.is_cycle
        agg["is_violation"] = agg["is_violation"] or e.is_layer_violation or e.is_archunit_violation
        agg["is_archunit"] = agg["is_archunit"] or e.is_archunit_violation
        if e.rule_violated and (not agg["rule"] or (e.is_archunit_violation and not str(agg["rule"]).startswith("archunit:"))):
            agg["rule"] = e.rule_violated  # a declared ArchUnit rule beats the generic layer rule (#26)

    graph_edges: list[GraphEdge] = []
    for (src_m, tgt_m) in sorted(mod_edge_agg.keys()):
        agg = mod_edge_agg[(src_m, tgt_m)]
        etype = (
            "archunit_violation"
            if agg["is_archunit"]
            else ("layer_violation" if agg["is_violation"] else "import")
        )
        graph_edges.append(
            GraphEdge(
                id=f"mod:{src_m}->{tgt_m}",
                source=src_m,
                target=tgt_m,
                level="module",
                edge_type=etype,
                weight=agg["weight"],
                is_cycle=agg["is_cycle"],
                is_violation=agg["is_violation"],
                is_archunit_violation=agg["is_archunit"],
                is_cochange=False,
                rule_violated=agg["rule"],
            )
        )

    # File-level import edges
    for e in sorted(graph.edges, key=lambda x: (x.source_file, x.target_file)):
        graph_edges.append(
            GraphEdge(
                id=f"file:{e.source_file}->{e.target_file}",
                source=e.source_file,
                target=e.target_file,
                level="file",
                edge_type=e.edge_type,  # type: ignore[arg-type]
                weight=1,
                is_cycle=e.is_cycle,
                is_violation=e.is_layer_violation or e.is_archunit_violation,
                is_archunit_violation=e.is_archunit_violation,
                is_cochange=False,
                rule_violated=e.rule_violated,
            )
        )

    # Top co-change edges (hidden coupling)
    by_path = {pf.source.rel_path: pf for pf in parsed_files}
    mod_cochange_seen: set[tuple[str, str]] = set()
    for pair in git_data.cochange_pairs[:40]:
        graph_edges.append(
            GraphEdge(
                id=f"cochange:{pair.file_a}<->{pair.file_b}",
                source=pair.file_a,
                target=pair.file_b,
                level="file",
                edge_type="cochange",
                weight=pair.shared_commits,
                is_cycle=False,
                is_violation=False,
                is_archunit_violation=False,
                is_cochange=True,
                rule_violated=None,
            )
        )
        ma = by_path[pair.file_a].source.module
        mb = by_path[pair.file_b].source.module
        if ma != mb:
            mkey = (min(ma, mb), max(ma, mb))
            if mkey not in mod_cochange_seen:
                mod_cochange_seen.add(mkey)
                graph_edges.append(
                    GraphEdge(
                        id=f"mod-cochange:{mkey[0]}<->{mkey[1]}",
                        source=mkey[0],
                        target=mkey[1],
                        level="module",
                        edge_type="cochange",
                        weight=pair.shared_commits,
                        is_cycle=False,
                        is_violation=False,
                        is_archunit_violation=False,
                        is_cochange=True,
                        rule_violated=None,
                    )
                )

    return ArchitectureGraph(modules=module_nodes, files=file_nodes, edges=graph_edges)


def compute_health_scores(
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
    git_data: GitForensics,
) -> HealthScores:
    """Compute deterministic 0-100 architecture health scores."""
    n_files = max(1, len(parsed_files))
    n_mods = max(1, graph.module_graph.number_of_nodes())

    avg_fan_out = sum(graph.file_fan_out.values()) / n_files
    cycle_mod_ratio = len(graph.modules_in_cycle) / n_mods
    # An edge breaking both a layer rule and an ArchUnit rule is one violation, not two (#26).
    violating_edges = {
        (e.source_file, e.target_file) for e in graph.layer_violations + graph.archunit_violations
    }
    violation_ratio = len(violating_edges) / max(1, len(graph.edges))
    avg_lcom = sum(pf.lcom for pf in parsed_files) / n_files
    cochange_ratio = len(git_data.cochange_pairs) / n_files

    coupling = round(max(5.0, min(100.0, 100.0 - avg_fan_out * 6.5 - cycle_mod_ratio * 25.0)), 1)
    cohesion = round(max(5.0, min(100.0, 100.0 - avg_lcom * 75.0)), 1)
    modularity = round(
        max(5.0, min(100.0, 100.0 - cycle_mod_ratio * 45.0 - violation_ratio * 60.0)), 1
    )
    evolutionary_stability = round(
        max(5.0, min(100.0, 100.0 - cochange_ratio * 40.0 - cycle_mod_ratio * 15.0)), 1
    )
    overall = round(
        0.28 * coupling + 0.22 * cohesion + 0.30 * modularity + 0.20 * evolutionary_stability,
        1,
    )
    return HealthScores(
        overall=overall,
        coupling=coupling,
        cohesion=cohesion,
        modularity=modularity,
        evolutionary_stability=evolutionary_stability,
    )


MAX_CYCLE_CUTS = 5
_MISPLACED_METHOD = re.compile(r"\.(\w+)\(\)")
_ACCESSOR_NAME = re.compile(r"^(get|set|is|has)([A-Z0-9_].*)?$")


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


PER_CATEGORY_CAP = 3


def select_top_findings(
    findings: list[DeterministicFinding], top_k: int, per_category: int = PER_CATEGORY_CAP
) -> list[DeterministicFinding]:
    """Rank by raw score, keep at most `per_category` per category in the top K (diversity), fill any
    remaining slots by raw score, then normalise scores to 0-100 (#17).

    Normalised score = round(100 * ln(1 + raw) / ln(1 + max_raw)) over all candidates, so the top
    candidate is 100 and the scale compresses the long tail; ordering is by raw score, ties by id.
    """
    if top_k <= 0:
        return []
    ordered = sorted(findings, key=lambda f: (-f.score, f.id))
    picked: list[DeterministicFinding] = []
    counts: dict[str, int] = defaultdict(int)
    for f in ordered:
        if len(picked) >= top_k:
            break
        if counts[f.category] < per_category:
            picked.append(f)
            counts[f.category] += 1
    if len(picked) < top_k:
        chosen = {f.id for f in picked}
        picked += [f for f in ordered if f.id not in chosen][: top_k - len(picked)]
    picked.sort(key=lambda f: (-f.score, f.id))
    top_raw = max((f.score for f in ordered), default=0.0)
    scale = math.log1p(top_raw) if top_raw > 0 else 1.0
    out = []
    for f in picked:
        normalised = round(100.0 * math.log1p(max(0.0, f.score)) / scale, 1) if top_raw > 0 else 0.0
        out.append(replace(f, score=normalised))
    return out


def apply_precision_gate(
    findings: list[DeterministicFinding], roles: dict[str, str]
) -> list[DeterministicFinding]:
    """Drop findings raised on file roles their category does not fit, and accessor/constructor
    'misplaced methods' (#3)."""
    kept: list[DeterministicFinding] = []
    for f in findings:
        primary = f.evidence_refs[0].file if f.evidence_refs else None
        if primary and not allowed(f.category, roles.get(primary, "logic")):
            continue
        if f.category == "misplaced_method":
            match = _MISPLACED_METHOD.search(f.title)
            method = match.group(1) if match else ""
            cls = f.title.split("Move ", 1)[-1].split(".", 1)[0] if "Move " in f.title else ""
            if _ACCESSOR_NAME.match(method) or method == cls or method == "constructor":
                continue
        kept.append(f)
    return kept


def rank_top_findings(
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
    git_data: GitForensics,
    top_k: int = 10,
) -> list[DeterministicFinding]:
    """Detect broadly, then ruthlessly rank by Score = Severity * Reach * Churn."""
    by_path = {pf.source.rel_path: pf for pf in parsed_files}
    candidates: list[DeterministicFinding] = []

    # 1. Module-level circular dependencies, reported as the few edges to cut (#4).
    roles = classify_roles(parsed_files)
    for idx, (scc, cuts, total_cuts, total_imports) in enumerate(module_cycle_cuts(graph, roles), start=1):
        scc_set = set(scc)
        reach = max(1, sum(graph.module_fan_in.get(m, 0) for m in scc))
        churn = max(
            1,
            sum(
                git_data.file_churn.get(pf.source.rel_path, 0)
                for pf in parsed_files
                if pf.source.module in scc_set
            ),
        )
        sev = SEVERITY_WEIGHTS["cycle"] + min(3.0, len(scc) * 0.5)
        score = round(sev * reach * max(1.0, churn ** 0.5), 2)

        evidence: list[EvidenceRef] = []
        affected_edges: list[str] = []
        for src_m, tgt_m, edges in cuts:
            affected_edges.append(f"mod:{src_m}->{tgt_m}")
            for e in edges[:2]:
                if len(evidence) >= 6:
                    break
                evidence.append(
                    EvidenceRef(
                        file=e.source_file,
                        start_line=e.import_line,
                        end_line=e.import_line,
                        note=f"cut {src_m} -> {tgt_m}: imports {PurePosixPath(e.target_file).name}",
                    )
                )

        def short(module: str) -> str:
            return module.split(":", 1)[-1]

        cut_text = "; ".join(
            f"{short(a)} -> {short(b)} ({len(edges)} import{'s' if len(edges) != 1 else ''})"
            for a, b, edges in cuts
        )
        first_cut = cuts[0] if cuts else None
        title = (
            f"Break the {len(scc)}-module cycle: cut {short(first_cut[0])} -> {short(first_cut[1])}"
            + (f" (+{total_cuts - 1} more edge{'s' if total_cuts > 2 else ''})" if total_cuts > 1 else "")
            if first_cut
            else f"Circular module dependency across {len(scc)} modules"
        )

        candidates.append(
            DeterministicFinding(
                id=f"cycle-mod-{idx}",
                category="cycle",
                severity=_severity_label(score, "cycle"),
                title=title,
                score=score,
                score_breakdown=ScoreBreakdown(
                    severity=round(sev, 2), reach=float(reach), churn=float(churn)
                ),
                deterministic_facts=[
                    f"Tarjan SCC: {len(scc)} modules are mutually dependent ({', '.join(short(m) for m in scc[:8])}"
                    + (f", +{len(scc) - 8} more" if len(scc) > 8 else "") + ").",
                    (
                        f"Weighted feedback-arc cut: removing {total_cuts} module edge(s) ({total_imports} import(s)) "
                        "breaks every cycle in this group"
                        + (f"; the {len(cuts)} thinnest are: {cut_text}." if total_cuts > len(cuts) else f": {cut_text}.")
                    ),
                    f"Combined Fan-In reach = {reach}, churn = {churn} commits.",
                ],
                affected_nodes=list(scc),
                affected_edges=sorted(set(affected_edges)),
                evidence_refs=evidence,
                default_diagnosis=(
                    f"{len(scc)} modules depend on each other in a loop, so none can be built, tested or "
                    f"changed in isolation. Untangling it takes {total_cuts} edge cut(s); the thinnest are: {cut_text}."
                ),
                default_fix=(
                    "Invert or remove the listed edges: move the shared type into the lower module, "
                    "depend on an interface or the target module's API package, or publish a domain event."
                ),
            )
        )

    # 2. File-level circular dependencies (when inside a single module), reported as minimal cuts (#36)
    for idx, (mod, scc, cuts, total_cuts, total_cycle_edges) in enumerate(
        file_cycle_cuts(graph, roles), start=1
    ):
        cut_files = {e.source_file for e in cuts} | {e.target_file for e in cuts} or set(scc)
        reach = max(1, sum(graph.file_fan_in.get(f, 0) for f in cut_files))
        churn = max(1, sum(git_data.file_churn.get(f, 0) for f in cut_files))
        sev = SEVERITY_WEIGHTS["cycle"] - 1.0
        score = round(sev * reach * max(1.0, churn ** 0.5), 2)

        evidence = [
            EvidenceRef(
                file=e.source_file,
                start_line=e.import_line,
                end_line=e.import_line,
                note=f"cut {PurePosixPath(e.source_file).name} -> {PurePosixPath(e.target_file).name}: imports {PurePosixPath(e.target_file).name}",
            )
            for e in cuts[:6]
        ]
        short_mod = mod.split(":", 1)[-1]
        cut_text = "; ".join(
            f"{PurePosixPath(e.source_file).name} -> {PurePosixPath(e.target_file).name} (line {e.import_line})"
            for e in cuts
        )
        first_cut = cuts[0] if cuts else None
        title = (
            f"Break the {len(scc)}-file cycle in {short_mod}: cut "
            f"{PurePosixPath(first_cut.source_file).name} -> {PurePosixPath(first_cut.target_file).name}"
            + (f" (+{total_cuts - 1} more edge{'s' if total_cuts > 2 else ''})" if total_cuts > 1 else "")
            if first_cut
            else f"Intra-module file cycle in {short_mod} ({len(scc)} files)"
        )
        candidates.append(
            DeterministicFinding(
                id=f"cycle-file-{idx}",
                category="cycle",
                severity=_severity_label(score, "cycle"),
                title=title,
                score=score,
                score_breakdown=ScoreBreakdown(
                    severity=round(sev, 2), reach=float(reach), churn=float(churn)
                ),
                deterministic_facts=[
                    f"Tarjan SCC detected a {len(scc)}-file cycle in module {mod} ({total_cycle_edges} cyclic imports).",
                    (
                        f"Minimal feedback-arc cut: removing {total_cuts} import edge(s) breaks every cycle in this group"
                        + (f"; the {len(cuts)} thinnest are: {cut_text}." if total_cuts > len(cuts) else f": {cut_text}.")
                    ),
                    f"Cut-set Fan-In = {reach}, cut-set churn = {churn} commits.",
                ],
                affected_nodes=list(scc) + [mod],
                affected_edges=[f"file:{e.source_file}->{e.target_file}" for e in cuts],
                evidence_refs=evidence,
                default_diagnosis=(
                    f"{len(scc)} files in {short_mod} mutually import each other ({total_cycle_edges} cyclic edges). "
                    f"Breaking the loop requires cutting {total_cuts} import(s): {cut_text}."
                ),
                default_fix="Invert or remove the listed import(s) by extracting the shared interface or DTO into a leaf file.",
            )
        )

    # 3. Layer & ArchUnit violations
    violations = graph.archunit_violations + [
        e for e in graph.layer_violations if not e.is_archunit_violation
    ]
    for idx, e in enumerate(violations, start=1):
        reach = max(1, graph.file_fan_in.get(e.source_file, 0) + graph.file_fan_in.get(e.target_file, 0))
        churn = max(
            1,
            git_data.file_churn.get(e.source_file, 0) + git_data.file_churn.get(e.target_file, 0),
        )
        if e.is_archunit_violation:
            sev = SEVERITY_WEIGHTS["layer_violation"] + 1.5
        elif getattr(graph, "has_declared_rules", False):
            sev = max(1.0, SEVERITY_WEIGHTS["layer_violation"] - 1.0)
        else:
            sev = SEVERITY_WEIGHTS["layer_violation"]
        score = round(sev * reach * max(1.0, churn ** 0.5), 2)
        src_name = PurePosixPath(e.source_file).name
        tgt_name = PurePosixPath(e.target_file).name
        if not e.is_archunit_violation:
            kind = "Layering violation"
        elif (e.rule_violated or "").startswith("archunit"):
            kind = "ArchUnit rule violation"
        else:  # a declared lint/dependency rule (Biome, ESLint, dependency-cruiser, Nx)
            kind = "Declared rule violation"

        candidates.append(
            DeterministicFinding(
                id=f"violation-{idx}",
                category="layer_violation",
                severity=_severity_label(score, "layer_violation"),
                title=f"{kind}: {src_name} -> {tgt_name}",
                score=score,
                score_breakdown=ScoreBreakdown(
                    severity=round(sev, 2), reach=float(reach), churn=float(churn)
                ),
                deterministic_facts=[
                    f"{e.source_file} ({by_path[e.source_file].source.layer}) imports {e.target_file} ({by_path[e.target_file].source.layer}) at line {e.import_line}.",
                    f"Rule violated: {e.rule_violated or 'intended layer boundary'}.",
                    f"Combined Fan-In reach = {reach}, combined churn = {churn} commits.",
                ],
                affected_nodes=[e.source_file, e.target_file, e.source_module, e.target_module],
                affected_edges=[
                    f"file:{e.source_file}->{e.target_file}",
                    f"mod:{e.source_module}->{e.target_module}",
                ],
                evidence_refs=[
                    EvidenceRef(
                        file=e.source_file,
                        start_line=e.import_line,
                        end_line=e.import_line,
                        note=e.rule_violated,
                    )
                ],
                default_diagnosis=(
                    f"{src_name} crosses the intended architectural boundary by depending directly on {tgt_name}."
                ),
                default_fix=(
                    "Move the shared logic or DTO to the domain/service boundary and remove the upward import."
                ),
            )
        )

    # 4. Complexity x churn hotspots (#16): complex, frequently changed, widely used logic.
    for pf in parsed_files:
        rel = pf.source.rel_path
        if not allowed("hotspot", roles.get(rel, "logic")):
            continue
        behaviour = [m for m in pf.methods if m.complexity > 1 or m.loc > 4]
        total_cc = sum(m.complexity for m in behaviour)
        max_cc = max((m.complexity for m in behaviour), default=0)
        fan_in = graph.file_fan_in.get(rel, 0)
        churn = git_data.file_churn.get(rel, 0)
        if max_cc < HOTSPOT_MIN_METHOD_COMPLEXITY and total_cc < HOTSPOT_MIN_FILE_COMPLEXITY:
            continue  # long but flat files (data holders, mappers) are not hotspots
        if fan_in < 1 and churn < 2:
            continue

        reach = max(1, fan_in)
        eff_churn = max(1, churn)
        sev = SEVERITY_WEIGHTS["hotspot"] * (1.0 + math.log1p(total_cc) / 2.0) * (1.0 + 0.5 * pf.lcom)
        score = round(sev * reach * max(1.0, eff_churn ** 0.5), 2)

        worst = sorted(behaviour, key=lambda m: (-m.complexity, m.start_line))[:3]
        name = PurePosixPath(rel).name
        symbol = (worst[0].class_name or PurePosixPath(rel).stem) if worst else PurePosixPath(rel).stem
        worst_text = ", ".join(f"{m.method_name}() CC {m.complexity} (lines {m.start_line}-{m.end_line})" for m in worst)
        low_cohesion = pf.lcom >= HOTSPOT_MIN_LCOM

        candidates.append(
            DeterministicFinding(
                id=f"hotspot-{hashlib.sha1(rel.encode()).hexdigest()[:8]}",
                category="hotspot",
                severity=_severity_label(score, "hotspot"),
                title=(
                    f"{'Low-cohesion complexity' if low_cohesion else 'Complexity'} hotspot: {name} "
                    f"(CC {total_cc}, changed {churn}x)"
                ),
                score=score,
                score_breakdown=ScoreBreakdown(
                    severity=round(sev, 2), reach=float(reach), churn=float(eff_churn)
                ),
                deterministic_facts=[
                    f"{rel}: total cyclomatic complexity {total_cc} across {len(behaviour)} methods; "
                    f"most complex: {worst_text}.",
                    f"Changed in {churn} of the analysed commits ({git_data.file_lines_changed.get(rel, 0)} lines); "
                    f"Fan-In = {fan_in} dependents, Fan-Out = {graph.file_fan_out.get(rel, 0)}.",
                    f"{pf.loc} LOC, LCOM = {pf.lcom:.2f}.",
                ],
                affected_nodes=[rel, pf.source.module],
                affected_edges=[],
                evidence_refs=[
                    EvidenceRef(
                        file=rel,
                        start_line=m.start_line,
                        end_line=m.end_line,
                        symbol=f"{m.class_name + '.' if m.class_name else ''}{m.method_name}",
                        note=f"cyclomatic complexity {m.complexity}",
                    )
                    for m in worst[:2]
                ] or [EvidenceRef(file=rel, start_line=1, end_line=min(pf.total_lines, 40), symbol=symbol)],
                default_diagnosis=(
                    f"{symbol} combines high branching complexity (CC {total_cc}, worst method CC {max_cc}) with "
                    f"frequent change ({churn} commits) and wide use (Fan-In {fan_in}): every edit is risky and ripples."
                ),
                default_fix=(
                    f"Extract the branches of {worst[0].method_name if worst else symbol}() into small, separately tested "
                    "strategies or helpers, and add tests before the next change."
                ),
            )
        )

    # 5. Hidden co-change coupling (divergent change)
    # Score every pair, not the 15 with most shared commits: reach decides the rank (#26).
    for idx, pair in enumerate(git_data.cochange_pairs, start=1):
        reach = max(
            1,
            graph.file_fan_in.get(pair.file_a, 0) + graph.file_fan_in.get(pair.file_b, 0),
        )
        sev = SEVERITY_WEIGHTS["divergent_change"] * (1.0 + pair.confidence)
        score = round(sev * reach * max(1.0, pair.shared_commits ** 0.5), 2)
        name_a = PurePosixPath(pair.file_a).name
        name_b = PurePosixPath(pair.file_b).name
        mod_a = by_path[pair.file_a].source.module
        mod_b = by_path[pair.file_b].source.module

        candidates.append(
            DeterministicFinding(
                id=f"cochange-{idx}",
                category="divergent_change",
                severity=_severity_label(score, "divergent_change"),
                title=f"Hidden change coupling: {name_a} <-> {name_b}",
                score=score,
                score_breakdown=ScoreBreakdown(
                    severity=round(sev, 2),
                    reach=float(reach),
                    churn=float(pair.shared_commits),
                ),
                deterministic_facts=[
                    f"{pair.file_a} and {pair.file_b} were modified together in {pair.shared_commits} commits (confidence {pair.confidence:.0%}).",
                    "Zero direct import edge exists between these files in the static dependency graph.",
                    f"Modules: {mod_a} and {mod_b}.",
                ],
                affected_nodes=sorted({pair.file_a, pair.file_b, mod_a, mod_b}),
                affected_edges=[f"cochange:{pair.file_a}<->{pair.file_b}"],
                evidence_refs=[
                    EvidenceRef(file=pair.file_a, start_line=1, end_line=min(30, by_path[pair.file_a].total_lines)),
                    EvidenceRef(file=pair.file_b, start_line=1, end_line=min(30, by_path[pair.file_b].total_lines)),
                ],
                default_diagnosis=(
                    f"{name_a} and {name_b} evolve in lockstep without an explicit code contract, "
                    "indicating duplicated assumptions, implicit protocol coupling, or shotgun surgery."
                ),
                default_fix=(
                    "Introduce an explicit shared contract/schema or co-locate the coupled responsibilities in one module."
                ),
            )
        )

    candidates.sort(key=lambda f: (-f.score, f.id))
    return candidates[:top_k]


def compute_determinism_hash(
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
    findings: list[DeterministicFinding],
    git_data: GitForensics | None = None,
    health: HealthScores | None = None,
    rules: list | None = None,
) -> str:
    """Compute a reproducible SHA-256 hash of all deterministic analysis outputs.

    Covers files, edges, findings, and (#26) churn, co-change pairs, health scores and the
    declared rules, so any change in what the report says changes the hash.
    """
    payload = {
        "churn": sorted((git_data.file_churn or {}).items()) if git_data else [],
        "cochange": [
            (p.file_a, p.file_b, p.shared_commits, p.confidence) for p in (git_data.cochange_pairs if git_data else [])
        ],
        "health": health.model_dump() if health else {},
        "rules": sorted(repr(r) for r in (rules or [])),
        "files": [
            (pf.source.rel_path, pf.loc, round(pf.lcom, 4), graph.file_fan_in.get(pf.source.rel_path, 0))
            for pf in parsed_files
        ],
        "edges": sorted((e.source_file, e.target_file, e.is_cycle, e.is_layer_violation) for e in graph.edges),
        "findings": [(f.id, f.category, f.score, f.deterministic_facts) for f in findings],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(raw).hexdigest()[:16]}"
