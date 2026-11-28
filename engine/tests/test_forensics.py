"""#26: git forensics follows renames, keeps non-ASCII paths, works from a subdirectory;
scoring counts a doubly-violating edge once and the hash covers churn/co-change/health."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from engine.analysis.git_forensics import analyze_git_history, parse_numstat_path
from engine.run import main as cli_main

ENV_GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def _commit(repo: Path, message: str) -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run([*ENV_GIT, "commit", "-q", "-m", message], cwd=repo, check=True)


def test_numstat_rename_forms() -> None:
    assert parse_numstat_path("src/{old => new}/A.java") == ("src/new/A.java", "src/old/A.java")
    assert parse_numstat_path("a/Old.java => b/New.java") == ("b/New.java", "a/Old.java")
    assert parse_numstat_path("src/{ => sub}/A.java") == ("src/sub/A.java", "src/A.java")
    assert parse_numstat_path("plain/A.java") == ("plain/A.java", None)


def test_renamed_and_non_ascii_files_keep_history_from_subdirectory(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    sub = repo / "svc"
    (sub / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    body = "class A {\n" + "\n".join(f"  int f{i};" for i in range(30)) + "\n}\n"
    (sub / "src" / "Old.java").write_text(body, encoding="utf-8")
    (sub / "src" / "Über.java").write_text(body, encoding="utf-8")
    _commit(repo, "one")
    for i in range(2):
        (sub / "src" / "Old.java").write_text(body + f"// {i}\n", encoding="utf-8")
        (sub / "src" / "Über.java").write_text(body + f"// {i}\n", encoding="utf-8")
        _commit(repo, f"edit {i}")
    subprocess.run(["git", "mv", "src/Old.java", "src/New.java"], cwd=sub, check=True)
    _commit(repo, "rename")
    data = analyze_git_history(sub, {"src/New.java", "src/Über.java"}, set(), max_commits=50)
    assert data.file_churn["src/New.java"] == 4  # 3 edits before the rename + the rename itself
    assert data.file_churn["src/Über.java"] == 3
    assert any({p.file_a, p.file_b} == {"src/New.java", "src/Über.java"} for p in data.cochange_pairs)
    assert data.commits is not None
    assert data.commits[0].rename_only
    assert data.commits[0].files == []
    assert data.commits[1].files == ["src/New.java", "src/Über.java"]
    assert len(analyze_git_history(sub, {"src/New.java"}, set(), max_commits=2).commits or []) == 2


def test_top_k_zero_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        cli_main(["--repo", str(tmp_path), "--out", str(tmp_path / "o"), "--top-k", "0"])
    assert exc.value.code != 0


def test_hash_changes_with_cochange_and_health() -> None:
    from types import SimpleNamespace

    from engine.analysis.git_forensics import CoChangePair, GitForensics
    from engine.core.models import HealthScores
    from engine.evaluation.scoring import compute_determinism_hash

    graph = SimpleNamespace(file_fan_in={}, edges=[])
    git_a = GitForensics(commit_sha="x", file_churn={"a": 1})
    git_b = GitForensics(commit_sha="x", file_churn={"a": 1}, cochange_pairs=[CoChangePair("a", "b", 3, 0.5)])
    h1 = HealthScores(overall=50, coupling=50, cohesion=50, modularity=50, evolutionary_stability=50)
    h2 = h1.model_copy(update={"overall": 51})
    base = compute_determinism_hash([], graph, [], git_a, h1, [])
    assert base == compute_determinism_hash([], graph, [], git_a, h1, [])
    assert base != compute_determinism_hash([], graph, [], git_b, h1, [])
    assert base != compute_determinism_hash([], graph, [], git_a, h2, [])
    assert base != compute_determinism_hash([], graph, [], git_a, h1, ["rule"])
