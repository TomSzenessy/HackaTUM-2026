"""Language plugins: every generic language parses and resolves its imports in a small repo."""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.analysis.filters import discover_source_files
from engine.analysis.graph import build_dependency_graph
from engine.languages import language_for, plugin_for, supported_languages
from engine.languages.generic import generic_layer
from engine.analysis.parser import parse_source_file
from engine.tests.test_architecture_characterization import _write

REPOS: dict[str, dict[str, str]] = {
    "python": {
        "src/shop/__init__.py": "",
        "src/shop/orders/__init__.py": "",
        "src/shop/orders/service.py": (
            "import os\nfrom ..billing import invoices\nfrom shop.billing.invoices import make\n"
            "class OrderService:\n    limit = 3\n    def __init__(self):\n        self.repo = 1\n"
            "    def run(self, x):\n        if self.repo and x:\n            return 1\n        return 0\n"
        ),
        "src/shop/billing/__init__.py": "",
        "src/shop/billing/invoices.py": "from . import tax\nfrom .tax import rate\ndef make():\n    return rate\n",
        "src/shop/billing/tax.py": "rate = 1\n",
        "src/shop/billing/test_tax.py": "from .tax import rate\n",
    },
    "go": {
        "go.mod": "module example.com/app\n\ngo 1.22\n",
        "cmd/server/main.go": 'package main\nimport (\n  "fmt"\n  "example.com/app/internal/auth"\n)\nfunc main() { fmt.Println(auth.Login) }\n',
        "internal/auth/auth.go": (
            'package auth\nimport "example.com/app/internal/store"\ntype Service struct { db int }\n'
            "func (s *Service) Login() bool { if s.db > 0 && store.Ok { return true }; return false }\n"
        ),
        "internal/auth/token.go": "package auth\nfunc Token() string { return \"\" }\n",
        "internal/auth/auth_test.go": "package auth\n",
        "internal/store/store.go": "package store\nvar Ok = true\n",
    },
    "kotlin": {
        "src/main/kotlin/com/acme/orders/OrderService.kt": (
            "package com.acme.orders\nimport com.acme.billing.Invoice\nimport com.acme.util.*\n"
            "class OrderService(private val repo: Int) {\n  val cache = 1\n"
            "  fun get(id: Int): Int { if (id > 0 && repo > 0) { return 1 }; return 0 }\n}\n"
        ),
        "src/main/kotlin/com/acme/billing/Invoice.kt": "package com.acme.billing\nclass Invoice\n",
        "src/main/kotlin/com/acme/util/Ids.kt": "package com.acme.util\nobject Ids { fun next() = 1 }\n",
    },
    "scala": {
        "src/main/scala/com/acme/orders/OrderService.scala": (
            "package com.acme.orders\nimport com.acme.billing.{Invoice, Tax => T}\n"
            "class OrderService { val cache = 1\n  def get(id: Int): Int = if (id > 0) 1 else 2 }\n"
        ),
        "src/main/scala/com/acme/billing/Invoice.scala": "package com.acme.billing\nclass Invoice\n",
        "src/main/scala/com/acme/billing/Tax.scala": "package com.acme.billing\nobject Tax\n",
    },
    "csharp": {
        "Orders/OrderService.cs": (
            "using System;\nusing Acme.Billing;\nnamespace Acme.Orders;\npublic class OrderService {\n"
            "  private readonly int repo;\n  public int Get() { if (repo > 0 && true) { return 1; } return 0; }\n}\n"
        ),
        "Billing/Invoice.cs": "namespace Acme.Billing {\n  public class Invoice {}\n}\n",
        "Billing/Tax.cs": "namespace Acme.Billing;\npublic class Tax {}\n",
    },
    "php": {
        "src/Orders/OrderService.php": (
            "<?php\nnamespace App\\Orders;\nuse App\\Billing\\Invoice;\nrequire_once __DIR__ . '/helpers.php';\n"
            "class OrderService {\n  private $repo;\n  public function get() { if ($this->repo && true) { return 1; } return 0; }\n}\n"
        ),
        "src/Orders/helpers.php": "<?php\nfunction helper() {}\n",
        "src/Billing/Invoice.php": "<?php\nnamespace App\\Billing;\nclass Invoice {}\n",
    },
    "rust": {
        "Cargo.toml": '[package]\nname = "app"\nversion = "0.1.0"\n',
        "src/main.rs": "mod repo;\nmod service;\nuse crate::repo::OrderRepo;\nfn main() {}\n",
        "src/repo.rs": (
            "pub struct OrderRepo { db: u32 }\n"
            "impl OrderRepo { pub fn get(&self) -> u32 { if self.db > 0 && true { 1 } else { 0 } } }\n"
        ),
        "src/service/mod.rs": "use super::repo::OrderRepo;\nmod helpers;\nuse self::helpers::x;\n",
        "src/service/helpers.rs": "pub fn x() {}\n",
    },
    "ruby": {
        "lib/shop/order_service.rb": (
            'require "json"\nrequire "shop/billing/invoice"\nrequire_relative "repo"\n'
            "class OrderService\n  def initialize\n    @repo = 1\n  end\n  def get\n    @repo if @repo > 0 && true\n  end\nend\n"
        ),
        "lib/shop/repo.rb": "class Repo\nend\n",
        "lib/shop/billing/invoice.rb": "class Invoice\nend\n",
    },
    "swift": {
        "Package.swift": "// swift-tools-version:5.9\n",
        "Sources/Orders/OrderService.swift": (
            "import Foundation\nimport Billing\nclass OrderService {\n  var repo: Int = 1\n"
            "  func get() -> Int { if repo > 0 && true { return 1 }; return 0 }\n}\n"
        ),
        "Sources/Billing/Invoice.swift": "public struct Invoice {}\n",
    },
    "c": {
        "src/main.c": '#include <stdio.h>\n#include "util/strings.h"\nint main(void) { return 0; }\n',
        "src/util/strings.h": "int length(const char *s);\n",
        "src/util/strings.c": '#include "strings.h"\nint length(const char *s) { int n = 0; while (s[n]) { n++; } return n; }\n',
    },
    "cpp": {
        "src/app/main.cpp": '#include "core/engine.hpp"\nint main() { return 0; }\n',
        "src/core/engine.hpp": "class Engine { int speed; public: int go() { return speed > 0 ? 1 : 0; } };\n",
    },
    "javascript": {
        "src/app.js": "import { b } from './lib/b';\nexport class App { run() { return b; } }\n",
        "src/lib/b.js": "export const b = 1;\n",
        "src/lib/b.test.js": "import { b } from './b';\n",
    },
}

EDGES: dict[str, set[tuple[str, str]]] = {
    "python": {
        ("src/shop/orders/service.py", "src/shop/billing/invoices.py"),
        ("src/shop/billing/invoices.py", "src/shop/billing/tax.py"),
    },
    "go": {
        ("cmd/server/main.go", "internal/auth/auth.go"),
        ("cmd/server/main.go", "internal/auth/token.go"),
        ("internal/auth/auth.go", "internal/store/store.go"),
    },
    "kotlin": {
        ("src/main/kotlin/com/acme/orders/OrderService.kt", "src/main/kotlin/com/acme/billing/Invoice.kt"),
        ("src/main/kotlin/com/acme/orders/OrderService.kt", "src/main/kotlin/com/acme/util/Ids.kt"),
    },
    "scala": {
        ("src/main/scala/com/acme/orders/OrderService.scala", "src/main/scala/com/acme/billing/Invoice.scala"),
        ("src/main/scala/com/acme/orders/OrderService.scala", "src/main/scala/com/acme/billing/Tax.scala"),
    },
    "csharp": {("Orders/OrderService.cs", "Billing/Invoice.cs"), ("Orders/OrderService.cs", "Billing/Tax.cs")},
    "php": {
        ("src/Orders/OrderService.php", "src/Billing/Invoice.php"),
        ("src/Orders/OrderService.php", "src/Orders/helpers.php"),
    },
    "rust": {
        ("src/main.rs", "src/repo.rs"),
        ("src/main.rs", "src/service/mod.rs"),
        ("src/service/mod.rs", "src/repo.rs"),
        ("src/service/mod.rs", "src/service/helpers.rs"),
    },
    "ruby": {
        ("lib/shop/order_service.rb", "lib/shop/billing/invoice.rb"),
        ("lib/shop/order_service.rb", "lib/shop/repo.rb"),
    },
    "swift": {("Sources/Orders/OrderService.swift", "Sources/Billing/Invoice.swift")},
    "c": {("src/main.c", "src/util/strings.h"), ("src/util/strings.c", "src/util/strings.h")},
    "cpp": {("src/app/main.cpp", "src/core/engine.hpp")},
    "javascript": {("src/app.js", "src/lib/b.js")},
}


def _analyze(tmp_path: Path, name: str):
    _write(tmp_path, REPOS[name])
    parsed = [parse_source_file(sf) for sf in discover_source_files(tmp_path)]
    return parsed, build_dependency_graph(parsed)


@pytest.mark.parametrize("name", sorted(REPOS))
def test_imports_resolve_to_repository_files(tmp_path: Path, name: str) -> None:
    parsed, graph = _analyze(tmp_path, name)
    assert {pf.source.language for pf in parsed} == {name}
    assert {(e.source_file, e.target_file) for e in graph.edges} == EDGES[name]
    key = plugin_for(name).coverage_key
    internal = graph.import_resolution[key]
    assert internal["internal"] == internal["resolved"] > 0  # every in-repo import found, external ones not counted


def test_test_and_generated_files_are_skipped(tmp_path: Path) -> None:
    for name in ("python", "go", "javascript"):
        parsed, _ = _analyze(tmp_path / name, name)
        paths = {pf.source.rel_path for pf in parsed}
        assert not any("test" in p.rsplit("/", 1)[-1] for p in paths), paths


@pytest.mark.parametrize(
    ("name", "path", "cls", "fields", "method", "complexity"),
    [
        ("python", "src/shop/orders/service.py", "OrderService", {"limit", "repo"}, "run", 3),
        ("go", "internal/auth/auth.go", "Service", {"db"}, "Login", 3),
        ("kotlin", "src/main/kotlin/com/acme/orders/OrderService.kt", "OrderService", {"repo", "cache"}, "get", 3),
        ("csharp", "Orders/OrderService.cs", "OrderService", {"repo"}, "Get", 3),
        ("php", "src/Orders/OrderService.php", "OrderService", {"repo"}, "get", 3),
        ("rust", "src/repo.rs", "OrderRepo", {"db"}, "get", 3),
        ("ruby", "lib/shop/order_service.rb", "OrderService", {"repo"}, "get", 3),
        ("swift", "Sources/Orders/OrderService.swift", "OrderService", {"repo"}, "get", 3),
        ("cpp", "src/core/engine.hpp", "Engine", {"speed"}, "go", 2),
    ],
)
def test_classes_fields_methods_and_complexity(tmp_path: Path, name, path, cls, fields, method, complexity) -> None:
    parsed, _ = _analyze(tmp_path, name)
    pf = next(p for p in parsed if p.source.rel_path == path)
    info = next(c for c in pf.classes if c.name == cls)
    assert fields <= info.fields, info.fields
    m = next(m for m in info.methods if m.method_name == method)
    assert m.complexity == complexity
    assert m.class_name in (cls, None)


def test_namespaces_feed_package_selectors(tmp_path: Path) -> None:
    expected = {
        "kotlin": "com.acme.orders", "scala": "com.acme.orders", "csharp": "Acme.Orders",
        "php": "App\\Orders", "python": "shop.orders",
    }
    for name, namespace in expected.items():
        parsed, _ = _analyze(tmp_path / name, name)
        assert namespace in {pf.package_name for pf in parsed}, (name, {pf.package_name for pf in parsed})


def test_generic_modules(tmp_path: Path) -> None:
    modules = {}
    for name in ("python", "go", "kotlin", "php"):
        parsed, _ = _analyze(tmp_path / name, name)
        modules[name] = {pf.source.rel_path: pf.source.module for pf in parsed}
    assert modules["python"]["src/shop/orders/service.py"] == "py:orders"
    assert modules["python"]["src/shop/billing/tax.py"] == "py:billing"
    assert modules["go"]["cmd/server/main.go"] == "go:server"
    assert modules["go"]["internal/auth/auth.go"] == "go:auth"
    assert modules["kotlin"]["src/main/kotlin/com/acme/billing/Invoice.kt"] == "kt:billing"
    assert modules["php"]["src/Billing/Invoice.php"] == "php:Billing"


def test_build_units_become_modules(tmp_path: Path) -> None:
    files = {f"services/{n}/pyproject.toml": "" for n in ("a", "b", "c")}
    files.update({f"services/{n}/app/main.py": "x = 1\n" for n in ("a", "b", "c")})
    _write(tmp_path, files)
    modules = {sf.rel_path: sf.module for sf in discover_source_files(tmp_path)}
    assert modules["services/b/app/main.py"] == "py:services/b"


@pytest.mark.parametrize(
    ("path", "layer"),
    [
        ("app/controllers/users_controller.rb", "web"),
        ("internal/store/store.go", "repository"),
        ("src/services/billing.py", "service"),
        ("shop/models.py", "domain"),
        ("pkg/orderrepository.go", "repository"),
        ("lib/helpers/format.rb", "shared"),
        ("src/main.rs", "unknown"),
    ],
)
def test_generic_layers(path: str, layer: str) -> None:
    assert generic_layer(path) == layer


def test_registry_covers_the_languages_and_rejects_unknown_ones() -> None:
    assert {"java", "typescript", "tsx", "javascript", "python", "go", "kotlin", "scala", "csharp", "php", "rust",
            "ruby", "swift", "c", "cpp"} <= set(supported_languages())
    assert language_for("x.py")[1] == "python" and language_for("README.md") is None
    with pytest.raises(ValueError):
        plugin_for("cobol")
