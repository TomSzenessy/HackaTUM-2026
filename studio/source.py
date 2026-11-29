"""Parse one file into everything the analysis needs: declarations, imports, references and methods.

Java, TypeScript/JavaScript, Python and C/C++ come from `engine.analysis.parser` (the engine's language plugins);
the generic walk here adds what the studio needs on top and covers every other language in `languages.py`.
"""
import hashlib
import re
from functools import lru_cache
from collections import defaultdict
from dataclasses import dataclass, field

from tree_sitter_language_pack import get_parser

from engine.analysis.parser import parse_source_file
from engine.core.code import ClassInfo, MethodInfo, ParsedFile, compute_lcom
from studio import complexity
from studio.imports import read_imports
from studio.languages import BY_ID, IDENTIFIERS, LITERALS, STRINGS
from studio.syntax import clip, strings_in, text_of, walk


@lru_cache(maxsize=None)
def _parser(grammar):
    """One tree-sitter parser per grammar, not one per file (#77); each parse worker process has its own."""
    return get_parser(grammar)


# Every language with an engine plugin: the engine owns its ParsedFile (classes, methods, LOC, LCOM) (#60).
# Dart has no plugin and keeps the generic parse below.
ENGINE_LANGUAGES = ("java", "typescript", "tsx", "javascript", "python", "c", "cpp",
                    "go", "kotlin", "scala", "csharp", "php", "rust", "ruby", "swift")
# These families resolve imports in the engine; for the rest, Studio's resolvers read `unit.package` from its own walk.
ENGINE_RESOLVED = ("java", "typescript", "tsx", "javascript", "python", "c", "cpp")
NAMESPACES = frozenset({"namespace_declaration", "file_scoped_namespace_declaration", "namespace_definition"})
WRAPPERS = frozenset({"export_statement", "decorated_definition", "template_declaration", "lexical_declaration", "variable_declarator",
                      "variable_declaration", "type_declaration", "method_signature", "declaration", "ambient_declaration"})
BETWEEN_DOC_AND_CODE = frozenset({"attribute_item", "attribute_list", "attribute", "annotation", "marker_annotation", "modifiers", "decorator",
                                  "preproc_def", "preproc_call"})
TOP_VALUES = frozenset({"const_spec", "var_spec", "const_item", "static_item", "variable_declarator", "assignment", "const_element"})


@dataclass(frozen=True)
class Decl:
    name: str
    kind: str                     # type | function | value | member
    line: int
    end: int
    owner: str = ""
    namespace: str = ""


@dataclass
class Unit:
    """One source file."""
    parsed: ParsedFile
    imports: list = field(default_factory=list)
    package: str = ""
    namespaces: list = field(default_factory=list)
    decls: list = field(default_factory=list)
    refs: dict = field(default_factory=dict)          # name -> lines, outside import statements
    qualified: list = field(default_factory=list)     # (qualifier, name, line)
    strings: dict = field(default_factory=dict)       # literal -> first line
    fns: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)        # type name -> field names
    about: str = ""
    inline_tests: bool = False
    test_lines: set = field(default_factory=set)      # lines of tests written inside the file

    @property
    def path(self):
        return self.parsed.source.rel_path

    @property
    def language(self):
        return self.parsed.source.language


def non_blank(text):
    return sum(1 for line in text.splitlines() if line.strip())


def script_only(raw):
    """Vue and Svelte: keep the <script> blocks and blank everything else, so line numbers stay true."""
    out = bytearray(re.sub(rb"[^\n]", b" ", raw))
    typed = False
    for m in re.finditer(rb"<script\b([^>]*)>(.*?)</script>", raw, flags=re.S | re.I):
        out[m.start(2):m.end(2)] = m.group(2)
        typed = typed or b"ts" in m.group(1)
    return bytes(out), "typescript" if typed else "javascript"


def _has_function_declarator(node):
    while node is not None:
        if node.type == "function_declarator":
            return True
        node = node.child_by_field_name("declarator") or (node.named_children[-1] if node.named_children else None)
    return False


def name_of(node):
    """(name, owner) of a definition node; name is None for anonymous functions."""
    kind = node.type
    named = node.child_by_field_name("name")
    if kind == "init_declaration":
        return "init", None
    if named is not None:
        return text_of(named), None
    if kind in ("function_definition", "type_definition", "function_declarator"):
        d = node.child_by_field_name("declarator")
        if kind == "function_definition" and not _has_function_declarator(d):
            # `FMT_BEGIN_NAMESPACE namespace fmt {`: tree-sitter reads the macro as a return type and
            # `namespace` as a function name; a C/C++ function always has a parameter list (#57)
            return None, None
        while d is not None and d.type not in ("identifier", "field_identifier", "type_identifier", "qualified_identifier", "destructor_name", "operator_name"):
            d = d.child_by_field_name("declarator") or (d.named_children[-1] if d.named_children else None)
        if d is not None:
            parts = [p for p in re.split(r"::", text_of(d)) if p]
            return (parts[-1], parts[-2] if len(parts) > 1 else None) if parts else (None, None)
    if kind in ("function_declaration", "class_declaration", "object_declaration", "mixin_declaration", "type_alias", "extension_declaration"):
        for child in node.children:
            if child.type in ("simple_identifier", "type_identifier", "identifier"):
                return text_of(child), None
    parent = node.parent
    if parent is None:
        return None, None
    if parent.type in ("variable_declarator", "public_field_definition", "assignment_pattern"):
        target = parent.child_by_field_name("name") or parent.child_by_field_name("left")
    elif parent.type == "field_definition":
        target = parent.child_by_field_name("property")
    elif parent.type == "pair":
        target = parent.child_by_field_name("key")
    elif parent.type == "assignment_expression":
        target = parent.child_by_field_name("left")
        if target is not None and target.type == "member_expression":
            target = target.child_by_field_name("property")
    else:
        target = None
    return (clip(text_of(target).strip("'\""), 60), None) if target is not None else (None, None)


def head_line(node):
    """The line a declaration starts on; some grammars include its doc comment and attributes in the node."""
    for child in node.children:
        if "comment" not in child.type and child.type not in ("attribute_item", "attribute_list", "attributes"):
            return child.start_point[0] + 1
    return node.start_point[0] + 1


def _body_of(node):
    """The part of a function node that holds its code (Dart keeps it in the next sibling)."""
    body = node.child_by_field_name("body")
    if body is not None:
        return body
    if node.type.endswith("_signature"):
        at = node.parent if node.parent is not None and node.parent.type == "method_signature" else node
        sibling = at.next_named_sibling
        return sibling if sibling is not None and sibling.type == "function_body" else None
    return next((c for c in node.children if c.type in ("function_body", "body_statement", "block", "compound_statement")), None)


def _fingerprint(body):
    shape, names, stack = [], [], [body]
    while stack:
        n = stack.pop()
        if "comment" in n.type:
            continue
        if n.type in LITERALS:
            shape.append("L")
        elif n.type in IDENTIFIERS:
            shape.append("I")
            names.append(n.text)
        elif not n.child_count:
            shape.append(n.type)
        else:
            stack.extend(reversed(n.children))
    return shape, set(names)


def _function(node, lang, path, name, owner):
    body = _body_of(node)
    if body is None:
        return None
    start, end = head_line(node), max(node.end_point[0], body.end_point[0]) + 1
    score, blocks = complexity.cognitive(body, lang, lambda n: n.type in lang.functions and bool(name_of(n)[0]))
    shape, names = _fingerprint(body)
    lines = sum(1 for l in text_of(body).splitlines() if l.strip())
    return {"file": path, "cls": owner or "", "name": name, "start": start, "end": end, "loc": max(1, lines), "cog": score,
            "tokens": len(shape), "names": names, "hash": hashlib.sha1(" ".join(shape).encode()).hexdigest(),
            "blocks": complexity.extractable(blocks, end - start + 1, complexity.variable_flow(node, lang.id in ("python", "ruby", "php"))) if score >= 8 else [],
            "conditions": complexity.conditions(body)}


def _package(node, family):
    kind = node.type
    if family == "jvm" and kind in ("package_declaration", "package_header", "package_clause"):
        return re.sub(r"^package\s+|[;{].*$", "", text_of(node).split("\n")[0]).strip()
    if family == "go" and kind == "package_clause":
        return text_of(node).split()[-1]
    if family in ("csharp", "php") and kind in NAMESPACES:
        name = node.child_by_field_name("name")
        return text_of(name).strip() if name is not None else ""
    return None


def _field_names(node, lang_id):
    """Names of the instance fields a node declares."""
    kind = node.type
    if lang_id == "python":
        if kind == "assignment":
            left = node.child_by_field_name("left")
            if left is not None and left.type == "attribute" and text_of(left).startswith("self."):
                return [text_of(left)[5:].split(".")[0]]
        return []
    if lang_id == "ruby":
        return [text_of(node)] if kind == "instance_variable" else []
    if kind in ("field_declaration", "property_declaration", "val_definition", "var_definition", "class_parameter", "declaration"):
        out = []
        for n in walk(node):
            if n.type in ("function_declarator", "function_body", "block", "accessor_list"):
                break
            if n.type in ("field_identifier", "variable_name") or (n.type in ("identifier", "simple_identifier") and n.parent is not None
                    and n.parent.type in ("variable_declarator", "variable_declaration", "pattern", "initialized_identifier", "class_parameter", "val_definition", "var_definition", "property_declaration")):
                out.append(text_of(n).lstrip("$"))
        return out[:6]
    return []


def _clean_comment(blocks):
    lines = []
    for block in blocks:
        for line in block.splitlines():
            line = re.sub(r"^\s*(///|//!|//|/\*+|\*+/|\*|#+)\s?", "", line)
            line = re.sub(r"\*+/\s*$", "", line).strip()
            if line and not line.startswith(("@", "\\param", "\\return")):
                lines.append(line)
    prose = " ".join(lines)
    prose = re.sub(r"\{@\w+\s+([^}]*)\}", r"\1", prose)
    prose = re.sub(r"<see\w*\s+\w+=\"([^\"]*)\"\s*/>", r"\1", prose)
    return re.sub(r"<[^>]+>", "", prose).strip()


def _doc_before(node, lang):
    """The documentation comment attached to a declaration."""
    marker = re.compile(rf"^\s*({lang.doc})")
    at = node
    for _ in range(4):
        leading = []
        inside = [c for child in at.children for c in (child.children if child.type == "attributes" else [child])]
        for child in inside:                            # grammars that keep the comment inside the declaration
            if "comment" in child.type:
                if marker.match(text_of(child)):
                    leading.append(text_of(child))
            elif child.type not in BETWEEN_DOC_AND_CODE:
                break
        if leading:
            return _clean_comment(leading) or "(tags only)"
        found, sibling, edge = [], at.prev_sibling, at.start_point[0]
        while sibling is not None:
            if "comment" in sibling.type:
                if edge - sibling.end_point[0] > 1 or not marker.match(text_of(sibling)):
                    break
                found.append(text_of(sibling))
            elif sibling.type not in BETWEEN_DOC_AND_CODE and sibling.is_named:
                break
            edge, sibling = sibling.start_point[0], sibling.prev_sibling
        if found:
            return _clean_comment(reversed(found)) or "(tags only)"
        inner = next((c for c in at.children if "comment" in c.type and marker.match(text_of(c))), None)
        if inner is not None and at.type in ("decorated_definition",):
            return _clean_comment([text_of(inner)])
        if at.parent is None or not (at.parent.type in WRAPPERS or at.parent.type == "body_statement" and at.prev_sibling is None):
            break
        at = at.parent
    return ""


def _python_docstring(node):
    body = node if node.type == "module" else node.child_by_field_name("body")
    if body is None:
        return ""
    first = next((c for c in body.named_children if "comment" not in c.type), None)
    if first is None:
        return ""
    if first.type == "expression_statement" and first.named_children:
        first = first.named_children[0]
    if first.type not in ("string", "docstring"):
        return ""
    return " ".join(text_of(first).strip().strip("rRuUbBfF").strip("\"'").split())


def _key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _documentation(root, declarations, stem, lang):
    """What the file says about itself: the comment on its main declaration, or the file's own header."""
    ordered = sorted(declarations, key=lambda d: d[2].start_point[0])
    named = next((d[2] for d in ordered if _key(d[0]) == _key(stem)), None)
    candidates = [n for n in (named, ordered[0][2] if ordered else None) if n is not None]
    if lang.id == "python":
        return next(filter(None, [_python_docstring(root), *map(_python_docstring, candidates)]), "")[:360]
    text = next((t for t in (_doc_before(n, lang) for n in candidates) if t), "")
    if not text and lang.id in ("rust", "go"):
        head = []
        for child in root.children:
            if "comment" not in child.type:
                break
            head.append(text_of(child))
        if head and (lang.id == "rust" and head[0].startswith("//!")
                     or lang.id == "go" and len(root.children) > len(head) and root.children[len(head)].type == "package_clause"):
            text = _clean_comment(head)
    if not text and lang.family == "js":                # `/** … */ module.exports = …` or a file header
        statements = [c for c in root.named_children
                      if "comment" not in c.type and c.type != "import_statement" and b"require(" not in c.text[:200]]
        found = (_doc_before(c, lang) for c in statements[:6])
        text = next((t for t in found if t and not t.startswith("Module ")), "")
    return "" if re.match(r"(?i)(copyright|licensed|\(c\) )", text) else text[:360]


def _only_namespace(node):
    body = node.child_by_field_name("body")
    return body is None or all(c.type in ("class", "module", "comment", "call", "assignment") for c in body.named_children)


def _test_markers(node):
    """Rust grammars place test attributes inside the item or just before it."""
    attribute = lambda n: n.type.startswith("attribute")
    marks = [c for c in node.children if attribute(c)]
    before = node.prev_named_sibling
    while before is not None and (attribute(before) or "comment" in before.type):
        marks.append(before)
        before = before.prev_named_sibling
    return [mark for mark in marks if attribute(mark) and re.search(rb"\bcfg\s*\(\s*test\s*\)", mark.text)]


BLANK = "_"                                           # a placeholder in many languages, never a name another file uses


def _mark_rust_tests(unit, node):
    """A Rust `mod` holding `#[cfg(test)]` or `#[test]` is test code inside the file: True when it was marked."""
    markers = _test_markers(node)
    if not markers:
        return False
    for test_node in (node, *markers):
        unit.test_lines.update(range(test_node.start_point[0] + 1, test_node.end_point[0] + 2))
    unit.inline_tests = True
    return True


def _declare(unit, node, lang, owner, in_function, namespace, declarations):
    """Record the type, function or top-level value `node` declares. Returns (line, owner, in_function) for its children."""
    kind, family, line = node.type, lang.family, node.start_point[0] + 1
    if kind in lang.types:
        line = head_line(node)
        name, _ = name_of(node)
        declares = node.child_by_field_name("declaration_kind")
        extension = declares is not None and text_of(declares) == "extension"
        opaque = family == "c" and kind.endswith("_specifier") and node.child_by_field_name("body") is None
        if lang.id == "ruby" and kind == "module" and _only_namespace(node):
            name = ""                                     # reopened in many files only to hold what is inside
        if name and not opaque:
            if not extension:
                unit.decls.append(Decl(name, "type", line, node.end_point[0] + 1, owner, namespace))
                if not in_function:
                    declarations.append((name, "type", node))
            owner = name
    elif kind == "impl_item":
        target = node.child_by_field_name("type")
        owner = text_of(target).split("<")[0] if target is not None else owner
    elif kind in lang.functions:
        name, qualified_owner = name_of(node)
        if name:
            holder = qualified_owner or owner
            receiver = node.child_by_field_name("receiver")
            if receiver is not None and family == "go":
                kinds = [n for n in walk(receiver) if n.type == "type_identifier"]
                holder = text_of(kinds[0]) if kinds else holder
            record = _function(node, lang, unit.path, name, holder)
            if record:
                unit.fns.append(record)
                if not in_function:
                    unit.decls.append(Decl(name, "member" if holder else "function", record["start"], record["end"], holder or "", namespace))
                    declarations.append((name, "function", node))
            in_function = True
        elif kind != "function_definition" or family != "c":
            in_function = True  # an anonymous function; a misread C/C++ macro block stays transparent
    elif not in_function and not owner and kind in TOP_VALUES:
        target = node.child_by_field_name("name") or node.child_by_field_name("left")
        value = node.child_by_field_name("value")
        imported = family == "js" and (b"require(" in node.text[:200]      # an imported name, or another name for one
                                       or value is not None and value.type in ("member_expression", "identifier"))
        if target is not None and target.type in IDENTIFIERS and text_of(target) != BLANK and not imported:
            unit.decls.append(Decl(text_of(target), "value", line, node.end_point[0] + 1, "", namespace))
    return line, owner, in_function


def _reference(unit, node, family, line, refs):
    """Record the qualified names, identifiers and strings `node` uses. True when its children need no visit."""
    kind = node.type
    if kind in ("selector_expression", "qualified_type", "scoped_identifier", "scoped_type_identifier"):
        head = node.child_by_field_name("operand") or node.child_by_field_name("package") or node.child_by_field_name("path")
        tail = node.child_by_field_name("field") or node.child_by_field_name("name")
        if head is not None and tail is not None:
            unit.qualified.append((text_of(head), text_of(tail), line))
    elif family == "php" and kind == "qualified_name":
        unit.qualified.append(("", text_of(node).lstrip("\\"), line))
    if kind in IDENTIFIERS and not node.named_child_count:
        word = text_of(node)
        if word != BLANK:
            seen = refs[word]
            if not seen or seen[-1] != line:
                seen.append(line)
        return True
    if kind in STRINGS:
        value = strings_in(node)
        if 4 <= len(value) <= 80 and "\n" not in value and len(unit.strings) < 400:
            unit.strings.setdefault(value, line)
        if kind not in ("template_string", "string", "encapsed_string", "line_string_literal"):
            return True
    if kind == "attribute_item" and re.search(r"cfg\(test\)|#\[(\w+::)?test\]", text_of(node)):
        unit.inline_tests = True
    return False


def _walk_unit(unit, root, lang):
    """One pass over the tree: declarations, imports, references, strings, methods, fields."""
    family = lang.family
    refs = defaultdict(list)
    declarations = []                                 # (name, kind, node) outside function bodies
    # node, enclosing type, inside a function, namespace
    stack = [(root, "", False, "")]
    file_namespace = ""
    while stack:
        node, owner, in_function, namespace = stack.pop()
        kind = node.type
        if "comment" in kind or not node.is_named or kind == "mod_item" and lang.id == "rust" and _mark_rust_tests(unit, node):
            continue
        namespace = namespace or file_namespace
        found = read_imports(node, family)
        if found is not None:
            unit.imports.extend(found)
            if not (family == "js" and kind in ("export_statement", "call_expression")):
                continue
        package = _package(node, family)
        if package is not None:
            if family in ("jvm", "go"):
                unit.package = ".".join(filter(None, [unit.package if family == "jvm" else "", package]))
                continue
            namespace = package
            unit.namespaces.append(package)
            if kind == "file_scoped_namespace_declaration" or (kind == "namespace_definition" and node.child_by_field_name("body") is None):
                file_namespace = package
        line, owner, in_function = _declare(unit, node, lang, owner, in_function, namespace, declarations)
        if owner and (not in_function or lang.id in ("python", "ruby")):
            for name in _field_names(node, lang.id):
                unit.fields.setdefault(owner, set()).add(name)
        if _reference(unit, node, family, line, refs):
            continue
        stack.extend((child, owner, in_function, namespace) for child in reversed(node.children))
    unit.refs = dict(refs)
    unit.fns.sort(key=lambda f: (f["start"], f["name"]))
    stem = unit.path.rsplit("/", 1)[-1].split(".")[0]
    unit.about = _documentation(root, declarations, stem, lang)


def _generic_parsed(source, unit, text):
    """A ParsedFile for languages the engine does not parse, so the shared graph and role code accept it."""
    methods, classes = [], {}
    for d in unit.decls:
        if d.kind == "type" and d.name not in classes:
            classes[d.name] = ClassInfo(name=d.name, start_line=d.line, end_line=d.end, loc=d.end - d.line + 1,
                                        fields=set(unit.fields.get(d.name, ())))
    for f in unit.fns:
        refs = set()
        for name, lines in unit.refs.items():
            if any(f["start"] <= l <= f["end"] for l in lines):
                refs.add(name)
        info = MethodInfo(class_name=f["cls"] or None, method_name=f["name"], start_line=f["start"], end_line=f["end"], loc=f["loc"],
                          referenced_fields=refs, complexity=1 + f["cog"])
        methods.append(info)
        if f["cls"] in classes:
            classes[f["cls"]].methods.append(info)
    for cls in classes.values():
        cls.lcom = compute_lcom(cls.fields, cls.methods)
    return ParsedFile(source=source, package_name=unit.package or None, imports=[i.spec for i in unit.imports],
                      import_lines={i.spec: i.line for i in reversed(unit.imports)}, classes=list(classes.values()), methods=methods,
                      loc=non_blank("\n".join(l for n, l in enumerate(text.splitlines(), 1) if n not in unit.test_lines)), total_lines=len(text.splitlines()) or 1, lcom=max((c.lcom for c in classes.values()), default=0.0))


def parse(source):
    """Parse one `SourceFile` into a `Unit`."""
    lang = BY_ID[source.language]
    raw = source.abs_path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    engine = parse_source_file(source) if source.language in ENGINE_LANGUAGES else None
    if engine is not None and engine.source.language in BY_ID:
        lang = BY_ID[engine.source.language]
    grammar = lang.grammar
    if lang.id in ("vue", "svelte"):
        raw, grammar = script_only(raw)
    tree = _parser(grammar).parse(raw)
    unit = Unit(parsed=engine or ParsedFile(source, None, [], {}, [], [], 0, 0, 0.0))
    _walk_unit(unit, tree.root_node, lang)
    if engine is None:
        unit.parsed = _generic_parsed(source, unit, text)
    else:
        # CommonJS requires and dynamic imports are imports too; the engine reads only static ones.
        for imp in unit.imports:
            if imp.kind == "require" and imp.spec not in engine.import_lines:
                engine.imports.append(imp.spec)
                engine.import_lines[imp.spec] = imp.line
        if source.language in ENGINE_RESOLVED:
            unit.package = engine.package_name or unit.package
    return unit


def parse_or_none(source):
    """`parse`, or None for a file that cannot be read or parsed (the analysis leaves it out)."""
    try:
        return parse(source)
    except (OSError, RecursionError, ValueError):
        return None
