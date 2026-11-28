"""What the build files of a C/C++ repository declare: CMake targets, Bazel targets, include paths.

One scan per repository (cached), shared by two readers:

- the C/C++ include resolver (`languages/cfamily.py`) takes the include directories from here
  (`compile_commands.json`, `include_directories`, `target_include_directories`, Bazel `includes`),
- the intended-architecture sources (`intended/cfamily.py`) take the declared targets, their link
  dependencies, their public and private include directories and Bazel's `deps` and `visibility`.

CMake is read with a small command parser (comments, quoting, `set` / `list(APPEND)` variables, `file(GLOB)`),
Bazel BUILD files with Python's `ast` (they are Python syntax). Whatever cannot be resolved literally,
for example a generated source list or a conditional on a cache variable, is skipped, never guessed.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shlex
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

from engine.core.config import EXCLUDED_DIRS

ROOT = "<ROOT>"  # value of the repository root in CMake path variables
_VISIBILITY = frozenset({"PUBLIC", "PRIVATE", "INTERFACE"})
_LIB_KINDS = {"STATIC", "SHARED", "MODULE", "OBJECT", "INTERFACE", "UNKNOWN", "EXCLUDE_FROM_ALL", "IMPORTED", "GLOBAL"}


def _norm(path: str) -> str:
    out: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out:
                out.pop()
        else:
            out.append(part)
    return "/".join(out)


def _join(base: str, path: str) -> str:
    return _norm(f"{base}/{path}") if base else _norm(path)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# --- CMake ------------------------------------------------------------------------------------


def cmake_commands(text: str) -> list[tuple[str, list[str], int]]:
    """(lower-case command, arguments, line) for every command; comments and quotes are handled."""
    out: list[tuple[str, list[str], int]] = []
    i, n, line = 0, len(text), 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
            i += 1
        elif c in " \t\r":
            i += 1
        elif c == "#":
            m = re.match(r"#\[(=*)\[", text[i:])
            if m:
                end = text.find("]" + m.group(1) + "]", i)
                end = n if end < 0 else end + len(m.group(1)) + 2
                line += text.count("\n", i, end)
                i = end
            else:
                while i < n and text[i] != "\n":
                    i += 1
        else:
            m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)[ \t]*\(", text[i:])
            if not m:
                i += 1
                continue
            name, start_line = m.group(1).lower(), line
            i += m.end()
            args: list[str] = []
            depth, buf = 1, ""
            quoted = False
            while i < n and depth > 0:
                c = text[i]
                if quoted:
                    if c == "\\" and i + 1 < n:
                        buf += text[i + 1]
                        i += 1
                    elif c == '"':
                        quoted = False
                    else:
                        buf += c
                        line += c == "\n"
                elif c == '"':
                    quoted = True
                elif c == "#":
                    while i < n and text[i] != "\n":
                        i += 1
                    continue
                elif c == "(":
                    depth += 1
                    buf += c
                elif c == ")":
                    depth -= 1
                    if depth > 0:
                        buf += c
                elif c in " \t\r\n":
                    if buf:
                        args.append(buf)
                        buf = ""
                    line += c == "\n"
                else:
                    buf += c
                i += 1
            if buf:
                args.append(buf)
            out.append((name, args, start_line))
    return out


@dataclass
class CMakeTarget:
    name: str
    dir: str  # repo-relative folder of the CMakeLists.txt that declares it
    file: str  # repo-relative path of that CMakeLists.txt
    kind: str  # "library" | "executable" | "interface"
    line: int
    sources: list[str] = field(default_factory=list)  # repo-relative files
    links: list[tuple[str, str]] = field(default_factory=list)  # (target or alias, PUBLIC|PRIVATE|INTERFACE)
    includes: list[tuple[str, str]] = field(default_factory=list)  # (repo-relative dir, visibility)
    partial: bool = False  # a link or include argument could not be resolved, so `links` may be incomplete


@dataclass
class CMakeProject:
    targets: dict[str, CMakeTarget] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)  # alias name -> target name
    dir_includes: dict[str, list[str]] = field(default_factory=dict)  # folder -> include_directories()

    def target(self, name: str) -> CMakeTarget | None:
        return self.targets.get(self.aliases.get(name, name))

    def owner_of(self, rel_path: str) -> CMakeTarget | None:
        for t in self.targets.values():
            if rel_path in t.sources:
                return t
        return None


class _Scope:
    def __init__(self, repo_root: Path, rel_dir: str, parent: dict[str, str] | None) -> None:
        self.repo_root, self.dir = repo_root, rel_dir
        self.vars: dict[str, str] = dict(parent or {})
        here = f"{ROOT}/{rel_dir}" if rel_dir else ROOT
        self.vars["CMAKE_CURRENT_SOURCE_DIR"] = here
        self.vars["CMAKE_CURRENT_LIST_DIR"] = here
        self.vars.setdefault("CMAKE_SOURCE_DIR", ROOT)
        self.vars.setdefault("PROJECT_SOURCE_DIR", here)

    def expand(self, arg: str) -> list[str] | None:
        """The values of an argument; None when it names something unknown."""
        arg = re.sub(r"\$<BUILD_INTERFACE:([^<>]*)>", r"\1", arg)
        arg = re.sub(r"\$<INSTALL_INTERFACE:[^<>]*>", "", arg)
        if "$<" in arg:
            return None
        for _ in range(4):
            m = re.search(r"\$\{([A-Za-z0-9_.+-]+)\}", arg)
            if not m:
                break
            value = self.vars.get(m.group(1))
            if value is None:
                return None
            if arg == m.group(0):  # the whole argument is a list variable
                return [v for v in value.split(";") if v]
            arg = arg.replace(m.group(0), value.replace(";", " "), 1)
        if "${" in arg or arg.startswith("@"):
            return None
        return [arg] if arg else []

    def path(self, value: str) -> str | None:
        if value.startswith(ROOT):
            return _norm(value[len(ROOT):])
        if value.startswith("/"):
            return None
        return _join(self.dir, value)


def _glob(repo_root: Path, base: str, pattern: str, recursive: bool) -> list[str]:
    folder, _, name = pattern.rpartition("/")
    root = repo_root / base / folder if folder else repo_root / base
    if not root.is_dir():
        return []
    hits: list[str] = []
    iterator = os.walk(root) if recursive else [(str(root), [], [f.name for f in root.iterdir() if f.is_file()])]
    for dirpath, dirnames, filenames in iterator:
        if isinstance(dirnames, list):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith("."))
        for f in sorted(filenames):
            if fnmatchcase(f, name):
                hits.append(_norm(Path(dirpath).joinpath(f).relative_to(repo_root).as_posix()))
    return hits


def _scan_cmake_file(repo_root: Path, rel_file: str, scope: _Scope, project: CMakeProject) -> None:
    folder = scope.dir
    for name, raw, line in cmake_commands(_read(repo_root / rel_file)):
        if name == "project" and raw:
            scope.vars["PROJECT_NAME"] = raw[0]
            scope.vars["PROJECT_SOURCE_DIR"] = scope.vars["CMAKE_CURRENT_SOURCE_DIR"]
        elif name == "set" and len(raw) >= 1:
            values: list[str] = []
            for a in raw[1:]:
                if a in ("CACHE", "PARENT_SCOPE", "FORCE"):
                    break
                values += scope.expand(a) or []
            scope.vars[raw[0]] = ";".join(values)
        elif name == "list" and len(raw) >= 2 and raw[0].upper() in ("APPEND", "PREPEND"):
            items = [v for a in raw[2:] for v in (scope.expand(a) or [])]
            old = [v for v in scope.vars.get(raw[1], "").split(";") if v]
            scope.vars[raw[1]] = ";".join(old + items if raw[0].upper() == "APPEND" else items + old)
        elif name == "file" and len(raw) >= 3 and raw[0].upper() in ("GLOB", "GLOB_RECURSE"):
            patterns: list[str] = []
            arguments = iter(raw[2:])
            for arg in arguments:
                option = arg.upper()
                if option in ("RELATIVE", "LIST_DIRECTORIES"):
                    next(arguments, None)
                elif option != "CONFIGURE_DEPENDS":
                    patterns.extend(scope.expand(arg) or [])
            found: list[str] = []
            for p in patterns:
                rel = scope.path(p)
                if rel is not None:
                    found += _glob(repo_root, "", rel, raw[0].upper() == "GLOB_RECURSE")
            scope.vars[raw[1]] = ";".join(sorted({f"{ROOT}/{f}" for f in found}))
        elif name in ("add_library", "add_executable") and raw:
            tname = scope.expand(raw[0])
            if not tname:
                continue
            tname = tname[0]
            if name == "add_library" and len(raw) >= 3 and raw[1].upper() == "ALIAS":
                target = scope.expand(raw[2])
                if target:
                    project.aliases[tname] = target[0]
                continue
            rest = raw[1:]
            kind = "executable" if name == "add_executable" else "library"
            if name == "add_library" and rest and rest[0].upper() == "INTERFACE":
                kind = "interface"
            if rest and rest[0].upper() == "IMPORTED":
                continue
            sources = [v for a in rest if a.upper() not in _LIB_KINDS | {"WIN32", "MACOSX_BUNDLE"} for v in (scope.expand(a) or [])]
            t = CMakeTarget(tname, folder, rel_file, kind, line)
            t.sources = [p for v in sources if (p := scope.path(v)) is not None]
            project.targets[tname] = t
        elif name in ("target_sources", "target_link_libraries", "target_include_directories") and len(raw) >= 2:
            target_names = scope.expand(raw[0])
            t = project.targets.get(target_names[0]) if target_names else None
            if t is None:
                continue
            if name == "target_sources":
                items = [v for a in raw[1:] if a.upper() not in _VISIBILITY | {"FILE_SET", "BASE_DIRS"} for v in (scope.expand(a) or [])]
                t.sources += [p for v in items if (p := scope.path(v)) is not None]
                continue
            includes = name == "target_include_directories"
            visibility = {v: v for v in _VISIBILITY}
            modifiers = {"SYSTEM", "BEFORE", "AFTER"} if includes else {"DEBUG", "OPTIMIZED", "GENERAL"}
            if not includes:
                visibility.update(LINK_PUBLIC="PUBLIC", LINK_PRIVATE="PRIVATE", LINK_INTERFACE_LIBRARIES="INTERFACE")
            vis = "PUBLIC"
            for a in raw[1:]:
                up = a.upper()
                if up in visibility:
                    vis = visibility[up]
                elif up in modifiers:
                    continue
                else:
                    values = scope.expand(a)
                    if values is None:
                        t.partial = True
                    for v in values or []:
                        if includes:
                            p = scope.path(v)
                            if p is not None:
                                t.includes.append((p, vis))
                        elif re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.:+-]*", v):
                            t.links.append((v, vis))
        elif name == "include_directories":
            for a in raw:
                if a.upper() in ("SYSTEM", "BEFORE", "AFTER"):
                    continue
                for v in scope.expand(a) or []:
                    p = scope.path(v)
                    if p is not None:
                        project.dir_includes.setdefault(folder, []).append(p)


@lru_cache(maxsize=8)
def _walk(repo_root: str, names: tuple[str, ...]) -> tuple[str, ...]:
    root = Path(repo_root)
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS and not d.startswith("."))
        found += sorted(Path(dirpath, f).relative_to(root).as_posix() for f in filenames if f in names)
    return tuple(found)


@lru_cache(maxsize=8)
def scan_cmake(repo_root: str) -> CMakeProject:
    """Targets, aliases and include directories of every `CMakeLists.txt` below the repository root."""
    root = Path(repo_root)
    project = CMakeProject()
    files = sorted(_walk(repo_root, ("CMakeLists.txt",)), key=lambda p: (p.count("/"), p))
    scopes: dict[str, _Scope] = {}
    for rel_file in files:
        folder = rel_file.rsplit("/", 1)[0] if "/" in rel_file else ""
        parent = folder
        parent_vars: dict[str, str] | None = None
        while parent:
            parent = parent.rsplit("/", 1)[0] if "/" in parent else ""
            if parent in scopes or (parent == "" and "" in scopes):
                parent_vars = scopes[parent].vars
                break
        scope = _Scope(root, folder, parent_vars if parent_vars is not None else scopes.get("", None) and scopes[""].vars)
        scopes[folder] = scope
        _scan_cmake_file(root, rel_file, scope, project)
    for t in project.targets.values():
        t.sources = sorted(dict.fromkeys(s for s in t.sources if (root / s).is_file()))
    return project


# --- compile_commands.json --------------------------------------------------------------------


@dataclass
class CompileCommands:
    per_file: dict[str, list[str]] = field(default_factory=dict)  # repo-relative file -> include dirs
    dirs: list[str] = field(default_factory=list)  # union, sorted


@lru_cache(maxsize=8)
def scan_compile_commands(repo_root: str) -> CompileCommands:
    root = Path(repo_root)
    result = CompileCommands()
    for candidate in ("compile_commands.json", "build/compile_commands.json", "out/compile_commands.json",
                      "cmake-build-debug/compile_commands.json", ".build/compile_commands.json"):
        path = root / candidate
        if not path.is_file():
            continue
        try:
            entries = json.loads(_read(path))
        except ValueError:
            continue
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            directory = Path(entry.get("directory") or root)
            try:
                argv = entry["arguments"] if isinstance(entry.get("arguments"), list) else shlex.split(entry.get("command", ""))
            except (ValueError, KeyError):
                continue
            dirs: list[str] = []
            it = iter(argv)
            for tok in it:
                value = None
                for flag in ("-I", "-isystem", "-iquote", "-idirafter"):
                    if tok.startswith(flag):
                        value = next(it, None) if tok == flag else tok[len(flag):].removeprefix("=")
                        break
                if value:
                    try:
                        rel = (directory / value).resolve().relative_to(root.resolve()).as_posix()
                    except ValueError:
                        continue
                    dirs.append("" if rel == "." else rel)
            try:
                file_rel = (directory / entry.get("file", "")).resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                continue
            result.per_file[file_rel] = list(dict.fromkeys(dirs))
        break
    result.dirs = sorted({d for ds in result.per_file.values() for d in ds})
    return result


# --- Bazel ------------------------------------------------------------------------------------


@dataclass
class BazelTarget:
    label: str  # "//pkg:name"
    pkg: str
    name: str
    rule: str
    line: int
    file: str
    srcs: list[str] = field(default_factory=list)  # repo-relative files
    hdrs: list[str] = field(default_factory=list)
    deps: list[str] = field(default_factory=list)  # labels inside the repository
    visibility: list[str] = field(default_factory=list)  # raw labels as written
    includes: list[str] = field(default_factory=list)  # repo-relative include dirs
    deps_partial: bool = False  # `deps` used something that is not a literal (macro call, unknown name)


@dataclass
class BazelWorkspace:
    targets: dict[str, BazelTarget] = field(default_factory=dict)
    default_visibility: dict[str, list[str]] = field(default_factory=dict)  # package -> visibility
    package_groups: dict[str, list[str]] = field(default_factory=dict)  # "//pkg:name" -> package specs


def _literal(node: ast.AST, names: dict[str, object], bad: list[bool] | None = None) -> object:
    """A Starlark expression as Python data: lists, strings, `+`, `select()`, `glob()` markers, module constants."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        out: list[object] = []
        for e in node.elts:
            v = _literal(e, names, bad)
            out += v if isinstance(v, list) else [v]
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _literal(node.left, names, bad), _literal(node.right, names, bad)
        if isinstance(a, str) and isinstance(b, str):
            return a + b
        return (a if isinstance(a, list) else [a]) + (b if isinstance(b, list) else [b])
    if isinstance(node, ast.Name):
        if node.id not in names and bad is not None:
            bad.append(True)
        return names.get(node.id, [])
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = node.func.id
        if fn == "glob":
            include = _literal(node.args[0], names) if node.args else []
            exclude: object = []
            for kw in node.keywords:
                if kw.arg == "include":
                    include = _literal(kw.value, names)
                if kw.arg == "exclude":
                    exclude = _literal(kw.value, names)
            return [("glob", include, exclude)]
        if fn == "select" and node.args and isinstance(node.args[0], ast.Dict):
            out = []
            for v in node.args[0].values:
                lit = _literal(v, names, bad)
                out += lit if isinstance(lit, list) else [lit]
            return out
    if bad is not None:
        bad.append(True)
    return []


def _files(items: object, pkg: str, repo_root: Path) -> list[str]:
    out: list[str] = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, str) and not it.startswith((":", "//", "@")):
            out.append(_join(pkg, it))
        elif isinstance(it, str) and it.startswith("//") and ":" in it:
            p, _, n = it[2:].partition(":")
            out.append(_join(p, n))
        elif isinstance(it, tuple) and it and it[0] == "glob":
            matches: list[str] = []
            for pattern in it[1] if isinstance(it[1], list) else []:
                if not isinstance(pattern, str):
                    continue
                recursive = "**" in pattern
                name = pattern.replace("**/", "")
                matches.extend(_glob(repo_root, pkg, name, recursive))
            excluded = [e for e in (it[2] if isinstance(it[2], list) else []) if isinstance(e, str)]
            out.extend(f for f in matches if not any(
                fnmatchcase(f[len(pkg) + 1:] if pkg else f, e.replace("**/", "*")) for e in excluded
            ))
    return out


def _label(raw: str, pkg: str) -> str | None:
    if raw.startswith("@") or raw.startswith("//external"):
        return None
    if raw.startswith(":"):
        return f"//{pkg}:{raw[1:]}"
    if raw.startswith("//"):
        p, _, n = raw[2:].partition(":")
        return f"//{p}:{n or p.rsplit('/', 1)[-1]}"
    return f"//{pkg}:{raw}"


def parse_bazel_file(repo_root: Path, rel_file: str, ws: BazelWorkspace) -> None:
    pkg = rel_file.rsplit("/", 1)[0] if "/" in rel_file else ""
    try:
        tree = ast.parse(_read(repo_root / rel_file))
    except SyntaxError:
        return
    names: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            names[node.targets[0].id] = _literal(node.value, names)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
            call = node.value
            fn = call.func.id
            kw = {k.arg: k.value for k in call.keywords if k.arg}
            if fn == "package":
                if "default_visibility" in kw:
                    vis = _literal(kw["default_visibility"], names)
                    ws.default_visibility[pkg] = [v for v in vis if isinstance(v, str)] if isinstance(vis, list) else []
            elif fn == "package_group" and "name" in kw and isinstance(kw["name"], ast.Constant):
                pk = _literal(kw.get("packages", ast.List(elts=[], ctx=ast.Load())), names)
                ws.package_groups[f"//{pkg}:{kw['name'].value}"] = [p for p in pk if isinstance(p, str)] if isinstance(pk, list) else []
            elif "name" in kw and isinstance(kw["name"], ast.Constant) and isinstance(kw["name"].value, str) and (
                {"srcs", "hdrs", "deps"} & set(kw)
            ):
                name = kw["name"].value
                t = BazelTarget(f"//{pkg}:{name}", pkg, name, fn, node.lineno, rel_file)
                t.srcs = _files(_literal(kw["srcs"], names), pkg, repo_root) if "srcs" in kw else []
                t.hdrs = _files(_literal(kw["hdrs"], names), pkg, repo_root) if "hdrs" in kw else []
                unknown: list[bool] = []
                deps = _literal(kw["deps"], names, unknown) if "deps" in kw else []
                t.deps = [lbl for d in deps if isinstance(d, str) and (lbl := _label(d, pkg))] if isinstance(deps, list) else []
                vis = _literal(kw["visibility"], names) if "visibility" in kw else None
                t.deps_partial = bool(unknown)
                t.visibility = [v for v in vis if isinstance(v, str)] if isinstance(vis, list) else list(ws.default_visibility.get(pkg, []))
                inc = _literal(kw["includes"], names) if "includes" in kw else []
                t.includes = [_join(pkg, i) for i in inc if isinstance(i, str)] if isinstance(inc, list) else []
                strip = kw.get("strip_include_prefix")
                if isinstance(strip, ast.Constant) and isinstance(strip.value, str):
                    t.includes.append(_norm(strip.value[1:]) if strip.value.startswith("/") else _join(pkg, strip.value))
                ws.targets[t.label] = t


@lru_cache(maxsize=8)
def scan_bazel(repo_root: str) -> BazelWorkspace:
    root = Path(repo_root)
    ws = BazelWorkspace()
    for rel in sorted(_walk(repo_root, ("BUILD", "BUILD.bazel")), key=lambda p: (p.count("/"), p)):
        parse_bazel_file(root, rel, ws)
    return ws


# --- include directories for the resolver -----------------------------------------------------


@dataclass
class IncludePaths:
    """Where `#include` paths are looked up besides the including file's own folder."""

    per_file: dict[str, list[str]] = field(default_factory=dict)
    global_dirs: list[str] = field(default_factory=list)

    def for_file(self, rel_path: str) -> list[str]:
        return list(dict.fromkeys(self.per_file.get(rel_path, []) + self.global_dirs))


@lru_cache(maxsize=8)
def include_paths(repo_root: str) -> IncludePaths:
    out = IncludePaths()
    cc = scan_compile_commands(repo_root)
    cm = scan_cmake(repo_root)
    bz = scan_bazel(repo_root)
    dirs: set[str] = set(cc.dirs)
    for rel, d in cc.per_file.items():
        out.per_file[rel] = list(d)
    for folder, incs in cm.dir_includes.items():
        dirs.update(incs)
    for t in cm.targets.values():
        mine = [d for d, _ in t.includes]
        dirs.update(mine)
        for src in t.sources:
            out.per_file.setdefault(src, [])
            out.per_file[src] = list(dict.fromkeys(out.per_file[src] + mine + cm.dir_includes.get(t.dir, [])))
    for t in bz.targets.values():
        dirs.update(t.includes)
        for f in t.srcs + t.hdrs:
            if t.includes:
                out.per_file[f] = list(dict.fromkeys(out.per_file.get(f, []) + t.includes))
    out.global_dirs = sorted(d for d in dirs if d)
    return out
