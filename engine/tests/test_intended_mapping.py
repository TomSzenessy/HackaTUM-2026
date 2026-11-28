"""Intended architecture mapped onto actual modules, module-level comparison, and its DB rows (#39)."""

from __future__ import annotations

import json
from pathlib import Path

from engine.db import AnalysisDB
from engine.filters import discover_source_files
from engine.intended import (
    IntendedContext,
    IntendedRule,
    Selector,
    analyze_architecture,
    build_intended_graph,
    map_rules_to_modules,
)
from engine.intended.model import FileFacts
from engine.intended.storage import (
    comparison_rows,
    edge_rule_names,
    intended_module_edge_rows,
    intended_rule_rows,
    module_conformance_rows,
)
from engine.parser import parse_source_file
from engine.tests.test_architecture_characterization import MODULE_ACCESS_BASE, _write

J = "src/main/java/org/acme/app"  # org/acme/app/<module>/... -> java:<module>
T = "src/test/java/org/acme/app/arch"

# One module-API rule on `exam` (api, domain and dto allowed). quiz reaches exam only through internals,
# lecture through both, grading only through the API; grading -> util is not covered by any rule.
MODULES = {
    f"{J}/exam/api/ExamApi.java": "package org.acme.app.exam.api;\nclass ExamApi {}\n",
    f"{J}/exam/service/ExamService.java": "package org.acme.app.exam.service;\nclass ExamService {}\n",
    f"{J}/quiz/service/QuizService.java": (
        "package org.acme.app.quiz.service;\nimport org.acme.app.exam.service.ExamService;\nclass QuizService {}\n"
    ),
    f"{J}/lecture/service/LectureService.java": (
        "package org.acme.app.lecture.service;\n"
        "import org.acme.app.exam.api.ExamApi;\nimport org.acme.app.exam.service.ExamService;\n"
        "class LectureService {}\n"
    ),
    f"{J}/grading/service/GradingService.java": (
        "package org.acme.app.grading.service;\n"
        "import org.acme.app.exam.api.ExamApi;\nimport org.acme.app.util.tools.Helper;\nclass GradingService {}\n"
    ),
    f"{J}/util/tools/Helper.java": "package org.acme.app.util.tools;\nclass Helper {}\n",
    f"{T}/AbstractModuleAccessArchitectureTest.java": MODULE_ACCESS_BASE,
    f"{T}/ExamApiArchitectureTest.java": (
        "class ExamApiArchitectureTest extends AbstractModuleAccessArchitectureTest {\n"
        '  public String getModulePackage() { return "org.acme.app.exam"; }\n}\n'
    ),
}


def _analyze(tmp_path: Path):
    _write(tmp_path, MODULES)
    archunit: list[Path] = []
    parsed = [parse_source_file(sf) for sf in discover_source_files(tmp_path, archunit_out=archunit)]
    ctx = IntendedContext(archunit_files=archunit)
    return parsed, ctx, *analyze_architecture(tmp_path, parsed, ctx)


def _row(comparison, src: str, tgt: str):
    return next(m for m in comparison.module_edges if (m.source_module, m.target_module) == (src, tgt))


# --- mapping ----------------------------------------------------------------------------------


def test_intended_and_actual_module_graphs_share_their_nodes(tmp_path: Path) -> None:
    _, _, graph, intended, _ = _analyze(tmp_path)
    assert set(intended.resolved_module_graph.nodes) == set(graph.module_graph.nodes)
    assert intended.selector_modules["pkg:org.acme.app.exam"] == ["java:exam"]


def test_module_api_rule_restricts_every_outside_module(tmp_path: Path) -> None:
    _, _, _, intended, _ = _analyze(tmp_path)
    edges = {(s, t): d["constraint"] for s, t, d in intended.resolved_module_graph.edges(data=True)}
    assert edges == {(m, "java:exam"): "restricted" for m in ("java:grading", "java:lecture", "java:quiz", "java:util")}


def test_forbidden_rules_map_to_module_pairs_and_internal_rules() -> None:
    files = {
        f.rel_path: f
        for f in (
            FileFacts("a/S.java", "service", None, "S", "java:a"),
            FileFacts("a/R.java", "repository", None, "R", "java:a"),
            FileFacts("b/R.java", "repository", None, "R", "java:b"),
            FileFacts("c/W.java", "web", None, "W", "java:c"),
        )
    }
    rule = IntendedRule(
        "no-repo-to-service", "forbidden", Selector(layer="repository"), Selector(layer="service"), "m", False, "t"
    )
    graph, selector_modules = map_rules_to_modules([rule], files)
    assert sorted(graph.nodes) == ["java:a", "java:b", "java:c"]
    assert list(graph.edges(data="constraint")) == [("java:b", "java:a", "forbidden")]
    assert graph.nodes["java:a"]["internal_rules"] == ["no-repo-to-service"]
    assert selector_modules == {"layer:repository": ["java:a", "java:b"], "layer:service": ["java:a"]}


def test_forbidden_outranks_restricted_on_the_same_module_pair() -> None:
    files = {"a/X.java": FileFacts("a/X.java", "web", "org.a", "X", "java:a"),
             "b/Y.java": FileFacts("b/Y.java", "service", "org.b.internal", "Y", "java:b")}
    restricted = IntendedRule("api(b)", "allowed_only", Selector(), Selector(package_prefix="org.b"), "m", True, "t",
                              allowed_subpackages=("api",))
    forbidden = IntendedRule("no-web-to-service", "forbidden", Selector(layer="web"), Selector(layer="service"), "m", False, "t")
    graph, _ = map_rules_to_modules([restricted, forbidden], files)
    assert graph.edges["java:a", "java:b"] == {
        "constraint": "forbidden", "rules": ["api(b)", "no-web-to-service"], "metrics": {}
    }


def test_inactive_rules_are_not_mapped() -> None:
    files = {"a/X.java": FileFacts("a/X.java", "repository", None, "X", "java:a"),
             "b/Y.java": FileFacts("b/Y.java", "web", None, "Y", "java:b")}
    rule = IntendedRule("off", "forbidden", Selector(layer="repository"), Selector(layer="web"), "m", True, "t", active=False)
    graph, _ = map_rules_to_modules([rule], files)
    assert graph.number_of_edges() == 0


def test_metrics_can_target_the_graph_on_actual_modules(tmp_path: Path) -> None:
    class Weight:
        name = "weight"

        def compute(self, intended, parsed_files, actual):
            return {("java:quiz", "java:exam"): 2, "java:exam": 1}

    parsed, ctx, graph, _, _ = _analyze(tmp_path)
    intended = build_intended_graph(tmp_path, parsed, ctx, metrics=[Weight()], actual=graph)
    assert intended.resolved_module_graph.edges["java:quiz", "java:exam"]["metrics"] == {"weight": 2.0}
    assert intended.resolved_module_graph.nodes["java:exam"]["metrics"] == {"weight": 1.0}


# --- module-level comparison ------------------------------------------------------------------


def test_module_edges_are_compared_against_the_intended_graph(tmp_path: Path) -> None:
    _, _, _, _, comparison = _analyze(tmp_path)
    quiz = _row(comparison, "java:quiz", "java:exam")
    assert (quiz.status, quiz.actual_edges, quiz.violating_edges, quiz.bypasses_api) == ("violates", 1, 1, True)
    lecture = _row(comparison, "java:lecture", "java:exam")
    assert (lecture.status, lecture.actual_edges, lecture.violating_edges, lecture.bypasses_api) == ("violates", 2, 1, False)
    grading = _row(comparison, "java:grading", "java:exam")
    assert (grading.status, grading.intended_constraint, grading.rules) == ("conforms", "restricted", ("archunit:module-api(exam)",))
    util = _row(comparison, "java:grading", "java:util")
    assert (util.status, util.intended_constraint, util.rules) == ("unconstrained", None, ())


def test_structural_findings_name_unexpected_edges_and_missing_api_use(tmp_path: Path) -> None:
    _, _, _, _, comparison = _analyze(tmp_path)
    assert comparison.unexpected_module_edges == [("java:lecture", "java:exam"), ("java:quiz", "java:exam")]
    assert comparison.missing_expected_dependencies == [("java:quiz", "java:exam")]


def test_module_conformance_counts_violations_per_module(tmp_path: Path) -> None:
    _, _, _, _, comparison = _analyze(tmp_path)
    by_module = {m.module: m for m in comparison.modules}
    assert (by_module["java:exam"].incoming_violations, by_module["java:exam"].constrained) == (2, True)
    assert by_module["java:quiz"].outgoing_violations == 1
    assert all(m.internal_violations == 0 for m in comparison.modules)


# --- storage ----------------------------------------------------------------------------------


def test_storage_rows_round_trip_through_duckdb(tmp_path: Path) -> None:
    _, _, graph, intended, comparison = _analyze(tmp_path / "repo")
    db = AnalysisDB(tmp_path / "a.duckdb")
    db.insert_intended_rules(intended_rule_rows("s", intended))
    db.insert_intended_module_edges(intended_module_edge_rows("s", intended))
    db.insert_architecture_comparison(comparison_rows("s", comparison))
    db.insert_module_conformance(module_conformance_rows("s", intended, comparison))

    rule = db.conn.execute(
        "SELECT rule_name, kind, declared, target_selector, allowed_subpackages, source_modules, target_modules "
        "FROM intended_rules"
    ).fetchall()
    assert rule == [(
        "archunit:module-api(exam)", "allowed_only", True, "pkg:org.acme.app.exam", '["api", "domain", "dto"]',
        json.dumps(["java:grading", "java:lecture", "java:quiz", "java:util"]), '["java:exam"]',
    )]
    assert db.conn.execute(
        "SELECT status, COUNT(*) FROM architecture_comparison GROUP BY status ORDER BY status"
    ).fetchall() == [("conforms", 1), ("unconstrained", 1), ("violates", 2)]
    assert db.conn.execute(
        "SELECT source_module FROM architecture_comparison WHERE bypasses_api"
    ).fetchall() == [("java:quiz",)]
    assert db.conn.execute("SELECT COUNT(*) FROM intended_module_edges").fetchone()[0] == 4
    assert db.conn.execute("SELECT COUNT(*) FROM module_conformance").fetchone()[0] == graph.module_graph.number_of_nodes()

    db.clear_snapshot("s")
    for table in ("intended_rules", "intended_module_edges", "architecture_comparison", "module_conformance"):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_edge_rule_names_split_declared_and_convention_rules(tmp_path: Path) -> None:
    _, _, _, _, comparison = _analyze(tmp_path)
    names = edge_rule_names(comparison)
    quiz = next(k for k in names if k[0].endswith("QuizService.java"))
    assert names[quiz] == ("archunit:module-api(exam)", None)


def test_old_database_gains_the_new_columns(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    db = AnalysisDB(path)
    for table, column in (("files_and_methods", "layer"), ("files_and_methods", "complexity"),
                          ("dependency_edges", "rule_violated"), ("dependency_edges", "declared_rule"),
                          ("dependency_edges", "convention_rule")):
        db.conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    db.close()
    reopened = AnalysisDB(path)
    fm = {r[0] for r in reopened.conn.execute("DESCRIBE files_and_methods").fetchall()}
    de = {r[0] for r in reopened.conn.execute("DESCRIBE dependency_edges").fetchall()}
    assert {"layer", "complexity"} <= fm and {"rule_violated", "declared_rule", "convention_rule"} <= de
