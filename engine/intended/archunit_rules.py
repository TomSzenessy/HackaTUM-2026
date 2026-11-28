"""The original ArchUnit forms read from Java test files (formerly in `engine.parser`).

`extract_archunit_rules` reads `noClasses().that().resideInAPackage(..).should().dependOnClassesThat()..`
statements into `ArchUnitRule`; `extract_module_api_rules` reads Artemis-style module API tests
(`getModulePackage()`, allowed subpackages, ignored classes) into `ModuleApiRule`. Both objects stay
the input of the determinism hash; `engine.intended.archunit` reads the other common forms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ModuleApiRule:
    """A declared module boundary (#5): code outside `module_package` may only use the module's
    `allowed_subpackages` (e.g. api, domain, dto) or explicitly ignored classes."""

    module_package: str
    allowed_subpackages: tuple[str, ...]
    ignored_classes: frozenset[str]
    file: str
    line: int

@dataclass(frozen=True)
class ArchUnitRule:
    file: str
    line: int
    rule_name: str
    forbidden_source_pkg: str | None
    forbidden_target_pkg: str | None
    raw_snippet: str

_ARCHUNIT_RULE_RE = re.compile(
    # [^;] keeps a match inside one statement; [\s\S] let it splice two rules into one
    r"noClasses\(\)[^;]{0,400}?resideInAPackage\(\"([^\"]+)\"\)[^;]{0,300}?dependOnClassesThat\(\)[^;]{0,200}?resideInAPackage\(\"([^\"]+)\"\)",
    re.MULTILINE,
)

def extract_archunit_rules(archunit_files: list[Path], repo_root: Path) -> list[ArchUnitRule]:
    """Detect existing ArchUnit rules in test files to compare intended vs. actual architecture."""
    rules: list[ArchUnitRule] = []
    for path in archunit_files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "@ArchTest" not in text and "ArchRule" not in text and "noClasses()" not in text:
            continue
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        for idx, match in enumerate(_ARCHUNIT_RULE_RE.finditer(text), start=1):
            line = text[: match.start()].count("\n") + 1
            src_pkg = match.group(1).replace("..", "").strip(".")
            tgt_pkg = match.group(2).replace("..", "").strip(".")
            rules.append(
                ArchUnitRule(
                    file=rel,
                    line=line,
                    rule_name=f"archunit:{Path(rel).stem}#{idx}",
                    forbidden_source_pkg=src_pkg or None,
                    forbidden_target_pkg=tgt_pkg or None,
                    raw_snippet=match.group(0)[:240].replace("\n", " "),
                )
            )
    return rules

_STRING_CONST = re.compile(r'static\s+final\s+String\s+([A-Z_][A-Z0-9_]*)\s*=\s*"([^"*]+)"\s*;')

_EXTENDS = re.compile(r"class\s+\w+\s+extends\s+(\w+)")

_MODULE_PACKAGE = re.compile(r"getModulePackage\s*\(\s*\)\s*\{\s*return\s+([^;]+);", re.S)

_IGNORED = re.compile(r"getIgnoredClasses\s*\(\s*\)\s*\{\s*return\s+Set\.of\(([^)]*)\)", re.S)

_SUBPACKAGE_GETTER = re.compile(r"getModule(Api|Domain|Dto|Web|Service|Repository)Subpackage\s*\(")

def extract_module_api_rules(archunit_files: list[Path], repo_root: Path) -> list[ModuleApiRule]:
    """Read module-access boundaries declared as ArchUnit test hierarchies (#5).

    Generic over the Artemis pattern: an abstract base test whose check uses
    `getModule<Api|Domain|Dto>Subpackage()` defines the allowed subpackages; each concrete
    subclass names its module via `getModulePackage()` (string constants are resolved) and may
    whitelist classes via `getIgnoredClasses()`.
    """
    texts: dict[Path, str] = {}
    for path in archunit_files:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
            # Comments may sit between `{` and `return` (Artemis explains ignore lists inline).
            texts[path] = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
        except OSError:
            continue
    constants: dict[str, str] = {}
    for text in texts.values():
        for name, value in _STRING_CONST.findall(text):
            constants.setdefault(name, value)
    bases: dict[str, tuple[str, ...]] = {}
    for path, text in texts.items():
        if "abstract class" not in text or "getModulePackage" not in text and "getModuleWithSubpackage" not in text:
            continue
        kinds = sorted({k.lower() for k in _SUBPACKAGE_GETTER.findall(text)})
        if {"api"} <= set(kinds) and "resideOutsideOfPackage" in text:
            bases[path.stem] = tuple(kinds)
    rules: list[ModuleApiRule] = []
    for path, text in sorted(texts.items()):
        ext = _EXTENDS.search(text)
        if not ext or ext.group(1) not in bases:
            continue
        expr = _MODULE_PACKAGE.search(text)
        if not expr:
            continue
        pieces = []
        for token in expr.group(1).split("+"):
            token = token.strip()
            if token.startswith('"') and token.endswith('"'):
                pieces.append(token[1:-1])
            elif token in constants:
                pieces.append(constants[token])
            else:
                pieces = []
                break
        module_package = "".join(pieces).strip(".")
        if not module_package:
            continue
        imports = dict(
            (fqn.rsplit(".", 1)[-1], fqn)
            for fqn in re.findall(r"^import\s+([\w.]+);", text, re.M)
        )
        ignored: set[str] = set()
        found = _IGNORED.search(text)
        if found:
            for name in re.findall(r"(\w+)\.class", found.group(1)):
                ignored.add(imports.get(name, name))
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        line = text[: expr.start()].count("\n") + 1
        rules.append(ModuleApiRule(module_package, bases[ext.group(1)], frozenset(ignored), rel, line))
    return rules
