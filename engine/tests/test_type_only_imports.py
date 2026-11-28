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
            "export type { Row as R3 } from '../App'\n"
            "export const useData = (): Row[] => []\n"
        ),
    })
    assert _typed(graph) == {("src/App.tsx", "src/lib/data.ts"): False, ("src/lib/data.ts", "src/App.tsx"): True}
    assert graph.file_cycles == [] and graph.module_cycles == []


def test_typescript_type_specifiers_and_shared_lines_stay_runtime_imports(tmp_path):
    graph = _graph(tmp_path, {
        "src/a.ts": "import { b } from './b'\nexport const a = () => b()\n",
        # `import { type A }` still loads './a' under verbatimModuleSyntax
        "src/b.ts": "import { type A } from './a'\nexport const b = () => 1\n",
        "src/c.ts": "import { d } from './d'\nexport type C = number\nexport const c = () => d()\n",
        # one line, two statements: the runtime one keeps the line a runtime import
        "src/d.ts": "import type { E } from './e'; import { c } from './c'\nexport const d = () => c\n",
        "src/e.ts": "export type E = number\n",
    })
    typed = _typed(graph)
    assert typed[("src/b.ts", "src/a.ts")] is False and typed[("src/d.ts", "src/c.ts")] is False
    assert graph.file_cycles == [["src/a.ts", "src/b.ts"], ["src/c.ts", "src/d.ts"]]
