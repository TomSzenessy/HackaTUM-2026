"""#30: single directory walk, CLI negative paths, shipped bundles resolve, git helper ignores signing."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import run_git
from engine.embeddings_cli import main as emb_cli
from engine.filters import discover_source_files

DATA = Path(__file__).resolve().parents[2] / "web" / "public" / "data"


def test_sources_and_archunit_found_in_one_walk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "src/main/java/a").mkdir(parents=True)
    (tmp_path / "src/test/java/a").mkdir(parents=True)
    (tmp_path / "src/main/java/a/A.java").write_text("package a;\nclass A {}\n", encoding="utf-8")
    (tmp_path / "src/test/java/a/ModuleArchitectureTest.java").write_text("class T {}\n", encoding="utf-8")
    calls = []
    real_walk = os.walk
    monkeypatch.setattr(os, "walk", lambda *a, **k: (calls.append(1), real_walk(*a, **k))[1])
    archunit: list[Path] = []
    sources = discover_source_files(tmp_path, archunit_out=archunit)
    assert len(calls) == 1
    assert [s.rel_path for s in sources] == ["src/main/java/a/A.java"]
    assert [p.name for p in archunit] == ["ModuleArchitectureTest.java"]


def test_stats_on_missing_db_fails_without_creating_it(tmp_path: Path) -> None:
    missing = tmp_path / "missing.duckdb"
    assert emb_cli(["stats", "--db", str(missing)]) != 0
    assert not missing.exists()


def test_git_helper_survives_global_signing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = /nonexistent/gpg\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    repo = tmp_path / "r"
    repo.mkdir()
    run_git(repo, "init", "-q")
    (repo / "f.txt").write_text("x", encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-q", "-m", "signed config must not break tests")
    assert run_git(repo, "rev-list", "--count", "HEAD") == "1"


@pytest.mark.parametrize("slug", ["artemis", "keycloak", "calcom"])
def test_shipped_bundle_evidence_and_ids_resolve(slug: str) -> None:
    report_path = DATA / slug / "report.json"
    if not report_path.is_file():
        pytest.skip(f"{slug} bundle not generated")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    snippets = json.loads((DATA / slug / "code_snippets.json").read_text(encoding="utf-8"))
    graph = report["graph"]
    nodes = {m["id"] for m in graph["modules"]} | {f["id"] for f in graph["files"]}
    edges = {e["id"] for e in graph["edges"]}
    assert report["findings"]
    assert {file["path"] for file in graph["files"]} <= snippets.keys()
    assert set(report["file_inspections"]) == {file["id"] for file in graph["files"]}
    for path, inspection in report["file_inspections"].items():
        lines = snippets[path].splitlines()
        for symbol in inspection["symbols"]:
            assert 1 <= symbol["start_line"] <= symbol["end_line"] <= len(lines), (path, symbol)
    for finding in report["findings"]:
        assert set(finding["affected_node_ids"]) <= nodes
        assert set(finding["affected_edge_ids"]) <= edges
        for ref in finding["evidence_refs"]:
            lines = snippets[ref["file_path"]].splitlines()
            assert 1 <= ref["start_line"] <= ref["end_line"] <= len(lines), (finding["id"], ref)


def test_blast_radius_is_transitive() -> None:
    from types import SimpleNamespace

    from engine.ui_export import blast_radius

    edge = lambda s, t: SimpleNamespace(level="file", is_cochange=False, source=s, target=t)  # noqa: E731
    files = [SimpleNamespace(id=x, module=f"m:{x[0]}") for x in ("a1", "b1", "c1", "d1")]
    graph = SimpleNamespace(edges=[edge("b1", "a1"), edge("c1", "b1"), edge("d1", "c1"), edge("a1", "d1")], files=files)
    radius = blast_radius(graph, ["a1"], lambda m: m)["a1"]
    assert radius == {"files": 3, "direct": 1, "modules": ["m:b", "m:c", "m:d"]}


def test_keycloak_source_matches_only_public_pem_delimiters() -> None:
    from tools.kit.core import code_secret_matches

    pem_utils = "common/src/main/java/org/keycloak/common/util/PemUtils.java"
    delimiters = {
        f'public static final String {action}{suffix.replace(" ", "_")}_PRIVATE_KEY = '
        f'"-----{action}{suffix} PRIVATE KEY-----";'
        for action in ("BEGIN", "END")
        for suffix in ("", " RSA")
    }
    snippets = json.loads((DATA / "keycloak" / "code_snippets.json").read_text(encoding="utf-8"))
    if pem_utils in snippets:
        snippets[pem_utils] = "\n".join(
            line for line in snippets[pem_utils].splitlines() if line.strip() not in delimiters
        )
    assert not code_secret_matches(json.dumps(snippets, ensure_ascii=False))


def test_manifest_entry_rejects_bad_rows(tmp_path: Path) -> None:
    from pydantic import ValidationError

    from engine.ui_export import write_ui_bundle

    bad = {"slug": "Bad Slug", "name": "x", "short_name": "x", "description": "", "languages": [], "snapshot_label": "1",
           "overall_score": 50, "delta": 0, "classification": "mixed", "classification_label": "Mixed"}
    with pytest.raises(ValidationError):
        write_ui_bundle(tmp_path, {}, {}, bad)
    assert not (tmp_path / "repositories.json").exists()
