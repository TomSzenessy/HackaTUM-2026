"""Aggressive file filter, module extractor, and layer classifier."""

from __future__ import annotations

import os
from pathlib import Path

from engine.core.code import SourceFile
from engine.core.config import (
    EXCLUDED_DIRS,
    EXCLUDED_FILE_SUFFIXES,
    EXCLUDED_PATH_SUBSTRINGS,
    MAX_FILE_BYTES,
)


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


def apply_build_modules(files: list[SourceFile], build_roots: dict[str, set[str]]) -> list[SourceFile]:
    """Let each language plugin use the repository's declared build units as modules (#5, #15).

    Java: every directory holding `src/main/java` (keycloak has ~90). TypeScript: every non-root
    directory holding a `package.json` (cal.com's apps/* and packages/*). Generic languages: their
    build markers (pyproject.toml, go.mod, Cargo.toml, *.csproj, ...). A plugin with fewer than three
    units keeps its folder-based modules.
    """
    from engine.languages import plugin_for

    groups: dict[str, list[SourceFile]] = {}
    for f in files:
        groups.setdefault(plugin_for(f.language).name, []).append(f)
    assigned: dict[str, SourceFile] = {}
    for name, group in groups.items():
        plugin = plugin_for(group[0].language)
        for f in plugin.assign_modules(group, build_roots.get(name, set())):
            assigned[f.rel_path] = f
    return [assigned[f.rel_path] for f in files]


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
    ".importlinter": "importlinter",
    "setup.cfg": "setup_cfg",
    "pyproject.toml": "pyproject",
    "tach.toml": "tach",
    "ruff.toml": "ruff",
    ".ruff.toml": "ruff",
    ".flake8": "flake8",
    "tox.ini": "flake8",
    ".pylintrc": "pylintrc",
    "pylintrc": "pylintrc",
}


def config_kind(fname: str) -> str | None:
    """The kind of rule or build file a file name denotes (`IntendedContext.config_files`), if any.

    Fixed names are listed above; a language plugin can name its own rule files through
    `rule_file_kind` (Java: ArchUnit test classes, kind `archunit`).
    """
    kind = _CONFIG_KINDS.get(fname)
    if kind is not None:
        return kind
    from engine.languages import plugins

    for plugin in plugins():
        found = getattr(plugin, "rule_file_kind", lambda _name: None)(fname)
        if found is not None:
            return found
    return None


def discover_source_files(
    repo_root: Path,
    config_out: dict[str, list[Path]] | None = None,
) -> list[SourceFile]:
    """Deterministically walk repo_root and return filtered SourceFile objects.

    Pass `config_out` to collect rule, lint, dependency and build files by kind (`config_kind`) in the
    same single directory walk (#30).
    """
    from engine.languages import language_for, marker_matches, plugins

    repo_root = repo_root.resolve()
    discovered: list[SourceFile] = []
    build_roots: dict[str, set[str]] = {}
    marked = [(p.name, m) for p in plugins() for m in p.build_markers]

    for dirpath, dirnames, filenames in os.walk(repo_root):
        relative = Path(dirpath).relative_to(repo_root)
        # Java resource roots are excluded without pruning Java packages called resources.
        java_source_set = relative.parts[-2:] in (("src", "main"), ("src", "test"))
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in EXCLUDED_DIRS and not d.startswith(".") and not (java_source_set and d == "resources")
        )
        rel_dir = relative.as_posix() if relative.parts else ""
        for plugin_name, marker in marked:
            if any(marker_matches(marker, f) for f in filenames):
                build_roots.setdefault(plugin_name, set()).add(rel_dir)
        for fname in sorted(filenames):
            if config_out is not None and (kind := config_kind(fname)) is not None:
                config_out.setdefault(kind, []).append(Path(dirpath) / fname)
            found = language_for(fname)
            if found is None:
                continue
            plugin, language = found

            abs_path = Path(dirpath) / fname
            rel_path = abs_path.relative_to(repo_root).as_posix()

            if is_excluded_path(rel_path, fname) or plugin.is_excluded(rel_path, fname):
                continue

            try:
                if abs_path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue

            discovered.append(
                SourceFile(
                    rel_path=rel_path,
                    abs_path=abs_path,
                    language=language,
                    module=plugin.module_of(rel_path, language),
                    layer=plugin.layer_of(rel_path, language),
                )
            )

    discovered.sort(key=lambda sf: sf.rel_path)
    return apply_build_modules(discovered, build_roots)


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
