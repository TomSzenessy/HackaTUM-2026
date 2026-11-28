"""What connects two files and what they have in common, as line ranges in the whole files.

`links`: the import line, every line that uses an imported name, and where that name is declared.
`same`: passages that are identical, or that have the same structure with different names.
"""
import re
from collections import defaultdict

TRIVIAL = re.compile(r"^\W*$|^(import|from|package|using|#include|require|use)\b|^(//|#(?!include)|/\*|\*|\"\"\"|''')|^(else|try|do|end|pass|return)\W*$")
KEYWORDS = frozenset(
    "abstract and as async await break case catch class const continue def default defer del do elif else elsif end enum except export "
    "extends false final finally fn for foreach from func fun function go guard if impl implements import in instanceof interface is let "
    "loop match mod module mut new nil none not null object of or override package pass private protected protocol pub public raise range "
    "require rescue return select self static struct super switch then this throw throws trait true try type typeof unless until use val "
    "var void when where while with yield".split())
ALIAS = re.compile(r"\b([A-Za-z_$][\w$]*)\s+as\s+([A-Za-z_$][\w$]*)")
TOKEN = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b\d[\w.]*|[A-Za-z_$][\w$]*|\S")


def used_names(source, target):
    """Names `source` takes from `target`: {name: lines of `source` where it appears}."""
    own = {d.name for d in source.decls}
    top = {d.name for d in target.decls if d.kind != "member" and not d.owner}
    found = {n: source.refs[n] for n in sorted(top) if n in source.refs and n not in own}
    if found:
        members = {d.name for d in target.decls if d.kind == "member" and d.owner in found}
        found.update({n: source.refs[n] for n in sorted(members) if n in source.refs and n not in own and len(n) > 3})
    return found


def renamed(source, target, lines, import_line):
    """Names imported under another name (`X as Y`): {X: (Y, lines of `source` where Y appears)}."""
    top = {d.name for d in target.decls if d.kind != "member"}
    found = {}
    for text in lines[import_line - 1:import_line + 30]:
        if not text.strip():
            break
        for name, alias in ALIAS.findall(text):
            if name in top and alias != name and alias in source.refs:
                found[name] = (alias, source.refs[alias])
    return found


def link(source, target, import_line, lines=()):
    """How one file depends on another."""
    names = {name: (name, at) for name, at in used_names(source, target).items()}
    names.update({name: (f"{name} (imported as {alias})", at) for name, (alias, at) in renamed(source, target, lines, import_line).items()})
    uses = []
    for name, (shown, at) in sorted(names.items()):
        declared = next((d for d in target.decls if d.name == name), None)
        if declared:
            uses.append({"name": shown, "lines": [l for l in at if l != import_line],
                         "decl": [declared.line, min(declared.end, declared.line + 40)]})
    return {"line": import_line, "uses": uses}


def _shape(line):
    out = []
    for token in TOKEN.findall(line):
        if token[0] in "\"'`" or token[0].isdigit():
            out.append("L")
        elif (token[0].isalpha() or token[0] in "_$") and token.lower() not in KEYWORDS:
            out.append("I")
        else:
            out.append(token)
    return "".join(out)


def _passages(a, b, minimum, taken_a, taken_b):
    """Maximal runs of equal significant lines. `a` and `b` are [(line number, key)]."""
    keys = [k for _, k in b]
    starts = defaultdict(list)
    for j in range(len(b) - minimum + 1):
        starts[tuple(keys[j:j + minimum])].append(j)
    found, i = [], 0
    while i <= len(a) - minimum:
        best = (0, 0)
        for j in starts.get(tuple(k for _, k in a[i:i + minimum]), [])[:60]:
            size = 0
            while (i + size < len(a) and j + size < len(b) and a[i + size][1] == b[j + size][1]
                   and a[i + size][0] not in taken_a and b[j + size][0] not in taken_b):
                size += 1
            if size > best[0]:
                best = (size, j)
        size, j = best
        if size >= minimum:
            span_a, span_b = [a[i][0], a[i + size - 1][0]], [b[j][0], b[j + size - 1][0]]
            found.append({"a": span_a, "b": span_b, "lines": size})
            taken_a.update(range(span_a[0], span_a[1] + 1))
            taken_b.update(range(span_b[0], span_b[1] + 1))
            i += size
        else:
            i += 1
    return found


def similar(lines_a, lines_b):
    """Passages the two files share, longest evidence first."""
    def significant(lines, key):
        out = []
        for number, line in enumerate(lines, 1):
            text = " ".join(line.split())
            if text and not TRIVIAL.match(text):
                out.append((number, key(text)))
        return out

    taken_a, taken_b, out = set(), set(), []
    for kind, key, minimum in (("identical", str, 3), ("same structure", _shape, 6)):
        a, b = significant(lines_a, key), significant(lines_b, key)
        for passage in _passages(a, b, minimum, taken_a, taken_b):
            # a run of one-word lines with the same shape is not evidence of copying
            span = lines_a[passage["a"][0] - 1:passage["a"][1]]
            if kind == "identical" or sum(len(l.strip()) for l in span) / max(1, len(span)) > 14:
                out.append({"kind": kind, **passage})
    return sorted(out, key=lambda p: (p["a"][0], p["b"][0]))


def compare(a, b, lines_a, lines_b, edges):
    """`edges` maps (source path, target path) to the import line."""
    out = {"a": a.path, "b": b.path, "same": similar(lines_a, lines_b), "links": {}}
    if (a.path, b.path) in edges:
        out["links"]["a"] = link(a, b, edges[(a.path, b.path)], lines_a)
    if (b.path, a.path) in edges:
        out["links"]["b"] = link(b, a, edges[(b.path, a.path)], lines_b)
    covered = lambda side: sum(p[side][1] - p[side][0] + 1 for p in out["same"])
    out["share"] = [round(100 * covered("a") / max(1, len(lines_a))), round(100 * covered("b") / max(1, len(lines_b)))]
    return out
