"""#19: DuckDB vector search ignores NaN similarities; bulk inserts are columnar and fast."""

from __future__ import annotations

import time
from pathlib import Path

from engine.db import AnalysisDB


def test_zero_vector_never_beats_a_real_match(tmp_path: Path) -> None:
    db = AnalysisDB(tmp_path / "a.duckdb")
    db.insert_vectors([("s", "class", "zero", [0.0, 0.0]), ("s", "class", "unit", [1.0, 0.0])])
    assert db.query_nearest_neighbors("s", "class", [1.0, 0.0], top_k=1) == [("unit", 1.0)]
    assert db.query_nearest_neighbors("s", "class", [1.0, 0.0], top_k=0) == []
    assert db.query_nearest_neighbors("s", "class", [1.0, 0.0], top_k=-1) == []
    assert db.query_nearest_neighbors("s", "class", [1.0, 0.0], top_k=5, exclude_id="unit") == []


def test_duplicate_vector_keys_upsert_to_one_row(tmp_path: Path) -> None:
    db = AnalysisDB(tmp_path / "a.duckdb")
    db.insert_vectors([("s", "class", "A", [1.0, 0.0]), ("s", "class", "A", [0.0, 1.0])])
    db.insert_vectors([("s", "class", "A", [0.0, 1.0])])
    rows = db.conn.execute("SELECT entity_id, embedding FROM vectors").fetchall()
    assert rows == [("A", [0.0, 1.0])]


def test_bulk_insert_30k_rows_is_fast(tmp_path: Path) -> None:
    db = AnalysisDB(tmp_path / "a.duckdb")
    rows = [
        (f"id{i}", "s", f"src/F{i}.java", "java:core", "java", "C", None, 1, 10, 10, 0.5, 1, 1, 0)
        for i in range(30_000)
    ]
    start = time.perf_counter()
    db.insert_files_and_methods(rows)
    elapsed = time.perf_counter() - start
    assert db.conn.execute("SELECT COUNT(*) FROM files_and_methods").fetchone()[0] == 30_000
    assert elapsed < 5.0, elapsed
