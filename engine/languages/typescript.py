"""TypeScript, TSX and JavaScript: relative, aliased and workspace imports, workspace modules."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from engine.languages.base import ResolvedImport

if TYPE_CHECKING:
    from engine.filters import SourceFile
    from engine.parser import ParsedFile

MIN_BUILD_ROOTS = 3
TS_LANGUAGES = ("typescript", "tsx", "javascript")
_JS_EXCLUDED_SUFFIXES = (".spec.js", ".spec.jsx", ".test.js", ".test.jsx", ".min.mjs", ".min.cjs", ".bundle.js")


def _nearest_root(rel_path: str, roots: set[str]) -> str | None:
    parts = rel_path.split("/")[:-1]
    for i in range(len(parts), -1, -1):
        candidate = "/".join(parts[:i])
        if candidate in roots:
            return candidate
    return None


class TsResolver:
    def __init__(self, parsed_files: list[ParsedFile]) -> None:
        from engine.graph import _build_ts_index, build_ts_workspace

        self.index = _build_ts_index(parsed_files)
        self.ws = build_ts_workspace(parsed_files)

    def resolve(self, pf: ParsedFile) -> list[ResolvedImport]:
        from engine.graph import _resolve_ts_import, resolve_ts_workspace_import

        src = pf.source.rel_path
        out: list[ResolvedImport] = []
        for imp in pf.imports:
            resolved = _resolve_ts_import(src, imp, self.index) or resolve_ts_workspace_import(src, imp, self.index, self.ws)
            internal = (
                imp.startswith(".") or imp.startswith("app/") or imp.startswith("@/")
                or any(imp == n or imp.startswith(n + "/") for n in self.ws.packages)
                or any(imp.startswith(p) for entries in self.ws.aliases.values() for p, _ in entries)
            )
            out.append(ResolvedImport([resolved] if resolved else [], pf.import_lines.get(imp, 1), internal))
        return out


class TypeScriptPlugin:
    name = "typescript"
    languages = TS_LANGUAGES
    extensions = {".ts": "typescript", ".tsx": "tsx", ".js": "javascript", ".jsx": "javascript",
                  ".mjs": "javascript", ".cjs": "javascript"}
    coverage_key = "typescript"
    build_markers = ("package.json",)

    def is_excluded(self, rel_path: str, filename: str) -> bool:
        return filename.endswith(_JS_EXCLUDED_SUFFIXES)

    def module_of(self, rel_path: str, language: str) -> str:
        from engine.filters import infer_module

        return infer_module(rel_path, language)

    def layer_of(self, rel_path: str, language: str) -> str:
        from engine.filters import infer_layer

        return infer_layer(rel_path, "typescript" if language == "javascript" else language)

    def assign_modules(self, files: list[SourceFile], roots: set[str]) -> list[SourceFile]:
        """Every non-root directory holding a `package.json` is a workspace package (cal.com's apps/*, packages/*)."""
        ts_roots = {r for r in roots if r}
        used = {root for f in files if (root := _nearest_root(f.rel_path, ts_roots)) is not None}
        if len(used) < MIN_BUILD_ROOTS:
            return files
        out = []
        for f in files:
            root = _nearest_root(f.rel_path, ts_roots)
            if root:
                module = f"web:{root}"
                f = replace(f, module=module) if module != f.module else f
            out.append(f)
        return out

    def parse(self, sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
        from engine.parser import _parse_typescript

        return _parse_typescript(sf, raw, text)

    def resolver(self, parsed_files: list[ParsedFile]) -> TsResolver:
        return TsResolver(parsed_files)
