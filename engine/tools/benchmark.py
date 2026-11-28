"""Seeded-defect benchmark (#10): how many known, injected problems does the detector rank?

In a throwaway worktree of the repository (history intact, so churn is real) the benchmark
injects deterministic defects into the working tree, runs the deterministic pipeline (no LLM,
no embeddings) and reports the rank of each seeded defect and recall@10 / recall@50:

- cycle: an import from module A into module B where B already depends on A and the two are not
  yet in one cycle group
- layer_violation: a domain-layer file importing a service-layer class
- hotspot: a 25-branch method appended to a widely imported logic file

Usage:
    python -m engine.tools.benchmark --repo /path/to/Artemis --per-kind 5
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

import networkx as nx

from engine.analysis.filters import discover_source_files
from engine.analysis.graph import build_dependency_graph
from engine.analysis.parser import parse_source_file
from engine.core.code import ParsedFile
from engine.analysis.roles import classify_roles
from engine.run import run_pipeline

MARKER = "checkgpt-seeded-defect"


@dataclass
class Seed:
    kind: str
    file: str
    target: str  # imported file (cycle/violation) or "" (hotspot)
    detail: str
    modules: tuple[str, str] = ("", "")  # cycle seeds: the two modules the seed joins into one cycle group
    rank: int | None = None


def _fqn(pf: ParsedFile) -> str:
    return f"{pf.package_name}.{PurePosixPath(pf.source.rel_path).stem}"


def _insert_import(path: Path, fqn: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    at = next((i + 1 for i, l in enumerate(lines) if l.startswith("package ")), 0)
    lines.insert(at, f"import {fqn}; // {MARKER}\n")
    path.write_text("".join(lines), encoding="utf-8")


def plan_seeds(parsed: list[ParsedFile], per_kind: int) -> list[Seed]:
    java = [pf for pf in parsed if pf.source.language == "java" and pf.package_name and pf.classes]
    graph = build_dependency_graph(java)
    roles = classify_roles(java)
    mod_graph = nx.DiGraph()
    mod_graph.add_edges_from((e.source_module, e.target_module) for e in graph.edges if e.source_module != e.target_module)
    scc_of = {m: i for i, c in enumerate(nx.strongly_connected_components(mod_graph)) for m in c}
    by_module: dict[str, list[ParsedFile]] = {}
    for pf in sorted(java, key=lambda p: (-graph.file_fan_in.get(p.source.rel_path, 0), p.source.rel_path)):
        if roles.get(pf.source.rel_path) == "logic":
            by_module.setdefault(pf.source.module, []).append(pf)

    seeds: list[Seed] = []
    used: set[str] = set()
    for b, a in sorted(mod_graph.edges()):
        if len([s for s in seeds if s.kind == "cycle"]) >= per_kind:
            break
        if scc_of.get(a) == scc_of.get(b) or not by_module.get(a) or not by_module.get(b):
            continue
        src, tgt = by_module[a][0], by_module[b][-1]
        if src.source.rel_path in used:
            continue
        used.add(src.source.rel_path)
        seeds.append(Seed("cycle", src.source.rel_path, tgt.source.rel_path, f"{a} -> {b} closes {b} -> {a}", (a, b)))

    domain = [pf for pf in java if pf.source.layer == "domain" and pf.source.rel_path not in used]
    service = [pf for pf in java if pf.source.layer == "service"]
    for i, pf in enumerate(sorted(domain, key=lambda p: p.source.rel_path)[:per_kind]):
        tgt = sorted(service, key=lambda p: p.source.rel_path)[i % max(1, len(service))] if service else None
        if tgt is None:
            break
        used.add(pf.source.rel_path)
        seeds.append(Seed("layer_violation", pf.source.rel_path, tgt.source.rel_path, "domain imports service"))

    widely_used = [p for ps in by_module.values() for p in ps[:3] if p.source.rel_path not in used]
    widely_used.sort(key=lambda p: (-graph.file_fan_in.get(p.source.rel_path, 0), p.source.rel_path))
    for pf in widely_used[:per_kind]:
        used.add(pf.source.rel_path)
        seeds.append(Seed("hotspot", pf.source.rel_path, "", "25-branch method appended"))
    return seeds


def apply_seeds(root: Path, seeds: list[Seed], fqn_by_path: dict[str, str]) -> None:
    for s in seeds:
        path = root / s.file
        if s.kind in ("cycle", "layer_violation"):
            _insert_import(path, fqn_by_path[s.target])
        else:
            text = path.read_text(encoding="utf-8").rstrip()
            branches = "\n".join(f"        if (x == {i}) {{ y += {i}; }}" for i in range(25))
            method = f"\n    // {MARKER}\n    int checkgptSeeded(int x) {{\n        int y = 0;\n{branches}\n        return y;\n    }}\n}}\n"
            path.write_text(text[: text.rfind("}")] + method, encoding="utf-8")


def match_rank(seed: Seed, findings: list) -> int | None:
    for f in findings:
        if seed.kind == "hotspot" and f.category == "hotspot" and any(r.file == seed.file for r in f.evidence_refs):
            return f.rank
        if seed.kind == "layer_violation" and f.category == "layer_violation" and \
                f"file:{seed.file}->{seed.target}" in f.affected_edges:
            return f.rank
        # A cycle seed is found when one cycle finding now groups both modules (they were not in one
        # cycle group before seeding); the finding cites only its thinnest cut edges as evidence.
        if seed.kind == "cycle" and f.category == "cycle" and set(seed.modules) <= set(f.affected_nodes):
            return f.rank
    return None


def run_benchmark(repo: Path, per_kind: int = 5, pool: int = 1000) -> dict:
    repo = repo.resolve()
    with tempfile.TemporaryDirectory(prefix="checkgpt_bench_") as tmp:
        root = Path(tmp) / "wt"
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", str(repo), "worktree", "add", "--detach",
                        "--quiet", str(root), "HEAD"], check=True, capture_output=True, text=True, timeout=300)
        try:
            parsed = [parse_source_file(sf) for sf in discover_source_files(root)]
            fqn_by_path = {pf.source.rel_path: _fqn(pf) for pf in parsed if pf.package_name}
            seeds = plan_seeds(parsed, per_kind)
            apply_seeds(root, seeds, fqn_by_path)
            report = run_pipeline(repo_root=root, out_dir=Path(tmp) / "out", top_k=pool,
                                  use_llm=False, enable_embeddings=False, ai_since=None)
        finally:
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(root)],
                           capture_output=True, text=True, timeout=120)
    for s in seeds:
        s.rank = match_rank(s, report.findings)
    n = max(1, len(seeds))
    return {
        "seeds": len(seeds),
        "recall_at_10": round(sum(1 for s in seeds if s.rank and s.rank <= 10) / n, 3),
        "recall_at_50": round(sum(1 for s in seeds if s.rank and s.rank <= 50) / n, 3),
        "detected_any_rank": round(sum(1 for s in seeds if s.rank) / n, 3),
        "by_kind": {k: [asdict(s) for s in seeds if s.kind == k] for k in ("cycle", "layer_violation", "hotspot")},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seeded-defect recall benchmark")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--per-kind", type=int, default=5)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)
    result = run_benchmark(args.repo, args.per_kind)
    text = json.dumps(result, indent=1)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(f"seeded {result['seeds']} defects | recall@10 {result['recall_at_10']} | recall@50 {result['recall_at_50']} "
          f"| detected at any rank {result['detected_any_rank']}")
    for kind, items in result["by_kind"].items():
        for s in items:
            print(f"  {kind:<16} rank {s['rank'] or '-':>3}  {s['file']}  ({s['detail']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
