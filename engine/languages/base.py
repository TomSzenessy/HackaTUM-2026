"""The contract every language plugin fulfils (engine/languages).

A plugin knows, for the languages it covers: which files are its sources, how a file maps to a
module and a layer, how to parse a file into a `ParsedFile`, and how to resolve the imports of a
parsed file to repository files. The pipeline itself (filters, parser, graph) stays language-neutral
and asks the plugin of a file's language.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from engine.core.code import SourceFile
    from engine.core.code import ParsedFile


@dataclass(frozen=True)
class ResolvedImport:
    """One import of a file: the repository files it reaches, and whether it points into the repo."""

    targets: list[str]
    line: int
    internal: bool  # counts toward `GraphAnalysis.import_resolution` (resolved when `targets`)


class Resolver(Protocol):
    def resolve(self, pf: ParsedFile) -> list[ResolvedImport]: ...


class LanguageSupport(Protocol):
    name: str  # plugin name, e.g. "java"
    languages: tuple[str, ...]  # language ids it parses, e.g. ("typescript", "tsx", "javascript")
    extensions: dict[str, str]  # ".ts" -> "typescript"
    coverage_key: str  # key in `import_resolution`
    build_markers: tuple[str, ...]  # file names that mark a build unit (package.json, go.mod, *.csproj)

    def is_excluded(self, rel_path: str, filename: str) -> bool: ...

    # optional: `rule_file_kind(filename) -> str | None` names files holding declared rules (see filters.config_kind)

    def module_of(self, rel_path: str, language: str) -> str: ...

    def layer_of(self, rel_path: str, language: str) -> str: ...

    def assign_modules(self, files: list[SourceFile], roots: set[str]) -> list[SourceFile]: ...

    def parse(self, sf: SourceFile, raw: bytes, text: str) -> ParsedFile: ...

    def resolver(self, parsed_files: list[ParsedFile]) -> Resolver: ...


MIN_BUILD_ROOTS = 3  # build units needed before they, not the folders, name the modules


def nearest_root(rel_path: str, roots: set[str]) -> str | None:
    """The deepest build-unit folder in `roots` that holds the file (or the repo root, if it is one)."""
    parts = rel_path.split("/")[:-1]
    for i in range(len(parts), -1, -1):
        candidate = "/".join(parts[:i])
        if candidate in roots:
            return candidate
    return None


def marker_matches(marker: str, filename: str) -> bool:
    """`*.csproj` style suffix markers, or exact file names."""
    return filename.endswith(marker[1:]) if marker.startswith("*") else filename == marker
