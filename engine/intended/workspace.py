"""TypeScript/JavaScript workspace facts shared by the lint providers (#39).

`Workspace` knows the repository's workspace packages (`package.json` names and folders) and
tsconfig path aliases (`engine.languages.typescript.build_ts_workspace`). It turns the two kinds of patterns
lint configs use into selectors:

- file globs (`files`, `includes`, zones): relative to the config's folder, `**` and `{a,b}` aware
- import specifier patterns (`no-restricted-imports` paths and groups): a workspace package
  name (`@acme/ui`, `@acme/*`), a tsconfig alias (`@/lib/**`), or a relative path; the
  relative form is resolved against the folder of the rule's scope, an approximation, because
  linters match it against the import string as written. External packages resolve to nothing.

`WorkspaceDependencySource` reads the dependencies each workspace package declares on the
others as documented (`allowed`, not enforced) edges.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from engine.languages.typescript import _normalise, _read_jsonc, build_ts_workspace
from engine.intended.model import FileFacts, IntendedContext, IntendedRule, Selector
from engine.core.code import ParsedFile


def rel_dir(repo_root: Path, path: Path) -> str:
    """Folder of `path` relative to the repository, "" for the root."""
    try:
        rel = path.resolve().parent.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return ""
    return "" if rel == "." else rel


def rel_file(repo_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return path.name


def expand_braces(pattern: str) -> list[str]:
    match = re.search(r"\{([^{}]*)\}", pattern)
    if not match:
        return [pattern]
    head, tail = pattern[: match.start()], pattern[match.end() :]
    return [x for alt in match.group(1).split(",") for x in expand_braces(head + alt + tail)]


def _join(base: str, path: str) -> str:
    return _normalise(PurePosixPath(base or ".", path).as_posix()) if base else _normalise(path)


def _to_fnmatch(path_glob: str) -> str:
    """gitignore-style `**` to `fnmatch`, whose `*` already crosses folders (`a/**/b` -> `a/*b`)."""
    g = path_glob.replace("/**/", "/*")
    if g.startswith("**/"):
        g = "*" + g[3:]
    if g.endswith("/**"):
        g = g[:-3] + "/*"
    return re.sub(r"\*+", "*", g.replace("**", "*"))


def name_matches(name: str, pattern: str) -> bool:
    """A package name against a wildcard specifier: `@acme/*`, `@acme/**`, `@acme/ui-*`."""
    if not any(ch in pattern for ch in "*?["):
        return False
    if pattern.endswith("/**"):
        return fnmatchcase(name, pattern[:-3] + "/*")
    return fnmatchcase(name, pattern)


@dataclass
class Workspace:
    packages: dict[str, str] = field(default_factory=dict)  # "@acme/ui" -> "packages/ui"
    aliases: list[tuple[str, str, list[str]]] = field(default_factory=list)  # (root, prefix, targets)
    files: tuple[FileFacts, ...] = ()

    @classmethod
    def of(cls, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> Workspace:
        ts = build_ts_workspace(parsed_files)
        packages = dict(ts.packages)
        for manifest in context.config_files.get("package_json", []):
            name = _read_jsonc(manifest).get("name")
            folder = rel_dir(repo_root, manifest)
            if isinstance(name, str) and name and folder:
                packages.setdefault(name, folder)
        aliases = [(root, prefix, targets) for root, entries in sorted(ts.aliases.items()) for prefix, targets in entries]
        files = tuple(FileFacts.of(pf) for pf in sorted(parsed_files, key=lambda p: p.source.rel_path))
        return cls(dict(sorted(packages.items())), aliases, files)

    def _exists(self, selector: Selector) -> bool:
        return any(selector.matches(f) for f in self.files)

    # --- file globs -------------------------------------------------------------------------

    def file_glob(self, pattern: str, base: str) -> Selector | None:
        """A `files`/`includes` glob, relative to `base`; None when it is a negation or matches nothing."""
        if not pattern or pattern.startswith("!"):
            return None
        alts = []
        for p in expand_braces(pattern.removeprefix("./")):
            joined = _join(base, p) if not p.startswith("*") else (f"{base}/{p}" if base else p)
            g = _to_fnmatch(joined)
            if not any(ch in g for ch in "*?["):  # a plain path names a file or a folder
                alts += [Selector(path_glob=g), Selector(path_glob=f"{g}/*")]
            else:
                alts.append(Selector(path_glob=g))
        alts = list(dict.fromkeys(s for s in alts if self._exists(s)))
        if not alts:
            return None
        return alts[0] if len(alts) == 1 else Selector(any_of=tuple(alts))

    def scope(self, patterns: list[str] | None, base: str) -> Selector | None:
        """The files a config block applies to: its globs, or everything under the config's folder."""
        if patterns:
            sels = [s for p in patterns if isinstance(p, str) and (s := self.file_glob(p, base)) is not None]
            if not sels:
                return None
            return sels[0] if len(sels) == 1 else Selector(any_of=tuple(sels))
        return Selector(path_glob=f"{base}/*") if base else Selector()

    # --- import specifiers ------------------------------------------------------------------

    def specifier(self, pattern: str, base: str) -> Selector | None:
        """The repository files an import specifier pattern refers to, or None (external, unknown)."""
        pattern = pattern.strip()
        if not pattern:
            return None
        if pattern.startswith("."):
            return self.file_glob(pattern, base)
        alts: list[Selector] = []
        for name, folder in self.packages.items():
            if pattern == name or pattern in (f"{name}/*", f"{name}/**"):
                alts.append(Selector(path_glob=f"{folder}/*"))
            elif pattern.startswith(name + "/"):
                sel = self.file_glob(pattern[len(name) + 1 :], folder)
                if sel is not None:
                    alts.append(sel)
            elif name_matches(name, pattern):
                alts.append(Selector(path_glob=f"{folder}/*"))
        if not alts:
            for _root, prefix, targets in self.aliases:
                if pattern == prefix.rstrip("/") or pattern.startswith(prefix):
                    rest = pattern[len(prefix) :] if pattern.startswith(prefix) else ""
                    for target in targets:
                        sel = self.file_glob(rest or ".", target) if rest else self.file_glob(target, "")
                        if sel is not None:
                            alts.append(sel)
                    if alts:
                        break
        alts = [s for s in dict.fromkeys(alts) if self._exists(s)]
        if not alts:
            return None
        return alts[0] if len(alts) == 1 else Selector(any_of=tuple(alts))

    def names_packages(self, pattern: str) -> bool:
        """Whether a specifier pattern is written as a workspace package name (not a path or alias)."""
        p = pattern.removeprefix("!").strip()
        return any(p == name or p.startswith(name + "/") or name_matches(name, p) for name in self.packages)

    def group(self, patterns: list[str], base: str) -> Selector | None:
        """A gitignore-style group: positive patterns, minus the `!` ones."""
        positive = [s for p in patterns if isinstance(p, str) and not p.startswith("!") and (s := self.specifier(p, base))]
        positive = list(dict.fromkeys(positive))
        if not positive:
            return None
        negative = list(dict.fromkeys(
            s for p in patterns if isinstance(p, str) and p.startswith("!") and (s := self.specifier(p[1:], base))
        ))
        sel = positive[0] if len(positive) == 1 else Selector(any_of=tuple(positive))
        return Selector(any_of=(sel,), not_any=tuple(negative)) if negative else sel


class WorkspaceDependencySource:
    """Dependencies each workspace package declares on the others (`package.json`), as documented edges."""

    name = "workspace-dependencies"
    languages = ("typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        manifests = sorted(context.config_files.get("package_json", []), key=lambda p: rel_file(repo_root, p))
        if not manifests:
            return []
        ws = Workspace.of(repo_root, parsed_files, context)
        rules: list[IntendedRule] = []
        for manifest in manifests:
            data = _read_jsonc(manifest)
            folder = rel_dir(repo_root, manifest)
            own = data.get("name")
            if not folder or not isinstance(own, str) or own not in ws.packages:
                continue
            source = Selector(path_glob=f"{folder}/*")
            if not ws._exists(source):
                continue
            declared: list[str] = []
            for key in ("dependencies", "devDependencies", "peerDependencies"):
                section = data.get(key)
                if isinstance(section, dict):
                    declared += [d for d in section if d in ws.packages and d != own]
            rel = rel_file(repo_root, manifest)
            for dep in sorted(set(declared)):
                target = Selector(path_glob=f"{ws.packages[dep]}/*")
                if not ws._exists(target):
                    continue
                rules.append(
                    IntendedRule(
                        name=f"workspace:{own}->{dep}",
                        kind="allowed",
                        source=source,
                        target=target,
                        message=f"{rel}: {own} declares a dependency on {dep}",
                        declared=True,
                        provider=self.name,
                        file=rel,
                        enforced=False,
                    )
                )
        return rules
