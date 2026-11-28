"""Git helpers for tests (#30, #74).

Kept out of conftest.py: engine/tests and studio/tests each have a conftest, so `from conftest import`
picked whichever was imported first when both suites ran together."""

from __future__ import annotations

import os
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


def run_git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """Run git in `repo`; `env` adds variables for this call only (never os.environ)."""
    result = subprocess.run(
        ["git", *GIT_ISOLATION, "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **env} if env else None,
    )
    return result.stdout.strip()
