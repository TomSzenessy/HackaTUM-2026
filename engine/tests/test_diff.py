"""#20: snapshot diff counts whole SCCs, honours timed baseline dates, ranks shifts by impact."""

from __future__ import annotations

import subprocess
from pathlib import Path

import engine.history.diff as diff
from engine.history.diff import (
    count_cycle_changes,
    module_sccs,
    rank_hotspot_shifts,
    resolve_commit_before_date,
)
from engine.core.models import HotspotShift


def test_six_module_scc_is_one_new_cycle() -> None:
    ring = [("m1", "m2"), ("m2", "m3"), ("m3", "m4"), ("m4", "m5"), ("m5", "m6"), ("m6", "m1")]
    assert count_cycle_changes(set(), module_sccs(ring)) == (1, 0)


def test_swapped_pairs_are_two_new_and_two_resolved() -> None:
    before = module_sccs([("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")])
    after = module_sccs([("a", "c"), ("c", "a"), ("b", "d"), ("d", "b")])
    assert count_cycle_changes(before, after) == (2, 2)


def _commit(repo: Path, name: str, when: str) -> None:
    (repo / name).write_text(name, encoding="utf-8")
    env = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when, "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
    subprocess.run(["git", "add", name], cwd=repo, check=True, env=env)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
         "commit", "-q", "-m", name],
        cwd=repo, check=True, env=env,
    )


def test_timed_baseline_date_is_not_extended_to_end_of_day(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _commit(tmp_path, "early", "2025-02-27T10:00:00+00:00")
    _commit(tmp_path, "late", "2025-02-28T15:00:00+00:00")
    early = subprocess.run(["git", "-C", str(tmp_path), "rev-list", "-n1", "HEAD~1"], capture_output=True, text=True).stdout.strip()
    late = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert resolve_commit_before_date(tmp_path, "2025-02-28 00:00:00 +0000") == early
    assert resolve_commit_before_date(tmp_path, "2025-02-28") == late


def test_god_class_growth_outranks_small_lcom_bump() -> None:
    growth = HotspotShift(target="Big.java", metric="LOC", before=600, after=1000, delta_pct=66.7, interpretation="")
    bump = HotspotShift(target="Tiny.java", metric="LCOM", before=0.0, after=0.1, delta_pct=200.0, interpretation="")
    ranked = rank_hotspot_shifts([bump, growth], {"Big.java": 1000.0, "Tiny.java": 30.0})
    assert ranked[0] is growth


def test_snapshot_metrics_do_not_build_report_graph_models() -> None:
    assert not hasattr(diff, "build_architecture_graph")
