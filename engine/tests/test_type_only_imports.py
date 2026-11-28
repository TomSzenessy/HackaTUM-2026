"""Imports only the type checker reads are dependencies, but they cannot close a circle (#90)."""

from engine.analysis.dependency_cycles import build_dependency_cycles
from engine.analysis.graph import build_dependency_graph
from engine.tests.test_language_regressions import _parse


def _graph(tmp_path, files):
    return build_dependency_graph(_parse(tmp_path, files))


def _typed(graph):
    return {(e.source_file, e.target_file): e.type_only for e in graph.edges}


def test_python_type_checking_import_is_not_a_circle(tmp_path):
    graph = _graph(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/generic.py": "def resolver():\n    from pkg.resolvers import make\n    return make()\n",
        "pkg/resolvers.py": (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from pkg.generic import Spec\n"
            "def make(spec: 'Spec' = None):\n    return spec\n"
        ),
    })
    assert _typed(graph) == {("pkg/generic.py", "pkg/resolvers.py"): False, ("pkg/resolvers.py", "pkg/generic.py"): True}
    assert graph.file_cycles == []
    assert not any(e.is_cycle for e in graph.edges)
    assert build_dependency_cycles(graph, set()).file_cycles == []


def test_python_else_branch_and_runtime_import_still_count(tmp_path):
    graph = _graph(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "from pkg.b import B\nclass A: pass\n",
        "pkg/b.py": (
            "import typing\n"
            "if typing.TYPE_CHECKING:\n"
            "    from pkg.a import A\n"
            "else:\n"
            "    from pkg.a import A\n"
            "class B: pass\n"
        ),
    })
    assert _typed(graph)[("pkg/b.py", "pkg/a.py")] is False     # the `else` branch runs
    assert graph.file_cycles == [["pkg/a.py", "pkg/b.py"]]
    cycles = build_dependency_cycles(graph, set())
    assert [hop.line for hop in cycles.file_cycles[0].example] == [1, 5]


def test_typescript_type_imports_are_not_a_circle(tmp_path):
    graph = _graph(tmp_path, {
        "src/App.tsx": "import { useData } from './lib/data'\nexport const App = () => useData()\n",
        "src/types.ts": "export type Row = { id: string }\n",
        "src/lib/data.ts": (
            "import type { Row } from '../App'\n"
            "import { type Row as R2 } from '../App'\n"
            "export type { Row as R3 } from '../App'\n"
            "export const useData = (): Row[] => []\n"
        ),
    })
    assert _typed(graph) == {("src/App.tsx", "src/lib/data.ts"): False, ("src/lib/data.ts", "src/App.tsx"): True}
    assert graph.file_cycles == [] and graph.module_cycles == []


def test_typescript_mixed_specifiers_are_a_runtime_import(tmp_path):
    graph = _graph(tmp_path, {
        "src/a.ts": "import { b } from './b'\nexport const a = () => b()\n",
        "src/b.ts": "import { type A, a } from './a'\nexport const b = () => a\n",
    })
    assert _typed(graph) == {("src/a.ts", "src/b.ts"): False, ("src/b.ts", "src/a.ts"): False}
    assert graph.file_cycles == [["src/a.ts", "src/b.ts"]]
