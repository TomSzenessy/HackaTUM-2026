"""Which files a test reaches through the code it calls, not only through the files it imports (#90).

A test that imports a package's front door (`engine/intended/__init__.py`) or a dispatcher (`tools/kit/commands.py`)
and calls one of its functions also runs what that function calls in other files. Following imports alone either
misses those files (only direct imports count) or counts far too many (every file a reached file imports, even
when the called code never touches it). This module follows names instead:

- a node is one top-level declaration of a file (a function, class or value), plus the file's own module-level code;
- a test reaches the declarations whose names it uses from the files it imports;
- a reached declaration reaches the declarations its own lines use: names from the files its file imports, and
  names declared in the same file;
- reaching any declaration of a file runs that file's module-level code, which reaches what it uses in turn.

Names are matched as the rest of Studio matches them (`compare.used_names`): a top-level name a file declares and the
other file mentions outside its imports. Lazy imports inside a function body count for that function only.
"""
from bisect import bisect_right
from collections import defaultdict, deque

from studio.compare import used_names

MODULE = None          # the node for a file's module-level code


def _tops(unit):
    """The outermost declarations of a file, ordered by line: [(start, end, name)]. Nested ones belong to them."""
    out = []
    for d in sorted((d for d in unit.decls if d.kind != "member" and not d.owner), key=lambda d: (d.line, -d.end)):
        if out and d.line <= out[-1][1]:
            continue
        out.append((d.line, d.end, d.name))
    return out


class _Lines:
    """Line -> the outermost declaration around it (or MODULE)."""

    def __init__(self, unit):
        self.tops = _tops(unit)
        self.starts = [t[0] for t in self.tops]
        self.names = {name for _, _, name in self.tops}

    def at(self, line):
        i = bisect_right(self.starts, line) - 1
        if i >= 0 and self.tops[i][0] <= line <= self.tops[i][1]:
            return self.tops[i][2]
        return MODULE

    def owner(self, unit, name):
        """The outermost declaration that holds the declaration of `name` (a member belongs to its class)."""
        if name in self.names:
            return name
        d = next((d for d in unit.decls if d.name == name), None)
        return self.at(d.line) if d else MODULE


def symbol_reach(tests, units, edges, test_edges):
    """{file: {test: names reached}} for files a test reaches only through code it calls.

    `tests` and `units` map paths to `Unit`; `edges` are the source-to-source dependencies (pairs), including
    re-exports; `test_edges` the test-to-source ones. Files a test imports itself are not in the result.
    """
    lines = {p: _Lines(u) for p, u in units.items()}
    calls = defaultdict(set)            # (file, declaration) -> {(file, declaration)}
    for a, b in edges:
        if a == b or a not in units or b not in units:
            continue
        for name, at in used_names(units[a], units[b]).items():
            target = (b, lines[b].owner(units[b], name))
            for line in at:
                calls[(a, lines[a].at(line))].add(target)
    for p, u in units.items():          # calls inside one file
        own = lines[p]
        for _, _, name in own.tops:
            for line in u.refs.get(name, ()):
                caller = own.at(line)
                if caller != name:
                    calls[(p, caller)].add((p, name))

    direct = defaultdict(set)
    for t, f in test_edges:
        direct[t].add(f)
    out = defaultdict(lambda: defaultdict(set))
    for t, imported in direct.items():
        if t not in tests:
            continue
        start = [(f, lines[f].owner(units[f], n)) for f in imported if f in units for n in used_names(tests[t], units[f])]
        seen, queue = set(), deque(start)
        while queue:
            node = queue.popleft()
            if node in seen:
                continue
            seen.add(node)
            path, name = node
            if path not in imported and name is not MODULE:
                out[path][t].add(name)
            queue.extend(calls.get(node, ()))
            if name is not MODULE:
                queue.append((path, MODULE))      # using a file runs its module-level code
    return {p: dict(v) for p, v in out.items()}
