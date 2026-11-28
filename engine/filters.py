"""Aggressive file filter, module extractor, and layer classifier."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from engine.config import (
    EXCLUDED_DIRS,
    EXCLUDED_FILE_SUFFIXES,
    EXCLUDED_PATH_SUBSTRINGS,
    EXTENSION_TO_LANGUAGE,
    MAX_FILE_BYTES,
)


@dataclass(frozen=True)
class SourceFile:
    rel_path: str  # POSIX relative path from repo root
    abs_path: Path
    language: str  # "java" | "typescript" | "tsx"
    module: str  # Intended module inferred from folder hierarchy
    layer: str  # Inferred architectural layer


def infer_layer(rel_path: str, language: str) -> str:
    """Infer architectural layer from POSIX path segments and filename."""
    lower = rel_path.lower()
    parts = set(lower.split("/"))
    filename = lower.rsplit("/", 1)[-1]

    if language in ("typescript", "tsx") or "webapp" in parts or "frontend" in parts:
        if "shared" in parts or "core" in parts:
            return "shared"
        return "client"

    # Java / backend layers
    if "web" in parts or "controller" in parts or "controllers" in parts or "rest" in parts or "resource" in parts:
        return "web"
    if filename.endswith(("resource.java", "controller.java")):
        return "web"
    if "repository" in parts or "repositories" in parts or "dao" in parts or filename.endswith("repository.java"):
        return "repository"
    if "service" in parts or "services" in parts or filename.endswith("service.java"):
        return "service"
    if "domain" in parts or "model" in parts or "models" in parts or "entity" in parts or "entities" in parts or "dto" in parts:
        return "domain"
    if "security" in parts or "config" in parts or "shared" in parts or "util" in parts:
        return "shared"
    return "unknown"


def infer_module(rel_path: str, language: str) -> str:
    """Infer intended module from folder hierarchy.

    Handles:
    - Java standard layouts: src/main/java/<tld>/<org>/<project>/<module>/...
      (e.g. src/main/java/de/tum/cit/aet/artemis/programming/... -> java:programming)
    - Angular/React webapp layouts: src/main/webapp/app/<module>/... -> web:<module>
    - Generic monorepo layouts: <top>/<subpkg>/...
    """
    parts = rel_path.split("/")

    # Java: find src/main/java anchor
    if language == "java":
        for i in range(len(parts) - 2):
            if parts[i] == "src" and parts[i + 1] == "main" and parts[i + 2] == "java":
                pkg_parts = parts[i + 3 : -1]  # exclude filename
                if not pkg_parts:
                    return "java:root"
                # Skip common reverse-DNS prefixes (e.g. de/tum/cit/aet/artemis or com/acme/app)
                skip = 0
                if pkg_parts[0] in {"com", "org", "net", "io", "de", "edu", "dev"}:
                    # Find first domain/module segment after org/project prefix
                    if len(pkg_parts) >= 5 and pkg_parts[0] == "de" and pkg_parts[1] == "tum":
                        # e.g. de/tum/cit/aet/artemis/<module> or de/tum/in/www1/artemis/<module>
                        skip = 5
                    elif len(pkg_parts) >= 4:
                        skip = 3
                    elif len(pkg_parts) >= 3:
                        skip = 2
                module_parts = pkg_parts[skip:]
                if module_parts:
                    return f"java:{module_parts[0]}"
                return f"java:{pkg_parts[-1]}"
        # Fallback for non-standard Java layout
        dirs = parts[:-1]
        if dirs:
            return f"java:{dirs[0]}"
        return "java:root"

    # TypeScript / TSX
    for marker in ("webapp/app", "src/app", "src/features", "src/modules", "src"):
        marker_parts = marker.split("/")
        for i in range(len(parts) - len(marker_parts)):
            if parts[i : i + len(marker_parts)] == marker_parts:
                after = parts[i + len(marker_parts) : -1]
                if after:
                    return f"web:{after[0]}"
                return "web:root"

    dirs = parts[:-1]
    if dirs:
        return f"web:{dirs[0]}"
    return "web:root"


def is_excluded_path(rel_path: str, filename: str) -> bool:
    """Return True if the file should be aggressively filtered out."""
    normalized = f"/{rel_path}"
    for sub in EXCLUDED_PATH_SUBSTRINGS:
        if sub in normalized:
            return True
    for suffix in EXCLUDED_FILE_SUFFIXES:
        if filename.endswith(suffix):
            return True
    return False


MIN_BUILD_ROOTS = 3  # fewer declared build units than this: fall back to package/folder modules


def _nearest_root(rel_path: str, roots: set[str]) -> str | None:
    parts = rel_path.split("/")[:-1]
    for i in range(len(parts), -1, -1):
        candidate = "/".join(parts[:i])
        if candidate in roots:
            return candidate
    return None


def apply_build_modules(files: list[SourceFile], package_roots: set[str]) -> list[SourceFile]:
    """Use the repository's declared build units as intended modules when it has several (#5, #15).

    Java: every directory holding `src/main/java` is a Maven/Gradle module (keycloak has ~90).
    TypeScript: every non-root directory holding a `package.json` is a workspace package
    (cal.com's apps/* and packages/*). A single-unit repository (Artemis) keeps the package-
    and folder-based modules from `infer_module`.
    """
    java_roots = {
        f.rel_path.split("/src/main/java/", 1)[0]
        for f in files
        if f.language == "java" and "/src/main/java/" in f"/{f.rel_path}"
    }
    java_roots = {"" if r.startswith("src/main/java") else r for r in java_roots}
    ts_roots = {r for r in package_roots if r}
    ts_used = {
        root for f in files if f.language in ("typescript", "tsx")
        if (root := _nearest_root(f.rel_path, ts_roots)) is not None
    }
    out: list[SourceFile] = []
    for f in files:
        module = f.module
        if f.language == "java" and len(java_roots) >= MIN_BUILD_ROOTS and "/src/main/java/" in f"/{f.rel_path}":
            root = f.rel_path.split("/src/main/java/", 1)[0] if not f.rel_path.startswith("src/main/java/") else ""
            module = f"java:{root or 'root'}"
        elif f.language in ("typescript", "tsx") and len(ts_used) >= MIN_BUILD_ROOTS:
            root = _nearest_root(f.rel_path, ts_roots)
            if root:
                module = f"web:{root}"
        out.append(replace(f, module=module) if module != f.module else f)
    return out


def _is_archunit_file(fname: str) -> bool:
    return fname.endswith(".java") and ("Architecture" in fname or "ArchUnit" in fname or "ArchTest" in fname)


_CONFIG_KINDS: dict[str, str] = {
    "package.json": "package_json",
    "biome.json": "biome",
    "biome.jsonc": "biome",
    ".eslintrc": "eslint",
    ".eslintrc.json": "eslint",
    ".eslintrc.js": "eslint",
    ".eslintrc.cjs": "eslint",
    ".eslintrc.mjs": "eslint",
    "eslint.config.js": "eslint",
    "eslint.config.mjs": "eslint",
    "eslint.config.cjs": "eslint",
    "eslint.config.ts": "eslint",
    "eslint.config.mts": "eslint",
    "eslint.config.cts": "eslint",
    ".dependency-cruiser.js": "dependency_cruiser",
    ".dependency-cruiser.cjs": "dependency_cruiser",
    ".dependency-cruiser.mjs": "dependency_cruiser",
    ".dependency-cruiser.json": "dependency_cruiser",
    "project.json": "nx_project",
}


def config_kind(fname: str) -> str | None:
    """The kind of rule or build file a file name denotes (`IntendedContext.config_files`), if any."""
    return _CONFIG_KINDS.get(fname)


def discover_source_files(
    repo_root: Path,
    archunit_out: list[Path] | None = None,
    config_out: dict[str, list[Path]] | None = None,
) -> list[SourceFile]:
    """Deterministically walk repo_root and return filtered SourceFile objects.

    Pass `archunit_out` to collect ArchUnit test files in the same single directory walk (#30),
    and `config_out` to collect lint, dependency and build files by kind (`config_kind`).
    """
    repo_root = repo_root.resolve()
    discovered: list[SourceFile] = []
    package_roots: set[str] = set()

    for dirpath, dirnames, filenames in os.walk(repo_root):
        # Prune excluded directories in-place (sorted for determinism)
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith(".")
        )
        if "package.json" in filenames:
            rel_dir = Path(dirpath).relative_to(repo_root).as_posix()
            package_roots.add("" if rel_dir == "." else rel_dir)
        for fname in sorted(filenames):
            if archunit_out is not None and _is_archunit_file(fname):
                archunit_out.append(Path(dirpath) / fname)
            if config_out is not None and (kind := config_kind(fname)) is not None:
                config_out.setdefault(kind, []).append(Path(dirpath) / fname)
            ext = Path(fname).suffix.lower()
            language = EXTENSION_TO_LANGUAGE.get(ext)
            if not language:
                continue

            abs_path = Path(dirpath) / fname
            rel_path = abs_path.relative_to(repo_root).as_posix()

            if is_excluded_path(rel_path, fname):
                continue

            try:
                if abs_path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue

            module = infer_module(rel_path, language)
            layer = infer_layer(rel_path, language)
            discovered.append(
                SourceFile(
                    rel_path=rel_path,
                    abs_path=abs_path,
                    language=language,
                    module=module,
                    layer=layer,
                )
            )

    discovered.sort(key=lambda sf: sf.rel_path)
    return apply_build_modules(discovered, package_roots)


def discover_archunit_files(repo_root: Path) -> list[Path]:
    """Find ArchUnit test files (even inside src/test) to extract intended architecture rules."""
    repo_root = repo_root.resolve()
    archunit_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith(".")
        )
        for fname in sorted(filenames):
            if _is_archunit_file(fname):
                archunit_files.append(Path(dirpath) / fname)
    return archunit_files


def discover_doc_files(repo_root: Path, max_docs: int = 200) -> list[tuple[str, Path]]:
    """Deterministically discover Markdown documentation files (README, docs/**, ADRs)."""
    repo_root = repo_root.resolve()
    docs: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith(".")
        )
        for fname in sorted(filenames):
            if not fname.lower().endswith((".md", ".mdx")):
                continue
            abs_path = Path(dirpath) / fname
            if abs_path.is_symlink():
                continue
            try:
                if abs_path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            rel = abs_path.relative_to(repo_root).as_posix()
            docs.append((rel, abs_path))
    docs.sort(key=lambda item: (0 if "readme" in item[0].lower() or item[0].startswith("docs/") else 1, item[0]))
    return docs[:max_docs]
