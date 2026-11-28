"""Offline topic analysis and publication for the Findings history window."""

import json
import subprocess
from pathlib import Path

from engine.history import commit_topics
from engine.core.config import COCHANGE_MAX_FILES_PER_COMMIT
from engine.evaluation.embedding_backends import EmbeddingBatchResult
from engine.analysis.git_forensics import GitForensics, HistoryCommit
from engine.run import run_pipeline
from engine.export.ui_export import main as export_ui


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
         "-c", "commit.gpgsign=false", *args], cwd=repo, text=True,
    ).strip()


def test_export_commit_topics_from_real_git_history(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "remote", "add", "origin", "git@github.com:example/history.git")
    (repo / "config").mkdir()
    for index, subject in enumerate((
        "Initialize repository", "Handle invoice payments", "Handle invoice payments",
        "Schedule appointment reminders", "Schedule appointment reminders",
        "fix", "", "Reformat the entire workspace",
    )):
        (repo / "Shared.ts").write_text(f"export const shared = {index};\n")
        (repo / "config" / "settings.ts").write_text(f"export const setting = {index};\n")
        if index in {1, 2}:
            (repo / "Billing.ts").write_text(f"export const billing = {index};\n")
        if index in {3, 4}:
            (repo / "Reminders.ts").write_text(f"export const reminders = {index};\n")
        if index == 7:
            for i in range(COCHANGE_MAX_FILES_PER_COMMIT):
                (repo / f"note-{i}.txt").write_text("changed\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "--allow-empty-message", "-m", subject)

    out = tmp_path / "native"
    report = run_pipeline(repo, out, max_commits=7, use_llm=False, embedding_backend="local-tfidf", ai_since=None)
    topics = report.commit_topics
    assert topics is not None
    assert topics.snapshot == _git(repo, "rev-parse", "HEAD")
    assert topics.commit_url_prefix == "https://github.com/example/history/commit/"
    assert topics.embedding_backend == "local-tfidf"
    assert len(topics.commits) == 7
    assert [entry.skipped for entry in topics.commits[:3]] == ["mass_change", "empty_subject", "generic_subject"]
    assert [entry.topic for entry in topics.commits] == [None, None, None, 1, 1, 2, 2]
    assert "Shared.ts" in set.intersection(*(set(entry.files) for entry in topics.commits[3:]))
    assert "Reminders.ts" in topics.commits[3].files
    assert "Billing.ts" in topics.commits[5].files
    assert topics.files["config/settings.ts"].role == "config"

    assert export_ui([
        "--report", str(out / "report.json"), "--snippets", str(out / "code_snippets.json"),
        "--slug", "history", "--name", "example/history", "--out", str(tmp_path / "web"),
    ]) == 0
    bundle = tmp_path / "web" / "history"
    assert json.loads((bundle / "report.json").read_text())["commit_topics_available"] is True
    assert json.loads((bundle / "commit_topics.json").read_text()) == topics.model_dump(mode="json")
    assert run_pipeline(
        repo, tmp_path / "repeat", max_commits=7, use_llm=False, embedding_backend="local-tfidf", ai_since=None,
    ).commit_topics == topics

    legacy = report.model_copy(update={"commit_topics": None})
    legacy_path = out / "legacy.json"
    legacy_path.write_text(legacy.model_dump_json(exclude_none=True))
    assert export_ui([
        "--report", str(legacy_path), "--snippets", str(out / "code_snippets.json"),
        "--slug", "history", "--name", "example/history", "--out", str(tmp_path / "web"),
    ]) == 0
    assert not (bundle / "commit_topics.json").exists()
    assert "commit_topics_available" not in json.loads((bundle / "report.json").read_text())


def test_commit_embeddings_deduplicate_subjects_and_skip_invalid_vectors(tmp_path: Path, monkeypatch) -> None:
    subjects = ["Invoice payment work", "Invoice payment work", "Scheduling reminders", "Broken vector"]
    history = GitForensics("fixture", commits=[
        HistoryCommit(str(i), subject, ["source.ts"], False, False)
        for i, subject in enumerate(subjects)
    ], shallow=True)

    def embed(texts, **_):
        assert texts == [subjects[0], subjects[2], subjects[3]]
        return EmbeddingBatchResult([[1.0, 0.0], [0.0, 1.0], [float("nan"), 0.0]], "local-st", "test", 2, 0)

    monkeypatch.setattr(commit_topics, "embed_texts_detailed", embed)
    topics = commit_topics.build_commit_topics(tmp_path, "HEAD", history, {"source.ts": "logic"}, {"source.ts": 9})
    assert topics is not None
    assert [entry.topic for entry in topics.commits] == [1, 1, 2, None]
    assert topics.commits[-1].skipped == "invalid_embedding"
    assert topics.files["source.ts"].fan_in == 9
    assert topics.shallow is True
