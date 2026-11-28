"""Turn measurements into exact actions.

Every finding answers four questions: what to change (steps with files, lines and names), why it is
worth it (in plain words, with the time frame of any history), what the code looks like (excerpts), and
what the criterion will read afterwards (computed, not guessed). The server only describes each finding;
the page ranks them with the current thresholds, using the same formula as `priority` below.
"""
import difflib
import posixpath
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from math import sqrt
from statistics import median

import networkx as nx

from engine.analysis.roles import classify_roles
from engine.evaluation.scoring import file_cycle_cuts, module_cycle_cuts
from studio.compare import used_names

base = posixpath.basename
stem = lambda p: base(p).split(".")[0]
parent = posixpath.dirname
words = lambda name: [w for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name)]
VERBS = {"get", "set", "is", "has", "to", "on", "do", "can", "find", "create", "update", "delete", "remove", "add", "build", "make", "handle",
         "load", "save", "check", "validate", "parse", "read", "write", "new", "init", "run", "test", "all", "by", "for", "with", "and", "of",
         "the", "from", "if", "should", "use", "render", "fetch", "send", "apply", "compute", "calculate", "resolve", "process", "convert"}


def plural(count, word, many=None):
    return f"{count:,} {word if count == 1 else many or word + 's'}"


def priority(weight, score, reach, activity):
    gap = 1 - (score if score is not None else 100) / 100
    return weight * (0.35 + 0.65 * gap) * (0.3 + 0.7 * reach) * (0.3 + 0.7 * activity)


def listed(items, limit=4):
    """`a`, `b` and 3 more."""
    items = list(items)
    shown = [f"`{x}`" for x in items[:limit]]
    if len(items) > limit:
        return ", ".join(shown) + f" and {len(items) - limit} more"
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else (shown[0] if shown else "")


def spans(lines, limit=3):
    return "line " + str(lines[0]) if len(lines) == 1 else "lines " + ", ".join(map(str, lines[:limit])) + ("…" if len(lines) > limit else "")


class Context:
    """Everything the finding builders read."""

    def __init__(self, **values):
        self.__dict__.update(values)
        self.out = []
        self.conventions = None
        self.endings = None
        self.paths = sorted(self.units)
        self.idx = {p: i for i, p in enumerate(self.paths)}
        self.n = len(self.paths)
        self.busy = sorted(v for v in self.churn.values() if v > 0)
        self.typical_churn = int(median(self.busy)) if self.busy else 0
        self.per = self.params["perCriterion"]
        self.importers = {p: sorted(self.fg.predecessors(p)) for p in self.paths}
        self.by_file = defaultdict(list)
        for m in self.methods:
            self.by_file[m["file"]].append(m)

    def name(self, path):
        """The file name, with as many folders in front as it takes to mean only this file."""
        if self.endings is None:
            self.endings = Counter("/".join(p.split("/")[-k:]) for p in self.paths for k in range(1, p.count("/") + 2))
        parts = path.split("/")
        return next((end for k in range(1, len(parts) + 1) if self.endings[end := "/".join(parts[-k:])] <= 1), path)

    def main_test(self, path):
        """The test to run for a file: named after it if there is one, else the one using most of it."""
        tests = [t for t in self.tested_by.get(path, ()) if TEST_MARKER.search(base(t).rsplit(".", 1)[0]) and t in self.test_names
                 and not re.search(r"(?i)helper|support|fixture|util|mock|fake", base(t))]
        subject = stem(path).lower()
        return min(tests, key=lambda t: (subject not in base(t).lower(), -self.test_names[t].get(path, 0), t), default=None)

    def add(self, c, key, title, files, why, steps, facts, code=(), after=None, effort="Medium", reach=None, activity=None, **extra):
        files = list(dict.fromkeys(files))
        if reach is None:
            reach = sqrt(max((self.dependents[f] for f in files), default=0) / self.n)
        if activity is None:
            top = max((self.churn.get(f, 0) for f in files), default=0)
            activity = bisect_right(self.busy, top) / len(self.busy) if top and self.busy else 0
        self.out.append({"id": f"{c}:{key}", "c": c, "title": title, "files": [self.idx[f] for f in files], "why": why,
                         "steps": [s for s in steps if s], "facts": facts, "code": list(code), "after": after, "effort": effort,
                         "reach": round(min(1, reach), 3), "activity": round(activity, 3), **extra})

    def used(self, source, target):
        """Names `source` takes from `target`: {name: lines in source}."""
        return used_names(self.units[source], self.units[target])

    def declared_at(self, path, name):
        return next((d for d in self.units[path].decls if d.name == name), None)

    def share(self, part, whole):
        return round(100 * part / whole, 1) if whole else 0.0

    def test_path(self, path):
        """Where a test for this file belongs, learned from how the repository already names its tests."""
        extension = posixpath.splitext(path)[1]
        folders = parent(path).split("/") if parent(path) else []
        if self.conventions is None:
            self.conventions = Counter()
            for source, tests in self.tested_by.items():
                for test in tests:
                    name, subject = base(test), stem(source)
                    at = name.lower().find(subject.lower())
                    if at < 0 or len(subject) < 3 or source == test:
                        continue
                    marker = name[:at] + name[at + len(subject):].rsplit(".", 1)[0]
                    if not TEST_MARKER.search(marker) and "__tests__" not in test:
                        continue                              # a namesake among the tests, not a naming rule
                    a, b = parent(source).split("/"), parent(test).split("/")
                    same = 0
                    while same < min(len(a), len(b)) and a[-1 - same] == b[-1 - same]:
                        same += 1
                    pattern = name[:at] + "{stem}" + name[at + len(subject):]
                    self.conventions[(pattern, tuple(a[:len(a) - same]), tuple(b[:len(b) - same]))] += 1
        for (pattern, here, there), _ in sorted(self.conventions.items(), key=lambda kv: (-kv[1], kv[0])):
            if posixpath.splitext(pattern)[1] == extension and tuple(folders[:len(here)]) == here:
                return "/".join(filter(None, [*there, *folders[len(here):], pattern.replace("{stem}", stem(path))]))
        language, name = self.units[path].language, stem(path)
        folder = parent(path)
        beside = lambda filename: posixpath.join(folder, filename)
        mirrored = lambda old, new, filename: beside(filename).replace(old, new) if old in path else posixpath.join(new.strip("/"), filename)
        defaults = {
            "python": lambda: f"tests/test_{name}.py", "go": lambda: beside(f"{name}_test.go"),
            "java": lambda: mirrored("src/main/", "src/test/", f"{name}Test.java"),
            "kotlin": lambda: mirrored("src/main/", "src/test/", f"{name}Test.kt"),
            "scala": lambda: mirrored("src/main/", "src/test/", f"{name}Test.scala"),
            "ruby": lambda: f"spec/{name}_spec.rb", "php": lambda: f"tests/{name}Test.php", "csharp": lambda: f"tests/{name}Tests.cs",
            "swift": lambda: f"Tests/{name}Tests.swift", "dart": lambda: f"test/{name}_test.dart",
            "c": lambda: f"tests/test_{name}.c", "cpp": lambda: f"tests/test_{name}.cpp", "rust": lambda: path,
        }
        suffix = ".ts" if extension in (".vue", ".svelte") else extension
        proposed = defaults.get(language, lambda: beside(f"{name}.test{suffix}"))()
        head, _, tail = proposed.partition("/")
        if head.lower() in ("test", "tests", "spec"):      # use the test project the repository already has
            homes = Counter("/".join(t.split("/")[:2]) for t in self.test_names
                            if t.count("/") >= 2 and t.split("/")[0].lower() == head.lower() and t.endswith(extension))
            if homes:
                proposed = f"{max(sorted(homes), key=homes.get)}/{tail}"
        return proposed

    def history(self, path, limit=4):
        """The most recent commits that touched a file: [date, subject]."""
        return self.commits.get(path, [])[:limit]

    def changed(self, path):
        count = self.churn.get(path, 0)
        return f"{plural(count, 'time')} {self.window['phrase']}"

    def churn_fact(self, path):
        return ["Changes", self.churn.get(path, 0), f"{self.window['phrase']} · typical file: {self.typical_churn}"]

    def import_excerpt(self, source, target, note=""):
        """The import line and the first lines that use what was imported."""
        line = self.line_of[(source, target)]
        uses = self.used(source, target)
        first = sorted({l for lines in uses.values() for l in lines if l != line})[:3]
        out = [self.src.code(source, line, pad=1, cap=4, note=note or f"imports {stem(target)}")]
        if first and first[0] > line + 2:
            out.append(self.src.code(source, first[0], pad=1, cap=4, note=f"uses {', '.join(list(uses)[:3])}"))
        return out

    def untangle(self, source, target):
        """How to remove one import, chosen from who uses the target and what is taken from it."""
        here, there = self.module_of[source], self.module_of[target]
        a, b = self.label[here], self.label[there]
        uses = self.used(source, target)
        names = list(uses)
        where = f"{self.name(source)} (line {self.line_of[(source, target)]})"
        takes = f"{where} uses {listed(names)} from {self.name(target)}." if names else f"{where} imports {self.name(target)}."
        if not names:
            return takes, (f"It names nothing from that file. If the line only makes sure {stem(target)} gets loaded, "
                           f"move it to the file that starts the program.")
        if source == target or here == there:
            members = [n for n in names if (d := self.declared_at(target, n)) and d.kind == "member"]
            types = [n for n in names if (d := self.declared_at(target, n)) and d.kind == "type"]
            if types:
                offers = f" offering {listed(members, 3)}" if members else ""
                return takes, (f"Declare a small interface{offers} next to {stem(source)}, use it instead of {listed(types, 3)}, "
                               f"and create the concrete object in a file outside the circle.")
            return takes, (f"Move {listed(names, 3)} into a new file that both {stem(source)} and {stem(target)} import, "
                           f"and that imports neither of them.")
        users = self.importers[target]
        from_here = sum(self.module_of[u] == here for u in users)
        members = [n for n in names if (d := self.declared_at(target, n)) and d.kind == "member"]
        behaviour = sum(m["cog"] for m in self.by_file[target])
        if len(users) >= 3 and from_here * 2 > len(users):
            return takes, f"Move {self.name(target)} into {a}: {from_here} of the {len(users)} files that import it are already there."
        if behaviour <= 4:
            return takes, f"{self.name(target)} only holds data or types. Move it into a small shared module that both {a} and {b} import."
        calls = f" with {listed(members, 5)}" if members else (f" for {listed(names, 3)}" if names else "")
        return takes, (f"Declare an interface in {a}{calls}, let {stem(target)} implement it in {b}, and have {stem(source)} "
                       f"depend on the interface.")


def cycles(x):
    roles = classify_roles([u.parsed for u in x.units.values()])
    value = x.criteria["cycles"]["value"]
    modules_now = None
    for scc, cuts, total, imports in module_cycle_cuts(x.graph, roles)[:3]:
        share = sum(1 for p in x.paths if x.module_of[p] in set(scc)) / x.n
        for a, b, edges in cuts[:4 if len(scc) > 3 else 1]:
            pairs = [(e.source_file, e.target_file) for e in edges]
            advice = [x.untangle(s, t) for s, t in pairs[:3]]
            after_value, modules_left = x.cycle_after(pairs)
            if modules_now is None:
                _, modules_now = x.cycle_after([])
            x.add("cycles", f"{a}>{b}", f"Remove the {plural(len(edges), 'import')} from {x.label[a]} to {x.label[b]}",
                  [s for s, _ in pairs] + [t for _, t in pairs],
                  f"{len(scc)} modules currently depend on each other in a circle, so none can be built, tested or changed alone. "
                  f"This is one of the cheapest links to break.",
                  [f"{takes} {how}" for takes, how in advice]
                  + ([f"Repeat for the other {len(edges) - 3} imports listed under Files."] if len(edges) > 3 else [])
                  + [f"Breaking the whole circle takes {plural(total, 'link')} between modules ({plural(imports, 'import')})."],
                  [["Modules in this circle", len(scc), ""],
                   ["Modules in any circle", modules_now, f"after this fix: {modules_left}"], ["Imports to change", len(edges), ""],
                   ["Share of all files", f"{round(100 * share)}%", "live in these modules"]],
                  [c for s, t in pairs[:2] for c in x.import_excerpt(s, t)],
                  after=after_value, effort="Small" if len(edges) <= 2 else "Medium" if len(edges) <= 8 else "Large",
                  reach=sqrt(share), loop=x.module_loop(a, b))
    for _, scc, cuts, total, edges in file_cycle_cuts(x.graph, roles)[:x.per]:
        if not cuts or value is None:
            continue
        pairs = [(c.source_file, c.target_file) for c in cuts[:3]]
        after_value, _ = x.cycle_after([(c.source_file, c.target_file) for c in cuts])
        first = pairs[0]
        x.add("cycles", f"files:{scc[0]}",
              f"Break the circle of {len(scc)} files: start in {x.name(first[0])}",
              [first[0], first[1]] + list(scc)[:40],
              f"These {len(scc)} files import each other, so you cannot understand, test or move one without all the others.",
              [f"{takes} {how}" for takes, how in (x.untangle(s, t) for s, t in pairs)]
              + [f"{plural(total, 'import')} out of {edges} inside this circle {'has' if total == 1 else 'have'} to go."],
              [["Files in the circle", len(scc), ""], ["Imports to remove", total, f"of {edges}"]],
              [c for s, t in pairs[:2] for c in x.import_excerpt(s, t)],
              after=after_value, effort="Small" if total <= 2 else "Medium" if total <= 6 else "Large",
              loop=x.file_loop(*first))


def intended(x):
    violating = Counter()
    for flow in x.flows:
        violating[flow["declared"]] += len(flow["edges"])
    for flow in x.flows[:x.per]:
        declared = flow["declared"]
        edges = flow["edges"]
        files = sorted({e.source_file for e in edges}, key=lambda f: (-x.dependents[f], f))
        targets = Counter(e.target_file for e in edges)
        door = sorted({p for p in x.paths if x.module_of[p] == edges[0].target_module and re.search(r"(^|/)(api|spi|public)(/|$)", p)})
        steps = []
        for e in edges[:3]:
            takes, how = x.untangle(e.source_file, e.target_file)
            if door and e.target_file not in door:
                how = (f"Use the public part of {x.label[e.target_module]} instead (for example {x.name(door[0])}), "
                       f"or move what you need into it.")
            steps.append(f"{takes} {how}")
        if len(edges) > 3:
            steps.append(f"The same change fixes {len(edges) - 3} more imports; {x.name(targets.most_common(1)[0][0])} is the usual target.")
        x.add("intended", f"{flow['rule']}:{flow['from']}>{flow['to']}",
              f"Stop {flow['from']} from importing {flow['to']} ({plural(len(edges), 'import')})", files[:30] + list(targets)[:10],
              f"{flow['message'].rstrip('.')}. {'The project states this rule itself' if flow['declared'] else 'This follows from the folder layering'} "
              f"({flow['rule']}), and these imports break it.",
              steps, [["Imports breaking the rule", len(edges), f"of {violating[declared]} {'declared rule' if declared else 'convention'} violations"], ["Files to touch", len(files), ""]],
              [c for e in edges[:2] for c in x.import_excerpt(e.source_file, e.target_file, "breaks the rule")],
              after=round(100 * (violating[True] - len(edges)) / max(1, x.fg.number_of_edges()), 2) if declared else None,
              effort="Small" if len(edges) <= 3 else "Medium" if len(edges) <= 15 else "Large")


def extraction(x, m):
    """The blocks to pull out of a method until it is within the limit: (steps, marks, score left)."""
    limit, left, steps, marks = x.params["cognitiveLimit"], m["cog"], [], []
    for number, block in enumerate(m["blocks"], 1):
        if left <= limit:
            break
        left -= block["score"]
        needs = f"it needs {listed(block['needs'], 5)} as parameters" if block["needs"] else "it needs no local values"
        gives = f" and must return {listed(block['gives'], 3)}" if block["gives"] else ""
        steps.append(f"Move lines {block['start']}–{block['end']} of {x.name(m['file'])} into a new method; {needs}{gives}. "
                     f"This takes {block['score']} points out of {m['name']}() (the new method scores {block['alone']}).")
        marks.append([block["start"], block["end"], f"move out #{number} (−{block['score']})"])
    if left > limit:
        conditions = [line for line, _ in m["conditions"][:3]]
        steps.append(f"Then flatten what remains: turn the checks at {spans(conditions)} into early returns." if conditions
                     else "Then split the remaining branches into separate methods.")
    elif steps:
        steps.append(f"{m['name']}() then scores {left}, within the limit of {limit}.")
    return steps, marks, left


def cognitive(x):
    limit = x.params["cognitiveLimit"]
    over = [m for m in x.methods if m["cog"] > limit]
    hard = sorted(over, key=lambda m: (-m["cog"] * (1 + x.churn.get(m["file"], 0)), m["file"], m["start"]))
    for m in hard[:x.per]:
        steps, marks, left = extraction(x, m)
        if not steps:
            steps = [f"Turn the checks at {spans([l for l, _ in m['conditions'][:4]] or [m['start']])} into early returns.",
                     "Move each remaining nested branch into a method named after what it decides."]
        x.add("cognitive", f"{m['file']}:{m['name']}:{m['start']}", f"Split {m['name']}() in {x.name(m['file'])}", [m["file"]],
              f"It scores {m['cog']} where {limit} is the limit: a reader has to hold that many nested decisions in mind at once.",
              steps, [["Difficulty score", m["cog"], f"limit {limit}"], ["Lines", m["loc"], f"lines {m['start']}–{m['end']}"],
                      x.churn_fact(m["file"])],
              [x.src.code(m["file"], m["start"], m["end"], cap=80, marks=marks or [[m["start"], m["start"], "this method"]])],
              after=x.share(len(over) - (left <= limit), len(x.methods)),
              effort="Small" if m["loc"] <= 50 else "Medium" if m["loc"] <= 150 else "Large", lines=[m["start"], m["end"]])


def churn(x):
    limit, hot = x.params["cognitiveLimit"], x.params["hotChurn"]
    risky = [p for p in x.paths if x.churn.get(p, 0) >= hot and any(m["cog"] > limit for m in x.by_file[p])]
    ordered = sorted(risky, key=lambda p: (-x.churn[p] * max(m["cog"] for m in x.by_file[p]), p))
    for p in ordered[:x.per]:
        worst = sorted(x.by_file[p], key=lambda m: (-m["cog"], m["start"]))
        top = worst[0]
        detail, marks, _ = extraction(x, top)
        tests = x.tested_by.get(p, [])
        where, main = x.test_path(p), x.main_test(p)
        if p in tests:
            first = f"Run the tests inside {x.name(p)} before you start."
        elif main:
            named = stem(p).lower() in x.name(main).lower()
            first = f"Run {x.name(main)} before you start: it {'tests this file' if named else 'is the test that uses this file most'}."
        elif tests:
            first = f"Run the tests before you start: {plural(len(tests), 'file')} in the test folders use{'s' if len(tests) == 1 else ''} this one."
        else:
            first = f"Write a test first ({'inside ' + x.name(p) if where == p else where}): nothing checks this file today."
        others = [m for m in worst[1:] if m["cog"] > limit][:3]
        x.add("churn", p, f"Simplify {x.name(p)} before changing it again", [p],
              f"It was changed {x.changed(p)}, {round(x.churn[p] / max(1, x.typical_churn), 1)}× more than a typical file, "
              f"and it is hard to read. That combination is where bugs usually appear.",
              [first] + detail[:3] + ([f"Then do the same for {listed([m['name'] + '()' for m in others])} "
                                       f"({spans([m['start'] for m in others])})."] if others else []),
              [x.churn_fact(p), ["Hardest method", top["cog"], f"{top['name']}() · limit {limit}"],
               ["Lines rewritten", x.lines_changed.get(p, 0), x.window["phrase"]]],
              [x.src.code(p, top["start"], top["end"], cap=60, marks=marks or [[top["start"], top["start"], "hardest method"]])],
              after=x.share(len(risky) - 1, x.n), effort="Medium" if x.units[p].parsed.loc <= 600 else "Large", commits=x.history(p))


def tests(x):
    testable = [p for p in x.paths if x.by_file[p]]
    covered = sum(1 for p in testable if p in x.tested_by)
    untested = sorted((p for p in testable if p not in x.tested_by and any(m["cog"] > 0 for m in x.by_file[p])),
                      key=lambda p: (-(1 + x.dependents[p]) * (1 + x.churn.get(p, 0)), p))
    for p in untested[:x.per]:
        key = sorted(x.by_file[p], key=lambda m: (-m["cog"], m["start"]))[:3]
        target = x.test_path(p)
        steps = [f"Add a `#[cfg(test)]` module at the end of {x.name(p)}." if target == p else f"Create {target}."]
        for m in key:
            once = {text: line for line, text in reversed(m["conditions"])}          # each check once, at its first line
            cases = [f"`{text}` (line {line})" for text, line in sorted(once.items(), key=lambda kv: kv[1])[:3]]
            built = m["name"] in (m["cls"], "constructor", "__init__", "initialize", "init")
            name = f"creating a {m['cls']}" if built and m["cls"] else f"{m['name']}()"
            steps.append(f"Test {name} once with each of these true and false: {'; '.join(cases)}." if cases
                         else f"Check that a new {m['cls'] or stem(p)} starts out as expected (line {m['start']})." if built
                         else f"Call {name} with a normal input and check what it returns or changes (line {m['start']}).")
        users = x.dependents[p]
        x.add("tests", p, f"Add a first test for {x.name(p)}", [p],
              f"No test imports it, yet {plural(users, 'file')} depend{'s' if users == 1 else ''} on it directly or indirectly "
              f"and it changed {x.changed(p)}. A mistake here would go unnoticed.",
              steps, [["Files that depend on it", users, ""], x.churn_fact(p), ["Methods", len(x.by_file[p]), ""]],
              [x.src.code(p, key[0]["start"], key[0]["end"], cap=40,
                          marks=[[line, line, "test this case"] for line, _ in key[0]["conditions"][:3]] or None)],
              after=x.share(covered + 1, len(testable)), effort="Small" if len(x.by_file[p]) <= 6 else "Medium", create=target)


def docs(x):
    declaring = [p for p in x.paths if x.units[p].decls]
    explained = sum(1 for p in declaring if x.units[p].about)
    missing = sorted((p for p in declaring if not x.units[p].about), key=lambda p: (-x.dependents[p], -len(x.importers[p]), p))
    for p in missing[:x.per]:
        unit = x.units[p]
        decls = sorted(unit.decls, key=lambda d: (stem(p).lower() != d.name.lower(), d.kind != "type", d.line))
        main = decls[0]
        wanted = Counter(n for user in x.importers[p] for n in x.used(user, p))
        popular = [n for n, _ in wanted.most_common(5) if n != main.name]
        users = x.importers[p]
        x.add("docs", p, f"Explain what {main.name} is for", [p] + users[:8],
              f"{plural(x.dependents[p], 'file')} depend on {x.name(p)}, and a newcomer finds no sentence saying what it does.",
              [f"Add a comment above {main.name} (line {main.line}) with: its job in one sentence, who should use it, and what must stay true.",
               f"Mention {listed(popular)} there: that is what other files actually use." if popular else "",
               f"Used by {listed([x.name(u) for u in users], 3)} — read one of them to describe real usage." if users else ""],
              [["Files that depend on it", x.dependents[p], ""], x.churn_fact(p)],
              [x.src.code(p, main.line, min(main.end, main.line + 14), pad=1, cap=18, marks=[[main.line, main.line, "comment goes above this"]])],
              after=x.share(explained + 1, len(declaring)), effort="Small", draft={"name": main.name, "file": x.idx[p], "line": main.line})


def duplication(x):
    total = sum(u.parsed.loc for u in x.units.values())
    wasted = sum(m["loc"] for g in x.clones for m in g[1:])
    for group in x.clones[:x.per]:
        ordered = sorted(group, key=lambda m: (-x.dependents[m["file"]], m["file"], m["start"]))
        keep, other = ordered[0], ordered[1]
        left = [l.strip() for l in x.src.lines(keep["file"])[keep["start"] - 1:keep["end"]]]
        right = [l.strip() for l in x.src.lines(other["file"])[other["start"] - 1:other["end"]]]
        differ, marks_a, marks_b = [], [], []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            marks_a.append([keep["start"] + i1, keep["start"] + max(i1, i2 - 1), "differs"])
            marks_b.append([other["start"] + j1, other["start"] + max(j1, j2 - 1), "differs"])
            if left[i1:i2] and right[j1:j2]:
                differ.append((left[i1][:60], right[j1][:60], keep["start"] + i1, other["start"] + j1))
        same_file = keep["file"] == other["file"]
        folder = posixpath.commonpath([parent(keep["file"]) or ".", parent(other["file"]) or "."]) if not same_file else ""
        home = (f"Keep one copy in {x.name(keep['file'])}" if same_file or parent(keep["file"]) == parent(other["file"])
                else f"Move one copy into a shared file under {folder or 'a common folder'}/")
        what = ("They are identical apart from layout." if not differ else
                "Turn the differences into parameters: " + "; ".join(f"`{a}` (line {i}) vs `{b}` (line {j})" for a, b, i, j in differ[:2]) + ".")
        marks_a = marks_a or [[keep["start"], keep["end"], "Copied method"]]
        marks_b = marks_b or [[other["start"], other["end"], "Copied method"]]
        x.add("duplication", f"{keep['file']}:{keep['start']}",
              f"Merge the {len(group)} copies of {keep['name']}()", [m["file"] for m in ordered],
              f"The same {keep['loc']} lines exist {len(group)} times. A fix made in one copy is easy to forget in the others.",
              [f"{home}. {what}"] + [f"Replace lines {m['start']}–{m['end']} of {x.name(m['file'])} with a call to it." for m in ordered[1:5]],
              [["Copies", len(group), ""], ["Lines you can delete", sum(m["loc"] for m in ordered[1:]), ""]],
              [x.src.code(keep["file"], keep["start"], keep["end"], cap=40, marks=marks_a),
               x.src.code(other["file"], other["start"], other["end"], cap=40, marks=marks_b)],
              sourceMarks=[{"file": m["file"], "from": m["start"], "to": m["end"], "label": "Copied method"} for m in ordered],
              after=x.share(wasted - sum(m["loc"] for m in group[1:]), total), effort="Small" if keep["loc"] <= 25 else "Medium",
              pair=[x.idx[keep["file"]], x.idx[other["file"]]] if not same_file else None)


def divergence(x):
    for o in x.outliers[:x.per]:
        path = o["file"]
        unit = x.units[path]
        method = next((m for m in x.by_file[path] if m["name"] == o["name"] and m["start"] == o["start"]), None)
        fields = sorted(unit.fields.get(o["cls"], ()))
        used = [f for f in fields if method and f.encode() in method["names"]]
        callers = [n for n in x.importers[path] if o["name"] in x.units[n].refs]
        better = o.get("closest")
        steps = []
        if better:
            steps.append(f"Compare it with {better[1]} in {x.name(better[0])}: its wording and code are closer to that than to {o['cls']}.")
        steps.append(f"It uses none of {o['cls']}'s fields, so it can move without taking state along." if not used else
                     f"It uses {listed(used)} from {o['cls']}; pass {'them' if len(used) > 1 else 'it'} as parameters when you move it.")
        steps.append(f"Move lines {o['start']}–{o['end']} to {x.name(better[0]) if better else 'the class whose data it works on'}, then update "
                     + (f"{listed([x.name(c) for c in callers], 3)}." if callers else "its callers inside this file."))
        steps.append("If it does belong here, leave it: this is a suggestion based on meaning, not a defect.")
        x.add("divergence", f"{path}:{o['name']}:{o['start']}", f"Check whether {o['name']}() belongs in {o['cls']}",
              [path] + ([better[0]] if better else []),
              f"Compared by meaning, it looks unlike the {o['siblings']} other methods of {o['cls']}.",
              steps, [["Unlikeness", o["dist"], f"typical in this class: {o['typical']}"], ["Files calling it", len(callers), "other than its own"]],
              [x.src.code(path, o["start"], o["end"], cap=40, marks=[[o["start"], o["start"], "the odd one out"]])],
              after=x.share(len(x.outliers) - 1, x.checked), effort="Small", lines=[o["start"], o["end"]])


def drift(x):
    for m in x.misplaced[:x.per]:
        p, to = x.paths[m["file"]], m["to"]
        home = x.module_of[p]
        users = x.importers[p]
        uses = [t for t in x.fg.successors(p) if x.module_of[t] == to]
        folder = Counter(parent(x.paths[j]) for j in m["near"] if x.module_of[x.paths[j]] == to)
        destination = folder.most_common(1)[0][0] if folder else x.label[to]
        x.add("drift", p, f"Move {x.name(p)} to {x.label[to]}", [p] + [x.paths[j] for j in m["near"][:6]],
              f"It sits in {x.label[home]}, but {m['similar']} of its {x.params['neighbours']} most similar files are in {x.label[to]} "
              f"and it is linked there {m['links'][0]} times against {m['links'][1]} at home.",
              [f"Move it to {destination}/ next to {listed([x.name(x.paths[j]) for j in m['near'][:3]])}.",
               f"Update the import in {listed([f'{x.name(u)} (line {x.line_of[(u, p)]})' for u in users], 4)}." if users else "Nothing imports it, so no other file changes.",
               f"It already uses {listed([x.name(t) for t in uses])} from there." if uses else "",
               f"If it must stay in {x.label[home]}, add a comment saying why."],
              [["Similar files there", m["similar"], f"of {x.params['neighbours']}"], ["Links there", m["links"][0], f"at home: {m['links'][1]}"]],
              [c for t in uses[:2] for c in x.import_excerpt(p, t)],
              after=x.share(len(x.misplaced) - 1, x.embedded), effort="Small" if len(users) <= 5 else "Medium",
              move={"from": home, "to": to})


def hidden(x):
    spread = Counter()
    for u in x.units.values():
        spread.update(set(u.refs) | set(u.strings))
    for c in x.hidden[:x.per]:
        a, b = c.file_a, c.file_b
        ua, ub = x.units[a], x.units[b]
        texts = sorted((s for s in set(ua.strings) & set(ub.strings) if spread[s] <= 6), key=lambda s: (spread[s], -len(s), s))[:3]
        names = sorted((s for s in set(ua.refs) & set(ub.refs) if len(s) > 6 and spread[s] <= 4), key=lambda s: (spread[s], -len(s), s))[:4]
        together = [[date, subject] for date, subject, others in x.together.get(a, []) if b in others][:4]
        shared = texts + names
        steps = []
        if shared:
            steps.append(f"Both files mention {listed(shared)} — probably the shared assumption. Define it once and import it in both.")
        else:
            steps.append("Read the commits listed below to see what changes in both at once; that is the shared assumption.")
        steps.append(f"Move that definition into the file that owns it, or add a test that fails when {x.name(a)} and {x.name(b)} disagree.")
        marks = lambda u: [[u.strings.get(s) or u.refs[s][0], u.strings.get(s) or u.refs[s][0], f"shared: {s[:24]}"] for s in shared[:3]]
        excerpts = [x.src.code(u.path, found[0][0], pad=2, cap=7, marks=found) for u in (ua, ub) if (found := sorted(marks(u)))]
        x.add("hidden", f"{a}|{b}", f"Make the link between {x.name(a)} and {x.name(b)} visible", [a, b],
              f"They changed together in {plural(c.shared_commits, 'commit')} {x.window['phrase']} "
              f"({round(100 * c.confidence)}% of the changes to the rarer one), but neither imports the other, so nothing warns you when you forget one.",
              steps, [["Changed together", c.shared_commits, x.window["phrase"]], ["How often", f"{round(100 * c.confidence)}%", "of the rarer file's changes"]],
              excerpts, after=x.share(len({f for d in x.hidden if d is not c for f in (d.file_a, d.file_b)}), x.n), effort="Medium", pair=[x.idx[a], x.idx[b]], commits=together)


def clusters(x, path):
    """Groups of methods that call each other or share rare fields: the natural seams of a long file."""
    methods = [m for m in x.by_file[path] if m["name"] not in ("constructor", "__init__", "init", "initialize", m["cls"])]
    fields = {f for names in x.units[path].fields.values() for f in names}
    uses = [{f for f in fields if f.encode() in m["names"]} for m in methods]
    common = {f for f in fields if sum(f in u for u in uses) > max(3, len(methods) * 0.4)}
    root = list(range(len(methods)))

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    by_name = defaultdict(list)
    for i, m in enumerate(methods):
        by_name[m["name"]].append(i)
    for i, m in enumerate(methods):
        for name, targets in by_name.items():
            if name.encode() in m["names"] and len(targets) == 1:
                root[find(i)] = find(targets[0])
        for j in range(i):
            if (uses[i] & uses[j]) - common:
                root[find(i)] = find(j)
    groups = defaultdict(list)
    for i, m in enumerate(methods):
        groups[find(i)].append(m)
    found = sorted(groups.values(), key=lambda g: -sum(m["loc"] for m in g))
    total = sum(m["loc"] for m in methods)
    if found and sum(m["loc"] for m in found[0]) > 0.7 * total:     # everything hangs together: group by subject
        subjects = defaultdict(list)
        for m in methods:
            for w in {w.lower() for w in words(m["name"])} - VERBS - {stem(path).lower()}:
                if len(w) > 2:
                    subjects[w].append(m)
        found, taken = [], set()
        for _, members in sorted(subjects.items(), key=lambda kv: (-sum(m["loc"] for m in kv[1]), kv[0])):
            fresh = [m for m in members if m["start"] not in taken]
            if len(fresh) >= 3 and sum(m["loc"] for m in fresh) < 0.7 * total:
                found.append(fresh)
                taken.update(m["start"] for m in fresh)
    return [(sorted(g, key=lambda m: m["start"]), sorted(set().union(*[{f for f in fields if f.encode() in m["names"]} for m in g]) - common))
            for g in found if len(g) >= 2 and sum(m["loc"] for m in g) >= 40]


TEST_MARKER = re.compile(r"test|spec|(^|[._-])it($|[._-])|IT$", re.I)


def beside(path, word):
    """A new file next to `path`, named in the same style: snake_case, kebab-case or CamelCase."""
    name = path.rsplit("/", 1)[-1]
    first, dot, extension = name.partition(".")
    first = first.strip("_") or first
    if word.lower() in first.lower():
        word = "Support"
    if "-" in first:
        joined = f"{first}-{word.lower()}"
    elif "_" in first or first.islower() and extension.rsplit(".", 1)[-1] in ("py", "rb", "rs", "go", "c", "h", "cc", "cpp", "ex", "exs"):
        joined = f"{first}_{word.lower()}"
    else:
        joined = first + word
    return joined + dot + extension


def length(x):
    limit = x.params["longFile"]
    long_files = [p for p in x.paths if x.units[p].parsed.loc > limit]
    for p in sorted(long_files, key=lambda p: (-x.units[p].parsed.loc * (1 + x.churn.get(p, 0)), p))[:x.per]:
        loc = x.units[p].parsed.loc
        groups = clusters(x, p)[:3]
        steps, marks, moved = [], [], 0
        for members, shared in groups:
            subject = Counter(w for m in members for w in words(m["name"]) if len(w) > 2 and w.lower() not in VERBS
                              and w.lower() != stem(p).lower())
            word = subject.most_common(1)[0][0].capitalize() if subject else "Part"
            size = sum(m["loc"] for m in members)
            moved += size
            names = Counter(m["name"] for m in members)
            steps.append(f"Move {listed([f'{name}()' + (f' ×{count}' if count > 1 else '') for name, count in names.items()], 5)} ({size} lines) "
                         f"into a new file, e.g. {beside(p, word)}"
                         + (f"; they belong together and share {listed(shared, 3)}." if shared else "; they belong together."))
            marks += [[m["start"], m["start"], f"group {len(steps)}"] for m in members[:6]]
        big = sorted(x.by_file[p], key=lambda m: (-m["loc"], m["start"]))[:3]
        types = [d for d in x.units[p].decls if d.kind == "type"]
        if not steps and len(types) > 1:
            steps.append(f"It declares {len(types)} types ({listed([d.name for d in types], 5)}): give each large one its own file.")
        if not steps:
            steps.append(f"Start with the biggest pieces: {listed([m['name'] + '() (' + str(m['loc']) + ' lines)' for m in big])}."
                         if big else "Split it by topic into smaller files.")
        steps.append(f"The file then has about {max(0, loc - moved):,} lines (target: {limit})." if moved else f"Aim for under {limit} lines per file.")
        start = marks[0][0] if marks else (big[0]["start"] if big else 1)
        x.add("length", p, f"Split {x.name(p)} into smaller files", [p],
              f"It has {loc:,} lines of code ({limit} is the target), and it was changed {x.changed(p)}: every change starts with finding the right place.",
              steps, [["Lines", loc, f"target {limit}"], ["Methods", len(x.by_file[p]), ""], x.churn_fact(p)],
              [x.src.code(p, start, start, pad=2, cap=18, marks=marks or [[start, start, "biggest method"]])],
              after=x.share(len(long_files) - 1, x.n), effort="Medium" if loc <= 2 * limit else "Large")


def truth(x):
    types = sum(1 for _ in x.type_files)
    repeated = [(name, files) for name, files in x.repeated if len(files) >= 2]

    def members(path, name):
        return {d.name for d in x.units[path].decls if d.owner == name} | set(x.units[path].fields.get(name, ()))

    scored = []
    for name, files in repeated:
        sets = [members(p, name) for p in files[:6]]
        shared = set.intersection(*sets) if sets else set()
        union = set.union(*sets) if sets else set()
        if not shared and not all(sets):
            continue        # one has no members: a forward declaration or a marker, nothing to tell apart
        scored.append((name, files, shared, len(shared) / len(union) if union else 0))
    scored.sort(key=lambda r: (-(len(r[1]) - 1) * (1 + r[3]), r[0]))
    for name, files, shared, overlap in scored[:x.per]:
        merge = overlap >= 0.4 and len(shared) >= 2
        places = [f"{p}:{x.declared_at(p, name).line}" for p in files[:4] if x.declared_at(p, name)]
        if merge:
            steps = [f"They share {listed(sorted(shared), 5)} ({round(100 * overlap)}% of all members): keep one definition of {name}.",
                     f"Import it in the other {plural(len(files) - 1, 'file')} and delete their copies: {listed(places[1:], 3)}."]
        else:
            renames = [f"`{''.join(w.capitalize() for w in words(base(parent(p)) or stem(p)))}{name}` in {x.name(p)}" for p in files[1:4]]
            steps = [f"They have {'little' if shared else 'nothing'} in common, so they are different things with one name.",
                     f"Keep {name} for the most used one and rename the rest, for example {', '.join(renames)}."]
        x.add("truth", name, f"{'Merge' if merge else 'Rename'} the {len(files)} types called {name}", files[:12],
              f"Someone reading `{name}` cannot tell which of {len(files)} definitions is meant.",
              steps, [["Definitions", len(files), ""], ["Members in common", len(shared), f"{round(100 * overlap)}% overlap"]],
              [x.src.code(p, d.line, min(d.end, d.line + 7), cap=8, marks=[[d.line, d.line, f"{name} #{i + 1}"]])
               for i, p in enumerate(files[:2]) if (d := x.declared_at(p, name))],
              after=x.share(len(repeated) - 1, types), effort="Medium" if merge else "Small",
              pair=[x.idx[files[0]], x.idx[files[1]]])


def blast(x):
    wide = sorted((p for p in x.paths if x.dependents[p] >= x.params["blastShare"] / 100 * x.n), key=lambda p: (-x.rank[p], p))
    for p in wide[:x.per]:
        users = x.importers[p]
        usage = {u: set(x.used(u, p)) for u in users}
        popular = Counter(n for names in usage.values() for n in names)
        light = [u for u, names in usage.items() if 0 < len(names) <= 2]
        steps = []
        if popular:
            top = ", ".join(f"`{n}` ({plural(c, 'file')})" for n, c in popular.most_common(4))
            steps.append(f"Write tests for what the {plural(len(users), 'direct user')} rely on first: {top}.")
        needed = [n for n, _ in Counter(n for u in light for n in usage[u]).most_common(3)]
        if len(light) >= 3 and {d.name for d in x.units[p].decls if d.kind != "member" and not d.owner} - set(needed):
            steps.append(f"{len(light)} of the {len(users)} users need at most two things ({listed(needed)}): move those into a small, stable file or interface they import instead.")
        outward = sorted(x.fg.successors(p), key=lambda t: (-x.dependents[t], t))
        if outward:
            steps.append(f"Reduce what it pulls in: it imports {listed([x.name(t) for t in outward], 3)}, so changes there ripple through it too.")
        steps.append("Treat changes to its public names as breaking changes and review them carefully.")
        first = x.units[p].decls[0] if x.units[p].decls else None
        x.add("blast", p, f"Protect {x.name(p)}, it affects {round(100 * x.dependents[p] / x.n)}% of the code", [p] + users[:10],
              f"{x.dependents[p]:,} of {x.n:,} files depend on it directly or indirectly, so one breaking change here spreads far. "
              f"It changed {x.changed(p)}.",
              steps, [["Files affected", x.dependents[p], f"of {x.n:,}"], ["Direct users", len(users), ""], x.churn_fact(p)],
              [x.src.code(p, first.line, min(first.end, first.line + 9), cap=10)] if first else [],
              after=x.share(len(wide) - 1, x.n), effort="Medium")


def safe_moves(x, moves, limit=None):
    """Moves that do not make things worse: the file is used by someone (not an entry point), its new module needs
    nothing it did not need before, and no new circle between modules appears. Stops after `limit` safe moves; the
    module graph of the accepted state is kept between candidates instead of being rebuilt twice per move (#77)."""
    assigned = dict(x.module_of)

    def module_graph(of):
        g = nx.DiGraph((of[a], of[b]) for a, b in x.fg.edges if of[a] != of[b])
        g.add_nodes_from(of.values())
        return g

    def tangled(g):
        return sum(len(c) for c in nx.strongly_connected_components(g) if len(c) > 1)

    safe = []
    before = module_graph(assigned)
    before_tangled = tangled(before)
    for move in moves:
        if limit is not None and len(safe) >= limit:
            break
        path, to = move[1], move[2]
        if not x.importers[path]:
            continue
        needs = {assigned[t] for t in x.fg.successors(path)} - {to}
        if any(not before.has_edge(to, other) for other in needs):
            continue
        trial = {**assigned, path: to}
        after = module_graph(trial)
        after_tangled = tangled(after)
        if after_tangled > before_tangled:
            continue
        assigned, before, before_tangled = trial, after, after_tangled
        safe.append(move)
    return safe


def boundaries(x):
    for module in x.loose[:x.per]:
        mine = [p for p in x.paths if x.module_of[p] == module["id"]]
        moves = []
        for p in mine:
            links = Counter(x.module_of[t] for t in x.fg.successors(p))
            links.update(x.module_of[s] for s in x.fg.predecessors(p))
            home = links.pop(module["id"], 0)
            if links:
                other, count = links.most_common(1)[0]
                if count >= 3 and count > 2 * home:
                    moves.append((count - home, p, other, count, home))
        moves = safe_moves(x, sorted(moves, key=lambda m: (-m[0], m[1])), limit=6)
        outward = Counter(x.module_of[t] for p in mine for t in x.fg.successors(p) if x.module_of[t] != module["id"])
        if not outward:
            continue
        other, hits = outward.most_common(1)[0]
        mutual = any(x.module_of[s] == other and x.module_of[t] == module["id"] for s, t in x.fg.edges)
        if not moves and not mutual:
            continue                    # one-way use of another module is ordinary layering, and no file is misplaced
        steps = [f"Move {x.name(p)} to {x.label[to]}: {there} of its links go there and only {home} stay in {module['name']}."
                 for _, p, to, there, home in moves[:4]]
        if not moves:
            steps = [f"No single file is clearly in the wrong place. {module['name']} calls into {x.label[other]} {hits} times: "
                     f"merge the two if they are one topic, or put an interface between them."]
        after = x.recompute({p: to for _, p, to, _, _ in moves})
        why = (f"Only {module['cohesion']}% of {module['name']}'s imports stay inside it, so the folder is not a real boundary: "
               f"changing it usually means changing its neighbours.")
        facts = [["Links that stay inside", f"{module['cohesion']}%", f"{module['inside']} of {module['inside'] + module['outside']}"],
                 ["Files in the module", module["files"], ""]]
        files = [m[1] for m in moves] or sorted(mine, key=lambda p: (-sum(x.module_of[t] == other for t in x.fg.successors(p)), p))[:5]
        excerpts = [c for _, p, to, _, _ in moves[:2] for t in sorted(x.fg.successors(p)) if x.module_of[t] == to for c in x.import_excerpt(p, t)[:1]][:3]
        measured = [k for k in ("cohesion", "modularity") if x.criteria[k]["value"] is not None]
        if not measured:
            continue
        first = measured[0]             # one action; it counts for every border check it improves
        x.add(first, module["id"], f"Redraw the border of {module['name']}", files, why, steps, facts, excerpts, after=after[first],
              effort="Medium" if moves else "Large", reach=sqrt(module["files"] / x.n), module=module["id"],
              also={k: after[k] for k in measured[1:]})


BUILDERS = (cycles, intended, cognitive, churn, tests, docs, duplication, divergence, drift, hidden, length, truth, blast, boundaries)


def build(context):
    for builder in BUILDERS:
        builder(context)
    return [f for f in context.out if context.criteria[f["c"]]["value"] is not None]
