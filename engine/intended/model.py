"""Data model of the intended architecture (#39): selectors, rules, context, and the intended graph."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Literal

import networkx as nx

from engine.core.code import ParsedFile

RuleKind = Literal["forbidden", "allowed_only", "allowed", "only_depends_on", "only_accessed_by"]
ANY_NODE = "*"  # intended-graph node for "any code outside the rule's target"


@dataclass(frozen=True)
class FileFacts:
    """What a selector can see of one file; built once per parsed file."""

    rel_path: str
    layer: str
    package: str | None
    class_name: str  # file stem, the public type of a Java file
    module: str = ""  # the actual module (`engine.languages.conventions.infer_module`), node id of the actual module graph

    @classmethod
    def of(cls, pf: ParsedFile) -> FileFacts:
        return cls(
            pf.source.rel_path,
            pf.source.layer,
            pf.package_name,
            PurePosixPath(pf.source.rel_path).stem,
            pf.source.module,
        )


@dataclass(frozen=True)
class Selector:
    """A set of files; every field that is set must match (logical AND), an empty selector matches all.

    - `layer`: the inferred layer (`engine.languages.conventions.infer_layer`) equals it
    - `package_contains`: the Java package contains it (ArchUnit `..repository..` patterns)
    - `package_prefix`: the Java package is it or one of its subpackages (module boundaries)
    - `package_regex`: the Java package matches it (`re.search`; ArchUnit `..a.b` and exact `a.b`)
    - `path_glob`: the repository-relative path matches it (`fnmatch`, for languages without packages)
    - `module`: the actual module (`engine.languages.conventions.infer_module`) equals it, e.g. `java:exam`
    - `path_regex`: the repository-relative path matches it (`re.search`, dependency-cruiser)
    - `any_of`: at least one of these selectors matches (a layer defined by several packages)
    - `not_any`: none of these selectors matches (exceptions: `!pattern`, `pathNot`)
    """

    layer: str | None = None
    package_contains: str | None = None
    package_prefix: str | None = None
    path_glob: str | None = None
    module: str | None = None
    path_regex: str | None = None
    any_of: tuple[Selector, ...] = ()
    not_any: tuple[Selector, ...] = ()
    package_regex: str | None = None

    @property
    def uses_package(self) -> bool:
        own = any(v is not None for v in (self.package_contains, self.package_prefix, self.package_regex))
        return own or (bool(self.any_of) and all(s.uses_package for s in self.any_of))

    def matches(self, f: FileFacts) -> bool:
        if self.layer is not None and f.layer != self.layer:
            return False
        if self.uses_package and not f.package:
            return False
        if self.package_contains is not None and self.package_contains not in (f.package or ""):
            return False
        if self.package_prefix is not None and not _in_package(f.package or "", self.package_prefix):
            return False
        if self.package_regex is not None and not _regex(self.package_regex).search(f.package or ""):
            return False
        if self.path_glob is not None and not fnmatchcase(f.rel_path, self.path_glob):
            return False
        if self.module is not None and f.module != self.module:
            return False
        if self.path_regex is not None and not _regex(self.path_regex).search(f.rel_path):
            return False
        if self.any_of and not any(s.matches(f) for s in self.any_of):
            return False
        if any(s.matches(f) for s in self.not_any):
            return False
        return True

    def label(self) -> str:
        """Stable intended-graph node name for this selector."""
        parts = [
            f"{key}:{value}"
            for key, value in (
                ("layer", self.layer),
                ("pkg~", self.package_contains),
                ("pkg", self.package_prefix),
                ("pkg=", self.package_regex),
                ("glob", self.path_glob),
                ("mod", self.module),
                ("re", self.path_regex),
            )
            if value is not None
        ]
        if self.any_of:
            parts.append("any(" + "|".join(s.label() for s in self.any_of) + ")")
        if self.not_any:
            parts.append("not(" + "|".join(s.label() for s in self.not_any) + ")")
        return "&".join(parts) or ANY_NODE


_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def _regex(pattern: str) -> re.Pattern[str]:
    if pattern not in _REGEX_CACHE:
        try:
            _REGEX_CACHE[pattern] = re.compile(pattern)
        except re.error:
            _REGEX_CACHE[pattern] = re.compile(r"(?!)")  # an unreadable pattern matches nothing
    return _REGEX_CACHE[pattern]


def _in_package(package: str, prefix: str) -> bool:
    return package == prefix or package.startswith(prefix + ".")


@dataclass(frozen=True)
class IntendedRule:
    """One intended dependency constraint, whatever language or file declared it.

    - `forbidden`: files matching `source` must not depend on files matching `target`.
    - `allowed_only`: code outside `target` that depends on `target` may only reach the
      `allowed_subpackages` of `target.package_prefix` or the `ignored_classes` (FQNs).

    - `allowed`: files matching `source` are documented to depend on files matching `target`
      (an arrow in an architecture diagram, "X may only use Y").
    - `only_depends_on`: files matching `source` may depend only on their own scope and on files
      matching one of `exceptions` (ArchUnit `onlyDependOnClassesThat`, dependency-cruiser `allowed`).
    - `only_accessed_by`: files matching `target` may be used only from their own scope and from
      files matching one of `exceptions` (ArchUnit `onlyBeAccessed().byAnyPackage`).

    `declared` rules come from the repository's own rules (ArchUnit, module API, later
    dependency-cruiser and the like) and outrank convention rules (generic layering) (#26).
    An `enforced` rule is checked against the actual edges; a rule that is not enforced
    (documentation) only shapes the intended graph and never flags an edge, so findings,
    scoring and the determinism hash ignore it.
    An inactive rule is kept for provenance and counting but matches nothing, e.g. an
    ArchUnit rule whose packages could not be read. `origin` is the provider's own rule
    object, so the determinism hash and `rule_rediscovery` see exactly what they saw before.
    """

    name: str
    kind: RuleKind
    source: Selector
    target: Selector
    message: str  # the text reported as `rule_violated`
    declared: bool
    provider: str
    file: str | None = None
    line: int | None = None
    allowed_subpackages: tuple[str, ...] = ()
    ignored_classes: frozenset[str] = frozenset()
    active: bool = True
    origin: object | None = field(default=None, compare=False, repr=False)
    enforced: bool = True
    exceptions: tuple[Selector, ...] = ()
    # the rule speaks about other packages only (`no-restricted-imports` by package name):
    # edges inside one module never break it, as such imports are written relative
    cross_module_only: bool = False

    @property
    def requires_package(self) -> bool:
        """Package-based rules apply only to file pairs with package information."""
        return any(s.uses_package for s in (self.source, self.target, *self.exceptions))

    def edges(self) -> list[tuple[str, str, str]]:
        """Intended-graph edges `(source, target, constraint)` this rule declares."""
        if self.kind == "forbidden":
            return [(self.source.label(), self.target.label(), "forbidden")]
        if self.kind == "allowed":
            return [(self.source.label(), self.target.label(), "allowed")]
        if self.kind == "only_depends_on":
            return [(self.source.label(), e.label(), "allowed") for e in self.exceptions] or [
                (self.source.label(), ANY_NODE, "forbidden")
            ]
        if self.kind == "only_accessed_by":
            return [(e.label(), self.target.label(), "allowed") for e in self.exceptions] or [
                (ANY_NODE, self.target.label(), "forbidden")
            ]
        base = self.target.package_prefix
        if base is None:
            return [(ANY_NODE, self.target.label(), "allowed")]
        return [(ANY_NODE, f"pkg:{base}.{sub}", "allowed") for sub in self.allowed_subpackages]


@dataclass
class IntendedContext:
    """Inputs the providers read besides the parsed sources.

    New kinds of rule files are new fields with a default (or entries in `extra`, keyed by
    the provider that reads them), so existing providers and callers keep working.
    """

    doc_files: list[Path] = field(default_factory=list)  # Markdown docs (engine.analysis.filters.discover_doc_files)
    # rule and build files by kind, from `engine.analysis.filters.discover_source_files(config_out=...)`:
    # "archunit" (Java), "package_json", "biome", "eslint", "dependency_cruiser", "nx_project", "importlinter",
    # "setup_cfg", "pyproject", "tach", "ruff", "flake8", "pylintrc", "pyarch" (test files that may hold architecture rules)
    config_files: dict[str, list[Path]] = field(default_factory=dict)
    extra: dict[str, list[Path]] = field(default_factory=dict)


@dataclass
class IntendedArchitecture:
    """The intended dependency graph, in the same shape as `GraphAnalysis`.

    `module_graph` nodes are selector labels (layers, packages, globs, `*`); edges carry
    `constraint` ("forbidden" | "allowed"), `rules` (rule names) and `metrics`. Nodes carry
    `metrics` too. File-level checks run through the rules' selectors during the
    comparison, so no file pairs are materialised; `file_graph` stays None for now.

    `resolved_module_graph` is the same intent mapped onto the actual modules
    (`engine.intended.mapping`): its nodes are exactly the nodes of `GraphAnalysis.module_graph`,
    so the two graphs can be laid over each other. `selector_modules` records which actual
    modules each selector label matched.
    """

    module_graph: nx.DiGraph
    rules: list[IntendedRule]
    providers_used: list[str]
    layered_convention: bool
    has_declared_rules: bool
    files: dict[str, FileFacts] = field(default_factory=dict)
    file_graph: nx.DiGraph | None = None
    resolved_module_graph: nx.DiGraph = field(default_factory=nx.DiGraph)
    selector_modules: dict[str, list[str]] = field(default_factory=dict)

    def declared_origins(self) -> list[object]:
        """The providers' own declared rule objects, in provider order (hash and rule count)."""
        return [r.origin for r in self.rules if r.declared and r.enforced and r.origin is not None]
