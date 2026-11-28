"""PR mode (#12): what does one change do to the architecture?

Builds the deterministic dependency graph (stages 1-3, no git history, no LLM) for a base and a
head ref in temporary detached worktrees, then reports new/removed cross-module dependencies,
module cycles, and boundary violations, each with file:line evidence from the head side.

Usage:
    python -m engine.pr_check --repo /path/to/Artemis --base origin/develop --head HEAD
    python -m engine.pr_check --repo . --base main --head feature --json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from engine.filters import discover_source_files
from engine.graph import GraphAnalysis, build_dependency_graph
from engine.parser import extract_archunit_rules, extract_module_api_rules, parse_source_file
from engine.roles import classify_roles
from engine.scoring import module_cycle_cuts


@dataclass
class Snapshot:
    module_edges: dict[tuple[str, str], list[tuple[str, int]]]  # (src, tgt) -> [(file, line)]
    violations: dict[tuple[str, str], tuple[int, str]]  # (src_file, tgt_file) -> (line, rule)
    cycles: set[frozenset[str]]


@dataclass
class PrReport:
    base: str
    head: str
    new_dependencies: list[dict] = field(default_factory=list)
    removed_dependencies: list[dict] = field(default_factory=list)
    new_cycles: list[list[str]] = field(default_factory=list)
    resolved_cycles: list[list[str]] = field(default_factory=list)
    new_violations: list[dict] = field(default_factory=list)
    resolved_violations: list[dict] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return any((self.new_dependencies, self.removed_dependencies, self.new_cycles,
                    self.resolved_cycles, self.new_violations, self.resolved_violations))

    def verdict(self) -> str:
        if not self.changed:
            return "No architecture change: same module dependencies, cycles and boundary violations."
        parts = []
        for label, items in (
            ("adds {} cross-module dependenc{}", self.new_dependencies),
            ("removes {} cross-module dependenc{}", self.removed_dependencies),
            ("creates {} module cycle{}", self.new_cycles),
            ("resolves {} module cycle{}", self.resolved_cycles),
            ("introduces {} boundary violation{}", self.new_violations),
            ("fixes {} boundary violation{}", self.resolved_violations),
        ):
            if items:
                n = len(items)
                suffix = ("y" if n == 1 else "ies") if "dependenc" in label else ("" if n == 1 else "s")
                parts.append(label.format(n, suffix))
        return "This change " + ", ".join(parts) + "."


def snapshot_of(repo: Path) -> Snapshot:
    archunit: list[Path] = []
    sources = discover_source_files(repo, archunit_out=archunit)
    parsed = [parse_source_file(sf) for sf in sources]
    graph: GraphAnalysis = build_dependency_graph(
        parsed,
        archunit_rules=extract_archunit_rules(archunit, repo),
        module_api_rules=extract_module_api_rules(archunit, repo),
    )
    module_edges: dict[tuple[str, str], list[tuple[str, int]]] = {}
    violations: dict[tuple[str, str], tuple[int, str]] = {}
    for e in graph.edges:
        if e.source_module != e.target_module:
            module_edges.setdefault((e.source_module, e.target_module), []).append((e.source_file, e.import_line))
        if e.is_layer_violation or e.is_archunit_violation:
            violations[(e.source_file, e.target_file)] = (e.import_line, e.rule_violated or "boundary")
    cycles = {frozenset(scc) for scc, _cuts, _n, _imports in module_cycle_cuts(graph, classify_roles(parsed))}
    return Snapshot(module_edges, violations, cycles)


def _worktree_snapshot(repo: Path, ref: str) -> Snapshot:
    with tempfile.TemporaryDirectory(prefix="checkgpt_pr_") as tmp:
        path = Path(tmp) / "wt"
        subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-C", str(repo), "worktree", "add", "--detach", "--quiet",
             str(path), "--end-of-options", ref],
            check=True, capture_output=True, text=True, timeout=120,
        )
        try:
            return snapshot_of(path)
        finally:
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(path)],
                           capture_output=True, text=True, timeout=60)


def compare(base: Snapshot, head: Snapshot, base_ref: str = "base", head_ref: str = "head") -> PrReport:
    report = PrReport(base=base_ref, head=head_ref)
    for key in sorted(set(head.module_edges) - set(base.module_edges)):
        refs = sorted(head.module_edges[key])
        report.new_dependencies.append({"from": key[0], "to": key[1], "imports": len(refs),
                                        "evidence": [f"{f}:{line}" for f, line in refs[:3]]})
    for key in sorted(set(base.module_edges) - set(head.module_edges)):
        report.removed_dependencies.append({"from": key[0], "to": key[1], "imports": len(base.module_edges[key])})
    report.new_cycles = [sorted(c) for c in sorted(head.cycles - base.cycles, key=sorted)]
    report.resolved_cycles = [sorted(c) for c in sorted(base.cycles - head.cycles, key=sorted)]
    for key in sorted(set(head.violations) - set(base.violations)):
        line, rule = head.violations[key]
        report.new_violations.append({"file": key[0], "line": line, "imports": key[1], "rule": rule})
    for key in sorted(set(base.violations) - set(head.violations)):
        report.resolved_violations.append({"file": key[0], "imports": key[1], "rule": base.violations[key][1]})
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Architecture changes introduced between two git refs")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    report = compare(_worktree_snapshot(repo, args.base), _worktree_snapshot(repo, args.head), args.base, args.head)
    if args.json:
        print(json.dumps({"verdict": report.verdict(), **report.__dict__}, indent=1))
    else:
        print(report.verdict())
        for d in report.new_dependencies[:10]:
            print(f"  + {d['from']} -> {d['to']} ({d['imports']} import(s)): {', '.join(d['evidence'])}")
        for c in report.new_cycles:
            print(f"  ! new cycle: {' <-> '.join(c)}")
        for v in report.new_violations[:10]:
            print(f"  ! {v['file']}:{v['line']} -> {v['imports']} ({v['rule']})")
    return 1 if report.new_cycles or report.new_violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
