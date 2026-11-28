"""The report graph, 0-100 health scores, and the determinism hash.

Findings and their ranking live in `ranking.py`, circle cuts in `cycle_cuts.py`.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import PurePosixPath

from engine.analysis.git_forensics import GitForensics
from engine.analysis.graph import GraphAnalysis
from engine.core.models import ArchitectureGraph, FileNode, GraphEdge, HealthScores, ModuleNode
from engine.core.code import ParsedFile
from engine.evaluation.ranking import DeterministicFinding

# DEPRECATED(remove-by=2026-12-31, use=engine.evaluation.ranking / engine.evaluation.cycle_cuts): the names below moved
# out of this module; they stay importable here (and through the old `engine.scoring` name) until then.
from engine.evaluation.cycle_cuts import MAX_CYCLE_CUTS, file_cycle_cuts, module_cycle_cuts  # noqa: E402,F401
from engine.evaluation.ranking import (  # noqa: E402,F401
    PER_CATEGORY_CAP,
    apply_precision_gate,
    rank_top_findings,
    select_top_findings,
)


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
