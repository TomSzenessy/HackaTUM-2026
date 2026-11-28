"""Intended architecture of Python repositories: architecture tests, banned imports, workspaces."""

from __future__ import annotations

from pathlib import Path

from engine.tests.test_intended_ecosystems import SHOP, _analyze, _flagged

PYTESTARCH = '''
from pytestarch import LayerRule, LayeredArchitecture, Rule, get_evaluable_architecture

REPO = "shop.repo"


def test_repo_does_not_know_web(evaluable):
    (
        Rule()
        .modules_that()
        .are_named(REPO)
        .should_not()
        .import_modules_that()
        .are_named("shop.web")
        .assert_applies(evaluable)
    )


def test_services_only_use_repo(evaluable):
    Rule().modules_that().are_named("shop.services").should_only().import_modules_that().are_named("shop.repo").assert_applies(evaluable)


def test_layers(evaluable):
    arch = (
        LayeredArchitecture()
        .layer("web").containing_modules(["shop.web"])
        .layer("service").containing_modules(["shop.services"])
        .layer("repo").containing_modules(["shop.repo"])
    )
    LayerRule().based_on(arch).layers_that().are_named("repo").should_not().access_layers_that().are_named(["web", "service"]).assert_applies(evaluable)


def test_services_should_use_repo(evaluable):
    Rule().modules_that().are_named("shop.services").should().import_modules_that().are_named("shop.repo").assert_applies(evaluable)
'''

ARCHON = '''
from pytest_archon import archrule


def test_repo_is_below_web():
    (
        archrule("repo_not_web", comment="repo is a lower layer")
        .match("shop.repo*")
        .exclude("shop.repo.legacy*")
        .should_not_import("shop.web*")
        .may_import("shop.web.shared*")
        .check("shop")
    )
'''


def _rules(intended, provider: str):
    return [r for r in intended.rules if r.provider == provider]


def test_pytestarch_rules_become_forbidden_and_only_rules(tmp_path: Path) -> None:
    graph, intended, _ = _analyze(tmp_path, {**SHOP, "tests/test_architecture.py": PYTESTARCH})
    rules = _rules(intended, "pytestarch")
    assert [r.kind for r in rules] == ["forbidden", "only_depends_on", "forbidden", "allowed"]
    assert all(r.enforced for r in rules if r.kind != "allowed")
    # repo -> web breaks the first and the layer rules; services -> services is inside the module, orders -> repo is allowed
    assert _flagged(graph) == {("db.py", "views.py")}


def test_pytestarch_names_may_carry_the_repository_folder_and_src(tmp_path: Path) -> None:
    test = PYTESTARCH.replace('"shop.repo"', f'"{tmp_path.name}.src.shop.repo"')
    graph, intended, _ = _analyze(tmp_path, {**SHOP, "tests/test_architecture.py": test})
    assert ("db.py", "views.py") in _flagged(graph)


def test_pytestarch_rule_with_an_unknown_module_declares_nothing(tmp_path: Path) -> None:
    test = PYTESTARCH.replace("shop.web", "shop.nowhere").replace("shop.services", "shop.missing")
    _, intended, _ = _analyze(tmp_path, {**SHOP, "tests/test_architecture.py": test})
    assert [r.kind for r in _rules(intended, "pytestarch")] == []


def test_files_without_an_architecture_library_are_ignored(tmp_path: Path) -> None:
    other = "def test_layers():\n    assert Rule().modules_that().are_named('shop.repo').should_not()\n"
    _, intended, _ = _analyze(tmp_path, {**SHOP, "tests/test_layers.py": other})
    assert not _rules(intended, "pytestarch") and not _rules(intended, "pytest-archon")


def test_pytest_archon_match_exclude_may_import(tmp_path: Path) -> None:
    files = {**SHOP, "src/shop/web/shared.py": "X = 1\n", "src/shop/repo/db.py": SHOP["src/shop/repo/db.py"] + "from shop.web import shared\n",
             "src/shop/repo/legacy.py": "from shop.web import views\n", "tests/test_arch.py": ARCHON}
    graph, intended, _ = _analyze(tmp_path, files)
    (rule,) = _rules(intended, "pytest-archon")
    assert rule.kind == "forbidden" and rule.enforced
    flagged = _flagged(graph)
    assert ("db.py", "views.py") in flagged
    assert ("db.py", "shared.py") not in flagged  # `may_import`
    assert ("legacy.py", "views.py") not in flagged  # `shop.repo.legacy*` is excluded


RUFF = """[project]
name = "shop"

[tool.ruff.lint]
extend-select = ["TID251"]

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"shop.web.views".msg = "Views are an entry point, import services instead"
"requests".msg = "Use httpx"
"shop.nowhere".msg = "unknown"

[tool.ruff.lint.per-file-ignores]
"src/shop/repo/*" = ["TID251"]
"""


def test_ruff_banned_api_names_internal_modules_and_per_file_ignores(tmp_path: Path) -> None:
    files = {**SHOP, "src/shop/services/legacy.py": "from shop.web import views\n", "pyproject.toml": RUFF}
    graph, intended, _ = _analyze(tmp_path, files)
    (rule,) = _rules(intended, "ruff")
    assert rule.kind == "forbidden" and "Views are an entry point" in rule.message
    flagged = _flagged(graph)
    assert ("legacy.py", "views.py") in flagged
    assert ("db.py", "views.py") not in flagged  # repo/* ignores TID251


def test_flake8_banned_modules_and_pylint_deprecated_modules(tmp_path: Path) -> None:
    files = {**SHOP, "setup.cfg": "[flake8]\nbanned-modules =\n    shop.web.views = no views from below\n",
             ".pylintrc": "[IMPORTS]\ndeprecated-modules=shop.services.billing\n"}
    graph, intended, _ = _analyze(tmp_path, files)
    assert [r.name.split("#")[1] for r in _rules(intended, "flake8-tidy-imports")] == ["shop.web.views"]
    assert [r.name.split("#")[1] for r in _rules(intended, "pylint")] == ["shop.services.billing"]
    assert ("db.py", "views.py") in _flagged(graph) and ("orders.py", "billing.py") in _flagged(graph)


def test_uv_workspace_members_may_import_only_declared_members(tmp_path: Path) -> None:
    files = {
        "pyproject.toml": '[project]\nname = "root"\n[tool.uv.workspace]\nmembers = ["packages/*"]\n',
        "packages/core/pyproject.toml": '[project]\nname = "acme-core"\n',
        "packages/core/acme_core/__init__.py": "",
        "packages/core/acme_core/base.py": "X = 1\n",
        "packages/api/pyproject.toml": '[project]\nname = "acme-api"\ndependencies = ["acme-core>=1", "httpx"]\n',
        "packages/api/acme_api/__init__.py": "",
        "packages/api/acme_api/app.py": "from acme_core import base\nfrom acme_cli import main\n",
        "packages/cli/pyproject.toml": '[project]\nname = "acme-cli"\ndependencies = ["acme-api"]\n',
        "packages/cli/acme_cli/__init__.py": "",
        "packages/cli/acme_cli/main.py": "from acme_api import app\nfrom acme_core import base\n",
    }
    graph, intended, _ = _analyze(tmp_path, files)
    rules = {r.name.split("#")[1]: r for r in _rules(intended, "python-workspace")}
    assert set(rules) == {"acme-api", "acme-cli", "acme-core"}
    assert _flagged(graph) == {
        ("app.py", "main.py"),  # api does not declare cli
        ("main.py", "base.py"),  # cli declares api only; core comes through it, undeclared
    }


def test_a_ruff_ban_that_is_not_selected_is_documented_only(tmp_path: Path) -> None:
    config = RUFF.replace('extend-select = ["TID251"]', 'extend-select = ["E"]')
    files = {**SHOP, "src/shop/services/legacy.py": "from shop.web import views\n", "pyproject.toml": config}
    graph, intended, _ = _analyze(tmp_path, files)
    (rule,) = _rules(intended, "ruff")
    assert not rule.enforced
    assert ("legacy.py", "views.py") not in _flagged(graph)
