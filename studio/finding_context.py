"""What every finding builder reads (`Context`), and the small wording helpers the builders share."""
import posixpath
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from math import sqrt
from statistics import median

from studio.compare import used_names

base = posixpath.basename
stem = lambda p: base(p).split(".")[0]
parent = posixpath.dirname


def plural(count, word, many=None):
    return f"{count:,} {word if count == 1 else many or word + 's'}"


def listed(items, limit=4):
    """`a`, `b` and 3 more."""
    items = list(items)
    shown = [f"`{x}`" for x in items[:limit]]
    if len(items) > limit:
        return ", ".join(shown) + f" and {len(items) - limit} more"
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else (shown[0] if shown else "")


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
