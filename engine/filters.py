"""Aggressive file filter, module extractor, and layer classifier."""

from __future__ import annotations

import os
from dataclasses import dataclass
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


def discover_source_files(repo_root: Path) -> list[SourceFile]:
    """Deterministically walk repo_root and return filtered SourceFile objects."""
    repo_root = repo_root.resolve()
    discovered: list[SourceFile] = []

    for dirpath, dirnames, filenames in os.walk(repo_root):
        # Prune excluded directories in-place (sorted for determinism)
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith(".")
        )
        for fname in sorted(filenames):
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
    return discovered


def discover_archunit_files(repo_root: Path) -> list[Path]:
    """Find ArchUnit test files (even inside src/test) to extract intended architecture rules."""
    repo_root = repo_root.resolve()
    archunit_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith(".")
        )
        for fname in sorted(filenames):
            if fname.endswith(".java") and ("Architecture" in fname or "ArchUnit" in fname or "ArchTest" in fname):
                archunit_files.append(Path(dirpath) / fname)
    return archunit_files
