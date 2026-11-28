"""#10: seeded defects are injected deterministically and an unmodified copy has no seeded hits."""

from __future__ import annotations

from pathlib import Path

from conftest import run_git
from engine.tools.benchmark import MARKER, run_benchmark


def _java(repo: Path, rel: str, text: str) -> None:
    path = repo / "src/main/java/org/acme/app" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "r"
    repo.mkdir()
    run_git(repo, "init", "-q")
    _java(repo, "exam/service/ExamService.java",
          "package org.acme.app.exam.service;\nimport org.acme.app.quiz.service.QuizService;\n"
          "class ExamService { QuizService q; int a(int x) { if (x > 1) { return x; } return 0; } }\n")
    _java(repo, "quiz/service/QuizService.java",
          "package org.acme.app.quiz.service;\nclass QuizService { int b(int x) { return x; } }\n")
    _java(repo, "quiz/domain/Quiz.java", "package org.acme.app.quiz.domain;\nclass Quiz { int id; }\n")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-q", "-m", "base")
    return repo


def test_benchmark_seeds_and_ranks(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    result = run_benchmark(repo, per_kind=1)
    kinds = {k for k, items in result["by_kind"].items() if items}
    assert {"cycle", "layer_violation", "hotspot"} <= kinds
    assert result["recall_at_50"] > 0
    # the source repository itself is untouched (seeds live only in the throwaway worktree)
    assert MARKER not in (repo / "src/main/java/org/acme/app/quiz/service/QuizService.java").read_text()
    assert run_git(repo, "status", "--porcelain") == ""
