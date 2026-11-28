"""#9: a violation fixed after the cutoff is reported as resolved, with its commit."""

from __future__ import annotations

import os
from pathlib import Path

from conftest import run_git
from engine.tools.validate_history import validate


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commit(repo: Path, message: str, date: str) -> None:
    os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = date
    try:
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-q", "-m", message)
    finally:
        os.environ.pop("GIT_AUTHOR_DATE"); os.environ.pop("GIT_COMMITTER_DATE")


def test_fixed_violation_counts_as_resolved(tmp_path: Path) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    run_git(repo, "init", "-q")
    base = "src/main/java/org/acme/app"
    _write(repo, f"{base}/core/domain/Order.java",
           "package org.acme.app.core.domain;\nimport org.acme.app.core.service.PriceService;\nclass Order { PriceService p; }\n")
    _write(repo, f"{base}/core/service/PriceService.java",
           "package org.acme.app.core.service;\nclass PriceService { int price(int x) { if (x > 0) { return x; } return 0; } }\n")
    _commit(repo, "domain depends on service", "2025-01-10T10:00:00+00:00")
    _write(repo, f"{base}/core/domain/Order.java", "package org.acme.app.core.domain;\nclass Order { int total; }\n")
    _commit(repo, "remove upward import", "2025-06-01T10:00:00+00:00")
    result = validate(repo, "2025-03-01")
    violations = [t for t in result["top"] if t["category"] == "layer_violation"]
    assert violations and violations[0]["resolved"]
    assert violations[0]["commit"] == run_git(repo, "rev-parse", "HEAD")
    assert result["top_resolved_pct"] > 0


def test_renamed_hotspot_is_not_counted_as_fixed(tmp_path: Path) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    run_git(repo, "init", "-q")
    base = "src/main/java/org/acme/app/core/service"
    branches = "\n".join(f"    if (x == {i}) {{ y += {i}; }}" for i in range(20))
    body = f"package org.acme.app.core.service;\nclass Big {{\n  int run(int x) {{\n    int y = 0;\n{branches}\n    return y;\n  }}\n}}\n"
    _write(repo, f"{base}/Big.java", body)
    _write(repo, f"{base}/User.java", "package org.acme.app.core.service;\nclass User { Big b; }\n")
    _commit(repo, "big", "2025-01-10T10:00:00+00:00")
    for i in range(3):
        _write(repo, f"{base}/Big.java", body + f"// {i}\n")
        _commit(repo, f"touch {i}", f"2025-01-1{i + 1}T10:00:00+00:00")
    run_git(repo, "mv", f"{base}/Big.java", f"{base}/Bigger.java")
    _commit(repo, "rename only", "2025-06-01T10:00:00+00:00")
    result = validate(repo, "2025-03-01")
    hotspots = [t for t in result["top"] if t["category"] == "hotspot"]
    assert hotspots and not hotspots[0]["resolved"]
