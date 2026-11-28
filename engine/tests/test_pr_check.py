"""#12: PR mode reports architecture changes between two refs."""

from __future__ import annotations

from pathlib import Path

from conftest import run_git
from engine.tools.pr_check import main as pr_main


def _java(repo: Path, module: str, name: str, body: str = "") -> None:
    d = repo / "src/main/java/org/acme/app" / module
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.java").write_text(f"package org.acme.app.{module};\n{body}\nclass {name} {{}}\n", encoding="utf-8")


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "r"
    repo.mkdir()
    run_git(repo, "init", "-q", "-b", "main")
    _java(repo, "exam", "ExamService", "import org.acme.app.quiz.QuizService;")
    _java(repo, "quiz", "QuizService")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-q", "-m", "base")
    return repo


def test_pr_adding_a_cycle_is_reported(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    run_git(repo, "checkout", "-q", "-b", "feature")
    _java(repo, "quiz", "QuizService", "import org.acme.app.exam.ExamService;")
    run_git(repo, "commit", "-qam", "quiz now needs exam")
    rc = pr_main(["--repo", str(repo), "--base", "main", "--head", "feature"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "creates 1 module cycle" in out and "adds 1 cross-module dependency" in out
    assert "java:quiz -> java:exam" in out and "QuizService.java:2" in out


def test_pr_touching_only_docs_reports_no_change(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    run_git(repo, "checkout", "-q", "-b", "docs")
    (repo / "README.md").write_text("more docs\n", encoding="utf-8")
    run_git(repo, "commit", "-qam", "docs")
    assert pr_main(["--repo", str(repo), "--base", "main", "--head", "docs"]) == 0
    assert "No architecture change" in capsys.readouterr().out
