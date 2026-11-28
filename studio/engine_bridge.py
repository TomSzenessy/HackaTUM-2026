"""Seam connecting Studio to the canonical engine capabilities:
- Language plugin cross-file linking (Patrick: Python packages, C++ out-of-line methods) (#60)
- Full intended-architecture rule provenance and module-level intended graph (#61, #39)
- Commit-topic divergent change analysis (Max: #50)
- Git-declared AI-assistance evidence (#8) and Pre-/Post-March 2025 Snapshot Diff (#20)
- Embedded DuckDB 6-table persistence (files_and_methods, dependency_edges, commit_history, vectors, intended_*)
"""
from __future__ import annotations

import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from engine.analysis.roles import classify_roles
from engine.core.db import AnalysisDB
from engine.core.models import HotspotShift
from engine.evaluation.embeddings import assign_commit_topics, commit_topic_threshold
from engine.history.ai_evidence import analyze_ai_assistance
from engine.history.commit_topics import _GENERIC_SUBJECT, _commit_url_prefix, build_commit_topics
from engine.history.diff import (
    _analyze_snapshot_metrics,
    classify_drift,
    count_cycle_changes,
    rank_hotspot_shifts,
    resolve_commit_before_date,
)
from engine.intended.storage import edge_rule_names, intended_module_edge_rows, intended_rule_rows
from engine.languages import plugin_for
from studio import api


def link_parsed(units: dict) -> None:
    """Run engine language-plugin cross-file linking (Python package roots, C++ out-of-line classes)."""
    parsed = [u.parsed for u in units.values()]
    seen_plugins = set()
    for pf in parsed:
        try:
            plugin = plugin_for(pf.source.language)
        except ValueError:
            continue
        if plugin.name in seen_plugins:
            continue
        seen_plugins.add(plugin.name)
        link_fn = getattr(plugin, "link", None)
        if callable(link_fn):
            parsed = link_fn(parsed)
    for pf in parsed:
        unit = units.get(pf.source.rel_path)
        if unit is not None:
            unit.parsed = pf
            if pf.package_name:
                unit.package = pf.package_name


def build_rule_provenance(root: Path, found_rules: dict[str, list[Path]], intended, comparison, midx: dict[str, int]) -> dict:
    """Complete provenance of every rule source found and every rule read, documented, or skipped (#61)."""
    root = Path(root).resolve()
    violations_by_rule = Counter(
        rule.name for violation in comparison.violations
        for rule in (violation.declared, violation.convention) if rule is not None
    )

    def rel(path: Path) -> str:
        try:
            return path.resolve().relative_to(root).as_posix()
        except ValueError:
            return str(path)

    sources = {kind: {rel(path) for path in paths} for kind, paths in found_rules.items() if paths}
    discovered = set().union(*sources.values())
    for rule in intended.rules:
        if rule.file and rule.file not in discovered:
            sources.setdefault(rule.provider or "other", set()).add(rule.file)

    def row(r) -> dict:
        return {
            "name": r.name,
            "message": r.message,
            "declared": bool(r.declared),
            "provider": r.provider,
            "kind": r.kind,
            "file": r.file,
            "line": r.line,
            "violations": violations_by_rule.get(r.name, 0),
        }

    enforced = [row(r) for r in intended.rules if r.enforced and r.active]
    documented = [row(r) for r in intended.rules if not r.enforced]
    unreadable = [row(r) for r in intended.rules if r.enforced and not r.active]
    intended_edges = []
    for u, v, data in sorted(intended.resolved_module_graph.edges(data=True)):
        if u in midx and v in midx:
            intended_edges.append([
                midx[u],
                midx[v],
                data.get("constraint", "forbidden"),
                list(data.get("rules", ()))[:6],
            ])
    return {
        "sources": [{"kind": kind, "files": sorted(files)} for kind, files in sorted(sources.items())],
        "providers": list(intended.providers_used),
        "rules": enforced,
        "documented": documented,
        "unreadable": unreadable,
        "intendedEdges": intended_edges[:300],
    }


def extract_commit_topics(
    root: Path,
    history,
    parsed: list,
    graph,
    paths: list[str],
    idx: dict[str, int],
    cfg: dict,
    usage: api.Usage,
) -> dict | None:
    """Cluster commit subjects per file to expose Divergent Change (#50).

    Uses Studio's cached embedding API when `meaning=True` (tracked in `usage`) and falls back
    to the engine's deterministic local TF-IDF clustering when `meaning=False` or offline.
    """
    if not history.commits:
        return None
    roles = classify_roles(parsed)
    run = cfg["run"]
    if run.get("meaning"):
        entries = []
        by_subject: dict[str, list[dict]] = {}
        for commit in history.commits:
            file_ids = [idx[p] for p in commit.files if p in idx]
            entry = {"sha": commit.sha, "subject": commit.subject, "files": file_ids, "topic": None, "skipped": None}
            entries.append(entry)
            if commit.mass_change:
                entry["skipped"] = "mass_change"
            elif commit.rename_only:
                entry["skipped"] = "rename_only"
            elif not file_ids:
                entry["skipped"] = "no_files"
            elif not commit.subject:
                entry["skipped"] = "empty_subject"
            elif _GENERIC_SUBJECT.fullmatch(commit.subject):
                entry["skipped"] = "generic_subject"
            else:
                by_subject.setdefault(commit.subject, []).append(entry)
        if by_subject:
            subjects = list(by_subject)
            try:
                vecs = api.embed(subjects, cfg["embedding"], run["embeddingModel"], run["embeddingDim"], usage)
                topics = assign_commit_topics(vecs.tolist(), commit_topic_threshold("openai"))
                for subject, topic in zip(subjects, topics):
                    for entry in by_subject[subject]:
                        entry["topic"] = topic
                touched = {fid for e in entries if e["topic"] is not None for fid in e["files"]}
                return {
                    "snapshot": history.commit_sha,
                    "backend": "openai",
                    "model": run["embeddingModel"],
                    "commitUrlPrefix": _commit_url_prefix(root),
                    "shallow": bool(history.shallow),
                    "roles": {str(fid): roles.get(paths[fid], "logic") for fid in sorted(touched)},
                    "commits": entries,
                }
            except Exception as error:
                from studio.pipeline import Cancelled  # late import: pipeline imports this module
                if isinstance(error, Cancelled):
                    raise  # a cancelled run must stop, not fall back (#70)
                # fall through to deterministic local-tfidf below

    ct = build_commit_topics(
        root,
        "HEAD",
        history,
        roles,
        graph.file_fan_in,
        backend="local-tfidf",
    )
    if ct is None:
        return None
    entries = [
        {
            "sha": c.sha,
            "subject": c.subject,
            "files": [idx[p] for p in c.files if p in idx],
            "topic": c.topic,
            "skipped": c.skipped,
        }
        for c in ct.commits
    ]
    touched = {fid for e in entries if e["topic"] is not None for fid in e["files"]}
    return {
        "snapshot": ct.snapshot,
        "backend": ct.embedding_backend,
        "model": ct.embedding_model,
        "commitUrlPrefix": ct.commit_url_prefix,
        "shallow": ct.shallow,
        "roles": {str(fid): roles.get(paths[fid], "logic") for fid in sorted(touched)},
        "commits": entries,
    }


def extract_ai_evidence(root: Path, since: str, paths: list[str], idx: dict[str, int]) -> dict | None:
    """Git-declared AI-assisted commits since `since` (#8)."""
    if not since:
        return None
    ev = analyze_ai_assistance(root, since, set(paths))
    if ev.commits_total == 0:
        return None
    return {
        "since": ev.since,
        "commitsTotal": ev.commits_total,
        "aiCommits": ev.ai_commits,
        "aiSharePct": ev.ai_share_pct,
        "tools": ev.tools,
        "monthly": ev.monthly,
        "avgLinesAi": ev.avg_lines_ai,
        "avgLinesOther": ev.avg_lines_other,
        "files": [
            [idx[row.file], row.ai_commits, row.commits, row.tools]
            for row in ev.files[:40]
            if row.file in idx
        ],
    }


def _snapshot_metrics(root: Path, sha: str, max_commits: int) -> dict:
    """Engine metrics of one commit, analysed in a temporary detached worktree."""
    with tempfile.TemporaryDirectory(prefix="checkgpt_studio_snap_") as tmp_dir:
        wt_path = Path(tmp_dir) / "snapshot"
        subprocess.run(
            ["git", "-C", str(root), "worktree", "add", "--detach", str(wt_path), sha],
            check=True, capture_output=True, text=True, timeout=60,
        )
        try:
            return _analyze_snapshot_metrics(wt_path, sha, max_commits=max_commits)
        finally:
            subprocess.run(
                ["git", "-C", str(root), "worktree", "remove", "--force", str(wt_path)],
                capture_output=True, text=True, timeout=30,
            )


def extract_snapshot_evolution(
    root: Path,
    baseline_date: str,
    idx: dict[str, int],
    max_commits: int = 1000,
    cancelled=lambda: False,
) -> dict | None:
    """Compare HEAD against the latest commit on or before `baseline_date` (#20).

    Both commits go through the same engine analysis in clean worktrees (#70): comparing the engine's
    baseline with Studio's own HEAD model reported renamed modules as new and resolved cycles."""
    if not baseline_date:
        return None
    root = Path(root).resolve()
    baseline_sha = resolve_commit_before_date(root, baseline_date)
    if not baseline_sha:
        return None
    try:
        head_full = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True, timeout=10,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return None
    if baseline_sha == head_full:
        return None

    from studio.pipeline import Cancelled  # late import: pipeline imports this module
    snapshots = {}
    for name, sha in (("base", baseline_sha), ("head", head_full)):
        if cancelled():
            raise Cancelled()
        try:
            snapshots[name] = _snapshot_metrics(root, sha, min(max_commits, 1000))
        except Exception:
            return None
    base, head = snapshots["base"], snapshots["head"]

    new_cycles, resolved_cycles = count_cycle_changes(base["cycle_sigs"], head["cycle_sigs"])
    new_violations = len(head["violation_sigs"] - base["violation_sigs"])
    resolved_violations = len(base["violation_sigs"] - head["violation_sigs"])

    curr_avg_churn = head["avg_churn"]
    base_avg_churn = base["avg_churn"]
    churn_delta_pct = round(((curr_avg_churn - base_avg_churn) / base_avg_churn) * 100.0, 1) if base_avg_churn > 0 else 0.0
    curr_loc = head["loc"]
    loc_delta = curr_loc - base["loc"]
    health_delta = round(head["health"] - base["health"], 1)
    classification = classify_drift(
        new_cycles=new_cycles,
        resolved_cycles=resolved_cycles,
        new_violations=new_violations,
        resolved_violations=resolved_violations,
        health_delta=health_delta,
        churn_delta_pct=churn_delta_pct,
    )

    shifts: list[HotspotShift] = []
    sizes: dict[str, float] = {}
    for rel, hf in sorted(head["files_by_id"].items()):
        bf = base["files_by_id"].get(rel)
        if not bf:
            continue
        loc, lcom = hf["loc"], hf["lcom"]
        sizes[rel] = float(loc)
        if bf["loc"] > 0 and abs(loc - bf["loc"]) >= 20:
            delta_pct = round(((loc - bf["loc"]) / bf["loc"]) * 100.0, 1)
            shifts.append(HotspotShift(
                target=rel, metric="LOC", before=float(bf["loc"]), after=float(loc), delta_pct=delta_pct,
                interpretation="Grew rapidly without decomposition." if delta_pct > 0 else "Trimmed via modular extraction.",
            ))
        if abs(lcom - bf["lcom"]) >= 0.08:
            delta_pct = round(((lcom - bf["lcom"]) / max(0.05, bf["lcom"])) * 100.0, 1)
            shifts.append(HotspotShift(
                target=rel, metric="LCOM", before=round(bf["lcom"], 2), after=round(lcom, 2), delta_pct=delta_pct,
                interpretation="Cohesion degraded as responsibilities piled up." if lcom > bf["lcom"] else "Cohesion improved.",
            ))
    top_shifts = rank_hotspot_shifts(shifts, sizes)[:8]

    return {
        "baselineDate": baseline_date,
        "baselineSha": base["sha"],
        "currentSha": head["sha"],
        "classification": classification,
        "locBefore": base["loc"],
        "locAfter": curr_loc,
        "locDelta": loc_delta,
        "healthBefore": round(base["health"], 1),
        "healthAfter": round(head["health"], 1),
        "healthDelta": health_delta,
        "newCycles": new_cycles,
        "resolvedCycles": resolved_cycles,
        "newViolations": new_violations,
        "resolvedViolations": resolved_violations,
        "churnDeltaPct": churn_delta_pct,
        "summary": (
            f"Since {baseline_date}: {loc_delta:+,} LOC, engine health {health_delta:+.1f} pts, "
            f"+{new_cycles}/-{resolved_cycles} module cycles, +{new_violations}/-{resolved_violations} rule violations."
        ),
        "hotspotShifts": [
            {
                "file": idx.get(s.target),
                "path": s.target,
                "metric": s.metric,
                "before": s.before,
                "after": s.after,
                "deltaPct": s.delta_pct,
                "interpretation": s.interpretation,
            }
            for s in top_shifts
        ],
    }


def persist_duckdb(
    db_path: Path,
    snapshot: str,
    parsed: list,
    graph,
    history,
    intended,
    comparison,
    vectors: tuple[list[str], object] | None = None,
) -> None:
    """Persist the 4 core tables + 2 intended-architecture tables into an embedded DuckDB file."""
    db = AnalysisDB(db_path)
    try:
        db.clear_snapshot(snapshot)
        fm_rows = []
        for pf in parsed:
            rel = pf.source.rel_path
            fan_in = graph.file_fan_in.get(rel, 0)
            fan_out = graph.file_fan_out.get(rel, 0)
            churn = history.file_churn.get(rel, 0)
            file_complexity = sum(m.complexity for m in pf.methods) or 1
            fm_rows.append((
                f"{snapshot}:file:{rel}", snapshot, rel, pf.source.module, pf.source.language,
                pf.classes[0].name if pf.classes else None, None, 1, pf.total_lines, pf.loc,
                pf.lcom, fan_in, fan_out, churn, pf.source.layer, file_complexity,
            ))
            for i, m in enumerate(pf.methods):
                fm_rows.append((
                    f"{snapshot}:method:{rel}:{m.class_name or ''}:{m.method_name}:{m.start_line}:{i}",
                    snapshot, rel, pf.source.module, pf.source.language,
                    m.class_name, m.method_name, m.start_line, m.end_line, m.loc,
                    pf.lcom, fan_in, fan_out, churn, pf.source.layer, m.complexity,
                ))
        db.insert_files_and_methods(fm_rows)

        broken = edge_rule_names(comparison)
        edge_rows = [
            (
                snapshot, e.source_file, e.target_file, e.source_module, e.target_module,
                e.edge_type, e.is_cycle, e.is_layer_violation, e.is_archunit_violation,
                e.rule_violated, *broken.get((e.source_file, e.target_file), (None, None)),
            )
            for e in graph.edges
        ]
        db.insert_dependency_edges(edge_rows)
        db.insert_intended_rules(intended_rule_rows(snapshot, intended))
        db.insert_intended_module_edges(intended_module_edge_rows(snapshot, intended))
        db.insert_commit_history(history.commit_rows)
        if vectors is not None:
            vec_paths, matrix = vectors
            db.insert_vectors([
                (snapshot, "file", path, matrix[i].tolist())
                for i, path in enumerate(vec_paths)
            ])
    finally:
        db.close()
