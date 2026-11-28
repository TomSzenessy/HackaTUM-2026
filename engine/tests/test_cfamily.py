"""C and C++: header language by content, include resolution, out-of-line methods, build files."""

from __future__ import annotations

from pathlib import Path

from engine.analysis.filters import discover_source_files
from engine.analysis.graph import build_dependency_graph
from engine.analysis.parser import parse_source_files
from engine.languages import language_for, plugin_for
from engine.languages.cbuild import cmake_commands, include_paths, scan_bazel, scan_cmake
from engine.languages.cfamily import cpp_like
from engine.tests.test_architecture_characterization import _write


def _parse(tmp_path: Path, files: dict[str, str]):
    _write(tmp_path, files)
    return parse_source_files(discover_source_files(tmp_path))


def test_header_language_is_decided_by_content() -> None:
    assert cpp_like("namespace a { class B { public: int f(); }; }")
    assert cpp_like("template <typename T> T id(T x) { return x; }")
    assert not cpp_like('#ifdef __cplusplus\nextern "C" {\n#endif\nint f(void);\n/* class Foo: */\n')
    assert not cpp_like("struct node { struct node *next; };")


def test_c_and_cpp_share_one_plugin_and_one_module_per_folder(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "src/db/db.h": "namespace db { class Db { int n_; public: int get() const; }; }\n",
        "src/db/db.cc": '#include "db.h"\nint db::Db::get() const { return n_; }\n',
        "src/db/legacy.c": "int legacy(void) { return 1; }\n",
        "src/util/strings.cc": "int len() { return 0; }\n",
    })
    assert plugin_for("c") is plugin_for("cpp")
    assert {pf.source.module for pf in parsed if pf.source.rel_path.startswith("src/db/")} == {"cc:db"}
    assert {pf.source.module for pf in parsed} == {"cc:db", "cc:util"}
    langs = {pf.source.rel_path: pf.source.language for pf in parsed}
    assert langs["src/db/db.h"] == "cpp" and langs["src/db/db.cc"] == "cpp" and langs["src/db/legacy.c"] == "c"


def test_cpp_includes_resolve_across_header_and_source(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "include/lib/api.h": "namespace lib { int run(); }\n",
        "src/impl.cc": '#include <lib/api.h>\n#include <vector>\n#include "util.h"\nint lib::run() { return 0; }\n',
        "src/util.h": "inline int helper() { return 1; }\n",
    })
    graph = build_dependency_graph(parsed)
    edges = {(e.source_file, e.target_file) for e in graph.edges if e.edge_type != "cochange"}
    assert ("src/impl.cc", "include/lib/api.h") in edges
    assert ("src/impl.cc", "src/util.h") in edges
    assert graph.import_resolution["c_cpp"] == {"internal": 2, "resolved": 2}  # <vector> is not the repository's


def test_out_of_line_methods_join_their_class_across_files(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "a/foo.h": "class Foo {\n int x_;\n int y_;\n public:\n  int GetX() const { return x_; }\n  void SetY(int v);\n  int Both();\n};\n",
        "a/foo.cc": '#include "foo.h"\nvoid Foo::SetY(int v) { y_ = v; }\nint Foo::Both() { if (x_ > 0 && y_ > 0) { return x_; } return y_; }\nint other() { return 1; }\n',
    })
    foo = next(c for pf in parsed for c in pf.classes if c.name == "Foo")
    assert {m.method_name for m in foo.methods} == {"GetX", "SetY", "Both"}
    assert foo.fields == {"x_", "y_"}  # `void SetY(int)` is a declaration, not a field
    assert max(m.complexity for m in foo.methods) == 3
    free = [m for pf in parsed for m in pf.methods if m.method_name == "other"]
    assert free and free[0].class_name is None


def test_forward_declarations_and_elaborated_types_are_not_classes(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {"x.h": "struct stat;\nclass Fwd;\nvoid f(struct stat *s);\nstruct Real { int a; };\n"})
    assert [c.name for pf in parsed for c in pf.classes] == ["Real"]


def test_c_file_is_one_unit_with_its_file_scope_state(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "src/counter.c": "static int count;\nstatic int unused;\nvoid inc(void) { count++; }\nint get(void) { return count; }\n",
    })
    unit = parsed[0].classes[0]
    assert unit.name == "counter" and unit.fields == {"count", "unused"}
    assert {m.class_name for m in parsed[0].methods} == {"counter"}


def test_tests_vendored_and_generated_files_are_not_analysed(tmp_path: Path) -> None:
    parsed = _parse(tmp_path, {
        "src/a.cc": "int a() { return 1; }\n",
        "src/a_test.cc": "int t() { return 1; }\n",
        "src/a-test.cc": "int t2() { return 1; }\n",
        "third_party/zlib/z.c": "int z(void) { return 1; }\n",
        "src/msg.pb.cc": "int p() { return 1; }\n",
    })
    assert [pf.source.rel_path for pf in parsed] == ["src/a.cc"]


def test_extensions_map_to_c_and_cpp() -> None:
    assert language_for("x.cc")[1] == "cpp" and language_for("x.c")[1] == "c" and language_for("x.hpp")[1] == "cpp"


# --- build files ------------------------------------------------------------------------------


def test_cmake_command_parser_handles_comments_quotes_and_nesting() -> None:
    cmds = cmake_commands('# c\nadd_library(a STATIC a.cc "b c.cc") # trailing\n#[[ block\ncomment ]]\ntarget_link_libraries(a PUBLIC b)\n')
    assert cmds == [("add_library", ["a", "STATIC", "a.cc", "b c.cc"], 2), ("target_link_libraries", ["a", "PUBLIC", "b"], 5)]


def test_cmake_targets_links_and_include_dirs(tmp_path: Path) -> None:
    _write(tmp_path, {
        "CMakeLists.txt": "project(demo)\nadd_subdirectory(core)\nadd_subdirectory(app)\n",
        "core/CMakeLists.txt": (
            "set(SRCS src/core.cc)\nadd_library(core ${SRCS})\n"
            "target_include_directories(core PUBLIC include PRIVATE src)\n"
        ),
        "core/include/core/core.h": "int core();\n",
        "core/src/core.cc": '#include "core/core.h"\n',
        "app/CMakeLists.txt": "add_executable(app main.cc)\ntarget_link_libraries(app PRIVATE core)\n",
        "app/main.cc": "#include <core/core.h>\nint main() { return core(); }\n",
    })
    project = scan_cmake(str(tmp_path))
    core, app = project.targets["core"], project.targets["app"]
    assert core.sources == ["core/src/core.cc"] and core.kind == "library"
    assert core.includes == [("core/include", "PUBLIC"), ("core/src", "PRIVATE")]
    assert app.links == [("core", "PRIVATE")] and app.kind == "executable"
    parsed = parse_source_files(discover_source_files(tmp_path))
    edges = {(e.source_file, e.target_file) for e in build_dependency_graph(parsed).edges}
    assert ("app/main.cc", "core/include/core/core.h") in edges  # `<core/core.h>` found through the declared include dir
    assert include_paths(str(tmp_path)).global_dirs == ["core/include", "core/src"]


def test_bazel_targets_visibility_and_globs(tmp_path: Path) -> None:
    _write(tmp_path, {
        "pkg/BUILD.bazel": (
            'package(default_visibility = ["//app:__subpackages__"])\n'
            'cc_library(name = "lib", srcs = ["lib.cc"], hdrs = glob(["*.h"]), deps = [":util", "//other:x", "@ext//:y"])\n'
            'cc_library(name = "util", hdrs = ["util.h"], visibility = ["//visibility:public"])\n'
        ),
        "pkg/lib.cc": "", "pkg/lib.h": "", "pkg/util.h": "",
    })
    ws = scan_bazel(str(tmp_path))
    lib, util = ws.targets["//pkg:lib"], ws.targets["//pkg:util"]
    assert lib.hdrs == ["pkg/lib.h", "pkg/util.h"] and lib.srcs == ["pkg/lib.cc"]
    assert lib.deps == ["//pkg:util", "//other:x"]  # external repositories are not part of this repository
    assert lib.visibility == ["//app:__subpackages__"] and util.visibility == ["//visibility:public"]
