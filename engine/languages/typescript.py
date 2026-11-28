"""TypeScript, TSX and JavaScript: relative, aliased and workspace imports, workspace modules."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from tree_sitter import Node

from engine.languages.base import MIN_BUILD_ROOTS, ResolvedImport, nearest_root

from engine.core.code import (
    ClassInfo, MethodInfo, ParsedFile, SourceFile, _collect_identifiers, _count_non_blank_loc,
    _get_cached_parser, _node_text, compute_lcom, cyclomatic_complexity,
)
from engine.languages.conventions import infer_layer, infer_module

TS_LANGUAGES = ("typescript", "tsx", "javascript")
_JS_EXCLUDED_SUFFIXES = (".spec.js", ".spec.jsx", ".test.js", ".test.jsx", ".min.mjs", ".min.cjs", ".bundle.js")


class TsResolver:
    def __init__(self, parsed_files: list[ParsedFile]) -> None:
        self.index = _build_ts_index(parsed_files)
        self.ws = build_ts_workspace(parsed_files)

    def resolve(self, pf: ParsedFile) -> list[ResolvedImport]:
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
        return infer_module(rel_path, language)

    def layer_of(self, rel_path: str, language: str) -> str:
        return infer_layer(rel_path, "typescript" if language == "javascript" else language)

    def assign_modules(self, files: list[SourceFile], roots: set[str]) -> list[SourceFile]:
        """Every non-root directory holding a `package.json` is a workspace package (cal.com's apps/*, packages/*)."""
        ts_roots = {r for r in roots if r}
        used = {root for f in files if (root := nearest_root(f.rel_path, ts_roots)) is not None}
        if len(used) < MIN_BUILD_ROOTS:
            return files
        out = []
        for f in files:
            root = nearest_root(f.rel_path, ts_roots)
            if root:
                module = f"web:{root}"
                f = replace(f, module=module) if module != f.module else f
            out.append(f)
        return out

    def parse(self, sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
        return _parse_typescript(sf, raw, text)

    def resolver(self, parsed_files: list[ParsedFile]) -> TsResolver:
        return TsResolver(parsed_files)


# --- Import resolution: relative paths, tsconfig aliases, workspace packages ----------------

def _build_ts_index(parsed_files: list[ParsedFile]) -> dict[str, str]:
    """Build normalized path (without extension and /index) -> rel_path index for TS/TSX files."""
    index: dict[str, str] = {}
    for pf in parsed_files:
        if pf.source.language not in ("typescript", "tsx", "javascript"):
            continue
        rel = pf.source.rel_path
        p = PurePosixPath(rel)
        no_ext = rel[: -len(p.suffix)]
        index[rel] = rel
        index[no_ext] = rel
        if p.stem == "index":
            parent = p.parent.as_posix()
            if parent != ".":
                index[parent] = rel
    return index

def _lookup_ts_file(candidate: str, ts_index: dict[str, str]) -> str | None:
    exact = ts_index.get(candidate)
    if exact is not None:
        return exact
    if candidate.endswith(".js"):
        stem = candidate.removesuffix(".js")
        return ts_index.get(f"{stem}.ts") or ts_index.get(f"{stem}.tsx")
    return None


def _resolve_ts_import(source_rel: str, spec: str, ts_index: dict[str, str]) -> str | None:
    """Resolve relative or aliased TS/TSX import specifier to a repo-relative file path."""
    if spec.startswith("."):
        parent = PurePosixPath(source_rel).parent
        # Normalize .. segments manually on POSIX path
        parts = list(parent.parts) + list(PurePosixPath(spec).parts)
        norm: list[str] = []
        for part in parts:
            if part in ("", "."):
                continue
            if part == "..":
                if norm:
                    norm.pop()
            else:
                norm.append(part)
        candidate = "/".join(norm)
        return _lookup_ts_file(candidate, ts_index)

    # Common aliases: app/..., @/..., src/...
    for prefix, replacement in (
        ("app/", "src/main/webapp/app/"),
        ("@/", "src/"),
    ):
        if spec.startswith(prefix):
            candidate = replacement + spec[len(prefix) :]
            if hit := _lookup_ts_file(candidate, ts_index):
                return hit
    return _lookup_ts_file(spec, ts_index)

def _read_jsonc(path: Path) -> dict:
    """tsconfig/package.json reader tolerant of // and /* */ comments and trailing commas."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}

@dataclass
class TsWorkspace:
    """Workspace package names and tsconfig path aliases discovered next to the parsed files (#15)."""

    packages: dict[str, str] = field(default_factory=dict)  # "@calcom/lib" -> "packages/lib"
    aliases: dict[str, list[tuple[str, list[str]]]] = field(default_factory=dict)  # root -> [(prefix, [targets])]
    roots: list[str] = field(default_factory=list)  # package/config roots, longest first

def build_ts_workspace(parsed_files: list[ParsedFile]) -> TsWorkspace:
    ws = TsWorkspace()
    ts_files = [pf for pf in parsed_files if pf.source.language in ("typescript", "tsx", "javascript")]
    if not ts_files:
        return ws
    first = ts_files[0].source
    repo_root = Path(str(first.abs_path)[: -len(first.rel_path)])
    seen: set[str] = set()
    for pf in ts_files:
        parts = pf.source.rel_path.split("/")[:-1]
        for i in range(len(parts), -1, -1):
            rel_dir = "/".join(parts[:i])
            if rel_dir in seen:
                break
            seen.add(rel_dir)
            directory = repo_root / rel_dir if rel_dir else repo_root
            pkg = directory / "package.json"
            tsconfig = directory / "tsconfig.json"
            if pkg.is_file() or tsconfig.is_file():
                ws.roots.append(rel_dir)
            if pkg.is_file():
                name = _read_jsonc(pkg).get("name")
                if isinstance(name, str) and name and rel_dir:
                    ws.packages.setdefault(name, rel_dir)
            if tsconfig.is_file():
                options = _read_jsonc(tsconfig).get("compilerOptions")
                if not isinstance(options, dict):
                    continue
                base = str(options.get("baseUrl") or ".")
                paths = options.get("paths")
                if not isinstance(paths, dict):
                    continue
                entries = []
                for alias, targets in sorted(paths.items()):
                    if not isinstance(targets, list):
                        continue
                    prefix = alias[:-1] if alias.endswith("*") else alias
                    resolved = []
                    for target in targets:
                        if not isinstance(target, str):
                            continue
                        target = target[:-1] if target.endswith("*") else target
                        joined = PurePosixPath(rel_dir or ".", base, target).as_posix()
                        resolved.append(_normalise(joined))
                    if prefix and resolved:
                        entries.append((prefix, resolved))
                if entries:
                    ws.aliases[rel_dir] = sorted(entries, key=lambda e: -len(e[0]))
    ws.roots.sort(key=lambda r: -len(r))
    return ws

def _normalise(path: str) -> str:
    norm: list[str] = []
    for part in PurePosixPath(path).parts:
        if part in ("", "."):
            continue
        if part == "..":
            if norm:
                norm.pop()
        else:
            norm.append(part)
    return "/".join(norm)

def _lookup(candidate: str, ts_index: dict[str, str]) -> str | None:
    candidate = _normalise(candidate).rstrip("/")
    for c in (candidate, f"{candidate}/index", f"{candidate}/src/index", f"src/{candidate}" if candidate else ""):
        if c and (hit := _lookup_ts_file(c, ts_index)):
            return hit
    return None

def resolve_ts_workspace_import(source_rel: str, spec: str, ts_index: dict[str, str], ws: TsWorkspace) -> str | None:
    """Resolve tsconfig path aliases from nearest config outwards, then workspace package imports."""
    for root in ws.roots:
        if root and not source_rel.startswith(root + "/"):
            continue
        for prefix, targets in ws.aliases.get(root, []):
            if spec == prefix.rstrip("/") or spec.startswith(prefix):
                rest = spec[len(prefix):] if spec.startswith(prefix) else ""
                for target in targets:
                    hit = _lookup(f"{target}/{rest}" if rest else target, ts_index)
                    if hit:
                        return hit
    best = None
    for name, directory in ws.packages.items():
        if spec == name or spec.startswith(name + "/"):
            if best is None or len(name) > len(best[0]):
                best = (name, directory)
    if best:
        rest = spec[len(best[0]):].lstrip("/")
        directory = best[1]
        for candidate in ((f"{directory}/{rest}", f"{directory}/src/{rest}") if rest else (directory, f"{directory}/src")):
            hit = _lookup(candidate, ts_index)
            if hit:
                return hit
    return None


# --- Parser (tree-sitter) -------------------------------------------------------------------

def _type_only_statement(node: Node) -> bool:
    """`import type ...`, `export type ... from`, or named imports that are all `type X`: erased at compile time."""
    if any(child.type == "type" for child in node.children):
        return True
    clause = next((c for c in node.named_children if c.type in ("import_clause", "export_clause")), None)
    if clause is None:
        return False                    # `import './side-effect'`, `export * from`: runtime
    if clause.type == "export_clause":
        specifiers = [c for c in clause.named_children if c.type == "export_specifier"]
    else:
        if any(c.type != "named_imports" for c in clause.named_children):
            return False                # a default or namespace import is a value
        specifiers = [s for c in clause.named_children for s in c.named_children if s.type == "import_specifier"]
    return bool(specifiers) and all(any(t.type == "type" for t in s.children) for s in specifiers)


def _strip_quotes(s: str) -> str:
    return s.strip().strip("'\"`")

def _parse_typescript(sf: SourceFile, raw_bytes: bytes, text: str) -> ParsedFile:
    parser = _get_cached_parser(sf.language)
    tree = parser.parse(raw_bytes)
    root = tree.root_node

    # Collect imports independently of the class/method walk, including calls inside method bodies.
    import_lines: dict[str, int] = {}
    runtime: set[str] = set()  # specs imported at least once for their values, not only their types
    pending = [root]
    while pending:
        node = pending.pop()
        source = None
        typed = False
        if node.type in ("import_statement", "export_statement"):
            source = node.child_by_field_name("source")
            typed = _type_only_statement(node)
        elif node.type == "call_expression":
            fn = node.child_by_field_name("function")
            arguments = node.child_by_field_name("arguments")
            if fn is not None and arguments is not None and (
                fn.type == "import" or (fn.type == "identifier" and _node_text(fn, raw_bytes) == "require")
            ):
                source = next((arg for arg in arguments.named_children if arg.type != "comment"), None)
        if source is not None and source.type == "string":
            spec = _strip_quotes(_node_text(source, raw_bytes))
            if spec and not typed and spec not in runtime:
                runtime.add(spec)
                import_lines[spec] = node.start_point[0] + 1   # the line a runtime import of it is on
            elif spec:
                import_lines.setdefault(spec, node.start_point[0] + 1)
        pending.extend(reversed(node.named_children))

    classes: list[ClassInfo] = []
    all_methods: list[MethodInfo] = []

    def add_method(name: str, node: Node, body: Node | None, owner: ClassInfo | None) -> None:
        refs: set[str] = set()
        if body is not None:
            _collect_identifiers(body, raw_bytes, refs)
        minfo = MethodInfo(
            class_name=owner.name if owner else None,
            method_name=name,
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            loc=_count_non_blank_loc(_node_text(node, raw_bytes)),
            referenced_fields=refs,
            complexity=cyclomatic_complexity(body, raw_bytes),
        )
        all_methods.append(minfo)
        if owner is not None:
            owner.methods.append(minfo)

    def walk(node: Node, current_class: ClassInfo | None = None, class_binding: str | None = None) -> None:
        ntype = node.type

        if ntype in ("class", "class_declaration", "abstract_class_declaration"):
            name_node = node.child_by_field_name("name")
            cname = (_node_text(name_node, raw_bytes) if name_node else class_binding) or "AnonymousClass"
            start_l = node.start_point[0] + 1
            end_l = node.end_point[0] + 1
            cls = ClassInfo(
                name=cname,
                start_line=start_l,
                end_line=end_l,
                loc=_count_non_blank_loc(_node_text(node, raw_bytes)),
            )
            classes.append(cls)
            body = node.child_by_field_name("body")
            if body is not None:
                for child in body.children:
                    walk(child, cls)
            cls.lcom = compute_lcom(cls.fields, cls.methods)
            return

        if ntype in ("public_field_definition", "field_definition") and current_class is not None:
            name_node = node.child_by_field_name("name") or node.child_by_field_name("property")
            value = node.child_by_field_name("value")
            if name_node is not None:
                if value is not None and value.type in ("arrow_function", "function_expression"):
                    add_method(_node_text(name_node, raw_bytes), node, value.child_by_field_name("body"), current_class)
                elif not any(child.type == "static" for child in node.children):
                    current_class.fields.add(_node_text(name_node, raw_bytes))
            return  # never descend into the type annotation: inline object types are not fields (#22)

        if ntype == "property_signature" and current_class is not None and node.parent is not None and node.parent.type == "class_body":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                current_class.fields.add(_node_text(name_node, raw_bytes))
            return

        if ntype == "variable_declarator" and current_class is None:
            value = node.child_by_field_name("value")
            name_node = node.child_by_field_name("name")
            if value is not None and name_node is not None:
                name = _node_text(name_node, raw_bytes)
                if value.type in ("arrow_function", "function_expression", "generator_function"):
                    add_method(name, node, value.child_by_field_name("body"), None)
                elif value.type == "class":
                    walk(value, class_binding=name)
            return

        if ntype in ("method_definition", "function_declaration"):
            name_node = node.child_by_field_name("name")
            mname = _node_text(name_node, raw_bytes) if name_node else "<anonymous>"
            if mname == "constructor" and current_class is not None:
                # Angular/TS parameter properties (`constructor(private api: Api)`) are instance fields (#22).
                params = node.child_by_field_name("parameters")
                for param in params.children if params is not None else []:
                    if param.type in ("required_parameter", "optional_parameter") and any(
                        c.type in ("accessibility_modifier", "readonly") or _node_text(c, raw_bytes) == "readonly"
                        for c in param.children
                    ):
                        pattern = param.child_by_field_name("pattern")
                        if pattern is not None:
                            current_class.fields.add(_node_text(pattern, raw_bytes))
            start_l = node.start_point[0] + 1
            end_l = node.end_point[0] + 1
            mloc = _count_non_blank_loc(_node_text(node, raw_bytes))
            refs: set[str] = set()
            body = node.child_by_field_name("body")
            if body is not None:
                _collect_identifiers(body, raw_bytes, refs)
            minfo = MethodInfo(
                class_name=current_class.name if current_class else None,
                method_name=mname,
                start_line=start_l,
                end_line=end_l,
                loc=mloc,
                referenced_fields=refs,
                complexity=cyclomatic_complexity(body, raw_bytes),
            )
            all_methods.append(minfo)
            if current_class is not None:
                current_class.methods.append(minfo)
            return

        for child in node.children:
            walk(child, current_class)

    walk(root)

    file_lcom = max((c.lcom for c in classes), default=0.0)
    return ParsedFile(
        source=sf,
        package_name=None,
        imports=list(import_lines),
        import_lines=import_lines,
        classes=classes,
        methods=all_methods,
        loc=_count_non_blank_loc(text),
        total_lines=len(text.splitlines()) or 1,
        lcom=file_lcom,
        type_only_lines=frozenset(line for spec, line in import_lines.items() if spec not in runtime),
    )
