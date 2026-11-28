"""Deterministic AST parser using tree-sitter-language-pack (Java & TypeScript/TSX)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Node
from tree_sitter_language_pack import get_parser

from engine.filters import SourceFile


@dataclass
class MethodInfo:
    class_name: str | None
    method_name: str
    start_line: int  # 1-indexed
    end_line: int  # 1-indexed
    loc: int
    referenced_fields: set[str] = field(default_factory=set)
    complexity: int = 1  # McCabe cyclomatic complexity of the body (#16)


@dataclass
class ClassInfo:
    name: str
    start_line: int  # 1-indexed
    end_line: int  # 1-indexed
    loc: int
    fields: set[str] = field(default_factory=set)
    methods: list[MethodInfo] = field(default_factory=list)
    lcom: float = 0.0


@dataclass
class ParsedFile:
    source: SourceFile
    package_name: str | None
    imports: list[str]
    import_lines: dict[str, int]  # raw import string -> 1-indexed line number
    classes: list[ClassInfo]
    methods: list[MethodInfo]  # all methods (class + top-level functions)
    loc: int  # non-blank lines of code
    total_lines: int
    lcom: float  # file-level LCOM (max across classes, or 0.0)


@dataclass(frozen=True)
class ModuleApiRule:
    """A declared module boundary (#5): code outside `module_package` may only use the module's
    `allowed_subpackages` (e.g. api, domain, dto) or explicitly ignored classes."""

    module_package: str
    allowed_subpackages: tuple[str, ...]
    ignored_classes: frozenset[str]
    file: str
    line: int


@dataclass(frozen=True)
class ArchUnitRule:
    file: str
    line: int
    rule_name: str
    forbidden_source_pkg: str | None
    forbidden_target_pkg: str | None
    raw_snippet: str


_PARSERS: dict[str, object] = {}
_ACCESSOR_NAME = re.compile(r"^(get|set|is|has)([A-Z0-9_].*)?$")


def _get_cached_parser(language: str):
    if language not in _PARSERS:
        _PARSERS[language] = get_parser(language)
    return _PARSERS[language]


def _node_text(node: Node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _count_non_blank_loc(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip())


def compute_lcom(fields: set[str], methods: list[MethodInfo]) -> float:
    """Compute normalized Lack of Cohesion of Methods (LCOM-HS / pairwise fallback) in [0.0, 1.0].

    Uses Henderson-Sellers LCOM:
      LCOM = (m - sum(mA)/a) / (m - 1)
    where m = number of methods, a = number of fields, mA = methods accessing field A.
    Clamped to [0.0, 1.0]. Returns 0.0 when m <= 1 or a == 0.
    """
    # Accessors and constructors touch one field each by construction; counting them made every
    # entity look like a god class (LCOM ~ 1.0) (#3). Judge cohesion on behavioural methods only.
    methods = [
        method for method in methods
        if not (_ACCESSOR_NAME.match(method.method_name) and method.loc <= 4)
        and method.method_name not in ("constructor", method.class_name)
    ]
    m = len(methods)
    a = len(fields)
    if m <= 1 or a == 0:
        return 0.0
    total_accesses = sum(len(method.referenced_fields & fields) for method in methods)
    mean_access_per_field = total_accesses / a
    raw = (m - mean_access_per_field) / (m - 1)
    return round(max(0.0, min(1.0, raw)), 4)


def _collect_identifiers(node: Node, src: bytes, out: set[str]) -> None:
    """Iteratively collect identifier names within a method body."""
    stack = [node]
    while stack:
        curr = stack.pop()
        t = curr.type
        if t in ("identifier", "property_identifier", "field_identifier"):
            out.add(_node_text(curr, src))
        elif curr.children:
            stack.extend(curr.children)


_DECISION_NODES = frozenset({
    "if_statement", "for_statement", "enhanced_for_statement", "for_in_statement", "while_statement",
    "do_statement", "catch_clause", "conditional_expression", "ternary_expression", "switch_label",
    "switch_case", "case_clause", "switch_rule",
})
_BOOLEAN_OPERATORS = frozenset({"&&", "||", "??"})


def cyclomatic_complexity(body: Node | None, src: bytes) -> int:
    """1 + decision points (branches, loops, catches, case labels, ternaries, && / || / ??) (#16)."""
    if body is None:
        return 1
    count = 1
    stack = [body]
    while stack:
        node = stack.pop()
        if node.type in _DECISION_NODES:
            count += 1
        elif node.type in ("binary_expression",):
            operator = node.child_by_field_name("operator")
            if operator is not None and _node_text(operator, src) in _BOOLEAN_OPERATORS:
                count += 1
        stack.extend(node.children)
    return count


def _parse_java(sf: SourceFile, raw_bytes: bytes, text: str) -> ParsedFile:
    parser = _get_cached_parser("java")
    tree = parser.parse(raw_bytes)
    root = tree.root_node

    package_name: str | None = None
    imports: list[str] = []
    import_lines: dict[str, int] = {}
    classes: list[ClassInfo] = []
    all_methods: list[MethodInfo] = []

    def walk(node: Node, current_class: ClassInfo | None = None) -> None:
        nonlocal package_name
        ntype = node.type

        if ntype == "package_declaration":
            # Extract scoped_identifier or identifier
            for child in node.children:
                if child.type in ("scoped_identifier", "identifier"):
                    package_name = _node_text(child, raw_bytes).strip()
                    break
            return

        if ntype == "import_declaration":
            raw_imp = _node_text(node, raw_bytes).strip()
            # Normalize "import static foo.Bar.baz;" -> "foo.Bar.baz"
            cleaned = re.sub(r"^import\s+(?:static\s+)?", "", raw_imp).rstrip(";").strip()
            if cleaned:
                imports.append(cleaned)
                import_lines[cleaned] = node.start_point[0] + 1
            return

        if ntype in ("class_declaration", "interface_declaration", "enum_declaration", "record_declaration"):
            name_node = node.child_by_field_name("name")
            cname = _node_text(name_node, raw_bytes) if name_node else "AnonymousClass"
            start_l = node.start_point[0] + 1
            end_l = node.end_point[0] + 1
            cls_text = _node_text(node, raw_bytes)
            cls = ClassInfo(
                name=cname,
                start_line=start_l,
                end_line=end_l,
                loc=_count_non_blank_loc(cls_text),
            )
            # Register the enclosing class before its nested classes (#22): the outer god class must
            # come first so DuckDB/Gatekeeper see it, not its inner Builder.
            classes.append(cls)
            if ntype == "record_declaration":
                params = node.child_by_field_name("parameters")
                for param in params.children if params is not None else []:
                    pname = param.child_by_field_name("name")
                    if param.type == "formal_parameter" and pname is not None:
                        cls.fields.add(_node_text(pname, raw_bytes))
            body = node.child_by_field_name("body")
            if body is not None:
                for child in body.children:
                    walk(child, cls)
            cls.lcom = compute_lcom(cls.fields, cls.methods)
            return

        if ntype == "field_declaration" and current_class is not None:
            modifiers = next((c for c in node.children if c.type == "modifiers"), None)
            if modifiers is not None and "static" in _node_text(modifiers, raw_bytes).split():
                return  # static members (loggers, constants) are not instance state (#22)
            for child in node.children:
                if child.type == "variable_declarator":
                    vname = child.child_by_field_name("name")
                    if vname is not None:
                        current_class.fields.add(_node_text(vname, raw_bytes))
            return

        if ntype in ("method_declaration", "constructor_declaration"):
            name_node = node.child_by_field_name("name")
            mname = _node_text(name_node, raw_bytes) if name_node else "<init>"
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
        package_name=package_name,
        imports=imports,
        import_lines=import_lines,
        classes=classes,
        methods=all_methods,
        loc=_count_non_blank_loc(text),
        total_lines=len(text.splitlines()) or 1,
        lcom=file_lcom,
    )


def _strip_quotes(s: str) -> str:
    return s.strip().strip("'\"`")


def _parse_typescript(sf: SourceFile, raw_bytes: bytes, text: str) -> ParsedFile:
    parser = _get_cached_parser(sf.language)
    tree = parser.parse(raw_bytes)
    root = tree.root_node

    imports: list[str] = []
    import_lines: dict[str, int] = {}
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

    def walk(node: Node, current_class: ClassInfo | None = None) -> None:
        ntype = node.type

        if ntype in ("import_statement", "export_statement"):
            source_node = node.child_by_field_name("source")
            if source_node is not None:
                spec = _strip_quotes(_node_text(source_node, raw_bytes))
                if spec:
                    imports.append(spec)
                    import_lines[spec] = node.start_point[0] + 1
            # Still walk export_statement declaration children (e.g. `export class Foo`)
            if ntype == "import_statement":
                return

        if ntype in ("class_declaration", "abstract_class_declaration"):
            name_node = node.child_by_field_name("name")
            cname = _node_text(name_node, raw_bytes) if name_node else "AnonymousClass"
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

        if ntype == "public_field_definition" and current_class is not None:
            name_node = node.child_by_field_name("name")
            value = node.child_by_field_name("value")
            if name_node is not None and value is not None and value.type == "arrow_function":
                add_method(_node_text(name_node, raw_bytes), node, value.child_by_field_name("body"), current_class)
            elif name_node is not None:
                current_class.fields.add(_node_text(name_node, raw_bytes))
            return  # never descend into the type annotation: inline object types are not fields (#22)

        if ntype == "property_signature" and current_class is not None and node.parent is not None and node.parent.type == "class_body":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                current_class.fields.add(_node_text(name_node, raw_bytes))
            return

        if ntype == "lexical_declaration" and current_class is None:
            for decl in node.children:
                value = decl.child_by_field_name("value") if decl.type == "variable_declarator" else None
                name_node = decl.child_by_field_name("name") if decl.type == "variable_declarator" else None
                if value is not None and name_node is not None and value.type == "arrow_function":
                    add_method(_node_text(name_node, raw_bytes), decl, value.child_by_field_name("body"), None)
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
        imports=imports,
        import_lines=import_lines,
        classes=classes,
        methods=all_methods,
        loc=_count_non_blank_loc(text),
        total_lines=len(text.splitlines()) or 1,
        lcom=file_lcom,
    )


def parse_source_file(sf: SourceFile) -> ParsedFile:
    """Parse a single source file deterministically with the plugin of its language.

    Raises ValueError for a language without a plugin, so a new extension can never fall through
    to another language's parser.
    """
    from engine.languages import plugin_for

    raw_bytes = sf.abs_path.read_bytes()
    text = raw_bytes.decode("utf-8", errors="replace")
    return plugin_for(sf.language).parse(sf, raw_bytes, text)


_ARCHUNIT_RULE_RE = re.compile(
    # [^;] keeps a match inside one statement; [\s\S] let it splice two rules into one
    r"noClasses\(\)[^;]{0,400}?resideInAPackage\(\"([^\"]+)\"\)[^;]{0,300}?dependOnClassesThat\(\)[^;]{0,200}?resideInAPackage\(\"([^\"]+)\"\)",
    re.MULTILINE,
)


def extract_archunit_rules(archunit_files: list[Path], repo_root: Path) -> list[ArchUnitRule]:
    """Detect existing ArchUnit rules in test files to compare intended vs. actual architecture."""
    rules: list[ArchUnitRule] = []
    for path in archunit_files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "@ArchTest" not in text and "ArchRule" not in text and "noClasses()" not in text:
            continue
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        for idx, match in enumerate(_ARCHUNIT_RULE_RE.finditer(text), start=1):
            line = text[: match.start()].count("\n") + 1
            src_pkg = match.group(1).replace("..", "").strip(".")
            tgt_pkg = match.group(2).replace("..", "").strip(".")
            rules.append(
                ArchUnitRule(
                    file=rel,
                    line=line,
                    rule_name=f"archunit:{Path(rel).stem}#{idx}",
                    forbidden_source_pkg=src_pkg or None,
                    forbidden_target_pkg=tgt_pkg or None,
                    raw_snippet=match.group(0)[:240].replace("\n", " "),
                )
            )
    return rules


_STRING_CONST = re.compile(r'static\s+final\s+String\s+([A-Z_][A-Z0-9_]*)\s*=\s*"([^"*]+)"\s*;')
_EXTENDS = re.compile(r"class\s+\w+\s+extends\s+(\w+)")
_MODULE_PACKAGE = re.compile(r"getModulePackage\s*\(\s*\)\s*\{\s*return\s+([^;]+);", re.S)
_IGNORED = re.compile(r"getIgnoredClasses\s*\(\s*\)\s*\{\s*return\s+Set\.of\(([^)]*)\)", re.S)
_SUBPACKAGE_GETTER = re.compile(r"getModule(Api|Domain|Dto|Web|Service|Repository)Subpackage\s*\(")


def extract_module_api_rules(archunit_files: list[Path], repo_root: Path) -> list[ModuleApiRule]:
    """Read module-access boundaries declared as ArchUnit test hierarchies (#5).

    Generic over the Artemis pattern: an abstract base test whose check uses
    `getModule<Api|Domain|Dto>Subpackage()` defines the allowed subpackages; each concrete
    subclass names its module via `getModulePackage()` (string constants are resolved) and may
    whitelist classes via `getIgnoredClasses()`.
    """
    texts: dict[Path, str] = {}
    for path in archunit_files:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
            # Comments may sit between `{` and `return` (Artemis explains ignore lists inline).
            texts[path] = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
        except OSError:
            continue
    constants: dict[str, str] = {}
    for text in texts.values():
        for name, value in _STRING_CONST.findall(text):
            constants.setdefault(name, value)
    bases: dict[str, tuple[str, ...]] = {}
    for path, text in texts.items():
        if "abstract class" not in text or "getModulePackage" not in text and "getModuleWithSubpackage" not in text:
            continue
        kinds = sorted({k.lower() for k in _SUBPACKAGE_GETTER.findall(text)})
        if {"api"} <= set(kinds) and "resideOutsideOfPackage" in text:
            bases[path.stem] = tuple(kinds)
    rules: list[ModuleApiRule] = []
    for path, text in sorted(texts.items()):
        ext = _EXTENDS.search(text)
        if not ext or ext.group(1) not in bases:
            continue
        expr = _MODULE_PACKAGE.search(text)
        if not expr:
            continue
        pieces = []
        for token in expr.group(1).split("+"):
            token = token.strip()
            if token.startswith('"') and token.endswith('"'):
                pieces.append(token[1:-1])
            elif token in constants:
                pieces.append(constants[token])
            else:
                pieces = []
                break
        module_package = "".join(pieces).strip(".")
        if not module_package:
            continue
        imports = dict(
            (fqn.rsplit(".", 1)[-1], fqn)
            for fqn in re.findall(r"^import\s+([\w.]+);", text, re.M)
        )
        ignored: set[str] = set()
        found = _IGNORED.search(text)
        if found:
            for name in re.findall(r"(\w+)\.class", found.group(1)):
                ignored.add(imports.get(name, name))
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        line = text[: expr.start()].count("\n") + 1
        rules.append(ModuleApiRule(module_package, bases[ext.group(1)], frozenset(ignored), rel, line))
    return rules
