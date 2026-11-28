"""Predictive validation (#9): did maintainers later fix what the detector flagged?

Runs the deterministic detector on an old snapshot, then checks every ranked finding against
the current code and history:

- cycle: resolved when every cut edge (module -> module) is gone at HEAD
- layer_violation: resolved when the import edge source -> target is gone at HEAD
- hotspot: resolved when the file is gone or its total cyclomatic complexity dropped >= 20%
- divergent_change / misplaced_method: resolved when the file is gone or no longer qualifies
  (falls back to the hotspot rule on that file)

For import findings the resolving commit is found with `git log -S<import line>`; for files,
the commit in the window that deleted the most lines of that file. The top 10 resolve rate is
compared with ranks 11-50 as a negative control.

Usage:
    python -m engine.validate_history --repo /path/to/Artemis --before 2025-03-01 [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from engine.diff import resolve_commit_before_date
from engine.filters import discover_source_files
from engine.graph import build_dependency_graph
from engine.models import Finding
from engine.parser import extract_archunit_rules, extract_module_api_rules, parse_source_file
from engine.run import run_pipeline

CC_DROP = 0.20


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=300, errors="replace",
    ).stdout.strip()


def _head_state(repo: Path) -> tuple[set[tuple[str, str]], set[tuple[str, str]], dict[str, int]]:
    archunit: list[Path] = []
    parsed = [parse_source_file(sf) for sf in discover_source_files(repo, archunit_out=archunit)]
    graph = build_dependency_graph(
        parsed,
        archunit_rules=extract_archunit_rules(archunit, repo),
        module_api_rules=extract_module_api_rules(archunit, repo),
    )
    file_edges = {(e.source_file, e.target_file) for e in graph.edges}
    module_edges = {(e.source_module, e.target_module) for e in graph.edges if e.source_module != e.target_module}
    cc = {pf.source.rel_path: sum(m.complexity for m in pf.methods) for pf in parsed}
    return file_edges, module_edges, cc


@lru_cache(maxsize=8)
def _rename_map(repo: Path, base: str) -> dict[str, str]:
    """old path -> path at HEAD for every rename between base and HEAD (computed once per repo)."""
    renames: dict[str, str] = {}
    for line in _git(repo, "log", "--reverse", "-M", "--format=", "--name-status", "--diff-filter=R", f"{base}..HEAD").splitlines():
        cols = line.split("\t")
        if len(cols) == 3 and cols[0].startswith("R"):
            renames[cols[1]] = cols[2]
    return renames


def _renamed_to(repo: Path, base: str, file: str) -> str | None:
    """Follow a file through renames between base and HEAD (a rename is not a fix)."""
    renames, current, seen = _rename_map(repo, base), file, set()
    while current in renames and current not in seen:
        seen.add(current)
        current = renames[current]
    return current if current != file else None


def _import_commit(repo: Path, base: str, file: str, line_text: str) -> str | None:
    if not line_text.strip():
        return None
    out = _git(repo, "log", "--format=%H", "--reverse", f"-S{line_text.strip()}", f"{base}..HEAD", "--", file)
    return out.splitlines()[0] if out else None


def _biggest_change(repo: Path, base: str, file: str) -> str | None:
    best, best_deleted = None, -1
    for block in _git(repo, "log", "--format=@%H", "--numstat", f"{base}..HEAD", "--", file).split("@")[1:]:
        lines = block.strip().splitlines()
        if not lines:
            continue
        deleted = sum(int(c.split("\t")[1]) for c in lines[1:] if c.split("\t")[1:2] and c.split("\t")[1].isdigit())
        if deleted > best_deleted:
            best, best_deleted = lines[0], deleted
    return best


def judge_finding(
    f: Finding, old_root: Path, repo: Path, base: str,
    file_edges: set[tuple[str, str]], module_edges: set[tuple[str, str]], cc: dict[str, int], old_cc: dict[str, int],
) -> dict:
    result = {"id": f.id, "rank": f.rank, "category": f.category, "title": f.title, "resolved": False, "commit": None, "how": ""}
    if f.category == "cycle" and any(e.startswith("mod:") for e in f.affected_edges):
        cuts = [tuple(e[4:].split("->", 1)) for e in f.affected_edges if e.startswith("mod:")]
        gone = [c for c in cuts if c not in module_edges]
        result["resolved"] = len(gone) == len(cuts)
        result["how"] = f"{len(gone)}/{len(cuts)} cut edges removed"
        ref = f.evidence_refs[0] if f.evidence_refs else None
        if ref and gone:
            lines = (old_root / ref.file).read_text(encoding="utf-8", errors="replace").splitlines()
            result["commit"] = _import_commit(repo, base, ref.file, lines[ref.start_line - 1] if ref.start_line <= len(lines) else "")
        return result
    if f.category == "layer_violation" or (f.category == "cycle" and f.affected_edges):
        pairs = [tuple(e[5:].split("->", 1)) for e in f.affected_edges if e.startswith("file:")]
        gone = [p for p in pairs if p not in file_edges]
        result["resolved"] = bool(pairs) and len(gone) == len(pairs)
        result["how"] = f"{len(gone)}/{len(pairs)} import edges removed"
        ref = f.evidence_refs[0] if f.evidence_refs else None
        if ref and result["resolved"]:
            lines = (old_root / ref.file).read_text(encoding="utf-8", errors="replace").splitlines()
            result["commit"] = _import_commit(repo, base, ref.file, lines[ref.start_line - 1] if ref.start_line <= len(lines) else "")
        return result
    file = f.evidence_refs[0].file if f.evidence_refs else None
    if not file:
        return result
    before, after = old_cc.get(file, 0), cc.get(file)
    if after is None:
        renamed = _renamed_to(repo, base, file)
        if renamed and renamed in cc:
            file, after = renamed, cc[renamed]
    if after is None:
        result.update(resolved=True, how="file deleted")
    elif before and (before - after) / before >= CC_DROP:
        result.update(resolved=True, how=f"complexity {before} -> {after}")
    else:
        result["how"] = f"complexity {before} -> {after}"
    if result["resolved"]:
        result["commit"] = _biggest_change(repo, base, file)
    return result


def validate(repo: Path, before: str, top_k: int = 10, pool: int = 50) -> dict:
    repo = repo.resolve()
    base = resolve_commit_before_date(repo, before)
    if not base:
        raise SystemExit(f"no commit before {before}")
    file_edges, module_edges, cc = _head_state(repo)
    with tempfile.TemporaryDirectory(prefix="checkgpt_history_") as tmp:
        old_root = Path(tmp) / "old"
        _git(repo, "worktree", "add", "--detach", "--quiet", str(old_root), base)
        try:
            report = run_pipeline(repo_root=old_root, out_dir=Path(tmp) / "out", top_k=pool,
                                  use_llm=False, enable_embeddings=False, ai_since=None)
            old_cc = {
                pf.source.rel_path: sum(m.complexity for m in pf.methods)
                for pf in (parse_source_file(sf) for sf in discover_source_files(old_root))
                if any(r.file == pf.source.rel_path for f in report.findings for r in f.evidence_refs)
            }
            ranked = sorted(report.findings, key=lambda f: (-f.score, f.id))
            top, counts, rest = [], {}, []
            for f in ranked:  # same 3-per-category rule as production top-K
                if len(top) < top_k and counts.get(f.category, 0) < 3:
                    top.append(f)
                    counts[f.category] = counts.get(f.category, 0) + 1
                else:
                    rest.append(f)
            judged_top = [judge_finding(f, old_root, repo, base, file_edges, module_edges, cc, old_cc) for f in top]
            judged_rest = [judge_finding(f, old_root, repo, base, file_edges, module_edges, cc, old_cc) for f in rest]
        finally:
            _git(repo, "worktree", "remove", "--force", str(old_root))

    def rate(items: list[dict]) -> float:
        return round(100.0 * sum(i["resolved"] for i in items) / len(items), 1) if items else 0.0

    return {
        "base_commit": base, "head_commit": _git(repo, "rev-parse", "HEAD"), "before": before,
        "top_resolved_pct": rate(judged_top), "control_resolved_pct": rate(judged_rest),
        "top": judged_top, "control_size": len(judged_rest),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Predictive validation of detector findings against later history")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--before", default="2025-03-01")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)
    result = validate(args.repo, args.before)
    text = json.dumps(result, indent=1)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(f"top 10 resolved: {result['top_resolved_pct']}% | ranks 11-50 (control): {result['control_resolved_pct']}%")
    for item in result["top"]:
        mark = "FIXED" if item["resolved"] else "open "
        print(f"  {mark} #{item['rank']:>2} {item['category']:<16} {item['title'][:70]} [{item['how']}] {item['commit'] or ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
