"""How hard a method is to read, and which of its blocks to move out to make it easier.

SonarSource-style cognitive complexity over any tree-sitter grammar in `languages.py`, the conditions worth
turning into early returns, and where each local name is declared, assigned and used, which is what an
"extract this block into a method" step needs to name its parameters and return values.
"""
from collections import defaultdict

from studio.languages import IDENTIFIERS
from studio.syntax import clip, text_of

IF_LIKE = frozenset({"if_statement", "if_expression", "if", "unless"})
ELIF = frozenset({"elif_clause", "else_if_clause", "elsif"})
TERNARY = frozenset({"conditional_expression", "ternary_expression", "conditional"})
NO_ELSE = TERNARY | {"guard_statement", "when_entry", "when_condition"}  # an `else` there is not a branch of its own
DECLARING = frozenset({"variable_declarator", "init_declarator", "let_declaration", "short_var_declaration", "variable_declaration", "var_spec",
                       "for_in_clause", "for_statement", "enhanced_for_statement", "foreach_statement", "for_range_loop", "catch_clause",
                       "initialized_variable_definition", "initialized_identifier", "val_definition", "var_definition", "pattern",
                       "property_declaration", "range_clause", "for_clause", "declaration", "for_in_statement"})
PATTERNS = frozenset({"expression_list", "pattern_list", "tuple_pattern", "array_pattern", "object_pattern", "variable_name", "pointer_declarator",
                      "reference_declarator", "array_declarator", "tuple_expression"})
ASSIGNING = frozenset({"assignment", "assignment_expression", "augmented_assignment", "assignment_statement", "compound_assignment_expr",
                       "update_expression", "inc_statement", "dec_statement", "operator_assignment", "augmented_assignment_expression"})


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


def cognitive(root, lang, separate=lambda node: False):
    """SonarSource-style cognitive complexity (approximation: recursion and labelled jumps are ignored).

    Returns the score and the nested blocks that make it up, each with what it would score on its own,
    which is what an "extract this into a method" suggestion needs. A nested node for which `separate` is true
    (a named inner function, scored and reported as a method of its own) adds nothing here, so it is not counted twice.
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
        if not node.is_named or node != root and separate(node):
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


def conditions(body, limit=8):
    found, stack = [], [body]
    while stack:
        node = stack.pop()
        if node.type in IF_LIKE | ELIF | TERNARY | {"while_statement", "while_expression", "while", "guard_statement", "if_modifier", "unless_modifier"}:
            parts = node.children_by_field_name("condition")        # Swift splits `if let a = b` into several
            if parts:
                raw = node.text[parts[0].start_byte - node.start_byte:parts[-1].end_byte - node.start_byte]
                text = clip(raw.decode("utf-8", "replace").strip(), 90)
                if text.startswith("(") and text.endswith(")"):
                    text = text[1:-1]
                negate = node.type in ("unless", "unless_modifier", "guard_statement")
                if text not in ("let", "var") and not text.startswith("#"):    # compile-time checks cannot be tested
                    found.append((node.start_point[0] + 1, ("not " if negate else "") + text))
        stack.extend(node.children)
    return sorted(found)[:limit]


def variable_flow(node, declares_by_assigning):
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


def extractable(blocks, body_lines, flow):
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
