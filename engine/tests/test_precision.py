"""#3 precision gate and #4 cycle cut set."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from engine.core.code import SourceFile
from engine.analysis.parser import parse_source_file
from engine.analysis.roles import classify_role
from engine.evaluation.cycle_cuts import module_cycle_cuts
from engine.evaluation.ranking import DeterministicFinding, apply_precision_gate
from engine.core.models import EvidenceRef, ScoreBreakdown


def _parse(tmp_path: Path, rel: str, text: str):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    sf = SourceFile(rel_path=rel, abs_path=path, language="java", module="java:core", layer="domain")
    return parse_source_file(sf)


def _entity_source(n: int) -> str:
    fields = "\n".join(f"    private String f{i};" for i in range(n))
    accessors = "\n".join(
        f"    public String getF{i}() {{ return f{i}; }}\n    public void setF{i}(String v) {{ this.f{i} = v; }}"
        for i in range(n)
    )
    return f"package a.domain;\n@Entity\npublic class User {{\n{fields}\n{accessors}\n}}\n"


def test_entity_with_accessors_is_entity_and_cohesive(tmp_path: Path) -> None:
    pf = _parse(tmp_path, "src/main/java/a/domain/User.java", _entity_source(30))
    assert classify_role(pf) == "entity"
    assert pf.lcom == 0.0


def test_constants_holder_and_entry_point_roles(tmp_path: Path) -> None:
    consts = "package a;\npublic final class Constants {\n" + "\n".join(
        f'    public static final String K{i} = "v{i}";' for i in range(80)
    ) + "\n}\n"
    assert classify_role(_parse(tmp_path, "src/main/java/a/Constants.java", consts)) == "constants"
    app = "package a;\n@SpringBootApplication\npublic class ArtemisApp {\n public static void main(String[] a) {}\n}\n"
    assert classify_role(_parse(tmp_path, "src/main/java/a/ArtemisApp.java", app)) == "entrypoint"


def _finding(category: str, file: str, title: str) -> DeterministicFinding:
    return DeterministicFinding(
        id=title, category=category, severity="high", title=title, score=1.0,
        score_breakdown=ScoreBreakdown(severity=1, reach=1, churn=1), deterministic_facts=["f"],
        affected_nodes=[], affected_edges=[], evidence_refs=[EvidenceRef(file=file, start_line=1, end_line=1)],
        default_diagnosis="d", default_fix="x",
    )


def test_gate_drops_entity_hotspots_and_accessor_moves() -> None:
    roles = {"User.java": "entity", "Svc.java": "logic", "Consts.java": "constants"}
    findings = [
        _finding("hotspot", "User.java", "Low-cohesion god-file hotspot: User.java"),
        _finding("hotspot", "Consts.java", "Low-cohesion god-file hotspot: Consts.java"),
        _finding("hotspot", "Svc.java", "High-reach complexity hotspot: Svc.java"),
        _finding("misplaced_method", "Svc.java", "Misplaced method: Move Svc.getThing() to Repo"),
        _finding("misplaced_method", "Svc.java", "Misplaced method: Move Svc.computeBonus() to Exam"),
    ]
    kept = [f.title for f in apply_precision_gate(findings, roles)]
    assert kept == ["High-reach complexity hotspot: Svc.java", "Misplaced method: Move Svc.computeBonus() to Exam"]


def _edge(src_mod: str, tgt_mod: str, src_file: str, line: int = 1):
    return SimpleNamespace(source_module=src_mod, target_module=tgt_mod, source_file=src_file,
                           target_file=f"{tgt_mod}/T.java", import_line=line)


def test_cycle_cut_is_the_thin_back_edge_and_ignores_entry_point() -> None:
    edges = []
    for a, b in [("a", "b"), ("b", "c"), ("c", "d")]:
        edges += [_edge(a, b, f"{a}/F{i}.java", i + 1) for i in range(10)]
    edges.append(_edge("d", "a", "d/Back.java", 7))
    edges += [_edge("app", m, "app/App.java", 3) for m in "abcd"]
    edges += [_edge(m, "app", f"{m}/UsesApp.java", 4) for m in "a"]
    graph = SimpleNamespace(edges=edges)
    roles = {"app/App.java": "entrypoint"}
    results = module_cycle_cuts(graph, roles)
    assert len(results) == 1
    scc, cuts, total, total_imports = results[0]
    assert (total, total_imports) == (1, 1)
    assert scc == ["a", "b", "c", "d"]
    assert [(a, b, len(es)) for a, b, es in cuts] == [("d", "a", 1)]
    assert cuts[0][2][0].source_file == "d/Back.java"


def test_build_units_become_modules_when_repo_declares_several(tmp_path: Path) -> None:
    from engine.analysis.filters import discover_source_files

    for unit in ("core", "services", "model/jpa"):
        d = tmp_path / unit / "src/main/java/org/acme/x"
        d.mkdir(parents=True)
        (d / "A.java").write_text("package org.acme.x;\nclass A {}\n", encoding="utf-8")
        (tmp_path / unit / "pom.xml").write_text("<project/>", encoding="utf-8")
    for pkg in ("apps/web", "packages/ui", "packages/lib"):
        d = tmp_path / pkg / "src"
        d.mkdir(parents=True)
        (tmp_path / pkg / "package.json").write_text("{}", encoding="utf-8")
        (d / "index.ts").write_text("export const a = 1;\n", encoding="utf-8")
    modules = {f.rel_path: f.module for f in discover_source_files(tmp_path)}
    assert modules["model/jpa/src/main/java/org/acme/x/A.java"] == "java:model/jpa"
    assert modules["packages/ui/src/index.ts"] == "web:packages/ui"


def test_single_build_unit_keeps_package_modules(tmp_path: Path) -> None:
    from engine.analysis.filters import discover_source_files

    d = tmp_path / "src/main/java/de/tum/cit/aet/artemis/exam/service"
    d.mkdir(parents=True)
    (d / "ExamService.java").write_text("package x;\nclass ExamService {}\n", encoding="utf-8")
    modules = {f.rel_path: f.module for f in discover_source_files(tmp_path)}
    assert set(modules.values()) == {"java:exam"}


def test_module_api_rule_is_read_from_archunit_hierarchy(tmp_path: Path) -> None:
    from engine.intended.adapters import from_module_api_rule
    from engine.intended.compare import first_violation
    from engine.intended.model import FileFacts
    from engine.intended.archunit_rules import extract_module_api_rules

    def check_module_api_violation(src_pkg: str, tgt_pkg: str, tgt_class: str, rules) -> str | None:
        src, tgt = FileFacts("S.java", "unknown", src_pkg, "S"), FileFacts("T.java", "unknown", tgt_pkg, tgt_class)
        hit = first_violation([from_module_api_rule(r) for r in rules], src, tgt)
        return hit.message if hit else None

    arch = tmp_path / "src/test/java/a/arch"
    arch.mkdir(parents=True)
    (arch / "AbstractArchitectureTest.java").write_text(
        'abstract class AbstractArchitectureTest { protected static final String APP_PACKAGE = "org.app"; }\n',
        encoding="utf-8",
    )
    (arch / "AbstractModuleAccessArchitectureTest.java").write_text(
        "public abstract class AbstractModuleAccessArchitectureTest {\n"
        "  void check() { if (resideOutsideOfPackage(getModuleWithSubpackage()).test(o)) {\n"
        "    resideInAnyPackage(getModuleApiSubpackage(), getModuleDomainSubpackage(), getModuleDtoSubpackage()); } }\n}\n",
        encoding="utf-8",
    )
    (arch / "ExamApiArchitectureTest.java").write_text(
        "import org.app.exam.config.ExamApiNotPresentException;\n"
        "class ExamApiArchitectureTest extends AbstractModuleAccessArchitectureTest {\n"
        "  public String getModulePackage() { return APP_PACKAGE + \".exam\"; }\n"
        "  protected Set<Class<?>> getIgnoredClasses() {\n    // explained inline\n    return Set.of(ExamApiNotPresentException.class); }\n}\n",
        encoding="utf-8",
    )
    rules = extract_module_api_rules(sorted(arch.glob("*.java")), tmp_path)
    assert [(r.module_package, r.allowed_subpackages) for r in rules] == [("org.app.exam", ("api", "domain", "dto"))]
    assert check_module_api_violation("org.app.quiz.service", "org.app.exam.service", "ExamService", rules)
    assert check_module_api_violation("org.app.quiz.service", "org.app.exam.api", "ExamApi", rules) is None
    assert check_module_api_violation("org.app.exam.web", "org.app.exam.service", "ExamService", rules) is None
    assert check_module_api_violation("org.app.quiz", "org.app.exam.config", "ExamApiNotPresentException", rules) is None


def test_select_top_findings_caps_categories_and_normalises() -> None:
    from engine.evaluation.ranking import select_top_findings

    findings = [_finding("hotspot", f"H{i}.java", f"h{i}") for i in range(6)] + [
        _finding("cycle", "C.java", "c0"), _finding("layer_violation", "L.java", "l0")
    ]
    for i, f in enumerate(findings):
        f.score = 1000.0 - i * 10
    top = select_top_findings(findings, 5)
    cats = [f.category for f in top]
    assert cats.count("hotspot") == 3 and "cycle" in cats and "layer_violation" in cats
    assert top[0].score == 100.0 and all(0 <= f.score <= 100 for f in top)
    only = select_top_findings([_finding("hotspot", f"H{i}.java", f"x{i}") for i in range(5)], 5)
    assert len(only) == 5  # a single-category repo still fills the top K
    assert select_top_findings(findings, 0) == []


def test_ts_workspace_and_tsconfig_paths_resolve(tmp_path: Path) -> None:
    from engine.analysis.filters import discover_source_files
    from engine.analysis.graph import build_dependency_graph

    files = {
        "packages/lib/package.json": '{"name": "@acme/lib"}',
        "packages/lib/src/index.ts": "export const x = 1;\n",
        "packages/lib/dates/format.ts": "export const f = 1;\n",
        "packages/ui/package.json": '{"name": "@acme/ui"}',
        "packages/ui/src/button.ts": "import { x } from '@acme/lib';\nimport { f } from '@acme/lib/dates/format';\n",
        "apps/web/package.json": '{"name": "web"}',
        "apps/web/tsconfig.json": '{ // comment\n "compilerOptions": {"baseUrl": ".", "paths": {"~/*": ["./src/*"],},},}',
        "apps/web/src/util.ts": "export const u = 1;\n",
        "apps/web/src/page.ts": "import { u } from '~/util';\nimport React from 'react';\n",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    from engine.analysis.parser import parse_source_file

    parsed = [parse_source_file(sf) for sf in discover_source_files(tmp_path)]
    graph = build_dependency_graph(parsed)
    pairs = {(e.source_file, e.target_file) for e in graph.edges}
    assert ("packages/ui/src/button.ts", "packages/lib/src/index.ts") in pairs
    assert ("packages/ui/src/button.ts", "packages/lib/dates/format.ts") in pairs
    assert ("apps/web/src/page.ts", "apps/web/src/util.ts") in pairs
    assert graph.import_resolution["typescript"] == {"internal": 3, "resolved": 3}


def test_java_same_package_reference_creates_edge(tmp_path: Path) -> None:
    from engine.analysis.graph import build_dependency_graph
    from engine.analysis.parser import parse_source_file

    a = _parse(tmp_path, "src/main/java/org/acme/x/A.java", "package org.acme.x;\nclass A {\n  B helper;\n}\n")
    b = _parse(tmp_path, "src/main/java/org/acme/x/B.java", "package org.acme.x;\nclass B {}\n")
    graph = build_dependency_graph([a, b])
    edges = [(e.source_file, e.target_file, e.import_line) for e in graph.edges]
    assert ("src/main/java/org/acme/x/A.java", "src/main/java/org/acme/x/B.java", 3) in edges


def test_lowercase_ts_constants_module_is_constants(tmp_path: Path) -> None:
    path = tmp_path / "packages/lib/constants.ts"
    path.parent.mkdir(parents=True)
    path.write_text("export const A = 1;\nexport const B = 2;\n", encoding="utf-8")
    pf = parse_source_file(SourceFile(rel_path="packages/lib/constants.ts", abs_path=path, language="typescript",
                                      module="web:packages/lib", layer="shared"))
    assert classify_role(pf) == "constants"


def test_flat_long_class_is_not_a_hotspot_but_branchy_one_is(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from engine.evaluation.ranking import rank_top_findings

    flat = _parse(tmp_path, "src/main/java/a/Flat.java", "package a;\nclass Flat {\n" + "\n".join(
        f"  void m{i}() {{ int x{i} = {i}; x{i}++; x{i}++; x{i}++; }}" for i in range(80)) + "\n}\n")
    branchy_body = "\n".join(f"    if (x == {i}) {{ y += {i}; }}" for i in range(15))
    branchy = _parse(tmp_path, "src/main/java/a/Branchy.java",
                     f"package a;\nclass Branchy {{\n  int run(int x) {{\n    int y = 0;\n{branchy_body}\n    return y;\n  }}\n}}\n")
    graph = SimpleNamespace(
        module_cycles=[], file_cycles=[], edges=[], layer_violations=[], archunit_violations=[],
        file_fan_in={flat.source.rel_path: 5, branchy.source.rel_path: 5}, file_fan_out={}, module_fan_in={},
    )
    git = SimpleNamespace(file_churn={flat.source.rel_path: 9, branchy.source.rel_path: 9},
                          file_lines_changed={}, cochange_pairs=[])
    titles = [f.title for f in rank_top_findings([flat, branchy], graph, git)]
    assert any("Branchy.java" in t for t in titles)
    assert not any("Flat.java" in t for t in titles)


def test_rule_rediscovery_agreement_and_candidates(tmp_path: Path) -> None:
    from engine.analysis.graph import build_dependency_graph
    from engine.intended.archunit_rules import ModuleApiRule
    from engine.tools.rule_rediscovery import rediscover

    files = {
        "exam/api/ExamApi.java": "package org.app.exam.api;\nclass ExamApi {}\n",
        "exam/service/ExamService.java": "package org.app.exam.service;\nclass ExamService {}\n",
        "quiz/service/QuizService.java": "package org.app.quiz.service;\nclass QuizService {}\n",
        "quiz/api/QuizApi.java": "package org.app.quiz.api;\nclass QuizApi {}\n",
        "text/web/TextResource.java": "package org.app.text.web;\nimport org.app.exam.api.ExamApi;\nimport org.app.quiz.service.QuizService;\nclass TextResource {}\n",
        "text/service/TextService.java": "package org.app.text.service;\nimport org.app.exam.api.ExamApi;\nclass TextService {}\n",
    }
    parsed = [_parse(tmp_path, f"src/main/java/org/app/{rel}", text) for rel, text in files.items()]
    # _parse assigns one module; give each file its real module for this test
    from dataclasses import replace
    parsed = [replace(pf, source=replace(pf.source, module="java:" + pf.source.rel_path.split("/")[5])) for pf in parsed]
    rules = [ModuleApiRule("org.app.exam", ("api", "domain", "dto"), frozenset(), "T.java", 1)]
    result = rediscover(parsed, build_dependency_graph(parsed), rules)
    assert result["agreement_pct"] == 100.0
    assert result["candidate_rules"][0]["module"] == "java:quiz"
    assert result["candidate_rules"][0]["internal_imports"] == 1


def test_file_cycle_cuts_minimal_with_import_lines(tmp_path: Path) -> None:
    from engine.evaluation.cycle_cuts import file_cycle_cuts
    from engine.evaluation.ranking import rank_top_findings

    edges = [
        SimpleNamespace(source_module="java:auth", target_module="java:auth", source_file="a/A.java", target_file="a/B.java", import_line=4),
        SimpleNamespace(source_module="java:auth", target_module="java:auth", source_file="a/B.java", target_file="a/C.java", import_line=9),
        SimpleNamespace(source_module="java:auth", target_module="java:auth", source_file="a/C.java", target_file="a/A.java", import_line=17),
        SimpleNamespace(source_module="java:auth", target_module="java:auth", source_file="a/App.java", target_file="a/A.java", import_line=2),
        SimpleNamespace(source_module="java:auth", target_module="java:auth", source_file="a/C.java", target_file="a/App.java", import_line=18),
    ]
    graph = SimpleNamespace(
        edges=edges,
        file_fan_in={"a/A.java": 10, "a/B.java": 10, "a/C.java": 1, "a/App.java": 1},
        file_fan_out={"a/A.java": 10, "a/B.java": 1, "a/C.java": 10, "a/App.java": 1},
        module_fan_in={},
        module_cycles=[],
        file_cycles=[["a/A.java", "a/B.java", "a/C.java"]],
        layer_violations=[],
        archunit_violations=[],
        has_declared_rules=False,
    )
    roles = {"a/App.java": "entrypoint"}
    results = file_cycle_cuts(graph, roles)
    assert len(results) == 1
    mod, scc, cuts, total_cuts, total_edges = results[0]
    assert mod == "java:auth"
    assert scc == ["a/A.java", "a/B.java", "a/C.java"]
    assert total_cuts == 1 and total_edges == 3
    assert cuts[0].source_file == "a/B.java" and cuts[0].target_file == "a/C.java" and cuts[0].import_line == 9

    parsed = [
        _parse(tmp_path, p, f"package a;\nclass {Path(p).stem} {{}}\n")
        for p in ("a/A.java", "a/B.java", "a/C.java")
    ]
    git = SimpleNamespace(file_churn={"a/B.java": 3, "a/C.java": 2}, file_lines_changed={}, cochange_pairs=[])
    findings = rank_top_findings(parsed, graph, git, top_k=5)
    cycle_f = [f for f in findings if f.category == "cycle"][0]
    assert cycle_f.evidence_refs[0].file == "a/B.java"
    assert cycle_f.evidence_refs[0].start_line == 9
    assert cycle_f.affected_edges == ["file:a/B.java->a/C.java"]


def test_generic_layer_rules_gated_by_convention_and_downweighted_with_declared_rules(tmp_path: Path) -> None:
    from engine.analysis.graph import build_dependency_graph, has_layered_convention
    from engine.evaluation.ranking import rank_top_findings

    # 60-file repo with domain + service + web, but NO repository layer (like Keycloak) -> convention False
    unlayered = []
    for i in range(25):
        unlayered.append(_parse(tmp_path, f"model/D{i}.java", f"package org.app.model;\nimport org.app.services.S0;\nclass D{i} {{}}\n"))
    for i in range(25):
        pf = _parse(tmp_path, f"services/S{i}.java", f"package org.app.services;\nclass S{i} {{}}\n")
        unlayered.append(pf)
    for i in range(10):
        unlayered.append(_parse(tmp_path, f"web/W{i}.java", f"package org.app.web;\nclass W{i} {{}}\n"))
    # Give each file its inferred layer
    from dataclasses import replace
    from engine.languages.conventions import infer_layer
    unlayered = [replace(pf, source=replace(pf.source, layer=infer_layer(pf.source.rel_path, "java"))) for pf in unlayered]
    assert not has_layered_convention(unlayered)
    g_unlayered = build_dependency_graph(unlayered)
    assert g_unlayered.layer_violations == []

    # When declared rules exist, generic layer violations are down-weighted below declared ArchUnit violations
    e_gen = SimpleNamespace(
        source_file="d/A.java", target_file="s/B.java", source_module="m", target_module="m",
        import_line=2, is_archunit_violation=False, is_layer_violation=True, rule_violated="no-domain-to-service",
    )
    e_arch = SimpleNamespace(
        source_file="d/C.java", target_file="s/D.java", source_module="m", target_module="m",
        import_line=3, is_archunit_violation=True, is_layer_violation=False, rule_violated="archunit:no-c-to-d",
    )
    g_declared = SimpleNamespace(
        edges=[], file_fan_in={"d/A.java": 5, "s/B.java": 5, "d/C.java": 5, "s/D.java": 5},
        file_fan_out={}, module_fan_in={}, module_cycles=[], file_cycles=[],
        layer_violations=[e_gen], archunit_violations=[e_arch], has_declared_rules=True,
    )
    git = SimpleNamespace(file_churn={"d/A.java": 4, "d/C.java": 4}, file_lines_changed={}, cochange_pairs=[])
    stubs = [
        _parse(tmp_path, p, f"package p;\nclass {Path(p).stem} {{}}\n")
        for p in ("d/A.java", "s/B.java", "d/C.java", "s/D.java")
    ]
    ranked = rank_top_findings(stubs, g_declared, git, top_k=5)
    assert ranked[0].title.startswith("ArchUnit rule violation")
    assert ranked[0].score_breakdown.severity > ranked[1].score_breakdown.severity + 2.0


def test_role_suffixes_respect_language_and_name_boundaries(tmp_path: Path) -> None:
    cases = {
        "Audit.java": "logic", "Commit.java": "logic", "Latest.java": "logic",
        "ApiKey.java": "logic", "Edit.ts": "logic", "Submit.tsx": "logic",
        "AuditTest.java": "test", "AuditIT.java": "test",
        "edit.spec.ts": "test", "submit.test.tsx": "test",
    }
    for name, expected in cases.items():
        path = tmp_path / name
        path.write_text("")
        parsed = SimpleNamespace(
            source=SimpleNamespace(rel_path=name, abs_path=path), methods=[], classes=[], loc=1,
        )
        assert classify_role(parsed) == expected, name


def test_generated_marker_requires_comment_or_annotation(tmp_path: Path) -> None:
    ordinary = _parse(tmp_path, "Regular.java", 'class Regular { String banner = "DO NOT EDIT"; }')
    generated = _parse(tmp_path, "Machine.java", "// AUTO-GENERATED\nclass Machine {}")
    annotated = _parse(tmp_path, "Annotated.java", "@javax.annotation.processing.Generated(\"tool\")\nclass Annotated {}")
    assert classify_role(ordinary) == "logic"
    assert classify_role(generated) == "generated"
    assert classify_role(annotated) == "generated"


def test_source_discovery_keeps_package_names_and_prunes_resource_roots(tmp_path: Path) -> None:
    from engine.analysis.filters import discover_source_files

    kept = [
        "src/main/java/org/acme/resources/UserResource.java",
        "src/ports/out/Adapter.ts",
        "src/public/index.ts",
    ]
    for name in kept + ["mod/src/main/resources/Placeholder.java", "src/test/resources/Fixture.java"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("class Example {}")
    assert [f.rel_path for f in discover_source_files(tmp_path)] == sorted(kept)
