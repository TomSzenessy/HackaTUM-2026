"""Shared fixtures for engine tests; git helpers live in gittools.py (#74)."""

import pytest


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch, tmp_path_factory):
    """No test sees the developer's git config (signing, hooks, identity); restored after each test (#74)."""
    empty = tmp_path_factory.getbasetemp() / "empty.gitconfig"
    empty.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "checkGPT Tester")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@checkgpt.invalid")
