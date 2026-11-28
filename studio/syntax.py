"""Text of tree-sitter nodes and a walk over them, shared by `source.py`, `imports.py` and `complexity.py`."""


def text_of(node):
    return node.text.decode("utf-8", "replace")


def clip(text, n):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "…"


def strings_in(node):
    """A string literal without its quotes."""
    return text_of(node).strip().strip("\"'`")


def walk(node):
    """Every node below `node`, `node` first, in source order."""
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))
