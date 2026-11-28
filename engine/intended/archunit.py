"""ArchUnit rules beyond the single `noClasses()` package pair (#39).

`engine.intended.archunit_rules.extract_archunit_rules` keeps reading the original form
`noClasses().that().resideInAPackage(A).should().dependOnClassesThat().resideInAPackage(B)`
(its `ArchUnitRule` objects stay the hash input). This module reads the other common forms from
the same ArchUnit test files, generic over projects:

- `noClasses()` with `resideInAnyPackage(...)`, `accessClassesThat()`, or no source condition
- `classes().that()...should().onlyDependOnClassesThat()/onlyAccessClassesThat().resideIn...`
  -> `only_depends_on`
- `classes().that()...should().onlyBeAccessed().byAnyPackage(...)` and
  `onlyHaveDependentClassesThat().resideIn...` -> `only_accessed_by`
- `layeredArchitecture()` with `layer/optionalLayer(...).definedBy(...)` and `whereLayer(...)`
  `mayNotBeAccessedByAnyLayer / mayOnlyBeAccessedByLayers / mayOnlyAccessLayers /
  mayNotAccessAnyLayer` -> `forbidden` rules between the layers

Package patterns follow ArchUnit: `..x..` (contains), `a.b..` (that package and below), `..x` (ends
with x, nothing below), `a.b` (exactly that package).
A statement with conditions this module does not understand is skipped, never approximated.
A `noClasses()` rule without a source condition covers only what it is checked against: when the same
file builds that class set with `importPackages(...)`, those packages are the source; when it builds it
any other way (single classes, filters), the rule is skipped.
String constants (`static final String X = "..."`) and `+` concatenation are resolved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from engine.intended.model import IntendedRule, Selector
from engine.intended.archunit_rules import _ARCHUNIT_RULE_RE

_START = re.compile(r"\b(noClasses|classes|layeredArchitecture)\s*\(\s*\)")
_STRING = re.compile(r'"((?:\\.|[^"\\])*)"')
_CONST = re.compile(r'static\s+final\s+String\s+([A-Z_][A-Z0-9_]*)\s*=\s*([^;]+);')
_RESIDE = re.compile(r"\.(resideInAPackage|resideInAnyPackage)\s*\(([^()]*)\)")
_LAYER = re.compile(r'\.(?:layer|optionalLayer)\s*\(\s*"([^"]+)"\s*\)\s*\.definedBy\s*\(([^()]*)\)')
_CHECK = re.compile(r"\.check\s*\(\s*([A-Za-z_]\w*)\s*\)")
_WHERE = re.compile(
    r'\.whereLayer\s*\(\s*"([^"]+)"\s*\)\s*\.'
    r"(mayNotBeAccessedByAnyLayer|mayOnlyBeAccessedByLayers|mayOnlyAccessLayers|mayNotAccessAnyLayer)\s*\(([^()]*)\)"
)


@dataclass(frozen=True)
class ArchUnitStatement:
    """The provenance of a rule read by this module (its declared origin)."""

    file: str
    line: int
    kind: str
    text: str


def _blank_comments(text: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


def _statements(text: str) -> list[tuple[int, str, str]]:
    """(offset, kind, statement text up to its `;`) for every ArchUnit statement start."""
    out = []
    for m in _START.finditer(text):
        depth, i, n = 0, m.end(), len(text)
        while i < n:
            c = text[i]
            if c == '"':
                i = _STRING.match(text, i).end() if _STRING.match(text, i) else i + 1
                continue
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif c == ";" and depth == 0:
                break
            i += 1
        out.append((m.start(), m.group(1), text[m.start() : i]))
    return out


def _strings(args: str, constants: dict[str, str]) -> list[str] | None:
    """The string arguments of a call, resolving constants and `+`; None when one is not static."""
    if not args.strip():
        return []
    out = []
    for arg in re.split(r",(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", args):
        parts = []
        for token in arg.split("+"):
            token = token.strip()
            literal = _STRING.fullmatch(token)
            if literal:
                parts.append(literal.group(1))
            elif token in constants:
                parts.append(constants[token])
            else:
                return None
        out.append("".join(parts))
    return out


def package_selector(pattern: str) -> Selector | None:
    """An ArchUnit package pattern as a selector; None for capture groups and alternatives."""
    p = pattern.strip()
    if not p or any(ch in p for ch in "()[]|*"):
        return None
    if p.startswith("..") and p.endswith("..") and len(p) > 4:
        return Selector(package_contains=p[2:-2])
    if p.endswith(".."):
        return Selector(package_prefix=p[:-2])
    if p.startswith(".."):
        return Selector(package_regex=rf"(^|\.){re.escape(p[2:])}$")  # a package ending in it, without subpackages
    return Selector(package_regex=rf"^{re.escape(p)}$")


def _selectors(patterns: list[str]) -> Selector | None:
    sels = [package_selector(p) for p in patterns]
    if not sels or any(s is None for s in sels):
        return None
    return sels[0] if len(sels) == 1 else Selector(any_of=tuple(sels))  # type: ignore[arg-type]


def _packages(segment: str, constants: dict[str, str]) -> tuple[Selector | None, bool]:
    """(selector of the `resideIn...` packages in a chain segment, whether the segment was fully understood)."""
    found: list[str] = []
    for _, args in _RESIDE.findall(segment):
        values = _strings(args, constants)
        if values is None:
            return None, False
        found += values
    if not found:
        return None, True
    sel = _selectors(found)
    return sel, sel is not None


def _checked_scope(text: str, statement: str, constants: dict[str, str]) -> Selector | None:
    """What a rule without a source condition covers. `Selector()` is everything; None is unknown."""
    checked = _CHECK.search(statement)
    if checked is None:
        return Selector()
    built = re.search(rf"\b{checked.group(1)}\s*=\s*([^;]+);", text)
    if built is None:
        return Selector()  # handed in from elsewhere, by convention the whole project
    packages = re.search(r"\.importPackages\s*\(([^()]*)\)", built.group(1))
    names = _strings(packages.group(1), constants) if packages else None
    return _selectors([f"{name}.." for name in names]) if names else None


def extract_generic_archunit_rules(files: list[Path], repo_root: Path, provider: str = "java-archunit") -> list[IntendedRule]:
    texts: dict[Path, str] = {}
    for path in sorted(files):
        try:
            texts[path] = _blank_comments(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    constants: dict[str, str] = {}
    for text in texts.values():
        for name, expr in _CONST.findall(text):
            values = _strings(expr, constants)
            if values and len(values) == 1:
                constants.setdefault(name, values[0])

    rules: list[IntendedRule] = []
    for path, text in texts.items():
        if "ArchRule" not in text and "@ArchTest" not in text and "layeredArchitecture" not in text:
            continue
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        stem = Path(rel).stem
        index = 0

        def add(kind: str, source: Selector, target: Selector, message: str, offset: int, stmt: str,
                exceptions: tuple[Selector, ...] = ()) -> None:
            nonlocal index
            index += 1
            line = text.count("\n", 0, offset) + 1
            rules.append(
                IntendedRule(
                    name=f"archunit:{stem}:{kind}#{index}",
                    kind=kind,  # type: ignore[arg-type]
                    source=source,
                    target=target,
                    message=f"archunit:{stem} {rel}:{line}: {message}",
                    declared=True,
                    provider=provider,
                    file=rel,
                    line=line,
                    exceptions=exceptions,
                    origin=ArchUnitStatement(rel, line, kind, " ".join(stmt.split())[:240]),
                )
            )

        for offset, kind, stmt in _statements(text):
            if kind == "layeredArchitecture":
                layers: dict[str, Selector] = {}
                for name, args in _LAYER.findall(stmt):
                    values = _strings(args, constants)
                    sel = _selectors(values) if values else None
                    if sel is not None:
                        layers[name] = sel
                for layer, constraint, args in _WHERE.findall(stmt):
                    named = _strings(args, constants) or []
                    if layer not in layers or any(n not in layers for n in named):
                        continue
                    others = [n for n in layers if n != layer and n not in named]
                    if not others:
                        continue
                    group = [layers[n] for n in others]
                    others_sel = group[0] if len(group) == 1 else Selector(any_of=tuple(group))
                    if constraint in ("mayNotBeAccessedByAnyLayer", "mayOnlyBeAccessedByLayers"):
                        add("forbidden", others_sel, layers[layer], f"layer {layer} {constraint}({', '.join(named)})", offset, stmt)
                    else:
                        add("forbidden", layers[layer], others_sel, f"layer {layer} {constraint}({', '.join(named)})", offset, stmt)
                continue

            head, sep, tail = stmt.partition(".should()")
            if not sep:
                continue
            source, source_ok = _packages(head, constants)
            if not source_ok or (source is None and ".that()" in head):
                continue  # a source condition other than packages
            source = source or Selector()
            if kind == "noClasses":
                if _ARCHUNIT_RULE_RE.search(stmt):
                    continue  # the original form, read by engine.intended.archunit_rules.extract_archunit_rules
                if not re.match(r"\s*\.(dependOnClassesThat|accessClassesThat)\s*\(\s*\)", tail):
                    continue
                target, ok = _packages(tail, constants)
                if source == Selector():
                    scope = _checked_scope(text, stmt, constants)
                    if scope is None:
                        continue
                    source = scope
                if ok and target is not None:
                    add("forbidden", source, target, "no classes in these packages may depend on the target packages", offset, stmt)
            elif kind == "classes" and source != Selector():
                if re.match(r"\s*\.(onlyDependOnClassesThat|onlyAccessClassesThat)\s*\(\s*\)", tail):
                    allowed, ok = _packages(tail, constants)
                    if ok and allowed is not None:
                        add("only_depends_on", source, Selector(), "may only depend on the listed packages", offset, stmt,
                            exceptions=(allowed,))
                elif re.match(r"\s*\.onlyHaveDependentClassesThat\s*\(\s*\)", tail):
                    allowed, ok = _packages(tail, constants)
                    if ok and allowed is not None:
                        add("only_accessed_by", Selector(), source, "may only be used from the listed packages", offset, stmt,
                            exceptions=(allowed,))
                else:
                    by = re.match(r"\s*\.onlyBeAccessed\s*\(\s*\)\s*\.byAnyPackage\s*\(([^()]*)\)", tail)
                    values = _strings(by.group(1), constants) if by else None
                    allowed = _selectors(values) if values else None
                    if allowed is not None:
                        add("only_accessed_by", Selector(), source, "may only be accessed from the listed packages", offset, stmt,
                            exceptions=(allowed,))
    return rules
