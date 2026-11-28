"""Declared TypeScript/JavaScript import boundaries from lint and dependency configs (#39, #40).

Generic over repositories: every provider reads its tool's own config format, wherever it lies in
the repository, and resolves the patterns through `Workspace` (workspace packages, tsconfig
aliases, relative paths). Only literal config values are read (`jsliteral`); a computed value
skips that rule instead of guessing. Rules switched off (`"off"`, `0`, `"ignore"`) are skipped,
and so are restrictions of single named imports (`importNames`), which are not module boundaries.

- `BiomeSource`: `noRestrictedImports` (`paths`, `patterns[].group`), scoped by `overrides[].includes`
- `EslintSource`: `no-restricted-imports` and `@typescript-eslint/no-restricted-imports`
  (`paths`, `patterns`, `group`), `import/no-restricted-paths` and `import-x/no-restricted-paths`
  (`zones`), and literal cross-type `boundaries/element-types` policies, scoped by `files`
- `DependencyCruiserSource`: `forbidden` rules (`from`/`to` `path`, `pathNot`); `allowed` rules
  become documented edges
- `NxSource`: `@nx/enforce-module-boundaries` `depConstraints` over the projects' `tags`

The rules are declared and enforced, so a broken one flags the edge like an ArchUnit rule.
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from pathlib import Path

from engine.languages.typescript import _read_jsonc
from engine.intended.jsliteral import JsSource
from engine.intended.model import IntendedContext, IntendedRule, Selector
from engine.intended.workspace import Workspace, expand_braces, rel_dir, rel_file
from engine.core.code import ParsedFile

_OFF = ("off", 0, "0", "ignore", "none")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _both(a: Selector, b: Selector) -> Selector:
    """Files matching `a` and `b`."""
    if b == Selector():
        return a
    if a == Selector():
        return b
    return Selector(any_of=(a,), not_any=(Selector(not_any=(b,)),))


def _as_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _block_scope(js: JsSource, obj_open: int, keys: tuple[str, ...]) -> list[str] | None:
    """The file globs of the nearest enclosing config block that declares them (`files`, `includes`)."""
    for obj in js.enclosing_objects(obj_open):
        own = js.keys_of(obj)
        for key in keys:
            if key in own:
                value = js.value_or_none(own[key])
                if isinstance(value, str):
                    return [value]
                if isinstance(value, list) and all(isinstance(v, str) for v in value):
                    return value
    return None


def _static_dir(patterns: list[str] | None, base: str) -> str:
    """The folder a scope's globs start in, for resolving relative import patterns."""
    for pattern in patterns or []:
        if pattern.startswith("!"):
            continue
        head: list[str] = []
        for part in expand_braces(pattern.removeprefix("./"))[0].split("/"):
            if any(ch in part for ch in "*?[") or "." in part:
                break
            head.append(part)
        joined = "/".join(p for p in (base, *head) if p)
        return joined
    return base


class _Builder:
    """Numbered rules for one config file."""

    def __init__(self, provider: str, rel: str) -> None:
        self.provider, self.rel, self.rules, self.count = provider, rel, [], 0

    def add(self, kind: str, source: Selector, target: Selector, message: str, line: int, *,
            exceptions: tuple[Selector, ...] = (), enforced: bool = True, name: str | None = None,
            cross_module_only: bool = False) -> None:
        self.count += 1
        self.rules.append(
            IntendedRule(
                name=f"{self.provider}:{self.rel}#{name or self.count}",
                kind=kind,  # type: ignore[arg-type]
                source=source,
                target=target,
                message=f"{self.provider}:{self.rel}:{line}: {message}",
                declared=True,
                provider=self.provider,
                file=self.rel,
                line=line,
                enforced=enforced,
                exceptions=exceptions,
                cross_module_only=cross_module_only,
            )
        )


def _restricted_imports(entries: list, ws: Workspace, base: str) -> list[tuple[Selector, str, bool]]:
    """`(target selector, message, names packages only)` per restriction of a `no-restricted-imports` option list."""
    out: list[tuple[Selector, str, bool]] = []
    plain: list[str] = []

    def add(patterns: list[str], message: str | None) -> None:
        sel = ws.group(patterns, base)
        if sel is not None:
            by_name = all(ws.names_packages(p) for p in patterns if not p.startswith("!"))
            out.append((sel, message or "restricted import: " + ", ".join(patterns), by_name))

    for entry in entries:
        if isinstance(entry, str):
            add([entry], None)
        elif isinstance(entry, dict):
            paths = entry.get("paths")
            if isinstance(paths, dict):  # Biome: {"name": "message" | {message, importNames}}
                for name, spec in paths.items():
                    if isinstance(spec, dict) and (spec.get("importNames") or spec.get("allowImportNames")):
                        continue
                    add([name], spec.get("message") if isinstance(spec, dict) else spec if isinstance(spec, str) else None)
            for p in _as_list(paths if isinstance(paths, list) else None):
                if isinstance(p, str):
                    add([p], None)
                elif isinstance(p, dict) and isinstance(p.get("name"), str) and not p.get("importNames"):
                    add([p["name"]], p.get("message"))
            for p in _as_list(entry.get("patterns")):
                if isinstance(p, str):
                    plain.append(p)
                elif isinstance(p, dict) and not (p.get("importNames") or p.get("importNamePattern") or p.get("regex")):
                    group = [g for g in _as_list(p.get("group")) if isinstance(g, str)]
                    if group:
                        add(group, p.get("message"))
            if isinstance(entry.get("name"), str) and not entry.get("importNames"):  # ESLint path object
                add([entry["name"]], entry.get("message"))
    if plain:
        add(plain, None)
    return out


class BiomeSource:
    name = "biome"
    languages = ("typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        configs = sorted(context.config_files.get("biome", []), key=lambda p: rel_file(repo_root, p))
        if not configs:
            return []
        ws = Workspace.of(repo_root, parsed_files, context)
        rules: list[IntendedRule] = []
        for config in configs:
            js, base = JsSource(_read(config)), rel_dir(repo_root, config)
            b = _Builder(self.name, rel_file(repo_root, config))
            for hit in js.find("noRestrictedImports"):
                value = js.value_or_none(hit.value_pos)
                if value in _OFF or not isinstance(value, dict) or value.get("level") in _OFF:
                    continue
                patterns = _block_scope(js, hit.obj_open, ("includes", "include"))
                scope = ws.scope(patterns, base)
                if scope is None:
                    continue
                for target, message, by_name in _restricted_imports([value.get("options") or {}], ws, _static_dir(patterns, base)):
                    b.add("forbidden", scope, target, message, js.line_of(hit.value_pos), cross_module_only=by_name)
            rules += b.rules
        return rules


def _element_pattern(pattern: str, mode: str) -> str | None:
    pattern = pattern.removeprefix("./")
    if not re.fullmatch(r"[\w./*-]+", pattern, re.ASCII) or ".." in pattern.split("/"):
        return None
    segments = pattern.split("/")
    if not all(segments) or segments.count("**") > 1 or any("**" in part and part != "**" for part in segments):
        return None
    regex = ""
    for index, part in enumerate(segments):
        if part == "**":
            regex += ".*" if index == len(segments) - 1 else "(?:[^/]+/)*"
        else:
            regex += re.escape(part).replace(r"\*", "[^/]*")
            if index < len(segments) - 1:
                regex += "/"
    return ("^" if mode == "full" else r"(?:^|/)") + regex + ("/" if mode == "folder" else "$")


def _element_types(settings: dict, ws: Workspace) -> dict[str, Selector]:
    """Resolve literal, unambiguous legacy element descriptors."""
    elements = settings.get("boundaries/elements")
    if not isinstance(elements, list) or any(key.startswith("boundaries/") and key != "boundaries/elements" for key in settings):
        return {}
    by_type: dict[str, list[Selector]] = {}
    for item in elements:
        if not isinstance(item, dict) or set(item) - {"type", "pattern", "mode", "capture"}:
            return {}
        kind, mode = item.get("type"), item.get("mode", "folder")
        patterns = _as_list(item.get("pattern"))
        if not isinstance(kind, str) or mode not in ("folder", "file", "full") or not patterns:
            return {}
        for pattern in patterns:
            regex = _element_pattern(pattern, mode) if isinstance(pattern, str) else None
            if regex is None:
                return {}
            by_type.setdefault(kind, []).append(Selector(path_regex=regex))
    selectors = {kind: Selector(any_of=tuple(patterns)) for kind, patterns in by_type.items()}
    if any(sum(selector.matches(file) for selector in selectors.values()) > 1 for file in ws.files):
        return {}  # overlapping descriptors need the plugin's classification order
    return selectors


def _element_type_rules(settings: dict, options: dict, ws: Workspace) -> list[tuple[str, Selector, Selector]]:
    default = options.get("default")
    policies = options.get("rules", [])
    if default not in ("allow", "disallow") or not isinstance(policies, list) or set(options) - {"default", "rules", "message"}:
        return []
    selectors = _element_types(settings, ws)
    overrides = {}
    for policy in policies:
        if not isinstance(policy, dict) or set(policy) - {"from", "allow", "disallow", "message"}:
            return []
        effects = [effect for effect in ("allow", "disallow") if effect in policy]
        if len(effects) != 1:
            return []
        effect = effects[0]
        froms, targets = _as_list(policy.get("from")), _as_list(policy[effect])
        if not froms or not all(isinstance(kind, str) and kind in selectors for kind in [*froms, *targets]):
            return []
        for source in froms:
            for target in targets:
                overrides[source, target] = effect
    return [
        (f"{source} must not import {target}", source_selector, target_selector)
        for source, source_selector in selectors.items()
        for target, target_selector in selectors.items()
        if source != target and overrides.get((source, target), default) == "disallow"
    ]


class EslintSource:
    name = "eslint"
    languages = ("typescript", "tsx")
    _IMPORTS = ("no-restricted-imports", "@typescript-eslint/no-restricted-imports")
    _PATHS = ("import/no-restricted-paths", "import-x/no-restricted-paths")
    _ELEMENT_TYPES = "boundaries/element-types"

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        configs = list(context.config_files.get("eslint", []))
        configs += [p for p in context.config_files.get("package_json", []) if "eslintConfig" in _read(p)]
        configs = sorted(set(configs), key=lambda p: rel_file(repo_root, p))
        if not configs:
            return []
        ws = Workspace.of(repo_root, parsed_files, context)
        rules: list[IntendedRule] = []
        for config in configs:
            text = _read(config)
            if not any(k in text for k in ("no-restricted-imports", "no-restricted-paths", self._ELEMENT_TYPES)):
                continue
            js, base = JsSource(text), rel_dir(repo_root, config)
            b = _Builder(self.name, rel_file(repo_root, config))
            element_hits = js.find(self._ELEMENT_TYPES)
            simple_element_scope = (
                len(configs) == len(element_hits) == 1
                and not base
                and not (repo_root / ".eslintignore").exists()
                and not js.find("ignores", "ignorePatterns", "excludedFiles", "extends")
                and "..." not in text
            )
            for hit in js.find(*self._IMPORTS, *self._PATHS, self._ELEMENT_TYPES):
                value = js.value_or_none(hit.value_pos)
                if not isinstance(value, list) or not value or value[0] in _OFF:
                    continue
                patterns = _block_scope(js, hit.obj_open, ("files",))
                scope = ws.scope(patterns, base)
                if scope is None:
                    continue
                line = js.line_of(hit.value_pos)
                if hit.name in self._IMPORTS:
                    for target, message, by_name in _restricted_imports(value[1:], ws, _static_dir(patterns, base)):
                        b.add("forbidden", scope, target, message, line, cross_module_only=by_name)
                    continue
                options = value[1] if len(value) > 1 and isinstance(value[1], dict) else {}
                if hit.name == self._ELEMENT_TYPES:
                    if not simple_element_scope or any(pattern.startswith("!") for pattern in patterns or []):
                        continue
                    for block in js.enclosing_objects(hit.obj_open):
                        settings_pos = js.keys_of(block).get("settings")
                        if settings_pos is None:
                            continue
                        settings = js.value_or_none(settings_pos)
                        if isinstance(settings, dict):
                            for message, source, target in _element_type_rules(settings, options, ws):
                                b.add("forbidden", _both(source, scope), target, message, line)
                        break
                    continue
                zone_base = base
                if isinstance(options.get("basePath"), str):
                    zone_base = "/".join(p for p in (base, options["basePath"].removeprefix("./").strip("/")) if p and p != ".")
                for zone in _as_list(options.get("zones")):
                    if not isinstance(zone, dict):
                        continue
                    targets = [s for t in _as_list(zone.get("target")) if isinstance(t, str) and (s := ws.file_glob(t, zone_base))]
                    froms = [f for f in _as_list(zone.get("from")) if isinstance(f, str)]
                    from_sels = [s for f in froms if (s := ws.file_glob(f, zone_base))]
                    if not targets or not from_sels:
                        continue
                    excepts = [
                        s for f in froms for e in _as_list(zone.get("except"))
                        if isinstance(e, str) and (s := ws.file_glob(e, f"{zone_base}/{f.removeprefix('./')}".strip("/")))
                    ]
                    source = targets[0] if len(targets) == 1 else Selector(any_of=tuple(targets))
                    target = from_sels[0] if len(from_sels) == 1 else Selector(any_of=tuple(from_sels))
                    if excepts:
                        target = Selector(any_of=(target,), not_any=tuple(excepts))
                    message = zone.get("message") or f"{', '.join(_as_list(zone.get('target')))} must not import {', '.join(froms)}"
                    b.add("forbidden", _both(source, scope), target, str(message), line)
            rules += b.rules
        return rules


class DependencyCruiserSource:
    name = "dependency-cruiser"
    languages = ("typescript", "tsx")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    @staticmethod
    def _paths(spec: object, base: str) -> list[str] | None:
        """Regexes of a `path`/`pathNot`; None when they use group back-references."""
        out = []
        for p in _as_list(spec):
            if not isinstance(p, str):
                return None
            if re.search(r"\$\d", p):
                return None
            if base and p.startswith("^"):
                p = "^" + re.escape(base + "/") + p[1:]
            out.append(p)
        return out

    def _side(self, spec: object, base: str) -> Selector | None:
        if not isinstance(spec, dict):
            return Selector()
        paths, nots = self._paths(spec.get("path"), base), self._paths(spec.get("pathNot"), base)
        if paths is None or nots is None:
            return None
        pos = tuple(Selector(path_regex=p) for p in paths)
        sel = Selector() if not pos else pos[0] if len(pos) == 1 else Selector(any_of=pos)
        if nots:
            sel = Selector(any_of=(sel,), not_any=tuple(Selector(path_regex=p) for p in nots))
        return sel

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        configs = sorted(context.config_files.get("dependency_cruiser", []), key=lambda p: rel_file(repo_root, p))
        if not configs:
            return []
        ws = Workspace.of(repo_root, parsed_files, context)
        rules: list[IntendedRule] = []
        for config in configs:
            js, base = JsSource(_read(config)), rel_dir(repo_root, config)
            b = _Builder(self.name, rel_file(repo_root, config))
            for hit in js.find("forbidden", "allowed"):
                if len(js.enclosing_objects(hit.obj_open)) > 1:  # only the top-level rule lists
                    continue
                for rule, position in js.list_items(hit.value_pos):
                    if not isinstance(rule, dict) or rule.get("severity") in _OFF:
                        continue
                    to = rule.get("to")
                    if not isinstance(to, dict) or "path" not in to:
                        continue  # circular / orphan / npm-only rules are not path boundaries
                    source, target = self._side(rule.get("from"), base), self._side(to, base)
                    if source is None or target is None or not ws._exists(target):
                        continue
                    label = rule.get("name") or ("allowed" if hit.name == "allowed" else "forbidden")
                    message = str(rule.get("comment") or label)
                    if hit.name == "forbidden":
                        b.add("forbidden", source, target, message, js.line_of(position), name=f"{label}")
                    else:
                        b.add("allowed", source, target, message, js.line_of(position), enforced=False, name=f"{label}")
            rules += b.rules
        return rules


class NxSource:
    name = "nx"
    languages = ("typescript", "tsx")
    _RULES = ("@nx/enforce-module-boundaries", "@nrwl/nx/enforce-module-boundaries")

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    @staticmethod
    def _projects(repo_root: Path, context: IntendedContext) -> list[tuple[str, str, list[str]]]:
        """(name, folder, tags) of every Nx project (`project.json`, or `package.json#nx.tags`)."""
        out: dict[str, tuple[str, str, list[str]]] = {}
        for manifest in context.config_files.get("nx_project", []):
            data = _read_jsonc(manifest)
            folder = rel_dir(repo_root, manifest)
            tags = [t for t in data.get("tags") or [] if isinstance(t, str)]
            out[folder] = (str(data.get("name") or folder), folder, tags)
        for manifest in context.config_files.get("package_json", []):
            data = _read_jsonc(manifest)
            folder = rel_dir(repo_root, manifest)
            nx = data.get("nx")
            if folder and folder not in out and isinstance(nx, dict) and isinstance(nx.get("tags"), list):
                out[folder] = (str(data.get("name") or folder), folder, [t for t in nx["tags"] if isinstance(t, str)])
        return [out[k] for k in sorted(out)]

    @staticmethod
    def _tag_matches(pattern: str, tag: str) -> bool:
        if len(pattern) > 1 and pattern.startswith("/") and pattern.endswith("/"):
            try:
                return re.search(pattern[1:-1], tag) is not None
            except re.error:
                return False
        return fnmatchcase(tag, pattern)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        configs = list(context.config_files.get("eslint", []))
        configs += [p for p in context.config_files.get("package_json", []) if "eslintConfig" in _read(p)]
        configs = sorted(set(configs), key=lambda p: rel_file(repo_root, p))
        projects = self._projects(repo_root, context)
        if not configs or not projects:
            return []
        ws = Workspace.of(repo_root, parsed_files, context)
        folders = {folder: Selector(path_glob=f"{folder}/*" if folder else "*") for _, folder, _ in projects}
        in_no_project = Selector(not_any=tuple(folders.values()))
        rules: list[IntendedRule] = []
        for config in configs:
            text = _read(config)
            if "enforce-module-boundaries" not in text:
                continue
            js = JsSource(text)
            b = _Builder(self.name, rel_file(repo_root, config))
            for hit in js.find(*self._RULES):
                value = js.value_or_none(hit.value_pos)
                if not isinstance(value, list) or not value or value[0] in _OFF or len(value) < 2:
                    continue
                line = js.line_of(hit.value_pos)
                for dc in _as_list(value[1].get("depConstraints") if isinstance(value[1], dict) else None):
                    if not isinstance(dc, dict) or not isinstance(dc.get("sourceTag"), str):
                        continue
                    source_tag = dc["sourceTag"]
                    sources = [p for p in projects if any(self._tag_matches(source_tag, t) for t in p[2])]
                    only = [t for t in _as_list(dc.get("onlyDependOnLibsWithTags")) if isinstance(t, str)]
                    never = [t for t in _as_list(dc.get("notDependOnLibsWithTags")) if isinstance(t, str)]
                    for name, folder, _ in sources:
                        source = folders[folder]
                        if not ws._exists(source):
                            continue
                        if only and "*" not in only:
                            allowed = tuple(
                                folders[f] for _, f, tags in projects
                                if f != folder and any(self._tag_matches(o, t) for o in only for t in tags)
                            )
                            b.add("only_depends_on", source, Selector(), f"{name} ({source_tag}) may only depend on "
                                  f"projects tagged {', '.join(only)}", line, exceptions=(*allowed, in_no_project))
                        banned = tuple(
                            folders[f] for _, f, tags in projects
                            if f != folder and any(self._tag_matches(n, t) for n in never for t in tags)
                        )
                        if banned:
                            b.add("forbidden", source, banned[0] if len(banned) == 1 else Selector(any_of=banned),
                                  f"{name} ({source_tag}) must not depend on projects tagged {', '.join(never)}", line)
            rules += b.rules
        return rules
