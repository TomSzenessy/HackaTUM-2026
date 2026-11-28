"""One tree-sitter plugin for many languages, driven by a `LanguageSpec` per language.

A spec names the grammar, file extensions, the node types that are classes, functions, fields,
imports and decision points, and an import resolution strategy (`resolvers.py`). From that the
plugin parses files into the same `ParsedFile` as Java and TypeScript (imports with lines,
classes, methods, LOC, LCOM, McCabe complexity), assigns modules and layers, and resolves imports.

Modules: when a language has at least three build units (its `build_markers`, e.g. several
`pyproject.toml`, `go.mod`, `Cargo.toml`, `*.csproj`), each unit is a module. Otherwise the module
is the first folder (Python: the first two, package and subpackage) below the folder all of the
language's files share, skipping container folders such as `src`, `lib`, `pkg`, `internal`, `cmd`.

Layers come from path words and file names (controller, handler, views -> web; service, usecase
-> service; repository, dao, store -> repository; model, entity, domain -> domain; util, common ->
shared), the same vocabulary for every language.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from tree_sitter import Node


if TYPE_CHECKING:
    from engine.core.code import SourceFile
    from engine.core.code import ParsedFile

MIN_BUILD_ROOTS = 3
NAME_TYPES = frozenset({
    "identifier", "type_identifier", "simple_identifier", "constant", "name", "field_identifier",
    "property_identifier", "package_identifier",
})
REF_TYPES = frozenset({
    "identifier", "field_identifier", "property_identifier", "simple_identifier", "name", "instance_variable",
    "type_identifier",
})
CONTAINER_DIRS = frozenset({  # wrappers only; names like `services` or `app` are real modules in many repos
    "src", "lib", "libs", "pkg", "internal", "cmd", "source", "sources", "Sources", "main", "java", "kotlin",
    "scala", "python", "include", "packages", "apps", "crates",
})


@dataclass(frozen=True)
class LanguageSpec:
    name: str  # language id, e.g. "python"
    grammar: str  # tree-sitter-language-pack name
    extensions: tuple[str, ...]
    prefix: str  # module id prefix, e.g. "py" -> "py:orders"
    strategy: str  # import resolution strategy in resolvers.py
    class_types: tuple[str, ...]
    function_types: tuple[str, ...]
    field_types: dict[str, tuple[str, ...]]  # field node -> descendant types holding the name (() = the node)
    import_types: tuple[str, ...]
    imports: Callable[[Node, bytes], list[str]]
    decision_types: frozenset[str]
    bool_types: frozenset[str] = frozenset()  # nodes that are always one && / || decision
    namespace: Callable[[Node, bytes, str], str | None] | None = None  # package / namespace of the file
    owner: Callable[[Node, bytes], str | None] | None = None  # receiver / impl type of a method
    self_fields: Callable[[Node, bytes], set[str]] | None = None  # fields assigned through self/this/@
    build_markers: tuple[str, ...] = ()
    excluded_suffixes: tuple[str, ...] = ()
    excluded_prefixes: tuple[str, ...] = ()
    excluded_names: tuple[str, ...] = ()
    module_depth: int = 1  # folders below the shared root that name a module (Python packages: 2)


# --- small helpers ----------------------------------------------------------------------------


def text_of(node: Node | None, src: bytes) -> str:
    return "" if node is None else src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def name_of(node: Node, src: bytes) -> str:
    named = node.child_by_field_name("name")
    if named is not None and named.type not in ("function_declarator",):
        found = _first(named, NAME_TYPES) if named.type not in NAME_TYPES else named
        if found is not None:
            return text_of(found, src)
    declarator = node.child_by_field_name("declarator")
    if declarator is not None:  # C/C++: int get(...) lives in the declarator
        found = _first(declarator, NAME_TYPES | {"qualified_identifier", "destructor_name", "operator_name"})
        if found is not None:
            return text_of(found, src).split("::")[-1]
    for child in node.named_children:
        if child.type in NAME_TYPES:
            return text_of(child, src)
    return "<anonymous>"


def _first(node: Node, types: frozenset[str] | set[str]) -> Node | None:
    stack = [node]
    while stack:
        cur = stack.pop(0)
        if cur.type in types:
            return cur
        stack[0:0] = list(cur.named_children)
    return None


def _all(node: Node, types: frozenset[str] | set[str] | tuple[str, ...]) -> list[Node]:
    out, stack = [], [node]
    while stack:
        cur = stack.pop()
        if cur.type in types:
            out.append(cur)
        stack.extend(reversed(cur.named_children))
    return out


def string_content(node: Node, src: bytes) -> str:
    inner = _first(node, {"string_content", "interpreted_string_literal_content", "string_fragment", "raw_string_literal_content"})
    raw = text_of(inner or node, src)
    return raw.strip().strip("\"'`")


# --- import extractors (one per language family) ----------------------------------------------


def _python_imports(node: Node, src: bytes) -> list[str]:
    if node.type == "import_statement":
        out = []
        for child in node.children_by_field_name("name"):
            target = child.child_by_field_name("name") if child.type == "aliased_import" else child
            out.append(text_of(target, src))
        return out
    module = node.child_by_field_name("module_name")
    mod = text_of(module, src).replace(" ", "")
    if any(c.type == "wildcard_import" for c in node.children):
        return [mod]
    out = []
    for child in node.children_by_field_name("name"):
        target = child.child_by_field_name("name") if child.type == "aliased_import" else child
        item = text_of(target, src)
        out.append(f"{mod}{item}" if set(mod) <= {"."} else f"{mod}.{item}")
    return out or [mod]


def _go_imports(node: Node, src: bytes) -> list[str]:
    return [string_content(spec, src) for spec in _all(node, ("import_spec",))]


def _kotlin_imports(node: Node, src: bytes) -> list[str]:
    ident = _first(node, {"identifier"})
    path = text_of(ident, src)
    return [path + ".*"] if any(c.type == "wildcard_import" for c in node.named_children) else [path]


def _scala_imports(node: Node, src: bytes) -> list[str]:
    base = ".".join(text_of(c, src) for c in node.named_children if c.type == "identifier")
    if any(c.type == "namespace_wildcard" for c in node.named_children):
        return [base + ".*"]
    selectors = [c for c in node.named_children if c.type == "namespace_selectors"]
    if selectors:
        names = []
        for c in selectors[0].named_children:
            if c.type == "identifier":
                names.append(text_of(c, src))
            elif c.type == "arrow_renamed_identifier" and c.named_children:
                names.append(text_of(c.named_children[0], src))
            elif c.type == "namespace_wildcard":
                names.append("*")
        return [f"{base}.{n}" for n in names]
    return [base]


def _csharp_imports(node: Node, src: bytes) -> list[str]:
    names = [c for c in node.named_children if c.type in ("qualified_name", "identifier")]
    return [text_of(names[-1], src)] if names else []


def _php_imports(node: Node, src: bytes) -> list[str]:
    if node.type in ("require_expression", "require_once_expression", "include_expression", "include_once_expression"):
        literal = _first(node, {"encapsed_string", "string"})
        return [f"path:{string_content(literal, src)}"] if literal is not None else []
    prefix = ""
    for child in node.named_children:
        if child.type == "namespace_name":
            prefix = text_of(child, src)
    out = []
    for clause in _all(node, ("namespace_use_clause",)):
        qualified = _first(clause, {"qualified_name"})
        name = text_of(qualified, src) if qualified is not None else text_of(_first(clause, {"name"}), src)
        if prefix and qualified is None:
            name = f"{prefix}\\{name}"
        out.append(name.lstrip("\\"))
    return out


def _rust_use_paths(node: Node, src: bytes, prefix: str) -> list[str]:
    t = node.type
    if t in ("identifier", "scoped_identifier", "crate", "self", "super"):
        path = text_of(node, src)
        return [f"{prefix}::{path}" if prefix else path]
    if t == "use_as_clause":
        return _rust_use_paths(node.child_by_field_name("path") or node.named_children[0], src, prefix)
    if t == "use_wildcard":
        inner = node.named_children[0] if node.named_children else None
        return _rust_use_paths(inner, src, prefix) if inner is not None else [prefix]
    if t == "scoped_use_list":
        path = node.child_by_field_name("path")
        base = text_of(path, src) if path is not None else ""
        base = f"{prefix}::{base}" if prefix and base else (base or prefix)
        lst = node.child_by_field_name("list")
        return [p for c in (lst.named_children if lst is not None else []) for p in _rust_use_paths(c, src, base)]
    if t == "use_list":
        return [p for c in node.named_children for p in _rust_use_paths(c, src, prefix)]
    return []


def _rust_imports(node: Node, src: bytes) -> list[str]:
    if node.type == "mod_item":
        if node.child_by_field_name("body") is not None or any(c.type == "declaration_list" for c in node.named_children):
            return []
        return [f"mod:{name_of(node, src)}"]
    arg = node.child_by_field_name("argument")
    return _rust_use_paths(arg, src, "") if arg is not None else []


def _ruby_imports(node: Node, src: bytes) -> list[str]:
    method = node.child_by_field_name("method")
    kind = text_of(method, src)
    if kind not in ("require", "require_relative", "load"):
        return []
    literal = _first(node, {"string"})
    if literal is None:
        return []
    return [("rel:" if kind == "require_relative" else "req:") + string_content(literal, src)]


def _c_imports(node: Node, src: bytes) -> list[str]:
    path = node.child_by_field_name("path")
    if path is None or path.type != "string_literal":
        return []  # <system> headers
    return [f"path:{string_content(path, src)}"]


def _swift_imports(node: Node, src: bytes) -> list[str]:
    ident = _first(node, {"identifier"})
    return [text_of(ident, src)] if ident is not None else []


# --- namespaces, owners, self fields ----------------------------------------------------------


def _python_namespace(root: Node, src: bytes, rel_path: str) -> str | None:
    parts = rel_path.split("/")[:-1]
    while parts and parts[0] in ("src", "lib"):
        parts = parts[1:]
    return ".".join(parts) or None


def _decl_namespace(types: tuple[str, ...], sep: str = ".") -> Callable[[Node, bytes, str], str | None]:
    def find(root: Node, src: bytes, rel_path: str) -> str | None:
        for child in root.named_children:
            if child.type in types:
                name = _first(child, {"qualified_name", "namespace_name", "identifier", "package_identifier"})
                if child.type == "package_clause" and child.named_children:  # Scala: identifiers under package_identifier
                    ids = _all(child, ("identifier",))
                    if ids:
                        return sep.join(text_of(i, src) for i in ids)
                if name is not None:
                    return text_of(name, src).replace(" ", "")
            if child.type == "namespace_declaration":  # C# block-scoped namespace
                name = child.child_by_field_name("name")
                if name is not None:
                    return text_of(name, src)
        return None
    return find


def _go_owner(node: Node, src: bytes) -> str | None:
    if node.type != "method_declaration":
        return None
    receiver = node.child_by_field_name("receiver")
    t = _first(receiver, {"type_identifier"}) if receiver is not None else None
    return text_of(t, src) if t is not None else None


def _rust_owner(node: Node, src: bytes) -> str | None:
    parent = node.parent
    while parent is not None and parent.type not in ("impl_item", "source_file"):
        parent = parent.parent
    if parent is None or parent.type != "impl_item":
        return None
    t = parent.child_by_field_name("type")
    return text_of(_first(t, {"type_identifier"}) or t, src) if t is not None else None


def _python_self_fields(cls: Node, src: bytes) -> set[str]:
    out = set()
    for attr in _all(cls, ("attribute",)):
        obj = attr.child_by_field_name("object")
        if obj is not None and text_of(obj, src) in ("self", "cls"):
            name = attr.child_by_field_name("attribute")
            if name is not None and attr.parent is not None and attr.parent.type in ("assignment", "augmented_assignment"):
                out.add(text_of(name, src))
    return out


def _ruby_self_fields(cls: Node, src: bytes) -> set[str]:
    return {text_of(v, src) for v in _all(cls, ("instance_variable",))}


def _member_self_fields(member_type: str, self_words: tuple[str, ...]) -> Callable[[Node, bytes], set[str]]:
    def find(cls: Node, src: bytes) -> set[str]:
        out = set()
        for node in _all(cls, (member_type,)):
            children = node.named_children
            if len(children) >= 2 and text_of(children[0], src).lstrip("$") in self_words:
                found = _first(children[-1], NAME_TYPES)
                if found is not None:
                    out.add(text_of(found, src))
        return out
    return find


# --- the specs --------------------------------------------------------------------------------

_COMMON_DECISIONS = frozenset({
    "if_statement", "elif_clause", "for_statement", "for_in_statement", "foreach_statement", "while_statement",
    "do_statement", "catch_clause", "except_clause", "case_clause", "switch_case", "switch_section",
    "conditional_expression", "ternary_expression", "if_expression", "for_expression", "while_expression",
    "match_arm", "when_entry", "guard_statement", "conditional", "if", "elsif", "unless", "while", "until", "for",
    "when", "rescue", "case_statement", "expression_case", "type_case", "communication_case", "catch_block",
    "repeat_while_statement", "if_modifier", "unless_modifier", "while_modifier", "until_modifier",
    "conditional_access_expression", "switch_expression_arm", "else_if_clause", "elseif_clause", "loop_expression",
    "list_comprehension", "for_in_clause",
})

GENERIC_SPECS: tuple[LanguageSpec, ...] = (
    LanguageSpec(
        name="python", grammar="python", extensions=(".py", ".pyi"), prefix="py", strategy="python",
        class_types=("class_definition",), function_types=("function_definition",),
        field_types={"assignment": (), "expression_statement": ("assignment",)},
        import_types=("import_statement", "import_from_statement"), imports=_python_imports,
        decision_types=_COMMON_DECISIONS, bool_types=frozenset({"boolean_operator"}),
        namespace=_python_namespace, self_fields=_python_self_fields,
        build_markers=("pyproject.toml", "setup.py", "setup.cfg"),
        excluded_suffixes=("_test.py", "_pb2.py", "_pb2_grpc.py"), excluded_prefixes=("test_",),
        excluded_names=("conftest.py", "setup.py", "manage.py", "noxfile.py", "fabfile.py"),
        module_depth=2,
    ),
    LanguageSpec(
        name="go", grammar="go", extensions=(".go",), prefix="go", strategy="go",
        class_types=("type_spec",), function_types=("function_declaration", "method_declaration"),
        field_types={"field_declaration": ()},
        import_types=("import_declaration",), imports=_go_imports,
        decision_types=_COMMON_DECISIONS, owner=_go_owner, build_markers=("go.mod",),
        excluded_suffixes=("_test.go", ".pb.go", "_gen.go", "_generated.go", "_mock.go"),
    ),
    LanguageSpec(
        name="kotlin", grammar="kotlin", extensions=(".kt", ".kts"), prefix="kt", strategy="dotted",
        class_types=("class_declaration", "object_declaration"), function_types=("function_declaration",),
        field_types={"property_declaration": ("variable_declaration",), "class_parameter": ()},
        import_types=("import_header",), imports=_kotlin_imports,
        decision_types=_COMMON_DECISIONS, bool_types=frozenset({"conjunction_expression", "disjunction_expression"}),
        namespace=_decl_namespace(("package_header",)),
        self_fields=_member_self_fields("navigation_expression", ("this",)),
        build_markers=("build.gradle.kts", "build.gradle", "pom.xml"),
        excluded_suffixes=("Test.kt", "Tests.kt", "IT.kt", ".gradle.kts"),
    ),
    LanguageSpec(
        name="scala", grammar="scala", extensions=(".scala", ".sc"), prefix="scala", strategy="dotted",
        class_types=("class_definition", "object_definition", "trait_definition"), function_types=("function_definition",),
        field_types={"val_definition": (), "var_definition": ()},
        import_types=("import_declaration",), imports=_scala_imports,
        decision_types=_COMMON_DECISIONS, namespace=_decl_namespace(("package_clause",)),
        build_markers=("build.sbt",), excluded_suffixes=("Spec.scala", "Test.scala", "Suite.scala"),
    ),
    LanguageSpec(
        name="csharp", grammar="csharp", extensions=(".cs",), prefix="cs", strategy="namespace",
        class_types=("class_declaration", "struct_declaration", "record_declaration", "interface_declaration"),
        function_types=("method_declaration", "constructor_declaration", "local_function_statement"),
        field_types={"field_declaration": ("variable_declarator",), "property_declaration": ()},
        import_types=("using_directive",), imports=_csharp_imports,
        decision_types=_COMMON_DECISIONS,
        namespace=_decl_namespace(("file_scoped_namespace_declaration", "namespace_declaration")),
        self_fields=_member_self_fields("member_access_expression", ("this",)),
        build_markers=("*.csproj",),
        excluded_suffixes=("Tests.cs", "Test.cs", ".Designer.cs", ".g.cs", ".generated.cs", "AssemblyInfo.cs"),
    ),
    LanguageSpec(
        name="php", grammar="php", extensions=(".php",), prefix="php", strategy="php",
        class_types=("class_declaration", "interface_declaration", "trait_declaration", "enum_declaration"),
        function_types=("method_declaration", "function_definition"),
        field_types={"property_declaration": ("property_element",)},
        import_types=("namespace_use_declaration", "require_expression", "require_once_expression",
                      "include_expression", "include_once_expression"),
        imports=_php_imports, decision_types=_COMMON_DECISIONS,
        namespace=_decl_namespace(("namespace_definition",), sep="\\"),
        self_fields=_member_self_fields("member_access_expression", ("this",)),
        build_markers=("composer.json",), excluded_suffixes=("Test.php",),
    ),
    LanguageSpec(
        name="rust", grammar="rust", extensions=(".rs",), prefix="rs", strategy="rust",
        class_types=("struct_item", "enum_item", "trait_item"), function_types=("function_item",),
        field_types={"field_declaration": ()},
        import_types=("use_declaration", "mod_item"), imports=_rust_imports,
        decision_types=_COMMON_DECISIONS, owner=_rust_owner,
        self_fields=_member_self_fields("field_expression", ("self",)),
        build_markers=("Cargo.toml",),
    ),
    LanguageSpec(
        name="ruby", grammar="ruby", extensions=(".rb",), prefix="rb", strategy="ruby",
        class_types=("class", "module"), function_types=("method", "singleton_method"),
        field_types={}, import_types=("call",), imports=_ruby_imports,
        decision_types=_COMMON_DECISIONS, self_fields=_ruby_self_fields,
        build_markers=("*.gemspec",), excluded_suffixes=("_spec.rb", "_test.rb"),
    ),
    LanguageSpec(
        name="swift", grammar="swift", extensions=(".swift",), prefix="swift", strategy="swift",
        class_types=("class_declaration", "protocol_declaration"),
        function_types=("function_declaration", "init_declaration"),
        field_types={"property_declaration": ("pattern",)},
        import_types=("import_declaration",), imports=_swift_imports,
        decision_types=_COMMON_DECISIONS, bool_types=frozenset({"conjunction_expression", "disjunction_expression"}),
        self_fields=_member_self_fields("navigation_expression", ("self",)),
        build_markers=("Package.swift",), excluded_suffixes=("Tests.swift", "Test.swift"),
    ),
    LanguageSpec(
        name="c", grammar="c", extensions=(".c", ".h"), prefix="c", strategy="path",
        class_types=("struct_specifier",), function_types=("function_definition",),
        field_types={"field_declaration": ()}, import_types=("preproc_include",), imports=_c_imports,
        decision_types=_COMMON_DECISIONS, build_markers=("CMakeLists.txt", "Makefile", "meson.build"),
        excluded_suffixes=("_test.c",),
    ),
    LanguageSpec(
        name="cpp", grammar="cpp", extensions=(".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"), prefix="cpp",
        strategy="path",
        class_types=("class_specifier", "struct_specifier"), function_types=("function_definition",),
        field_types={"field_declaration": ()}, import_types=("preproc_include",), imports=_c_imports,
        decision_types=_COMMON_DECISIONS, build_markers=("CMakeLists.txt", "meson.build"),
        excluded_suffixes=("_test.cpp", "_test.cc", "_unittest.cc"),
    ),
)


# --- parsing ----------------------------------------------------------------------------------


def _complexity(body: Node | None, spec: LanguageSpec, src: bytes) -> int:
    if body is None:
        return 1
    count, stack = 1, [body]
    while stack:
        node = stack.pop()
        t = node.type
        if not node.is_named:  # the `if` keyword token is not the `if` node (Ruby names its node `if`)
            pass
        elif t in spec.decision_types or t in spec.bool_types:
            count += 1
        elif t in ("binary_expression", "binary", "infix_expression"):
            op = node.child_by_field_name("operator")
            if op is not None and text_of(op, src) in ("&&", "||", "??", "and", "or"):
                count += 1
        stack.extend(node.children)
    return count


def _refs(body: Node | None, src: bytes) -> set[str]:
    if body is None:
        return set()
    return {text_of(n, src) for n in _all(body, REF_TYPES)}


def parse_generic(spec: LanguageSpec, sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
    from engine.core.code import ClassInfo, MethodInfo, ParsedFile, _count_non_blank_loc, _get_cached_parser, compute_lcom

    root = _get_cached_parser(spec.grammar).parse(raw).root_node
    imports: list[str] = []
    import_lines: dict[str, int] = {}
    for node in _all(root, spec.import_types):
        for spec_text in spec.imports(node, raw):
            if spec_text and spec_text not in import_lines:
                imports.append(spec_text)
                import_lines[spec_text] = node.start_point[0] + 1

    classes: list[ClassInfo] = []
    by_name: dict[str, ClassInfo] = {}
    methods: list[MethodInfo] = []
    pending_owner: list[tuple[str, MethodInfo]] = []

    def add_function(node: Node, current: ClassInfo | None) -> None:
        body = node.child_by_field_name("body") or node
        owner = spec.owner(node, raw) if spec.owner else None
        mloc = _count_non_blank_loc(text_of(node, raw))
        info = MethodInfo(
            class_name=current.name if current else owner,
            method_name=name_of(node, raw),
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            loc=mloc,
            referenced_fields=_refs(body, raw) | ({text_of(v, raw).lstrip("@") for v in _all(body, ("instance_variable",))}),
            complexity=_complexity(body, spec, raw),
        )
        methods.append(info)
        if current is not None:
            current.methods.append(info)
        elif owner:
            pending_owner.append((owner, info))

    def add_fields(node: Node, current: ClassInfo) -> None:
        holders = spec.field_types[node.type]
        targets = [n for h in holders for n in _all(node, (h,))] if holders else [node]
        for target in targets:
            if target.type == "assignment" and spec.name == "python":
                left = target.child_by_field_name("left")
                if left is not None and left.type == "identifier":
                    current.fields.add(text_of(left, raw))
                continue
            current.fields.add(name_of(target, raw))

    def walk(node: Node, current: ClassInfo | None) -> None:
        t = node.type
        if t in spec.class_types:
            cls = ClassInfo(
                name=name_of(node, raw),
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                loc=_count_non_blank_loc(text_of(node, raw)),
            )
            classes.append(cls)
            by_name.setdefault(cls.name, cls)
            if spec.self_fields:
                cls.fields |= {f.lstrip("@") for f in spec.self_fields(node, raw)}
            for child in node.named_children:
                walk(child, cls)
            return
        if t in spec.function_types:
            add_function(node, current)
            return
        if current is not None and t in spec.field_types:
            add_fields(node, current)
            return
        for child in node.named_children:
            walk(child, current)

    walk(root, None)
    for owner, info in pending_owner:  # Go receivers, Rust impl blocks
        if owner in by_name:
            by_name[owner].methods.append(info)
    for cls in classes:
        cls.lcom = compute_lcom(cls.fields, cls.methods)
    package = spec.namespace(root, raw, sf.rel_path) if spec.namespace else None
    return ParsedFile(
        source=sf,
        package_name=package,
        imports=imports,
        import_lines=import_lines,
        classes=classes,
        methods=methods,
        loc=_count_non_blank_loc(text),
        total_lines=len(text.splitlines()) or 1,
        lcom=max((c.lcom for c in classes), default=0.0),
    )


# --- modules and layers -----------------------------------------------------------------------

_LAYER_WORDS: tuple[tuple[str, frozenset[str]], ...] = (
    ("web", frozenset({"web", "controller", "controllers", "handler", "handlers", "rest", "routes", "router",
                       "routers", "views", "endpoints", "http", "resource", "resources", "ui", "pages"})),
    ("repository", frozenset({"repository", "repositories", "repo", "repos", "dao", "persistence", "store",
                              "stores", "storage", "db", "database", "dal"})),
    ("service", frozenset({"service", "services", "usecase", "usecases", "application", "interactors"})),
    ("domain", frozenset({"domain", "model", "models", "entity", "entities", "dto", "dtos", "schemas", "core"})),
    ("shared", frozenset({"shared", "common", "util", "utils", "helpers", "config", "security", "support"})),
)


def generic_layer(rel_path: str) -> str:
    parts = [p.lower() for p in rel_path.split("/")]
    stem = PurePosixPath(parts[-1]).stem
    words = set(parts[:-1]) | {stem}
    stem_words = set(re.split(r"[_.\-]", stem)) | {re.sub(r"(controller|handler|service|repository|repo|model)s?$", r"<\1>", stem)}
    for layer, vocabulary in _LAYER_WORDS:
        if words & vocabulary:
            return layer
    for layer, suffix in (("web", "<controller>"), ("web", "<handler>"), ("service", "<service>"),
                          ("repository", "<repository>"), ("repository", "<repo>"), ("domain", "<model>")):
        if any(suffix in w for w in stem_words):
            return layer
    return "unknown"


class GenericPlugin:
    """One `LanguageSpec` as a plugin."""

    def __init__(self, spec: LanguageSpec) -> None:
        self.spec = spec
        self.name = spec.name
        self.languages = (spec.name,)
        self.extensions = {ext: spec.name for ext in spec.extensions}
        self.coverage_key = spec.name
        self.build_markers = spec.build_markers

    def is_excluded(self, rel_path: str, filename: str) -> bool:
        s = self.spec
        return filename.endswith(s.excluded_suffixes) or filename.startswith(s.excluded_prefixes) or filename in s.excluded_names

    def _module(self, dirs: list[str]) -> str:
        rest = [d for d in dirs if d not in CONTAINER_DIRS][: self.spec.module_depth]
        return f"{self.spec.prefix}:{'/'.join(rest) if rest else 'root'}"

    def module_of(self, rel_path: str, language: str) -> str:
        return self._module(rel_path.split("/")[:-1])

    def layer_of(self, rel_path: str, language: str) -> str:
        return generic_layer(rel_path)

    def assign_modules(self, files: list[SourceFile], roots: set[str]) -> list[SourceFile]:
        from engine.languages.typescript import _nearest_root

        if not files:
            return files
        used = {r for f in files if (r := _nearest_root(f.rel_path, roots)) is not None}
        if len(used) >= MIN_BUILD_ROOTS:
            out = []
            for f in files:
                root = _nearest_root(f.rel_path, roots)
                module = f"{self.spec.prefix}:{root or 'root'}" if root is not None else self.module_of(f.rel_path, f.language)
                out.append(replace(f, module=module))
            return out
        # one build unit: the first folder below the folders all files share
        dir_lists = [f.rel_path.split("/")[:-1] for f in files]
        common = 0
        while all(len(d) > common for d in dir_lists) and len({d[common] for d in dir_lists}) == 1:
            common += 1
        return [replace(f, module=self._module(dirs[common:])) for f, dirs in zip(files, dir_lists)]

    def parse(self, sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
        return parse_generic(self.spec, sf, raw, text)

    def resolver(self, parsed_files: list[ParsedFile]):
        from engine.languages.resolvers import make_resolver

        return make_resolver(self.spec, parsed_files)


GENERIC_PLUGINS: tuple[GenericPlugin, ...] = tuple(GenericPlugin(spec) for spec in GENERIC_SPECS)
