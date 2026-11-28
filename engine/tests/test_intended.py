"""Intended architecture: providers, adapters, metrics, comparison, determinism (#39)."""

from __future__ import annotations

from pathlib import Path

from engine.core.config import LAYER_RULES
from engine.analysis.filters import discover_source_files
from engine.analysis.graph import build_dependency_graph
from engine.intended import (
    DEFAULT_SOURCES,
    IntendedContext,
    IntendedRule,
    JavaArchUnitSource,
    LayerConventionSource,
    Selector,
    EslintSource,
    analyze_architecture,
    build_intended_graph,
    compare_architectures,
)
from engine.intended.adapters import from_archunit_rule, from_layer_rule, from_module_api_rule
from engine.intended.model import FileFacts
from engine.analysis.parser import parse_source_file
from engine.intended.archunit_rules import ArchUnitRule, ModuleApiRule
from engine.tests.test_architecture_characterization import FIXTURES, _snapshot, _write


def _repo(tmp_path: Path, name: str):
    _write(tmp_path, FIXTURES[name])
    configs: dict[str, list[Path]] = {}
    parsed = [parse_source_file(sf) for sf in discover_source_files(tmp_path, config_out=configs)]
    return parsed, IntendedContext(config_files=configs)


def _facts(path: str = "a/X.java", layer: str = "unknown", package: str | None = None, cls: str = "X") -> FileFacts:
    return FileFacts(path, layer, package, cls)


# --- adapters ---------------------------------------------------------------------------------


def test_layer_rule_adapter_keeps_name_message_and_origin() -> None:
    rule = LAYER_RULES[0]
    ir = from_layer_rule(rule)
    assert (ir.kind, ir.declared, ir.origin) == ("forbidden", False, rule)
    assert ir.message == f"{rule.name}: {rule.description}"
    assert ir.source.matches(_facts(layer=rule.forbidden_source))
    assert not ir.source.matches(_facts(layer="unknown"))


def test_archunit_adapter_matches_by_package_fragment_and_disables_incomplete_rules() -> None:
    rule = ArchUnitRule("T.java", 4, "archunit:T#1", "repository", "web", "noClasses()")
    ir = from_archunit_rule(rule)
    assert (ir.declared, ir.file, ir.line, ir.active) == (True, "T.java", 4, True)
    assert ir.message == "archunit:T#1: repository must not depend on web"
    assert ir.source.matches(_facts(package="org.app.repository.x"))
    assert not ir.source.matches(_facts(package=None))
    assert not from_archunit_rule(ArchUnitRule("T.java", 5, "archunit:T#2", None, "web", "")).active


def test_module_api_adapter_declares_allowed_subpackages() -> None:
    rule = ModuleApiRule("org.app.exam", ("api", "dto"), frozenset({"org.app.exam.config.X"}), "E.java", 3)
    ir = from_module_api_rule(rule)
    assert (ir.kind, ir.allowed_subpackages, ir.ignored_classes) == ("allowed_only", ("api", "dto"), rule.ignored_classes)
    assert ir.edges() == [("*", "pkg:org.app.exam.api", "allowed"), ("*", "pkg:org.app.exam.dto", "allowed")]


def test_selector_path_glob_serves_languages_without_packages() -> None:
    sel = Selector(path_glob="apps/web/**")
    assert sel.matches(_facts(path="apps/web/src/page.ts"))
    assert not sel.matches(_facts(path="packages/lib/index.ts"))


# --- providers --------------------------------------------------------------------------------


def test_default_sources_are_ordered_and_named() -> None:
    assert [s.name for s in DEFAULT_SOURCES] == [
        "java-archunit",
        "layer-convention",
        "biome",
        "eslint",
        "dependency-cruiser",
        "nx",
        "import-linter",
        "tach",
        "python-arch-tests",
        "python-banned-imports",
        "python-workspace",
        "workspace-dependencies",
        "go-internal",
        "cmake",
        "bazel",
        "cpp-internal",
        "documentation",
    ]


def test_java_archunit_source_reads_both_rule_kinds(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_declared")
    rules = JavaArchUnitSource().extract(tmp_path, parsed, ctx)
    assert [(r.name, r.kind) for r in rules] == [
        ("archunit:LayerArchitectureTest#1", "forbidden"),
        ("archunit:module-api(exam)", "allowed_only"),
    ]
    assert all(r.provider == "java-archunit" and r.file for r in rules)


def test_layer_source_is_inactive_for_an_unlayered_repo(tmp_path: Path) -> None:
    parsed, _ = _repo(tmp_path, "java_unlayered")
    assert not LayerConventionSource().applies(tmp_path, parsed)
    intended = build_intended_graph(tmp_path, parsed, IntendedContext())
    assert "layer-convention" not in intended.providers_used and intended.rules == []


def test_layer_source_emits_all_layer_rules_for_a_layered_repo(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_layered")
    assert LayerConventionSource().applies(tmp_path, parsed)
    assert [r.name for r in LayerConventionSource().extract(tmp_path, parsed, ctx)] == [r.name for r in LAYER_RULES]


def test_lint_source_without_config_files_yields_no_rules(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "ts")
    source = EslintSource()
    assert source.applies(tmp_path, parsed)
    assert source.extract(tmp_path, parsed, ctx) == []


def test_custom_provider_plugs_in_without_engine_changes(tmp_path: Path) -> None:
    class NoSharedToCourse:
        name = "dummy"
        languages = ("typescript",)

        def applies(self, repo_root, parsed_files):
            return True

        def extract(self, repo_root, parsed_files, context):
            return [
                IntendedRule(
                    name="dummy:no-shared-to-course",
                    kind="forbidden",
                    source=Selector(path_glob="*/app/shared/*"),
                    target=Selector(path_glob="*/app/course/*"),
                    message="dummy:no-shared-to-course",
                    declared=True,
                    provider=self.name,
                )
            ]

    parsed, ctx = _repo(tmp_path, "ts")
    graph, intended, comparison = analyze_architecture(tmp_path, parsed, ctx, sources=[NoSharedToCourse()])
    assert intended.providers_used == ["dummy"]
    assert [(v.edge.source_file, v.rule.provider) for v in comparison.violations] == [
        ("src/main/webapp/app/shared/util.ts", "dummy")
    ]
    assert graph.has_declared_rules and graph.archunit_violations == [v.edge for v in comparison.violations]


# --- metrics ----------------------------------------------------------------------------------


def test_metric_values_land_on_intended_edges_and_nodes(tmp_path: Path) -> None:
    seen = {}

    class Dummy:
        name = "dummy"

        def compute(self, intended, parsed_files, actual):
            seen["actual"] = actual is not None
            return {("pkg~:repository", "pkg~:web"): 2, "*": 1.5, ("nowhere", "else"): 9, "unknown-node": 9}

    parsed, ctx = _repo(tmp_path, "java_declared")
    _, intended, _ = analyze_architecture(tmp_path, parsed, ctx, metrics=[Dummy()])
    g = intended.module_graph
    assert g.edges["pkg~:repository", "pkg~:web"]["metrics"] == {"dummy": 2.0}
    assert g.edges["pkg~:repository", "pkg~:web"]["constraint"] == "forbidden"
    assert g.nodes["*"]["metrics"] == {"dummy": 1.5}
    assert not g.has_node("unknown-node") and not g.has_edge("nowhere", "else")
    assert seen["actual"] is True
    assert build_intended_graph(tmp_path, parsed, ctx).module_graph.nodes["*"]["metrics"] == {}  # no default metrics


# --- comparison -------------------------------------------------------------------------------


def test_declared_rule_outranks_layer_rule_on_the_same_edge(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_declared")
    _, _, comparison = analyze_architecture(tmp_path, parsed, ctx)
    both = [v for v in comparison.violations if v.declared and v.convention]
    assert len(both) == 1
    v = both[0]
    assert v.edge.target_file.endswith("CourseResource.java")
    assert v.rule is v.declared and v.edge.edge_type == "archunit_violation"
    assert v.edge.rule_violated == v.declared.message
    assert v.edge.is_layer_violation and v.edge.is_archunit_violation


def test_build_dependency_graph_alone_reports_no_violations(tmp_path: Path) -> None:
    parsed, _ = _repo(tmp_path, "java_declared")
    graph = build_dependency_graph(parsed)
    assert graph.layer_violations == [] and graph.archunit_violations == []
    assert {e.edge_type for e in graph.edges} == {"import"}


def test_comparison_without_rules_marks_everything_unconstrained(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_unlayered")
    graph, _, comparison = analyze_architecture(tmp_path, parsed, ctx)
    assert comparison.unconstrained_modules == sorted(graph.module_graph.nodes)
    assert comparison.violations == []


def test_module_api_exception_does_not_mask_later_forbidden_rule(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_declared")
    graph, intended, _ = analyze_architecture(tmp_path, parsed, ctx)
    forbidden = IntendedRule(
        "quiz-cannot-use-exam-api", "forbidden", Selector(package_prefix="org.app.quiz"),
        Selector(package_prefix="org.app.exam.api"), "quiz cannot use exam API", True, "test",
    )
    intended.rules.append(forbidden)

    comparison = compare_architectures(intended, graph)

    assert [v.edge.target_file.rsplit("/", 1)[-1] for v in comparison.violations if v.rule is forbidden] == ["ExamApi.java"]


def test_only_depends_on_placeholder_does_not_constrain_every_module(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_declared")
    graph, intended, _ = analyze_architecture(tmp_path, parsed, ctx)
    quiz_module = next(f.module for f in intended.files.values() if f.class_name == "QuizService")
    intended.rules = [IntendedRule(
        "quiz-scope", "only_depends_on", Selector(module=quiz_module), Selector(),
        "quiz can use only exam", True, "test", exceptions=(Selector(module="java:exam"),),
    )]
    assert quiz_module in graph.module_graph

    comparison = compare_architectures(intended, graph)

    assert comparison.unconstrained_modules == sorted(set(graph.module_graph) - {quiz_module})


def test_build_selector_graph_prefers_forbidden_and_ignores_inactive_rules(tmp_path: Path) -> None:
    class Rules:
        name = "test"
        languages = ()

        def applies(self, repo_root, parsed_files):
            return True

        def extract(self, repo_root, parsed_files, context):
            source, target = Selector(module="java:quiz"), Selector(module="java:exam")
            return [
                IntendedRule("documented", "allowed", source, target, "documented", True, self.name, enforced=False),
                IntendedRule("off", "forbidden", source, Selector(module="java:other"), "off", True, self.name, active=False),
                IntendedRule("ban", "forbidden", source, target, "ban", True, self.name),
            ]

    intended = build_intended_graph(tmp_path, [], IntendedContext(), sources=[Rules()])

    edge = ("mod:java:quiz", "mod:java:exam")
    assert list(intended.module_graph.edges) == [edge]
    assert intended.module_graph.edges[edge] == {"constraint": "forbidden", "rules": ["documented", "ban"], "metrics": {}}
    assert [rule.name for rule in intended.rules] == ["documented", "off", "ban"]


def test_comparison_is_idempotent_and_deterministic(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, "java_declared")
    graph, intended, first = analyze_architecture(tmp_path, parsed, ctx)
    before = _snapshot(graph)
    again = compare_architectures(intended, graph)
    assert _snapshot(graph) == before
    assert [(v.edge.source_file, v.edge.target_file, v.rule.name) for v in again.violations] == [
        (v.edge.source_file, v.edge.target_file, v.rule.name) for v in first.violations
    ]
    graph2, intended2, _ = analyze_architecture(tmp_path, parsed, ctx)
    assert _snapshot(graph2) == before
    assert sorted(intended2.module_graph.edges(data=True), key=str) == sorted(intended.module_graph.edges(data=True), key=str)
    assert intended2.rules == intended.rules


def test_declared_origins_match_the_old_hash_input(tmp_path: Path) -> None:
    from engine.intended.archunit_rules import extract_archunit_rules, extract_module_api_rules

    parsed, ctx = _repo(tmp_path, "java_declared")
    _, intended, _ = analyze_architecture(tmp_path, parsed, ctx)
    old = extract_archunit_rules(ctx.config_files["archunit"], tmp_path) + extract_module_api_rules(ctx.config_files["archunit"], tmp_path)
    assert [repr(r) for r in intended.declared_origins()] == [repr(r) for r in old]
