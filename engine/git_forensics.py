"""Fast Git forensics via subprocess `git log` for churn and co-change coupling."""

from __future__ import annotations

import itertools
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from engine.config import (
    COCHANGE_MAX_FILES_PER_COMMIT,
    COCHANGE_MIN_COMMITS,
    COCHANGE_MIN_CONFIDENCE,
)


@dataclass(frozen=True)
class CoChangePair:
    file_a: str
    file_b: str
    shared_commits: int
    confidence: float  # shared_commits / min(commits_a, commits_b)


@dataclass
class GitForensics:
    commit_sha: str
    file_churn: dict[str, int] = field(default_factory=dict)  # file -> commit count
    file_lines_changed: dict[str, int] = field(default_factory=dict)
    cochange_pairs: list[CoChangePair] = field(default_factory=list)
    # Rows ready for DuckDB commit_history table:
    # (snapshot, file_path, commit_hash, timestamp, message, co_changed_files)
    commit_rows: list[tuple[str, str, str, str, str, list[str]]] = field(default_factory=list)


def get_head_sha(repo_root: Path, ref: str = "HEAD") -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--short=12", ref],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        return res.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


GIT_LOG_TIMEOUT_SECONDS = 300
_BRACE_RENAME = re.compile(r"^(?P<pre>.*)\{(?P<old>[^{}]*) => (?P<new>[^{}]*)\}(?P<post>.*)$")


def parse_numstat_path(path: str) -> tuple[str, str | None]:
    """(current_path, previous_path) from a numstat path, which may encode a rename (#26).

    `dir/{old => new}/f.java` and `old/f.java => new/f.java` both mean "renamed in this commit".
    """
    match = _BRACE_RENAME.match(path)
    if match:
        def join(middle: str) -> str:
            return re.sub(r"/{2,}", "/", f"{match.group('pre')}{middle}{match.group('post')}").strip("/")

        return join(match.group("new")), join(match.group("old"))
    if " => " in path:
        old, new = path.split(" => ", 1)
        return new, old
    return path, None


def _warn(message: str) -> None:
    print(f"[checkgpt] git forensics: {message}", file=sys.stderr)


def analyze_git_history(
    repo_root: Path,
    tracked_files: set[str],
    direct_import_pairs: set[tuple[str, str]],
    snapshot: str = "HEAD",
    max_commits: int = 2000,
) -> GitForensics:
    """Parse git log in a single pass to compute per-file churn and hidden co-change coupling."""
    sha = get_head_sha(repo_root, snapshot)
    try:
        inside = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--is-inside-work-tree"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip() == "true"
    except Exception:
        inside = False
    if not inside:
        return GitForensics(commit_sha=sha)

    # --relative: a --repo pointing at a subdirectory gets paths relative to it (#26).
    # core.quotePath=false: non-ASCII paths arrive verbatim instead of octal-quoted (#26).
    cmd = [
        "git",
        "-c",
        "core.quotePath=false",
        "-C",
        str(repo_root),
        "log",
        f"-n{max_commits}",
        "--no-merges",
        "--relative",
        "-M",
        "--format=__COMMIT__%H%x1f%aI%x1f%s",
        "--numstat",
        snapshot,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=GIT_LOG_TIMEOUT_SECONDS,
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        _warn(f"git log timed out after {GIT_LOG_TIMEOUT_SECONDS}s; churn and co-change are empty for this run")
        return GitForensics(commit_sha=sha)
    except subprocess.CalledProcessError as exc:
        _warn(f"git log failed ({exc.returncode}); churn and co-change are empty for this run")
        return GitForensics(commit_sha=sha)

    file_churn: Counter[str] = Counter()
    file_lines: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    commit_rows: list[tuple[str, str, str, str, str, list[str]]] = []

    current_hash = ""
    current_ts = ""
    current_msg = ""
    current_files: list[str] = []
    renamed_to: dict[str, str] = {}

    def flush_commit() -> None:
        if not current_hash or not current_files:
            return
        unique_files = sorted(set(current_files))
        for f in unique_files:
            file_churn[f] += 1
        # Record commit rows & co-change pairs only for focused commits
        if len(unique_files) <= COCHANGE_MAX_FILES_PER_COMMIT:
            for f in unique_files:
                co = [other for other in unique_files if other != f]
                commit_rows.append((snapshot, f, current_hash, current_ts, current_msg, co))
            for a, b in itertools.combinations(unique_files, 2):
                pair_counts[(a, b)] += 1

    for line in proc.stdout.splitlines():
        if line.startswith("__COMMIT__"):
            flush_commit()
            parts = line[len("__COMMIT__") :].split("\x1f", 2)
            current_hash = parts[0] if len(parts) > 0 else ""
            current_ts = parts[1] if len(parts) > 1 else ""
            current_msg = parts[2] if len(parts) > 2 else ""
            current_files = []
            continue

        if not line.strip():
            continue

        cols = line.split("\t")
        if len(cols) == 3:
            added, deleted, raw_path = cols
            current, previous = parse_numstat_path(raw_path)
            # Newest-first log: a file's history before a rename is credited to its current name.
            path = renamed_to.get(current, current)
            if previous is not None:
                renamed_to[previous] = path
            if path in tracked_files:
                current_files.append(path)
                if added.isdigit():
                    file_lines[path] += int(added)
                if deleted.isdigit():
                    file_lines[path] += int(deleted)

    flush_commit()

    # Build hidden co-change pairs (zero direct import in either direction)
    cochange_pairs: list[CoChangePair] = []
    for (a, b), count in pair_counts.items():
        if count < COCHANGE_MIN_COMMITS:
            continue
        if (a, b) in direct_import_pairs or (b, a) in direct_import_pairs:
            continue
        denom = min(file_churn[a], file_churn[b])
        if denom <= 0:
            continue
        conf = round(count / denom, 4)
        if conf >= COCHANGE_MIN_CONFIDENCE:
            cochange_pairs.append(
                CoChangePair(file_a=a, file_b=b, shared_commits=count, confidence=conf)
            )

    cochange_pairs.sort(key=lambda p: (-p.shared_commits, -p.confidence, p.file_a, p.file_b))

    return GitForensics(
        commit_sha=sha,
        file_churn=dict(file_churn),
        file_lines_changed=dict(file_lines),
        cochange_pairs=cochange_pairs,
        commit_rows=commit_rows,
    )
