"""Standalone Embedding Lab: index any Git repo with neural embeddings + dependency graph + Git churn + interactive UI.

Respects `.gitignore` (via `git ls-files`), filters trivial/huge/lock files, extracts real imports
across Python, TypeScript/TSX/JavaScript, Java, and Markdown docs, embeds every eligible file into
DuckDB using real neural embeddings (`text-embedding-3-small` via `.env` or local `google/embeddinggemma-2`),
and generates a clean, seamless standalone HTML explorer (with optional `--serve` live neural search).

Usage:
    # Build standalone interactive HTML on any repo (auto-picks fastest real neural backend):
    .venv/bin/python -m engine.tools.embedding_lab --repo . --out docs/architecture/embedding-lab.html

    # Build AND serve with live natural-language neural search on http://127.0.0.1:8787:
    .venv/bin/python -m engine.tools.embedding_lab --repo . --out docs/architecture/embedding-lab.html --serve --port 8787
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import math
import os
import re
import subprocess
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import parse_qs, urlparse

import duckdb

from engine.evaluation.embedding_backends import DEFAULT_HF_EMBEDDING_MODEL, DEFAULT_TRUNCATE_DIM, embed_texts_detailed
from engine.core.envfile import get_setting

EXT_TO_TYPE: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".java": "java",
    ".kt": "kotlin",
    ".scala": "scala",
    ".go": "go",
    ".rs": "rust",
    ".md": "docs",
    ".mdx": "docs",
    ".rst": "docs",
    ".txt": "docs",
    ".css": "web",
    ".scss": "web",
    ".html": "web",
    ".toml": "config",
    ".yml": "config",
    ".yaml": "config",
    ".json": "config",
    ".sh": "shell",
}

SKIP_FILENAMES: frozenset[str] = frozenset({
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "cargo.lock",
    "composer.lock",
    ".ds_store",
    "license",
    "third_party_notices.md",
})

SKIP_SUBSTRINGS: tuple[str, ...] = (
    "/node_modules/",
    "/.git/",
    "/.venv/",
    "/__pycache__/",
    "/dist/",
    "/build/",
    "/target/",
    "/coverage/",
    "/.next/",
    "/public/data/",
    "/.claude/",
    "/.agent/",
    "/.agents/",
    "/.pytest_cache/",
)

SKIP_SUFFIXES: tuple[str, ...] = (
    ".min.js",
    ".min.css",
    ".map",
    ".lock",
    ".tsbuildinfo",
    ".pyc",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".pdf",
    ".zip",
    ".duckdb",
    ".wal",
)

CODE_TYPES: frozenset[str] = frozenset({"python", "typescript", "javascript", "java", "kotlin", "scala", "go", "rust"})


@dataclass
class RepoFile:
    rel_path: str
    abs_path: Path
    name: str
    folder: str
    top_dir: str
    file_type: str
    loc: int
    total_lines: int
    size_bytes: int
    symbols: list[str] = field(default_factory=list)
    summary_line: str = ""
    raw_text: str = ""
    raw_imports: list[str] = field(default_factory=list)
    java_package: str | None = None


def _git_files(repo_root: Path) -> list[str] | None:
    try:
        out = subprocess.check_output(
            ["git", "-c", "core.quotePath=false", "-C", str(repo_root),
             "ls-files", "--cached", "--others", "--exclude-standard"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        return sorted({line.strip() for line in out.splitlines() if line.strip()})
    except Exception:
        return None


def _walk_files(repo_root: Path) -> list[str]:
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(
            d for d in dirnames
            if not d.startswith(".") and d not in {"node_modules", "__pycache__", "dist", "build", "target", "venv", ".venv"}
        )
        for fname in sorted(filenames):
            rel = (Path(dirpath) / fname).relative_to(repo_root).as_posix()
            found.append(rel)
    return found


def _git_churn(repo_root: Path, tracked: set[str], max_commits: int = 800) -> dict[str, int]:
    """Fast per-file commit count via single git log pass."""
    try:
        out = subprocess.check_output(
            ["git", "-c", "core.quotePath=false", "-C", str(repo_root),
             "log", f"-n{max_commits}", "--no-merges", "--format=", "--name-only"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except Exception:
        return {}
    counts: Counter[str] = Counter()
    for line in out.splitlines():
        p = line.strip()
        if p in tracked:
            counts[p] += 1
    return dict(counts)


def _extract_symbols_and_imports(file_type: str, text: str) -> tuple[list[str], list[str], str | None, str]:
    symbols: list[str] = []
    imports: list[str] = []
    java_pkg: str | None = None
    summary = ""

    if file_type == "python":
        doc_m = re.match(r'^\s*(?:"""|\'\'\')([\s\S]*?)(?:"""|\'\'\')', text)
        if doc_m:
            summary = " ".join(doc_m.group(1).strip().splitlines()[:2])[:180]
        for m in re.finditer(r"^(?:class|def|async\s+def)\s+([A-Za-z_][A-Za-z0-9_]*)", text, re.M):
            name = m.group(1)
            if not name.startswith("__") and name not in symbols:
                symbols.append(name)
        for m in re.finditer(r"^\s*from\s+(\.{0,3}[A-Za-z0-9_.]*)\s+import\s+([^\n#]+)", text, re.M):
            mod = m.group(1).strip()
            imported = [part.strip().split(" as ")[0].strip() for part in m.group(2).split(",")]
            if mod:
                imports.append(mod)
                for item in imported[:8]:
                    if item and item != "*":
                        imports.append(f"{mod}.{item}" if not mod.endswith(".") else f"{mod}{item}")
        for m in re.finditer(r"^\s*import\s+([A-Za-z0-9_.,\s]+)", text, re.M):
            for part in m.group(1).split(","):
                mod = part.strip().split(" as ")[0].strip()
                if mod:
                    imports.append(mod)

    elif file_type in ("typescript", "javascript"):
        for m in re.finditer(r"\b(?:export\s+)?(?:default\s+)?(?:abstract\s+)?(?:class|interface|type|function|const)\s+([A-Z_a-z][A-Za-z0-9_]*)", text):
            name = m.group(1)
            if len(name) >= 3 and name not in symbols:
                symbols.append(name)
                if len(symbols) >= 24:
                    break
        for m in re.finditer(r"""(?:import|export)\s+(?:[\s\S]{0,220}?\s+from\s+)?['"]([^'"]+)['"]""", text):
            imports.append(m.group(1).strip())
        for m in re.finditer(r"""require\(\s*['"]([^'"]+)['"]\s*\)""", text):
            imports.append(m.group(1).strip())

    elif file_type == "java":
        pkg_m = re.search(r"^\s*package\s+([A-Za-z0-9_.]+)\s*;", text, re.M)
        if pkg_m:
            java_pkg = pkg_m.group(1)
        for m in re.finditer(r"\b(?:class|interface|enum|record)\s+([A-Z][A-Za-z0-9_]*)", text):
            if m.group(1) not in symbols:
                symbols.append(m.group(1))
        for m in re.finditer(r"^\s*import\s+(?:static\s+)?([A-Za-z0-9_.*]+)\s*;", text, re.M):
            imports.append(m.group(1))

    elif file_type == "docs":
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("#"):
                heading = s.lstrip("#").strip()
                if heading and heading not in symbols:
                    symbols.append(heading)
                    if not summary:
                        summary = heading[:180]
                    if len(symbols) >= 12:
                        break
            elif not summary and s and not s.startswith("<!--") and not s.startswith("|"):
                summary = s[:180]
        for m in re.finditer(r"\]\(([^)#\s]+)\)", text):
            target = m.group(1).strip()
            if not target.startswith(("http://", "https://", "mailto:", "#")):
                imports.append(target)
        for m in re.finditer(r"`([A-Za-z0-9_./-]+\.(?:py|ts|tsx|js|jsx|java|md|toml|json|yml|yaml))`", text):
            imports.append(m.group(1))

    if not summary:
        for line in text.splitlines():
            s = line.strip().lstrip("/*#- ").strip()
            if len(s) >= 12 and not s.startswith(("import ", "from ", "package ", "export ", "<!doctype", "<html")):
                summary = s[:180]
                break

    return symbols[:20], imports, java_pkg, summary


def discover_repo_files(
    repo_root: Path,
    *,
    min_lines: int = 15,
    max_bytes: int = 150_000,
    max_files: int = 350,
    include_tests: bool = False,
) -> tuple[list[RepoFile], dict[str, int]]:
    """Discover non-gitignored files meeting line/size filters."""
    repo_root = repo_root.resolve()
    raw_paths = _git_files(repo_root)
    is_git = raw_paths is not None
    if raw_paths is None:
        raw_paths = _walk_files(repo_root)

    stats: dict[str, int] = {
        "total_non_ignored": len(raw_paths),
        "skipped_type_or_generated": 0,
        "skipped_too_small": 0,
        "skipped_too_large": 0,
        "skipped_tests": 0,
        "gitignore_used": 1 if is_git else 0,
    }

    discovered: list[RepoFile] = []
    for rel in raw_paths:
        norm = f"/{rel}"
        p = PurePosixPath(rel)
        low_name = p.name.lower()
        if low_name in SKIP_FILENAMES or any(sub in norm for sub in SKIP_SUBSTRINGS) or low_name.endswith(SKIP_SUFFIXES):
            stats["skipped_type_or_generated"] += 1
            continue
        if not include_tests and (
            "/tests/" in norm or "/test/" in norm or "/__tests__/" in norm
            or low_name.startswith("test_") or low_name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx", "test.java"))
        ):
            stats["skipped_tests"] += 1
            continue

        file_type = EXT_TO_TYPE.get(p.suffix.lower())
        if not file_type:
            if p.name in ("Makefile", "Dockerfile"):
                file_type = "config"
            else:
                stats["skipped_type_or_generated"] += 1
                continue

        # Skip standalone HTML artifacts we generated inside docs/architecture
        if file_type == "web" and p.suffix.lower() == ".html" and rel.startswith("docs/"):
            stats["skipped_type_or_generated"] += 1
            continue

        abs_path = repo_root / rel
        if not abs_path.is_file() or abs_path.is_symlink():
            stats["skipped_type_or_generated"] += 1
            continue
        try:
            size = abs_path.stat().st_size
        except OSError:
            continue
        if size > max_bytes:
            stats["skipped_too_large"] += 1
            continue

        try:
            raw_bytes = abs_path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw_bytes[:4096]:
            stats["skipped_type_or_generated"] += 1
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        lines = text.splitlines()
        loc = sum(1 for ln in lines if ln.strip())
        if loc < min_lines:
            stats["skipped_too_small"] += 1
            continue

        symbols, raw_imports, java_pkg, summary = _extract_symbols_and_imports(file_type, text)
        parts = rel.split("/")
        top_dir = parts[0] if len(parts) > 1 else "(root)"
        folder = p.parent.as_posix() if p.parent.as_posix() != "." else "(root)"
        discovered.append(
            RepoFile(
                rel_path=rel,
                abs_path=abs_path,
                name=p.name,
                folder=folder,
                top_dir=top_dir,
                file_type=file_type,
                loc=loc,
                total_lines=len(lines),
                size_bytes=size,
                symbols=symbols,
                summary_line=summary,
                raw_text=text,
                raw_imports=raw_imports,
                java_package=java_pkg,
            )
        )

    if len(discovered) > max_files:
        discovered.sort(key=lambda f: (0 if f.file_type in CODE_TYPES else 1, -f.loc, f.rel_path))
        discovered = sorted(discovered[:max_files], key=lambda f: f.rel_path)

    stats["indexed"] = len(discovered)
    return discovered, stats


def resolve_dependencies(files: list[RepoFile]) -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, int]]:
    """Resolve imports & explicit doc references across Python, TS/JS, Java, and Markdown."""
    by_path = {f.rel_path: f for f in files}
    py_index: dict[str, str] = {}
    ts_index: dict[str, str] = {}
    java_index: dict[str, str] = {}

    for f in files:
        p = PurePosixPath(f.rel_path)
        no_ext = f.rel_path[: -len(p.suffix)] if p.suffix else f.rel_path
        if f.file_type == "python":
            mod = no_ext.replace("/", ".")
            py_index[mod] = f.rel_path
            if p.stem == "__init__":
                py_index[p.parent.as_posix().replace("/", ".")] = f.rel_path
        elif f.file_type in ("typescript", "javascript"):
            ts_index[f.rel_path] = f.rel_path
            ts_index[no_ext] = f.rel_path
            if p.stem == "index":
                ts_index[p.parent.as_posix()] = f.rel_path
        elif f.file_type == "java" and f.java_package:
            java_index[f"{f.java_package}.{p.stem}"] = f.rel_path
            for sym in f.symbols[:6]:
                java_index[f"{f.java_package}.{sym}"] = f.rel_path

    def norm_posix(path_str: str) -> str:
        out: list[str] = []
        for part in PurePosixPath(path_str).parts:
            if part in ("", "."):
                continue
            if part == "..":
                if out:
                    out.pop()
            else:
                out.append(part)
        return "/".join(out)

    outgoing: dict[str, set[str]] = defaultdict(set)
    incoming: dict[str, set[str]] = defaultdict(set)

    for f in files:
        src = f.rel_path
        parent = PurePosixPath(src).parent.as_posix()
        parent = "" if parent == "." else parent

        for imp in f.raw_imports:
            target: str | None = None
            if f.file_type == "python":
                if imp.startswith("."):
                    dots = len(imp) - len(imp.lstrip("."))
                    rest = imp.lstrip(".")
                    base_parts = parent.split("/") if parent else []
                    up = max(0, len(base_parts) - (dots - 1))
                    prefix = ".".join(base_parts[:up])
                    cand = f"{prefix}.{rest}" if (prefix and rest) else (prefix or rest)
                    target = py_index.get(cand)
                else:
                    target = py_index.get(imp)
                    if not target and "." in imp:
                        target = py_index.get(imp.rsplit(".", 1)[0])
            elif f.file_type in ("typescript", "javascript"):
                if imp.startswith("."):
                    cand = norm_posix(f"{parent}/{imp}" if parent else imp)
                    target = ts_index.get(cand)
                elif imp.startswith("@/"):
                    cand = "src/" + imp[2:]
                    target = ts_index.get(cand) or ts_index.get(f"web/{cand}")
                elif imp.startswith("app/"):
                    target = ts_index.get("src/main/webapp/" + imp)
                else:
                    target = ts_index.get(imp)
            elif f.file_type == "java":
                target = java_index.get(imp)
                if not target and "." in imp:
                    target = java_index.get(imp.rsplit(".", 1)[0])
            elif f.file_type == "docs":
                cleaned = imp.strip("./")
                if cleaned in by_path:
                    target = cleaned
                else:
                    rel_cand = norm_posix(f"{parent}/{imp}" if parent else imp)
                    if rel_cand in by_path:
                        target = rel_cand

            if target and target != src and target in by_path:
                outgoing[src].add(target)
                incoming[target].add(src)

    blast: dict[str, int] = {}
    for f in files:
        fid = f.rel_path
        seen: set[str] = set()
        stack = list(incoming.get(fid, ()))
        while stack:
            cur = stack.pop()
            if cur in seen or cur == fid:
                continue
            seen.add(cur)
            stack.extend(incoming.get(cur, ()))
        blast[fid] = len(seen)

    return (
        {k: sorted(v) for k, v in outgoing.items()},
        {k: sorted(v) for k, v in incoming.items()},
        blast,
    )


def _embedding_doc(f: RepoFile) -> str:
    syms = ", ".join(f.symbols[:18])
    excerpt = "\n".join(line for line in f.raw_text.splitlines() if line.strip())[:1100]
    return (
        f"title: {f.name} ({f.folder}, {f.file_type}) | "
        f"text: Path {f.rel_path}. Symbols: {syms}. Summary: {f.summary_line}.\n{excerpt}"
    )


def _compute_matrix_and_pca(vectors: list[list[float]]) -> tuple[list[list[float]], list[tuple[float, float]]]:
    """Compute pairwise cosine similarity matrix & 2D PCA coordinates via Torch (or pure Python)."""
    n = len(vectors)
    if n == 0:
        return [], []
    try:
        import torch

        mat = torch.tensor(vectors, dtype=torch.float32)
        sim_mat = (mat @ mat.T).clamp(-1.0, 1.0).tolist()
        if n == 1:
            return sim_mat, [(0.5, 0.5)]
        centered = mat - mat.mean(dim=0, keepdim=True)
        u, s, _ = torch.linalg.svd(centered, full_matrices=False)
        coords = (u[:, :2] * s[:2]).tolist()
    except Exception:
        sim_mat = [[sum(x * y for x, y in zip(a, b)) for b in vectors] for a in vectors]
        coords = [(v[0], v[1] if len(v) > 1 else 0.0) for v in vectors]

    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    xr = (x_max - x_min) or 1.0
    yr = (y_max - y_min) or 1.0
    norm_coords = [
        (round(0.06 + 0.88 * ((x - x_min) / xr), 4), round(0.08 + 0.84 * ((y - y_min) / yr), 4))
        for x, y in coords
    ]
    return sim_mat, norm_coords


_THEME_STOP = frozenset({
    "src", "lib", "app", "web", "docs", "test", "tests", "main", "index", "init", "readme",
    "json", "toml", "yaml", "yml", "py", "ts", "tsx", "java", "md", "file", "files", "data",
    "utils", "helper", "helpers", "core", "common", "base", "types", "model", "models", "check",
})


def _cluster_domains(files: list[RepoFile], sim_mat: list[list[float]], blast: dict[str, int]) -> list[dict[str, Any]]:
    """Deterministic greedy semantic clustering over 256d file vectors."""
    n = len(files)
    if n < 3:
        return []
    order = sorted(range(n), key=lambda i: (-blast.get(files[i].rel_path, 0), -files[i].loc, files[i].rel_path))
    assigned = [False] * n
    clusters: list[list[int]] = []

    for seed in order:
        if assigned[seed]:
            continue
        members = [seed]
        assigned[seed] = True
        for j in range(n):
            if not assigned[j] and sim_mat[seed][j] >= 0.56:
                members.append(j)
                assigned[j] = True
        if len(members) >= 3:
            clusters.append(members)

    result: list[dict[str, Any]] = []
    for cid, members in enumerate(sorted(clusters, key=lambda m: (-len(m), files[m[0]].rel_path))[:8], start=1):
        words: Counter[str] = Counter()
        for i in members:
            tokens = re.findall(r"[A-Za-z][a-z]{2,}", files[i].name + " " + " ".join(files[i].symbols[:4]))
            for tok in set(t.lower() for t in tokens):
                if tok not in _THEME_STOP and len(tok) >= 4:
                    words[tok] += 1
        top_words = [w.capitalize() for w, _ in words.most_common(3)]
        label = " · ".join(top_words) if top_words else f"Domain Cluster {cid}"
        dirs = sorted({files[i].top_dir for i in members})
        types = sorted({files[i].file_type for i in members})
        reps = sorted(members, key=lambda i: (-blast.get(files[i].rel_path, 0), -files[i].loc))[:6]
        result.append({
            "id": f"cluster-{cid}",
            "label": label,
            "file_count": len(members),
            "dir_count": len(dirs),
            "dirs": dirs,
            "types": types,
            "scattered": len(dirs) >= 3,
            "files": [
                {"path": files[i].rel_path, "name": files[i].name, "file_type": files[i].file_type, "blast": blast.get(files[i].rel_path, 0)}
                for i in reps
            ],
        })
    return result


def _resolve_backend(requested: str, model: str | None) -> tuple[str, str]:
    if requested == "auto":
        if get_setting("OPENAI_API_KEY"):
            return "openai", model or "text-embedding-3-small"
        return "local-st", model or DEFAULT_HF_EMBEDDING_MODEL
    if requested == "openai":
        return "openai", model or "text-embedding-3-small"
    if requested == "local-st":
        return "local-st", model or DEFAULT_HF_EMBEDDING_MODEL
    if requested == "ollama":
        return "ollama", model or "embeddinggemma-2"
    return "local-tfidf", "tfidf-128"


def build_lab_data(
    repo_root: Path,
    *,
    db_path: Path,
    min_lines: int = 15,
    max_bytes: int = 150_000,
    max_files: int = 350,
    include_tests: bool = False,
    backend: str = "auto",
    model: str | None = None,
    url: str | None = None,
    truncate_dim: int = DEFAULT_TRUNCATE_DIM,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    files, filter_stats = discover_repo_files(
        repo_root,
        min_lines=min_lines,
        max_bytes=max_bytes,
        max_files=max_files,
        include_tests=include_tests,
    )
    if not files:
        raise RuntimeError(f"No eligible files found in {repo_root} (min_lines={min_lines})")

    outgoing, incoming, blast = resolve_dependencies(files)
    churn_map = _git_churn(repo_root, {f.rel_path for f in files})
    resolved_backend, resolved_model = _resolve_backend(backend, model)

    docs = [_embedding_doc(f) for f in files]
    batch = embed_texts_detailed(
        docs,
        model=resolved_model,
        base_url=url,
        backend=resolved_backend,
        truncate_dim=truncate_dim,
        strict=False,
    )

    # Persist into DuckDB for live /api/search SQL cosine similarity
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(db_path))
    conn.execute("DROP TABLE IF EXISTS lab_vectors")
    conn.execute("""
        CREATE TABLE lab_vectors (
            rel_path VARCHAR PRIMARY KEY,
            file_type VARCHAR NOT NULL,
            top_dir VARCHAR NOT NULL,
            embedding DOUBLE[] NOT NULL
        )
    """)
    conn.executemany(
        "INSERT INTO lab_vectors VALUES (?, ?, ?, ?)",
        [(f.rel_path, f.file_type, f.top_dir, [float(x) for x in vec]) for f, vec in zip(files, batch.vectors)],
    )
    conn.close()

    sim_mat, coords_2d = _compute_matrix_and_pca(batch.vectors)
    by_path = {f.rel_path: f for f in files}
    clusters = _cluster_domains(files, sim_mat, blast)

    file_records: list[dict[str, Any]] = []
    hidden_twins_seen: set[tuple[str, str]] = set()
    hidden_twins: list[dict[str, Any]] = []
    doc_gaps: list[dict[str, Any]] = []

    for idx, f in enumerate(files):
        fid = f.rel_path
        imp_set = set(outgoing.get(fid, []))
        rev_set = set(incoming.get(fid, []))
        row_sims = sim_mat[idx]
        ranked_others = sorted(
            ((j, row_sims[j]) for j in range(len(files)) if j != idx),
            key=lambda kv: (-kv[1], files[kv[0]].rel_path),
        )

        similar_by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
        best_doc_sim = 0.0
        best_doc_path: str | None = None
        has_explicit_doc = any(by_path[d].file_type == "docs" for d in rev_set if d in by_path)

        for j, raw_sim in ranked_others:
            if not math.isfinite(raw_sim) or raw_sim <= 0.15:
                continue
            sim_f = round(max(0.0, min(1.0, float(raw_sim))), 4)
            other = files[j]
            other_path = other.rel_path
            other_type = other.file_type

            if other_type == "docs" and sim_f > best_doc_sim:
                best_doc_sim = sim_f
                best_doc_path = other_path

            if len(similar_by_type[other_type]) < 6:
                if other_path in imp_set and other_path in rev_set:
                    rel_kind = "mutual_import"
                elif other_path in imp_set:
                    rel_kind = "imports"
                elif other_path in rev_set:
                    rel_kind = "imported_by"
                elif other.top_dir != f.top_dir or other_type != f.file_type:
                    rel_kind = "hidden_bridge"
                else:
                    rel_kind = "semantic_peer"
                similar_by_type[other_type].append({
                    "path": other_path,
                    "name": other.name,
                    "folder": other.folder,
                    "top_dir": other.top_dir,
                    "file_type": other_type,
                    "similarity": sim_f,
                    "relation": rel_kind,
                    "loc": other.loc,
                    "blast": blast.get(other_path, 0),
                })

            if (
                sim_f >= 0.56
                and (other.top_dir != f.top_dir or other_type != f.file_type)
                and other_path not in imp_set
                and other_path not in rev_set
            ):
                pair_key = (min(fid, other_path), max(fid, other_path))
                if pair_key not in hidden_twins_seen:
                    hidden_twins_seen.add(pair_key)
                    bridge_kind = (
                        "Cross-language mirror"
                        if (f.file_type in CODE_TYPES and other_type in CODE_TYPES and f.file_type != other_type)
                        else ("Code ↔ Docs semantic match" if ("docs" in (f.file_type, other_type)) else "Cross-folder twin")
                    )
                    hidden_twins.append({
                        "file_a": fid,
                        "type_a": f.file_type,
                        "dir_a": f.top_dir,
                        "file_b": other_path,
                        "type_b": other_type,
                        "dir_b": other.top_dir,
                        "similarity": sim_f,
                        "kind": bridge_kind,
                        "combined_blast": blast.get(fid, 0) + blast.get(other_path, 0),
                    })

        if f.file_type in CODE_TYPES and (blast.get(fid, 0) >= 2 or f.loc >= 100):
            gap_score = round(
                (1 + blast.get(fid, 0))
                * math.log1p(f.loc)
                * (1.0 - best_doc_sim)
                * (1.0 if not has_explicit_doc else 0.45),
                2,
            )
            doc_gaps.append({
                "path": fid,
                "name": f.name,
                "folder": f.folder,
                "file_type": f.file_type,
                "loc": f.loc,
                "churn": churn_map.get(fid, 0),
                "blast": blast.get(fid, 0),
                "direct_dependents": len(rev_set),
                "has_explicit_doc": has_explicit_doc,
                "best_doc_sim": best_doc_sim,
                "best_doc_path": best_doc_path,
                "gap_score": gap_score,
            })

        file_records.append({
            "path": fid,
            "name": f.name,
            "folder": f.folder,
            "top_dir": f.top_dir,
            "file_type": f.file_type,
            "loc": f.loc,
            "total_lines": f.total_lines,
            "churn": churn_map.get(fid, 0),
            "symbols": f.symbols[:12],
            "summary": f.summary_line,
            "imports": outgoing.get(fid, []),
            "imported_by": incoming.get(fid, []),
            "blast": blast.get(fid, 0),
            "best_doc_sim": best_doc_sim,
            "has_explicit_doc": has_explicit_doc,
            "x": coords_2d[idx][0],
            "y": coords_2d[idx][1],
            "similar_by_type": dict(similar_by_type),
        })

    hidden_twins.sort(key=lambda t: (-t["similarity"], -t["combined_blast"], t["file_a"]))
    doc_gaps.sort(key=lambda g: (-g["gap_score"], -g["blast"], g["path"]))

    cross_lang = [t for t in hidden_twins if t["kind"] == "Cross-language mirror"][:12]
    cross_dir = [t for t in hidden_twins if t["kind"] == "Cross-folder twin"][:12]
    code_doc = [t for t in hidden_twins if t["kind"] == "Code ↔ Docs semantic match"][:12]
    top_bridges = sorted(cross_lang + cross_dir + code_doc, key=lambda t: (-t["similarity"], t["file_a"]))

    type_counts = Counter(f.file_type for f in files)
    dir_counts = Counter(f.top_dir for f in files)

    return {
        "meta": {
            "repo_name": repo_root.name,
            "repo_path": str(repo_root),
            "backend": batch.backend,
            "model": batch.model,
            "dimensions": batch.dimensions,
            "embed_ms": batch.elapsed_ms,
            "total_sec": round(time.perf_counter() - t0, 2),
            "min_lines": min_lines,
            "max_bytes": max_bytes,
            "include_tests": include_tests,
            "filter_stats": filter_stats,
            "type_counts": dict(sorted(type_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "dir_counts": dict(sorted(dir_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "db_path": str(db_path),
        },
        "files": file_records,
        "hidden_bridges": top_bridges,
        "doc_gaps": doc_gaps[:24],
        "clusters": clusters,
    }


# The page itself; write_lab_html fills in __TITLE__ and __DATA_JSON__.
HTML_TEMPLATE_PATH = Path(__file__).with_name("embedding_lab.html")


def write_lab_html(data: dict[str, Any], out_html: Path) -> None:
    out_html.parent.mkdir(parents=True, exist_ok=True)
    safe_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = (
        HTML_TEMPLATE_PATH.read_text(encoding="utf-8")
        .replace("__TITLE__", html_lib.escape(data["meta"]["repo_name"]))
        .replace("__DATA_JSON__", safe_json)
    )
    out_html.write_text(page, encoding="utf-8")


def serve_lab(out_html: Path, db_path: Path, backend: str, model: str, url: str | None, truncate_dim: int, port: int) -> None:
    """Serve the interactive HTML + live /api/search?q=... powered by neural embeddings + DuckDB."""
    html_bytes = out_html.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html", f"/{out_html.name}"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if parsed.path == "/api/search":
                q = (parse_qs(parsed.query).get("q") or [""])[0].strip()
                if not q:
                    self._send_json({"hits": [], "elapsed_ms": 0})
                    return
                res = embed_texts_detailed(
                    [f"task: code retrieval | query: {q}"],
                    model=model,
                    base_url=url,
                    backend=backend,
                    truncate_dim=truncate_dim,
                    strict=False,
                )
                conn = duckdb.connect(str(db_path), read_only=True)
                try:
                    rows = conn.execute(
                        """
                        SELECT rel_path, file_type,
                               ROUND(list_cosine_similarity(embedding, CAST(? AS DOUBLE[])), 4) AS sim
                        FROM lab_vectors
                        ORDER BY sim DESC, rel_path ASC
                        LIMIT 10
                        """,
                        [res.vectors[0]],
                    ).fetchall()
                finally:
                    conn.close()
                self._send_json({
                    "query": q,
                    "elapsed_ms": res.elapsed_ms,
                    "hits": [{"path": r[0], "file_type": r[1], "similarity": float(r[2])} for r in rows],
                })
                return

            self.send_response(404)
            self.end_headers()

        def _send_json(self, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"[embedding-lab] Serving live UI + neural search at http://127.0.0.1:{port}/", flush=True)
    server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone Embedding Lab for any Git repository")
    parser.add_argument("--repo", required=True, type=Path, help="Target repository path")
    parser.add_argument("--out", required=True, type=Path, help="Output standalone HTML file")
    parser.add_argument("--db", type=Path, default=None, help="DuckDB path (default: <out>.duckdb)")
    parser.add_argument("--min-lines", type=int, default=15, help="Skip files with fewer non-blank lines (default: 15)")
    parser.add_argument("--max-bytes", type=int, default=150_000, help="Skip files larger than this (default: 150KB)")
    parser.add_argument("--max-files", type=int, default=350, help="Max files to embed (default: 350)")
    parser.add_argument("--include-tests", action="store_true", help="Include test files in embedding index")
    parser.add_argument("--backend", default="auto", choices=["auto", "openai", "local-st", "ollama", "local-tfidf"])
    parser.add_argument("--model", default=None)
    parser.add_argument("--url", default=None)
    parser.add_argument("--truncate-dim", type=int, default=DEFAULT_TRUNCATE_DIM)
    parser.add_argument("--serve", action="store_true", help="Start local HTTP server with live /api/search")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args(argv)

    db_path = args.db or args.out.with_suffix(".duckdb")
    resolved_backend, resolved_model = _resolve_backend(args.backend, args.model)
    data = build_lab_data(
        args.repo.resolve(),
        db_path=db_path.resolve(),
        min_lines=args.min_lines,
        max_bytes=args.max_bytes,
        max_files=args.max_files,
        include_tests=args.include_tests,
        backend=resolved_backend,
        model=resolved_model,
        url=args.url,
        truncate_dim=args.truncate_dim,
    )
    write_lab_html(data, args.out.resolve())
    m = data["meta"]
    print(
        f"[embedding-lab] Indexed {len(data['files'])} files in {m['repo_name']} using "
        f"{m['backend']}:{m['model']} ({m['dimensions']}d) in {m['total_sec']}s -> {args.out}"
    )
    print(f"  types: {m['type_counts']}")
    print(f"  hidden bridges: {len(data['hidden_bridges'])} | doc gaps: {len(data['doc_gaps'])} | clusters: {len(data['clusters'])}")

    if args.serve:
        serve_lab(args.out.resolve(), db_path.resolve(), resolved_backend, resolved_model, args.url, args.truncate_dim, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
