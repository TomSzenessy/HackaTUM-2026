"""Shared test helpers (#30)."""

from __future__ import annotations

import subprocess
from pathlib import Path

# Tests must not depend on the developer's global git config (signing, hooks, identity).
GIT_ISOLATION = [
    "-c", "commit.gpgsign=false",
    "-c", "tag.gpgsign=false",
    "-c", "core.hooksPath=/dev/null",
    "-c", "user.name=checkGPT Tester",
    "-c", "user.email=test@checkgpt.invalid",
]


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *GIT_ISOLATION, "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()
