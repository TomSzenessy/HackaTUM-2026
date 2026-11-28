"""Findings that are wrong when followed are left out; the same checks still find the real problem (#90).

Each test pairs a false alarm a review found with the case the check must keep reporting.
"""
import subprocess
from types import SimpleNamespace

import networkx as nx

from studio import findings, pipeline, resolve
from test_studio import OFFLINE, report, repository


def commit_rounds(repo, rounds, change):
    """`rounds` commits, each written by `change(round)` (a dict of path -> text)."""
    git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
           "-c", "core.hooksPath=/dev/null"]
    for number in range(rounds):
        for rel, text in change(number).items():
            (repo / rel).write_text(text)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", f"round {number}"], check=True)


def covered(data):
    paths, counts = data["files"]["path"], data["files"]["test"]
    return {p for p, n in zip(paths, counts) if n}


def test_a_test_reaches_what_a_front_door_function_calls_but_not_its_uncalled_neighbours(workspace, tmp_path):
    repo = repository(tmp_path, {
        "pkg/__init__.py": "from pkg.engine import run_all\n\n\ndef analyse(value):\n    return run_all(value)\n",
        "pkg/engine.py": ("from pkg.workspace import Workspace\nfrom pkg.orphan import lonely\n\n\n"
                          "def run_all(value):\n    return Workspace().size(value)\n\n\n"
                          "def never_called(value):\n    return lonely(value)\n"),
        "pkg/workspace.py": "class Workspace:\n    def size(self, value):\n        if value:\n            return 1\n        return 0\n",
        "pkg/orphan.py": "def lonely(value):\n    if value:\n        return 2\n    return 0\n",
        "tests/test_pkg.py": "from pkg import analyse\n\n\ndef test_analyse():\n    assert analyse(1) == 1\n",
    })
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    assert {"pkg/__init__.py", "pkg/engine.py", "pkg/workspace.py"} <= covered(data)
    assert "pkg/orphan.py" not in covered(data)                     # imported by a reached file, but nothing calls it
    untested = [f["title"] for f in data["findings"] if f["c"] == "tests"]
    assert untested == ["Add a first test for orphan.py"]


def test_an_import_only_the_type_checker_reads_closes_no_circle():
    result = resolve.Result()
    result.add("a.ts", "b.ts", 1)
    result.add("b.ts", "a.ts", 1, typed=True)
    result.add("c.ts", "d.ts", 1)
    result.add("d.ts", "c.ts", 2, typed=True)
    result.add("d.ts", "c.ts", 5)                                  # a second, runtime import of the same file
    assert set(result.stated().edges) == {("a.ts", "b.ts"), ("c.ts", "d.ts"), ("d.ts", "c.ts")}


def test_files_that_change_together_are_not_hidden_when_linked_tested_together_or_neighbours(workspace, tmp_path):
    repo = repository(tmp_path, {
        "app/__init__.py": "",
        "app/store/__init__.py": "from app.store.rows import write_rows\n",
        "app/store/rows.py": "def write_rows(rows):\n    return list(rows)\n",
        "app/run/__init__.py": "",
        "app/run/main.py": "from app.store import write_rows\n\n\ndef main():\n    return write_rows([1])\n",
        "app/db/__init__.py": "",
        "app/db/table.py": "def insert(rows):\n    return len(rows)\n",
        "app/report/__init__.py": "",
        "app/report/page.py": "def render(rows):\n    return 'cloneDepth'\n",
        # files directly in the top package are one module each, but they sit in one folder
        "app/one.py": "def first(rows):\n    return rows\n",
        "app/two.py": "def second(rows):\n    return rows\n",
        "app/three.py": "def third(rows):\n    return rows['maxCommits']\n",
        "app/four.py": "def fourth(rows):\n    return rows['maxCommits']\n",
        "app/ui/__init__.py": "",
        "app/ui/view.py": "def show(rows):\n    return 'cloneDepth'\n",
        "tests/test_round_trip.py": ("from app.db.table import insert\nfrom app.store.rows import write_rows\n\n\n"
                                     "def test_round_trip():\n    assert insert(write_rows([1])) == 1\n"),
    })
    pairs = [("app/store/rows.py", "app/run/main.py"),             # linked through the package front door
             ("app/store/rows.py", "app/db/table.py"),             # one test imports both
             ("app/one.py", "app/two.py"),                         # one folder, nothing in common: not hidden
             ("app/three.py", "app/four.py"),                      # one folder, one shared key: still reported
             ("app/report/page.py", "app/ui/view.py")]             # nothing connects them: still reported
    commit_rounds(repo, 24, lambda n: {p: (repo / p).read_text().rstrip("\n") + f"\n# {n}\n" for p in pairs[n % len(pairs)]})
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    paths = data["files"]["path"]
    hidden = [{paths[i] for i in f["pair"]} for f in data["findings"] if f["c"] == "hidden"]
    assert sorted(hidden, key=sorted) == [{"app/four.py", "app/three.py"}, {"app/report/page.py", "app/ui/view.py"}]
    steps = {frozenset(paths[i] for i in f["pair"]): f["steps"][0] for f in data["findings"] if f["c"] == "hidden"}
    assert "`cloneDepth`" in steps[frozenset({"app/report/page.py", "app/ui/view.py"})]
    assert "`maxCommits`" in steps[frozenset({"app/three.py", "app/four.py"})]
    assert data["criteria"]["hidden"]["stats"]["tested"] == 1


def test_two_constants_with_one_name_are_not_a_shared_assumption():
    lines = {"a.py": ["WRAPPERS = {'src', 'lib'}"], "b.py": ["WRAPPERS = {'export_statement'}"], "c.py": ["LIMIT = 3"],
             "d.py": ["LIMIT = 3"], "e.py": ["x = LIMIT"], "f.py": ["y = LIMIT"], "g.py": ["LIMIT = 4"]}
    decl = lambda name: SimpleNamespace(name=name, line=1, end=1, owner="")
    declares = {"a.py": "WRAPPERS", "b.py": "WRAPPERS", "c.py": "LIMIT", "d.py": "LIMIT", "g.py": "LIMIT"}
    x = SimpleNamespace(src=SimpleNamespace(lines=lines.get), fg=nx.DiGraph([("e.py", "g.py"), ("f.py", "g.py")]), reexports={},
                        declared_at=lambda p, n: decl(n) if declares.get(p) == n else None)
    assert findings.borrowed(x, "a.py", "b.py", "WRAPPERS")       # two things with one name
    assert not findings.borrowed(x, "c.py", "d.py", "LIMIT")      # the same definition twice: it is shared
    assert findings.borrowed(x, "e.py", "f.py", "LIMIT")          # both take it from g.py, which they import


def test_a_central_file_is_only_flagged_where_its_protection_is_missing(workspace, tmp_path):
    users = {f"app/feature{n}/use.py": ("from app.core.types import Row\nfrom app.core.base import parse\nfrom app.core.hub import route\n\n\n"
                                        f"def run{n}(value):\n    return route(parse(Row(value)))\n") for n in range(4)}
    repo = repository(tmp_path, {
        "app/__init__.py": "", **{f"app/feature{n}/__init__.py": "" for n in range(4)}, "app/core/__init__.py": "",
        "app/core/types.py": "class Row:\n    def __init__(self, value):\n        self.value = value\n",
        "app/core/base.py": "def parse(row):\n    if row.value:\n        return row.value\n    return 0\n",
        "app/core/hub.py": "def route(value):\n    if value > 1:\n        return 'big'\n    return 'small'\n",
        **users,
        "tests/test_base.py": "from app.core.base import parse\nfrom app.core.types import Row\n\n\ndef test_parse():\n    assert parse(Row(2)) == 2\n",
    })
    data = report(pipeline.run(local=str(repo), overrides={**OFFLINE, "blastMinFiles": 1}))["main"]
    flagged = [f for f in data["findings"] if f["c"] == "blast"]
    assert [f["title"].split(",")[0] for f in flagged] == ["Protect hub.py"]       # base.py is tested, types.py has no code
    assert "`route`" in flagged[0]["steps"][0]


def test_a_move_keeps_kind_folders_and_shared_providers_where_they_are():
    graph = nx.DiGraph([("web/pages/Atlas", "web/components/Card"), ("web/pages/Atlas", "web/lib/data"), ("web/App", "web/pages/Atlas"),
                        ("web/components/Card", "web/lib/data"), ("web/App", "web/components/Card"),
                        ("eval/score", "an/forensics"), ("hist/diff", "an/forensics"), ("hist/diff", "eval/score"),
                        ("eval/rank", "an/util"), ("an/util", "eval/score"), ("an/util", "eval/rank")])
    module_of = {p: p.rsplit("/", 1)[0] for p in graph}
    x = SimpleNamespace(fg=graph, module_of=module_of, importers={p: sorted(graph.predecessors(p)) for p in graph},
                        label={m: m.split("/", 1)[-1] for m in module_of.values()})
    moves = [(4, "web/pages/Atlas", "web/components", 2, 0),      # a page is not a component
             (2, "an/forensics", "eval", 1, 0),                    # history uses it too: a shared provider
             (2, "an/util", "eval", 3, 0)]                         # only eval uses it, and it uses eval: belongs there
    assert [m[1] for m in findings.safe_moves(x, moves)] == ["an/util"]


def test_module_level_code_and_attributes_of_other_objects_reach_nothing(workspace, tmp_path):
    repo = repository(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/cli.py": ("from pkg.heavy import crunch\n\n\ndef helper(value):\n    return value\n\n\n"
                       "def main():\n    return crunch(1)\n\n\nif __name__ == '__main__':\n    main()\n"),
        "pkg/heavy.py": "def crunch(value):\n    if value:\n        return 2\n    return 0\n",
        "pkg/front.py": ("from pkg.helpers import fmt\n\n\ndef handle(obj):\n    return obj.validate()\n\n\n"
                         "def show(value):\n    return fmt(value)\n"),
        "pkg/helpers.py": ("def fmt(value):\n    if value:\n        return str(value)\n    return ''\n\n\n"
                           "def validate():\n    if True:\n        return 1\n    return 0\n"),
        "tests/test_cli.py": ("from pkg.cli import helper\nfrom pkg.front import handle\n\n\n"
                              "def test_it():\n    assert helper(1) == 1\n    assert handle(None) is None\n"),
    })
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    assert {"pkg/cli.py", "pkg/front.py"} <= covered(data)
    assert not {"pkg/heavy.py", "pkg/helpers.py"} & covered(data)  # only main() and obj.validate() lead there
