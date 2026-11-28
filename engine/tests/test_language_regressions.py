"""Parser, resolver and build configuration regressions from issue #65."""

import json

from engine.analysis.filters import discover_source_files
from engine.analysis.graph import build_dependency_graph
from engine.analysis.parser import parse_source_files
from engine.languages import plugin_for
from engine.languages.cbuild import scan_bazel, scan_cmake, scan_compile_commands
from engine.tests.test_architecture_characterization import _write


def _parse(repo, files):
    _write(repo, files)
    return parse_source_files(discover_source_files(repo))


def _edges(parsed):
    return {(edge.source_file, edge.target_file) for edge in build_dependency_graph(parsed).edges}


def test_compile_commands_joined_include_options(tmp_path):
    (tmp_path / "compile_commands.json").write_text(json.dumps([{
        "directory": str(tmp_path),
        "file": "a.cc",
        "arguments": ["clang++", "-Iinc", "-isystem=include/foo", "-isystem=inc", "-iquote=src/inc",
                      "-idiraftergenerated", "-idirafter", "fallback", "-c", "a.cc"],
    }]))
    assert scan_compile_commands(str(tmp_path)).per_file["a.cc"] == [
        "inc", "include/foo", "src/inc", "generated", "fallback",
    ]


def test_cmake_expands_target_names_and_marks_partial_includes(tmp_path):
    _write(tmp_path, {"CMakeLists.txt": """project(demo)
add_library(${PROJECT_NAME} STATIC a.cc)
target_sources(${PROJECT_NAME} PRIVATE b.cc)
target_link_libraries(${PROJECT_NAME} LINK_INTERFACE_LIBRARIES dep)
target_include_directories(${PROJECT_NAME} PUBLIC include ${MISSING_INCLUDE})
""", "a.cc": "", "b.cc": ""})
    target = scan_cmake(str(tmp_path)).targets["demo"]
    assert target.sources == ["a.cc", "b.cc"]
    assert target.links == [("dep", "INTERFACE")]
    assert target.includes == [("include", "PUBLIC")]
    assert target.partial


def test_cmake_glob_consumes_option_values(tmp_path):
    _write(tmp_path, {
        "sub/CMakeLists.txt": """
file(GLOB SOURCES RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}" LIST_DIRECTORIES false CONFIGURE_DEPENDS src/*.cc)
add_library(lib ${SOURCES})
""",
        "sub/src/a.cc": "",
        "sub/false": "",
    })
    assert scan_cmake(str(tmp_path)).targets["lib"].sources == ["sub/src/a.cc"]


def test_bazel_concatenation_and_local_glob_exclusion(tmp_path):
    _write(tmp_path, {
        "pkg/BUILD.bazel": """
FILE = "foo/" + "bar.cc"
cc_library(name = "lib", srcs = [FILE, "keep_test.cc"] + glob(["*.cc"], exclude = ["*_test.cc"]))
""",
        "pkg/foo/bar.cc": "",
        "pkg/keep_test.cc": "",
        "pkg/drop_test.cc": "",
        "pkg/b.cc": "",
    })
    assert scan_bazel(str(tmp_path)).targets["//pkg:lib"].srcs == [
        "pkg/foo/bar.cc", "pkg/keep_test.cc", "pkg/b.cc",
    ]


def test_ts_config_with_no_package_and_with_parent_fallback(tmp_path):
    parsed = _parse(tmp_path, {
        "tsconfig.json": '{"compilerOptions":{"paths":{"@outer/*":["shared/*"]}}}',
        "app/tsconfig.json": '{"compilerOptions":{"baseUrl":"src","paths":{"@inner/*":["*"]}}}',
        "app/src/services/main.ts": (
            "import type { Tool } from '../tool.js';\n"
            "import { Tool } from '../tool.js';\n"
            "import '@inner/local';\n"
            "import '@outer/remote';\n"
        ),
        "app/src/tool.ts": "export class Tool {}",
        "app/src/local.ts": "export const local = 1;",
        "shared/remote.ts": "export const remote = 1;",
    })
    path = "app/src/services/main.ts"
    main = next(pf for pf in parsed if pf.source.rel_path == path)
    assert main.source.layer == "service"
    assert main.imports == ["../tool.js", "@inner/local", "@outer/remote"]
    assert main.import_lines["../tool.js"] == 2       # the runtime import, not the `import type` above it
    assert main.type_only_lines == frozenset()
    assert _edges(parsed) == {(path, target) for target in ("app/src/tool.ts", "app/src/local.ts", "shared/remote.ts")}
    plugin = plugin_for("typescript")
    for rel, layer in {
        "backend/src/routes/orders.ts": "web",
        "backend/src/order.repository.ts": "repository",
        "backend/src/domain/order.ts": "domain",
        "frontend/src/services/order.ts": "client",
    }.items():
        assert plugin.layer_of(rel, "typescript") == layer


def test_js_field_function_and_import_grammars(tmp_path):
    parsed = _parse(tmp_path, {
        "src/main.js": """
const dep = require('./dep');
const run = function() { return import('./lazy'); };
const Class = class {
    field = 1;
    go = () => require('./dep');
    static global = 2;
};
""",
        "src/dep.js": "module.exports = 1;",
        "src/lazy.js": "export const lazy = 1;",
        "src/static_fields.ts": "class Other { field = 1; static global = 2; }",
    })
    main = next(pf for pf in parsed if pf.source.rel_path == "src/main.js")
    assert main.imports == ["./dep", "./lazy"]
    assert main.import_lines == {"./dep": 2, "./lazy": 3}
    assert {m.method_name for m in main.methods} == {"run", "go"}
    assert [(c.name, c.fields) for c in main.classes] == [("Class", {"field"})]
    ts = next(pf for pf in parsed if pf.source.rel_path == "src/static_fields.ts")
    assert ts.classes[0].fields == {"field"}
    assert _edges(parsed) == {("src/main.js", "src/dep.js"), ("src/main.js", "src/lazy.js")}


def test_java_arrow_switch_and_precise_import_evidence(tmp_path):
    parsed = _parse(tmp_path, {
        "here/Main.java": (
            'package here;\nimport other.Helper;\nimport other.Helper;\n'
            'class Main { Helper helper; char quote = \'"\'; int f(int n) {\n'
            'return switch (n) { case 1 -> 10; case 2 -> 20; default -> 0; }; }}\n'
        ),
        "here/Helper.java": "package here; class Helper {}",
        "other/Helper.java": "package other; public class Helper {}",
    })
    main = next(pf for pf in parsed if pf.source.rel_path == "here/Main.java")
    assert main.methods[0].complexity == 4
    assert main.imports == ["other.Helper"]
    assert main.import_lines == {"other.Helper": 2}
    assert _edges(parsed) == {("here/Main.java", "other/Helper.java")}


def test_python_relative_import_and_instance_writes(tmp_path):
    parsed = _parse(tmp_path, {
        "app/__init__.py": "",
        "app/sub.py": "def run(): pass",
        "uses.py": "import app.missing.Sub.Thing",
        "app/main.py": """from importlib import import_module
dynamic = import_module(".sub", __package__)
class Service:
    def f(self):
        x = self.read_only
        self.first, self.second = 1, 2
        self.first += 1
""",
    })
    main = next(pf for pf in parsed if pf.source.rel_path == "app/main.py")
    assert main.classes[0].fields == {"first", "second"}
    assert _edges(parsed) == {("app/main.py", "app/sub.py")}
    plugin = plugin_for("python")
    assert plugin.rule_file_kind("search.py") is None
    assert plugin.rule_file_kind("test_architecture.py") == "pyarch"
    assert plugin.rule_file_kind("boundary_test.py") == "pyarch"


def test_php_grouped_use_prefix(tmp_path):
    parsed = _parse(tmp_path, {"src/Main.php": "<?php use App\\Models\\{User, Billing\\Invoice};"})
    assert parsed[0].imports == ["App\\Models\\User", "App\\Models\\Billing\\Invoice"]


def test_rust_manifest_array_and_missing_module(tmp_path):
    parsed = _parse(tmp_path, {
        "crate/Cargo.toml": '[package]\nauthors = ["Alice"]\nname = "my-crate"\n',
        "crate/src/lib.rs": "pub mod valid;",
        "crate/src/valid.rs": "pub struct Thing;",
        "use/Cargo.toml": '[package]\nname = "consumer"\n',
        "use/src/main.rs": "use my_crate::valid::Thing;\nfn main() {}",
        "use/src/tool.rs": "use crate::missing::Bar;",
        "use/src/lib.rs": "pub struct Other;",
    })
    assert _edges(parsed) == {
        ("crate/src/lib.rs", "crate/src/valid.rs"),
        ("use/src/main.rs", "crate/src/valid.rs"),
    }


def test_quoted_go_module_path(tmp_path):
    parsed = _parse(tmp_path, {
        "go.mod": 'module "example.com/shop"\n',
        "main.go": 'package main\nimport "example.com/shop/internal/store"\n',
        "internal/store/store.go": "package store\n",
    })
    assert _edges(parsed) == {("main.go", "internal/store/store.go")}
