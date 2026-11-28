"""C and C++ as one family: headers, includes, classes and modules (formerly two generic specs).

What the generic plugin got wrong for this family, and what this plugin does instead:

- A `.h` file is C or C++; the extension cannot tell. The content decides (namespaces, classes,
  templates, `::`), so C++ headers are parsed with the C++ grammar and carry the language `cpp`.
- C and C++ files include each other's headers. One resolver indexes both languages, and one module
  scheme (`cc:`) keeps a folder one module whatever mix of `.c` and `.cc` it holds.
- Includes are resolved the way the compiler does: the including file's folder (for `"..."`), the include
  directories the build declares (`compile_commands.json`, CMake `include_directories` /
  `target_include_directories`, Bazel `includes`), the usual roots (`include/`, `src/`), and last the
  shortest path ending in the written one. `<...>` includes count only when they resolve into the repository.
- Methods defined outside their class (`void Foo::bar() {}`) are attached to `Foo` across files (`link`), so
  class size, cohesion (LCOM) and complexity describe the whole class.
- A C file has no classes; its file-scope variables and functions form one unit named after the file, so
  cohesion and size are measured per translation unit.
- Vendored code (`third_party/`, `deps/`, `external/`), test files (`*_test.cc`, `*-test.cc`) and generated
  files (`*.pb.cc`, `lex.yy.c`) are not the project's architecture.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from pathlib import PurePosixPath

from tree_sitter import Node

from engine.core.code import (
    ClassInfo,
    MethodInfo,
    ParsedFile,
    SourceFile,
    _count_non_blank_loc,
    _get_cached_parser,
    compute_lcom,
)
from engine.languages.base import ResolvedImport
from engine.languages.cbuild import IncludePaths, include_paths
from engine.languages.generic import (
    _COMMON_DECISIONS,
    GenericPlugin,
    LanguageSpec,
    _all,
    _first,
    text_of,
)

C_EXTENSIONS = {".c": "c", ".h": "c"}
CPP_EXTENSIONS = {
    ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".c++": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
    ".h++": "cpp", ".ipp": "cpp", ".tpp": "cpp", ".inl": "cpp",
}
BUILD_MARKERS = ("CMakeLists.txt", "meson.build", "BUILD.bazel", "BUILD", "Makefile.am")
_DECISIONS = _COMMON_DECISIONS | {"for_range_loop", "catch_clause", "case_statement"}
_CLASS_TYPES = ("class_specifier", "struct_specifier", "union_specifier")
_VENDORED = ("/third_party/", "/thirdparty/", "/3rdparty/", "/external/", "/extern/", "/deps/", "/contrib/")
_TEST_SUFFIXES = (
    "_test.c", "_test.cc", "_test.cpp", "_test.cxx", "-test.c", "-test.cc", "-test.cpp", "-test.cxx",
    "_tests.cc", "_tests.cpp", "_unittest.cc", "_unittest.cpp", "_mock.cc", "_mock.h", "_benchmark.cc",
    "_bench.cc", "_fuzzer.cc", "_fuzz.cc", "_test_util.cc", "_test_util.h", "_test_helpers.cc",
)
_GENERATED = (".pb.cc", ".pb.h", ".pb.cpp", ".pb-c.c", ".pb-c.h", ".grpc.pb.cc", ".moc.cpp", ".tab.c", ".tab.cc", ".yy.c", ".yy.cc")
_STRIP = re.compile(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
_CPP_HINT = re.compile(
    r"\bnamespace\s+\w|\bclass\s+\w+\s*(?:final\s*)?[:{]|\btemplate\s*<|::|\b(?:public|private|protected)\s*:"
    r"|\busing\s+(?:namespace\b|\w+\s*=)|\bconstexpr\b|\bnullptr\b|\bnoexcept\b|\bvirtual\b|\boperator\s*[^\w\s(]"
)


def cpp_like(text: str) -> bool:
    """Whether the text is C++ rather than C (used for `.h`, whose extension is ambiguous)."""
    return _CPP_HINT.search(_STRIP.sub(" ", text)) is not None


# --- parsing ----------------------------------------------------------------------------------


def _scope_name(node: Node, src: bytes) -> str:
    if node.type == "template_type":
        inner = _first(node, {"type_identifier"})
        return text_of(inner, src) if inner is not None else text_of(node, src).split("<")[0]
    return text_of(node, src).split("<")[0]


def _function_name(decl: Node | None, src: bytes) -> tuple[str | None, str]:
    """(owner class written in the declarator, function name) of a function declarator."""
    if decl is None:
        return None, "<anonymous>"
    fn = decl if decl.type == "function_declarator" else _first(decl, {"function_declarator"})
    if fn is None:
        return None, "<anonymous>"
    node = fn.child_by_field_name("declarator")
    owner: str | None = None
    while node is not None and node.type == "qualified_identifier":
        scope = node.child_by_field_name("scope")
        if scope is not None:
            owner = _scope_name(scope, src)
        node = node.child_by_field_name("name")
    if node is None:
        return owner, "<anonymous>"
    return owner, text_of(node, src)


def _is_method_declaration(field: Node) -> bool:
    """`void set(int);` in a class body: a method, not state. A function pointer member is state."""
    for decl in field.children_by_field_name("declarator"):
        inner = decl if decl.type == "function_declarator" else _first(decl, {"function_declarator"})
        if inner is not None:
            target = inner.child_by_field_name("declarator")
            if target is not None and target.type != "parenthesized_declarator":
                return True
    return False


def _field_names(field: Node, src: bytes) -> set[str]:
    if any(c.type == "storage_class_specifier" and text_of(c, src) == "static" for c in field.children):
        return set()  # static members are not instance state
    names = set()
    for decl in field.children_by_field_name("declarator"):
        found = _first(decl, {"field_identifier"})
        if found is not None:
            names.add(text_of(found, src))
    return names


def _complexity(body: Node | None, src: bytes) -> int:
    if body is None:
        return 1
    count, stack = 1, [body]
    while stack:
        node = stack.pop()
        if node.is_named and node.type in _DECISIONS:
            count += 1
        elif node.type == "binary_expression":
            op = node.child_by_field_name("operator")
            if op is not None and text_of(op, src) in ("&&", "||"):
                count += 1
        stack.extend(node.children)
    return count


def _refs(node: Node, src: bytes) -> set[str]:
    return {text_of(n, src) for n in _all(node, ("identifier", "field_identifier"))}


def _namespace(root: Node, src: bytes) -> str | None:
    parts: list[str] = []
    node = next((c for c in root.named_children if c.type == "namespace_definition"), None)
    while node is not None:
        name = node.child_by_field_name("name")
        if name is None:
            break
        parts.append(text_of(name, src).replace("::", "."))
        body = node.child_by_field_name("body")
        node = next((c for c in (body.named_children if body is not None else []) if c.type == "namespace_definition"), None)
        if node is not None and len(parts) >= 3:
            break
    return ".".join(parts) or None


def _file_scope_variables(root: Node, src: bytes) -> set[str]:
    out: set[str] = set()
    stack = list(root.named_children)
    while stack:
        node = stack.pop()
        if node.type in ("linkage_specification", "declaration_list", "preproc_if", "preproc_ifdef", "preproc_else", "preproc_elif"):
            stack.extend(node.named_children)
        elif node.type == "declaration" and not any(
            c.type == "storage_class_specifier" and text_of(c, src) in ("extern", "typedef") for c in node.children
        ):
            for decl in node.children_by_field_name("declarator"):
                target = decl.child_by_field_name("declarator") if decl.type == "init_declarator" else decl
                if target is None or target.type == "function_declarator":
                    continue
                found = _first(target, {"identifier"})
                if found is not None:
                    out.add(text_of(found, src))
    return out


def parse_cfamily(sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
    language = sf.language
    if sf.rel_path.lower().endswith(".h") and cpp_like(text):
        language = "cpp"
    elif sf.rel_path.lower().endswith(".h"):
        language = "c"
    root = _get_cached_parser("cpp" if language == "cpp" else "c").parse(raw).root_node

    imports: list[str] = []
    import_lines: dict[str, int] = {}
    for node in _all(root, ("preproc_include",)):
        path = node.child_by_field_name("path")
        if path is None:
            continue
        if path.type == "string_literal":
            inner = _first(path, {"string_content"})
            spec = f"path:{text_of(inner, raw) if inner is not None else text_of(path, raw).strip(chr(34))}"
        elif path.type == "system_lib_string":
            spec = f"sys:{text_of(path, raw).strip('<>')}"
        else:
            continue  # `#include MACRO`
        if spec not in import_lines:
            imports.append(spec)
            import_lines[spec] = node.start_point[0] + 1

    classes: list[ClassInfo] = []
    methods: list[MethodInfo] = []

    def add_function(node: Node, current: ClassInfo | None) -> None:
        owner, name = _function_name(node.child_by_field_name("declarator"), raw)
        body = node.child_by_field_name("body")
        refs = _refs(body, raw) if body is not None else set()
        for init in (c for c in node.children if c.type == "field_initializer_list"):
            refs |= _refs(init, raw)
        methods_info = MethodInfo(
            class_name=current.name if current is not None else owner,
            method_name=name,
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            loc=_count_non_blank_loc(text_of(node, raw)),
            referenced_fields=refs,
            complexity=_complexity(body, raw),
        )
        methods.append(methods_info)
        if current is not None:
            current.methods.append(methods_info)

    def walk(node: Node, current: ClassInfo | None) -> None:
        t = node.type
        if t in _CLASS_TYPES:
            body = node.child_by_field_name("body")
            name_node = node.child_by_field_name("name")
            if body is None or name_node is None:  # forward declaration or `struct stat *p`
                return
            cls = ClassInfo(
                name=text_of(name_node, raw).split("<")[0].split("::")[-1],
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                loc=_count_non_blank_loc(text_of(node, raw)),
            )
            classes.append(cls)
            for child in body.named_children:
                walk(child, cls)
            return
        if t == "function_definition":
            add_function(node, current)
            return
        if current is not None and t == "field_declaration":
            for child in node.named_children:  # nested types: `struct Nested { ... } member;`
                if child.type in _CLASS_TYPES:
                    walk(child, None)
            if not _is_method_declaration(node):
                current.fields |= _field_names(node, raw)
            return
        for child in node.named_children:
            walk(child, current)

    walk(root, None)

    stem = PurePosixPath(sf.rel_path).stem
    if language == "c" and sf.rel_path.lower().endswith(".c") and methods:
        unit = ClassInfo(
            name=stem, start_line=1, end_line=len(text.splitlines()) or 1, loc=_count_non_blank_loc(text),
            fields=_file_scope_variables(root, raw),
        )
        for m in methods:
            m.class_name = stem
            unit.methods.append(m)
        classes.append(unit)
    for cls in classes:
        cls.lcom = compute_lcom(cls.fields, cls.methods)
    return ParsedFile(
        source=replace(sf, language=language),
        package_name=_namespace(root, raw),
        imports=imports,
        import_lines=import_lines,
        classes=classes,
        methods=methods,
        loc=_count_non_blank_loc(text),
        total_lines=len(text.splitlines()) or 1,
        lcom=max((c.lcom for c in classes), default=0.0),
    )


def link_cfamily(parsed_files: list[ParsedFile]) -> list[ParsedFile]:
    """Attach `Foo::bar` definitions to the class `Foo` declared in another file (usually its header)."""
    files = [pf for pf in parsed_files if pf.source.language in ("c", "cpp")]
    declared: dict[str, list[tuple[ParsedFile, ClassInfo]]] = defaultdict(list)
    for pf in files:
        if pf.source.language == "c" and pf.source.rel_path.lower().endswith(".c"):
            continue  # a C translation unit, not a type
        for cls in pf.classes:
            declared[cls.name].append((pf, cls))
    touched: dict[int, tuple[ParsedFile, ClassInfo]] = {}
    for pf in files:
        local = {c.name for c in pf.classes}
        stem = PurePosixPath(pf.source.rel_path).stem
        for m in pf.methods:
            if not m.class_name or m.class_name in local:
                continue
            candidates = declared.get(m.class_name, [])
            if not candidates:
                continue
            pick = (
                [c for c in candidates if PurePosixPath(c[0].source.rel_path).stem == stem]
                or [c for c in candidates if c[0].source.module == pf.source.module]
                or (candidates if len(candidates) == 1 else [])
            )
            if not pick:
                continue
            owner_pf, cls = sorted(pick, key=lambda c: c[0].source.rel_path)[0]
            if any(x is m for x in cls.methods):
                continue
            cls.methods.append(m)
            cls.loc += m.loc
            touched[id(cls)] = (owner_pf, cls)
    for owner_pf, cls in touched.values():
        cls.lcom = compute_lcom(cls.fields, cls.methods)
        owner_pf.lcom = max((c.lcom for c in owner_pf.classes), default=0.0)
    return parsed_files


# --- include resolution -----------------------------------------------------------------------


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


class CFamilyResolver:
    """`#include` paths of C and C++ files to repository files, one index over both languages."""

    ROOTS = ("", "include", "inc", "src", "source", "lib")

    def __init__(self, parsed_files: list[ParsedFile]) -> None:
        from engine.languages.resolvers import _repo_root

        files = [pf for pf in parsed_files if pf.source.language in ("c", "cpp")]
        self.paths = {pf.source.rel_path for pf in files}
        root = _repo_root(files)
        self.inc: IncludePaths = include_paths(str(root)) if root is not None else IncludePaths()
        self.tails: dict[str, str] = {}
        for rel in sorted(self.paths, key=lambda p: (len(p), p), reverse=True):  # shortest path wins a tail
            parts = rel.split("/")
            for i in range(len(parts)):
                self.tails["/".join(parts[i:])] = rel

    def _lookup(self, rel: str, path: str, quoted: bool) -> str | None:
        here = rel.rsplit("/", 1)[0] if "/" in rel else ""
        candidates: list[str] = []
        if quoted:
            candidates.append(_norm(f"{here}/{path}"))
        candidates += [_norm(f"{d}/{path}") for d in self.inc.for_file(rel)]
        candidates += [_norm(f"{d}/{path}") for d in self.ROOTS]
        if quoted:
            parts = here.split("/") if here else []
            candidates += [_norm("/".join(parts[:i] + [path])) for i in range(len(parts), -1, -1)]
        for c in dict.fromkeys(candidates):
            if c in self.paths:
                return c
        if quoted or "/" in path:
            return self.tails.get(_norm(path))
        return None

    def resolve(self, pf: ParsedFile) -> list[ResolvedImport]:
        out = []
        for imp in pf.imports:
            kind, _, path = imp.partition(":")
            hit = self._lookup(pf.source.rel_path, path, kind == "path")
            targets = [hit] if hit and hit != pf.source.rel_path else []
            out.append(ResolvedImport(targets, pf.import_lines.get(imp, 1), bool(hit) or kind == "path"))
        return out


# --- the plugin -------------------------------------------------------------------------------

CFAMILY_SPEC = LanguageSpec(
    name="cpp", grammar="cpp", extensions=tuple({**C_EXTENSIONS, **CPP_EXTENSIONS}), prefix="cc", strategy="cfamily",
    class_types=_CLASS_TYPES, function_types=("function_definition",), field_types={}, import_types=("preproc_include",),
    imports=lambda node, src: [], decision_types=_DECISIONS, build_markers=BUILD_MARKERS,
)


class CFamilyPlugin(GenericPlugin):
    def __init__(self) -> None:
        super().__init__(CFAMILY_SPEC)
        self.name = "cfamily"
        self.languages = ("c", "cpp")
        self.extensions = {**C_EXTENSIONS, **CPP_EXTENSIONS}
        self.coverage_key = "c_cpp"

    def is_excluded(self, rel_path: str, filename: str) -> bool:
        lower = filename.lower()
        return (
            lower.endswith(_TEST_SUFFIXES + _GENERATED)
            or lower.startswith(("test_", "moc_"))
            or any(v in f"/{rel_path}" for v in _VENDORED)
        )

    def parse(self, sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
        return parse_cfamily(sf, raw, text)

    def resolver(self, parsed_files: list[ParsedFile]) -> CFamilyResolver:
        return CFamilyResolver(parsed_files)

    def link(self, parsed_files: list[ParsedFile]) -> list[ParsedFile]:
        return link_cfamily(parsed_files)
