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
from studio.languages import BY_ID, IDENTIFIERS, LITERALS, STRINGS

@lru_cache(maxsize=None)
def _parser(grammar):
    """One tree-sitter parser per grammar, not one per file (#77); parsing runs on one thread."""
    return get_parser(grammar)


# Every language with an engine plugin: the engine owns its ParsedFile (classes, methods, LOC, LCOM) (#60).
# Dart has no plugin and keeps the generic parse below.
ENGINE_LANGUAGES = ("java", "typescript", "tsx", "javascript", "python", "c", "cpp",
                    "go", "kotlin", "scala", "csharp", "php", "rust", "ruby", "swift")
# These families resolve imports in the engine; for the rest, Studio's resolvers read `unit.package` from its own walk.
ENGINE_RESOLVED = ("java", "typescript", "tsx", "javascript", "python", "c", "cpp")
IF_LIKE = frozenset({"if_statement", "if_expression", "if", "unless"})
ELIF = frozenset({"elif_clause", "else_if_clause", "elsif"})
TERNARY = frozenset({"conditional_expression", "ternary_expression", "conditional"})
NO_ELSE = TERNARY | {"guard_statement", "when_entry", "when_condition"}  # an `else` there is not a branch of its own
NAMESPACES = frozenset({"namespace_declaration", "file_scoped_namespace_declaration", "namespace_definition"})
WRAPPERS = frozenset({"export_statement", "decorated_definition", "template_declaration", "lexical_declaration", "variable_declarator",
                      "variable_declaration", "type_declaration", "method_signature", "declaration", "ambient_declaration"})
BETWEEN_DOC_AND_CODE = frozenset({"attribute_item", "attribute_list", "attribute", "annotation", "marker_annotation", "modifiers", "decorator",
                                  "preproc_def", "preproc_call"})
TOP_VALUES = frozenset({"const_spec", "var_spec", "const_item", "static_item", "variable_declarator", "assignment", "const_element"})
DECLARING = frozenset({"variable_declarator", "init_declarator", "let_declaration", "short_var_declaration", "variable_declaration", "var_spec",
                       "for_in_clause", "for_statement", "enhanced_for_statement", "foreach_statement", "for_range_loop", "catch_clause",
                       "initialized_variable_definition", "initialized_identifier", "val_definition", "var_definition", "pattern",
                       "property_declaration", "range_clause", "for_clause", "declaration", "for_in_statement"})
PATTERNS = frozenset({"expression_list", "pattern_list", "tuple_pattern", "array_pattern", "object_pattern", "variable_name", "pointer_declarator",
                      "reference_declarator", "array_declarator", "tuple_expression"})
ASSIGNING = frozenset({"assignment", "assignment_expression", "augmented_assignment", "assignment_statement", "compound_assignment_expr",
                       "update_expression", "inc_statement", "dec_statement", "operator_assignment", "augmented_assignment_expression"})


@dataclass(frozen=True)
class Import:
    spec: str
    line: int
    kind: str = "import"
    names: tuple = ()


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


def text_of(node):
    return node.text.decode("utf-8", "replace")


def non_blank(text):
    return sum(1 for line in text.splitlines() if line.strip())


def _clip(text, n):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "…"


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
    return (_clip(text_of(target).strip("'\""), 60), None) if target is not None else (None, None)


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


def _is_else_if(node):
    parent = node.parent
    if parent is None:
        return False
    if parent.type == "else_clause":
        return True
    before = node.prev_sibling
    if before is not None and before.type == "else":
        return True
    if parent.type == "control_structure_body" and parent.prev_sibling is not None and parent.prev_sibling.type == "else":
        return True
    return parent.type == node.type and parent.child_by_field_name("alternative") == node


def _starts_if(node):
    while node is not None:
        if node.type in IF_LIKE:
            return True
        if node.type not in ("control_structure_body", "statements") or not node.named_children:
            return False
        node = node.named_children[0]
    return False


def _boolean_increment(node):
    kind, parent = node.type, node.parent
    if kind in ("conjunction_expression", "disjunction_expression", "logical_and_expression", "logical_or_expression"):
        return int(parent is None or parent.type != kind)
    if kind not in ("binary_expression", "boolean_operator", "binary", "infix_expression"):
        return 0
    op = node.child_by_field_name("operator")
    word = text_of(op) if op is not None else ""
    if word not in ("&&", "||", "??", "and", "or"):
        return 0
    above = parent.child_by_field_name("operator") if parent is not None and parent.type == kind else None
    return int(above is None or text_of(above) != word)


def cognitive(root, lang):
    """SonarSource-style cognitive complexity (approximation: recursion and labelled jumps are ignored).

    Returns the score and the nested blocks that make it up, each with what it would score on its own,
    which is what an "extract this into a method" suggestion needs.
    """
    total, blocks = 0, []
    stack = [(root, 0, ())]
    while stack:
        node, depth, chain = stack.pop()
        kind = node.type
        child_depth = depth

        def add(value, nesting=False):
            nonlocal total
            total += value
            for index in chain:
                blocks[index]["score"] += value
                blocks[index]["nests"] += nesting

        if kind == "else" and not node.child_count:  # a bare `else` keyword (some grammars name it, some do not)
            if node.parent is not None and node.parent.type not in NO_ELSE and not _starts_if(node.next_sibling):
                add(1)
            continue
        if not node.is_named:
            continue
        if kind in lang.branches:
            if kind in IF_LIKE and _is_else_if(node):
                add(1)
            else:
                blocks.append({"start": node.start_point[0] + 1, "end": node.end_point[0] + 1, "score": 0, "nests": 0, "depth": depth, "kind": kind})
                chain = chain + (len(blocks) - 1,)
                add(1 + depth, True)
                child_depth = depth + 1
        elif kind in ELIF:
            add(1)
        elif kind in lang.lambdas and node != root:
            child_depth = depth + 1
        else:
            value = _boolean_increment(node)
            if value:
                add(value)
        stack.extend((child, child_depth, chain) for child in node.children)
    for b in blocks:
        b["alone"] = max(0, b["score"] - b["depth"] * b["nests"])
    return total, blocks


def _conditions(body, limit=8):
    found, stack = [], [body]
    while stack:
        node = stack.pop()
        if node.type in IF_LIKE | ELIF | TERNARY | {"while_statement", "while_expression", "while", "guard_statement", "if_modifier", "unless_modifier"}:
            parts = node.children_by_field_name("condition")        # Swift splits `if let a = b` into several
            if parts:
                raw = node.text[parts[0].start_byte - node.start_byte:parts[-1].end_byte - node.start_byte]
                text = _clip(raw.decode("utf-8", "replace").strip(), 90)
                if text.startswith("(") and text.endswith(")"):
                    text = text[1:-1]
                negate = node.type in ("unless", "unless_modifier", "guard_statement")
                if text not in ("let", "var") and not text.startswith("#"):    # compile-time checks cannot be tested
                    found.append((node.start_point[0] + 1, ("not " if negate else "") + text))
        stack.extend(node.children)
    return sorted(found)[:limit]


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


def _variable_flow(node, declares_by_assigning):
    """Where each local name is declared, assigned and used inside a function."""
    declared, assigned, used = {}, defaultdict(list), defaultdict(list)
    stack = [node]
    while stack:
        n = stack.pop()
        if n.type in IDENTIFIERS and not n.named_child_count:
            if n.type in ("property_identifier", "field_identifier", "type_identifier", "namespace_identifier", "package_identifier"):
                continue
            name, line, at, parent = text_of(n), n.start_point[0] + 1, n, n.parent
            while parent is not None and parent.type in PATTERNS:
                at, parent = parent, parent.parent
            if name in ("self", "this", "super", "cls") or parent is None:
                continue
            place = next((parent.field_name_for_child(i) for i, c in enumerate(parent.children) if c == at), None)
            is_parameter = "parameter" in parent.type
            if is_parameter and place in (None, "name", "pattern") or parent.type in DECLARING and place in ("name", "pattern", "left", "declarator"):
                declared.setdefault(name, line)
            elif parent.type in ("variable_declaration", "pattern", "initialized_identifier"):
                declared.setdefault(name, line)
            elif parent.type in ASSIGNING and place in ("left", "argument", None) and parent.children and parent.children[0] == at:
                assigned[name].append(line)
                if declares_by_assigning:
                    declared.setdefault(name, line)
            elif place not in ("function", "method", "attribute", "field", "property"):
                used[name].append(line)
        else:
            stack.extend(reversed(n.children))
    return declared, assigned, used


def _extractable(blocks, body_lines, flow):
    """The largest blocks worth moving into their own method, with the values they need and hand back."""
    declared, assigned, used = flow
    out = []
    for b in sorted(blocks, key=lambda b: (-b["score"], b["start"])):
        if b["end"] - b["start"] + 1 >= 0.9 * body_lines or b["score"] < 3 or b["end"] - b["start"] < 2:
            continue
        if any(not (b["end"] < o["start"] or b["start"] > o["end"]) for o in out):
            continue
        inside = lambda lines: any(b["start"] <= l <= b["end"] for l in lines)
        needs = sorted(n for n, at in declared.items() if at < b["start"] and (inside(used.get(n, ())) or inside(assigned.get(n, ()))))
        gives = sorted(n for n, at in declared.items()
                       if (at < b["start"] and inside(assigned.get(n, ())) and any(l > b["end"] for l in used.get(n, ())))
                       or (b["start"] <= at <= b["end"] and any(l > b["end"] for l in used.get(n, ()))))
        out.append({"start": b["start"], "end": b["end"], "score": b["score"], "alone": b["alone"], "needs": needs[:8], "gives": gives[:4]})
        if len(out) == 3:
            break
    return out


def _function(node, lang, path, name, owner):
    body = _body_of(node)
    if body is None:
        return None
    start, end = head_line(node), max(node.end_point[0], body.end_point[0]) + 1
    score, blocks = cognitive(body, lang)
    shape, names = _fingerprint(body)
    lines = sum(1 for l in text_of(body).splitlines() if l.strip())
    return {"file": path, "cls": owner or "", "name": name, "start": start, "end": end, "loc": max(1, lines), "cog": score,
            "tokens": len(shape), "names": names, "hash": hashlib.sha1(" ".join(shape).encode()).hexdigest(),
            "blocks": _extractable(blocks, end - start + 1, _variable_flow(node, lang.id in ("python", "ruby", "php"))) if score >= 8 else [],
            "conditions": _conditions(body)}


def _strings_in(node):
    return text_of(node).strip().strip("\"'`")


def _rust_paths(node, prefix=""):
    """Every path a `use` tree names: use a::{b, c::D} -> a::b, a::c::D."""
    kind = node.type
    join = lambda a, b: f"{a}::{b}" if a and b else a or b
    if kind == "scoped_use_list":
        head = node.child_by_field_name("path")
        prefix = join(prefix, text_of(head) if head is not None else "")
        listed = node.child_by_field_name("list")
        return _rust_paths(listed, prefix) if listed is not None else []
    if kind == "use_list":
        return [p for c in node.named_children for p in _rust_paths(c, prefix)]
    if kind == "use_as_clause":
        path = node.child_by_field_name("path")
        return _rust_paths(path, prefix) if path is not None else []
    if kind == "use_wildcard":
        inner = node.named_children[0] if node.named_children else None
        return [join(join(prefix, text_of(inner)) if inner is not None else prefix, "*")]
    if kind == "self" and prefix:
        return [prefix]
    return [join(prefix, text_of(node))]


def _imports(node, family):
    """Import statements of one node, or None when the node is not an import."""
    kind, line = node.type, node.start_point[0] + 1
    if family == "js":
        if kind in ("import_statement", "export_statement"):
            source = node.child_by_field_name("source")
            if source is None:
                return None
            names = tuple(sorted({text_of(n) for n in _walk(node) if n.type in ("identifier", "type_identifier")}))
            return [Import(_strings_in(source), line, "export" if kind == "export_statement" else "import", names)]
        if kind == "call_expression":
            fn, args = node.child_by_field_name("function"), node.child_by_field_name("arguments")
            if fn is not None and args is not None and (fn.type == "import" or text_of(fn) in ("require", "require.resolve", "jest.mock", "vi.mock")):
                first = args.named_children[0] if args.named_children else None
                if first is not None and first.type == "string":
                    return [Import(_strings_in(first), line, "require")]
        return None
    if family == "python":
        if kind == "import_statement":
            out = []
            for child in node.named_children:
                target = child.child_by_field_name("name") if child.type == "aliased_import" else child
                out.append(Import(text_of(target), line))
            return out
        if kind in ("import_from_statement", "future_import_statement"):
            module = node.child_by_field_name("module_name")
            if module is None:
                return []
            names = tuple(text_of(n.child_by_field_name("name") or n) for n in node.children_by_field_name("name"))
            return [Import("".join(text_of(module).split()), line, "from", names)]
        return None
    if family == "jvm":
        if kind in ("import_declaration", "import_header"):
            text = re.sub(r"^import\s+(static\s+)?", "", " ".join(text_of(node).split())).rstrip(";").strip()
            text = re.sub(r"\s+as\s+\w+$", "", text)
            braces = re.match(r"^(.*)\.\{(.*)\}$", text)
            if braces:
                names = [n.split("=>")[0].strip() for n in braces[2].split(",")]
                return [Import(f"{braces[1]}.{n.replace('_', '*')}", line) for n in names if n]
            return [Import(part.strip().replace("._", ".*"), line) for part in text.split(",") if part.strip()]
        return None
    if family == "go":
        if kind == "import_spec":
            path, alias = node.child_by_field_name("path"), node.child_by_field_name("name")
            if path is None:
                return []
            spec = _strings_in(path)
            return [Import(spec, line, "import", (text_of(alias),) if alias is not None else ())]
        return None
    if family == "rust":
        if kind == "use_declaration":
            arg = node.child_by_field_name("argument")
            return [Import(p.replace(" ", ""), line) for p in _rust_paths(arg)] if arg is not None else []
        if kind == "mod_item" and node.child_by_field_name("body") is None:
            name = node.child_by_field_name("name")
            return [Import(text_of(name), line, "mod")] if name is not None else []
        return None
    if family == "csharp":
        if kind == "using_directive":
            text = " ".join(text_of(node).split()).rstrip(";")
            text = re.sub(r"^(global\s+)?using\s+(static\s+)?(unsafe\s+)?", "", text)
            kind_ = "global" if text_of(node).startswith("global") else "import"
            return [Import(text.split("=")[-1].strip(), line, kind_)]
        return None
    if family == "php":
        if kind == "namespace_use_declaration":
            text = " ".join(text_of(node).split()).rstrip(";")
            text = re.sub(r"^use\s+(function\s+|const\s+)?", "", text)
            group = re.match(r"^(.*?)\\?\s*\{(.*)\}$", text)
            parts = [f"{group[1]}\\{p.strip()}" for p in group[2].split(",")] if group else text.split(",")
            return [Import(re.sub(r"\s+as\s+\w+$", "", p.strip()).lstrip("\\"), line) for p in parts if p.strip()]
        if kind in ("require_expression", "require_once_expression", "include_expression", "include_once_expression"):
            found = [n for n in _walk(node) if n.type in ("string_content",)]
            return [Import(text_of(found[-1]), line, "require")] if found else []
        return None
    if family == "ruby":
        if kind == "call":
            method, args = node.child_by_field_name("method"), node.child_by_field_name("arguments")
            if method is not None and args is not None and node.child_by_field_name("receiver") is None \
                    and text_of(method) in ("require", "require_relative", "load", "require_dependency", "autoload"):
                strings = [n for n in args.named_children if n.type == "string"]
                if strings:
                    return [Import(_strings_in(strings[-1]), line, "relative" if text_of(method) == "require_relative" else "require")]
        return None
    if family == "c":
        if kind == "preproc_include":
            path = node.child_by_field_name("path")
            if path is None:
                return []
            return [Import(text_of(path).strip("\"<>"), line, "system" if path.type == "system_lib_string" else "include")]
        return None
    if family == "swift":
        if kind == "import_declaration":
            return [Import(text_of(node).split()[-1], line)]
        return None
    if family == "dart":
        if kind in ("import_or_export", "part_directive"):
            uris = re.findall(r"['\"]([^'\"]+)['\"]", text_of(node))
            return [Import(uris[0], line)] if uris else []
        return None
    return None


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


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
        for n in _walk(node):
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


def _walk_unit(unit, root, lang):
    """One pass over the tree: declarations, imports, references, strings, methods, fields."""
    path, family = unit.path, lang.family
    refs = defaultdict(list)
    declarations = []                                 # (name, kind, node) outside function bodies
    # node, enclosing type, inside a function, namespace
    stack = [(root, "", False, "")]
    file_namespace = ""
    while stack:
        node, owner, in_function, namespace = stack.pop()
        kind = node.type
        if "comment" in kind or not node.is_named:
            continue
        if kind == "mod_item" and lang.id == "rust":
            markers = _test_markers(node)
            if markers:
                for test_node in (node, *markers):
                    unit.test_lines.update(range(test_node.start_point[0] + 1, test_node.end_point[0] + 2))
                unit.inline_tests = True
                continue
        namespace = namespace or file_namespace
        found = _imports(node, family)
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
        line = node.start_point[0] + 1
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
                    kinds = [n for n in _walk(receiver) if n.type == "type_identifier"]
                    holder = text_of(kinds[0]) if kinds else holder
                record = _function(node, lang, path, name, holder)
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
        if owner and (not in_function or lang.id in ("python", "ruby")):
            for name in _field_names(node, lang.id):
                unit.fields.setdefault(owner, set()).add(name)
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
            continue
        if kind in STRINGS:
            value = _strings_in(node)
            if 4 <= len(value) <= 80 and "\n" not in value and len(unit.strings) < 400:
                unit.strings.setdefault(value, line)
            if kind not in ("template_string", "string", "encapsed_string", "line_string_literal"):
                continue
        if kind == "attribute_item" and re.search(r"cfg\(test\)|#\[(\w+::)?test\]", text_of(node)):
            unit.inline_tests = True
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
