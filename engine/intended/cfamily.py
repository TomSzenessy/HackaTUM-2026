"""Declared boundaries of C/C++ (and Bazel) repositories.

- `CMakeSource`: every CMake directory that declares targets is one unit. `target_link_libraries` is its
  declared dependency list (through `PUBLIC` / `INTERFACE` links of the libraries it links), so the unit's
  files may only include headers of those units; and a `PRIVATE` include directory below the unit is its
  private API: no other unit includes from it. Targets whose links could not be read literally
  (a generator expression, an unknown variable) declare nothing.
- `BazelSource`: what Bazel itself enforces. `visibility` limits who may depend on a target (default
  private), headers listed only in `srcs` are private to their target, and a package may only include
  headers of packages some target of it lists in `deps`.
- `CppInternalConvention`: `internal/`, `detail/`, `impl/` and `private/` folders are by convention
  not for outsiders. The compiler does not enforce it, so it is documented in the intended graph only.

The scans live in `engine.languages.cbuild` (one cached walk per repository).
"""

from __future__ import annotations

import re
from pathlib import Path

from engine.core.code import ParsedFile
from engine.intended.ecosystems import _rule
from engine.intended.model import FileFacts, IntendedContext, IntendedRule, Selector
from engine.languages.cbuild import BazelTarget, BazelWorkspace, CMakeProject, CMakeTarget, scan_bazel, scan_cmake

_HEADER_SUFFIXES = (".h", ".hh", ".hpp", ".hxx", ".inc", ".ipp", ".tpp", ".inl")


def _is_cfamily(parsed_files: list[ParsedFile]) -> bool:
    return any(pf.source.language in ("c", "cpp") for pf in parsed_files)


def _files_selector(paths: list[str]) -> Selector:
    exact = sorted(set(paths))
    return Selector(path_regex="^(?:" + "|".join(re.escape(p) for p in exact) + ")$")


def _tree(folder: str, excluding: tuple[Selector, ...] = ()) -> Selector:
    """All files below a folder (the repository root for ''), minus the given sub-trees."""
    return Selector(path_glob=f"{folder}/*" if folder else "*", not_any=excluding)


def _nested_below(folder: str, folders: set[str]) -> list[str]:
    """The outermost folders in `folders` strictly below `folder`."""
    below = sorted(f for f in folders if f != folder and (not folder or f.startswith(folder + "/")))
    return [f for f in below if not any(o != f and f.startswith(o + "/") for o in below)]


class CMakeSource:
    name = "cmake"
    languages = ("c", "cpp")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return _is_cfamily(parsed_files) and bool(scan_cmake(str(repo_root)).targets)

    @staticmethod
    def _closure(project: CMakeProject, start: CMakeTarget) -> list[CMakeTarget]:
        """The targets a target may use: its direct links, and what those pass on through PUBLIC / INTERFACE."""
        seen: dict[str, CMakeTarget] = {}
        queue = [(n, True) for n, _ in start.links]
        while queue:
            name, _direct = queue.pop(0)
            dep = project.target(name)
            if dep is None or dep.name in seen or dep.name == start.name:
                continue
            seen[dep.name] = dep
            queue += [(n, False) for n, vis in dep.links if vis in ("PUBLIC", "INTERFACE")]
        return list(seen.values())

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        project = scan_cmake(str(repo_root))
        facts = [FileFacts.of(pf) for pf in parsed_files if pf.source.language in ("c", "cpp")]
        by_dir: dict[str, list[CMakeTarget]] = {}
        for t in sorted(project.targets.values(), key=lambda t: t.name):
            by_dir.setdefault(t.dir, []).append(t)
        unit_dirs = set(by_dir)
        units = {d: _tree(d, tuple(_tree(n) for n in _nested_below(d, unit_dirs))) for d in unit_dirs}
        units = {d: s for d, s in units.items() if any(s.matches(f) for f in facts)}
        public_dirs = {d for t in project.targets.values() for d, vis in t.includes if vis in ("PUBLIC", "INTERFACE")}
        outside = Selector(path_glob="*", not_any=tuple(units.values()))
        has_outside = any(outside.matches(f) for f in facts)
        rules: list[IntendedRule] = []
        for folder in sorted(units):
            targets = by_dir[folder]
            rel = targets[0].file
            unit = units[folder]
            label = folder or "."
            if not any(t.partial for t in targets):
                deps = {c.dir for t in targets for c in self._closure(project, t) if c.dir != folder}
                allowed = tuple(units[d] for d in sorted(deps) if d in units)
                names = ", ".join(sorted(d or "." for d in deps if d in units)) or "no other unit"
                rules.append(_rule(self.name, rel, label, "only_depends_on", unit, Selector(),
                                   f"{label} links {names}; including other units' headers is undeclared",
                                   exceptions=(*allowed, *((outside,) if has_outside else ())),
                                   enforced=True))
            for t in targets:
                for inc, vis in t.includes:
                    inside = bool(inc) and (not folder or inc.startswith(folder + "/"))
                    if vis != "PRIVATE" or not inside or inc in public_dirs:
                        continue
                    target = _tree(inc)
                    if any(target.matches(f) for f in facts):
                        rules.append(_rule(self.name, rel, f"{t.name}:private:{inc}", "only_accessed_by", Selector(), target,
                                           f"{inc} is a private include directory of {t.name}",
                                           exceptions=(unit,), enforced=True))
        return rules


class BazelSource:
    name = "bazel"
    languages = ("c", "cpp", "python")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        cpp_or_python = _is_cfamily(parsed_files) or any(pf.source.language == "python" for pf in parsed_files)
        return cpp_or_python and bool(scan_bazel(str(repo_root)).targets)

    @staticmethod
    def _package(pkg: str, packages: set[str]) -> Selector:
        return _tree(pkg, tuple(_tree(n) for n in _nested_below(pkg, packages)))

    def _visible_to(self, t: BazelTarget, ws: BazelWorkspace, packages: set[str]) -> list[Selector] | None:
        """Who may depend on a target; None when everybody may."""
        allowed = [self._package(t.pkg, packages)]
        specs = list(t.visibility) or ["//visibility:private"]
        queue = list(specs)
        seen: set[str] = set()
        while queue:
            spec = queue.pop(0)
            if spec in seen or spec.startswith(("@", "-")):
                continue
            seen.add(spec)
            if spec == "//visibility:public":
                return None
            if spec == "//visibility:private":
                continue
            label = spec if spec.startswith("//") else (f"//{t.pkg}{spec}" if spec.startswith(":") else spec)
            if label in ws.package_groups:
                queue += ws.package_groups[label]
                continue
            path = label[2:]
            if path.endswith("/..."):
                pkg = path[:-4]
                allowed.append(_tree(pkg))
            elif path.endswith(":__subpackages__"):
                pkg = path[: -len(":__subpackages__")]
                if not pkg:
                    return None
                allowed.append(_tree(pkg))
            elif path.endswith(":__pkg__"):
                allowed.append(self._package(path[: -len(":__pkg__")], packages))
            elif "/" in path or path:
                allowed.append(self._package(path.split(":")[0], packages))
        return allowed

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        ws = scan_bazel(str(repo_root))
        if not ws.targets:
            return []
        facts = {pf.source.rel_path: FileFacts.of(pf) for pf in parsed_files}
        packages = {t.pkg for t in ws.targets.values()}
        rules: list[IntendedRule] = []
        # visibility, grouped by package and the visibility a target declares
        groups: dict[tuple[str, tuple[str, ...]], list[BazelTarget]] = {}
        for t in sorted(ws.targets.values(), key=lambda t: t.label):
            groups.setdefault((t.pkg, tuple(t.visibility)), []).append(t)
        for (pkg, _vis), members in sorted(groups.items()):
            files = sorted({f for t in members for f in t.hdrs + t.srcs if f in facts})
            visible = self._visible_to(members[0], ws, packages)
            if not files or visible is None:
                continue
            rel = members[0].file
            rules.append(_rule(self.name, rel, f"visibility:{pkg or '.'}:{members[0].name}", "only_accessed_by", Selector(),
                               _files_selector(files),
                               f"{', '.join(t.label for t in members[:3])}{'…' if len(members) > 3 else ''} "
                               f"is visible to {', '.join(members[0].visibility) or '//visibility:private'} only",
                               exceptions=tuple(dict.fromkeys(visible)), enforced=True))
        # a header that no target lists in `hdrs` is private to the targets that list it in `srcs`
        # (a library and its tests may share one)
        public = {f for t in ws.targets.values() for f in t.hdrs}
        owners: dict[str, list[BazelTarget]] = {}
        for t in sorted(ws.targets.values(), key=lambda t: t.label):
            for f in t.srcs:
                if f.endswith(_HEADER_SUFFIXES) and f not in public and f in facts:
                    owners.setdefault(f, []).append(t)
        by_owner: dict[tuple[str, ...], list[str]] = {}
        for f, ts in sorted(owners.items()):
            by_owner.setdefault(tuple(t.label for t in ts), []).append(f)
        for labels, headers in sorted(by_owner.items()):
            ts = [ws.targets[label] for label in labels]
            own = sorted({f for t in ts for f in t.srcs + t.hdrs if f in facts})
            rules.append(_rule(self.name, ts[0].file, f"private-headers:{labels[0]}", "only_accessed_by", Selector(),
                               _files_selector(headers),
                               f"headers in srcs of {', '.join(labels[:3])}{'…' if len(labels) > 3 else ''} are private to them",
                               exceptions=(_files_selector(own),), enforced=True))
        # a package may only include packages some target of it declares in `deps`
        declared: dict[str, set[str]] = {}
        partial: set[str] = set()
        for t in ws.targets.values():
            declared.setdefault(t.pkg, set()).update(d.split(":")[0][2:] for d in t.deps)
            if t.deps_partial:
                partial.add(t.pkg)
        for pkg in sorted(declared):
            if pkg in partial:
                continue
            sel = self._package(pkg, packages)
            if not any(sel.matches(f) for f in facts.values()):
                continue
            deps = sorted(d for d in declared[pkg] if d != pkg and d in packages)
            rel = next(t.file for t in ws.targets.values() if t.pkg == pkg)
            rules.append(_rule(self.name, rel, f"deps:{pkg or '.'}", "only_depends_on", sel, Selector(),
                               f"{pkg or '.'} declares deps on {', '.join(deps) or 'no other package'}",
                               exceptions=tuple(self._package(d, packages) for d in deps), enforced=True))
        return rules


class CppInternalConvention:
    name = "cpp-internal"
    languages = ("c", "cpp")
    FOLDERS = ("internal", "detail", "impl", "private")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return _is_cfamily(parsed_files)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        owners: set[tuple[str, str]] = set()
        for pf in parsed_files:
            if pf.source.language not in ("c", "cpp"):
                continue
            parts = pf.source.rel_path.split("/")[:-1]
            for i, part in enumerate(parts):
                if part in self.FOLDERS and i > 0:
                    owners.add(("/".join(parts[:i]), part))
        rules = []
        for parent, folder in sorted(owners):
            rules.append(_rule(self.name, "cpp", f"{parent}/{folder}", "only_accessed_by", Selector(),
                               Selector(path_glob=f"{parent}/{folder}/*"),
                               f"{parent}/{folder} is internal to {parent} by convention",
                               exceptions=(Selector(path_glob=f"{parent}/*"),), enforced=False))
        return rules
