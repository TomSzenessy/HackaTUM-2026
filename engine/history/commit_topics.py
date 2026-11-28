"""Prepare the bounded Git history that Findings can explore offline (#50)."""

from __future__ import annotations

import math
import re
import subprocess
from pathlib import Path

from engine.evaluation.embedding_backends import embed_texts_detailed
from engine.evaluation.embeddings import assign_commit_topics, commit_topic_threshold
from engine.analysis.git_forensics import GitForensics, get_head_sha
from engine.core.models import CommitTopicEntry, CommitTopicFile, CommitTopics


_GITHUB_ORIGIN = re.compile(
    r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?"
)
_GENERIC_SUBJECT = re.compile(
    r"(?:wip|fix(?:es|ed)?|update(?:s|d)?|changes?|cleanup|refactor|format(?:ting)?|bump|test)"
    r"(?:\s*[#!]?\d+)?[.!]?", re.IGNORECASE
)


def _commit_url_prefix(repo_root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "config", "--local", "--get", "remote.origin.url"],
            cwd=repo_root, capture_output=True, text=True, errors="replace", timeout=5, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _GITHUB_ORIGIN.fullmatch(result.stdout.strip())
    if not match or match[2] in (".", ".."):
        return None
    return f"https://github.com/{match[1]}/{match[2]}/commit/"


def build_commit_topics(
    repo_root: Path,
    snapshot: str,
    history: GitForensics,
    roles: dict[str, str],
    fan_in: dict[str, int],
    *,
    backend: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    truncate_dim: int | None = None,
) -> CommitTopics | None:
    if history.commits is None:
        return None

    entries: list[CommitTopicEntry] = []
    entries_by_subject: dict[str, list[CommitTopicEntry]] = {}
    for commit in history.commits:
        entry = CommitTopicEntry(sha=commit.sha, subject=commit.subject, files=commit.files)
        entries.append(entry)
        if commit.mass_change:
            entry.skipped = "mass_change"
        elif commit.rename_only:
            entry.skipped = "rename_only"
        elif not commit.files:
            entry.skipped = "no_files"
        elif not commit.subject:
            entry.skipped = "empty_subject"
        elif _GENERIC_SUBJECT.fullmatch(commit.subject):
            entry.skipped = "generic_subject"
        else:
            entries_by_subject.setdefault(commit.subject, []).append(entry)

    batch = None
    if entries_by_subject:
        # Use subjects directly so a shared task prefix does not bias the
        # lexical fallback toward grouping unrelated commits.
        batch = embed_texts_detailed(
            list(entries_by_subject), model=model, base_url=base_url,
            backend=backend, truncate_dim=truncate_dim,
        )
        valid_subjects = []
        valid_vectors = []
        aligned = len(batch.vectors) == len(entries_by_subject)
        for index, subject in enumerate(entries_by_subject):
            vector = batch.vectors[index] if aligned else []
            norm = math.hypot(*vector)
            if len(vector) == batch.dimensions and math.isfinite(norm) and norm > 1e-12:
                valid_subjects.append(subject)
                valid_vectors.append([value / norm for value in vector])
            else:
                for entry in entries_by_subject[subject]:
                    entry.skipped = "invalid_embedding"
        topics = assign_commit_topics(valid_vectors, commit_topic_threshold(batch.backend))
        for subject, topic in zip(valid_subjects, topics):
            for entry in entries_by_subject[subject]:
                entry.topic = topic

    paths = {path for entry in entries if entry.topic is not None for path in entry.files}
    return CommitTopics(
        snapshot=get_head_sha(repo_root, snapshot, full=True),
        embedding_backend=batch.backend if batch else None,
        embedding_model=batch.model if batch else None,
        commit_url_prefix=_commit_url_prefix(repo_root),
        shallow=history.shallow,
        commits=entries,
        files={path: CommitTopicFile(role=roles[path], fan_in=fan_in.get(path, 0)) for path in sorted(paths)},
    )
