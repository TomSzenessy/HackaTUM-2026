"""#30: single directory walk, CLI negative paths, git helper ignores signing."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from gittools import run_git
from engine.tools.embeddings_cli import main as emb_cli
from engine.analysis.filters import discover_source_files


def test_sources_and_archunit_found_in_one_walk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "src/main/java/a").mkdir(parents=True)
    (tmp_path / "src/test/java/a").mkdir(parents=True)
    (tmp_path / "src/main/java/a/A.java").write_text("package a;\nclass A {}\n", encoding="utf-8")
    (tmp_path / "src/test/java/a/ModuleArchitectureTest.java").write_text("class T {}\n", encoding="utf-8")
    calls = []
    real_walk = os.walk
    monkeypatch.setattr(os, "walk", lambda *a, **k: (calls.append(1), real_walk(*a, **k))[1])
    configs: dict[str, list[Path]] = {}
    sources = discover_source_files(tmp_path, config_out=configs)
    assert len(calls) == 1
    assert [s.rel_path for s in sources] == ["src/main/java/a/A.java"]
    assert [p.name for p in configs["archunit"]] == ["ModuleArchitectureTest.java"]


def test_stats_on_missing_db_fails_without_creating_it(tmp_path: Path) -> None:
    missing = tmp_path / "missing.duckdb"
    assert emb_cli(["stats", "--db", str(missing)]) != 0
    assert not missing.exists()


def test_git_helper_survives_global_signing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = /nonexistent/gpg\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    repo = tmp_path / "r"
    repo.mkdir()
    run_git(repo, "init", "-q")
    (repo / "f.txt").write_text("x", encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-q", "-m", "signed config must not break tests")
    assert run_git(repo, "rev-list", "--count", "HEAD") == "1"
