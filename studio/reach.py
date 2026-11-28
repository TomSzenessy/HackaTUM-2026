"""Which files a test reaches through the code it calls, not only through the files it imports (#90).

A test that imports a package's front door (`engine/intended/__init__.py`) or a dispatcher (`tools/kit/commands.py`)
and calls one of its functions also runs what that function calls in other files. Following imports alone either
misses those files (only direct imports count) or counts far too many (every file a reached file imports, even
when the called code never touches it). This module follows names instead:

- a node is one top-level declaration of a file (a function, class or value);
- a test reaches the declarations whose names it uses from the files it imports;
- a reached declaration reaches the declarations its own lines use: names from the files its file imports, and
  names declared in the same file.

A name counts where it is written bare (`validate(x)`) or after the other file's own name (`helpers.validate(x)`),
not as the attribute of some object (`obj.validate()`): that calls whatever `obj` is. Module-level code does not
count as a call: registering a function (`register(cmd)`) or an `if __name__ == "__main__":` block runs nothing of
it under a test. Lazy imports inside a function body count for that function only.
"""
import posixpath
import re
from bisect import bisect_right
from collections import defaultdict, deque

from studio.compare import used_names

DOORS = re.compile(r"^(__init__\.py|index\.[cm]?[jt]sx?|mod\.rs|lib\.rs)$")


def _tops(unit):
    """The outermost declarations of a file, ordered by line: [(start, end, name)]. Nested ones belong to them."""
    out = []
    for d in sorted((d for d in unit.decls if d.kind != "member" and not d.owner), key=lambda d: (d.line, -d.end)):
        if out and d.line <= out[-1][1]:
            continue
        out.append((d.line, d.end, d.name))
    return out


class _Lines:
    """Line -> the outermost declaration around it (None at module level)."""

    def __init__(self, unit):
        self.tops = _tops(unit)
        self.starts = [t[0] for t in self.tops]
        self.names = {name for _, _, name in self.tops}

    def at(self, line):
        i = bisect_right(self.starts, line) - 1
        if i >= 0 and self.tops[i][0] <= line <= self.tops[i][1]:
            return self.tops[i][2]
        return None

    def owner(self, unit, name):
        """The outermost declaration that holds the declaration of `name` (a member belongs to its class)."""
        if name in self.names:
            return name
        d = next((d for d in unit.decls if d.name == name), None)
        return self.at(d.line) if d else None


def _text(unit, cache):
    if unit.path not in cache:
        try:
            cache[unit.path] = unit.parsed.source.abs_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            cache[unit.path] = []
    return cache[unit.path]


def _calls(source, target, names, cache):
    """{name: lines} of `names` that `source` calls on `target` itself, not as the attribute of another object."""
    text = _text(source, cache)
    folder = posixpath.basename(posixpath.dirname(target.path))
    stem = posixpath.basename(target.path).split(".")[0]
    own = {stem, folder} if DOORS.match(posixpath.basename(target.path)) else {stem}
    own |= {n for imp in source.imports for n in getattr(imp, "names", ())}       # import ... as alias
    out = {}
    for name, at in names.items():
        kept = []
        for line in at:
            row = text[line - 1] if 0 < line <= len(text) else ""
            for found in re.finditer(r"([\w$]+)?(\s*\.\s*)?\b" + re.escape(name) + r"\b", row):
                if not found.group(2) or found.group(1) in own:
                    kept.append(line)
                    break
        if kept:
            out[name] = kept
    return out


def symbol_reach(tests, units, edges, test_edges):
    """{file: {test: names reached}} for files a test reaches only through code it calls.

    `tests` and `units` map paths to `Unit`; `edges` are the source-to-source dependencies (pairs), including
    re-exports; `test_edges` the test-to-source ones. Files a test imports itself are not in the result.
    """
    cache = {}
    lines = {p: _Lines(u) for p, u in units.items()}
    calls = defaultdict(set)            # (file, declaration) -> {(file, declaration, name used)}
    for a, b in edges:
        if a == b or a not in units or b not in units:
            continue
        for name, at in _calls(units[a], units[b], used_names(units[a], units[b]), cache).items():
            target = (b, lines[b].owner(units[b], name), name)
            for line in at:
                if (caller := lines[a].at(line)) is not None:
                    calls[(a, caller)].add(target)
    for p, u in units.items():          # calls inside one file
        own = lines[p]
        names = {name: u.refs[name] for _, _, name in own.tops if name in u.refs}
        for name, at in _calls(u, u, names, cache).items():
            for line in at:
                caller = own.at(line)
                if caller is not None and caller != name:
                    calls[(p, caller)].add((p, name, name))

    direct = defaultdict(set)
    for t, f in test_edges:
        direct[t].add(f)
    out = defaultdict(lambda: defaultdict(set))
    for t, imported in direct.items():
        if t not in tests:
            continue
        start = [(f, lines[f].owner(units[f], n), n) for f in imported if f in units
                 for n in _calls(tests[t], units[f], used_names(tests[t], units[f]), cache)]
        seen, queue = set(), deque(start)
        while queue:
            path, top, name = queue.popleft()
            if top is None or (path, top, name) in seen:
                continue
            seen.add((path, top, name))
            if path not in imported:
                out[path][t].update({top, name})
            if (path, top) not in seen:
                seen.add((path, top))
                queue.extend(calls.get((path, top), ()))
    return {p: dict(v) for p, v in out.items()}
