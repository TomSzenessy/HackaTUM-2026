"""The old flat module names keep working after the move into subpackages (engine/_legacy.py)."""

import subprocess
import sys
from pathlib import Path

import pytest

from engine._legacy import MOVED

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("old,new", sorted(MOVED.items()))
def test_old_import_is_the_same_module(old: str, new: str) -> None:
    import importlib

    if new.endswith(("embeddings", "embedding_lab", "embeddings_cli", "enrich_bundles")):
        pytest.importorskip("duckdb")
    assert importlib.import_module(f"engine.{old}") is importlib.import_module(f"engine.{new}")


def test_old_module_names_cover_every_moved_file() -> None:
    engine = ROOT / "engine"
    for new in MOVED.values():
        assert (engine / (new.replace(".", "/") + ".py")).is_file(), new


def test_python_dash_m_with_old_name_runs_the_moved_cli() -> None:
    out = subprocess.run([sys.executable, "-m", "engine.pr_check", "--help"], cwd=ROOT,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "--base" in out.stdout
