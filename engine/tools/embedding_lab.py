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

from engine.evaluation.embeddings import DEFAULT_HF_EMBEDDING_MODEL, DEFAULT_TRUNCATE_DIM, embed_texts_detailed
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


HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ — Semantic Code Explorer (Embedding Lab)</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #f5f4ef;
    --card: #ffffff;
    --card-2: #eeece5;
    --ink: #161814;
    --ink-2: #3a3f35;
    --muted: #5e6357;
    --border: #d5d1c5;
    --border-strong: #989385;

    --python: #2457a8; --python-bg: #e5effd;
    --typescript: #0f6b56; --typescript-bg: #e0f4ee;
    --javascript: #8c5a00; --javascript-bg: #fcf1d4;
    --java: #a63414; --java-bg: #fceae4;
    --docs: #62349e; --docs-bg: #efe8fc;
    --config: #53584e; --config-bg: #e9e8e2;
    --web: #9c2b68; --web-bg: #fbe8f2;

    --accent: #155c44;
    --accent-bg: #e1f2eb;
    --warn: #b42d12;
    --warn-bg: #fdece8;
    --amber: #875000;
    --amber-bg: #fdf2d9;
    --shadow: 0 2px 10px rgba(22, 24, 20, 0.06);
    --radius: 10px;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
  }

  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #111310; --card: #1a1d18; --card-2: #232720;
      --ink: #f0f2ea; --ink-2: #d2d6ca; --muted: #9ca293;
      --border: #343a30; --border-strong: #5d6557;
      --python: #8ebbff; --python-bg: #16294a;
      --typescript: #6ce3be; --typescript-bg: #12362c;
      --javascript: #f7c763; --javascript-bg: #3b2a0d;
      --java: #ff987d; --java-bg: #3c1c15;
      --docs: #cdaeff; --docs-bg: #291c42;
      --config: #c2c6bc; --config-bg: #292d26;
      --web: #ff99cc; --web-bg: #3c192c;
      --accent: #6ce3be; --accent-bg: #12362c;
      --warn: #ff947c; --warn-bg: #3d1c15;
      --amber: #f7c763; --amber-bg: #3b2a0d;
      --shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
    }
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #111310; --card: #1a1d18; --card-2: #232720;
    --ink: #f0f2ea; --ink-2: #d2d6ca; --muted: #9ca293;
    --border: #343a30; --border-strong: #5d6557;
    --python: #8ebbff; --python-bg: #16294a;
    --typescript: #6ce3be; --typescript-bg: #12362c;
    --javascript: #f7c763; --javascript-bg: #3b2a0d;
    --java: #ff987d; --java-bg: #3c1c15;
    --docs: #cdaeff; --docs-bg: #291c42;
    --config: #c2c6bc; --config-bg: #292d26;
    --web: #ff99cc; --web-bg: #3c192c;
    --accent: #6ce3be; --accent-bg: #12362c;
    --warn: #ff947c; --warn-bg: #3d1c15;
    --amber: #f7c763; --amber-bg: #3b2a0d;
    --shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
  }

  *, *::before, *::after { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: 14px; line-height: 1.5; }
  code { font-family: var(--mono); }
  :focus-visible { outline: 3px solid var(--warn); outline-offset: 2px; }

  header {
    position: sticky; top: 0; z-index: 40;
    background: var(--card); border-bottom: 1px solid var(--border);
    padding: 12px 20px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
  }
  .brand h1 { margin: 0; font-size: 18px; letter-spacing: -0.02em; display: flex; align-items: center; gap: 8px; }
  .brand p { margin: 2px 0 0; font-size: 12.5px; color: var(--muted); }

  .meta-pills { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
  .pill {
    display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 999px;
    font-size: 12px; font-weight: 700; border: 1px solid var(--border); background: var(--card-2); color: var(--ink-2);
  }
  .pill.accent { background: var(--accent-bg); color: var(--accent); border-color: var(--accent); }
  .pill.warn { background: var(--warn-bg); color: var(--warn); border-color: var(--warn); }
  .pill.amber { background: var(--amber-bg); color: var(--amber); border-color: var(--amber); }

  .btn {
    min-block-size: 32px; padding: 4px 12px; border-radius: 7px; border: 1px solid var(--border-strong);
    background: var(--card); color: var(--ink); font-size: 12.5px; font-weight: 600; cursor: pointer;
  }
  .btn:hover { background: var(--card-2); }

  .subbar {
    background: var(--card); border-bottom: 1px solid var(--border);
    padding: 10px 20px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
  }
  .nav-modes { display: flex; flex-wrap: wrap; gap: 6px; }
  .mode-btn {
    min-block-size: 34px; padding: 6px 13px; border-radius: 7px; border: 1px solid var(--border);
    background: var(--card); color: var(--ink-2); font-size: 13px; font-weight: 700; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px;
  }
  .mode-btn:hover { background: var(--card-2); }
  .mode-btn[aria-pressed="true"] { background: var(--ink); color: var(--bg); border-color: var(--ink); }

  .search-box { display: flex; align-items: center; gap: 8px; flex: 1; max-width: 480px; min-width: 220px; }
  .search-input {
    flex: 1; min-block-size: 36px; padding: 6px 12px; border-radius: 7px;
    border: 1px solid var(--border-strong); background: var(--bg); color: var(--ink); font-size: 13.5px;
  }

  main { max-width: 1560px; margin: 0 auto; padding: 18px 20px 44px; }

  .tbadge {
    display: inline-flex; align-items: center; padding: 2px 7px; border-radius: 5px;
    font-family: var(--mono); font-size: 11px; font-weight: 700; text-transform: uppercase;
  }
  .tbadge.python { background: var(--python-bg); color: var(--python); }
  .tbadge.typescript { background: var(--typescript-bg); color: var(--typescript); }
  .tbadge.javascript { background: var(--javascript-bg); color: var(--javascript); }
  .tbadge.java { background: var(--java-bg); color: var(--java); }
  .tbadge.docs { background: var(--docs-bg); color: var(--docs); }
  .tbadge.config { background: var(--config-bg); color: var(--config); }
  .tbadge.web { background: var(--web-bg); color: var(--web); }

  .rel-badge {
    display: inline-flex; align-items: center; gap: 4px; padding: 2px 7px; border-radius: 4px;
    font-size: 11px; font-weight: 700; white-space: nowrap; flex: none;
  }
  .rel-badge.hidden_bridge { background: var(--amber-bg); color: var(--amber); }
  .rel-badge.imports, .rel-badge.imported_by, .rel-badge.mutual_import { background: var(--accent-bg); color: var(--accent); }
  .rel-badge.semantic_peer { background: var(--card-2); color: var(--muted); }

  /* VIEW 1: FILE EXPLORER */
  .explorer-grid { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 18px; align-items: start; }
  @media (max-width: 980px) { .explorer-grid { grid-template-columns: 1fr; } }

  .sidebar {
    position: sticky; top: 76px; max-height: calc(100vh - 96px);
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: var(--shadow); display: flex; flex-direction: column; overflow: hidden;
  }
  .sidebar-controls { padding: 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
  .chip-row { display: flex; flex-wrap: wrap; gap: 5px; }
  .filter-chip {
    padding: 3px 9px; border-radius: 999px; border: 1px solid var(--border); background: var(--card-2);
    color: var(--ink-2); font-size: 11.5px; font-weight: 600; cursor: pointer;
  }
  .filter-chip[aria-pressed="true"] { background: var(--ink); color: var(--bg); border-color: var(--ink); }

  .sort-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 12px; color: var(--muted); }
  .sort-select {
    padding: 4px 8px; border-radius: 6px; border: 1px solid var(--border-strong);
    background: var(--card); color: var(--ink); font-size: 12px;
  }

  .file-list { overflow-y: auto; flex: 1; padding: 6px; display: flex; flex-direction: column; gap: 3px; }
  .file-row {
    width: 100%; text-align: left; padding: 8px 10px; border-radius: 7px; border: 1px solid transparent;
    background: transparent; color: var(--ink); cursor: pointer; display: flex; flex-direction: column; gap: 3px;
  }
  .file-row:hover { background: var(--card-2); }
  .file-row[aria-current="true"] { background: var(--card-2); border-color: var(--ink); }
  .file-row-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
  .file-row-name { font-weight: 700; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .file-row-sub { font-family: var(--mono); font-size: 11px; color: var(--muted); display: flex; justify-content: space-between; gap: 8px; }

  /* Detail Stage */
  .stage-card {
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: var(--shadow); padding: 20px 22px;
  }
  .file-header { border-bottom: 1px solid var(--border); padding-bottom: 14px; margin-bottom: 16px; }
  .file-header-top { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 6px; }
  .file-header h2 { margin: 0 0 4px; font-size: 21px; word-break: break-word; }
  .file-path-full { font-family: var(--mono); font-size: 12.5px; color: var(--muted); }
  .file-summary { margin: 8px 0 0; font-size: 13.8px; color: var(--ink-2); }

  .metrics-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 10px; margin-bottom: 16px; }
  .metric-box { background: var(--card-2); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }
  .metric-box.warn { background: var(--warn-bg); border-color: var(--warn); }
  .metric-val { font-family: var(--mono); font-size: 18px; font-weight: 800; }
  .metric-lbl { font-size: 11.5px; color: var(--muted); }

  .deps-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 18px; }
  @media (max-width: 720px) { .deps-grid { grid-template-columns: 1fr; } }
  .dep-card { background: var(--card-2); border: 1px solid var(--border); border-radius: 8px; padding: 11px 13px; }
  .dep-card h3 { margin: 0 0 8px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
  .dep-chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .jump-chip {
    padding: 3px 9px; border-radius: 5px; border: 1px solid var(--border-strong); background: var(--card);
    color: var(--ink); font-family: var(--mono); font-size: 11.5px; cursor: pointer;
    display: inline-flex; align-items: center; gap: 5px;
  }
  .jump-chip:hover { background: var(--accent-bg); border-color: var(--accent); }

  /* Grouped Similar Files by File Type */
  .sim-heading { margin: 4px 0 12px; font-size: 15px; display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .sim-groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 14px; }
  .sim-group { background: var(--card-2); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
  .sim-group-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
  .sim-list { display: flex; flex-direction: column; gap: 8px; }

  .sim-item {
    width: 100%; text-align: left; padding: 9px 11px; border-radius: 7px; border: 1px solid var(--border);
    background: var(--card); color: var(--ink); cursor: pointer; display: flex; flex-direction: column; gap: 4px;
  }
  .sim-item:hover { border-color: var(--ink); }
  .sim-item-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .sim-name { font-weight: 700; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sim-pct { font-family: var(--mono); font-size: 12.5px; font-weight: 800; color: var(--accent); flex: none; }
  .sim-bar { height: 5px; border-radius: 99px; background: var(--card-2); overflow: hidden; }
  .sim-bar span { display: block; height: 100%; background: var(--accent); border-radius: 99px; }
  .sim-meta { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-family: var(--mono); font-size: 11px; color: var(--muted); }

  /* Bridges, Clusters & Doc Gaps Cards */
  .cards-2col { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 14px; }
  .insight-card {
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 15px 17px; box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 9px;
  }
  .bridge-pair { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .bridge-arrow { font-weight: 800; color: var(--muted); }

  /* 2D Semantic Map */
  .map-wrap {
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    box-shadow: var(--shadow); padding: 14px; display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 16px;
  }
  @media (max-width: 980px) { .map-wrap { grid-template-columns: 1fr; } }
  .scatter-svg { width: 100%; height: 600px; background: var(--bg); border: 1px solid var(--border); border-radius: 7px; display: block; }
  .dot { cursor: pointer; transition: r 0.12s ease, opacity 0.12s ease; }
  .dot:hover { stroke: var(--ink); stroke-width: 2.5; }
  .map-inspector { display: flex; flex-direction: column; gap: 10px; }

  .hidden { display: none !important; }
  .search-banner {
    background: var(--accent-bg); border: 1px solid var(--accent); border-radius: 8px;
    padding: 12px 15px; margin-bottom: 16px;
  }
</style>
</head>
<body>

<header>
  <div class="brand">
    <h1>Semantic Code Explorer · <span id="repo-title"></span></h1>
    <p id="repo-sub"></p>
  </div>
  <div class="meta-pills">
    <span class="pill accent" id="model-pill"></span>
    <span class="pill" id="filter-pill"></span>
    <button type="button" class="btn" id="theme-btn">Theme: Auto</button>
  </div>
</header>

<div class="subbar">
  <div class="nav-modes" role="group" aria-label="Explorer views">
    <button type="button" class="mode-btn" data-view="explore" aria-pressed="true">🔍 Similar Files (By Type)</button>
    <button type="button" class="mode-btn" data-view="bridges" aria-pressed="false">⚡ Hidden Bridges</button>
    <button type="button" class="mode-btn" data-view="docgaps" aria-pressed="false">📄 Doc Gaps</button>
    <button type="button" class="mode-btn" data-view="clusters" aria-pressed="false">🧩 Semantic Domains</button>
    <button type="button" class="mode-btn" data-view="map" aria-pressed="false">✦ 2D Semantic Map</button>
  </div>
  <form class="search-box" id="search-form">
    <input type="search" id="global-search" class="search-input" placeholder="Search files, symbols, or concepts…">
    <button type="submit" class="btn">Search</button>
  </form>
</div>

<main>
  <div id="live-search-results" class="search-banner hidden"></div>

  <!-- VIEW 1: FILE SIMILARITY EXPLORER -->
  <section id="view-explore">
    <div class="explorer-grid">
      <aside class="sidebar" aria-label="Repository files">
        <div class="sidebar-controls">
          <div class="chip-row" id="type-chips"></div>
          <div class="sort-row">
            <span id="file-count-label"></span>
            <select id="sort-select" class="sort-select" aria-label="Sort files">
              <option value="blast">Sort: Blast radius</option>
              <option value="churn">Sort: Most changed (Git)</option>
              <option value="loc">Sort: Largest (LOC)</option>
              <option value="docgap">Sort: Least documented</option>
              <option value="name">Sort: Path A–Z</option>
            </select>
          </div>
        </div>
        <div class="file-list" id="file-list"></div>
      </aside>

      <div class="stage-card" id="file-stage"></div>
    </div>
  </section>

  <!-- VIEW 2: HIDDEN BRIDGES & TWINS -->
  <section id="view-bridges" class="hidden">
    <div style="margin-bottom:14px;">
      <h2 style="margin:0 0 4px;font-size:18px;">Hidden Semantic Bridges (Zero Direct Import)</h2>
      <p style="margin:0;color:var(--muted);">Files across different folders or languages that neural embeddings revealed to be tightly related — e.g. backend/frontend contracts, duplicated logic, or unlinked documentation.</p>
    </div>
    <div class="chip-row" id="bridge-filters" style="margin-bottom:14px;"></div>
    <div class="cards-2col" id="bridges-grid"></div>
  </section>

  <!-- VIEW 3: UNDOCUMENTED BOTTLENECKS -->
  <section id="view-docgaps" class="hidden">
    <div style="margin-bottom:14px;">
      <h2 style="margin:0 0 4px;font-size:18px;">Undocumented High-Impact Code (Doc-Gap Radar)</h2>
      <p style="margin:0;color:var(--muted);">High-blast-radius, high-LOC code files whose closest semantic match in Markdown docs is weak — immediately showing what newcomers struggle to understand.</p>
    </div>
    <div class="cards-2col" id="docgaps-grid"></div>
  </section>

  <!-- VIEW 4: SEMANTIC DOMAINS -->
  <section id="view-clusters" class="hidden">
    <div style="margin-bottom:14px;">
      <h2 style="margin:0 0 4px;font-size:18px;">Auto-Discovered Semantic Domains</h2>
      <p style="margin:0;color:var(--muted);">Clusters discovered directly from the 256-dim file embeddings — showing what the repository actually does and which concerns are scattered across too many folders.</p>
    </div>
    <div class="cards-2col" id="clusters-grid"></div>
  </section>

  <!-- VIEW 5: 2D SEMANTIC MAP -->
  <section id="view-map" class="hidden">
    <div class="map-wrap">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
          <div>
            <strong style="font-size:15px;">2D PCA Projection of Neural Embeddings</strong>
            <span style="font-size:12px;color:var(--muted);margin-left:8px;">Dot size = Blast Radius · Click any dot to trace imports (solid) &amp; semantic neighbors (dashed)</span>
          </div>
          <div class="chip-row" id="map-legend"></div>
        </div>
        <svg id="scatter-svg" class="scatter-svg" viewBox="0 0 960 600"></svg>
      </div>
      <div class="map-inspector" id="map-inspector"></div>
    </div>
  </section>
</main>

<script id="lab-data" type="application/json">__DATA_JSON__</script>
<script>
(() => {
  'use strict';
  const DATA = JSON.parse(document.getElementById('lab-data').textContent);
  const FILES = DATA.files;
  const BY_PATH = new Map(FILES.map(f => [f.path, f]));
  const META = DATA.meta;

  const TYPE_COLORS = {
    python: 'var(--python)', typescript: 'var(--typescript)', javascript: 'var(--javascript)',
    java: 'var(--java)', docs: 'var(--docs)', config: 'var(--config)', web: 'var(--web)'
  };
  const TYPE_LABELS = {
    python: '🐍 Python', typescript: '📘 TypeScript', javascript: '📒 JavaScript',
    java: '☕ Java', docs: '📄 Docs', config: '⚙ Config', web: '🎨 Web'
  };
  const REL_LABELS = {
    hidden_bridge: '⚡ Hidden bridge',
    imports: '→ Imports',
    imported_by: '← Imported by',
    mutual_import: '⇄ Mutual import',
    semantic_peer: '≈ Peer'
  };

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  document.getElementById('repo-title').textContent = META.repo_name;
  document.getElementById('repo-sub').textContent =
    `${FILES.length} files embedded (from ${META.filter_stats.total_non_ignored} non-gitignored) in ${META.total_sec}s · respects .gitignore · min ${META.min_lines} lines · max ${Math.round(META.max_bytes/1024)} KB`;
  document.getElementById('model-pill').textContent = `✦ ${META.model} (${META.dimensions}d · ${META.backend})`;
  document.getElementById('filter-pill').textContent =
    Object.entries(META.type_counts).map(([k, v]) => `${k}: ${v}`).join(' · ');

  let activeView = 'explore';
  let activeType = 'all';
  let activeBridgeKind = 'all';
  let sortMode = 'blast';
  let selectedPath = [...FILES].sort((a, b) => (b.blast - a.blast) || (b.churn - a.churn) || (b.loc - a.loc))[0]?.path || FILES[0]?.path;
  let searchText = '';

  function switchView(view) {
    activeView = view;
    document.querySelectorAll('[data-view]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === view)));
    ['explore', 'bridges', 'docgaps', 'clusters', 'map'].forEach(v => {
      document.getElementById(`view-${v}`).classList.toggle('hidden', v !== view);
    });
    if (view === 'map') renderScatter();
  }
  document.querySelectorAll('[data-view]').forEach(b => b.addEventListener('click', () => switchView(b.dataset.view)));

  function jumpToFile(path) {
    if (!BY_PATH.has(path)) return;
    selectedPath = path;
    activeType = 'all';
    renderTypeChips();
    renderFileList();
    renderFileStage();
    switchView('explore');
  }

  function renderTypeChips() {
    const el = document.getElementById('type-chips');
    const types = [['all', FILES.length], ...Object.entries(META.type_counts)];
    el.innerHTML = types.map(([t, cnt]) => `
      <button type="button" class="filter-chip" data-ftype="${esc(t)}" aria-pressed="${t === activeType}">
        ${t === 'all' ? 'All' : esc(t)} (${cnt})
      </button>
    `).join('');
    el.querySelectorAll('[data-ftype]').forEach(btn => {
      btn.addEventListener('click', () => {
        activeType = btn.dataset.ftype;
        renderTypeChips();
        renderFileList();
      });
    });
  }

  function filteredFiles() {
    const q = searchText.trim().toLowerCase();
    return FILES.filter(f => {
      if (activeType !== 'all' && f.file_type !== activeType) return false;
      if (!q) return true;
      return `${f.path} ${f.file_type} ${f.symbols.join(' ')} ${f.summary}`.toLowerCase().includes(q);
    }).sort((a, b) => {
      if (sortMode === 'blast') return (b.blast - a.blast) || (b.imported_by.length - a.imported_by.length) || (b.loc - a.loc);
      if (sortMode === 'churn') return (b.churn - a.churn) || (b.blast - a.blast);
      if (sortMode === 'loc') return b.loc - a.loc;
      if (sortMode === 'docgap') return (a.best_doc_sim - b.best_doc_sim) || (b.blast - a.blast);
      return a.path.localeCompare(b.path);
    });
  }

  function renderFileList() {
    const list = filteredFiles();
    document.getElementById('file-count-label').textContent = `${list.length} files`;
    const container = document.getElementById('file-list');
    container.innerHTML = list.map(f => `
      <button type="button" class="file-row" data-fpath="${esc(f.path)}" aria-current="${f.path === selectedPath}">
        <div class="file-row-top">
          <span class="file-row-name">${esc(f.name)}</span>
          <span class="tbadge ${esc(f.file_type)}">${esc(f.file_type)}</span>
        </div>
        <div class="file-row-sub">
          <span>${esc(f.folder)}</span>
          <span>${f.blast ? `💥 ${f.blast}` : `${f.loc}L`}${f.churn ? ` · ${f.churn}c` : ''}</span>
        </div>
      </button>
    `).join('');
    container.querySelectorAll('[data-fpath]').forEach(btn => {
      btn.addEventListener('click', () => {
        selectedPath = btn.dataset.fpath;
        renderFileList();
        renderFileStage();
      });
    });
  }

  function renderFileStage() {
    const f = BY_PATH.get(selectedPath);
    const stage = document.getElementById('file-stage');
    if (!f) { stage.innerHTML = '<p>Select a file to inspect.</p>'; return; }

    const groups = Object.entries(f.similar_by_type || {}).sort((a, b) => (b[1][0]?.similarity || 0) - (a[1][0]?.similarity || 0));

    stage.innerHTML = `
      <div class="file-header">
        <div class="file-header-top">
          <span class="tbadge ${esc(f.file_type)}">${esc(TYPE_LABELS[f.file_type] || f.file_type)}</span>
          <span class="pill">📁 ${esc(f.folder)}</span>
          ${f.blast >= 3 ? `<span class="pill warn">💥 Blast radius: ${f.blast} files</span>` : ''}
          ${f.churn >= 5 ? `<span class="pill amber">🔥 Changed ${f.churn}× in Git</span>` : ''}
          ${f.has_explicit_doc ? `<span class="pill accent">📄 Explicitly documented</span>` : ''}
        </div>
        <h2>${esc(f.name)}</h2>
        <div class="file-path-full">${esc(f.path)}</div>
        ${f.summary ? `<p class="file-summary">${esc(f.summary)}</p>` : ''}
      </div>

      <div class="metrics-strip">
        <div class="metric-box ${f.blast >= 5 ? 'warn' : ''}">
          <div class="metric-val">${f.blast}</div>
          <div class="metric-lbl">Blast radius (files affected)</div>
        </div>
        <div class="metric-box">
          <div class="metric-val">${f.imports.length} out / ${f.imported_by.length} in</div>
          <div class="metric-lbl">Direct repo imports</div>
        </div>
        <div class="metric-box">
          <div class="metric-val">${f.loc} LOC</div>
          <div class="metric-lbl">${f.churn} Git commits · ${f.symbols.length} symbols</div>
        </div>
        <div class="metric-box ${f.best_doc_sim < 0.45 && f.file_type !== 'docs' ? 'warn' : ''}">
          <div class="metric-val">${Math.round(f.best_doc_sim * 100)}%</div>
          <div class="metric-lbl">Closest doc semantic match</div>
        </div>
      </div>

      <div class="deps-grid">
        <div class="dep-card">
          <h3>→ This File Depends On (${f.imports.length})</h3>
          <div class="dep-chips">
            ${f.imports.length ? f.imports.map(p => `<button type="button" class="jump-chip" data-jump="${esc(p)}">${esc(BY_PATH.get(p)?.name || p)}</button>`).join('') : '<span style="color:var(--muted);font-size:12.5px;">No resolved internal imports</span>'}
          </div>
        </div>
        <div class="dep-card">
          <h3>← Files Depending On This (${f.imported_by.length})</h3>
          <div class="dep-chips">
            ${f.imported_by.length ? f.imported_by.map(p => `<button type="button" class="jump-chip" data-jump="${esc(p)}">${esc(BY_PATH.get(p)?.name || p)}</button>`).join('') : '<span style="color:var(--muted);font-size:12.5px;">Nothing imports this file directly</span>'}
          </div>
        </div>
      </div>

      ${f.symbols.length ? `
      <div style="margin-bottom:16px;display:flex;flex-wrap:wrap;align-items:center;gap:6px;">
        <span style="font-size:11.5px;font-weight:700;text-transform:uppercase;color:var(--muted);">Key Symbols:</span>
        ${f.symbols.map(s => `<code style="font-size:11.5px;background:var(--card-2);padding:2px 7px;border-radius:4px;">${esc(s)}</code>`).join('')}
      </div>` : ''}

      <h3 class="sim-heading">
        <span>Most Similar Files — Sorted by File Type (<code>${esc(META.model)}</code>)</span>
        <span style="font-size:12px;color:var(--muted);font-weight:500;">Click any match to jump there</span>
      </h3>

      <div class="sim-groups">
        ${groups.map(([ftype, items]) => `
          <div class="sim-group">
            <div class="sim-group-head">
              <span class="tbadge ${esc(ftype)}">${esc(TYPE_LABELS[ftype] || ftype)}</span>
              <span style="font-size:11.5px;color:var(--muted);">Top ${items.length}</span>
            </div>
            <div class="sim-list">
              ${items.map(item => `
                <button type="button" class="sim-item" data-jump="${esc(item.path)}">
                  <div class="sim-item-top">
                    <span class="sim-name">${esc(item.name)}</span>
                    <span class="sim-pct">${Math.round(item.similarity * 100)}%</span>
                  </div>
                  <div class="sim-bar"><span style="width:${Math.round(item.similarity * 100)}%"></span></div>
                  <div class="sim-meta">
                    <span>${esc(item.folder)}</span>
                    <span class="rel-badge ${esc(item.relation)}">${esc(REL_LABELS[item.relation] || item.relation)}</span>
                  </div>
                </button>
              `).join('')}
            </div>
          </div>
        `).join('')}
      </div>
    `;

    stage.querySelectorAll('[data-jump]').forEach(btn => {
      btn.addEventListener('click', () => jumpToFile(btn.dataset.jump));
    });
  }

  function renderBridges() {
    const kinds = ['all', ...new Set(DATA.hidden_bridges.map(b => b.kind))];
    const bf = document.getElementById('bridge-filters');
    bf.innerHTML = kinds.map(k => `
      <button type="button" class="filter-chip" data-bkind="${esc(k)}" aria-pressed="${k === activeBridgeKind}">
        ${k === 'all' ? `All (${DATA.hidden_bridges.length})` : esc(k)}
      </button>
    `).join('');
    bf.querySelectorAll('[data-bkind]').forEach(btn => {
      btn.addEventListener('click', () => { activeBridgeKind = btn.dataset.bkind; renderBridges(); });
    });

    const items = DATA.hidden_bridges.filter(b => activeBridgeKind === 'all' || b.kind === activeBridgeKind);
    const grid = document.getElementById('bridges-grid');
    grid.innerHTML = items.map(b => `
      <div class="insight-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <span class="rel-badge hidden_bridge">⚡ ${esc(b.kind)}</span>
          <strong style="font-family:var(--mono);color:var(--accent);font-size:15px;">${Math.round(b.similarity * 100)}% match</strong>
        </div>
        <div class="bridge-pair">
          <button type="button" class="jump-chip" data-jump="${esc(b.file_a)}">
            <span class="tbadge ${esc(b.type_a)}">${esc(b.type_a)}</span> ${esc(b.file_a)}
          </button>
          <span class="bridge-arrow">↔</span>
          <button type="button" class="jump-chip" data-jump="${esc(b.file_b)}">
            <span class="tbadge ${esc(b.type_b)}">${esc(b.type_b)}</span> ${esc(b.file_b)}
          </button>
        </div>
        <div style="font-size:12.5px;color:var(--muted);">
          Different locations (<code>${esc(b.dir_a)}/</code> vs <code>${esc(b.dir_b)}/</code>) · <strong>Zero direct import</strong> · Combined blast radius: ${b.combined_blast} files
        </div>
      </div>
    `).join('') || '<p>No hidden bridges found above similarity threshold.</p>';
    grid.querySelectorAll('[data-jump]').forEach(btn => btn.addEventListener('click', () => jumpToFile(btn.dataset.jump)));
  }

  function renderDocGaps() {
    const grid = document.getElementById('docgaps-grid');
    grid.innerHTML = DATA.doc_gaps.map((g, i) => `
      <div class="insight-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div style="display:flex;align-items:center;gap:6px;">
            <span class="pill warn">#${i + 1} Doc Gap</span>
            <span class="tbadge ${esc(g.file_type)}">${esc(g.file_type)}</span>
          </div>
          <span style="font-family:var(--mono);font-size:12.5px;font-weight:700;">Best doc match: ${Math.round(g.best_doc_sim * 100)}%</span>
        </div>
        <div>
          <button type="button" class="jump-chip" data-jump="${esc(g.path)}" style="font-size:13px;font-weight:700;">${esc(g.path)}</button>
        </div>
        <div style="font-size:13px;color:var(--ink-2);">
          <strong>Blast radius: ${g.blast} files</strong> (${g.direct_dependents} direct dependents) · ${g.loc} LOC · ${g.churn} Git commits ·
          ${g.has_explicit_doc ? 'Mentioned in a doc, weak semantic overlap' : '<strong>No explicit doc mention found</strong>'}
        </div>
        ${g.best_doc_path ? `<div style="font-size:12px;color:var(--muted);">Closest existing doc: <button type="button" class="jump-chip" data-jump="${esc(g.best_doc_path)}">${esc(g.best_doc_path)}</button></div>` : ''}
      </div>
    `).join('') || '<p>All high-impact files are well documented!</p>';
    grid.querySelectorAll('[data-jump]').forEach(btn => btn.addEventListener('click', () => jumpToFile(btn.dataset.jump)));
  }

  function renderClusters() {
    const grid = document.getElementById('clusters-grid');
    grid.innerHTML = (DATA.clusters || []).map(c => `
      <div class="insight-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <strong style="font-size:15.5px;">${esc(c.label)}</strong>
          ${c.scattered ? `<span class="pill warn">Scattered across ${c.dir_count} folders</span>` : `<span class="pill accent">${c.file_count} cohesive files</span>`}
        </div>
        <div style="font-size:12.5px;color:var(--muted);">
          Folders: ${c.dirs.map(d => `<code>${esc(d)}</code>`).join(', ')} · Types: ${c.types.join(', ')}
        </div>
        <div class="dep-chips">
          ${c.files.map(f => `
            <button type="button" class="jump-chip" data-jump="${esc(f.path)}">
              <span class="tbadge ${esc(f.file_type)}">${esc(f.file_type)}</span>
              ${esc(f.name)} ${f.blast ? `(💥${f.blast})` : ''}
            </button>
          `).join('')}
        </div>
      </div>
    `).join('') || '<p>Not enough tightly-coupled files to form semantic clusters.</p>';
    grid.querySelectorAll('[data-jump]').forEach(btn => btn.addEventListener('click', () => jumpToFile(btn.dataset.jump)));
  }

  let mapSelected = selectedPath;
  function renderScatter() {
    const svg = document.getElementById('scatter-svg');
    const legend = document.getElementById('map-legend');
    legend.innerHTML = Object.keys(META.type_counts).map(t =>
      `<span class="tbadge ${esc(t)}">${esc(t)}</span>`
    ).join('');

    const W = 960, H = 600;
    const sel = BY_PATH.get(mapSelected) || FILES[0];
    const selImps = new Set(sel.imports);
    const selRevs = new Set(sel.imported_by);
    const selPeers = new Set(Object.values(sel.similar_by_type).flat().sort((a, b) => b.similarity - a.similarity).slice(0, 6).map(p => p.path));

    let lines = '';
    FILES.forEach(f => {
      if (f.path === sel.path) return;
      const x1 = sel.x * W, y1 = sel.y * H, x2 = f.x * W, y2 = f.y * H;
      if (selImps.has(f.path) || selRevs.has(f.path)) {
        lines += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="var(--accent)" stroke-width="2" opacity="0.85" />`;
      } else if (selPeers.has(f.path)) {
        lines += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="var(--amber)" stroke-width="1.6" stroke-dasharray="5 4" opacity="0.85" />`;
      }
    });

    const dots = FILES.map(f => {
      const cx = (f.x * W).toFixed(1), cy = (f.y * H).toFixed(1);
      const r = Math.min(13, 4.5 + Math.sqrt(f.blast) * 1.6).toFixed(1);
      const isSel = f.path === sel.path;
      const isRel = isSel || selImps.has(f.path) || selRevs.has(f.path) || selPeers.has(f.path);
      return `<circle class="dot" data-mpath="${esc(f.path)}" cx="${cx}" cy="${cy}" r="${isSel ? Number(r) + 3 : r}"
        fill="${TYPE_COLORS[f.file_type] || 'var(--muted)'}"
        opacity="${isRel ? '1' : '0.4'}"
        stroke="${isSel ? 'var(--ink)' : 'var(--card)'}" stroke-width="${isSel ? 3 : 1}">
        <title>${esc(f.path)} (${f.file_type}, ${f.loc} LOC, blast ${f.blast})</title>
      </circle>`;
    }).join('');

    const labelCandidates = [
      sel,
      ...FILES.filter(f => f.path !== sel.path && selPeers.has(f.path)),
    ];
    const placed = [];
    const labels = labelCandidates.map(f => {
      const lx = f.x * W + 10;
      const ly = f.y * H + 4;
      if (placed.some(p => Math.abs(p.x - lx) < 110 && Math.abs(p.y - ly) < 16)) return '';
      placed.push({ x: lx, y: ly });
      const pillW = Math.max(48, f.name.length * 6.8 + 10);
      return `<g pointer-events="none">
        <rect x="${(lx - 4).toFixed(1)}" y="${(ly - 11).toFixed(1)}" width="${pillW.toFixed(1)}" height="16" rx="3" fill="var(--card)" fill-opacity="0.88" stroke="var(--border)" stroke-width="0.8"/>
        <text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" font-size="11" font-family="var(--mono)" font-weight="${f.path === sel.path ? 800 : 600}" fill="var(--ink)">${esc(f.name)}</text>
      </g>`;
    }).join('');

    svg.innerHTML = lines + dots + labels;
    svg.querySelectorAll('[data-mpath]').forEach(c => {
      c.addEventListener('click', () => { mapSelected = c.dataset.mpath; renderScatter(); });
    });

    const topPeers = Object.values(sel.similar_by_type).flat().sort((a, b) => b.similarity - a.similarity).slice(0, 6);
    const insp = document.getElementById('map-inspector');
    insp.innerHTML = `
      <span class="tbadge ${esc(sel.file_type)}" style="align-self:flex-start;">${esc(sel.file_type)}</span>
      <h3 style="margin:0;font-size:16px;word-break:break-word;">${esc(sel.name)}</h3>
      <div style="font-family:var(--mono);font-size:11.5px;color:var(--muted);">${esc(sel.path)}</div>
      <div style="font-size:13px;"><strong>Blast radius:</strong> ${sel.blast} files · <strong>Imports:</strong> ${sel.imports.length} out / ${sel.imported_by.length} in · ${sel.loc} LOC</div>
      <div style="font-size:12px;color:var(--muted);">Solid green = direct imports · Dashed amber = closest neural neighbors</div>
      <button type="button" class="btn" id="open-in-explorer">Open Full File Breakdown →</button>
      <div style="font-size:12px;font-weight:700;margin-top:6px;">Closest Neural Neighbors:</div>
      ${topPeers.map(p => `
        <button type="button" class="sim-item" data-mjump="${esc(p.path)}">
          <div class="sim-item-top"><span class="sim-name">${esc(p.name)}</span><span class="sim-pct">${Math.round(p.similarity * 100)}%</span></div>
          <div class="sim-meta"><span>${esc(p.file_type)} · ${esc(p.folder)}</span></div>
        </button>
      `).join('')}
    `;
    document.getElementById('open-in-explorer').addEventListener('click', () => jumpToFile(sel.path));
    insp.querySelectorAll('[data-mjump]').forEach(b => b.addEventListener('click', () => { mapSelected = b.dataset.mjump; renderScatter(); }));
  }

  const searchInput = document.getElementById('global-search');
  const liveBanner = document.getElementById('live-search-results');
  searchInput.addEventListener('input', () => {
    searchText = searchInput.value;
    if (!searchText.trim()) liveBanner.classList.add('hidden');
    renderFileList();
  });

  document.getElementById('search-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const q = searchInput.value.trim();
    if (!q) { liveBanner.classList.add('hidden'); return; }
    if (location.protocol === 'http:' || location.protocol === 'https:') {
      try {
        const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
        if (res.ok) {
          const payload = await res.json();
          liveBanner.classList.remove('hidden');
          liveBanner.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
              <strong>✦ Live ${esc(META.model)} Neural Search for "${esc(q)}" (${payload.elapsed_ms} ms)</strong>
              <button type="button" class="btn" id="close-live">Clear</button>
            </div>
            <div class="chip-row">
              ${payload.hits.map(h => `
                <button type="button" class="jump-chip" data-ljump="${esc(h.path)}">
                  <span class="tbadge ${esc(h.file_type)}">${esc(h.file_type)}</span>
                  ${esc(h.path)} <strong>(${Math.round(h.similarity * 100)}%)</strong>
                </button>
              `).join('')}
            </div>
          `;
          document.getElementById('close-live').addEventListener('click', () => liveBanner.classList.add('hidden'));
          liveBanner.querySelectorAll('[data-ljump]').forEach(b => b.addEventListener('click', () => jumpToFile(b.dataset.ljump)));
          return;
        }
      } catch (_) {}
    }
    switchView('explore');
  });

  document.getElementById('sort-select').addEventListener('change', (ev) => {
    sortMode = ev.target.value;
    renderFileList();
  });

  const themeBtn = document.getElementById('theme-btn');
  const modes = ['auto', 'light', 'dark'];
  let modeIdx = 0;
  themeBtn.addEventListener('click', () => {
    modeIdx = (modeIdx + 1) % modes.length;
    const m = modes[modeIdx];
    if (m === 'auto') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', m);
    themeBtn.textContent = `Theme: ${m[0].toUpperCase() + m.slice(1)}`;
  });

  renderTypeChips();
  renderFileList();
  renderFileStage();
  renderBridges();
  renderDocGaps();
  renderClusters();
})();
</script>
</body>
</html>
"""


def write_lab_html(data: dict[str, Any], out_html: Path) -> None:
    out_html.parent.mkdir(parents=True, exist_ok=True)
    safe_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = (
        HTML_TEMPLATE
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
