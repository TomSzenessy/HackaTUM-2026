"""Python: packages as modules, Python layer vocabulary, imports by string.

What the generic plugin got wrong for Python, and what this plugin does instead:

- A module is a package, not a folder depth. The import root is found from the `__init__.py` files
  (the outermost package folder is the top package; `backend/app` with `src/` or without). Its
  subpackages are the modules; a subpackage splits again where it is big and holds a subpackage of its own
  with three or more files. Files directly in the top package are one module each when there are four or more of them
  (a flat package such as `httpx/_client.py`, `_models.py`) and one `root` module otherwise. With three
  or more build units (`pyproject.toml`), each unit is one module, and a unit with 40 files or more is split by
  its packages like a single project.
- Layers use Python's vocabulary: the file name first (`models.py`, `crud.py`, `deps.py`, `views.py`),
  then the nearest folder (`routes/`, `services/`), for Django, FastAPI and Flask layouts. `core/` is not a
  layer by itself: it holds configuration and security as often as the domain.
- Imports by string are dependencies too: `importlib.import_module("pkg.mod")`, `__import__("pkg.mod")`
  and Django's `include("app.urls")` with a literal argument.
- Generated or vendored code is not the architecture: Alembic revisions, protobuf stubs.
- The dotted package name is relative to the import root (`app.api.routes`), not the repository root.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from pathlib import PurePosixPath

from tree_sitter import Node

from engine.core.code import ParsedFile, SourceFile
from engine.languages.base import MIN_BUILD_ROOTS, nearest_root
from engine.languages.generic import (
    _COMMON_DECISIONS,
    CONTAINER_DIRS,
    GenericPlugin,
    LanguageSpec,
    _all,
    generic_layer,
    string_content,
    text_of,
)

_ARCH_TEST = re.compile(r"[\w]*(arch|import|layer|depend|bound|struct|modular|contract|convention|rule)[\w]*", re.I)
_RELATIVE_IMPORT = re.compile(r"\.+(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)?")
_DOTTED = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+")
_IMPORT_CALLS = {"import_module", "importlib.import_module", "__import__"}
_INCLUDE_CALLS = {"include", "django.urls.include"}

# a top package splits into modules; a module splits again when it is big and has several parts
SPLIT_FILES = 8
SPLIT_PART_FILES = 3
SPLIT_DEPTH = 3
FLAT_PACKAGE_FILES = 4  # files directly in the top package that make each file a module
BIG_UNIT_FILES = 40  # a build unit this big is split by its packages


def _python_imports(node: Node, src: bytes) -> list[str]:
    if node.type == "call":
        return _string_import(node, src)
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


def _string_import(call: Node, src: bytes) -> list[str]:
    """`import_module("a.b")`, `__import__("a.b")`, `include("a.urls")`: the literal first argument."""
    fn = text_of(call.child_by_field_name("function"), src).replace(" ", "")
    if fn not in _IMPORT_CALLS and fn not in _INCLUDE_CALLS:
        return []
    args = call.child_by_field_name("arguments")
    first = next((c for c in (args.named_children if args is not None else []) if c.type != "comment"), None)
    if first is None or first.type != "string":
        return []
    value = string_content(first, src).strip()
    if fn in _INCLUDE_CALLS:
        return [value] if _DOTTED.fullmatch(value) else []
    relative = fn != "__import__" and _RELATIVE_IMPORT.fullmatch(value) is not None
    return [value] if relative or _DOTTED.fullmatch(value) or value.isidentifier() else []


def _python_namespace(root: Node, src: bytes, rel_path: str) -> str | None:
    parts = rel_path.split("/")[:-1]
    while parts and parts[0] in ("src", "lib"):
        parts = parts[1:]
    return ".".join(parts) or None


def _python_self_fields(cls: Node, src: bytes) -> set[str]:
    out = set()
    for assignment in _all(cls, ("assignment", "augmented_assignment")):
        target = assignment.child_by_field_name("left")
        pending = [target] if target is not None else []
        while pending:
            node = pending.pop()
            if node.type in ("pattern_list", "tuple_pattern", "list_pattern", "list_splat_pattern"):
                pending.extend(node.named_children)
            elif node.type == "attribute" and text_of(node.child_by_field_name("object"), src) in ("self", "cls"):
                name = node.child_by_field_name("attribute")
                if name is not None:
                    out.add(text_of(name, src))
    return out


_TYPE_CHECKING = re.compile(r"(typing\.)?TYPE_CHECKING")


def _python_type_only(node: Node, src: bytes) -> bool:
    """An import inside the body of `if TYPE_CHECKING:` (not its `else`) runs only for the type checker."""
    child, parent = node, node.parent
    while parent is not None:
        if parent.type == "if_statement" and child == parent.child_by_field_name("consequence"):
            condition = parent.child_by_field_name("condition")
            if condition is not None and _TYPE_CHECKING.fullmatch(src[condition.start_byte:condition.end_byte].decode(errors="replace").strip()):
                return True
        if parent.type in ("function_definition", "class_definition"):
            return False
        child, parent = parent, parent.parent
    return False


PYTHON_SPEC = LanguageSpec(
    name="python", grammar="python", extensions=(".py", ".pyi"), prefix="py", strategy="python",
    class_types=("class_definition",), function_types=("function_definition",),
    field_types={"assignment": (), "expression_statement": ("assignment",)},
    import_types=("import_statement", "import_from_statement", "call"), imports=_python_imports,
    decision_types=_COMMON_DECISIONS, bool_types=frozenset({"boolean_operator"}),
    namespace=_python_namespace, self_fields=_python_self_fields,
    build_markers=("pyproject.toml", "setup.py", "setup.cfg"),
    excluded_suffixes=("_test.py", "_pb2.py", "_pb2_grpc.py", "_pb2.pyi", "_pb2_grpc.pyi"), excluded_prefixes=("test_",),
    excluded_names=("conftest.py", "setup.py", "manage.py", "noxfile.py", "fabfile.py"),
    module_depth=2, type_only=_python_type_only,
)

# --- layers -----------------------------------------------------------------------------------

_FILE_LAYERS: tuple[tuple[str, frozenset[str]], ...] = (
    ("web", frozenset({"views", "urls", "routes", "routers", "router", "endpoints", "controllers", "handlers", "resources",
                       "blueprints", "serializers", "forms", "admin", "middleware", "consumers", "deps", "dependencies",
                       "api"})),
    ("service", frozenset({"services", "service", "usecases", "use_cases", "interactors", "tasks", "jobs", "workers"})),
    ("repository", frozenset({"crud", "repositories", "repository", "repos", "dao", "db", "database", "persistence",
                              "queries", "storage", "orm", "managers", "session"})),
    ("domain", frozenset({"models", "entities", "domain", "schemas", "dto", "dtos", "enums", "value_objects"})),
    ("shared", frozenset({"utils", "util", "helpers", "common", "shared", "config", "settings", "constants", "security",
                          "logging", "exceptions", "errors"})),
)


def python_layer(rel_path: str) -> str:
    """The file name decides, then the nearest folder; `core/` alone says nothing."""
    parts = [p.lower() for p in rel_path.split("/")]
    stem = PurePosixPath(parts[-1]).stem
    if stem not in ("__init__", "__main__"):
        for layer, words in _FILE_LAYERS:
            if stem in words:
                return layer
    for folder in reversed(parts[:-1]):
        for layer, words in _FILE_LAYERS:
            if folder in words:
                return layer
    return generic_layer(rel_path) if "core" not in parts[:-1] else "unknown"


# --- packages ---------------------------------------------------------------------------------


def package_dirs(paths: list[str]) -> set[str]:
    return {p.rsplit("/", 1)[0] if "/" in p else "" for p in paths if p.rsplit("/", 1)[-1] == "__init__.py"}


def top_package(dirs: list[str], inits: set[str]) -> int | None:
    """Index in `dirs` of the outermost package folder above a file; None when its own folder is no package."""
    for i in range(len(dirs)):
        if all("/".join(dirs[: k + 1]) in inits for k in range(i, len(dirs))):
            return i
    return None


class PythonPlugin(GenericPlugin):
    def __init__(self) -> None:
        super().__init__(PYTHON_SPEC)

    def is_excluded(self, rel_path: str, filename: str) -> bool:
        return super().is_excluded(rel_path, filename) or "alembic/versions/" in rel_path

    def rule_file_kind(self, filename: str) -> str | None:
        """Test files that may hold PyTestArch / pytest-archon rules (`IntendedContext.config_files["pyarch"]`)."""
        if filename == "conftest.py":
            return "pyarch"
        stem = filename.removesuffix(".py")
        is_test = filename.endswith(".py") and (stem.startswith("test_") or stem.endswith("_test"))
        return "pyarch" if is_test and _ARCH_TEST.fullmatch(stem) else None

    def layer_of(self, rel_path: str, language: str) -> str:
        return python_layer(rel_path)

    def assign_modules(self, files: list[SourceFile], roots: set[str]) -> list[SourceFile]:
        used = {r for f in files if (r := nearest_root(f.rel_path, roots)) is not None}
        if len(used) < MIN_BUILD_ROOTS:
            return self._by_packages(files, "")
        # several build units: each is a module, and a big one is split by its packages like a single project
        groups: dict[str | None, list[SourceFile]] = {}
        for f in files:
            groups.setdefault(nearest_root(f.rel_path, roots), []).append(f)
        out: list[SourceFile] = []
        for root, group in groups.items():
            if root is None:
                out += [replace(f, module=self._module(f.rel_path.split("/")[:-1])) for f in group]
            elif len(group) >= BIG_UNIT_FILES and package_dirs([f.rel_path for f in group]):
                out += self._by_packages(group, root)
            else:
                out += [replace(f, module=f"{self.spec.prefix}:{root or 'root'}") for f in group]
        order = {f.rel_path: i for i, f in enumerate(files)}
        return sorted(out, key=lambda f: order[f.rel_path])

    def _by_packages(self, files: list[SourceFile], base: str) -> list[SourceFile]:
        """Modules from the package structure; `base` is the build unit's folder, put in front of the names."""
        if not files:
            return files
        inits = package_dirs([f.rel_path for f in files])
        dir_lists = [f.rel_path.split("/")[:-1] for f in files]
        common = 0
        while all(len(d) > common for d in dir_lists) and len({d[common] for d in dir_lists}) == 1:
            common += 1
        shared = dir_lists[0][:common]
        located: dict[str, tuple[str, tuple[str, ...]]] = {}  # file -> (top package, folders below it)
        for f, dirs in zip(files, dir_lists):
            i = top_package(dirs, inits)
            if i is not None:
                located[f.rel_path] = ("/".join(dirs[: i + 1]), tuple(dirs[i + 1 :]))
        counts: Counter[tuple[str, tuple[str, ...]]] = Counter()
        own_top: Counter[str] = Counter()
        for top, below in located.values():
            for n in range(len(below) + 1):
                counts[(top, below[:n])] += 1
            if not below:
                own_top[top] += 1
        parts: Counter[tuple[str, tuple[str, ...]]] = Counter()
        for (top, below), n in counts.items():
            if below and n >= SPLIT_PART_FILES:
                parts[(top, below[:-1])] += 1

        def splits(top: str, node: tuple[str, ...]) -> bool:
            if not node:
                return True
            return len(node) < SPLIT_DEPTH and counts[(top, node)] >= SPLIT_FILES and parts[(top, node)] >= 1

        def named(path: list[str]) -> str:
            """Short and stable: without the folders all files share and without `src/`-like wrappers."""
            if len(path) >= len(shared) and path[: len(shared)] == shared:
                path = path[len(shared) :]
            while path and path[0] in CONTAINER_DIRS:
                path = path[1:]
            return f"{self.spec.prefix}:{'/'.join([*([base] if base else []), *path]) or 'root'}"

        out = []
        for f, dirs in zip(files, dir_lists):
            if f.rel_path not in located:
                out.append(replace(f, module=named(dirs) if base else self._module(dirs[common:])))
                continue
            top, below = located[f.rel_path]
            node: tuple[str, ...] = ()
            while len(node) < len(below) and splits(top, node):
                node = below[: len(node) + 1]
            stem = PurePosixPath(f.rel_path).stem
            flat = not node and not below and own_top[top] >= FLAT_PACKAGE_FILES and stem != "__init__"
            out.append(replace(f, module=named([*top.split("/"), *node, *([stem] if flat else [])])))
        return out

    def link(self, parsed_files: list[ParsedFile]) -> list[ParsedFile]:
        """The dotted package name counts from the import root, not from the repository root."""
        py = [pf for pf in parsed_files if pf.source.language == "python"]
        inits = package_dirs([pf.source.rel_path for pf in py])
        out = []
        for pf in parsed_files:
            if pf.source.language == "python":
                dirs = pf.source.rel_path.split("/")[:-1]
                i = top_package(dirs, inits)
                if i is not None:
                    pf = replace(pf, package_name=".".join(dirs[i:]))
            out.append(pf)
        return out
