"""Python: packages as modules, layers by Python vocabulary, imports by string."""

from __future__ import annotations

from pathlib import Path

from engine.analysis.filters import discover_source_files
from engine.analysis.graph import build_dependency_graph
from engine.analysis.parser import parse_source_files
from engine.languages.python import python_layer
from engine.tests.test_architecture_characterization import _write


def _parse(tmp_path: Path, files: dict[str, str]):
    _write(tmp_path, files)
    return parse_source_files(discover_source_files(tmp_path))


def _modules(parsed) -> dict[str, str]:
    return {pf.source.rel_path: pf.source.module for pf in parsed}


def test_subpackages_of_the_top_package_are_the_modules(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "src/shop/__init__.py": "",
        "src/shop/orders/__init__.py": "",
        "src/shop/orders/cart.py": "def add(): ...\n",
        "src/shop/billing/__init__.py": "",
        "src/shop/billing/invoice.py": "def make(): ...\n",
        "scripts/seed.py": "def run(): ...\n",
    })
    modules = _modules(parsed)
    assert modules["src/shop/orders/cart.py"] == "py:shop/orders"
    assert modules["src/shop/billing/invoice.py"] == "py:shop/billing"
    assert modules["src/shop/__init__.py"] == "py:shop"
    assert modules["scripts/seed.py"] == "py:scripts"


def test_a_flat_package_is_one_module_per_file(tmp_path: Path) -> None:
    files = {"lib/__init__.py": "from ._a import A\n"}
    files |= {f"lib/_{n}.py": f"class {n.upper()}: ...\n" for n in "abcd"}
    files["lib/sub/__init__.py"] = ""
    files["lib/sub/x.py"] = "X = 1\n"
    modules = _modules(_parse(tmp_path, files))
    assert modules["lib/_a.py"] == "py:_a" and modules["lib/_d.py"] == "py:_d"
    assert modules["lib/sub/x.py"] == "py:sub"
    assert modules["lib/__init__.py"] == "py:root"


def test_a_big_subpackage_with_a_part_splits_again(tmp_path: Path) -> None:
    files = {"app/__init__.py": "", "app/core/__init__.py": ""}
    for part in ("auth", "billing"):
        files[f"app/core/{part}/__init__.py"] = ""
        files |= {f"app/core/{part}/m{i}.py": f"V{i} = {i}\n" for i in range(4)}
    files["app/core/util.py"] = "U = 1\n"
    modules = _modules(_parse(tmp_path, files))
    assert modules["app/core/auth/m0.py"] == "py:core/auth"
    assert modules["app/core/billing/m3.py"] == "py:core/billing"
    assert modules["app/core/util.py"] == "py:core"


def test_layers_follow_python_names_not_core(tmp_path: Path) -> None:
    assert python_layer("backend/app/models.py") == "domain"
    assert python_layer("backend/app/crud.py") == "repository"
    assert python_layer("backend/app/api/routes/items.py") == "web"
    assert python_layer("backend/app/api/deps.py") == "web"
    assert python_layer("backend/app/core/config.py") == "shared"
    assert python_layer("backend/app/core/security.py") == "shared"
    assert python_layer("backend/app/core/engine.py") == "unknown"
    assert python_layer("shop/orders/services.py") == "service"
    assert python_layer("shop/orders/views.py") == "web"


def test_imports_by_string_are_dependencies(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/plugins.py": (
            "import importlib\n"
            "def load():\n"
            "    importlib.import_module('pkg.ext.a')\n"
            "    __import__('pkg.ext.b')\n"
            "    name = 'pkg.ext.c'\n"
            "    importlib.import_module(name)\n"
        ),
        "pkg/urls.py": "from django.urls import include, path\nurlpatterns = [path('x/', include('pkg.ext.urls'))]\n",
        "pkg/ext/__init__.py": "",
        "pkg/ext/a.py": "A = 1\n",
        "pkg/ext/b.py": "B = 1\n",
        "pkg/ext/c.py": "C = 1\n",
        "pkg/ext/urls.py": "urlpatterns = []\n",
    })
    imports = next(pf for pf in parsed if pf.source.rel_path == "pkg/plugins.py").imports
    assert "pkg.ext.a" in imports and "pkg.ext.b" in imports and "pkg.ext.c" not in imports
    graph = build_dependency_graph(parsed)
    targets = {(e.source_file, e.target_file) for e in graph.edges}
    assert ("pkg/plugins.py", "pkg/ext/a.py") in targets
    assert ("pkg/plugins.py", "pkg/ext/b.py") in targets
    assert ("pkg/urls.py", "pkg/ext/urls.py") in targets


def test_alembic_revisions_and_stubs_are_not_architecture(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "app/__init__.py": "",
        "app/main.py": "X = 1\n",
        "app/alembic/versions/0001_init.py": "revision = '0001'\n",
        "app/api_pb2.py": "X = 1\n",
    })
    assert {pf.source.rel_path for pf in parsed} == {"app/__init__.py", "app/main.py"}


def test_dotted_package_counts_from_the_import_root(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "backend/app/__init__.py": "",
        "backend/app/api/__init__.py": "",
        "backend/app/api/items.py": "X = 1\n",
    })
    package = {pf.source.rel_path: pf.package_name for pf in parsed}
    assert package["backend/app/api/items.py"] == "app.api"
