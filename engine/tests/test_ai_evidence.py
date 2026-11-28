"""#8: AI assistance is read from git trailers and agent authors, never guessed."""

from __future__ import annotations

from pathlib import Path

from conftest import run_git
from engine.history.ai_evidence import analyze_ai_assistance, tools_in_commit


def test_tools_from_trailers_and_agent_authors() -> None:
    assert tools_in_commit("Jane", "Fix\n\nCo-authored-by: Claude <noreply@anthropic.com>") == {"Claude"}
    assert tools_in_commit("devin-ai-integration[bot]", "feat: x") == {"Devin"}
    assert tools_in_commit("dependabot[bot]", "bump lodash") == set()
    assert tools_in_commit("Jane", "Co-authored-by: Bob <bob@example.com>") == set()


def test_analysis_counts_ai_commits_per_file_and_month(tmp_path: Path) -> None:
    run_git(tmp_path, "init", "-q")
    (tmp_path / "A.java").write_text("class A {}\n", encoding="utf-8")
    run_git(tmp_path, "add", ".")
    run_git(tmp_path, "commit", "-q", "-m", "human")
    (tmp_path / "A.java").write_text("class A { int x; }\n", encoding="utf-8")
    run_git(tmp_path, "add", ".")
    run_git(tmp_path, "commit", "-q", "-m", "ai change\n\nCo-authored-by: GitHub Copilot <copilot@github.com>")
    ai = analyze_ai_assistance(tmp_path, "2000-01-01", {"A.java"})
    assert (ai.commits_total, ai.ai_commits, ai.ai_share_pct) == (2, 1, 50.0)
    assert ai.tools == {"Copilot": 1}
    assert ai.files[0].file == "A.java" and (ai.files[0].ai_commits, ai.files[0].commits) == (1, 2)
    assert sum(m["ai_commits"] for m in ai.monthly) == 1
