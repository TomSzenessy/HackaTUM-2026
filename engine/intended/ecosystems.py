"""Declared boundaries of further ecosystems.

- `ImportLinterSource` (Python): import-linter contracts `forbidden`, `layers` (with `containers`)
  and `independence`, from `.importlinter`, `setup.cfg` or `pyproject.toml`
- `TachSource` (Python): `tach.toml` modules and their `depends_on`
- `GoInternalSource` (Go): a package below `.../x/internal/` may only be imported from within
  `.../x/`. The compiler enforces it, so the rule is documented in the intended graph only.

Module names resolve through the Python plugin's index (a module file or a package folder);
names with wildcards are skipped.
"""

from __future__ import annotations

import configparser
from pathlib import Path

from engine.intended.model import IntendedContext, IntendedRule, Selector
from engine.intended.workspace import rel_file
from engine.core.code import ParsedFile

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _toml(path: Path) -> dict:
    if tomllib is None:
        return {}
    try:
        return tomllib.loads(_read(path))
    except Exception:  # noqa: BLE001 - an unreadable file declares nothing
        return {}


class _PythonModules:
    """Dotted module name -> selector over its file or package folder."""

    def __init__(self, parsed_files: list[ParsedFile]) -> None:
        from engine.languages import plugin_for

        self.index = plugin_for("python").resolver(parsed_files).index if any(
            pf.source.language == "python" for pf in parsed_files
        ) else {}

    def selector(self, name: str) -> Selector | None:
        name = name.strip()
        if not name or "*" in name or name not in self.index:
            return None
        rel = self.index[name]
        if rel.endswith("__init__.py"):
            folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
            return Selector(path_glob=f"{folder}/*" if folder else "*")
        return Selector(path_glob=rel)

    def union(self, names: list[str]) -> Selector | None:
        sels = [s for n in names if (s := self.selector(n)) is not None]
        if not sels:
            return None
        return sels[0] if len(sels) == 1 else Selector(any_of=tuple(dict.fromkeys(sels)))


def _lines(value: object) -> list[str]:
    """import-linter list values: a list (TOML) or newline/comma-separated text (INI)."""
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [v.strip() for v in value.replace(",", "\n").splitlines() if v.strip()]
    return []


def _rule(provider: str, rel: str, name: str, kind: str, source: Selector, target: Selector, message: str, *,
          exceptions: tuple[Selector, ...] = (), enforced: bool = True) -> IntendedRule:
    return IntendedRule(
        name=f"{provider}:{rel}#{name}",
        kind=kind,  # type: ignore[arg-type]
        source=source,
        target=target,
        message=f"{provider}:{rel}: {message}",
        declared=True,
        provider=provider,
        file=rel,
        enforced=enforced,
        exceptions=exceptions,
    )


class ImportLinterSource:
    name = "import-linter"
    languages = ("python",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    @staticmethod
    def _contracts(path: Path) -> list[tuple[str, dict]]:
        if path.name == "pyproject.toml":
            tool = _toml(path).get("tool", {}).get("importlinter", {})
            out = []
            for i, contract in enumerate(tool.get("contracts", []) or [], start=1):
                if isinstance(contract, dict):
                    out.append((str(contract.get("id") or contract.get("name") or i), contract))
            return out
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(_read(path))
        except configparser.Error:
            return []
        return [
            (section.split(":", 2)[2], dict(parser[section]))
            for section in parser.sections()
            if section.startswith("importlinter:contract:")
        ]

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        files = context.config_files.get("importlinter", []) + context.config_files.get("setup_cfg", [])
        files += [p for p in context.config_files.get("pyproject", []) if "importlinter" in _read(p)]
        if not files:
            return []
        modules = _PythonModules(parsed_files)
        rules: list[IntendedRule] = []
        for path in sorted(files, key=lambda p: rel_file(repo_root, p)):
            rel = rel_file(repo_root, path)
            for cid, c in self._contracts(path):
                kind = str(c.get("type", "")).strip()
                title = str(c.get("name") or cid)
                if kind == "forbidden":
                    source, target = modules.union(_lines(c.get("source_modules"))), modules.union(_lines(c.get("forbidden_modules")))
                    if source and target:
                        rules.append(_rule(self.name, rel, cid, "forbidden", source, target, title))
                elif kind == "independence":
                    names = _lines(c.get("modules"))
                    for a in names:
                        for b in names:
                            sa, sb = modules.selector(a), modules.selector(b)
                            if a != b and sa and sb:
                                rules.append(_rule(self.name, rel, f"{cid}:{a}->{b}", "forbidden", sa, sb, f"{title}: {a} must not import {b}"))
                elif kind == "layers":
                    containers = _lines(c.get("containers")) or [""]
                    layers = _lines(c.get("layers"))
                    for container in containers:
                        full = [[f"{container}.{n.strip()}" if container else n.strip() for n in layer.replace(":", "|").split("|")]
                                for layer in layers]
                        for hi, upper in enumerate(full):
                            for lower in full[hi + 1 :]:
                                su, sl = modules.union(upper), modules.union(lower)
                                if su and sl:
                                    rules.append(_rule(self.name, rel, f"{cid}:{'|'.join(lower)}->{'|'.join(upper)}", "forbidden",
                                                       sl, su, f"{title}: {', '.join(lower)} is below {', '.join(upper)}"))
        return rules


class TachSource:
    name = "tach"
    languages = ("python",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return True

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        configs = sorted(context.config_files.get("tach", []), key=lambda p: rel_file(repo_root, p))
        if not configs:
            return []
        modules = _PythonModules(parsed_files)
        rules: list[IntendedRule] = []
        for path in configs:
            rel = rel_file(repo_root, path)
            declared = [m for m in _toml(path).get("modules", []) or [] if isinstance(m, dict) and isinstance(m.get("path"), str)]
            sels = {m["path"]: s for m in declared if (s := modules.selector(m["path"])) is not None}
            outside = Selector(not_any=tuple(sels.values()))
            for m in declared:
                if m["path"] not in sels or "depends_on" not in m:
                    continue
                deps = [d if isinstance(d, str) else d.get("path") for d in m.get("depends_on") or []]
                allowed = tuple(sels[d] for d in deps if isinstance(d, str) and d in sels)
                rules.append(_rule(self.name, rel, m["path"], "only_depends_on", sels[m["path"]], Selector(),
                                   f"{m['path']} may only depend on {', '.join(d for d in deps if isinstance(d, str)) or 'nothing'}",
                                   exceptions=(*allowed, outside)))
        return rules


class GoInternalSource:
    name = "go-internal"
    languages = ("go",)

    def applies(self, repo_root: Path, parsed_files: list[ParsedFile]) -> bool:
        return any(pf.source.language == "go" for pf in parsed_files)

    def extract(self, repo_root: Path, parsed_files: list[ParsedFile], context: IntendedContext) -> list[IntendedRule]:
        parents: set[str] = set()
        for pf in parsed_files:
            if pf.source.language != "go":
                continue
            parts = pf.source.rel_path.split("/")[:-1]
            for i, part in enumerate(parts):
                if part == "internal":
                    parents.add("/".join(parts[:i]))
        rules = []
        for parent in sorted(parents):
            if not parent:
                continue  # internal/ at the module root is open to the whole module
            target = Selector(path_glob=f"{parent}/internal/*")
            rules.append(_rule(self.name, "go", parent, "only_accessed_by", Selector(), target,
                               f"{parent}/internal may only be imported from within {parent}",
                               exceptions=(Selector(path_glob=f"{parent}/*"),), enforced=False))
        return rules
