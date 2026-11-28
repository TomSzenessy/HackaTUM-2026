"""Convert an engine report into the checkGPT web bundle (web/public/data/<slug>/).

The engine's native `report.json` is the full analysis contract (every file and edge). The
web app needs a small, presentation-shaped snapshot instead (#6): a capped module plate, the
key files per module, normalised 0-100 scores, and only the source files the findings cite.
Everything here is a pure, deterministic projection of the native report.

Usage:
    python -m engine.export.ui_export --report out/artemis/report.json --snippets out/artemis/code_snippets.json \
        --repo-root /path/to/Artemis --slug artemis --name ls1intum/Artemis \
        --description "Learning platform ..." --out web/public/data
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from engine.evaluation.cost import naive_llm_baseline
from pydantic import BaseModel, Field

from engine.core.models import ArchitectureReport, CodeSnippets, CommitTopics

MAX_MODULES = 28  # beyond this the layered plate stops being readable; the rest fold per layer
FILES_PER_MODULE = 12
MAX_FILE_EDGES = 400

_LAYER_MAP = {
    "client": "frontend",
    "web": "controller",
    "service": "service",
    "shared": "service",
    "unknown": "service",
    "repository": "repository",
    "domain": "repository",
}

_CLASSIFICATION = {
    "Healthy Evolution": "healthy_evolution",
    "AI-Induced Decay": "ai_induced_decay",
    "Mixed": "mixed",
}
_CLASSIFICATION_LABEL = {
    "healthy_evolution": "Healthy evolution",
    "ai_induced_decay": "AI-induced decay",
    "mixed": "Mixed signals",
}
_TEST_NAME = re.compile(r"^(?P<stem>.+?)(Test|Tests|IT|IntegrationTest|\.spec|\.test)$")


def _ui_layer(layer: str, language: str) -> str:
    if language in ("typescript", "tsx", "javascript") and layer in ("client", "shared"):
        return "frontend"
    return _LAYER_MAP.get(layer, "service")


def _short(module_id: str) -> str:
    return module_id.split(":", 1)[-1]


def _test_stems(repo_root: Path | None) -> set[str]:
    """Stems of production classes that have a matching test file anywhere in the repo."""
    if repo_root is None or not repo_root.is_dir():
        return set()
    stems: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "build", "dist", "target")]
        for name in filenames:
            if not name.endswith((".java", ".ts", ".tsx", ".kt", ".scala")):
                continue
            match = _TEST_NAME.match(name.rsplit(".", 1)[0] if not name.endswith((".spec.ts", ".test.ts")) else name[:-3])
            if match:
                stems.add(match.group("stem"))
    return stems


def _scale(values: dict[str, float]) -> dict[str, int]:
    """Log-scale positive values to 1-99 (max -> 99); zeros stay 0. Deterministic and order-free."""
    positive = [v for v in values.values() if v > 0]
    if not positive:
        return {k: 0 for k in values}
    top = math.log1p(max(positive))
    return {k: (max(1, min(99, round(99 * math.log1p(v) / top))) if v > 0 else 0) for k, v in values.items()}


def _headline(overall: float, cycles: int, top_title: str | None) -> tuple[str, str, str]:
    if overall >= 80:
        head, emphasis = "A sound structure,", "with a few load-bearing seams."
    elif overall >= 65:
        head, emphasis = "Holding together,", "but strained at the core."
    else:
        head, emphasis = "Working software,", "tangled architecture."
    lede = (
        f"{cycles} module cycle group{'s' if cycles != 1 else ''} and the ranked findings below are computed "
        "deterministically from imports, git history and size metrics."
    )
    if top_title:
        lede += f" Start with: {top_title}."
    return head, emphasis, lede


def _apply_ai_evidence(diff: dict[str, Any], report: ArchitectureReport, module_of_file: dict[str, str]) -> None:
    """Fold git-declared AI assistance (#8) into the evolution view: headline numbers in the verdict,
    and AI-touched files that the engine also ranks as findings as 'emerging hotspots'."""
    ai = report.ai_assistance
    if ai is None or not ai.commits_total:
        return
    tools = ", ".join(f"{name} {count}" for name, count in list(ai.tools.items())[:4]) or "none declared"
    diff["ai_assistance"] = ai.model_dump()
    diff["verdict_note"] = (
        f"{ai.ai_commits} of {ai.commits_total} commits since {ai.since} ({ai.ai_share_pct:g}%) declare AI assistance "
        f"in git ({tools}); AI-assisted commits average {ai.avg_lines_ai:g} changed lines vs {ai.avg_lines_other:g}. "
        + diff["verdict_note"]
    )
    cited = {r.file for f in report.findings for r in f.evidence_refs}
    risky = [t for t in ai.files if t.file in cited]
    for t in sorted(risky, key=lambda t: (-t.ai_commits, t.file))[:6]:
        diff["emerging_hotspots"].append({
            "file_path": t.file,
            "module": module_of_file.get(t.file, "").split(":", 1)[-1],
            "hotspot_score": min(99, round(100 * t.ai_commits / max(1, t.commits))),
            "churn_growth": f"{t.ai_commits}/{t.commits} commits AI-assisted",
            "note": f"Ranked finding in a file changed with {', '.join(t.tools)} since {ai.since}.",
        })


def blast_radius(graph: Any, file_ids: list[str], module_of: Any) -> dict[str, dict[str, Any]]:
    """Everything that transitively imports a file, computed on the full file graph (#14).

    The web bundle only ships key files, so the reach is precomputed here: total dependents,
    direct dependents, and the (plate-level) modules they live in, largest first.
    """
    dependents: dict[str, list[str]] = defaultdict(list)
    for e in graph.edges:
        if e.level == "file" and not e.is_cochange and e.source != e.target:
            dependents[e.target].append(e.source)
    module_by_file = {f.id: f.module for f in graph.files}
    out: dict[str, dict[str, Any]] = {}
    for fid in file_ids:
        seen: set[str] = set()
        stack = list(dependents.get(fid, []))
        while stack:
            cur = stack.pop()
            if cur in seen or cur == fid:
                continue
            seen.add(cur)
            stack.extend(dependents.get(cur, []))
        per_module: Counter = Counter(module_of(module_by_file[s]) for s in seen if s in module_by_file)
        out[fid] = {
            "files": len(seen),
            "direct": len(set(dependents.get(fid, [])) - {fid}),
            "modules": [m for m, _ in sorted(per_module.items(), key=lambda kv: (-kv[1], kv[0]))],
        }
    return out


def _focus_modules(findings, module_of_file: dict[str, str]) -> set[str]:
    """Modules a finding is *about*: the endpoints of its module edges plus its evidence files' modules."""
    focus: set[str] = set()
    for f in findings:
        for e in f.affected_edges:
            if e.startswith("mod:") and "->" in e:
                focus.update(e[4:].split("->", 1))
        focus.update(module_of_file[r.file] for r in f.evidence_refs if r.file in module_of_file)
    return focus


def _module_edges(edges, module_of) -> list[dict[str, Any]]:
    """Module edges re-pointed at the kept or folded modules, merged per pair, sorted by id."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for e in edges:
        if e.level != "module":
            continue
        a, b = module_of(e.source), module_of(e.target)
        if a == b:
            continue
        agg = merged.setdefault((a, b), {
            "id": f"mod:{a}->{b}", "source_id": a, "target_id": b, "weight": 0,
            "edge_type": "import", "is_cycle": False, "is_layer_violation": False, "is_intended_mismatch": False,
        })
        agg["weight"] += e.weight
        agg["is_cycle"] = agg["is_cycle"] or e.is_cycle
        agg["is_layer_violation"] = agg["is_layer_violation"] or e.is_violation
        agg["is_intended_mismatch"] = agg["is_intended_mismatch"] or e.is_archunit_violation
    return sorted(merged.values(), key=lambda x: x["id"])


def _file_edges(edges, chosen: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(hidden co-change edges, import edges) between the chosen files, in graph order."""
    cochange, imports = [], []
    for e in edges:
        if e.level != "file" or e.source not in chosen or e.target not in chosen:
            continue
        (cochange if e.is_cochange else imports).append({
            "id": e.id, "source_id": e.source, "target_id": e.target, "weight": e.weight,
            "edge_type": "co_change_hidden" if e.is_cochange else "import",
            "is_cycle": e.is_cycle, "is_layer_violation": e.is_violation,
            "is_intended_mismatch": e.is_archunit_violation,
        })
    return cochange, imports


def _finding_targets(f, node_ids: set[str], edge_ids: set[str], module_of) -> tuple[list[str], list[str]]:
    """The nodes and edges of the bundle a finding points at, after folding small modules (each once, in order)."""
    nodes: list[str] = []
    for n in f.affected_nodes:
        mapped = n if n in node_ids else (module_of(n) if ":" in n else None)
        if mapped and mapped in node_ids and mapped not in nodes:
            nodes.append(mapped)
    edges: list[str] = []
    for e in f.affected_edges:
        if e.startswith("mod:") and "->" in e:
            a, b = e[4:].split("->", 1)
            e = f"mod:{module_of(a)}->{module_of(b)}"
        if e in edge_ids and e not in edges:
            edges.append(e)
    return nodes, edges


def build_ui_bundle(
    report: ArchitectureReport,
    snippets: CodeSnippets,
    *,
    slug: str,
    name: str,
    description: str,
    repo_root: Path | None = None,
) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """Return (ui_report, ui_snippets, repo_summary)."""
    g = report.graph
    finding_nodes = {n for f in report.findings for n in f.affected_nodes}
    # Modules a finding is *about*: the endpoints of its edges plus its evidence files' modules.
    # (A cycle finding lists every SCC member as affected; pinning all of them would defeat the cap.)
    module_of_file = {f.id: f.module for f in g.files}
    focus_modules = _focus_modules(report.findings, module_of_file)
    finding_files = {r.file for f in report.findings for r in f.evidence_refs}

    # --- modules: keep the biggest/most depended-on, plus every module a finding touches ---
    ranked_modules = sorted(g.modules, key=lambda m: (-(m.loc * (1 + m.fan_in)), m.id))
    keep = [m for m in ranked_modules if m.id in focus_modules][:MAX_MODULES]
    for m in ranked_modules:
        if len(keep) >= MAX_MODULES:
            break
        if m not in keep:
            keep.append(m)
    kept_ids = {m.id for m in keep}
    folded: dict[str, list] = defaultdict(list)
    for m in g.modules:
        if m.id not in kept_ids:
            folded[_ui_layer(m.layer, m.language)].append(m)

    def module_of(module_id: str, layer: str | None = None) -> str:
        if module_id in kept_ids:
            return module_id
        for m in g.modules:
            if m.id == module_id:
                return f"other:{_ui_layer(m.layer, m.language)}"
        return f"other:{layer or 'service'}"

    file_by_id = {f.id: f for f in g.files}
    churn_by_module: dict[str, list[int]] = defaultdict(list)
    for f in g.files:
        churn_by_module[f.module].append(f.churn)

    archunit_modules = {e.source for e in g.edges if e.level == "module" and e.is_archunit_violation}
    ui_modules = []
    for m in sorted(keep, key=lambda m: m.id):
        churns = churn_by_module.get(m.id, [0])
        ui_modules.append({
            "id": m.id,
            "name": _short(m.id),
            "full_name": f"{m.language} · {m.id}",
            "layer": _ui_layer(m.layer, m.language),
            "loc": m.loc,
            "file_count": m.file_count,
            "fan_in": m.fan_in,
            "fan_out": m.fan_out,
            "avg_churn": round(sum(churns) / max(1, len(churns)), 1),
            "health_score": round(m.health_score),
            "has_archunit_rule": m.id in archunit_modules,
        })
    for layer, mods in sorted(folded.items()):
        ui_modules.append({
            "id": f"other:{layer}",
            "name": f"+{len(mods)} smaller",
            "full_name": f"{len(mods)} smaller {layer} modules: " + ", ".join(_short(m.id) for m in sorted(mods, key=lambda m: m.id)[:12]),
            "layer": layer,
            "loc": sum(m.loc for m in mods),
            "file_count": sum(m.file_count for m in mods),
            "fan_in": sum(m.fan_in for m in mods),
            "fan_out": sum(m.fan_out for m in mods),
            "avg_churn": round(sum(m.churn for m in mods) / max(1, sum(m.file_count for m in mods)), 1),
            "health_score": round(sum(m.health_score for m in mods) / len(mods)),
            "has_archunit_rule": False,
        })

    # --- files: key files per module plus every cited file ---
    hotspot_raw = {f.id: f.loc * (1 + f.lcom) * (1 + f.fan_in) * (1 + f.churn) ** 0.5 for f in g.files}
    hotspot = _scale(hotspot_raw)
    by_module: dict[str, list] = defaultdict(list)
    for f in g.files:
        by_module[module_of(f.module)].append(f)
    chosen: set[str] = set(fid for fid in finding_files | finding_nodes if fid in file_by_id)
    for module_id, files in by_module.items():
        for f in sorted(files, key=lambda f: (-hotspot[f.id], f.id))[:FILES_PER_MODULE]:
            chosen.add(f.id)
    tested = _test_stems(repo_root)
    blast = blast_radius(g, sorted(chosen), module_of)
    ui_files = [
        {
            "id": f.id,
            "path": f.id,
            "module_id": module_of(f.module),
            "loc": f.loc,
            "lcom": round(f.lcom, 2),
            "fan_in": f.fan_in,
            "fan_out": f.fan_out,
            "churn": f.churn,
            "hotspot_score": hotspot[f.id],
            "has_test_file": PurePosixPath(f.id).stem in tested,
            "language": f.language,
            "blast_radius": blast.get(f.id, {"files": 0, "direct": 0, "modules": []}),
        }
        for f in sorted((file_by_id[i] for i in chosen), key=lambda f: f.id)
    ]

    # --- edges: module edges re-pointed at kept/folded modules, file edges among chosen files ---
    finding_edges = {e for f in report.findings for e in f.affected_edges}
    cochange_edges, file_edges = _file_edges(g.edges, chosen)
    file_edges.sort(key=lambda x: (x["id"] not in finding_edges, -x["weight"], x["id"]))
    ui_edges = _module_edges(g.edges, module_of) + cochange_edges + file_edges[:MAX_FILE_EDGES]
    edge_ids = {x["id"] for x in ui_edges}
    node_ids = {m["id"] for m in ui_modules} | {f["id"] for f in ui_files}

    # --- findings ---
    # Engine scores are already normalised to 0-100 (#17); the UI scale tops out at 99.
    impact = {f.id: max(0, min(99, round(f.score))) for f in report.findings}
    ui_findings = []
    for f in report.findings:
        nodes, edges = _finding_targets(f, node_ids, edge_ids, module_of)
        ui_findings.append({
            "rank": f.rank,
            "id": f.id,
            "title": f.title,
            "category": f.category,
            "severity": "medium" if f.severity == "low" else f.severity,
            "impact_score": impact[f.id],
            "deterministic_facts": f.deterministic_facts,
            "diagnosis": f.llm_diagnosis,
            "actionable_fix": f.actionable_fix,
            "affected_node_ids": nodes,
            "affected_edge_ids": edges,
            "evidence_refs": [
                {"file_path": r.file, "start_line": r.start_line, "end_line": r.end_line,
                 "annotation": r.note or r.symbol or ""}
                for r in f.evidence_refs
                if r.file in snippets
            ],
        })

    # --- snapshot diff ---
    d = report.snapshot_diff
    if d is not None:
        classification = _CLASSIFICATION.get(d.classification, "mixed")
        diff = {
            "classification": classification,
            "summary": d.summary,
            "verdict_headline": _CLASSIFICATION_LABEL[classification] + ".",
            "verdict_note": (
                f"{d.new_cycles} new and {d.resolved_cycles} resolved cycle groups, "
                f"{d.new_violations} new and {d.resolved_violations} resolved boundary violations, "
                f"health {d.health_delta:+.1f}, churn {d.churn_delta_pct:+.1f}%."
            ),
            "new_cycles": [], "resolved_cycles": [],
            "emerging_hotspots": [
                {"file_path": s.target, "module": "", "hotspot_score": min(99, round(abs(s.delta_pct))),
                 "churn_growth": f"{s.metric} {s.before:g} → {s.after:g}", "note": s.interpretation}
                for s in d.hotspot_shifts if s.after > s.before
            ],
            "new_layer_violations": [],
            "healthy_refactors": [
                {"module": s.target, "loc_delta": f"{s.metric} {s.before:g} → {s.after:g}",
                 "coupling_delta": f"{s.delta_pct:+.1f}%", "note": s.interpretation}
                for s in d.hotspot_shifts if s.after <= s.before
            ],
        }
        found = re.search(r"\d{4}-\d{2}-\d{2}", d.baseline_label)
        baseline_sha, baseline_label = d.baseline_sha[:7], (found.group(0) if found else "")
        health_delta = d.health_delta
    else:
        classification = "mixed"
        diff = {
            "classification": "mixed",
            "summary": "No baseline snapshot was analysed for this run.",
            "verdict_headline": "No baseline yet.",
            "verdict_note": "Run the engine with --baseline-date 2025-03-01 to compare against the pre-AI snapshot.",
            "new_cycles": [], "resolved_cycles": [], "emerging_hotspots": [],
            "new_layer_violations": [], "healthy_refactors": [],
        }
        baseline_sha, baseline_label, health_delta = "", "", 0.0

    _apply_ai_evidence(diff, report, module_of_file)

    hs = report.health_scores
    cycles = sum(1 for f in report.findings if f.category == "cycle")
    head, emphasis, lede = _headline(hs.overall, cycles, report.findings[0].title if report.findings else None)
    org, _, short = name.partition("/")
    meta = report.meta
    ui_report = {
        "meta": {
            "name": name,
            "short_name": short or name,
            "org": org if short else "",
            "description": description,
            "languages": [lang.capitalize() if lang != "tsx" else "TSX" for lang in meta.languages],
            "total_loc": meta.analyzed_loc,
            "total_files": meta.analyzed_files,
            "total_modules": meta.analyzed_modules,
            "current_commit_sha": meta.commit_sha[:7],
            "current_date": meta.generated_at[:10],
            "baseline_commit_sha": baseline_sha,
            "baseline_date": baseline_label,
            "determinism_hash": meta.determinism_hash,
            "llm_cost_eur": meta.llm_cost_eur,
            "llm_tokens_used": meta.llm_input_tokens + meta.llm_output_tokens,
            "pipeline_runtime_sec": meta.pipeline_runtime_sec,
            "naive_llm": naive_llm_baseline(meta.source_tokens_estimate),
            "import_resolution": {
                lang: round(100 * c["resolved"] / c["internal"]) if c.get("internal") else 100
                for lang, c in sorted(meta.import_resolution.items())
            },
            "snapshot_label": meta.commit_sha[:4],
            "headline": head,
            "headline_emphasis": emphasis,
            "lede": lede,
        },
        "health_scores": {
            "overall_score": hs.overall,
            "coupling_score": hs.coupling,
            "cohesion_score": hs.cohesion,
            "modularity_score": hs.modularity,
            "evolutionary_stability": hs.evolutionary_stability,
            "deltas": {
                "overall_score": health_delta, "coupling_score": 0.0, "cohesion_score": 0.0,
                "modularity_score": 0.0, "evolutionary_stability": 0.0,
            },
        },
        "graph": {"modules": ui_modules, "files": ui_files, "edges": ui_edges},
        "findings": ui_findings,
        "snapshot_diff": diff,
        "file_inspections": {
            fid: insp.model_dump()
            for fid, insp in report.file_inspections.items()
            if fid in chosen
        },
    }
    cited = {r["file_path"] for f in ui_findings for r in f["evidence_refs"]}
    ui_snippets = {path: snippets[path] for path in sorted(cited)}
    summary = {
        "slug": slug,
        "name": name,
        "short_name": short or name,
        "description": description,
        "languages": ui_report["meta"]["languages"],
        "snapshot_label": ui_report["meta"]["snapshot_label"],
        "overall_score": hs.overall,
        "delta": health_delta,
        "classification": classification,
        "classification_label": _CLASSIFICATION_LABEL[classification],
    }
    return ui_report, ui_snippets, summary


class RepoManifestEntry(BaseModel):
    """One row of web/public/data/repositories.json (#29); mirrors RepoSummary in web/src/types.ts."""

    slug: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    name: str = Field(min_length=1)
    short_name: str
    description: str
    languages: list[str]
    snapshot_label: str
    overall_score: float = Field(ge=0.0, le=100.0)
    delta: float
    classification: Literal["healthy_evolution", "mixed", "ai_induced_decay"]
    classification_label: str


def write_ui_bundle(
    out_root: Path,
    report: dict[str, Any],
    snippets: dict[str, str],
    summary: dict[str, Any],
    *,
    commit_topics: CommitTopics | None = None,
) -> None:
    """Write the web bundle, optional commit topics and repository manifest."""
    summary = RepoManifestEntry.model_validate(summary).model_dump()
    slug = summary["slug"]
    target = out_root / slug
    target.mkdir(parents=True, exist_ok=True)
    topic_path = target / "commit_topics.json"
    if commit_topics is not None:
        topic_path.write_text(commit_topics.model_dump_json() + "\n", encoding="utf-8")
        report = {**report, "commit_topics_available": True}
    else:
        topic_path.unlink(missing_ok=True)
    (target / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (target / "code_snippets.json").write_text(json.dumps(snippets, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    index_path = out_root / "repositories.json"
    try:
        entries = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        entries = []
    entries = [e for e in entries if isinstance(e, dict) and e.get("slug") != slug] + [summary]
    order = {"artemis": 0}
    entries.sort(key=lambda e: (order.get(e["slug"], 1), e["slug"]))
    index_path.write_text(json.dumps(entries, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert an engine report into the checkGPT web bundle")
    parser.add_argument("--report", required=True, type=Path, help="native engine report.json")
    parser.add_argument("--snippets", required=True, type=Path, help="native engine code_snippets.json")
    parser.add_argument("--repo-root", type=Path, default=None, help="analysed repository (for test-file detection)")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--name", required=True, help="owner/repo display name")
    parser.add_argument("--description", default="")
    parser.add_argument("--out", required=True, type=Path, help="web data root, e.g. web/public/data")
    args = parser.parse_args(argv)
    report = ArchitectureReport.model_validate_json(args.report.read_text(encoding="utf-8"))
    snippets = json.loads(args.snippets.read_text(encoding="utf-8"))
    ui, ui_snippets, summary = build_ui_bundle(
        report, snippets, slug=args.slug, name=args.name, description=args.description, repo_root=args.repo_root
    )
    write_ui_bundle(args.out, ui, ui_snippets, summary, commit_topics=report.commit_topics)
    size = (args.out / args.slug / "report.json").stat().st_size
    print(f"[checkgpt] wrote {args.out / args.slug} ({size / 1024:.0f} KiB report, {len(ui['findings'])} findings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
