"""Import resolution strategies of the generic language plugin.

Each strategy indexes the parsed files of one language once and maps an import as written to
repository files. An import that cannot point into the repository (standard library, external
package) resolves to nothing and is not `internal`; one that should but cannot be found counts as
internal and unresolved, which shows in `import_resolution`.
"""

from __future__ import annotations

import re
import tomllib
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from engine.languages.base import ResolvedImport

if TYPE_CHECKING:
    from engine.languages.generic import LanguageSpec
    from engine.core.code import ParsedFile

WILDCARD_CAP = 15  # a package/namespace import reaches at most this many files (as for Java `.*`)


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


def _repo_root(files: list[ParsedFile]) -> Path | None:
    if not files:
        return None
    first = files[0].source
    return Path(str(first.abs_path)[: -len(first.rel_path)])


def _ancestor_files(files: list[ParsedFile], name: str) -> dict[str, Path]:
    """Folder -> path of a `name` file (go.mod, Cargo.toml) in that folder or above a parsed file."""
    root = _repo_root(files)
    found: dict[str, Path] = {}
    if root is None:
        return found
    seen: set[str] = set()
    for pf in files:
        parts = pf.source.rel_path.split("/")[:-1]
        for i in range(len(parts), -1, -1):
            rel_dir = "/".join(parts[:i])
            if rel_dir in seen:
                break
            seen.add(rel_dir)
            candidate = (root / rel_dir / name) if rel_dir else (root / name)
            if candidate.is_file():
                found[rel_dir] = candidate
    return found


class _Base:
    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        self.spec = spec
        self.files = [pf for pf in parsed_files if pf.source.language == spec.name]
        self.paths = {pf.source.rel_path for pf in self.files}
        self.by_dir: dict[str, list[str]] = defaultdict(list)
        for pf in self.files:
            rel = pf.source.rel_path
            self.by_dir[rel.rsplit("/", 1)[0] if "/" in rel else ""].append(rel)

    def _dir_files(self, rel_dir: str) -> list[str]:
        return sorted(self.by_dir.get(rel_dir, []))[:WILDCARD_CAP]

    def _suffix(self, path: str) -> str | None:
        """The one file whose path ends with `path` (shortest path first)."""
        hits = sorted((p for p in self.paths if p == path or p.endswith("/" + path)), key=lambda p: (len(p), p))
        return hits[0] if hits else None

    def resolve(self, pf: ParsedFile) -> list[ResolvedImport]:
        out = []
        for imp in pf.imports:
            targets, internal = self.targets(pf, imp)
            out.append(ResolvedImport([t for t in targets if t != pf.source.rel_path], pf.import_lines.get(imp, 1), internal))
        return out

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        raise NotImplementedError


class PythonResolver(_Base):
    """Dotted module names from every plausible source root (repo root, `src/`, `lib/`, above a top package)."""

    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        init_dirs = {p.rsplit("/", 1)[0] if "/" in p else "" for p in self.paths if p.endswith("/__init__.py") or p == "__init__.py"}
        self.index: dict[str, str] = {}
        for rel in sorted(self.paths):
            p = PurePosixPath(rel)
            parts = list(p.parent.parts) if str(p.parent) != "." else []
            mod = parts + ([] if p.stem == "__init__" else [p.stem])
            for i in range(len(parts) + 1):
                prefix, head = parts[:i], "/".join(parts[: i + 1])
                is_root = i == 0 or prefix[-1] in ("src", "lib") or (head in init_dirs and "/".join(prefix) not in init_dirs)
                if is_root and mod[i:]:
                    self.index.setdefault(".".join(mod[i:]), rel)
        self.top = {key.split(".", 1)[0] for key in self.index}

    def _file(self, base: str) -> str | None:
        for candidate in (f"{base}.py", f"{base}/__init__.py", f"{base}.pyi"):
            if candidate.lstrip("/") in self.paths:
                return candidate.lstrip("/")
        return None

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        if imp.startswith("."):
            level = len(imp) - len(imp.lstrip("."))
            rest = [r for r in imp[level:].split(".") if r]
            base = pf.source.rel_path.rsplit("/", 1)[0] if "/" in pf.source.rel_path else ""
            for _ in range(level - 1):
                base = base.rsplit("/", 1)[0] if "/" in base else ""
            path = "/".join(filter(None, (base, *rest)))
            parent = "/".join(filter(None, (base, *rest[:-1])))
            target = (self._file(path) if path else None) or (self._file(parent) if rest and parent else None)
            return [target] if target else [], True
        # A from-import may end in a member of the named module, but a missing chain
        # of modules cannot be resolved by repeatedly falling back to package initializers.
        parent, _, _ = imp.rpartition(".")
        target = self.index.get(imp) or self.index.get(parent)
        return ([target], True) if target else ([], imp.split(".", 1)[0] in self.top)


class GoResolver(_Base):
    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        self.modules: list[tuple[str, str]] = []  # (module path, folder)
        for folder, gomod in _ancestor_files(self.files, "go.mod").items():
            match = re.search(r'^[ \t]*module[ \t]+(?:"([^"\n]+)"|\x60([^\x60\n]+)\x60|([^\s"\x60]+))',
                              gomod.read_text(encoding="utf-8", errors="replace"), re.M)
            if match:
                self.modules.append((next(group for group in match.groups() if group is not None), folder))
        self.modules.sort(key=lambda m: -len(m[0]))

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        for path, folder in self.modules:
            if imp == path or imp.startswith(path + "/"):
                sub = imp[len(path) + 1 :] if imp != path else ""
                return self._dir_files(_norm("/".join(p for p in (folder, sub) if p))), True
        return [], False


class DottedResolver(_Base):
    """Kotlin, Scala: `package` + class/file names, like Java (`a.b.C`, `a.b.*`, members of `a.b.C`)."""

    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        self.fqn: dict[str, str] = {}
        self.pkg: dict[str, list[str]] = defaultdict(list)
        for pf in self.files:
            pkg = pf.package_name or ""
            rel = pf.source.rel_path
            self.pkg[pkg].append(rel)
            for name in [PurePosixPath(rel).stem] + [c.name for c in pf.classes]:
                self.fqn.setdefault(f"{pkg}.{name}" if pkg else name, rel)
        self.prefixes = {".".join(p.split(".")[:2]) for p in self.pkg if p}

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        internal = any(imp == p or imp.startswith(p + ".") for p in self.prefixes)
        if imp.endswith(".*"):
            return sorted(self.pkg.get(imp[:-2], []))[:WILDCARD_CAP], internal
        if imp in self.fqn:
            return [self.fqn[imp]], internal
        parent = imp.rsplit(".", 1)[0] if "." in imp else ""
        return ([self.fqn[parent]] if parent in self.fqn else []), internal


class NamespaceResolver(_Base):
    """C#: `using A.B` reaches the files declaring namespace A.B (or the type A.B)."""

    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        self.ns: dict[str, list[str]] = defaultdict(list)
        self.fqn: dict[str, str] = {}
        for pf in self.files:
            ns = pf.package_name or ""
            self.ns[ns].append(pf.source.rel_path)
            for cls in pf.classes:
                self.fqn.setdefault(f"{ns}.{cls.name}" if ns else cls.name, pf.source.rel_path)
        self.roots = {n.split(".", 1)[0] for n in self.ns if n}

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        internal = imp.split(".", 1)[0] in self.roots
        if imp in self.fqn:
            return [self.fqn[imp]], internal
        return sorted(self.ns.get(imp, []))[:WILDCARD_CAP], internal


class PhpResolver(_Base):
    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        self.fqn: dict[str, str] = {}
        for pf in self.files:
            ns = pf.package_name or ""
            for name in [c.name for c in pf.classes] + [PurePosixPath(pf.source.rel_path).stem]:
                self.fqn.setdefault(f"{ns}\\{name}" if ns else name, pf.source.rel_path)
        self.roots = {k.split("\\", 1)[0] for k in self.fqn if "\\" in k}

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        if imp.startswith("path:"):
            path = imp[5:]
            here = pf.source.rel_path.rsplit("/", 1)[0] if "/" in pf.source.rel_path else ""
            for candidate in (_norm(f"{here}/{path}"), _norm(path)):
                if candidate in self.paths:
                    return [candidate], True
            hit = self._suffix(_norm(path))
            return ([hit] if hit else []), True
        if imp in self.fqn:
            return [self.fqn[imp]], True
        parent = imp.rsplit("\\", 1)[0] if "\\" in imp else ""
        if parent in self.fqn:
            return [self.fqn[parent]], True
        hit = self._suffix(imp.replace("\\", "/") + ".php")  # PSR-4 layout
        return ([hit] if hit else []), imp.split("\\", 1)[0] in self.roots or bool(hit)


class RustResolver(_Base):
    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        self.crates: dict[str, str] = {}  # crate name (underscored) -> crate folder
        self.crate_of: dict[str, str] = {}  # rel path -> crate folder
        for folder, cargo in sorted(_ancestor_files(self.files, "Cargo.toml").items(), key=lambda c: -len(c[0])):
            try:
                with cargo.open("rb") as manifest:
                    package = tomllib.load(manifest).get("package")
            except (OSError, ValueError):
                continue
            name = package.get("name") if isinstance(package, dict) else None
            if isinstance(name, str) and name:
                self.crates[name.replace("-", "_")] = folder
        folders = sorted(set(self.crates.values()), key=lambda f: -len(f))
        for rel in self.paths:
            self.crate_of[rel] = next((f for f in folders if not f or rel.startswith(f + "/")), "")

    def _module_path(self, rel: str, crate: str) -> list[str]:
        inner = rel[len(crate) + 1 :] if crate else rel
        parts = inner.split("/")
        if parts and parts[0] == "src":
            parts = parts[1:]
        stem = PurePosixPath(parts[-1]).stem if parts else ""
        return parts[:-1] if stem in ("lib", "main", "mod") else parts[:-1] + [stem]

    def _lookup(self, crate: str, segments: list[str], *, allow_item: bool = False) -> str | None:
        base = "/".join(p for p in (crate, "src") if p)
        # A use path can import an item from a module, while a mod declaration names a file.
        module_paths = (segments, segments[:-1]) if allow_item and segments else (segments,)
        for parts in module_paths:
            stem = "/".join(parts)
            options = (f"{base}/{stem}.rs", f"{base}/{stem}/mod.rs") if stem else (f"{base}/lib.rs", f"{base}/main.rs")
            for candidate in options:
                if candidate in self.paths:
                    return candidate
        return None

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        rel = pf.source.rel_path
        crate = self.crate_of.get(rel, "")
        here = self._module_path(rel, crate)
        if imp.startswith("mod:"):
            hit = self._lookup(crate, here + [imp[4:]])
            return ([hit] if hit and hit != rel else []), True
        segs = imp.split("::")
        head = segs[0]
        if head == "crate":
            hit = self._lookup(crate, segs[1:], allow_item=True)
        elif head in ("self", "super"):
            base = list(here)
            while segs and segs[0] in ("self", "super"):
                if segs.pop(0) == "super" and base:
                    base.pop()
            hit = self._lookup(crate, base + segs, allow_item=True)
        elif head in self.crates:
            hit = self._lookup(self.crates[head], segs[1:], allow_item=True)
        else:
            return [], False
        return ([hit] if hit else []), True


class RubyResolver(_Base):
    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        kind, path = imp.split(":", 1)
        path = path if path.endswith(".rb") else path + ".rb"
        if kind == "rel":
            here = pf.source.rel_path.rsplit("/", 1)[0] if "/" in pf.source.rel_path else ""
            candidate = _norm(f"{here}/{path}")
            return ([candidate] if candidate in self.paths else []), True
        hit = next((p for p in (f"lib/{path}", path) if p in self.paths), None) or self._suffix(path)
        return ([hit] if hit else []), bool(hit)


class SwiftResolver(_Base):
    """SwiftPM: `import Foo` reaches the files of target `Sources/Foo`."""

    def __init__(self, spec: LanguageSpec, parsed_files: list[ParsedFile]) -> None:
        super().__init__(spec, parsed_files)
        self.targets_by_module: dict[str, list[str]] = defaultdict(list)
        for rel in sorted(self.paths):
            parts = rel.split("/")
            if "Sources" in parts[:-1]:
                i = parts.index("Sources")
                if i + 1 < len(parts) - 1:
                    self.targets_by_module[parts[i + 1]].append(rel)

    def targets(self, pf: ParsedFile, imp: str) -> tuple[list[str], bool]:
        files = self.targets_by_module.get(imp, [])
        return files[:WILDCARD_CAP], bool(files)



_STRATEGIES = {
    "python": PythonResolver,
    "go": GoResolver,
    "dotted": DottedResolver,
    "namespace": NamespaceResolver,
    "php": PhpResolver,
    "rust": RustResolver,
    "ruby": RubyResolver,
    "swift": SwiftResolver,
}


def make_resolver(spec: LanguageSpec, parsed_files: list[ParsedFile]) -> _Base:
    return _STRATEGIES[spec.strategy](spec, parsed_files)
