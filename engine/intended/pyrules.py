"""Declared boundaries of Python repositories, from the files teams already keep.

- `PythonArchTestsSource`: architecture tests written with PyTestArch (`Rule()`, `LayerRule()` with a
  `LayeredArchitecture()`) and pytest-archon (`archrule()`), read from the test code with `ast`. Names
  are the dotted module names of the tests; a module includes its submodules. Positive requirements
  ("should import") are documented edges, the negative and "only" forms are enforced.
- `PythonBannedImportsSource`: internal modules that ruff (`flake8-tidy-imports.banned-api`),
  flake8-tidy-imports (`banned-modules`) and pylint (`deprecated-modules`) ban; the per-file ignores of
  the ban's code are the exceptions. A ruff ban that `select` does not switch on (TID251) is documented only. Banned external libraries and members are not edges and are skipped.
- `PythonWorkspaceSource`: the members of a uv workspace and poetry path dependencies. A member's code may
  import only the members it declares as dependencies (`[project] dependencies`, poetry dependencies).

Dotted names resolve through the Python plugin's index (`ecosystems._PythonModules`), also with the
repository's folder name or a leading `src.` in front, the way PyTestArch counts from the repository root.
"""

from __future__ import annotations

import ast
import configparser
import re
from fnmatch import fnmatchcase
from pathlib import Path

from engine.core.code import ParsedFile
from engine.intended.ecosystems import _lines, _PythonModules, _read, _rule, _toml
from engine.intended.model import FileFacts, IntendedContext, IntendedRule, Selector
from engine.intended.workspace import expand_braces, rel_dir, rel_file

# --- dotted names -> selectors -------------------------------------------------------------------


class _Names:
    def __init__(self, repo_root: Path, parsed_files: list[ParsedFile]) -> None:
        self.modules = _PythonModules(parsed_files)
        self.keys = sorted(self.modules.index)
        self.root = repo_root.name

    def resolve(self, name: str) -> str | None:
        parts = name.strip().split(".")
        for start in range(min(3, len(parts))):
            key = ".".join(parts[start:])
            if key and key in self.modules.index:
                return key
        return None

    def named(self, name: str) -> Selector | None:
        key = self.resolve(name)
        return self.modules.selector(key) if key else None

    def below(self, name: str) -> Selector | None:
        key = self.resolve(name)
        sel = self.modules.selector(key) if key else None
        if sel is None or sel.path_glob is None or not sel.path_glob.endswith("/*"):
            return None
        return Selector(path_glob=sel.path_glob, not_any=(Selector(path_glob=sel.path_glob[:-1] + "__init__.py"),))

    def _union(self, keys: list[str]) -> Selector | None:
        top = [k for k in keys if not any(k.startswith(o + ".") for o in keys)]
        sels = list(dict.fromkeys(s for k in top if (s := self.modules.selector(k)) is not None))
        if not sels:
            return None
        return sels[0] if len(sels) == 1 else Selector(any_of=tuple(sels))

    def glob(self, pattern: str) -> Selector | None:
        """pytest-archon: `fnmatch` on the dotted name; an exact name is a module and its submodules."""
        if not any(ch in pattern for ch in "*?["):
            return self.named(pattern)
        return self._union([k for k in self.keys if fnmatchcase(k, pattern)])

    def regex(self, pattern: str) -> Selector | None:
        try:
            rx = re.compile(pattern)
        except re.error:
            return None
        return self._union([k for k in self.keys if rx.fullmatch(k)])


# --- reading the test code -----------------------------------------------------------------------

_ROOTS = {"Rule", "LayerRule", "LayeredArchitecture", "archrule"}
_VERBS = {"should": "should", "should_only": "only", "should_not": "not"}
# relationship -> (direction, except, anything)
_RELATIONS = {
    "import_modules_that": ("import", False, False), "be_imported_by_modules_that": ("imported", False, False),
    "import_modules_except_modules_that": ("import", True, False),
    "be_imported_by_modules_except_modules_that": ("imported", True, False),
    "import_anything": ("import", False, True), "be_imported_by_anything": ("imported", False, True),
    "access_layers_that": ("import", False, False), "be_accessed_by_layers_that": ("imported", False, False),
    "access_layers_except_layers_that": ("import", True, False),
    "be_accessed_by_layers_except_layers_that": ("imported", True, False),
    "access_any_layer": ("import", False, True), "be_accessed_by_any_layer": ("imported", False, True),
}
_Call = tuple[str, list[ast.expr], dict[str, ast.expr]]


def _unroll(node: ast.expr) -> tuple[str | None, list[_Call]]:
    """`Rule().modules_that().are_named("x")` -> ("Rule", [("modules_that", ...), ("are_named", ...)])."""
    calls: list[_Call] = []
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        calls.append((node.func.attr, list(node.args), {k.arg: k.value for k in node.keywords if k.arg}))
        node = node.func.value
    calls.reverse()
    base: str | None = None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        base = node.func.id
    elif isinstance(node, ast.Name) and calls and calls[0][0] in _ROOTS:  # `pytestarch.Rule()`
        base, calls = calls[0][0], calls[1:]
    return (base if base in _ROOTS else None), calls


class _Module:
    """One test file: its constants, layered architectures and fluent chains, each with its test function."""

    def __init__(self, text: str) -> None:
        self.tree = ast.parse(text)
        self.consts: dict[str, list[str]] = {}
        self.chains: list[tuple[str, str, list[_Call], int]] = []  # (function, base, calls, line)
        for node in self.tree.body:
            self._constant(node)
        self._visit(self.tree, "<module>", set())

    def _constant(self, node: ast.stmt) -> None:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            values = self.strings(node.value)
            if values is not None:
                self.consts[node.targets[0].id] = values

    def strings(self, node: ast.expr) -> list[str] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            out: list[str] = []
            for e in node.elts:
                part = self.strings(e)
                if part is None:
                    return None
                out += part
            return out
        if isinstance(node, ast.Name):
            return self.consts.get(node.id)
        if isinstance(node, ast.JoinedStr):
            return None
        return None

    def _visit(self, node: ast.AST, function: str, seen: set[int]) -> None:
        for child in ast.iter_child_nodes(node):
            fn = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else function
            if isinstance(child, ast.expr) and id(child) not in seen:
                base, calls = _unroll(child)
                if base is not None:
                    for inner in ast.walk(child):
                        seen.add(id(inner))
                    self.chains.append((function, base, calls, child.lineno))
                    continue
            self._visit(child, fn, seen)


def _arch_variables(tree: ast.AST) -> dict[str, ast.expr]:
    out: dict[str, ast.expr] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if _unroll(node.value)[0] == "LayeredArchitecture":
                out[node.targets[0].id] = node.value
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for ret in ast.walk(node):
                if isinstance(ret, ast.Return) and ret.value is not None and _unroll(ret.value)[0] == "LayeredArchitecture":
                    out[node.name] = ret.value
    return out


# --- rules ---------------------------------------------------------------------------------------


class PythonArchTestsSource:
    name = "python-arch-tests"
    languages = ("python",)
    MARKERS = ("pytestarch", "pytest_archon")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        rules: list[IntendedRule] = []
        names: _Names | None = None
        for path in sorted(context.config_files.get("pyarch", []), key=lambda p: rel_file(repo_root, p)):
            text = _read(path)
            if not any(marker in text for marker in self.MARKERS):
                continue
            try:
                module = _Module(text)
            except SyntaxError:
                continue
            names = names or _Names(repo_root, parsed_files)
            rel = rel_file(repo_root, path)
            variables = _arch_variables(module.tree)
            counter: dict[str, int] = {}
            for function, base, calls, _line in module.chains:
                if base == "archrule":
                    made = self._archon(module, names, rel, function, calls)
                elif base in ("Rule", "LayerRule"):
                    made = self._pytestarch(module, names, variables, base, calls)
                else:
                    continue
                for provider, kind, source, target, exceptions, message in made:
                    counter[function] = counter.get(function, 0) + 1
                    rules.append(_rule(provider, rel, f"{function}:{counter[function]}", kind, source, target, message,
                                       exceptions=exceptions))
        return rules

    # pytest-archon: archrule(name).match(...).exclude(...).may_import(...).should_not_import(...)

    @staticmethod
    def _archon(module: _Module, names: _Names, rel: str, function: str, calls: list[_Call]):
        def patterns(call: str) -> list[str]:
            out: list[str] = []
            for n, args, _ in calls:
                if n == call:
                    for a in args:
                        out += module.strings(a) or []
            return out

        def union(pats: list[str]) -> Selector | None:
            sels = list(dict.fromkeys(s for p in pats if (s := names.glob(p)) is not None))
            if not sels:
                return None
            return sels[0] if len(sels) == 1 else Selector(any_of=tuple(sels))

        matched, excluded = union(patterns("match")), union(patterns("exclude"))
        banned, allowed = union(patterns("should_not_import")), union(patterns("may_import"))
        required = union(patterns("should_import"))
        if matched is None:
            return []
        source = Selector(any_of=(matched,), not_any=(excluded,) if excluded else ())
        out = []
        if banned is not None:
            target = Selector(any_of=(banned,), not_any=(allowed,) if allowed else ())
            out.append(("pytest-archon", "forbidden", source, target, (), f"{function}: {matched.label()} must not import {banned.label()}"))
        if required is not None:
            out.append(("pytest-archon", "allowed", source, required, (), f"{function}: {matched.label()} should import {required.label()}"))
        return out

    # PyTestArch: Rule().modules_that().<subject>().should_not().import_modules_that().<object>()

    def _pytestarch(self, module: _Module, names: _Names, variables: dict[str, ast.expr], base: str, calls: list[_Call]):
        layers: dict[str, Selector] | None = None
        if base == "LayerRule":
            layers = self._layers(module, names, variables, calls)
            if not layers:
                return []
        verb = next((i for i, (n, _, _) in enumerate(calls) if n in _VERBS), None)
        relation = next((i for i, (n, _, _) in enumerate(calls) if n in _RELATIONS), None)
        if verb is None or relation is None or relation < verb:
            return []
        direction, except_, anything = _RELATIONS[calls[relation][0]]
        subjects = self._selected(module, names, layers, calls[:verb])
        objects = [] if anything else self._selected(module, names, layers, calls[relation + 1 :])
        if not subjects or (not anything and not objects):
            return []
        mode = _VERBS[calls[verb][0]]
        provider = "pytestarch"
        text = " ".join(f"{n}({', '.join(ast.unparse(a) for a in args)})" for n, args, _ in calls if n not in ("assert_applies", "based_on"))
        obj_union = None if anything else (objects[0] if len(objects) == 1 else Selector(any_of=tuple(objects)))
        out = []
        if mode == "not" and not except_ and not anything:
            for s in subjects:
                src, tgt = (s, obj_union) if direction == "import" else (obj_union, s)
                out.append((provider, "forbidden", src, tgt, (), text))
        elif mode == "not" and (except_ or anything):
            allowed = (obj_union,) if obj_union is not None else ()
            for s in subjects:
                kind = "only_depends_on" if direction == "import" else "only_accessed_by"
                out.append((provider, kind, s if direction == "import" else Selector(), Selector() if direction == "import" else s,
                            allowed, text))
        elif mode == "only" and not except_ and not anything:
            for s in subjects:
                kind = "only_depends_on" if direction == "import" else "only_accessed_by"
                out.append((provider, kind, s if direction == "import" else Selector(), Selector() if direction == "import" else s,
                            (obj_union,), text))
        elif mode == "should" and not except_ and not anything:
            for s in subjects:
                src, tgt = (s, obj_union) if direction == "import" else (obj_union, s)
                out.append((provider, "allowed", src, tgt, (), text))
        return out

    def _selected(self, module: _Module, names: _Names, layers: dict[str, Selector] | None, calls: list[_Call]) -> list[Selector]:
        for name, args, _ in calls:
            if name not in ("are_named", "are_sub_modules_of", "are_submodules_of", "have_name_matching", "have_name_containing") or not args:
                continue
            values = module.strings(args[0])
            if not values:
                return []
            if layers is not None:
                return [layers[v] for v in values if v in layers]
            if name == "are_named":
                sels = [names.named(v) for v in values]
            elif name in ("are_sub_modules_of", "are_submodules_of"):
                sels = [names.below(v) for v in values]
            elif name == "have_name_matching":
                sels = [names.regex(v) for v in values]
            else:
                sels = [names.regex(f".*{re.escape(v)}.*") for v in values]
            return [s for s in sels if s is not None]
        return []

    def _layers(self, module: _Module, names: _Names, variables: dict[str, ast.expr], calls: list[_Call]) -> dict[str, Selector]:
        arch = next((args[0] for n, args, _ in calls if n == "based_on" and args), None)
        if isinstance(arch, ast.Name):
            arch = variables.get(arch.id)
        if arch is None or _unroll(arch)[0] != "LayeredArchitecture":
            return {}
        out: dict[str, Selector] = {}
        current = None
        for name, args, _ in _unroll(arch)[1]:
            if name == "layer" and args:
                layer = module.strings(args[0])
                current = layer[0] if layer else None
            elif current and args and name in ("containing_modules", "have_modules_with_names_matching"):
                values = module.strings(args[0]) or []
                sels = [names.named(v) if name == "containing_modules" else names.regex(v) for v in values]
                sels = [s for s in sels if s is not None]
                if sels:
                    prior = [out[current]] if current in out else []
                    both = [*prior, *sels]
                    out[current] = both[0] if len(both) == 1 else Selector(any_of=tuple(both))
        return out


# --- banned imports (ruff, flake8-tidy-imports, pylint) -----------------------------------------


def _glob(pattern: str, base: str) -> list[Selector]:
    out = []
    for p in expand_braces(pattern.removeprefix("./")):
        g = f"{base}/{p}" if base and not p.startswith("*") else p
        g = g.replace("/**/", "/*").replace("**", "*")
        out += [Selector(path_glob=g)] + ([] if any(ch in g for ch in "*?[") else [Selector(path_glob=g.rstrip("/") + "/*")])
    return out


class PythonBannedImportsSource:
    name = "python-banned-imports"
    languages = ("python",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    @staticmethod
    def _ruff(path: Path) -> tuple[dict[str, str], dict[str, list[str]], bool]:
        """Banned modules, per-file ignores and whether ruff selects the ban (TID251) at all."""
        data = _toml(path)
        scopes = [data.get("tool", {}).get("ruff", {})] if path.name == "pyproject.toml" else [data]
        banned: dict[str, str] = {}
        ignores: dict[str, list[str]] = {}
        selected: list[str] = []
        ignored: list[str] = []
        for ruff in scopes:
            for lint in (ruff.get("lint", {}), ruff):
                selected += [str(c) for key in ("select", "extend-select") for c in (lint.get(key, []) or [])]
                ignored += [str(c) for key in ("ignore", "extend-ignore") for c in (lint.get(key, []) or [])]
                for key, value in (lint.get("flake8-tidy-imports", {}).get("banned-api", {}) or {}).items():
                    banned[str(key)] = str(value.get("msg", "")) if isinstance(value, dict) else str(value)
                for table in ("per-file-ignores", "extend-per-file-ignores"):
                    for glob, codes in (lint.get(table, {}) or {}).items():
                        ignores.setdefault(str(glob), []).extend(str(c) for c in (codes if isinstance(codes, list) else [codes]))
        on = any(c in ("TID251", "TID25", "TID", "ALL") for c in selected) and not any(c in ("TID251", "TID25", "TID") for c in ignored)
        return banned, ignores, on

    @staticmethod
    def _flake8(path: Path) -> tuple[dict[str, str], dict[str, list[str]]]:
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(_read(path))
        except configparser.Error:
            return {}, {}
        if not parser.has_section("flake8"):
            return {}, {}
        banned = {}
        for line in _lines(parser["flake8"].get("banned-modules", "")):
            name, _, msg = line.partition("=")
            banned[name.strip()] = msg.strip()
        ignores: dict[str, list[str]] = {}
        for line in _lines(parser["flake8"].get("per-file-ignores", "")):
            glob, _, codes = line.rpartition(":")
            ignores.setdefault(glob.strip(), []).extend(c for c in re.split(r"[\s,]+", codes.strip()) if c)
        return banned, ignores

    @staticmethod
    def _pylint(path: Path) -> list[str]:
        if path.suffix == ".toml":
            tool = _toml(path).get("tool", {}).get("pylint", {})
            values = {k.lower(): v for section in (tool.get("imports", {}), tool.get("IMPORTS", {})) for k, v in section.items()}
            raw = values.get("deprecated-modules", [])
            return _lines(raw)
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(_read(path))
        except configparser.Error:
            return []
        for section in ("IMPORTS", "pylint.imports", "pylint.IMPORTS", "MASTER"):
            if parser.has_section(section) and parser.has_option(section, "deprecated-modules"):
                return _lines(parser.get(section, "deprecated-modules"))
        return []

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        cfg = context.config_files
        # (file, provider, banned modules, per-file ignores, the codes that exempt a file, whether the ban is switched on)
        sources: list[tuple[Path, str, dict[str, str], dict[str, list[str]], tuple[str, ...], bool]] = []
        for path in cfg.get("ruff", []) + [p for p in cfg.get("pyproject", []) if "banned-api" in _read(p)]:
            banned, ignores, on = self._ruff(path)
            sources.append((path, "ruff", banned, ignores, ("TID251", "TID25", "TID", "ALL"), on))
        for path in cfg.get("flake8", []) + cfg.get("setup_cfg", []):
            banned, ignores = self._flake8(path)
            sources.append((path, "flake8-tidy-imports", banned, ignores, ("I251", "I25", "I", "ALL"), True))
        for path in cfg.get("pylintrc", []) + [p for p in cfg.get("pyproject", []) if "deprecated-modules" in _read(p)]:
            sources.append((path, "pylint", {m: "deprecated module" for m in self._pylint(path)}, {}, (), True))
        sources = [s for s in sources if s[2]]
        if not sources:
            return []
        names = _Names(repo_root, parsed_files)
        rules: list[IntendedRule] = []
        for path, provider, banned, ignores, codes, on in sorted(sources, key=lambda s: (rel_file(repo_root, s[0]), s[1])):
            rel, base = rel_file(repo_root, path), rel_dir(repo_root, path)
            exempt = tuple(dict.fromkeys(
                sel for glob, c in sorted(ignores.items()) if any(code in codes for code in c) for sel in _glob(glob, base)
            ))
            for module, msg in sorted(banned.items()):
                target = names.named(module)
                if target is None:
                    continue  # an external library or a member: no edge to flag
                source = Selector(not_any=(target, *exempt))
                rules.append(_rule(provider, rel, module, "forbidden", source, target,
                                   f"{module} is banned{': ' + msg if msg else ''}", enforced=on))
        return rules


# --- uv workspaces and poetry path dependencies --------------------------------------------------


def _pep503(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirement_name(spec: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return _pep503(match.group(1)) if match else ""


class PythonWorkspaceSource:
    name = "python-workspace"
    languages = ("python",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    @staticmethod
    def _declared(data: dict) -> tuple[set[str], list[str]]:
        """Dependency names and path dependencies of one pyproject."""
        names: set[str] = set()
        paths: list[str] = []
        project = data.get("project", {}) or {}
        specs = list(project.get("dependencies", []) or [])
        for group in (project.get("optional-dependencies", {}) or {}).values():
            specs += list(group or [])
        for group in (data.get("dependency-groups", {}) or {}).values():
            specs += [s for s in (group or []) if isinstance(s, str)]
        names |= {n for s in specs if (n := _requirement_name(str(s)))}
        poetry = (data.get("tool", {}) or {}).get("poetry", {}) or {}
        tables = [poetry.get("dependencies", {}) or {}, poetry.get("dev-dependencies", {}) or {}]
        tables += [(g or {}).get("dependencies", {}) or {} for g in (poetry.get("group", {}) or {}).values()]
        for table in tables:
            for dep, value in table.items():
                names.add(_pep503(str(dep)))
                if isinstance(value, dict) and value.get("path"):
                    paths.append(str(value["path"]))
        uv_sources = ((data.get("tool", {}) or {}).get("uv", {}) or {}).get("sources", {}) or {}
        for dep, value in uv_sources.items():
            if isinstance(value, dict):
                if value.get("workspace"):
                    names.add(_pep503(str(dep)))
                if value.get("path"):
                    paths.append(str(value["path"]))
        return names, paths

    @staticmethod
    def _normal(path: str) -> str:
        parts: list[str] = []
        for part in path.split("/"):
            if part == "..":
                if parts:
                    parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        return "/".join(parts)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        facts = [FileFacts.of(pf) for pf in parsed_files if pf.source.language == "python"]
        projects: dict[str, tuple[str, Path, dict]] = {}  # folder -> (normalised name, pyproject, data)
        for path in sorted(context.config_files.get("pyproject", []), key=lambda p: rel_file(repo_root, p)):
            data = _toml(path)
            name = (data.get("project", {}) or {}).get("name") or ((data.get("tool", {}) or {}).get("poetry", {}) or {}).get("name")
            if isinstance(name, str) and name:
                projects.setdefault(rel_dir(repo_root, path), (_pep503(name), path, data))
        # a member is declared by a uv workspace (`members` / `exclude` globs) or linked by a path dependency;
        # a pyproject next to the code (packaging metadata, fixtures) does not make a workspace
        members: set[str] = set()
        for folder, (_, _, data) in projects.items():
            workspace = ((data.get("tool", {}) or {}).get("uv", {}) or {}).get("workspace", {}) or {}
            if not workspace:
                continue
            members.add(folder)
            included = [self._normal(f"{folder}/{g}") for g in workspace.get("members", []) or []]
            excluded = [self._normal(f"{folder}/{g}") for g in workspace.get("exclude", []) or []]
            members |= {f for f in projects if any(fnmatchcase(f, g) for g in included) and not any(fnmatchcase(f, g) for g in excluded)}
        links: dict[str, list[str]] = {}
        for folder, (_, _, data) in projects.items():
            for relative in self._declared(data)[1]:
                target = self._normal(f"{folder}/{relative}")
                if target in projects:
                    members |= {folder, target}
                    links.setdefault(folder, []).append(target)
        if len(members) < 2:
            return []
        names = {folder: projects[folder][0] for folder in members}

        def scope(folder: str) -> Selector:
            inner = tuple(Selector(path_glob=f"{f}/*") for f in sorted(members) if f and f != folder and (not folder or f.startswith(folder + "/")))
            return Selector(path_glob=f"{folder}/*" if folder else None, not_any=inner)

        rules: list[IntendedRule] = []
        for folder in sorted(members):
            own = scope(folder)
            if not any(own.matches(f) for f in facts):
                continue
            _, path, data = projects[folder]
            declared = self._declared(data)[0] | {names[t] for t in links.get(folder, [])}
            deps = sorted(d for d in declared if d in names.values() and d != names[folder])
            by_name = {n: f for f, n in names.items()}
            rules.append(_rule(self.name, rel_file(repo_root, path), names[folder], "only_depends_on", own, Selector(),
                               f"{names[folder]} declares {', '.join(deps) or 'no workspace package'} as dependencies",
                               exceptions=tuple(scope(by_name[d]) for d in deps)))
        return rules
