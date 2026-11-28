"""Intended dependencies from Markdown docs: parsing, name resolution, provider, no enforcement (#39)."""

from __future__ import annotations

from pathlib import Path

from engine.core.db import AnalysisDB
from engine.analysis.filters import discover_doc_files, discover_source_files
from engine.intended import (
    DocumentationSource,
    IntendedContext,
    Selector,
    analyze_architecture,
)
from engine.intended.docs import DocStatement, Vocabulary, parse_doc_statements, resolve_name, rules_from_docs
from engine.intended.model import FileFacts
from engine.intended.storage import intended_module_edge_rows, intended_rule_rows
from engine.analysis.parser import parse_source_file
from engine.tests.test_architecture_characterization import _snapshot, _write
from engine.tests.test_intended_mapping import MODULES


def _statements(text: str) -> list[tuple[str, str, str, str]]:
    return [(s.kind, s.source, s.target, s.origin) for s in parse_doc_statements(text)]


# --- parsing ----------------------------------------------------------------------------------


def test_mermaid_flowchart_arrows_become_allowed_statements() -> None:
    doc = (
        "```mermaid\nflowchart TD\n"
        "  Q[Quiz] --> E(Exam)\n"
        "  L[Lecture<br/>module] -->|uses| E & G[Grading]\n"
        "  G -.-> U{util}\n"
        "  E -- calls --> U\n"
        "  subgraph inner\n  end\n"
        "```\n"
    )
    assert _statements(doc) == [
        ("allowed", "Quiz", "Exam", "mermaid"),
        ("allowed", "Lecture", "Exam", "mermaid"),
        ("allowed", "Lecture", "Grading", "mermaid"),
        ("allowed", "Grading", "util", "mermaid"),
        ("allowed", "Exam", "util", "mermaid"),
    ]


def test_non_flowchart_mermaid_is_ignored() -> None:
    assert _statements("```mermaid\nsequenceDiagram\n  A->>B: hi\n  A --> B\n```\n") == []


def test_plantuml_arrows_and_aliases() -> None:
    doc = '```plantuml\ncomponent "Exam" as EX\n[Quiz] --> EX\ngrading ..> util : uses\n```\n'
    assert _statements(doc) == [("allowed", "Quiz", "Exam", "plantuml"), ("allowed", "grading", "util", "plantuml")]
    assert _statements("@startuml\n[A] --> [B]\n@enduml\n") == [("allowed", "A", "B", "plantuml")]


def test_english_and_german_sentences() -> None:
    doc = (
        "The `web` layer must not depend on the repository layer.\n"
        "Exam should only use **util**.\n"
        "Das Quiz-Modul darf nicht auf exam zugreifen.\n"
        "Die Lecture darf grading nicht importieren.\n"
        "No dependencies from domain to web.\n"
        "It must not use anything.\n"
    )
    assert _statements(doc) == [
        ("forbidden", "web", "repository", "sentence"),
        ("allowed", "Exam", "util", "sentence"),
        ("forbidden", "Quiz-Modul", "exam", "sentence"),
        ("forbidden", "Lecture", "grading", "sentence"),
        ("forbidden", "domain", "web", "sentence"),
    ]


def test_sentences_inside_code_blocks_are_not_rules() -> None:
    assert _statements("```java\n// web must not depend on repository\n```\n") == []


def test_statements_keep_their_line_numbers() -> None:
    statements = parse_doc_statements("intro\n\nweb must not depend on repository\n")
    assert statements == [DocStatement("forbidden", "web", "repository", 3, "sentence")]


# --- name resolution --------------------------------------------------------------------------


def _vocab() -> Vocabulary:
    facts = [
        FileFacts("src/exam/api/ExamApi.java", "unknown", "org.acme.app.exam.api", "ExamApi", "java:exam"),
        FileFacts("src/exam/service/ExamService.java", "service", "org.acme.app.exam.service", "ExamService", "java:exam"),
        FileFacts("src/quiz/web/QuizResource.java", "web", "org.acme.app.quiz.web", "QuizResource", "java:quiz"),
        FileFacts("apps/web/page.ts", "client", None, "page", "web:apps"),
    ]
    return Vocabulary.of({f.rel_path: f for f in facts})


def test_names_resolve_to_modules_layers_classes_paths_and_packages() -> None:
    vocab = _vocab()
    assert resolve_name("Exam", vocab) == Selector(module="java:exam")
    assert resolve_name("exams", vocab) == Selector(module="java:exam")
    assert resolve_name("Quiz-Modul", vocab) == Selector(module="java:quiz")
    assert resolve_name("java:quiz", vocab) == Selector(module="java:quiz")
    assert resolve_name("controllers", vocab) == Selector(layer="web")
    assert resolve_name("ExamApi", vocab) == Selector(path_glob="src/exam/api/ExamApi.java")
    assert resolve_name("apps/web", vocab) == Selector(path_glob="apps/web/*")
    assert resolve_name("org.acme.app.exam", vocab) == Selector(package_prefix="org.acme.app.exam")


def test_unknown_names_and_missing_layers_do_not_resolve() -> None:
    vocab = _vocab()
    assert resolve_name("Billing", vocab) is None
    assert resolve_name("repository", vocab) is None  # no repository files in the sources
    assert resolve_name("org.other", vocab) is None


def test_rules_from_docs_drop_unresolved_and_duplicate_statements() -> None:
    files = {f.rel_path: f for f in _vocab().files}
    docs = [("docs/a.md", "Quiz must not depend on Exam.\nquiz must not use exam.\nBilling must not use Exam.\n")]
    rules = rules_from_docs(docs, files)
    assert [(r.name, r.kind, r.source, r.target, r.line) for r in rules] == [
        ("docs:docs/a.md#1", "forbidden", Selector(module="java:quiz"), Selector(module="java:exam"), 1)
    ]
    rule = rules[0]
    assert (rule.declared, rule.enforced, rule.provider, rule.file) == (True, False, "documentation", "docs/a.md")


# --- provider in the pipeline -----------------------------------------------------------------

DOC = (
    "# Architecture\n\n"
    "```mermaid\nflowchart LR\n  quiz --> exam\n  grading --> exam\n```\n\n"
    "Lecture must not depend on exam.\n"
)


def _repo(tmp_path: Path, with_docs: bool):
    files = dict(MODULES)
    if with_docs:
        files["docs/architecture.md"] = DOC
    _write(tmp_path, files)
    configs: dict[str, list[Path]] = {}
    parsed = [parse_source_file(sf) for sf in discover_source_files(tmp_path, config_out=configs)]
    docs = [path for _, path in discover_doc_files(tmp_path)]
    return parsed, IntendedContext(config_files=configs, doc_files=docs)


def test_documentation_rules_land_in_the_intended_graph_on_modules(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path, with_docs=True)
    _, intended, _ = analyze_architecture(tmp_path, parsed, ctx)
    assert "documentation" in intended.providers_used
    doc_rules = [r for r in intended.rules if r.provider == "documentation"]
    assert [(r.kind, r.source.label(), r.target.label()) for r in doc_rules] == [
        ("allowed", "mod:java:quiz", "mod:java:exam"),
        ("allowed", "mod:java:grading", "mod:java:exam"),
        ("forbidden", "mod:java:lecture", "mod:java:exam"),
    ]
    edges = intended.resolved_module_graph.edges
    # documented edges join the module-API restriction on the same pair; the stronger kind names the pair
    assert edges["java:lecture", "java:exam"]["constraint"] == "forbidden"
    assert edges["java:quiz", "java:exam"]["constraint"] == "restricted"
    assert "docs:docs/architecture.md#1" in edges["java:quiz", "java:exam"]["rules"]


def test_documentation_never_flags_edges_or_changes_the_hash_inputs(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path / "with", with_docs=True)
    graph, intended, comparison = analyze_architecture(tmp_path / "with", parsed, ctx)
    parsed0, ctx0 = _repo(tmp_path / "without", with_docs=False)
    graph0, intended0, comparison0 = analyze_architecture(tmp_path / "without", parsed0, ctx0)
    assert _snapshot(graph) == _snapshot(graph0)
    assert [repr(o) for o in intended.declared_origins()] == [repr(o) for o in intended0.declared_origins()]
    assert intended.has_declared_rules == intended0.has_declared_rules
    assert len(comparison.violations) == len(comparison0.violations)
    assert all(v.rule.provider != "documentation" for v in comparison.violations)


def test_documentation_only_repo_keeps_has_declared_rules_false(tmp_path: Path) -> None:
    files = {k: v for k, v in MODULES.items() if "/test/" not in k}
    files["README.md"] = "Lecture must not depend on exam.\n"
    _write(tmp_path, files)
    parsed = [parse_source_file(sf) for sf in discover_source_files(tmp_path)]
    ctx = IntendedContext(doc_files=[p for _, p in discover_doc_files(tmp_path)])
    graph, intended, comparison = analyze_architecture(tmp_path, parsed, ctx)
    assert [r.provider for r in intended.rules] == ["documentation"]
    assert intended.has_declared_rules is False and graph.has_declared_rules is False
    assert comparison.violations == []
    assert comparison.unconstrained_modules == sorted(graph.module_graph.nodes)


def test_documentation_source_without_doc_files_yields_nothing(tmp_path: Path) -> None:
    parsed, _ = _repo(tmp_path, with_docs=True)
    assert DocumentationSource().extract(tmp_path, parsed, IntendedContext()) == []


def test_documentation_rules_are_stored_as_not_enforced(tmp_path: Path) -> None:
    parsed, ctx = _repo(tmp_path / "repo", with_docs=True)
    _, intended, _ = analyze_architecture(tmp_path / "repo", parsed, ctx)
    db = AnalysisDB(tmp_path / "a.duckdb")
    db.insert_intended_rules(intended_rule_rows("s", intended))
    db.insert_intended_module_edges(intended_module_edge_rows("s", intended))
    assert db.conn.execute(
        "SELECT rule_name, kind, enforced, file, line FROM intended_rules WHERE provider = 'documentation' ORDER BY line"
    ).fetchall() == [
        ("docs:docs/architecture.md#1", "allowed", False, "docs/architecture.md", 5),
        ("docs:docs/architecture.md#2", "allowed", False, "docs/architecture.md", 6),
        ("docs:docs/architecture.md#3", "forbidden", False, "docs/architecture.md", 9),
    ]
    assert db.conn.execute("SELECT COUNT(*) FROM intended_rules WHERE enforced").fetchone()[0] == 1
