"""Single embedded DuckDB storage (analysis.duckdb).

The 4 core tables (files_and_methods, dependency_edges, commit_history, vectors) plus the
intended-architecture tables (#39): intended_rules, intended_module_edges,
architecture_comparison and module_conformance.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS files_and_methods (
    id VARCHAR PRIMARY KEY,
    snapshot VARCHAR NOT NULL,
    path VARCHAR NOT NULL,
    module VARCHAR NOT NULL,
    language VARCHAR NOT NULL,
    class_name VARCHAR,
    method_name VARCHAR,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    loc INTEGER NOT NULL,
    lcom DOUBLE NOT NULL,
    fan_in INTEGER NOT NULL,
    fan_out INTEGER NOT NULL,
    churn INTEGER NOT NULL,
    layer VARCHAR NOT NULL DEFAULT 'unknown',  -- inferred architectural layer (filters.infer_layer)
    complexity INTEGER NOT NULL DEFAULT 1      -- McCabe CC: per method; file row = sum over its methods
);

CREATE TABLE IF NOT EXISTS dependency_edges (
    snapshot VARCHAR NOT NULL,
    source_file VARCHAR NOT NULL,
    target_file VARCHAR NOT NULL,
    source_module VARCHAR NOT NULL,
    target_module VARCHAR NOT NULL,
    edge_type VARCHAR NOT NULL,
    is_cycle BOOLEAN NOT NULL,
    is_layer_violation BOOLEAN NOT NULL,
    is_archunit_violation BOOLEAN NOT NULL,
    rule_violated VARCHAR,     -- message of the rule that names the edge (declared outranks convention)
    declared_rule VARCHAR,     -- name of the broken declared rule (ArchUnit, module API), if any
    convention_rule VARCHAR    -- name of the broken convention rule (layering), if any
);

CREATE TABLE IF NOT EXISTS commit_history (
    snapshot VARCHAR NOT NULL,
    file_path VARCHAR NOT NULL,
    commit_hash VARCHAR NOT NULL,
    timestamp VARCHAR NOT NULL,
    message VARCHAR NOT NULL,
    co_changed_files VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS vectors (
    snapshot VARCHAR NOT NULL,
    entity_type VARCHAR NOT NULL,
    entity_id VARCHAR NOT NULL,
    embedding DOUBLE[],
    PRIMARY KEY (snapshot, entity_type, entity_id)
);

CREATE TABLE IF NOT EXISTS intended_rules (
    snapshot VARCHAR NOT NULL,
    rule_name VARCHAR NOT NULL,
    kind VARCHAR NOT NULL,                 -- forbidden | allowed_only
    provider VARCHAR NOT NULL,
    declared BOOLEAN NOT NULL,
    active BOOLEAN NOT NULL,
    source_selector VARCHAR NOT NULL,
    target_selector VARCHAR NOT NULL,
    allowed_subpackages VARCHAR NOT NULL,  -- JSON array
    source_modules VARCHAR NOT NULL,       -- JSON array of actual modules the source selector matches
    target_modules VARCHAR NOT NULL,       -- JSON array of actual modules the target selector matches
    file VARCHAR,
    line INTEGER,
    message VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS intended_module_edges (
    snapshot VARCHAR NOT NULL,
    source_module VARCHAR NOT NULL,
    target_module VARCHAR NOT NULL,
    constraint_kind VARCHAR NOT NULL,      -- forbidden | restricted
    rules VARCHAR NOT NULL                 -- JSON array of rule names
);

CREATE TABLE IF NOT EXISTS architecture_comparison (
    snapshot VARCHAR NOT NULL,
    source_module VARCHAR NOT NULL,
    target_module VARCHAR NOT NULL,
    actual_edges INTEGER NOT NULL,
    violating_edges INTEGER NOT NULL,
    intended_constraint VARCHAR,           -- forbidden | restricted | NULL (no rule covers the pair)
    rules VARCHAR NOT NULL,                -- JSON array of rule names
    status VARCHAR NOT NULL,               -- violates | conforms | unconstrained
    bypasses_api BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS module_conformance (
    snapshot VARCHAR NOT NULL,
    module VARCHAR NOT NULL,
    constrained BOOLEAN NOT NULL,
    internal_violations INTEGER NOT NULL,
    outgoing_violations INTEGER NOT NULL,
    incoming_violations INTEGER NOT NULL,
    internal_rules VARCHAR NOT NULL        -- JSON array of rules that constrain the module internally
);
"""

# Columns added after a table first shipped; older databases gain them on open.
_ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("files_and_methods", "layer", "VARCHAR DEFAULT 'unknown'"),
    ("files_and_methods", "complexity", "INTEGER DEFAULT 1"),
    ("dependency_edges", "rule_violated", "VARCHAR"),
    ("dependency_edges", "declared_rule", "VARCHAR"),
    ("dependency_edges", "convention_rule", "VARCHAR"),
)

TABLES: tuple[str, ...] = (
    "files_and_methods",
    "dependency_edges",
    "commit_history",
    "vectors",
    "intended_rules",
    "intended_module_edges",
    "architecture_comparison",
    "module_conformance",
)


class AnalysisDB:
    """Thin wrapper around the single embedded DuckDB file."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = duckdb.connect(str(db_path))
        self.conn.execute(SCHEMA_SQL)
        for table, column, sql_type in _ADDED_COLUMNS:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {sql_type}")

    def close(self) -> None:
        self.conn.close()

    def clear_snapshot(self, snapshot: str) -> None:
        for table in TABLES:
            self.conn.execute(f"DELETE FROM {table} WHERE snapshot = ?", [snapshot])

    def _bulk_insert(self, table: str, columns: tuple[str, ...], rows: list[tuple[Any, ...]]) -> None:
        """Columnar bulk insert: one statement with one list parameter per column (#19).

        Row-by-row `executemany` was ~64x slower on 300k+ LOC repositories.
        """
        if not rows:
            return
        column_lists = [list(column) for column in zip(*rows)]
        select = ", ".join(f"unnest(?) AS {name}" for name in columns)
        self.conn.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) SELECT {select}",
            column_lists,
        )

    def insert_files_and_methods(self, rows: list[tuple[Any, ...]]) -> None:
        self._bulk_insert(
            "files_and_methods",
            ("id", "snapshot", "path", "module", "language", "class_name", "method_name",
             "start_line", "end_line", "loc", "lcom", "fan_in", "fan_out", "churn", "layer", "complexity"),
            rows,
        )

    def insert_dependency_edges(self, rows: list[tuple[Any, ...]]) -> None:
        self._bulk_insert(
            "dependency_edges",
            ("snapshot", "source_file", "target_file", "source_module", "target_module",
             "edge_type", "is_cycle", "is_layer_violation", "is_archunit_violation",
             "rule_violated", "declared_rule", "convention_rule"),
            rows,
        )

    def insert_intended_rules(self, rows: list[tuple[Any, ...]]) -> None:
        self._bulk_insert(
            "intended_rules",
            ("snapshot", "rule_name", "kind", "provider", "declared", "active", "source_selector",
             "target_selector", "allowed_subpackages", "source_modules", "target_modules", "file", "line", "message"),
            rows,
        )

    def insert_intended_module_edges(self, rows: list[tuple[Any, ...]]) -> None:
        self._bulk_insert(
            "intended_module_edges",
            ("snapshot", "source_module", "target_module", "constraint_kind", "rules"),
            rows,
        )

    def insert_architecture_comparison(self, rows: list[tuple[Any, ...]]) -> None:
        self._bulk_insert(
            "architecture_comparison",
            ("snapshot", "source_module", "target_module", "actual_edges", "violating_edges",
             "intended_constraint", "rules", "status", "bypasses_api"),
            rows,
        )

    def insert_module_conformance(self, rows: list[tuple[Any, ...]]) -> None:
        self._bulk_insert(
            "module_conformance",
            ("snapshot", "module", "constrained", "internal_violations", "outgoing_violations",
             "incoming_violations", "internal_rules"),
            rows,
        )

    def insert_commit_history(self, rows: list[tuple[str, str, str, str, str, list[str]]]) -> None:
        if not rows:
            return
        serialized = [
            (snap, fp, ch, ts, msg, json.dumps(co_changed))
            for snap, fp, ch, ts, msg, co_changed in rows
        ]
        self._bulk_insert(
            "commit_history",
            ("snapshot", "file_path", "commit_hash", "timestamp", "message", "co_changed_files"),
            serialized,
        )

    def insert_vectors(self, rows: list[tuple[str, str, str, list[float]]]) -> None:
        """Idempotently upsert embeddings into DuckDB's `vectors` table."""
        if not rows:
            return
        # Last write wins for duplicate keys inside one call, so the primary key never collides (#19).
        latest: dict[tuple[str, str, str], list[float]] = {}
        for snap, etype, eid, emb in rows:
            latest[(snap, etype, eid)] = [float(x) for x in emb]
        deduped = [(*key, emb) for key, emb in sorted(latest.items())]
        self.conn.execute("BEGIN TRANSACTION")
        try:
            self.conn.executemany(
                "DELETE FROM vectors WHERE snapshot = ? AND entity_type = ? AND entity_id = ?",
                [key for key in sorted(latest)],
            )
            self.conn.executemany(
                "INSERT INTO vectors (snapshot, entity_type, entity_id, embedding) VALUES (?, ?, ?, ?)",
                deduped,
            )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def query_nearest_neighbors(
        self,
        snapshot: str,
        entity_type: str,
        query_embedding: list[float],
        top_k: int = 5,
        exclude_id: str | None = None,
    ) -> list[tuple[str, float]]:
        """Run native DuckDB SQL cosine similarity search (`list_cosine_similarity`).

        Returns list of `(entity_id, cosine_similarity)` ordered descending.
        """
        dim = len(query_embedding)
        if dim == 0 or top_k <= 0:
            return []
        # Zero-norm vectors make list_cosine_similarity return NaN, which DuckDB sorts above 1.0;
        # keep only finite similarities so a degenerate vector can never win a top_k=1 query (#19).
        return self.conn.execute(
            """
            SELECT entity_id, sim FROM (
                SELECT entity_id,
                       ROUND(list_cosine_similarity(embedding, CAST(? AS DOUBLE[])), 6) AS sim
                FROM vectors
                WHERE snapshot = ?
                  AND entity_type = ?
                  AND (? IS NULL OR entity_id <> ?)
                  AND len(embedding) = ?
            )
            WHERE sim IS NOT NULL AND isfinite(sim)
            ORDER BY sim DESC, entity_id ASC
            LIMIT ?
            """,
            [query_embedding, snapshot, entity_type, exclude_id, exclude_id, dim, top_k],
        ).fetchall()

    def vector_stats(self, snapshot: str | None = None) -> list[dict[str, Any]]:
        """Return summary counts and vector dimensions grouped by snapshot and entity_type."""
        if snapshot:
            rows = self.conn.execute(
                """
                SELECT snapshot, entity_type, COUNT(*) AS count,
                       MIN(len(embedding)) AS min_dim, MAX(len(embedding)) AS max_dim
                FROM vectors
                WHERE snapshot = ?
                GROUP BY snapshot, entity_type
                ORDER BY snapshot, entity_type
                """,
                [snapshot],
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT snapshot, entity_type, COUNT(*) AS count,
                       MIN(len(embedding)) AS min_dim, MAX(len(embedding)) AS max_dim
                FROM vectors
                GROUP BY snapshot, entity_type
                ORDER BY snapshot, entity_type
                """
            ).fetchall()
        return [
            {
                "snapshot": r[0],
                "entity_type": r[1],
                "count": int(r[2]),
                "min_dim": int(r[3]) if r[3] is not None else 0,
                "max_dim": int(r[4]) if r[4] is not None else 0,
            }
            for r in rows
        ]

    def query_high_churn_commits(
        self,
        snapshot: str,
        min_commits: int = 5,
        limit_files: int = 20,
    ) -> dict[str, list[str]]:
        """Return {file_path: [commit_messages]} for the highest-churn files."""
        rows = self.conn.execute(
            """
            WITH top_files AS (
                SELECT file_path, COUNT(DISTINCT commit_hash) AS c
                FROM commit_history
                WHERE snapshot = ?
                GROUP BY file_path
                HAVING COUNT(DISTINCT commit_hash) >= ?
                ORDER BY c DESC, file_path ASC
                LIMIT ?
            )
            SELECT ch.file_path, ch.message
            FROM commit_history ch
            JOIN top_files tf ON ch.file_path = tf.file_path
            WHERE ch.snapshot = ?
            ORDER BY ch.file_path ASC, ch.timestamp DESC, ch.commit_hash ASC
            """,
            [snapshot, min_commits, limit_files, snapshot],
        ).fetchall()
        out: dict[str, list[str]] = {}
        for fp, msg in rows:
            out.setdefault(fp, []).append(msg)
        return out

    def query_suspicious_classes(
        self,
        snapshot: str,
        min_loc: int = 300,
        min_fan_in: int = 5,
        min_lcom: float = 0.7,
    ) -> list[tuple[Any, ...]]:
        """Phase 3 Gatekeeper query: identify suspicious classes for selective embedding."""
        return self.conn.execute(
            """
            SELECT path, class_name, loc, fan_in, lcom, churn
            FROM files_and_methods
            WHERE snapshot = ?
              AND method_name IS NULL
              AND class_name IS NOT NULL
              AND loc > ?
              AND fan_in > ?
              AND lcom > ?
            ORDER BY (loc * fan_in * lcom) DESC, path ASC
            """,
            [snapshot, min_loc, min_fan_in, min_lcom],
        ).fetchall()
