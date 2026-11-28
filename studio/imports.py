"""The import statements of one tree-sitter node, per language family: what a file says it uses."""
import re
from dataclasses import dataclass

from studio.syntax import strings_in, text_of, walk


@dataclass(frozen=True)
class Import:
    spec: str
    line: int
    kind: str = "import"
    names: tuple = ()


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


def _js_imports(node, kind, line):
    """JavaScript and TypeScript: import/export from, require(), dynamic import() and jest/vi mocks."""
    if kind in ("import_statement", "export_statement"):
        source = node.child_by_field_name("source")
        if source is None:
            return None
        names = tuple(sorted({text_of(n) for n in walk(node) if n.type in ("identifier", "type_identifier")}))
        return [Import(strings_in(source), line, "export" if kind == "export_statement" else "import", names)]
    if kind == "call_expression":
        fn, args = node.child_by_field_name("function"), node.child_by_field_name("arguments")
        if fn is not None and args is not None and (fn.type == "import" or text_of(fn) in ("require", "require.resolve", "jest.mock", "vi.mock")):
            first = args.named_children[0] if args.named_children else None
            if first is not None and first.type == "string":
                return [Import(strings_in(first), line, "require")]
    return None


def _python_imports(node, kind, line):
    """Python: import and from ... import."""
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


def _jvm_imports(node, kind, line):
    """Java, Kotlin and Scala: import declarations, with Scala's {A, B} groups."""
    if kind in ("import_declaration", "import_header"):
        text = re.sub(r"^import\s+(static\s+)?", "", " ".join(text_of(node).split())).rstrip(";").strip()
        text = re.sub(r"\s+as\s+\w+$", "", text)
        braces = re.match(r"^(.*)\.\{(.*)\}$", text)
        if braces:
            names = [n.split("=>")[0].strip() for n in braces[2].split(",")]
            return [Import(f"{braces[1]}.{n.replace('_', '*')}", line) for n in names if n]
        return [Import(part.strip().replace("._", ".*"), line) for part in text.split(",") if part.strip()]
    return None


def _go_imports(node, kind, line):
    """Go: one import spec."""
    if kind == "import_spec":
        path, alias = node.child_by_field_name("path"), node.child_by_field_name("name")
        if path is None:
            return []
        spec = strings_in(path)
        return [Import(spec, line, "import", (text_of(alias),) if alias is not None else ())]
    return None


def _rust_imports(node, kind, line):
    """Rust: use declarations and `mod name;` sub-module files."""
    if kind == "use_declaration":
        arg = node.child_by_field_name("argument")
        return [Import(p.replace(" ", ""), line) for p in _rust_paths(arg)] if arg is not None else []
    if kind == "mod_item" and node.child_by_field_name("body") is None:
        name = node.child_by_field_name("name")
        return [Import(text_of(name), line, "mod")] if name is not None else []
    return None


def _csharp_imports(node, kind, line):
    """C#: using directives (global, static, aliases)."""
    if kind == "using_directive":
        text = " ".join(text_of(node).split()).rstrip(";")
        text = re.sub(r"^(global\s+)?using\s+(static\s+)?(unsafe\s+)?", "", text)
        kind_ = "global" if text_of(node).startswith("global") else "import"
        return [Import(text.split("=")[-1].strip(), line, kind_)]
    return None


def _php_imports(node, kind, line):
    """PHP: use declarations (with { } groups) and require/include."""
    if kind == "namespace_use_declaration":
        text = " ".join(text_of(node).split()).rstrip(";")
        text = re.sub(r"^use\s+(function\s+|const\s+)?", "", text)
        group = re.match(r"^(.*?)\\?\s*\{(.*)\}$", text)
        parts = [f"{group[1]}\\{p.strip()}" for p in group[2].split(",")] if group else text.split(",")
        return [Import(re.sub(r"\s+as\s+\w+$", "", p.strip()).lstrip("\\"), line) for p in parts if p.strip()]
    if kind in ("require_expression", "require_once_expression", "include_expression", "include_once_expression"):
        found = [n for n in walk(node) if n.type in ("string_content",)]
        return [Import(text_of(found[-1]), line, "require")] if found else []
    return None


def _ruby_imports(node, kind, line):
    """Ruby: require, require_relative, load, require_dependency and autoload."""
    if kind == "call":
        method, args = node.child_by_field_name("method"), node.child_by_field_name("arguments")
        if method is not None and args is not None and node.child_by_field_name("receiver") is None \
                and text_of(method) in ("require", "require_relative", "load", "require_dependency", "autoload"):
            strings = [n for n in args.named_children if n.type == "string"]
            if strings:
                return [Import(strings_in(strings[-1]), line, "relative" if text_of(method) == "require_relative" else "require")]
    return None


def _c_imports(node, kind, line):
    """C and C++: #include."""
    if kind == "preproc_include":
        path = node.child_by_field_name("path")
        if path is None:
            return []
        return [Import(text_of(path).strip("\"<>"), line, "system" if path.type == "system_lib_string" else "include")]
    return None


def _swift_imports(node, kind, line):
    """Swift: import declarations."""
    if kind == "import_declaration":
        return [Import(text_of(node).split()[-1], line)]
    return None


def _dart_imports(node, kind, line):
    """Dart: import, export and part directives."""
    if kind in ("import_or_export", "part_directive"):
        uris = re.findall(r"['\"]([^'\"]+)['\"]", text_of(node))
        return [Import(uris[0], line)] if uris else []
    return None


# family -> reader of one node: a list of imports, or None when the node is not an import
IMPORT_READERS = {"js": _js_imports, "python": _python_imports, "jvm": _jvm_imports, "go": _go_imports, "rust": _rust_imports,
                  "csharp": _csharp_imports, "php": _php_imports, "ruby": _ruby_imports, "c": _c_imports, "swift": _swift_imports,
                  "dart": _dart_imports}


def read_imports(node, family):
    """Import statements of one node, or None when the node is not an import."""
    read = IMPORT_READERS.get(family)
    return read(node, node.type, node.start_point[0] + 1) if read else None
