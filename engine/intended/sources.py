"""Providers that read the intended architecture from language-specific sources (#39).

A provider is any object with `name`, `languages`, `applies()` and `extract()`; add one by
passing it in `sources=` or appending it to `DEFAULT_SOURCES`. Neither `graph.py` nor the
comparison needs to change.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from engine.config import LAYER_RULES
from engine.graph import has_layered_convention
from engine.intended.adapters import from_archunit_rule, from_layer_rule, from_module_api_rule
from engine.intended.docs import read_documents, rules_from_docs
from engine.intended.model import FileFacts, IntendedContext, IntendedRule
from engine.parser import ParsedFile, extract_archunit_rules, extract_module_api_rules


@runtime_checkable
class IntendedSource(Protocol):
    name: str
    languages: tuple[str, ...]

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool: ...

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]: ...


class JavaArchUnitSource:
    """ArchUnit `noClasses()` rules and module-API test hierarchies from the collected ArchUnit files."""

    name = "java-archunit"
    languages = ("java",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True  # it reads the context's ArchUnit files; none found means no rules

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        files = context.archunit_files
        return [from_archunit_rule(r, self.name) for r in extract_archunit_rules(files, repo_root)] + [
            from_module_api_rule(r, self.name) for r in extract_module_api_rules(files, repo_root)
        ]


class LayerConventionSource:
    """The generic layer rules (`LAYER_RULES`), only for repositories with a layered layout (#36)."""

    name = "layer-convention"
    languages = ("java", "typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return has_layered_convention(parsed_files)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        return [from_layer_rule(r, self.name) for r in LAYER_RULES]


class TypeScriptSource:
    """Declared TypeScript boundaries; yields no rules yet.

    Planned sources: dependency-cruiser `forbidden` rules (`.dependency-cruiser.js`), ESLint
    `boundaries/element-types` and `import/no-restricted-paths`, Nx `enforce-module-boundaries`
    tags, and workspace package `exports`. Each becomes `IntendedRule`s with `path_glob` selectors.
    """

    name = "typescript"
    languages = ("typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return any(pf.source.language in self.languages for pf in parsed_files)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        # TODO(#40): read dependency-cruiser and ESLint boundary configs into path_glob rules.
        return []


class DocumentationSource:
    """Diagram arrows and dependency sentences from the repository's Markdown docs (`engine.intended.docs`).

    Its rules are declared but not enforced: they shape the intended graph only.
    """

    name = "documentation"
    languages = ("java", "typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True  # reads the context's doc files; none found means no rules

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        if not context.doc_files:
            return []
        files = {pf.source.rel_path: FileFacts.of(pf) for pf in parsed_files}
        return rules_from_docs(read_documents(repo_root, context.doc_files), files, self.name)


DEFAULT_SOURCES: tuple[IntendedSource, ...] = (
    JavaArchUnitSource(),
    LayerConventionSource(),
    TypeScriptSource(),
    DocumentationSource(),
)
