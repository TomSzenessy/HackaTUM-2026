"""Providers that read the intended architecture from language-specific sources (#39).

A provider is any object with `name`, `languages`, `applies()` and `extract()`; add one by
passing it in `sources=` or appending it to `DEFAULT_SOURCES`. Neither `analysis/graph.py` nor the
comparison needs to change. Java: ArchUnit (`archunit.py`) and the layer convention. TypeScript:
Biome, ESLint, dependency-cruiser and Nx boundaries (`lint.py`), workspace dependencies
(`workspace.py`). Python: import-linter and Tach, architecture tests (PyTestArch, pytest-archon), banned imports
(ruff, flake8, pylint) and uv/poetry workspaces (`pyrules.py`); Go: `internal/` (`ecosystems.py`). C/C++: CMake targets,
Bazel visibility and deps, `internal/` folders (`cfamily.py`). All languages:
Markdown docs (`docs.py`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from engine.core.config import LAYER_RULES
from engine.analysis.graph import has_layered_convention
from engine.intended.adapters import from_archunit_rule, from_layer_rule, from_module_api_rule
from engine.intended.archunit import extract_generic_archunit_rules
from engine.intended.cfamily import BazelSource, CMakeSource, CppInternalConvention
from engine.intended.docs import read_documents, rules_from_docs
from engine.intended.ecosystems import GoInternalSource, ImportLinterSource, TachSource
from engine.intended.pyrules import PythonArchTestsSource, PythonBannedImportsSource, PythonWorkspaceSource
from engine.intended.lint import BiomeSource, DependencyCruiserSource, EslintSource, NxSource
from engine.intended.workspace import Workspace, WorkspaceDependencySource
from engine.intended.model import FileFacts, IntendedContext, IntendedRule
from engine.core.code import ParsedFile
from engine.intended.archunit_rules import extract_archunit_rules, extract_module_api_rules


@runtime_checkable
class IntendedSource(Protocol):
    name: str
    languages: tuple[str, ...]

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool: ...

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]: ...


class JavaArchUnitSource:
    """ArchUnit rules from the collected ArchUnit test files.

    The original `noClasses()` package pair and module-API test hierarchies (`engine.analysis.parser`), plus
    the other common forms (`engine.intended.archunit`): package lists, `classes().should().only...`
    and `layeredArchitecture()`.
    """

    name = "java-archunit"
    languages = ("java",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True  # it reads the context's ArchUnit files; none found means no rules

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        files = context.config_files.get("archunit", [])
        return (
            [from_archunit_rule(r, self.name) for r in extract_archunit_rules(files, repo_root)]
            + [from_module_api_rule(r, self.name) for r in extract_module_api_rules(files, repo_root)]
            + extract_generic_archunit_rules(files, repo_root, self.name)
        )


class LayerConventionSource:
    """The generic layer rules (`LAYER_RULES`), only for repositories with a layered layout (#36)."""

    name = "layer-convention"
    languages = ("java", "typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return has_layered_convention(parsed_files)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        return [from_layer_rule(r, self.name) for r in LAYER_RULES]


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
        packages = Workspace.of(repo_root, parsed_files, context).packages if context.config_files else {}
        return rules_from_docs(read_documents(repo_root, context.doc_files), files, self.name, packages=packages)


DEFAULT_SOURCES: tuple[IntendedSource, ...] = (
    JavaArchUnitSource(),
    LayerConventionSource(),
    BiomeSource(),
    EslintSource(),
    DependencyCruiserSource(),
    NxSource(),
    ImportLinterSource(),
    TachSource(),
    PythonArchTestsSource(),
    PythonBannedImportsSource(),
    PythonWorkspaceSource(),
    WorkspaceDependencySource(),
    GoInternalSource(),
    CMakeSource(),
    BazelSource(),
    CppInternalConvention(),
    DocumentationSource(),
)
