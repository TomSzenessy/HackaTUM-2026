"""Intended architecture of Python (import-linter, Tach) and Go (internal/) repositories."""

from __future__ import annotations

from pathlib import Path

from engine.intended import analyze_architecture, discover_with_context
from engine.analysis.parser import parse_source_file
from engine.tests.test_architecture_characterization import _write

# web -> services -> repo; repo imports web (breaks the layers), billing and orders import each other.
SHOP = {
    "src/shop/__init__.py": "",
    "src/shop/web/__init__.py": "",
    "src/shop/web/views.py": "from shop.services import orders\n",
    "src/shop/services/__init__.py": "",
    "src/shop/services/orders.py": "from shop.repo import db\nfrom shop.services import billing\n",
    "src/shop/services/billing.py": "from shop.services import orders\n",
    "src/shop/repo/__init__.py": "",
    "src/shop/repo/db.py": "from shop.web import views\n",
}

IMPORTLINTER_INI = """[importlinter]
root_package = shop

[importlinter:contract:layers]
name = Shop layers
type = layers
layers =
    shop.web
    shop.services
    shop.repo

[importlinter:contract:no-repo-web]
name = Repo never touches web
type = forbidden
source_modules =
    shop.repo
forbidden_modules =
    shop.web

[importlinter:contract:independent]
name = Services are independent
type = independence
modules =
    shop.services.orders
    shop.services.billing
"""

PYPROJECT = """[project]
name = "shop"

[tool.importlinter]
root_package = "shop"

[[tool.importlinter.contracts]]
name = "Repo never touches web"
type = "forbidden"
source_modules = ["shop.repo"]
forbidden_modules = ["shop.web"]
"""

TACH = """[[modules]]
path = "shop.web"
depends_on = ["shop.services"]

[[modules]]
path = "shop.services"
depends_on = ["shop.repo"]

[[modules]]
path = "shop.repo"
depends_on = []
"""


def _analyze(tmp_path: Path, files: dict[str, str]):
    _write(tmp_path, files)
    sources, ctx = discover_with_context(tmp_path)
    parsed = [parse_source_file(sf) for sf in sources]
    return analyze_architecture(tmp_path, parsed, ctx)


def _flagged(graph) -> set[tuple[str, str]]:
    return {(e.source_file.rsplit("/", 1)[-1], e.target_file.rsplit("/", 1)[-1]) for e in graph.edges if e.is_archunit_violation}


def test_import_linter_layers_forbidden_and_independence(tmp_path: Path) -> None:
    graph, intended, _ = _analyze(tmp_path, {**SHOP, ".importlinter": IMPORTLINTER_INI})
    rules = [r for r in intended.rules if r.provider == "import-linter"]
    assert len(rules) == 3 + 1 + 2  # three layer pairs, one forbidden, two independence directions
    assert _flagged(graph) == {
        ("db.py", "views.py"),  # repo -> web: layers and forbidden
        ("orders.py", "billing.py"),  # independence
        ("billing.py", "orders.py"),
    }
    assert intended.has_declared_rules


def test_import_linter_in_pyproject(tmp_path: Path) -> None:
    graph, intended, _ = _analyze(tmp_path, {**SHOP, "pyproject.toml": PYPROJECT})
    assert [r.name for r in intended.rules if r.provider == "import-linter"] == [
        "import-linter:pyproject.toml#Repo never touches web"
    ]
    assert _flagged(graph) == {("db.py", "views.py")}


def test_tach_modules_may_only_use_their_dependencies(tmp_path: Path) -> None:
    graph, intended, _ = _analyze(tmp_path, {**SHOP, "tach.toml": TACH})
    rules = [r for r in intended.rules if r.provider == "tach"]
    assert [(r.kind, r.source.label()) for r in rules] == [
        ("only_depends_on", "glob:src/shop/web/*"),
        ("only_depends_on", "glob:src/shop/services/*"),
        ("only_depends_on", "glob:src/shop/repo/*"),
    ]
    assert _flagged(graph) == {("db.py", "views.py")}  # services -> services stays inside one module


def test_go_internal_packages_are_documented_boundaries(tmp_path: Path) -> None:
    files = {
        "go.mod": "module example.com/app\n",
        "service/api/api.go": 'package api\nimport "example.com/app/service/internal/core"\nvar X = core.Y\n',
        "service/internal/core/core.go": "package core\nvar Y = 1\n",
        "tools/gen/gen.go": "package gen\n",
    }
    graph, intended, _ = _analyze(tmp_path, files)
    (rule,) = [r for r in intended.rules if r.provider == "go-internal"]
    assert (rule.kind, rule.enforced, rule.target.label()) == ("only_accessed_by", False, "glob:service/internal/*")
    assert not intended.has_declared_rules and not _flagged(graph)
    edges = intended.resolved_module_graph.edges
    assert edges["go:tools", "go:service"]["constraint"] == "forbidden"  # tools may not reach service/internal


def test_python_docs_name_packages(tmp_path: Path) -> None:
    doc = "```mermaid\nflowchart TD\n  web --> services\n  services --> repo\n```\n"
    _, intended, _ = _analyze(tmp_path, {**SHOP, "docs/architecture.md": doc})
    rules = [r for r in intended.rules if r.provider == "documentation"]
    assert [(r.source.label(), r.target.label()) for r in rules] == [
        ("mod:py:web", "mod:py:services"), ("mod:py:services", "mod:py:repo"),
    ]
