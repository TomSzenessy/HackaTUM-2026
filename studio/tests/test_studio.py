import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import networkx as nx
import pytest

from engine.core.code import SourceFile
from studio import compare, discover, finding_context, findings, handoff, measure, pipeline, resolve, server, source

OFFLINE = {"ai": False, "meaning": False}


def report(slug):
    return {name: json.loads((pipeline.DATA / f"{slug}{suffix}.json").read_text()) for name, suffix in
            (("main", ""), ("files", "-files"), ("code", "-code"))}


@pytest.fixture
def analysed(workspace, shop):
    slug = pipeline.run(local=str(shop), overrides=OFFLINE)
    return slug, report(slug)


@pytest.mark.parametrize("url", ["https://github.com/pallets/flask", "github.com/pallets/flask.git", "https://github.com/a/b/"])
def test_github_links_are_accepted(url):
    assert pipeline.parse_url(url)


@pytest.mark.parametrize("url", ["", "https://example.com/a/b", "file:///etc/passwd", "https://github.com/a/..", "--upload-pack=x"])
def test_other_links_are_refused(url):
    with pytest.raises(ValueError):
        pipeline.parse_url(url)


def test_imports_circle_and_copy_are_found(analysed):
    _, data = analysed
    paths = data["main"]["files"]["path"]
    edges = {(paths[s], paths[t]) for s, t, _ in data["main"]["edges"]}
    assert ("shop/orders/order.py", "shop/billing/invoice.py") in edges
    assert ("shop/billing/invoice.py", "shop/orders/order.py") in edges
    assert data["main"]["criteria"]["cycles"]["value"] > 0
    assert data["main"]["criteria"]["duplication"]["value"] > 0
    assert "tests/test_money.py" not in paths  # tests are evidence, not production files


def test_every_circle_names_the_import_to_cut_as_its_first_hop(analysed):
    """The map draws the cut import dashed red; file-level ids ("cycles:files:...") do not name it (#71)."""
    _, data = analysed
    loops = [f["loop"] for f in data["main"]["findings"] if f["c"] == "cycles" and f.get("loop")]
    assert loops
    for loop in loops:
        assert loop["cut"] == [loop["hops"][0]["from"], loop["hops"][0]["to"]]


def test_every_score_is_on_the_same_scale_and_explained(analysed):
    _, data = analysed
    cfg = pipeline.config()
    for c in cfg["criteria"]:
        row = data["main"]["criteria"][c["key"]]
        assert row["why"], c["key"]
        score = pipeline.score_of(c, row["value"])
        assert score is None or 0 <= score <= 100
    assert 0 <= data["main"]["meta"]["score"] <= 100


def test_every_finding_says_what_to_do_and_points_at_real_lines(analysed, shop):
    _, data = analysed
    findings = data["main"]["findings"]
    assert findings
    for finding in findings:
        assert finding["title"] and finding["why"] and finding["steps"], finding["id"]
        for block in finding["code"]:
            lines = (shop / block["file"]).read_text().split("\n")
            assert block["lines"] == lines[block["from"] - 1:block["from"] - 1 + len(block["lines"])]


def test_history_numbers_name_their_time_span(analysed):
    _, data = analysed
    assert data["main"]["window"]["commits"] == 1
    assert data["main"]["window"]["phrase"].startswith("between ")


def test_source_snapshot_holds_whole_files(analysed, shop):
    _, data = analysed
    files = data["code"]["files"]
    assert files
    for rel, text in files.items():
        assert (shop / rel).read_text().rstrip("\n") == ("\n".join(text) if isinstance(text, list) else text).rstrip("\n")


def test_static_snapshot_keeps_all_finding_sources_with_no_optional_budget(workspace, shop):
    slug = pipeline.run(local=str(shop), overrides={**OFFLINE, "snapshotBytes": 0})
    data = report(slug)
    main = data["main"]
    paths = main["files"]["path"]
    required = {paths[index] for finding in main["findings"] for index in finding["files"]}
    required.update(block["file"] for finding in main["findings"] for block in finding["code"])
    assert required and set(paths) - required
    assert data["code"]["files"] == {path: (shop / path).read_text() for path in required}
    a, b = (paths.index(path) for path in ("shop/orders/order.py", "shop/billing/invoice.py"))
    paired = data["code"]["compare"].get(f"{a}|{b}") or data["code"]["compare"][f"{b}|{a}"]
    assert paired["links"].keys() == {"a", "b"}
    duplicate = next(f for f in main["findings"] if f["c"] == "duplication")
    assert {mark["file"] for mark in duplicate["sourceMarks"]} == {paths[a], paths[b]}
    assert all(mark["from"] < mark["to"] and mark["label"] == "Copied method" for mark in duplicate["sourceMarks"])


def test_comparison_marks_the_link_and_the_shared_passage(shop):
    units, lines = {}, {}
    for rel in ("shop/orders/order.py", "shop/billing/invoice.py"):
        units[rel] = source.parse(SourceFile(rel, shop / rel, "python", "", ""))
        lines[rel] = (shop / rel).read_text().split("\n")
    a, b = units
    edges = {(a, b): 2, (b, a): 1}
    result = compare.compare(units[a], units[b], lines[a], lines[b], edges)
    assert {use["name"] for use in result["links"]["a"]["uses"]} == {"Invoice"}
    assert {use["name"] for use in result["links"]["b"]["uses"]} == {"Order"}
    passage = result["same"][0]
    assert passage["kind"] == "identical" and passage["lines"] >= 6
    first_a = lines[a][passage["a"][0] - 1].strip()
    assert first_a == lines[b][passage["b"][0] - 1].strip()


def test_a_renamed_import_still_shows_where_it_is_used(tmp_path):
    text = {
        "a.py": "from b import Order as Purchase\n\n\ndef make():\n" + "    Purchase()\n" * 45,
        "b.py": "class Order:\n    pass\n",
    }
    units = {}
    for rel, content in text.items():
        (tmp_path / rel).write_text(content)
        units[rel] = source.parse(SourceFile(rel, tmp_path / rel, "python", "", ""))
    lines = {rel: content.split("\n") for rel, content in text.items()}
    result = compare.compare(units["a.py"], units["b.py"], lines["a.py"], lines["b.py"], {("a.py", "b.py"): 1})
    [use] = result["links"]["a"]["uses"]
    assert use["name"] == "Order (imported as Purchase)"
    assert use["lines"] == list(range(5, 50)) and use["decl"][0] == 1


def test_parallel_parse_matches_one_by_one_in_input_order(tmp_path):
    for n in range(5):
        (tmp_path / f"m{n}.py").write_text(f"class M{n}:\n    def run(self, x):\n        return x + {n}\n")
    files = [SourceFile(f"m{n}.py", tmp_path / f"m{n}.py", "python", "", "") for n in range(5)]
    files.insert(2, SourceFile("gone.py", tmp_path / "gone.py", "python", "", ""))  # unreadable: left out, not fatal
    parsed = pipeline.parse_units(files, lambda *_: None)
    assert parsed == [source.parse_or_none(f) for f in files]
    assert parsed[2] is None and [u.path for u in parsed if u] == [f"m{n}.py" for n in range(5)]


@pytest.mark.parametrize("path,expected", [
    ("src/app.py", "app_render.py"),
    ("src/__init__.py", "init_render.py"),
    ("web/user-list.ts", "user-list-render.ts"),
    ("web/userList.ts", "userListRender.ts"),
    ("src/main/java/OrderService.java", "OrderServiceRender.java"),
])
def test_a_suggested_file_name_follows_the_style_next_to_it(path, expected):
    assert finding_context.beside(path, "Render") == expected


def test_files_that_change_together_without_an_import_are_counted_as_a_share(workspace, shop):
    other = shop / "shop" / "orders" / "rounding.py"
    money = shop / "shop" / "billing" / "money.py"
    git = ["git", "-C", str(shop), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
           "-c", "core.hooksPath=/dev/null"]
    for round_ in range(25):
        other.write_text(f"def places():\n    return {round_}\n")
        money.write_text(f'"""Rounding rules for amounts."""\n\n\ndef cents(value):\n    return int(round(value * {100 + round_}))\n')
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", f"rounding {round_}"], check=True)
    data = report(pipeline.run(local=str(shop), overrides=OFFLINE))["main"]
    paths = data["files"]["path"]
    [finding] = [f for f in data["findings"] if f["c"] == "hidden"]
    assert {paths[i] for i in finding["pair"]} == {"shop/orders/rounding.py", "shop/billing/money.py"}
    assert data["criteria"]["hidden"]["value"] == round(100 * 2 / len(paths), 1)
    assert finding["after"] == 0.0


def test_the_page_loads_every_script_it_ships():
    ui = Path(__file__).resolve().parents[1] / "ui"
    page = (ui / "index.html").read_text()
    missing = [p.name for p in sorted((ui / "js").glob("*.js")) if f'src="js/{p.name}"' not in page]
    assert not missing


@pytest.mark.parametrize("name,code,expected", [
    ("a.py", "def f(x):\n    if x:\n        for y in x:\n            if y:\n                return y\n    return None\n", 6),
    ("a.go", "package p\n\nfunc f(x []int) int {\n\tif len(x) > 0 {\n\t\tfor _, y := range x {\n\t\t\tif y > 0 {\n\t\t\t\treturn y\n\t\t\t}\n\t\t}\n\t}\n\treturn 0\n}\n", 6),
])
def test_nesting_makes_a_method_harder(tmp_path, name, code, expected):
    path = tmp_path / name
    path.write_text(code)
    unit = source.parse(SourceFile(name, path, {"py": "python", "go": "go"}[name.split(".")[1]], "", ""))
    assert [f["cog"] for f in unit.fns] == [expected]


def test_server_reads_only_files_of_the_analysis(analysed, shop):
    slug, _ = analysed
    (shop / "secret.txt").write_text("not part of the analysis")
    assert server.read_file(slug, "shop/billing/money.py")["text"].startswith('"""Rounding rules')
    for rel in ("secret.txt", "../outside.py", "/etc/hosts", ".git/config"):
        with pytest.raises(KeyError):
            server.read_file(slug, rel)
    with pytest.raises(KeyError):
        server.read_file("unknown", "shop/billing/money.py")


def test_files_of_one_go_package_are_not_reported_as_a_circle(workspace, tmp_path):
    repo = tmp_path / "service"
    repo.mkdir()
    (repo / "go.mod").write_text("module example.com/service\n")
    (repo / "order.go").write_text("package service\n\ntype Order struct {\n\tTotal Price\n}\n\nvar _ = Price{}\n")
    (repo / "price.go").write_text("package service\n\ntype Price struct {\n\tOf *Order\n}\n")
    (repo / "name.go").write_text("package service\n\nfunc Name() string {\n\treturn \"service\"\n}\n")
    for command in (["init", "-q"], ["add", "."], ["-c", "user.email=a@b.invalid", "-c", "user.name=a", "commit", "-qm", "start"]):
        subprocess.run(["git", "-C", str(repo), *command], check=True)
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    assert len(data["edges"]) == 2                               # the dependency is still drawn and counted
    assert set(data["files"]["cycle"]) == {0}
    assert data["criteria"]["cycles"]["value"] is None and "design problem" in data["criteria"]["cycles"]["why"]
    assert not [f for f in data["findings"] if f["c"] == "cycles"]
    unit = source.parse(SourceFile("order.go", repo / "order.go", "go", "", ""))
    assert "_" not in unit.refs and "_" not in {d.name for d in unit.decls}


def test_manifests_in_folders_the_analysis_never_reads_name_no_module(tmp_path):
    for folder in ("", "vendor/example.com/lib", "node_modules/tool", ".cache/mod", "build/gen"):
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / folder / "go.mod").write_text(f"module example.com/{folder.replace('/', '-') or 'service'}\n")
    assert resolve._go_modules(tmp_path) == {"example.com/service": ""}


def test_an_extraction_step_names_the_lines_values_and_score_the_method_record_gives(tmp_path):
    body = "".join(f"        if row.{name}:\n            for item in row.{name}:\n                if item:\n                    total += item\n"
                   for name in ("a", "b", "c", "d", "e"))
    code = f"def total(rows):\n    total = 0\n    for row in rows:\n{body}    return total\n"
    (tmp_path / "sums.py").write_text(code)
    method, = source.parse(SourceFile("sums.py", tmp_path / "sums.py", "python", "", "")).fns
    assert method["cog"] > 15 and method["blocks"] and method["conditions"]
    x = SimpleNamespace(params={"cognitiveLimit": 15}, name=lambda path: path)
    steps, marks, left = findings.extraction(x, method)
    block = method["blocks"][0]
    assert steps[0].startswith(f"Move lines {block['start']}–{block['end']} of sums.py into a new method")
    assert f"takes {block['score']} points out of total()" in steps[0] and f"new method scores {block['alone']}" in steps[0]
    assert marks[0][:2] == [block["start"], block["end"]] and left < method["cog"]
    lines = code.split("\n")
    assert all(lines[start - 1].strip() for start, _, _ in marks)


def repository(tmp_path, files):
    repo = tmp_path / "sample"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    for command in (["init", "-q"], ["add", "."], ["-c", "user.email=a@b.invalid", "-c", "user.name=a", "commit", "-qm", "start"]):
        subprocess.run(["git", "-C", str(repo), *command], check=True)
    return repo


def test_a_nested_type_does_not_capture_the_name_of_another_file(workspace, tmp_path):
    repo = repository(tmp_path, {
        "src/web/Query.kt": "package web\n\nclass Query {\n    fun send(r: Request) = r\n}\n",
        "src/web/Request.kt": "package web\n\nclass Request\n",
        "src/fake/Fake.kt": "package web\n\nclass Fake {\n    class Request\n}\n",
    })
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    paths = data["files"]["path"]
    assert [(paths[s], paths[t]) for s, t, _ in data["edges"]] == [("src/web/Query.kt", "src/web/Request.kt")]


def test_an_imported_name_is_not_something_the_file_defines(tmp_path):
    (tmp_path / "response.js").write_text("var mime = require('mime');\nvar limit = 5;\n")
    unit = source.parse(SourceFile("response.js", tmp_path / "response.js", "javascript", "", ""))
    assert {d.name for d in unit.decls} == {"limit"}


def test_a_file_is_not_moved_when_that_would_add_a_dependency_or_nothing_imports_it():
    graph = nx.DiGraph([("web/start", "core/order"), ("web/start", "data/store"), ("web/page", "web/start"), ("data/store", "core/order"),
                        ("web/format", "core/order"), ("web/page", "web/format")])
    x = SimpleNamespace(fg=graph, module_of={p: p.split("/")[0] for p in graph}, importers={p: sorted(graph.predecessors(p)) for p in graph})
    moves = [(2, "web/start", "core", 3, 0), (1, "web/format", "core", 2, 0), (1, "web/page", "core", 2, 0)]
    assert [m[1] for m in findings.safe_moves(x, moves)] == ["web/format"]       # start needs data, page is an entry point


def test_files_with_the_same_name_are_told_apart():
    units = dict.fromkeys(["examples/auth/index.js", "examples/blog/index.js", "lib/view.js"])
    x = finding_context.Context(units=units, churn={}, methods=[], params={"perCriterion": 3}, fg=nx.DiGraph([(p, p) for p in units]))
    assert x.name("examples/auth/index.js") == "auth/index.js" and x.name("lib/view.js") == "view.js"


def test_generated_docsets_and_bundled_typeahead_are_not_analysis_inputs(workspace, tmp_path):
    repo = repository(tmp_path, {
        "docs/docsets/Shop.docset/Contents/Resources/Documents/app.js": "function copy() { return 1; }",
        "docs/docsets/Shop.docset/Contents/Resources/Documents/generated.md": "# Generated copy",
        "docs/js/typeahead.jquery.js": "/*! typeahead.js 1.3.3\n * https://github.com/corejavascript/typeahead.js\n */\nfunction bundled() {}",
        "docs/js/menu.js": "function menu() { return 2; }",
        "docs/README.md": "# Source documentation",
        "src/index.js": "export function run() { return true; }",
        "src/typeahead.jquery.js": "function customSearch() { return 3; }",
    })
    inputs = discover.discover(repo)
    assert [rel for rel, _ in inputs["docs"]] == ["docs/README.md"]
    assert inputs["skipped"]["generated documentation"] == 2
    assert inputs["skipped"]["vendored library"] == 1
    paths = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]["files"]["path"]
    assert set(paths) == {"docs/js/menu.js", "src/index.js", "src/typeahead.jquery.js"}


def test_rust_inline_tests_and_sub_modules_do_not_form_a_circle(workspace, tmp_path):
    repo = repository(tmp_path, {
        "Cargo.toml": '[package]\nname = "search"\n',
        "src/lib.rs": "mod glob;\nuse crate::glob::Glob;\npub struct Set(Glob);\n",
        "src/glob.rs": "use crate::Set;\n\npub struct Glob;\n\npub fn all(_: Set) {}\n",
        "src/text.rs": "pub struct Text;\n\n#[cfg(test)]\nmod tests {\n    use crate::helper::Helper;\n    fn t(_: Helper) {}\n}\n",
        "src/helper.rs": "use crate::text::Text;\npub struct Helper(Text);\n",
    })
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    paths = data["files"]["path"]
    assert ("src/text.rs", "src/helper.rs") not in {(paths[s], paths[t]) for s, t, _ in data["edges"]}
    assert set(data["files"]["cycle"]) == {0}
    assert data["files"]["loc"][paths.index("src/text.rs")] == 1


def test_a_ruby_module_that_only_holds_classes_is_not_a_type(tmp_path):
    (tmp_path / "base.rb").write_text("module Rack\n  module Guard\n    class Base\n    end\n  end\nend\n")
    unit = source.parse(SourceFile("base.rb", tmp_path / "base.rb", "ruby", "", ""))
    assert [d.name for d in unit.decls] == ["Base"]


def test_a_lint_boundary_the_project_declares_is_enforced(workspace, tmp_path):
    boundary = {"linter": {"rules": {"style": {"noRestrictedImports": {"level": "error", "options": {"patterns": [
        {"group": ["../web/**"], "message": "lib must not import from web"}]}}}}}}
    repo = repository(tmp_path, {
        "biome.json": json.dumps({"overrides": [{"includes": ["src/lib/**"], **boundary}]}),
        "src/lib/money.ts": 'import { page } from "../web/page";\nexport const money = () => page();\n',
        "src/web/page.ts": "export const page = () => 1;\n",
        "src/web/start.ts": 'import { money } from "../lib/money";\nexport const start = () => money();\n',
    })
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    assert data["criteria"]["intended"]["value"] > 0
    [finding] = [f for f in data["findings"] if f["c"] == "intended"]
    assert "lib" in finding["title"] and finding["code"]
    assert data["criteria"]["intended"]["stats"]["sources"]
    assert data["criteria"]["intended"]["stats"]["rules"]


def test_python_string_imports_and_cmake_includes_use_engine_plugins(workspace, tmp_path):
    """#60: Studio delegates Python and C/C++ parsing and resolution to the engine's plugins."""
    py_repo = repository(tmp_path / "py", {
        "app/__init__.py": "",
        "app/loader.py": 'import importlib\n\ndef load():\n    return importlib.import_module("app.plugin")\n',
        "app/plugin.py": "def run():\n    return 1\n",
        "app/other.py": "def helper():\n    return 2\n",
    })
    py_data = report(pipeline.run(local=str(py_repo), overrides=OFFLINE))["main"]
    py_paths = py_data["files"]["path"]
    assert ("app/loader.py", "app/plugin.py") in {(py_paths[s], py_paths[t]) for s, t, _ in py_data["edges"]}

    cpp_repo = repository(tmp_path / "cpp", {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.16)\nproject(demo)\ninclude_directories(custom_inc)\n",
        "custom_inc/widget.h": "class Widget {\npublic:\n    int value();\n};\n",
        "src/widget.cpp": '#include "widget.h"\nint Widget::value() { return 42; }\n',
        "src/main.cpp": '#include "widget.h"\nint main() { Widget w; return w.value(); }\n',
    })
    cpp_data = report(pipeline.run(local=str(cpp_repo), overrides=OFFLINE))["main"]
    cpp_paths = cpp_data["files"]["path"]
    cpp_edges = {(cpp_paths[s], cpp_paths[t]) for s, t, _ in cpp_data["edges"]}
    assert ("src/main.cpp", "custom_inc/widget.h") in cpp_edges
    assert cpp_data["files"]["lang"][cpp_paths.index("custom_inc/widget.h")] == "cpp"


def test_archunit_provenance_and_negative_case(workspace, tmp_path):
    """#61: ArchUnit test shows source, rule location and violation; repo without rules is unmeasured."""
    arch_test = '''package de.tum.in.www1.artemis;
import com.tngtech.archunit.junit.AnalyzeClasses;
import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

@AnalyzeClasses
class ArchitectureTest {
    void rule() {
        noClasses().that().resideInAPackage("..domain..").should().dependOnClassesThat().resideInAPackage("..web..");
    }
}
'''
    repo = repository(tmp_path / "with-rules", {
        "src/test/java/de/tum/in/www1/artemis/ArchitectureTest.java": arch_test,
        "src/main/java/de/tum/in/www1/artemis/domain/Order.java": (
            "package de.tum.in.www1.artemis.domain;\n"
            "import de.tum.in.www1.artemis.web.OrderController;\n"
            "import de.tum.in.www1.artemis.service.OrderService;\n"
            "public class Order { OrderController c; OrderService s; }\n"
        ),
        "src/main/java/de/tum/in/www1/artemis/web/OrderController.java": "package de.tum.in.www1.artemis.web;\npublic class OrderController {}\n",
        "src/main/java/de/tum/in/www1/artemis/service/OrderService.java": "package de.tum.in.www1.artemis.service;\nimport de.tum.in.www1.artemis.domain.Order;\npublic class OrderService { Order o; }\n",
    })
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    intended = data["criteria"]["intended"]
    assert intended["value"] == 33.33
    assert any(s["kind"] == "archunit" for s in intended["stats"]["sources"])
    assert any(r["declared"] and r["file"] and r["violations"] > 0 for r in intended["stats"]["rules"])
    assert any(r["name"] == "no-domain-to-web" and r["violations"] == 1 for r in intended["stats"]["rules"])
    assert {f["after"] for f in data["findings"] if f["c"] == "intended"} == {None, 0}
    assert any(
        data["files"]["path"][a].endswith("/Order.java") and line == 2
        for flow in data["flows"] if flow["declared"] for a, line, _ in flow["examples"]
    )

    plain = repository(tmp_path / "no-rules", {
        "pkg/alpha.py": "def a():\n    return 1\n",
        "pkg/beta.py": "from pkg.alpha import a\ndef b():\n    return a()\n",
        "pkg/gamma.py": "from pkg.beta import b\ndef c():\n    return b()\n",
    })
    plain_data = report(pipeline.run(local=str(plain), overrides=OFFLINE))["main"]
    assert plain_data["criteria"]["intended"]["value"] is None

    layered = repository(tmp_path / "layered-no-rules", {
        "src/domain/Order.java": "package domain;\nimport web.Controller;\npublic class Order { Controller c; }\n",
        "src/web/Controller.java": "package web;\npublic class Controller {}\n",
        "src/service/Orders.java": "package service;\nimport domain.Order;\npublic class Orders { Order o; }\n",
    })
    layered_data = report(pipeline.run(local=str(layered), overrides=OFFLINE))["main"]
    intended = layered_data["criteria"]["intended"]
    assert intended["stats"]["rules"] and all(not rule["declared"] for rule in intended["stats"]["rules"])
    assert any(not flow["declared"] for flow in layered_data["flows"])
    assert intended["value"] is None


def test_commit_topics_ai_evidence_duckdb_and_source_tokens(workspace, shop):
    """#50, #8, DuckDB & token contrast: Studio exports commit topics, AI trailers, DuckDB and sourceTokens."""
    import duckdb

    order = shop / "shop" / "orders" / "order.py"
    git = ["git", "-C", str(shop), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    messages = [
        "billing tax calculation update",
        "billing tax rounding fix",
        "oauth token refresh endpoint",
        "oauth token expiry validation\n\nCo-authored-by: Claude <noreply@anthropic.com>",
        "wip",
    ]
    for i, msg in enumerate(messages):
        order.write_text(order.read_text() + f"\n# edit {i}\n")
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", msg], check=True)

    slug = pipeline.run(local=str(shop), overrides={**OFFLINE, "aiSince": "2020-01-01"})
    data = report(slug)["main"]
    assert data["meta"]["sourceTokens"] > 0
    assert data["commitTopics"] is not None
    assert any(c["skipped"] == "generic_subject" for c in data["commitTopics"]["commits"])
    assert data["aiEvidence"]["aiCommits"] == 1
    assert data["aiEvidence"]["tools"]["Claude"] == 1

    db_path = pipeline.DATA / f"{slug}.duckdb"
    assert db_path.is_file()
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM files_and_methods").fetchone()[0] > 0
        assert conn.execute("SELECT COUNT(*) FROM dependency_edges").fetchone()[0] > 0
        assert conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0] > 0
    finally:
        conn.close()


def test_every_criterion_has_unit_and_concise_rule_without_fluff():
    cfg = pipeline.config()
    for c in cfg["criteria"]:
        assert c.get("shortUnit"), c["key"]
        assert c.get("rule") and len(c["rule"]) >= 40, c["key"]
        for removed in ("meaning", "impact", "action"):
            assert removed not in c, f"{c['key']} still has redundant {removed}"


def test_persist_duckdb_writes_embedding_vectors(tmp_path):
    """Regression: persist_duckdb must call AnalysisDB.insert_vectors when embeddings are present."""
    import duckdb
    import numpy as np
    from engine.analysis.git_forensics import GitForensics
    from engine.analysis.graph import build_dependency_graph
    from engine.core.code import ParsedFile
    from engine.intended import IntendedContext, build_intended_graph, compare_architectures
    from studio import engine_bridge

    f = tmp_path / "a.py"
    f.write_text("def hi():\n    return 1\n")
    pf = ParsedFile(SourceFile("a.py", f, "python", "py:root", "unknown"), None, [], {}, [], [], 2, 2, 0.0)
    graph = build_dependency_graph([pf])
    intended = build_intended_graph(tmp_path, [pf], IntendedContext(), actual=graph)
    comparison = compare_architectures(intended, graph)
    history = GitForensics("deadbeef", {}, {}, [], [], [])
    db_path = tmp_path / "out.duckdb"
    engine_bridge.persist_duckdb(
        db_path, "HEAD", [pf], graph, history, intended, comparison,
        vectors=(["a.py"], np.array([[0.5, 0.5]], dtype=np.float32)),
    )
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = conn.execute("SELECT snapshot, entity_type, entity_id FROM vectors").fetchall()
        assert rows == [("HEAD", "file", "a.py")]
    finally:
        conn.close()


def test_clone_groups_find_a_pair_even_when_the_first_shape_match_differs():
    """Same syntax shape for A, B, C; only B and C share names: (B, C) is a clone group (#70)."""
    def method(file, names):
        return {"hash": "h1", "tokens": 100, "loc": 10, "names": set(names), "file": file, "start": 1}
    groups = measure.clone_groups([method("a.py", "ab"), method("b.py", "xy"), method("c.py", "xy")], 1, 1)
    assert [[m["file"] for m in g] for g in groups] == [["b.py", "c.py"]]


def test_api_survives_a_proxy_that_sends_no_usage(tmp_path, monkeypatch):
    """OpenAI-compatible proxies may answer with usage=None (#70)."""
    from studio import api

    class Usage:
        def __init__(self):
            self.rows = []

        def add(self, model, **counts):
            self.rows.append(counts)

    def fake_client(timeout=None, **_):
        def embeddings_create(model, input, **_):
            return SimpleNamespace(usage=None, data=[SimpleNamespace(index=k, embedding=[1.0, 0.0, 0.0, 0.0]) for k in range(len(input))])

        def chat_create(**_):
            return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))])
        return SimpleNamespace(embeddings=SimpleNamespace(create=embeddings_create),
                               chat=SimpleNamespace(completions=SimpleNamespace(create=chat_create)))

    monkeypatch.setattr(api, "CACHE", tmp_path)
    monkeypatch.setattr(api, "client", fake_client)
    monkeypatch.setattr(api, "llm_model", lambda: "proxy-model")
    usage = Usage()
    vectors = api.embed(["some text"], {"batch": 8, "concurrency": 1}, "proxy-embed", 4, usage)
    assert vectors.shape == (1, 4) and usage.rows[-1]["input"] > 0
    assert api.ask("t", "task", {"a": 1}, usage) == {"ok": True}
    with pytest.raises(RuntimeError, match="dimensions"):
        api.embed(["other text"], {"batch": 8, "concurrency": 1}, "proxy-embed", 8, usage)


def test_circle_facts_do_not_mix_one_circle_with_the_whole_repository(analysed):
    """The size of one circle and the repo-wide count after the fix are separate facts (#70)."""
    _, data = analysed
    module_circles = [f for f in data["main"]["findings"] if f["c"] == "cycles" and not f["id"].startswith("cycles:files:")]
    assert module_circles
    for finding in module_circles:
        facts = {name: (value, note) for name, value, note in finding["facts"]}
        assert facts["Modules in this circle"][1] == ""
        assert facts["Modules in any circle"][0] >= facts["Modules in this circle"][0]
        assert facts["Modules in any circle"][1].startswith("after this fix: ")


def test_layers_come_from_the_language_plugin(tmp_path):
    """Python and JavaScript files get their own plugin's layer rules, not Java's (#70)."""
    repo = repository(tmp_path, {
        "app/models.py": "class Order:\n    pass\n",
        "app/routes.py": "def index():\n    return 1\n",
        "web/src/components/Button.js": "export const Button = () => null;\n",
    })
    layers = {f.rel_path: f.layer for f in discover.discover(repo)["sources"]}
    assert layers["app/models.py"] != "unknown"
    assert layers["app/routes.py"] != "unknown"
    assert layers["web/src/components/Button.js"] != "unknown"


def test_splitting_a_big_module_keeps_languages_apart():
    """Java and TypeScript files both under core/ form `java:core` and `web:core`; dividing the big Java
    module must not count the TypeScript files as part of it (#70)."""
    files = [SourceFile(f"core/{side}/F{k}.java", None, "java", "", "unknown") for side in "ab" for k in range(30)]
    files += [SourceFile(f"core/ui/g{k}.ts", None, "typescript", "", "unknown") for k in range(30)]
    modules = {f.rel_path: f.module for f in discover.assign_modules(files, set(), {})}
    assert {m for p, m in modules.items() if p.endswith(".ts")} == {"web:core"}
    assert {m for p, m in modules.items() if p.endswith(".java")} == {"java:core/a", "java:core/b"}


def test_javascript_is_parsed_by_the_engine_plugin(tmp_path, monkeypatch):
    """JavaScript uses the engine's TypeScript plugin, not the generic fallback (#70)."""
    path = tmp_path / "a.js"
    path.write_text('import x from "./b";\nconst y = require("./c");\nclass A { m() { if (x) { return 1 } return 2 } }\n')

    def no_fallback(*_):
        raise AssertionError("generic fallback used for JavaScript")
    monkeypatch.setattr(source, "_generic_parsed", no_fallback)
    unit = source.parse(SourceFile("a.js", path, "javascript", "", "unknown"))
    assert {"./b", "./c"} <= set(unit.parsed.imports)
    assert [c.name for c in unit.parsed.classes] == ["A"]


def test_unchanged_code_shows_no_drift_since_the_baseline(tmp_path):
    """Baseline and HEAD go through the same analysis: identical code means zero deltas (#70)."""
    repo = tmp_path / "drift"
    files = {
        "orders/order.py": "from billing import invoice\n\n\ndef total(o):\n    return invoice.amount(o) + 1\n",
        "billing/invoice.py": "from orders import order\n\n\ndef amount(o):\n    return order.total(o) - 1 if o else 0\n",
        "shop/app.py": "from orders import order\n\n\ndef main():\n    return order.total(1)\n",
    }
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git = ["git", "-C", str(repo), "-c", "user.email=a@b.invalid", "-c", "user.name=a"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for when, message in (("2024-06-01T12:00:00", "code"), ("2025-06-01T12:00:00", "docs only")):
        if message == "docs only":
            (repo / "README.md").write_text("notes\n")
        env = {**__import__("os").environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        subprocess.run([*git, "add", "."], check=True, env=env)
        subprocess.run([*git, "commit", "-qm", message], check=True, env=env)
    from studio import engine_bridge
    idx = {rel: k for k, rel in enumerate(sorted(files))}
    evolution = engine_bridge.extract_snapshot_evolution(repo, "2025-01-01", idx, 100)
    assert evolution is not None
    assert (evolution["newCycles"], evolution["resolvedCycles"]) == (0, 0)
    assert (evolution["newViolations"], evolution["resolvedViolations"]) == (0, 0)
    assert evolution["locDelta"] == 0 and evolution["healthDelta"] == 0
    assert evolution["hotspotShifts"] == []


def test_options_from_the_page_are_bounded_and_dates_checked():
    """Values the pipeline cannot use are clamped; a date that is not one is refused (#69)."""
    options = pipeline.options_for({"neighbours": 0, "embeddingDim": 0, "maxEmbeddedFiles": 10_000_000, "aiFindings": 10_000})
    assert options["params"]["neighbours"] == 1
    assert options["run"]["embeddingDim"] == 16
    assert options["run"]["maxEmbeddedFiles"] == 50_000 and options["run"]["aiFindings"] == 50
    assert pipeline.options_for({"baselineDate": "2025-02-28"})["run"]["baselineDate"] == "2025-02-28"
    assert pipeline.options_for({"baselineDate": ""})["run"]["baselineDate"] == ""
    for bad in ("yesterday", "2025-13-40", "2025-02-28; rm -rf /"):
        with pytest.raises(ValueError):
            pipeline.options_for({"baselineDate": bad})


def test_run_requests_are_answered_not_dropped(workspace):
    """Non-object JSON gets 400, a content type with odd case and spacing is accepted (#69)."""
    import http.client
    import threading
    from http.server import ThreadingHTTPServer

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        def post(body, content_type="application/json"):
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
            conn.request("POST", "/api/runs", body=body, headers={"Content-Type": content_type, "X-CheckGPT": "1"})
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        for body in (b"[]", b"null", b"123"):
            assert post(body)[0] == 400
        status, reply = post(b'{"url": "https://example.com/a/b"}', "Application/JSON ; charset=utf-8")
        assert status == 400 and "error" in reply  # reached the handler: the link is refused, not the header
        assert post(b'{"url": "https://github.com/a/b", "options": {"baselineDate": "soon"}}')[0] == 400
        assert not server.JOBS
    finally:
        httpd.shutdown()


def test_job_snapshots_and_usage_reports_are_safe_while_a_run_writes(monkeypatch):
    """Requests read jobs and usage while the worker thread changes them (#69). A stress smoke test: under
    the GIL the old race does not fail deterministically; the locks in server.py are the actual guarantee."""
    import threading
    from studio import api

    usage = api.Usage({})
    stop = threading.Event()

    def busy_run(url, overrides, progress, on_usage, on_metrics, cancelled, ref=None):
        on_usage(usage)
        k = 0
        while not stop.is_set():
            k += 1
            progress(f"stage{k % 50}", 1.0, str(k))
            on_metrics(**{f"m{k % 200}": k})
            usage.add(f"model{k % 100}", input=1)
        return "slug"

    monkeypatch.setattr(server.pipeline, "run", busy_run)
    monkeypatch.setattr(server, "JOBS", {})
    job = server.start("https://github.com/a/b", {})
    try:
        for _ in range(300):
            json.dumps(server.public_job(job))
    finally:
        stop.set()
    for _ in range(100):
        if server.public_job(job)["state"] == "done":
            break
        __import__("time").sleep(0.01)
    assert server.public_job(job)["state"] == "done"


def test_a_failed_model_listing_is_retried_soon(monkeypatch):
    """An unreachable endpoint is asked again after a minute, not cached as empty for ten (#69)."""
    from studio import api
    calls = []

    def failing_client(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("offline")
    monkeypatch.setattr(api, "client", failing_client)
    monkeypatch.setattr(server, "MODELS", {"at": 0, "list": []})
    assert server.embedding_models() == []
    assert calls[0]["timeout"] <= 5 and calls[0]["max_retries"] == 1
    assert server.MODELS["at"] - __import__("time").time() <= 61


def test_handoff_prompt_keeps_the_order_files_and_steps_of_the_chosen_actions():
    report = {"meta": {"name": "shop", "url": "https://github.com/o/shop", "sha": "abc1234def"}, "files": {"path": ["a.py", "b.py"]},
              "findings": [{"id": "cycles:x", "c": "cycles", "title": "Cut a to b", "files": [0, 1], "why": "A circle.", "steps": ["Move Order to c.py."],
                            "facts": [["Imports to change", 1, ""]], "code": [], "effort": "Small"},
                           {"id": "docs:y", "c": "docs", "title": "Explain b", "files": [1], "why": "No comment.", "steps": ["Add a comment."],
                            "facts": [], "code": [], "effort": "Small", "ai": {"diagnosis": "May be intentional.", "fix": "Ask first."}}]}
    cfg = {"criteria": [{"key": "cycles", "title": "Circular dependencies"}], "prices": {"usdPerMillion": {}}}
    out = handoff.generate(report, ["docs:y", "unknown", "cycles:x"], cfg, use_model=False)
    assert out["source"] == "template" and out["count"] == 2
    text = out["prompt"]
    assert text.index("Explain b") < text.index("Cut a to b") and "`a.py`, `b.py`" in text and "Move Order to c.py." in text
    assert "Confirm this before acting" in text and "abc1234def"[:12] in text
    with pytest.raises(ValueError):
        handoff.generate(report, ["unknown"], cfg, use_model=False)


def _closed_fences(markdown):
    """True when every fenced block opened in the Markdown is closed again."""
    width = None
    for line in markdown.split("\n"):
        if width is None and re.match(r"^`{3,}\S*$", line):
            width = len(line) - len(line.lstrip("`"))
        elif width is not None and re.fullmatch("`{%d,}" % width, line):
            width = None
    return width is None


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_the_certificate_is_valid_svg_with_honest_levels_and_a_reproducible_fingerprint():
    """Certificate (#95): XML that keeps repository text as text, level bands, unmeasured checks left out, SHA-256 equal to hashlib."""
    run = subprocess.run(["node", str(Path(__file__).with_name("certificate.cjs"))], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    cases = json.loads(run.stdout)
    assert cases["sha"]["empty"] == hashlib.sha256(b"").hexdigest() and cases["sha"]["abc"] == hashlib.sha256(b"abc").hexdigest()
    assert cases["sha"]["long"] == hashlib.sha256(("ü" * 200).encode()).hexdigest()
    expected = {"gold": "gold", "goldButOneFails": "silver", "silver": "silver", "bronze": "bronze", "none": "none", "unmeasured": "none", "partly": "gold",
                "boundary": "silver", "onlyOne": "none"}
    assert {k: cases[k]["level"] for k in expected} == expected
    assert cases["unmeasured"]["overall"] is None and cases["unmeasured"]["measured"] == 0
    assert cases["partly"]["measured"] == cases["partly"]["total"] - 3 and cases["partly"]["overall"] == 90
    assert cases["boundary"]["statuses"]["cycles"] == [50, "improve"] and cases["boundary"]["statuses"]["churn"] == [80, "watch"]
    assert cases["onlyOne"]["overall"] == 95 and not cases["onlyOne"]["covered"] and "too few checks" in cases["onlyOne"]["svg"]
    assert 'textLength="740"' in cases["long"]["svg"]
    config = json.loads((Path(__file__).resolve().parents[1] / "config.json").read_text())
    order = [c["key"] for g in config["groups"] for c in config["criteria"] if c["group"] == g["id"]]
    for name, case in cases.items():
        if not isinstance(case, dict) or "svg" not in case:
            continue
        assert case["fingerprint"] == hashlib.sha256(case["canonical"].encode("utf-8")).hexdigest() == case["again"], name
        root = ET.fromstring(case["svg"].encode("utf-8"))
        assert root.tag == "{http://www.w3.org/2000/svg}svg" and root.get("viewBox") == "0 0 1123 794", name
        assert case["criteria"] == order and len(case["groups"]) == len(config["groups"])
        stored = root.find("{http://www.w3.org/2000/svg}metadata")
        assert stored.text == case["canonical"] and hashlib.sha256(stored.text.encode()).hexdigest() == stored.get("data-sha256") == case["fingerprint"]
        words = " ".join(root.itertext())
        assert case["fingerprint"][:8] in words and ("Not measured" in words) == (case["measured"] < case["total"])
    hostile = cases["hostile"]["svg"]
    assert "<script>" not in hostile and "&lt;script&gt;" in hostile and "edge &amp; &lt;repo&gt;" in hostile
    assert "\u0001" not in hostile and "CERTIFICATE OF CODE QUALITY" in hostile
    assert "CODE QUALITY ASSESSMENT" in cases["none"]["svg"] and "below Bronze (50)" in cases["none"]["svg"]
    assert len({cases[k]["fingerprint"] for k in expected}) == len(expected)
    assert cases["filename"] == "edge-certificate.svg"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_every_export_format_is_valid_and_holds_every_finding():
    """Export tab: JSON parses, XML is well formed, prompt fences close, nothing escapes, empty reports still export."""
    run = subprocess.run(["node", str(Path(__file__).with_name("export.cjs"))], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    cases = json.loads(run.stdout)
    assert {"edge/default", "empty/default", "edge/lean"} <= set(cases)
    for name, case in cases.items():
        data = json.loads(case["json"])
        root = ET.fromstring(case["xml"].encode("utf-8"))
        assert root.tag == "checkgpt-report" and root.find("repository") is not None and root.find("findings") is not None
        assert _closed_fences(case["prompt"]), name
        assert "skip" in case["prompt"].lower() and "confirm against the real code" in case["prompt"]
        if name.endswith("/default"):
            assert len(data["findings"]) == case["total"] == len(root.find("findings"))
            assert all(isinstance(f["path"], str) for item in data["findings"] for f in item["files"])
    edge = cases["edge/default"]
    finding = json.loads(edge["json"])["findings"][0]
    assert finding["files"][0] == {"path": "src/<a>&b.ts", "module": "src & co"}
    assert finding["structure"]["pair"] == ["src/<a>&b.ts", "lib/ü.py"] and finding["structure"]["move"] == {"from": "src & co", "to": "lib"}
    assert "<script>" not in edge["xml"] and "&lt;script&gt;" in edge["xml"]
    assert "`````typescript" in edge["prompt"]  # longer than the ```` inside the excerpt
    assert "code" not in json.loads(cases["edge/lean"]["json"])["findings"][0]
    assert "No findings in this scope." in cases["empty/default"]["txt"]


def test_handoff_uses_the_prompt_the_model_writes(monkeypatch):
    """The model's {"prompt": ...} answer reaches the page; an answer without it falls back to the template."""
    report = {"meta": {"name": "shop"}, "files": {"path": ["a.py"]},
              "findings": [{"id": "docs:a", "c": "docs", "title": "Explain a", "files": [0], "why": "No comment.", "steps": [], "facts": [], "code": []}]}
    cfg = {"criteria": [], "prices": {"usdPerMillion": {}}}
    monkeypatch.setattr(handoff.api, "llm_model", lambda: "gpt-test")
    monkeypatch.setattr(handoff.api, "ask", lambda *a, **k: {"prompt": "# Goal\nDo it."})
    out = handoff.generate(report, ["docs:a"], cfg)
    assert out["source"] == "model" and out["prompt"] == "# Goal\nDo it." and out["model"] == "gpt-test"
    monkeypatch.setattr(handoff.api, "ask", lambda *a, **k: {"text": "wrong key"})
    out = handoff.generate(report, ["docs:a"], cfg)
    assert out["source"] == "template" and "gave no prompt" in out["note"]

def test_every_symbol_records_where_it_ends(analysed):
    """The code view highlights a symbol from its first to its last line (#37)."""
    _, data = analysed
    symbols = [s for per_file in data["files"]["symbols"] for s in per_file]
    assert symbols
    for name, start, loc, _difficulty, end in symbols:
        assert end >= start, name


def test_typescript_arrow_functions_and_function_expressions_are_symbols(tmp_path):
    """Exported arrow functions and function expressions appear in the code view's symbol list (#37, from #38)."""
    path = tmp_path / "cli.tsx"
    path.write_text("export const run = async (args: string[]) => {\n  return args.length\n}\n"
                    "export const helper = function named(x: number) {\n  return x + 1\n}\n")
    names = [m["name"] for m in source.parse(SourceFile("cli.tsx", path, "tsx", "", "unknown")).fns]
    assert "run" in names and "named" in names


def test_a_namespace_macro_is_not_a_function(tmp_path):
    """`FMT_BEGIN_NAMESPACE` before `namespace detail {` must not become a method `namespace()` (#57, fmt)."""
    path = tmp_path / "format-inl.h"
    path.write_text("#define FMT_BEGIN_NAMESPACE namespace fmt {\n#define FMT_END_NAMESPACE }\n"
                    "FMT_BEGIN_NAMESPACE\nnamespace detail {\n"
                    "inline int helper(int a) { if (a) { return a; } return 0; }\n}\nFMT_END_NAMESPACE\n")
    names = [m["name"] for m in source.parse(SourceFile("format-inl.h", path, "cpp", "", "unknown")).fns]
    assert "namespace" not in names
    assert "helper" in names


def test_a_repository_without_history_is_not_scored_on_history(workspace, tmp_path):
    """Too few commits: history checks are 'not measured' with a reason and give no advice (#57)."""
    files = {f"pkg{k}/mod{j}.py": f"def f{k}_{j}(x):\n    return x + {j}\n" for k in range(3) for j in range(5)}
    repo = repository(tmp_path, files)
    data = report(pipeline.run(local=str(repo), overrides=OFFLINE))["main"]
    for key in ("churn", "hidden"):
        assert data["criteria"][key]["value"] is None
        assert "commits" in data["criteria"][key]["why"]
    assert not [f for f in data["findings"] if f["c"] in ("churn", "hidden")]


def test_modules_get_one_of_four_zones_from_their_layers(analysed):
    """The map's first view groups modules into Frontend, API, Logic and Data (#41)."""
    from studio import zones
    _, data = analysed
    assert data["main"]["zones"] == ["Frontend", "API", "Logic", "Data"]
    assert all(m["zone"] in range(4) for m in data["main"]["modules"])
    assert zones.module_zone([("client", 300), ("repository", 50), ("unknown", 900)]) == 0
    assert zones.module_zone([("web", 10), ("service", 10)]) == 1          # tie: the earlier zone
    assert zones.module_zone([("unknown", 100), ("shared", 20)]) == zones.ZONES.index("Logic")
