"""Declared C/C++ boundaries: CMake targets, Bazel visibility and deps, `internal/` folders."""

from __future__ import annotations

from pathlib import Path

from engine.intended import analyze_architecture, discover_with_context
from engine.analysis.parser import parse_source_files
from engine.tests.test_architecture_characterization import _write

_H = "namespace {n} {{ int f(); }}\n"


def _run(tmp_path: Path, files: dict[str, str], providers: tuple[str, ...]):
    _write(tmp_path, files)
    found, ctx = discover_with_context(tmp_path)
    parsed = parse_source_files(found)
    _graph, intended, comparison = analyze_architecture(tmp_path, parsed, ctx)
    rules = [r for r in intended.rules if r.provider in providers]
    violations = [(v.edge.source_file, v.edge.target_file) for v in comparison.violations if v.rule.provider in providers]
    return rules, violations


def test_cmake_links_declare_which_units_may_include_each_other(tmp_path: Path) -> None:
    rules, violations = _run(tmp_path, {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.10)\nadd_subdirectory(core)\nadd_subdirectory(net)\nadd_subdirectory(ui)\n",
        "core/CMakeLists.txt": "add_library(core core.cc)\ntarget_include_directories(core PUBLIC include)\n",
        "core/include/core/core.h": _H.format(n="core"),
        "core/core.cc": '#include <core/core.h>\nint core::f() { return 1; }\n',
        "net/CMakeLists.txt": "add_library(net net.cc)\ntarget_link_libraries(net PUBLIC core)\n",
        "net/net.cc": '#include <core/core.h>\nint g() { return core::f(); }\n',
        "net/net.h": _H.format(n="net"),
        "ui/CMakeLists.txt": "add_library(ui ui.cc)\ntarget_link_libraries(ui PRIVATE net)\n",
        "ui/ui.cc": '#include "../net/net.h"\n#include <core/core.h>\nint h() { return core::f(); }\n',
    }, ("cmake",))
    assert {r.file for r in rules} == {"core/CMakeLists.txt", "net/CMakeLists.txt", "ui/CMakeLists.txt"}
    # ui links net, which passes core on through PUBLIC; net links core
    assert violations == []


def test_cmake_include_of_an_unlinked_unit_is_a_violation(tmp_path: Path) -> None:
    _, violations = _run(tmp_path, {
        "CMakeLists.txt": "add_subdirectory(core)\nadd_subdirectory(net)\nadd_subdirectory(ui)\n",
        "core/CMakeLists.txt": "add_library(core core.cc)\n",
        "core/core.h": _H.format(n="core"),
        "core/core.cc": '#include "core.h"\nint core::f() { return 1; }\n',
        "net/CMakeLists.txt": "add_library(net net.cc)\ntarget_link_libraries(net PRIVATE core)\n",
        "net/net.h": _H.format(n="net"),
        "net/net.cc": '#include "../core/core.h"\nint g() { return core::f(); }\n',
        "ui/CMakeLists.txt": "add_library(ui ui.cc)\ntarget_link_libraries(ui PRIVATE net)\n",
        "ui/ui.cc": '#include "../net/net.h"\n#include "../core/core.h"\nint h() { return core::f(); }\n',
    }, ("cmake",))
    # net does not pass core on (PRIVATE), so ui reaches into core without linking it
    assert violations == [("ui/ui.cc", "core/core.h")]


def test_cmake_private_include_directory_is_not_for_other_units(tmp_path: Path) -> None:
    _, violations = _run(tmp_path, {
        "CMakeLists.txt": "add_subdirectory(a)\nadd_subdirectory(b)\n",
        "a/CMakeLists.txt": "add_library(a a.cc)\ntarget_include_directories(a PRIVATE detail)\n",
        "a/detail/secret.h": _H.format(n="secret"),
        "a/a.cc": '#include "secret.h"\nint a() { return secret::f(); }\n',
        "b/CMakeLists.txt": "add_library(b b.cc)\ntarget_link_libraries(b PRIVATE a)\n",
        "b/b.cc": '#include "../a/detail/secret.h"\nint b() { return secret::f(); }\n',
    }, ("cmake",))
    assert ("b/b.cc", "a/detail/secret.h") in violations


def test_cmake_unreadable_links_declare_nothing(tmp_path: Path) -> None:
    rules, violations = _run(tmp_path, {
        "CMakeLists.txt": "add_subdirectory(a)\nadd_subdirectory(b)\n",
        "a/CMakeLists.txt": "add_library(a a.cc)\n",
        "a/a.h": _H.format(n="a"),
        "a/a.cc": '#include "a.h"\nint a() { return 1; }\n',
        "b/CMakeLists.txt": "add_library(b b.cc)\ntarget_link_libraries(b PRIVATE $<TARGET_NAME:a> ${UNKNOWN_LIBS})\n",
        "b/b.cc": '#include "../a/a.h"\nint b() { return a::f(); }\n',
    }, ("cmake",))
    assert violations == []
    assert "b/CMakeLists.txt" not in {r.file for r in rules if r.kind == "only_depends_on"}


_BAZEL = {
    "BUILD.bazel": "",
    "base/BUILD.bazel": (
        'cc_library(name = "base", hdrs = ["base.h"], srcs = ["base.cc", "impl.h"], visibility = ["//visibility:public"])\n'
    ),
    "base/base.h": _H.format(n="base"),
    "base/impl.h": _H.format(n="impl"),
    "base/base.cc": '#include "base/base.h"\n#include "base/impl.h"\nint base::f() { return impl::f(); }\n',
    "store/BUILD.bazel": (
        'cc_library(name = "store", hdrs = ["store.h"], srcs = ["store.cc"], deps = ["//base"],\n'
        '           visibility = ["//app:__pkg__"])\n'
    ),
    "store/store.h": _H.format(n="store"),
    "store/store.cc": '#include "store/store.h"\n#include "base/base.h"\nint store::f() { return base::f(); }\n',
    "app/BUILD.bazel": 'cc_binary(name = "app", srcs = ["main.cc"], deps = ["//store"])\n',
    "app/main.cc": '#include "store/store.h"\nint main() { return store::f(); }\n',
}


def test_bazel_respected_boundaries_are_not_violations(tmp_path: Path) -> None:
    rules, violations = _run(tmp_path, _BAZEL, ("bazel",))
    assert {r.kind for r in rules} == {"only_accessed_by", "only_depends_on"}
    assert violations == []


def test_bazel_visibility_private_headers_and_undeclared_deps(tmp_path: Path) -> None:
    _, violations = _run(tmp_path, {
        **_BAZEL,
        "other/BUILD.bazel": 'cc_library(name = "other", srcs = ["other.cc"], deps = ["//base"])\n',
        "other/other.cc": '#include "store/store.h"\n#include "base/impl.h"\nint o() { return store::f() + impl::f(); }\n',
    }, ("bazel",))
    assert ("other/other.cc", "store/store.h") in violations  # visible to //app only, and not in deps
    assert ("other/other.cc", "base/impl.h") in violations  # a header in srcs only
    assert ("other/other.cc", "base/base.h") not in violations


def test_internal_folders_are_documented_not_enforced(tmp_path: Path) -> None:
    rules, violations = _run(tmp_path, {
        "lib/api.h": _H.format(n="api"),
        "lib/internal/detail.h": _H.format(n="detail"),
        "lib/api.cc": '#include "internal/detail.h"\nint a() { return detail::f(); }\n',
        "app/main.cc": '#include "../lib/internal/detail.h"\nint main() { return detail::f(); }\n',
    }, ("cpp-internal",))
    assert [(r.name, r.enforced) for r in rules] == [("cpp-internal:cpp#lib/internal", False)]
    assert violations == []
