"""The language-neutral code model every stage shares (moved out of analysis/ and parser).

`SourceFile` (a discovered file with its language, module and layer) and `ParsedFile` with
`ClassInfo` / `MethodInfo` (what a language plugin extracts), plus the tree-sitter helpers all
parsers use: cached parsers, node text, non-blank LOC, LCOM and McCabe complexity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Node
from tree_sitter_language_pack import get_parser


@dataclass(frozen=True)
class SourceFile:
    rel_path: str  # POSIX relative path from repo root
    abs_path: Path
    language: str  # a language id of one plugin, e.g. "java", "tsx", "python"
    module: str  # Intended module inferred from folder hierarchy
    layer: str  # Inferred architectural layer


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
    # Lines of imports that exist only for the type checker (`if TYPE_CHECKING:`, `import type`): every
    # import of that spec is type-only. They are dependencies, but they cannot close a runtime circle.
    type_only_lines: frozenset[int] = frozenset()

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
    "switch_case", "case_clause",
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
