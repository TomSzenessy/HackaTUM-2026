"""Phase 3 Bonus Challenge: Pre- vs. Post-March 2025 Snapshot Diff & Drift Classification.

Runs the exact same deterministic pipeline on a historical Git commit (via a safe,
temporary detached `git worktree`) and classifies architectural drift into:
  - Healthy Evolution
  - AI-Induced Decay
  - Mixed
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path

import networkx as nx

from engine.filters import discover_source_files
from engine.git_forensics import analyze_git_history
from engine.graph import build_dependency_graph
from engine.models import ArchitectureReport, DriftClassification, HotspotShift, SnapshotDiff
from engine.parser import extract_archunit_rules, extract_module_api_rules, parse_source_file
from engine.scoring import compute_health_scores


_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _before_bound(iso_date: str) -> str:
    """A bare date means 'end of that day'; a value that already carries a time is used as given (#20)."""
    value = iso_date.strip()
    return f"{value} 23:59:59" if _DATE_ONLY.match(value) else value


def resolve_commit_before_date(repo_root: Path, iso_date: str) -> str | None:
    """Resolve the latest commit SHA on or before `iso_date` ('2025-02-28' or '2025-02-28 12:00:00')."""
    try:
        res = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root),
                "rev-list",
                "-n",
                "1",
                f"--before={_before_bound(iso_date)}",
                "HEAD",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        sha = res.stdout.strip()
        return sha or None
    except Exception:
        return None


def _analyze_snapshot_metrics(repo_path: Path, snapshot_ref: str, max_commits: int = 1000) -> dict:
    """Run deterministic Stages 1-5 on a worktree checkout and return comparable metrics."""
    archunit_files: list[Path] = []
    source_files = discover_source_files(repo_path, archunit_out=archunit_files)
    archunit_rules = extract_archunit_rules(archunit_files, repo_path)
    module_api_rules = extract_module_api_rules(archunit_files, repo_path)
    parsed = [parse_source_file(sf) for sf in source_files]
    graph = build_dependency_graph(parsed, archunit_rules=archunit_rules, module_api_rules=module_api_rules)
    tracked = {pf.source.rel_path for pf in parsed}
    direct_pairs = {(e.source_file, e.target_file) for e in graph.edges}
    git_data = analyze_git_history(
        repo_root=repo_path,
        tracked_files=tracked,
        direct_import_pairs=direct_pairs,
        snapshot="HEAD",
        max_commits=max_commits,
    )
    health = compute_health_scores(parsed, graph, git_data)

    cycle_sigs = {frozenset(scc) for scc in graph.module_cycles}
    violation_sigs = {
        (e.source_file, e.target_file)
        for e in graph.edges
        if e.is_layer_violation or e.is_archunit_violation
    }
    avg_churn = sum(git_data.file_churn.values()) / max(1, len(parsed))
    return {
        "sha": git_data.commit_sha,
        "loc": sum(pf.loc for pf in parsed),
        "health": health.overall,
        "health_scores": health,
        "cycle_sigs": cycle_sigs,
        "violation_sigs": violation_sigs,
        "avg_churn": avg_churn,
        "files_by_id": file_metrics(parsed),
    }


def file_metrics(parsed_files: Iterable) -> dict[str, dict[str, float]]:
    """Comparable per-file metrics without building the full report graph models (#20)."""
    return {
        pf.source.rel_path: {"loc": float(pf.loc), "lcom": float(pf.lcom)}
        for pf in parsed_files
    }


def module_sccs(edges: Iterable[tuple[str, str]]) -> set[frozenset[str]]:
    """Strongly connected module groups (size >= 2) from directed module edges."""
    graph = nx.DiGraph()
    graph.add_edges_from((a, b) for a, b in edges if a != b)
    return {frozenset(c) for c in nx.strongly_connected_components(graph) if len(c) > 1}


def count_cycle_changes(
    baseline: set[frozenset[str]], current: set[frozenset[str]]
) -> tuple[int, int]:
    """(new, resolved) cycles, comparing whole SCCs: a 6-module SCC counts once, a reshuffled pair counts both ways (#20)."""
    return len(current - baseline), len(baseline - current)


def rank_hotspot_shifts(shifts: list[HotspotShift], sizes: dict[str, float]) -> list[HotspotShift]:
    """Order shifts by absolute impact in lines: LOC growth by its delta, an LCOM change weighted by file size (#20)."""

    def impact(shift: HotspotShift) -> float:
        if shift.metric == "LOC":
            return abs(shift.after - shift.before)
        return abs(shift.after - shift.before) * sizes.get(shift.target, 0.0)

    return sorted(shifts, key=lambda s: (-impact(s), s.target, s.metric))


def classify_drift(
    new_cycles: int,
    resolved_cycles: int,
    new_violations: int,
    resolved_violations: int,
    health_delta: float,
    churn_delta_pct: float,
) -> DriftClassification:
    """Deterministically classify architectural evolution between two snapshots."""
    net_cycles = new_cycles - resolved_cycles
    net_violations = new_violations - resolved_violations

    decay_signals = 0
    healthy_signals = 0

    if net_cycles > 0:
        decay_signals += 2
    elif net_cycles < 0:
        healthy_signals += 2

    if net_violations > 0:
        decay_signals += 2
    elif net_violations < 0:
        healthy_signals += 2

    if health_delta <= -2.0:
        decay_signals += 2
    elif health_delta >= 2.0:
        healthy_signals += 2

    if churn_delta_pct >= 20.0 and health_delta < 0:
        decay_signals += 1
    elif churn_delta_pct <= -5.0 and health_delta >= 0:
        healthy_signals += 1

    if decay_signals >= 2 and decay_signals > healthy_signals:
        return "AI-Induced Decay"
    if healthy_signals >= 2 and healthy_signals > decay_signals:
        return "Healthy Evolution"
    return "Mixed"


def compute_snapshot_diff(
    repo_root: Path,
    current_report: ArchitectureReport,
    baseline_ref: str,
    baseline_label: str | None = None,
    max_commits: int = 1000,
) -> SnapshotDiff:
    """Run the exact same deterministic pipeline on `baseline_ref` in a clean temp git worktree."""
    repo_root = repo_root.resolve()
    with tempfile.TemporaryDirectory(prefix="checkgpt_baseline_") as tmp_dir:
        wt_path = Path(tmp_dir) / "baseline"
        subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "add", "--detach", str(wt_path), baseline_ref],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        try:
            base = _analyze_snapshot_metrics(wt_path, baseline_ref, max_commits=max_commits)
        finally:
            subprocess.run(
                ["git", "-C", str(repo_root), "worktree", "remove", "--force", str(wt_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )

    curr_sccs = module_sccs(
        (e.source, e.target)
        for e in current_report.graph.edges
        if e.level == "module" and e.edge_type != "cochange"
    )
    new_cycles, resolved_cycles = count_cycle_changes(base["cycle_sigs"], curr_sccs)

    curr_violation_sigs = {
        (e.source, e.target)
        for e in current_report.graph.edges
        if e.level == "file" and e.is_violation
    }
    new_violations = len(curr_violation_sigs - base["violation_sigs"])
    resolved_violations = len(base["violation_sigs"] - curr_violation_sigs)

    curr_avg_churn = sum(f.churn for f in current_report.graph.files) / max(
        1, len(current_report.graph.files)
    )
    base_avg_churn = base["avg_churn"]
    churn_delta_pct = (
        round(((curr_avg_churn - base_avg_churn) / base_avg_churn) * 100.0, 1)
        if base_avg_churn > 0
        else 0.0
    )
    loc_delta = current_report.meta.analyzed_loc - base["loc"]
    health_delta = round(current_report.health_scores.overall - base["health"], 1)

    classification = classify_drift(
        new_cycles=new_cycles,
        resolved_cycles=resolved_cycles,
        new_violations=new_violations,
        resolved_violations=resolved_violations,
        health_delta=health_delta,
        churn_delta_pct=churn_delta_pct,
    )

    # Identify top hotspot shifts across files present in both snapshots
    shifts: list[HotspotShift] = []
    for f in current_report.graph.files:
        bf = base["files_by_id"].get(f.id)
        if not bf:
            continue
        if bf["loc"] > 0 and abs(f.loc - bf["loc"]) >= 20:
            pct = round(((f.loc - bf["loc"]) / bf["loc"]) * 100.0, 1)
            shifts.append(
                HotspotShift(
                    target=f.label,
                    metric="LOC",
                    before=float(bf["loc"]),
                    after=float(f.loc),
                    delta_pct=pct,
                    interpretation=(
                        "File expanded rapidly without decomposition."
                        if pct > 0
                        else "File trimmed via modular extraction."
                    ),
                )
            )
        if abs(f.lcom - bf["lcom"]) >= 0.08:
            pct = round(((f.lcom - bf["lcom"]) / max(0.05, bf["lcom"])) * 100.0, 1)
            shifts.append(
                HotspotShift(
                    target=f.label,
                    metric="LCOM",
                    before=round(bf["lcom"], 2),
                    after=round(f.lcom, 2),
                    delta_pct=pct,
                    interpretation=(
                        "Cohesion degraded as unrelated responsibilities accumulated."
                        if f.lcom > bf["lcom"]
                        else "Cohesion improved after refactoring."
                    ),
                )
            )

    sizes = {f.label: float(f.loc) for f in current_report.graph.files}
    shifts = rank_hotspot_shifts(shifts, sizes)[:5]

    summary = (
        f"Between {baseline_label or baseline_ref} and {current_report.meta.snapshot}, "
        f"analyzed LOC changed by {loc_delta:+,} ({health_delta:+.1f} overall health). "
        f"Detected +{new_cycles} new / -{resolved_cycles} resolved module cycles and "
        f"+{new_violations} new / -{resolved_violations} resolved boundary violations."
    )

    return SnapshotDiff(
        baseline_label=baseline_label or f"Baseline ({baseline_ref[:10]})",
        current_label=current_report.meta.snapshot,
        baseline_sha=base["sha"],
        current_sha=current_report.meta.commit_sha,
        new_cycles=new_cycles,
        resolved_cycles=resolved_cycles,
        new_violations=new_violations,
        resolved_violations=resolved_violations,
        churn_delta_pct=churn_delta_pct,
        loc_delta=loc_delta,
        health_delta=health_delta,
        classification=classification,
        summary=summary,
        hotspot_shifts=shifts,
        baseline_health=base["health_scores"],
    )
